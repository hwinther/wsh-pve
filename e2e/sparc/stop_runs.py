#!/usr/bin/env python3
"""Run scenarios/solaris-stop.py in an order fixed beforehand, one run at a time, each on a fresh sparse
copy of a read-only base image:

    stop_runs.py --order order.json --base <base image> --runs <dir> [--order-sha256 <hex>] [--only <id>]
    stop_runs.py ... --dry-run     # the checks and the commands, nothing run or written

The order file (JSON) holds every run's variables, the arms and the runs in their order:

    {"vars": {"STEP": "stop", "METHOD": "stop-a", "VGA": "cg3", "MACHINE": "SS-600MP", ...},
     "arms": {"A": {}, "B": {"OPENWIN": "1"}, "C": {"WRITES": "1"}, "D": {"LOAD": "1"},
              "E": {"LOAD": "1", "LOAD_STOP": "10"}},
     "runs": [{"id": "r01", "arm": "C", "block": 1}, {"id": "r02", "arm": "A", "block": 1}, ...]}

A run's evidence is <runs>/<id>/ (lab.py's output, lab.log, driver.json); its variables are the
file's `vars`, then its arm's, then DISK (<runs>/<id>/disk.raw, removed after the run unless
--keep-working-copy), PRE (<runs>/<id>/pre.raw), BASE, RUN_ID, ARM and FREE_FLOOR_GB, which the file
may not set. The driver runs the runs whose directory doesn't exist yet, in the file's order, and stops
after the last one or at the first refusal.

Secrets (names ending in PASSWORD, _KEY or SECRET, as lab.py's SECRET_VARS) may not be in the file:
`--secret-env ROOT_PASSWORD` takes that variable from the driver's environment variable of the same
name, and driver.json and the --dry-run output show it as ***.

Refused before anything starts (nothing written): a file that doesn't parse or check out, a sha256 that
isn't --order-sha256, a missing base, --only <id> for a run that isn't listed, has run already or isn't
the next one, a start between --quiet-start and --quiet-end (UTC), and a first run that would be
refused below. Refused before a run (written as `interrupted` in <runs>/<id>/result.json, then the
driver stops; the runs after it are left alone and listed): a start between --last-start and
--quiet-end, less than --free-floor-gb free in --runs before the copy, and, at the first run of a new
block, more than --hard-stop-hours since the driver started. A run directory is never reused: no run is
repeated.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RESERVED = ("DISK", "PRE", "BASE", "RUN_ID", "ARM", "FREE_FLOOR_GB")
INTERRUPTED = 4  # result.json "code" of a run the driver refused (lab.py's codes are 0-3)
SECRET = re.compile(r"(PASSWORD|_KEY|SECRET)$")  # as lab.py's SECRET_VARS


class Refused(Exception):
    pass


def hhmm(text):
    """'04:15' -> datetime.time; argparse type."""
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", text)
    if not m:
        raise argparse.ArgumentTypeError(f"{text}: HH:MM (UTC)")
    return datetime.time(int(m.group(1)), int(m.group(2)))


def in_window(t, start, end):
    """Whether the time of day `t` is in [start, end), a window that may wrap past midnight."""
    return start <= t < end if start <= end else t >= start or t < end


def load_order(path):
    """The checked order file and its sha256; Refused names what is wrong."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        order = json.loads(raw)
    except ValueError as e:
        raise Refused(f"{path}: not JSON ({e})") from None
    if not isinstance(order, dict) or set(order) - {"vars", "arms", "runs", "note"}:
        raise Refused(f"{path}: an object with vars, arms and runs (and a note) only")
    variables, arms, runs = order.get("vars", {}), order.get("arms"), order.get("runs")
    if not isinstance(arms, dict) or not arms or not isinstance(runs, list) or not runs:
        raise Refused(f"{path}: needs arms and runs")
    for where, vs in [("vars", variables)] + [(f"arm {a}", x) for a, x in arms.items()]:
        if not isinstance(vs, dict) or not all(isinstance(k, str) and isinstance(x, str) for k, x in vs.items()):
            raise Refused(f"{path}: {where}: names and values must be strings")
        bad = sorted(set(vs) & set(RESERVED))
        if bad:
            raise Refused(f"{path}: {where} sets {', '.join(bad)}, which the driver sets")
        secret = sorted(k for k in vs if SECRET.search(k))
        if secret:
            raise Refused(f"{path}: {where} sets {', '.join(secret)}: secrets come from --secret-env, "
                          "never from the order file")
    seen = set()
    for r in runs:
        if not isinstance(r, dict) or set(r) - {"id", "arm", "block"} or "id" not in r or "arm" not in r:
            raise Refused(f"{path}: each run is {{id, arm[, block]}}: {r!r}")
        if not isinstance(r["id"], str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", r["id"]):
            raise Refused(f"{path}: run id {r['id']!r}: letters, digits, - and _")
        if r["id"] in seen:
            raise Refused(f"{path}: run {r['id']} is listed twice")
        if r["arm"] not in arms:
            raise Refused(f"{path}: run {r['id']}: no arm {r['arm']!r}")
        seen.add(r["id"])
    return order, hashlib.sha256(raw).hexdigest()


def done_ids(order, runs_dir):
    """The runs that have a directory: started once, whatever their result."""
    return {r["id"] for r in order["runs"] if os.path.exists(os.path.join(runs_dir, r["id"]))}


def pending(order, done, only=None):
    """The runs still to do, in order; with `only`, that run, which must be listed and next."""
    left = [r for r in order["runs"] if r["id"] not in done]
    if only is None:
        return left
    if only not in {r["id"] for r in order["runs"]}:
        raise Refused(f"run {only} isn't in the order file")
    if only in done:
        raise Refused(f"run {only} has run already (its directory exists); runs aren't repeated")
    if left[0]["id"] != only:
        raise Refused(f"run {only} isn't the next one: {left[0]['id']} is")
    return left[:1]


def start_refusal(now, a):
    if in_window(now.time(), a.quiet_start, a.quiet_end):
        return f"no start between {a.quiet_start:%H:%M} and {a.quiet_end:%H:%M} UTC (it is {now:%H:%M})"
    return None


def run_refusal(now, a):
    if in_window(now.time(), a.last_start, a.quiet_end):
        return f"no new run between {a.last_start:%H:%M} and {a.quiet_end:%H:%M} UTC (it is {now:%H:%M})"
    return None


def floor_refusal(free_bytes, floor_gb):
    if free_bytes < floor_gb * 1e9:
        return f"{free_bytes / 1e9:.1f} GB free, below the floor of {floor_gb:g} GB"
    return None


def hard_stop_refusal(run, previous, elapsed_s, hours):
    """At the first run of a new block only: more than `hours` since the driver started."""
    if previous is None or not hours or run.get("block") == previous.get("block"):
        return None
    if elapsed_s > hours * 3600:
        return f"hard stop: {elapsed_s / 3600:.1f} h since the start, more than {hours:g} h, at the end of a block"
    return None


def run_vars(order, run, a):
    out = os.path.join(a.runs, run["id"])
    return {**order["vars"], **order["arms"][run["arm"]], "DISK": os.path.join(out, "disk.raw"),
            "PRE": os.path.join(out, "pre.raw"), "BASE": a.base, "RUN_ID": run["id"], "ARM": run["arm"],
            "FREE_FLOOR_GB": f"{a.free_floor_gb:g}", **{k: os.environ.get(k, "") for k in a.secret_env}}


def command(order, run, a):
    cmd = [sys.executable, os.path.join(HERE, "lab.py"), "run", a.scenario, "--out", os.path.join(a.runs, run["id"])]
    return cmd + [x for k, val in run_vars(order, run, a).items() for x in ("--var", f"{k}={val}")]


def shown(cmd):
    """The command with the values of secret variables replaced, for driver.json and the log."""
    out = []
    for x in cmd:
        k, eq, val = x.partition("=")
        out.append(f"{k}=***" if eq and val and SECRET.search(k) else x)
    return out


def existing(path):
    """`path`, or its nearest parent that exists (for the free space before --runs is made)."""
    path = os.path.abspath(path)
    while not os.path.exists(path) and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return path


def utc(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


def interrupt(a, run, reason, now, digest):
    out = os.path.join(a.runs, run["id"])
    os.makedirs(out)
    write_json(os.path.join(out, "result.json"), {"status": f"interrupted: refused: {reason}", "code": INTERRUPTED,
                                                  "elapsed": 0})
    write_json(os.path.join(out, "driver.json"), {"run_id": run["id"], "arm": run["arm"], "block": run.get("block"),
                                                  "order_sha256": digest, "refused": reason, "utc": utc(now)})


def lab_run(cmd, out, timeout):
    """lab.py run; its exit code (or None after the timeout)."""
    with open(os.path.join(out, "lab.log"), "w", encoding="utf-8") as log:
        try:
            return subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            return None


def sparse_copy(src, dst):
    subprocess.run(["cp", "--sparse=always", src, dst], check=True)


def run_one(order, run, a, digest, clock, runner, copier=sparse_copy):
    out = os.path.join(a.runs, run["id"])
    os.makedirs(out)
    cmd = command(order, run, a)
    info = {"run_id": run["id"], "arm": run["arm"], "block": run.get("block"), "order_sha256": digest,
            "start_utc": utc(clock()), "command": shown(cmd)}
    write_json(os.path.join(out, "driver.json"), info)
    copier(a.base, os.path.join(out, "disk.raw"))
    info["lab_exit"] = runner(cmd, out, a.timeout)
    info["end_utc"] = utc(clock())
    if info["lab_exit"] is None:
        info["timed_out_after_s"] = a.timeout
    if not a.keep_working_copy and os.path.exists(os.path.join(out, "disk.raw")):
        os.unlink(os.path.join(out, "disk.raw"))
        info["working_copy"] = "removed"
    write_json(os.path.join(out, "driver.json"), info)
    return info


def drive(a, clock=None, free=None, runner=lab_run, copier=sparse_copy, timer=time.monotonic, log=print):
    """The driver; returns its exit code: 0 every listed run done, 1 stopped at a refusal before a run
    (written as interrupted), 2 refused to start (nothing written)."""
    clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))
    free = free or (lambda d: shutil.disk_usage(d).free)
    try:
        order, digest = load_order(a.order)
        if a.order_sha256 and a.order_sha256.lower() != digest:
            raise Refused(f"{a.order}: sha256 {digest}, not --order-sha256 {a.order_sha256}")
        if not os.path.isfile(a.base):
            raise Refused(f"base image {a.base} doesn't exist")
        for k in a.secret_env:
            if not SECRET.search(k):
                raise Refused(f"--secret-env {k}: not a secret's name (PASSWORD, _KEY or SECRET at the end)")
            if not os.environ.get(k):
                raise Refused(f"--secret-env {k}: the environment variable {k} isn't set")
        todo = pending(order, done_ids(order, a.runs), a.only)
        if not todo:
            log("every run in the order file has a directory: nothing to do")
            return 0
        now = clock()
        why = (start_refusal(now, a) or run_refusal(now, a)
               or floor_refusal(free(existing(a.runs)), a.free_floor_gb))
        if why:
            raise Refused(why)
    except Refused as e:
        log(f"refused: {e}")
        return 2
    log(f"order {a.order} sha256 {digest}; {len(todo)} to run, next {todo[0]['id']}")
    if not a.dry_run:
        os.makedirs(a.runs, exist_ok=True)
    t0, previous = timer(), None
    for i, run in enumerate(todo):
        now = clock()
        why = (run_refusal(now, a) or floor_refusal(free(existing(a.runs)), a.free_floor_gb)
               or hard_stop_refusal(run, previous, timer() - t0, a.hard_stop_hours))
        if why:
            if not a.dry_run:
                interrupt(a, run, why, now, digest)
            rest = " ".join(r["id"] for r in todo[i + 1:]) or "none"
            log(f"{run['id']}: interrupted: refused: {why}; not started after it: {rest}")
            return 1
        if a.dry_run:
            log(f"{run['id']} (arm {run['arm']}): " + " ".join(shown(command(order, run, a))))
        else:
            info = run_one(order, run, a, digest, clock, runner, copier)
            log(f"{run['id']}: lab.py exit {info['lab_exit']}")
        previous = run
    return 0


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--order", required=True, help="the order file (JSON)")
    p.add_argument("--order-sha256", default="", help="refuse unless the order file has this sha256")
    p.add_argument("--base", required=True, help="the base image (read only; each run gets a sparse copy)")
    p.add_argument("--runs", required=True, help="output directory, one subdirectory per run id")
    p.add_argument("--only", help="run just this run, which must be the next one")
    p.add_argument("--scenario", default=os.path.join(HERE, "scenarios", "solaris-stop.py"))
    p.add_argument("--quiet-start", type=hhmm, default=hhmm("04:15"), help="no start from (UTC; 04:15)")
    p.add_argument("--quiet-end", type=hhmm, default=hhmm("04:45"), help="until (UTC; 04:45)")
    p.add_argument("--last-start", type=hhmm, default=hhmm("03:55"),
                   help="no new run from this time until --quiet-end (UTC; 03:55)")
    p.add_argument("--free-floor-gb", type=float, default=15.0, help="GB (10^9 bytes) free before each copy (15)")
    p.add_argument("--hard-stop-hours", type=float, default=9.0, help="checked at block ends only; 0 = none (9)")
    p.add_argument("--timeout", type=int, default=2400, help="seconds per run (2400)")
    p.add_argument("--keep-working-copy", action="store_true", help="keep <runs>/<id>/disk.raw after the run")
    p.add_argument("--dry-run", action="store_true", help="checks and commands only; nothing run or written")
    p.add_argument("--secret-env", action="append", default=[], metavar="NAME",
                   help="a secret variable (e.g. ROOT_PASSWORD) from the environment variable NAME; shown as ***")
    return p


def main(argv=None):
    return drive(parser().parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
