# QEMU: a disk error for a command the LSI 53C895A has disconnected, then a reset, ends QEMU

Material for a bug report to QEMU. Not fixed here (`ROADMAP.md`, "Known and not fixed"). Found by reading the
code and reproduced with a qtest on plain QEMU 11.1.3 on 2026-12-26; not seen with a guest.

- **Affected:** QEMU 11.1.3. Not bisected, no search of the tracker for this one.
- **Who to tell:** `MAINTAINERS` "SCSI".

```
lsi_soft_reset: Assertion `QTAILQ_EMPTY(&s->queue)' failed.
```

A read of a disk that takes a while disconnects, and its request waits in `s->queue`. When the read fails and the
error goes to the guest (`rerror=report`), the request completes without a call of `lsi_transfer_data()`.
`lsi_command_complete()` takes every completion for the command on the bus (`s->current`), so the request stays
in the queue. The driver's reset of the chip then runs into the assertion.

## Reproduce

A SCRIPTS program with one READ(6) of a disk made like this, then a SCSI bus reset (SCNTL1.RST), then a chip
reset (ISTAT0.SRST):

```
-blockdev null-co,node-name=n,size=1048576,latency-ns=50000000
-blockdev blkdebug,node-name=d,image=n,inject-error.0.event=none,inject-error.0.iotype=read,inject-error.0.errno=5
-device lsi53c895a -device scsi-hd,drive=d,scsi-id=0
```
