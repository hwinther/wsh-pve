# Our patches in LEMU

Where each patch this repository carries sits in [LEMU](https://github.com/tenox7/lemu), Antoni
Sawicki's QEMU fork for vintage machines. Our own patches are offered to LEMU from the fork
[hwinther/lemu](https://github.com/hwinther/lemu) as pull requests. LEMU merged these, so the
table gives the commits on LEMU's `master`:

- [tenox7/lemu#1](https://github.com/tenox7/lemu/pull/1): the pve-qemu patches `wsh/0001`-`0039`
  (`debian/patches/wsh/`) but `wsh/0030`; merged, rebased, so its 27 commits have new hashes on
  LEMU's `master`. Two of the 27 exist only in LEMU: `d36502293e`, a functional test that boots
  NetBSD on sun4m and sun4u, and `1ae9cc57ca`, notes on the Solaris idle options and a sun4u
  folder in LEMU's `machines/`. The 25 wsh patches of ours in it keep
  `Forwarded: https://github.com/tenox7/lemu/pull/1` and also have `Applied-Upstream:` with their
  commit on LEMU's `master` (DEP-3 fields; "upstream" here is LEMU, not QEMU).
- [tenox7/lemu#5](https://github.com/tenox7/lemu/pull/5): `wsh/0122`-`0129`, the CS4231's PI and
  PMI at the codec's time (0122-0123, written in LEMU first and carried here with `Origin:`
  lines), the codec's INT status bit and I24's PI with the APC's playback interrupts (0124-0125,
  for Linux's `snd-sun-cs4231`), a status register write that clears PI, CI and TI in I24
  (0126-0127) and a stop in the middle of a buffer (0128-0129). 0124-0129 are ours, written here
  on LEMU's CS4231 (0028, 0122) to the LEMU maintainer's requirements.
- [tenox7/lemu#18](https://github.com/tenox7/lemu/pull/18): `wsh/0170` and `0192`-`0193` (AC97
  and GUS).
- [tenox7/lemu#19](https://github.com/tenox7/lemu/pull/19): the sun4u patches `wsh/0042`-`0046`,
  `0068`-`0072`, `0110`-`0115`, `0133`-`0140` and `0200`-`0206`.
- [tenox7/lemu#20](https://github.com/tenox7/lemu/pull/20): the sun4m patches `wsh/0040`-`0041`,
  `0047`-`0050`, `0053`-`0062`, `0066`-`0067`, `0120`-`0121`, `0141`-`0152` and `0208`-`0210`.
  `wsh/0059`-`0060` (sun4m NVRAM) are LEMU's port onto its own `m48t59` storage (`wsh/0073` here,
  LEMU's `ae4bb79885` and `4b98747213`); wsh-pve then took that form.
- [tenox7/lemu#32](https://github.com/tenox7/lemu/pull/32): `wsh/0207`.
- [tenox7/lemu#33](https://github.com/tenox7/lemu/pull/33): `wsh/0194`-`0195` and `0211`-`0214`.
- [tenox7/lemu#34](https://github.com/tenox7/lemu/pull/34): LEMU's MCP bridge on Windows; no
  patch of this repository.
- [tenox7/lemu#35](https://github.com/tenox7/lemu/pull/35): the SS-600MP series, merged on
  2026-12-18 as [`e463d30062`](https://github.com/tenox7/lemu/commit/e463d30062): `wsh/0063`-`0065`,
  `0153`-`0161` and `0171`-`0189` (31 commits, same order), `wsh/0262`'s code as
  [`83fd9cc669`](https://github.com/tenox7/lemu/commit/83fd9cc669) with the test
  [`9af50d8b8e`](https://github.com/tenox7/lemu/commit/9af50d8b8e), OpenBIOS 0028 as
  [`7e8ee7b377`](https://github.com/tenox7/lemu/commit/7e8ee7b377), a rebuilt openbios-sparc32
  ([`f802cacb51`](https://github.com/tenox7/lemu/commit/f802cacb51)), a functional test at the
  sun4m prompt ([`b2d17fe81f`](https://github.com/tenox7/lemu/commit/b2d17fe81f)) and notes in
  `machines/sun4m` ([`0bf46cc263`](https://github.com/tenox7/lemu/commit/0bf46cc263)). `wsh/0190`-`0191`
  (`mxcc-stream-rdy`) were left out, as #30 gives every MXCC machine the RDY bit. The 32 wsh patches
  in it have `Forwarded: https://github.com/tenox7/lemu/pull/35` and `Applied-Upstream:` (since
  2026-12-18, LEMU intake r4).
- [tenox7/lemu#123](https://github.com/tenox7/lemu/pull/123) to [#127](https://github.com/tenox7/lemu/pull/127),
  merged on 2026-12-20 (LEMU's `master` at `ef5efa4f07` has them): #123 the sun4v-ldom leak
  ([`b86a419e6b`](https://github.com/tenox7/lemu/commit/b86a419e6b), carried here since r6 as `wsh/0377`), #124 `wsh/0264`-`0268` and
  `0275`-`0276` (the SAB 82532, the Ultra 5/10 board under OpenBoot, the tick compare), #125
  `wsh/0196`-`0199` and `0263` (the sunhme's MIF interrupt, the sabre's state per INO), #126
  `wsh/0279`-`0280` (the sun4m ESCC's paced tx interrupt) and #127 `wsh/0215`-`0217`, `0315`-`0316`
  and `0320`-`0321` (`linux-idle` on sun4m). Same order, one commit per patch; the code is the same
  but for the context of a `meson.build` line and two test comments (see the rows). These 21 patches
  have `Forwarded:` with their pull request and `Applied-Upstream:` since LEMU intake r6.
- [tenox7/lemu#30](https://github.com/tenox7/lemu/pull/30) (Jade Nekotenshi's SS-10/SS-20 work,
  with #29's pcnet, escc and scsi-disk commits), merged on 2026-12-14 as [`3cc3119ab6`](https://github.com/tenox7/lemu/commit/3cc3119ab66cf28b937b895421bc54258c13e2a1):
  not ours, carried here as one patch, `wsh/0256` (*LEMU origin*). Its DBRI replaces ours, so
  `wsh/0057`, `0066`-`0067` and `0210` (from #20 above) are gone from the series.
- The OpenBIOS patches, with `wsh/0030`: on 2026-12-11 LEMU's maintainer took nine commits of
  ours onto `master` (author kept, no pull request): [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a)
  (the sparc32 patches and a build script), [`a7e212372c`](https://github.com/tenox7/lemu/commit/a7e212372c)
  (`wsh/0030`), [`14e23612fa`](https://github.com/tenox7/lemu/commit/14e23612fa) (openbios-sparc32
  rebuilt), [`ef4217031a`](https://github.com/tenox7/lemu/commit/ef4217031a) (a functional test at
  the sun4m prompt), [`cbabdd0644`](https://github.com/tenox7/lemu/commit/cbabdd0644) (notes in
  `machines/sun4m`), [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) (the sparc64
  patches), [`e4783c6bbc`](https://github.com/tenox7/lemu/commit/e4783c6bbc) (openbios-sparc64
  rebuilt), [`2576fc956e`](https://github.com/tenox7/lemu/commit/2576fc956e) (a functional test
  at the sun4u prompt) and [`4e5d4588f7`](https://github.com/tenox7/lemu/commit/4e5d4588f7) (notes
  in `machines/sun4u`). LEMU's `machines/openbios/patches` now has our OpenBIOS 0001, 0003-0011,
  0013-0027 and 0029-0042, byte-identical.

Planned for LEMU: nothing at the moment. The three pairs that were planned (the Linux idle halt on
sun4m, the sabre's state per INO and the sunhme's MIF interrupt) are merged as #125 and #127
(above), with more of ours in #124 and #126. Kept below for the record, as it was planned:

1. `wsh/0215`-`0217`: the Linux 2.2-2.6 idle halt on sun4m; small and self-contained (`target/sparc`
   and `hw/sparc/sun4m.c`).
2. `wsh/0198`-`0199`: the sabre's interrupt state per INO; self-contained, sun4u only.
3. `wsh/0196`-`0197`: the sunhme's MIF interrupt; [tenox7/lemu#30](https://github.com/tenox7/lemu/pull/30),
   which it waited for, is merged (`wsh/0256` here). LEMU's own
   [`796f60ae89`](https://github.com/tenox7/lemu/commit/796f60ae89) (`wsh/0220` here) changes the read of the MIF status, `0196` the read of
   the global status register; they touch different functions and apply in either order (`0196`
   applies to LEMU's master `sunhme.c` with `patch -F0`).

Last compared on 2026-12-12, by the wsh-pve side: this repository's `main` at `c3c3b5a`, LEMU's
`master` at `8734e84680` (`aa4c6d00db`, the merge of #34, plus q800 floppy and SDL mouse commits
that touch no patch here) and `feat/ss600mp-fixes` at `a9433dff82`. The same day LEMU's sparc work
of 2026-12-11 on that `master` was taken in: `wsh/0218`-`0222` (`0218` an IDE property of
2026-12-01 that `0219` needs) and OpenBIOS 0043-0047 (*LEMU origin*
rows below). On 2026-12-12 also LEMU's x86 fixes for the APIC, the PS/2 mouse, the Cirrus and the
`cs4231a` were taken in, from `master` at `bdada69621`: `wsh/0223`-`0237`, in their own table
under "x86" below. On 2026-12-17 LEMU's sparc work of 2026-12-12 to 12-16 was taken in from `master` at
`4ce7fc6900`: `wsh/0240`-`0263` (*LEMU origin*, with our `0243`-`0244`, `0262` and `0263` on top)
and OpenBIOS 0048, and `wsh/0057`, `0066`-`0067` and `0210` dropped for #30's DBRI. On 2026-12-18 three
commits of 2026-12-16 for Solaris 2.1-2.5 on sun4m were taken in from `master` at `88d8e6fed6`:
`wsh/0269`-`0272` (*LEMU origin*; `0269` the part of an older `scsi-disk` commit that `0270`
needs). On 2026-12-18 (LEMU intake r4) LEMU's `master` at `ca1051ba43` was compared again: since
`88d8e6fed6` its only sparc work is #35, our SS-600MP series (above), so nothing was taken in; the
other commits are LEMU's MCP, m68k, Mac II, A/UX and HP 300 work and a qtest for LEMU's own
`screen-layout` QMP command. Shared sparc files that still differ from LEMU's were checked: the
differences are this repository's own patches, LEMU-only machines (sun4v; its `sun4v-ldom` was taken
on 2026-12-19 as `wsh/0325`-`0330`, Tiago Costa's commits), LEMU's MCP hooks, NeXT
SCSI changes in `esp.c`, or QEMU commits after 11.1 that LEMU carries (below). On 2026-12-19
(LEMU intake r5) `master` at `1aa297ddcb` was compared again: since `ca1051ba43` it has no sparc
work and nothing was taken in. The commits there that touch files we patch (ESCC, IDE, the TCG
translator) are listed under "In LEMU, not in wsh-pve"; the rest are LEMU's Lisa, Acorn, R3000
Jazz, OS/2 PPC, Mac, HP 300 and MCP work and three steps of its merge of a newer QEMU. On 2026-12-22 (LEMU intake r6) `master` at
`07a854bca5` was compared again, from `1aa297ddcb`: our #123-#127 are merged (above; `wsh/0377` taken
in), and of LEMU's own work `wsh/0376` (the sun4v console without a client), `wsh/0378` (the
sun4v-ldom `hwcap-list` from the CPU model) and, in the x86 table, `wsh/0381` (vmmouse) were taken in.
`wsh/0379`-`0380` are ours, found while taking them: the sun4v MMU and the context 0 indexes of
`wsh/0238`, and a qtest for both. What was not taken is under "In LEMU, not in wsh-pve" and in
[lemu-not-taken.md](lemu-not-taken.md). The sparc and sun4v files of the patched tree were then
compared with LEMU's `master`: what still differs is this repository's own patches, LEMU-only
machines and devices, LEMU's MCP hooks and the QEMU commits after 11.1 that LEMU carries (below). The rows were matched by
subject and then compared by content. Every patch up to `wsh/0330` has a row (the x86 ones taken
from LEMU in their own table), and so do `0320`-`0321` and `0376`-`0381`; `0317`-`0318`, `0322`-`0324`,
`0331`-`0369` and `0370`-`0375` (CS4231 and DBRI work, the FFB, the sabre's UPA64S INOs, the sparc FP fast path,
Linux 2.0's early idle loop, sun4u's explicit ASIs and power button; ours, not offered to LEMU) have none yet. The pve-qemu series uses
`wsh/0001`-`0056`, `0058`-`0065`, `0068`-`0073`, `0110`-`0115`, `0120`-`0161`, `0170`-`0209` and
`0211`-`0280`, `0283`-`0289`, `0300`-`0301`, `0315`-`0318` and `0320`-`0381`; the
numbers in between are not used (`wsh/0073` comes before `wsh/0059` in `debian/patches/series`). The code is the same as on
LEMU's `master` for every patch in LEMU but the deliberate differences in their rows, the
SS-600MP series and OpenBIOS 0028 included (#35). `wsh/0073`, `0218`-`0222`, `0223`-`0237`, `0240`-`0242`, `0245`-`0261` and `0269`-`0272` are LEMU's own
code. Not in LEMU: `wsh/0051`-`0052`, `0238`-`0239` (the sun4u context flush, 2026-12-12; not planned yet), `0243`-`0244` (that flush
with LEMU's range flush of `0242`), `0190`-`0191` (left out of #35, see their rows), `0273`-`0274`,
`0277`-`0278`, `0283`-`0289` and `0300`-`0301` (2026-12-18: the Solaris 2.2 idle halt, a TCG
page-lock fix, one-operand FPops, the SS-10's DBRI SpeakerBox codec and recording, the cg3's colour
map read-back; not offered to LEMU yet), `0317`-`0318`, `0322`-`0324`, `0331`-`0369` (above),
`0370`-`0375` (2026-12-22: explicit ASI_P/ASI_S at TL > 0 on sun4u, the CS4231's PI at the last
buffer's end, the sun4u power button; not offered to LEMU yet) and `0379`-`0380` (r6, see their rows). The rest of 2026-12-17/18's work (`0196`-`0199`, `0215`-`0217`,
`0263`-`0268`, `0275`-`0276`, `0279`-`0280`, `0315`-`0316`, `0320`-`0321`) is in LEMU since #123-#127. `wsh/0130`-`0132` are for PVE only. OpenBIOS 0012, a draft that did not work, is
gone; 0030 took its place.

Whether a patch that LEMU doesn't have would apply: on 2026-11-25 the pve-qemu patches were
applied in order with `patch` to LEMU's `master` of then; "applies" means without fuzz, line
offsets allowed. That covers `wsh/0051`-`0052`; the patches planned for LEMU are not checked yet.

**Columns:**
- **class**: as in [README.md](README.md): *ours*, *LEMU origin* or *built on LEMU*.
- **branch**: `master` with the pull request that took the patch, or the branch of hwinther/lemu
  it waits on.
- **status**: compares the added and removed lines, ignoring context and whitespace:
  - *equal*: the same change;
  - *accepted deviation*: differs only as described;
  - *pair only*: a LEMU commit we carry, so there is nothing to compare;
  - *not forwarded*: kept here only;
  - *planned for LEMU*: on its way to LEMU, with its place in the order above;
  - *not in LEMU*: on no LEMU branch; then whether it would apply to LEMU: *applies*, or *needs a
    port* and why, or *not checked yet*;
  - *not relevant to LEMU*: for PVE only, with the reason.

**Changed in review** (tenox7/lemu#1):
- `wsh/0031`: LEMU's SunOS 4.1.4 kit starts the SS-5 without `-machine audiodev` and plays on the
  host's default backend, so "no sound without an audiodev" was not taken. The codec now takes the
  default backend; when there is none it starts anyway, with one warning (`cs4231: no sound: no
  default audio driver available`). wsh-pve took that version. qemu-server always passes
  `-nodefaults`, which leaves QEMU no default backend, so on PVE an SS-5 without `audio0` still
  plays nothing and opens no host sound device; its start log now has that warning
  (`submodules/SPARC.md`, "Audio").
- `wsh/0032`: only its `cs_reset()` hunk changed, after 0031. Taken as well.
- `wsh/0038`: an accepted deviation, see its row.

This page is about sending our patches *to LEMU*. What may go to QEMU is decided by the rule in
[README.md](README.md), not here.

| wsh patch | class | LEMU commit subject | hash | branch | status |
|---|---|---|---|---|---|
| wsh/0001-esp.c-return-to-disconnected-mode-on-SCSI-bus-reset | ours | hw/scsi/esp: return to disconnected mode on a scsi bus reset | [`6d455e60aa`](https://github.com/tenox7/lemu/commit/6d455e60aa) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: code comment worded differently |
| wsh/0002-hw-char-escc-name-the-right-interrupt-when-both-chan | LEMU origin | hw/char/escc: name the right interrupt when both channels have one | [`699cc89f71`](https://github.com/tenox7/lemu/commit/699cc89f71) | master | pair only |
| wsh/0003-hw-char-escc-make-the-Sun-keyboard-s-lock-keys-and-k | LEMU origin | hw/char/escc: make the Sun keyboard's lock keys and key repeat work | [`c31ed88ba6`](https://github.com/tenox7/lemu/commit/c31ed88ba6) | master | pair only |
| wsh/0004-hw-char-escc-keep-the-Sun-mouse-in-step-when-the-gue | LEMU origin | hw/char/escc: keep the Sun mouse in step when the guest falls behind | [`181f0f5208`](https://github.com/tenox7/lemu/commit/181f0f5208) | master | pair only |
| wsh/0005-tests-qtest-test-the-Sun-keyboard-and-mouse-on-one-e | LEMU origin | tests/qtest: test the Sun keyboard and mouse on one escc | [`c7a18569f2`](https://github.com/tenox7/lemu/commit/c7a18569f2) | master | pair only |
| wsh/0006-hw-char-escc-lower-the-interrupt-when-the-guest-rese | LEMU origin | hw/char/escc: lower the interrupt when the guest resets a channel | [`c2c2781eb9`](https://github.com/tenox7/lemu/commit/c2c2781eb9) | master | pair only |
| wsh/0007-tests-qtest-am53c974-check-that-Select-with-ATN-work | ours | tests/qtest: am53c974: select with atn works after a scsi bus reset | [`5c9249aa96`](https://github.com/tenox7/lemu/commit/5c9249aa96) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: two code comments worded differently |
| wsh/0008-hw-display-cg3-take-screens-of-any-size-up-to-8-MB | LEMU origin | hw/display/cg3: take screens of any size up to 8 MB | [`527b934695`](https://github.com/tenox7/lemu/commit/527b934695) | master | pair only |
| wsh/0009-hw-sparc-sun4m-refuse-a-cg3-size-too-big-to-multiply | LEMU origin | hw/sparc/sun4m: refuse a cg3 size too big to multiply | [`5836ffc349`](https://github.com/tenox7/lemu/commit/5836ffc349) | master | pair only |
| wsh/0010-qemu-options-say-which-screen-sizes-the-cg3-takes | LEMU origin | qemu-options: say which screen sizes the cg3 takes | [`c2c6a828a3`](https://github.com/tenox7/lemu/commit/c2c6a828a3) | master | pair only |
| wsh/0011-hw-misc-slavio_misc-give-the-sun4m-APC-its-16-bytes- | ours | hw/misc/slavio_misc: give the sun4m apc its 16 bytes of registers | [`12f2249c17`](https://github.com/tenox7/lemu/commit/12f2249c17) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0012-target-sparc-halt-the-CPU-in-the-SunOS-4.1.4-idle-lo | LEMU origin | target/sparc: halt the CPU in the SunOS 4.1.4 idle loop | [`ff3dbc50bc`](https://github.com/tenox7/lemu/commit/ff3dbc50bc) | master | pair only |
| wsh/0013-hw-sparc-sun4m-add-the-sunos-idle-option-on-by-defau | LEMU origin | hw/sparc/sun4m: add the sunos-idle option, on by default | [`fed03cc7f5`](https://github.com/tenox7/lemu/commit/fed03cc7f5) | master | pair only |
| wsh/0014-target-sparc-halt-the-CPU-in-the-Solaris-idle-loop | built on LEMU | target/sparc: halt the cpu in the solaris idle loop | [`40a1cb142f`](https://github.com/tenox7/lemu/commit/40a1cb142f) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: instruction comments on their own lines |
| wsh/0015-hw-sparc-sun4m-add-the-solaris-idle-option-on-by-def | built on LEMU | hw/sparc/sun4m: add the solaris-idle option, on by default | [`0f1aa5f0c7`](https://github.com/tenox7/lemu/commit/0f1aa5f0c7) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0016-tests-qtest-test-the-Solaris-idle-halt-on-sun4m | built on LEMU | tests/qtest: test the solaris idle halt on sun4m | [`60a4acb014`](https://github.com/tenox7/lemu/commit/60a4acb014) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0017-target-sparc-flush-the-TLB-on-a-no-fault-bit-change- | ours | target/sparc: flush the tlb on a no-fault bit change only when needed | [`7f7081ce39`](https://github.com/tenox7/lemu/commit/7f7081ce39) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: the old no-fault comment reflowed |
| wsh/0018-tests-qtest-test-no-fault-mode-and-the-TLB-on-sun4m | ours | tests/qtest: test no-fault mode and the tlb on sun4m | [`7475a0c20a`](https://github.com/tenox7/lemu/commit/7475a0c20a) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: comment layout in the PROM table |
| wsh/0019-target-sparc-let-a-write-to-psr-in-a-delay-slot-end- | ours | target/sparc: let a write to %psr in a delay slot end the tb | [`bfdff3fd83`](https://github.com/tenox7/lemu/commit/bfdff3fd83) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0020-tests-qtest-test-an-interrupt-let-in-from-a-delay-sl | ours | tests/qtest: test an interrupt let in from a delay slot on sun4m | [`74085832a5`](https://github.com/tenox7/lemu/commit/74085832a5) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: comment layout, names[] wrapped |
| wsh/0021-ide-cmd646-latch-the-interrupt-status-bits-until-the | ours | hw/ide/cmd646: latch the interrupt status bits until the guest clears them | [`07e0dfbcee`](https://github.com/tenox7/lemu/commit/07e0dfbcee) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0022-tests-qtest-test-the-cmd646-interrupt-status-latch-o | ours | tests/qtest: test the cmd646 interrupt status latch on sun4u | [`198b8baf64`](https://github.com/tenox7/lemu/commit/198b8baf64) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0023-target-sparc-halt-idle-CPUs-in-the-Solaris-multiproc | built on LEMU | target/sparc: halt idle cpus in the solaris multiprocessor idle loop | [`887eaf1155`](https://github.com/tenox7/lemu/commit/887eaf1155) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: comment placement in translate.c (solaris_idle.c identical) |
| wsh/0024-hw-sparc-sun4m-add-the-solaris-smp-idle-option-on-by | built on LEMU | hw/sparc/sun4m: add the solaris-smp-idle option, on by default | [`bc5b5b9d15`](https://github.com/tenox7/lemu/commit/bc5b5b9d15) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0025-tests-qtest-test-the-Solaris-multiprocessor-idle-hal | built on LEMU | tests/qtest: test the solaris multiprocessor idle halt on sun4m | [`c8f869e97c`](https://github.com/tenox7/lemu/commit/c8f869e97c) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0026-target-sparc-let-sparc32-ld-and-st-fsr-ignore-rd | LEMU origin | target/sparc: let sparc32 ld and st %fsr ignore rd | [`0cdd14c148`](https://github.com/tenox7/lemu/commit/0cdd14c148) | master | pair only |
| wsh/0027-tests-qtest-test-ld-and-st-fsr-with-any-rd-on-sun4m | built on LEMU | tests/qtest: test ld and st %fsr with any rd on sun4m | [`dbac43854d`](https://github.com/tenox7/lemu/commit/dbac43854d) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0028-hw-audio-cs4231-play-sound-through-the-apc-dma-engin | LEMU origin | hw/audio/cs4231: play sound through the apc dma engine | [`2938ff887a`](https://github.com/tenox7/lemu/commit/2938ff887a) | master | pair only |
| wsh/0029-hw-sparc-sun4m-give-the-cs4231-its-interrupt-level-i | LEMU origin | hw/sparc/sun4m: give the cs4231 its interrupt level, iommu and audiodev | [`42d325754c`](https://github.com/tenox7/lemu/commit/42d325754c) | master | pair only |
| wsh/0030-hw-sparc-sun4m-raise-the-SS-5-s-cs4231-at-SBus-level | built on LEMU | hw/sparc/sun4m: raise the ss-5's cs4231 at sbus level 5 | [`a7e212372c`](https://github.com/tenox7/lemu/commit/a7e212372c) | master | accepted deviation: the code comment names machines/openbios patch 0018, and the cs4231 qtest's level change is in this commit; taken by LEMU with the OpenBIOS patches |
| wsh/0031-hw-audio-cs4231-start-without-sound-when-there-is-no | built on LEMU | hw/audio/cs4231: start without sound when there is no audio backend | [`27f149cdbc`](https://github.com/tenox7/lemu/commit/27f149cdbc) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal: wsh-pve took the reviewed version (default backend kept, a warning when there is none, reset guard dropped; new subject and file name) |
| wsh/0032-hw-audio-cs4231-play-out-the-last-samples-when-playb | built on LEMU | hw/audio/cs4231: play out the last samples when playback stops | [`32332b27cb`](https://github.com/tenox7/lemu/commit/32332b27cb) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal: wsh-pve took the reviewed version (reset hunk without the audio_be guard, after 0031) |
| wsh/0033-tests-qtest-test-CS4231-playback-through-the-APC-DMA | built on LEMU | tests/qtest: test cs4231 playback through the apc dma on sun4m | [`289850600d`](https://github.com/tenox7/lemu/commit/289850600d) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: in tenox7/lemu#1 the test expects LEMU's level (bit 9, processor level 5); LEMU's `a7e212372c` (`wsh/0030`) changes it to the level 9 check |
| wsh/0034-hw-sparc64-sun4u-take-the-IDPROM-MAC-address-from-a- | ours | hw/sparc64/sun4u: take the idprom mac address from a -device nic | [`5e278d30be`](https://github.com/tenox7/lemu/commit/5e278d30be) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0035-tests-qtest-test-the-IDPROM-MAC-address-on-sun4u | ours | tests/qtest: test the idprom mac address on sun4u | [`7808238754`](https://github.com/tenox7/lemu/commit/7808238754) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0036-target-sparc-write-softint-under-the-BQL | ours | target/sparc: write %softint under the bql | [`0ae4d73dc7`](https://github.com/tenox7/lemu/commit/0ae4d73dc7) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal (applied to LEMU's HELPER() definitions) |
| wsh/0037-tests-qtest-test-that-a-tick-during-a-softint-write- | ours | tests/qtest: test that a tick during a %softint write is kept on sun4u | [`4c9bf5fb47`](https://github.com/tenox7/lemu/commit/4c9bf5fb47) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0038-esp-don-t-count-the-message-out-bytes-as-part-of-the | ours | hw/scsi/esp: don't count the message out bytes as part of the cdb | [`dbfd1374f2`](https://github.com/tenox7/lemu/commit/dbfd1374f2) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | accepted deviation: LEMU's version sits on top of LEMU [`f6b805dd07`](https://github.com/tenox7/lemu/commit/f6b805dd07) ("hw/scsi/esp: run vendor commands sent by pio"), which takes a CDB of the vendor groups as 10 bytes long, so its return line has no `cdblen < 0` test. QEMU 11.1.3 doesn't have that commit, and wsh-pve doesn't take it: its line keeps `cdblen < 0 ? false :`. Both count only the bytes after `cmdfifo_cdb_offset` |
| wsh/0039-tests-qtest-test-a-CDB-sent-byte-by-byte-after-a-mes | ours | tests/qtest: test a cdb sent byte by byte after a message out on sun4m | [`294d6ca3a8`](https://github.com/tenox7/lemu/commit/294d6ca3a8) | master ([#1](https://github.com/tenox7/lemu/pull/1)) | equal |
| wsh/0040-esp-let-the-interrupt-come-late-as-from-a-real-targe | ours | hw/scsi/esp: let the interrupt come late, as from a real target | [`fe465a7c10`](https://github.com/tenox7/lemu/commit/fe465a7c10) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0041-tests-qtest-test-the-ESP-interrupt-latency-on-sun4m | ours | tests/qtest: test the esp interrupt latency on sun4m | [`02cc160d6c`](https://github.com/tenox7/lemu/commit/02cc160d6c) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0042-target-sparc-halt-the-CPU-in-the-idle-loop-of-sun4u- | built on LEMU | target/sparc: halt the cpu in the idle loop of sun4u guests | [`7c7cbc7c72`](https://github.com/tenox7/lemu/commit/7c7cbc7c72) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0043-hw-sparc64-sun4u-add-the-idle-halt-option-on-by-defa | built on LEMU | hw/sparc64/sun4u: add the idle-halt option, on by default | [`7bfc138b63`](https://github.com/tenox7/lemu/commit/7bfc138b63) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0044-tests-qtest-test-the-idle-halt-on-sun4u | built on LEMU | tests/qtest: test the idle halt on sun4u | [`dbc0bcc387`](https://github.com/tenox7/lemu/commit/dbc0bcc387) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0045-hw-pci-host-sabre-keep-PCI-interrupts-to-one-request | ours | hw/pci-host/sabre: keep pci interrupts to one request at a time | [`1737202f8e`](https://github.com/tenox7/lemu/commit/1737202f8e) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0046-tests-qtest-test-the-sabre-s-interrupt-requests-on-s | ours | tests/qtest: test the sabre's interrupt requests on sun4u | [`af2f34f387`](https://github.com/tenox7/lemu/commit/af2f34f387) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0047-target-sparc-keep-fetching-from-the-current-page-acr | ours | target/sparc: keep fetching from the current page across a context switch | [`66bf968120`](https://github.com/tenox7/lemu/commit/66bf968120) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0048-tests-qtest-test-an-instruction-fetch-across-a-conte | ours | tests/qtest: test an instruction fetch across a context switch on sun4m | [`036ef3c743`](https://github.com/tenox7/lemu/commit/036ef3c743) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0049-target-sparc-take-a-bus-error-on-a-SuperSPARC-load-o | ours | target/sparc: take a bus error on a supersparc load or fetch as an access exception | [`33f9042694`](https://github.com/tenox7/lemu/commit/33f9042694) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0050-tests-qtest-test-the-trap-a-bus-error-takes-on-sun4m | ours | tests/qtest: test the trap a bus error takes on sun4m | [`9fcfe40b61`](https://github.com/tenox7/lemu/commit/9fcfe40b61) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0051-hw-display-vga-read-the-attribute-address-at-0x3c0-i | ours | - | none | none | not in LEMU: applies |
| wsh/0052-tests-qtest-test-reading-the-VGA-attribute-address-a | ours | - | none | none | not in LEMU: applies |
| wsh/0053-target-sparc-defer-the-fp_exception-of-an-IEEE-754-e | ours | target/sparc: defer the fp_exception of an ieee 754 exception on sparc32 | [`dbbf4ca980`](https://github.com/tenox7/lemu/commit/dbbf4ca980) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal: since 2026-11-25 the helper is defined with `HELPER()` here too, as LEMU's maintainer asked |
| wsh/0054-tests-qtest-test-the-deferred-fp_exception-trap-on-s | ours | tests/qtest: test the deferred fp_exception trap on sun4m | [`da4570b816`](https://github.com/tenox7/lemu/commit/da4570b816) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0055-hw-sparc-sun4m-take-at-most-128-MB-of-RAM-on-the-mic | ours | hw/sparc/sun4m: take at most 128 mb of ram on the microsparc-i machines | [`675b7bdfbc`](https://github.com/tenox7/lemu/commit/675b7bdfbc) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0056-hw-sparc-sun4m-map-the-SPARCstation-LX-s-on-board-SB | ours | hw/sparc/sun4m: map the sparcstation lx's on-board sbus devices | [`e132839101`](https://github.com/tenox7/lemu/commit/e132839101) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0058-tests-qtest-test-the-on-board-SBus-devices-of-sun4m | ours | tests/qtest: test the on-board sbus devices of sun4m | [`1943d405f7`](https://github.com/tenox7/lemu/commit/1943d405f7) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0059-hw-rtc-m48t59-keep-the-NVRAM-in-a-drive-and-leave-it | built on LEMU | hw/rtc/m48t59: take a drive on the sysbus device, and leave its nvram on sun4m | [`3e5e72c83b`](https://github.com/tenox7/lemu/commit/3e5e72c83b) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal: LEMU's port onto its `m48t59` storage (`wsh/0073`), taken here in place of the earlier write-through version |
| wsh/0060-tests-qtest-test-the-sun4m-NVRAM-kept-in-a-drive | ours | tests/qtest: test the sun4m nvram kept in a drive | [`abf4391dde`](https://github.com/tenox7/lemu/commit/abf4391dde) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0061-hw-dma-sparc32_dma-reset-the-lance-DMA-s-base-addres | ours | hw/dma/sparc32_dma: reset the lance dma's base address register to 0xff | [`6bd5624ab9`](https://github.com/tenox7/lemu/commit/6bd5624ab9) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0062-tests-qtest-test-the-lance-DMA-s-base-address-regist | ours | tests/qtest: test the lance dma's base address register on sun4m | [`7e5c0610c7`](https://github.com/tenox7/lemu/commit/7e5c0610c7) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0063-hw-sparc-sun4m-map-the-SPARCserver-600MP-s-VMEbus-in | ours | hw/sparc/sun4m: map the sparcserver 600mp's vmebus interface registers | [`ea32b53e83`](https://github.com/tenox7/lemu/commit/ea32b53e83a3661597b5251e19ac85d242aea79e) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0064-hw-sparc-sun4m-give-the-SPARCserver-600MP-s-lance-it | ours | hw/sparc/sun4m: give the sparcserver 600mp's lance its own buffer memory | [`91820adac1`](https://github.com/tenox7/lemu/commit/91820adac1b66453a1b8ec2e7a045894245ef521) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | accepted deviation: context only, LEMU's `sparc32_dma.c` keeps each access's result (`res = dma_memory_read(...)`), 11.1.3 has no `res` |
| wsh/0065-tests-qtest-test-the-SPARCserver-600MP-s-VMEbus-regi | ours | tests/qtest: test the sparcserver 600mp's vmebus registers and lebuffer | [`6bd5879270`](https://github.com/tenox7/lemu/commit/6bd5879270decd0bb42c3ab61e9ec661a80672e6) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0068-hw-pci-host-sabre-reset-the-PCI-control-status-regis | ours | hw/pci-host/sabre: reset the pci control/status registers | [`1d6672ba43`](https://github.com/tenox7/lemu/commit/1d6672ba43) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0069-tests-qtest-test-the-sabre-s-PCI-control-registers-a | ours | tests/qtest: test the sabre's pci control registers after a reset | [`e758af77fd`](https://github.com/tenox7/lemu/commit/e758af77fd) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0070-target-sparc-halt-the-CPU-in-Linux-s-idle-loop-on-su | built on LEMU | target/sparc: halt the cpu in linux's idle loop on sun4u | [`3447b2d437`](https://github.com/tenox7/lemu/commit/3447b2d437) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0071-target-sparc-recognise-the-idle-loop-of-Solaris-7-an | built on LEMU | target/sparc: recognise the idle loop of solaris 7 and 8 on sun4u | [`d7570d4352`](https://github.com/tenox7/lemu/commit/d7570d4352) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0072-tests-qtest-test-the-Linux-and-Solaris-7-8-idle-loop | built on LEMU | tests/qtest: test the linux and solaris 7/8 idle loops on sun4u | [`98bc2e1de5`](https://github.com/tenox7/lemu/commit/98bc2e1de5) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal (the diff is aligned differently) |
| wsh/0073-hw-rtc-m48t59-back-the-NVRAM-with-a-block-device | LEMU origin | hw/rtc/m48t59: keep NVRAM contents in a file; hw/rtc/m48t59: back the NVRAM with a block device | [`ae4bb79885`](https://github.com/tenox7/lemu/commit/ae4bb79885), [`4b98747213`](https://github.com/tenox7/lemu/commit/4b98747213) | master | pair only: the two squashed, without `4b98747213`'s `hw/ppc/prep.c` hunk (LEMU's 40p) |
| wsh/0110-target-sparc-halt-the-CPU-in-Linux-3.2-s-idle-loop-o | built on LEMU | target/sparc: halt the cpu in linux 3.2's idle loop on sun4u | [`26aa152a5d`](https://github.com/tenox7/lemu/commit/26aa152a5d) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0111-tests-qtest-test-the-Linux-3.2-idle-loop-on-sun4u | built on LEMU | tests/qtest: test the linux 3.2 idle loop on sun4u | [`dd45d7bea1`](https://github.com/tenox7/lemu/commit/dd45d7bea1) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0112-hw-sparc64-drop-the-translated-code-on-a-reset | ours | hw/sparc64: drop the translated code on a reset | [`e7719b92e6`](https://github.com/tenox7/lemu/commit/e7719b92e6) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0113-tests-qtest-test-the-TB-flush-on-a-sun4u-reset | ours | tests/qtest: test the tb flush on a sun4u reset | [`cd0e5c46a4`](https://github.com/tenox7/lemu/commit/cd0e5c46a4) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0114-target-sparc-halt-the-CPU-in-FreeBSD-s-idle-loop-on- | built on LEMU | target/sparc: halt the cpu in freebsd's idle loop on sun4u | [`853ad99f73`](https://github.com/tenox7/lemu/commit/853ad99f73) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0115-tests-qtest-test-the-FreeBSD-idle-loop-on-sun4u | built on LEMU | tests/qtest: test the freebsd idle loop on sun4u | [`9dbb64b785`](https://github.com/tenox7/lemu/commit/9dbb64b785) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0120-target-sparc-keep-SuperSPARC-instruction-fetches-in- | ours | target/sparc: keep supersparc instruction fetches in the prom in boot mode with the mmu on | [`cdd1429156`](https://github.com/tenox7/lemu/commit/cdd1429156) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0121-tests-qtest-test-SuperSPARC-boot-mode-with-the-MMU-o | ours | tests/qtest: test supersparc boot mode with the mmu on | [`32ab324c64`](https://github.com/tenox7/lemu/commit/32ab324c64) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0122-hw-audio-cs4231-raise-pi-and-pmi-when-the-codec-gets | built on LEMU | hw/audio/cs4231: raise pi and pmi when the codec gets there | [`00e72649b8`](https://github.com/tenox7/lemu/commit/00e72649b8) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal |
| wsh/0123-tests-qtest-test-the-cs4231-s-pi-and-pmi-for-a-short | built on LEMU | tests/qtest: test the cs4231's pi and pmi for a short buffer on sun4m | [`0a78fc843f`](https://github.com/tenox7/lemu/commit/0a78fc843f) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal |
| wsh/0124-hw-audio-cs4231-set-the-codec-s-int-and-pi-with-the- | ours, on LEMU's CS4231 | hw/audio/cs4231: set the codec's int and pi with the apc's playback interrupts | [`8c6cf61bcf`](https://github.com/tenox7/lemu/commit/8c6cf61bcf) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal (taken unchanged) |
| wsh/0125-tests-qtest-test-the-cs4231-s-int-status-bit-and-i24 | ours, on LEMU's CS4231 | tests/qtest: test the cs4231's int status bit and i24 pi on sun4m | [`bc20028898`](https://github.com/tenox7/lemu/commit/bc20028898) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal (taken unchanged) |
| wsh/0126-hw-audio-cs4231-clear-i24-s-pi-ci-and-ti-on-a-status | ours, on LEMU's CS4231 | hw/audio/cs4231: clear i24's pi, ci and ti on a status register write | [`bdc6a06a93`](https://github.com/tenox7/lemu/commit/bdc6a06a93) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal |
| wsh/0127-tests-qtest-test-that-a-cs4231-status-write-clears-i | ours, on LEMU's CS4231 | tests/qtest: test that a cs4231 status write clears i24 on sun4m | [`1ebb1220f0`](https://github.com/tenox7/lemu/commit/1ebb1220f0) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal |
| wsh/0128-hw-audio-cs4231-drop-what-the-apc-took-past-the-code | ours, on LEMU's CS4231 | hw/audio/cs4231: drop what the apc took past the codec on a stop | [`de9d960692`](https://github.com/tenox7/lemu/commit/de9d960692) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal (the diff is aligned differently) |
| wsh/0129-tests-qtest-test-cs4231-stops-and-migration-with-sam | ours, on LEMU's CS4231 | tests/qtest: test cs4231 stops and migration with samples taken ahead | [`bc4012ca9f`](https://github.com/tenox7/lemu/commit/bc4012ca9f) | master ([#5](https://github.com/tenox7/lemu/pull/5)) | equal |
| wsh/0130-ui-dbus-read-GL-scanouts-back-for-VNC-next-to-displa | ours | - | none | none | not relevant to LEMU: PVE's D-Bus display with VNC; LEMU's `ui/dbus` is newer (QEMU master) and the patch does not apply |
| wsh/0131-ui-dbus-add-display-dbus-refresh-ms-N | ours | - | none | none | not relevant to LEMU: PVE's D-Bus display; does not apply to LEMU's `ui/dbus.c` |
| wsh/0132-tests-qtest-test-display-dbus-refresh-ms | ours | - | none | none | not relevant to LEMU: qtest for 0131 |
| wsh/0133-hw-sparc64-migrate-the-sabre-the-IOMMU-the-ebus-and- | ours | hw/sparc64: migrate the sabre, the iommu, the ebus and the cpu's interrupts | [`ec858c7377`](https://github.com/tenox7/lemu/commit/ec858c7377) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0134-tests-qtest-test-the-sabre-s-the-IOMMU-s-and-the-ebu | ours | tests/qtest: test the sabre's, the iommu's and the ebus's migration on sun4u | [`6ae62ff34d`](https://github.com/tenox7/lemu/commit/6ae62ff34d) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0135-hw-net-sunhme-stop-the-receiver-on-a-reset-until-the | ours | hw/net/sunhme: stop the receiver on a reset until the guest enables it | [`bd69e7a598`](https://github.com/tenox7/lemu/commit/bd69e7a598) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0136-tests-qtest-test-the-sunhme-s-receiver-after-a-reset | ours | tests/qtest: test the sunhme's receiver after a reset on sun4u | [`145d8d5981`](https://github.com/tenox7/lemu/commit/145d8d5981) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0137-hw-pci-host-sabre-drop-a-slot-s-request-when-the-gue | ours | hw/pci-host/sabre: drop a slot's request when the guest disables the slot | [`6be97c4e61`](https://github.com/tenox7/lemu/commit/6be97c4e61) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0138-tests-qtest-test-disabling-a-PCI-interrupt-on-the-sa | ours | tests/qtest: test disabling a pci interrupt on the sabre | [`a4ee9cc4f5`](https://github.com/tenox7/lemu/commit/a4ee9cc4f5) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0139-target-sparc-halt-Linux-s-idle-loop-on-sun4u-under-t | built on LEMU | target/sparc: halt linux's idle loop on sun4u under the bql | [`9d8a80479e`](https://github.com/tenox7/lemu/commit/9d8a80479e) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0140-tests-qtest-test-a-tick-between-the-idle-check-and-t | built on LEMU | tests/qtest: test a tick between the idle check and the halt on sun4u | [`5e6852da14`](https://github.com/tenox7/lemu/commit/5e6852da14) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0141-hw-char-escc-end-a-break-with-an-interrupt-for-its-s | built on LEMU | hw/char/escc: end a break, with an interrupt for its start and its end | [`6dedf64c45`](https://github.com/tenox7/lemu/commit/6dedf64c45) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0142-tests-qtest-test-a-break-on-a-serial-line-of-the-sun | built on LEMU | tests/qtest: test a break on a serial line of the sun4m escc | [`3552130ad3`](https://github.com/tenox7/lemu/commit/3552130ad3) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0143-hw-sparc-sun4m-present-the-MCC-with-more-than-512-MB | ours | hw/sparc/sun4m: present the mcc with more than 512 mb | [`6c53256995`](https://github.com/tenox7/lemu/commit/6c53256995) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0144-tests-qtest-test-the-memory-controller-version-with- | ours | tests/qtest: test the memory controller version with more than 512 mb on sun4m | [`93a03d9e79`](https://github.com/tenox7/lemu/commit/93a03d9e79) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0145-target-sparc-keep-the-SuperSPARC-store-buffer-diagno | ours | target/sparc: keep the supersparc store buffer diagnostic registers | [`7cf471493b`](https://github.com/tenox7/lemu/commit/7cf471493b) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0146-target-sparc-read-back-the-MXCC-stream-data-register | ours | target/sparc: read back the mxcc stream data registers | [`300232ed02`](https://github.com/tenox7/lemu/commit/300232ed02) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0147-target-sparc-keep-the-SuperSPARC-cache-tag-and-data- | ours | target/sparc: keep the supersparc cache tag and data rams | [`369a3ff200`](https://github.com/tenox7/lemu/commit/369a3ff200) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0148-tests-qtest-test-the-SuperSPARC-diagnostic-registers | ours | tests/qtest: test the supersparc diagnostic registers and rams | [`a83a947994`](https://github.com/tenox7/lemu/commit/a83a947994) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0149-hw-timer-slavio_timer-let-the-user-timer-reach-its-l | ours | hw/timer/slavio_timer: let the user timer reach its limit, keep all four mode bits | [`b5f9e5356e`](https://github.com/tenox7/lemu/commit/b5f9e5356e) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0150-tests-qtest-test-the-sun4m-user-timer-s-limit-and-th | ours | tests/qtest: test the sun4m user timer's limit and the timer mode bits | [`3128029f6f`](https://github.com/tenox7/lemu/commit/3128029f6f) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0151-hw-timer-slavio_timer-don-t-read-a-running-counter-t | ours | hw/timer/slavio_timer: don't read a running counter twice in the same tick | [`e5ddcc7391`](https://github.com/tenox7/lemu/commit/e5ddcc7391) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0152-tests-qtest-test-repeated-reads-of-the-sun4m-counter | ours | tests/qtest: test repeated reads of the sun4m counters | [`c845353836`](https://github.com/tenox7/lemu/commit/c845353836) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0153-hw-sparc-sun4m-keep-the-SS-600MP-IOMMU-s-base-slot-a | ours | hw/sparc/sun4m: keep the ss-600mp iommu's base, slot and tlb data bits | [`33f4bbc1cb`](https://github.com/tenox7/lemu/commit/33f4bbc1cb720ba0ecfc1bdbdfd58b42f439f6ac) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0154-tests-qtest-test-the-register-bits-the-sun4m-IOMMU-k | ours | tests/qtest: test the register bits the sun4m iommu keeps | [`e7d3c5681f`](https://github.com/tenox7/lemu/commit/e7d3c5681fbed78108e0c1308c118c6b02c82402) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal; context only: its `meson.build` line sits next to another test than here |
| wsh/0155-hw-sparc-sun4m-keep-the-SS-600MP-VMEbus-control-regi | ours | hw/sparc/sun4m: keep the ss-600mp vmebus control register's enable bits | [`ef65b4333a`](https://github.com/tenox7/lemu/commit/ef65b4333a3d6d505dd86a45a6e9f530037b3ad8) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0156-tests-qtest-test-the-SS-600MP-VMEbus-control-registe | ours | tests/qtest: test the ss-600mp vmebus control register | [`9569fb0bc5`](https://github.com/tenox7/lemu/commit/9569fb0bc50b3738b5ee6038a3ca904a6943a4a1) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0157-hw-net-lance-keep-two-bits-of-the-SS-600MP-lance-s-r | ours | hw/net/lance: keep two bits of the ss-600mp lance's register address port | [`7b7b3b9420`](https://github.com/tenox7/lemu/commit/7b7b3b9420b113c09c9c2a367f42890f6d3738fc) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0158-tests-qtest-test-the-SS-600MP-lance-s-register-addre | ours | tests/qtest: test the ss-600mp lance's register address port | [`0979764caa`](https://github.com/tenox7/lemu/commit/0979764caa0bf841ff9fcbb2228fa3485182984e) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0159-target-sparc-let-a-SuperSPARC-load-bus-error-trap-wi | ours | target/sparc: let a supersparc load bus error trap with the mmu off | [`e347c48d0a`](https://github.com/tenox7/lemu/commit/e347c48d0ac9c8c60d369d6664ecfe5d16fe716f) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0160-hw-sparc-sun4m-report-SS-600MP-SBus-store-errors-as | ours | hw/sparc/sun4m: report ss-600mp sbus store errors as m-to-s write errors | [`d0de41b885`](https://github.com/tenox7/lemu/commit/d0de41b885e3a9318e450400066f0e863853fb66) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal (LEMU has one more blank line) |
| wsh/0161-tests-qtest-test-SS-600MP-bus-errors-with-the-MMU-of | ours | tests/qtest: test ss-600mp bus errors with the mmu off | [`255f1122bf`](https://github.com/tenox7/lemu/commit/255f1122bfacdaae2b7fd17865f6b1990659dd7d) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0170-hw-audio-ac97-don-t-skip-a-buffer-when-CR-is-rewritt | ours | hw/audio/ac97: don't skip a buffer when cr is rewritten with rpbm set | [`146ac894af`](https://github.com/tenox7/lemu/commit/146ac894af) | master ([#18](https://github.com/tenox7/lemu/pull/18)) | equal |
| wsh/0171-hw-dma-sparc32_dma-model-the-SS-600MP-s-SCSI-DMA-as- | ours | hw/dma/sparc32_dma: model the ss-600mp's scsi dma as the esc gate array | [`a5a166df46`](https://github.com/tenox7/lemu/commit/a5a166df46e73a5749037ba8af56213960f6a339) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0172-tests-qtest-test-the-SS-600MP-s-ESC-DMA-registers | ours | tests/qtest: test the ss-600mp's esc dma registers | [`f06a3514dc`](https://github.com/tenox7/lemu/commit/f06a3514dc325655f91754e50ee9d5130e32e778) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0173-hw-net-lance-receive-loopback-frames-as-the-Am7990-o | ours | hw/net/lance: receive loopback frames as the am7990 on the ss-600mp | [`2222ea0f8a`](https://github.com/tenox7/lemu/commit/2222ea0f8a2427dc7b9e4ce7921406e8dc59ff18) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0174-tests-qtest-test-the-SS-600MP-lance-s-loopback-recei | ours | tests/qtest: test the ss-600mp lance's loopback receive | [`a74c78888d`](https://github.com/tenox7/lemu/commit/a74c78888d26e6eaff8df6d5e2b96b36a92c8175) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0175-hw-sparc-sun4m-keep-the-SS-600MP-s-I-O-cache-tags-an | ours | hw/sparc/sun4m: keep the ss-600mp's i/o cache tags and data | [`f0f834f398`](https://github.com/tenox7/lemu/commit/f0f834f398ead4e3e88a8bcddca5a78251288a15) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0176-tests-qtest-test-the-SS-600MP-s-I-O-cache-tags-and-d | ours | tests/qtest: test the ss-600mp's i/o cache tags and data | [`7cd8e2da0b`](https://github.com/tenox7/lemu/commit/7cd8e2da0b6eca63d998a165be5e400b2f1f6dfd) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0177-hw-scsi-esp-don-t-keep-bit-5-of-the-SS-600MP-ESP-s-c | ours | hw/scsi/esp: don't keep bit 5 of the ss-600mp esp's configuration register 2 | [`a2c8619f5d`](https://github.com/tenox7/lemu/commit/a2c8619f5ddba3a264b1e464263fdbd13bd50a8a) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0178-tests-qtest-test-the-SS-600MP-ESP-s-configuration-re | ours | tests/qtest: test the ss-600mp esp's configuration register 2 | [`d628498bc8`](https://github.com/tenox7/lemu/commit/d628498bc8ce1af51c4477f7f03a03efbd000187) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0179-hw-dma-sparc32_dma-let-the-SS-600MP-s-ESC-take-only- | ours | hw/dma/sparc32_dma: let the ss-600mp's esc take only byte accesses to the esp | [`7706475a8b`](https://github.com/tenox7/lemu/commit/7706475a8b5a94e5e55f49f37909c9422a492446) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0180-tests-qtest-test-byte-only-access-to-the-SS-600MP-s- | ours | tests/qtest: test byte-only access to the ss-600mp's esp registers | [`415d3cb328`](https://github.com/tenox7/lemu/commit/415d3cb328b55e479989d919e7c7146c8b47e6a7) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0181-hw-sparc-sun4m-let-the-SS-600MP-IOMMU-s-enable-bit-t | ours | hw/sparc/sun4m: let the ss-600mp iommu's enable bit turn translation off | [`8b04487edb`](https://github.com/tenox7/lemu/commit/8b04487edb74f26ab562c4cde4a9fa314d23158c) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0182-hw-scsi-esp-send-data-by-DMA-in-the-SS-600MP-ESP-s-t | ours | hw/scsi/esp: send data by dma in the ss-600mp esp's target test mode | [`9e30b2f4c4`](https://github.com/tenox7/lemu/commit/9e30b2f4c410c47a0593e570f119dbeb6a968166) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0183-tests-qtest-test-the-SS-600MP-ESP-s-DMA-read-in-targ | ours | tests/qtest: test the ss-600mp esp's dma read in target test mode | [`6efb9d9d78`](https://github.com/tenox7/lemu/commit/6efb9d9d7811552beff4ac01a76b32c8fe67cd5d) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0184-hw-sparc-sun4m-answer-the-SS-600MP-MXCC-s-registers- | ours | hw/sparc/sun4m: answer the ss-600mp mxcc's registers in its mbus space | [`1fb21ab66c`](https://github.com/tenox7/lemu/commit/1fb21ab66c1d1fe04c7a2be82b9a36ed62b1b971) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0185-hw-scsi-esp-take-the-LUN-from-the-CDB-without-IDENTI | ours | hw/scsi/esp: take the lun from the cdb without identify on the ss-600mp | [`737babc123`](https://github.com/tenox7/lemu/commit/737babc123c063bb5a4f33061e10d2d48b5a1695) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0186-hw-sparc-sun4m-give-the-SS-600MP-s-audio-chip-regist | ours | hw/sparc/sun4m: give the ss-600mp's audio chip registers that read 0 | [`5b7b3278ac`](https://github.com/tenox7/lemu/commit/5b7b3278ac5aa127c089f595691078d73756f9e1) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0187-tests-qtest-test-the-SS-600MP-s-MXCC-MBus-registers- | ours | tests/qtest: test the ss-600mp's mxcc mbus registers, cdb lun and audio | [`953656f768`](https://github.com/tenox7/lemu/commit/953656f7686d3e99b9ead65e8f0f1d3a796079d8) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0188-hw-sparc-sun4m-give-the-SS-600MP-boot-PROM-a-configu | built on LEMU | hw/sparc/sun4m: give the ss-600mp boot prom a configuration it accepts | [`35a07b39d8`](https://github.com/tenox7/lemu/commit/35a07b39d8d7092e8f6fc007f6df54db72bdbc08) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | accepted deviation: LEMU's `chrp_nvram_create_system_partition()` takes a partition name, so the call passes `"system"` |
| wsh/0189-tests-qtest-test-the-SS-600MP-boot-PROM-s-NVRAM-conf | built on LEMU | tests/qtest: test the ss-600mp boot prom's nvram configuration area | [`3f58fe322b`](https://github.com/tenox7/lemu/commit/3f58fe322b26a0056cf212fcde78d70ba0b17c93) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal |
| wsh/0190-target-sparc-let-the-SS-600MP-s-MXCC-stream-register | ours | target/sparc: let the ss-600mp's mxcc stream registers read back rdy | [`7e2b062900`](https://github.com/hwinther/lemu/commit/7e2b062900) | `feat/ss600mp-fixes` only | not in LEMU: left out of #35, as #30 (`wsh/0256` here, which removes `mxcc-stream-rdy` again) gives every MXCC machine the RDY bit |
| wsh/0191-tests-qtest-test-the-MXCC-stream-registers-RDY-bit | ours | tests/qtest: test the mxcc stream registers' rdy bit | [`3faaa0019e`](https://github.com/hwinther/lemu/commit/3faaa0019e) | `feat/ss600mp-fixes` only | not in LEMU: left out of #35, as #30 (`wsh/0256` here, which removes `mxcc-stream-rdy` again) gives every MXCC machine the RDY bit; #35 has [`9af50d8b8e`](https://github.com/tenox7/lemu/commit/9af50d8b8e) for the test instead |
| wsh/0192-hw-audio-gus-put-the-left-channel-first-in-each-mixe | ours | hw/audio/gus: put the left channel first in each mixed frame | [`344d9c83e7`](https://github.com/tenox7/lemu/commit/344d9c83e7) | master ([#18](https://github.com/tenox7/lemu/pull/18)) | equal |
| wsh/0193-tests-qtest-test-the-stereo-order-of-the-GUS-output | ours | tests/qtest: test the stereo order of the gus output | [`c31fc4cc3d`](https://github.com/tenox7/lemu/commit/c31fc4cc3d) | master ([#18](https://github.com/tenox7/lemu/pull/18)) | equal |
| wsh/0194-hw-audio-cs4231-read-back-the-index-register-I3 | ours, on LEMU's CS4231 | hw/audio/cs4231: read back the index register i3 | [`6fd0e803c1`](https://github.com/tenox7/lemu/commit/6fd0e803c1) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0195-tests-qtest-test-reading-back-the-CS4231-s-I3 | ours, on LEMU's CS4231 | tests/qtest: test reading back the cs4231's i3 | [`800fc04b8b`](https://github.com/tenox7/lemu/commit/800fc04b8b) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0196-hw-net-sunhme-show-the-MIF-interrupt-in-the-global-s | ours | hw/net/sunhme: show the mif interrupt in the global status register | [`b65cb60b09`](https://github.com/tenox7/lemu/commit/b65cb60b09e42c33e609f9f9dbe6ac7bc25c111e) | master ([#125](https://github.com/tenox7/lemu/pull/125)) | equal |
| wsh/0197-tests-qtest-test-the-sunhme-s-MIF-interrupt-on-a-lin | ours | tests/qtest: test the sunhme's mif interrupt on a link change | [`a2a78d5b81`](https://github.com/tenox7/lemu/commit/a2a78d5b81861e75aebf623c9b1a5e4d795e29c9) | master ([#125](https://github.com/tenox7/lemu/pull/125)) | accepted deviation: LEMU's test comment leaves out that qemu-server runs `set_link` when it changes a running VM's bridge or VLAN tag |
| wsh/0198-hw-pci-host-sabre-keep-an-interrupt-state-per-ino | ours | hw/pci-host/sabre: keep an interrupt state per ino | [`7d924757e7`](https://github.com/tenox7/lemu/commit/7d924757e7212f4439c288ee80ad5e29cb56742a) | master ([#125](https://github.com/tenox7/lemu/pull/125)) | equal |
| wsh/0199-tests-qtest-test-the-sabre-s-interrupt-state-per-ino | ours | tests/qtest: test the sabre's interrupt state per ino | [`0644946409`](https://github.com/tenox7/lemu/commit/06449464093832b94ce955cd5c8d6f5f087f5fb9) | master ([#125](https://github.com/tenox7/lemu/pull/125)) | equal |
| wsh/0200-hw-pci-host-sabre-check-the-interrupt-request-of-a-s | ours | hw/pci-host/sabre: check the interrupt request of a saved machine | [`3bd1508d70`](https://github.com/tenox7/lemu/commit/3bd1508d70) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0201-tests-qtest-test-a-bad-sabre-interrupt-request-in-a- | ours | tests/qtest: test a bad sabre interrupt request in a saved machine | [`478726a8ee`](https://github.com/tenox7/lemu/commit/478726a8ee) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0202-target-sparc-leave-no-trace-of-a-failed-look-at-the- | built on LEMU | target/sparc: leave no trace of a failed look at the idle word on sun4u | [`f319f3f9a6`](https://github.com/tenox7/lemu/commit/f319f3f9a6) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0203-tests-qtest-test-an-idle-word-without-a-mapping-on-s | built on LEMU | tests/qtest: test an idle word without a mapping on sun4u | [`e412440b1d`](https://github.com/tenox7/lemu/commit/e412440b1d) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0204-tests-qtest-leave-sun4u-sunhme-reset-test-out-on-win | ours | tests/qtest: leave sun4u-sunhme-reset-test out on windows | [`ff69844b27`](https://github.com/tenox7/lemu/commit/ff69844b27) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0205-target-sparc-add-a-copyright-line-to-sparc64_idle.c | built on LEMU | target/sparc: add a copyright line to sparc64_idle.c | [`71a00a8fbd`](https://github.com/tenox7/lemu/commit/71a00a8fbd) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0206-target-sparc-add-a-copyright-line-to-solaris_idle.c | built on LEMU | target/sparc: add a copyright line to solaris_idle.c | [`6ba300e90e`](https://github.com/tenox7/lemu/commit/6ba300e90e) | master ([#19](https://github.com/tenox7/lemu/pull/19)) | equal |
| wsh/0207-hw-audio-cs4231-free-the-interrupt-timer-with-the-de | ours, on LEMU's CS4231 | hw/audio/cs4231: free the interrupt timer with the device | [`f9434aa3b6`](https://github.com/tenox7/lemu/commit/f9434aa3b6) | master ([#32](https://github.com/tenox7/lemu/pull/32)) | equal |
| wsh/0208-hw-timer-slavio_timer-start-the-user-timer-at-0-on-t | ours | hw/timer/slavio_timer: start the user timer at 0 on the switch from counter mode | [`b567bca8f1`](https://github.com/tenox7/lemu/commit/b567bca8f1) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0209-tests-qtest-test-the-sun4m-user-timer-after-the-swit | ours | tests/qtest: test the sun4m user timer after the switch from counter mode | [`f6250139ec`](https://github.com/tenox7/lemu/commit/f6250139ec) | master ([#20](https://github.com/tenox7/lemu/pull/20)) | equal |
| wsh/0211-hw-audio-cs4231-drop-the-loaded-buffers-when-SunOS-a | ours, on LEMU's CS4231 | hw/audio/cs4231: drop the loaded buffers when sunos aborts a paused play | [`1fdf8cb4a0`](https://github.com/tenox7/lemu/commit/1fdf8cb4a0) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0212-tests-qtest-test-SunOS-s-abort-of-a-paused-CS4231-pl | ours, on LEMU's CS4231 | tests/qtest: test sunos's abort of a paused cs4231 play | [`9a508555bb`](https://github.com/tenox7/lemu/commit/9a508555bb) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0213-hw-audio-cs4231-stop-the-APC-with-EI-when-a-buffer-c | ours, on LEMU's CS4231 | hw/audio/cs4231: stop the apc with ei when a buffer cannot be read | [`71d6e1e7cf`](https://github.com/tenox7/lemu/commit/71d6e1e7cf) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0214-tests-qtest-test-a-CS4231-DMA-error | ours, on LEMU's CS4231 | tests/qtest: test a cs4231 dma error | [`820c1e231b`](https://github.com/tenox7/lemu/commit/820c1e231b) | master ([#33](https://github.com/tenox7/lemu/pull/33)) | equal |
| wsh/0215-target-sparc-halt-the-CPU-in-the-Linux-2.2-to-2.6-id | built on LEMU | target/sparc: halt the cpu in the linux 2.2 to 2.6 idle loops on sun4m | [`37b421435b`](https://github.com/tenox7/lemu/commit/37b421435b1a8534bc0125c64349abb8b3c15ce5) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0216-hw-sparc-sun4m-add-the-linux-idle-option-on-by-defau | built on LEMU | hw/sparc/sun4m: add the linux-idle option, on by default | [`0a3d9ce34e`](https://github.com/tenox7/lemu/commit/0a3d9ce34ecb5a1beffffa1796a6db1302fa7518) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0217-tests-qtest-test-the-Linux-2.2-to-2.6-idle-halts-on | built on LEMU | tests/qtest: test the linux 2.2 to 2.6 idle halts on sun4m | [`20e13a146f`](https://github.com/tenox7/lemu/commit/20e13a146fd37e9aeb50e53d661a23a5c67ff5f5) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0218-hw-ide-cmd-during-drq-property-for-drivers-that-skip | LEMU origin | hw/ide: cmd-during-drq property for drivers that skip pio data | [`8b9dd26a46`](https://github.com/tenox7/lemu/commit/8b9dd26a46) | master | pair only; ported: the fields after `win2k_install_hack`, as 11.1.3 lacks LEMU's neighbouring ones; taken for `wsh/0219` |
| wsh/0219-hw-sparc64-sun4u-turn-on-cmd-during-drq-for-the-ide- | LEMU origin | hw/sparc64/sun4u: turn on cmd-during-drq for the ide disks | [`4d226a3663`](https://github.com/tenox7/lemu/commit/4d226a3663) | master | pair only |
| wsh/0220-hw-net-sunhme-put-the-polled-phy-register-in-the-mif | LEMU origin | hw/net/sunhme: put the polled phy register in the mif status | [`796f60ae89`](https://github.com/tenox7/lemu/commit/796f60ae89) | master | pair only; after `wsh/0196`-`0197`, which change another read (see item 4 above) |
| wsh/0221-hw-display-ati-rage-pro-for-sun4u-vga-ati | LEMU origin | hw/display: ati rage pro for sun4u (-vga ati) | [`dd6c782992`](https://github.com/tenox7/lemu/commit/dd6c782992) | master | pair only: the Kconfig and `meson.build` lines moved next to QEMU 11.1.3's `ATI_VGA`; its ROM `QEMU,m64B.bin` is not in the patch but built from `openbios/m64` (see the OpenBIOS table) |
| wsh/0222-hw-sparc64-sun-keyboard-a-sun-keyboard-and-mouse-on- | LEMU origin | hw/sparc64: sun-keyboard, a sun keyboard and mouse on the ebus | [`35383146f9`](https://github.com/tenox7/lemu/commit/35383146f9) | master | pair only: the fw_cfg key set after `FW_CFG_SPARC64_DEPTH` (11.1.3 has no `fw_cfg_build_hwcap_list()`), `chardev/meson.build` context |
| wsh/0238-target-sparc-flush-the-TLB-on-a-sun4u-context-write- | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0239-tests-qtest-test-sun4u-context-switches-and-a-migrat | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0240-target-sparc-vis-partial-stores | LEMU origin | target/sparc: vis partial stores | [`6069898af3`](https://github.com/tenox7/lemu/commit/6069898af3017d7bc63fb27b8a17a4807bd4a8cd) | master | pair only; ported: `resolve_asi()` also maps `wsh/0238`'s context 0 indexes for the secondary PST ASIs |
| wsh/0241-hw-display-rage-pro-memory-size-8-mib-for-24-bits | LEMU origin | hw/display: rage pro memory size, 8 mib for 24 bits | [`ca80fe6836`](https://github.com/tenox7/lemu/commit/ca80fe6836fede7352cdb88681af17dc6feadbc7) | master | pair only; `rp_cursor_state()` left out, as in `wsh/0221` |
| wsh/0242-target-sparc-one-range-flush-when-a-tlb-entry-is-rep | LEMU origin | target/sparc: one range flush when a tlb entry is replaced | [`d0fed74c60`](https://github.com/tenox7/lemu/commit/d0fed74c60895247e64d03ddd7b9fdb575a361ee) | master | pair only; `wsh/0243` widens it |
| wsh/0243-target-sparc-flush-the-context-0-indexes-too-when-a- | built on LEMU | - | none | none | not in LEMU; needs `wsh/0238` (not in LEMU) first |
| wsh/0244-tests-qtest-test-a-sun4u-D-TLB-entry-replaced-while- | built on LEMU | - | none | none | not in LEMU; with `wsh/0243` |
| wsh/0245-target-sparc-ultrasparc-iii-registers-for-sun-s-open | LEMU origin | target/sparc: ultrasparc-iii registers for sun's openboot, 64-bit sll | [`1cb8c06882`](https://github.com/tenox7/lemu/commit/1cb8c068827152b9e17e88c01ccf53fa4008036a) | master | pair only; ported: of the change to `sparc_raise_mmu_fault()` only the guest-error log (the rest is sun4v) |
| wsh/0246-hw-sparc64-re-arm-the-tick-timers-when-the-count-is- | LEMU origin | hw/sparc64: re-arm the tick timers when the count is set | [`a671b6d160`](https://github.com/tenox7/lemu/commit/a671b6d160a0447c7d16f93c2ff7bd689f6c0da7) | master | pair only |
| wsh/0247-hw-pci-bridge-simba-the-apb-registers-sun-s-openboot | LEMU origin | hw/pci-bridge/simba: the apb registers sun's openboot uses | [`5d083e8da0`](https://github.com/tenox7/lemu/commit/5d083e8da07d4ed13c10a0be979f4fcbfe7a96e3) | master | pair only |
| wsh/0248-hw-pci-host-sabre-ultra-5-inos-error-bits-write-1-to | LEMU origin | hw/pci-host/sabre: ultra 5 inos, error bits write-1-to-clear | [`b1ee5b5dd2`](https://github.com/tenox7/lemu/commit/b1ee5b5dd2a3b166e7265a78fc7163a1dac58e14) | master | pair only; works with `wsh/0198` (`wsh/0263`) |
| wsh/0249-hw-char-siemens-sab-82532-escc2-the-ultra-5-s-se-por | LEMU origin | hw/char: siemens sab 82532 escc2, the ultra 5's se ports | [`3c5e7317d1`](https://github.com/tenox7/lemu/commit/3c5e7317d1b70bc4a40152e4c67ae00214a293e4) | master | pair only |
| wsh/0250-hw-net-sunhme-mif-bit-bang-frame-status-bits-loopbac | LEMU origin | hw/net/sunhme: mif bit-bang, frame status bits, loopback | [`76ed36be3c`](https://github.com/tenox7/lemu/commit/76ed36be3c156d957569f420f79250519fdc9b44) | master | pair only; known gap: the bit-bang state is not in the vmstate |
| wsh/0251-hw-ide-srst-busy-and-sync-pio-for-the-cmd646-under-s | LEMU origin | hw/ide: srst-busy and sync-pio for the cmd646 under sun's openboot | [`97a6ef6527`](https://github.com/tenox7/lemu/commit/97a6ef6527da31a78cee3aa49e368536585dfdd3) | master | pair only; ported: a property list of its own, as LEMU's strict-ata list is not here |
| wsh/0252-hw-rtc-m48t59-allow-8-byte-accesses | LEMU origin | hw/rtc/m48t59: allow 8-byte accesses | [`3bad154f1e`](https://github.com/tenox7/lemu/commit/3bad154f1ef100bb37146b77c04da3cb44996594) | master | pair only |
| wsh/0253-chardev-sunkbd-answer-the-keyboard-s-commands-after- | LEMU origin | chardev/sunkbd: answer the keyboard's commands after 20 ms | [`b8e25e76e4`](https://github.com/tenox7/lemu/commit/b8e25e76e438c0a35e65ea12e48f135427772f4a) | master | pair only |
| wsh/0254-hw-sparc64-boot-sun-s-openboot-3.31-on-sun4u-by-defa | LEMU origin | hw/sparc64: boot sun's openboot 3.31 on sun4u by default | [`e4822c91a6`](https://github.com/tenox7/lemu/commit/e4822c91a68678448b950996118e3fe88543ed07) | master | pair only; without LEMU's copy of the image (`pc-bios/ultra5-obp-3.31.bin`: the package installs the same image from `submodules/sparc`), LEMU's functional tests and `machines/` |
| wsh/0255-hw-sparc64-sun4u-defaults-to-1-gb-the-most-openboot- | LEMU origin | hw/sparc64: sun4u defaults to 1 gb, the most openboot takes | [`91fd20d803`](https://github.com/tenox7/lemu/commit/91fd20d8032dffd52079f08db1d521f40875175c) | master | pair only |
| wsh/0256-sun4m-merge-pr-30-sun-s-boot-rom-and-ss-10-ss-20-har | LEMU origin | sun4m: merge pr #30, sun's boot rom and ss-10/ss-20 hardware | [`3cc3119ab6`](https://github.com/tenox7/lemu/commit/3cc3119ab66cf28b937b895421bc54258c13e2a1) | master ([#30](https://github.com/tenox7/lemu/pull/30)) | pair only: the merge's diff against its first parent; ported onto our sun4m, sparc32 DMA, IOMMU and MXCC code (its message lists where); `pc-bios/QEMU,cgsix.bin` built from `openbios/cgsix` instead; replaces `wsh/0057`, `0066`-`0067`, `0210` |
| wsh/0257-hw-char-escc-drop-a-pending-tx-interrupt-only-when-t | LEMU origin | hw/char/escc: drop a pending tx interrupt only when the machine asks | [`652432d9a4`](https://github.com/tenox7/lemu/commit/652432d9a46c95a2b9541fc94736059106db688b) | master | pair only; on for sun4m only |
| wsh/0258-hw-audio-sun-dbri-refuse-dma-to-the-chip-s-own-regis | LEMU origin | hw/audio/sun-dbri: refuse dma to the chip's own registers from callbacks | [`609b7802bf`](https://github.com/tenox7/lemu/commit/609b7802bf4d002568d98008e73a822061124500) | master | pair only |
| wsh/0259-hw-display-cg6-check-the-dac-state-on-load-migrate-t | LEMU origin | hw/display/cg6: check the dac state on load, migrate the draw state | [`0a94b5a3e0`](https://github.com/tenox7/lemu/commit/0a94b5a3e0c425070bb126473e38c3966b12ce95) | master | pair only |
| wsh/0260-hw-display-sun-sx-a-16-register-rop-after-a-32-regis | LEMU origin | hw/display/sun-sx: a 16 register rop after a 32 register load waits for its second half | [`71fa6dbe5e`](https://github.com/tenox7/lemu/commit/71fa6dbe5e9ca0b61baedde0fd38735601c9e364) | master | pair only |
| wsh/0261-hw-display-tcx-find-tcx-8-bit-without-memmem | LEMU origin | hw/display/tcx: find tcx-8-bit without memmem | [`8e323824fe`](https://github.com/tenox7/lemu/commit/8e323824fe27a7271a9573da5e176a496782d63a) | master | pair only |
| wsh/0262-target-sparc-read-the-MXCC-stream-source-and-destina | built on LEMU | target/sparc: read back the mxcc stream register that was written | [`83fd9cc669`](https://github.com/tenox7/lemu/commit/83fd9cc669fae8ce5c9b9e668452d0957d4706db) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | accepted deviation: the code is the same (comment wording only); the test part goes further than LEMU's [`9af50d8b8e`](https://github.com/tenox7/lemu/commit/9af50d8b8e): it copies the block a second time so the source and destination registers hold different addresses |
| wsh/0263-tests-qtest-test-the-sunhme-s-interrupt-with-the-Ult | built on LEMU | tests/qtest: test the sunhme's interrupt with the ultra 5/10's inos | [`a197700a72`](https://github.com/tenox7/lemu/commit/a197700a723cd950e99702846393a588d82cbbcd) | master ([#125](https://github.com/tenox7/lemu/pull/125)) | equal |
| wsh/0264-hw-char-sab82532-hold-masked-interrupts-and-a-BREAK- | built on LEMU | hw/char/sab82532: hold masked interrupts, and a break gives brk and brkt | [`a55fd90bdb`](https://github.com/tenox7/lemu/commit/a55fd90bdb7bdb7501dccc557992a1b72c7b1072) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | equal |
| wsh/0265-tests-qtest-test-the-SAB-82532-s-held-interrupts-and | built on LEMU | tests/qtest: test the sab 82532's held interrupts and break | [`482311c6ef`](https://github.com/tenox7/lemu/commit/482311c6effd7296ded94438529bcd9eafe1d984) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | accepted deviation: the `meson.build` line here also lists `sun4u-mmu-context-test` (`wsh/0239`, not in LEMU) |
| wsh/0266-hw-sparc64-sun4u-the-ultra-5-ebus-bar0-at-0xf0000000 | built on LEMU | hw/sparc64/sun4u: the ultra 5/10's ebus bar0 at 0xf0000000 from reset | [`b7b5744aa7`](https://github.com/tenox7/lemu/commit/b7b5744aa7a0b8fee0bb42419f204ecdf52cc34c) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | equal |
| wsh/0267-hw-sparc64-sun4u-the-ultra-5-s-on-board-hme-always-th | built on LEMU | hw/sparc64/sun4u: the ultra 5/10's on-board hme always there under openboot | [`aea5150a8d`](https://github.com/tenox7/lemu/commit/aea5150a8d815cf735994dc0620c4b221417d295) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | equal |
| wsh/0268-tests-qtest-test-the-ultra-5-s-ebus-bar0-and-on-board | built on LEMU | tests/qtest: test the ultra 5/10's ebus bar0 and on-board hme | [`7c77ad92c0`](https://github.com/tenox7/lemu/commit/7c77ad92c006e6483a21c435b027fda9860b21dd) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | accepted deviation: the `meson.build` line here also lists `sun4u-mmu-context-test` (`wsh/0239`, not in LEMU); LEMU wraps one comment in the test over more lines |
| wsh/0269-hw-scsi-scsi-disk-mode-select-quirk-for-scsi-cd | LEMU origin | hw/scsi/scsi-disk: add READ DEFECT DATA, mode select quirk for scsi-cd | [`9a9640c332`](https://github.com/tenox7/lemu/commit/9a9640c332a774bb30e08049ba612617b37c00c2) | master | pair only; carried in part: only `scsi-cd`'s `quirk_mode_select_ignore`, with its bit and check from LEMU's RM200 commit [`bc8698da4f`](https://github.com/tenox7/lemu/commit/bc8698da4f63060aff75497a7f24bbbfbdb36146); READ DEFECT DATA left out |
| wsh/0270-hw-sparc-sun4m-cd-rom-quirks-for-solaris-2.1-to-2.5 | LEMU origin | hw/sparc/sun4m: cd-rom quirks for solaris 2.1 to 2.5 | [`2c79752096`](https://github.com/tenox7/lemu/commit/2c79752096b9bc835183b4638ae238eb10433f41) | master | pair only; without the `machines/sun4m/README.md` hunk |
| wsh/0271-target-sparc-halt-the-cpu-when-solaris-2.1-and-2.2-a | LEMU origin | target/sparc: halt the cpu when solaris 2.1 and 2.2 are idle | [`09d9bfd6ea`](https://github.com/tenox7/lemu/commit/09d9bfd6ea09a1bb9e1c7ec6245102f3a92b9dbb) | master | pair only; hand-merged next to the Linux idle of `wsh/0215` (its message says where); its 2.2 pattern doesn't match the lab's 2.2 kernel (ROADMAP.md, "Known and not fixed") |
| wsh/0272-target-sparc-a-probe-that-misses-the-tlb-no-longer-a | LEMU origin | target/sparc: a probe that misses the tlb no longer aborts | [`f44aa2c940`](https://github.com/tenox7/lemu/commit/f44aa2c940343cc6a29c333a984d0f62d93378c3) | master | pair only |
| wsh/0273-target-sparc-halt-the-cpu-in-the-idle-loop-of-solaris | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0274-tests-qtest-test-the-Solaris-2.1-and-2.2-idle-halts-o | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0275-hw-sparc64-turning-a-tick-compare-off-drops-the-inte | ours | hw/sparc64: turning a tick compare off drops the interrupt it latched | [`25964df827`](https://github.com/tenox7/lemu/commit/25964df8271d3b56639e2cd9e4f9a4f54098d40f) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | equal |
| wsh/0276-tests-qtest-test-that-turning-the-tick-compare-off-d | ours | tests/qtest: test that turning the tick compare off drops its interrupt | [`53b657148c`](https://github.com/tenox7/lemu/commit/53b657148c7833cb3e1b62e0c8f2ab92b5183373) | master ([#124](https://github.com/tenox7/lemu/pull/124)) | accepted deviation: the `meson.build` line here also lists `sun4u-mmu-context-test` (`wsh/0239`, not in LEMU); LEMU's test comment leaves out "(wsh/0275)" |
| wsh/0277-accel-tcg-look-for-a-TB-under-the-page-lock-before-l | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0278-tests-qtest-test-stores-to-a-sun4u-page-that-holds-c | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0279-hw-char-escc-pace-the-tx-interrupt-on-sun4m | ours | hw/char/escc: pace the tx interrupt on sun4m | [`35d16d8718`](https://github.com/tenox7/lemu/commit/35d16d87189441c3aeaab1c6299be9aa1ebc88b3) | master ([#126](https://github.com/tenox7/lemu/pull/126)) | equal |
| wsh/0280-tests-qtest-test-the-paced-tx-interrupt-of-the-sun4m- | ours | tests/qtest: test the paced tx interrupt of the sun4m escc | [`5d9528e63b`](https://github.com/tenox7/lemu/commit/5d9528e63b0b3e09e01a82397b86be1764edf35a) | master ([#126](https://github.com/tenox7/lemu/pull/126)) | accepted deviation: the test is added at another place in LEMU's `qtests_sparc` list (LEMU has `sun4m-escc-test` and `sun4m-apc-test` there) |
| wsh/0283-target-sparc-let-one-operand-fpops-ignore-rs1 | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0284-tests-qtest-test-one-operand-fpops-with-rs1-set-on-sun4m | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0285-hw-audio-sun-dbri-a-codec-in-the-speakerbox | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0286-hw-sparc-sun4m-give-the-ss-10-its-dbri-with-a-speakerbox | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0287-tests-qtest-test-the-ss-10-s-dbri-and-the-codec-s-slots | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0288-hw-audio-sun-dbri-record-from-the-audiodev-s-input | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0289-tests-qtest-test-the-dbri-s-recording | built on LEMU | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0300-hw-display-cg3-read-the-colour-map-back | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0301-tests-qtest-test-the-cg3-s-colour-map-read-back-on-s | ours | - | none | none | not in LEMU; applies: not checked yet |
| wsh/0315-target-sparc-recognise-Linux-2.2.5-s-schedule-for-li | ours | target/sparc: recognise linux 2.2.5's schedule() for linux-idle | [`089c483c95`](https://github.com/tenox7/lemu/commit/089c483c9556f7ee792e9f1b0f6fdb82f8bf8e71) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0316-tests-qtest-test-the-Linux-2.2.5-idle-loop-halt-on-s | ours | tests/qtest: test the linux 2.2.5 idle loop halt on sun4m | [`cd1135d42a`](https://github.com/tenox7/lemu/commit/cd1135d42a84b846de3f99d4286948f0531fea73) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0320-target-sparc-recognise-Linux-2.0-s-idle-loop-for-lin | ours | target/sparc: recognise linux 2.0's idle loop for linux-idle | [`d9c79a76e6`](https://github.com/tenox7/lemu/commit/d9c79a76e6645f698983b1e524f101f8c30e4faa) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0321-tests-qtest-test-the-Linux-2.0-idle-loop-halt-on-sun | ours | tests/qtest: test the linux 2.0 idle loop halt on sun4m | [`289075f7fd`](https://github.com/tenox7/lemu/commit/289075f7fdf59085d25307d44d29d0c75edc8006) | master ([#127](https://github.com/tenox7/lemu/pull/127)) | equal |
| wsh/0325-hw-sparc64-the-sun4v-ldom-machine-a-logical-domain-w | LEMU origin | Added support for sun4v-ldom SPARC64 machine type | [`a618841e03`](https://github.com/tenox7/lemu/commit/a618841e03de7a834d8718e99eae4733c62be5e4) | master | pair only; Tiago Costa's `-M sun4v-ldom`. Ported: the tick/stick callbacks' `qatomic_or` kept with this series' `timer->latched`, `sparc64_cpu_tick_irq_due()` beside the new CPU helpers, the guest-only access fault before `wsh/0245`'s guest-error log (LEMU's order), `helper_atomic_bad_asi()` before our `helper_ld_asi()`, and inject-nmi through `nmi_monitor_handler` (11.1.3 has no `raise_nmi`); the sun4v-related lines of `target/sparc`, `hw/sparc64` and `include/hw/sparc` then match LEMU master |
| wsh/0326-hw-sparc64-sun4v-ldom-loads-its-OpenBIOS-as-an-ELF-f | LEMU origin | Load ELF format OpenBIOS instead of flat binary, pairing it with sun4u OpenBIOS format | [`8866958618`](https://github.com/tenox7/lemu/commit/886695861804a25987c8e1438a247b8fd21733f0) | master | pair only |
| wsh/0327-docs-the-sun4v-ldom-machine | LEMU origin | Documentation added for sun4v-ldom | [`7b0b12b82e`](https://github.com/tenox7/lemu/commit/7b0b12b82e2092e33d7342c346c61a6de0a196d8) | master | pair only |
| wsh/0328-docs-more-on-sun4v-ldom | LEMU origin | Documentation about sun4v-ldom | [`78d5c33b68`](https://github.com/tenox7/lemu/commit/78d5c33b68d69415e8a501269c771ad46178eefd) | master | pair only |
| wsh/0329-hw-sparc64-sun4v-null-a-device-that-does-nothing-for | LEMU origin | Introducing sun4v-null device for libvirt compatibility | [`4b88b5466e`](https://github.com/tenox7/lemu/commit/4b88b5466e21fad54372790de93c8cccce0760af) | master | pair only (applied after the documentation, which it extends) |
| wsh/0330-configs-a-sparc64-build-with-only-the-sun4v-ldom-mac | LEMU origin | Adding the possibility of building a lite SPARC64 emulator with only sun4v-ldom machine type | [`a9b925d975`](https://github.com/tenox7/lemu/commit/a9b925d975cf26cfb2793be39d68f49b2f038bc8) | master | pair only; the package build doesn't use it |
| wsh/0376-hw-sparc64-sun4v_hv-drop-console-output-when-the-bac | LEMU origin | hw/sparc64/sun4v_hv: drop console output when the backend fails for good | [`2e8b309db1`](https://github.com/tenox7/lemu/commit/2e8b309db13616c84c39396e32c9c556f34452fc) | master | pair only; taken in LEMU intake r6 (2026-12-22). A sun4v-ldom guest with its console on a socket chardev and no client (PVE's `serial0: socket` until `qm terminal` connects) no longer has its output retried (OpenBIOS: up to 100,000 times a character; the stall LEMU saw was not reproduced on the PVE test host, see `submodules/SPARC.md`, "sparc64: sun4v-ldom"); `sun4v-ldom-test` case `console-no-client` (`wsh/0380`) |
| wsh/0377-hw-sparc64-sun4v_ldom-free-the-nvram-and-domaining-s | ours | hw/sparc64/sun4v_ldom: free the nvram and domaining strings | [`b86a419e6b`](https://github.com/tenox7/lemu/commit/b86a419e6b318bdd52cc56c52cef0782ec285ed2) | master ([#123](https://github.com/tenox7/lemu/pull/123)) | equal; written for LEMU on its `master` and taken here in r6 (the leak is in `wsh/0325`) |
| wsh/0378-hw-sparc64-sun4v_ldom-hwcap-list-from-the-CPU-model- | LEMU origin | hw/sparc64/sun4v_ldom: hwcap-list from the CPU model, T2 has vis2 and popc | [`fa87423ac2`](https://github.com/tenox7/lemu/commit/fa87423ac2653ff3650c90ac109f69fc750ee61e) | master | pair only; taken in r6. qemu-server passes no `-cpu` for sun4v-ldom, so PVE guests keep the T1's `vis` |
| wsh/0379-target-sparc-the-sun4v-MMU-takes-the-context-0-index | built on LEMU | - | none | none | not in LEMU: a fix of LEMU's `hv_native.c` (`wsh/0325`) for this repository's context 0 softmmu indexes (`wsh/0238`, not in LEMU), so it goes with `0238` if that is offered; LEMU itself is not affected |
| wsh/0380-tests-qtest-test-the-sun4v-ldom-console-without-a-cl | built on LEMU | - | none | none | not in LEMU; `console-no-client` tests LEMU's `2e8b309db1` (`wsh/0376`) and would apply to LEMU's `master` with its own `meson.build` line (not checked yet); `ctx0-indexes` needs `wsh/0238` and `0379` |
| wsh/0473-target-sparc-pil-keeps-4-bits | LEMU origin | target/sparc: %pil keeps 4 bits | [`1c188f5476`](https://github.com/tenox7/lemu/commit/1c188f54769e4c7e3d9ea180aa1d7884b1b760c9) | [#150](https://github.com/tenox7/lemu/pull/150), merged | pair only: by Jade Nekotenshi, as all rows to 0483; same code |
| wsh/0474-tests-qtest-test-that-sun4u-s-pil-keeps-4-bits | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0475-target-sparc-only-PSTATE.IE-and-PIL-hold-a-sun4u-int | LEMU origin | target/sparc: only PSTATE.IE and PIL hold a sun4u interrupt back | [`e9f7e92413`](https://github.com/tenox7/lemu/commit/e9f7e924134a89eb41de15fbd5ed35bb8d20a642) | [#150](https://github.com/tenox7/lemu/pull/150), merged | pair only: same code |
| wsh/0476-tests-qtest-test-what-holds-a-sun4u-interrupt-back | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0477-hw-display-cg6-a-font-write-moves-the-right-edge-alo | LEMU origin | hw/display/cg6: a font write moves the right edge along too | [`4b27745c80`](https://github.com/tenox7/lemu/commit/4b27745c80e3cdf08d492d4d1de5869e5e4ad9f1) | [#150](https://github.com/tenox7/lemu/pull/150), merged | pair only: same code |
| wsh/0478-hw-display-cg6-a-read-of-the-draw-register-draws-the | LEMU origin | hw/display/cg6: a read of the draw register draws the shape | [`720cbf15df`](https://github.com/tenox7/lemu/commit/720cbf15df717ec1f124b647abf8e6b5cdcebbe0) | [#150](https://github.com/tenox7/lemu/pull/150), merged | pair only: same code |
| wsh/0479-tests-qtest-test-the-cg6-s-font-rows-and-shapes | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0480-hw-char-a-Sun-mouse-sends-its-motion-in-both-pairs-o | LEMU origin | hw/char/escc: two commits on the Sun mouse's pairs | [`81e051d7b0`](https://github.com/tenox7/lemu/commit/81e051d7b00b307aba951954763fb8ab8d0de1bc) | [#150](https://github.com/tenox7/lemu/pull/150), merged | with [`75dce4264c`](https://github.com/tenox7/lemu/commit/75dce4264ca15213e1f0bedee6e3bb63c443829d) in one patch; the split is in `sun_mouse_first()`, which sun4u's `chardev-sunmouse` (not in LEMU's change) uses too |
| wsh/0481-tests-qtest-test-the-two-pairs-of-a-Sun-mouse-s-pack | built on LEMU | - | none | none | not in LEMU in this form (#150 has a `mouse-pairs` case of its own) |
| wsh/0482-hw-char-escc-RR1-says-all-sent-after-a-reset | LEMU origin | hw/char/escc: RR1 says all sent after a reset | [`a7ff8df124`](https://github.com/tenox7/lemu/commit/a7ff8df124b363e70f73e47557e4e279df37605e) | [#150](https://github.com/tenox7/lemu/pull/150), merged | pair only: same code; LEMU's test is for its Ultra 2 |
| wsh/0483-tests-qtest-test-RR1-of-the-ESCC-after-a-reset | built on LEMU | - | none | none | not in LEMU; tests the patch before it |

| OpenBIOS patch | class | LEMU side (file, commit subject) | hash | branch | status |
|---|---|---|---|---|---|
| openbios/0001-esp-treat-a-selection-timeout-as-no-device.patch | ours | machines/openbios/patches/0001-esp-treat-a-selection-timeout-as-no-device.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0002-cgthree-map-only-the-console-lines-that-fit.patch | LEMU origin | machines/sun4m/cgthree/cgthree.fs, "pc-bios: let the cg3 fcode run screens bigger than 1024 x 768" | [`9ea85e132e`](https://github.com/tenox7/lemu/commit/9ea85e132e) | master | pair only |
| openbios/0003-sparc64-list-the-whole-virtual-address-space-as-available.patch | ours | machines/openbios/patches/0003-sparc64-list-the-whole-virtual-address-space-as-available.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0004-sparc64-give-the-cpu-node-the-icache-size.patch | ours | machines/openbios/patches/0004-sparc64-give-the-cpu-node-the-icache-size.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0005-sparc64-leave-no-active-package-after-preopen.patch | ours | machines/openbios/patches/0005-sparc64-leave-no-active-package-after-preopen.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0006-sparc64-client-dont-define-a-forth-constant.patch | ours | machines/openbios/patches/0006-sparc64-client-dont-define-a-forth-constant.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0007-sparc64-fcode-consume-instance-in-defining-words.patch | ours | machines/openbios/patches/0007-sparc64-fcode-consume-instance-in-defining-words.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0008-sparc32-enter-the-prompt-on-op_enter-and-resume-with-go.patch | ours | machines/openbios/patches/0008-sparc32-enter-the-prompt-on-op_enter-and-resume-with-go.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0009-sparc64-name-upa-and-ebus-children-like-obp.patch | ours | machines/openbios/patches/0009-sparc64-name-upa-and-ebus-children-like-obp.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0010-sparc64-pathres-interposed-package-gets-the-device-my-unit.patch | ours | machines/openbios/patches/0010-sparc64-pathres-interposed-package-gets-the-device-my-unit.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0011-sparc64-put-ide-drives-under-the-controller.patch | ours | machines/openbios/patches/0011-sparc64-put-ide-drives-under-the-controller.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0013-sparc64-ofmem-keep-the-upper-bits-of-physical-addresses-in-align_ptr.patch | ours | machines/openbios/patches/0013-sparc64-ofmem-keep-the-upper-bits-of-physical-addresses-in-align_ptr.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0014-sparc64-ofmem-find-claim-memory-whose-1-1-virtual-range-is-free.patch | ours | machines/openbios/patches/0014-sparc64-ofmem-find-claim-memory-whose-1-1-virtual-range-is-free.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0015-sparc64-return-the-whole-physical-address-in-phys-lo.patch | ours | machines/openbios/patches/0015-sparc64-return-the-whole-physical-address-in-phys-lo.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0016-sparc64-client-interface-runs-with-interrupts-disabled.patch | ours | machines/openbios/patches/0016-sparc64-client-interface-runs-with-interrupts-disabled.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0017-sparc64-fcode-put-xa-plus-and-xa1-plus-into-the-64-bit-table.patch | ours | machines/openbios/patches/0017-sparc64-fcode-put-xa-plus-and-xa1-plus-into-the-64-bit-table.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0018-sparc32-give-the-cs4231-intr-9-the-level-of-its-sbus-level.patch | built on LEMU | machines/openbios/patches/0018-sparc32-give-the-cs4231-intr-9-the-level-of-its-sbus-level.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0019-sparc32-give-the-solaris-2.1-2.4-boot-block-the-obp-words-it-uses.patch | ours | machines/openbios/patches/0019-sparc32-give-the-solaris-2.1-2.4-boot-block-the-obp-words-it-uses.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0020-sparc32-keep-the-forth-heap-inside-the-firmwares-own-virtual-range.patch | ours | machines/openbios/patches/0020-sparc32-keep-the-forth-heap-inside-the-firmwares-own-virtual-range.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0021-sparc32-take-node-0-as-the-root-node-in-the-romvec-property-operations.patch | ours | machines/openbios/patches/0021-sparc32-take-node-0-as-the-root-node-in-the-romvec-property-operations.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0022-sparc32-run-the-romvec-calls-with-interrupts-masked.patch | ours | machines/openbios/patches/0022-sparc32-run-the-romvec-calls-with-interrupts-masked.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0023-client-call-method-store-the-catch-result-only-when-nret-is-not-0.patch | ours | machines/openbios/patches/0023-client-call-method-store-the-catch-result-only-when-nret-is-not-0.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0024-sparc64-ofmem-list-whole-pages-in-memory-available.patch | ours | machines/openbios/patches/0024-sparc64-ofmem-list-whole-pages-in-memory-available.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0025-sparc64-leave-out-the-ebus-floppy-node.patch | ours | machines/openbios/patches/0025-sparc64-leave-out-the-ebus-floppy-node.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0026-fb8-blink-screen-dont-wait-on-a-counter-that-may-be-stopped.patch | ours | machines/openbios/patches/0026-fb8-blink-screen-dont-wait-on-a-counter-that-may-be-stopped.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0027-sparc32-leave-out-the-apc-node-on-the-lx-and-the-voyager.patch | ours | machines/openbios/patches/0027-sparc32-leave-out-the-apc-node-on-the-lx-and-the-voyager.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0028-sparc32-name-the-ss600mp-dma-and-lebuffer-nodes-as-sunos-4.1.2-knows-them.patch | ours | machines/openbios/patches/0028-sparc32-name-the-ss600mp-dma-and-lebuffer-nodes-as-sunos-4.1.2-knows-them.patch, "machines/openbios: add the sparc32 patch for the ss-600mp's dma and lebuffer nodes" | [`7e8ee7b377`](https://github.com/tenox7/lemu/commit/7e8ee7b377) | master ([#35](https://github.com/tenox7/lemu/pull/35)) | equal (code byte-identical; LEMU's message leaves out "with pve-qemu wsh/0064") |
| openbios/0029-sparc32-leave-out-the-cs4231-node-where-qemu-has-no-codec.patch | ours | machines/openbios/patches/0029-sparc32-leave-out-the-cs4231-node-where-qemu-has-no-codec.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0030-sparc64-reset-the-machine-on-the-client-interface-boot-service.patch | ours | machines/openbios/patches/0030-sparc64-reset-the-machine-on-the-client-interface-boot-service.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0031-sparc64-give-the-solaris-2.5.1-2.6-boot-block-init-program-and-go.patch | ours | machines/openbios/patches/0031-sparc64-give-the-solaris-2.5.1-2.6-boot-block-init-program-and-go.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0032-sparc64-keep-interrupts-disabled-in-the-mmu-miss-handlers.patch | ours | machines/openbios/patches/0032-sparc64-keep-interrupts-disabled-in-the-mmu-miss-handlers.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0033-sparc64-save-and-restore-the-trap-state-of-tl-4-to-1.patch | ours | machines/openbios/patches/0033-sparc64-save-and-restore-the-trap-state-of-tl-4-to-1.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0034-sparc32-mark-the-cs4231-intr-as-an-sbus-interrupt-0x39.patch | built on LEMU | machines/openbios/patches/0034-sparc32-mark-the-cs4231-intr-as-an-sbus-interrupt-0x39.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0035-sparc64-give-the-ebus-8042-a-kdmouse-child.patch | ours | machines/openbios/patches/0035-sparc64-give-the-ebus-8042-a-kdmouse-child.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0036-sparc64-list-the-sabre-64-bit-memory-space-in-its-ranges.patch | ours | machines/openbios/patches/0036-sparc64-list-the-sabre-64-bit-memory-space-in-its-ranges.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0037-sparc64-give-openprom-the-aligned-allocator-property.patch | ours | machines/openbios/patches/0037-sparc64-give-openprom-the-aligned-allocator-property.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0038-sparc64-leave-the-lock-bit-out-of-the-translations-property.patch | ours | machines/openbios/patches/0038-sparc64-leave-the-lock-bit-out-of-the-translations-property.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0039-sparc64-name-the-root-node-sun-ultra-5-10.patch | ours | machines/openbios/patches/0039-sparc64-name-the-root-node-sun-ultra-5-10.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0040-sparc32-take-the-srmmu-tables-from-chunks-of-a-larger-heap.patch | ours | machines/openbios/patches/0040-sparc32-take-the-srmmu-tables-from-chunks-of-a-larger-heap.patch, "machines/openbios: patches for sparc32 and a build script" | [`3bc9324a1a`](https://github.com/tenox7/lemu/commit/3bc9324a1a) | master | equal (byte-identical) |
| openbios/0041-sparc64-boot-the-bootspec-of-a-clients-reboot-after-the-reset.patch | ours | machines/openbios/patches/0041-sparc64-boot-the-bootspec-of-a-clients-reboot-after-the-reset.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0042-sparc64-give-the-ebus-8042-an-interrupt-for-each-port.patch | ours | machines/openbios/patches/0042-sparc64-give-the-ebus-8042-an-interrupt-for-each-port.patch, "machines/openbios: patches for sparc64" | [`68230f0261`](https://github.com/tenox7/lemu/commit/68230f0261) | master | equal (byte-identical) |
| openbios/0043-sun4v-add-the-sun4v-ldom-architecture.patch | LEMU origin | machines/openbios/patches/0043-sun4v-add-the-sun4v-ldom-architecture.patch, "machines/openbios: sun4v firmware for -M sun4v-ldom" | [`ad9980b6a1`](https://github.com/tenox7/lemu/commit/ad9980b6a1) | master | pair only: byte-identical; Tiago Costa's sun4v port, taken by LEMU. Built alone as `openbios-sun4v`, the firmware of `-M sun4v-ldom` (`wsh/0325`-`0330`; `submodules/SPARC.md`, "sun4v-ldom") |
| openbios/0044-sparc64-clear-the-memory-a-client-releases.patch | LEMU origin | machines/openbios/patches/0044-sparc64-clear-the-memory-a-client-releases.patch, "machines/openbios: clear the memory a client releases on sparc64" | [`e5679f380b`](https://github.com/tenox7/lemu/commit/e5679f380b) | master | pair only: byte-identical |
| openbios/0045-sparc64-an-interrupt-for-the-ebus-power-node.patch | LEMU origin | machines/openbios/patches/0045-sparc64-an-interrupt-for-the-ebus-power-node.patch, "machines/openbios: an interrupt for the sun4u power node" | [`0324908999`](https://github.com/tenox7/lemu/commit/0324908999) | master | pair only: byte-identical |
| openbios/0046-sparc64-run-the-fcode-in-a-display-cards-expansion-rom.patch | LEMU origin | machines/openbios/patches/0046-sparc64-run-the-fcode-in-a-display-cards-expansion-rom.patch, "machines/openbios: run the fcode in a display card's rom on sparc64" | [`b371a483fa`](https://github.com/tenox7/lemu/commit/b371a483fa) | master | pair only: byte-identical |
| openbios/0047-sparc64-a-sun-keyboard-and-mouse-on-two-su-ports-of-the-ebus.patch | LEMU origin | machines/openbios/patches/0047-sparc64-a-sun-keyboard-and-mouse-on-two-su-ports-of-the-ebus.patch, "machines/openbios: a sun keyboard and mouse on two su ports of the ebus" | [`7d83dbbd17`](https://github.com/tenox7/lemu/commit/7d83dbbd17) | master | pair only: byte-identical; goes with `wsh/0222` |
| openbios/0048-sparc64-poll-the-ide-status-every-10-us.patch | LEMU origin | machines/openbios/patches/0048-sparc64-poll-the-ide-status-every-10-us.patch, "machines/openbios: poll the ide status every 10 us on sparc64" | [`03674b7d31`](https://github.com/tenox7/lemu/commit/03674b7d31cd05a802207c6f1275b399c67015d1) | master | pair only: byte-identical |
| openbios/m64/m64.fth (`QEMU,m64B.bin`) | LEMU origin | machines/sun4u/m64/m64.fth, "machines/sun4u: fcode for the ati rage pro" | [`cfe1ff6fa7`](https://github.com/tenox7/lemu/commit/cfe1ff6fa7) | master | pair only: `m64.fth` and `LICENSE` byte-identical; `openbios/Dockerfile` tokenizes it in place of LEMU's prebuilt `pc-bios/QEMU,m64B.bin` (the same `toke`) |
| openbios/cgsix/cgsix.fs (`QEMU,cgsix.bin`) | LEMU origin | machines/sun4m/cgsix/cgsix.fs, in [#30](https://github.com/tenox7/lemu/pull/30) | [`3cc3119ab6`](https://github.com/tenox7/lemu/commit/3cc3119ab66cf28b937b895421bc54258c13e2a1) | master | pair only: `cgsix.fs` byte-identical; the ROM `openbios/Dockerfile` tokenizes from it is byte-identical to LEMU's `pc-bios/QEMU,cgsix.bin` |

## x86

LEMU's x86 fixes that wsh-pve carries, taken on 2026-12-12 from `master` at `bdada69621` (*LEMU
origin*, branch `master`, no pull request). Each patch keeps its author and has an `Origin:` line;
all are by Antoni Sawicki but where the status names another author. The code is LEMU's but where
the status says otherwise; the patches apply to 11.1.3 after `wsh/0222` without fuzz. The x86
patch of our own, `wsh/0051`-`0052`, is in the table above.

| wsh patch | class | LEMU commit subject | hash | branch | status |
|---|---|---|---|---|---|
| wsh/0223-hw-intc-apic-show-the-APIC-in-CPUID-again-after-a-re | LEMU origin | hw/intc/apic: show the APIC in CPUID again after a reset | [`8f92b13165`](https://github.com/tenox7/lemu/commit/8f92b13165) | master | pair only; with its qtest `apic-reset-test` |
| wsh/0224-hw-input-ps2-don-t-lose-mouse-clicks-when-the-queue- | LEMU origin | hw/input/ps2: don't lose mouse clicks when the queue is full | [`b96ff85d8c`](https://github.com/tenox7/lemu/commit/b96ff85d8c) | master | pair only |
| wsh/0225-hw-input-ps2-update-the-mouse-state-before-raising-t | LEMU origin | hw/input/ps2: update the mouse state before raising the interrupt | [`09a0846bcd`](https://github.com/tenox7/lemu/commit/09a0846bcd) | master | pair only; the follow-up of `0224` |
| wsh/0226-hw-input-ps2-end-mouse-wrap-mode-on-reset | LEMU origin | hw/input/ps2: end mouse wrap mode on reset | [`04ceff3974`](https://github.com/tenox7/lemu/commit/04ceff3974) | master | pair only |
| wsh/0227-hw-display-vga-add-a-native_mode-hook | LEMU origin | hw/display/vga: add a partial-init quirk and a native_mode hook | [`b819438e2b`](https://github.com/tenox7/lemu/commit/b819438e2b) | master | pair only: by Ørjan Malde; only the `native_mode` hook, for `0228` (without `partial-init` and the s3-trio64 hunk); new subject |
| wsh/0228-hw-display-cirrus-draw-packed-pixels-whenever-sr7-se | LEMU origin | hw/display/cirrus: draw packed pixels whenever sr7 selects them | [`032b86c65e`](https://github.com/tenox7/lemu/commit/032b86c65e) | master | pair only |
| wsh/0229-hw-display-cirrus-redraw-the-hardware-cursor-when-it | LEMU origin | hw/display/cirrus: redraw the hardware cursor when its image changes | [`1269c5b74b`](https://github.com/tenox7/lemu/commit/1269c5b74b) | master | pair only |
| wsh/0230-hw-display-cirrus-count-dword-aligned-color-expansio | LEMU origin | hw/display/cirrus: count dword-aligned color expansion lines in bytes | [`3bccaca70b`](https://github.com/tenox7/lemu/commit/3bccaca70b) | master | pair only |
| wsh/0231-hw-display-cirrus-double-the-height-when-cr17-counts | LEMU origin | hw/display/cirrus: double the height when cr17 counts lines in pairs | [`6029ad9585`](https://github.com/tenox7/lemu/commit/6029ad9585) | master | pair only |
| wsh/0232-hw-display-cirrus_vga-color-expansion-ignores-the-so | LEMU origin | hw/display/cirrus_vga: color expansion ignores the source pitch | [`a2eb37709d`](https://github.com/tenox7/lemu/commit/a2eb37709d) | master | pair only: by Natalia Portillo; behind `colorexpand-packed` (off) from `0233` |
| wsh/0233-hw-display-cirrus_vga-the-bebox-s-blit-check-only-wh | LEMU origin | hw/display/cirrus_vga: the bebox's blit check and pitch only when asked | [`13d294b08d`](https://github.com/tenox7/lemu/commit/13d294b08d) | master | pair only: by Natalia Portillo; only `colorexpand-packed`, default off as in LEMU; `gd5434-pitch32` left out with `3bce207da3` (below); the property follows `blitter` (11.1.3 has no `partial-init` or `bar0-mb`); new subject |
| wsh/0234-hw-display-cirrus-show-clock-x2-8-bpp-modes-and-thei | LEMU origin | hw/display/cirrus: show clock x2 8 bpp modes and their cursor | [`7a9277069e`](https://github.com/tenox7/lemu/commit/7a9277069e) | master | pair only: without the `cirrus_cursor_state()` hunk (LEMU's cursor report, not in 11.1.3, as for `0221`) and the `machines/rm200` notes |
| wsh/0235-hw-display-cirrus-count-line-compare-per-field-in-in | LEMU origin | hw/display/cirrus: count line compare per field in interlaced modes | [`54f27990d4`](https://github.com/tenox7/lemu/commit/54f27990d4) | master | pair only |
| wsh/0236-hw-audio-cs4231a-base-count-is-samples-less-one-one- | LEMU origin | hw/audio/cs4231a: base count is samples less one, one-shot dma stops | [`1d8873f2b3`](https://github.com/tenox7/lemu/commit/1d8873f2b3) | master | pair only: by Natalia Portillo; behind `exact-dma` (off) from `0237` |
| wsh/0237-hw-audio-cs4231a-exact-dma-counts-only-when-asked | LEMU origin | hw/audio/cs4231a: exact dma counts only when asked | [`6a27ae8d00`](https://github.com/tenox7/lemu/commit/6a27ae8d00) | master | pair only: by Natalia Portillo; `exact-dma`, default off as in LEMU |
| wsh/0381-hw-i386-vmmouse-take-only-the-low-32-bits-of-the-bac | LEMU origin | hw/i386/vmmouse: take only the low 32 bits of the backdoor registers | [`de9862f98e`](https://github.com/tenox7/lemu/commit/de9862f98e50cf0a49a9108327bdb00c77eaf5e0) | master | pair only; taken in LEMU intake r6 (2026-12-22) from `master` at `07a854bca5`. PVE's x86 machines have the VMware port (qemu-server leaves `vmport` at its default), so a 64-bit guest's vmmouse driver (Solaris 11 seen in LEMU) gets the fix |
| wsh/0484-target-i386-tcg-sync-the-flags-before-far-jumps-call | LEMU origin | target/i386/tcg: sync the flags before far jumps, calls and iret | [`3ae738c964`](https://github.com/tenox7/lemu/commit/3ae738c96450103db49b56ecf23c812b85dfcab7) | [#145](https://github.com/tenox7/lemu/pull/145), merged | pair only: by Jade Nekotenshi; same code. NeXTSTEP not run here; the qtest fails before and passes after, and Windows 3.1 on MS-DOS 6.22 starts and ends under TCG |
| wsh/0485-tests-qtest-test-the-flags-a-task-switch-saves | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0489-target-i386-fix-80-bit-loads-and-stores-that-cross-a | LEMU origin | target/i386: fix 80-bit loads and stores that cross a page | [`614cd9c49f`](https://github.com/tenox7/lemu/commit/614cd9c49ffe4bd323873b65ac1beaac77ad1604) | master | pair only: same code; LEMU tests it with `tests/tcg` |
| wsh/0490-tests-qtest-test-80-bit-loads-and-stores-that-cross | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0491-target-i386-keep-o-s-a-and-p-flags-in-bt-bts-btr-and | LEMU origin | target/i386: keep o, s, a and p flags in bt, bts, btr and btc | [`1e65be3fb4`](https://github.com/tenox7/lemu/commit/1e65be3fb43f88ec4316093a292e5432b302dfda) | master | pair only: same code |
| wsh/0492-tests-qtest-test-the-flags-after-bt-bts-btr-and-btc | built on LEMU | - | none | none | not in LEMU; tests the patch before it |

`wsh/0489`-`0492` (2026-12-26): LEMU tests the first with a `tests/tcg` program and has no test for the
second; the qtests here run the same instructions under TCG and, by hand, under KVM (Core i9-9900K), where
both pass without the fixes. Alpine 3.19 x86 under TCG: before, 398 of 511 stores over a page boundary went
to the wrong page and 750 of 1000 `bt` changed a flag; after, none.
| wsh/0493-hw-scsi-lsi53c895a-let-go-of-the-bus-on-a-scsi-bus-r | LEMU origin | hw/scsi/lsi53c895a: let go of the bus on a scsi bus reset | [`9ed682c7b9`](https://github.com/tenox7/lemu/commit/9ed682c7b969c1928232904927719ed9f7e72268) | master | without LEMU's `sto_pending` and `lsi_discard_completed_requests()` (parts of changes not carried here) |
| wsh/0494-tests-qtest-test-a-bus-reset-of-the-LSI-53C895A-in-a | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0495-hw-scsi-lsi53c895a-ignore-the-low-bits-of-a-table-ad | LEMU origin | hw/scsi/lsi53c895a: ignore the low bits of a table address | [`596fa30b0d`](https://github.com/tenox7/lemu/commit/596fa30b0ded4c8f09ef76882f357e7e80ed3ddb) | master | pair only: same code |
| wsh/0496-tests-qtest-test-the-LSI-53C895A-s-table-address | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0497-hw-scsi-lsi53c895a-sfbr-operand-in-move-to-sfbr | LEMU origin | hw/scsi/lsi53c895a: sfbr operand in move to sfbr | [`7d5051e526`](https://github.com/tenox7/lemu/commit/7d5051e526ec216d8fc117ca2ab85dee54a61f9d) | master | pair only: same code |
| wsh/0498-tests-qtest-test-the-LSI-53C895A-s-move-to-SFBR | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0499-hw-scsi-lsi53c895a-reject-SDTR | LEMU origin | hw/scsi/lsi53c895a: reject SDTR | [`8be9a9ad46`](https://github.com/tenox7/lemu/commit/8be9a9ad465065b961c9d175d137db70897c5c6e) | master | pair only: same code |
| wsh/0500-tests-qtest-test-SDTR-on-the-LSI-53C895A | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0501-hw-scsi-lsi53c895a-keep-SIP-set-until-SIST0-and-SIST | LEMU origin | hw/scsi/lsi53c895a: keep SIP set until SIST0 and SIST1 are both read | [`a2b72d2e97`](https://github.com/tenox7/lemu/commit/a2b72d2e974cc91be0e32d0d3f54058a03240788) | master | **differs:** LEMU raises the saved state's version (to 3); here the state goes in a subsection, sent only when it is needed, so migration to and from older packages works |
| wsh/0502-tests-qtest-test-SIP-of-the-LSI-53C895A-also-in-a-mi | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0503-hw-net-pcnet-hold-received-packets-while-the-RX-ring | LEMU origin | hw/net/pcnet: hold received packets while the RX ring is full | [`529d2dd756`](https://github.com/tenox7/lemu/commit/529d2dd7568673351d7390a921450c46d964c814) | master | pair only: same code. Not safe without `0505` and `0506` |
| wsh/0504-hw-net-pcnet-chain-a-received-frame-through-as-many | LEMU origin | hw/net/pcnet: chain a received frame through as many buffers as it needs | [`054a40a025`](https://github.com/tenox7/lemu/commit/054a40a025445a507e9898319a0746bd4b47453d) | master | pair only: same code |
| wsh/0505-hw-net-pcnet-write-a-finished-receive-descriptor-onc | LEMU origin | hw/net/pcnet: write a finished receive descriptor once | [`28e320927e`](https://github.com/hwinther/lemu/commit/28e320927ef5f65a2d422066bdbbe54f369d1478) | [#153](https://github.com/tenox7/lemu/pull/153), open | pair only: same code; written for LEMU after it was found here |
| wsh/0506-hw-net-pcnet-let-a-waiting-frame-not-jump-over-a-buf | LEMU origin | hw/net/pcnet: let a waiting frame not jump over a buffer | [`7a0fa5859f`](https://github.com/hwinther/lemu/commit/7a0fa5859f0fc27d8fb9d83eaa0c83fc24e9259e) | [#153](https://github.com/tenox7/lemu/pull/153), open | pair only: same code; written for LEMU after it was found here |
| wsh/0507-tests-qtest-test-the-pcnet-s-receive-ring | LEMU origin | tests/qtest: test the pcnet's receive ring | [`53c62c89c5`](https://github.com/hwinther/lemu/commit/53c62c89c549707c070e9359e0c8ba76d730b4d7) | [#153](https://github.com/tenox7/lemu/pull/153), open | pair only: same test |
| wsh/0508-tests-qtest-test-a-frame-in-many-receive-buffers-of | built on LEMU | - | none | none | not in LEMU; tests `0504` |
| wsh/0509-hw-net-pcnet-take-CSR76-and-CSR78-as-two-s-complemen | LEMU origin | hw/net/pcnet: take CSR76 and CSR78 as two's complements | [`53a6bebc74`](https://github.com/tenox7/lemu/commit/53a6bebc740a3cd532d4d621e54714d9e72b98a0) | [#149](https://github.com/tenox7/lemu/pull/149), merged | pair only: by Jade Nekotenshi; same code |
| wsh/0510-tests-qtest-test-the-PCnet-s-ring-length-registers | built on LEMU | - | none | none | not in LEMU; tests the patch before it |
| wsh/0511-hw-net-pcnet-let-a-board-clear-txon-on-stop | LEMU origin | hw/net/pcnet: let a board clear txon on stop | [`0022c238a9`](https://github.com/tenox7/lemu/commit/0022c238a9e64c54763d5abff99406637a6152d3) | master | pair only: same code, no user here (LEMU's Jensen sets it) |
| wsh/0512-hw-net-pcnet-lance-loopback-for-boards-that-ask-for | LEMU origin | hw/net/pcnet: lance loopback for boards that ask for it | [`ff4ca3dfa3`](https://github.com/tenox7/lemu/commit/ff4ca3dfa3a1cf46f643b6a23ee07b3a46d7b0ad) | master | pair only: same code, no user here (LEMU's HP 98643 sets it) |

`wsh/0493`-`0502` (2026-12-26): `0501` is not LEMU's code as it stands. LEMU raises the version of
`lsiscsi`'s saved state, and a VM could then no longer be migrated to an older `pve-qemu-kvm`. Here the new
state goes in the subsection `lsiscsi/sist-unread`, sent only when a guest has read one of SIST0 and SIST1
and not the other; in that moment, and only then, a migration to an older package fails and the VM goes on
where it is.

`wsh/0503`-`0512` (2026-12-26): `pcnet_receive()`, `pcnet_transmit()` and `lance.c` are the same as on LEMU's
branch `fix/pcnet-rx-descriptor-once` (`53c62c89c5`, on `master` at `a90cf450c1`). What still differs in
`pcnet.c`, `pcnet.h` and `pcnet-pci.c`: LEMU's Am79C971 (`fast`), `dword-decode`, `x-pci-vendor-id` and BCR19
reset value, not carried here; CSR76 and CSR78 (`0509`), on LEMU's `master` since 2026-12-28 but not on that branch; and the poll timer's
re-entrancy guard, from pve-qemu.

`wsh/0513`-`0521` (2026-12-26) are fixes of our own for the LSI 53C895A, written from QEMU's code and
seen on plain QEMU 11.1.3. LEMU has two of the three crashes covered another way:

- `0513`, `blk_lock_medium()` and `blk_eject()` as `co_wrapper_mixed`: the same two words are changed in LEMU's
  import of the IA-64 target ([`9921aba710`](https://github.com/tenox7/lemu/commit/9921aba710)). QEMU's rules for
  these functions leave little choice; the reason and the test are ours.
- `0518`, open commands in a migration: LEMU refuses with `-EBUSY`. Here they go with the VM, because a guest with
  busy disks nearly always has some, and LEMU's way it could not be migrated. LEMU also starts I/O in the stopped
  VM (`0516`) and doesn't take a command that arrives without the controller's part (`0520`); from the code,
  not tried there.

`wsh/0524` (2026-12-27) takes from the same import how a command that ends while disconnected gives its status: the
target reselects. LEMU's `master` does it with `task-attributes=on` only, which its IA-64 machines set.

All three faults are in LEMU too, tried there on 2026-12-27 with our qtests (`master` at `2b3a70451b`, i386, three runs
each). LEMU's controller disconnects a data command only when IDENTIFY grants it (bit 6), which QEMU's doesn't look at:

| Case on LEMU's `master` | default, no disconnect | default, disconnect granted | `task-attributes=on` |
| --- | --- | --- | --- |
| a failed read of a disconnected command, then a reset (`0524`) | fine, never disconnected | QEMU ends | fine |
| a reset with two busy disks (`0526`) | fine | QEMU ends | QEMU ends |
| a read of DSTAT while INTF is set (`0528`) | not cleared | not cleared | not cleared |

LEMU's branch `fix/lsi-reset-with-pending-requests` (`49ec85e65f`, [#154](https://github.com/tenox7/lemu/pull/154), open) has all three fixes, without the
saved state of `0524`, because LEMU refuses a migration with commands in the queue. Its qtests pass; no guest was run on it.

Looked at and not taken:

- [`16020a652e`](https://github.com/tenox7/lemu/commit/16020a652e) (a command byte ends the wait after F8): QEMU 11.1.3 has no wait after F8. It
  answers F8 with a resend like any unknown command; the F8 handling came to LEMU with its Alpha
  Jensen machine ([`565bd957d5`](https://github.com/tenox7/lemu/commit/565bd957d5)) and the set 3 key type commands ([`52791f0c59`](https://github.com/tenox7/lemu/commit/52791f0c59)), which
  wsh-pve doesn't carry. Nothing to fix without them.
- [`3bce207da3`](https://github.com/tenox7/lemu/commit/3bce207da3) (the GD5434 counts the 32 bpp pitch twice) and the `gd5434-pitch32` half of
  [`13d294b08d`](https://github.com/tenox7/lemu/commit/13d294b08d): it acts only on chips before the GD5436. QEMU 11.1.3's `cirrus-vga` is a
  GD5446 and the property sits on it only; the GD5434 is LEMU's ([`1692dbcf1e`](https://github.com/tenox7/lemu/commit/1692dbcf1e), for its RM200).
- The `partial-init` property of [`b819438e2b`](https://github.com/tenox7/lemu/commit/b819438e2b) (VGA and `cirrus-vga` started as a video BIOS
  leaves them, for ARC and the NT HAL without a BIOS): not needed for `0228`, off by default in
  LEMU, and for firmware PVE's guests don't have.
- [`6a8b5a83de`](https://github.com/tenox7/lemu/commit/6a8b5a83de), Natalia Portillo's copyright lines in the files the BeBox work changed (it
  also touches files this repository doesn't change).

## In LEMU, not in wsh-pve

LEMU work near our patches that this repository does not carry (on `master` at `8734e84680`; the
items of 2026-12-12 to 12-16 checked at `4ce7fc6900`, four at `ca1051ba43` in LEMU intake r4, three
at `1aa297ddcb` in r5, the last five at `07a854bca5` in r6):

- Sun's firmware images: `pc-bios/ultra5-obp-3.31.bin` (OpenBoot 3.31 for the Ultra 5/10, from
  [`e4822c91a6`](https://github.com/tenox7/lemu/commit/e4822c91a68678448b950996118e3fe88543ed07)) and `pc-bios/ss20-obp-2.25.bin`
  ([`a323d0fd`](https://github.com/tenox7/lemu/commit/a323d0fde9f447fab6425b01b9539bbddb0e3bf7)). pve-qemu-kvm ships no Sun firmware in the package source; the Sun PROMs
  it installs come from `submodules/sparc` (hwinther/sparc). Since its `380cc26` that has
  `ultra5-obp-3.31.bin` (the same image), so the package installs it and qemu-server offers it as
  `bios: ultra5-obp-3.31.bin` (`submodules/SPARC.md`, "Sun's OpenBoot 3.31 on sun4u"). A VM without
  that setting still gets `-bios openbios-sparc64`. The SS-20 OBP is not taken.
- [`9e54a8af`](https://github.com/tenox7/lemu/commit/9e54a8afa95023caa3d83e8711d2d5fc97926d54) (the floppy controller's `dma-latency-us`): it builds on LEMU's `isa-fdc`
  seek latency and `cmd-drops-irq` work, which is not here, and only the Jensen (alpha) uses it.
- LEMU's `strict-ata` IDE properties (the base `wsh/0251` was ported off), the sun4v part of
  [`1cb8c06882`](https://github.com/tenox7/lemu/commit/1cb8c068827152b9e17e88c01ccf53fa4008036a) and LEMU's functional tests and `machines/` kits
  and notes for the Ultra 5/10 and the SS-20 (Solaris 7-10 kits and others).
- The prebuilt `pc-bios/openbios-sparc64` of [`03674b7d31`](https://github.com/tenox7/lemu/commit/03674b7d31cd05a802207c6f1275b399c67015d1): the patch
  in it is OpenBIOS 0048 here, built by `openbios/Dockerfile`.

- The Rage Pro's `cursor_state` hook (`wsh/0221` leaves it out) and what it serves:
  [`5e10eb178c`](https://github.com/tenox7/lemu/commit/5e10eb178c) (`GraphicHwOps.cursor_state`, display cards report their hardware
  cursor) and [`7fc692f3e6`](https://github.com/tenox7/lemu/commit/7fc692f3e6), for LEMU's MCP pointer tools. LEMU's `-vga ati` came with
  its IA-64 import ([`9921aba710`](https://github.com/tenox7/lemu/commit/9921aba710), for `ati-vga`); `wsh/0221` adds the option for
  `ati-rage-pro` only.
- [`568d28bb5e`](https://github.com/tenox7/lemu/commit/568d28bb5e), the pointer hotspot in `ui/pointer.c` with an MCP qtest: LEMU's MCP
  (`ui/pointer.c` is LEMU's), not in QEMU 11.1.3.
- Notes in LEMU's `machines/sun4u/README.md` ([`e191eb3a85`](https://github.com/tenox7/lemu/commit/e191eb3a85), [`449c24424a`](https://github.com/tenox7/lemu/commit/449c24424a),
  [`5bc5eadd49`](https://github.com/tenox7/lemu/commit/5bc5eadd49), [`8250d24d12`](https://github.com/tenox7/lemu/commit/8250d24d12), [`58aeb18818`](https://github.com/tenox7/lemu/commit/58aeb18818), [`f668a8a3f1`](https://github.com/tenox7/lemu/commit/f668a8a3f1)) and the
  rebuilt `pc-bios` images of the OpenBIOS commits: this repository builds its images from
  `openbios/` and keeps its notes in `submodules/SPARC.md`.

- From #35 (our SS-600MP series): the rebuilt `pc-bios/openbios-sparc32` ([`f802cacb51`](https://github.com/tenox7/lemu/commit/f802cacb51); built here
  by `openbios/Dockerfile` with OpenBIOS 0028), the functional test at the sun4m prompt
  ([`b2d17fe81f`](https://github.com/tenox7/lemu/commit/b2d17fe81f); LEMU's functional tests are not carried) and the notes in `machines/sun4m`
  ([`0bf46cc263`](https://github.com/tenox7/lemu/commit/0bf46cc263); ours are in `submodules/SPARC.md`).
- QEMU work after 11.1 that LEMU carries, in files we patch: the sparc64 `hwcap-list` for OpenBIOS
  ([`a1eb9a1720`](https://github.com/tenox7/lemu/commit/a1eb9a1720)), the crypto feature and instructions ([`93409277e1`](https://github.com/tenox7/lemu/commit/93409277e1) and the commits after it),
  `CPUClass::exception_name()` ([`1647c22d64`](https://github.com/tenox7/lemu/commit/1647c22d64)), all committed by QEMU's maintainers, and
  `ide_bus_reset()` with a reset kind ([`cafb3d9625`](https://github.com/tenox7/lemu/commit/cafb3d9625), posted to QEMU; `cmd646.c`). They come
  with a later QEMU, not by intake.
- Natalia Portillo's `esp.c` changes for the NeXT: vendor-group CDBs taken as 10 bytes when sent by
  PIO ([`f6b805dd07`](https://github.com/tenox7/lemu/commit/f6b805dd07)) and a DMA callback for data the DMA has only in part ([`d00bd0c573`](https://github.com/tenox7/lemu/commit/d00bd0c573)). No
  sparc guest here is known to need them; the first would change what the ESP does for any guest
  that sends a group 3, 6 or 7 command, so it is left for when one does.
- The `cursor_state` hook in `tcx.c` (as for the Rage Pro above): LEMU's MCP pointer tools.
- Natalia Portillo's ESCC change for the Lisa, WR2's vector read back through RR2
  ([`85ef6743da`](https://github.com/tenox7/lemu/commit/85ef6743da), [`fe7d2c3c4f`](https://github.com/tenox7/lemu/commit/fe7d2c3c4f)): it is behind a `vector-readback` property that is off by
  default and only the Lisa sets, so the Sun machines' ESCC is unchanged.
- Her IDE changes for RISC OS: register writes while DRQ waits, the DEV latch, and ATAPI READ HEADER,
  MODE SELECT and all-pages MODE SENSE ([`29ee4bd7a0`](https://github.com/tenox7/lemu/commit/29ee4bd7a0), [`967b1e1e62`](https://github.com/tenox7/lemu/commit/967b1e1e62), [`6cb8ae4c09`](https://github.com/tenox7/lemu/commit/6cb8ae4c09)). They
  are behind `regs-during-drq` and `atapi-sff8020`, which only the Acorn boards set; the
  sun4u CMD646 and the PC IDE behave as before.
- [`ff0e317080`](https://github.com/tenox7/lemu/commit/ff0e317080) (an insn fetched from I/O that crosses into the next page): it fixes an
  assert in `record_save()` of the QEMU after 11.1 that LEMU carries. QEMU 11.1.3's `record_save()`
  has no such assert, and SPARC instructions are aligned and never cross a page.
- Darrin M. Gorski's `modemctl` for socket chardevs ([`a318bd1c53`](https://github.com/tenox7/lemu/commit/a318bd1c53)): the guest's DTR
  hangs up the connection and DCD shows a peer. Off unless `modemctl=on` is given, and qemu-server
  passes no such option; worth a look again for a dial-in serial line (the retro network work),
  not before.
- LEMU's `bbs` chardev, a command line for the guest on a serial port with Hayes commands, XMODEM
  and flow control ([`379c3c6599`](https://github.com/tenox7/lemu/commit/379c3c6599) and the five `chardev/bbs` commits after it,
  [`a7198ff0b2`](https://github.com/tenox7/lemu/commit/a7198ff0b2) the last): a new backend that LEMU's serial gateway kits use; nothing in PVE
  would select it.
- The Solaris 11.4 kits that came with [`fa87423ac2`](https://github.com/tenox7/lemu/commit/fa87423ac2), for sun4v-ldom and the PC
  ([`8d6cc42750`](https://github.com/tenox7/lemu/commit/8d6cc42750), [`955de5dc0a`](https://github.com/tenox7/lemu/commit/955de5dc0a)) are LEMU's `machines/`, not carried. Its code and
  documentation are `wsh/0378`.
- LEMU's display front ends (SDL2 window size and zoom, Cocoa, the window title with the guest's
  screen size: [`409e0e677a`](https://github.com/tenox7/lemu/commit/409e0e677a), [`99a86c071a`](https://github.com/tenox7/lemu/commit/99a86c071a), [`7407805656`](https://github.com/tenox7/lemu/commit/7407805656),
  [`a384174ab3`](https://github.com/tenox7/lemu/commit/a384174ab3), [`43e82707ef`](https://github.com/tenox7/lemu/commit/43e82707ef)) and `ui/pointer` ([`d6eca19a9b`](https://github.com/tenox7/lemu/commit/d6eca19a9b), for its MCP):
  PVE's QEMU has no local window.
- The QEMU commits of step 4 of LEMU's merge of a newer QEMU ([`653966217c`](https://github.com/tenox7/lemu/commit/653966217c), with
  [`3890e6289d`](https://github.com/tenox7/lemu/commit/3890e6289d)): fixes in `io/`, `net/`, virtio, USB and `whpx` of QEMU's own; they come with a
  later QEMU and Proxmox's rebase, not by intake.
