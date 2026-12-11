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
from typing import TYPE_CHECKING, Any

from .sysfs_driver import (
    LinuxGeneratorArgumentsMixin,
    device_tree_compatible,
    linux_driver_name,
)

if TYPE_CHECKING:
    from pathlib import Path

    from hdl_registers.register_list import RegisterList


def _number_of_registers(register_list: RegisterList) -> int:
    if not register_list.register_objects:
        return 0

    return register_list.register_objects[-1].index + 1


class LinuxDeviceTreeGenerator(LinuxGeneratorArgumentsMixin):
    """
    Generate a device tree node (``.dtsi`` file) for the device with the register list,
    that the driver from :class:`.LinuxSysfsDriverGenerator` binds to.

    The node is meant to be included in a bus node, for example in a device tree overlay:

    .. code-block:: none

        &amba {
            /include/ "<name>.dtsi"
        };
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux device tree node"

    COMMENT_START = "//"

    def __init__(  # noqa: D417, PLR0913
        self,
        register_list: RegisterList,
        output_folder: Path,
        *,
        address: int,
        size: int | None = None,
        compatible: str | None = None,
        node_name: str | None = None,
        label: str | None = None,
        address_cells: int = 2,
        size_cells: int = 2,
        properties: dict[str, str] | None = None,
    ) -> None:
        """
        For argument description, please see the super class.

        Arguments:
            address: Base address of the register space of the device on the parent bus.
            size: Size of the register space in bytes.
                If not specified, the size of the register list is used (four bytes per
                register).
            compatible: Device tree ``compatible`` string, must be the same as for the driver.
                If not specified, ``hdl-registers,<register list name>`` is used.
            node_name: Name of the node, without unit address.
                If not specified, the register list name with dashes instead of underscores.
            label: Label of the node.
                If not specified, the register list name.
            address_cells: ``#address-cells`` of the parent bus.
            size_cells: ``#size-cells`` of the parent bus.
            properties: Additional properties of the node, name mapped to value, e.g.
                ``{"clocks": "<&zynqmp_clk 71>", "interrupts": "<0 89 1>"}``.
                Use an empty value for properties without value.
        """
        super().__init__(register_list=register_list, output_folder=output_folder)

        self.compatible = device_tree_compatible(
            register_list_name=self.name, compatible=compatible
        )
        self.address = address
        self.size = max(4, 4 * _number_of_registers(register_list)) if size is None else size
        self.node_name = self.name.replace("_", "-") if node_name is None else node_name
        self.label = self.name if label is None else label
        self.address_cells = address_cells
        self.size_cells = size_cells
        self.properties = {} if properties is None else properties

        if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9,._+\-]*", self.node_name):
            raise ValueError(f'Invalid device tree node name: "{self.node_name}".')

        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", self.label):
            raise ValueError(f'Invalid device tree label: "{self.label}".')

        for name in self.properties:
            if not re.fullmatch(r"[a-zA-Z0-9,._+?#\-]{1,31}", name):
                raise ValueError(f'Invalid device tree property name: "{name}".')
            if name in ["compatible", "reg"]:
                raise ValueError(
                    f'Property "{name}" is set by the generator, use the argument instead.'
                )

        self._address_cells = _to_cells(value=self.address, num_cells=address_cells, what="Address")
        self._size_cells = _to_cells(value=self.size, num_cells=size_cells, what="Size")

        if self.address % 4 != 0:
            raise ValueError(f"Address must be a multiple of four, got 0x{self.address:x}.")

        if self.size < 4 * _number_of_registers(register_list):
            raise ValueError(
                f"Size {self.size} is too small for the {_number_of_registers(register_list)} "
                f'registers of register list "{self.name}".'
            )

    @property
    def generator_arguments(self) -> tuple[Any, ...]:
        """
        All constructor arguments that affect the generated code.
        """
        return (
            self.compatible,
            self.address,
            self.size,
            self.node_name,
            self.label,
            self.address_cells,
            self.size_cells,
            list(self.properties.items()),
        )

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"{self.name}.dtsi"

    @property
    def header(self) -> str:
        """
        License identifier on the first line, as is common for device tree sources.
        """
        return f"// SPDX-License-Identifier: (GPL-2.0-only OR MIT)\n{super().header}"

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get the device tree node.
        """
        reg = " ".join(f"0x{cell:x}" for cell in self._address_cells + self._size_cells)

        properties = ""
        for name, value in self.properties.items():
            properties += f"\t{name};\n" if value == "" else f"\t{name} = {value};\n"

        driver = linux_driver_name(register_list_name=self.name)

        return f"""\
// Device node for the '{self.name}' register list, used by the Linux driver '{driver}'.
// The parent bus must have #address-cells = <{self.address_cells}> and \
#size-cells = <{self.size_cells}>.

{self.label}: {self.node_name}@{self.address:x} {{
\tcompatible = "{self.compatible}";
\treg = <{reg}>;
{properties}}};
"""


def _to_cells(value: int, num_cells: int, what: str) -> list[int]:
    if num_cells not in (1, 2):
        raise ValueError(f"{what} cells must be 1 or 2, got {num_cells}.")

    if not 0 <= value < 2 ** (32 * num_cells):
        raise ValueError(f"{what} 0x{value:x} does not fit in {num_cells} cell(s).")

    return [(value >> (32 * index)) & 0xFFFFFFFF for index in reversed(range(num_cells))]


# Properties that are always part of the generated binding.
_BINDING_PROPERTIES = ["compatible", "reg", "clocks", "interrupts"]


class LinuxDeviceTreeBindingGenerator(LinuxGeneratorArgumentsMixin):
    """
    Generate a device tree binding (``<compatible>.yaml``) in the
    `dt-schema <https://github.com/devicetree-org/dt-schema>`_ format, for the device that the
    driver from :class:`.LinuxSysfsDriverGenerator` binds to.

    Can be checked with ``dt-doc-validate`` and ``dt-validate`` from dt-schema.
    """

    __version__ = "0.1.0"

    SHORT_DESCRIPTION = "Linux device tree binding"

    COMMENT_START = "#"

    def __init__(  # noqa: D417
        self,
        register_list: RegisterList,
        output_folder: Path,
        maintainers: list[str],
        compatible: str | None = None,
        directory: str = "misc",
        properties: list[str] | None = None,
    ) -> None:
        """
        For argument description, please see the super class.

        Arguments:
            maintainers: Maintainers of the binding, e.g. ``["Jane Doe <jane@example.com>"]``.
            compatible: Device tree ``compatible`` string, must be the same as for the driver.
                If not specified, ``hdl-registers,<register list name>`` is used.
            directory: Directory of the binding below ``Documentation/devicetree/bindings``.
                Used in the ``$id`` of the schema.
            properties: Names of additional standard properties that the node may have, e.g.
                ``["clock-names", "power-domains"]``.
                Should list all properties given to :class:`.LinuxDeviceTreeGenerator` other
                than ``compatible``, ``reg``, ``clocks`` and ``interrupts``, since the binding
                does not allow any other properties.
                Vendor-specific properties (with a comma in the name) need a full schema with
                type and description, and can not be specified here.
        """
        super().__init__(register_list=register_list, output_folder=output_folder)

        if not maintainers:
            raise ValueError("At least one maintainer must be specified.")

        self.maintainers = maintainers
        self.compatible = device_tree_compatible(
            register_list_name=self.name, compatible=compatible
        )
        self.directory = directory
        self.properties = [] if properties is None else list(properties)

        for name in self.properties:
            if not re.fullmatch(r"[a-zA-Z0-9._+?#\-]{1,31}", name):
                raise ValueError(f'Invalid device tree binding property name: "{name}".')
            if name in _BINDING_PROPERTIES:
                raise ValueError(f'Property "{name}" is already part of the binding.')
            if self.properties.count(name) > 1:
                raise ValueError(f'Duplicate device tree binding property name: "{name}".')

    @property
    def generator_arguments(self) -> tuple[Any, ...]:
        """
        All constructor arguments that affect the generated code.
        """
        return (self.maintainers, self.compatible, self.directory, self.properties)

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        The file name must match the ``compatible`` string, as required by the kernel.
        """
        return self.output_folder / f"{self.compatible}.yaml"

    @property
    def header(self) -> str:
        """
        License identifier on the first line, as required for kernel bindings.
        """
        return f"# SPDX-License-Identifier: (GPL-2.0-only OR BSD-2-Clause)\n{super().header}"

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get the device tree binding.
        """
        maintainers = "".join(f"  - {maintainer}\n" for maintainer in self.maintainers)
        driver = linux_driver_name(register_list_name=self.name)
        size = max(4, 4 * _number_of_registers(self.register_list))
        # Allowed without constraints. The schemas of standard properties come from dt-schema.
        # Quoted, since a name like '#interrupt-cells' would otherwise be a YAML comment.
        properties = "".join(f'\n  "{name}": true\n' for name in self.properties)

        return f"""\
%YAML 1.2
---
$id: http://devicetree.org/schemas/{self.directory}/{self.compatible}.yaml#
$schema: http://devicetree.org/meta-schemas/core.yaml#

title: {self.name} register interface

maintainers:
{maintainers}
description:
  FPGA IP core with the register interface '{self.name}', generated by hdl-registers.
  All registers, fields and constants are available in sysfs via the driver '{driver}'.

properties:
  compatible:
    const: {self.compatible}

  reg:
    maxItems: 1

  clocks:
    maxItems: 1

  interrupts:
    maxItems: 1
    description:
      Optional. Wakes up poll() on the sysfs attributes that the driver notifies.
{properties}
required:
  - compatible
  - reg

additionalProperties: false

examples:
  - |
    {self.name.replace("_", "-")}@a0000000 {{
        compatible = "{self.compatible}";
        reg = <0xa0000000 0x{size:x}>;
    }};
"""
