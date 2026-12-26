#!/usr/bin/env python3
"""isp-services.py: the FreeBSD ISP's services as one of its callers uses them, over the PPP call that
isp-services.sh made: its name server, web and user pages, mail between two users, FTP (publishing a
page), news, the proxy to the archived web, and chat. Standard library only. TAP-style lines; exit 1
when any check fails. Environment: ISP_ADDR, ISP_DOMAIN, ISP_USERS (name:password name:password)."""
import ftplib
import io
import os
import poplib
import smtplib
import socket
import subprocess
import sys
import time
import urllib.request

ADDR, DOMAIN = os.environ["ISP_ADDR"], os.environ["ISP_DOMAIN"]
(ALICE, ALICE_PW), (BOB, BOB_PW) = (u.split(":") for u in os.environ.get("ISP_USERS", "alice:alice-isp bob:bob-isp").split())
STAMP = f"isp-services-{int(time.time())}"
results = []


def check(name):
    def run(f):
        try:
            said = f()
            results.append(True)
            print(f"ok {len(results)} - {name}" + (f" ({said})" if said else ""), flush=True)
        except Exception as e:
            results.append(False)
            print(f"not ok {len(results)} - {name}: {type(e).__name__}: {str(e)[:300]}", flush=True)
    return run


def dig(name):
    return subprocess.run(["dig", f"@{ADDR}", "+short", "+time=5", name, "A"], capture_output=True, text=True,
                          check=True).stdout.split()


def get(url, proxy=None):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy} if proxy else {}))
    return opener.open(url, timeout=30).read().decode("latin-1")


class Lines:
    """A line-based protocol on a socket (news, chat)."""

    def __init__(self, port):
        self.s = socket.create_connection((ADDR, port), 20)
        self.s.settimeout(20)
        self.f = self.s.makefile("rb")

    def send(self, *lines):
        self.s.sendall("".join(line + "\r\n" for line in lines).encode("latin-1"))

    def until(self, *words):
        """The first line that holds all the words; answers the chat server's PING on the way."""
        last = ""
        while True:
            line = self.f.readline().decode("latin-1").rstrip()
            if not line:
                raise EOFError(f"closed before {words}, after {last!r}")
            last = line
            if line.startswith("PING"):
                self.send("PONG" + line[4:])
            if all(w in line for w in words):
                return line


@check("DNS: the ISP's own names")
def _():
    got = dig(f"www.{DOMAIN}")
    assert ADDR in got, got


@check("DNS: other names, through the gateway")
def _():
    got = dig("www.example.com")
    assert got, "no answer"
    return got[-1]


@check("web: the home page by name")
def _():
    assert "RETRO-ISP-HOMEPAGE" in get(f"http://www.{DOMAIN}/")


@check("web: a user's page")
def _():
    assert f"{ALICE}'s home page" in get(f"http://www.{DOMAIN}/~{ALICE}/")


@check("mail: one user to another by SMTP, read by POP3")
def _():
    with smtplib.SMTP(f"mail.{DOMAIN}", 25, "caller", 30) as s:
        s.sendmail(f"{ALICE}@{DOMAIN}", [f"{BOB}@{DOMAIN}"], f"Subject: {STAMP}\r\n\r\nHello from {ALICE}.\r\n")
    for _ in range(10):
        p = poplib.POP3(f"pop.{DOMAIN}", 110, 30)
        p.user(BOB)
        p.pass_(BOB_PW)
        for n in range(1, p.stat()[0] + 1):
            if f"Subject: {STAMP}".encode() in p.retr(n)[1]:
                p.dele(n)
                p.quit()
                return
        p.quit()
        time.sleep(2)
    raise AssertionError("the message did not arrive")


@check("mail: a wrong POP3 password is refused")
def _():
    p = poplib.POP3(ADDR, 110, 30)
    p.user(BOB)
    try:
        p.pass_("wrong")
    except (poplib.error_proto, OSError):
        return
    raise AssertionError("it was taken")


@check("FTP: a user publishes a page")
def _():
    with ftplib.FTP(f"ftp.{DOMAIN}", ALICE, ALICE_PW, timeout=30) as f:
        f.cwd("public_html")
        f.storbinary("STOR new.html", io.BytesIO(f"<html>{STAMP}</html>".encode()))
    assert STAMP in get(f"http://www.{DOMAIN}/~{ALICE}/new.html")


@check("FTP: anonymous")
def _():
    out = []
    with ftplib.FTP(ADDR, timeout=30) as f:
        f.login()
        f.retrlines("RETR pub/README", out.append)
    assert out, "empty"


@check("news: post to a local group and read it back")
def _():
    n = Lines(119)
    n.until("20")
    n.send("MODE READER")
    n.until("20")
    n.send("POST")
    n.until("340")
    n.send(f"From: {ALICE}@{DOMAIN}", "Newsgroups: retro.general", f"Subject: {STAMP}", "", "First post!", ".")
    n.until("240")
    for _ in range(10):
        n.send("GROUP retro.general")
        last = n.until("211").split()[3]
        if last != "0":
            n.send(f"HEAD {last}")
            head = n.until("Subject:")
            assert STAMP in head, head
            return
        time.sleep(1)
    raise AssertionError("the article is not in the group")


@check("proxy: the archived web through the ISP's Squid")
def _():
    assert "RETRONET-FIXTURE-1999" in get("http://www.example.com/", f"http://proxy.{DOMAIN}:3128")


@check("chat: two users on a channel")
def _():
    users = []
    for nick in ("alice1", "bob1"):
        if users:
            time.sleep(12)  # ircd-hybrid throttles a second connection from the same address within 10 s
        c = Lines(6667)
        users.append(c)
        c.send(f"NICK {nick}", f"USER {nick} 0 * :{nick}")
        c.until(" 001 ")
        c.send("JOIN #retro")
        c.until(" 366 ")
    a, b = users
    a.send(f"PRIVMSG #retro :{STAMP}")
    b.until("PRIVMSG #retro", STAMP)


print(f"1..{len(results)}")
if not all(results):
    print(f"# {results.count(False)} of {len(results)} failed")
    sys.exit(1)
print(f"# all {len(results)} passed")
