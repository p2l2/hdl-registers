# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from hdl_registers.generator.register_code_generator import RegisterCodeGenerator

from .sysfs_driver import linux_driver_name

if TYPE_CHECKING:
    from pathlib import Path


class LinuxSysfsMakefileGenerator(RegisterCodeGenerator):
    """
    Generate a ``Makefile`` for building the kernel module from
    :class:`.LinuxSysfsDriverGenerator` out-of-tree.
    Should be placed in the same folder as the generated driver C file.

    Native build on the target: ``make``.

    Cross build: ``make KDIR=<kernel build dir> ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-``.
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux sysfs driver Makefile"

    COMMENT_START = "#"

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / "Makefile"

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get the complete Makefile.
        """
        module = linux_driver_name(register_list_name=self.name)

        return f"""\
# Out-of-tree build of the '{module}' kernel module.
#
# Native build on the target:
#   make
# Cross build:
#   make KDIR=<kernel build dir> ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-

ifneq ($(KERNELRELEASE),)

obj-m += {module}.o

else

KDIR ?= /lib/modules/$(shell uname -r)/build

all:
\t$(MAKE) -C $(KDIR) M=$(CURDIR) modules

clean:
\t$(MAKE) -C $(KDIR) M=$(CURDIR) clean

.PHONY: all clean

endif
"""
