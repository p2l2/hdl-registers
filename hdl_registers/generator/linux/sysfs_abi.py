# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from __future__ import annotations

from fractions import Fraction
from typing import TYPE_CHECKING, Any

from hdl_registers.generator.register_code_generator import RegisterCodeGenerator

from .sysfs_driver import LinuxSysfsDriverGenerator

if TYPE_CHECKING:
    from pathlib import Path

    from hdl_registers.register_list import RegisterList

    from .sysfs_driver import _SysfsAttribute


class LinuxSysfsAbiGenerator(LinuxSysfsDriverGenerator):
    """
    Generate the sysfs ABI documentation of the driver from :class:`.LinuxSysfsDriverGenerator`,
    in the format of the kernel's ``Documentation/ABI`` files.
    Contains one entry per attribute, with the access, value format, limits and the
    description from the register list.

    Must be given the same ``interrupt_notify`` argument as the driver generator.
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux sysfs ABI documentation"

    COMMENT_START = "#"

    def __init__(  # noqa: D417, PLR0913
        self,
        register_list: RegisterList,
        output_folder: Path,
        *,
        contact: str,
        date: str,
        kernel_version: str | None = None,
        interrupt_notify: list[str] | None = None,
        device_path: str = "/sys/bus/platform/devices/<device>",
    ) -> None:
        """
        For argument description, please see the super class.

        Arguments:
            contact: Contact for the ABI, e.g. ``"Jane Doe <jane@example.com>"``.
            date: Date when the ABI was introduced, e.g. ``"December 2026"``.
            kernel_version: Kernel version the ABI was introduced in. Omitted if not specified.
            interrupt_notify: Attributes that are notified on interrupt, see
                :class:`.LinuxSysfsDriverGenerator`.
            device_path: sysfs path of the device.
        """
        super().__init__(
            register_list=register_list,
            output_folder=output_folder,
            interrupt_notify=interrupt_notify,
        )

        self.contact = contact
        self.date = date
        self.kernel_version = kernel_version
        self.device_path = device_path

    @property
    def generator_arguments(self) -> tuple[Any, ...]:
        """
        All constructor arguments that affect the generated code.
        """
        return (
            *super().generator_arguments,
            self.contact,
            self.date,
            self.kernel_version,
            self.device_path,
        )

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"sysfs-driver-{self.driver_name}"

    @property
    def header(self) -> str:
        """
        No license identifier, unlike the driver.
        """
        return RegisterCodeGenerator.header.fget(self)  # type: ignore[attr-defined]

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get the ABI documentation.
        """
        attributes, constants = self.get_attributes()

        entries = [self._entry(directory="regs", attribute=attribute) for attribute in attributes]
        entries += [
            self._entry(directory="constants", attribute=constant) for constant in constants
        ]

        return "\n".join(entries)

    def _entry(self, directory: str, attribute: _SysfsAttribute) -> str:
        if attribute.can_read and attribute.can_write:
            access = "RW"
        elif attribute.can_write:
            access = "WO"
        else:
            access = "RO"

        lines = [
            f"({access}) {line}" if index == 0 else line
            for index, line in enumerate(self._description(attribute=attribute))
        ]
        description = "".join(f"\t\t{line}\n" if line else "\n" for line in lines)

        kernel_version = (
            "" if self.kernel_version is None else f"KernelVersion:\t{self.kernel_version}\n"
        )

        return f"""\
What:\t\t{self.device_path}/{directory}/{attribute.name}
Date:\t\t{self.date}
{kernel_version}Contact:\t{self.contact}
Description:
{description}"""

    def _description(self, attribute: _SysfsAttribute) -> list[str]:
        lines = [
            *_format(attribute=attribute),
            *_integer_input(attribute=attribute),
            *_write_behavior(attribute=attribute),
        ]

        if attribute.kind != "HDLR_KIND_CONSTANT" and attribute.name in self.interrupt_notify:
            lines.append("Supports poll(): notified on interrupt of the device.")

        doc = attribute.doc.strip()
        if doc:
            lines += ["", *doc.splitlines()]

        return lines


def _integer_input(attribute: _SysfsAttribute) -> list[str]:
    # Integers are parsed with 'kstrto*(..., base=0, ...)' in the driver.
    if attribute.can_write and attribute.kind in ["HDLR_KIND_REGISTER", "HDLR_KIND_INTEGER"]:
        return ['Written values: decimal, hexadecimal with prefix "0x" or octal with prefix "0".']
    return []


def _format(attribute: _SysfsAttribute) -> list[str]:
    field = attribute.field

    if attribute.kind == "HDLR_KIND_CONSTANT":
        # The value of a string constant may span multiple lines, each of which must be indented.
        return f"Constant '{attribute.name}', value: {attribute.value}".splitlines()

    if attribute.kind == "HDLR_KIND_REGISTER":
        return [
            f"Register '{attribute.name}' (mode '{attribute.mode}'),",
            'raw value, read as hexadecimal, e.g. "0x0000002a".',
        ]

    if field is None:
        raise ValueError(f"Field attribute without field info: {attribute.name}")
    field_of = f"Field '{attribute.name}' of register '{attribute.register_name}'"

    if attribute.kind == "HDLR_KIND_INTEGER":
        return [f"{field_of},", f"decimal integer, {field.min_value} to {field.max_value}."]

    if attribute.kind == "HDLR_KIND_FIXED":
        minimum = _decimal(field.min_value, field.fixed_shift)
        maximum = _decimal(field.max_value, field.fixed_shift)
        resolution = _decimal(1, field.fixed_shift)
        lines = [
            f"{field_of},",
            f"decimal fixed-point number, {minimum} to {maximum}, resolution {resolution}.",
        ]
        if attribute.can_write:
            lines.append("Written values are rounded to the nearest representable value.")
        return lines

    if attribute.kind == "HDLR_KIND_ENUM":
        return [f"{field_of},", f"one of: {', '.join(field.enum_names)}."]

    if attribute.kind == "HDLR_KIND_ENUM_AVAILABLE":
        return ["Space-separated list of the element names."]

    raise ValueError(f"Unknown attribute kind: {attribute.kind}")


def _write_behavior(attribute: _SysfsAttribute) -> list[str]:
    if not attribute.can_write or attribute.kind == "HDLR_KIND_REGISTER":
        return []

    if attribute.write_base == "HDLR_BASE_SHADOW":
        return ["The other fields of the register keep the value last written via the driver."]

    if attribute.write_base == "HDLR_BASE_DEFAULT":
        return ["The other fields of the register are written with their default value."]

    return []


def _decimal(raw: int, fixed_shift: int) -> str:
    """
    Exact decimal representation of 'raw * 2**fixed_shift', like the driver prints it:
    Plain integer if 'fixed_shift' is non-negative, otherwise with at least one fraction digit.
    """
    if fixed_shift >= 0:
        return str(raw * 2**fixed_shift)

    value = Fraction(raw) * Fraction(2) ** fixed_shift
    sign = "-" if value < 0 else ""
    value = abs(value)

    integer = value.numerator // value.denominator
    fraction = value - integer
    digits = ""
    while fraction:
        fraction *= 10
        digit = fraction.numerator // fraction.denominator
        digits += str(digit)
        fraction -= digit

    return f"{sign}{integer}.{digits or '0'}"
