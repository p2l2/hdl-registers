# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

# Some limited unit tests that check the generated code.
# Note that the generated driver is also functionally tested in the
# file 'test_linux_sysfs_driver.py'.

import pytest
from tsfpga.system_utils import read_file

from hdl_registers.generator.linux.makefile import LinuxSysfsMakefileGenerator
from hdl_registers.generator.linux.sysfs_driver import LinuxSysfsDriverGenerator
from hdl_registers.register_list import RegisterList
from hdl_registers.register_modes import REGISTER_MODES


@pytest.fixture
def register_list():
    register_list = RegisterList(name="apa")
    register = register_list.append_register(
        name="conf", mode=REGISTER_MODES["r_w"], description=""
    )
    register.append_bit(name="enable", description="", default_value="1")
    return register_list


def test_file_names(register_list, tmp_path):
    assert (
        LinuxSysfsDriverGenerator(register_list, tmp_path).output_file == tmp_path / "apa_sysfs.c"
    )
    assert LinuxSysfsMakefileGenerator(register_list, tmp_path).output_file == tmp_path / "Makefile"


def test_spdx_license_identifier_is_on_first_line(register_list, tmp_path):
    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())
    assert code.startswith("// SPDX-License-Identifier: GPL-2.0\n")


def test_kernel_coding_style_tab_indentation(register_list, tmp_path):
    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert "\n\t.probe = hdlr_probe,\n" in code
    assert "\n\t\tif (ret)\n" in code
    for line in code.split("\n"):
        assert not line.startswith("    "), line


def test_default_compatible_string(register_list, tmp_path):
    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())
    assert '{ .compatible = "hdl-registers,apa" },' in code


def test_custom_compatible_string(register_list, tmp_path):
    code = read_file(
        LinuxSysfsDriverGenerator(register_list, tmp_path, compatible="p2l2,apa-1.0").create()
    )
    assert '{ .compatible = "p2l2,apa-1.0" },' in code


@pytest.mark.parametrize("compatible", ["", 'apa"', "apa hest", ",apa"])
def test_invalid_compatible_string_should_raise_exception(register_list, tmp_path, compatible):
    with pytest.raises(ValueError, match="Invalid device tree compatible string"):
        LinuxSysfsDriverGenerator(register_list, tmp_path, compatible=compatible)


def test_default_values_of_writeable_registers(tmp_path):
    register_list = RegisterList(name="apa")
    for mode in ["r", "r_w", "w"]:
        register = register_list.append_register(
            name=f"reg_{mode}", mode=REGISTER_MODES[mode], description=""
        )
        register.append_bit(name="a", description="", default_value="1")

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    # Read-only register (index 0) is not listed.
    assert "\t[0] =" not in code
    assert "\t[1] = 0x00000001,\n" in code
    assert "\t[2] = 0x00000001,\n" in code


def test_flattened_array_name_clash_should_raise_exception(tmp_path):
    register_list = RegisterList(name="apa")
    register_list.append_register(name="hest_0_zebra", mode=REGISTER_MODES["r"], description="")
    register_array = register_list.append_register_array(name="hest", length=2, description="")
    register_array.append_register(name="zebra", mode=REGISTER_MODES["r"], description="")

    with pytest.raises(ValueError, match='Duplicate sysfs attribute name "hest_0_zebra"'):
        LinuxSysfsDriverGenerator(register_list, tmp_path).create()


def test_create_if_needed_detects_unchanged_register_list(register_list, tmp_path):
    generator = LinuxSysfsDriverGenerator(register_list, tmp_path)
    assert generator.create_if_needed()[0]
    assert not generator.create_if_needed()[0]

    register_list.append_register(name="status", mode=REGISTER_MODES["r"], description="")
    assert generator.create_if_needed()[0]


def test_makefile(register_list, tmp_path):
    code = read_file(LinuxSysfsMakefileGenerator(register_list, tmp_path).create())

    assert "\nobj-m += apa_sysfs.o\n" in code
    assert "\n\t$(MAKE) -C $(KDIR) M=$(CURDIR) modules\n" in code
