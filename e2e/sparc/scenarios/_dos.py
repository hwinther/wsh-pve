"""Helpers for DOS guests on x86: the console is the VGA text screen (lab.Machine.vga_screen(), exact) and
the keyboard is QMP send-key (US layout). Shared by the DOS install, first-boot, check and memory
scenarios. Works for a PVE VM (attach mode, no serial port) and for a QEMU of the lab's own
(qemu_args() below, for CI and for trying things without PVE).
"""
import os
import re
import time

import lab

# C:\>, A:\>, C:\DOS> on the line the cursor is on; DOS 3.x's default prompt (without $P) is A> or C>
PROMPT = r"^[A-Z](?::\\[^>\n]*)?>$"

# How DOS's BIOS keyboard buffer (15 keys) wants to be fed: a key held 50 ms, then a pause. The guest
# reads the buffer from its idle loop, so under TCG and while it is busy with the disk a faster rate
# loses keys.
HOLD_MS, DELAY_S = 50, 0.06


def qemu_args(v, out):
    """A PC as the DOS targets' PVE profile builds it (targets_dos.X86_DOS), for the lab's own QEMU:
    FLOPPY (A:), DISK (C:, raw; created with DISK_MB MiB if missing), DISK2 (D:), CDROM (an ISO on the
    secondary master, as PVE's ide2), VGA, MEM, CPU, ACCEL (tcg), OPTION_ROMS (comma-separated files
    for -option-rom), TABLET (1: a USB tablet on a PIIX3 UHCI controller, as qemu-server's `tablet: 1`
    gives a pc machine), AUDIO0 (AC97 or intel-hda: qemu-server's `audio0: device=<it>,driver=wav`,
    audio0_args(), recorded into <out>/audio.wav), EXTRA (more arguments). Without FLOPPY but with SWAPS
    the floppy drive starts empty (the scenario inserts the media), unless EXTRA already has one."""
    args = [v.get("QEMU", "qemu-system-x86_64"), "-machine", f"pc,accel={v.get('ACCEL', 'tcg')}",
            "-cpu", v.get("CPU", "pentium"), "-m", str(v.get("MEM", "32")), "-vga", v.get("VGA", "std"),
            "-nodefaults", "-boot", f"order={v.get('BOOT', 'ac')}", "-net", "none"]
    if v.get("FLOPPY"):
        args += ["-drive", f"if=floppy,index=0,format=raw,readonly=on,file={v['FLOPPY']}"]
    elif v.get("SWAPS") and "if=floppy" not in v.get("EXTRA", ""):
        args += ["-drive", "if=floppy,index=0"]
    if v.get("DISK"):
        disk = v["DISK"]
        if not os.path.exists(disk):
            with open(disk, "wb") as f:
                f.truncate(int(v.get("DISK_MB", "512")) << 20)
        args += ["-drive", f"if=ide,index=0,format=raw,file={disk}"]
    if v.get("DISK2"):
        args += ["-drive", f"if=ide,index=1,format=raw,file={v['DISK2']}"]
    if v.get("CDROM"):
        args += ["-drive", f"if=ide,index=2,media=cdrom,readonly=on,file={v['CDROM']}"]
    if v.get("TABLET", "0") not in ("", "0"):
        args += ["-device", "piix3-usb-uhci,id=uhci", "-device", "usb-tablet,id=tablet,bus=uhci.0,port=1"]
    if v.get("AUDIO0"):
        args += audio0_args(v["AUDIO0"], os.path.join(out, "audio.wav"))
    for rom in filter(None, v.get("OPTION_ROMS", "").split(",")):
        args += ["-option-rom", rom]
    return args + v.get("EXTRA", "").split()


# qemu-server's audio0 devices for x86, and where it puts them on a pc machine (PVE/QemuServer/PCI.pm):
# behind the second of the two PCI bridges it always adds (pci.1 at 00:1e, pci.2 at 00:1f), slot 0x0c
AUDIO0_DEVICES = ("AC97", "intel-hda")


def audio0_args(device, wav):
    """The QEMU arguments of qemu-server's `audio0: device=<device>,driver=wav` on machine pc, for the
    lab's own QEMU: its two PCI bridges, the device at pci.2 slot 0x0c (intel-hda with its two codecs,
    hda-micro at cad 0 and hda-duplex at cad 1, as qemu-server adds them) and a wav audiodev writing to
    `wav`. The guest sees the device behind a bridge (bus 2), as on PVE."""
    if device not in AUDIO0_DEVICES:
        raise ValueError(f"AUDIO0={device!r}: one of {', '.join(AUDIO0_DEVICES)}")
    a = "wav-backend0"
    args = ["-device", "pci-bridge,id=pci.1,chassis_nr=1,bus=pci.0,addr=0x1e",
            "-device", "pci-bridge,id=pci.2,chassis_nr=2,bus=pci.0,addr=0x1f"]
    if device == "AC97":
        args += ["-device", f"AC97,id=audiodev0,bus=pci.2,addr=0xc,audiodev={a}"]
    else:
        args += ["-device", f"{device},id=audiodev0,bus=pci.2,addr=0xc",
                 "-device", f"hda-micro,id=audiodev0-codec0,bus=audiodev0.0,cad=0,audiodev={a}",
                 "-device", f"hda-duplex,id=audiodev0-codec1,bus=audiodev0.0,cad=1,audiodev={a}"]
    return args + ["-audiodev", f"wav,id={a},path={wav.replace(',', ',,')}"]


def swaps(v):
    """SWAPS ("floppy0=vol floppy0=vol ..."): the media the scenario inserts itself, in order."""
    return [tuple(x.split("=", 1)) for x in v.get("SWAPS", "").split()]


def key(m, *names):
    """Press keys one after another (qcodes: ret, esc, f3, up, ...); "ctrl-z" style chords too."""
    for name in names:
        m.fb_key(*name.split("-")) if "-" in name and len(name) > 1 else m.fb_key(name)
        time.sleep(0.2)


def type_text(m, text):
    """Type text; a newline is Enter."""
    m.fb_type(text, hold=HOLD_MS, delay=DELAY_S)


def at_prompt(m, timeout=120):
    """Wait for a DOS prompt on the cursor's line; returns the screen."""
    return m.vga_expect(PROMPT, timeout=timeout, tail=1)


def run(m, command, timeout=120, prompt=PROMPT):
    """Type a command at the prompt, wait for the next prompt, return the lines it printed (what is
    still on the screen: up to 23 lines; longer output belongs in a file). `prompt`: the regex of the
    prompt that follows (DOS's by default; DEBUG's `-`, for one)."""
    # Type the command, wait until it is on the screen, and only then press Enter: the screen before
    # Enter is never the screen after it, also when a command prints exactly what the previous one did
    # (the same TYPE twice on a full, scrolled screen ends on the same screen and cursor).
    type_text(m, command)
    tail = command[-20:]
    end = time.time() + 15
    def typed(s):  # a long command wraps: the line above the cursor's is full and continues on it
        return s.text_mode and (s.line(s.cursor[1] - 1) + s.cursor_line()).endswith(tail)

    before = m.vga_screen()
    while not typed(before) and time.time() < end:
        time.sleep(0.2)
        before = m.vga_screen()
    type_text(m, "\n")
    end = time.time() + timeout
    while True:
        time.sleep(0.5)
        s = m.vga_screen()
        if s.text_mode and re.search(prompt, s.cursor_line(), re.M) and (
                s.text != before.text or s.cursor != before.cursor):
            row = s.cursor[1]
            # the command's own line: the last line that ends with what was typed
            lines = [x.rstrip() for x in s.lines[:row]]
            idx = max((i for i, x in enumerate(lines) if x.endswith(command)), default=-1)
            return "\n".join(lines[idx + 1:])
        m._check_alive()
        if time.time() > end:
            raise lab.Timeout(f"{command!r}: no prompt within {timeout}s (cursor {s.cursor}, {s.cols}x{s.rows}, "
                              f"mode {s.mode}); screen:\n{s.text if s.text_mode else '-'}")


def write_file(m, path, lines):
    """Create a text file line by line with `ECHO line>>file`, one command per line, each typed at the
    prompt. Not COPY CON: it flushes the keyboard buffer when it starts reading, and lines typed while
    it was still opening the file were lost (CONFIG.SYS without its first line). Lines must be ASCII
    the US keyboard can type, without < > |, and no longer than about 100 characters."""
    for n, line in enumerate(lines):
        if re.search(r"[<>|]", line) or not line.strip() or line.strip().upper() in ("ON", "OFF"):
            raise ValueError(f"can't ECHO {line!r} into a file")
        run(m, f"ECHO {line}{'>' if n == 0 else '>>'}{path}")
    out = run(m, f"TYPE {path}")
    got = [x.rstrip() for x in out.splitlines()]
    want = [x.rstrip() for x in lines]
    if got[-len(want):] == want or "".join(got).replace(" ", "") == "".join(want).replace(" ", ""):
        return
    if readback_scrolled(got, want):
        # longer than the screen (the marker of a target with many media): the screen holds the
        # file's end, and DIR must give the size ECHO wrote (each line and CR LF)
        size = sum(len(x) + 2 for x in lines)
        listing = run(m, f"DIR {path}").replace(",", "")
        if re.search(rf"\b{size}\b", listing):
            return
        raise AssertionError(f"{path}: DIR doesn't list {size} bytes:\n{listing}")
    raise AssertionError(f"{path} reads back as {got!r}, expected {want!r}")


def readback_scrolled(got, want):
    """Whether `got` (the screen after TYPE, wrapped at 80 columns) is the end of a file of the lines
    `want` that scrolled off the top of the screen."""
    flat_got, flat_want = "".join(got).replace(" ", ""), "".join(want).replace(" ", "")
    return len(got) >= 20 and len(flat_got) >= 80 and flat_want.endswith(flat_got)


DEBUG_PROMPT = r"^-$"


def debug_write(m, path, data, debug="DEBUG"):
    """Write a small binary file (a .COM program) from the DOS prompt with DEBUG, typed as a person
    would: `E` lines of hex bytes from 0100, the length in CX, `N` and `W`. For files that ECHO can't
    write (any byte value); up to 64K. Checks that DEBUG wrote the expected size and that DIR lists it."""
    if not 0 < len(data) <= 0xFF00:
        raise ValueError("DEBUG writes 1 byte to 65280 bytes from offset 0100")
    run(m, debug, prompt=DEBUG_PROMPT)
    for off in range(0, len(data), 16):
        chunk = " ".join(f"{b:02X}" for b in data[off:off + 16])
        run(m, f"E {0x100 + off:04X} {chunk}", prompt=DEBUG_PROMPT)
    run(m, "RCX", prompt=r"^:$")
    run(m, f"{len(data):X}", prompt=DEBUG_PROMPT)
    run(m, f"N {path}", prompt=DEBUG_PROMPT)
    out = run(m, "W", prompt=DEBUG_PROMPT)
    if not re.search(rf"Writing 0*{len(data):X} bytes", out, re.I):
        raise AssertionError(f"DEBUG W printed {out!r}, expected {len(data):X} bytes written")
    run(m, "Q")
    listing = run(m, f"DIR {path}")
    if not re.search(rf"\b{len(data)}\b", listing.replace(",", "")):
        raise AssertionError(f"DIR {path} doesn't list {len(data)} bytes:\n{listing}")


def selected(s):
    """The selected line of a SETUP-style menu: the text drawn in the least common attribute that
    is on exactly one row (the bar), or None. The last row is left out: SETUP's key help there is
    drawn in the bar's colours."""
    if not s.text_mode:
        return None
    count, rows = {}, {}
    for r, a in enumerate(s.attrs[:-1]):
        for x in a:
            count[x] = count.get(x, 0) + 1
            rows.setdefault(x, set()).add(r)
    for x in sorted(count, key=count.get):
        if len(rows[x]) == 1:
            r = next(iter(rows[x]))
            text = "".join(ch for ch, y in zip(s.lines[r], s.attrs[r]) if y == x).strip()
            if text:
                return text
    return None


def select(m, pattern, key="down", tries=12):
    """Move a menu's bar with `key` until the selected line (selected()) matches the regex, then press
    Enter; at the end of the menu (the bar stays put) the other way. For menus that keep their place
    between visits (MS-DOS 5's SETUP)."""
    rx = re.compile(pattern)
    seen = []
    other = {"down": "up", "up": "down"}
    for _ in range(tries):
        time.sleep(0.5)
        sel = selected(m.vga_screen())
        if sel and rx.search(sel):
            m.log(f"menu: {sel!r}")
            m.fb_key("ret")
            time.sleep(0.5)
            return sel
        if seen and sel == seen[-1]:
            key = other.get(key, key)
        seen.append(sel)
        m.fb_key(key)
    raise AssertionError(f"no menu line matching {pattern!r}; selected in turn: {seen}")


def us_keyboard(m, layout):
    """With another layout loaded by KEYB, switch to the US layout (Ctrl-Alt-F1), so typed commands come
    out as sent."""
    if layout and layout.lower() != "us":
        m.fb_key("ctrl", "alt", "f1")
        time.sleep(0.3)


def wait_medium_change(m, drive, old, timeout=180):
    """Wait until the drive holds another medium than `old` (put there by install.MediaSwapper or a
    person); returns the new one."""
    end = time.time() + timeout
    while time.time() < end:
        now = m.medium(drive)
        if now != old:
            return now
        m._check_alive()
        time.sleep(0.5)
    raise lab.Timeout(f"{drive} still holds {old} after {timeout}s: nothing swapped the disk")


def wait_gone(m, pattern, timeout=120):
    """Wait until a regex is no longer on the screen (a dialogue was answered)."""
    rx = re.compile(pattern, re.M)
    end = time.time() + timeout
    while time.time() < end:
        s = m.vga_screen()
        if s.text_mode and not rx.search(s.text):
            return s
        m._check_alive()
        time.sleep(0.5)
    raise lab.Timeout(f"{pattern!r} still on the screen after {timeout}s")


DATE_TIME = r"^Enter new (date \(mm-dd-yy\)|time): ?$"


def boot_to_prompt(m, timeout=300):
    """From power-on to the DOS prompt of the installed system; returns the screen. DOS asks for the
    date and the time when there is no AUTOEXEC.BAT (a bare DOS 3.x boot): Enter keeps the BIOS clock's."""
    end = time.time() + timeout
    while True:
        i, s = m.vga_expect_any([PROMPT, DATE_TIME], timeout=max(1, end - time.time()), tail=1)
        if i == 0:
            break
        m.log(f"DOS asks: {s.cursor_line().strip()!r}: Enter")
        key(m, "ret")
        wait_changed(m, s, timeout=30)
    m.log(f"at the prompt: {s.cursor_line()!r}")
    return s


def wait_changed(m, before, timeout=30):
    """Wait until the screen or the cursor differs from `before` (an answered prompt moved on)."""
    end = time.time() + timeout
    while time.time() < end:
        s = m.vga_screen()
        if s.text_mode and (s.text != before.text or s.cursor != before.cursor):
            return s
        m._check_alive()
        time.sleep(0.3)
    raise lab.Timeout(f"the screen stays as it was after {timeout}s:\n{before.text}")
