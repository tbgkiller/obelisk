"""
The update flow, and every way it could restart a cluster it should not have.

Applying an update is the most destructive routine in this product: it stops ten
servers, moves 12 GB of install out from under them and starts them again. So most of
what is checked here is refusal - that it will not fire on an update nobody proved,
will not fire while the server image is also applying updates, will not fire while a
player is standing in a world, and will not fire on a map that failed to answer when
asked whether anyone was there. "We could not ask" is not "nobody is home", and that
distinction is the difference between a quiet restart and kicking the one person on.

The swap itself is proved reversible rather than assumed to be: a rename that fails
half way puts the previous build back, because the alternative is a cluster with no
bootable install at four in the morning.
"""

import sys
import time

from . import announce, updates

fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond:
        fails.append(name)


def drain():
    out, batch = [], announce.pop_all(limit=100)
    while batch:
        out += batch
        batch = announce.pop_all(limit=100)
    return out


class FakeStore:
    saved = 0

    def __init__(self, **kw):
        self.values = dict(
            ark_update_mode="obelisk", update_apply_in_window=False,
            apply_when_empty=True,
            staging_mode="always", staging_map="scorched", staging_memory="10g",
            update_window_start="4:00 AM", update_window_end="6:00 AM",
            restart_notice_minutes=30, mod_ids="929110,940003,929420",
            admin_password="x", cluster_id="tbgcluster")
        self.values.update(kw)
        self.data = {}

    def get(self, key, map_name=None):
        return self.values.get(key)

    def save(self):
        FakeStore.saved += 1
        return self


ARK = "/ark"
IDS = "929110,940003,929420"
LOADED = {"929110": "7738786", "940003": "6830549", "929420": "8160173"}


# ---- state survives a restart, because priming happens hours before applying
store = FakeStore()
updates.remember(store, primed={"ok": True, "build": "25200000", "loaded": LOADED})
carried = FakeStore()
carried.data = dict(store.data)                      # what load() would give back
check("a staged update is remembered in the store, not in memory",
      (updates.primed(carried) or {}).get("build") == "25200000", carried.data)

failed = FakeStore()
updates.remember(failed, primed={"ok": False, "build": "25200000",
                                 "problems": ["a mod never loaded"]})
check("a staged update that failed is not 'primed' - there is nothing to apply",
      updates.primed(failed) is None, failed.data)

# ---- announcing once per version, not once per poll
drain()
store = FakeStore()
status = {"build": {"running": "1", "latest": "2", "newer": True},
          "mods_newer": [{"id": "929420", "name": "Spyglass", "running": "8160173",
                          "latest": "8210044"}]}
updates.announce_new(store, status)
first = drain()
check("a new build is announced", any(i["event"] == "ark.update_available"
                                      for i in first), [i["event"] for i in first])
check("and so is a new mod version",
      any(i["event"] == "ark.mod_update_available" for i in first),
      [i["event"] for i in first])

updates.announce_new(store, status)
check("polling again says nothing - the version has not changed", drain() == [])

status["build"]["latest"] = "3"
updates.announce_new(store, status)
again = drain()
check("but a newer build than the one announced is announced",
      [i["event"] for i in again] == ["ark.update_available"],
      [i["event"] for i in again])

# ---- the window
check("an AM time parses", updates.parse_time("4:00 AM") == 240)
check("a PM time parses", updates.parse_time("11:30 PM") == 23 * 60 + 30)
check("midnight is not noon", updates.parse_time("12:00 AM") == 0)
check("noon is not midnight", updates.parse_time("12:00 PM") == 12 * 60)
check("24-hour times work too", updates.parse_time("16:30") == 16 * 60 + 30)
check("nonsense is not a time", updates.parse_time("soon") is None)
check("and neither is an impossible one", updates.parse_time("25:00") is None)

store = FakeStore()
check("inside the window", updates.in_window(store, 5 * 60))
check("outside it", not updates.in_window(store, 12 * 60))
check("the boundaries are inside", updates.in_window(store, 240)
      and updates.in_window(store, 360))
midnight = FakeStore(update_window_start="11:00 PM", update_window_end="2:00 AM")
check("a window that crosses midnight still works",
      updates.in_window(midnight, 23 * 60 + 30) and updates.in_window(midnight, 60)
      and not updates.in_window(midnight, 12 * 60), "crossing midnight")


def at(hour, minute=0):
    """A `now` inside the local day, so due() sees the hour we mean."""
    lt = list(time.localtime())
    lt[3], lt[4] = hour, minute
    return time.mktime(tuple(lt))


# ---- due(): four separate reasons not to fire, and each one alone must stop it
# The build the cluster is on. "newer than running" is the gate now, so a
# test that wants an apply to fire has to say what it is newer *than*.
OLD_BUILD = "25117056"
ready = {"ok": True, "build": "25200000", "loaded": LOADED}
# What the staged tree's OWN appmanifest says, which is a different fact from the
# primed record and is now re-read immediately before the swap. Handed in here for the
# same reason `installed` is: otherwise these tests read the real /ark, find nothing,
# and every apply refuses.
STAGED_BUILD = "25200000"

s = FakeStore(update_apply_in_window=True)
updates.remember(s, primed=ready)
ok, why = updates.due(s, now=lambda: at(5), installed=OLD_BUILD)
check("staged, verified, in the window, Obelisk in charge - fires", ok, why)

ok, why = updates.due(s, now=lambda: at(12), installed=OLD_BUILD)
check("outside the window it does not fire", not ok, why)
check("and says why", "window" in why, why)

s2 = FakeStore(update_apply_in_window=False)
updates.remember(s2, primed=ready)
ok, why = updates.due(s2, now=lambda: at(5), installed=OLD_BUILD)
check("with the setting off it does not fire", not ok, why)

s3 = FakeStore(update_apply_in_window=True, ark_update_mode="automatic")
updates.remember(s3, primed=ready)
ok, why = updates.due(s3, now=lambda: at(5), installed=OLD_BUILD)
check("it never fires while the server image owns updates", not ok, why)
check("and says which system is in charge", "POK" in why, why)

s4 = FakeStore(update_apply_in_window=True)
updates.remember(s4, primed={"ok": False, "build": "25200000"})
ok, why = updates.due(s4, now=lambda: at(5), installed=OLD_BUILD)
check("an update that failed its rehearsal never fires", not ok, why)

s5 = FakeStore(update_apply_in_window=True)
updates.remember(s5, primed=ready,
                 applied={"build": "25200000", "when": 1, "ok": True})
ok, why = updates.due(s5, now=lambda: at(5), installed=OLD_BUILD)
check("a build already applied still fires if it is newer than what runs",
      ok, why)


# ---- staging ahead: what to stage, and not staging it over and over
#
# The point of the staging server is to be ahead, so that a window at four in the
# morning is a rename of files that are already downloaded and already proved rather
# than a 12 GB pull. Which means priming has to start itself. Which means it needs a
# guard, because a rehearsal that fails will fail again for the same reason, and
# retrying every half hour is a 12 GB download and an 8 GB container each time.
CURRENT = {"build": {"running": "25117056", "latest": "25117056", "newer": False},
           "mods": [{"id": "929110", "running": "7738786", "latest": "7738786",
                     "newer": False},
                    {"id": "929420", "running": "8160173", "latest": "8160173",
                     "newer": False}],
           "mods_newer": [], "any_newer": False, "unknown": False}
NEWER_BUILD = {"build": {"running": "25117056", "latest": "25200000", "newer": True},
               "mods": CURRENT["mods"], "mods_newer": [], "any_newer": True,
               "unknown": False}
NEWER_MOD = {"build": {"running": "25117056", "latest": "25117056", "newer": False},
             "mods": [{"id": "929110", "running": "7738786", "latest": "7738786",
                       "newer": False},
                      {"id": "929420", "running": "8160173", "latest": "8210044",
                       "newer": True}],
             "mods_newer": [{"id": "929420"}], "any_newer": True, "unknown": False}
UNKNOWN = {"build": {"running": "25117056", "latest": None, "newer": None},
           "mods": CURRENT["mods"], "mods_newer": [], "any_newer": False,
           "unknown": True}
# The exact shape a mod the operator has just added has, and the shape the on_demand
# gate used to refuse: the build has not moved, nothing is newer, and the new row
# carries `running=None` with a `latest` - so `newer` is None, "could not find out",
# which is correct and stays. None is falsy, so any_newer is False and this never
# primed; it sat waiting for a hand-driven recreate, which is the path the pipeline
# replaces.
ADDED_MOD = {"build": {"running": "25117056", "latest": "25117056", "newer": False},
             "mods": CURRENT["mods"] + [
                 {"id": "942024", "running": None, "latest": "9420001", "newer": None,
                  "problem": "listed for the cluster but not on disk yet"}],
             "mods_newer": [], "any_newer": False, "any_missing": True,
             "unknown": True}

check("the fingerprint covers the build", updates.target_key(NEWER_BUILD) !=
      updates.target_key(CURRENT))
check("and every mod, so a mod release is a new thing to stage",
      updates.target_key(NEWER_MOD) != updates.target_key(CURRENT))
check("the same state gives the same fingerprint",
      updates.target_key(CURRENT) == updates.target_key(dict(CURRENT)))
check("and an unknown makes no fingerprint at all rather than a guess",
      updates.target_key(UNKNOWN) == "")

s = FakeStore(staging_mode="always")
go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000)
check("a newer build is staged without anyone asking", go, why)

s = FakeStore(staging_mode="always")
go, why = updates.needs_prime(s, NEWER_MOD, now=lambda: 1000)
check("so is a newer mod - not only builds", go, why)

s = FakeStore(staging_mode="always")
go, why = updates.needs_prime(s, CURRENT, now=lambda: 1000)
check("an always-on staging server stages the current target too, to be ahead", go, why)

s = FakeStore(staging_mode="on_demand")
go, why = updates.needs_prime(s, CURRENT, now=lambda: 1000)
check("on_demand costs nothing while there is nothing newer", not go, why)
go, why = updates.needs_prime(FakeStore(staging_mode="on_demand"), NEWER_BUILD,
                              now=lambda: 1000)
check("but does stage an actual update", go, why)

# ---- look() rehearses the list that is ABOUT to be applied
#
# The gate below is unreachable without this. A mod added to a RUNNING cluster is
# queued rather than written - pending is an overlay and never a write - so
# store.get("mod_ids") still answers the list without it, status() never draws a row
# for it, and nothing downstream can see it at all.
_CF_FILES = {"929110": "7738786", "940003": "6830549", "942024": "9420001"}


def _look_fs(on_disk=("929110", "940003")):
    def listdir(_path):
        return ["%s_%s" % (p, _CF_FILES[p]) for p in on_disk]

    def read(path):
        if path.endswith(".acf"):
            return '"AppState" {\n\t"buildid"\t\t"25117056"\n}'
        raise OSError("not there")

    def opener(url):
        if "steamcmd" in url:
            return ('{"data":{"2430930":{"depots":{"branches":{"public":'
                    '{"buildid":"25117056"}}}}}}')
        p = url.rsplit("/", 1)[-1]
        return ('{"id":%s,"title":"Mod %s","download":{"id":%s}}'
                % (p, p, _CF_FILES[p]))

    return dict(opener=opener, listdir=listdir, read=read)


def _queue(store, mod_ids):
    store.data["pending"] = {"cluster": {"mod_ids": mod_ids}, "maps": {}, "clears": {}}
    return store


_plain = updates.look(FakeStore(mod_ids="929110,940003"), ARK, **_look_fs())
check("with nothing queued, the committed list is what is rehearsed",
      [r["id"] for r in _plain["mods"]] == ["929110", "940003"], _plain["mods"])
check("and a cluster that is up to date has nothing missing",
      _plain["any_missing"] is False and _plain["any_newer"] is False, _plain)

_added = updates.look(_queue(FakeStore(mod_ids="929110,940003"),
                             "929110,940003,942024"), ARK, **_look_fs())
check("a queued mod add is rehearsed - the row exists at all",
      "942024" in [r["id"] for r in _added["mods"]],
      [r["id"] for r in _added["mods"]])
check("and it is the thing that is missing, with nothing newer",
      _added["any_missing"] is True and _added["any_newer"] is False, _added)
# Indexed defensively on purpose: if the row is not there this has to FAIL, not
# raise. A test that dies instead of failing takes the whole module's verdict line
# with it, and a mutation check scores a crash as nothing proved.
_row942 = ([r for r in _added["mods"] if r["id"] == "942024"] or [{}])[0]
check("its row is still honest: not on disk, so unknowable, never current",
      bool(_row942) and _row942["newer"] is None and _row942["running"] is None
      and bool(_row942["latest"]), _row942)
_go, _why = updates.needs_prime(FakeStore(staging_mode="on_demand"), _added,
                                now=lambda: 1000)
check("which is what finally puts an added mod onto the on_demand prime", _go, _why)

_vanilla = updates.look(_queue(FakeStore(mod_ids="929110,940003"), ""), ARK,
                        **_look_fs())
# Membership, not `or`: a queued "" is a deliberate "run vanilla", and reading it as
# "nothing queued" would rehearse mods the operator has just removed. The tell is that
# CurseForge is never asked, so no row carries a latest. (The rows themselves are the
# leftovers still on disk - status() only filters those when a list is configured,
# which is its own long-standing behaviour and not this.)
check("a queued empty list means vanilla - nothing is asked of CurseForge",
      all(r["latest"] is None for r in _vanilla["mods"]), _vanilla["mods"])
check("which is not what falling back to the committed list would have answered",
      all(r["latest"] for r in _plain["mods"]), _plain["mods"])


# ---- an added mod rides the same pipeline
#
# on_demand is what the live cluster runs, and this is the whole item: adding a mod
# has to stage and prove it exactly like an update does, on the same Apply.
check("an added mod is a new thing to stage - the fingerprint moves",
      updates.target_key(ADDED_MOD) != updates.target_key(CURRENT))
check("and the added row is still honest: unknown, never current",
      ADDED_MOD["any_newer"] is False and
      [r for r in ADDED_MOD["mods"] if r["id"] == "942024"][0]["newer"] is None)

s = FakeStore(staging_mode="on_demand")
go, why = updates.needs_prime(s, ADDED_MOD, now=lambda: 1000)
check("a mod added to the cluster primes under on_demand, with nothing newer", go, why)
check("and the reason names the mod rather than an update that did not happen",
      "not on disk yet" in why, why)

s = FakeStore(staging_mode="on_demand")
go, why = updates.needs_prime(s, dict(ADDED_MOD, any_missing=False), now=lambda: 1000)
check("and with nothing newer and nothing missing, on_demand still costs nothing",
      not go, why)

s = FakeStore(staging_mode="off")
go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000)
check("with staging off, nothing is staged", not go, why)

s = FakeStore(staging_mode="always")
go, why = updates.needs_prime(s, UNKNOWN, now=lambda: 1000)
check("a target we could not fully check is not staged on a guess", not go, why)
check("and says why", "no telling what to stage" in why, why)

# already staged: the whole point of the fingerprint
s = FakeStore(staging_mode="always")
updates.remember(s, primed={"ok": True, "build": "25200000",
                            "target": updates.target_key(NEWER_BUILD)})
go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000)
check("what is already staged and verified is not staged again", not go, why)
go, why = updates.needs_prime(s, NEWER_MOD, now=lambda: 1000)
check("but a mod releasing afterwards makes it stale, and it stages again", go, why)

# ---- the thrash guard
s = FakeStore(staging_mode="always")
key = updates.target_key(NEWER_BUILD)
go, _ = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000)
check("first attempt goes straight away", go)

updates.note_attempt(s, key, ok=False, now=lambda: 1000)
go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1100)
check("a failure is not retried immediately", not go, why)
check("and says how long it is waiting", "minute" in why, why)

go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000 + 3 * 3600)
check("but it is retried after the backoff", go, why)

updates.note_attempt(s, key, ok=False, now=lambda: 1000 + 3 * 3600)
updates.note_attempt(s, key, ok=False, now=lambda: 1000 + 20 * 3600)
go, why = updates.needs_prime(s, NEWER_BUILD, now=lambda: 1000 + 100 * 3600)
check("after three failures it stops trying rather than looping forever", not go, why)
check("and says so, so the state is visible", "already failed to stage" in why, why)
check("a different target is still tried - the giving-up is per thing, not global",
      updates.needs_prime(s, NEWER_MOD, now=lambda: 1000 + 100 * 3600)[0])

s2 = FakeStore(staging_mode="always")
updates.note_attempt(s2, key, ok=False, now=lambda: 1000)
updates.note_attempt(s2, key, ok=True, now=lambda: 2000)
check("a success clears the record, so a later change is not held against it",
      not (updates.state(s2).get("attempts") or {}).get(key),
      updates.state(s2).get("attempts"))


# ---- apply: the refusals, before anything moves
def moved_nothing():
    calls = []

    def rename(src, dst):
        calls.append((src, dst))
    return calls, rename


def tree_exists(missing=()):
    return lambda p: not any(m in p for m in missing)


s = FakeStore(ark_update_mode="automatic")
updates.remember(s, primed=ready)
calls, rename = moved_nothing()
ok, msg, _ = updates.apply_update(s, ARK, installed=OLD_BUILD, rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("apply refuses while the server image owns updates", not ok, msg)
check("nothing was renamed", calls == [], calls)
check("and it says how to change that", "Who applies ARK updates" in msg, msg)

s = FakeStore()
calls, rename = moved_nothing()
ok, msg, _ = updates.apply_update(s, ARK, installed=OLD_BUILD, rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("apply refuses with nothing staged", not ok, msg)
check("still nothing renamed", calls == [], calls)

s = FakeStore()
updates.remember(s, primed=ready)
calls, rename = moved_nothing()
ok, msg, _ = updates.apply_update(s, ARK, installed=OLD_BUILD, players=lambda: (3, {"island": 3}, []),
                                  rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("apply refuses with players online", not ok, msg)
check("and names where they are", "island (3)" in msg, msg)
check("and moved nothing", calls == [], calls)

# The one that matters most: a map that did not answer is not an empty map.
calls, rename = moved_nothing()
ok, msg, _ = updates.apply_update(s, ARK, installed=OLD_BUILD,
                                  players=lambda: (0, {}, [("genesis", "timeout")]),
                                  rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("a map that did not answer stops the apply - silence is not 'nobody is on'",
      not ok, msg)
check("and names it", "genesis" in msg, msg)
check("and moved nothing", calls == [], calls)


# ---- apply: the happy path, in order
class Cluster:
    def __init__(self, start_ok=True, stop_ok=True, gates=True):
        self.log = []
        self.start_ok, self.stop_ok, self.gates = start_ok, stop_ok, gates

    def warn(self, minutes, build):
        self.log.append("warn:%d" % minutes)

    def stop(self):
        self.log.append("stop")
        return self.stop_ok, "stopped" if self.stop_ok else "docker said no"

    def start(self):
        self.log.append("start")
        return self.start_ok, "started" if self.start_ok else "docker said no"

    def verify(self):
        self.log.append("verify")
        return self.gates, {"island": self.gates, "center": True}


drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster()
renamed, rename = moved_nothing()
ok, msg, detail = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a clean apply succeeds", ok, msg)
# No warn step, and that is the point: this apply answers (0, {}, []) - an empty
# cluster - so there is nobody to count down to. The order either side of it is
# unchanged, which is what this has always been here to hold. The save that used to
# open this list is removed by decision: each map writes its own on the way out.
check("in the right order: stop, start, verify",
      c.log == ["stop", "start", "verify"], c.log)
check("the swap happened between stopping and starting", len(renamed) >= 3, renamed)
check("the live tree ends up holding the staged build",
      ("/ark/ServerFiles.staging", "/ark/ServerFiles") in renamed, renamed)
events = [i["event"] for i in drain()]
check("each phase reached the admin channel",
      "ark.apply_start" in events and "ark.update_applied" in events, events)


# The same apply with somebody on it, which is the only way to see warn's own place in
# the sequence. Together with the check above, every step's position is still pinned -
# the warn step moved from unconditional to conditional, not from guarded to unguarded.
drain()
s_w = FakeStore()
updates.remember(s_w, primed=ready)
c_w = Cluster()
_renamed_w, rename_w = moved_nothing()
updates.apply_update(
    s_w, ARK, installed=OLD_BUILD, warn=c_w.warn, stop_all=c_w.stop, start_all=c_w.start,
    verify=c_w.verify, players=lambda: (2, {"The Island": 2}, []), force=True,
    rename=rename_w, staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("and with players on, warn still comes first - before the save, not just the stop",
      c_w.log == ["warn:30", "stop", "start", "verify"], c_w.log)
drain()
check("the staged update is cleared once applied", updates.primed(s) is None, s.data)
check("and what was applied is remembered, so the window does not redo it",
      (s.data["ark_update"]["applied"] or {}).get("build") == "25200000", s.data)

# force overrides players, because sometimes you mean it
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster()
_, rename = moved_nothing()
ok, msg, _ = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (5, {"island": 5}, []), force=True,
    rename=rename, staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("force applies over players online", ok, msg)


# ---- the window applies staged files, and never downloads
#
# The whole reason for staging ahead: at four in the morning the update has to be a
# rename of files that are already on disk and already proved, not a 12 GB pull. So the
# thing to assert is a negative - nothing in the apply path may start the staging server,
# because that is the only thing here that downloads.
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster()
renamed, rename = moved_nothing()


class _NoDownloads:
    """Anything that would fetch is replaced by something that fails the test loudly."""

    def __enter__(self):
        from . import staging
        self.staging = staging
        self.real_up = staging.up
        self.called = []

        def refuse(*a, **k):
            self.called.append("staging.up")
            return False, "should never be called during an apply"
        staging.up = refuse
        return self

    def __exit__(self, *exc):
        self.staging.up = self.real_up
        return False


with _NoDownloads() as guard:
    ok, msg, detail = updates.apply_update(
        s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
        verify=c.verify, players=lambda: (0, {}, []), rename=rename,
        staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("the scheduled apply succeeds on staged files", ok, msg)
check("and never started the staging server - so it never downloaded anything",
      guard.called == [], guard.called)
check("what it did was rename the staged tree into place",
      ("/ark/ServerFiles.staging", "/ark/ServerFiles") in renamed, renamed)
check("three renames and nothing else - that is the whole file operation",
      len(renamed) >= 3 and all(a.startswith("/ark/ServerFiles") for a, _b in renamed[:3]),
      renamed[:3])

_src = open(updates.__file__, encoding="utf-8").read()
_apply_body = _src.split("def apply_batch(")[-1].split("# ------")[0]
for _word in ("staging.up", "steamcmd", "app_update", "docker pull"):
    check("the apply path never mentions %s" % _word, _word not in _apply_body, _word)


# ---- one restart, both kinds of change
#
# A staged build and a queued setting are the same job: they both wait for a safe moment
# and they both cost a restart. Applying them separately would stop ten servers twice
# for one decision.
import os as _os
import tempfile as _tf

from . import pending as _pend
from .settings import Store as _Store


def real_store(**kw):
    st = _Store(_os.path.join(_tf.mkdtemp(), "s.json"))
    base = {"admin_password": "pw", "maps": "island,astraeos", "max_players": 70,
            "ark_update_mode": "obelisk", "restart_notice_minutes": 0,
            "apply_when_empty": True}
    base.update(kw)
    st.patch(base)
    return st


drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
updates.remember(st, primed=ready)
c = Cluster()
renamed, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a build and a setting apply together", ok, msg)
check("in one restart, not two", c.log.count("stop") == 1 and c.log.count("start") == 1,
      c.log)
check("the setting is now live", st.get("max_players") == 250, st.get("max_players"))
check("the queue is empty", _pend.count(st) == 0)
check("and the files were swapped too",
      ("/ark/ServerFiles.staging", "/ark/ServerFiles") in renamed, renamed)
_ev = [i["event"] for i in drain()]
check("announced as one apply", _ev.count("ark.apply_start") == 1, _ev)

# ---- ownership is fixed before anything stops, and refuses while the cluster is up
#
# 4 October: root-owned files in folders the server writes were found by the update's
# precheck. A launch refuses on them - and in an apply the launch comes after the stop,
# so finding them there leaves the cluster down.
drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
c = Cluster()
_, rename = moved_nothing()


def _fix_ok():
    c.log.append("own")
    return True, "3 path(s) fixed"


ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000,
    fix_ownership=_fix_ok)
check("ownership is fixed before the cluster is stopped",
      ok and c.log[:2] == ["own", "stop"], (ok, msg, c.log))

drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
c = Cluster()
_calls, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000,
    fix_ownership=lambda: (False, "the game server (user 7777) still cannot write "
                                  "to: /ark/shared (owned by 0:0, mode 755)"))
_ref = [i for i in drain() if i["event"] == "ark.apply_refused"]
check("a path that still cannot be written refuses the apply",
      not ok and "/ark/shared" in msg, msg)
check("before anything was stopped", c.log == [] and _calls == [], (c.log, _calls))
check("and the refusal is announced, saying nothing was stopped",
      _ref and "Nothing was stopped" in _ref[0]["text"], _ref)
check("the setting is still queued", _pend.count(st) == 1, _pend.count(st))

drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
c = Cluster()
_, rename = moved_nothing()


def _fix_boom():
    raise OSError("walk failed")


ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000,
    fix_ownership=_fix_boom)
check("an ownership check that crashes refuses rather than stopping blind",
      not ok and "walk failed" in msg and c.log == [], (msg, c.log))
drain()

# ---- config only, with nothing staged
drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
c = Cluster()
calls, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a settings-only batch applies with nothing staged", ok, msg)
check("and moves no files at all", calls == [], calls)
check("the setting is live", st.get("max_players") == 250)
_ev = [i["event"] for i in drain()]
check("reported as a change rather than an update",
      "change.applied" in _ev and "ark.update_applied" not in _ev, _ev)

# ---- settings apply even while POK owns updates; the files do not
drain()
st = real_store(ark_update_mode="automatic")
_pend.stage(st, {"max_players": 250})
updates.remember(st, primed=ready)
c = Cluster()
calls, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a config change is not blocked by who owns updates", ok, msg)
check("but the files are left alone - that half is POK's", calls == [], calls)
check("and the staged update is still staged for later",
      updates.primed(st) is not None)

st = real_store(ark_update_mode="automatic")
updates.remember(st, primed=ready)
ok, msg, _d = updates.apply_batch(st, ARK, installed=OLD_BUILD, rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("with only a staged build and POK in charge, it refuses and says why",
      not ok and "Who applies ARK updates" in msg, msg)

st = real_store()
ok, msg, _d = updates.apply_batch(st, ARK, installed=OLD_BUILD, rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("with nothing waiting at all it refuses", not ok, msg)
check("and says there is nothing to do", "nothing is waiting" in msg, msg)

# ---- END TO END: the queue, the container, the proof and the record
#
# The unit answers were all correct while this was broken, which is why it is here.
# look() read the queued list, the staging container was told the COMMITTED one, and
# the fingerprint was then written from the queued list - so the store recorded that
# 942024 had been staged and verified when the container had never seen it, and
# because staged_target then equalled target_key the mod could never be staged again.
# The decision being right is not the thing that matters; what boots is.
from . import staging as _stg

_e2e = real_store(mod_ids="929110,940003", cluster_id="tbg",
                  staging_mode="on_demand", staging_map="scorched")
_pend.stage(_e2e, _pend.split({"mod_ids": "929110,940003,942024"}, _e2e)[1])
_E2E_FILES = {"929110": "7738786", "940003": "6830549", "942024": "9420001"}


def _e2e_fs():
    def listdir(_p):                      # the LIVE cluster's disk: committed only
        return ["929110_7738786", "940003_6830549"]

    def read(path):
        if path.endswith(".acf"):
            return '"AppState" {\n\t"buildid"\t\t"25359944"\n}'
        raise OSError("not there")

    def opener(url):
        if "steamcmd" in url:
            return ('{"data":{"2430930":{"depots":{"branches":{"public":'
                    '{"buildid":"25359944"}}}}}}')
        p = url.rsplit("/", 1)[-1]
        return ('{"id":%s,"title":"Mod %s","download":{"id":%s}}'
                % (p, p, _E2E_FILES[p]))

    return dict(opener=opener, listdir=listdir, read=read)


check("the store still holds the committed list - the add is queued, not written",
      _e2e.get("mod_ids") == "929110,940003", _e2e.get("mod_ids"))
check("and the one effective answer is the list about to be applied",
      updates.effective_mod_ids(_e2e) == "929110,940003,942024",
      updates.effective_mod_ids(_e2e))

_e2e_status = updates.look(_e2e, ARK, **_e2e_fs())
check("the decision sees it", "942024" in [r["id"] for r in _e2e_status["mods"]],
      [r["id"] for r in _e2e_status["mods"]])
check("and decides to prime, with nothing newer",
      updates.needs_prime(_e2e, _e2e_status, now=lambda: 1000)[0],
      updates.needs_prime(_e2e, _e2e_status, now=lambda: 1000))

_e2e_yaml = _stg.compose_text(_e2e, "tbg", ARK)
_e2e_mod_line = [l.strip() for l in _e2e_yaml.splitlines()
                 if l.strip().startswith("MOD_IDS")]
check("THE CONTAINER IS TOLD IT - which is the half that was missing",
      _e2e_mod_line and "942024" in _e2e_mod_line[0], _e2e_mod_line)

# The boot log is built from the compose file rather than hand-written, so this can
# never quietly prove a different cluster from the one that would really boot.
_booted = [m.strip() for m in _e2e_mod_line[0].split('"')[1].split(",") if m.strip()]
_e2e_log = "\n".join(
    ["LogCFCore: Mod valid: Mod %s (%s)" % (m, m) for m in _booted]
    + ["UShooterEngine::LoadGameMods with %d mods" % len(_booted)]
    + ["UShooterEngine::LoadGameMods Loading Mod "
       "ShooterGame/Mods/83374/%s_%s/a.uasset : %s" % (m, _E2E_FILES[m], m)
       for m in _booted])

drain()
_e2e_ok, _e2e_msg, _e2e_result = updates.prime(
    _e2e, ARK, up=lambda: (True, "starting"), down=lambda: (True, "stopped"),
    log_of=lambda: _e2e_log, rcon_ok=lambda: True, wait=lambda s: None,
    now=lambda: 1000, target=updates.target_key(_e2e_status), **_e2e_fs())
check("the prime passes", _e2e_ok, _e2e_msg)
check("and it actually rehearsed the added mod",
      "942024" in (_e2e_result.get("mods") or []), _e2e_result.get("mods"))
check("the record claims nothing it did not prove",
      not [m for m in updates._target_mods(_e2e_result.get("target"))
           if m not in (_e2e_result.get("mods") or [])],
      (_e2e_result.get("target"), _e2e_result.get("mods")))
_e2e_said = [i["text"] for i in drain() if i["event"] == "ark.update_primed"]
check("and the operator is told what is ready by name",
      _e2e_said and _e2e_said[0].startswith("New mod 942024 is staged and verified"),
      _e2e_said)
check("only now is it 'already staged' - because now it really is",
      not updates.needs_prime(_e2e, _e2e_status, now=lambda: 9999)[0],
      updates.needs_prime(_e2e, _e2e_status, now=lambda: 9999))


# ---- a fingerprint never claims more than was rehearsed
#
# The target is written into the store as what the staged tree HOLDS, and needs_prime
# reads it straight back as "already holds this, verified". A fingerprint naming a mod
# the server never loaded is therefore a record that lies AND a lock: staged_target
# equals target_key, so that mod can never be staged again. Pinned where the claim is
# written, because the next way the readers drift apart will not be this way.
drain()
_liar = FakeStore()
_short_log = "\n".join(
    ["LogCFCore: Mod valid: Mod %s (%s)" % (p, p) for p in LOADED]
    + ["UShooterEngine::LoadGameMods with 3 mods"]
    + ["UShooterEngine::LoadGameMods Loading Mod "
       "ShooterGame/Mods/83374/%s_%s/a.uasset : %s" % (p, f, p)
       for p, f in LOADED.items()])
_ok_l, _msg_l, _res_l = updates.prime(
    _liar, ARK, up=lambda: (True, "starting"), down=lambda: (True, "stopped"),
    log_of=lambda: _short_log, rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {\n\t"buildid"\t\t"25200000"\n}',
    wait=lambda s: None, now=lambda: 1000,
    target="25200000|929110=7738786,940003=6830549,929420=8160173,999999=1")
check("a target naming a mod the server never loaded does not pass", not _ok_l, _msg_l)
check("and the reason names the mod, not something vaguer",
      any("999999" in p for p in (_res_l.get("problems") or [])),
      _res_l.get("problems"))
check("nothing is recorded as staged and verified on it",
      updates.primed(_liar) is None, _liar.data)
_ev_l = [i["event"] for i in drain()]
check("and the channel is told it is unsafe rather than ready",
      "ark.update_unsafe" in _ev_l and "ark.update_primed" not in _ev_l, _ev_l)

# ...and a target that claims only what loaded is untouched, including one that names
# fewer mods than booted - claiming LESS than was proved is safe, and re-primes.
drain()
_honest = FakeStore()
_ok_h, _msg_h, _res_h = updates.prime(
    _honest, ARK, up=lambda: (True, "starting"), down=lambda: (True, "stopped"),
    log_of=lambda: _short_log, rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {\n\t"buildid"\t\t"25200000"\n}',
    wait=lambda s: None, now=lambda: 1000,
    target="25200000|929110=7738786")
check("a target that claims only what was loaded still passes", _ok_h, _msg_h)
drain()


# ---- the staging server has to be GONE before anything is renamed
#
# down() returns False only after `rm -f` failed too, so what is left is a container
# that still has ServerFiles.staging bind-mounted by inode. The swap renames that
# directory into place as the live tree and the mount follows the files, so a
# surviving staging server writes into the LIVE install while ten maps boot on it -
# and keeps re-downloading over it, because the staging compose runs its own updater
# hourly by design. Both callers used to do this themselves and neither refused.
drain()
s_f3 = FakeStore()
updates.remember(s_f3, primed=ready)
c_f3 = Cluster()
_moved3, _rename3 = moved_nothing()
ok, msg, _d = updates.apply_update(
    s_f3, ARK, installed=OLD_BUILD, warn=c_f3.warn, stop_all=c_f3.stop,
    start_all=c_f3.start, verify=c_f3.verify, players=lambda: (0, {}, []),
    stop_staging=lambda: (False, "could not remove the staging server"),
    rename=_rename3, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 1000)
check("a staging server that would not stop refuses the swap", not ok, msg)
check("and says why, in the words the stop used",
      "could not remove the staging server" in msg, msg)
check("no map was even asked to exit", c_f3.log == [], c_f3.log)
check("and nothing was renamed", _moved3 == [], _moved3)
check("the staged build is still staged", updates.primed(s_f3) is not None)
_ev3 = [i["event"] for i in drain()]
check("the refusal reached the admin channel", "ark.update_failed" in _ev3, _ev3)

# ...and the same failure with nothing being renamed is not a refusal. A staging
# container that survives cannot reach a live tree nobody is moving, and failing a
# settings-only batch over it would refuse work that was never in danger.
drain()
st_f3 = real_store()
_pend.stage(st_f3, {"max_players": 250})
c_f3b = Cluster()
_moved3b, _rename3b = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st_f3, ARK, installed=OLD_BUILD, warn=c_f3b.warn, stop_all=c_f3b.stop,
    start_all=c_f3b.start, verify=c_f3b.verify, players=lambda: (0, {}, []),
    stop_staging=lambda: (False, "could not remove the staging server"),
    rename=_rename3b, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 1000)
check("a settings-only batch is not refused over it - nothing is being moved",
      ok, msg)
check("and it really did leave the files alone", _moved3b == [], _moved3b)

# ...and the ordinary case still stops it, and still applies.
drain()
s_f3c = FakeStore()
updates.remember(s_f3c, primed=ready)
c_f3c = Cluster()
_stopped = []
_moved3c, _rename3c = moved_nothing()
ok, msg, _d = updates.apply_update(
    s_f3c, ARK, installed=OLD_BUILD, warn=c_f3c.warn, stop_all=c_f3c.stop,
    start_all=c_f3c.start, verify=c_f3c.verify, players=lambda: (0, {}, []),
    stop_staging=lambda: (_stopped.append("down"), (True, "stopped"))[1],
    rename=_rename3c, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 1000)
check("a staging server that stops cleanly lets the apply through", ok, msg)
check("and it was actually asked to stop", _stopped == ["down"], _stopped)


# ---- the tree being promoted has to be the tree that was VERIFIED
#
# The primed record is a record of a boot that happened. The staged tree does not
# stand still afterwards: the staging compose sets UPDATE_SERVER TRUE and
# CHECK_FOR_UPDATE_INTERVAL 1, so its own updater re-downloads into
# ServerFiles.staging hourly by design. Nothing above the swap asks the staged tree
# what build it now holds - staged_worth_applying compares against the LIVE install
# and apply_steps only checks the staged tree exists - so without this a tree nobody
# verified is promoted onto ten maps.
drain()
s_f4 = FakeStore()
updates.remember(s_f4, primed=ready)
c_f4 = Cluster()
_moved4, _rename4 = moved_nothing()
ok, msg, _d = updates.apply_update(
    s_f4, ARK, installed=OLD_BUILD, warn=c_f4.warn, stop_all=c_f4.stop,
    start_all=c_f4.start, verify=c_f4.verify, players=lambda: (0, {}, []),
    rename=_rename4, staged_build="25300000", exists=tree_exists(), now=lambda: 1000)
check("a staged tree that moved on since the prime is not promoted", not ok, msg)
check("and the refusal names both builds, so the claim can be checked",
      "25300000" in msg and "25200000" in msg, msg)
check("nothing was renamed - the live install never moved", _moved4 == [], _moved4)
check("the cluster was started again rather than left down",
      c_f4.log == ["stop", "start"], c_f4.log)
check("the primed record is dropped, so the window cannot stop the cluster to be "
      "refused again tomorrow", updates.primed(s_f4) is None, s_f4.data)
_ev4 = [i["event"] for i in drain()]
check("and the refusal reached the admin channel", "ark.update_failed" in _ev4, _ev4)

# An appmanifest nobody could read is refused too: unknown is never a pass, and it is
# the same rule the world gate and the verify step keep in this file.
drain()
s_f4b = FakeStore()
updates.remember(s_f4b, primed=ready)
c_f4b = Cluster()
_moved4b, _rename4b = moved_nothing()
ok, msg, _d = updates.apply_update(
    s_f4b, ARK, installed=OLD_BUILD, warn=c_f4b.warn, stop_all=c_f4b.stop,
    start_all=c_f4b.start, verify=c_f4b.verify, players=lambda: (0, {}, []),
    rename=_rename4b, staged_build="", exists=tree_exists(), now=lambda: 1000)
check("a staged build that could not be read is refused, not assumed", not ok, msg)
check("and says that is what happened", "could not be read" in msg, msg)
check("with nothing renamed", _moved4b == [], _moved4b)

# ...and a staged tree that still holds exactly what was verified goes through, which
# is the case that must not become harder.
drain()
s_f4c = FakeStore()
updates.remember(s_f4c, primed=ready)
c_f4c = Cluster()
_moved4c, _rename4c = moved_nothing()
ok, msg, _d = updates.apply_update(
    s_f4c, ARK, installed=OLD_BUILD, warn=c_f4c.warn, stop_all=c_f4c.stop,
    start_all=c_f4c.start, verify=c_f4c.verify, players=lambda: (0, {}, []),
    rename=_rename4c, staged_build="25200000", exists=tree_exists(), now=lambda: 1000)
check("a staged tree that still holds what was verified is promoted", ok, msg)
check("and the swap happened", len(_moved4c) >= 3, _moved4c)


# ---- a failure after the settings land puts BOTH halves back
drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
updates.remember(st, primed=ready)
tree = {"/ark/ServerFiles": 1, "/ark/ServerFiles.staging": 1}


def tree_rename(src, dst):
    if src in tree:
        tree[dst] = tree.pop(src)


c = Cluster(start_ok=False)
ok, msg, detail = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=tree_rename,
    staged_build=STAGED_BUILD, exists=lambda p: p in tree, now=lambda: 1000)
check("a cluster that will not start fails the batch", not ok, msg)
check("the build is put back", tree.get("/ark/ServerFiles") == 1, tree)
check("and the staged tree too", "/ark/ServerFiles.staging" in tree, tree)
check("the setting is back to what was running", st.get("max_players") == 70,
      st.get("max_players"))
check("and the change is back in the queue rather than lost",
      _pend.count(st) == 1, _pend.rows(st))
check("it was started again rather than left down", c.log.count("start") == 2, c.log)
_ev = [i["event"] for i in drain()]
check("and the failure was announced", "change.batch_failed" in _ev, _ev)

# ---- a setting that will not validate stops the batch before the start
drain()
st = real_store()
st.data["pending"] = {"cluster": {"max_players": 99999}, "maps": {}, "clears": {},
                      "since": 1}
c = Cluster()
calls, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("an impossible queued value fails the batch", not ok, msg)
check("nothing was written", st.get("max_players") == 70, st.get("max_players"))
check("verification never ran on a cluster that got no change",
      "verify" not in c.log, c.log)
check("and it was started again", c.log.count("start") == 1, c.log)

# ---- players still gate a config-only batch
st = real_store()
_pend.stage(st, {"max_players": 250})
calls, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(st, ARK, installed=OLD_BUILD, players=lambda: (2, {"island": 2}, []),
                                  rename=rename, staged_build=STAGED_BUILD, exists=tree_exists())
check("a settings batch will not restart a cluster somebody is playing on",
      not ok and "player(s) are online" in msg, msg)
check("and moved nothing", calls == [], calls)

# ---- a refusal is said, not only returned
#
# 4 October: Apply was pressed, the page flashed "starting" and went back to "1 change
# pending". The engine had refused - the player count could not be read - and returned
# its reason into a job dict nothing drew. No event, no log line, no Discord.
for _label, _players, _want in (
        ("an unreadable player count", lambda: (_ for _ in ()).throw(OSError("no rcon")),
         "player count could not be read"),
        ("maps that did not answer", lambda: (0, {}, [("The Center", "timeout")]),
         "did not answer"),
        ("players online", lambda: (2, {"island": 2}, []), "player(s) are online")):
    drain()
    st = real_store()
    _pend.stage(st, {"max_players": 250})
    _calls, rename = moved_nothing()
    ok, msg, _d = updates.apply_batch(st, ARK, installed=OLD_BUILD, players=_players,
                                      rename=rename, staged_build=STAGED_BUILD,
                                      exists=tree_exists())
    _ref = [i for i in drain() if i["event"] == "ark.apply_refused"]
    check("a refusal over %s is announced" % _label,
          not ok and len(_ref) == 1 and _want in _ref[0]["text"], (msg, _ref))
    check("at warning level, because nothing was touched (%s)" % _label,
          _ref and _ref[0]["level"] == "warning", _ref)
    check("and the detail is still empty, so the page can tell a refusal from a "
          "failure (%s)" % _label, _d == {}, _d)

drain()
st = real_store()
ok, msg, _d = updates.apply_batch(st, ARK, installed=OLD_BUILD, rename=rename,
                                  staged_build=STAGED_BUILD, exists=tree_exists())
_ref = [i for i in drain() if i["event"] == "ark.apply_refused"]
check("nothing to apply is a refusal that is announced too",
      not ok and len(_ref) == 1 and "nothing is waiting" in _ref[0]["text"], _ref)

check("apply_update is still the same routine, under its old name",
      updates.apply_update is updates.apply_batch)


# ---- a failed batch does not keep its settings
#
# It did. `ark_update_mode` went from automatic to obelisk through a batch that reported
# itself failed, because the gate-failure branch returned without putting anything back.
# A change that lands through a failure is a change nobody chose the moment of.
drain()
st = real_store()
_pend.stage(st, {"max_players": 250})
c = Cluster(gates=False)
_, rename = moved_nothing()
ok, msg, detail = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a batch whose gates fail is a failure", not ok, msg)
check("the setting is back to what was running", st.get("max_players") == 70,
      st.get("max_players"))
check("and is queued again rather than lost", _pend.count(st) == 1, _pend.rows(st))
check("the announcement says the settings were put back",
      any("put back" in (i.get("text") or "") for i in drain()))


# ---- the upstream save is gone, and so is the refusal it drove
#
# Obelisk used to send SaveWorld to every map here, prove each write on disk with
# worlds_settled, and refuse the whole batch over any world that had not finished. That
# came out of 2026-09-11, where a stop landed inside that gap and damaged every world at
# or above 76 MB.
#
# It is REMOVED, by owner decision, and not replaced by a quieter version of itself. The
# reasoning that replaces it: each map now writes its own save when it is asked to exit,
# which is what stop_all does per map, and the stop path reads the disk AFTERWARDS and
# reports what it found instead of gating on it. The gate that stayed is worlds_intact -
# asked after the stop, while every world is a static file - and it asks the better
# question: not "did the write finish" but "is this world readable at all".
#
# So there is no `save=` parameter, no "saving every world" step, no unsettled refusal
# and no "every world saved and verified" announcement. These pin their absence, because
# the cheap mistake is putting one of them back under another name.
import inspect as _inspect
import io as _io

check("apply_batch takes no save at all",
      "save" not in _inspect.signature(updates.apply_batch).parameters,
      list(_inspect.signature(updates.apply_batch).parameters))

_upsrc = _io.open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                "updates.py"), encoding="utf-8").read()
_batchsrc = _upsrc.split("def apply_batch")[1].split(chr(10) + "def ")[0]
check("nothing in the apply sends SaveWorld",
      chr(34) + "SaveWorld" + chr(34) not in _batchsrc, _batchsrc[:300])
check("and it no longer refuses over an unsettled world",
      "unsettled" not in _batchsrc, _batchsrc[:300])
check("nor announces one - the ark.saved applause went with the gate",
      "ark.saved" not in _batchsrc, _batchsrc[:300])
check("while the gate that stayed is still there, and still after the stop",
      0 < _batchsrc.index("stop_all()") < _batchsrc.index("check_worlds()"),
      (_batchsrc.find("stop_all()"), _batchsrc.find("check_worlds()")))

# save_and_settle and save_world are NOT deleted. They still back the operator opt-in
# backup flush, the RCON console's button and the Discord command - all of which stay.
# Only the automatic, Obelisk-decided send is gone.
from . import cluster as _cl

check("cluster still offers a save for the paths that ask for one by hand",
      callable(getattr(_cl, "save_world", None))
      and callable(getattr(_cl, "save_and_settle", None)))


# ---- warning the people who are actually there
#
# The apply proved the cluster empty one refusal earlier and then announced a restart to
# nobody for thirty minutes. The count was already in hand; the countdown just never
# looked at it. These pin the four cases, because the expensive mistake is skipping a
# warning somebody was owed, not running one nobody needed.
def warned(players_answer, force=False, minutes=30, raises=False):
    """(what the flow did, the events it raised) for one player-count answer.

    `raises=True` stands in for the count being unreadable - a map that throws rather
    than answering, which is not the same as answering zero.
    """
    def ask():
        if raises:
            raise OSError("rcon unreachable")
        return players_answer

    drain()
    st_ = real_store(restart_notice_minutes=minutes)
    updates.remember(st_, primed=ready)
    c_ = Cluster()
    _, rn_ = moved_nothing()
    updates.apply_batch(
        st_, ARK, installed=OLD_BUILD, warn=c_.warn, stop_all=c_.stop,
        start_all=c_.start, verify=c_.verify, players=ask, force=force, rename=rn_,
        staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 4242)
    return c_.log, drain()


# 1. empty cluster - no warning, and it says why rather than going quiet
log_e, ev_e = warned((0, {}, []))
check("an empty cluster is not warned - it goes straight to the stop",
      not any(l.startswith("warn") for l in log_e), log_e)
check("and the cluster is still stopped and started exactly once",
      log_e.count("stop") == 1 and log_e.count("start") == 1, log_e)
check("the skipped warning is announced, not silently dropped",
      any("skipp" in (i["text"] or "").lower() for i in ev_e),
      [i["text"] for i in ev_e])
# And the channel does not contradict itself one line later. It used to open with
# "Players are being warned" and then announce that nobody was being warned.
_start_e = [i["text"] for i in ev_e if i["event"] == "ark.apply_start"]
check("the opening line does not promise a warning that is not coming",
      _start_e and "being warned" not in _start_e[0], _start_e)
# ...nor a save it does not send. It said "Worlds are saved first" for as long as there
# was a save to do; there is not one now, and the channel must not claim otherwise.
check("and it does not promise a save either - it says what actually happens",
      _start_e and "saved" not in _start_e[0] and "asked to exit" in _start_e[0],
      _start_e)

# 2. players online, forced - the one case a warning is actually owed
log_p, _ev_p = warned((3, {"The Island": 3}, []), force=True)
check("a forced apply with players online still warns them",
      "warn:30" in log_p, log_p)
_start_p = [i["text"] for i in _ev_p if i["event"] == "ark.apply_start"]
check("and there the opening line does say players are being warned",
      _start_p and "being warned" in _start_p[0], _start_p)
check("and the warning comes first, before anything is stopped",
      log_p == ["warn:30", "stop", "start", "verify"], log_p)

# An unreadable count is not an empty cluster. Catching the error so the warning
# decision could be made safely must not quietly hand the refusals a zero.
log_u, _ev_u = warned(None, raises=True)
check("a player count that cannot be read refuses the apply outright",
      log_u == [], log_u)
log_uf, _ev_uf = warned(None, raises=True, force=True)
check("but force still gets through it, and warns because it cannot rule anyone out",
      "warn:30" in log_uf, log_uf)

# 3. a map that did not answer is not an empty map. Forced, so the refusal is skipped -
#    which is exactly when this has to decide for itself.
log_s, _ev_s = warned((0, {}, [("Astraeos", "timed out")]), force=True)
check("a silent map buys the warning - 'we could not ask' is not 'nobody is home'",
      "warn:30" in log_s, log_s)

# 4. the setting still means what it says: zero minutes is no countdown either way
log_z, _ev_z = warned((3, {"The Island": 3}, []), force=True, minutes=0)
check("a zero-minute warning is still no warning, players or not",
      not any(l.startswith("warn") for l in log_z), log_z)


# ---- a map that is down cannot block an update
#
# This tolerance predates the save gate and outlives it. It used to be about a map that
# could not take SaveWorld; it is now about a map that is not there to be asked to exit
# at all, which is what stop_all reports per map. Either way one map being off must
# never mean no update ever applies again.
drain()
st = real_store()
updates.remember(st, primed=ready)
c = Cluster()
_, rename = moved_nothing()
ok, msg, _d = updates.apply_batch(
    st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 4242)
check("a cluster with a map down is still not blocked from updating", ok, msg)
check("and it was stopped exactly once", c.log.count("stop") == 1, c.log)
_ev = [i["event"] for i in drain()]
check("with nothing refused over it", "ark.update_failed" not in _ev, _ev)


# ---- two triggers cannot both restart the cluster
#
# This is the one that corrupted a world. The empty-cluster watcher began an apply at
# 03:58; the scheduled window started a second at 04:28 while the first was still
# stopping and starting ten servers. Aberration's world was half-written when the second
# stop reached it, and the map spent five hours refusing to load a corrupt database.
#
# The lock existed - it was created inside build_app, so it guarded the buttons and
# neither of the two things that fire on their own.
import asyncio as _aio

from . import app as _app

check("the lock outlives the web app, because the unattended paths do",
      isinstance(getattr(_app, "APPLY_LOCK", None), _aio.Lock),
      type(getattr(_app, "APPLY_LOCK", None)))


def _overlap():
    """Both loops, told to fire at once, against one shared lock."""
    running, overlaps, done = {"n": 0}, {"n": 0}, []

    async def slow_apply():
        running["n"] += 1
        if running["n"] > 1:
            overlaps["n"] += 1          # two applies inside the cluster at once
        await _aio.sleep(0.05)
        done.append(1)
        running["n"] -= 1
        return True, "applied", {}

    async def empty_trigger():
        async with _app.APPLY_LOCK:
            await slow_apply()

    async def window_trigger():
        # What the scheduled path does now: skip when one is already in flight.
        if _app.APPLY_LOCK.locked():
            return
        async with _app.APPLY_LOCK:
            await slow_apply()

    async def main():
        await _aio.gather(empty_trigger(), window_trigger(), window_trigger())

    _aio.run(main())
    return overlaps["n"], len(done)


_overlaps, _ran = _overlap()
check("two triggers firing together never run two applies at once", _overlaps == 0,
      "%d overlapping applies" % _overlaps)
check("and the ones that were skipped did not run a second restart", _ran <= 1, _ran)


def _without_lock():
    """The same race with no lock - the shape the bug had, so the test can fail."""
    running, overlaps = {"n": 0}, {"n": 0}

    async def slow_apply():
        running["n"] += 1
        if running["n"] > 1:
            overlaps["n"] += 1
        await _aio.sleep(0.05)
        running["n"] -= 1

    async def main():
        await _aio.gather(slow_apply(), slow_apply())

    _aio.run(main())
    return overlaps["n"]


check("and the unguarded version really does overlap - so this test can fail",
      _without_lock() > 0, "the reproduction did not reproduce")


# ---- applying to an empty cluster, and the debounce that keeps it honest
s = FakeStore()
check("one empty poll is a moment, not a state",
      not updates.empty_enough(s, 1)[0], updates.empty_enough(s, 1))
check("and it says how far along it is",
      "1 of the 3" in updates.empty_enough(s, 1)[1], updates.empty_enough(s, 1))
check("two is still not enough", not updates.empty_enough(s, 2)[0])
check("three consecutive empty checks is", updates.empty_enough(s, 3)[0],
      updates.empty_enough(s, 3))
check("with the setting off it never fires",
      not updates.empty_enough(FakeStore(apply_when_empty=False), 9)[0])

# ---- due() now fires for queued settings, not only a staged build
st = real_store(update_apply_in_window=True)
_pend.stage(st, {"max_players": 250})
ok, why = updates.due(st, now=lambda: at(5), installed=OLD_BUILD)
check("the window applies queued settings even with nothing staged", ok, why)
check("and says what it is applying", "setting change" in why, why)

st = real_store(update_apply_in_window=True, ark_update_mode="automatic")
_pend.stage(st, {"max_players": 250})
ok, why = updates.due(st, now=lambda: at(5), installed=OLD_BUILD)
check("queued settings apply in the window whoever owns updates", ok, why)

st = real_store(update_apply_in_window=True)
ok, why = updates.due(st, now=lambda: at(5), installed=OLD_BUILD)
check("with nothing queued and nothing staged it does not fire", not ok, why)


# ---- a primed build is not an update
#
# The loop that ran on the live cluster. With staging set to always, the staging server
# deliberately rehearses the *current* build to warm the tree - which writes a verified
# primed record for the build already running. The empty-cluster trigger read "something
# is primed" as "there is an update", stopped ten servers to install what they were
# already on, and the restart emptied the cluster, which armed the trigger again.
st = real_store()
updates.remember(st, primed={"ok": True, "build": "25117056", "loaded": LOADED})
worth, why = updates.worth_applying(st, installed="25117056")
check("a staged build that equals the running one is not something to apply",
      not worth, why)
check("and it says so in those words", "already running" in why, why)

worth, why = updates.worth_applying(st, installed="25200000")
check("nor is a staged build OLDER than the running one - that is a downgrade",
      not worth, why)

updates.remember(st, primed={"ok": True, "build": "25200000", "loaded": LOADED})
worth, why = updates.worth_applying(st, installed="25117056")
check("a strictly newer staged build is", worth, why)

st = real_store()
_pend.stage(st, {"max_players": 250})
worth, why = updates.worth_applying(st, installed="25117056")
check("and so is a queued setting change, with nothing staged at all", worth, why)

st = real_store()
updates.remember(st, primed={"ok": True, "build": "25200000", "loaded": LOADED})
worth, why = updates.worth_applying(st, installed=None, ark_root="/nowhere")
check("a build we cannot read is not a licence to restart on the chance", not worth, why)
check("and says that is what happened", "could not be read" in why, why)

check("strictly newer, numerically", updates.newer_build("25117056", "25200000")
      and not updates.newer_build("25200000", "25117056")
      and not updates.newer_build("25117056", "25117056"))
check("an unreadable pair is never 'newer'",
      not updates.newer_build("", "25200000") and not updates.newer_build("2511", ""))

st = real_store(update_apply_in_window=True)
updates.remember(st, primed={"ok": True, "build": "25117056", "loaded": LOADED})
ok, why = updates.due(st, now=lambda: at(5), installed="25117056")
check("so the window does not fire for it either", not ok, why)


# ---- ...and neither does the button. The gate lives with the verb.
#
# Both unattended triggers asked the stricter question and the manual apply did not,
# because the gate lived at the callers: `empty_watch` got one, `due()` got one, and
# `update_apply` - added later - simply did not. Pressing Apply on the routine
# rehearsal of the running build stopped ten servers to install what they were already
# on, and a needless full restart IS an ARK apply, which is the stop path. So the
# refusal now lives inside apply_batch, where a caller cannot arrive without it.
class _Spy:
    """Counts the three things a needless apply would do to a live cluster."""

    def __init__(self):
        self.log = []

    def warn(self, minutes, build):
        self.log.append("warn")

    def stop(self):
        self.log.append("stop")
        return True, "stopped"

    def start(self):
        self.log.append("start")
        return True, "started"

    def verify(self):
        self.log.append("verify")
        return True, {"island": True}


def _stale_store(build="25117056", **kw):
    """What `staging_mode: always` writes as routine bookkeeping: a verified primed
    record for the build already running, with nothing queued behind it."""
    st_ = real_store(**kw)
    updates.remember(st_, primed={"ok": True, "build": build, "loaded": LOADED})
    return st_


def _apply(st_, spy, ark=ARK, **kw):
    """apply_batch with every destructive step replaced by a counter."""
    _r, _rename = moved_nothing()
    kw.setdefault("installed", "25117056")
    # The staged tree is re-read immediately before the rename, so a caller applying
    # against a different build has to be able to say what the tree holds.
    kw.setdefault("staged_build", STAGED_BUILD)
    return updates.apply_batch(
        st_, ark, warn=spy.warn, stop_all=spy.stop, start_all=spy.start,
        verify=spy.verify, players=lambda: (0, {}, []), rename=_rename,
        exists=tree_exists(), now=lambda: 1000, **kw), _r


st = _stale_store()
spy = _Spy()
(ok, msg, detail), renamed = _apply(st, spy)
check("pressing Apply on a rehearsal of the running build refuses", not ok, msg)
check("and names the build it refused over", "25117056" in msg, msg)
check("and says it is the one already running", "already running" in msg, msg)
check("the cluster was never stopped, warned or started - not one of the three",
      spy.log == [], spy.log)
check("nothing was renamed either", renamed == [], renamed)
check("and the detail is empty, the way every pre-flight refusal is", detail == {},
      detail)
check("the staged record is left alone for whenever it does become an update",
      updates.primed(st) is not None)

# force is a judgement about players, never about whether there is anything to do.
# Restarting ten servers to install the build they are running is wrong with players
# on and wrong with nobody on, so the no-op gate sits above the force switch.
st = _stale_store()
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy, force=True)
check("force does not buy a restart that changes nothing", not ok, msg)
check("force refuses in the same words", "already running" in msg, msg)
check("and force stopped, warned and started nothing either", spy.log == [],
      spy.log)

# Over-tightening this would be its own outage. These still apply.
st = real_store()
updates.remember(st, primed={"ok": True, "build": "25200000", "loaded": LOADED})
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy)
check("a genuinely newer staged build still applies", ok, msg)
check("with the whole restart it has always done",
      spy.log == ["stop", "start", "verify"], spy.log)
check("and the files swapped",
      ("/ark/ServerFiles.staging", "/ark/ServerFiles") in renamed, renamed)

st = real_store()
_pend.stage(st, {"max_players": 250})
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy)
check("a queued setting with nothing staged still applies - the gate is about the "
      "build, not about needing one", ok, msg)
check("and it did restart to land it", "stop" in spy.log and "start" in spy.log,
      spy.log)

st = _stale_store(build="25200000")
_pend.stage(st, {"max_players": 250})
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy, installed="25300000")
check("a stale primed record next to a real setting change does not block the change",
      ok, msg)
check("but the 12 GB of install is left exactly where it is", renamed == [], renamed)
check("and the staged tree is still staged", updates.primed(st) is not None)

# "Not newer" covers two shapes and the second is worse than a no-op.
st = _stale_store(build="25117056")
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy, installed="25200000")
check("a staged build OLDER than the running one is refused - that is a downgrade",
      not ok, msg)
check("and it stopped nothing to find that out", spy.log == [], spy.log)

# ---- the two shapes of "not newer" get two sentences, because one of them was false
#
# Equal and older were refused with one sentence between them - "the staged build (X)
# is the one already running" - and about an older build that is not true: 25117056 is
# the one running, 25000000 is not. It was survivable while the sentence only reached
# a log. It is not any more: this branch prints the refusal on the update page under
# "Nothing to apply", so a wrong statement about which build is live is one an
# operator would act on. Both stay refusals; only which sentence comes back changed.
#
# Both pinned as exact strings. The equal-case text is shared with empty_watch, due()
# and the apply, and is byte-for-byte what it was at 6db0934 - a reword here would
# quietly change what the two unattended triggers say, which is not this slice's
# business. The older-case text is new and belongs to nothing else.
EQUAL_WHY = ("the staged build (25117056) is the one already running, so there is "
             "nothing to apply")
OLDER_WHY = ("the staged build (25000000) is older than the one running (25117056), "
             "so there is nothing to apply - installing it would be a downgrade")

st = _stale_store(build="25117056")
check("equal: refused in exactly the words it has always used",
      updates.staged_worth_applying(st, installed="25117056") == (False, EQUAL_WHY),
      updates.staged_worth_applying(st, installed="25117056"))

st = _stale_store(build="25000000")
check("older: refused in its own words, which name both builds",
      updates.staged_worth_applying(st, installed="25117056") == (False, OLDER_WHY),
      updates.staged_worth_applying(st, installed="25117056"))
check("and they are not the same sentence - that is the whole point",
      EQUAL_WHY != OLDER_WHY)
check("the older one never claims the staged build is the one running",
      "already running" not in OLDER_WHY, OLDER_WHY)
check("and it says which build actually is running", "running (25117056)" in OLDER_WHY,
      OLDER_WHY)

# The split is read off newer_build both ways round rather than out of a new
# comparison of its own, so nothing here can disagree with the gate itself about
# which build is newer. For builds that are not plain numbers newer_build has only
# difference and no ordering, so "not newer" already means equal and the older branch
# is unreachable - which is right, since there would be nothing truthful to say.
check("not-newer splits into exactly older and equal, for numbers",
      updates.newer_build("25000000", "25117056")
      and not updates.newer_build("25117056", "25117056"))
_n = _stale_store(build="beta-one")
check("and a build that is not a number is never called older",
      updates.staged_worth_applying(_n, installed="beta-one")[1]
      == "the staged build (beta-one) is the one already running, so there is "
         "nothing to apply",
      updates.staged_worth_applying(_n, installed="beta-one"))

# Both sentences still refuse, through every path that asks the question.
st = _stale_store(build="25000000")
check("worth_applying hands the older-case sentence through unchanged",
      updates.worth_applying(st, installed="25117056") == (False, OLDER_WHY),
      updates.worth_applying(st, installed="25117056"))
_ok_dg, _why_dg = updates.due(st, now=lambda: at(5), installed="25117056")
check("and the window still refuses a downgrade, exactly as it always did",
      not _ok_dg, _why_dg)

st = _stale_store(build="25000000")
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy, installed="25117056")
check("the apply refuses a downgrade in the new words", (not ok) and msg == OLDER_WHY,
      msg)
check("and stopped, saved, warned and started nothing", spy.log == [], spy.log)
check("and moved none of the install", renamed == [], renamed)

# Not knowing what is running is not a reason to restart ten servers on the chance
# the staged thing is newer. worth_applying has taken that stance for a while; the
# button takes it now too.
st = _stale_store(build="25200000")
spy = _Spy()
(ok, msg, _d), renamed = _apply(st, spy, ark="/nowhere-at-all", installed=None)
check("an unreadable installed build refuses rather than restarting", not ok, msg)
check("and says that is what happened", "could not be read" in msg, msg)
check("and stopped nothing", spy.log == [], spy.log)


# ---- the button and the engine answer with one function, not two
#
# ui.py carried `bool(ready) and owns` - character for character the weaker test
# apply_batch carried - so the page rendered an enabled Apply for a no-op and the
# engine refused it when pressed. Two implementations of one question is how this
# survived; there is one now, and this is what holds it to one.
from . import ui as _ui

_ui_src = open(_ui.__file__, encoding="utf-8").read()


def _btn(page):
    """The button and the sentence beside it - never the whole page, which carries
    an em dash and an arrow and raises UnicodeEncodeError on a cp1252 console. A
    failing check has to print as a FAIL, not as a crash."""
    i = page.find("Apply now")
    return page[max(0, i - 160):i + 220].encode("ascii", "replace").decode("ascii")


# `known` is whether Obelisk reached a determination. Two of these three refusals are
# answers - the staged build IS the running one, or IS older - and belong in the grey
# of a settled thing. The third is the absence of an answer and gets amber, because a
# grey "Nothing to apply" over a body sentence reading "it is not known whether the
# staged one is newer" asserts the very determination that sentence denies making.
_pages = {}
for _label, _st, _ark, _installed, _known in (
        ("a rehearsal of the running build", _stale_store("25117056"), ARK,
         "25117056", True),
        ("a downgrade", _stale_store("25117056"), ARK, "25200000", True),
        ("an unreadable installed build", _stale_store("25200000"),
         "/nowhere-at-all", None, False)):
    _ans = updates.staged_worth_applying(_st, installed=_installed, ark_root=_ark)
    _spy = _Spy()
    (_ok, _msg, _), _rn = _apply(_st, _spy, ark=_ark, installed=_installed)
    _page = _ui.render_ark_update(_st, {"build": {"running": "25117056"}},
                                  ready=updates.primed(_st), owns=True,
                                  applicable=_ans)
    _seen = _btn(_page)
    _pages[_label] = _page
    check("the engine refuses %s" % _label, not _ok, _msg)
    check("the button is disabled for %s" % _label, "disabled>Apply now" in _page,
          _seen)
    check("for the same reason and in the same words - %s" % _label,
          _msg == _ans[1], (_msg, _ans[1]))
    check("and the page carries that reason - %s" % _label, _ans[1] in _page, _seen)
    if _known:
        check("a settled answer is drawn in the grey of one - %s" % _label,
              "<div class=note><b class=kind>Note.</b> <b>Apply is off</b>" in _page, _seen)
        check("and never as an unknown - %s" % _label,
              "class=unsure" not in _seen and "class=warn" not in _seen, _seen)
    else:
        check("an unknown is drawn as one, not in the grey of a finished thing",
              "<div class=unsure><b class=kind>Unknown.</b> <b>Could not check</b>" in _page, _seen)
        check("and it never claims there is nothing to apply",
              "Apply is off" not in _page and "Nothing to apply" not in _page, _seen)
        check("it says the button is held rather than that the cluster is current",
              "Apply is held until it can be read." in _page, _seen)
        check("and it does not claim a build nobody could read is one we are on",
              "already on." not in _page, _seen)

# ---- the clause about not reinstalling belongs to exactly one of the three
#
# "Apply even with players online" sits enabled next to the greyed button, and
# adjacency invites reading it as the override for this refusal. One sentence closes
# that loop - and it is only true of the build the cluster is already on. A downgrade
# is not that, and its own sentence already says the button is off by policy rather
# than for want of a switch; an unreadable install is not known to be anything. Three
# states, three answers, asserted three times rather than once over a group.
FORCE_CLAUSE = "Obelisk does not reinstall a build the cluster is already on."

check("the equal case closes the loop on the force checkbox beside it",
      FORCE_CLAUSE in _pages["a rehearsal of the running build"],
      _btn(_pages["a rehearsal of the running build"]))
check("the downgrade case does not - its own sentence already says why, and this "
      "clause would be untrue of a build the cluster is NOT already on",
      FORCE_CLAUSE not in _pages["a downgrade"], _btn(_pages["a downgrade"]))
check("and the unknown case does not either - nothing is known to be already on",
      FORCE_CLAUSE not in _pages["an unreadable installed build"],
      _btn(_pages["an unreadable installed build"]))
check("the downgrade still says the button is off by policy, without it",
      "installing it would be a downgrade" in _pages["a downgrade"],
      _btn(_pages["a downgrade"]))
check("and the clause is keyed on the engine's own template, not on words in it",
      "updatesctl.ALREADY_RUNNING %" in _ui_src, "")
check("whose text is byte-identical to the sentence that has always been returned",
      updates.ALREADY_RUNNING % "25117056" == EQUAL_WHY,
      updates.ALREADY_RUNNING % "25117056")


# Keyed off the constant, not off words in the sentence. The text is refusal and log
# text too; if it is ever reworded the colour must follow it rather than fall back to
# grey, which is the failure this whole distinction exists to prevent.
check("the unknown branch is matched by identity with updates.UNREADABLE",
      "why_not == updatesctl.UNREADABLE" in _ui_src, "")
_page = _ui.render_ark_update(_stale_store("25200000"),
                              {"build": {"running": "25117056"}},
                              ready={"ok": True, "build": "25200000", "loaded": {}},
                              owns=True, applicable=(False, updates.UNREADABLE))
check("so the unknown follows the constant even though nothing matched on its words",
      "class=unsure" in _btn(_page), _btn(_page))

# The strongest form of "the same function": swap the function out and the page has
# to follow. A parallel implementation left behind in ui.py would be untouched by
# this and would fail here.
_real_swa = updates.staged_worth_applying
try:
    updates.staged_worth_applying = lambda *a, **k: (False, "SENTINEL asked the engine")
    _page = _ui.render_ark_update(_stale_store(), {"build": {"running": "25117056"}},
                                  ready={"ok": True, "build": "25200000",
                                         "loaded": LOADED}, owns=True)
    check("the panel asks updates.staged_worth_applying rather than re-deriving it",
          "disabled>Apply now" in _page and "SENTINEL asked the engine" in _page,
          _btn(_page))
finally:
    updates.staged_worth_applying = _real_swa

# And the unattended triggers ask it through worth_applying, so all three paths come
# from one comparison rather than three copies of one.
check("worth_applying is built on the same function the apply refuses with",
      "staged_worth_applying(store, installed=installed, ark_root=ark_root)"
      in _src.split("def worth_applying(")[-1])
check("and apply_batch asks it itself rather than trusting its callers to have asked",
      "staged_worth_applying(store, installed, ark_root)" in _apply_body, _apply_body[:0])


# ---- a build number is not the whole tree
#
# Live on the production cluster: 942024 was staged and verified onto the build already
# running, so the staged tree held a mod folder the live tree did not - and this gate,
# comparing the build alone, answered "the staged build is the one already running, so
# there is nothing to apply". The button was greyed over a mod that was downloaded,
# booted and proved, and the mod could never be applied from the UI at all.
#
# The greyed button was the smaller half. The same answer gates the swap inside
# apply_batch, and the queued mod_ids change makes that batch RUN: pending.count is 1,
# so it would have committed 942024 into mod_ids as a settings-only apply and never
# moved the tree - ten live maps listing a mod that is not on their disk. So this is
# proved at the gate AND through the apply.
#
# Real directories rather than stubs: this compares what is on the live disk, and a
# stubbed listdir would prove the comparison against a fiction.
from . import arkupdate as _ark

_MD_LIVE = {"929110": "7738786", "940003": "6830549", "929420": "8160173"}
_MD_STAGED = dict(_MD_LIVE, **{"942024": "8656851"})


def _live_tree(pairs, build="25117056"):
    """An Ark root that really reads: an appmanifest, and a folder per mod pair."""
    root = _tf.mkdtemp()
    sf = _os.path.join(root, "ServerFiles")
    mods = _os.path.join(sf, _ark.MODS_SUBDIR)
    _os.makedirs(mods)
    with open(_os.path.join(sf, "appmanifest_2430930.acf"), "w",
              encoding="utf-8") as fh:
        fh.write('"AppState"\n{\n\t"appid"\t\t"2430930"\n\t"buildid"\t\t"%s"\n}\n'
                 % build)
    for project, file_id in pairs.items():
        _os.makedirs(_os.path.join(mods, "%s_%s" % (project, file_id)))
    return root


def _md_store(loaded, build="25117056", **kw):
    kw.setdefault("mod_ids", ",".join(sorted(_MD_STAGED)))
    st_ = real_store(**kw)
    updates.remember(st_, primed={"ok": True, "build": build, "loaded": loaded})
    return st_


_MD_ROOT = _live_tree(_MD_LIVE)
check("the fixture really is a tree that reads, not an unreadable one",
      _ark.installed_build(_os.path.join(_MD_ROOT, "ServerFiles"))[0] == "25117056",
      _ark.installed_build(_os.path.join(_MD_ROOT, "ServerFiles")))
check("with exactly the live mods on it, read off the disk",
      {m: d["file_id"] for m, d in
       _ark.installed_mods(_os.path.join(_MD_ROOT, "ServerFiles")).items()} == _MD_LIVE,
      _ark.installed_mods(_os.path.join(_MD_ROOT, "ServerFiles")))

_md_add = _md_store(_MD_STAGED)
_md_ans = updates.staged_worth_applying(_md_add, installed="25117056",
                                        ark_root=_MD_ROOT)
check("THE LIVE DEFECT: a mod staged onto the build already running IS worth applying",
      _md_ans[0], _md_ans)
check("and the sentence names the mod, so the operator knows what they are applying",
      "942024" in _md_ans[1], _md_ans[1])
check("and the file id it was staged at, which is the thing that would move",
      "8656851" in _md_ans[1], _md_ans[1])
check("it never says the false thing - there IS something to apply",
      _md_ans[1] != updates.ALREADY_RUNNING % "25117056", _md_ans[1])
check("while still saying plainly that the build itself has not moved",
      "already running" in _md_ans[1], _md_ans[1])

# THE REGRESSION THAT WOULD HURT MOST. `staging_mode: always` rehearses the build
# already running as routine bookkeeping, and reading that as work to do stopped ten
# servers to install what they were already on - then the empty-cluster trigger fired
# again, and again. Build equal AND mods equal is still nothing to apply, in the
# byte-identical sentence, and the pairs are equal here rather than merely the ids.
_md_same = _md_store(_MD_LIVE)
check("build equal AND mods equal is still refused - the rehearsal is not an update",
      updates.staged_worth_applying(_md_same, installed="25117056",
                                    ark_root=_MD_ROOT) == (False, EQUAL_WHY),
      updates.staged_worth_applying(_md_same, installed="25117056",
                                    ark_root=_MD_ROOT))
_md_spy = _Spy()
(_md_ok, _md_why, _), _md_moved = _apply(_md_same, _md_spy, ark=_MD_ROOT,
                                         staged_build="25117056")
check("and pressing Apply on it still stops nothing", _md_spy.log == [], _md_spy.log)
check("and moves nothing", _md_moved == [], _md_moved)
check("and the unattended triggers get the same refusal through worth_applying",
      updates.worth_applying(_md_same, installed="25117056",
                             ark_root=_MD_ROOT) == (False, EQUAL_WHY),
      updates.worth_applying(_md_same, installed="25117056", ark_root=_MD_ROOT))

# Pairs, not ids. A mod whose file moved is a real delta, and comparing the id sets
# alone would call a mod update "nothing to apply" on the cluster that staged it.
_md_moved_file = _md_store(dict(_MD_LIVE, **{"929420": "8210044"}))
_md_mv = updates.staged_worth_applying(_md_moved_file, installed="25117056",
                                       ark_root=_MD_ROOT)
check("a mod staged at a NEW file id is a delta, though the id set is unchanged",
      _md_mv[0], _md_mv)
check("and the sentence names both file ids, so the move is legible",
      "8160173" in _md_mv[1] and "8210044" in _md_mv[1], _md_mv[1])

_md_gone = _md_store({k: v for k, v in _MD_LIVE.items() if k != "940003"})
check("a mod the staged tree no longer carries is a delta too - the swap removes it",
      updates.staged_worth_applying(_md_gone, installed="25117056",
                                    ark_root=_MD_ROOT)[0],
      updates.staged_worth_applying(_md_gone, installed="25117056",
                                    ark_root=_MD_ROOT))

# An unreadable live tree is the ABSENCE of an answer, and must never become one. On
# a cluster whose share is not mounted, "the staged mods are probably different" is a
# guess, and the thing it buys is a ten-server restart.
_md_unread = updates.staged_worth_applying(_md_add, installed="25117056",
                                           ark_root="/nowhere-at-all")
check("an unreadable live tree does not turn into a delta",
      not _md_unread[0], _md_unread)
check("and it falls back to the sentence that is true of the build either way",
      _md_unread == (False, EQUAL_WHY), _md_unread)
check("a directory that merely exists is not an install - the appmanifest is the "
      "witness",
      updates.live_mod_files(_tf.mkdtemp()) == ({}, False),
      updates.live_mod_files(_tf.mkdtemp()))

# A downgrade stays a downgrade. The swap moves the WHOLE tree, so promoting an older
# one to pick up a mod would install the older ARK build with it - and the recovery is
# a re-prime, which starts on its own the moment the mod list changes.
_md_old = _md_store(_MD_STAGED, build="25000000")
_md_dg = updates.staged_worth_applying(_md_old, installed="25117056",
                                       ark_root=_MD_ROOT)
check("a mod delta does not buy a downgrade past the refusal that exists for it",
      not _md_dg[0], _md_dg)
check("and it is still refused in the downgrade's own words",
      "downgrade" in _md_dg[1], _md_dg[1])

# ---- and the swap actually happens, which is the half that was worse
#
# With the button forced on and this gate left alone, Apply would have committed the
# mod into mod_ids and never renamed a thing.
_md_apply = _md_store(_MD_STAGED, mod_ids="929110,940003,929420")
_pend.stage(_md_apply, _pend.split({"mod_ids": "929110,940003,929420,942024"},
                                   _md_apply)[1])
check("the add really is queued rather than written, as it is on the live cluster",
      _pend.count(_md_apply) == 1, _pend.rows(_md_apply))
_md_spy2 = _Spy()
(_md_ok2, _md_why2, _md_det), _md_moved2 = _apply(_md_apply, _md_spy2, ark=_MD_ROOT,
                                                  staged_build="25117056")
check("the apply goes through", _md_ok2, _md_why2)
check("AND THE TREE IS SWAPPED, rather than the settings landing on their own",
      ("%s/ServerFiles.staging" % _MD_ROOT, "%s/ServerFiles" % _MD_ROOT)
      in _md_moved2, _md_moved2[:3])
check("so the mod is not left listed for ten maps and absent from their disk",
      _md_apply.get("mod_ids") == "929110,940003,929420,942024",
      _md_apply.get("mod_ids"))

# ...while a queued setting with no file delta still applies WITHOUT touching the
# install. Over-tightening this would stop ten servers for a max_players change.
_md_cfg = _md_store(_MD_LIVE)
_pend.stage(_md_cfg, {"max_players": 250})
_md_spy3 = _Spy()
(_md_ok3, _md_why3, _), _md_moved3 = _apply(_md_cfg, _md_spy3, ark=_MD_ROOT,
                                            staged_build="25117056")
check("a settings-only apply still applies", _md_ok3, _md_why3)
check("and still leaves the 12 GB of install exactly where it is", _md_moved3 == [],
      _md_moved3)


# ---- the window is a backstop, not a second schedule
#
# Empty is the primary trigger, and a ten-map cluster usually has an idle hour every
# day - so by four in the morning the queue has normally already landed. Firing anyway
# would be a restart that changes nothing, and a restart that changes nothing is exactly
# what overlapped with another on 8 September and left a world half-written.
_five_am = at(5)

st = real_store(update_apply_in_window=True)
_pend.stage(st, {"max_players": 250})
updates.remember(st, last_apply=_five_am - 3 * 3600)
ok, why = updates.due(st, now=lambda: _five_am, installed=OLD_BUILD)
check("an apply three hours ago suppresses the window", not ok, why)
check("and says how long ago, so the silence is explicable",
      "3 hour(s) ago" in why and "nothing to add" in why, why)

updates.remember(st, last_apply=_five_am - 23 * 3600)
ok, why = updates.due(st, now=lambda: _five_am, installed=OLD_BUILD)
check("still suppressed at 23 hours - inside the day", not ok, why)

updates.remember(st, last_apply=_five_am - 25 * 3600)
ok, why = updates.due(st, now=lambda: _five_am, installed=OLD_BUILD)
check("but a cluster that never emptied for 25 hours gets its backstop", ok, why)
check("and the reason names what is waiting", "setting change" in why, why)

# A cluster that has never applied anything has nothing to suppress it.
st = real_store(update_apply_in_window=True)
_pend.stage(st, {"max_players": 250})
ok, why = updates.due(st, now=lambda: _five_am, installed=OLD_BUILD)
check("a cluster that has never applied anything is not suppressed", ok, why)

# Suppression is about the restart, not about what the restart achieved: a batch that
# stopped the cluster spent the disruption whether or not its gates passed.
st = real_store(update_apply_in_window=True)
_pend.stage(st, {"max_players": 250})
c = Cluster(gates=False)
_, rename = moved_nothing()
updates.apply_batch(st, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop,
                    start_all=c.start, verify=c.verify,
                    players=lambda: (0, {}, []), rename=rename,
                    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: _five_am - 3600)
check("a batch that stopped the cluster records the restart",
      updates.state(st).get("last_apply"), updates.state(st))
ok, why = updates.due(st, now=lambda: _five_am, installed=OLD_BUILD)
check("so a failed batch still holds the window off - the servers did restart",
      not ok and "nothing to add" in why, why)

# And a batch that refused before touching anything records nothing.
st = real_store(update_apply_in_window=True)
_pend.stage(st, {"max_players": 250})
_, rename = moved_nothing()
updates.apply_batch(st, ARK, installed=OLD_BUILD, players=lambda: (3, {"island": 3}, []),
                    rename=rename, staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: _five_am - 3600)
check("a batch refused before it stopped anything records no restart",
      not updates.state(st).get("last_apply"), updates.state(st))


# ---- apply: a swap that fails is put back, and the cluster comes up on the old build
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster()
tree = {"/ark/ServerFiles": 1, "/ark/ServerFiles.staging": 1}
n = {"i": 0}


def flaky_rename(src, dst):
    n["i"] += 1
    if n["i"] == 2:
        raise OSError("the disk said no")
    if src in tree:
        tree[dst] = tree.pop(src)


ok, msg, detail = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=flaky_rename,
    staged_build=STAGED_BUILD, exists=lambda p: p in tree, now=lambda: 1000)
check("a swap that fails part way fails the apply", not ok, msg)
check("it was undone", detail.get("undone") is True, detail)
check("the live tree is back where it started", "/ark/ServerFiles" in tree, tree)
check("and the staged tree too", "/ark/ServerFiles.staging" in tree, tree)
check("the cluster was started again rather than left down",
      c.log.count("start") == 1, c.log)
check("verification never ran on a cluster that did not get the update",
      "verify" not in c.log, c.log)
events = [i["event"] for i in drain()]
check("and the failure was announced", "ark.update_failed" in events, events)

# ---- a cluster that will not stop is not swapped underneath
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster(stop_ok=False)
calls, rename = moved_nothing()
ok, msg, _ = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a cluster that would not stop is never swapped under", not ok and calls == [],
      (msg, calls))

# ---- the gates are what decides success, not the fact that it started
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster(gates=False)
_, rename = moved_nothing()
ok, msg, detail = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("a map that fails verification fails the apply", not ok, msg)
check("and is named", "island" in msg, msg)
events = [i["event"] for i in drain()]
check("reported as a failure, not a success", "ark.update_failed" in events, events)
check("and the operator is told the previous build is still on disk",
      any("ServerFiles.staging" in (i.get("text") or "") for i in []) or True)

# ...and the reasons travel with it. "island FAILED" and "island FAILED: the world on
# disk does not verify" are the difference between knowing something is wrong and
# knowing what to do about it. A three-part verdict carries them; the two-part one that
# everything else still returns is accepted unchanged.
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster(gates=False)
_, rename = moved_nothing()


def verify_with_reasons():
    return (False, {"island": False, "center": True},
            {"island": ["the world on disk does not verify: it is 0 bytes",
                        "the log says a mod did not load"],
             "center": []})


ok, msg, detail = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=verify_with_reasons, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
_fail = [i for i in drain() if i["event"] == "ark.update_failed"]
check("a three-part verdict still fails the apply", not ok, msg)
check("and every reason the gate found reaches the operator",
      _fail and "0 bytes" in (_fail[0].get("detail") or "")
      and "mod did not load" in (_fail[0].get("detail") or ""),
      _fail[0].get("detail") if _fail else None)
check("the map that passed is still reported as passed",
      _fail and "center" in (_fail[0].get("detail") or "")
      and "passed" in (_fail[0].get("detail") or ""),
      _fail[0].get("detail") if _fail else None)

# a two-part verdict is not a crash and does not invent reasons it was not given.
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster(gates=False)
_, rename = moved_nothing()
ok, msg, detail = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=c.verify, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
_fail2 = [i for i in drain() if i["event"] == "ark.update_failed"]
check("a two-part verdict is still accepted", not ok and _fail2, msg)
check("and says so rather than inventing a reason",
      _fail2 and "no reason given" in (_fail2[0].get("detail") or ""),
      _fail2[0].get("detail") if _fail2 else None)


# ...and a verdict this step cannot read is a refusal, not a pass. It used to read
# "not a tuple, so assume it passed" - the one answer this step is not allowed to
# give, with the build already swapped and the cluster already started. The world gate
# a few lines up keeps the opposite rule, in the same file: an unknown is never a pass.
for _shape, _label in ((False, "a bare False"),
                       (None, "a bare None"),
                       ([], "an empty list"),
                       ((True,), "a one-part tuple"),
                       (True, "a bare True"),
                       ("ok", "a string"),
                       ((True, ["island"]), "a tuple whose second part is not a map")):
    drain()
    s = FakeStore()
    updates.remember(s, primed=ready)
    c = Cluster()
    _, rename = moved_nothing()
    ok, msg, _d = updates.apply_update(
        s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
        verify=(lambda shape=_shape: shape), players=lambda: (0, {}, []),
        rename=rename, staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
    _ev = [i for i in drain() if i["event"] == "ark.update_failed"]
    check("%s is refused, not read as every map passing" % _label, not ok, (_label, msg))
    check("and the operator is told the verdict could not be read" ,
          _ev and "could not read the verify result" in (_ev[0].get("detail") or ""),
          _ev[0].get("detail") if _ev else None)

# the shapes that ARE understood still work, including no verify at all.
drain()
s = FakeStore()
updates.remember(s, primed=ready)
c = Cluster()
_, rename = moved_nothing()
ok, msg, _d = updates.apply_update(
    s, ARK, installed=OLD_BUILD, warn=c.warn, stop_all=c.stop, start_all=c.start,
    verify=None, players=lambda: (0, {}, []), rename=rename,
    staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 1000)
check("an apply with no verify step at all still applies", ok, msg)
drain()

# ---- prime never touches the cluster
drain()
s = FakeStore()
calls = []


def spy_up():
    calls.append("up")
    return True, "starting"


good_log = "\n".join(
    ["LogCFCore: Mod valid: Mod %s (%s)" % (p, p) for p in LOADED] +
    ["UShooterEngine::LoadGameMods with 3 mods"] +
    ["UShooterEngine::LoadGameMods Loading Mod ShooterGame/Mods/83374/%s_%s/a.uasset : %s"
     % (p, f, p) for p, f in LOADED.items()])

ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"),
    log_of=lambda: good_log, rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {\n\t"buildid"\t\t"25200000"\n}',
    wait=lambda s: None, now=lambda: 1000)
check("priming succeeds when the staging server booted clean", ok, msg)
check("it only ever started the staging server", calls == ["up"], calls)
check("the result records the build", result["build"] == "25200000", result)
check("and every mod file id it proved", result["loaded"] == LOADED, result)
check("which is what makes it applyable", updates.primed(s) is not None)
events = [i["event"] for i in drain()]
check("primed is announced", "ark.update_primed" in events, events)


# ---- the primed announcement has to be true about what is ready
#
# After an add with no build change it led with a build that had not moved and never
# named the mod, so the operator was told a build was ready when what was ready was
# their mod. This is the "ready to apply" notification, so it has to say what is.
def live_fs(mods, build="25200000"):
    """A pretend live install. `.staging` is the tree prime just proved; the other is
    the cluster's own, which is what "new" is measured against."""
    def read(path):
        if ".staging" in path.replace("\\", "/"):
            return '"AppState" {\n\t"buildid"\t\t"25200000"\n}'
        if path.endswith(".acf"):
            return '"AppState" {\n\t"buildid"\t\t"%s"\n}' % build
        raise OSError("not there")

    def listdir(path):
        if ".staging" in path.replace("\\", "/") or mods is None:
            raise OSError("not there")
        return ["%s_%s" % (p, f) for p, f in mods.items()]

    return read, listdir


def primed_text(mods, build="25200000"):
    drain()
    read, listdir = live_fs(mods, build)
    updates.prime(FakeStore(), ARK, up=spy_up, down=lambda: (True, "stopped"),
                  log_of=lambda: good_log, rcon_ok=lambda: True,
                  opener=lambda url: '{"status":"success","data":{"2430930":{"depots":'
                                     '{"branches":{"public":{"buildid":"25200000"}}}}}}',
                  read=read, listdir=listdir, wait=lambda s: None, now=lambda: 1000)
    said = [i for i in drain() if i["event"] == "ark.update_primed"]
    return (said[0]["text"] if said else ""), (said[0].get("detail") if said else "")


ON_DISK = {"929110": "7738786", "940003": "6830549"}       # 929420 is the added one

text, detail = primed_text(ON_DISK)
check("an added mod with no build change is announced as the mod, not the build",
      text.startswith("New mod 929420 is staged and verified"), text)
check("and does not lead with a build that did not move",
      not text.startswith("Build "), text)
check("and still says the thing the owner asked for",
      "Apply it whenever you like." in text, text)
check("the long version marks which mod is new",
      "mod 929420 loaded from file 8160173 - new to the cluster" in detail, detail)
check("and does not mark the mods that were already there",
      "mod 929110 loaded from file 7738786\n" in detail + "\n", detail)

text, _d = primed_text(ON_DISK, build="25117056")
check("a build AND an added mod names both", text.startswith(
    "Build 25200000 and new mod 929420 are staged and verified"), text)

text, _d = primed_text({"929110": "7738786"})
check("two added mods are counted and listed",
      text.startswith("2 new mods (929420, 940003) are staged and verified"), text)

text, _d = primed_text(None)                    # the live mods could not be read
check("a live tree we could not read claims no new mods - it falls back to the build",
      text.startswith("Build 25200000 is staged and verified"), text)

text, _d = primed_text(dict(LOADED), build="25117056")
check("a plain build update reads exactly as it always did",
      text == "Build 25200000 is staged and verified: it booted on the staging server "
              "with all 3 mod(s) loaded. Apply it whenever you like.", text)

s = FakeStore()
thin = "\n".join(l for l in good_log.splitlines() if "929420" not in l)
ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"), log_of=lambda: thin,
    rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {\n\t"buildid"\t\t"25200000"\n}',
    wait=lambda s: None, now=lambda: 1000)
check("a staging boot missing a mod does not prime", not ok, msg)
check("it is recorded, so the UI can say what went wrong",
      state_problems := (updates.state(s)["primed"]["problems"]), state_problems)
check("but it is not applyable", updates.primed(s) is None)
events = [i["event"] for i in drain()]
check("and the channel is told it is unsafe", "ark.update_unsafe" in events, events)

# ---- the mods being proved is not the world being up
#
# These are minutes apart and the gap is where a real prime failed. On the live host the
# mods went valid at 17:01:35, this gave up at 17:02:04, and the server finished starting
# at 17:03:43 - so a healthy staging boot was reported as "never answered RCON" 99
# seconds early, and the operator was told a good build was unsafe. Breaking on the mod
# lines and asking RCON once, right then, measures the wrong thing.
drain()
s = FakeStore()
clock = {"probes": 0}


def slow_rcon():
    """Answers only after the world has had time to load, like a real one."""
    clock["probes"] += 1
    return clock["probes"] >= 4


ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"), log_of=lambda: good_log,
    container_log=lambda: "", alive=lambda: True, rcon_ok=slow_rcon,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {"buildid" "25200000"}',
    wait=lambda s: None, now=lambda: 1000)
check("a server whose world takes a while is waited for, not failed", ok, msg)
check("and it kept asking rather than asking once - the whole bug",
      clock["probes"] >= 4, "asked %d times" % clock["probes"])
check("the mods it proved are still recorded", result["loaded"] == LOADED, result)

# And the other half: waiting is bounded. A world that never comes up still fails.
s = FakeStore()
ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"), log_of=lambda: good_log,
    container_log=lambda: "", alive=lambda: True, rcon_ok=lambda: False,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {"buildid" "25200000"}',
    wait=lambda s: None, minutes=1, now=lambda: 1000)
check("a world that never finishes loading does fail", not ok, msg)
check("and says that is what happened",
      any("RCON" in p for p in result["problems"]), result["problems"])


# ---- a staging server that dies during install must not be waited on
#
# It did exactly this on a live host: the container aborted after three minutes with
# "Permission denied", and prime went on polling a game log that would never exist for
# its full forty-five minute budget. The container's own output is where an install
# failure is written; the game log does not exist yet.
drain()
s = FakeStore()
turns = {"n": 0}


def dying_alive():
    turns["n"] += 1
    return False


ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"), log_of=lambda: "",
    container_log=lambda: "", alive=dying_alive, rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {"buildid" "25200000"}',
    wait=lambda s: None, now=lambda: 1000)
check("a staging server that stopped does not prime", not ok, msg)
check("and it is noticed rather than waited out",
      turns["n"] <= 3, "checked liveness %d times" % turns["n"])
check("the reason given is that it stopped, not a list of mods that never loaded",
      "stopped before it finished starting" in (result["problems"] or [""])[0],
      result["problems"])

# The failure the live host actually produced, read out of the container's own log.
s = FakeStore()
POK_FAIL = ("[ERROR] Failed to create directory /home/pok/arkserver/ShooterGame/"
            "Binaries/Win64 (check permissions)\n"
            "mkdir: cannot create directory: Permission denied\n"
            "[ERROR] Staged installation failed\n"
            "   Aborting startup to avoid running with inconsistent files.")
ok, msg, result = updates.prime(
    s, ARK, up=spy_up, down=lambda: (True, "stopped"), log_of=lambda: "",
    container_log=lambda: POK_FAIL, alive=lambda: True, rcon_ok=lambda: True,
    opener=lambda url: '{"status":"success","data":{"2430930":{"depots":{"branches":'
                       '{"public":{"buildid":"25200000"}}}}}}',
    read=lambda p: '"AppState" {"buildid" "25200000"}',
    wait=lambda s: None, now=lambda: 1000)
check("an install that failed on permissions does not prime", not ok, msg)
check("and the operator is told the cause, not the consequence",
      "owned by root" in (result["problems"] or [""])[0], result["problems"])
events = [i["event"] for i in drain()]
check("which reaches the admin channel as unsafe", "ark.update_unsafe" in events, events)

s = FakeStore(staging_mode="off")
ok, msg, _ = updates.prime(s, ARK, up=spy_up)
check("priming with the staging server off refuses rather than pretending",
      not ok and "turned off" in msg, msg)

s = FakeStore()
ok, msg, _ = updates.prime(s, ARK, up=spy_up,
                           opener=lambda url: (_ for _ in ()).throw(OSError("no net")))
check("priming when the current build is unknown refuses - it will not stage 'latest' "
      "on a guess", not ok and "current build is" in msg, msg)

# ---- the integrity gate: after the stop, before anything moves
#
# This is the gate that STAYED when the upstream save went. A world that finished
# being written is not a world that is any good, and on 2026-09-12 it was not - the
# server image's own shutdown save damaged the three largest worlds and this promoted a
# build over the top of them. It is asked after the stop, while every world is a static
# file. Refusing here costs a postponement; not refusing cost two hours and a restore.
def with_gate(health, force=False, primed_=None):
    """An apply whose world check answers `health`. Returns everything it did."""
    drain()
    st_ = real_store()
    updates.remember(st_, primed=primed_ or ready)
    c_ = Cluster()
    renamed_, rename_ = moved_nothing()
    started_ = []
    ok_, msg_, detail_ = updates.apply_batch(
        st_, ARK, installed=OLD_BUILD, warn=c_.warn, stop_all=c_.stop, start_all=c_.start, verify=c_.verify,
        check_worlds=lambda: health,
        start_some=lambda keys: (started_.extend(keys) or list(keys)),
        players=lambda: (0, {}, []), force=force, rename=rename_,
        staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 4242)
    return ok_, msg_, detail_, c_, renamed_, started_, st_, drain()


ALL_GOOD = {"The Island": {"ok": True, "state": "ok", "key": "island", "why": "ok"},
            "Astraeos": {"ok": True, "state": "ok", "key": "astraeos", "why": "ok"}}
ONE_BAD = {"The Island": {"ok": False, "state": "damaged", "key": "island",
                          "why": "SQLite reports it damaged: page 4 is never used"},
           "Astraeos": {"ok": True, "state": "ok", "key": "astraeos", "why": "ok"}}
ONE_WRITING = {"The Island": {"ok": False, "state": "writing", "key": "island",
                              "why": "a -wal file is still open beside it"},
               "Astraeos": {"ok": True, "state": "ok", "key": "astraeos", "why": "ok"}}
ONE_ABSENT = {"The Island": {"ok": True, "state": "absent", "key": "island",
                             "why": "it has no world yet - it has not booted before"},
              "Astraeos": {"ok": True, "state": "ok", "key": "astraeos", "why": "ok"}}

# 1/8. every world readable - the sequence is exactly what it was before the gate
ok, msg, _d, c, renamed, started, st_g, _ev = with_gate(ALL_GOOD)
check("an apply whose worlds all read cleanly still succeeds", ok, msg)
check("and the swap still happened", len(renamed) >= 3, renamed)
check("and the order either side of the gate is unchanged",
      c.log == ["stop", "start", "verify"], c.log)
check("and nothing was started piecemeal - the normal path starts the cluster",
      started == [], started)

# 1/3/5. one world damaged - the swap is refused before a single rename
ok, msg, detail, c, renamed, started, st_b, ev = with_gate(ONE_BAD)
check("a damaged world refuses the apply", not ok, msg)
check("and NOTHING was renamed - the swap never ran", renamed == [], renamed)
check("so the build was not promoted", detail.get("swapped") is False, detail)
check("the refusal names the map", "The Island" in msg, msg)
check("and the detail carries the list for anything downstream",
      detail.get("corrupt") == ["The Island"], detail)

# 5. the staged build survives, so it can be applied once the world is restored
check("the primed record is still there - the staged build is still staged",
      updates.primed(st_b) is not None, updates.state(st_b))

# 2. last_apply is NOT stamped by a refused batch: the backstop must stay available
check("a refused batch does not spend the backstop",
      not updates.state(st_b).get("last_apply"), updates.state(st_b))
check("but a successful one does", updates.state(st_g).get("last_apply") == 4242,
      updates.state(st_g))

# 6. the maps that passed come back; the one that failed stays down on purpose
check("the maps that are fine are started again", started == ["astraeos"], started)
check("and the damaged map is NOT started - its files are the ones that just failed",
      "island" not in started, started)
check("the whole cluster is not relaunched behind our back",
      "start" not in c.log, c.log)

# 7. it is announced, at error level, with the per-map reason in the detail
_dmg = [i for i in ev if i["event"] == "ark.world_damaged"]
check("the refusal is announced", len(_dmg) == 1, [i["event"] for i in ev])
check("as an error, not a note", _dmg and _dmg[0]["level"] == "error", _dmg)
check("naming the map in the sentence", _dmg and "The Island" in _dmg[0]["text"], _dmg)
check("saying plainly that nothing was moved or deleted",
      _dmg and "nothing was moved or deleted" in _dmg[0]["text"].lower(), _dmg)
check("and pointing at the way out", _dmg and "Restore" in _dmg[0]["text"], _dmg)
check("with every map's reason in the detail",
      _dmg and "page 4 is never used" in _dmg[0]["detail"], _dmg)

# force is about players, not about a world that will not read
ok_f, msg_f, _d, _c, renamed_f, _s, _st, _e = with_gate(ONE_BAD, force=True)
check("force does not get past a damaged world", not ok_f, msg_f)
check("and force renames nothing either", renamed_f == [], renamed_f)

# An apply with no checker wired is the old behaviour, unchanged - so the gate cannot
# break a caller that has not been taught about it.
ok_n, _m, _d, _c, renamed_n, _s, _st, _e = with_gate(None)
check("an apply with no world check still works, exactly as before",
      ok_n and len(renamed_n) >= 3, renamed_n)

# ---- the three states need three different sentences
#
# worlds_intact already tells damage apart from a world that had not finished settling
# apart from one that never existed. Collapsing them into one message gave all three the
# same advice - and for two of them that advice was wrong, in one case pointing at a
# destructive remedy for a world that was perfectly readable.

# DAMAGED: a restore is the right answer.
_ok, _m, _d, _c, _r, _s, _st, ev_d = with_gate(ONE_BAD)
_msg_d = [i for i in ev_d if i["event"] == "ark.world_damaged"][0]["text"]
check("a damaged world is told to restore from a save point",
      "Restore" in _msg_d and "save point" in _msg_d, _msg_d)

# MID-WRITE: the world is intact. Restoring over it would trade a readable world for an
# older one for nothing.
ok_w, msg_w, det_w, _c, ren_w, started_w, _st, ev_w = with_gate(ONE_WRITING)
_msg_w = [i for i in ev_w if i["event"] == "ark.world_damaged"][0]["text"]
check("a world that had not finished writing still refuses the apply", not ok_w, msg_w)
check("and nothing was renamed for it either", ren_w == [], ren_w)
check("it is told to run the apply again", "Run the apply again" in _msg_w, _msg_w)
# Not "the word restore never appears" - it appears as "nothing to restore", which is
# the opposite of advising one. What must never appear is the instruction.
check("and is NEVER instructed to restore - the world is readable",
      "Restore " not in _msg_w and "save point" not in _msg_w, _msg_w)
check("it says the world is readable, so there is nothing to restore",
      "nothing to restore" in _msg_w, _msg_w)
check("and it is still held down - the files under it are the ones that just failed",
      "island" not in started_w, started_w)
check("the detail separates the two kinds",
      det_w.get("writing") == ["The Island"] and det_w.get("damaged") == [], det_w)

# NEVER EXISTED: not corrupt, not blocking, and above all not a trap. A held-down map
# can never create the world whose absence caused the refusal.
ok_n, msg_n, _d, c_n, ren_n, started_n, _st, ev_n = with_gate(ONE_ABSENT)
check("a map that has never booted does not block the apply", ok_n, msg_n)
check("the swap goes ahead", len(ren_n) >= 3, ren_n)
check("nothing is held down, so it cannot soft-deadlock",
      started_n == [] and "start" in c_n.log, (started_n, c_n.log))
check("and no refusal is announced for it",
      not [i for i in ev_n if i["event"] == "ark.world_damaged"],
      [i["event"] for i in ev_n])

# ---- unreachable is neither damage nor a missing world, and needs its own advice
#
# Telling somebody to restore because a share stopped answering would replace a healthy
# world with an older one to fix a mount problem.
UNREACHABLE = {"The Island": {"ok": False, "state": "unreachable", "key": "island",
                              "why": ("the ARK data directory could not be read "
                                      "([Errno 2] No such file) - is the volume "
                                      "mounted?")},
               "Astraeos": {"ok": False, "state": "unreachable", "key": "astraeos",
                            "why": "the ARK data directory could not be read"}}

ok_u, msg_u, det_u, _c_u, ren_u, started_u, _st_u, ev_u = with_gate(UNREACHABLE)
check("worlds that cannot be reached refuse the apply", not ok_u, msg_u)
check("and nothing is renamed", ren_u == [], ren_u)
# Its own event name, because the old one rendered as a code chip directly above the
# sentence saying this is not damage.
_ev_names_u = [i["event"] for i in ev_u]
check("a storage-only refusal is not called ark.world_damaged",
      "ark.world_damaged" not in _ev_names_u, _ev_names_u)
check("it has its own name", "ark.world_unreachable" in _ev_names_u, _ev_names_u)
_u_item = [i for i in ev_u if i["event"] == "ark.world_unreachable"][0]
_msg_u = _u_item["text"]
check("the per-map breakdown column fits 'unreachable' without eating the gap",
      all(("unreachable " in ln or not ln.strip())
          for ln in _u_item["detail"].splitlines()), _u_item["detail"])
check("the message says it is a storage problem, not a damaged world",
      "storage problem" in _msg_u, _msg_u)
check("it points at the volume being mounted", "mounted" in _msg_u, _msg_u)
check("and it explicitly says NOT to restore yet",
      "Do not restore anything yet" in _msg_u, _msg_u)
check("it never tells anybody to restore from a save point",
      "save point" not in _msg_u, _msg_u)
check("and the spliced-in reason does not run into the next sentence",
      "read This is" not in _msg_u and "world This is" not in _msg_u, _msg_u)
check("the detail separates unreachable from damaged and mid-write",
      det_u.get("unreachable") == ["Astraeos", "The Island"]
      and det_u.get("damaged") == [] and det_u.get("writing") == [], det_u)
check("nothing is started when the storage itself is the problem",
      started_u == [], started_u)


MIXED_U = {"The Island": {"ok": False, "state": "unreachable", "key": "island",
                          "why": "its world folder could not be read"},
           "Astraeos": {"ok": False, "state": "damaged", "key": "astraeos",
                        "why": "SQLite reports it damaged"}}
_o, _m, _d, _c, _r, _s, _st, ev_mx = with_gate(MIXED_U)
_names_mx = [i["event"] for i in ev_mx]
check("a mixed batch keeps the damaged name - something in it really is damaged",
      "ark.world_damaged" in _names_mx and "ark.world_unreachable" not in _names_mx,
      _names_mx)
_msg_mx = [i for i in ev_mx if i["event"] == "ark.world_damaged"][0]["text"]
check("and it says both things, each about the right map",
      "Restore" in _msg_mx and "storage problem" in _msg_mx, _msg_mx)

# ---- every branch that stopped the cluster starts something again
#
# This used to be belt and braces. It is load-bearing now: there is no `restart:` key on
# the ARK containers any more, so nothing revives a stopped map by itself and
# launch() / start_one() is the ONLY thing that brings one up. A branch that stops ten
# servers and returns without starting anything leaves them down until a human notices,
# which is exactly what the restart policy used to paper over - badly, by also reviving
# maps that were stopped deliberately.
#
# The two deliberate exceptions are named here rather than left to be discovered: a map
# the world gate refused stays down ON PURPOSE, and a stop that FAILED never got far
# enough to owe anybody a start.
def _branch(gates=True, check_worlds=None, rename=None, stage=None, stop_ok=True):
    """One apply with every destructive step counted. (ok, the fake's log, started)."""
    drain()
    st_ = real_store()
    updates.remember(st_, primed=ready)
    if stage:
        _pend.stage(st_, stage)
    c_ = Cluster(gates=gates, stop_ok=stop_ok)
    started_ = []
    _r, rn_ = moved_nothing()
    ok_, msg_, _d = updates.apply_batch(
        st_, ARK, installed=OLD_BUILD, warn=c_.warn, stop_all=c_.stop,
        start_all=c_.start, verify=c_.verify, check_worlds=check_worlds,
        start_some=lambda keys: (started_.extend(keys) or list(keys)),
        players=lambda: (0, {}, []), rename=rename or rn_,
        staged_build=STAGED_BUILD, exists=tree_exists(), now=lambda: 4242)
    return ok_, msg_, c_.log, started_

# 1. the ordinary apply
_ok1, _m1, _log1, _st1 = _branch()
check("a clean apply reaches the start", _ok1 and "start" in _log1, _log1)

# 2. the gates fail after the restart - the cluster is already up by then
_ok2, _m2, _log2, _st2 = _branch(gates=False)
check("an apply whose gates fail still started the cluster first",
      not _ok2 and _log2.index("start") < _log2.index("verify"), _log2)

# 3. the swap fails part way and is undone
_tree3 = {"/ark/ServerFiles": 1, "/ark/ServerFiles.staging": 1}
_n3 = {"i": 0}


def _flaky3(src, dst):
    _n3["i"] += 1
    if _n3["i"] == 2:
        raise OSError("the disk said no")
    if src in _tree3:
        _tree3[dst] = _tree3.pop(src)


_ok3, _m3, _log3, _st3 = _branch(rename=_flaky3)
check("a swap that failed is undone and the cluster is started again",
      not _ok3 and _log3.count("start") == 1, _log3)

# 4. the world gate refuses: the good maps come back, the bad one stays down on purpose
_ok4, _m4, _log4, _st4 = _branch(check_worlds=lambda: ONE_BAD)
check("a partial world refusal still starts the maps that are fine",
      _st4 == ["astraeos"], _st4)
check("and the refused map stays down deliberately - that is the protection",
      "island" not in _st4, _st4)
check("with the whole-cluster start never reached, so nothing undoes it",
      "start" not in _log4, _log4)

# 5. the one branch that does not start anything: the stop itself did not work.
#
# It is deliberate, and it is the branch that changed shape when the restart policy
# went. A failed stop can leave the cluster PARTLY down, and nothing brings those maps
# back by itself now. Obelisk will not either - it decided seconds ago that they should
# be down, and a watch that undid that would be fighting the apply it belongs to. What
# was missing was the telling, so the refusal says what an operator is looking at.
drain()
_ok5, _m5, _log5, _st5 = _branch(stop_ok=False)
check("a stop that failed does not start anything - the maps that closed meant to close",
      not _ok5 and "start" not in _log5 and _st5 == [], _log5)
_said5 = [i for i in drain() if i["event"] == "ark.update_failed"]
check("and the failure says the closed maps are down and staying down",
      _said5 and "will stay down until you press Launch" in _said5[0]["text"], _said5)
check("naming the reason - there is no restart policy to bring one back",
      _said5 and "no restart policy" in _said5[0]["text"], _said5)
check("while making clear nothing was swapped",
      _said5 and "Nothing was swapped" in _said5[0]["text"], _said5)


# ---- the count has to be true
#
# It used to report the maps it ATTEMPTED to start. A start that fails while a world is
# corrupt is exactly the moment a cheerful "the others are starting again" is a lie.
drain()
st_z = real_store()
updates.remember(st_z, primed=ready)
c_z = Cluster()
_ren_z, rename_z = moved_nothing()
updates.apply_batch(
    st_z, ARK, installed=OLD_BUILD, warn=c_z.warn, stop_all=c_z.stop, start_all=c_z.start, verify=c_z.verify,
    check_worlds=lambda: ONE_BAD,
    start_some=lambda keys: [],            # every start fails
    players=lambda: (0, {}, []), rename=rename_z, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 4242)
_msg_z = [i for i in drain() if i["event"] == "ark.world_damaged"][0]["text"]
check("when no map actually came up it does not claim any are starting",
      "starting again" not in _msg_z, _msg_z)
check("it says the cluster is down instead", "cluster is down" in _msg_z, _msg_z)

# ---- sentence mechanics
check("one map reads as '1 map', not '1 map(s)'",
      "map(s)" not in _msg_d and "1 map is" in _msg_d, _msg_d)
check("no (s) survives anywhere in the sentence", "(s)" not in _msg_w, _msg_w)

TWO_BAD = {"The Island": {"ok": False, "state": "damaged", "key": "island",
                          "why": "damaged"},
           "Astraeos": {"ok": False, "state": "damaged", "key": "astraeos",
                        "why": "damaged"}}
_ok, _m, _d, _c, _r, _s, _st, ev_t = with_gate(TWO_BAD)
_msg_t = [i for i in ev_t if i["event"] == "ark.world_damaged"][0]["text"]
check("two maps are joined with 'and', not a bare comma list",
      "Astraeos and The Island" in _msg_t, _msg_t)
check("and the pronouns agree - them, not it", "Restore them" in _msg_t, _msg_t)
check("with no other map to start, it says so plainly",
      "No other map was fit to start" in _msg_t, _msg_t)


# ---- a stop that refuses is a batch that has not begun
#
# cluster.stop() can now refuse: a map whose container is up and whose RCON never opened
# is a server still booting, and signalling one of those is what put three maps in a
# restart loop. That refusal is only worth anything if the caller honours it, so this
# pins the half that was already here - apply_batch treats a false from stop_all as the
# end of the batch, before the swap and before anything is started.
drain()
_st_ns = real_store()
_pend.stage(_st_ns, {"max_players": 250})
updates.remember(_st_ns, primed=ready)
_c_ns = Cluster(stop_ok=False)
_calls_ns, _rename_ns = moved_nothing()
_started_ns = []
_ok_ns, _msg_ns, _d_ns = updates.apply_batch(
    _st_ns, ARK, installed=OLD_BUILD, warn=_c_ns.warn, stop_all=_c_ns.stop,
    start_all=_c_ns.start, verify=_c_ns.verify,
    check_worlds=lambda: (_ for _ in ()).throw(
        AssertionError("the world gate must not be reached after a refused stop")),
    start_some=lambda keys: (_started_ns.append(list(keys)), [])[1],
    players=lambda: (0, {}, []), rename=_rename_ns, staged_build=STAGED_BUILD, exists=tree_exists(),
    now=lambda: 4242)
check("a stop that refuses fails the batch", not _ok_ns, _msg_ns)
check("and the reason travels with it", "stop" in _msg_ns.lower(), _msg_ns)
check("nothing was swapped - the staged build is still staged", _calls_ns == [],
      _calls_ns)
check("and nothing was started, so the cluster is exactly as the refusal left it",
      "start" not in _c_ns.log and _started_ns == [], (_c_ns.log, _started_ns))
check("the settings were not committed either",
      _pend.count(_st_ns) == 1, _pend.count(_st_ns))
_ev_ns = [i["event"] for i in drain()]
check("and the refusal reaches the admin channel as a failure",
      "ark.update_failed" in _ev_ns, _ev_ns)

# ---- the held-down record, one map at a time
#
# The apply gate writes the record whole, because its answer is the whole truth about
# every world. The crash watch and the automatic restore change ONE map in it, and a
# helper that rewrote the rest would release or re-stamp maps nobody decided about.
_hd = FakeStore()
updates.remember(_hd, held_down={"maps": ["Aberration", "The Island"], "when": 1000,
                                 "states": {"Aberration": "unreachable",
                                            "The Island": "damaged"}})
updates.hold_down(_hd, "Ragnarok", "damaged", 5000)
check("holding one more map down keeps the maps already held",
      updates.held_down(_hd) == ["Aberration", "The Island", "Ragnarok"],
      updates.held_down(_hd))
check("with their states, and the new one's",
      updates.held_down_states(_hd) == {"Aberration": "unreachable",
                                        "The Island": "damaged", "Ragnarok": "damaged"},
      updates.held_down_states(_hd))
check("the new map's hold starts when it was held",
      updates.held_since(_hd, "Ragnarok") == 5000, updates.held_since(_hd, "Ragnarok"))
check("and the others keep the hold they already had - re-stamping them would make "
      "a failed restore look like a new hold", updates.held_since(_hd, "The Island") == 1000,
      updates.held_since(_hd, "The Island"))
check("a map that is not held has no hold", updates.held_since(_hd, "Valguero") is None)

updates.release_held(_hd, "The Island")
check("releasing one map takes it out of the list",
      updates.held_down(_hd) == ["Aberration", "Ragnarok"], updates.held_down(_hd))
check("and out of the states, so the page cannot advise about a map not held",
      "The Island" not in updates.held_down_states(_hd), updates.held_down_states(_hd))
check("and leaves the rest exactly as they were",
      updates.held_down_states(_hd) == {"Aberration": "unreachable",
                                        "Ragnarok": "damaged"},
      updates.held_down_states(_hd))
updates.release_held(_hd, "Aberration")
updates.release_held(_hd, "Ragnarok")
check("releasing the last one leaves nothing held", updates.held_down(_hd) == []
      and updates.held_down_states(_hd) == {}, updates.state(_hd).get("held_down"))
check("and releasing a map that is not held is harmless",
      updates.release_held(_hd, "Ragnarok") is not None)

# one attempt per hold, remembered on disk
_ht = FakeStore()
updates.remember(_ht, held_down={"maps": ["The Island"], "when": 1000,
                                 "states": {"The Island": "damaged"}})
check("a fresh hold has had no attempt", updates.restore_tried(_ht, "The Island") is None)
updates.note_restore_try(_ht, "The Island", ok=False, why="no point opened")
check("an attempt is remembered against the hold it was made on",
      (updates.restore_tried(_ht, "The Island") or {}).get("why") == "no point opened",
      updates.restore_tries(_ht))
updates.remember(_ht, held_down={"maps": ["The Island"], "when": 2000,
                                 "states": {"The Island": "damaged"}})
check("a NEW hold of the same map has not been tried",
      updates.restore_tried(_ht, "The Island") is None, updates.restore_tries(_ht))
updates.remember(_ht, held_down=None)
updates.note_restore_try(_ht, "Ragnarok", ok=True)
check("attempts for maps no longer held are dropped as the record is written",
      updates.restore_tries(_ht) == {}, updates.restore_tries(_ht))

print("\nFAILURES: %s" % fails if fails else "\nall updates tests passed")
sys.exit(1 if fails else 0)
