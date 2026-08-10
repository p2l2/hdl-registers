# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

import pytest
from tsfpga.system_utils import read_file

from hdl_registers import HDL_REGISTERS_TESTS
from hdl_registers.generator.latex.constant_table import LatexConstantTableGenerator
from hdl_registers.generator.latex.document import LatexDocumentGenerator
from hdl_registers.generator.latex.registers import LatexRegisterGenerator
from hdl_registers.parser.toml import from_toml


class LatexTest:
    def __init__(self, tmp_path):
        self.tmp_path = tmp_path
        self.register_list = from_toml(
            name="caesar", toml_file=HDL_REGISTERS_TESTS / "regs_test.toml"
        )

    def create_registers(self):
        return read_file(LatexRegisterGenerator(self.register_list, self.tmp_path).create())

    def create_constant_table(self):
        return read_file(LatexConstantTableGenerator(self.register_list, self.tmp_path).create())

    def create_document(self):
        return read_file(LatexDocumentGenerator(self.register_list, self.tmp_path).create())

    @staticmethod
    def check(*, expected, latex):
        if expected not in latex:
            print(latex)
            print()
            print(expected)
            raise ValueError

    @classmethod
    def check_register(cls, *, name, label, address, mode, reset, description, latex):
        cls.check(
            expected=(
                f"\\hdlregisterheading{{{name}}}{{address \\texttt{{{address}}},"
                f" mode \\texttt{{{mode}}}, reset \\texttt{{{reset}}}}}\n"
                f"\\hdlregisterlabel{{{label}}}\n"
                f"{description}\n"
            ),
            latex=latex,
        )

    @classmethod
    def check_field(cls, *, bits, name, reset, description, latex):
        cls.check(
            expected=(
                f"{bits} & \\hdlfieldname{{{name}}} & \\hdlregistervalue{{{reset}}} & {description}"
            ),
            latex=latex,
        )

    @classmethod
    def check_constant(cls, *, name, value, description, latex):
        cls.check(
            expected=(
                f"\\hdlconstantname{{{name}}} & \\hdlregistervalue{{{value}}}"
                f" & {description} \\\\\n"
            ),
            latex=latex,
        )


@pytest.fixture
def latex_test(tmp_path):
    return LatexTest(tmp_path=tmp_path)


def test_registers(latex_test):
    latex = latex_test.create_registers()

    latex_test.check_register(
        name="conf",
        label="reg:caesar-conf",
        address="0x0000",
        mode=r"r\_w",
        reset=r"0x1\allowbreak{}4846",
        description=r"A plain \textbf{dummy} register.",
        latex=latex,
    )
    latex_test.check_register(
        name="command",
        label="reg:caesar-command",
        address="0x0004",
        mode="wpulse",
        reset="0x1",
        description="",
        latex=latex,
    )
    latex_test.check_register(
        name="status",
        label="reg:caesar-status",
        address="0x000C",
        mode="r",
        reset=r"0xFFFF\allowbreak{}FE02",
        description="A register with fields that is only 'up'.",
        latex=latex,
    )


def test_register_fields(latex_test):
    latex = latex_test.create_registers()

    latex_test.check_field(
        bits="0",
        name=r"plain\_\allowbreak{}bit\_\allowbreak{}a",
        reset="0b0",
        description="Bit A",
        latex=latex,
    )
    latex_test.check_field(
        bits="4:1",
        name=r"plain\_\allowbreak{}bit\_\allowbreak{}vector",
        reset="0b0011",
        description=r"Bit \textbf{vector}",
        latex=latex,
    )
    latex_test.check_field(
        bits="12:5",
        name=r"plain\_\allowbreak{}integer",
        reset="66",
        description="Integer\n\\hdlregisternote{Valid numeric range: [-50, 100].}",
        latex=latex,
    )
    latex_test.check_field(
        bits="15:13",
        name=r"plain\_\allowbreak{}enumeration",
        reset="third",
        description=(
            "Enumeration\n"
            "\\hdlregisternote{Can be set to the following values:}\n"
            "\\hdlenumerationelement{first}{0}{element 0}\n"
            "\\hdlenumerationelement{second}{1}{element 1}\n"
            "\\hdlenumerationelement{third}{2}{element 2}\n"
            "\\hdlenumerationelement{fourth}{3}{element 3}\n"
            "\\hdlenumerationelement{fifth}{4}{element 4}\n"
        ),
        latex=latex,
    )
    # A wide bit vector shall be breakable over more than one line.
    latex_test.check_field(
        bits="7:0",
        name="a",
        reset=r"0b1100\allowbreak{}1100",
        description="",
        latex=latex,
    )


def test_field_table_names_its_register_when_it_continues_on_the_next_page(latex_test):
    latex = latex_test.create_registers()

    latex_test.check(expected=r"\hdlfieldtablecontinued{conf}", latex=latex)


def test_register_without_fields_has_no_field_table(latex_test):
    latex = latex_test.create_registers()

    # This register is empty, so the next register shall follow right after its description.
    latex_test.check(
        expected=(
            "\\hdlregisterlabel{reg:caesar-current-timestamp}\n"
            "An empty register that is only 'up'.\n"
            "\\hdlregisterheading{tuser}"
        ),
        latex=latex,
    )


def test_register_array(latex_test):
    latex = latex_test.create_registers()

    latex_test.check(
        expected=(
            r"\hdlregisterarrayheading{dummies}{register array, repeated 3 times, "
            r"iterator $i \in [0, 2]$}"
            "\n"
            r"\hdlregisterlabel{reg:caesar-dummies}"
            "\n"
            r"An \textbf{array} with some dummy regs"
        ),
        latex=latex,
    )
    # The registers of the array have an address that depends on the array index.
    latex_test.check_register(
        name="dummies[i].first",
        label="reg:caesar-dummies-first",
        address=r"0x001C$+i\cdot$0x0008",
        mode=r"r\_w",
        reset="0x5880",
        description="The first register in the array.",
        latex=latex,
    )


def test_constants(latex_test):
    latex = latex_test.create_constant_table()

    latex_test.check_constant(
        name=r"data\_\allowbreak{}width", value="24", description="", latex=latex
    )
    latex_test.check_constant(name="decrement", value="-8", description="", latex=latex)
    latex_test.check_constant(name="enabled", value="True", description="", latex=latex)
    latex_test.check_constant(name="rate", value="3.5", description="", latex=latex)
    latex_test.check_constant(
        name="paragraph", value='"hello there :)"', description="", latex=latex
    )
    # The underscores of a vector constant are the only place where it can be broken.
    latex_test.check_constant(
        name=r"base\_\allowbreak{}address\_\allowbreak{}hex",
        value=r"0x8\_\allowbreak{}0000\_\allowbreak{}0000",
        description="",
        latex=latex,
    )
    latex_test.check(expected=r"\label{constants:caesar}", latex=latex)


def test_document_contains_registers_constants_and_the_mode_legend(latex_test):
    latex = latex_test.create_document()

    latex_test.check(expected=r"\begin{document}", latex=latex)
    latex_test.check(expected=r"\end{document}", latex=latex)
    latex_test.check(
        expected=r"\texttt{r\_wpulse} & Read, Write-pulse & Software can read a value", latex=latex
    )
    latex_test.check(expected=r"\hdlregisterheading{conf}", latex=latex)
    latex_test.check(expected=r"\hdlconstantname{decrement}", latex=latex)


def test_registers_is_empty_file_if_no_registers_are_available(latex_test):
    latex_test.register_list.register_objects = []

    generator = LatexRegisterGenerator(latex_test.register_list, latex_test.tmp_path)
    latex = read_file(generator.create())

    assert latex == generator.header + "\n", latex


def test_constant_table_is_empty_file_if_no_constants_are_available(latex_test):
    latex_test.register_list.constants = []

    generator = LatexConstantTableGenerator(latex_test.register_list, latex_test.tmp_path)
    latex = read_file(generator.create())

    assert latex == generator.header + "\n", latex


def test_document_without_registers_and_constants(latex_test):
    latex_test.register_list.register_objects = []
    latex_test.register_list.constants = []

    latex = latex_test.create_document()

    latex_test.check(expected="This module does not have any registers.", latex=latex)
    latex_test.check(expected="This module does not have any constants.", latex=latex)


def test_header_is_a_latex_comment(latex_test):
    latex = latex_test.create_registers()

    for line in latex.split("\n"):
        if "automatically generated" in line:
            assert line.startswith("% "), line
            break
    else:
        raise AssertionError("Did not find the generated-file information in the header")


def test_recreate_is_not_needed_when_nothing_has_changed(latex_test):
    generator = LatexRegisterGenerator(latex_test.register_list, latex_test.tmp_path)

    assert generator.should_create
    generator.create()
    assert not generator.should_create
