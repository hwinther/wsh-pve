# QEMU: a read of the LSI 53C895A's DSTAT doesn't clear it while INTF is set, and Linux hangs

Material for a bug report to QEMU. The code is in plain QEMU 11.1.3 and in the first version of the model
(2006); the qtest fails there. The hang was seen with our build. pve-qemu has the fix as
`debian/patches/wsh/0528-hw-scsi-lsi53c895a-clear-DSTAT-when-it-is-read-also.patch`, with the qtest
`dstat-intf` in `wsh/0529-tests-qtest-test-DSTAT-of-the-LSI-53C895A-with-INTF.patch`.
QEMU doesn't take AI-generated code, so this note describes the change.

- **Who to tell:** `MAINTAINERS` "SCSI".

`lsi_reg_readb()` clears `s->dstat` only when ISTAT0.INTF is clear. SCRIPTS go on after an interrupt on the fly
(`INTFLY`), so an `INT` can follow before the driver has seen INTF. Linux's `sym_interrupt()` clears INTF once
and then reads DSTAT and ISTAT until DIP and SIP are gone. If INTF comes back in between, DIP never goes away:

```
rcu: INFO: rcu_preempt detected stalls on CPUs/tasks:
RIP: 0010:ioread8+0x43/0x80
  sym_interrupt+0xc4/0x19d0 [sym53c8xx]
```

`sym53c8xx` uses `INTFLY` for each command that ends well and `INT` for one with another status. A bad sector on
one of three busy disks was enough: with the failed command's status
delivered correctly, the guest hung in 3 of 3 runs. Plain QEMU doesn't get that far, see
`qemu-lsi53c895a-error-while-disconnected.md`.

Fix: clear `s->dstat` on every read, as the chip does. INTF keeps the interrupt up until the driver clears it.
