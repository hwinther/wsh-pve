# QEMU: a disk error for a command the LSI 53C895A has disconnected ends the guest, and a reset ends QEMU

Material for a bug report to QEMU. Seen on plain QEMU 11.1.3. pve-qemu has a fix as
`debian/patches/wsh/0524-hw-scsi-lsi53c895a-let-a-command-that-fails-while-di.patch`, with qtests in
`wsh/0525-tests-qtest-test-read-errors-of-disconnected-LSI-53C.patch` (both in `submodules/pve-qemu.patch`).

**The fix itself doesn't go to QEMU from here.** The way is LEMU's (its IA-64 target by syunnPC, imported in
[`9921aba710`](https://github.com/tenox7/lemu/commit/9921aba710)), and QEMU doesn't take AI-generated code.
The bug and how to reproduce it are independent of LEMU.

- **Affected:** QEMU 11.1.3. Not bisected, no search of the tracker for this one.
- **Who to tell:** `MAINTAINERS` "SCSI".

```
lsi_soft_reset: Assertion `QTAILQ_EMPTY(&s->queue)' failed.
```

A read of a disk that takes a while disconnects, and its request waits in `s->queue`. When the read fails and the
error goes to the guest (`rerror=report`), the request completes without a call of `lsi_transfer_data()`.
`lsi_command_complete()` takes every completion for the command on the bus (`s->current`). So

- a driver that waits for a reselection sees a status phase from a target that is not connected;
- when another target is on the bus, that command gets the failed one's status;
- when SCRIPTS are stopped, they go on after the `INT` they stopped at;
- the request stays in the queue, and the next reset of the controller runs into the assertion.

## With a guest

Alpine 3.24.4 (x86_64, KVM, `sym53c8xx`), three busy `scsi-hd` with one bad sector each (`blkdebug` over qcow2,
`inject-error.0.sector=`), and a program that reads over it again and again:

| 60 s, one bad sector per disk | before | after |
| --- | --- | --- |
| three busy disks | Linux panics in `sym_interrupt()` within a minute; QEMU ends in the reset when it reboots: 3 of 3 runs | 3 of 3 runs fine: the program gets the error every time, the other data is right, no abort and no reset |

"Before" is pve-qemu 11.1.3-7+wsh11. Plain QEMU 11.1.3 did the same in the one run it got.

## With a qtest

A SCRIPTS program with one READ(6) of a disk made like this, then a SCSI bus reset (SCNTL1.RST), then a chip
reset (ISTAT0.SRST):

```
-blockdev null-co,node-name=n,size=1048576
-blockdev blkdebug,node-name=d,image=n,inject-error.0.event=none,inject-error.0.iotype=read,inject-error.0.errno=5
-device lsi53c895a -device scsi-hd,drive=d,scsi-id=0
```

## What a fix has to do

The target reselects, as for data, and goes to the status phase after IDENTIFY and the queue tag. The request
is out of the device's list by then, so the controller drops it itself in a bus reset, a chip reset and for the
abort messages, and saves it for a migration.

Once the guest gets the status, `qemu-lsi53c895a-dstat-intf.md` is the next thing it runs into.
