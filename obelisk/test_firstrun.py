"""First-run behaviour: starting the container is the whole setup.
   python3 -m obelisk.test_firstrun"""
# Fixture values here are deliberately synthetic - no real cluster's ids, times or
# timezone belong in a public repo. The one exception is mod id 929110: the product
# checks that specific public id to enforce stacking-mod load order, so a test of
# that rule has to use the real one.
import json, os, shutil, sys, tempfile

from .firstrun import bootstrap
from .settings import Store
from . import install as _install

# The machine these tests run on is not part of what they test. bootstrap() works out
# the cluster's data path from the container it finds itself in: it asks Docker about
# its own mounts, and failing that it reads /proc/self/mountinfo. Left alone, that is
# the test runner's Docker and the test runner's mount table - so "a boot with no env
# keeps the last known mount" passed or failed on whether the runner happened to have
# something bind-mounted outside the system paths. It failed on every run in a
# development container with /mnt/skills mounted, and on 29 November it failed in CI
# on a run whose diff did not touch this code. Both are handed in here: no Docker, and
# an empty mount table. What a real mount table does is test_install's subject.
_install._inspector = lambda fmt: (lambda name: (1, ""))
_install.MOUNTINFO = os.path.join(tempfile.mkdtemp(), "no-such-mountinfo")

fails = []
def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
    if not cond: fails.append(name)

# ---- a brand-new install needs nothing but the container starting
d = tempfile.mkdtemp()
store, created, code = bootstrap(d, environ={})
check("creates its own store", created and os.path.isfile(os.path.join(d, "settings.json")))
check("issues a one-time setup code", bool(code) and len(code) >= 10, code)
check("the code is the admin token", store.get("admin_token") == code)
check("store is written 0600", oct(os.stat(store.path).st_mode)[-3:] == "600")
check("nothing had to be pre-filled by hand", store.get("session_prefix") == "")
check("says what is still needed", [b["key"] for b in store.readiness()] == ["admin_password"],
      store.readiness())

# ---- restarting must not re-issue a code or clobber anything
store.patch({"admin_password": "chosen", "session_prefix": "MINE"}); store.save()
store2, created2, code2 = bootstrap(d, environ={})
check("second start does not re-create", not created2)
# The code is re-offered on a restart, but only until somebody has actually signed in.
# It used to print on exactly one boot, so a log that had scrolled was a locked door -
# while the setup page promised that restarting would show it again. The safety property
# is that no NEW code is issued; showing the existing one to somebody still in setup
# gives away nothing they are not already entitled to.
check("second start issues no NEW code", code2 == code, (code, code2))
check("but it does re-offer the existing one while setup is unfinished",
      code2 is not None)
check("settings survive a restart", store2.get("session_prefix") == "MINE")
check("admin token is unchanged", store2.get("admin_token") == code)
shutil.rmtree(d)

# ---- upgrading an existing env-configured stack carries settings across
d = tempfile.mkdtemp()
legacy = {"SESSION_PREFIX": "OLD", "MOD_IDS": "929110,222222", "MAX_PLAYERS": "42",
          "SERVER_ADMIN_PASSWORD": "fromenv", "CLUSTER_ID": "oldcluster",
          "WIPE_TIMES": "03:15", "TZ": "Etc/UTC"}
store, created, code = bootstrap(d, environ=legacy)
check("imports an existing stack's settings", store.get("session_prefix") == "OLD")
check("imports the mod list", store.get("mod_ids") == "929110,222222")
check("imports a number correctly", store.get("max_players") == 42)
check("imports the admin password", store.get("admin_password") == "fromenv")
check("imports a setting Obelisk now owns", store.get("wipe_times") == "03:15")
check("an imported cluster needs nothing more", store.readiness() == [], store.readiness())
shutil.rmtree(d)

# ---- one bad legacy value must not stop the container booting
d = tempfile.mkdtemp()
store, created, code = bootstrap(d, environ={"SESSION_PREFIX": "OK", "MAX_PLAYERS": "not-a-number"})
check("a bad legacy value doesn't block startup", store.get("session_prefix") == "OK")
check("the bad value falls back to the default", store.get("max_players") == 70)
shutil.rmtree(d)

# ---- an operator who set their own token keeps it, and gets no setup code
d = tempfile.mkdtemp()
s = Store(os.path.join(d, "settings.json")); s.patch({"admin_token": "mine"}); s.save()
store, created, code = bootstrap(d, environ={})
check("an existing admin token is left alone", store.get("admin_token") == "mine")
check("and it is offered, because nobody has signed in with it yet", code == "mine")

# Once setup is finished the code stops appearing in the log.
s2 = Store(os.path.join(d, "settings.json")).load()
s2.data["setup_done"] = True
s2.save()
_store3, _created3, code3 = bootstrap(d, environ={})
check("after setup is finished it is not printed again", code3 is None, code3)
check("though the token itself is still there",
      _store3.get("admin_token") == "mine")

# ...but a boxed banner is, on every start, so a signed-out browser is easy to answer.
from .firstrun import code_banner
_b = code_banner(_store3, environ={})
check("after setup every start has a sign-in banner",
      _b is not None and "Sign-in code:  mine" in _b, _b)
check("it is boxed and stands apart from the lines around it",
      _b.startswith("\n\n") and _b.count("=" * 66) == 2, _b)
check("it says setup is already done", "setup is already done" in _b)
check("and how to get the code from the console", "type: code" in _b)
_b0 = code_banner(store2, environ={})
check("before setup the same banner carries the setup code",
      _b0 is not None and "Setup code:" in _b0 and "ready to set up" in _b0, _b0)
shutil.rmtree(d)

# ---- install settings follow the container, not the store
d = tempfile.mkdtemp()
store, _, _ = bootstrap(d, environ={"APPDATA": "/mnt/tank/ark", "STATUS_PORT": "9090"})
check("boot takes install settings from the container", store.get("appdata") == "/mnt/tank/ark"
      and store.get("status_port") == 9090)
# recreate the container with a different mount - the store must follow it
store2, _, _ = bootstrap(d, environ={"APPDATA": "/mnt/cache/ark", "STATUS_PORT": "9090"})
check("re-creating the container moves the stored path", store2.get("appdata") == "/mnt/cache/ark")
# ...but a boot with nothing set must not blank what was there
store3, _, _ = bootstrap(d, environ={})
check("a boot with no env keeps the last known mount", store3.get("appdata") == "/mnt/cache/ark")
shutil.rmtree(d)

print("\nFAILURES:", fails if fails else "none")
sys.exit(1 if fails else 0)
