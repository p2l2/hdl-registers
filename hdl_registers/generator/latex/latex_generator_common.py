# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from __future__ import annotations

from hdl_registers.generator.register_code_generator import RegisterCodeGenerator


class LatexGeneratorCommon(RegisterCodeGenerator):
    """
    Common for LaTeX code generators.

    Note that the comment character must not contain any regular expression meta character, since
    it is interpolated into a regular expression when checking if an existing artifact is
    up to date.
    The LaTeX comment character is safe in that regard.
    """

    COMMENT_START = "%"
    COMMENT_END = ""

    @staticmethod
    def get_macro_definitions() -> str:
        r"""
        Get the definitions of the macros that the generated tables use.

        They are defined with ``\providecommand``, meaning that a document that has already
        defined them keeps its own definition.
        That is the intended way of adapting the look of the generated tables to the surrounding
        document, and it also makes it safe to include more than one generated file in the
        same document.

        Return:
            LaTeX code.
        """
        return r"""% Look of the generated register documentation. Redefine any of these in the
% document preamble to adapt it to the surrounding document.
%
% A register is introduced by a heading that holds its name and, as the second
% argument, its address, mode and reset value already formatted into one line.
% The fields of the register follow in a table.
\providecommand{\phantomsection}{}
\providecommand{\hdlregisterheading}[2]{%
  \par\medskip\noindent\textbf{\texttt{#1}}\quad{\small #2}\par\nobreak\smallskip}
\providecommand{\hdlregisterarrayheading}[2]{%
  \par\medskip\noindent\textbf{\texttt{#1}}\quad{\small #2}\par\nobreak\smallskip}
\providecommand{\hdlregisterlabel}[1]{\phantomsection\label{#1}}
\providecommand{\hdlregistertablesetup}{\footnotesize\setlength{\tabcolsep}{3pt}}
% Shown above the repeated column header when a field table continues on the
% next page, so that the register it belongs to stays visible.
\providecommand{\hdlfieldtablecontinued}[1]{\textit{\texttt{#1}, continued}}
% The description column takes whatever the columns of fixed width leave over,
% so that a table always fills the text width exactly and never overflows it.
% Redefining one of the fixed widths is therefore enough.
\providecommand{\hdlfieldbitswidth}{0.06\linewidth}
\providecommand{\hdlfieldnamewidth}{0.18\linewidth}
\providecommand{\hdlfieldresetwidth}{0.15\linewidth}
\providecommand{\hdlfielddescriptionwidth}{\dimexpr\linewidth-\hdlfieldbitswidth%
  -\hdlfieldnamewidth-\hdlfieldresetwidth-6\tabcolsep\relax}
\providecommand{\hdlconstantnamewidth}{0.20\linewidth}
\providecommand{\hdlconstantvaluewidth}{0.25\linewidth}
\providecommand{\hdlconstantdescriptionwidth}{\dimexpr\linewidth-\hdlconstantnamewidth%
  -\hdlconstantvaluewidth-4\tabcolsep\relax}
\providecommand{\hdlfieldname}[1]{\texttt{#1}}
\providecommand{\hdlconstantname}[1]{\textbf{\texttt{#1}}}
\providecommand{\hdlregistervalue}[1]{\texttt{#1}}
\providecommand{\hdlregisternote}[1]{\par #1}
\providecommand{\hdlenumerationelement}[3]{%
  \par\hangindent=1.2em\hangafter=1\hspace*{1.2em}\texttt{#1} (#2): #3}
"""

    @staticmethod
    def to_hex_string(value: int, num_nibbles: int = 4) -> str:
        """
        Convert an integer value to a hexadecimal string. E.g. "0x1000".
        """
        if value < 0:
            return "-"

        formatting_string = f"0x{{:0{num_nibbles}X}}"
        return formatting_string.format(value)

    @staticmethod
    def to_breakable_value(prefix: str, digits: str, group_size: int = 4) -> str:
        """
        Format a value so that it may be broken over more than one line.

        A reset value can be up to 32 binary digits wide, which fits in no reasonable table column.
        Since a typewriter word offers no break point of its own, one is inserted after each group
        of digits.
        The groups are formed from the least significant digit, as is conventional.
        """
        first_group_size = len(digits) % group_size or group_size
        groups = [digits[:first_group_size]]
        groups += [
            digits[index : index + group_size]
            for index in range(first_group_size, len(digits), group_size)
        ]

        return prefix + "\\allowbreak{}".join(groups)

    def to_label(self, kind: str, name: str | None = None) -> str:
        """
        A LaTeX label of the given kind for this register list, optionally for one item of it.

        Underscores are replaced with hyphens, since a label that contains an underscore is
        awkward to reference from a document that makes the underscore an active character.
        """
        suffix = self.name if name is None else f"{self.name}-{name}"
        return f"{kind}:{suffix}".replace("_", "-")
