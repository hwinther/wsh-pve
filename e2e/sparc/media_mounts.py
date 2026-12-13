#!/usr/bin/env python3
"""The extra `docker run` mounts that symlinked media needs (.github/workflows/sparc-lab.yml,
sparc-lab-lemu.yml; README "Run a matrix").

    media_mounts.py DIR [DIR ...]

The lab containers bind-mount the media directories (ISOs, disks, floppies, the bench disk's and the
PROM directory) at the same path as on the runner host. A medium there may be an absolute symlink
into another (read-only) mount on the host; inside the container such a link dangles unless that
mount is bound too. This walks each DIR (without following symlinked directories), resolves every
symlink, and for each target outside all the DIRs prints the docker arguments that bind the
filesystem mount holding the target, read only, at the same path:

    -v
    /some/mount:/some/mount:ro

one argument per line (for `mapfile -t`), each mount once. A mount is skipped when it lies inside a
DIR or inside another mount already printed (docker binds recursively), or would be the root
filesystem `/` (then the target's own directory is bound instead). A broken link or a path docker
can't take in `-v` (with a `:` or a newline) is a warning on stderr, not a failure. DIRs that don't
exist are skipped. No links outside: no output, so the docker command is unchanged.

The mount point is the longest mount point in /proc/self/mountinfo that contains the target; without
mountinfo, the topmost directory above the target on the same device (st_dev).

Standard library only: runs on the runner host, outside the lab image.
"""
import os
import sys


def warn(msg):
    print(f"media_mounts.py: warning: {msg}", file=sys.stderr)


def _unescape(field):
    """mountinfo escapes space, tab, newline and backslash as \\ooo."""
    out, i = [], 0
    while i < len(field):
        if field[i] == "\\" and len(field[i + 1:i + 4]) == 3 and field[i + 1:i + 4].isdigit():
            out.append(chr(int(field[i + 1:i + 4], 8)))
            i += 4
        else:
            out.append(field[i])
            i += 1
    return "".join(out)


def read_mountinfo(path="/proc/self/mountinfo"):
    """The mount points in mountinfo (field 5), or None when it can't be read."""
    try:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            return [_unescape(line.split()[4]) for line in f if len(line.split()) > 4]
    except OSError:
        return None


def inside(path, root):
    """True when path is root or below it (both absolute and normalised)."""
    return root == "/" or path == root or path.startswith(root.rstrip("/") + "/")


def mount_point(target, mounts=None):
    """The mount point of the filesystem holding target: the longest of mounts containing it, or
    (mounts None) the topmost ancestor on target's device."""
    if mounts:
        best = None
        for m in mounts:
            if inside(target, m) and (best is None or len(m) > len(best)):
                best = m
        if best is not None:
            return best
    path = target
    try:
        dev = os.stat(path).st_dev
    except OSError:
        return os.path.dirname(target) or "/"
    while path != "/":
        parent = os.path.dirname(path)
        try:
            if os.stat(parent).st_dev != dev:
                break
        except OSError:
            break
        path = parent
    return path


def links(dirs):
    """(link, resolved target) for each symlink in dirs, not descending into symlinked directories."""
    for d in dirs:
        for root, dirnames, filenames in os.walk(d, followlinks=False):
            for name in dirnames + filenames:
                p = os.path.join(root, name)
                if os.path.islink(p):
                    yield p, os.path.realpath(p)


def media_mounts(dirs, mounts=None):
    """The mount points to bind for the links in dirs (see the module doc), in order found."""
    dirs = [os.path.realpath(d) for d in dirs if os.path.isdir(d)]
    out = []
    for link, target in links(dirs):
        if not os.path.exists(target):
            warn(f"{link}: broken link (-> {target}), not mounted")
            continue
        if any(inside(target, d) for d in dirs):
            continue
        mp = mount_point(target, mounts)
        if mp == "/":
            mp = target if os.path.isdir(target) else os.path.dirname(target)
            if mp == "/":
                warn(f"{link}: target {target} is on the root filesystem, not mounted")
                continue
        if ":" in mp or "\n" in mp:
            warn(f"{link}: mount {mp!r} can't be passed to docker -v, not mounted")
            continue
        if any(inside(mp, d) for d in dirs) or any(inside(mp, m) for m in out):
            continue
        # an outer mount found later covers the ones before it
        out = [m for m in out if not inside(m, mp)] + [mp]
    return out


def docker_args(mount_points):
    args = []
    for mp in mount_points:
        args += ["-v", f"{mp}:{mp}:ro"]
    return args


def main(argv=None):
    dirs = sys.argv[1:] if argv is None else argv
    for a in docker_args(media_mounts(dirs, read_mountinfo())):
        print(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
