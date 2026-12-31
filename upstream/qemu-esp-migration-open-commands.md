# QEMU: a migration or a snapshot in the middle of a SCSI command of the ESP loses the command

Material for a bug report to QEMU. Everything here was seen with a qtest on plain QEMU 11.1.3. pve-qemu has fixes
of our own as `debian/patches/wsh/0567-hw-scsi-esp-start-no-I-O-while-the-VM-is-stopped.patch` to
`0571-hw-scsi-esp-go-on-with-a-command-from-an-older-QEMU.patch`, and the qtest `esp-migrate-test` in `0572` (in
`submodules/pve-qemu.patch`). QEMU doesn't take AI-generated code, so this note describes the changes for
patches written by hand. None of it is from LEMU.

- **Affected:** QEMU 11.1.3; the code is the same in master on 2026-12-29 (`a8576ec`). Not bisected. Tested: `SS-5`,
  `am53c974`, `dc390`, `q800`, `magnum`. The other sun4m machines and `next-cube` use the same code.
- **Tracker:** no issue found on 2026-12-31 for `vmstate_esp`, `async_len` or a migration of the `am53c974`. The
  mailing list was not searched. #4164 is about the checks of `vmstate_esp`'s old fields, another matter.
- **Who to tell:** `MAINTAINERS` "SCSI", and the machines'.

The guest sees a command that never ends. Its driver times out, resets the bus and tries again. We saw that with
OpenBSD 8.0 under disk load in 4 of 30 snapshots, 57 seconds each, on a machine that is not in QEMU (Sun Ultra 2,
with the same `esp.c`).

## 1. The data in the controller is not saved

`async_buf` and `async_len` are what is left of the request's data while the guest sets up its next transfer.
`vmstate_esp` has neither. After the load `async_len` is 0. The next Transfer Information in a data phase then waits
in `esp_do_dma()` or `esp_do_nodma()` for `esp_transfer_data()`, which has been called already.

To see it: READ(10) of a few sectors on an `SS-5`, wait for the interrupt that announces the data phase, migrate,
then transfer the data. No interrupt comes. It is the same for a write, and in the middle of the data.

Fix: a subsection, sent only when `async_len` isn't 0, with the data itself. The SCSI devices save the data of
reads and writes of the disk only: `scsi_disk_emulate_read_data()` sets `iov_len` to 0 when it hands over the
data of INQUIRY, and the target's own requests (REPORT LUNS) save nothing. For a write, the place in the request's
buffer is only known once the device is loaded, after the controller.

## 2. The controller starts I/O while the VM is stopped: wrong data after a live migration

`vm_stop()` drains the disks. A completion in that drain comes to `esp_transfer_data()`, which goes on with an open
DMA transfer, and `esp_do_dma()` calls `scsi_req_continue()` for the next part. That I/O runs while the VM is
stopped. In the qtest a read of 600 sectors in one DMA transfer, migrated while its second part of 128 KiB was under
way, ended with good status on the other side, and the guest's memory lacked a part of the data: it was written
after the RAM had been sent. Seen on `SS-5` and `am53c974`. HMP `savevm` was not affected.

A transfer has to span more than two parts of the disk's DMA buffer for that, over 256 KiB. We have not seen it with a
guest.

Fix: `scsi_req_retry()` instead of `scsi_req_continue()` when `runstate_is_running()` is false. The SCSI layer saves
that and goes on when the VM runs.

## 3. `esp-pci` has no `load_request`

`esp_pci_scsi_info` lacks it, `sysbus_esp_scsi_info` has it. The request comes with the VM, and `current_req` stays
NULL and `req->hba_private` too. The command is lost, and when the guest resets the bus, QEMU ends:
`esp_request_cancelled()` reads `s->current_req` with `s` NULL (SIGSEGV).

Fix: the same function for both.

## 4. Smaller parts of the state

- `dma_enabled` isn't saved, and `sparc32_dma` and `esp-pci` tell the ESP about a change only. With `esp-pci` a guest that
  enabled the DMA before the migration and writes the command after it waits forever. On sun4m a new QEMU starts with it
  on, so a command given before the DMA is enabled runs at once, to the address that was there before. Fix: set it from the DMA engine's register in
  its `post_load`.
- `dma_cb` isn't saved: a command that was written before the DMA was enabled is lost. Fix: a number for the function,
  in the subsection.
- `current_dev` isn't set after a load between the selection and the command (Select with ATN and Stop): the command
  is dropped. Fix: look the target up again.
- `tchi_written` isn't saved. The transfer count's high byte reads as the chip's ID after the load, and the guest gets
  a wrong residue.
