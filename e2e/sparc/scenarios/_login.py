"""The account and password answer at a guest's serial login prompt, shared by every guest's login()
(_sparc32, _sparc64, _redhat, _debian, _debian13, _netbsd, _openbsd, _freebsd, _sunos4, _tribblix,
_solaris_fb).

login(1) prints `Password:` before it turns echo off with TCSAFLUSH, which drops any input already
queued: a password typed as soon as the prompt shows can lose its first characters, the guest echoes
them and answers `Login incorrect` (seen on Red Hat 6.2 on sun4m when a slower boot moved the timing).
So the password waits PASSWORD_DELAY after its prompt, and a login that ends at `Login incorrect` or
at the next login prompt instead of the shell is tried once more, user and password. A retry that
gets in is recorded as `login_retried: 1` in the run's metrics (result.json, the matrix summary, the
LEMU summary's notes); a second refusal fails the run as before. A login prompt match counts as a
refusal only when it is a fresh prompt (fresh_prompt(): nothing follows it once the console is
quiet), so "Last login: ..." or syslog's "<host> login: ROOT LOGIN ..." cut off right after
"login: " doesn't (the netbsd93-sparc first boot on PR #661).

Standard library only: tests/test_login.py runs it against a scripted console.
"""
import time

# Seconds between the password prompt and the password: longer than login(1) takes from printing the
# prompt to its TCSAFLUSH on the slowest guests seen (Red Hat 6.2 on sun4m under a loaded host).
PASSWORD_DELAY = 1.0
PASSWORD_PROMPT = r"[Pp]assword: ?$"
INCORRECT = r"Login incorrect"
ATTEMPTS = 2  # the first try and one retry
# A login prompt pattern (`login: ?$`) also matches "login: " inside a line that is still arriving:
# "Last login: <date>", syslog's "<host> login: ROOT LOGIN ...", cut off at the end of what has come
# so far ($ matches there). A real prompt is the last thing on the console: it counts only when
# nothing but white space follows it once the console has been quiet for PROMPT_SETTLE seconds.
PROMPT_SETTLE = 2.0
POLL = 0.5
SETTLE_MAX = 30.0  # a console that never goes quiet: decide after this long


def answer(m, user, password, ok, login_prompt, password_prompt=PASSWORD_PROMPT, timeout=120,
           password_timeout=60, password_optional=False, password_delay=PASSWORD_DELAY):
    """Type `user` at the login prompt the caller has just matched, then `password` at its prompt
    (`password_delay` seconds after it), and wait for one of `ok` (a regex or a list: the shell prompt,
    a forced password change...). Returns the index into `ok` that matched.

    Without `password` no password prompt is awaited; with `password_optional` (a guest that asks only
    when the account has one) a password prompt or `ok` may come first, and the prompt gets `password`
    (empty or not). `Login incorrect` or a new `login_prompt` instead of `ok` retries the whole login
    once (metrics["login_retried"] = 1); a second time raises AssertionError."""
    ok = [ok] if isinstance(ok, str) else list(ok)
    for attempt in range(1, ATTEMPTS + 1):
        m.send(f"{user}\r")
        if password or password_optional:
            pats = [password_prompt] + (ok + [INCORRECT, login_prompt] if password_optional else [])
            i = m.expect_any(pats, password_timeout if not password_optional else timeout)
            if i == 0:
                time.sleep(password_delay)  # login(1) flushes typed input when it turns echo off
                m.send(f"{password}\r")
                i = None
            else:
                i -= 1
        else:
            i = None
        if i is None:
            i = m.expect_any(ok + [INCORRECT, login_prompt], timeout)
        while i == len(ok) + 1 and not fresh_prompt(m):
            m.log("login: 'login:' inside a line, not a prompt; still waiting for the shell")
            i = m.expect_any(ok + [INCORRECT, login_prompt], timeout)
        if i < len(ok):
            if attempt > 1:
                m.metrics["login_retried"] = 1
                m.log("login: the retry got in")
            return i
        refused = "Login incorrect" if i == len(ok) else "a new login prompt"
        if i == len(ok):
            m.expect(login_prompt, timeout)  # the prompt for the next try
        m.snap(f"login refused ({refused}), attempt {attempt}")
        if attempt == ATTEMPTS:
            raise AssertionError(f"{user}'s login was refused twice ({refused})")
        m.log(f"login: {refused} instead of the shell; trying once more")
        time.sleep(1)
    raise AssertionError("unreachable")


def fresh_prompt(m, settle=PROMPT_SETTLE):
    """Whether the login prompt just matched (it ends at m.pos) is a prompt waiting for input: once the
    console has been quiet for `settle` seconds (at most SETTLE_MAX), nothing but white space follows
    it. Doesn't move m.pos: when it isn't a prompt, the caller keeps matching after it."""
    quiet_polls, size = 0, len(m.text)
    for _ in range(int(SETTLE_MAX / POLL)):
        if quiet_polls * POLL >= settle:
            break
        time.sleep(POLL)
        n = len(m.text)
        quiet_polls = quiet_polls + 1 if n == size else 0
        size = n
    return not m.text[m.pos:].strip()
