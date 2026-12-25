#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
# Copyright (c) 2026 Hans Christian Winther-Sorensen
"""Routing between the exchange's lines: one endpoint config per line from a numbering plan.

Each ISDN line has its own osmo-cc-misdn-endpoint, and an endpoint hands every call from its line
to one Osmo-CC peer (the echo peer, 127.0.0.1:4201). For a call from one line to another, the
calling line's endpoint must send the call to the called line's endpoint instead. libosmo-cc does
this itself: a rule `screen-called-in <number> <number>@<host>:<port>` sends a call to <number> to
that Osmo-CC peer. The called line's endpoint takes the call on its own port, brings its line up
and offers the call to its terminals, and the two endpoints send the B channel to each other as
RTP. Nothing sits between them.

This tool writes those rules. The plan (default /etc/wsh-isdn/lines) has one line per ISDN line:

    # line   port   number [number ...]
    a        4210   1001
    b        4211   1002 1003

For each line it writes <dir>/<line>.conf (default /etc/wsh-isdn), which the unit
wsh-isdn-exchange@<line> passes to its endpoint with --config:

    cc "local 127.0.0.1:4210"                      this line's own Osmo-CC port
    msn 1001                                       the numbers its terminals may send as theirs
    cc "screen-called-in 1002 1002@127.0.0.1:4211" a call to another line's number goes there
    ...

Calls to numbers in no line's list still go to the peer (`--cc "remote ..."` in the unit). The
port is fixed per line, so a line keeps its port when lines are added or removed, and cc-call.py
reaches a line with --endpoint 127.0.0.1:<port>. Only the Python standard library.

    isdn-lines.py [--plan /etc/wsh-isdn/lines] [--dir /etc/wsh-isdn] [--host 127.0.0.1]
                  [--peer-port 4201] [--no-msn] [--check | --print]
"""

import argparse
import os
import re
import sys

HEADER = "# Written by isdn-lines.py from {plan}: edit the plan, not this file."

LINE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
NUMBER = re.compile(r"^[0-9]+$")


class PlanError(ValueError):
    pass


def parse_plan(text, peer_port=4201):
    """[(line, port, [numbers])] from the plan's text; PlanError on any mistake."""
    lines = []
    names, ports, owner = set(), set(), {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        where = f"line {lineno}"
        if len(fields) < 3:
            raise PlanError(f"{where}: need <line> <port> <number> [<number> ...]")
        name, port, numbers = fields[0], fields[1], fields[2:]
        if not LINE_NAME.match(name):
            raise PlanError(f"{where}: line name {name!r}: letters, digits, '_', '-' and '.'")
        if name in names:
            raise PlanError(f"{where}: line {name} twice")
        if not port.isdigit() or not 1024 <= int(port) <= 65535:
            raise PlanError(f"{where}: port {port!r}: a number from 1024 to 65535")
        port = int(port)
        if port == peer_port:
            raise PlanError(f"{where}: port {port} is the Osmo-CC peer's (the echo peer)")
        if port in ports:
            raise PlanError(f"{where}: port {port} twice")
        for number in numbers:
            if not NUMBER.match(number):
                raise PlanError(f"{where}: number {number!r}: digits only")
            if number in owner:
                raise PlanError(f"{where}: number {number} is line {owner[number]}'s already")
            owner[number] = name
        names.add(name)
        ports.add(port)
        lines.append((name, port, numbers))
    if not lines:
        raise PlanError("no lines in the plan")
    return lines


def line_config(lines, name, host="127.0.0.1", msn=True, plan="the plan"):
    """The endpoint config (--config) of one line: its port, its numbers, routes to the others."""
    by_name = {n: (p, nums) for n, p, nums in lines}
    port, numbers = by_name[name]
    out = [HEADER.format(plan=plan),
           f"# Line {name}: {' '.join(numbers)}, Osmo-CC at {host}:{port}",
           f'cc "local {host}:{port}"']
    if msn:
        out += [f"msn {number}" for number in numbers]
    for other, other_port, other_numbers in lines:
        if other == name:
            continue
        out.append(f"# to line {other}")
        out += [f'cc "screen-called-in {number} {number}@{host}:{other_port}"'
                for number in other_numbers]
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", default="/etc/wsh-isdn/lines", help="the numbering plan")
    parser.add_argument("--dir", default="/etc/wsh-isdn", help="where <line>.conf goes")
    parser.add_argument("--host", default="127.0.0.1",
                        help="the address the endpoints listen on (default 127.0.0.1)")
    parser.add_argument("--peer-port", type=int, default=4201,
                        help="the Osmo-CC peer's port, which no line may take (default 4201)")
    parser.add_argument("--no-msn", action="store_true",
                        help="no msn lines: the endpoint takes any calling number from a terminal")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="only check the plan")
    mode.add_argument("--print", action="store_true", help="print the configs, write nothing")
    args = parser.parse_args(argv)
    try:
        with open(args.plan, encoding="utf-8") as f:
            lines = parse_plan(f.read(), args.peer_port)
    except OSError as e:
        print(f"isdn-lines.py: {e}", file=sys.stderr)
        return 1
    except PlanError as e:
        print(f"isdn-lines.py: {args.plan}: {e}", file=sys.stderr)
        return 1
    for name, port, numbers in lines:
        text = line_config(lines, name, args.host, not args.no_msn, args.plan)
        path = os.path.join(args.dir, f"{name}.conf")
        if args.check:
            print(f"{name}: port {port}, numbers {' '.join(numbers)}")
        elif args.print:
            print(f"==> {path} <==")
            print(text, end="")
        else:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, path)
            print(f"{path}: port {port}, numbers {' '.join(numbers)}, "
                  f"routes to {sum(len(n) for o, _, n in lines if o != name)} numbers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
