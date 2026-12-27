# QEMU: migrating a VM with busy disks on the LSI 53C895A ends QEMU, or breaks the guest later

Material for a bug report to QEMU. Everything here was seen on plain QEMU 11.1.3. pve-qemu has fixes of our
own as `debian/patches/wsh/0516-hw-scsi-lsi53c895a-start-no-I-O-while-the-VM-is-stop.patch`,
`0518-hw-scsi-lsi53c895a-save-the-open-reads-and-writes-wi.patch` and
`0520-hw-scsi-lsi53c895a-go-on-with-a-command-from-an-olde.patch`, each with a qtest in the patch after it (in
`submodules/pve-qemu.patch`). QEMU doesn't take AI-generated code, so this note describes the changes for
patches written by hand. LEMU has a different fix for the first problem (it refuses the migration); ours
isn't based on it.

- **Affected:** QEMU 11.1.3; the code is the same in master on 2026-12-26 (`90f5102`). Not bisected.
- **Tracker:** no issue found on 2026-12-26 for `lsi_pre_save`, `lsi_request_cancelled` or a migration of the
  `lsi53c895a`. The mailing list was not searched.
- **Who to tell:** `MAINTAINERS` "SCSI".

The guest is Linux (Alpine 3.24, x86_64, KVM) with three `scsi-hd` on an `lsi53c895a`, all busy with buffered
writes, and live migration between two QEMUs on one host.

## 1. Open commands: an assertion in `lsi_pre_save()`

```
lsi_pre_save: Assertion `QTAILQ_EMPTY(&s->queue)' failed.
lsi_pre_save: Assertion `s->current->dma_buf == NULL' failed.
```

The controller has no saved state for a command that waits for the bus with its data, or that is on the bus
with a part of it transferred. The disks do save their part of the request.

To refuse the migration (`-EBUSY`) is not enough. In our test 6 of 8 attempts were refused under load, and then
the source ended with the assertion of the next section.

Fix: a `load_request` for the controller and a subsection, sent only when there are such commands, with the
tag, the position in the data and the direction of each. Requests with I/O under way that can't be started
again are refused with a message through `pre_save_errp`.

## 2. The controller starts I/O while the VM is stopped

```
bdrv_co_write_req_prepare: Assertion `!(bs->open_flags & BDRV_O_INACTIVE)' failed.
```

`vm_stop()` drains the disks. The completions run in that drain, and the controller goes on with SCRIPTS from
them: it starts the next command of the driver's queue, or the next part of a long one. The block backend
parks these requests until the drain ends, then starts them. By then the images may be inactive (the
assertion), or the device state is saved with a request that is still under way.

Fix: note the stop with a VM change state handler and hold what would start I/O: a SELECT, the DMA of a write,
and the next part of a read.

## 3. A command that was under way never ends, and the bus reset after it ends QEMU

The result of 2 when nothing asserts. The new QEMU gets the disk's request, but `lsi53c895a` has no
`load_request`, so `req->hba_private` is NULL and nothing ends the command. The guest waits for its timeout and
resets the bus:

```
SIGSEGV in lsi_request_cancelled(), at address 0x20: lsi_request_orphan() with p == NULL
```

Seen in 2 runs of 3 with plain QEMU on both sides, 117 and 160 seconds after the start and after five
migrations that all reported success. The third run ended with the assertion of section 2 in its first
migration.

Fix: 1 and 2 keep it from happening. For a stream from a QEMU without them, take the request back as the
command on the bus, start a read or write again from its beginning (the guest has no answer yet), and end
anything else with ABORTED COMMAND.

That can't repair a stream in which the controller finished a command after the RAM had been saved: its
completion is missing in the guest's memory. Of 9 snapshots with RAM that we took under load with a QEMU
without the fixes, 6 went on, in one the guest lost its disks, and in two Linux panicked in `sym53c8xx`. In the
saved memory of those two, one and three completions were missing from the driver's queue. Only the
fix for 2, on the source, helps there.

## 4. A FUA write that comes with the VM is no longer one (`scsi-disk`, any controller)

`SCSIDiskReq.need_fua` is set in `scsi_disk_dma_command()` and isn't in the saved state. A request that is loaded and
done again never passes there, so it is written without `BDRV_REQ_FUA`. In plain QEMU that takes a write that
stopped the VM with an error (`werror=stop`) and a migration before `cont`. Found by reading the code; the qtest
`migrate/busy` with the trace event `blk_co_pwritev` shows the flag kept with the fix, `wsh/0515-hw-scsi-scsi-disk-keep-FUA-for-a-write-that-comes-wi.patch`.

Fix: `r->need_fua = sdc->need_fua(&req->cmd)` in `scsi_disk_load_request()`.
