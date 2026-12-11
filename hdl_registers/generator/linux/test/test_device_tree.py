# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

# Note that the generated device tree node and binding are also checked with the device tree
# compiler in 'test_linux_device_tree.py'.

import pytest
import yaml
from tsfpga.system_utils import read_file

from hdl_registers.generator.linux.device_tree import (
    LinuxDeviceTreeBindingGenerator,
    LinuxDeviceTreeGenerator,
)
from hdl_registers.register_list import RegisterList
from hdl_registers.register_modes import REGISTER_MODES


@pytest.fixture
def register_list():
    register_list = RegisterList(name="my_core")
    for name in ["conf", "status", "data"]:
        register_list.append_register(name=name, mode=REGISTER_MODES["r_w"], description="")
    return register_list


def test_node_defaults(register_list, tmp_path):
    generator = LinuxDeviceTreeGenerator(register_list, tmp_path, address=0xA000_0000)
    assert generator.output_file == tmp_path / "my_core.dtsi"

    code = read_file(generator.create())
    assert code.startswith("// SPDX-License-Identifier: (GPL-2.0-only OR MIT)\n")
    assert (
        "\nmy_core: my-core@a0000000 {\n"
        '\tcompatible = "hdl-registers,my_core";\n'
        "\treg = <0x0 0xa0000000 0x0 0xc>;\n"
        "};\n"
    ) in code


def test_node_custom(register_list, tmp_path):
    code = read_file(
        LinuxDeviceTreeGenerator(
            register_list,
            tmp_path,
            address=0x4000_1000,
            size=0x1000,
            compatible="acme,thing-1.0",
            node_name="thing",
            label="thing0",
            address_cells=1,
            size_cells=1,
            properties={"interrupts": "<0 89 1>", "dma-coherent": ""},
        ).create()
    )

    assert (
        "\nthing0: thing@40001000 {\n"
        '\tcompatible = "acme,thing-1.0";\n'
        "\treg = <0x40001000 0x1000>;\n"
        "\tinterrupts = <0 89 1>;\n"
        "\tdma-coherent;\n"
        "};\n"
    ) in code


def test_node_with_64_bit_address(register_list, tmp_path):
    code = read_file(
        LinuxDeviceTreeGenerator(register_list, tmp_path, address=0x4_8000_0000).create()
    )
    assert "\nmy_core: my-core@480000000 {\n" in code
    assert "\treg = <0x4 0x80000000 0x0 0xc>;\n" in code


def test_node_with_long_register_list_name(tmp_path):
    register_list = RegisterList(name="axi_stream_protocol_checker_extended")

    code = read_file(LinuxDeviceTreeGenerator(register_list, tmp_path, address=0).create())
    assert (
        "\naxi_stream_protocol_checker_extended: axi-stream-protocol-checker-extended@0 {\n"
    ) in code


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"address": 0xA000_0002}, "Address must be a multiple of four"),
        ({"address": 2**32, "address_cells": 1}, "Address 0x100000000 does not fit in 1 cell"),
        ({"address": 0, "size": 8}, "Size 8 is too small for the 3 registers"),
        ({"address": 0, "size_cells": 3}, "Size cells must be 1 or 2"),
        ({"address": 0, "node_name": "my_core@0"}, 'Invalid device tree node name: "my_core@0"'),
        ({"address": 0, "label": "my-core"}, 'Invalid device tree label: "my-core"'),
        ({"address": 0, "properties": {"a b": "1"}}, 'Invalid device tree property name: "a b"'),
        ({"address": 0, "properties": {"reg": "<0 4>"}}, 'Property "reg" is set by the generator'),
        (
            {"address": 0, "properties": {"compatible": '"a,b", "c"'}},
            'Property "compatible" is set by the generator',
        ),
        ({"address": 0, "compatible": "a b"}, 'Invalid device tree compatible string: "a b"'),
    ],
)
def test_node_invalid_arguments_should_raise_exception(register_list, tmp_path, kwargs, message):
    with pytest.raises(ValueError, match=message):
        LinuxDeviceTreeGenerator(register_list, tmp_path, **kwargs)


def test_node_create_if_needed_detects_changed_generator_arguments(register_list, tmp_path):
    def create_if_needed(**kwargs):
        return LinuxDeviceTreeGenerator(register_list, tmp_path, **kwargs).create_if_needed()

    assert create_if_needed(address=0xA0000000)[0]
    assert not create_if_needed(address=0xA0000000)[0]

    created, output_file = create_if_needed(address=0xB0000000)
    assert created
    assert "@b0000000 {" in read_file(output_file)

    assert create_if_needed(address=0xB0000000, properties={"interrupts": "<0 89 1>"})[0]


def test_binding_create_if_needed_detects_changed_generator_arguments(register_list, tmp_path):
    def create_if_needed(maintainers):
        return LinuxDeviceTreeBindingGenerator(
            register_list, tmp_path, maintainers=maintainers
        ).create_if_needed()[0]

    assert create_if_needed(maintainers=["Jane Doe <jane@example.com>"])
    assert not create_if_needed(maintainers=["Jane Doe <jane@example.com>"])
    assert create_if_needed(maintainers=["John Doe <john@example.com>"])


def test_binding(register_list, tmp_path):
    generator = LinuxDeviceTreeBindingGenerator(
        register_list,
        tmp_path,
        maintainers=["Jane Doe <jane@example.com>"],
        compatible="acme,my-core",
    )
    assert generator.output_file == tmp_path / "acme,my-core.yaml"

    code = read_file(generator.create())
    assert code.startswith("# SPDX-License-Identifier: (GPL-2.0-only OR BSD-2-Clause)\n")

    binding = yaml.safe_load(code)
    assert binding["$id"] == "http://devicetree.org/schemas/misc/acme,my-core.yaml#"
    assert binding["maintainers"] == ["Jane Doe <jane@example.com>"]
    assert binding["properties"]["compatible"] == {"const": "acme,my-core"}
    assert binding["required"] == ["compatible", "reg"]
    assert binding["additionalProperties"] is False
    assert 'compatible = "acme,my-core";\n    reg = <0xa0000000 0xc>;' in binding["examples"][0]


def test_binding_with_additional_properties(register_list, tmp_path):
    code = read_file(
        LinuxDeviceTreeBindingGenerator(
            register_list,
            tmp_path,
            maintainers=["Jane Doe <jane@example.com>"],
            properties=["clock-names", "power-domains", "#interrupt-cells"],
        ).create()
    )

    binding = yaml.safe_load(code)
    assert binding["properties"]["clock-names"] is True
    assert binding["properties"]["power-domains"] is True
    assert binding["properties"]["#interrupt-cells"] is True
    assert binding["additionalProperties"] is False


@pytest.mark.parametrize(
    ("properties", "message"),
    [
        (["clocks"], 'Property "clocks" is already part of the binding'),
        (["acme,mode"], 'Invalid device tree binding property name: "acme,mode"'),
        (
            ["clock-names", "clock-names"],
            'Duplicate device tree binding property name: "clock-names"',
        ),
    ],
)
def test_binding_invalid_properties_should_raise_exception(
    register_list, tmp_path, properties, message
):
    with pytest.raises(ValueError, match=message):
        LinuxDeviceTreeBindingGenerator(
            register_list, tmp_path, maintainers=["Jane Doe"], properties=properties
        )


def test_binding_without_maintainers_should_raise_exception(register_list, tmp_path):
    with pytest.raises(ValueError, match="At least one maintainer must be specified"):
        LinuxDeviceTreeBindingGenerator(register_list, tmp_path, maintainers=[])
