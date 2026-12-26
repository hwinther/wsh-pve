# wisp, the tiny test system

A minimal, distroless Linux for every architecture the lab emulates: a kernel and a built-in
initramfs that holds one file, `/init`, a static program built with the kernel's own nolibc
(`tools/include/nolibc`, no C library). It boots with `-kernel` on a serial console in a few seconds
under TCG, prints a banner, a few checks and one result line, and powers the machine off. It checks
that a QEMU binary can boot Linux on a machine at all, and measures TCG against TCI (the TCG
interpreter) without a disk, a firmware install or a guest OS in the way. Tier 2 (a second kernel,
`kernel-t2`, and `run.py --tier2`) adds the devices the QEMU patches touch: a raw disk on each disk
controller, a NIC on QEMU's user-mode network and more than one CPU (see "Tier 2").

| Architecture | QEMU | Machine | Kernel console |
| --- | --- | --- | --- |
| `x86_64` | `qemu-system-x86_64` | `pc` | 8250, `ttyS0` |
| `aarch64` | `qemu-system-aarch64` | `virt`, Cortex-A57, 256 MiB | PL011, `ttyAMA0` |
| `i386` | `qemu-system-i386` | `pc` | 8250, `ttyS0` |
| `sparc32` | `qemu-system-sparc` | `SS-5` (also `SS-20`, `SS-10`, `SS-4`, `SPARCClassic`, `SPARCbook`, `LX` and `Voyager` with `--machine`; `LX` and `Voyager` need OpenBIOS patch 0027, in the published package since 11.1.3-3+wsh9) | ESCC (zs), `ttyS0` |
| `sparc64` | `qemu-system-sparc64` | `sun4u` | 16550 "su" on the EBus, `ttyS0` |

## What PID 1 prints

```
WISP-BANNER wsh-pve wisp v1
WISP-INFO uname: Linux 7.3.4 sparc
WISP-INFO cpus: 1 memory: 109024 kB pid: 1
WISP-RESULT v=1 arch=sparc32 machine=sparc release=7.3.4 cpus=1 mem_kb=109024 uptime_ms=332 loops=4096 crc=0x35a46014 loop_ms=368 status=ok
reboot: Power down
```

- `uptime_ms`: `CLOCK_BOOTTIME` when PID 1 starts (the guest's view of its boot time).
- The compute loop: `loops` rounds of filling a 16 KiB buffer from a xorshift32 stream and running
  CRC-32 over it byte by byte in little-endian order. `crc` is the same on every architecture for
  the same loop count (`run.py` checks it, so a miscomputing CPU model fails the run); `loop_ms` is
  its `CLOCK_MONOTONIC` time. `loops=N` on the kernel command line changes the count (it reaches
  PID 1 as an environment variable); the default is 4096.
- CPU count from `sched_getaffinity`, memory from `sysinfo`: no `/proc` in the image.
- Power-off with `reboot(LINUX_REBOOT_CMD_POWER_OFF)`: ACPI on the PC, the sun4m power register on
  the sun4m machines and the firmware's power-off on sun4u. QEMU runs with `-no-reboot` and the kernel
  with `panic=-1`, so a panic ends QEMU as well; if power-off returns, PID 1 prints
  `WISP-POWEROFF-FAILED`.
- On sparc, `init.c` brings its own `_start`. nolibc's is a C function around the asm that hands
  `argc`'s address to `_start_c`, and gcc (no `naked` functions on sparc) puts a `save %sp, -96, %sp`
  in front of it, so `_start_c` read `argc`, `argv` and the environment 96 bytes too low: `argc` 0
  and no `loops=` (or `wisp=`) from the kernel command line. Before this, `loops=` was silently
  ignored on sparc32 and sparc64.

## Interactive mode

`wisp=shell` on the kernel command line (it reaches PID 1 as an environment variable, like
`loops=`) starts a small shell on the serial console instead of the batch run. The banner line
comes first as in batch mode; the shell then lowers the kernel's console log level to emergencies
only, so kernel messages don't land in the middle of its output. PID 1 lowers it to errors in
every mode before its banner: a message between two of printf's writes once split the result line
on 4 CPUs (`tsc: Marking TSC unstable ...`), and run.py puts a result line split by a whole
kernel message back together. The default (no `wisp=`) is the
batch run above, unchanged.

```sh
qemu-system-sparc -M SS-5 -m 128 -display none -nodefaults -serial stdio -monitor none \
  -kernel out/sparc32/kernel -append "console=ttyS0 wisp=shell"
```

| Command | What it does |
| --- | --- |
| `help` | the list of commands |
| `info`, `uname` | architecture, kernel (`uname`), CPUs, memory total and free, uptime, PID |
| `bench` | the compute loop of the batch run (`loops=`, default 4096 rounds) with its CRC, time and KiB/s |
| `crc <n>` | the loop's CRC after `n` rounds (1 to 1,000,000), with its time |
| `fbtest` | draw eight colour bars and a white border on `/dev/fb0` and print the mode on serial (framebuffer tier) |
| `soundtest [hz] [ms]` | play a square wave through `/dev/dsp` (framebuffer tier, default 440 Hz for 1000 ms) |
| `soundtest sig [rate..]` | play the audio signature (`audiosig.h`) at each rate, 500 ms of silence after each (default 8000, 22050 and 44100 Hz) |
| `mandel` | the Mandelbrot set, 78 x 20 characters, in 4.12 fixed-point 32-bit integer math (sparc32 has no libgcc for 64-bit division, and no floating point is needed) |
| `mandel fb` | draw the set at the native framebuffer resolution and print its iteration checksum on serial |
| `keytest` | print Linux input codes for keyboard presses until Esc or a ten-second timeout (framebuffer tier) |
| `mousetest` | print evdev mouse motion and button events until a right-button press or a ten-second timeout (framebuffer tier) |
| `endian` | a small guessing game about the thing this lab tests for: a round's four bytes as they sit in memory, low address first; the right answer is the 32-bit word *this machine's* CPU reads from them, so it depends on the architecture under test (unchanged on sparc, byte-swapped on x86). `endian <hex>` guesses it, `endian` alone shows the round again. Three wrong guesses end the game; a right one scores a point and deals another round |
| `disk [dev ...]` | the tier-2 disk check (see "Tier 2") on each device, by default the ones in `wisp_disk=` (else `sda`); prints its `WISP-DISK` line |
| `net [if]` | the tier-2 network check on the interface (default `wisp_net=`, else `eth0`); prints its `WISP-NET` line |
| `smp` | the compute loop on every CPU at once; prints its `WISP-SMP` line |
| `games` | the games on the data disk (`wisp_data=`, mounted read-only on `/data` on first use): the entries of its `games.txt` that have a program for this architecture (see "Games from the shell") |
| `play <name>` | start a game from `games`; when it ends, the console, the keyboard and the screen are given back and the prompt returns with a `WISP-RUN` line |
| `run <program> [args]` | run any program and wait for it, as `play` does (a name without `/` is on `/data`) |
| `banner` | the logo with the architecture and kernel release |
| `clear` | clears the screen (`ESC [H ESC [2J`) |
| `poweroff` | powers the machine off, as the batch run does |
| `reboot` | restarts the machine: QEMU exits with `-no-reboot`, or boots wisp again without it. On sun4u Linux restarts through the firmware's `boot` service, which needs openbios-sparc64 with patch 0030 (`openbios/patches/`, in the published pve-qemu-kvm since 11.1.3-4+wsh3); with older firmware the kernel panics with "Reboot failed!" and, with `panic=-1`, tries again for ever |

```
wisp:sparc32> crc 64
  crc32 0x36c8a4f9 after 64 rounds (1024 KiB) in 6 ms
wisp:sparc32> mandel
                                                  ..........
                                           ............+:..+......
                                       ...............:-==-:.........
                                   ................::=@@@@@#:...........
                                ...........:==-::-*-==*@@@*=-=-+:...:+...
                           ...............::-#@@@@@@@@@@@@@@@@@@@*@@*:.....
                    ......-:............::=@@@@@@@@@@@@@@@@@@@@@@@@@@::.....
             .............::-+---@=*-:::-*@@@@@@@@@@@@@@@@@@@@@@@@@@@*=:.....
         ...............::-++@@@@@@@@@@=@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@:......
        .............::-*@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@%:.......
        .............::-*@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@#:.......
         ...............::-=+@@@@@@@@@@=@@@@@@@@@@@@@@@@@@@@@@@@@@@@@@:......
             .............::-+---@++-:::-*@@@@@@@@@@@@@@@@@@@@@@@@@@@*=:.....
                    ......-:............::=@@@@@@@@@@@@@@@@@@@@@@@@@@::.....
                           ...............::-#@@@@@@@@@@@@@@@@@@@*@@*:.....
                                ...........:==-::-*-==*@@@*=-+-+:...:=...
                                   ................::=@@@@@#:...........
                                       ...............:-==-:.........
                                           ............+:..+......
                                                  ..........
  78 x 20 points, 32 iterations, 90 ms
wisp:sparc32> poweroff
  powering off
reboot: Power down
```

- The layout fits an 80 x 24 terminal: `mandel` is 20 rows plus its footer, so the command, the
  picture and the next prompt fit on one screen. The prompt, the logo and `help` use a few ANSI
  colours (bold, green, blue, cyan) for a terminal such as xterm.js; everything else is plain.
- Line editing: the console stays in the kernel's canonical mode, so the TTY line discipline
  echoes and edits the line: Backspace (DEL, what xterm.js and most terminals send), Ctrl-U (the
  line), Ctrl-W (a word), Ctrl-C (drops the line). The shell itself also applies `^H` (which the
  line discipline echoes as `^H` but leaves in the line), turns a tab into a space and drops other
  control characters and `ESC [ ...` sequences such as the arrow keys. There is no history.
- Size: the shell adds about 3.5 KB to PID 1 on sparc (5,236 to 8,716 bytes on sparc32, 5,440 to
  8,904 on sparc64) and 4 KB to the x86 binaries, which are padded to 4 KiB pages (12,976 to 17,072
  on x86_64, 8,908 to 14,160 on i386). Tier 2 adds 6.5 to 8.3 KB of code (see "Tier 2"). The commands are a string table and a `switch`, not a table of
  function pointers: that would need a `.data` section, and the linker pads the writable segment
  to the target's page size (64 KiB on sparc32, 1 MiB on sparc64).
- `run.py --shell` boots with `wisp=shell`, answers each prompt with the next line of a fixed script
  (`help` typed as `hepl`, two Backspaces and `lp`, then `info`, `bench`, `crc 64`, `mandel`,
  `endian`, `endian 0`, `poweroff`) and checks the answers: the command list (so the line
  discipline applied the Backspaces), the info lines, both CRCs against the model, every character
  of the 20 Mandelbrot rows against `shell.py`'s integer model (and `tests/mandel.txt`), the
  `endian` game's byte-order line and first round against the model (for the architecture under
  test) and that the deliberately wrong `endian 0` guess gets exactly the model's right answer,
  and the power-off. With
  `--tier2` as well, it boots `kernel-t2` with the machine's first tier-2 profile (two CPUs on the
  PC, the SS-10 and the SS-20) and adds `disk`, `net` and `smp` before `poweroff`. With `--reboot`
  the script ends with `reboot` instead of `poweroff`: the answer `restarting`, no kernel panic
  (`Reboot failed!`), and QEMU's exit code 0 (`-no-reboot` turns the reset into an exit).
- `record.py --arch A --out F.cast [command ...]` records the shell as an asciinema v2 cast in real
  time: the same QEMU command line, each command (default `mandel`) typed at the prompt a
  character at a time, then `poweroff`, with a marker per step (the sparc lab's `CastWriter`).
  The guide's "Mandelbrot on three architectures" embeds `wisp-mandel-ss5.cast`,
  `wisp-mandel-sun4u.cast` and `wisp-mandel-pc.cast`, made with it from the `wisp-test-kit`
  kernels (`--kernel <kit>/<arch>/kernel`) in `ubuntu:24.04` and uploaded to the `media` release by
  hand (not in git): 4.7, 4.6 and 3.7 s from starting QEMU to its exit, the prompt after 2.2, 2.2
  and 1.3 s; `mandel` itself 97, 13 and 6 ms.

## Tier 2: disk, network, SMP

`kernel-t2` is the tier-1 kernel plus `config/tier2/common.config` and
`config/tier2/<arch>.config`: the block layer, SCSI disks, devtmpfs, the disk and network drivers of
each machine, packet sockets (no IP stack) and, where QEMU's machine has more than one CPU, SMP.
PID 1 is the same file in both kernels. Each check is switched on by a kernel command-line
parameter, which reaches PID 1 as an environment variable like `loops=`, and prints one more line
after the result line; without them the output is what it was. `run.py --tier2` boots each machine
once per profile below, adds the devices and the parameters, and checks the lines (and the disk
images afterwards):

| Machine | Disks (driver, guest device) | NIC (driver) | CPUs |
| --- | --- | --- | --- |
| `pc` (x86_64, i386) | PIIX3 IDE, `-drive if=ide` (`ata_piix`, `sda`); virtio-blk, `-device virtio-blk-pci` (`virtio_blk`, `vda`) | `e1000` (`e1000`); `virtio-net-pci` (`virtio_net`), in a second boot | 1, 2, 4 |
| `virt` | virtio-scsi PCI (`sda`), virtio-blk PCI (`vda`) | virtio-net PCI | 1, 2, 4 |
| `SS-10`, `SS-20` | ESP, `-drive if=scsi` (`sun_esp`, `sda`) | `lance` (`sunlance`) | 1, 2, 4 |
| `SS-5`, `SS-4`, `SPARCClassic`, `SPARCbook`, `LX`, `Voyager` | ESP, `-drive if=scsi` (`sun_esp`, `sda`) | `lance` (`sunlance`) | 1 |
| `sun4u` | cmd646 IDE, `-drive if=ide` (`pata_cmd64x`, `sda`); virtio-blk on the PCI bus (`vda`) | `sunhme` (`sunhme`) | 1 |

```
WISP-DISK v=1 dev=sda index=0 size_kb=4096 read_kb=4096 read_crc=0x1460012b read_bad=0 read_ms=122 write_kb=1024 write_crc=0x30181bb3 write_ms=68 verify_crc=0x30181bb3 verify_bad=0 verify_ms=119 status=ok
WISP-NET v=1 if=eth0 mac=52:54:00:12:34:56 addr=10.0.2.15 peer=10.0.2.2 peer_mac=52:55:0a:00:02:02 arp_tries=1 arp_ms=23 payload=1400 echoes=8 rtt_min_us=144 rtt_avg_us=285 rtt_max_us=986 status=ok
WISP-SMP v=1 cpus=2 loops=4096 crc=0x35a46014 wall_ms=369 pinned=yes percpu=0:0x35a46014:345,1:0x35a46014:345 status=ok
```

- **Disk** (`wisp_disk=sda,vda`): `run.py` creates a 4 MiB raw image per disk for the run and fills
  it with the host pattern, a xorshift32 stream (the compute loop's generator) from a seed plus the
  disk's index, stored little-endian. PID 1 mounts devtmpfs on `/dev`, waits up to 10 s for the
  device node (disks are scanned asynchronously), reads all 4 MiB and compares them word by word
  with the host pattern (the read path, with data the guest didn't write), writes 1 MiB of its own
  pattern at offset 1 MiB, `fsync`s, drops the device's page cache (`BLKFLSBUF`, then close and open
  again) and reads the 1 MiB back from the device. The line has both CRC-32s, the words that
  differed and the times; `run.py` checks the CRCs against its model and, after QEMU has exited,
  the image: the guest's pattern at 1 MiB and the host's everywhere else, so the writes reached the
  image at the right offset and nothing else changed. No file system, no partition table.
- **Network** (`wisp_net=eth0`): one round trip and more over QEMU's user-mode network
  (`-nic user,model=...`). Of the candidates (a DNS query to slirp's 10.0.2.3, or ARP and ICMP echo
  to its gateway 10.0.2.2), ARP plus ICMP echo needs nothing outside QEMU: slirp answers both for
  10.0.2.2 itself, while its DNS forwards to the host's resolver, which a CI runner or an isolated
  lab host may not reach. No DHCP: PID 1 is 10.0.2.15. The kernel has no IP stack: PID 1 brings the
  interface up and sends and receives whole Ethernet frames on a packet socket, which saves 385 KB
  of sparc32 kernel against `CONFIG_INET` (3.70 against 3.31 MB) and drives the NIC model the same
  way. An ARP request for 10.0.2.2 goes out every 200 ms until slirp answers (`arp_tries`,
  `arp_ms`: the e1000 reports its link about 1 s after it comes up, the other NICs at once), then
  8 ICMP echo requests with 1,400 bytes of pattern (1,442-byte frames) each wait for their reply,
  whose IP and ICMP checksums and payload must be right. PID 1 also answers slirp's ARP requests
  for 10.0.2.15. The round-trip times are in microseconds from sending to the reply.
- **SMP** (`wisp_smp=1`, with `-smp N`): one child per CPU (`fork`, which is `clone` without
  `CLONE_VM`), each pinned to its CPU with `sched_setaffinity` and checked with `getcpu`, runs the
  compute loop; the CRCs come back through pipes. Every CPU must return the model's CRC, and
  `wall_ms` against the per-CPU times shows whether the vCPUs ran in parallel (MTTCG).
- On sparc32, `run.py --tier2` (or `--shell --tier2`) adds two kernel parameters.
  `esp_scsi.esp_bus_reset_settle=0`: the ESP driver otherwise waits 3 s after its bus reset for
  real disks to settle, on every boot (the ESP is on the board), which QEMU's don't need.
  `lpj=2000000`, a fixed delay-loop calibration (the lab host measures 1.7 to 2.4 million under
  TCG): in one of about 60 sparc32 boots on a loaded host, QEMU was descheduled during the kernel's
  calibration, which then settled on `lpj=8191`; with that, the boot CPU gave the second CPU a few
  milliseconds instead of 2 s to start (`Processor 1 is stuck`), and the boot hung in RCU stalls.
  With the fixed value, 30 of 30 more boots of the SS-10 and the SS-20 (devices, 2 and 4 CPUs)
  passed.

The SMP decision per architecture:

- **aarch64**: Linux arm64 requires SMP even in tier 1. QEMU starts one CPU by default.
  Tier 2 starts two and four through PSCI.
- **x86_64 and i386**: SMP in `kernel-t2` (`CONFIG_SMP`, up to 8 CPUs, found through ACPI), tested
  with `-smp 2` and `-smp 4`. QEMU runs x86 vCPUs in parallel threads (MTTCG): the wall time of 2
  or 4 loops is about one loop.
- **sparc32**: SMP in `kernel-t2` (up to 4 CPUs), tested on the `SS-10` and the `SS-20` with
  OpenBIOS and `-smp 2` and `-smp 4`. The kernel drops futex by itself (`FUTEX` depends on
  `!(SPARC32 && SMP)`: there is no compare-and-swap on V8); PID 1 uses none, nor does nolibc. The same
  SMP kernel boots the six uniprocessor sun4m machines, so there is one sparc32 `kernel-t2`. The
  tier-1 kernel stays uniprocessor.
- **sparc64**: uniprocessor. QEMU's `sun4u` takes one CPU (`Invalid SMP CPUs 2. The max CPUs
  supported by machine 'sun4u' is 1`), so an SMP kernel would have nothing to run on.

Sizes (bytes; the x86 kernels are compressed `bzImage`s, the sparc ones uncompressed ELF):

| Architecture | kernel before | kernel now | `kernel-t2` | PID 1 before | PID 1 now (code) |
| --- | --- | --- | --- | --- | --- |
| x86_64 | 1,287,168 | 1,291,264 | 1,836,032 (+545 KB) | 17,072 | 21,168 (5,784 to 12,365) |
| i386 | 1,126,912 | 1,131,008 | 1,675,776 (+545 KB) | 14,160 | 19,236 (6,265 to 13,676) |
| sparc32 | 2,441,336 | 2,449,528 | 3,311,560 (+862 KB) | 8,716 | 16,908 (7,915 to 16,168) |
| sparc64 | 3,092,744 | 3,100,936 | 4,117,384 (+1,016 KB) | 8,904 | 17,096 (7,867 to 15,988) |

The tier-1 kernel only grows by PID 1 (the tier-2 code is 6.6 to 8.3 KB; the file sizes jump more
because the writable segment starts on the next page). `kernel-t2` is separate so tier 1 keeps its
size and boot time. Of the tier-2 growth on sparc32, the IP stack would have been another 385 KB
(see "Network"); `config/tier2/common.config` also turns off what `CONFIG_NET` and `CONFIG_BLOCK`
switch on by default and nothing uses (wireless, PTP, partition tables, extra I/O schedulers, swap).

## Network tier and run mode

`TIER_NET=1` builds `out/<arch>/kernel-net` and saves its resolved `config-net`. It layers
`config/tier-net/common.config` on the tier-2 fragments, reusing their packet sockets and NIC
drivers (LANCE on SS-5, e1000 on pc, HME on sun4u, virtio-net on virt). The fragment adds IPv4, kernel DHCP and Unix
sockets. IPv6, netfilter and wireless are disabled. With `ip=dhcp` the kernel configures the NIC
from QEMU user networking before starting PID 1.

`wisp=run` starts a service supplied as `/test` in an external initramfs. As in `wisp=test`,
arguments after `--` and the environment reach the child. PID 1 prints `WISP-RUN v=1 start`,
reaps children while the service is running, reports its exit code, signal and elapsed
milliseconds, then powers off. With `wisp_after=shell` it starts the interactive shell instead of
powering off (see "Games from the shell").

To build and run from the repository root with a local or remote Docker daemon, use one container
for the kernels, QEMU and the Python HTTP client. The SDK containers stream the static executables
into it. Choose an unused container name.

```sh
docker build -f e2e/wisp/Dockerfile -t wispnet-demo:local .
vm=wispnet-http-demo
docker run -d --name "$vm" -e TIER_NET=1 wispnet-demo:local sleep infinity
docker exec "$vm" ./build.sh sparc32 x86_64
for arch in sparc32 x86_64; do
    case "$arch" in
        sparc32) cc=sparc-buildroot-linux-uclibc-gcc ;;
        x86_64)  cc=x86_64-buildroot-linux-uclibc-gcc ;;
    esac
    sdk=ghcr.io/hwinther/wsh-pve/wisp-toolchain-$arch:2025.02.20
    docker run --rm -i "$sdk" sh -ec '"$1" -static -Os -s -x c - -o /tmp/test && cat /tmp/test' sh "$cc" \
        < e2e/wisp/services/httpd/httpd.c | docker exec -i "$vm" sh -c "cat >/tmp/httpd-$arch"
    docker exec "$vm" python3 service.py --arch "$arch" --binary "/tmp/httpd-$arch"
done
```

`service.py` packs the binary as executable `/test` and forwards a free loopback TCP port to guest
port 8080. After the listening marker, it checks two HTTP 200 replies containing the guest's Linux
release, machine and request counters 1 and 2. It then checks the reply to `GET /quit`, PID 1's
successful exit marker and QEMU's exit status.

For sun4u, build the same service with the Debian cross compiler and static glibc. Run these
commands in the same shell:

```sh
docker exec "$vm" ./build.sh sparc64
docker exec "$vm" sh -ec 'apt-get update -qq && apt-get install -y --no-install-recommends libc6-dev-sparc64-cross'
docker exec "$vm" sparc64-linux-gnu-gcc -static -Os -s services/httpd/httpd.c -o /tmp/httpd-sparc64
docker exec "$vm" python3 service.py --arch sparc64 --binary /tmp/httpd-sparc64
```

After the runs, `docker rm -f "$vm"` removes the builder and its temporary build trees.

Measured with Linux 7.3.4 and QEMU 11.1.3 (TCG, `pve-qemu-kvm_11.1.3-3+wsh11`). Sizes are
bytes for kernels built with the same PID 1. Listening time is one wall-clock measurement per
machine, from starting QEMU through DHCP and service startup to the serial readiness marker.

| Target and machine | Service libc | `kernel-t2` | `kernel-net` | Increase | To listening | `uname` machine in both HTTP replies |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| sparc32, SS-5 | uClibc-ng | 3,311,560 | 3,766,312 | 454,752 | 2.730 s | `sparc` |
| x86_64, pc | uClibc-ng | 1,836,032 | 2,024,448 | 188,416 | 4.217 s | `x86_64` |
| sparc64, sun4u | glibc | 4,117,384 | 4,583,432 | 466,048 | 2.694 s | `sparc64` |

All three returned HTTP 200 for both root requests (`request=1`, then `request=2`) and
`bye` for `/quit`. Each printed `WISP-RUN v=1 exit=0 signal=0` and powered off.

## Framebuffer tier

`TIER_FB=1` builds `out/<arch>/kernel-fb` and saves its resolved `config-fb` for sparc32,
sparc64, x86_64 and aarch64. The build applies the framebuffer fragments directly to tier 2. They enable
fbdev, the framebuffer console and a single 8x8 font. Linux 7.3.4 also needs `CONFIG_PROC_FS`
to register the framebuffer character device. Without it, the driver binds and fbcon displays
text, but fbdev fails to create device 0 with error -19. `TIER_FB_UP=1` as well makes sparc32's
`kernel-fb` uniprocessor (`config/tier-fb/sparc32-up.config`), for the SS-5 in the browser (`web/`), and
`TIER_FB_HZ100=1` gives aarch64's a 100 Hz tick instead of 250 (`config/tier-fb/hz100.config`), for Arm
virt there.

At the serial shell, `fbtest` reads the visible mode and stride from `/dev/fb0`, hides the
framebuffer console cursor, then writes a white border around eight vertical RGB bars. On an
8-bit pseudocolour display it installs an eight-entry palette. For 16- and 32-bit truecolour it
uses the driver's channel offsets and lengths. Row writes support SBus framebuffers with
device-specific mmap offsets. The `WISP-FB` line reports the mode and whether the writes succeeded.

At the same prompt, `mandel fb` computes one point per visible pixel using the text command's
4.12 fixed-point recurrence and 32-iteration limit. Points that reach the limit are black.
Escaped points cycle through the seven non-black bar colours. The `sum` in `WISP-FBMANDEL`
is the unsigned 32-bit sum of all per-pixel iteration counts.

`keytest` scans evdev nodes for a keyboard that supports the A key, prints its device name,
then reports each press (including Esc) on serial. SS-5 uses the existing Sun Zilog serial
driver's serio port and `sunkbd`. The pc and sun4u use `atkbd` on i8042, virt a virtio keyboard.
In separate boots with `console=tty0`, typing `poweroff` on the framebuffer VT shut down the pc and
SS-5.

sun4u's PS/2 keyboard and mouse sit on the EBus 8042. Without help, OpenBIOS exposes the
controller and its `kb_ps2` child, but no `kdmouse` or `mouse` child. Linux 7.3.4's
`i8042-sparcio.h` requires both IRQs and returns `-ENODEV`, so neither PS/2 device is usable.
Two fixes make them work:

- OpenBIOS patch 0035 (`openbios/patches/`) and `-prom-env ps2-mouse?=true`: with the option, 0035
  adds the `kdmouse` child and gives the node the layout Linux reads (the keyboard child's
  translated address as the port base, and each child's interrupt). The option is off by default:
  Debian 7's Linux 3.2 panics in `sparc_i8042_probe()` once that probe succeeds.
  `framebuffer.display_args()` sets it on sun4u for `framebuffer.py` and `doom.py` (the timedemo and
  `--play`); older firmware ignores it. 0035 is in pve-qemu-kvm 11.1.3-4+wsh15 and later.
- `linux-patches/0001`, which `build.sh` applies to the unpacked kernel tree: with both children
  found, Linux's sparc OF driver, also named `i8042`, stays registered, and the core driver then
  fails with `Driver 'i8042' is already registered, aborting...`. The patch renames the OF
  driver `i8042-sparc`. It changes no kernel size in the tables here.

With both, a sun4u boot with pve-qemu-kvm 11.1.3-4+wsh17 logs
`serio: i8042 KBD port at 0x1fe02000060,0x1fe02000064 irq 6` and the AUX port at IRQ 7, then
`AT Translated Set 2 keyboard` and `ImExPS/2 Generic Explorer Mouse`. The sun4u framebuffer runs
use these PS/2 devices since that package (see "The sun4u keyboard").

`keytest` takes the first keyboard it finds, so `framebuffer.py` also checks the device name in the
`WISP-KEYBOARD` line against the machine's own keyboard (`INPUT_DEVICES`): `AT Translated Set 2
keyboard` on the pc and sun4u, `Sun Type 5 keyboard` on the SS-5 and `QEMU Virtio Keyboard` on virt.
Before this check, a sun4u run with both a virtio and the PS/2 keyboard passed on the virtio one
(`event0`), which hid whether the PS/2 keyboard worked.

**Mouse.** The pc and sun4u use `psmouse` on i8042 (`config/tier-fb/bochs.config`, no laptop
protocol extensions). On the SS-5, `sunzilog` registers the ESCC mouse
port (`zs/serio1`) as `SERIO_RS232` with protocol `SERIO_SUN`, so `sermouse` binds at boot.
virt uses `virtio-mouse-pci` alongside the virtio keyboard.
`framebuffer.py` waits for `mousetest` to open evdev, checks the device name as for the keyboard
(`ImExPS/2 Generic Explorer Mouse`, `Sun Mouse`, `QEMU Virtio Mouse`), moves right and down with
QMP, then clicks left and right. It checks the button transitions and the net motion: exactly
(+10, +5) on the pc, sun4u and virt, and only the direction on the SS-5.
For a move of (+10, +5), pc, sun4u and virt each reported X +10 and Y +5. On both cg3
and tcx the SS-5 reported X +5, +5 and Y +5, +2, −2. All four reported `BTN_LEFT`
(272) press and release, then `BTN_RIGHT` (273) press, which ends `mousetest`.

From `e2e/wisp` inside the build image:

```sh
TIER_FB=1 ./build.sh sparc32 sparc64 x86_64
python3 framebuffer.py
```

`framebuffer.py` checks the colour bars and Mandelbrot image pixel by pixel using QMP
screendumps. It checks the iteration sum independently, then sends A, B, Enter and Esc
through QMP and checks for Linux key codes 30, 48, 28 and 1 in order. Both PPMs and the
serial log for each machine/display go in `out/framebuffer/`. Use `--arch sparc32` to run
both SS-5 displays. CI includes the images and logs in the boot artifact's `framebuffer.tar.gz`.

SS-5 uses `FB_SBUS`, `FB_CG3` and `FB_TCX`. The pc and sun4u use `DRM_BOCHS` with
`DRM_FBDEV_EMULATION` and QEMU's standard VGA. On pc, a comparison build with
`SYSFB_SIMPLEFB` and `DRM_SIMPLEDRM` also passed the pixel check in the 1024x768 16-bit VESA
mode (`vga=0x317`). With identical base options and PID 1, the compressed Bochs image was
4,096 bytes smaller.

**The Creator3D (`-vga ffb`).** sun4u's `kernel-fb` also has Linux's fbdev `ffb` driver
(`FB_SBUS`, `FB_FFB`; `config/tier-fb/sparc64.config`), so `framebuffer.py` runs a second sun4u
display, `ffb`: the card in the UPA slot, whose FCode OpenBIOS runs since its patch 0054, at
1152x900 in 32 bits (`visual=2`, `line=8192`). The console is drawn by the card's FBC (rectangle
fills and the FONT register); `fbtest` and `mandel fb` write rows with `write()` on `/dev/fb0`,
through the card's 24-bit view (dfb24). As an Ultra 10 with the card has, and as qemu-server sets
it, the keyboard and mouse are the Sun ones on two su ports of the EBus
(`-machine sun-keyboard=on`): `sunsu` registers them as serio ports, for `sunkbd` and `sermouse`
(`Sun Type 5 keyboard`, `Sun Mouse`; only the mouse's direction is checked, as on the SS-5). Three
fixes were needed:

- `linux-patches/0002`: Linux's `ffb` sets no `smem_len`, so `write()` on `/dev/fb0` returned
  `-EFBIG` (`fbtest` printed `drawn=0`). The patch gives the size of a screen at the card's line
  length and the 24-bit view's address. The driver's `mmap()` is its own and unchanged, as on a
  real card: offset 0 is its 8-bit view of the red channel, and the 24-bit view is at
  `FFB_DFB24_VOFF` (0x05004000), where X servers map it. fbDOOM, which uses `write()` on other
  framebuffers, maps that view on this card (`doom/patches/08`; "On the Creator3D" under the
  timedemo).
- pve-qemu `wsh/0416`: `fb_io_write()` stores a byte at a time (`sbus_memcpy_toio()`), and the
  model's dfb24 took whole words only: the first `write()` hung on a bus error taken again and
  again. `framebuffer.py` first asks the card through qtest whether a byte written to dfb24
  reaches the pixel (`ffb_takes_bytes()`), and skips the `ffb` case with a line saying so when it
  doesn't: the published package before 0416, which the push runs of `wisp-boot.yml` use.
- the card's FCode (`openbios/ffb/ffb.fth`) left its cursor's invert in the FBC's raster op, and
  Linux's `ffb` writes ROP, FG and BG only when its cached copy changes, so fbcon drew every glyph
  as a white cell. The boots above have the console on serial and draw over the screen, so they
  never saw it: before them `framebuffer.py` boots the card once more with `console=tty0` ahead
  of `console=ttyS0` (PID 1's shell stays on serial, the VT shell's on the screen) and checks the
  VT shell's prompt in fbcon's bold green and blue (`check_fbcon()`, at least 16 pixels of each;
  `sun4u-ffb-fbcon.ppm`). `wisp-boot.yml` tokenizes the FCode from the commit for it
  (`WISP_FIRMWARE`: the image's firmware with that `QEMU,ffb.bin`). With the FCode before the fix
  the check fails: `no shell prompt in fbcon's colours on the console (green 0, blue 0 pixels; 12%
  of the screen white: text drawn as solid cells?)`.

Tested (2026-12-23, pve-qemu with the series to `wsh/0397` and 0416-0417, and again with PR #800's
FFB patches under them; the published openbios-sparc64 and `QEMU,ffb.bin`): every pixel of the
colour bars and of the Mandelbrot set passed (1,036,800 each), `mandel fb` took 1.1 s, keys 30, 48,
28 and 1 from the Sun keyboard, the Sun mouse's buttons and direction; sun4u's `std` display passed
with the same kernel.

Framebuffer and keyboard measurements before the DOOM data disk, with Linux 7.3.4 and
QEMU 11.1.3 under TCG. Kernel sizes are bytes. Disabling
unused mouse drivers in this tier kept all three framebuffer images smaller than the
colour-bar-only builds.

| Architecture and machine | Display | `kernel-t2` | `kernel-fb` | Increase | Verified screendump |
| --- | --- | ---: | ---: | ---: | --- |
| sparc32, SS-5 | cg3 and tcx | 3,315,656 | 3,397,612 | 81,956 | 1024x768, 8 bpp, both passed |
| sparc64, sun4u | std | 4,125,576 | 4,654,240 | 528,664 | 1280x800, 32 bpp, passed |
| x86_64, pc | std | 1,836,032 | 2,016,256 | 180,224 | 1280x800, 32 bpp, passed |

The table compares framebuffer kernel sizes in bytes before and after adding mouse support.
Both builds used Linux 7.3.4. The tests ran with published pve-qemu-kvm 11.1.3-4+wsh14.

| Architecture and machine | Before | With mouse | Growth |
| --- | ---: | ---: | ---: |
| x86_64, pc | 2,098,176 | 2,102,272 | +4,096 |
| sparc32, SS-5 | 3,565,840 | 3,565,860 | +20 |
| sparc64, sun4u | 4,918,504 | 4,918,504 | 0 |
| aarch64, virt | 4,921,352 | 4,921,352 | 0 |

PID 1 (`init`, in every tier's initramfs) grew from 25,264 to 29,360 bytes on x86_64 (one more 4 KiB
page), 23,352 to 25,100 on sparc32 and 23,416 to 25,288 on sparc64; aarch64 stayed at 25,336.
`size-budget.json` has the new sizes.

## Sound on the framebuffer tier

`soundtest [hz] [ms]` accepts 1–22,050 Hz and 1–10,000 ms. It sets the PCM and available
master mixer levels, writes signed 16-bit little-endian stereo at 44,100 frames/s and drains
the device before reporting success. An integer phase accumulator sets the pitch. PID 1 writes
the two sample bytes explicitly on both SPARC and x86.

The sound drivers live in `kernel-fb` with the display hardware used by games. ALSA's OSS
PCM and mixer interfaces keep setup to a few ioctls and allow a game to stream samples with
`write`. Both codecs accept the selected format directly, so the kernel omits the OSS
conversion plugins. AC97 uses a single PCI controller driver on pc, sun4u and virt. Linux 7.3's
ES1370 driver would also pull in raw MIDI.

From this directory, run `python3 sound.py` after a `TIER_FB=1` build. Select one machine
with `--arch x86_64`, `--arch sparc32`, `--arch sparc64` or `--arch aarch64`. The runner attaches
`-audiodev wav,id=snd0,path=<capture.wav>` and the machine options below, waits for the
serial shell, sends `soundtest 440 1000`, then powers off. It checks the serial result and
QEMU exit status. On each WAV channel it measures the first tone (900–1100 ms), ending at a
silence longer than 10 ms. It reports up to 50 ms of trailing samples separately. The tone check
requires at least 90% of that span above the silence threshold, and measures the interval
between rising crossings (440 Hz ±3%). QEMU 11 can leave the RIFF and data lengths zero.
The reader fills them in memory. The original WAVs and serial logs are in `out/sound/`
locally and in the CI artifact's `sound/` directory.

Paired Linux 7.3.4 builds and captures with published pve-qemu-kvm 11.1.3-4+wsh10:

| Machine | Linux driver | QEMU option | `kernel-fb` before → after (bytes) | Growth | Captured tone |
| --- | --- | --- | ---: | ---: | --- |
| pc (x86_64) | `SND_INTEL8X0` | `-device AC97,audiodev=snd0` | 2,028,544 → 2,098,176 | +69,632 | 440.005 Hz, 1000 ms |
| sun4u (sparc64) | `SND_INTEL8X0` | `-device AC97,audiodev=snd0` | 4,687,392 → 4,918,296 | +230,904 | 440.005 Hz, 1000 ms |
| SS-5 (sparc32) | `SND_SUN_CS4231` | `-machine audiodev=snd0` | 3,438,612 → 3,565,840 | +127,228 | 440.074 Hz, 46 ms (failed) |

The pc and sun4u reported:

```text
WISP-SOUND v=1 dev=/dev/dsp rate=44100 fmt=s16le ch=2 hz=440 ms=1000 frames=44100 ok=1
```

On the SS-5, playback needs two fixes, OpenBIOS 0034 and pve-qemu `wsh/0124`; both are in the
published `11.1.3-4+wsh12`, and the CI sound step includes the SS-5 since then. On `11.1.3-4+wsh10` and `+wsh11`, Linux
7.3.4 registers the Sun CS4231 and the first 8192-byte buffer reaches the WAV. Playback then
stops with `WISP-SOUND v=1 ok=0 errno=5`, and `cs4231` counts no interrupts in
`/proc/interrupts`:

- The packaged OpenBIOS gives the codec `intr 9`. Linux reads values below `0x20` as
  software interrupts, so SBus level 5 stays masked. OpenBIOS patch 0034
  (`openbios/patches/`) gives the codec `0x39`, as the SS-5's own PROM does. The interrupt
  then arrives.
- Linux's SBus handler ignores the interrupt unless the codec's status register has its INT
  bit. QEMU's CS4231 didn't set that bit, so the APC interrupt was never cleared: with 0034
  alone, the interrupt repeats until QEMU stops with `Trap 0x02 (Illegal Instruction) while
  interrupts disabled`. pve-qemu `wsh/0124` sets INT, and PI in the codec's I24, with the APC's
  playback interrupts; Linux clears them by writing I24.

With both, in a lab build, the unchanged `kernel-fb` reports `ok=1`, with 23 `cs4231` interrupts,
and the tone in the WAV is 440.005 Hz for 1000.00 ms on both channels. The original
whole-capture measurement gave 1039–1042 ms at 424 Hz. The WAV contained about 150 frames
of old ring-buffer samples starting 36 ms after the tone. Linux stops the DMA when its last period has played, and by then QEMU's
APC had taken up to 50 ms of the next period, which it played out after the stop (pve-qemu 0032).
pve-qemu `wsh/0128` holds what the APC takes until the codec gets to it, shows the codec's position
in the DMA address, and drops what lies past it when the driver stops. With it, in five lab runs, the
1000 ms tone is followed by the 22 ms of silence Linux pads its last period with and then at most
110 frames (2.5 ms; none in one run): what the codec plays until Linux's stop under TCG.
See `submodules/SPARC.md`, "Audio".

### The audio signature

`soundtest sig [rate ...]` plays the audio signature of `audiosig.h` at each rate (8000 to
48000 Hz; 8000, 22050 and 44100 by default): 8 segments of 500 ms, a triangle wave of
400 + 100 k Hz on the left and 600 + 150 k Hz on the right in segment k, peak -6 dBFS. Integer
arithmetic only, the same samples on every architecture; the header is shared with the 3dfx game
wshspace (`e2e/3dfx/space`, `-audiotest`). Each rate opens `/dev/dsp` afresh, drains it, prints

```text
WISP-SOUND v=1 dev=/dev/dsp rate=8000 fmt=s16le ch=2 sig=1 frames=32000 ok=1
```

and waits 500 ms. A rate below 8000 or above 48000 Hz gives `WISP-SOUND v=1 sig=1 rate=N ok=0
errno=22`. `sound.py` boots each machine a second time for `soundtest sig 8000 22050 44100` and
checks the recording with `e2e/audio/wavcheck.py --signature 3` (so it needs `e2e/audio` next to
`e2e/wisp`; CI mounts it at `/audio`): per segment and channel the frequency (3 %), the duration,
no gap over 2 ms, channels not swapped. `--rates` picks the rates (`--rates ''` leaves the
signature out) and `--no-tone` leaves out the 440 Hz tone; each recording's result is
`<machine>-sig.json` next to `<machine>-sig.wav`.

Lab, published pve-qemu-kvm 11.1.3-4+wsh27, all 16 segments of each of the three signatures:

| Machine | Device | 8000 Hz | 22050 Hz | 44100 Hz |
| --- | --- | --- | --- | --- |
| pc (x86_64) | AC97 | 4.000 s | 4.000 s | 4.000 s |
| sun4u (sparc64) | AC97 | 4.000 s | 4.000-4.001 s | 4.003 s |
| virt (aarch64) | AC97 | 4.000 s | 4.000 s | 4.000-4.003 s |
| SS-5 (sparc32) | CS4231 | 4.000 s | 4.000 s | 4.000 s |

Every segment's frequency was within 0.01 % of the signal's (400.0-1100.1 Hz left, 599.9-1650.1 Hz
right), the longest quiet stretch 0.11 ms (a zero crossing), no tail. Between two rates the
recordings have 96-104 ms of silence after an 8000 Hz signature and 42-87 ms after a 22050 Hz
one, not the 500 ms PID 1 waits (not looked into; presumably what is still queued in the driver
and QEMU when the drain returns). The new code (text +1.0-1.3 KiB per architecture) took
i386's `init` over a 4 KiB page: 25,104 to 29,392 bytes (`size-budget.json` has the new sizes).

## Freedoom framebuffer timedemo

`doom.py` builds a raw squashfs disk with `mksquashfs -comp xz` (squashfs-tools).
It contains the static `fbdoom` executable, the game's WAD (`freedoom1.wad`, or `freedoom2.wad`
with `--game freedoom2`, see "Freedoom: Phase 2") and `demo.rsp`. QEMU
attaches it through ESP SCSI on SS-5 and IDE on pc and sun4u, with snapshot writes.
The framebuffer tier inherits these disk drivers from tier 2 and adds the squashfs
reader with XZ compression. Tier 2's raw disk checks need no filesystem.

In either `wisp=test` or `wisp=run`, `wisp_data=/dev/sda` asks PID 1 to wait up to
ten seconds for the device, then mount it read-only at `/data`. PID 1 reports
`WISP-DATA v=1 dev=/dev/sda fs=squashfs mounted=1` on serial. A mount failure
reports `mounted=0 errno=N` and powers off before starting the payload.
`wisp_run=/data/fbdoom` selects the executable directly, so DOOM needs no external
initramfs or launcher. The default executable is still `/test` for external initramfs
callers. DOOM passes `-- @/data/demo.rsp` to keep the OpenBIOS arguments short.
The default response file selects `-iwad /data/freedoom1.wad -nosound -timedemo demo1`.
Add `--sound` to the same `doom.py` command to attach the machine's audio device,
select `-nomusic` and save a WAV alongside the timedemo log and screendump.
The check requires at least three bursts with 20 ms of loud audio separated by 30 ms of
quiet audio. It measures stereo RMS in 10 ms windows and compares capture duration
to measured playback time. Both modes check the same 7,117 gametics.

Paired 1× runs with Linux 7.3.4 and published pve-qemu-kvm 11.1.3-3+wsh11 under TCG:

| Machine | FPS without sound | FPS with effects | Captured bursts | WAV duration |
| --- | ---: | ---: | ---: | ---: |
| pc | 252.63 | 229.16 | 5 | 29.90 s |
| sun4u | 58.01 | 55.21 | 51 | 127.62 s |

fbDOOM centers the largest integer multiple of 320×200 that fits the screen. It
expands each row once and copies it vertically, using palette indices on cg3/TCX
and native pixels on bochs. The engine uses its default 6 MiB zone. Interactive
boots use the VT keyboard on pc and SS-5. Timedemos skip keyboard setup.
The game code is GPL-2.0 and Freedoom is BSD-3-Clause. [Archive pins and patches](doom/README.md)

Framebuffer kernel sizes with Linux 7.3.4, including PID 1, in bytes:

| Architecture | Before | With data disk | Change |
| --- | ---: | ---: | ---: |
| sparc32 | 3,413,996 | 3,438,612 | +24,616 |
| sparc64 | 4,654,240 | 4,687,392 | +33,152 |
| x86_64 | 2,016,256 | 2,028,544 | +12,288 |

i386 has no framebuffer tier. The SS-5 external initramfs previously needed `CONFIG_RD_XZ`
to fit the compressed payload into the direct-boot window. The data disk removes that
requirement. With squashfs XZ enabled, the SS-5 kernel measured 3,438,612 bytes both
with and without `CONFIG_RD_XZ`. The framebuffer tier now inherits the common disabled setting.

Linux 7.3.4 and QEMU 11.1.3 under TCG, one paired run per display. Each pair used the
same CPU affinity for both runs. The four pairs ran concurrently while the size-budget
build used a separate CPU set. Each cell gives the original initramfs run at 1× followed
by the squashfs run at the indicated scale. All eight runs completed 7,117 gametics.
FPS is `35 × gametics / realtics`. Wall time runs from starting QEMU through power-off.
Boot-to-start ends at PID 1's `WISP-RUN v=1 start`, before fbDOOM opens the WAD.

| Machine and display | New frame | Realtics | FPS | Wall (s) | Boot-to-start (s) | Screendump |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| SS-5 cg3 | 3×, 960×600 | 1112 → 3049 | 224.01 → 81.70 | 39.43 → 99.20 | 7.16 → 8.52 | `SS-5-cg3.ppm` |
| SS-5 tcx | 3×, 960×600 | 1139 → 3107 | 218.70 → 80.17 | 40.21 → 100.05 | 7.18 → 7.71 | `SS-5-tcx.ppm` |
| pc std | 4×, 1280×800 | 1125 → 6467 | 221.42 → 38.52 | 34.59 → 190.79 | 2.29 → 2.63 | `pc-std.ppm` |
| sun4u std | 4×, 1280×800 | 8151 → 16034 | 30.56 → 15.54 | 237.44 → 464.06 | 4.06 → 3.70 | `sun4u-std.ppm` |

The comparison saved PPMs and matching serial logs under `out/doom/before/` and
`out/doom/after/`. Every data-disk run printed `WISP-DATA v=1 dev=/dev/sda fs=squashfs mounted=1`.

The 28,482-byte `DEMO1` lump has a 13-byte header, 7,117 four-byte commands and one end
marker. Each boot checks that independent count, the reported FPS, the successful data mount,
centered integer-scaled pixels and game colours in a QMP capture during playback, the
successful child exit on serial and QEMU's exit. `--fps` adds `-fps` to the response file (the FPS
overlay and its serial lines, see "Play DOOM"); the count stays 7,117. A matching count
checks playback length across byte orders. `doom.py --scale` sets fbDOOM's `-scaling`: 1 by default and in CI (the timedemo's gametics don't depend on it, and 1x keeps the run short under TCG), 0 for the largest integer factor that fits, as when playing (3x on cg3/TCX, 4x on bochs). Wisp boot CI runs the complete demo on pc, virt and
SS-5 cg3 on relevant PRs, with sound effects enabled on pc and virt, and on sun4u's Creator3D ("On the Creator3D" below). It caches
both verified archives (saved by main only, restored by pull requests: `e2e/README.md`, "Downloaded
media in the Actions cache") and writes serial logs, PPMs, WAV captures and timing report under `RUNNER_TEMP`.

To reproduce on a Docker daemon, run the following from the repository root with a POSIX
shell, Python 3.11+ and unused container names. Set `DOCKER_HOST` to the lab daemon before
starting. Tar streams carry the inputs and evidence across the Docker connection.

```sh
set -eu
w=e2e/wisp
inputs=$w/out/doom-inputs
vm=wispdoom-run
python3 "$w/doom/fetch.py" "$inputs"
set -- "$inputs"/fbDOOM-*.tar.gz
archive=$1
docker build -f "$w/Dockerfile" -t wispdoom-runner .
docker run -d --name "$vm" wispdoom-runner sleep infinity
docker exec "$vm" sh -ec 'apt-get update -qq && apt-get install -y patch libc6-dev-sparc64-cross'
docker exec -e TIER_FB=1 -e TIER2=0 "$vm" sh build.sh sparc32 x86_64 sparc64 aarch64
tar -C "$inputs" -cf - freedoom1.wad | docker exec -i "$vm" tar -C /tmp -xf -
for arch in sparc32 x86_64 sparc64 aarch64; do
    sdk=$vm
    if [ "$arch" != sparc64 ]; then
        sdk=wispdoom-build-$arch
        docker run -d --name "$sdk" "ghcr.io/hwinther/wsh-pve/wisp-toolchain-$arch:2025.02.20" sleep infinity
        docker exec "$sdk" sh -ec 'apt-get update -qq && apt-get install -y make patch'
    fi
    tar -C "$w" -cf - doom | docker exec -i "$sdk" tar -C /tmp -xf -
    docker exec -i "$sdk" sh -c 'cat >/tmp/src.tgz' < "$archive"
    docker exec "$sdk" sh /tmp/doom/build.sh "$arch" /tmp/src.tgz "/tmp/fbdoom-$arch"
    if [ "$sdk" != "$vm" ]; then
        docker exec "$sdk" tar -C /tmp -cf - "fbdoom-$arch" | docker exec -i "$vm" tar -C /tmp -xf -
        docker rm -f "$sdk" >/dev/null
    fi
    docker exec "$vm" python3 doom.py --arch "$arch" --binary "/tmp/fbdoom-$arch" --wad /tmp/freedoom1.wad
done
mkdir -p "$w/out/doom"
docker exec "$vm" tar -C /wisp/out/doom -cf - . | tar -C "$w/out/doom" -xf -
docker rm -f "$vm"
docker image rm wispdoom-runner
```

### Freedoom: Phase 2

`doom.py --game freedoom2` runs Freedoom: Phase 2 (`freedoom2.wad`, a Doom II IWAD) instead of
Phase 1, with the timedemo and with `--play`. Both WADs are in the one Freedoom 0.13.0 archive that
`doom/fetch.py` pins, which extracts both. fbDOOM identifies the game by the IWAD's file name
(`d_iwad.c`), so the WAD keeps its own name on the data disk: Phase 2 copied to `freedoom1.wad`
would be taken for Phase 1 (`doom`, `retail` in that table), whose maps it doesn't have. Without `--game`, a `--wad` named
`freedoom2.wad` selects Phase 2; a WAD named after the other game is refused. Without `--wad`, the
WAD is extracted into `--cache` from Freedoom's release by the pin.

The timedemo plays each WAD's `DEMO1`. Phase 2's is single-player on MAP03: a 10,670-byte lump
with the 13-byte vanilla 1.9 header, 2,664 four-byte commands and the end marker (`DEMO2` and
`DEMO4` are two-player demos, `DEMO3` has 197 bytes after its marker). `doom.demo_tics()` counts
the commands the way `G_ReadDemoTiccmd` reads them, and `doom.py` checks the count against the
expected one in `doom.GAMES` before booting. `--play --check` sends Esc, Enter, Enter for Phase 2:
Doom II's New Game goes straight to the skill menu, without the episode menu. Serial shows
`Freedoom: Phase 2` from fbDOOM's IWAD identification.

Measured 2026-12-11 with Linux 7.3.4 and pve-qemu-kvm 11.1.3-4+wsh49 under TCG at 1x on a shared
Docker host, each line one boot; every Phase 2 boot reported 2,664 gametics and every Phase 1 boot
7,117:

| Machine and display | Game | Disk | Realtics | FPS | Boot-to-start (s) |
| --- | --- | --- | ---: | ---: | ---: |
| pc std | Phase 2 | built by `doom.py` | 458, 405 | 203.58, 230.22 | 2.23, 2.00 |
| pc std | Phase 2 | games disk | 456 | 204.47 | 1.90 |
| pc std | Phase 1 | built by `doom.py`, games disk | 989, 887 | 251.87, 280.83 | 2.10, 1.87 |
| SS-5 cg3 | Phase 2 | built by `doom.py` | 613, 600 | 152.10, 155.40 | 5.82, 5.95 |
| SS-5 cg3 | Phase 2 | games disk | 591 | 157.77 | 5.70 |
| SS-5 cg3 | Phase 1 | built by `doom.py`, games disk | 1503, 1489 | 165.73, 167.29 | 5.80, 5.71 |
| sun4u std | Phase 2 | games disk | 1491 | 62.54 | 3.36 |

`--play --check` with Phase 2 started a game on MAP01 (status bar with 50 ammo and 100% health)
and quit with Backspace on pc (4x, from the games disk) and SS-5 cg3 (3x, from the games disk, and
with `--fps` from a disk built by `doom.py`: `fbdoom: fps 70` at the title, the overlay toggled
off and on).

### On the Creator3D

`doom.py --arch sparc64 --display ffb` runs the timedemo on sun4u's Creator3D (`-vga ffb`, the Sun
keyboard). Linux's `ffb` maps its 8-bit view of the red channel at `mmap()` offset 0, and its
`write()`, which fbDOOM uses elsewhere, goes to the 24-bit view one byte at a time
(`sbus_memcpy_toio()`, pve-qemu `wsh/0416`). So fbDOOM, when `FBIOGET_FSCREENINFO` reports
`FB_ACCEL_SUN_CREATOR`, maps the 24-bit view (dfb24) at the driver's `FFB_DFB24_VOFF`, as X servers
do, and stores whole 32-bit pixels, only those that changed since the last frame
(`doom/patches/08`; serial shows `I_InitGraphics: Creator 3D: drawing through the 24-bit view
(dfb24)`). Stores of whole words need nothing newer than the Creator3D model itself, so the mapped
view also works with a QEMU before 0416. Linux's driver is unchanged, as on a real card.
`wisp-boot.yml` runs it at 1x on pull requests, and `wisp-fb.yml` runs both sun4u displays.

Measured 2026-12-23 with Linux 7.3 (`linux-patches/0001`-`0002`) and QEMU 11.1.3 with the `wsh/`
series to 0417 under TCG at 1x, on a 14-vCPU Docker host. "Idle" runs ran one at a time with
nothing else on the host (load average under 1); "busy" ones ran with builds on the host (load
8-20), and the two "side by side" ones at the same time. Every finished run reported 7,117 gametics and passed the screendump check:

| Display | fbDOOM draws with | Host | Realtics | FPS | Wall (s) |
| --- | --- | --- | ---: | ---: | ---: |
| sun4u std | `write()` | idle | 2548 | 97.76 | 78.44 |
| sun4u ffb | the mapped dfb24 (patch 08) | idle | 3995 | 62.35 | 119.55 |
| sun4u ffb | the mapped dfb24, QEMU without 0416 | not recorded | 3965 | 62.82 | 119.14 |
| sun4u std | `write()` | busy, side by side | 8226 | 30.28 | 242.66 |
| sun4u ffb | the mapped dfb24 | busy, side by side | 8958 | 27.81 | 263.36 |
| sun4u ffb | `write()` (without patch 08) | idle | | | over 1800, stopped by `--timeout` |
| sun4u ffb, 3x (960x600), `-fps` | the mapped dfb24 | busy | 30643 | 8.13 | 882.99 |

Each pixel stored through the card's view is an MMIO access in QEMU, where the standard VGA's
`write()` copies into RAM: on an idle host the Creator3D plays at about two thirds of the standard
VGA's rate at 1x, and `write()` there costs one access per byte of every line, padding included
(8,192 bytes a line).

## Play DOOM

`doom.py --play` boots the same data disk without `-timedemo`: fbDOOM starts at Freedoom's title
screen with the machine's display and keyboard (pc `std`, SS-5 `cg3` or `tcx`, sun4u `std` with its
PS/2 keyboard, virt `bochs-display` with a virtio keyboard), at the largest integer scale that fits
(`--scale 0`, the default here; `--scale N` as for the timedemo). The screen goes to VNC on
0.0.0.0:590N (`--vnc :N`, `:0` by default), or to a gtk or sdl window with `--local` when QEMU has
one and there is a desktop session. The pc uses KVM when the host is x86_64 and `/dev/kvm` can be
opened, the others TCG. Sound stays off (`-nosound`) unless `--sound`, which picks the first host
backend QEMU and the host both have (pipewire, pa, then alsa), or QEMU's `none` with a note. The
serial console (PID 1's and fbDOOM's lines) goes to the terminal; Ctrl-C stops QEMU.

```sh
# with a kernel build and an fbdoom built as in the timedemo above
python3 doom.py --arch sparc32 --play --binary /tmp/fbdoom-sparc32 --wad /tmp/freedoom1.wad
# nothing built: the published kernel-fb and fbdoom, and Freedoom by fetch.py's pin
python3 doom.py --arch x86_64 --play --from-release --fps --vnc :1
```

`--from-release` downloads `kernel-fb-<arch>` and `fbdoom-<arch>` from the `wisp-fb` release and
checks them against its `SHA256SUMS`; without `--wad`, `freedoom1.wad` is extracted from Freedoom's
own 0.13.0 release, checked against the SHA-256 that `doom/fetch.py` pins. Both go to `out/wisp-fb`
(`--cache`). `--kernel`, `--binary` and `--wad` take local files instead. The data disk needs
`mksquashfs` (squashfs-tools).

Keys are fbDOOM's (vanilla DOOM's, arrows, Ctrl to fire, space to open); Backspace quits, PID 1
reports `WISP-RUN v=1 exit=0` and powers the machine off. `` ` `` (the key left of 1) toggles the FPS
overlay, and `--fps` starts with it on.

### The FPS overlay

Patch 07 counts the frames `I_FinishUpdate` shows per second (`CLOCK_MONOTONIC`). While the overlay
is on, it draws the number in a 3x5 digit font, white on black, in the game frame's top-left corner,
into the scaled framebuffer rows just before they are written: each digit cell is one game pixel at
the frame's scale (at least 2), so it is as sharp as the frame, and DOOM's own 320x200 buffer (and
with it the screenshots `I_ReadScreen` takes, and the wipes) never sees it. On 8 bpp pseudocolour
(cg3, TCX) it uses the palette entries nearest white and black, looked up again after each palette
change (damage and pickup tints); in truecolour it composes white from the bitfields. Once a second
it prints `fbdoom: fps N (F in M ms)` (F frames in M milliseconds, for rates too low for a whole
number) on stdout, the serial console. The key is `KEY_GRAVE`: fbDOOM reads the VT in
mediumraw mode, so it sees Linux key codes, and the pc's `atkbd`, the SS-5's `sunkbd` and the virtio
keyboards all report the same code for that key; fbDOOM's table had no use for it. Through VNC it
is the physical key (noVNC and QEMU's VNC server pass key codes), whatever the client's layout.

Cost, measured 2026-11-24 on the shared lab host (load 7 to 14 on 14 threads) with Linux 7.3.4 and
pve-qemu-kvm 11.1.3-4+wsh12 under TCG: the DEMO1 timedemo at 1x with and without `-fps`, the two
runs of a pair at the same time on separate CPU pairs (`--cpuset-cpus`), then swapped. Every run
completed 7,117 gametics.

| Machine | Pairs | FPS without `-fps` | FPS with `-fps` |
| --- | ---: | --- | --- |
| pc std (32 bpp) | 2 | 131.80, 148.36 | 137.93, 163.45 |
| SS-5 cg3 (8 bpp) | 4 | 95.55, 87.96, 78.16, 90.48 | 83.14, 86.85, 76.57, 91.48 |

The differences go both ways and are inside the spread between pairs (up to 13% on this host): no
cost could be measured. Per shown frame the overlay adds one `clock_gettime` and fills of about
40 cells; the 64,000-pixel expansion of the frame is the same with and without it.

`doom.py --play --check` drives a game instead of a person, for testing: it waits for fbDOOM's frame
70, checks the QMP screendump as the timedemo does (centred, integer-scaled, game colours), with
`--fps` waits for two `fbdoom: fps` lines and checks the overlay box (two colours, dark and bright),
sends Esc, Enter, Enter, Enter (main menu, New Game, episode 1, the default skill), checks that the
status bar is drawn, with `--fps` sends `` ` `` and checks that the lines stop and come back after a
second `` ` ``, then sends Backspace and expects PID 1's `exit=0` and QEMU's exit. The screendumps
(`<machine>-<display>-play-title|overlay|game.ppm`) and the serial log go to `--output`.

`doom.py --play --check --fps` on the lab host (pve-qemu-kvm 11.1.3-4+wsh12, TCG, load 10 to 14), all
four passed: title frame at the largest scale, two `fbdoom: fps` lines and the overlay box in the
screendump, a game started by the injected keys (E1M1, the status bar with 50 ammo and 100% health),
the `` ` `` toggle off and on, Backspace and `WISP-RUN v=1 exit=0`:

| Machine and display | Scale | First FPS lines (title) | FPS after the toggle (in game) |
| --- | --- | ---: | ---: |
| SS-5 cg3 | 3x, 960x600 | 58 | 40 |
| pc std | 4x, 1280x800 | 26 | 20 |
| virt bochs-display | 4x, 1280x800 | 45 | 32 |
| sun4u std (virtio keyboard) | 4x, 1280x800 | 7 | 10 |

With KVM (a PVE VM, below) the pc showed 69 FPS at the title. `--sound` without a host audio server fell back
to `none` with its note and passed the same check on the pc; `--from-release` passed against a local
copy of the release's files served over HTTP (the release isn't published yet), downloading the WAD
from Freedoom's release by the pin. VNC answered `RFB 003.008` on the published port. Not tried:
`--local` (no desktop session on the lab host) and a real PipeWire, PulseAudio or ALSA backend.

### The sun4u keyboard

sun4u's framebuffer runs use the machine's own PS/2 keyboard and mouse on the EBus 8042, through
OpenBIOS 0035 with `-prom-env ps2-mouse?=true` (see "Framebuffer tier"; in pve-qemu-kvm
11.1.3-4+wsh15 and later). `framebuffer.display_args()` passes the option on sun4u instead of the
`virtio-keyboard-pci` and `virtio-mouse-pci` devices it used before, so `framebuffer.py`, the
`doom.py` timedemo and `doom.py --play` all get the PS/2 devices. The PS/2 mouse options
(`psmouse` without the laptop protocol extensions) moved from the pc's own fragment to the shared
Bochs one (`config/tier-fb/bochs.config`), which both machines use; the pc's resolved `config-fb`
and image are unchanged.

`wsh-lab wisp-vm` gives its sun4u framebuffer and DOOM VMs the same PS/2 devices. qemu-server
sets no OpenBIOS variables, so the option goes into the VM's `args` as `-prom-env
'ps2-mouse?=true'`, next to `-kernel` (only root can set `args`, and `wisp-vm` already runs as root
on the node). When the node's `/usr/share/kvm/openbios-sparc64` doesn't contain the option
(pve-qemu-kvm older than 11.1.3-4+wsh15), `wisp-vm` uses a virtio keyboard in `args`, as before, and
says so. For that fallback, and for VMs created before the change, `kernel-fb` on sparc64 keeps
`CONFIG_VIRTIO_INPUT` (`config/tier-fb/sparc64.config`) ("Doom in a PVE VM").

Measured 2026-11-24 with Linux 7.3.4 and pve-qemu-kvm 11.1.3-4+wsh17 under TCG, both builds in
the same image:

| Architecture and machine | `kernel-fb` before | After | Growth |
| --- | ---: | ---: | ---: |
| sparc64, sun4u | 4,918,504 | 4,919,504 | +1,000 |
| x86_64, pc | 2,102,272 | 2,102,272 | 0 (same resolved config) |
| sparc32, SS-5 | 3,565,860 | 3,565,860 | 0 (same resolved config) |
| aarch64, virt | 4,921,352 | 4,921,352 | 0 (same resolved config) |

`framebuffer.py` passed on all five displays with the device-name check. sun4u: `keytest` opened
`event0` (`AT Translated Set 2 keyboard`) and received 30, 48, 28 and 1; `mousetest` opened `event1`
(`ImExPS/2 Generic Explorer Mouse`) and received X +10, Y +5, `BTN_LEFT` press and release and
`BTN_RIGHT` press, as on the pc. The DEMO1 timedemo with `-fps` on sun4u completed 7,117 gametics
(10,421 realtics, 23.90 FPS, 4.11 s to game start). `doom.py --play --check`, with and without
`--fps`, started E1M1 with the PS/2 keyboard and quit with Backspace (`exit=0`); the first `--fps`
run failed earlier, before any key, on the overlay screendump (three colours in the FPS box),
and the rerun passed.

### Prebuilt artefacts: the wisp-fb release

`.github/workflows/wisp-fb.yml` (manual) builds `kernel-fb` for the four architectures (or restores
wisp-boot's kernel cache), builds fbdoom for each from the pinned commit with the patches, runs the
DEMO1 timedemo with `-fps` on each pair (7,117 gametics) and uploads them as an artifact. Dispatched
with `publish`, it replaces the assets of the `wisp-fb` prerelease:

| Asset | What |
| --- | --- |
| `kernel-fb-x86_64`, `-sparc32`, `-sparc64`, `-aarch64` | the framebuffer kernels (PID 1 built in) |
| `fbdoom-x86_64`, `-sparc32`, `-sparc64`, `-aarch64` | static fbdoom (uClibc-ng; glibc on sparc64), stripped |
| `wshdemo-x86_64`, `-sparc32`, `-sparc64`, `-aarch64` | wshdemo through the software renderer ("wshdemo on the framebuffer"), each `-check` booted on its kernel; for `wsh-lab wisp-vm`'s games disk (from the first publication after this was added) |
| `fbdoom-source.tar.gz` | the source of those executables (GPL-2.0): the pinned upstream archive, the patches, `build.sh` |
| `VERSION` | format, kernel release, commit, date |
| `SHA256SUMS` | the SHA-256 of all of the above |

It is a release of its own, not kit format 3: the wisp-test action downloads its kit on every
run, and the kit (tier-1 and network kernels and headers, a few MB) would grow by the four
framebuffer kernels and the executables, about 15 MB, that no action run uses. `wisp-test.sh` is
unchanged and still reads kit formats 1 and 2. Freedoom's WAD is not in the release: Freedoom's
BSD-3-Clause licence would allow it with its notice, but every consumer can fetch it from Freedoom's
own release by the pinned URL and SHA-256 instead, so there is one copy less to keep in step.

### The games disk

`games.py` builds one data disk for every machine and both games: a read-only XZ squashfs with
`fbdoom-<arch>` for each `--binary ARCH=PATH` given, `freedoom1.wad` and `freedoom2.wad` under their
own names, three response files per game, `wshdemo-<arch>` for each `--wshdemo ARCH=PATH` given (from
`e2e/3dfx/demo/build-wisp.sh` or `make 3dfx-demo-wisp`, see "wshdemo on the framebuffer"), the
shell's manifest `games.txt` (see "Games from the shell"), Freedoom's licence
(`COPYING-freedoom.txt`, from the archive) and a `README.txt` (how to start each entry, the licences
and where fbDOOM's and wshdemo's sources are, the SHA-256 of every other file). The WADs and the
licence come from Freedoom's release by `doom/fetch.py`'s pin (`--cache`); `games.py` checks each
WAD's `DEMO1` against `doom.GAMES`. The layout itself is `gamesdisk.py`, standard library only, which
`wsh-lab wisp-vm` shares ("Doom in a PVE VM"); `tests/test_games.py` checks its copies of the games,
the response files and the machines against `doom.py`, `run.py` and `doom/fetch.py`.

| Response file | Starts |
| --- | --- |
| `<game>.rsp` | play from the title screen at the largest scale, `-nosound` |
| `<game>-sound.rsp` | the same with `-nomusic` (OSS sound effects) |
| `<game>-demo.rsp` | the `DEMO1` timedemo at 1x, `-nosound` |

wshdemo's three entries need no response file: their arguments are in `games.txt`. Two are there for the
kernel command line: `wshdemo.rsp` (`-nosound`) and `wshdemo-sound.rsp` (`-player`: the music from a
process of its own, for a machine that draws only a few frames a second, as in the Browser SPARC page).

| Entry | Arguments | Starts |
| --- | --- | --- |
| `wshdemo` | `-nosound` | the cube, tunnel and plasma, 10 s each, round and round; Space for the next part, Esc quits |
| `wshdemo-sound` | (none) | the same with its music (OSS) |
| `wshdemo-check` | `-check -hold 3` | each part drawn once and its probe pixels checked (`CHECK part=... PASS`), the last frame held 3 s, then it ends |

There is no launcher program: the kernel command line picks the executable and its arguments,
`wisp=run wisp_data=/dev/sda wisp_run=/data/fbdoom-<arch> -- @/data/<game>[-sound|-demo].rsp`, as
for the single-game disk, or `wisp_run=/data/wshdemo-<arch> -- -nosound`, or PID 1's shell does with
`play <name>` ("Games from the shell"). `doom.py --disk` boots it instead of building a disk: the
timedemo (`<game>-demo.rsp`, so no `--scale`, `--sound` or `--fps`), `--play` (`<game>.rsp`, or
`<game>-sound.rsp` with `--sound`) and `--shell` (with `--wshdemo`, also `play wshdemo-check`).
`games.txt` must stay under 2,048 bytes, the buffer PID 1 reads it into; with all nine entries it is
1,088 (`gamesdisk.manifest()` refuses a longer one).

```sh
python3 games.py --binary x86_64=/tmp/fbdoom-x86_64 --binary sparc32=/tmp/fbdoom-sparc32 \
    --binary sparc64=/tmp/fbdoom-sparc64 --wshdemo x86_64=../../build/wshdemo-wisp/wshdemo-x86_64 \
    --wshdemo sparc32=../../build/wshdemo-wisp/wshdemo-sparc32 --output out/games.squashfs
python3 doom.py --arch sparc32 --display cg3 --game freedoom2 --disk out/games.squashfs
python3 doom.py --arch x86_64 --game freedoom1 --play --disk out/games.squashfs
```

The image is reproducible: `mksquashfs -all-root -no-xattrs -root-mode 755` with
`-mkfs-time` and `-all-time` at 0 (or `SOURCE_DATE_EPOCH`), modes set to 0755 for the executables
and 0644 for the rest, and squashfs's own name order. Built twice from the same fbdoom executables
(x86_64, sparc32 and sparc64, from the pinned commit and patches) with squashfs-tools 4.6.1, both
images were 17,371,136 bytes with SHA-256
`6805c3fc5d70fb230f0c456cad63af76c648d9440316cb7fd63c13cd475437b3`; the timedemos and play checks
above ("Freedoom: Phase 2") booted that image. With `games.txt` added, two builds from the same
executables were again 17,371,136 bytes, SHA-256
`c46cd44b3d7d1b7481b4e9c2761618f17e16be2f01a035dd07304409b15964b6` ("Games from the shell" booted
that one). With wshdemo added (`--wshdemo` for x86_64, sparc32, sparc64 and aarch64, built by
`build-wisp.sh` in the wisp image, x86_64 and sparc32 against the kernels' headers), two builds from
the same executables were 17,596,416 bytes, SHA-256
`936bed8d9e7f22d7ea4b81933228f90dcdbf55509032ed28f8eaa3659e86dc7b` (booted in "Games from the
shell"). The digest depends on the executables, so it is a check for one build, not a pin.

### Doom in a PVE VM

`wsh-lab wisp-vm` (the wsh-lab package, `e2e/sparc/wisp_vm.py`) puts the same thing into a PVE VM on
a node: `wsh-lab wisp-vm sparc32 --doom --start`, then Console in the web UI. See the
[lab install guide](../../docs/src/content/docs/guides/lab-install.md#wisp-in-a-vm-wisp-vm).

`--doom` builds the games disk ("The games disk" above) for the VM's architecture only, with
`gamesdisk.py`: the package doesn't ship `games.py` and `doom.py` (they import the rest of this
directory), but ships `gamesdisk.py` next to `wisp_vm.py`, which loads it from there or, in the
repository, from this directory, so there is one layout. The disk has `wshdemo-<arch>` when the
`wisp-fb` release does (published releases from before it don't: the disk is made without it and
`wisp-vm` says so). The VM boots with `wisp_after=shell`, so when the game ends, PID 1's shell comes
up on the Console's VT and on serial ("Games from the shell"): `games`, `play <name>`, `poweroff`.
`--game freedoom1|freedoom2` picks the response file on the kernel command line; `--fps` is passed
after it (`@/data/<game>.rsp -fps`; PID 1 hands fbDOOM what follows `--`, and fbDOOM's response
file reader keeps the words after the file). `--games` boots the same disk to the shell
(`wisp=shell wisp_data=/dev/sda`), and `--play NAME` starts the entry `NAME` of `games.txt` instead
of fbDOOM (`wsh-lab wisp-vm sparc32 --play wshdemo` gives `wisp_run=/data/wshdemo-sparc32 --
-nosound`); a `-sound` entry needs `--sound`, a wshdemo entry a release with wshdemo. `--sound` adds `audio0` (AC97 on pc and virt, cs4231 on the SS-5; qemu-server refuses
`audio0` on sun4u) and boots `<game>-sound.rsp`. `--display dbus` gives the VM the D-Bus display
(`vga: <model>,display=dbus`, `audio0: ...,driver=dbus`) and `--dbus-display-uids` its
`dbus-display-uids`, for a streaming server on the node.

Tested 2026-12-11 on a PVE test node (pve-qemu-kvm 11.1.3-4+wsh49, qemu-server 9.2.24+wsh7,
squashfs-tools 4.6.1) with this `wisp_vm.py` run from a temporary directory, the published `wisp-fb`
release and `--wad` pointing at the node's Freedoom zip:

| VM | Config as created | Result |
| --- | --- | --- |
| x86_64 `--doom --game freedoom2 --sound --fps` | `vga: std`, `audio0: device=AC97,driver=none`, `@/data/freedoom2-sound.rsp -fps` | serial: `WISP-DATA ... mounted=1`, `Found response file /data/freedoom2-sound.rsp!`, `Freedoom: Phase 2`, `S_Init: Setting up sound.`, no `OSS playback unavailable`, `fbdoom: fps 70`; screendump: Phase 2's demo with the overlay |
| x86_64 the same with `--audio-driver wav` | `audio0: device=AC97,driver=wav` | the node's `<vmid>-audio0.wav`: silence for 11 s (boot, title), then the demo's sound effects, peak 8192 |
| x86_64 `--doom --game freedoom2 --sound --display dbus --dbus-display-uids <uid>` | `vga: std,display=dbus`, `audio0: device=AC97,driver=dbus`, `dbus-display-uids` | `qm showcmd`: `-display dbus,addr=unix:path=/run/wsh-dbus-display/<vmid>.sock,audiodev=dbus-backend0` and `-audiodev dbus,...,out.frequency=48000`; the bus has `/org/qemu/Display1/Audio`; 10 s from `qemudbusaudiosrc` (wsh-gst-qemu-dbus) held the sound effects (48 kHz, 76% of samples above the silence threshold) |
| sparc32 `--doom --game freedoom2 --sound --audio-driver wav` | `vga: cg3`, `audio0: device=cs4231,driver=wav` (`-machine audiodev=...`) | under TCG: Phase 2 with `freedoom2-sound.rsp`, screendump of the demo on the CG3, 90 s of WAV with the sound effects from 11 s on |
| aarch64 `--doom --sound --audio-driver wav` | `vga: std`, `audio0: device=AC97,driver=wav` (behind qemu-server's PCI bridge) | Phase 1 with `freedoom1-sound.rsp`, the WAV holds the sound effects from 5 s on |
| sparc64 `--doom --sound` | refused before any download | `sparc64: --sound: qemu-server has no audio0 on sun4u` |

`driver=spice`, the usual PVE default, isn't used: with `vga: std` QEMU stops at start with
`Cannot use spice audio without -spice`, as qemu-server adds `-spice` only for a SPICE display. The
D-Bus sound wasn't listened to through Moonlight (Wolf), only captured on the node.

Tested 2026-11-24 in the PVE e2e container (`e2e/pve/Dockerfile`, pve-qemu-kvm 11.1.3-4+wsh12,
qemu-server 9.2.20+wsh7) with `lab.py wisp-vm` from the clone; the shell VMs with the published
`wisp-test-kit`, the DOOM VMs with `--fb-from` and `--wad` pointing at local copies (the `wisp-fb`
release isn't published yet):

| VM | Profile as created | Result |
| --- | --- | --- |
| shell x86_64, sparc32, sparc64, aarch64 | pc / SS-5 OpenBIOS / sun4u / virt, `vga: serial0`, no disk | each: the prompt on `serial0`, `info` (Linux 7.3.4, the right arch), `poweroff` stopped the VM |
| `--doom --fps` sparc32 | SS-5, `vga: cg3`, the data disk on `scsi0` | `WISP-DATA ... mounted=1`, `fbdoom: fps`, QMP Esc/Enter x3 started E1M1 (screendump), Backspace stopped the VM |
| `--doom` x86_64 | pc, `kvm: 1`, `vga: std`, `ide0` | the same; `` ` `` turned the overlay on (69 FPS at the title) |
| `--doom --fps` aarch64 | virt, `vga: std` (qemu-server's PCI `VGA`, driven by `DRM_BOCHS`), `scsi0` on virtio-scsi, virtio keyboard in `args` | the same; qemu-server's `usb-kbd` next to it doesn't take the keys |
| `--doom` sparc64 | sun4u, `vga: std`, `ide0`, virtio keyboard in `args` | the same; `` ` `` turned the overlay on (13 FPS) |

The SS-5 VM's VNC socket answered `RFB 003.008` and `vncproxy` handed out a ticket, the path the web
UI's noVNC console takes; the console itself was not opened in a browser. `destroy` removed each VM,
its disk and its kernel copy; a second `create` on an existing VMID and actions on untagged VMs are
refused (unit tests).

The sun4u PS/2 keyboard and mouse in a `wisp-vm` VM were tested on 2026-11-25 in the same container,
built from the published packages (pve-qemu-kvm 11.1.3-4+wsh20, qemu-server 9.2.20+wsh9), with the
published `wisp-fb` release. `lab.py wisp-vm sparc64 --tier fb --start` created
`args: ... -prom-env 'ps2-mouse?=true'` with no virtio device, and the running QEMU got
`-prom-env ps2-mouse?=true`. On serial, framebuffer.py's own checks ran against the VM's `serial0`
and QMP sockets. `fbtest` reported 1280x800x32. `keytest` opened `event0` (`AT Translated Set 2
keyboard`) and received 30, 48, 28 and 1. `mousetest` opened `event1` (`ImExPS/2 Generic Explorer
Mouse`) and received X +10, Y +5, `BTN_LEFT` press and release and `BTN_RIGHT` press. The fallback was
tested with the firmware path pointed at a file without the option: the VM got
`-device virtio-keyboard-pci` and `wisp-vm` printed its note. The published firmware contains
`ps2-mouse?`; the firmware of pve-qemu-kvm 11.1.3-2+wsh16 doesn't. `--doom` on sun4u was not rerun
with the PS/2 devices, because fbDOOM reads the same evdev keyboard that `keytest` found.

## Games from the shell

Three additions to PID 1 make the games disk usable without a new kernel command line per game:

- **`wisp_after=shell`**: with `wisp=run` (or `wisp=test`), PID 1 starts the interactive shell when
  the program has ended, after its `WISP-RUN v=1 exit=...` line, instead of powering off. A data disk
  that can't be mounted leads to the shell as well. Without the option nothing changes: CI's batch
  runs, the timedemos and `doom.py --play` still power off.
- **`games`, `play <name>` and `run <program> [args]`** at the prompt. They mount the disk that
  `wisp_data=` names on `/data` the first time it is needed (`WISP-DATA` line as in run mode), or use
  it as `wisp=run` left it. `games` reads the disk's manifest, `games.txt`, which `games.py` writes:
  a line per game, `name TAB program TAB arguments TAB description` (`#` starts a comment), the
  program being `/data/<program>-<arch>`; entries without a program for the running architecture
  are left out. On the games disk six entries are fbDOOM's response files: `freedoom1`,
  `freedoom1-sound`, `freedoom1-demo` and the same for `freedoom2`, each `fbdoom @/data/<name>.rsp`;
  three more are wshdemo's, `wshdemo`, `wshdemo-sound` and `wshdemo-check`, with their arguments in
  the manifest ("The games disk").
  `play <name>` and `run` fork and exec the program with the kernel's environment, wait for it and
  print `  WISP-RUN v=1 exit=N signal=N ms=N` (as `wisp=run` does, indented like the shell's other
  check lines), then the prompt. A manifest rather than a list of `*.rsp` files keeps PID 1 out of
  the response files' meaning and leaves room for other programs (wshdemo now, the wsh games later, see the roadmap).
- **A shell on the framebuffer console.** When the kernel has a VT (`kernel-fb`) and the console is
  not on one (`console=ttyS0`, as everywhere here), PID 1 forks a second shell on `/dev/tty1`, the
  VT fbcon shows: a session of its own with the VT as its controlling terminal, so the screen and
  the machine's keyboard (noVNC, Moonlight, a local window) work as the serial line does. PID 1's own
  shell stays on the console, so the lab and CI (`run.py --shell`) see no change. PID 1 waits for
  the VT shell's first prompt (at most 5 s) before its own logo and prompt, so that a command typed at the
  serial prompt (`fbtest`) draws after it. `wisp_vt=0` leaves it out; with `console=tty0` there is
  only the one shell. The tier-1 and tier-2 kernels have no VT, and nothing changes there.

Handing the console to a game and back. fbDOOM takes the foreground VT's keyboard (`/dev/tty`, else
`/dev/tty0`: `KDSKBMODE K_MEDIUMRAW`, termios without `ICANON`, `ECHO`, `ISIG`) and draws on
`/dev/fb0` without telling fbcon. Before the fork the shell saves the VT's keyboard mode and termios
and its own termios; `play` also switches the VT to `KD_GRAPHICS`, so fbcon draws neither text nor
its blinking cursor into the game (`run` doesn't, for programs that write text to the VT). After
the program has ended, however it ended (fbDOOM only restores the keyboard when it quits through
its menu or Backspace, not when a timedemo ends or it crashes), the shell sets the saved keyboard
mode and termios again (`TCSETSF`, which drops keys the game left unread), sets `KD_TEXT` and
switches to another VT and back (`VT_ACTIVATE`, `VT_WAITACTIVE`): the switch makes fbcon clear the
screen, draw every cell again and load its palette, which a game on cg3 or TCX replaces with its
own. Leaving `KD_GRAPHICS` alone wasn't enough: fbcon drew the text again but left the game's last
frame around it (seen on the pc; the check below now fails on that). While PID 1's serial
shell runs a program, the VT shell is stopped (`SIGSTOP`, `SIGCONT` afterwards), so that it doesn't
read the keys meant for the game; a program started from the VT shell runs in that shell's session.
One program at a time: two games started from the two shells at once would share the screen.
On the SS-5 and sun4u, the VT shell's `read` returned `EINTR` after the stop and continue, which the
shell took for the end of input (a second prompt, and after 100 of them a power-off); it now reads
again, and `doom.py --shell` checks for one prompt line.

`doom.py --disk <games disk> --shell` checks all of it in one boot per display, with
`wisp=run wisp_after=shell wisp_data=/dev/sda wisp_run=/data/fbdoom-<arch> -- @/data/<game>-demo.rsp`:
the timedemo from the kernel command line (frame 70 in a screendump, the gametics, `WISP-RUN v=1
exit=0`), then the serial prompt and `info`; `games` (the demo listed) and `play <game>-demo` at the
prompt (frame 70 again, the gametics, `  WISP-RUN v=1 exit=0`, the prompt, and `info` still from
PID 1); then a screendump of the framebuffer console, which must show the prompt's bold green and
blue and no game frame (`<machine>-<display>-shell-shell.ppm`), `clear` typed with QMP `send-key` on the machine's
keyboard, after which those colours must be in the top text rows only (`-shell-clear.ppm`), and
`poweroff` on serial with QEMU's exit code 0.

Measured 2026-12-11 with Linux 7.3.4 and the published pve-qemu-kvm in the wisp image under TCG at
1x, `kernel-fb` built with this PID 1 and the games disk built by `games.py` from the same fbdoom
executables as in "Freedoom: Phase 2". Every `doom.py --shell` boot passed all of the checks above:

| Machine and display | Game | Timedemo from `wisp=run` (realtics, FPS) | `play <game>-demo` at the prompt | Boot to power-off |
| --- | --- | --- | --- | ---: |
| pc std | Phase 1 | 7,117 gametics, 949, 262.48 | 7,117 gametics, 939, 265.28 | 60.2 s |
| SS-5 cg3 | Phase 1 | 7,117 gametics, 1484, 167.85 | 7,117 gametics, 1467, 169.80 | 94.1 s |
| SS-5 tcx | Phase 2 | 2,664 gametics, 589, 158.30 | 2,664 gametics, 597, 156.18 | 43.8 s |
| sun4u std | Phase 2 | 2,664 gametics, 1487, 62.70 | 2,664 gametics, 1706, 54.65 | 99.6 s |

By hand on the pc and the SS-5 cg3 (`wisp=shell wisp_data=/dev/sda`, a script driving serial and
QMP): `play freedoom1` from the serial prompt reached the title (4x, 3x), Backspace on the machine's
keyboard quit it (`  WISP-RUN v=1 exit=0`) and the VT shell's prompt was back on the screen without
the game; then `play freedoom1-demo` typed on the machine's keyboard ran the timedemo on the screen,
its output and `  WISP-RUN v=1 exit=0` came out on the VT, the VT prompt came back and `clear` typed
there worked, so the keyboard was back in its text mode; `info` on serial still answered from PID 1.

wshdemo from the shell. `doom.py --shell --wshdemo` (CI's games step on the pc) also checks that
`games` lists `wshdemo-check` and plays it after the timedemo: the three parts' `CHECK ... PASS`
lines, a screendump of the frame it holds (every frame pixel filling its block, 16 colours or
more), `  WISP-RUN v=1 exit=0 signal=0` and the prompt; then the framebuffer console checks above,
which also find no wshdemo frame left. Measured 2026-12-12 with the same PID 1 (`kernel-fb` built
from this tree), the published pve-qemu-kvm in the wisp image under TCG, and the games disk of "The
games disk" (`936bed8d...`):

| Machine and display | Timedemo from `wisp=run` | `play freedoom1-demo` | `play wshdemo-check` | Boot to power-off |
| --- | --- | --- | --- | ---: |
| pc std | 7,117 gametics, 954 realtics, 261.11 FPS | 7,117, 889, 280.20 | cube, tunnel, plasma PASS; 17,617 colours on the screen | 61.7 s |
| SS-5 cg3 | 7,117, 1430, 174.19 | 7,117, 1452, 171.55 | PASS, PASS, PASS; 156 colours (8-bit, dithered) | 95.1 s |

The kernel command lines `wsh-lab wisp-vm` writes were booted the same way, with QEMU in the wisp
image rather than on a PVE node (`wisp_vm.vm_params()`'s `-append`, the games disk on the machine's
first disk): pc `--play wshdemo` (`wisp_run=/data/wshdemo-x86_64 -- -nosound`: the demo on the
screen, Esc on the machine's keyboard quit it with `exit=0`, the shell came up on serial and on the
VT, `games` listed all nine entries, `poweroff` with QEMU's exit code 0), pc `--doom` (the title at
4x, Backspace quit it, the shell) and SS-5 cg3 `--games` (the shell at once, `games`, the VT prompt).

Unchanged with this PID 1 (the same boots): the timedemos without `--shell` (pc Phase 1 with a disk
built by `doom.py`, 7,117 gametics; pc Phase 2, SS-5 cg3 Phase 1 and Phase 2 from the games disk,
2,664 and 7,117), `doom.py --play --check` on the pc (Backspace, `exit=0`, power-off),
`framebuffer.py` on the pc, SS-5 cg3 and tcx and sun4u (three times each: every pixel of the colour bars
and the Mandelbrot image with the VT shell running, keys 30, 48, 28, 1, the mouse events), `run.py`
batch and `--shell` on x86_64, sparc32 and sparc64, and the unit tests.

Size: PID 1 grew by 4,096 bytes on x86_64 (29,360 to 33,456, one more page), 5,744 on sparc32
(25,304 to 31,048), 5,688 on sparc64 (25,336 to 31,024), 4,096 on aarch64 (25,336 to 29,432) and
636 on i386 (29,392 to 30,028); `size-budget.json` has the new sizes (the kernels grow by the same
amount; `kernel-fb` on x86_64 stays at 2,106,368, a compressed image padded to 4 KiB).

## wshdemo on the framebuffer

wshdemo (`e2e/3dfx/demo`), the 3dfx demo and test tool, runs on the framebuffer tier without 3D
hardware: `e2e/3dfx/soft/soft.c` is a software renderer behind the demo's back-end interface
(`struct backend`) with what the demo uses of Glide (a 1/w depth buffer, perspective-correct
textures exact every 16 pixels, Gouraud colour times texture, point or bilinear sampling with one
mipmap level per triangle, wrap and clamp, linear fog, the three blend modes; integer per-pixel
loops, one copy per render state; `build-wisp.sh` builds it with fixed-point edge, row and
perspective steps, `-DSOFT_FIXED=1`), and `e2e/3dfx/soft/fbdev.c` shows its frames on `/dev/fb0`
(written, or stored into the mapped framebuffer on the cg3 and the Creator3D) at the largest integer
scale that fits, centred: a 6x7x6 colour cube with a 4x4 ordered dither on the
SS-5's 8-bit cg3 and tcx, 16- and 32-bit truecolour on bochs and virtio. The program's header is
the renderer's shim (`-DSOFT_HEADER='"demo.h"'`), so the games can use the same files later.
`e2e/3dfx/demo/plat_wisp.c` is the front end: keys from evdev and from the serial console (raw
while the demo runs), the music through OSS (`e2e/3dfx/audio/snd_oss.h`, little-endian samples,
swapped on sparc: without the OSS plugins `SETFMT` accepts `AFMT_S16_BE` on sun4u's AC97 and the
device then plays it as little-endian), or with `-player` from a forked process that blocks in
`write()`, so that slow frames don't interrupt it, `@file` arguments, `-scale N`, `-point`, `-headless` and
`-res 320x240` by default (64x48 to 640x480).

`e2e/3dfx/demo/build-wisp.sh ARCH OUTDIR` builds `wshdemo-<arch>` static against the kernel's
nolibc, as PID 1 is, in the wisp image, with the headers of `out/<arch>/sysroot.tar.xz` when
`build.sh` made them (else from the image's linux-source); `make 3dfx-demo-wisp` builds all four
into `build/wshdemo-wisp`. The x86_64 build runs `wshdemo -headless -check` on the build host.
`wshdemo.py` builds a squashfs data disk with the program and `wshdemo.rsp` and boots `kernel-fb`
with `wisp=run wisp_data=/dev/sda wisp_run=/data/wshdemo -- @/data/wshdemo.rsp`:

- `-check -hold 3`: the three parts' probes read back from the frame in memory (`CHECK ... PASS`),
  then a QMP screendump of the last check frame on the screen: every frame pixel must fill its
  scale x scale block, the frame needs 16 colours or more, and the `PROBE` lines are checked again
  on the screen (exactly on 32 bpp, within 8 more on 16 bpp, the dither cell's average within 24
  more on 8 bpp). The screendump waits a second: DRM's fbdev emulation copies to the scanout from a
  deferred worker. `--bench N` adds `-bench N` first.
- `--sound`: `-audiotest` with the machine's sound device recorded by QEMU's `wav` backend and
  checked by `e2e/audio/wavcheck.py` (one audio signature, every segment's frequency on both
  channels, no gaps).
- `--keys`: the demo from the cube, Space from the machine's keyboard (QMP `send-key`) to the
  tunnel, Space on the serial console to the plasma, Esc from the keyboard to quit, with a
  screendump of each part; with `--sound` the music is recorded too and must be loud for 3 s.

```sh
# in the wisp image with the repository at /src, after TIER_FB=1 ./build.sh sparc32 in e2e/wisp
cd /src/e2e/wisp
sh ../3dfx/demo/build-wisp.sh sparc32 out/wshdemo
python3 wshdemo.py --arch sparc32 --display cg3 --binary out/wshdemo/wshdemo-sparc32 --bench 200 --sound --keys
python3 wshdemo.py --arch sparc32 --display cg3 --binary out/wshdemo/wshdemo-sparc32 -- -res 400x300 -scale 2
```

Measured 2026-12-11 on the lab host, TCG, Linux 7.3.4, pve-qemu-kvm 11.1.3-4+wsh49, 320x240 at
3x unless noted, `-bench` frames/s (200 frames a part, 100 on sun4u), and the frame rate of the
session driven by keys (with the music playing):

| Machine | Display | `-check` on the screen | cube / tunnel / plasma, `-bench` | with music | `-audiotest` |
| --- | --- | --- | --- | --- | --- |
| pc | std, 32 bpp | 4/4 probes | 74.8 / 34.5 / 58.4 | 64.9 / 30.9 / 50.8 | signature 4.000 s |
| SS-5 | cg3, 8 bpp | 4/4 | 67.0 / 23.5 / 50.8 | 50.5 / 20.7 / 42.1 | 4.000 s (CS4231) |
| SS-5 | tcx, 8 bpp | 4/4 | 65.6 / 23.0 / 50.6 | 50.5 / 21.3 / 42.5 | 3.956 s |
| SS-5 | cg3, 400x300 at 2x | 4/4 | 54.7 / 18.8 / 42.2 | | |
| sun4u | std, 32 bpp | 4/4 | 27.6 / 13.2 / 23.2 | 23.0 / 12.5 / 19.8 | 4.000 s (AC97, swapped) |
| virt | bochs-display, 32 bpp | 4/4 | 73.8 / 37.2 / 56.4 | 67.1 / 33.6 / 50.0 | 4.000 s |

The music renders the same on the SS-5 as on x86 (music-test's render, seed 12345, 64 s at
22,050 Hz: FNV-1a `c88ecf90` of the little-endian samples on both). TCG on the lab host is much
faster than a real microSPARC, so these numbers say nothing about real machines.

wshdemo is on the games disk too (`games.py --wshdemo ARCH=PATH`, "The games disk"): `play wshdemo`,
`play wshdemo-sound` and `play wshdemo-check` from PID 1's shell, and `wsh-lab wisp-vm --play
wshdemo` in a PVE VM. The wsh games themselves are the next step (ROADMAP.md, "The wsh games on wisp
through a software renderer").

## Updating the size budget

In the wisp build environment, run `TIER_NET=1 TIER_FB=1 ./build.sh all` with tier 2 enabled (the
default). Each `out/<arch>/sizes` gives the kernel, tier-2 kernel, network kernel and init
sizes in bytes, plus `kernel_fb_bytes` on the four framebuffer architectures. Run
`python3 size_budget.py` from this directory to check all five architectures.
Growth above 5% fails the boot workflow. A reduction greater than 5% prints a notice.
After reviewing an intentional change, copy the new measured byte count for each affected
field into `size-budget.json` and rerun the check.

## Test mode: the wisp-test action

`wisp=test` on the kernel command line makes PID 1 run `/test` instead of the batch run: a program
that QEMU's `-initrd` adds as a second, uncompressed initramfs, which the kernel unpacks next to
the built-in one (`CONFIG_BLK_DEV_INITRD`, already set; the kernels are the same tier-1 kernels).
PID 1 prints the banner, starts `/test` with its own arguments (what follows `--` on the kernel
command line) and environment, waits for it (reaping anything else it leaves behind), prints one
line and powers off:

```
WISP-TEST v=1 exit=1 signal=0 ms=88
WISP-TEST v=1 exit=-1 signal=10 ms=72
```

`exit` is the exit code (`-1` when a signal killed it), `signal` the signal (sparc numbers:
`SIGBUS` is 10) and `ms` the time from `fork` to `waitpid`. If `/test` can't be started, a
`WISP-TEST-ERROR exec /test failed: errno N` line comes first (2: missing or dynamic, 8: a format
the kernel refuses) and `exit` is 127.

`.github/actions/wisp-test` is a GitHub Action built on it, for other projects' endianness and
alignment bugs: it builds a C program against nolibc for sparc32 (V8, `SS-5`), sparc64, x86_64 or aarch64,
packs it as `/test`, boots it under QEMU from Ubuntu's packages and passes or fails on the exit
status (its README has the inputs and the limits). It needs no kernel build: it downloads a kit
(`kit.sh`: the tier-1 and network kernels for each action architecture and the UAPI and nolibc
headers from `out/<arch>/sysroot.tar.xz`) from the `wisp-test-kit` release, which
`.github/workflows/wisp-test-action.yml` publishes when dispatched with `publish`. That workflow
also tests the action on pull requests that touch `e2e/wisp/` or the action, with the kit built in
the run: an endianness bug (`examples/endian.c`, exit code 1 on sparc) and an alignment bug
(`examples/align.c`, `SIGBUS` on sparc) that pass on x86_64, their fixes (`-DFIXED`) that pass
everywhere, the arguments on sparc (`tests/args.c`) and 64-bit division on all three
(`tests/div64.c`).

Measured 2026-11-22 on the lab host (load 8 to 10 on 14 threads) in a fresh `ubuntu:24.04`
container limited to 2 CPUs, with the action's script and a locally built kit: all 11 cases of the
self-test gave the result they should.

| case | want | result | QEMU start to exit s | whole script s |
| --- | --- | --- | --- | --- |
| endian bug sparc32 (first run: `apt-get install`) | fail | exit code 1 | 2.2 | 16.1 |
| endian bug x86_64 (installs `qemu-system-x86`) | pass | exit code 0 | 1.8 | 11.7 |
| endian fixed sparc32 | pass | exit code 0 | 2.3 | 3.0 |
| endian bug sparc64 | fail | exit code 1 | 2.4 | 3.1 |
| endian fixed sparc64 | pass | exit code 0 | 2.3 | 3.0 |
| align bug x86_64 | pass | exit code 0 | 1.6 | 2.3 |
| align bug sparc32 | fail | `SIGBUS` | 2.6 | 3.5 |
| align bug sparc64 | fail | `SIGBUS` | 2.3 | 3.0 |
| align fixed sparc32 | pass | exit code 0 | 2.3 | 3.0 |
| args sparc32 | pass | exit code 0 | 2.2 | 2.9 |
| args sparc64 | pass | exit code 0 | 2.6 | 3.3 |

Earlier passes took 1.4 to 3.7 s per boot (load 8 to 11) and 13 to 32 s for the first run. The
sparc cases also pass in `ubuntu:26.04` (QEMU 10.2.1, gcc 15) as in 24.04 (QEMU 8.2.2, gcc 13).
The kit's download (`kit-url`) was not tested, as the release doesn't exist yet.

64-bit division on sparc32: the action links `libgcc-sparc32.c` there, its own `__udivdi3`,
`__divdi3`, `__umoddi3`, `__moddi3`, `__udivmoddi4` and `__divmoddi4` (shift-subtract long
division, with the V8 `udiv` when both operands fit in 32 bits; division by zero traps with
`SIGFPE` as on the other two). Checked 2026-11-22 in `ubuntu:24.04` (2 CPUs) on the lab host
with the published kit: `tests/div64.c` (12 unsigned and signed cases: negative operands,
`INT64_MIN`, divisors above 32 bits) passes on sparc32, sparc64 and x86_64, 1.5 to 2.2 s per
boot, and the 11 other cases give their results as before.

Found on the way:

- A program built with nolibc on sparc needs the same `_start` fix as PID 1: the action renames
  nolibc's (`-D_start=wisp_nolibc_start`) and links its own (`start-sparc.c`).
- gcc reads a `uint32_t` through a misaligned pointer byte by byte on sparc by itself when it can
  see the misalignment (a pointer into an aligned array at a constant odd offset), so the
  alignment example hides the offset in a `volatile`; otherwise the bug doesn't show.
- The first CI run failed both x86_64 cases with `SIGILL` at the first number `printf` formatted:
  the `ubuntu-latest` runner (Ubuntu 26.04) installs the amd64v3 variant of the packages, and that
  gcc defaults to `-march=x86-64-v3` (`with-arch-64=x86-64-v3`), so the program had BMI2
  instructions (`shlx`) that QEMU's default `qemu64` CPU doesn't have. Reproduced in `ubuntu:26.04`
  with `APT::Architecture-Variants "amd64v3"`; the action now builds x86_64 with `-march=x86-64`
  (`-cpu max` in QEMU passed as well, but a fixed baseline doesn't depend on the runner).
- Ubuntu's 32-bit sparc libgcc and glibc (`lib32gcc-*-dev-sparc64-cross`,
  `libc6-dev-sparc-sparc64-cross`) are V8+ (`EM_SPARC32PLUS`, V9 instructions such as `bne %icc`
  and `return`), even with `-mcpu=v8`, and the sparc32 kernel refuses such a binary (`ENOEXEC`).
  So nolibc on sparc32 stays without libgcc; the action brings the 64-bit division helpers
  itself (`libgcc-sparc32.c`). A static glibc
  binary for sparc64 (`libc6-dev-sparc64-cross`) runs in the tier-1 kernel.

## A libc toolchain (uClibc-ng)

The toolchain in `e2e/wisp/toolchain/` targets static user programs on sparc32 (SPARC V8,
`SS-5`), x86_64 and aarch64. PID 1 uses the kernel's nolibc. Debian's packaged 32-bit SPARC glibc and
libgcc target V8+ even with `-mcpu=v8`. Linking against those libraries produces an
`EM_SPARC32PLUS` executable that wisp's sparc32 kernel rejects.

The Dockerfile pins Buildroot LTS 2025.02.20 and the SHA-256 published in
`buildroot-2025.02.20.tar.gz.sign`. The defconfigs use Buildroot's internal GCC and uClibc-ng.
This release's `package/uclibc/Config.in` enables uClibc-ng for `BR2_sparc`, `BR2_x86_64` and `BR2_aarch64`
and omits `BR2_sparc64`. For sparc64, the action README documents the packaged static glibc route.

From the repository root, build one SDK image at a time:

```sh
sh e2e/wisp/toolchain/build.sh sparc32 2025.02.20
sh e2e/wisp/toolchain/build.sh x86_64 2025.02.20
sh e2e/wisp/toolchain/build.sh aarch64 2025.02.20
```

`make sdk` packages the compiler and sysroot. The Dockerfile relocates them to
`/opt/wisp-toolchain/<arch>` and puts the compiler on the final image's `PATH`. To export the SDK
as a tarball, run `sh e2e/wisp/toolchain/build.sh <arch> --export DIR`. The manual
`publish-wisp-toolchain.yml` workflow builds and publishes a selected image to GHCR. By default it also uploads
`wisp-toolchain-<arch>.tar.xz` and its `.sha256` file to the GitHub `wisp-toolchain` release.
The wisp-test action downloads this SDK for `libc: uclibc` source builds without Docker.

Both static `hello` binaries printed `WISP-HELLO v=1 checksum=0xed3258f703d97351 status=ok`
under the published `wisp-test-kit` kernel 7.3.4. Each exited with code 0 and signal 0.

| Target | Machine | SDK image build time | Unstripped hello size | ELF |
| --- | --- | ---: | ---: | --- |
| sparc32 | SS-5 | 13 min 44 s | 84,484 bytes | 32-bit MSB SPARC (V8, `EM_SPARC`) |
| x86_64 | pc | 15 min 52 s | 51,544 bytes | 64-bit LSB x86-64 |

See [the hello smoke test](toolchain/hello/README.md) for the compile and boot commands.

## Build

```sh
docker build -f e2e/wisp/Dockerfile -t wsh-wisp .
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./build.sh all     # or x86_64 i386 sparc32 sparc64 aarch64
```

The image is Debian 13 with Debian's cross compilers (`gcc-sparc64-linux-gnu`, `gcc-i686-linux-gnu`, `gcc-aarch64-linux-gnu`),
`linux-source-7.3` from trixie-backports (nolibc supports sparc since 6.16; trixie itself has 6.12)
and the published `pve-qemu-kvm`. `build.sh` unpacks the kernel into `build/`, applies each
`linux-patches/*.patch` once (listed in `build/linux/.wisp-patches`; a `KSRC` tree is used as it
is) and per architecture:

1. installs the kernel's UAPI headers and the nolibc headers into a sysroot;
2. builds `init.c` with `-static -nostdlib -nostdinc -Os` (sparc32: `sparc64-linux-gnu-gcc -m32
   -mcpu=v8`, as the kernel's nolibc selftests do; i386 with `i686-linux-gnu-gcc`). The 32-bit sparc
   compiler has no libgcc, so `init.c` avoids 64-bit division and `__builtin_popcount`;
3. configures the kernel with `make tinyconfig` plus `config/common.config` (built-in uncompressed
   initramfs, ELF, printk, TTY, no SMP, no modules) and `config/<arch>.config` (serial driver and
   console; PCI and ACPI on the PC; PCI on sun4u for the EBus), and stops if `olddefconfig` dropped any
   line of the fragments;
4. builds the image (`bzImage` on x86, `arch/sparc/boot/image` on sparc, `Image` on arm64) with the initramfs linked in;
5. does steps 3 and 4 again for `kernel-t2` with `config/tier2/common.config` and
   `config/tier2/<arch>.config` on top (where fragments set the same option, the later one counts,
   and the check in step 3 checks the result). `TIER2=0` skips it.

Output in `out/<arch>/`: `kernel`, `kernel-t2`, `init`, `config`, `config-t2`, `sizes` and
`sysroot.tar.xz` (the headers `init` was built with, for the wisp-test kit). The tier-1
kernel is uniprocessor except on arm64; `kernel-t2` is SMP on x86, arm64 and sparc32 (see "Tier 2").

## Run

```sh
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./run.py --arch all --label tcg --repeat 2
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./run.py --arch sparc32 --machine SS-20 --machine LX
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./run.py --arch all --shell
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./run.py --arch all --tier2
docker run --rm -v "$PWD/e2e/wisp:/wisp" wsh-wisp ./run.py --arch sparc32 --machine SS-20 --shell --tier2
./run.py --arch all --qemu-dir /path/to/tci-build --label tci --timeout 900 --json results.jsonl
```

With `--tier2`, each machine boots `kernel-t2` once per tier-2 profile (see "Tier 2"; `tier2.py`
has the profiles, the QEMU arguments and the models): the table has the disk times (read, write
with `fsync`, read-back, in ms), the ARP time and the mean echo round trip, and the SMP loop and
wall times. The disk images go to a temporary directory (`--image-dir` to choose one) and are
removed after each run.

With `--shell`, each run drives the interactive shell instead (see "Interactive mode"; `shell.py`):
the table has the seconds to the first prompt and to QEMU's exit and the `bench` and `mandel` times,
and `--log-dir` keeps the whole console transcript.

`run.py` (Python standard library) starts QEMU with `-nodefaults -display none -serial stdio
-no-reboot -kernel out/<arch>/kernel`, timestamps each console line and kills QEMU at `--timeout`. One
JSON object per run on stdout (and appended to `--json`), a Markdown table on stderr at the end; exit
code 1 if any run failed. Per run: the host's load average at the start, the seconds from starting
QEMU to the kernel's `Linux version` line, to PID 1's banner, to the result line and to QEMU's exit,
PID 1's uptime and loop time, the CRC check, and QEMU's peak RSS and CPU time from `wait4`.
`--log-dir` keeps each run's console log with its timestamps. `--machine` overrides `-M`; given
more than once, each machine is booted in turn (for every `--arch`), and the table's `machine`
column shows the `-M` of each run.

Unit tests (parsing, the CRC model, the QEMU command line, the shell transcript checks, the
Mandelbrot model against `tests/mandel.txt` and the tier-2 profiles, line checks and image
checks): `python3 -m unittest discover -s e2e/wisp/tests`.
With a C compiler on the host, `tests/test_shell.py` also builds `init.c` against the host's C
library (it is written to build with both nolibc and glibc) and runs it outside PID 1: the batch
line with `loops=64`, the shell script, the Mandelbrot rows against `tests/mandel.txt`, line
editing and errors, and (`tests/test_tier2.py`) the disk check on image files (a name with a `/` is
a path) and the SMP check on the host's CPUs. The network check needs a NIC and root, so it is
checked under QEMU only.

### A TCI build

`qemu-tci.sh <qemu source> <build dir> [targets]` configures and builds QEMU with
`--enable-tcg-interpreter` for the five targets inside the wisp image (pve-qemu's `qemu` tree with its
`debian/patches` applied, or upstream QEMU 11.1). `MODE=tcg` builds the same tree without the
interpreter, for a comparison where only the backend differs. Point `run.py --qemu-dir` at the build
directory and pass `--firmware /usr/share/kvm` (the image sets `WISP_FIRMWARE` to it) so it finds
OpenBIOS and SeaBIOS.

## CI

`.github/workflows/wisp-boot.yml` boots all five architectures, then sparc32 on the other seven
machines (`SS-20`, `SS-10`, `SS-4`, `SPARCClassic`, `SPARCbook`, `LX`, `Voyager`), on a
GitHub-hosted runner (TCG) and fails when any run fails. It runs on every pull request (no `paths`
filter, so its `wisp-boot-required` check always reports; a `changes` job skips the boot when the pull
request touches neither `e2e/wisp/`, `submodules/pve-qemu.patch` nor the pve-qemu pin), on pushes to
main that change `e2e/wisp/` and by hand. After the batch runs, `run.py --arch all --shell` boots
the five architectures once more and drives the interactive shell (about 2 to 3 s each), and
`--shell --reboot` the five architectures once more with `reboot` at the end (on sparc64 the
restart goes through the firmware: openbios-sparc64 patch 0030, in the published package since
11.1.3-4+wsh3). Then tier 2: `run.py --tier2` on the five architectures and the seven other sparc32 machines (24 boots: every
disk controller, every NIC, 2 and 4 CPUs on the PC, virt, the SS-10 and the SS-20), and `--shell
--tier2` on the five architectures.

- Which QEMU: a pull request that changes `submodules/pve-qemu.patch`, the pve-qemu pin,
  `qemu-tci.sh` or the workflow gets QEMU built from its own tree: pve-qemu with `pve-qemu.patch`, its
  `qemu` submodule and `debian/patches/series` applied with `quilt push -a --fuzz=0` (what
  dpkg-source does), then `MODE=tcg ./qemu-tci.sh` for the five targets, and `run.py --qemu-dir`. The
  firmware stays the published package's. Every other run boots the published `pve-qemu-kvm` in the
  image. No workflow builds a pve-qemu-kvm package on a pull request, so the five binaries are built
  here instead of the whole package. Before aarch64, with 4 jobs on the lab host that took 4 minutes, the kernels 7
  (14 since tier 2 added `kernel-t2`).
- The machines: the LX and the Voyager boot only with OpenBIOS patch 0027, which the published
  package has since 11.1.3-3+wsh9. Since the firmware is the published package's in both modes, a
  pull request's QEMU binaries boot them with the fixed OpenBIOS as well. On the lab host, all 15
  boots of the step (4 architectures, 7 more sparc32 machines, 4 shells) took 36 s with QEMU built
  from the tree and passed in both modes; each boot is 1.3 to 3.2 s to power-off.
- The kernels (`out/`, both tiers) are cached, keyed on the files that make them: `Dockerfile`,
  `build.sh`, `init.c` and `config/` (with `config/tier2/`). A change to `run.py`, `tier2.py`, the
  tests or the docs reuses them.
- `.github/workflows/wisp-test-action.yml` tests the wisp-test action (see "Test mode") with tier-1
  kernels from the same cache, restored only; on a miss it builds the four it needs itself.
- Before the first aarch64 SDK publication, a separate CI job builds and caches the SDK image
  for the HTTP service and fbDOOM. After publication, the boot job uses the image from GHCR.
- wshdemo on the framebuffer (see "wshdemo on the framebuffer"): `build-wisp.sh` for x86_64 and
  sparc32 against the cached kernels' headers, then `wshdemo.py --sound` on the pc and the SS-5
  (cg3): `-check` with the screendump and `-audiotest`, 32 s for both on the lab host. The step
  also runs when a pull request changes `e2e/3dfx/demo/`, `e2e/3dfx/soft/` or
  `e2e/3dfx/audio/snd_oss.h`.
- The games disk's shell (see "Games from the shell"): `games.py` with the pc's fbdoom and wshdemo
  from the two steps before, then `doom.py --shell --wshdemo` on the pc, about a minute.
- The unit tests run first. The job summary has `run.py`'s tables. The artifact `wisp-boot-<pr|published>`
  has `results.jsonl` and the console logs.

## Results

### aarch64 on virt

Measured 2026-11-23 with Linux 7.3.4 and the published `pve-qemu-kvm` 11.1.3-4+wsh12
under TCG on the shared lab host. QEMU boots the uncompressed arm64 `Image` directly.
Its device tree describes the PL011 UART, interrupt controller, architectural timer and PSCI.
Linux uses PSCI for reset and power-off. The median time to the prompt across ten boots
per CPU model was 0.520 s with `cortex-a57` and 0.642 s with `max`, so wisp uses the A57.
PID 1 is 25,336 bytes with its ELF segments aligned to the kernel's 4 KiB pages.

| Kernel | Bytes | Boot to shell prompt | Checks on virt |
| --- | ---: | ---: | --- |
| `kernel` | 3,063,816 | 1.062 s | 4,096 rounds, CRC `0x35a46014`, shell and reboot passed. Batch powered off in 1.78 s. |
| `kernel-t2` | 4,128,776 | 2.092 s | Both raw disks passed host verification. All eight echoes returned (mean RTT 836 µs). Two and four pinned CPUs each returned the reference CRC. |
| `kernel-net` | 4,601,864 | 0.828 s | The uClibc-ng HTTP service listened after 0.676 s with DHCP. Both requests returned HTTP 200 with counters 1 and 2, then `/quit` returned `bye` and the service exited 0. |
| `kernel-fb` | 4,921,352 | 0.917 s | Bochs PCI, 1280×800×32. All pixels in both screendumps matched, Mandelbrot sum 11,378,479. The virtio keyboard delivered 30, 48, 28, 1. AC97 measured 440.005 Hz for 1,000 ms on both channels. |

Times in the table are individual shell runs. Tier 2 had both disks, a NIC and two CPUs.
The network shell used DHCP and the framebuffer shell had its display and keyboard attached.

The uClibc-ng fbDOOM executable mounted its squashfs disk on virtio-scsi.
At 1× scaling, DEMO1 completed 7,117 gametics and exited cleanly in both runs.
Without sound it reported 827 realtics (301.20 FPS), with 0.86 s to game start and
26.49 s to power-off. With sound it reported 962 realtics (258.93 FPS), with 1.06 s
to game start and 30.42 s to power-off. The WAV contained four effect bursts in 26.36 s.
CI runs the sound-enabled demo once.

The format-2 kit passed the action's fixed endian example with nolibc. With the relocated
aarch64 SDK it passed the hello checksum (`0xed3258f703d97351`) and the forwarded HTTP check.

### Earlier architecture measurements

Measured 2026-11-21 on the lab host (14 threads, shared with other jobs; 1-minute load average 4.2
to 5.7 during the runs), kernel 7.3.4, loop of 4096 rounds, one guest at a time, two passes (values
are pass 1 / pass 2). Seconds are wall time from starting QEMU. "tcg" is the published
`pve-qemu-kvm` 11.1.3-3+wsh6; "tcg-tree" and "tci" are built from the same patched pve-qemu tree,
with and without `--enable-tcg-interpreter`. All 24 runs passed (result line, CRC, power-off).

| arch (machine) | QEMU | load | to kernel s | to PID 1 s | to power-off s | loop ms | peak RSS MiB |
| --- | --- | --- | --- | --- | --- | --- | --- |
| x86_64 (pc) | tcg | 5.7 / 5.5 | 0.8 / 0.8 | 1.4 / 1.6 | 1.8 / 2.0 | 372 / 400 | 112 / 112 |
| x86_64 (pc) | tci | 5.4 / 5.7 | 12.9 / 14.1 | 15.2 / 16.7 | 23.0 / 24.9 | 7783 / 8192 | 74 / 73 |
| i386 (pc) | tcg | 5.7 / 5.5 | 0.6 / 0.9 | 1.2 / 1.5 | 1.6 / 2.0 | 373 / 406 | 106 / 106 |
| i386 (pc) | tci | 5.0 / 5.6 | 12.1 / 12.6 | 14.4 / 14.8 | 22.1 / 22.9 | 7724 / 7986 | 64 / 64 |
| sparc32 (SS-5) | tcg | 5.5 / 5.5 | 1.4 / 1.7 | 2.4 / 2.7 | 2.8 / 3.2 | 352 / 392 | 187 / 186 |
| sparc32 (SS-5) | tcg-tree | 5.5 / 5.6 | 1.5 / 1.6 | 2.4 / 2.6 | 2.8 / 3.0 | 378 / 382 | 182 / 181 |
| sparc32 (SS-5) | tci | 4.8 / 5.0 | 14.5 / 13.7 | 18.8 / 17.7 | 25.7 / 24.0 | 6846 / 6282 | 180 / 180 |
| sparc32 (SS-20) | tcg | 5.5 / 5.6 | 1.4 / 1.7 | 2.4 / 2.8 | 2.8 / 3.2 | 369 / 374 | 187 / 186 |
| sparc32 (SS-20) | tci | 5.2 / 4.2 | 15.2 / 13.0 | 20.2 / 17.0 | 27.5 / 23.4 | 7224 / 6312 | 181 / 181 |
| sparc64 (sun4u) | tcg | 5.5 / 5.6 | 1.0 / 1.1 | 2.1 / 2.5 | 2.5 / 2.9 | 366 / 401 | 96 / 93 |
| sparc64 (sun4u) | tcg-tree | 5.4 / 5.7 | 1.0 / 1.3 | 2.2 / 2.5 | 2.6 / 2.9 | 359 / 384 | 89 / 90 |
| sparc64 (sun4u) | tci | 4.8 / 4.7 | 9.2 / 8.5 | 19.2 / 16.7 | 26.1 / 23.0 | 6779 / 6196 | 88 / 88 |

- The compute loop is 15 to 21 times slower under TCI (x86 about 20x, sparc 15 to 20x); a whole
  boot to power-off 7 to 14 times.
- Much of a TCI boot comes before the kernel's first line: SeaBIOS plus the bzImage's XZ
  decompression take 12 to 14 s (0.6 to 0.9 s under TCG), OpenBIOS loading the ELF 9 to 15 s.
  From the kernel's first line to power-off is 10 to 17 s, of which the loop is 6 to 8.
- On sparc the published package and the same-tree TCG build are equal within the noise, so the
  TCG/TCI difference there is the backend alone (x86 has no same-tree TCG build in the table).
- Peak RSS is lower under TCI on x86 (64-74 against 106-112 MiB); on sparc it is about the same
  (sparc32 180-187 MiB with `-m 128`, sparc64 88-96 MiB with `-m 256`).
- `SS-10` (TCG) passes as well (2.7 s to power-off). `-M LX` passes with OpenBIOS patch 0027 (see
  "The LX and the Voyager" below); with the published 11.1.3-3+wsh6 it stopped at the console switch.
  All eight sparc32 machines (`SS-5`, `SS-20`, `SS-10`, `SS-4`, `SPARCClassic`, `SPARCbook`, `LX`,
  `Voyager`) pass with 11.1.3-3+wsh9 in 2.4 to 3.2 s to power-off, batch and shell, with the
  package's QEMU and with QEMU built from the same tree; CI boots all of them.

### Tier 2

Measured 2026-11-21 on the lab host (1-minute load average 1.3 to 4.0), TCG, one guest at a time,
one pass per QEMU: "tree" is QEMU built from main's patched tree as CI builds it (`MODE=tcg
./qemu-tci.sh`), "published" the published `pve-qemu-kvm` 11.1.3-3+wsh9; values are tree /
published. Disk times are ms to read 4 MiB, to write 1 MiB with `fsync`, and to read the 1 MiB back
from the device; ARP is ms until slirp's reply, RTT the mean of 8 echoes of 1,442-byte frames. All
21 batch boots and all 11 shell boots passed in both modes, as did tier 1 (batch and shell on all
eleven machines). A cold build of all eight kernels took 14 min with 4 jobs.

| arch (machine) | profile | disk read/write/verify ms | ARP ms | RTT us | SMP loop / wall ms | to power-off s |
| --- | --- | --- | --- | --- | --- | --- |
| x86_64 (pc) | IDE, virtio-blk, e1000 | sda 45/27/17 / 44/45/20, vda 38/18/11 / 38/19/12 | 1007 / 1009 | 194 / 255 | - | 3.5 / 3.6 |
| x86_64 (pc) | virtio-net | - | 17 / 20 | 362 / 363 | - | 2.1 / 2.2 |
| x86_64 (pc) | 2, 4 CPUs | - | - | - | 2 x 374 / 389, 4 x 377 / 389 (tree) | 2.5-2.6 |
| i386 (pc) | IDE, virtio-blk, e1000 | sda 59/41/21 / 63/38/21, vda 51/23/17 / 52/48/19 | 1009 / 1009 | 242 / 221 | - | 3.5 / 3.7 |
| i386 (pc) | virtio-net | - | 28 / 19 | 361 / 368 | - | 2.0 / 2.1 |
| i386 (pc) | 2, 4 CPUs | - | - | - | 2 x 334 / 349, 4 x 334 / 347 (tree) | 2.4-2.6 |
| sparc32 (SS-5) | ESP, lance | 128/70/110 / 121/65/101 | 22 / 23 | 321 / 344 | - | 3.3 / 3.3 |
| sparc32 (SS-20) | ESP, lance | 75/51/66 / 73/48/70 | 21 / 22 | 298 / 266 | - | 3.1 / 3.0 |
| sparc32 (SS-20) | 2, 4 CPUs | - | - | - | 2 x 346 / 384, 4 x 358 / 388 (tree) | 3.2-3.4 |
| sparc32 (SS-10) | ESP, lance | 69/44/66 / 72/49/69 | 22 / 20 | 271 / 299 | - | 3.0 / 3.0 |
| sparc32 (SS-10) | 2, 4 CPUs | - | - | - | 2 x 345 / 380, 4 x 343 / 373 (tree) | 3.2-3.4 |
| sparc32 (SS-4) | ESP, lance | 120/68/103 / 122/68/101 | 23 / 20 | 314 / 314 | - | 3.1 / 3.2 |
| sparc32 (SPARCClassic) | ESP, lance | 72/52/46 / 72/52/40 | 22 / 21 | 364 / 313 | - | 3.1 / 3.1 |
| sparc32 (SPARCbook) | ESP, lance | 74/51/41 / 74/53/41 | 23 / 25 | 303 / 394 | - | 3.1 / 3.1 |
| sparc32 (LX) | ESP, lance | 78/50/39 / 70/48/42 | 20 / 23 | 288 / 271 | - | 3.0 / 3.1 |
| sparc32 (Voyager) | ESP, lance | 119/70/112 / 127/69/107 | 21 / 21 | 271 / 376 | - | 3.1 / 3.3 |
| sparc64 (sun4u) | cmd646, virtio-blk, hme | sda 56/33/16 / 57/35/14, vda 63/42/14 / 46/22/12 | 14 / 13 | 460 / 465 | - | 3.3 / 3.3 |

- SMP runs in parallel on both: the wall time of 2 or 4 loops is about one loop plus 10 to 40 ms
  (MTTCG; the published package gives the same, 2 x 339 / 374 and 4 x 366 / 397 ms on the SS-20).
- The e1000 answers its first frames only after about 1 s (its link comes up late; the first 4 ARP
  requests go unanswered, the fifth is answered); every other NIC within 13 to 34 ms.
- The SS-5, SS-4 and Voyager read about 1.6 times slower than the other sun4m machines with the
  same ESP; not investigated.
- A tier-2 boot of a sparc32 machine is 3.0 to 3.5 s to power-off, 0.2 to 0.6 s more than tier 1;
  without `esp_scsi.esp_bus_reset_settle=0` it was 3 s more.

### The LX and the Voyager

With the published 11.1.3-3+wsh6, `-M LX` stopped the kernel right after it switched to the zs
console: `qemu: fatal: Trap 0x07 (Unaligned Memory Access) while interrupts disabled` at
`tsetup_patch2` (three of three runs, also with `-m 64`); `-M Voyager` stopped the same way with
`Trap 0x02`. The PC was only where the damage ended. OpenBIOS gives every machine ID from 32 to 63
the SS-5's SBus devices, including the APC (`power-management` at `0x6a000000`), and Linux's
`apc` driver makes `apc_swift_idle()` the idle routine. QEMU has no APC there on the LX (a real
LX has none) or the Voyager, so the first idle (right after the console switch) read its register
with a data access error (trap 0x29 at `apc_swift_idle`). The load has no exception table entry,
and `do_sparc_fault()` dereferences the NULL that `search_exception_tables()` returns: each nested
fault takes a stack frame until the kernel stack has run down through the kernel's own text,
`do_sparc_fault` and `trap_setup` included, and QEMU stops in the overwritten trap entry code.
OpenBIOS patch 0027 (`openbios/patches/`) makes the APC node only on the machines that have the
chip there (SS-5, SS-4, SPARCClassic, SPARCbook). The published `pve-qemu-kvm` carries it since
11.1.3-3+wsh9: with that package, wisp boots on the LX and the Voyager, batch and shell; with
11.1.3-3+wsh8 both still stop as above (`Trap 0x07` on the LX, `Trap 0x02` on the Voyager). With an
older package, pass a patched `openbios-sparc32` with `--firmware` (QEMU's `-L`).

OpenBIOS patch 0029 leaves out the SS-5's CS4231 node (`0x6c000000`) where QEMU has no codec: on
the Voyager, the LX, the SPARCClassic and the SPARCbook (NetBSD 9.3 panicked on it on the LX;
`submodules/SPARC.md`, "SPARCstation LX with its own PROM"). wisp's kernels have no sound driver and
never saw the node. With OpenBIOS 0001-0029 given with `--firmware` and QEMU built from the pve-qemu
tree, all eight sparc32 machines passed batch, `--shell`, `--tier2` and `--shell --tier2` on the lab
host (36 boots, 2026-11-21).

## Not done

- Tier 2 has no file system, no IP stack, no CD-ROM and no SCSI on sun4u or the PC (LSI, ESP on
  PCI); SMP is not tested on sun4u (QEMU has one CPU there) or on sun4m machines other than the
  SS-10 and the SS-20.
- Not in the table: the six other sparc32 machines (pass under TCG and boot in CI, see above) and
  the Sun PROMs (`ss5.bin` and the SS-20 PROM boot from a disk, not from `-kernel`).
- CI boots the published package or a pull request's QEMU binaries (see "CI"); a pull request that
  changes `openbios/**` is not checked with its own firmware, and TCI is not run in CI.

## Browser SPARC: wisp in a WebAssembly QEMU

The docs site's Browser SPARC page (`/browser-sparc/`, guide "Browser SPARC") runs this kernel's
interactive mode in the browser: `qemu-system-sparc -M SS-5 -m 128` built for WebAssembly, OpenBIOS,
and `console=ttyS0 wisp=shell` with the serial console in an xterm.js terminal; `?arch=sparc64`,
`x86_64` and `aarch64` run the other three machines of the table above the same way (sun4u with
OpenBIOS, pc with SeaBIOS, virt with no firmware; `docs/public/browser-sparc/machines.json` has
their options). `?mode=fb` (SS-5, sun4u, pc) runs the framebuffer kernel with its second shell on a
canvas, and `?mode=doom` (sun4u, pc) fbDOOM from a games disk, at about a frame a second on pc and
less on sun4u. `web/Dockerfile` builds it, from Debian packages plus fbDOOM and Freedoom by pinned
SHA-256:

- QEMU 11.1.3 from Debian's source package (`apt-get source qemu`, the release tarball without
  Debian's patches) plus pve-qemu's `wsh/` patches from `submodules/pve-qemu.patch`: they apply
  to upstream with no fuzz. pve-qemu's Proxmox Backup additions need libraries that aren't built for
  Emscripten, so it is not the package's tree. Configured as QEMU's CI wasm64 jobs (`--static
  --cpu=wasm64 --disable-tools --enable-tcg-interpreter`) for `sparc-softmmu`, `sparc64-softmmu`,
  `x86_64-softmmu` and `aarch64-softmmu` in one tree, one WebAssembly module each, without optional
  features.
- Emscripten 6.0.5 from Debian sid (QEMU's CI uses emsdk 4.0.10; trixie's 3.1.69 is older than
  QEMU's wasm64 support was written against). Two differences from the emsdk build: Emscripten 6 no
  longer defines `EMSCRIPTEN`, which QEMU tests (passed in `EMCC_CFLAGS`), and Debian's `+ds` tarball
  has no Python wheels, firmware or device trees (meson, pycotap and qemu.qmp from Debian packages,
  `--disable-install-blobs`, device trees compiled with `dtc`).
- zlib, libffi 3.5.2, pcre2, pixman, glib 2.84 and libfdt (for the Arm virt machine) built with
  `emcc` from Debian source packages
  (`web/scripts/build-deps.sh`, as the emsdk image builds them from upstream tarballs; pcre2 is built
  separately where the emsdk image lets glib's meson fetch it).
- This kernel (tier 1, `TIER2=0 ./build.sh sparc32 sparc64 x86_64 aarch64`), OpenBIOS and SeaBIOS
  from the published `pve-qemu-kvm`, and xterm.js from Debian's `libjs-xterm`.
- A snapshot per machine: `web/scripts/make-snapshot.py` boots it on a native QEMU built from the
  same tree, waits for the prompt and migrates it to a file; the page starts with
  `-incoming file:...` and has a running prompt in about a second, where a boot from the SS-5's
  OpenBIOS takes 162-167 s in Chromium (the guide has every machine's numbers).

Measured in Chromium: `bench` takes 31-47 s of wall time, against 0.37 s under TCG in the published
package; `mandel`'s 20 rows match `tests/mandel.txt`. The guest's clock keeps to the wall clock since
`web/patches/slavio-timer-missed-ticks.patch` (before it, lost timer ticks put it about 3 times
behind; the guide, "How fast"). The page's console is a character device registered in Emscripten's file system
that QEMU opens with `-chardev pipe`; COOP/COEP come from a small service worker of the page's own,
since GitHub Pages can't send headers. Details: the guide.
