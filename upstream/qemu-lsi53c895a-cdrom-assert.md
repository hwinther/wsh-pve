# QEMU: a SCSI CD-ROM command on a busy LSI 53C895A ends QEMU (`blk_lock_medium`)

Material for a bug report to QEMU. Seen on plain QEMU 11.1.3. pve-qemu has the fix as
`debian/patches/wsh/0513-block-backend-let-blk_lock_medium-and-blk_eject-run.patch`, with the qtest `cd-after-io` in
`wsh/0514-tests-qtest-test-CD-ROM-commands-of-the-LSI-53C895A.patch` (both in `submodules/pve-qemu.patch`).

**The fix itself doesn't go to QEMU from here.** LEMU changed the same two words before us (in
[`9921aba710`](https://github.com/tenox7/lemu/commit/9921aba710), its import of the IA-64 target), and
QEMU doesn't take AI-generated code. The bug and how to reproduce it are independent of LEMU.

- **Affected:** QEMU 11.1.3; the code is the same in master on 2026-12-26 (`90f5102`). Not bisected.
- **Tracker:** no issue found for `blk_lock_medium` on 2026-12-26. The mailing list was not searched.
- **Who to tell:** `MAINTAINERS` "SCSI" and "Block layer core".

## What we saw

A Linux guest (Alpine 3.24, x86_64, KVM) with three `scsi-hd` and one `scsi-cd` on an `lsi53c895a`. The
disks are busy with writes and the guest opens `/dev/sr0`:

```
qemu-system-x86_64: block/block-gen.c:1692: blk_lock_medium: Assertion `!qemu_in_coroutine()' failed.
```

QEMU ended about one second after the CD-ROM was first opened, in 5 runs of 5. With the fix it stayed up
in 5 runs of 5, 60 seconds of load each.

## Cause

`blk_lock_medium()` and `blk_eject()` are `co_wrapper` functions, which must not be called in a coroutine.
`scsi-disk` calls them while it starts PREVENT ALLOW MEDIUM REMOVAL and START STOP UNIT.

A controller may start a command in a coroutine: the callback of `blk_aio_preadv()` and its siblings runs in
one. `lsi_command_complete()` and `lsi_transfer_data()` go on with the chip's SCRIPTS from there, and when the
driver has another command queued, SCRIPTS select its target and send it at once. If that command is one of
the two above, the assertion fails.

The other functions of `include/system/block-backend-io.h` that device models call from both sides
(`blk_is_inserted()`, `blk_getlength()`, `blk_ioctl()`, `blk_flush()`) are `co_wrapper_mixed` already. The
two should be as well.

## Reproduce

By qtest, without a guest: a SCRIPTS program that reads a block from a disk, waits for the reselection, ends
the command and then sends `1e 00 00 00 01 00` to a `scsi-cd`. The disk needs a delay, so that the read ends in
the callback: `-blockdev null-co,node-name=n,size=1048576,latency-ns=50000000`.
