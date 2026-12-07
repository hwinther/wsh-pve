#!/usr/bin/env python3
"""VMDisp9x's INF as SoftGPU's installer sets it up for its QEMU-3dfx profile, and SGINST.EXE's list.

    mkinf.py <vmdisp9x.inf> <out VMDISP9X.INF> <out INSTALL.TXT>

SoftGPU's installer enables optional lines of vmdisp9x.inf (those commented out with a ";<feature>:"
prefix) for the parts it installs and appends its settings to the INF's last section (VM.regextra)
before Device Manager installs it. For QEMU-3dfx it enables "vmhal" (VMHAL9x: the DirectDraw HAL,
which routes Windows' DDRAW.DLL, D3D8.DLL and D3D9.DLL to WineD3D) and "wined3d" (WineD3D's DLLs),
not Mesa9x, OpenGlide9x or the 3dfx splash DLLs (its QEMU-3dfx profile: glide=0, 3dfx=0; qemu-3dfx
has its own Glide), and sets FORCE_QEMU3DFX, so that the driver names the qemu-3dfx ICD
(qmfxgl32.dll, "QEMUFX") to Windows' OPENGL32.DLL, and DirectDraw, Direct3D 8 and 9 to "wine".

INSTALL.TXT is what SGINST.EXE does with the [Qemu] section of that INF, one tab-separated line each:

    COPY <file>                                   into the system directory, from the media
    DELKEY <HKR|HKLM> <key>                       DelReg of a key
    DELVAL <HKR|HKLM> <key> <value>               DelReg of a value
    SET <HKR|HKLM> <key> [<value> <flags> <data>] AddReg (flags as in the INF; no value: the key only)

HKR is the class key of the device; SGINST finds it. Standard library only; the same input gives the
same bytes (CR LF line ends, as Windows' tools expect).
"""
import re
import sys

# The optional parts of vmdisp9x.inf SoftGPU's QEMU-3dfx profile installs
ENABLE = ("vmhal", "wined3d")
# Settings SoftGPU writes into VM.regextra for that profile (HKLM, key, value, flags, data)
EXTRA = [
    ("HKLM", r"Software\vmdisp9x\apps\global", "ddraw", "", "wine"),
    ("HKLM", r"Software\vmdisp9x\apps\global", "d3d8", "", "wine"),
    ("HKLM", r"Software\vmdisp9x\apps\global", "d3d9", "", "wine"),
]
DEVICE_SECTION = "Qemu"


def enable(text):
    """The INF with the ENABLE features' lines uncommented, FORCE_QEMU3DFX set to 1 and EXTRA at the end."""
    out, forced = [], 0
    for line in text.splitlines():
        m = re.match(r";([a-z0-9]+):(.*)$", line)
        if m and m.group(1) in ENABLE:
            line = m.group(2)
        if re.match(r"HKLM,Software\\vmdisp9x\\driver,FORCE_QEMU3DFX,,0\s*$", line):
            line = r"HKLM,Software\vmdisp9x\driver,FORCE_QEMU3DFX,,1"
            forced += 1
        out.append(line.rstrip())
    if forced != 1:
        raise SystemExit("mkinf: no FORCE_QEMU3DFX line (0) in the INF: has vmdisp9x.inf changed?")
    sections = [s.lower() for s in re.findall(r"^\[([^\]]+)\]", "\n".join(out), re.M)]
    if not sections or sections[-1] != "vm.regextra":
        raise SystemExit("mkinf: VM.regextra is not the INF's last section: has vmdisp9x.inf changed?")
    while out and not out[-1]:
        out.pop()
    out.append("; added for SoftGPU's QEMU-3dfx profile (wsh-pve, retro-drivers/softgpu/mkinf.py)")
    out += [f'{r},{k},{v},{f},"{d}"' for r, k, v, f, d in EXTRA]
    return "\r\n".join(out) + "\r\n"


def split_csv(line):
    """An INF line's comma-separated fields, quotes removed (a quoted field may hold commas)."""
    fields, cur, quoted = [], "", False
    for c in line:
        if c == '"':
            quoted = not quoted
        elif c == "," and not quoted:
            fields.append(cur.strip())
            cur = ""
        elif c == ";" and not quoted:
            break
        else:
            cur += c
    fields.append(cur.strip())
    return fields


def sections(text):
    """section name (lower case) -> its lines, comments and empty lines dropped."""
    out, cur = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(";"):
            continue
        m = re.match(r"\[([^\]]+)\]$", line)
        if m:
            cur = out.setdefault(m.group(1).lower(), [])
        elif cur is not None:
            cur.append(line)
    return out


def install_list(inf):
    """INSTALL.TXT's lines for the device section of the (enabled) INF."""
    sec = sections(inf)
    dev = {}
    for line in sec[DEVICE_SECTION.lower()]:
        k, _, v = line.partition("=")
        dev[k.strip().lower()] = [x.strip() for x in v.split(",") if x.strip()]
    dest = {}
    for line in sec.get("destinationdirs", []):
        k, _, v = line.partition("=")
        dest[k.strip().lower()] = v.split(";")[0].strip()
    out = ["; SGINST.EXE's list, from VMDISP9X.INF's [%s] section (retro-drivers/softgpu/mkinf.py)" % DEVICE_SECTION]
    for cf in dev.get("copyfiles", []):
        where = dest.get(cf.lower(), dest.get("defaultdestdir"))
        if where != "11":
            raise SystemExit(f"mkinf: [{cf}] goes to LDID {where}, not the system directory (11)")
        for line in sec.get(cf.lower(), []):
            out.append("COPY\t" + split_csv(line)[0].upper())
    for dr in dev.get("delreg", []):
        for line in sec.get(dr.lower(), []):
            f = split_csv(line) + ["", ""]
            out.append("\t".join(["DELVAL", f[0], f[1], f[2]]) if f[2] else "\t".join(["DELKEY", f[0], f[1]]))
    for ar in dev.get("addreg", []):
        for line in sec.get(ar.lower(), []):
            f = split_csv(line)
            out.append("\t".join(["SET"] + f[:5]))
    for line in out:
        if line.startswith(("SET", "DEL")) and line.split("\t")[1] not in ("HKR", "HKLM"):
            raise SystemExit(f"mkinf: a registry root SGINST doesn't handle: {line!r}")
    return "\r\n".join(out) + "\r\n"


def main(argv):
    if len(argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    with open(argv[0], encoding="latin-1", newline="") as f:
        inf = enable(f.read())
    with open(argv[1], "w", encoding="latin-1", newline="") as f:
        f.write(inf)
    with open(argv[2], "w", encoding="latin-1", newline="") as f:
        f.write(install_list(inf))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
