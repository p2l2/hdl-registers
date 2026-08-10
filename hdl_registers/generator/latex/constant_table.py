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

from hdl_registers.constant.bit_vector_constant import UnsignedVectorConstant
from hdl_registers.constant.boolean_constant import BooleanConstant
from hdl_registers.constant.float_constant import FloatConstant
from hdl_registers.constant.integer_constant import IntegerConstant
from hdl_registers.constant.string_constant import StringConstant

from .latex_generator_common import LatexGeneratorCommon
from .latex_translator import LatexTranslator

if TYPE_CHECKING:
    from pathlib import Path

    from hdl_registers.constant.constant import Constant
    from hdl_registers.register_list import RegisterList


class LatexConstantTableGenerator(LatexGeneratorCommon):
    r"""
    Generate LaTeX code with register constant information in a table.

    The result is a ``longtable`` and the macro definitions it needs, but no document preamble.
    Hence it can be included with ``\input`` at any place in an existing document.
    """

    __version__ = "1.0.0"

    SHORT_DESCRIPTION = "LaTeX constant table"

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"{self.name}_constant_table.tex"

    def __init__(self, register_list: RegisterList, output_folder: Path) -> None:
        super().__init__(register_list=register_list, output_folder=output_folder)

        self._latex_translator = LatexTranslator()

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get a LaTeX table with information about the register constants.
        """
        if not self.register_list.constants:
            return ""

        name = self._latex_translator.escape(text=self.name)
        header = (
            r"\textbf{Name} & \textbf{Value} & \textbf{Description} \\"
            "\n"
            r"\hline\hline"
        )

        latex = f"""\
{self.get_macro_definitions()}
{{
\\hdlregistertablesetup
\\begin{{longtable}}{{@{{}}>{{\\raggedright\\arraybackslash}}p{{\\hdlconstantnamewidth}} \
>{{\\raggedright\\arraybackslash}}p{{\\hdlconstantvaluewidth}} \
>{{\\raggedright\\arraybackslash}}p{{\\hdlconstantdescriptionwidth}}@{{}}}}
\\caption{{Constants of the \\texttt{{{name}}} register interface.}}
\\label{{{self.to_label(kind="constants")}}} \\\\
{header}
\\endfirsthead
\\caption[]{{Constants of the \\texttt{{{name}}} register interface (continued).}} \\\\
{header}
\\endhead
"""

        for constant in self.iterate_constants():
            constant_name = self._latex_translator.escape_name(text=constant.name)
            # A vector constant can be very long, and the underscores that separate its digit
            # groups are the only place where it can be broken over more than one line.
            value = self._latex_translator.escape_name(text=self._format_constant_value(constant))
            description = self._latex_translator.translate(text=constant.description)

            latex += (
                f"\\hdlconstantname{{{constant_name}}} & \\hdlregistervalue{{{value}}}"
                f" & {description} \\\\\n\\hline\n"
            )

        latex += """\
\\end{longtable}
}"""

        return latex

    @staticmethod
    def _format_constant_value(constant: Constant) -> str:
        if isinstance(constant, UnsignedVectorConstant):
            return f"{constant.prefix}{constant.value}"

        if isinstance(constant, StringConstant):
            return f'"{constant.value}"'

        # For others, just cast to string.
        if isinstance(constant, (BooleanConstant, IntegerConstant, FloatConstant)):
            return str(constant.value)

        raise ValueError(f'Got unexpected constant type. "{constant}".')
