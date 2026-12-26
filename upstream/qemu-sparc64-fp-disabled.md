# QEMU sparc64: `movcc` on `%fcc`, `alignaddr` and `bmask` don't trap with the FPU off

Material for a bug report to QEMU. Found on Debian 13 and reproduced on plain QEMU 11.1.3 with a
test that needs no guest OS. The patches are pve-qemu's `wsh/0486` (`movcc`) and `wsh/0487`
(`alignaddr`, `bmask`), the qtest `wsh/0488` (all in `submodules/pve-qemu.patch`). None of it is
LEMU code or needs any. QEMU doesn't take AI-generated code, so this note describes the change for a
patch written by hand.

- **Affected:** `movcc` on `%fcc`: every release looked at, 0.9.1 to 11.1.3, and master on
  2026-12-26. `alignaddr`, `alignaddrl` and `bmask`: 8.2 to 11.1.3 and master, since `9e20ca9409`
  ("Move ADDRALIGN* to decodetree") and `39ca3490f8` ("Move BMASK to decodetree"). System emulation
  only, sun4u and sun4v.
- **Who to tell:** the SPARC TCG maintainers in `MAINTAINERS`, on qemu-devel@nongnu.org.

## What the architecture says

UltraSPARC Architecture 2005:

- MOVcc: "If cc2 = 0 (that is, a floating-point condition code is being referenced in the MOVcc
  instructions) and either the FPU is not enabled (FPRS.fef = 0 or PSTATE.pef = 0) or if no FPU is
  present, an attempt to execute a MOVcc instruction causes an fp_disabled exception."
- ALIGNADDRESS, ALIGNADDRESS_LITTLE and BMASK: the same, whatever their operands (they write `%gsr`).
- EDGE and ARRAY use no FPU state and don't trap. The UltraSPARC-I/II User's Manual says the same
  ("Traps: None", 13.5.8 and 13.5.10).

## What QEMU does

`trans_MOVfcc()` in `target/sparc/translate.c` goes straight to `gen_fcompare()`; `do_fbpfcc()` and
`do_fmovfcc()` call `gen_trap_ifnofpu()` first. `ALIGNADDR`, `ALIGNADDRL` and `BMASK` use the
integer `do_rrr()`, which has no check either; before the decodetree conversion one check at the top
of the VIS decoder covered them (and trapped for EDGE and ARRAY, which it shouldn't have).

## What goes wrong in a guest

Linux saves the FPU state when it switches away from a program that used it, clears `%fprs`, and
returns to the program later with `PSTATE.PEF` clear (`rtrap_64.S`, `__handle_userfpu`). The first
instruction that needs the FPU traps, and `do_fpdis` (`fpu_traps.S`) loads the registers, `%fsr` and
`%gsr`. That is right for the architecture. In QEMU, a program switched out between `fcmp` and
`movcc %fcc` reads the condition code of whoever used the FPU last. Debian's mawk compares like this:

```
fcmped  %fcc2, %f10, %f8
fbl     %fcc2, 1f
 mov    1, %i1
clr     %i1
movg    %fcc2, 1, %i1
```

and `alignaddr` with the FPU off sets an alignment that `do_fpdis` replaces at the next
`faligndata`.

Seen in guests (QEMU 11.1.3, one CPU): in Debian 13, 21 of 40 awk sums came out too small during a
`ping -f` on plain QEMU, none with the change. Two programs that only compare doubles, one less and one
greater, get wrong `movg %fcc0` results from each other with no other load: on Debian 13 about 2000 in
15 s, on NetBSD 11.1 68 and on OpenBSD 8.0 151 (measured on a patched QEMU with the same translator
code). `fbg` in the same loop is never wrong. FreeBSD 12.4 and Solaris 9 and 10 didn't show it.

## The change

Call `gen_trap_ifnofpu()` in `trans_MOVfcc()` after the operand check (`illegal_instruction` comes
first), and before `do_rrr()` for the three VIS instructions.

Seen on the way and not changed: `do_cmask()` (VIS 3 `cmask8/16/32`) returns without `advance_pc()`,
and has no FPU check. No CPU of the lab's guests has VIS 3.

## Test

`tests/qtest/sun4u-fp-disabled-test.c` runs each instruction with `FPRS.FEF` clear and with
`PSTATE.PEF` clear, stale values in `%fsr` and `%gsr`, and a handler for trap 0x20 that loads the
right ones, turns the FPU on and retries. It checks the traps, the result and `%gsr`, and that
`mova %icc`, `edge8` and `array8` don't trap. On plain 11.1.3 none of the seven instructions traps
and both cases fail; with the change both pass.
