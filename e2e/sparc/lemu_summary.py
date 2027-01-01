#!/usr/bin/env python3
"""The summary of a LEMU branch's run (.github/workflows/sparc-lab-lemu.yml, README "LEMU branches"),
in Markdown, for the owner to paste into the LEMU pull request.

    lemu_summary.py lab <suite> <label>=<runs dir> [<label>=<runs dir> ...]
    lemu_summary.py report --branch B --versions V [V ...] [--suite S] [--lab lab.md] [--free DIR]

`lab`: a row per guest and ref (the branch, then master, the baseline) from the cases of matrix.py's
lemu-<suite> matrix in each runs dir (their result.json and steps.log): booted to the login prompt,
logged in, and the idle host CPU with the idle halt on (<guest>-idle) and off (<guest>-noidle); in
an audio suite (sun4m-audio, <guest>-audio cases) instead of the idle columns whether the first open
of /dev/audio logged the CS4231 message (`serial_fail` in the case's metrics: the matched console
line, "" when none). The label is the ref's name. Guests in matrix.LEMU_NEEDS say which OpenBIOS patch they need. Only the
first line of a failed case's status goes into the table, as in matrix.py's. A passed case whose
first login was refused and retried (`login_retried` in its metrics, scenarios/_login.py) is named in
the notes. The suites in matrix.LEMU_PER_CASE (sun4m-sound, sun4m-stopa, openboot-disks,
openboot-features, sun4m-escc-pace, sun4u-linktoggle, sun4m-record, sun4m-dbri, ss10-bpp, plan9, sun-mouse,
linux-cd, sun4u-sound, sun4u-simba-sab, sun4v-vds, sun4m-smp, ultra2-smp, sun4u-ffb: cases that aren't one guest's boot/idle set) get a row per case and ref instead: pass or FAIL and the first status line, and
for a passed play the seconds its command took (and the rate a longer one kept, `sound_rate_pct`); for
a passed ultra2-smp case the idle host CPU use, and for a failed one too its CPUs, load and power-off (smp_note); for a sun4u-ffb case what it counted (ffb_note).

`report`: the whole summary: a warning first when the fork's master isn't tenox7/lemu's (the
versions.txt lines "fork master", "upstream master", "fork vs upstream"), the firmware caveat, the lab
table (`lab`'s output, when the lab job ran), the free guests on GitHub-hosted runners (DIR: one
<role>-<name>.json per job, {"guest", "role", "test", "result", "status"}) and what was built (one
versions.txt per ref: role, ref, commit, both --version lines, the sha256 of the binaries and of each
firmware file, the two masters and the drift).

Standard library only (and matrix.py): runs on a GitHub-hosted runner without the lab image.
"""
import argparse
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matrix  # noqa: E402

CAVEAT = ("**Firmware:** every guest ran with the ref's own `pc-bios` images (its OpenBIOS, which carries "
          "wsh-pve's OpenBIOS patches since LEMU master 88d8e6fed6, and its `ultra5-obp-3.31.bin`), never "
          "the lab's. A guest marked \"needs OpenBIOS patch NNNN\" doesn't boot with a ref's firmware that "
          "lacks the patch and is expected to fail there; its failure says nothing about this branch. The "
          "master rows (the fork's master, its own firmware) show whether a failure happens without the "
          "branch too.")
IDLE_OFF = {"sun4u": "`-M sun4u,idle-halt=off`", "sun4m": "`-M SS-5,solaris-idle=off`",
            "sun4m-linux-idle": "`-M <machine>,linux-idle=off`",
            "idle-old": "`-M sun4u,idle-halt=off` or `-M SS-10,solaris-idle=off`"}
KINDS = r"^(.+)-(boot|idle|noidle|audio)$"
AUDIO_TEXT = ("Boot: reached the login prompt; Login: logged in and ran its commands. Audio open: the case opened "
              "`/dev/audio` once (no samples) and looked for Solaris 8/9's `audiocs0:Couldn't set value` on the "
              "console (I3 not reading back what was written): \"none\" passes, \"**logged**\" fails, \"-\" not "
              "checked (the case stopped before). No tone is played: on LEMU master `audioplay` hangs with either "
              "firmware. `sol8-ss5prom` boots Sun's ss5.bin from the lab image, the others the ref's stock OpenBIOS.")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def first_line(text, n=100):
    line = (text or "").splitlines()[0] if text else ""
    return (line[:n] + ("..." if len(line) > n else "")).replace("|", "\\|")


def load_case(runs, name):
    """result.json and steps.log of a case (its -retry1 when there is one), or None when it didn't run."""
    for d in (os.path.join(runs, f"{name}-retry1"), os.path.join(runs, name)):
        try:
            res = json.loads(read(os.path.join(d, "result.json")))
        except (OSError, ValueError):
            continue
        try:
            res["steps_log"] = read(os.path.join(d, "steps.log"))
        except OSError:
            res["steps_log"] = ""
        return res
    return None


def per_case(suite):
    """Whether lemu-<suite> is shown as a row per case (matrix.LEMU_PER_CASE)."""
    return suite in matrix.LEMU_PER_CASE


def guests(suite):
    """The guests of lemu-<suite> in matrix order, each with its case names by kind (boot, idle, noidle)."""
    out = {}
    for name, *_ in matrix.MATRICES[f"lemu-{suite}"]:
        g, kind = re.match(KINDS, name).groups()
        out.setdefault(g, {})[kind] = name
    return out


def regression(suite):
    """The guests of another machine that lemu-<suite> boots as a regression group (matrix.LEMU_REGRESSION:
    sun4u's "sun4m regression", last in the matrix) -> the group's name, shown after the guest's."""
    group, cases = matrix.LEMU_REGRESSION.get(suite, ("", []))
    return {re.match(KINDS, name).group(1): group for name, *_ in cases}


def audio(suite):
    """Whether lemu-<suite> has <guest>-audio cases: its table has an audio column, no idle ones."""
    if f"lemu-{suite}" not in matrix.MATRICES or per_case(suite):
        return False
    return any("audio" in cases for cases in guests(suite).values())


def audio_cell(res):
    """The first open of /dev/audio (solaris-boot-disk.py SERIAL_FAIL): none, logged, or - (not checked)."""
    if res is None or "serial_fail" not in (res.get("metrics") or {}):
        return "-"
    return "**logged**" if res["metrics"]["serial_fail"] else "none"


def yes_no(flags):
    if not flags:
        return "-"
    return "yes" if any(flags) else "**no**"


def idle_cell(res, name):
    if name in matrix.SKIP:
        return "skipped"
    if res is None:
        return "-"
    pct = (res.get("metrics") or {}).get("cpu_pct")
    if res.get("code") == 0:
        return f"{pct}%"
    return (f"{pct}% (**FAIL**)" if pct is not None else "**FAIL**")


def lab_rows(suite, label, runs):
    rows = []
    for g, cases in guests(suite).items():
        results = {kind: load_case(runs, name) for kind, name in cases.items() if name not in matrix.SKIP}
        ran = [r for r in results.values() if r is not None]
        booted = [bool(re.search(r"step \d+: login prompt", r["steps_log"])) for r in ran]
        logged = [r.get("code") == 0 or any(k in (r.get("metrics") or {}) for k in ("boot_s", "login_s", "cpu_pct", "serial_fail"))
                  for r in ran]
        note = matrix.LEMU_NEEDS.get(g, "")
        if not note:
            failed = [(kind, r) for kind, r in results.items() if r is not None and r.get("code") != 0]
            note = "; ".join(f"{kind}: {first_line(r.get('status'))}" for kind, r in failed)
        retried = [kind for kind, r in results.items()
                   if r is not None and r.get("code") == 0 and (r.get("metrics") or {}).get("login_retried")]
        if retried:  # passed, but the first login was refused (scenarios/_login.py)
            note = "; ".join(filter(None, [note, f"login retried once: {', '.join(retried)}"]))
        on = idle_cell(results.get("idle"), cases["idle"]) if "idle" in cases else "-"
        off = idle_cell(results.get("noidle"), cases["noidle"]) if "noidle" in cases else "n/a"
        name = f"{g} ({regression(suite)[g]})" if g in regression(suite) else g
        if audio(suite):
            cell = audio_cell(results.get("audio")) if "audio" in cases else "-"
            rows.append((g, f"| {name} | `{label}` | {yes_no(booted)} | {yes_no(logged)} | {cell} | {note} |"))
            continue
        rows.append((g, f"| {name} | `{label}` | {yes_no(booted)} | {yes_no(logged)} | {on} | {off} | {note} |"))
    return rows


def ffb_note(metrics):
    """What a sun4u-ffb case counted: the OpenGL frames, the shapes and the pictures that differ."""
    note = []
    if "oic_fps" in metrics:
        note.append(f"OpenGL: {metrics['oic_frames']} frames in {metrics['oic_seconds']} s ({metrics['oic_fps']} a second)")
    for what, name in (("poly", "polygons"), ("lines", "lines (known)")):
        counts = [str(metrics[k]) for k in (f"{what}_differ_8", f"{what}_differ_24") if k in metrics]
        if counts:
            note.append(f"{name} that differ: {' and '.join(counts)}")
    if "move_frames" in metrics:
        note.append(f"window moved: {metrics['move_bad']} of {metrics['move_frames']} pictures wrong")
    return "; ".join(note)


def smp_note(metrics):
    """The CPUs, the load and the power-off of an ultra2-smp case, passed or failed on the idle limit, as far as it got."""
    note = ""
    if "cpus" in metrics:
        note += f"; CPUs: {metrics['cpus']}"
    if "rounds" in metrics:
        note += f"; load: {metrics['rounds']} rounds, {metrics.get('errors', '?')} wrong results"
    if "poweroff_s" in metrics:
        note += f"; off in {metrics['poweroff_s']} s"
    return note


def case_rows(suite, label, runs):
    """A row per case of a LEMU_PER_CASE suite: pass, FAIL (and the first status line) or - (didn't run)."""
    rows = []
    for name, *_ in matrix.MATRICES[f"lemu-{suite}"]:
        res = load_case(runs, name)
        if res is None:  # QEMU that refused its command line left its message and no result.json
            why = matrix.start_error(os.path.join(runs, name))
            result, note = ("**FAIL**", first_line(why)) if why else ("-", "")
        elif res.get("code") == 0:
            metrics = res.get("metrics") or {}
            secs, pct = metrics.get("sound_cmd_s"), metrics.get("sound_rate_pct")
            result, note = "pass", (f"play {secs} s" if secs is not None else "")
            if pct is not None:
                note += f", rate {pct}%"
            if suite == "ultra2-smp" and "cpu_pct" in metrics:  # the number that suite is for
                note = f"idle {metrics['cpu_pct']}% of a core"
            if suite == "sun4u-ffb":
                note = ffb_note(metrics)
        else:
            result, note = "**FAIL**", first_line(res.get("status"))
        if suite == "ultra2-smp" and res is not None:
            note += smp_note(res.get("metrics") or {})
        rows.append((name, f"| {name} | `{label}` | {result} | {note} |"))
    return rows


def lab_table(suite, runs):
    """runs: [(label, runs dir)], the branch first: the rows of each guest together, in that order."""
    if per_case(suite):
        order = [name for name, *_ in matrix.MATRICES[f"lemu-{suite}"]]
        rows = sorted((r for label, d in runs for r in case_rows(suite, label, d)), key=lambda r: order.index(r[0]))
        return "\n".join(["| Case | Ref | Result | Notes |", "| --- | --- | --- | --- |", *(r for _, r in rows)])
    order = list(guests(suite))
    rows = [r for label, d in runs for r in lab_rows(suite, label, d)]
    rows.sort(key=lambda r: order.index(r[0]))  # stable: the refs keep their order within a guest
    if audio(suite):
        return "\n".join(["| Guest | Ref | Boot | Login | Audio open: `Couldn't set value` | Notes |",
                          "| --- | --- | --- | --- | --- | --- |", *(r for _, r in rows)])
    return "\n".join([
        f"| Guest | Ref | Boot | Login | Idle host CPU, idle halt on | Idle host CPU, {IDLE_OFF.get(suite, 'off')} "
        "| Notes |", "| --- | --- | --- | --- | --- | --- | --- |", *(r for _, r in rows)])


def free_table(directory, labels=None):
    """labels: role -> ref name (from versions.txt)."""
    labels = labels or {}
    rows = []
    for p in glob.glob(os.path.join(directory, "**", "*.json"), recursive=True):
        try:
            r = json.loads(read(p))
        except (OSError, ValueError):
            continue
        role = r.get("role", "")
        res = "pass" if r.get("result") == "success" else f"**{r.get('result', '?')}**"
        ref = labels.get(role, role or "?")
        rows.append(((r.get("guest", "?"), role != "branch"),
                     f"| {r.get('guest', '?')} | `{ref}` | {r.get('test', '?')} | {res} | {first_line(r.get('status'))} |"))
    if not rows:
        return "(no results)"
    return "\n".join(["| Guest | Ref | Test | Result | Notes |", "| --- | --- | --- | --- | --- |",
                      *(r for _, r in sorted(rows))])


def field(text, key):
    m = re.search(rf"^{re.escape(key)}: (.*)$", text, re.M)
    return m.group(1).strip() if m else ""


def drift_warning(versions):
    """The warning for the top of the summary when the fork's master isn't tenox7/lemu's, else ""."""
    text = next((v for v in versions.values() if field(v, "fork vs upstream")), "")
    drift = field(text, "fork vs upstream")
    if not drift or drift == "identical":
        return ""
    m = re.match(r"behind (\d+), ahead (\d+)", drift)
    how = (f"{m.group(1)} commits behind and {m.group(2)} ahead of" if m else f"different from ({drift})")
    return ("> [!WARNING]\n"
            f"> **The fork's master (hwinther/lemu, {field(text, 'fork master').split()[0][:12]}) is {how} "
            f"tenox7/lemu master ({field(text, 'upstream master').split()[0][:12]}): sync the fork before "
            "quoting this table.** The master rows are the fork's master, not upstream's.")


def report(a):
    versions = {}
    for p in a.versions or []:
        # A ref whose build failed uploads no versions.txt, and with none at all the workflow's
        # versions-*.txt glob comes through unexpanded
        if not os.path.isfile(p):
            continue
        text = read(p).strip()
        versions[field(text, "role") or os.path.basename(p)] = text
    labels = {role: field(text, "ref") for role, text in versions.items()}
    head = versions.get("branch") or versions.get("master") or ""
    commit = field(head, "commit")
    out = []
    warning = drift_warning(versions)
    if warning:
        out += [warning, ""]
    out += [f"## hwinther/lemu `{a.branch}`" + (f" at {commit[:12]}" if commit else "") + " in the wsh-pve sparc lab",
            ""]
    if head and field(head, "fork master"):
        state = field(head, "fork vs upstream")
        out += [f"Baseline: hwinther/lemu master at {field(head, 'fork master').split()[0][:12]}, tenox7/lemu master "
                f"at {field(head, 'upstream master').split()[0][:12]} ({'the same commit' if state == 'identical' else state}).",
                ""]
    out += [CAVEAT, ""]
    if a.lab:
        lab = read(a.lab).strip() if os.path.isfile(a.lab) else "(the lab job left no table)"
        text = matrix.LEMU_PER_CASE[a.suite] if per_case(a.suite) else AUDIO_TEXT if audio(a.suite) else (
                "Boot: reached the login prompt; Login: logged in and ran its commands. Idle: QEMU's host CPU "
                "in % of one core over 60 s of an idle guest; with the halt on the case also checks that the "
                "guest's idle loop was recognised (trace event `sparc64_idle_match` or "
                "`sparc_solaris_idle_match`).")
        if a.suite in matrix.LEMU_EXPECT:
            text += " " + matrix.LEMU_EXPECT[a.suite]
        out += [f"### Installed guests ({a.suite}, stored disks, TCG)", "", text, "", lab, ""]
    if a.free:
        out += ["### Free guests (GitHub-hosted runners, official media)", "", free_table(a.free, labels), ""]
    out += ["### Builds", ""]
    for role in sorted(versions, key=lambda r: r != "branch"):
        out += [f"`{labels.get(role) or role}`:", "", "```", versions[role], "```", ""]
    if not versions:
        out += ["(no versions.txt: no build finished, see the build jobs)", ""]
    return "\n".join(out).rstrip("\n") + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    lab = sub.add_parser("lab")
    lab.add_argument("suite", choices=sorted(m[len("lemu-"):] for m in matrix.MATRICES if m.startswith("lemu-")))
    lab.add_argument("runs", nargs="+", help="<label>=<runs dir>, the branch first")
    rep = sub.add_parser("report")
    rep.add_argument("--branch", required=True)
    rep.add_argument("--versions", nargs="+", help="each ref's versions.txt")
    rep.add_argument("--suite", default="")
    rep.add_argument("--lab", help="lab's output (Markdown file)")
    rep.add_argument("--free", help="directory of the free guests' <name>.json")
    a = p.parse_args()
    if a.cmd == "lab":
        print(lab_table(a.suite, [tuple(r.split("=", 1)) if "=" in r else (r, r) for r in a.runs]))
    else:
        print(report(a), end="")


if __name__ == "__main__":
    main()
