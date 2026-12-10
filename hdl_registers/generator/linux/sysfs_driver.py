# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from hdl_registers.field.bit import Bit
from hdl_registers.field.bit_vector import BitVector
from hdl_registers.field.integer import Integer
from hdl_registers.field.numerical_interpretation import Signed, Unsigned
from hdl_registers.generator.register_code_generator import RegisterCodeGenerator
from hdl_registers.register_modes import REGISTER_MODES

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from hdl_registers.field.register_field import RegisterField
    from hdl_registers.register import Register
    from hdl_registers.register_list import RegisterList


def linux_driver_name(register_list_name: str) -> str:
    """
    Name of the generated Linux kernel module/driver for the given register list.
    Is also the base name of the generated C file.
    """
    return f"{register_list_name}_sysfs"


@dataclass
class _FieldInfo:
    shift: int
    width: int
    is_signed: bool
    min_value: int
    max_value: int

    @property
    def mask(self) -> int:
        return ((2**self.width) - 1) << self.shift


@dataclass
class _SysfsAttribute:
    name: str
    description: str
    register_index: int
    can_read: bool
    can_write: bool
    write_base: str
    field: _FieldInfo | None

    @property
    def permissions(self) -> str:
        permissions = (0o444 if self.can_read else 0) | (0o200 if self.can_write else 0)
        return f"{permissions:04o}"


class LinuxSysfsDriverGenerator(RegisterCodeGenerator):
    """
    Generate a Linux kernel platform driver that makes all registers and fields available
    as sysfs attributes.

    The driver binds to a device tree node via its ``compatible`` string.
    All attributes are placed in a ``regs`` sub-directory of the device in sysfs, e.g.
    ``/sys/bus/platform/devices/a0000000.pwm/regs/``.

    * For each register, there is one attribute with the raw register value (hexadecimal).
    * For each field of a supported type, there is one attribute with the field value (decimal).
      Values written to a field attribute are range-checked against the field's limits.

    Attribute file permissions are derived from the register mode:
    software-readable registers are world-readable, software-writeable registers are writeable
    by root.

    When writing a field, the value of the other fields in the same register is

    * read back from the hardware for registers of mode ``r_w`` (read-modify-write),
    * taken from a shadow register in the driver for registers of mode ``w``,
    * set to the default value for all other writeable modes (e.g. ``wpulse``, ``r_wpulse``),
      so that writing one field does not trigger a pulse on the other fields.

    Register arrays are flattened, giving attribute names like ``<array>_<index>_<register>``.

    Currently supported field types: :ref:`field_bit`, :ref:`field_integer` and
    :ref:`field_bit_vector` with unsigned or signed interpretation.
    Fields of other types (enumeration, fixed-point) are accessible via the register attribute
    only.
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux sysfs driver"

    COMMENT_START = "//"

    def __init__(  # noqa: D417
        self,
        register_list: RegisterList,
        output_folder: Path,
        compatible: str | None = None,
    ) -> None:
        """
        For argument description, please see the super class.

        Arguments:
            compatible: Device tree ``compatible`` string that the driver shall bind to.
                If not specified, ``hdl-registers,<register list name>`` is used.
        """
        super().__init__(register_list=register_list, output_folder=output_folder)

        self.compatible = f"hdl-registers,{self.name}" if compatible is None else compatible
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9,._+\-]*", self.compatible):
            raise ValueError(f'Invalid device tree compatible string: "{self.compatible}".')

        self.driver_name = linux_driver_name(register_list_name=self.name)

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"{self.driver_name}.c"

    @property
    def header(self) -> str:
        """
        The SPDX license identifier must be on the very first line of a kernel source file.
        The generated code uses GPL-only kernel symbols, hence the GPL license.
        """
        return f"// SPDX-License-Identifier: GPL-2.0\n{super().header}"

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get the complete C source code of the kernel module.
        """
        attributes = list(self._iterate_attributes())
        self._check_attribute_names(attributes=attributes)

        code = f"""\
#include <linux/bitops.h>
#include <linux/device.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/sysfs.h>

#define HDLR_DRIVER_NAME "{self.driver_name}"

// Number of registers within the '{self.name}' register list.
#define HDLR_NUM_REGS {self._number_of_registers()}

{self._default_values()}
{_RUNTIME_CODE}
{self._attribute_table(attributes=attributes)}
{self._driver(num_attributes=len(attributes))}"""

        return _tabify(code)

    def _number_of_registers(self) -> int:
        if not self.register_list.register_objects:
            return 0

        return self.register_list.register_objects[-1].index + 1

    def _iterate_indexed_registers(self) -> Iterator[tuple[int, str, Register]]:
        """
        Iterate over all registers, with array registers unrolled.

        Return:
            Tuple of register index, attribute name prefix and the register.
        """
        for register, register_array in self.iterate_registers():
            if register_array is None:
                yield register.index, register.name, register
            else:
                for array_index in range(register_array.length):
                    register_index = (
                        register_array.base_index
                        + array_index * len(register_array.registers)
                        + register.index
                    )
                    name = f"{register_array.name}_{array_index}_{register.name}"
                    yield register_index, name, register

    def _iterate_attributes(self) -> Iterator[_SysfsAttribute]:
        for register_index, register_name, register in self._iterate_indexed_registers():
            can_read = register.mode.software_can_read
            can_write = register.mode.software_can_write
            write_base = _get_write_base(register=register)

            yield _SysfsAttribute(
                name=register_name,
                description=f"Register '{register_name}', mode '{register.mode.shorthand}'.",
                register_index=register_index,
                can_read=can_read,
                can_write=can_write,
                write_base=write_base,
                field=None,
            )

            for field in register.fields:
                field_info = _get_field_info(field=field)
                if field_info is None:
                    # Field type not supported (yet). Accessible via the register attribute only.
                    continue

                yield _SysfsAttribute(
                    name=f"{register_name}_{field.name}",
                    description=f"Field '{field.name}' in register '{register_name}'.",
                    register_index=register_index,
                    can_read=can_read,
                    can_write=can_write,
                    write_base=write_base,
                    field=field_info,
                )

    def _check_attribute_names(self, attributes: list[_SysfsAttribute]) -> None:
        names = set()
        for attribute in attributes:
            if attribute.name in names:
                raise ValueError(
                    f'Error in register list "{self.name}": '
                    f'Duplicate sysfs attribute name "{attribute.name}".'
                )
            names.add(attribute.name)

    def _default_values(self) -> str:
        """
        Default values of the writeable registers.
        Used as initial value of the shadow registers, and as base value when writing a field
        in a register that can not be read back.
        """
        values = ""
        for register_index, _, register in self._iterate_indexed_registers():
            default_value = self.register_default_value_uint(register=register)
            if register.mode.software_can_write and default_value != 0:
                values += f"    [{register_index}] = 0x{default_value:08x},\n"

        return f"""\
// Default values of the writeable registers. Registers not listed have default value zero.
static const u32 hdlr_defaults[HDLR_NUM_REGS ? HDLR_NUM_REGS : 1] = {{
{values}}};
"""

    @staticmethod
    def _attribute_table(attributes: list[_SysfsAttribute]) -> str:
        entries = ""
        pointers = ""
        for index, attribute in enumerate(attributes):
            show = "hdlr_show" if attribute.can_read else "NULL"
            store = "hdlr_store" if attribute.can_write else "NULL"

            entries += f"""\
    // {attribute.description}
    {{
        .dev_attr = {{
            .attr = {{ .name = "{attribute.name}", .mode = {attribute.permissions} }},
            .show = {show},
            .store = {store},
        }},
        .reg_index = {attribute.register_index},
        .write_base = {attribute.write_base},
"""
            field = attribute.field
            if field is not None:
                entries += f"""\
        .is_field = true,
        .is_signed = {"true" if field.is_signed else "false"},
        .shift = {field.shift},
        .width = {field.width},
        .mask = 0x{field.mask:08x},
        .min_value = {_c_s64(field.min_value)},
        .max_value = {_c_s64(field.max_value)},
"""
            entries += "    },\n"

            pointers += f"    &hdlr_attributes[{index}].dev_attr.attr,\n"

        return f"""\
static struct hdlr_attribute hdlr_attributes[] = {{
{entries}}};

static struct attribute *hdlr_attrs[] = {{
{pointers}    NULL,
}};

static const struct attribute_group hdlr_group = {{
    .name = "regs",
    .attrs = hdlr_attrs,
}};

static const struct attribute_group *hdlr_groups[] = {{
    &hdlr_group,
    NULL,
}};
"""

    def _driver(self, num_attributes: int) -> str:
        return f"""\
static const struct of_device_id hdlr_of_match[] = {{
    {{ .compatible = "{self.compatible}" }},
    {{ }}
}};
MODULE_DEVICE_TABLE(of, hdlr_of_match);

static struct platform_driver hdlr_driver = {{
    .probe = hdlr_probe,
    .driver = {{
        .name = HDLR_DRIVER_NAME,
        .of_match_table = hdlr_of_match,
        .dev_groups = hdlr_groups,
    }},
}};
module_platform_driver(hdlr_driver);

MODULE_DESCRIPTION("sysfs register access for '{self.name}' ({num_attributes} attributes)");
MODULE_LICENSE("GPL");
"""


def _get_write_base(register: Register) -> str:
    """
    Where the value of the other fields comes from when one field in the register is written.
    """
    if not register.mode.software_can_write:
        return "HDLR_BASE_NONE"

    if register.mode == REGISTER_MODES["r_w"]:
        # Software can read back the written value: read-modify-write.
        return "HDLR_BASE_HW"

    if register.mode == REGISTER_MODES["w"]:
        # Software can not read back the written value: use the shadow register in the driver.
        return "HDLR_BASE_SHADOW"

    # Pulse modes, and any custom modes: Other fields get their default value.
    # Using the last written value would trigger the pulse again on the other fields.
    return "HDLR_BASE_DEFAULT"


def _get_field_info(field: RegisterField) -> _FieldInfo | None:
    """
    Return ``None`` if the field type is not supported.
    """
    if isinstance(field, Bit):
        is_signed, min_value, max_value = False, 0, 1

    elif isinstance(field, Integer):
        is_signed, min_value, max_value = field.is_signed, field.min_value, field.max_value

    elif isinstance(field, BitVector) and isinstance(
        field.numerical_interpretation, (Unsigned, Signed)
    ):
        numerical_interpretation = field.numerical_interpretation
        is_signed = numerical_interpretation.is_signed
        min_value = int(numerical_interpretation.min_value)
        max_value = int(numerical_interpretation.max_value)

    else:
        return None

    return _FieldInfo(
        shift=field.base_index,
        width=field.width,
        is_signed=is_signed,
        min_value=min_value,
        max_value=max_value,
    )


def _c_s64(value: int) -> str:
    """
    C literal for a signed 64-bit value.
    """
    return f"{value}LL"


def _tabify(code: str) -> str:
    """
    The templates in this file are indented with four spaces per level, since tabs are not
    allowed in the source files of this project.
    The Linux kernel coding style requires tab indentation though.
    """
    result = []
    for line in code.split("\n"):
        stripped = line.lstrip(" ")
        num_spaces = len(line) - len(stripped)
        result.append("\t" * (num_spaces // 4) + " " * (num_spaces % 4) + stripped)

    return "\n".join(result)


# Static part of the driver, identical for all register lists.
# The register list-specific parts are generated as data tables that this code operates on.
_RUNTIME_CODE = """\
// Where the value of the other fields comes from when one field is written.
enum hdlr_write_base {
    HDLR_BASE_NONE,
    HDLR_BASE_HW,
    HDLR_BASE_SHADOW,
    HDLR_BASE_DEFAULT,
};

struct hdlr_attribute {
    struct device_attribute dev_attr;
    u32 reg_index;
    enum hdlr_write_base write_base;
    bool is_field;
    bool is_signed;
    u8 shift;
    u8 width;
    u32 mask;
    s64 min_value;
    s64 max_value;
};

struct hdlr_priv {
    void __iomem *base;
    // Serializes all register accesses that are done via this driver.
    struct mutex lock;
    // Last value written to each register.
    u32 shadow[HDLR_NUM_REGS ? HDLR_NUM_REGS : 1];
};

static inline struct hdlr_attribute *to_hdlr_attribute(struct device_attribute *attr)
{
    return container_of(attr, struct hdlr_attribute, dev_attr);
}

static ssize_t hdlr_show(struct device *dev, struct device_attribute *attr, char *buf)
{
    struct hdlr_priv *priv = dev_get_drvdata(dev);
    const struct hdlr_attribute *a = to_hdlr_attribute(attr);
    u32 value;

    mutex_lock(&priv->lock);
    value = ioread32(priv->base + 4 * a->reg_index);
    mutex_unlock(&priv->lock);

    if (!a->is_field)
        return sysfs_emit(buf, "0x%08x\\n", value);

    value = (value & a->mask) >> a->shift;

    if (a->is_signed)
        return sysfs_emit(buf, "%d\\n", sign_extend32(value, a->width - 1));

    return sysfs_emit(buf, "%u\\n", value);
}

static ssize_t hdlr_store(struct device *dev, struct device_attribute *attr, const char *buf,
              size_t count)
{
    struct hdlr_priv *priv = dev_get_drvdata(dev);
    const struct hdlr_attribute *a = to_hdlr_attribute(attr);
    void __iomem *addr = priv->base + 4 * a->reg_index;
    s64 field_value = 0;
    u32 value = 0;
    u32 base;
    int ret;

    if (a->is_field) {
        ret = kstrtos64(buf, 0, &field_value);
        if (ret)
            return ret;
        if (field_value < a->min_value || field_value > a->max_value)
            return -ERANGE;
    } else {
        ret = kstrtou32(buf, 0, &value);
        if (ret)
            return ret;
    }

    mutex_lock(&priv->lock);

    if (a->is_field) {
        switch (a->write_base) {
        case HDLR_BASE_HW:
            base = ioread32(addr);
            break;
        case HDLR_BASE_SHADOW:
            base = priv->shadow[a->reg_index];
            break;
        default:
            base = hdlr_defaults[a->reg_index];
            break;
        }

        value = (base & ~a->mask) | (((u32)field_value << a->shift) & a->mask);
    }

    iowrite32(value, addr);
    priv->shadow[a->reg_index] = value;

    mutex_unlock(&priv->lock);

    return count;
}

static int hdlr_probe(struct platform_device *pdev)
{
    struct device *dev = &pdev->dev;
    struct hdlr_priv *priv;
    struct resource *res;

    priv = devm_kzalloc(dev, sizeof(*priv), GFP_KERNEL);
    if (!priv)
        return -ENOMEM;

    priv->base = devm_platform_get_and_ioremap_resource(pdev, 0, &res);
    if (IS_ERR(priv->base))
        return PTR_ERR(priv->base);

    if (resource_size(res) < 4 * HDLR_NUM_REGS) {
        dev_err(dev, "register space too small: %pR, need %u bytes\\n", res,
            4 * HDLR_NUM_REGS);
        return -EINVAL;
    }

    mutex_init(&priv->lock);
    memcpy(priv->shadow, hdlr_defaults, sizeof(priv->shadow));
    platform_set_drvdata(pdev, priv);

    return 0;
}
"""
