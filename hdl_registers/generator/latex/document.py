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

from hdl_registers.register_modes import REGISTER_MODES

from .constant_table import LatexConstantTableGenerator
from .latex_generator_common import LatexGeneratorCommon
from .latex_translator import LatexTranslator
from .registers import LatexRegisterGenerator

if TYPE_CHECKING:
    from pathlib import Path


class LatexDocumentGenerator(LatexGeneratorCommon):
    """
    Generate a standalone LaTeX document with register and constant information.

    In contrast to :class:`.LatexRegisterGenerator` and :class:`.LatexConstantTableGenerator`,
    which produce fragments to be included in an existing document, this generator produces a
    document that can be compiled on its own.
    Useful as a quick reference, and as a way of checking that the generated tables compile
    without having to build the document that shall include them.
    """

    __version__ = "1.0.0"

    SHORT_DESCRIPTION = "LaTeX document"

    @property
    def output_file(self) -> Path:
        """
        Result will be placed in this file.
        """
        return self.output_folder / f"{self.name}_regs.tex"

    def get_code(
        self,
        **kwargs: Any,  # noqa: ANN401, ARG002
    ) -> str:
        """
        Get a complete LaTeX document with register and constant information.
        """
        translator = LatexTranslator()

        name = translator.escape(text=self.name)
        title = f"Documentation of \\texttt{{{name}}} registers"
        generated_info = translator.escape(text=" ".join(self.generated_source_info))

        latex = f"""\
{self.get_preamble()}
\\begin{{document}}

\\section*{{{title}}}

This document is a specification for the register interface of the FPGA module \
\\texttt{{{name}}}.

{generated_info}

\\subsection*{{Register modes}}

The following register modes are available.

{self.get_mode_table()}

\\subsection*{{Registers}}

"""

        if self.register_list.register_objects:
            register_generator = LatexRegisterGenerator(
                register_list=self.register_list, output_folder=self.output_folder
            )
            latex += f"""\
The following registers make up the register list.

{register_generator.get_code()}
"""
        else:
            latex += "This module does not have any registers.\n"

        latex += "\n\\subsection*{Constants}\n\n"

        if self.register_list.constants:
            constant_table_generator = LatexConstantTableGenerator(
                register_list=self.register_list, output_folder=self.output_folder
            )
            latex += f"""\
The following constants are part of the register interface.

{constant_table_generator.get_code()}
"""
        else:
            latex += "This module does not have any constants.\n"

        latex += "\n\\end{document}\n"

        return latex

    @classmethod
    def get_preamble(cls, extra_preamble: str = "") -> str:
        """
        Get the preamble of the standalone document.

        The macro definitions are placed here, and not only in the included tables, so that the
        register mode table can use them as well.

        Arguments:
            extra_preamble: Optional further LaTeX code to place at the end of the preamble.

        Return:
            LaTeX code.
        """
        return f"""\
\\documentclass[a4paper,11pt]{{article}}
\\usepackage[T1]{{fontenc}}
\\usepackage[utf8]{{inputenc}}
\\usepackage[margin=20mm]{{geometry}}
\\usepackage{{array}}
\\usepackage{{longtable}}
\\setlength{{\\parindent}}{{0pt}}
\\setlength{{\\parskip}}{{0.5\\baselineskip}}
{cls.get_macro_definitions()}{extra_preamble}"""

    @staticmethod
    def get_mode_table() -> str:
        """
        Get a LaTeX table that explains the available register modes.

        Return:
            LaTeX code.
        """
        translator = LatexTranslator()

        latex = """\
{
\\hdlregistertablesetup
\\begin{longtable}{@{}l l >{\\raggedright\\arraybackslash}p{0.60\\linewidth}@{}}
\\textbf{Mode} & \\textbf{Name} & \\textbf{Description} \\\\
\\hline\\hline
\\endhead
"""

        for mode in REGISTER_MODES.values():
            shorthand = translator.escape(text=mode.shorthand)
            latex += (
                f"\\texttt{{{shorthand}}} & {translator.escape(text=mode.name)}"
                f" & {translator.translate(text=mode.description)} \\\\\n\\hline\n"
            )

        latex += """\
\\end{longtable}
}"""

        return latex
