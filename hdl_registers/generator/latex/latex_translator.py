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

# Characters that have a special meaning in LaTeX and their escaped counterparts.
# Note that the backslash must be handled first when escaping, which is the case since the
# escaping is done character by character.
LATEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "^": r"\textasciicircum{}",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "%": r"\%",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
}


class LatexTranslator:
    r"""
    Translate a raw text with RST annotations into LaTeX code.

    Handles the subset of RST that is realistically used in register descriptions:
    inline literals, emphasis and paragraph breaks.
    Everything else is escaped so that it can be typeset verbatim.

    Note that the LaTeX writer of ``docutils`` is deliberately not used.
    Its output depends on a large set of ``\DU*`` macros in the document preamble, which makes it
    unsuitable for code that shall be included in an arbitrary existing document.
    """

    # Either a double backtick inline literal or a single backtick interpreted text.
    # The two are handled the same way, since register descriptions use them interchangeably to
    # denote identifiers.
    _literal_re = re.compile(r"``(.+?)``|`(.+?)`", re.DOTALL)

    # Two newlines, possibly with whitespace in between, i.e. an RST paragraph break.
    _paragraph_re = re.compile(r"\n[ \t]*\n")

    # RST strong emphasis and emphasis.
    # Only matched outside of inline literals, where an asterisk is a plain character.
    _emphasis_re = re.compile(r"\*\*(.+?)\*\*|\*(.+?)\*", re.DOTALL)

    def translate(self, text: str) -> str:
        """
        Translate the text to have LaTeX macros where appropriate.
        """
        stripped = text.strip()
        if not stripped:
            return ""

        paragraphs = self._paragraph_re.split(stripped)

        return "\n\\par\n".join(
            self._translate_paragraph(text=paragraph.strip()) for paragraph in paragraphs
        )

    def _translate_paragraph(self, text: str) -> str:
        result = []
        position = 0

        for match in self._literal_re.finditer(text):
            result.append(self._translate_plain(text=text[position : match.start()]))

            literal = match.group(1) if match.group(1) is not None else match.group(2)
            result.append(f"\\texttt{{{self.escape_literal(text=literal)}}}")

            position = match.end()

        result.append(self._translate_plain(text=text[position:]))

        return "".join(result)

    def _translate_plain(self, text: str) -> str:
        """
        Translate text that is known to contain no inline literal.
        """
        result = []
        position = 0

        for match in self._emphasis_re.finditer(text):
            result.append(self.escape(text=text[position : match.start()]))

            if match.group(1) is not None:
                result.append(f"\\textbf{{{self.escape(text=match.group(1))}}}")
            else:
                result.append(f"\\emph{{{self.escape(text=match.group(2))}}}")

            position = match.end()

        result.append(self.escape(text=text[position:]))

        return "".join(result)

    @staticmethod
    def escape(text: str) -> str:
        """
        Escape all characters that have a special meaning in LaTeX.
        """
        return "".join(LATEX_ESCAPES.get(character, character) for character in text)

    @classmethod
    def escape_name(cls, text: str) -> str:
        """
        Escape the name of a register, field, register array or constant.

        Same as :meth:`.escape`, but also allows a line break after each underscore.
        Names are typeset in a narrow table column, and a long name in a typewriter font offers
        no other place to break, which would make the column overflow.
        """
        return cls.escape(text=text).replace("\\_", "\\_\\allowbreak{}")

    @classmethod
    def escape_literal(cls, text: str) -> str:
        """
        Escape an inline literal of a description.

        Same as :meth:`.escape_name`, but also allows a line break after each dot.
        An inline literal is almost always an identifier, often a qualified one such as
        ``config.enable``, and it is then the longest unbreakable word of the description.
        """
        return cls.escape_name(text=text).replace(".", ".\\allowbreak{}")
