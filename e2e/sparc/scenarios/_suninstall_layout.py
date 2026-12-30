"""LAYOUT (disk_layout.dumps()) in the text installer of Solaris 2.6, 7 and 10: the slices typed into its
"Customize Disk" screen. The installer takes a file system below its minimum size there and only shows a
Warning after the summary, so with LAYOUT that one or an error screen fails the run (layout_refused)."""
import re

import disk_layout

# "Customize Disk": "     0   /                                6843", "     3                       0"
SLICE_ROW = r"^ +([0-7])   (\S*) +(\d+) *$"
# "File System and Disk Layout": "      /export/home       c0t0d0s7                 8515    MB", and "Profile":
# "        File System and Disk Layout: /                   c0d0s0 6876 MB"
SUMMARY_ROW = r"(?<!\S)(\S+) +c\w+s([0-7]) +(\d+) +MB *$"
ROUNDING = 40  # MB: a cylinder of sun4v-ldom's disk is 36 MB


def slice_table(screen):
    """{slice: (mount point or "", MB)} of the "Customize Disk" screen."""
    return {int(i): (name, int(size)) for i, name, size in re.findall(SLICE_ROW, screen, re.M)}


def auto_layout(m, v):
    """"Automatically Layout File Systems": with LAYOUT, on to the summary and customize_disk() from here.
    The installer writes "Please wait ..." on this screen first; taken for a new screen it gets another F2,
    which then accepts the summary unseen (sol10-sun4v-ldom, 2026-12-30)."""
    if v["LAYOUT"]:
        m.key("f2")
        m.expect(r"File System and Disk Layout", 600, screen=True)
        m.quiet(2, 60)
        customize_disk(m, v)


def check_profile(m, v):
    """The last screen before the installation has LAYOUT's file systems."""
    screen = m.screen_text()
    if v["LAYOUT"] and differs(summary(screen), disk_layout.loads(v["LAYOUT"])):
        raise AssertionError(f"the profile isn't the layout {v['LAYOUT']}:\n{screen}")


def customize_disk(m, v):
    """At the summary of the automatic layout: LAYOUT's slices into the "Customize Disk" screen, and back
    to the summary. Two fields a slice, the mount point and the size in MB; Tab goes from one to the next
    and from the last slice to the first, what is typed replaces the field. The installer places the
    slices itself, without gaps: / and swap (Solaris 10: swap and /), then by number. First every slice is emptied (the sizes must fit
    the disk at every step), then LAYOUT's are filled in, the rest last, from the screen's "Free"."""
    if not v["LAYOUT"]:
        return
    layout = disk_layout.loads(v["LAYOUT"])
    if not differs(summary(m.screen_text()), layout):
        return  # still the summary customize_disk() came back to
    numbers = {i: name for name, i in disk_layout.slices(layout).items()}
    m.snap("automatic file system layout")
    m.key("f4")
    m.expect(r"Customize Disk: \S+", 60, screen=True)
    m.quiet(2, 60)
    old = slice_table(m.screen_text())
    if sorted(old) != list(range(8)):
        raise AssertionError(f"no table of 8 slices on the screen:\n{m.screen_text()}")

    def fill(name, size):
        """One slice from its mount point on (None: leave a field alone), up to the next one's."""
        for value in (name, size):
            if value is not None:
                m.send(value)
            m.key("tab")

    for i in range(8):
        name = old[i][0]
        if i >= 3:
            m.key(*["backspace"] * len(name))
        fill(None, "0" if i != 2 else None)
    for i in range(8):
        name = numbers.get(i)
        size = layout[name] if name else None
        fill(name, str(size) if size is not None else None)
    m.quiet(2, 60)
    rest = next((i for i, name in numbers.items() if layout[name] is None), None)
    if rest is not None:
        free = re.search(r"Free: +(\d+) MB", m.screen_text())
        if not free:
            raise AssertionError(f"no free space on the screen:\n{m.screen_text()}")
        for i in range(8):
            fill(None, free[1] if i == rest else None)
    m.quiet(2, 60)
    screen = m.screen_text()
    m.snap("file system layout as asked for")
    if differs({name: (i, size) for i, (name, size) in slice_table(screen).items() if name}, layout):
        raise AssertionError(f"the installer's table isn't the layout {disk_layout.text(layout)}:\n{screen}")
    m.key("f2")
    m.expect(r"File System and Disk Layout", 60, screen=True)
    m.quiet(2, 60)
    screen = m.screen_text()
    if differs(summary(screen), layout):
        raise AssertionError(f"the summary isn't the layout {disk_layout.text(layout)}:\n{screen}")


def summary(screen):
    """{mount point: (slice, MB)} of the "File System and Disk Layout" or "Profile" screen."""
    return {name: (int(i), int(size)) for name, i, size in re.findall(SUMMARY_ROW, screen, re.M)}


def differs(got, layout):
    """Whether `got` ({mount point: (slice, MB)}) isn't LAYOUT: other file systems or slices, or a size off
    by more than the rounding to cylinders."""
    got = {name: x for name, x in got.items() if name != "overlap"}
    return ({name: i for name, (i, _) in got.items()} != disk_layout.slices(layout)
            or any(size is not None and abs(got[name][1] - size) > ROUNDING for name, size in layout.items()))


def layout_refused(m, v):
    """A Warning or error screen: with LAYOUT, anything but `WARNING: Unused disk space` fails the run."""
    screen = m.screen_text()
    if v["LAYOUT"] and re.search(r"Error ─|ERROR:|below the\s+Minimum", screen):
        raise AssertionError(f"the installer refuses the layout:\n{screen}")
