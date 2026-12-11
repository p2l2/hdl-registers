# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

import pytest
from tsfpga.system_utils import read_file

from hdl_registers.field.numerical_interpretation import SignedFixedPoint, UnsignedFixedPoint
from hdl_registers.generator.linux.sysfs_abi import LinuxSysfsAbiGenerator, _decimal
from hdl_registers.register_list import RegisterList
from hdl_registers.register_modes import REGISTER_MODES


@pytest.fixture
def register_list():
    register_list = RegisterList(name="apa")

    conf = register_list.append_register(
        name="conf", mode=REGISTER_MODES["r_w"], description="Configuration."
    )
    conf.append_bit_vector(
        name="gain",
        description="Gain of the filter.\nSecond line.",
        width=8,
        default_value=0.0,
        numerical_interpretation=SignedFixedPoint(max_bit_index=3, min_bit_index=-4),
    )
    conf.append_enumeration(
        name="mode", description="", elements={"slow": "", "fast": ""}, default_value="slow"
    )

    command = register_list.append_register(
        name="command", mode=REGISTER_MODES["wpulse"], description=""
    )
    command.append_bit(name="start", description="Start.", default_value="0")

    status = register_list.append_register(name="status", mode=REGISTER_MODES["r"], description="")
    status.append_bit_vector(
        name="level",
        description="",
        width=4,
        default_value=0.0,
        numerical_interpretation=UnsignedFixedPoint(max_bit_index=1, min_bit_index=-2),
    )

    register_list.add_constant(name="answer", value=42, description="The answer.")

    return register_list


def get_abi(register_list, tmp_path, **kwargs):
    generator = LinuxSysfsAbiGenerator(
        register_list,
        tmp_path,
        contact="Jane Doe <jane@example.com>",
        date="December 2026",
        **kwargs,
    )
    assert generator.output_file == tmp_path / "sysfs-driver-apa_sysfs"

    return read_file(generator.create())


def test_register_and_field_entries(register_list, tmp_path):
    abi = get_abi(register_list, tmp_path, kernel_version="6.8")

    assert (
        """
What:\t\t/sys/bus/platform/devices/<device>/regs/conf
Date:\t\tDecember 2026
KernelVersion:\t6.8
Contact:\tJane Doe <jane@example.com>
Description:
\t\t(RW) Register 'conf' (mode 'r_w'),
\t\traw value, read as hexadecimal, e.g. "0x0000002a".
\t\tWritten values: decimal, hexadecimal with prefix "0x" or octal with prefix "0".

\t\tConfiguration.
"""
        in abi
    )

    assert (
        """
Description:
\t\t(RW) Field 'conf_gain' of register 'conf',
\t\tdecimal fixed-point number, -8.0 to 7.9375, resolution 0.0625.
\t\tWritten values are rounded to the nearest representable value.

\t\tGain of the filter.
\t\tSecond line.
"""
        in abi
    )

    assert "\t\t(RW) Field 'conf_mode' of register 'conf',\n\t\tone of: slow, fast.\n" in abi
    assert "/regs/conf_mode_available\n" in abi
    assert "\t\t(RO) Space-separated list of the element names.\n" in abi


def test_write_and_read_only_entries(register_list, tmp_path):
    abi = get_abi(register_list, tmp_path)

    assert "KernelVersion" not in abi
    assert (
        """
\t\t(WO) Field 'command_start' of register 'command',
\t\tdecimal integer, 0 to 1.
\t\tWritten values: decimal, hexadecimal with prefix "0x" or octal with prefix "0".
\t\tThe other fields of the register are written with their default value.

\t\tStart.
"""
        in abi
    )

    # No rounding note for read-only fixed-point fields.
    assert (
        """
\t\t(RO) Field 'status_level' of register 'status',
\t\tdecimal fixed-point number, 0.0 to 3.75, resolution 0.25.

What:"""
        in abi
    )


def test_constant_entry(register_list, tmp_path):
    abi = get_abi(register_list, tmp_path, device_path="/sys/devices/platform/apa")

    assert (
        """
What:\t\t/sys/devices/platform/apa/constants/answer
Date:\t\tDecember 2026
Contact:\tJane Doe <jane@example.com>
Description:
\t\t(RO) Constant 'answer', value: 42

\t\tThe answer.
"""
        in abi
    )


def test_multi_line_string_constant_is_indented(tmp_path):
    register_list = RegisterList(name="apa")
    register_list.add_constant(name="text", value="line one\nWhat: bogus", description="")

    abi = get_abi(register_list, tmp_path)

    assert "\t\t(RO) Constant 'text', value: line one\n\t\tWhat: bogus\n" in abi
    assert "\nWhat: bogus" not in abi


def test_create_if_needed_detects_changed_generator_arguments(register_list, tmp_path):
    def create_if_needed(**kwargs):
        return LinuxSysfsAbiGenerator(
            register_list, tmp_path, contact="Jane Doe <jane@example.com>", **kwargs
        ).create_if_needed()[0]

    assert create_if_needed(date="December 2026")
    assert not create_if_needed(date="December 2026")
    assert create_if_needed(date="January 2027")
    assert create_if_needed(date="January 2027", interrupt_notify=["conf_mode"])


def test_interrupt_notify(register_list, tmp_path):
    abi = get_abi(register_list, tmp_path, interrupt_notify=["status_level"])

    assert (
        "\t\tdecimal fixed-point number, 0.0 to 3.75, resolution 0.25.\n"
        "\t\tSupports poll(): notified on interrupt of the device.\n"
    ) in abi


def test_interrupt_notify_does_not_apply_to_constant_with_same_name(tmp_path):
    register_list = RegisterList(name="apa")
    status = register_list.append_register(name="status", mode=REGISTER_MODES["r"], description="")
    status.append_bit(name="done", description="", default_value="0")
    register_list.add_constant(name="status_done", value=1, description="")

    abi = get_abi(register_list, tmp_path, interrupt_notify=["status_done"])

    assert abi.count("Supports poll()") == 1
    assert "/constants/status_done\n" in abi


@pytest.mark.parametrize(
    ("raw", "fixed_shift", "expected"),
    [
        (0, -4, "0.0"),
        (-128, -8, "-0.5"),
        (1, -16, "0.0000152587890625"),
        (5, 2, "20"),
        (-3, 0, "-3"),
    ],
)
def test_decimal(raw, fixed_shift, expected):
    assert _decimal(raw, fixed_shift) == expected
