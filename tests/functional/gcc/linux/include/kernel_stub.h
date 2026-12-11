// -------------------------------------------------------------------------------------------------
// Copyright (c) Lukas Vik. All rights reserved.
//
// This file is part of the hdl-registers project, an HDL register generator fast enough to run
// in real time.
// https://hdl-registers.com
// https://github.com/hdl-registers/hdl-registers
// -------------------------------------------------------------------------------------------------
// Minimal user space stand-ins for the Linux kernel APIs used by the code from
// 'LinuxSysfsDriverGenerator'.
// Makes it possible to compile the generated driver with a plain host compiler and test the
// show/store logic against a register file in RAM.
// All the '<linux/...>' headers included by the generated driver are redirected to this file.
// -------------------------------------------------------------------------------------------------

#ifndef KERNEL_STUB_H
#define KERNEL_STUB_H

#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

typedef int8_t s8;
typedef uint8_t u8;
typedef uint32_t u32;
typedef int32_t s32;
// Like in the kernel: 64-bit types are "long long" on all architectures.
typedef long long s64;
typedef unsigned long long u64;

#define __iomem
#define __maybe_unused __attribute__((unused))
#define GFP_KERNEL 0

#define container_of(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))

// ---------------------------------------------------------------------------
// Device model and sysfs.
struct kobject
{
  int unused;
};

struct device
{
  struct kobject kobj;
  void *driver_data;
};

static inline const char *dev_name(const struct device *dev)
{
  (void)dev;
  return "stub";
}

// Records the attributes notified with 'sysfs_notify', separated by spaces.
static char stub_notified[1024];

static inline void sysfs_notify(struct kobject *kobj, const char *dir, const char *attr)
{
  assert(kobj != NULL);
  assert(strcmp(dir, "regs") == 0);
  strcat(stub_notified, attr);
  strcat(stub_notified, " ");
}

struct attribute
{
  const char *name;
  unsigned short mode;
};

struct device_attribute
{
  struct attribute attr;
  ssize_t (*show)(struct device *dev, struct device_attribute *attr, char *buf);
  ssize_t (*store)(struct device *dev, struct device_attribute *attr, const char *buf,
                   size_t count);
};

struct attribute_group
{
  const char *name;
  struct attribute **attrs;
};

static inline void *dev_get_drvdata(struct device *dev)
{
  return dev->driver_data;
}

#define sysfs_emit(buf, ...) sprintf(buf, __VA_ARGS__)
#define sysfs_emit_at(buf, at, ...) sprintf((buf) + (at), __VA_ARGS__)

// Like the kernel function: Equal, except for one optional trailing newline on either string.
static inline bool sysfs_streq(const char *s1, const char *s2)
{
  while (*s1 && *s1 == *s2) {
    s1++;
    s2++;
  }
  if (*s1 == *s2)
    return true;
  if (!*s1 && *s2 == '\n' && !s2[1])
    return true;
  if (*s1 == '\n' && !s1[1] && !*s2)
    return true;
  return false;
}
#define dev_err(dev, ...) ((void)(dev))

// ---------------------------------------------------------------------------
// Locking. Checks that lock/unlock calls are balanced.
struct mutex
{
  int locked;
};

static inline void mutex_init(struct mutex *lock)
{
  lock->locked = 0;
}

static inline void mutex_lock(struct mutex *lock)
{
  assert(!lock->locked);
  lock->locked = 1;
}

static inline void mutex_unlock(struct mutex *lock)
{
  assert(lock->locked);
  lock->locked = 0;
}

// ---------------------------------------------------------------------------
// Register access. Counts accesses so that tests can check for unwanted bus traffic.
static int stub_num_reads = 0;
static int stub_num_writes = 0;

static inline u32 ioread32(const void *addr)
{
  stub_num_reads++;
  return *(const volatile u32 *)addr;
}

static inline void iowrite32(u32 value, void *addr)
{
  stub_num_writes++;
  *(volatile u32 *)addr = value;
}

// ---------------------------------------------------------------------------
// Helpers.
static inline s32 sign_extend32(u32 value, int index)
{
  u8 shift = 31 - index;
  return (s32)(value << shift) >> shift;
}

// Like the kernel functions: Accept one trailing newline, nothing else.
static inline int stub_check_end(const char *end)
{
  if (*end == '\n')
    end++;
  return *end == '\0' ? 0 : -EINVAL;
}

static inline int stub_is_space(char c)
{
  return c == ' ' || (c >= '\t' && c <= '\r');
}

static inline int kstrtos64(const char *s, unsigned int base, s64 *res)
{
  char *end;
  long long value;

  // Unlike strtoll(), the kernel does not accept leading whitespace.
  if (*s == '\0' || *s == '\n' || stub_is_space(*s))
    return -EINVAL;
  errno = 0;
  value = strtoll(s, &end, (int)base);
  if (stub_check_end(end))
    return -EINVAL;
  if (errno == ERANGE)
    return -ERANGE;
  *res = value;
  return 0;
}

static inline int kstrtou32(const char *s, unsigned int base, u32 *res)
{
  char *end;
  unsigned long long value;

  // Unlike strtoull(), the kernel does not accept leading whitespace or a minus sign.
  if (*s == '\0' || *s == '\n' || *s == '-' || stub_is_space(*s))
    return -EINVAL;
  errno = 0;
  value = strtoull(s, &end, (int)base);
  if (stub_check_end(end))
    return -EINVAL;
  if (errno == ERANGE || value > UINT32_MAX)
    return -ERANGE;
  *res = (u32)value;
  return 0;
}

// ---------------------------------------------------------------------------
// Platform device.
struct resource
{
  size_t start;
  size_t end;
};

static inline size_t resource_size(const struct resource *res)
{
  return res->end - res->start + 1;
}

struct platform_device
{
  struct device dev;
  // Stand-in for the memory-mapped register space.
  void *regs;
  struct resource res;
};

#define MAX_ERRNO 4095
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-MAX_ERRNO)
#define PTR_ERR(ptr) ((long)(intptr_t)(ptr))

static inline void *devm_kzalloc(struct device *dev, size_t size, int flags)
{
  (void)dev;
  (void)flags;
  return calloc(1, size);
}

static inline void *devm_platform_get_and_ioremap_resource(struct platform_device *pdev,
                                                           unsigned int index,
                                                           struct resource **res)
{
  assert(index == 0);
  *res = &pdev->res;
  return pdev->regs;
}

static inline void platform_set_drvdata(struct platform_device *pdev, void *data)
{
  pdev->dev.driver_data = data;
}

// ---------------------------------------------------------------------------
// Interrupts. The interrupt number returned by 'platform_get_irq_optional' is set by the test,
// the registered handler is stored so that the test can call it.
typedef enum
{
  IRQ_NONE,
  IRQ_HANDLED,
} irqreturn_t;

typedef irqreturn_t (*irq_handler_t)(int irq, void *dev_id);

static int stub_irq = -ENXIO;
static irq_handler_t stub_irq_handler;
static void *stub_irq_dev_id;

static inline int platform_get_irq_optional(struct platform_device *pdev, unsigned int num)
{
  (void)pdev;
  assert(num == 0);
  return stub_irq;
}

#define IRQF_ONESHOT 0x00002000

// The handler must run in a thread, since 'sysfs_notify' may sleep.
// A threaded interrupt without primary handler requires IRQF_ONESHOT.
static inline int devm_request_threaded_irq(struct device *dev, unsigned int irq,
                                            irq_handler_t handler, irq_handler_t thread_fn,
                                            unsigned long irqflags, const char *devname,
                                            void *dev_id)
{
  assert(dev != NULL && devname != NULL);
  assert((int)irq == stub_irq);
  assert(handler == NULL);
  assert(thread_fn != NULL);
  assert(irqflags == IRQF_ONESHOT);
  stub_irq_handler = thread_fn;
  stub_irq_dev_id = dev_id;
  return 0;
}

struct of_device_id
{
  const char *compatible;
};

struct platform_driver
{
  int (*probe)(struct platform_device *pdev);
  struct
  {
    const char *name;
    const struct of_device_id *of_match_table;
    const struct attribute_group **dev_groups;
  } driver;
};

#define MODULE_DEVICE_TABLE(type, name)
#define module_platform_driver(driver) \
  static struct platform_driver *stub_driver __attribute__((unused)) = &driver
#define MODULE_DESCRIPTION(text)
#define MODULE_LICENSE(text)

#endif // KERNEL_STUB_H
