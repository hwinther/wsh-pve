# wasm-tcg: a TCG backend that emits WebAssembly

Kohei Tokunaga's WebAssembly TCG backend (`tcg/wasm64`) for QEMU's wasm64 Emscripten build,
forward-ported to the page's tree (QEMU 11.1.3 with pve-qemu's `wsh/` series and the patches in
`web/patches/`). It is applied only by `build-qemu.sh` with `TCG=wasm` (`docker build
--build-arg TCG=wasm`), in the order of `series`, never to pve-qemu.

What it does: a translation block is compiled to TCI bytecode and to a WebAssembly module at once.
A block runs in a copy of the interpreter (`tcg/wasm64.c`) until it has run often enough (1500 times
in the author's series, 50 with our patch below); then its module is instantiated (`new
WebAssembly.Module` on the vCPU's worker) and runs from then on. At most 12000 modules exist at a
time; when that is reached the older half is dropped. Memory accesses take the softmmu TLB fast path inside the module. Helpers are called through the module's import
table, and a helper that unwinds the stack for Asyncify (a coroutine switch) makes the module
return and re-enter at the same block.

## Provenance

| | |
| --- | --- |
| Series | "[PATCH v4 00/33] wasm: Add Wasm TCG backend based on wasm64", Kohei Tokunaga, 2026-01-26 |
| Message-ID | `cover.1769407033.git.ktokunaga.mail@gmail.com` (https://patchew.org/QEMU/cover.1769407033.git.ktokunaga.mail@gmail.com) |
| Git | https://github.com/ktock/qemu-wasm branch `wasm64-tcg-b`, commits `1061c734ff63` to `f14e57f2c7fc` (patches 1-30), on upstream `38879a667fbb` |
| Status | the newest version as of 2026-12-24 (no v5 on qemu-devel or in the author's repository); not merged upstream, not in QEMU 11.2 |

The commit hashes of the branch are the hashes in the series' Message-IDs, so the branch is v4 as
posted. Patches 31-33 are left out: 31 adds the backend to QEMU's GitLab CI, 32 a Node.js runner
script, 33 bumps the emsdk of QEMU's CI container.

## Changes for this tree

The patches are the author's, with his authorship and Signed-off-by, exported with
`git format-patch` after `git am -3` onto the page's tree. Where they had to change, a
`[wsh-pve: ...]` note after the Signed-off-by says how:

| Patch | Change |
| --- | --- |
| `0016` | the `tcg/mips64` hunk (two empty hooks every backend gets) dropped: QEMU removed that backend after the series' base |

Everything else applied with `git am -3` (three-way, by blob) and applies to the tree with
`patch --fuzz=0`; `build-qemu.sh` stops at the first patch that does not.

Patch `0030` (`-O<level>` at link time on Emscripten) is a build change, not part of the backend:
it lets Binaryen optimise the module after Asyncify, which makes the module much smaller and the
interpreter faster too. The guide's numbers ("How fast") separate the two.

## Our own patches

`wsh-*.patch`, after the author's in `series`, are this project's. They have no Signed-off-by of his
and have not been sent to him.

| Patch | Change |
| --- | --- |
| `wsh-0001` | a block becomes a module after 50 runs instead of 1500; the threshold rises back to 1500 as the second half of the 12000 modules fills up |

The threshold was chosen with wshdemo on the PC (2026-12-26, the page's scripts in Node 24's V8
instead of a browser, Core i5-6600, three runs each, interleaved; frames a second, median) and one
cold boot each of the PC, the SS-5 and sun4u, with the modules that exist at the prompt:

| Runs before a module | Cube / tunnel / plasma | Peak memory | Modules after a cold boot (PC / SS-5 / sun4u) |
| --- | --- | --- | --- |
| 1500 | 3.19 / 1.83 / 2.45 | 800 MB | 1765 / 1189 / 954 |
| 300 | 3.48 / 1.89 / 2.43 | 853 MB | |
| 100 | 4.16 / 1.99 / 2.89 | 917 MB | |
| 50 | 4.48 / 2.17 / 3.25 | 906 MB | 8221 / 5086 / 4953 |
| 20 | 4.53 / 2.24 / 3.50 | 934 MB | 11194 / 6601 / 7841 |

20 gains little more and leaves the PC close to the limit after nothing but a boot.

## Refreshing

Apply the `wsh/` series and `web/patches/*.patch` to QEMU's tree and commit, `git am -3` these
(or a newer version of the series from the author's branch; not `wsh-*`, which are plain diffs), resolve, and export again with
`git format-patch --zero-commit --no-signature -N`; keep the notes above in step.
