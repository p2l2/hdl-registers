# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

import sys
from pathlib import Path

from hdl_registers.generator.linux.device_tree import (
    LinuxDeviceTreeBindingGenerator,
    LinuxDeviceTreeGenerator,
)
from hdl_registers.generator.linux.makefile import LinuxSysfsMakefileGenerator
from hdl_registers.generator.linux.sysfs_abi import LinuxSysfsAbiGenerator
from hdl_registers.generator.linux.sysfs_driver import LinuxSysfsDriverGenerator
from hdl_registers.parser.toml import from_toml

THIS_DIR = Path(__file__).parent


def main(output_folder: Path) -> None:
    """
    Create Linux driver artifacts from the TOML example file.
    """
    register_list = from_toml(
        name="example",
        toml_file=THIS_DIR.parent.parent / "user_guide" / "toml" / "toml_format.toml",
    )

    # Attributes that wake up poll() when the interrupt of the device occurs. Optional.
    interrupt_notify = ["status"]

    LinuxSysfsDriverGenerator(
        register_list=register_list,
        output_folder=output_folder,
        interrupt_notify=interrupt_notify,
    ).create()
    LinuxSysfsMakefileGenerator(register_list=register_list, output_folder=output_folder).create()

    LinuxDeviceTreeGenerator(
        register_list=register_list,
        output_folder=output_folder,
        address=0xA000_0000,
        properties={"interrupt-parent": "<&gic>", "interrupts": "<0 89 1>"},
    ).create()
    LinuxDeviceTreeBindingGenerator(
        register_list=register_list,
        output_folder=output_folder,
        maintainers=["Jane Doe <jane.doe@example.com>"],
    ).create()

    LinuxSysfsAbiGenerator(
        register_list=register_list,
        output_folder=output_folder,
        contact="Jane Doe <jane.doe@example.com>",
        date="December 2026",
        interrupt_notify=interrupt_notify,
    ).create()


if __name__ == "__main__":
    main(output_folder=Path(sys.argv[1]))
