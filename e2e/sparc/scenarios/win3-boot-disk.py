"""Boot an installed MS-DOS + Windows 3.x from its hard disk and check both: first everything
dos-boot-disk.py checks (the prompt, VER, the marker, MEM, the host CPU use idling at the prompt with
WSHIDLE.COM), then `WIN C:\\WSHWIN.BAT`: Windows starts, runs the probe (an MS-DOS batch file that
writes its environment to C:\\WSHWIN.TXT) and comes back to Program Manager, which OCR must find on the
framebuffer (PROGMAN, a regex) once its window is restored (WIN with a program starts Program Manager
minimized). The host CPU use at Program Manager is recorded (`windows_cpu_pct`) and, with
WIN_IDLE_BELOW, must stay below it: Windows 3.x has no idle driver of its own (100% of a core without
one), but with WSHIDLE.COM loaded before WIN it idles too (2-3%). Then Alt-F4 and Enter end Windows.
Back at the prompt the probe's output must show `windir=C:\\WINDOWS` (only Windows sets it), and the
guest must idle again below IDLE_BELOW (`dos_cpu_pct_after`).

With the retro driver pack (the `-modern` targets) the screenshots must be WIN_SIZE and, with WIN_BPP,
the std VGA's Bochs DISPI registers must show that mode at that depth (_win3.check_display(): WINVBE
drives the display, not Windows' VGA driver), and with POINTER=tablet the pointer is moved with
absolute positions on the USB tablet (QMP input-send-event) while Program Manager is still minimized:
the screenshots must show Windows' pointer at each position sent (_win3.pointer_check(): WINUSB's
WINMOUSE.DRV takes the tablet's position).

With WINAUDIO (the `-audio` targets, SOUND=yes and a sound device recorded by QEMU's wav backend: PVE's
`audio0: ...,driver=wav`, or AUDIO0 with the lab's own QEMU) WINAUDIO's AUDTEST must list the device
in DOS and AUDTEST TONE must put two seconds of 1000 Hz into the recording, and Windows' start sound
(WINSOUND.DRV) must be in what the recording got between WIN and Program Manager (_win3.audtest(),
sound_check()).

Variables: those of dos-boot-disk.py, PROGMAN ("Program Manager"), WIN_TIMEOUT (seconds from WIN to
Program Manager; 600), WIN_IDLE_BELOW (percent of a core; empty: not checked), WIN_SIZE (WIDTHxHEIGHT;
640x480: Windows' VGA driver), WIN_BPP (empty: not checked), POINTER (tablet; empty: not checked),
SOUND (yes; empty: not checked).
"""
import os
import re
import time

import _dos
import _win3
import lab

dos_boot_disk = lab.load_scenario(os.path.join(os.path.dirname(os.path.abspath(__file__)), "dos-boot-disk.py"))

DEFAULTS = {**dos_boot_disk.DEFAULTS, "VERSION": r"MS-DOS Version 6\.22", "PROGMAN": r"Program\s*Manager",
            "WIN_TIMEOUT": "600", "WIN_IDLE_BELOW": "", "WIN_SIZE": "640x480", "WIN_BPP": "", "POINTER": "",
            "SOUND": ""}


def qemu_args(v, out):
    return dos_boot_disk.qemu_args(v, out)


def run(m, v):
    dos_boot_disk.run(m, v)
    if "cpu_pct" in m.metrics:
        m.metrics["dos_cpu_pct"] = m.metrics["cpu_pct"]
    wav = _win3.wav_path(m, v) if v["SOUND"] == "yes" else None
    if wav:
        _win3.audtest(m, wav)
    _dos.run(m, "CLS")
    _dos.run(m, f"IF EXIST {_win3.PROBE_OUT} DEL {_win3.PROBE_OUT}")
    command = f"WIN {_win3.PROBE}"
    _dos.type_text(m, command)
    start = _win3.wav_mark(wav) if wav else 0
    _dos.type_text(m, "\n")
    t0 = time.time()
    m.log(f"typed {command}")
    # Windows in graphics mode; the probe's MS-DOS window comes and goes (full screen, text mode); then
    # Program Manager, minimized (WIN with a program starts it as an icon) and active
    _win3.wait_graphics(m, int(v["WIN_TIMEOUT"]))
    m.fb_stable(seconds=10, timeout=int(v["WIN_TIMEOUT"]))
    s = m.vga_screen()
    if s.text_mode:
        raise AssertionError(f"in text mode after Windows started:\n{s.text}")
    w, h, _ = _win3.parse_mode(v["WIN_SIZE"])
    step = m.snap("Windows started: Program Manager minimized", fb=True, term=False)
    if v["WIN_BPP"]:
        _win3.check_display(m, step.get("fb_png") or m.screendump("started"), (w, h), int(v["WIN_BPP"]))
    if v["POINTER"] == "tablet":  # on the empty desktop: the arrow keeps its shape everywhere
        _win3.pointer_check(m, (w, h))
    elif v["POINTER"]:
        raise ValueError(f"POINTER={v['POINTER']!r}: tablet or empty")
    for attempt in range(3):  # Alt-Space, R: restore it from its system menu, so its title is readable
        _dos.key(m, "alt-spc")
        time.sleep(2)
        _dos.key(m, "r")
        try:
            m.fb_expect(v["PROGMAN"], timeout=60, interval=5)
            break
        except lab.Timeout:
            if attempt == 2:
                raise
            _dos.key(m, "esc")
    m.metrics["windows_start_s"] = round(time.time() - t0)
    step = m.snap("Windows: Program Manager", fb=True, term=False)
    m.fb_check(step.get("fb_png") or m.screendump("progman"), (w, h))
    if wav:
        _win3.sound_check(m, wav, start, "windows-start", min_sound_s=_win3.START_SOUND_S)
    if float(v["IDLE"] or 0):
        pct = m.cpu_use(float(v["IDLE"]), below=v["WIN_IDLE_BELOW"] or None)
        m.metrics["windows_cpu_pct"] = round(pct, 1)
    _win3.exit_windows(m)
    m.vga_snap("Windows ended: back at the prompt")
    _dos.run(m, "CLS")
    out = _dos.run(m, f"TYPE {_win3.PROBE_OUT}")
    m.metrics["probe"] = out
    m.vga_snap("the probe's output (its environment under Windows)")
    if not _win3.probe_ok(out):
        raise AssertionError(f"{_win3.PROBE_OUT} has no windir=C:\\WINDOWS: Windows didn't run the probe:\n{out}")
    if float(v["IDLE"] or 0):
        time.sleep(3)
        pct = m.cpu_use(float(v["IDLE"]), below=v["IDLE_BELOW"] or None)
        m.metrics["dos_cpu_pct_after"] = round(pct, 1)
        m.metrics["cpu_pct"] = m.metrics.get("dos_cpu_pct", m.metrics["cpu_pct"])
    if not re.search(_dos.PROMPT, m.vga_screen().cursor_line(), re.M):
        raise AssertionError("not at the DOS prompt at the end")
