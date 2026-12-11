# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from hdl_registers.constant.bit_vector_constant import UnsignedVectorConstant
from hdl_registers.constant.boolean_constant import BooleanConstant
from hdl_registers.constant.float_constant import FloatConstant
from hdl_registers.constant.integer_constant import IntegerConstant
from hdl_registers.constant.string_constant import StringConstant
from hdl_registers.field.bit import Bit
from hdl_registers.field.bit_vector import BitVector
from hdl_registers.field.enumeration import Enumeration
from hdl_registers.field.integer import Integer
from hdl_registers.field.numerical_interpretation import Fixed, Signed, Unsigned
from hdl_registers.generator.register_code_generator import RegisterCodeGenerator
from hdl_registers.register_modes import REGISTER_MODES

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from hdl_registers.constant.constant import Constant
    from hdl_registers.field.register_field import RegisterField
    from hdl_registers.register import Register
    from hdl_registers.register_list import RegisterList


# Limits of the fixed-point formatting/parsing in the generated code, which uses 64-bit integer
# arithmetic only. Fields outside of this range are accessible via the register attribute only.
_MAX_FRACTION_BITS = 56
# Must be at most 30, see the integer part limit in "hdlr_parse_fixed".
_MAX_FIXED_SCALE_BITS = 30


def linux_driver_name(register_list_name: str) -> str:
    """
    Name of the generated Linux kernel module/driver for the given register list.
    Is also the base name of the generated C file.
    """
    return f"{register_list_name}_sysfs"


def device_tree_compatible(register_list_name: str, compatible: str | None) -> str:
    """
    Device tree ``compatible`` string of the device.
    Default ``hdl-registers,<register list name>`` if ``compatible`` is not specified.
    """
    result = f"hdl-registers,{register_list_name}" if compatible is None else compatible
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9,._+\-]*", result):
        raise ValueError(f'Invalid device tree compatible string: "{result}".')

    return result


@dataclass
class _FieldInfo:
    kind: str
    shift: int
    width: int
    is_signed: bool
    # Limits of the field value. For fixed-point fields, in units of the least significant bit.
    min_value: int
    max_value: int
    # Fixed-point: index of the least significant bit, i.e. the value is 'raw * 2**fixed_shift'.
    fixed_shift: int = 0
    # Enumeration: names of the elements, indexed by value.
    enum_names: list[str] = field(default_factory=list)

    @property
    def mask(self) -> int:
        return ((2**self.width) - 1) << self.shift


@dataclass
class _SysfsAttribute:
    name: str
    description: str
    kind: str
    can_read: bool
    can_write: bool
    register_index: int = 0
    write_base: str = "HDLR_BASE_NONE"
    field: _FieldInfo | None = None
    # Constant: the value as C string literal.
    text: str | None = None
    # Plain value of a constant, and the description from the register list, for documentation.
    value: str | None = None
    doc: str = ""
    # Name and mode of the register, for documentation.
    register_name: str = ""
    mode: str = ""

    @property
    def permissions(self) -> str:
        permissions = (0o444 if self.can_read else 0) | (0o200 if self.can_write else 0)
        return f"{permissions:04o}"


class LinuxGeneratorArgumentsMixin(RegisterCodeGenerator):
    """
    For generators whose output depends on constructor arguments, not only on the register list.
    Adds a hash of the arguments to the file header, so that :meth:`.create_if_needed`
    re-creates the file also when only the arguments changed.
    """

    @property
    def generator_arguments(self) -> tuple[Any, ...]:
        """
        All constructor arguments that affect the generated code.
        """
        raise NotImplementedError

    @property
    def _generator_arguments_hash(self) -> str:
        return hashlib.sha1(
            repr(self.generator_arguments).encode(), usedforsecurity=False
        ).hexdigest()

    @property
    def generated_source_info(self) -> list[str]:
        """
        Lines of the base class, with the hash of the generator arguments added.
        """
        return [
            *super().generated_source_info,
            f"Generator arguments hash {self._generator_arguments_hash}.",
        ]

    def _should_create(self, file_path: Path) -> bool:
        if super()._should_create(file_path=file_path):
            return True

        hash_re = re.compile(
            rf"\n{re.escape(self.COMMENT_START)} Generator arguments hash ([0-9a-f]+)\."
            rf"{re.escape(self.COMMENT_END)}\n"
        )
        hash_match = hash_re.search(file_path.read_text(encoding="utf-8"))
        return hash_match is None or hash_match.group(1) != self._generator_arguments_hash


class LinuxSysfsDriverGenerator(LinuxGeneratorArgumentsMixin):
    """
    Generate a Linux kernel platform driver that makes all registers, fields and constants
    available as sysfs attributes.

    The driver binds to a device tree node via its ``compatible`` string.
    Registers and fields are placed in a ``regs`` sub-directory of the device in sysfs, e.g.
    ``/sys/bus/platform/devices/a0000000.pwm/regs/``.
    Constants are placed in a ``constants`` sub-directory.

    * For each register, there is one attribute with the raw register value, read as hexadecimal.
    * For each field, there is one attribute with the field value in its natural representation:

      * :ref:`field_bit`, :ref:`field_integer` and :ref:`field_bit_vector` with unsigned/signed
        interpretation: decimal integer.
      * :ref:`field_bit_vector` with fixed-point interpretation: decimal number, e.g. ``-1.25``.
        Values written are rounded to the nearest representable value.
      * :ref:`field_enumeration`: name of the element, e.g. ``fast``.
        An additional read-only attribute ``<field>_available`` lists all element names.

      Integers can be written to register and field attributes as decimal, hexadecimal with
      prefix ``0x`` or octal with prefix ``0``.
      Values written to a field attribute are checked against the field's limits.
      Out-of-range values give ``ERANGE``, malformed values give ``EINVAL``.
    * For each constant, there is one read-only attribute with the constant value.

    Attribute file permissions are derived from the register mode:
    software-readable registers are world-readable, software-writeable registers are writeable
    by root.

    When writing a field, the value of the other fields in the same register is

    * read back from the hardware for registers of mode ``r_w`` (read-modify-write),
    * taken from a shadow register in the driver for registers of mode ``w``,
    * set to the default value for all other writeable modes (e.g. ``wpulse``, ``r_wpulse``),
      so that writing one field does not trigger a pulse on the other fields.

    Register arrays are flattened, giving attribute names like ``<array>_<index>_<register>``.

    Optionally, the driver can notify user space on an interrupt of the device:
    ``poll()``/``select()`` on the attributes listed in ``interrupt_notify`` returns when the
    interrupt occurs.
    The interrupt is taken from the device tree node (first entry of ``interrupts``), and is
    optional there.
    Use an edge-triggered interrupt if the hardware signal is a level that stays active,
    since the driver does not clear the interrupt in the hardware.
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux sysfs driver"

    COMMENT_START = "//"

    def __init__(  # noqa: D417
        self,
        register_list: RegisterList,
        output_folder: Path,
        compatible: str | None = None,
        interrupt_notify: list[str] | None = None,
    ) -> None:
        """
        For argument description, please see the super class.

        Arguments:
            compatible: Device tree ``compatible`` string that the driver shall bind to.
                If not specified, ``hdl-registers,<register list name>`` is used.
            interrupt_notify: Names of readable register/field attributes, e.g.
                ``["status_done"]``, that are notified (``sysfs_notify()``) when the interrupt
                of the device occurs.
                If not specified, the driver does not use interrupts.
        """
        super().__init__(register_list=register_list, output_folder=output_folder)

        self.compatible = device_tree_compatible(
            register_list_name=self.name, compatible=compatible
        )
        self.interrupt_notify = [] if interrupt_notify is None else list(interrupt_notify)

        self.driver_name = linux_driver_name(register_list_name=self.name)

    @property
    def generator_arguments(self) -> tuple[Any, ...]:
        """
        All constructor arguments that affect the generated code.
        """
        return (self.compatible, self.interrupt_notify)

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
        attributes, constants = self.get_attributes()
        interrupt_include = "#include <linux/interrupt.h>\n" if self.interrupt_notify else ""

        code = f"""\
#include <linux/bitops.h>
#include <linux/device.h>
{interrupt_include}#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/mod_devicetable.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/platform_device.h>
#include <linux/string.h>
#include <linux/sysfs.h>

#define HDLR_DRIVER_NAME "{self.driver_name}"

// Number of registers within the '{self.name}' register list.
#define HDLR_NUM_REGS {self._number_of_registers()}

// Largest number of fraction bits of a fixed-point field that is supported.
#define HDLR_MAX_FRACTION_BITS {_MAX_FRACTION_BITS}

{self._default_values()}
{_RUNTIME_CODE}
{self._interrupt()}\
{self._probe()}
{_attribute_tables(attributes=attributes, constants=constants)}
{self._driver(num_attributes=len(attributes) + len(constants))}"""

        return _tabify(code)

    def get_attributes(self) -> tuple[list[_SysfsAttribute], list[_SysfsAttribute]]:
        """
        Get the sysfs attributes of the registers/fields, and of the constants.
        Checks the attribute names and the ``interrupt_notify`` argument.
        """
        attributes = list(self._iterate_register_attributes())
        self._check_attribute_names(attributes=attributes)

        readable = {attribute.name for attribute in attributes if attribute.can_read}
        for name in self.interrupt_notify:
            if name not in readable:
                raise ValueError(
                    f'Error in register list "{self.name}": '
                    f'Interrupt notify attribute "{name}" does not exist or is not readable.'
                )

        constants = [_get_constant_attribute(constant) for constant in self.iterate_constants()]

        return attributes, constants

    def _interrupt(self) -> str:
        if not self.interrupt_notify:
            return ""

        notify = "".join(
            f'    sysfs_notify(&dev->kobj, "regs", "{name}");\n' for name in self.interrupt_notify
        )

        return f"""\
// Interrupt of the device: wake up poll()/select() on the notified attributes.
// Runs in a thread, since sysfs_notify() looks up the attributes and may sleep.
static irqreturn_t hdlr_irq_handler(int irq, void *dev_id)
{{
    struct device *dev = dev_id;

{notify}
    return IRQ_HANDLED;
}}

// The interrupt is optional in the device tree. Its trigger type is taken from there as well.
static int hdlr_setup_irq(struct platform_device *pdev)
{{
    int irq = platform_get_irq_optional(pdev, 0);

    if (irq == -ENXIO)
        return 0;
    if (irq < 0)
        return irq;

    return devm_request_threaded_irq(&pdev->dev, irq, NULL, hdlr_irq_handler, IRQF_ONESHOT,
                     dev_name(&pdev->dev), &pdev->dev);
}}

"""

    def _probe(self) -> str:
        size_check = _SIZE_CHECK_CODE if self._number_of_registers() > 0 else ""
        probe_code = _PROBE_CODE.replace("HDLR_SIZE_CHECK", size_check)

        if not self.interrupt_notify:
            return probe_code.replace("HDLR_RET_DECL\n", "").replace("HDLR_SETUP_IRQ", "")

        setup_irq = """\
    ret = hdlr_setup_irq(pdev);
    if (ret)
        return ret;

"""
        return probe_code.replace("HDLR_RET_DECL", "    int ret;").replace(
            "HDLR_SETUP_IRQ", setup_irq
        )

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

    def _iterate_register_attributes(self) -> Iterator[_SysfsAttribute]:
        for register_index, register_name, register in self._iterate_indexed_registers():
            can_read = register.mode.software_can_read
            can_write = register.mode.software_can_write
            write_base = _get_write_base(register=register)

            yield _SysfsAttribute(
                name=register_name,
                description=f"Register '{register_name}', mode '{register.mode.shorthand}'.",
                kind="HDLR_KIND_REGISTER",
                can_read=can_read,
                can_write=can_write,
                register_index=register_index,
                write_base=write_base,
                doc=register.description,
                register_name=register_name,
                mode=register.mode.shorthand,
            )

            for register_field in register.fields:
                field_info = _get_field_info(field=register_field)
                if field_info is None:
                    # Field not supported. Accessible via the register attribute only.
                    continue

                field_name = f"{register_name}_{register_field.name}"
                field_description = f"Field '{register_field.name}' in register '{register_name}'."

                yield _SysfsAttribute(
                    name=field_name,
                    description=field_description,
                    kind=field_info.kind,
                    can_read=can_read,
                    can_write=can_write,
                    register_index=register_index,
                    write_base=write_base,
                    field=field_info,
                    doc=register_field.description,
                    register_name=register_name,
                    mode=register.mode.shorthand,
                )

                if field_info.kind == "HDLR_KIND_ENUM":
                    yield _SysfsAttribute(
                        name=f"{field_name}_available",
                        description=f"Element names of field '{register_field.name}' "
                        f"in register '{register_name}'.",
                        kind="HDLR_KIND_ENUM_AVAILABLE",
                        can_read=True,
                        can_write=False,
                        register_index=register_index,
                        field=field_info,
                        doc=f"Values accepted by '{field_name}'.",
                        register_name=register_name,
                        mode=register.mode.shorthand,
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


def _get_field_info(field: RegisterField) -> _FieldInfo | None:  # noqa: PLR0911
    """
    Return ``None`` if the field is not supported.
    """

    def info(
        kind: str,
        is_signed: bool,
        min_value: int,
        max_value: int,
        **kwargs: Any,  # noqa: ANN401
    ) -> _FieldInfo:
        return _FieldInfo(
            kind=kind,
            shift=field.base_index,
            width=field.width,
            is_signed=is_signed,
            min_value=min_value,
            max_value=max_value,
            **kwargs,
        )

    if isinstance(field, Bit):
        return info(kind="HDLR_KIND_INTEGER", is_signed=False, min_value=0, max_value=1)

    if isinstance(field, Integer):
        return info(
            kind="HDLR_KIND_INTEGER",
            is_signed=field.is_signed,
            min_value=field.min_value,
            max_value=field.max_value,
        )

    if isinstance(field, Enumeration):
        return info(
            kind="HDLR_KIND_ENUM",
            is_signed=False,
            min_value=0,
            max_value=len(field.elements) - 1,
            enum_names=[element.name for element in field.elements],
        )

    if isinstance(field, BitVector):
        numerical_interpretation = field.numerical_interpretation
        is_signed = numerical_interpretation.is_signed

        # Limits in units of the least significant bit, i.e. as plain integer.
        min_raw = -(2 ** (field.width - 1)) if is_signed else 0
        max_raw = 2 ** (field.width - 1) - 1 if is_signed else 2**field.width - 1

        if isinstance(numerical_interpretation, (Unsigned, Signed)):
            return info(
                kind="HDLR_KIND_INTEGER", is_signed=is_signed, min_value=min_raw, max_value=max_raw
            )

        if isinstance(numerical_interpretation, Fixed):
            fixed_shift = numerical_interpretation.min_bit_index
            if not -_MAX_FRACTION_BITS <= fixed_shift <= _MAX_FIXED_SCALE_BITS:
                return None

            return info(
                kind="HDLR_KIND_FIXED",
                is_signed=is_signed,
                min_value=min_raw,
                max_value=max_raw,
                fixed_shift=fixed_shift,
            )

    return None


def _get_constant_attribute(constant: Constant) -> _SysfsAttribute:
    if isinstance(constant, BooleanConstant):
        value = "1" if constant.value else "0"
    elif isinstance(constant, (IntegerConstant, FloatConstant)):
        # Casting a Python float to string guarantees full precision.
        value = str(constant.value)
    elif isinstance(constant, StringConstant):
        value = constant.value
    elif isinstance(constant, UnsignedVectorConstant):
        value = f"{constant.prefix}{constant.value_without_separator}"
    else:
        raise TypeError(f"Got unexpected constant type. {constant}")

    return _SysfsAttribute(
        name=constant.name,
        description=f"Constant '{constant.name}'.",
        kind="HDLR_KIND_CONSTANT",
        can_read=True,
        can_write=False,
        text=_c_string_literal(value),
        value=value,
        doc=constant.description,
    )


def _attribute_tables(attributes: list[_SysfsAttribute], constants: list[_SysfsAttribute]) -> str:
    # Name tables of the enumerations. Fields in register arrays share one table.
    enum_tables: dict[tuple[str, ...], str] = {}
    enum_code = ""
    for attribute in attributes:
        if attribute.field is not None and attribute.field.enum_names:
            names = tuple(attribute.field.enum_names)
            if names not in enum_tables:
                symbol = f"hdlr_enum_names_{len(enum_tables)}"
                enum_tables[names] = symbol
                quoted = ", ".join(f'"{name}"' for name in names)
                enum_code += f"static const char * const {symbol}[] = {{ {quoted} }};\n"

    code = ""
    if enum_code:
        code += f"// Element names of the enumeration fields, indexed by value.\n{enum_code}\n"

    groups = ""
    if attributes:
        code += _attribute_group(
            table="hdlr_attributes",
            group="hdlr_group",
            directory="regs",
            attributes=attributes,
            enum_tables=enum_tables,
        )
        groups += "    &hdlr_group,\n"

    if constants:
        code += _attribute_group(
            table="hdlr_constants",
            group="hdlr_constants_group",
            directory="constants",
            attributes=constants,
            enum_tables=enum_tables,
        )
        groups += "    &hdlr_constants_group,\n"

    return f"""\
{code}\
static const struct attribute_group *hdlr_groups[] = {{
{groups}    NULL,
}};
"""


def _attribute_group(
    table: str,
    group: str,
    directory: str,
    attributes: list[_SysfsAttribute],
    enum_tables: dict[tuple[str, ...], str],
) -> str:
    entries = ""
    pointers = ""
    for index, attribute in enumerate(attributes):
        entries += _attribute_entry(attribute=attribute, enum_tables=enum_tables)
        pointers += f"    &{table}[{index}].dev_attr.attr,\n"

    return f"""\
static struct hdlr_attribute {table}[] = {{
{entries}}};

static struct attribute *{table}_attrs[] = {{
{pointers}    NULL,
}};

static const struct attribute_group {group} = {{
    .name = "{directory}",
    .attrs = {table}_attrs,
}};

"""


def _attribute_entry(attribute: _SysfsAttribute, enum_tables: dict[tuple[str, ...], str]) -> str:
    show = "hdlr_show" if attribute.can_read else "NULL"
    store = "hdlr_store" if attribute.can_write else "NULL"

    entry = f"""\
    // {attribute.description}
    {{
        .dev_attr = {{
            .attr = {{
                .name = "{attribute.name}",
                .mode = {attribute.permissions},
            }},
            .show = {show},
            .store = {store},
        }},
        .kind = {attribute.kind},
"""
    if attribute.kind != "HDLR_KIND_CONSTANT":
        entry += f"""\
        .reg_index = {attribute.register_index},
        .write_base = {attribute.write_base},
"""

    field_info = attribute.field
    if field_info is not None:
        entry += f"""\
        .is_signed = {"true" if field_info.is_signed else "false"},
        .shift = {field_info.shift},
        .width = {field_info.width},
        .mask = 0x{field_info.mask:08x},
        .min_value = {field_info.min_value}LL,
        .max_value = {field_info.max_value}LL,
"""
        if field_info.kind == "HDLR_KIND_FIXED":
            entry += f"        .fixed_shift = {field_info.fixed_shift},\n"

        if field_info.enum_names:
            entry += f"""\
        .enum_names = {enum_tables[tuple(field_info.enum_names)]},
        .num_enum_names = {len(field_info.enum_names)},
"""

    if attribute.text is not None:
        entry += f"        .text = {attribute.text},\n"

    return entry + "    },\n"


def _c_string_literal(value: str) -> str:
    """
    C string literal with the UTF-8 encoded ``value``.
    Everything except printable ASCII is escaped as three-digit octal, which can not be
    misinterpreted when followed by another digit (as opposed to hexadecimal escapes).
    """
    result = ""
    for byte in value.encode("utf-8"):
        character = chr(byte)
        if character in ('"', "\\") or not 0x20 <= byte <= 0x7E:
            result += f"\\{byte:03o}"
        else:
            result += character

    return f'"{result}"'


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

enum hdlr_kind {
    // Raw register value, hexadecimal.
    HDLR_KIND_REGISTER,
    // Field with integer value: bit, integer, unsigned/signed bit vector.
    HDLR_KIND_INTEGER,
    // Field with fixed-point value: decimal number.
    HDLR_KIND_FIXED,
    // Enumeration field: element name.
    HDLR_KIND_ENUM,
    // Read-only list of the element names of an enumeration field.
    HDLR_KIND_ENUM_AVAILABLE,
    // Read-only constant value.
    HDLR_KIND_CONSTANT,
};

struct hdlr_attribute {
    struct device_attribute dev_attr;
    enum hdlr_kind kind;
    u32 reg_index;
    enum hdlr_write_base write_base;
    bool is_signed;
    u8 shift;
    u8 width;
    u32 mask;
    // Limits of the field value. Fixed-point: in units of the least significant bit.
    s64 min_value;
    s64 max_value;
    // Fixed-point: the value is 'raw * 2^fixed_shift'.
    s8 fixed_shift;
    const char * const *enum_names;
    u32 num_enum_names;
    const char *text;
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

// Format 'raw * 2^fixed_shift' exactly as decimal number, without floating point.
static ssize_t hdlr_emit_fixed(char *buf, s64 raw, int fixed_shift)
{
    unsigned int frac_bits = -fixed_shift;
    u64 magnitude, frac, mask;
    char digits[64];
    unsigned int n = 0;

    if (fixed_shift >= 0)
        return sysfs_emit(buf, "%lld\\n", raw * (1LL << fixed_shift));

    magnitude = raw < 0 ? -(u64)raw : (u64)raw;
    mask = (1ULL << frac_bits) - 1;
    frac = magnitude & mask;

    // Each multiplication by ten gives one decimal digit. 'frac_bits' digits are always exact.
    do {
        frac *= 10;
        digits[n++] = '0' + (frac >> frac_bits);
        frac &= mask;
    } while (frac && n < frac_bits);
    digits[n] = '\\0';

    return sysfs_emit(buf, "%s%llu.%s\\n", raw < 0 ? "-" : "", magnitude >> frac_bits, digits);
}

// Parse a decimal number "[-+]123.456" into 'raw', where the value is 'raw * 2^fixed_shift'.
// Rounds to the nearest representable value, ties away from zero.
static int hdlr_parse_fixed(const char *buf, int fixed_shift, s64 *raw)
{
    unsigned int frac_bits = fixed_shift < 0 ? -fixed_shift : 0;
    unsigned int num_int_digits = 0, num_frac_digits = 0, num_digits, i, j;
    // Decimal digits of the fraction. The rounding decision is a comparison with a multiple of
    // 2^-(frac_bits + 1), which has at most frac_bits + 1 <= HDLR_MAX_FRACTION_BITS + 1 decimal
    // digits. Hence, the digits beyond can not change the result, and are ignored.
    u8 digits[HDLR_MAX_FRACTION_BITS + 1];
    u64 int_part = 0, bits = 0, magnitude;
    unsigned int carry;
    bool negative = false;
    const char *p = buf;

    if (*p == '-' || *p == '+')
        negative = *p++ == '-';

    // The limit avoids overflow of 'int_part', and is above the largest value of any supported
    // field: (2^32 - 1) * 2^30 < 2^62 < 10 * 2^59.
    for (; *p >= '0' && *p <= '9'; p++, num_int_digits++) {
        if (int_part >= (1ULL << 59))
            return -ERANGE;
        int_part = int_part * 10 + (*p - '0');
    }

    if (*p == '.') {
        for (p++; *p >= '0' && *p <= '9'; p++, num_frac_digits++) {
            if (num_frac_digits < sizeof(digits))
                digits[num_frac_digits] = *p - '0';
        }
    }
    num_digits = num_frac_digits < sizeof(digits) ? num_frac_digits : sizeof(digits);

    if (*p == '\\n')
        p++;
    if (*p != '\\0' || (num_int_digits == 0 && num_frac_digits == 0))
        return -EINVAL;

    // Positive 'fixed_shift': the value is a multiple of 2^fixed_shift. Round to nearest.
    // Half the step is an integer, so the decimal fraction can not change the result.
    if (fixed_shift > 0) {
        magnitude = (int_part + (1ULL << (fixed_shift - 1))) >> fixed_shift;
        *raw = negative ? -(s64)magnitude : (s64)magnitude;
        return 0;
    }

    // Binary digits of the decimal fraction, with one extra bit for rounding: doubling the
    // decimal fraction shifts the next bit out to the integer part.
    for (i = 0; i <= frac_bits; i++) {
        carry = 0;
        for (j = num_digits; j-- > 0;) {
            digits[j] = digits[j] * 2 + carry;
            carry = digits[j] >= 10;
            if (carry)
                digits[j] -= 10;
        }
        bits = bits * 2 + carry;
    }
    bits = (bits + 1) >> 1;

    if (int_part >= (1ULL << (62 - frac_bits)))
        return -ERANGE;
    magnitude = (int_part << frac_bits) + bits;
    *raw = negative ? -(s64)magnitude : (s64)magnitude;

    return 0;
}

// Unused if no attribute is readable. Same for 'hdlr_store' if no attribute is writeable.
static ssize_t __maybe_unused hdlr_show(struct device *dev, struct device_attribute *attr,
                    char *buf)
{
    struct hdlr_priv *priv = dev_get_drvdata(dev);
    const struct hdlr_attribute *a = to_hdlr_attribute(attr);
    ssize_t len = 0;
    s64 field_value;
    u32 value;
    u32 i;

    switch (a->kind) {
    case HDLR_KIND_CONSTANT:
        return sysfs_emit(buf, "%s\\n", a->text);
    case HDLR_KIND_ENUM_AVAILABLE:
        for (i = 0; i < a->num_enum_names; i++)
            len += sysfs_emit_at(buf, len, "%s%s", i ? " " : "", a->enum_names[i]);
        return len + sysfs_emit_at(buf, len, "\\n");
    default:
        break;
    }

    mutex_lock(&priv->lock);
    value = ioread32(priv->base + 4 * a->reg_index);
    mutex_unlock(&priv->lock);

    if (a->kind == HDLR_KIND_REGISTER)
        return sysfs_emit(buf, "0x%08x\\n", value);

    value = (value & a->mask) >> a->shift;
    field_value = a->is_signed ? (s64)sign_extend32(value, a->width - 1) : (s64)value;

    if (a->kind == HDLR_KIND_FIXED)
        return hdlr_emit_fixed(buf, field_value, a->fixed_shift);

    // Hardware may return a value that is not an element of the enumeration.
    if (a->kind == HDLR_KIND_ENUM && field_value < a->num_enum_names)
        return sysfs_emit(buf, "%s\\n", a->enum_names[field_value]);

    return sysfs_emit(buf, "%lld\\n", field_value);
}

// Convert the written string to a field value, with range check.
static int hdlr_parse_field(const struct hdlr_attribute *a, const char *buf, s64 *field_value)
{
    int ret;
    u32 i;

    switch (a->kind) {
    case HDLR_KIND_ENUM:
        for (i = 0; i < a->num_enum_names; i++) {
            if (sysfs_streq(buf, a->enum_names[i])) {
                *field_value = i;
                return 0;
            }
        }
        return -EINVAL;
    case HDLR_KIND_FIXED:
        ret = hdlr_parse_fixed(buf, a->fixed_shift, field_value);
        break;
    default:
        ret = kstrtos64(buf, 0, field_value);
        break;
    }

    if (ret)
        return ret;
    if (*field_value < a->min_value || *field_value > a->max_value)
        return -ERANGE;

    return 0;
}

static ssize_t __maybe_unused hdlr_store(struct device *dev, struct device_attribute *attr,
                     const char *buf, size_t count)
{
    struct hdlr_priv *priv = dev_get_drvdata(dev);
    const struct hdlr_attribute *a = to_hdlr_attribute(attr);
    void __iomem *addr = priv->base + 4 * a->reg_index;
    s64 field_value = 0;
    u32 value = 0;
    u32 base;
    int ret;

    if (a->kind == HDLR_KIND_REGISTER)
        ret = kstrtou32(buf, 0, &value);
    else
        ret = hdlr_parse_field(a, buf, &field_value);
    if (ret)
        return ret;

    mutex_lock(&priv->lock);

    if (a->kind != HDLR_KIND_REGISTER) {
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
"""


# Probe function. HDLR_RET_DECL and HDLR_SETUP_IRQ are replaced by the interrupt setup, if any.
# Only with registers, since the comparison is always false otherwise, which gives a warning.
_SIZE_CHECK_CODE = """\
    if (resource_size(res) < 4 * HDLR_NUM_REGS) {
        dev_err(dev, "register space too small: %pR, need %u bytes\\n", res,
            4 * HDLR_NUM_REGS);
        return -EINVAL;
    }

"""

_PROBE_CODE = """\
static int hdlr_probe(struct platform_device *pdev)
{
    struct device *dev = &pdev->dev;
    struct hdlr_priv *priv;
    struct resource *res;
HDLR_RET_DECL

    priv = devm_kzalloc(dev, sizeof(*priv), GFP_KERNEL);
    if (!priv)
        return -ENOMEM;

    priv->base = devm_platform_get_and_ioremap_resource(pdev, 0, &res);
    if (IS_ERR(priv->base))
        return PTR_ERR(priv->base);

HDLR_SIZE_CHECK    mutex_init(&priv->lock);
    memcpy(priv->shadow, hdlr_defaults, sizeof(priv->shadow));
    platform_set_drvdata(pdev, priv);

HDLR_SETUP_IRQ    return 0;
}
"""
