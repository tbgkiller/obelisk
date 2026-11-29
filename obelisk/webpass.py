"""
A sign-in password the owner chooses, for the web UI.

The setup code is random and lives in the container, which is right for claiming a new
install and wrong for coming back to one: it has to be looked up every time a browser
is signed out. A password the owner picks can be typed from memory, so it is the normal
way back in. The setup code keeps working beside it, as the recovery route when the
password is forgotten.

Only a salted scrypt hash is kept, in settings.json under `ui_password`. People reuse
passwords, and that file travels: it is in every backup archive and readable by
anything with the data folder. A hash is useless there; the password itself would not
be.
"""

import base64, hashlib, hmac, secrets

KEY = "ui_password"
MIN_LENGTH = 8
# scrypt's recommended interactive cost. A sign-in is rare, so ~50 ms is no burden.
_N, _R, _P = 2 ** 14, 8, 1


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _hash(password, salt, n, r, p):
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
                          maxmem=64 * 1024 * 1024, dklen=32)


def make(password):
    """The stored form of `password`: scheme, cost, salt and hash in one string."""
    salt = secrets.token_bytes(16)
    return "scrypt$%d$%d$%d$%s$%s" % (_N, _R, _P, _b64(salt),
                                      _b64(_hash(password, salt, _N, _R, _P)))


def check(stored, password):
    """True when `password` matches `stored`. Anything unreadable is a no, never an error."""
    try:
        scheme, n, r, p, salt, want = str(stored or "").split("$")
        if scheme != "scrypt" or not password:
            return False
        got = _hash(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(want))
    except (ValueError, TypeError, MemoryError):
        return False


def is_set(store):
    return bool(str(store.data.get(KEY) or "").strip())


def matches(store, password):
    return is_set(store) and check(store.data.get(KEY), password)


def problem(password, confirm):
    """Why this new password cannot be used, or "" when it can."""
    if len(password) < MIN_LENGTH:
        return "A password needs at least %d characters." % MIN_LENGTH
    if password != confirm:
        return "The two passwords don't match."
    return ""
