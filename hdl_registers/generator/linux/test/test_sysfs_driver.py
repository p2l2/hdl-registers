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

from hdl_registers.field.numerical_interpretation import UnsignedFixedPoint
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
    assert "\n\tif (!priv)\n\t\treturn -ENOMEM;\n" in code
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


def test_create_if_needed_detects_changed_generator_arguments(register_list, tmp_path):
    assert LinuxSysfsDriverGenerator(register_list, tmp_path).create_if_needed()[0]
    assert not LinuxSysfsDriverGenerator(register_list, tmp_path).create_if_needed()[0]

    generator = LinuxSysfsDriverGenerator(register_list, tmp_path, compatible="acme,apa")
    assert generator.create_if_needed()[0]
    assert '"acme,apa"' in read_file(generator.output_file)
    assert not generator.create_if_needed()[0]

    assert LinuxSysfsDriverGenerator(
        register_list, tmp_path, compatible="acme,apa", interrupt_notify=["conf_enable"]
    ).create_if_needed()[0]


def test_makefile(register_list, tmp_path):
    code = read_file(LinuxSysfsMakefileGenerator(register_list, tmp_path).create())

    assert "\nobj-m += apa_sysfs.o\n" in code
    assert "\n\t$(MAKE) -C $(KDIR) M=$(CURDIR) modules\n" in code


def test_constants_are_in_separate_group_with_escaped_strings(tmp_path):
    register_list = RegisterList(name="apa")
    register_list.add_constant(name="text", value='a "b" \\ c\nd\u00b0', description="")
    register_list.add_constant(name="flag", value=False, description="")

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert '\t\t.text = "a \\042b\\042 \\134 c\\012d\\302\\260",\n' in code
    assert '\t\t.text = "0",\n' in code
    assert '\t.name = "constants",\n' in code
    assert "\t&hdlr_constants_group,\n" in code


def test_no_constants_group_without_constants(register_list, tmp_path):
    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())
    assert "constants" not in code


def test_no_regs_group_without_registers(tmp_path):
    register_list = RegisterList(name="apa")
    register_list.add_constant(name="answer", value=42, description="")

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert "hdlr_attributes" not in code
    assert "&hdlr_group," not in code
    assert "resource_size" not in code
    assert "\t&hdlr_constants_group,\n" in code


def test_enumeration_has_available_attribute(tmp_path):
    register_list = RegisterList(name="apa")
    register = register_list.append_register(name="conf", mode=REGISTER_MODES["w"], description="")
    register.append_enumeration(
        name="speed", description="", elements={"slow": "", "fast": ""}, default_value="fast"
    )

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert 'static const char * const hdlr_enum_names_0[] = { "slow", "fast" };\n' in code
    assert '\t\t\t\t.name = "conf_speed",\n\t\t\t\t.mode = 0200,\n' in code
    # Read-only, even though the register is write-only.
    assert '\t\t\t\t.name = "conf_speed_available",\n\t\t\t\t.mode = 0444,\n' in code


def test_enumeration_name_table_is_shared_within_register_array(tmp_path):
    register_list = RegisterList(name="apa")
    register_array = register_list.append_register_array(name="ch", length=3, description="")
    register = register_array.append_register(
        name="conf", mode=REGISTER_MODES["r_w"], description=""
    )
    register.append_enumeration(
        name="speed", description="", elements={"slow": "", "fast": ""}, default_value="fast"
    )

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert code.count("static const char * const hdlr_enum_names_") == 1
    assert code.count(".enum_names = hdlr_enum_names_0,") == 6
    assert '.name = "ch_2_conf_speed_available",' in code


@pytest.mark.parametrize(
    ("max_bit_index", "min_bit_index", "is_supported"),
    [(3, -4, True), (-25, -56, True), (-30, -57, False), (31, 30, True), (32, 31, False)],
)
def test_fixed_point_limits(tmp_path, max_bit_index, min_bit_index, is_supported):
    register_list = RegisterList(name="apa")
    register = register_list.append_register(
        name="conf", mode=REGISTER_MODES["r_w"], description=""
    )
    width = max_bit_index - min_bit_index + 1
    register.append_bit_vector(
        name="value",
        description="",
        width=width,
        default_value="0" * width,
        numerical_interpretation=UnsignedFixedPoint(
            max_bit_index=max_bit_index, min_bit_index=min_bit_index
        ),
    )

    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert ('.name = "conf_value",' in code) == is_supported
    assert '.name = "conf",' in code
    if is_supported:
        assert f"\t\t.fixed_shift = {min_bit_index},\n" in code


def test_makefile_supports_yocto_module_class(register_list, tmp_path):
    code = read_file(LinuxSysfsMakefileGenerator(register_list, tmp_path).create())

    assert "\nKDIR ?= $(KERNEL_SRC)\n" in code
    assert "\nmodules_install:\n\t$(MAKE) -C $(KDIR) M=$(CURDIR) modules_install\n" in code


def test_no_interrupt_code_without_interrupt_notify(register_list, tmp_path):
    code = read_file(LinuxSysfsDriverGenerator(register_list, tmp_path).create())

    assert "interrupt" not in code
    assert "irq" not in code
    assert "hdlr_setup_irq" not in code


def test_interrupt_notify(register_list, tmp_path):
    code = read_file(
        LinuxSysfsDriverGenerator(
            register_list, tmp_path, interrupt_notify=["conf_enable", "conf"]
        ).create()
    )

    assert "#include <linux/interrupt.h>\n" in code
    assert (
        '\tsysfs_notify(&dev->kobj, "regs", "conf_enable");\n'
        '\tsysfs_notify(&dev->kobj, "regs", "conf");\n'
    ) in code
    # Interrupt is requested when the driver data is set up.
    assert "\tplatform_set_drvdata(pdev, priv);\n\n\tret = hdlr_setup_irq(pdev);\n" in code


@pytest.mark.parametrize("name", ["conf_disable", "command"])
def test_interrupt_notify_with_unknown_or_write_only_attribute_should_raise_exception(
    register_list, tmp_path, name
):
    register_list.append_register(name="command", mode=REGISTER_MODES["wpulse"], description="")

    generator = LinuxSysfsDriverGenerator(register_list, tmp_path, interrupt_notify=[name])
    with pytest.raises(
        ValueError, match=f'Interrupt notify attribute "{name}" does not exist or is not readable'
    ):
        generator.create()
