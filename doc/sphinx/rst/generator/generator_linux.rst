.. _generator_linux:

Linux generator
===============

A Linux kernel driver can be generated, that makes all registers, fields and constants
available in sysfs.
This gives access to the FPGA registers from the shell or any programming language, with
no code to write by hand:

.. code-block:: shell

  cd /sys/bus/platform/devices/a0000000.example
  echo 1 > regs/conf_enable
  cat regs/conf_direction_available    # data_in high_z data_out
  echo data_out > regs/conf_direction
  cat regs/status
  cat constants/axi_data_width

The driver is a platform driver that binds to a device tree node via its ``compatible`` string.
Alongside the driver, a Makefile, the device tree node, a device tree binding and the sysfs ABI
documentation can be generated:

* :class:`.LinuxSysfsDriverGenerator`: the driver C file (``<name>_sysfs.c``).
* :class:`.LinuxSysfsMakefileGenerator`: ``Makefile`` for an out-of-tree module build,
  natively on the target, cross-compiled, or with the ``module`` class of Yocto.
* :class:`.LinuxDeviceTreeGenerator`: the device tree node (``<name>.dtsi``), for example for
  inclusion in a device tree overlay.
* :class:`.LinuxDeviceTreeBindingGenerator`: the device tree binding (``<compatible>.yaml``)
  in the dt-schema format.
* :class:`.LinuxSysfsAbiGenerator`: the sysfs ABI documentation in the format of the kernel's
  ``Documentation/ABI`` files.

.. literalinclude:: py/generator_linux.py
   :caption: Python code that parses the example TOML file and generates the Linux artifacts.
   :language: Python
   :linenos:
   :lines: 10-

Build and load the driver on the target:

.. code-block:: shell

  make
  sudo insmod example_sysfs.ko


sysfs attributes
----------------

Registers and fields are placed in a ``regs`` sub-directory of the device in sysfs,
constants in a ``constants`` sub-directory.

* For each register, there is one attribute with the raw register value, read as hexadecimal.
* For each field, there is one attribute with the field value in its natural representation:

  * :ref:`field_bit`, :ref:`field_integer` and :ref:`field_bit_vector` with unsigned/signed
    interpretation: decimal integer.
  * :ref:`field_bit_vector` with fixed-point interpretation: exact decimal number, e.g.
    ``-1.25``.
    Values written are rounded to the nearest representable value.
    Floating point is not used in the kernel, only 64-bit integer arithmetic.
  * :ref:`field_enumeration`: name of the element.
    An additional read-only attribute ``<field>_available`` lists all element names.

  Integers can be written to register and field attributes as decimal, hexadecimal with
  prefix ``0x`` or octal with prefix ``0``.
  Values written are checked against the field's limits.
  Out-of-range values give ``ERANGE``, malformed values give ``EINVAL``.
* Register arrays are flattened, giving attribute names like ``<array>_<index>_<register>``.

File permissions are derived from the register mode: software-readable registers are
world-readable, software-writeable registers are writeable by root.

When writing a field, the value of the other fields in the same register is

* read back from the hardware for registers of mode ``r_w`` (read-modify-write),
* taken from a shadow register in the driver for registers of mode ``w``,
* set to the default value for all other writeable modes (e.g. ``wpulse``, ``r_wpulse``),
  so that writing one field does not trigger a pulse on the other fields.


Interrupt
---------

Optionally, the driver notifies user space on an interrupt of the device:
``poll()``/``select()`` on the attributes listed in the ``interrupt_notify`` argument returns
when the interrupt occurs.
This makes it possible to wait for e.g. a status flag from the FPGA without busy polling.

The interrupt is taken from the device tree node, and is optional there.
Use an edge-triggered interrupt if the hardware signal is a level that stays active,
since the driver does not clear the interrupt in the hardware.


Generated code
--------------

Below is the resulting code from the :ref:`TOML format example <toml_format>`:

.. literalinclude:: ../../../../generated/sphinx_rst/register_code/generator/generator_linux/example_sysfs.c
   :caption: example_sysfs.c
   :language: C
   :linenos:

.. literalinclude:: ../../../../generated/sphinx_rst/register_code/generator/generator_linux/example.dtsi
   :caption: example.dtsi
   :language: none
   :linenos:

.. literalinclude:: ../../../../generated/sphinx_rst/register_code/generator/generator_linux/sysfs-driver-example_sysfs
   :caption: sysfs-driver-example_sysfs
   :language: none
   :linenos:
