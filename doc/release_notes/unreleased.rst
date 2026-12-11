Added

* Add :ref:`Linux generator <generator_linux>` for a kernel driver that makes all registers,
  fields and constants available in sysfs.
  Fixed-point fields are read and written as decimal numbers, enumeration fields as element
  names.
  The driver can optionally wake up ``poll()`` on selected attributes when the interrupt of the
  device occurs.
  See :class:`.LinuxSysfsDriverGenerator`.

* Add generators for the files that go with the Linux driver:
  Makefile for an out-of-tree module build (:class:`.LinuxSysfsMakefileGenerator`),
  device tree node (:class:`.LinuxDeviceTreeGenerator`),
  device tree binding (:class:`.LinuxDeviceTreeBindingGenerator`) and
  sysfs ABI documentation (:class:`.LinuxSysfsAbiGenerator`).
