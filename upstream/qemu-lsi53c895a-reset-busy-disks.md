# QEMU: a reset of the LSI 53C895A with two busy disks ends QEMU

Material for a bug report to QEMU. Seen on plain QEMU 11.1.3 with a qtest. pve-qemu has the fix as
`debian/patches/wsh/0526-hw-scsi-lsi53c895a-stop-SCRIPTS-while-the-disks-are.patch`, with the qtest
`reset-busy` in `wsh/0527-tests-qtest-test-resets-of-the-LSI-53C895A-with-busy.patch`.
QEMU doesn't take AI-generated code, so this note describes the change.

- **Affected:** QEMU 11.1.3. Not bisected, no search of the tracker.
- **Who to tell:** `MAINTAINERS` "SCSI".

```
lsi_soft_reset: Assertion `QTAILQ_EMPTY(&s->queue)' failed.
```

A reset of the chip (ISTAT0.SRST) or of the machine resets the devices on the SCSI bus first, one after the
other. `scsi_device_purge_requests()` cancels a disk's requests and drains it. In that drain another disk's
read can end; `lsi_transfer_data()` reselects, and SCRIPTS go on to the end of that command and to the next one
in the driver's queue. If that is for the disk that has just been purged, nobody cancels it, and the
controller's own reset finds it in the queue. No I/O error is needed.

Reproduce: two `null-co` disks with `latency-ns` 50 ms and 200 ms, a program that reads from both, waits for the
first and then sends one more read to the other, and a chip reset right after the start. Which disk has to be the
faster one depends on the order in which the bus resets them.

With a guest: Alpine 3.24.4 under KVM with three busy disks (direct I/O, 64 KiB, four at a time) and a
`system_reset` over QMP. QEMU ended in 1 of 49 resets with

```
lsi_soft_reset: Assertion `!s->current' failed.
```

which is the same fault with the new command still on the bus. With the fix 60 of 60 were fine. It is too rare in
a guest for these numbers to prove the fix; the qtest does that. 18 resets with buffered I/O didn't show it.

Fix: stop SCRIPTS (the timer, `s->waiting`, and a flag that `lsi_execute_script()` looks at) in the enter phase
of the reset, which comes before the devices' hold phase, and around `bus_cold_reset()` in SCNTL1.RST.
