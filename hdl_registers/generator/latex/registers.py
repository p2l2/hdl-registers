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

from hdl_registers.field.bit import Bit
from hdl_registers.field.bit_vector import BitVector
from hdl_registers.field.enumeration import Enumeration
from hdl_registers.field.integer import Integer
from hdl_registers.register import Register

from .latex_generator_common import LatexGeneratorCommon
from .latex_translator import LatexTranslator

if TYPE_CHECKING:
    from pathlib import Path

    from hdl_registers.field.register_field import RegisterField
    from hdl_registers.register_array import RegisterArray
    from hdl_registers.register_list import RegisterList


class LatexRegisterGenerator(LatexGeneratorCommon):
    r"""
    Generate LaTeX code that documents the registers and their fields.

    Every register gets a heading of its own that holds its address, mode and reset value, its
    description as running text over the full width, and a table of its fields.
    One table per module would have to squeeze the description of every field into a column that is
    a third of the text width, and would leave a large gap wherever a tall row does not fit on
    the page.

    The result is a document fragment without a preamble, so that it can be included with
    ``\input`` at any place in an existing document.
    The only packages needed are ``longtable`` and ``array``.
    """

    __version__ = "1.0.0"

    SHORT_DESCRIPTION = "LaTeX register documentation"

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"{self.name}_registers.tex"

    def __init__(self, register_list: RegisterList, output_folder: Path) -> None:
        super().__init__(register_list=register_list, output_folder=output_folder)

        self._latex_translator = LatexTranslator()

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get LaTeX code that documents every register and every field.
        """
        if not self.register_list.register_objects:
            return ""

        latex = f"{self.get_macro_definitions()}\n"

        for register_object in self.iterate_register_objects():
            if isinstance(register_object, Register):
                latex += self._annotate_register(
                    register=register_object,
                    address=self.to_hex_string(value=register_object.address),
                )
            else:
                latex += self._annotate_register_array(register_array=register_object)

        return latex

    def _annotate_register_array(self, register_array: RegisterArray) -> str:
        name = self._latex_translator.escape_name(text=register_array.name)
        description = self._latex_translator.translate(text=register_array.description)
        label = self.to_label(kind="reg", name=register_array.name)

        latex = f"""\
\\hdlregisterarrayheading{{{name}}}{{register array, repeated {register_array.length} times, \
iterator $i \\in [0, {register_array.length - 1}]$}}
\\hdlregisterlabel{{{label}}}
{description}
"""

        address_increment = self.to_hex_string(value=4 * len(register_array.registers))
        for register in register_array.registers:
            register_address = self.to_hex_string(
                value=4 * (register_array.base_index + register.index)
            )
            latex += self._annotate_register(
                register=register,
                address=f"{register_address}$+i\\cdot${address_increment}",
                register_array=register_array,
            )

        return latex

    def _annotate_register(
        self,
        register: Register,
        address: str,
        register_array: RegisterArray | None = None,
    ) -> str:
        qualified_name = (
            f"{register_array.name}[i].{register.name}" if register_array else register.name
        )
        name = self._latex_translator.escape_name(text=qualified_name)
        mode = self._latex_translator.escape(text=register.mode.shorthand)
        reset_value = self.to_breakable_value(
            prefix="0x",
            digits=self.to_hex_string(
                value=self.register_default_value_uint(register=register), num_nibbles=1
            ).removeprefix("0x"),
        )
        description = self._latex_translator.translate(text=register.description)
        label = self.to_label(
            kind="reg",
            name=f"{register_array.name}-{register.name}" if register_array else register.name,
        )

        latex = f"""\
\\hdlregisterheading{{{name}}}{{address \\texttt{{{address}}}, mode \\texttt{{{mode}}}, \
reset \\texttt{{{reset_value}}}}}
\\hdlregisterlabel{{{label}}}
{description}
"""

        if register.fields:
            latex += self._annotate_fields(register=register, register_name=name)

        return latex

    def _annotate_fields(self, register: Register, register_name: str) -> str:
        header = (
            r"\textbf{Bits} & \textbf{Field} & \textbf{Reset} & \textbf{Description} \\"
            "\n"
            r"\hline\hline"
        )

        latex = f"""
{{
\\hdlregistertablesetup
\\begin{{longtable}}{{@{{}}>{{\\raggedright\\arraybackslash}}p{{\\hdlfieldbitswidth}} \
>{{\\raggedright\\arraybackslash}}p{{\\hdlfieldnamewidth}} \
>{{\\raggedright\\arraybackslash}}p{{\\hdlfieldresetwidth}} \
>{{\\raggedright\\arraybackslash}}p{{\\hdlfielddescriptionwidth}}@{{}}}}
{header}
\\endfirsthead
\\multicolumn{{4}}{{@{{}}l}}{{\\hdlfieldtablecontinued{{{register_name}}}}} \\\\
{header}
\\endhead
"""

        for field in register.fields:
            latex += self._annotate_field(field=field)

        latex += """\
\\end{longtable}
}
"""

        return latex

    def _annotate_field(self, field: RegisterField) -> str:
        name = self._latex_translator.escape_name(text=field.name)
        description = self._latex_translator.translate(text=field.description)

        if isinstance(field, Enumeration):
            description += "\n\\hdlregisternote{Can be set to the following values:}\n"
            for element in field.elements:
                element_name = self._latex_translator.escape_name(text=element.name)
                element_description = self._latex_translator.translate(text=element.description)
                description += (
                    f"\\hdlenumerationelement{{{element_name}}}{{{element.value}}}"
                    f"{{{element_description}}}\n"
                )

        if isinstance(field, Integer):
            description += (
                "\n\\hdlregisternote{Valid numeric range: "
                f"[{field.min_value}, {field.max_value}].}}\n"
            )

        return f"""\
{self._field_range(field=field)} & \\hdlfieldname{{{name}}} \
& \\hdlregistervalue{{{self._field_default_value(field=field)}}} & {description} \\\\
\\hline
"""

    @staticmethod
    def _field_range(field: RegisterField) -> str:
        """
        Return the bits that this field occupies in a readable format.
        The way it shall appear in documentation.
        """
        if field.width == 1:
            return str(field.base_index)

        return f"{field.base_index + field.width - 1}:{field.base_index}"

    @classmethod
    def _field_default_value(cls, field: RegisterField) -> str:
        """
        A human-readable string representation of the default value.
        """
        if isinstance(field, (Bit, BitVector)):
            return cls.to_breakable_value(prefix="0b", digits=field.default_value)

        if isinstance(field, Enumeration):
            return LatexTranslator.escape_name(text=field.default_value.name)

        if isinstance(field, Integer):
            return str(field.default_value)

        raise ValueError(f"Unknown field: {field}")
