"""The account and password answer at a guest's serial login prompt, shared by every guest's login()
(_sparc32, _sparc64, _redhat, _debian, _debian13, _netbsd, _openbsd, _freebsd, _sunos4, _tribblix,
_solaris_fb).

login(1) prints `Password:` before it turns echo off with TCSAFLUSH, which drops any input already
queued: a password typed as soon as the prompt shows can lose its first characters, the guest echoes
them and answers `Login incorrect` (seen on Red Hat 6.2 on sun4m when a slower boot moved the timing).
So the password waits PASSWORD_DELAY after its prompt, and a login that ends at `Login incorrect` or
at the next login prompt instead of the shell is tried once more, user and password. A retry that
gets in is recorded as `login_retried: 1` in the run's metrics (result.json, the matrix summary, the
LEMU summary's notes); a second refusal fails the run as before.

Standard library only: tests/test_login.py runs it against a scripted console.
"""
import time

# Seconds between the password prompt and the password: longer than login(1) takes from printing the
# prompt to its TCSAFLUSH on the slowest guests seen (Red Hat 6.2 on sun4m under a loaded host).
PASSWORD_DELAY = 1.0
PASSWORD_PROMPT = r"[Pp]assword: ?$"
INCORRECT = r"Login incorrect"
ATTEMPTS = 2  # the first try and one retry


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
