"""User scripts after an install (`lab.py install --script FILE`; README.md, "User scripts"): the parts
that need no PVE node. install.UserScripts puts the CD made here into the installed VM's own CD-ROM
drive for one boot, which the target's check scenario drives (login as root, COMMANDS, power-off).

    choice(["setup.sh"], "sol26-ss5", t)   -> [{"name", "how", "data"}], or SystemExit with the reason
    image(scripts, env)                    -> the CD: RUN.SH (runner()) and the scripts, S01.SH, S02.SH ...
    command(t)                             -> the one line typed at root's prompt: mount the CD, start RUN.SH
    result(serial)                         -> what the console says became of the scripts

RUN.SH runs under every guest's /bin/sh, from SunOS 4.1 and Solaris 2.1 on: no $(...), no `!`, no
functions. What it prints starts with TAG or, for the scripts' own output, with `| `, so that nothing
a script prints is taken for a prompt or for the runner's result.

Standard library only.
"""
import os
import re
import shlex

import answer_media

MAX_SCRIPTS = 16
MAX_BYTES = 1 << 20  # each
TIMEOUT = 3600  # --script-timeout
TAIL = 20  # lines of each script's output that go to the console (all of it is in LOG)
LOG = "/var/wsh-lab-scripts.log"  # in the guest, root only
WORK = "/var/wsh-lab-scripts.d"  # in the guest, root only, removed at the end
MOUNT = "/mnt"
TAG = "wsh-lab-scripts:"
END = re.compile(re.escape(TAG) + r" end (?P<how>ok|copy|norunner|failed (?P<status>\d+) (?P<name>\S+))[ \t]*\n")
START = re.compile(re.escape(TAG) + r" start \d+ (\S+)")
# the scenarios' CHECK: the runner has ended, whatever became of the scripts (result() tells): the
# scenario then still shuts the guest down in the normal way
CHECK = re.escape(TAG) + r" end \w[^\n]*\n"
NAME_MAX = 40
# read-ahead past the end of a tiny CD fails on some guests; mkisofs pads by as much
PAD = 150 * answer_media.SECTOR

_SVR4 = "mount -F hsfs -o ro /dev/dsk/{cd}s0 " + MOUNT
_BSD = "for d in cd0a cd1a;do mount -t cd9660 -o ro /dev/$d " + MOUNT + "&&break;done"
_LINUX = "for d in sr0 scd0 hdc;do mount -t iso9660 -o ro /dev/$d " + MOUNT + "&&break;done"
# How the scripts CD is mounted, by the target's check scenario. Solaris: the device nodes first (a
# system installed without the drive has none), then the volume manager stopped, which would hold the
# CD (Solaris 10 and Tribblix: until the next boot only)
MOUNTS = {
    "solaris-boot-disk.py": "(drvconfig;disks;/etc/init.d/volmgt stop;sleep 2)>/dev/null 2>&1;" + _SVR4,
    "solaris10-boot-disk.py": "(devfsadm;svcadm disable -st volfs;sleep 2)>/dev/null 2>&1;" + _SVR4,
    "tribblix-boot-disk.py": "(devfsadm;svcadm disable -st rmvolmgr;sleep 2)>/dev/null 2>&1;" + _SVR4,
    "sunos-boot-disk.py": "/usr/etc/mount -r -t hsfs /dev/sr0 " + MOUNT,
    "netbsd-boot-disk.py": _BSD,
    "openbsd-boot-disk.py": _BSD,
    "freebsd-boot-disk.py": "mount -t cd9660 -o ro /dev/cd0 " + MOUNT,
    "freebsd4-boot-disk.py": "mount -t cd9660 -o ro /dev/acd0c " + MOUNT,
    "redhat-boot-disk.py": _LINUX,
    "debian-boot-disk.py": _LINUX,
    "debian13-boot-disk.py": _LINUX,
}


def supported(t):
    """Whether the target has a Unix shell the scripts can run in."""
    return (t.get("check") or {}).get("scenario") in MOUNTS


def safe_name(path):
    """The script's name in the guest, the marker, the notes and the results: its base name with
    anything but A-Z a-z 0-9 . _ + - replaced."""
    return re.sub(r"[^A-Za-z0-9._+-]", "_", os.path.basename(path))[:NAME_MAX]


def choice(files, target, t):
    """The scripts --script names, read now (what happens to the files during the install no longer
    matters): [{"name", "how": "exec" (it has a `#!` line) or "sh", "data"}], [] without any. Refuses
    (SystemExit) a target without a Unix shell and files that can't be run there."""
    if not files:
        return []
    if not supported(t):
        raise SystemExit(f"--script: {target} has no Unix shell to run it in")
    if len(files) > MAX_SCRIPTS:
        raise SystemExit(f"--script: at most {MAX_SCRIPTS} scripts")
    out = []
    for path in files:
        if not os.path.isfile(path):
            raise SystemExit(f"--script {path}: no such file")
        if os.path.getsize(path) > MAX_BYTES:
            raise SystemExit(f"--script {path}: larger than {MAX_BYTES >> 20} MiB")
        try:
            with open(path, "rb") as f:
                data = f.read()
        except OSError as e:
            raise SystemExit(f"--script {path}: {e.strerror}")
        if not data.strip():
            raise SystemExit(f"--script {path}: empty")
        if b"\0" in data:
            raise SystemExit(f"--script {path}: not a text file")
        if data.startswith(b"\xef\xbb\xbf"):
            raise SystemExit(f"--script {path}: starts with a UTF-8 byte order mark, which no guest's shell takes")
        if b"\r\n" in data:
            raise SystemExit(f"--script {path}: has Windows (CRLF) line ends, which no guest's shell takes;"
                             " convert it first (dos2unix, or sed 's/\\r$//')")
        if not data.endswith(b"\n"):
            data += b"\n"
        out.append({"name": safe_name(path), "how": "exec" if data.startswith(b"#!") else "sh", "data": data})
    return out


def names_text(scripts, sep=",", limit=180):
    """The scripts' names on one line of at most about `limit` characters (the marker's lines are typed
    on a console that takes 256)."""
    names, line = [s["name"] for s in scripts], ""
    for i, name in enumerate(names):
        more = line + (sep if line else "") + name
        if len(more) > limit:
            return f"{line}{sep}+{len(names) - i} more"
        line = more
    return line


RUNNER = r"""# Runs the scripts of lab.py install --script, once (wsh-pve, e2e/sparc/guest_scripts.py)
M=@MOUNT@ T=@WORK@ L=@LOG@ P='@TAG@'
if [ "$1" != run ]; then
	# From the CD: copy everything (the CD shows its names in one of several ways), go on from there
	PATH=$PATH:/usr/sbin:/sbin:/usr/bin:/bin:/usr/etc
	export PATH
	umask 077
	cd /
	rm -rf $T
	if mkdir $T && cp $M/[RrSs]* $T; then
		exec /bin/sh $T/[Rr]* run
	fi
	rm -rf $T
	echo "$P end copy"
	exit 0
fi
umask 077
trap 'rm -rf $T; exit 1' 1 2 15
: >> $L
chmod 600 $L
umount $M >> $L 2>&1
umask 022
@ENV@
end=ok
# number, how (exec: it has a #! line), bytes and name of each script
set @LIST@
while [ $# -gt 0 ]; do
	n=$1 how=$2 size=$3 name=$4
	shift; shift; shift; shift
	f=$T/$n/$name
	mkdir $T/$n
	mv $T/[Ss]$n* $f
	chmod 700 $f
	if [ `wc -c < $f` -ne $size ]; then
		end=copy
		break
	fi
	echo "$P start $n $name"
	echo "=== $name: `date`" >> $L
	b=`wc -l < $L`
	b=`expr $b + 0`
	if [ $how = exec ]; then
		$f < /dev/null >> $L 2>&1
		rc=$?
	else
		/bin/sh $f < /dev/null >> $L 2>&1
		rc=$?
	fi
	sed "1,${b}d" $L | tail -@TAIL@ | tr -cd '\011\012[\040-\176]' | cut -c1-160 | sed 's/^/| /'
	echo ""
	echo "" >> $L
	echo "=== $name: exit status $rc" >> $L
	echo "$P exit $n $rc $name"
	if [ $rc -ne 0 ]; then
		end="failed $rc $name"
		break
	fi
done
cd /
rm -rf $T
sync
# twice: a kernel message can cut a console line in two
echo "$P end $end"
sleep 1
echo "$P end $end"
exit 0
"""


def runner(scripts, env):
    """RUN.SH for these scripts; `env`: the variables the scripts get ({name: value})."""
    sets = "\n".join(f"{k}={shlex.quote(str(val))}; export {k}" for k, val in env.items())
    items = " ".join(f"{i:02d} {s['how']} {len(s['data'])} {s['name']}" for i, s in enumerate(scripts, 1))
    text = RUNNER
    for key, val in (("MOUNT", MOUNT), ("WORK", WORK), ("LOG", LOG), ("TAG", TAG), ("TAIL", str(TAIL)),
                     ("LIST", items), ("ENV", sets)):
        text = text.replace(f"@{key}@", val)
    return text


def image(scripts, env):
    """The scripts CD (ISO 9660 level 1)."""
    files = {"RUN.SH": runner(scripts, env).encode()}
    files.update({f"S{i:02d}.SH": s["data"] for i, s in enumerate(scripts, 1)})
    return answer_media.iso9660(files, "WSH_LAB_SCRIPTS") + bytes(PAD)


def cd_drive(t):
    """The PVE drive the scripts CD goes into: the target's own CD-ROM, empty since the install."""
    return t["media"][0]["drive"]


def solaris_cd(drive, machine=None):
    """What Solaris calls the CD-ROM in a PVE drive: scsi6 (sun4m's ESP target 6) c0t6d0, ide2 (sun4u's
    secondary master) c0t2d0, scsi1 on a sun4v-ldom (virtual disk 1) c0d1."""
    m = re.fullmatch(r"(?:scsi|ide)(\d)", drive)
    if not m:
        raise ValueError(f"no Solaris name for a CD-ROM in {drive}")
    return f"c0d{m[1]}" if machine == "sun4v-ldom" else f"c0t{m[1]}d0"


def command(t):
    """The line typed at root's prompt (the tty takes 256 characters): mounts the CD and starts RUN.SH.
    In `sh -c`, as FreeBSD's root has csh. The quote inside the `norunner` text keeps the echo of the
    typed line from looking like a result."""
    mount = MOUNTS[t["check"]["scenario"]]
    if "{cd}" in mount:
        mount = mount.format(cd=solaris_cd(cd_drive(t), t["profile"].get("machine")))
    return f"sh -c '{mount};sh {MOUNT}/[Rr]*||echo {TAG[:-8]}\"{TAG[-8:]} end norunner\"'"


def result(text):
    """(how, exit status, name) from the phase's console text: how is "ok", "failed" (that script, with
    that exit status), "copy" (the scripts didn't arrive whole), "norunner" (no CD), or None when the
    runner never ended; the name is then the script that was running, if any."""
    m = END.search(text)
    if not m:
        started = START.findall(text)
        return None, None, started[-1] if started else None
    if m["name"]:
        return "failed", int(m["status"]), m["name"]
    return m["how"], None, None
