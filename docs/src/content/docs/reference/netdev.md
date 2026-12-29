---
title: Network Device Reference
description: A reference page for the network device hardware panel.
---

QEMU provides various network devices that emulate different network hardware configurations. These devices allow virtual machines to communicate with each other and with the outside world.

This reference page outlines the network devices made available by the WSH PVE patches and their key characteristics.

## WSH PVE added devices

- ne2k_pci - RTL8029 NE2000 PCI, perhaps the most widely supported NIC on older systems
- pcnet - AMD PCnet FAST, an alternative to ne2k but the implementation does not seem to be as stable so use it as a last resort
- sunhme - Sun Happy Meal (sparc64 only), the Ultra 5's own NIC and the default for sparc64; NetBSD/sparc64 also drives virtio, e1000, rtl8139 and ne2k_pci (pcnet has no NetBSD/sparc64 driver). The Sun Ultra 2 takes one, its built-in one, and no other model
- lance - Lance Am7990 (sparc only), this is the only network card that will work with 32bit sparc - it is hardcoded into the machine implementation
- vnet - Virtual network device (sparc64 `sun4v-ldom` only, and the only model it takes): the logical domain's `vnet`, on a virtual switch inside QEMU; at most four
