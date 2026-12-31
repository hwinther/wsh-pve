---
title: Machine Reference
description: A reference page for the machine hardware panel.
---

QEMU provides several machine types that emulate different hardware configurations. Two commonly used machine types are `i440fx` and `q35`.

## i440fx

The `i440fx` machine type emulates the Intel 440FX chipset, which was commonly used in PCs in the late 1990s. It provides a traditional PCI bus and is suitable for running older operating systems and software that expect this type of hardware.

- **Advantages**:
  - Wide compatibility with older operating systems.
  - Stable and well-tested.

- **Disadvantages**:
  - Limited support for modern hardware features.
  - May not perform as well with newer operating systems.

## q35

The `q35` machine type emulates the Intel Q35 chipset, which provides a more modern hardware configuration with support for PCI Express (PCIe). This machine type is suitable for running newer operating systems and software that can take advantage of modern hardware features.

- **Advantages**:
  - Better performance with newer operating systems.
  - Support for modern hardware features like PCIe.

- **Disadvantages**:
  - May have compatibility issues with older operating systems.
  - Less mature and tested compared to `i440fx`.

## PVE WSH additions

In addition to `i440fx` and `q35` (x86_64), the WSH patches expose machine types for the other architectures in the Machine selector:

- **virt** — the QEMU `virt` machine, used for `aarch64` guests.
- **SS-5** (default), **SS-10**, **SS-20**, **LX**, **SS-600MP** — the SPARCstation (and SPARCserver 600MP) machines for `sparc` guests (see the [supported profiles](/guides/sparc/#supported-sparc32-profiles); the LX runs only its own PROM, with a serial console; the SS-600MP OpenBIOS or its own PROM, with one CPU, for SunOS 4.1.2 and, under its own PROM, Solaris 2.1-2.5.1).
- **sun** — the Sun machine family for `sparc64` (sun4u) guests.
- **sun4v-ldom (logical domain)** — the other `sparc64` machine: a sun4v (UltraSPARC T1) logical
  domain with only virtual devices, for Solaris 10 with up to 4 CPUs. Picking it limits the rest of
  the wizard and the Hardware editors to what it takes: virtual disks on SCSI `scsi0`-`scsi15`, the
  `vnet` NIC, the hypervisor console on `serial0` (see
  [sun4v-ldom](/guides/sparc/#sun4v-ldom-a-logical-domain)).
- **Sun Ultra 2** (`ultra2`) — a `sparc64` workstation with SBus. It needs Sun's OpenBoot 3.25 PROM, which
  this repository's `pve-qemu-kvm` has, and takes one or two CPUs, SCSI disks and one `sunhme` (see
  [The Sun Ultra 2](/guides/sparc/#the-sun-ultra-2)).

The available machine types are filtered by the guest's [architecture](/reference/architecture/); selecting a non-default architecture switches the machine list accordingly.

### SCSI IRQ delay (sparc32)

On a sparc32 VM, the Machine editor has **SCSI IRQ delay (µs)** behind the **Advanced** checkbox. It
writes the `esp-irq-latency` key of `machine` (`machine: SS-5,esp-irq-latency=500`). It delays the
interrupt of the SCSI controller (the ESP) by that many microseconds. It is off by default, only
NeXTSTEP 3.3 and OPENSTEP 4.2 need it (at 500), and it makes every disk command about 2 ms slower.
Other architectures refuse it. See the [SPARC guide](/guides/sparc/#scsi-interrupt-delay-esp-irq-latency).

### Legacy BIOS memory layout (x86)

On an x86 VM, the Machine editor has **Legacy BIOS memory layout** behind the **Advanced** checkbox.
It writes the `legacy-bios-layout` key of `machine` (`machine: pc,legacy-bios-layout=1`): the NICs get
no option ROM (`romfile=`, so they can't network-boot) and QEMU's APIC loads no vapic ROM
(`-global apic-common.vapic=off`). The upper memory that SeaBIOS leaves free behind the VGA BIOS grows
from 110K to 124K with one `ne2k_pci`, and EMM386 makes 114-118K of it one UMB instead of 98-102K.
It is for DOS and other real-mode guests; other architectures and OVMF refuse it. See the
[DOS guide](/guides/dos/#legacy-bios-memory-layout).

## Further reading

- Read [about q35](https://wiki.qemu.org/Features/Q35) in the QEMU documentation
