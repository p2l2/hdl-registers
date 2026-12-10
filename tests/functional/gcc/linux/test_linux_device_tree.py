# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

# Functional test of the code from 'LinuxDeviceTreeGenerator': the generated node is included in
# a device tree and in a device tree overlay, which are compiled with the device tree compiler.
# Any warning from the compiler fails the test.

import shutil
import subprocess

import pytest
from tsfpga.system_utils import create_file

from hdl_registers.generator.linux.device_tree import LinuxDeviceTreeGenerator
from hdl_registers.register_list import RegisterList
from hdl_registers.register_modes import REGISTER_MODES

pytestmark = pytest.mark.skipif(shutil.which("dtc") is None, reason="dtc not available")

DEVICE_TREE = """\
/dts-v1/;

/ {
    #address-cells = <2>;
    #size-cells = <2>;
    model = "test";
    compatible = "test,board";

    intc: interrupt-controller {
        compatible = "test,intc";
        interrupt-controller;
        #interrupt-cells = <3>;
    };

    bus {
        compatible = "simple-bus";
        #address-cells = <2>;
        #size-cells = <2>;
        ranges;

        /include/ "my_core.dtsi"
    };
};
"""

OVERLAY = """\
/dts-v1/;
/plugin/;

&amba {
    // Same values as in the base device tree. Lets dtc check the node.
    #address-cells = <2>;
    #size-cells = <2>;

    /include/ "my_core.dtsi"
};
"""


def dtc(*args, cwd):
    # 'run_command' would not catch warnings, which are printed to stderr only.
    result = subprocess.run(  # noqa: S603
        ["dtc", *args],  # noqa: S607
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stderr == "", result.stderr

    return result.stdout


@pytest.fixture
def node(tmp_path):
    register_list = RegisterList(name="my_core")
    for name in ["conf", "status"]:
        register_list.append_register(name=name, mode=REGISTER_MODES["r_w"], description="")

    LinuxDeviceTreeGenerator(
        register_list,
        tmp_path,
        address=0x4_A000_0000,
        properties={"interrupt-parent": "<&intc>", "interrupts": "<0 89 1>"},
    ).create()


def test_node_in_device_tree(tmp_path, node):  # noqa: ARG001
    create_file(tmp_path / "test.dts", DEVICE_TREE)
    dtc("-I", "dts", "-O", "dtb", "-o", "test.dtb", "test.dts", cwd=tmp_path)

    # Decompile to check the values.
    decompiled = dtc("-I", "dtb", "-O", "dts", "test.dtb", cwd=tmp_path)
    assert "my-core@4a0000000 {" in decompiled
    assert 'compatible = "hdl-registers,my_core";' in decompiled
    assert "reg = <0x04 0xa0000000 0x00 0x08>;" in decompiled
    assert "interrupts = <0x00 0x59 0x01>;" in decompiled


def test_node_in_device_tree_overlay(tmp_path, node):  # noqa: ARG001
    create_file(tmp_path / "test.dtso", OVERLAY)
    dtc("-@", "-I", "dts", "-O", "dtb", "-o", "test.dtbo", "test.dtso", cwd=tmp_path)

    # The phandle of the interrupt parent is resolved only when the overlay is applied.
    decompiled = dtc(
        "-W", "no-interrupts_property", "-I", "dtb", "-O", "dts", "test.dtbo", cwd=tmp_path
    )
    assert "my-core@4a0000000 {" in decompiled
    assert "target = <0xffffffff>;" in decompiled
