# --------------------------------------------------------------------------------------------------
# Copyright (c) Lukas Vik. All rights reserved.
#
# This file is part of the hdl-registers project, an HDL register generator fast enough to run
# in real time.
# https://hdl-registers.com
# https://github.com/hdl-registers/hdl-registers
# --------------------------------------------------------------------------------------------------

# Functional tests of the code from 'LinuxSysfsDriverGenerator':
#
# 1. The generated driver is compiled for user space, using stand-ins for the kernel APIs
#    ('include/kernel_stub.h'), and the show/store functions are exercised against a register
#    file in RAM.
# 2. The generated driver is compiled as a real kernel module against the kernel headers of the
#    host, if they are available.

import os
import shutil
from pathlib import Path

import pytest
from tsfpga.system_utils import create_file, run_command

from hdl_registers import HDL_REGISTERS_TESTS
from hdl_registers.constant.bit_vector_constant import UnsignedVector
from hdl_registers.field.numerical_interpretation import (
    Signed,
    SignedFixedPoint,
    UnsignedFixedPoint,
)
from hdl_registers.generator.linux.makefile import LinuxSysfsMakefileGenerator
from hdl_registers.generator.linux.sysfs_driver import LinuxSysfsDriverGenerator
from hdl_registers.parser.toml import from_toml
from hdl_registers.register_list import RegisterList
from hdl_registers.register_modes import REGISTER_MODES

THIS_DIR = Path(__file__).parent.resolve()

# All kernel headers included by the generated driver.
KERNEL_HEADERS = [
    "bitops",
    "device",
    "interrupt",
    "io",
    "kernel",
    "mod_devicetable",
    "module",
    "mutex",
    "platform_device",
    "string",
    "sysfs",
]


def get_register_list() -> RegisterList:
    """
    Register index and field layout:

    0 conf (r_w):          enable[0], count[8:1], offset[16:9], level[20:17], color[21], gain[27:22]
    1 control (w):         a[0] (default 1), b[4:1] (default 2)
    2 command (wpulse):    start[0], stop[1], keep[2] (default 1)
    3 status (r):          value[15:0]
    4 irq (r_wpulse):      x[0], y[1]
    5 channel_0_gain (r_w): value[7:0] (default 7)
    6 channel_1_gain (r_w): value[7:0] (default 7)
    7 fixed (r_w):         sfix[7:0] (sfixed 3 downto -4), scaled[13:8] (ufixed 7 downto 2),
                           mode[15:14] (enumeration slow/medium/fast)
    8 fine (r_w):          value[23:0] (ufixed -1 downto -24)
    9 huge (r_w):          value[31:0] (ufixed 61 downto 30)

    Plus one constant of each type.
    """
    register_list = RegisterList(name="test")

    conf = register_list.append_register(name="conf", mode=REGISTER_MODES["r_w"], description="")
    conf.append_bit(name="enable", description="", default_value="0")
    conf.append_bit_vector(name="count", description="", width=8, default_value="00000101")
    conf.append_integer(
        name="offset", description="", min_value=-100, max_value=100, default_value=-3
    )
    conf.append_bit_vector(
        name="level",
        description="",
        width=4,
        default_value="0000",
        numerical_interpretation=Signed(bit_width=4),
    )
    conf.append_enumeration(
        name="color", description="", elements={"red": "", "green": ""}, default_value="red"
    )
    conf.append_bit_vector(
        name="gain",
        description="",
        width=6,
        default_value="000000",
        numerical_interpretation=UnsignedFixedPoint(max_bit_index=1, min_bit_index=-4),
    )

    control = register_list.append_register(
        name="control", mode=REGISTER_MODES["w"], description=""
    )
    control.append_bit(name="a", description="", default_value="1")
    control.append_bit_vector(name="b", description="", width=4, default_value="0010")

    command = register_list.append_register(
        name="command", mode=REGISTER_MODES["wpulse"], description=""
    )
    command.append_bit(name="start", description="", default_value="0")
    command.append_bit(name="stop", description="", default_value="0")
    command.append_bit(name="keep", description="", default_value="1")

    status = register_list.append_register(name="status", mode=REGISTER_MODES["r"], description="")
    status.append_bit_vector(name="value", description="", width=16, default_value="0" * 16)

    irq = register_list.append_register(name="irq", mode=REGISTER_MODES["r_wpulse"], description="")
    irq.append_bit(name="x", description="", default_value="0")
    irq.append_bit(name="y", description="", default_value="0")

    channel = register_list.append_register_array(name="channel", length=2, description="")
    gain = channel.append_register(name="gain", mode=REGISTER_MODES["r_w"], description="")
    gain.append_integer(name="value", description="", min_value=0, max_value=255, default_value=7)

    fixed = register_list.append_register(name="fixed", mode=REGISTER_MODES["r_w"], description="")
    fixed.append_bit_vector(
        name="sfix",
        description="",
        width=8,
        default_value="00000000",
        numerical_interpretation=SignedFixedPoint(max_bit_index=3, min_bit_index=-4),
    )
    fixed.append_bit_vector(
        name="scaled",
        description="",
        width=6,
        default_value="000000",
        numerical_interpretation=UnsignedFixedPoint(max_bit_index=7, min_bit_index=2),
    )
    fixed.append_enumeration(
        name="mode",
        description="",
        elements={"slow": "", "medium": "", "fast": ""},
        default_value="medium",
    )

    fine = register_list.append_register(name="fine", mode=REGISTER_MODES["r_w"], description="")
    fine.append_bit_vector(
        name="value",
        description="",
        width=24,
        default_value="0" * 24,
        numerical_interpretation=UnsignedFixedPoint(max_bit_index=-1, min_bit_index=-24),
    )

    huge = register_list.append_register(name="huge", mode=REGISTER_MODES["r_w"], description="")
    huge.append_bit_vector(
        name="value",
        description="",
        width=32,
        default_value="0" * 32,
        numerical_interpretation=UnsignedFixedPoint(max_bit_index=61, min_bit_index=30),
    )

    register_list.add_constant(name="answer", value=42, description="")
    register_list.add_constant(name="negative", value=-8, description="")
    register_list.add_constant(name="enabled", value=True, description="")
    register_list.add_constant(name="rate", value=3.5, description="")
    register_list.add_constant(name="greeting", value='say "hi" \\ 20\u00b0C', description="")
    register_list.add_constant(
        name="address", value=UnsignedVector("0x8_0000_0000"), description=""
    )

    return register_list


TEST_MAIN = r"""
#include "test_sysfs.c"

static u32 regs[HDLR_NUM_REGS];
static struct platform_device pdev;

#define NUM_ATTRIBUTES (sizeof(hdlr_attributes) / sizeof(hdlr_attributes[0]))
#define NUM_CONSTANTS (sizeof(hdlr_constants) / sizeof(hdlr_constants[0]))

static struct hdlr_attribute *find_in(struct hdlr_attribute *table, size_t num, const char *name)
{
  for (size_t i = 0; i < num; i++)
    if (strcmp(table[i].dev_attr.attr.name, name) == 0)
      return &table[i];
  return NULL;
}

static struct hdlr_attribute *find(const char *name)
{
  return find_in(hdlr_attributes, NUM_ATTRIBUTES, name);
}

static struct hdlr_attribute *find_constant(const char *name)
{
  return find_in(hdlr_constants, NUM_CONSTANTS, name);
}

static const char *show(struct hdlr_attribute *a)
{
  static char buf[4096];
  assert(a && a->dev_attr.show);
  assert(a->dev_attr.show(&pdev.dev, &a->dev_attr, buf) == (ssize_t)strlen(buf));
  return buf;
}

static const char *rd(const char *name)
{
  static char buf[4096];
  struct hdlr_attribute *a = find(name);
  assert(a && a->dev_attr.show);
  assert(a->dev_attr.show(&pdev.dev, &a->dev_attr, buf) == (ssize_t)strlen(buf));
  return buf;
}

static ssize_t wr(const char *name, const char *value)
{
  struct hdlr_attribute *a = find(name);
  assert(a && a->dev_attr.store);
  return a->dev_attr.store(&pdev.dev, &a->dev_attr, value, strlen(value));
}

#define CHECK_RD(name, expected)                                                    \
  do {                                                                              \
    if (strcmp(rd(name), expected "\n") != 0) {                                     \
      fprintf(stderr, "%s: got '%s', expected '%s'\n", name, rd(name), expected);   \
      exit(1);                                                                      \
    }                                                                               \
  } while (0)

#define CHECK_WR(name, value) assert(wr(name, value) == (ssize_t)strlen(value))

#define CHECK_CONSTANT(name, expected)                                                \
  do {                                                                              \
    if (strcmp(show(find_constant(name)), expected "\n") != 0) {                    \
      fprintf(stderr, "%s: got '%s', expected '%s'\n", name, show(find_constant(name)), \
              expected);                                                            \
      exit(1);                                                                      \
    }                                                                               \
  } while (0)

// Field value of the given register bits.
#define BITS(reg, high, low) ((regs[reg] >> (low)) & ((1u << ((high) - (low) + 1)) - 1))

static void test_probe(void)
{
  pdev.regs = regs;
  pdev.res.start = 0xa0000000;

  // Register space too small.
  pdev.res.end = pdev.res.start + sizeof(regs) - 5;
  assert(hdlr_probe(&pdev) == -EINVAL);

  pdev.res.end = pdev.res.start + sizeof(regs) - 1;

  // Error when getting the interrupt.
  stub_irq = -EIO;
  assert(hdlr_probe(&pdev) == -EIO);

  // No interrupt in the device tree is fine.
  stub_irq = -ENXIO;
  assert(hdlr_probe(&pdev) == 0);
  assert(stub_irq_handler == NULL);

  stub_irq = 42;
  assert(hdlr_probe(&pdev) == 0);
  assert(dev_get_drvdata(&pdev.dev) != NULL);
}

static void test_interrupt_notifies_attributes(void)
{
  assert(stub_irq_handler != NULL);
  assert(stub_irq_dev_id == &pdev.dev);
  assert(strcmp(stub_notified, "") == 0);

  assert(stub_irq_handler(stub_irq, stub_irq_dev_id) == IRQ_HANDLED);
  assert(strcmp(stub_notified, "status_value irq ") == 0);
}

static void test_attribute_set(void)
{
  // Permissions follow the register mode.
  assert(find("conf")->dev_attr.attr.mode == 0644);
  assert(find("conf_enable")->dev_attr.attr.mode == 0644);
  assert(find("control")->dev_attr.attr.mode == 0200);
  assert(find("control")->dev_attr.show == NULL);
  assert(find("control_a")->dev_attr.show == NULL);
  assert(find("command")->dev_attr.attr.mode == 0200);
  assert(find("status")->dev_attr.attr.mode == 0444);
  assert(find("status")->dev_attr.store == NULL);
  assert(find("status_value")->dev_attr.store == NULL);
  assert(find("irq")->dev_attr.attr.mode == 0644);

  // All field types have an attribute.
  assert(find("conf_level") != NULL);
  assert(find("conf_color") != NULL);
  assert(find("conf_gain") != NULL);

  // Element list of enumerations: read-only, also for write-only registers.
  assert(find("conf_color_available")->dev_attr.attr.mode == 0444);
  assert(find("conf_color_available")->dev_attr.store == NULL);

  // Constants are read-only, in a separate group.
  assert(find_constant("answer")->dev_attr.attr.mode == 0444);
  assert(find_constant("answer")->dev_attr.store == NULL);
  assert(find("answer") == NULL);

  // Register arrays are flattened.
  assert(find("channel_0_gain") != NULL);
  assert(find("channel_1_gain_value") != NULL);

  // Attribute list is complete and NULL-terminated.
  for (size_t i = 0; i < NUM_ATTRIBUTES; i++)
    assert(hdlr_attributes_attrs[i] == &hdlr_attributes[i].dev_attr.attr);
  assert(hdlr_attributes_attrs[NUM_ATTRIBUTES] == NULL);
  for (size_t i = 0; i < NUM_CONSTANTS; i++)
    assert(hdlr_constants_attrs[i] == &hdlr_constants[i].dev_attr.attr);
  assert(hdlr_constants_attrs[NUM_CONSTANTS] == NULL);

  assert(strcmp(hdlr_group.name, "regs") == 0);
  assert(strcmp(hdlr_constants_group.name, "constants") == 0);
  assert(hdlr_groups[0] == &hdlr_group);
  assert(hdlr_groups[1] == &hdlr_constants_group);
  assert(hdlr_groups[2] == NULL);
  assert(strcmp(hdlr_of_match[0].compatible, "COMPATIBLE") == 0);
  assert(strcmp(hdlr_driver.driver.name, "test_sysfs") == 0);
}

static void test_raw_register(void)
{
  CHECK_WR("conf", "0x12345678");
  assert(regs[0] == 0x12345678);
  CHECK_RD("conf", "0x12345678");

  CHECK_WR("conf", "16\n");
  assert(regs[0] == 16);

  assert(wr("conf", "0x123456789") == -ERANGE);
  assert(wr("conf", "-1") == -EINVAL);
  assert(wr("conf", "apa") == -EINVAL);
  assert(wr("conf", "") == -EINVAL);
  assert(regs[0] == 16);
}

static void test_read_write_fields(void)
{
  u32 expected;

  regs[0] = 0;
  CHECK_WR("conf_enable", "1");
  CHECK_WR("conf_count", "0xab");
  CHECK_WR("conf_offset", "-100");
  CHECK_WR("conf_level", "-8\n");

  expected = 1u | (0xabu << 1) | ((u32)(-100 & 0xff) << 9) | (0x8u << 17);
  assert(regs[0] == expected);

  CHECK_RD("conf_enable", "1");
  CHECK_RD("conf_count", "171");
  CHECK_RD("conf_offset", "-100");
  CHECK_RD("conf_level", "-8");

  // Read-modify-write keeps bits that were changed by someone else.
  regs[0] |= 1u << 31;
  CHECK_WR("conf_enable", "0");
  assert(regs[0] == ((expected & ~1u) | (1u << 31)));
  CHECK_WR("conf_level", "7");
  CHECK_RD("conf_level", "7");
  CHECK_RD("conf_offset", "-100");

  // Range and syntax checks. Register is left untouched.
  expected = regs[0];
  int writes = stub_num_writes;
  assert(wr("conf_enable", "2") == -ERANGE);
  assert(wr("conf_enable", "-1") == -ERANGE);
  assert(wr("conf_count", "256") == -ERANGE);
  assert(wr("conf_offset", "101") == -ERANGE);
  assert(wr("conf_offset", "-101") == -ERANGE);
  assert(wr("conf_level", "8") == -ERANGE);
  assert(wr("conf_level", "-9") == -ERANGE);
  assert(wr("conf_enable", "on") == -EINVAL);
  assert(wr("conf_count", "1.5") == -EINVAL);
  assert(regs[0] == expected);
  assert(stub_num_writes == writes);
}

static void test_write_only_fields_use_shadow(void)
{
  regs[1] = 0;

  // Field 'a' keeps its default value 1.
  CHECK_WR("control_b", "9");
  assert(regs[1] == (1u | (9u << 1)));

  CHECK_WR("control_a", "0");
  assert(regs[1] == (9u << 1));

  // The register is never read, since it is not readable.
  regs[1] = 0xffffffff;
  int reads = stub_num_reads;
  CHECK_WR("control_a", "1");
  assert(regs[1] == (1u | (9u << 1)));
  assert(stub_num_reads == reads);

  // A raw register write updates the shadow register.
  CHECK_WR("control", "0");
  CHECK_WR("control_b", "3");
  assert(regs[1] == (3u << 1));
}

static void test_pulse_fields_use_default(void)
{
  int reads = stub_num_reads;

  // Field 'keep' has default value 1.
  CHECK_WR("command_start", "1");
  assert(regs[2] == (1u | 4u));

  // 'start' must not be pulsed again.
  CHECK_WR("command_stop", "1");
  assert(regs[2] == (2u | 4u));
  assert(stub_num_reads == reads);

  // 'r_wpulse': the read value comes from hardware and is not used as base for writes.
  regs[4] = 0x3;
  CHECK_RD("irq_x", "1");
  CHECK_RD("irq", "0x00000003");
  CHECK_WR("irq_y", "1");
  assert(regs[4] == 0x2);
}

static void test_read_only(void)
{
  regs[3] = 0xbeef;
  CHECK_RD("status", "0x0000beef");
  CHECK_RD("status_value", "48879");
}

static void test_register_array(void)
{
  regs[5] = 0;
  regs[6] = 0;
  CHECK_WR("channel_1_gain_value", "200");
  assert(regs[5] == 0 && regs[6] == 200);
  CHECK_RD("channel_1_gain_value", "200");
  CHECK_RD("channel_1_gain", "0x000000c8");

  CHECK_WR("channel_0_gain_value", "5\n");
  assert(regs[5] == 5 && regs[6] == 200);
  assert(wr("channel_0_gain_value", "256") == -ERANGE);
}

static void test_enumeration(void)
{
  regs[0] = 0;
  CHECK_RD("conf_color", "red");
  CHECK_WR("conf_color", "green\n");
  assert(regs[0] == (1u << 21));
  CHECK_RD("conf_color", "green");
  CHECK_RD("conf_color_available", "red green");

  assert(wr("conf_color", "blue") == -EINVAL);
  assert(wr("conf_color", "gree") == -EINVAL);
  assert(wr("conf_color", "greenx") == -EINVAL);
  assert(wr("conf_color", "1") == -EINVAL);
  assert(regs[0] == (1u << 21));

  // The hardware value 3 is not an element: shown as number.
  regs[7] = 3u << 14;
  CHECK_RD("fixed_mode", "3");
  CHECK_WR("fixed_mode", "fast");
  assert(BITS(7, 15, 14) == 2);
  CHECK_RD("fixed_mode", "fast");
  CHECK_RD("fixed_mode_available", "slow medium fast");
}

static void test_fixed_point(void)
{
  // ufixed(1 downto -4): 0 .. 3.9375 in steps of 0.0625.
  regs[0] = 0;
  CHECK_WR("conf_gain", "2.5");
  assert(BITS(0, 27, 22) == 40);
  CHECK_RD("conf_gain", "2.5");
  CHECK_WR("conf_gain", "3.9375");
  CHECK_RD("conf_gain", "3.9375");
  CHECK_WR("conf_gain", "0");
  CHECK_RD("conf_gain", "0.0");
  CHECK_WR("conf_gain", ".0625\n");
  CHECK_RD("conf_gain", "0.0625");
  CHECK_WR("conf_gain", "+3.");
  CHECK_RD("conf_gain", "3.0");

  // Rounding to the nearest step, ties away from zero.
  CHECK_WR("conf_gain", "1.1");
  CHECK_RD("conf_gain", "1.125");
  CHECK_WR("conf_gain", "0.03125");
  CHECK_RD("conf_gain", "0.0625");
  CHECK_WR("conf_gain", "0.0312499");
  CHECK_RD("conf_gain", "0.0");

  // Range and syntax.
  assert(wr("conf_gain", "4") == -ERANGE);
  assert(wr("conf_gain", "3.96875") == -ERANGE);
  assert(wr("conf_gain", "-0.0625") == -ERANGE);
  assert(wr("conf_gain", "99999999999999999999") == -ERANGE);
  assert(wr("conf_gain", "1.2.3") == -EINVAL);
  assert(wr("conf_gain", "1e3") == -EINVAL);
  assert(wr("conf_gain", "- 1") == -EINVAL);
  assert(wr("conf_gain", ".") == -EINVAL);
  assert(wr("conf_gain", "") == -EINVAL);
  assert(wr("conf_gain", "0x10") == -EINVAL);
  assert(BITS(0, 27, 22) == 0);

  // sfixed(3 downto -4): -8 .. 7.9375. Field 'mode' is 'fast'.
  regs[7] = 2u << 14;
  CHECK_WR("fixed_sfix", "-8");
  assert(BITS(7, 7, 0) == 0x80);
  CHECK_RD("fixed_sfix", "-8.0");
  CHECK_WR("fixed_sfix", "7.9375");
  assert(BITS(7, 7, 0) == 0x7f);
  CHECK_RD("fixed_sfix", "7.9375");
  CHECK_WR("fixed_sfix", "-0.0625");
  assert(BITS(7, 7, 0) == 0xff);
  CHECK_RD("fixed_sfix", "-0.0625");
  CHECK_WR("fixed_sfix", "-1.03125");
  CHECK_RD("fixed_sfix", "-1.0625");
  CHECK_WR("fixed_sfix", "-0");
  CHECK_RD("fixed_sfix", "0.0");
  assert(wr("fixed_sfix", "8") == -ERANGE);
  assert(wr("fixed_sfix", "-8.03125") == -ERANGE);

  // ufixed(7 downto 2): 0 .. 252 in steps of 4.
  CHECK_WR("fixed_scaled", "100");
  assert(BITS(7, 13, 8) == 25);
  CHECK_RD("fixed_scaled", "100");
  CHECK_WR("fixed_scaled", "101");
  CHECK_RD("fixed_scaled", "100");
  CHECK_WR("fixed_scaled", "102");
  CHECK_RD("fixed_scaled", "104");
  CHECK_WR("fixed_scaled", "252");
  CHECK_RD("fixed_scaled", "252");
  assert(wr("fixed_scaled", "254") == -ERANGE);

  // Decimal fraction with positive 'fixed_shift': rounded once, to the nearest multiple of 4.
  CHECK_WR("fixed_scaled", "1.5");
  CHECK_RD("fixed_scaled", "0");
  CHECK_WR("fixed_scaled", "1.99");
  CHECK_RD("fixed_scaled", "0");
  CHECK_WR("fixed_scaled", "2.0");
  CHECK_RD("fixed_scaled", "4");
  CHECK_WR("fixed_scaled", "5.5");
  CHECK_RD("fixed_scaled", "4");
  CHECK_WR("fixed_scaled", "101.9");
  CHECK_RD("fixed_scaled", "100");
  CHECK_WR("fixed_scaled", "253.9");
  CHECK_RD("fixed_scaled", "252");
  CHECK_WR("fixed_scaled", ".5");
  CHECK_RD("fixed_scaled", "0");

  // The other fields of the register are untouched.
  CHECK_RD("fixed_sfix", "0.0");
  CHECK_RD("fixed_mode", "fast");

  // ufixed(-1 downto -24): exact output with up to 24 decimals.
  regs[8] = 1;
  CHECK_RD("fine_value", "0.000000059604644775390625");
  regs[8] = 0xffffff;
  CHECK_RD("fine_value", "0.999999940395355224609375");
  CHECK_WR("fine_value", "0.5");
  assert(regs[8] == 0x800000);
  CHECK_WR("fine_value", "0.1");
  assert(regs[8] == 1677722);
  CHECK_WR("fine_value", "0.000000059604644775390625");
  assert(regs[8] == 1);
  CHECK_WR("fine_value", "0.2500000000000000000000001");
  assert(regs[8] == 0x400000);
  // Exact tie at 2^-25, which needs 25 decimals: rounded away from zero.
  CHECK_WR("fine_value", "0.0000000298023223876953125");
  assert(regs[8] == 1);
  CHECK_WR("fine_value", "0.0000000298023223876953124999");
  assert(regs[8] == 0);
  CHECK_WR("fine_value", "0.00000002980232238769531250000000000000000000000000000000000000000001");
  assert(regs[8] == 1);
  assert(wr("fine_value", "1") == -ERANGE);
  assert(wr("fine_value", "0.99999998") == -ERANGE);
}

static void test_largest_fixed_point_scale(void)
{
  // ufixed(61 downto 30): the whole range can be read and written.
  regs[9] = 0xffffffff;
  CHECK_RD("huge_value", "4611686017353646080");
  regs[9] = 0;
  CHECK_WR("huge_value", "4611686017353646080");
  assert(regs[9] == 0xffffffff);
  CHECK_WR("huge_value", "3000000000000000000");
  assert(regs[9] == 2793967724u);
  assert(wr("huge_value", "4611686018427387904") == -ERANGE);
  assert(wr("huge_value", "99999999999999999999") == -ERANGE);
}

static void test_constants(void)
{
  CHECK_CONSTANT("answer", "42");
  CHECK_CONSTANT("negative", "-8");
  CHECK_CONSTANT("enabled", "1");
  CHECK_CONSTANT("rate", "3.5");
  CHECK_CONSTANT("greeting", "say \"hi\" \\ 20\302\260C");
  CHECK_CONSTANT("address", "0x800000000");
}

int main(void)
{
  test_probe();
  test_interrupt_notifies_attributes();
  test_attribute_set();
  test_raw_register();
  test_read_write_fields();
  test_write_only_fields_use_shadow();
  test_pulse_fields_use_default();
  test_read_only();
  test_register_array();
  test_enumeration();
  test_fixed_point();
  test_largest_fixed_point_scale();
  test_constants();

  printf("All tests passed\n");
  return 0;
}
"""


def create_kernel_header_stubs(folder: Path) -> None:
    """
    Redirect all '<linux/...>' includes to the stub header.
    """
    for header in KERNEL_HEADERS:
        create_file(folder / "include" / "linux" / f"{header}.h", '#include "kernel_stub.h"\n')


def gcc_command(tmp_path: Path) -> list[str]:
    return [
        "gcc",
        "-std=gnu11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wno-unused-parameter",
        f"-I{THIS_DIR / 'include'}",
        f"-I{tmp_path / 'include'}",
        f"-I{tmp_path}",
    ]


def get_single_mode_register_list(mode: str) -> RegisterList:
    """
    Register list where no attribute is writeable ('r'), or no attribute is readable ('w').
    """
    register_list = RegisterList(name="single")
    register = register_list.append_register(
        name="value", mode=REGISTER_MODES[mode], description=""
    )
    register.append_bit(name="flag", description="", default_value="0")

    return register_list


@pytest.mark.parametrize("mode", ["r", "w"])
def test_generated_driver_without_readable_or_writeable_attributes_compiles(tmp_path, mode):
    driver_file = LinuxSysfsDriverGenerator(
        register_list=get_single_mode_register_list(mode=mode), output_folder=tmp_path
    ).create()
    create_kernel_header_stubs(folder=tmp_path)

    # '-Wunused-function' is part of '-Wall'.
    run_command([*gcc_command(tmp_path), "-c", f"-o{tmp_path / 'driver.o'}", str(driver_file)])


def test_generated_driver_with_constants_only_compiles(tmp_path):
    register_list = RegisterList(name="constants_only")
    register_list.add_constant(name="answer", value=42, description="")

    driver_file = LinuxSysfsDriverGenerator(
        register_list=register_list, output_folder=tmp_path
    ).create()
    create_kernel_header_stubs(folder=tmp_path)

    # '-Wunused-variable' is part of '-Wall'.
    run_command([*gcc_command(tmp_path), "-c", f"-o{tmp_path / 'driver.o'}", str(driver_file)])


def test_generated_driver_in_user_space(tmp_path):
    compatible = "p2l2,test-regs"

    LinuxSysfsDriverGenerator(
        register_list=get_register_list(),
        output_folder=tmp_path,
        compatible=compatible,
        interrupt_notify=["status_value", "irq"],
    ).create()

    create_kernel_header_stubs(folder=tmp_path)

    main_file = create_file(tmp_path / "main.c", TEST_MAIN.replace("COMPATIBLE", compatible))
    executable = tmp_path / "test.o"

    run_command(
        [
            *gcc_command(tmp_path),
            "-fsanitize=address,undefined",
            "-fno-sanitize-recover=all",
            f"-o{executable}",
            str(main_file),
        ]
    )
    # The stub of 'devm_kzalloc' does not free memory automatically like the kernel does.
    env = {**os.environ, "ASAN_OPTIONS": "detect_leaks=0"}
    run_command([str(executable)], env=env)


def get_kernel_build_dir() -> Path | None:
    if shutil.which("make") is None:
        return None

    build_dir = Path("/lib/modules") / os.uname().release / "build"

    return build_dir if (build_dir / "Makefile").exists() else None


@pytest.mark.skipif(get_kernel_build_dir() is None, reason="Kernel headers of host not available")
@pytest.mark.parametrize(
    ("source", "interrupt_notify"),
    [
        ("test", None),
        ("test", ["status_value", "irq"]),
        ("toml", None),
        ("read_only", None),
        ("write_only", None),
    ],
)
def test_generated_driver_compiles_as_kernel_module(tmp_path, source, interrupt_notify):
    if source == "toml":
        register_list = from_toml(name="caesar", toml_file=HDL_REGISTERS_TESTS / "regs_test.toml")
    elif source == "read_only":
        register_list = get_single_mode_register_list(mode="r")
    elif source == "write_only":
        register_list = get_single_mode_register_list(mode="w")
    else:
        register_list = get_register_list()

    driver_file = LinuxSysfsDriverGenerator(
        register_list=register_list, output_folder=tmp_path, interrupt_notify=interrupt_notify
    ).create()
    LinuxSysfsMakefileGenerator(register_list=register_list, output_folder=tmp_path).create()

    # Any warning in the generated code shall fail the test.
    run_command(["make", f"KDIR={get_kernel_build_dir()}", "W=1", "KCFLAGS=-Werror"], cwd=tmp_path)
    assert driver_file.with_suffix(".ko").exists()
