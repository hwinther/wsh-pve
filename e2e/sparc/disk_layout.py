"""`lab.py install --layout`: the slices of a Solaris install, instead of the installer's automatic
layout. This module reads and checks what the user wrote; the install scenarios type it into the
installer's own menus (scenarios/solaris-webstart-serial.py, _suninstall_layout.py).

    --layout "/=4G,swap=1G,/export/home=rest"    mount points and swap with sizes (G or M)
    --layout single                              the whole disk on / apart from swap

One entry may be `rest`: what the others leave. Without a `swap` entry the layout gets the target's usual
one ("layout" `swap`). Sizes are MiB from here on; the installer
rounds them to cylinders.
"""
import re

SWAP = "swap"
REST = "rest"
# What may have a slice of its own, with the slice it gets where that is a convention of Solaris's:
# the others get 3, 4, 5 in the order given, then 6 and 7. Slice 2 is the whole disk.
SLICES = {"/": 0, SWAP: 1, "/usr": 6, "/export/home": 7}
MOUNTS = ("/", SWAP, "/usr", "/var", "/opt", "/usr/local", "/export", "/export/home")
SIZE = re.compile(r"(\d+(?:\.\d+)?)([GM])", re.I)
SWAP_MIN = 64  # MiB
OTHER_MIN = 16  # MiB, a file system the installer puts (nearly) nothing in
EXAMPLE = '"/=4G,swap=1G,/export/home=rest" or "single"'


class LayoutError(ValueError):
    pass


def size_mib(text, name=""):
    """4G, 1.5G or 512M in MiB."""
    m = SIZE.fullmatch(text)
    if not m:
        raise LayoutError(f"{name}={text}: a size is like 4G or 512M, or `{REST}` for one of them")
    return int(float(m[1]) * (1024 if m[2].upper() == "G" else 1))


def parse(text):
    """{name: MiB, or None for the one that takes the rest} in the order given; the syntax only."""
    if text.strip() == "single":
        return {"/": None}
    out = {}
    for item in text.split(","):
        name, eq, size = (x.strip() for x in item.partition("="))
        if not eq or not name or not size:
            raise LayoutError(f"{item.strip()!r} is not NAME=SIZE; a layout is like {EXAMPLE}")
        if name not in MOUNTS:
            why = " (Solaris's automounter owns it; use /export/home)" if name == "/home" else ""
            raise LayoutError(f"{name}: not a file system that can have its own slice{why}; known are {', '.join(MOUNTS)}")
        if name in out:
            raise LayoutError(f"{name} is given twice")
        out[name] = None if size.lower() == REST else size_mib(size, name)
    if sum(1 for size in out.values() if size is None) > 1:
        raise LayoutError(f"only one entry can be `{REST}`")
    if "/" not in out:
        raise LayoutError("/ is missing: every layout needs it")
    return out


def slices(names):
    """{name: slice number}, `names` in the layout's order."""
    out = {n: SLICES[n] for n in names if n in SLICES}
    free = [i for i in (3, 4, 5, 6, 7) if i not in out.values()]
    others = [n for n in names if n not in SLICES]
    if len(others) > len(free):
        raise LayoutError("a disk has room for swap and 6 file systems at most")
    return {**out, **dict(zip(others, free))}


def minimum(name, names, spec):
    """The smallest size of `name` (MiB) in a layout with these `names`. `spec`["min"]: what the target's
    installer asks for; / also holds what is in a file system without a slice of its own."""
    if name == SWAP:
        return spec.get("swap_min", SWAP_MIN)
    need = spec["min"]
    if name == "/":
        return need["/"] + sum(size for n, size in need.items() if n != "/" and n not in names)
    return max(need.get(name, 0), OTHER_MIN)


def plan(text, spec, disk_mib):
    """The checked layout for a target whose "layout" is `spec`, on a disk with `disk_mib` for slices:
    {name: MiB or None (the rest)} in the order on the disk: /, swap and the others as given, or swap
    first where the installer makes it before the rest (`spec`["swap_first"]). Raises LayoutError with
    what is wrong."""
    given = parse(text)
    swap_first = spec.get("swap_first")
    layout = {"/": given["/"], SWAP: given[SWAP] if SWAP in given else spec["swap"]}
    if swap_first:
        layout = {SWAP: layout[SWAP], "/": layout["/"]}
    layout.update((n, size) for n, size in given.items() if n not in layout)
    slices(layout)
    if swap_first and layout[SWAP] is None:
        raise LayoutError(f"swap can't be `{REST}` here: this installer makes it before all others and asks for its size")
    fixed = sum(size for size in layout.values() if size is not None)
    left = disk_mib - fixed
    if left < 0:
        raise LayoutError(f"the sizes add up to {fixed} MB{'' if SWAP in given else ' with swap'}, the disk has {disk_mib} MB")
    for name, size in layout.items():
        need = minimum(name, layout, spec)
        if (left if size is None else size) < need:
            got = f"{left} MB (the rest of {disk_mib} MB)" if size is None else f"{size} MB"
            raise LayoutError(f"{name} would get {got}; it needs {need} MB or more"
                              + (" for this install" if name != SWAP else ""))
    top, swap = spec.get("swap_max"), left if layout[SWAP] is None else layout[SWAP]
    if top and swap > top:
        raise LayoutError(f"swap would get {swap} MB; Solaris uses only the first {top} MB of a swap slice here")
    top = spec.get("root_end")
    end = (left if layout["/"] is None else layout["/"]) + (layout[SWAP] if swap_first else 0)
    if top and end > top:
        what = f"swap ({layout[SWAP]} MB, before it on the disk) and / together" if swap_first else "/"
        most = top - layout[SWAP] if swap_first else top
        raise LayoutError(f"/ would end {end} MB into the disk; on this machine it must be within the first {top} MB."
                          f" {what} can have {top} MB, the rest needs a slice of its own, e.g."
                          f' "/={max(most, 0)}M,{f"swap={layout[SWAP]}M," if SWAP in given and swap_first else ""}/export/home=rest"')
    return layout


def dumps(layout):
    """A layout as one word per slice, for a scenario's LAYOUT variable."""
    return " ".join(f"{n}={REST if size is None else size}" for n, size in layout.items())


def loads(text):
    """dumps() back."""
    return {n: None if size == REST else int(size) for n, size in (x.split("=") for x in text.split())}


def text(layout):
    """For the notes, the marker file and the log: "swap 1024 MB, / 4096 MB, /export/home the rest"."""
    return ", ".join(f"{n} " + ("the rest" if size is None else f"{size} MB") for n, size in layout.items())


def cylinders(layout, total_mib, total_cyl, keep={}):
    """{name: (start cylinder, cylinders)}: the slices one after the other in the layout's order, the rest
    exactly what is left. Each slice ends at the first cylinder boundary at or after the sum of the sizes so
    far, so that the rounding doesn't add up (`root_end`). Without a `rest` the end of the disk stays unused.
    `keep`: {name: cylinders} of the first slice, when it is on the disk already."""
    def boundary(mib):
        return min(-(-mib * total_cyl // total_mib), total_cyl)

    names = list(layout)
    rest = next((i for i, n in enumerate(names) if layout[n] is None), len(names))
    ends, sofar = {}, 0
    for n in names[:rest]:  # from the start of the disk
        sofar += layout[n]
        ends[n] = keep.get(n) or boundary(sofar)
    starts, after = {}, 0
    for n in reversed(names[rest + 1:]):  # behind the rest, from the end of the disk
        after += layout[n]
        starts[n] = total_cyl - boundary(after)
    out, at = {}, 0
    for i, n in enumerate(names):
        end = ends[n] if i < rest else starts[names[i + 1]] if i + 1 < len(names) else total_cyl
        if end <= at:
            raise LayoutError(f"no room for {n} on a disk of {total_cyl} cylinders")
        out[n] = (at, end - at)
        at = end
    return out
