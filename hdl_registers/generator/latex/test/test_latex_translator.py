# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

from hdl_registers.generator.latex.latex_translator import LatexTranslator


def test_escape_of_special_characters():
    assert LatexTranslator.escape(text="a_b") == r"a\_b"
    assert LatexTranslator.escape(text="100 %") == r"100 \%"
    assert LatexTranslator.escape(text="a & b") == r"a \& b"
    assert LatexTranslator.escape(text="#1 $5 {x}") == r"\#1 \$5 \{x\}"
    assert LatexTranslator.escape(text="a<b>c") == r"a\textless{}b\textgreater{}c"
    assert LatexTranslator.escape(text="2^3 ~ 8") == r"2\textasciicircum{}3 \textasciitilde{} 8"
    assert LatexTranslator.escape(text="a\\b") == r"a\textbackslash{}b"


def test_escape_leaves_harmless_characters_alone():
    text = "The value is 3 (three), see [1]."
    assert LatexTranslator.escape(text=text) == text


def test_escape_name_allows_line_break_after_underscore():
    assert LatexTranslator.escape_name(text="pulse_picker") == r"pulse\_\allowbreak{}picker"
    assert LatexTranslator.escape_name(text="enable") == "enable"


def test_inline_literal():
    translator = LatexTranslator()

    assert translator.translate(text="Set the ``enable`` bit.") == r"Set the \texttt{enable} bit."
    assert translator.translate(text="Set the `enable` bit.") == r"Set the \texttt{enable} bit."


def test_special_characters_inside_literal_are_escaped():
    translator = LatexTranslator()

    # An identifier in a literal gets the same line break opportunities as a name.
    assert (
        translator.translate(text="See `i_clk_100m`.")
        == r"See \texttt{i\_\allowbreak{}clk\_\allowbreak{}100m}."
    )
    assert translator.translate(text="`f = a / (2 * n)`") == r"\texttt{f = a / (2 * n)}"


def test_qualified_identifier_in_literal_may_break_after_the_dot():
    translator = LatexTranslator()

    # A dot is the only break opportunity of a qualified name that holds no underscore.
    assert (
        translator.translate(text="Only while `config.enable` is 0.")
        == r"Only while \texttt{config.\allowbreak{}enable} is 0."
    )
    # A name, in contrast, breaks at its underscores only, so that a value such as the constant
    # 3.5 is not torn apart.
    assert LatexTranslator.escape_name(text="3.5") == "3.5"


def test_multiple_literals_in_one_text():
    translator = LatexTranslator()

    assert (
        translator.translate(text="Both `a_b` and ``c_d`` are set.")
        == r"Both \texttt{a\_\allowbreak{}b} and \texttt{c\_\allowbreak{}d} are set."
    )


def test_literal_spanning_more_than_one_line():
    translator = LatexTranslator()

    assert translator.translate(text="A `long\nliteral` here.") == "A \\texttt{long\nliteral} here."


def test_paragraph_break():
    translator = LatexTranslator()

    assert translator.translate(text="First.\n\nSecond.") == "First.\n\\par\nSecond."
    assert translator.translate(text="First.\n  \nSecond.") == "First.\n\\par\nSecond."


def test_single_newline_is_kept_as_is():
    translator = LatexTranslator()

    # A single newline is a space in LaTeX, just like it is in RST.
    assert translator.translate(text="First\nsecond.") == "First\nsecond."


def test_surrounding_whitespace_is_stripped():
    translator = LatexTranslator()

    # The TOML parser gives descriptions that start and end with a newline.
    # A stray blank line in a table cell would end the paragraph prematurely.
    assert translator.translate(text="\nSome description.\n") == "Some description."


def test_empty_text():
    translator = LatexTranslator()

    assert translator.translate(text="") == ""
    assert translator.translate(text="\n\n") == ""
