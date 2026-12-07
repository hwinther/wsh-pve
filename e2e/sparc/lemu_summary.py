#!/usr/bin/env python3
"""The summary of a LEMU branch's run (.github/workflows/sparc-lab-lemu.yml, README "LEMU branches"),
in Markdown, for the owner to paste into the LEMU pull request.

    lemu_summary.py lab <suite> <runs dir>
    lemu_summary.py report --branch B --versions versions.txt [--suite S] [--lab lab.md] [--free DIR]

`lab`: a row per guest from the cases of matrix.py's lemu-<suite> matrix in <runs dir> (their
result.json and steps.log): booted to the login prompt, logged in, and the idle host CPU with the idle
halt on (<guest>-idle) and off (<guest>-noidle). Guests in matrix.LEMU_NEEDS say which OpenBIOS patch
they need. Only the first line of a failed case's status goes into the table, as in matrix.py's.

`report`: the whole summary: the firmware caveat, the lab table (`lab`'s output, when the lab job ran),
the free guests on GitHub-hosted runners (DIR: one <name>.json per job, {"guest", "test", "result",
"status"}) and what was built (versions.txt: branch, commit, both --version lines, the sha256 of the
binaries and of each firmware file).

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

CAVEAT = ("**Firmware:** every guest ran with the branch's own `pc-bios` images (stock OpenBIOS), not the "
          "lab's patched OpenBIOS (`openbios/patches` in hwinther/wsh-pve). A guest marked \"needs OpenBIOS "
          "patch NNNN\" doesn't boot with stock OpenBIOS (the kernel needs the fix, or its stored disk was "
          "installed under the patched firmware's device names) and is expected to fail until LEMU carries "
          "that patch; its failure says nothing about this branch.")
IDLE_OFF = {"sun4u": "`-M sun4u,idle-halt=off`", "sun4m": "`-M SS-5,solaris-idle=off`"}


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


def guests(suite):
    """The guests of lemu-<suite> in matrix order, each with its case names by kind (boot, idle, noidle)."""
    out = {}
    for name, *_ in matrix.MATRICES[f"lemu-{suite}"]:
        g, kind = re.match(r"^(.+)-(boot|idle|noidle)$", name).groups()
        out.setdefault(g, {})[kind] = name
    return out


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


def lab_table(suite, runs):
    rows = []
    for g, cases in guests(suite).items():
        results = {kind: load_case(runs, name) for kind, name in cases.items() if name not in matrix.SKIP}
        ran = [r for r in results.values() if r is not None]
        booted = [bool(re.search(r"step \d+: login prompt", r["steps_log"])) for r in ran]
        logged = [r.get("code") == 0 or any(k in (r.get("metrics") or {}) for k in ("boot_s", "login_s", "cpu_pct"))
                  for r in ran]
        note = matrix.LEMU_NEEDS.get(g, "")
        if not note:
            failed = [(kind, r) for kind, r in results.items() if r is not None and r.get("code") != 0]
            note = "; ".join(f"{kind}: {first_line(r.get('status'))}" for kind, r in failed)
        on = idle_cell(results.get("idle"), cases["idle"]) if "idle" in cases else "-"
        off = idle_cell(results.get("noidle"), cases["noidle"]) if "noidle" in cases else "n/a"
        rows.append(f"| {g} | {yes_no(booted)} | {yes_no(logged)} | {on} | {off} | {note} |")
    return "\n".join([
        f"| Guest | Boot | Login | Idle host CPU, idle halt on | Idle host CPU, {IDLE_OFF.get(suite, 'off')} | Notes |",
        "| --- | --- | --- | --- | --- | --- |", *rows])


def free_table(directory):
    rows = []
    for p in sorted(glob.glob(os.path.join(directory, "**", "*.json"), recursive=True)):
        try:
            r = json.loads(read(p))
        except (OSError, ValueError):
            continue
        res = "pass" if r.get("result") == "success" else f"**{r.get('result', '?')}**"
        rows.append(f"| {r.get('guest', '?')} | {r.get('test', '?')} | {res} | {first_line(r.get('status'))} |")
    if not rows:
        return "(no results)"
    return "\n".join(["| Guest | Test | Result | Notes |", "| --- | --- | --- | --- |", *rows])


def report(a):
    versions = read(a.versions).strip() if a.versions else "(no versions.txt)"
    commit = re.search(r"^commit: (\w+)", versions, re.M)
    out = [f"## hwinther/lemu `{a.branch}`" + (f" at {commit.group(1)[:12]}" if commit else "")
           + " in the wsh-pve sparc lab", "", CAVEAT, ""]
    if a.lab:
        lab = read(a.lab).strip() if os.path.isfile(a.lab) else "(the lab job left no table)"
        out += [f"### Installed guests ({a.suite}, stored disks, TCG)", "",
                "Boot: reached the login prompt; Login: logged in and ran its commands. Idle: QEMU's host CPU "
                "in % of one core over 60 s of an idle guest; with the halt on the case also checks that the "
                "guest's idle loop was recognised (trace event `sparc64_idle_match` or "
                "`sparc_solaris_idle_match`).", "", lab, ""]
    if a.free:
        out += ["### Free guests (GitHub-hosted runners, official media)", "", free_table(a.free), ""]
    out += ["### Build", "", "```", versions, "```"]
    return "\n".join(out) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    lab = sub.add_parser("lab")
    lab.add_argument("suite", choices=sorted(m[len("lemu-"):] for m in matrix.MATRICES if m.startswith("lemu-")))
    lab.add_argument("runs")
    rep = sub.add_parser("report")
    rep.add_argument("--branch", required=True)
    rep.add_argument("--versions")
    rep.add_argument("--suite", default="")
    rep.add_argument("--lab", help="lab's output (Markdown file)")
    rep.add_argument("--free", help="directory of the free guests' <name>.json")
    a = p.parse_args()
    print(lab_table(a.suite, a.runs) if a.cmd == "lab" else report(a))


if __name__ == "__main__":
    main()
