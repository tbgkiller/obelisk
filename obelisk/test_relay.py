"""
The relay comes up on its own, says when it cannot, and Discord hears about it anyway.

From 4 October: the manager had restarted while the maps were down, logged "relay idle
until maps are launched", and never started the relay again. The bot token and three
channel IDs were set, and a twenty-minute update posted nothing to Discord. The cluster
page meanwhile said "Generating the world" for every map, and an Apply refused over an
unreadable player count went back to "1 change pending" without a word.

No game servers here - the relay's run, the RCON probe and Discord's HTTP API are all
handed in, the same way the rest of the suite tests the apply without a Docker socket.
"""

import asyncio
import sys
import time

from . import announce, app, bot, discordrest, progress, ui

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


class Stop(Exception):
    """Ends a loop that would otherwise run forever."""


def sleeper(limit):
    """A sleep that records what it was asked for and stops the loop after `limit`."""
    asked = []

    async def sleep(seconds):
        asked.append(seconds)
        if len(asked) >= limit:
            raise Stop()
    return sleep, asked


# ---------------------------------------------------------------- the supervisor

_real_wire, _real_reach = app._wire_relay, app.clusterctl.reachable
_maps_up = {"now": False}


def fake_wire(store, b):
    if not _maps_up["now"]:
        return False
    b.SERVERS = {"The Island": ("asa-island", 27020), "The Center": ("asa-center", 27021)}
    return True


app._wire_relay = fake_wire
app.clusterctl.reachable = lambda store, **kw: (["The Island", "The Center"], [])

try:
    # No maps yet: it waits, and does not give up.
    drain()
    app.RELAY_INFO.clear()
    runs = []

    async def never_run():
        runs.append(1)

    sleep, asked = sleeper(3)
    try:
        asyncio.run(app.relay_supervisor({}, bot, sleep=sleep, run=never_run))
    except Stop:
        pass
    check("with no maps running the relay is not started", runs == [], runs)
    check("but it keeps looking rather than giving up", len(asked) == 3, asked)
    check("and the page is told why it is not up",
          app.RELAY_INFO.get("state") == "waiting"
          and "starts on its own" in app.RELAY_INFO.get("why", ""), app.RELAY_INFO)

    # Maps come up later: it starts, without anybody restarting the manager.
    _maps_up["now"] = True
    calls = {"n": 0}

    async def crashes():
        calls["n"] += 1
        raise RuntimeError("gateway closed")

    drain()
    app.RELAY_INFO.clear()
    sleep, asked = sleeper(4)
    try:
        asyncio.run(app.relay_supervisor({}, bot, sleep=sleep, run=crashes,
                                         alert_after=3))
    except Stop:
        pass
    events = drain()
    names = [e["event"] for e in events]
    check("once maps are running it starts on its own", calls["n"] >= 1, calls)
    check("and is started again after it stops", calls["n"] == 4, calls)
    check("with a backoff that grows", asked[:3] == [5, 10, 20], asked)
    check("the first stop is said, as a warning",
          names.count("relay.restarting") == 1
          and [e for e in events if e["event"] == "relay.restarting"][0]["level"]
          == "warning", names)
    check("with the reason in it",
          any("gateway closed" in e["text"] for e in events
              if e["event"] == "relay.restarting"), names)
    check("repeated stops become an error alert, said once",
          names.count("relay.failing") == 1
          and [e for e in events if e["event"] == "relay.failing"][0]["level"] == "error",
          names)
    check("and the page knows it is failing, not merely restarting",
          app.RELAY_INFO.get("state") == "failing", app.RELAY_INFO)
    check("coverage is announced once, not on every restart",
          names.count("relay.up") == 1, names)
finally:
    app._wire_relay, app.clusterctl.reachable = _real_wire, _real_reach


# ---------------------------------------------------------------- coverage

drain()
app.RELAY_INFO.clear()
app._say_coverage(0, 5, [("a", "x"), ("b", "x"), ("c", "x"), ("d", "x"), ("e", "x")])
app._say_coverage(0, 5, [("a", "x"), ("b", "x"), ("c", "x"), ("d", "x"), ("e", "x")])
app._say_coverage(5, 5, [])
_cov = [e["event"] for e in drain()]
check("an unchanged coverage reading is not said twice", _cov.count("relay.degraded") == 1,
      _cov)
check("but recovering from 0 of 5 is said, so the feed does not end on it",
      _cov[-1:] == ["relay.up"], _cov)


# ---------------------------------------------------------------- ghost players
#
# refresh_online keeps a quiet map's last count in online_by_map, and online_total used
# to add all of it up. A map that crashed with two people on it left two ghosts in the
# status page's "Players online" - beside a row marked DOWN - until it answered again.
# Only RCON and the sleep are handed in; the poller, the refresh, the status page and
# the join whisper below are the ones that run on the host.

_g_servers, _g_rcon, _g_poll = bot.SERVERS, bot.rcon, bot.ONLINE_POLL_SECONDS
_g_welcome = bot.WELCOME_ENABLED
_LISTS = {"asa-island": "0. Alice, 111\n1. Bob, 222\n2. Cy, 333",
          "asa-rag": "0. Dee, 444\n1. Eve, 555"}
_PASSES = [set(), {"asa-rag"}, {"asa-island", "asa-rag"}, set()]   # who is quiet, per pass
_pass = {"n": 0}
_sent = []


async def _ghost_rcon(host, port, command, timeout=6.0):
    if command != "ListPlayers":
        _sent.append((host, command))
        return ""
    if host in _PASSES[_pass["n"]]:
        raise OSError("connection refused")
    return _LISTS[host]


_seen = []


def _ghost_relay():
    relay = bot.Relay()

    async def sleep(seconds):
        d = relay.status_data()
        _seen.append({"total": relay.online_total, "status": d,
                      "html": relay.status_html(), "by_map": dict(relay.online_by_map),
                      "summary": relay.online_summary(), "snap": bot.online_snapshot()})
        _pass["n"] += 1
        if _pass["n"] >= len(_PASSES):
            raise Stop()
    return relay, sleep


async def _ghost_run(relay, sleep):
    try:
        await relay.poll_online(sleep=sleep)
    except Stop:
        pass


def _row(shot, label):
    return next(m for m in shot["status"]["maps"] if m["map"] == label)


_g_live = bot.LIVE
bot.SERVERS = {"The Island": ("asa-island", 27020), "Ragnarok": ("asa-rag", 27021)}
bot.rcon = _ghost_rcon
bot.ONLINE_POLL_SECONDS = 60
bot.WELCOME_ENABLED = True
try:
    _gr, _gsleep = _ghost_relay()
    check("before any poll the total is unknown, not zero",
          _gr.online_total is None and _gr.status_data()["total"] is None,
          _gr.online_total)
    bot.LIVE = _gr
    asyncio.run(_ghost_run(_gr, _gsleep))
    check("the poller made every pass", len(_seen) == 4, len(_seen))
    _p1, _p2, _p3, _p4 = _seen

    check("with every map answering the total is all of them",
          _p1["total"] == 5 and _p1["status"]["total"] == 5, _p1["total"])

    check("a map that stops answering takes its players out of the cached total",
          _p2["total"] == 3, _p2["total"])
    check("and out of the status page's total", _p2["status"]["total"] == 3,
          _p2["status"]["total"])
    check("its row is unknown rather than its last count",
          _row(_p2, "Ragnarok")["players"] is None and not _row(_p2, "Ragnarok")["up"],
          _row(_p2, "Ragnarok"))
    check("the page shows that row as a dash",
          "<td class=bad>Down</td><td class='num dash'>&mdash;</td>" in _p2["html"], _p2["html"][-900:])
    check("and the total card agrees with the rows",
          "Players online</div><div class=v>3</div>" in _p2["html"])
    check("the map that did answer keeps its measured count",
          _row(_p2, "The Island")["players"] == 3, _row(_p2, "The Island"))
    check("the relay still remembers the quiet map's last count",
          _p2["by_map"].get("Ragnarok") == 2, _p2["by_map"])
    check("the in-game summary leaves the quiet map out",
          _p2["summary"].startswith("3 survivors") and "Ragnarok" not in _p2["summary"],
          _p2["summary"])
    check("and the web UI's snapshot gives the same total as the relay's own",
          _p2["snap"][1] == _p2["total"] == 3, _p2["snap"])

    check("with no map answering the total is unknown, not zero and not remembered",
          _p3["total"] is None and _p3["status"]["total"] is None, _p3["total"])
    check("the page shows a dash for it",
          "Players online</div><div class=v>&mdash;</div>" in _p3["html"])
    check("and every row is a dash",
          _p3["html"].count("<td class=bad>Down</td><td class='num dash'>&mdash;</td>") == 2)
    check("the summary says it cannot tell", "cannot tell" in _p3["summary"],
          _p3["summary"])

    check("when the maps answer again the total is measured again",
          _p4["total"] == 5 and _p4["status"]["total"] == 5
          and _row(_p4, "Ragnarok")["players"] == 2, _p4["status"])

    # A join while nothing has answered: the welcome goes out, a population line built
    # on a remembered count does not.
    _gr.map_up = {"The Island": False, "Ragnarok": False}
    _gr.online_total = _gr.measured_total()
    del _sent[:]
    asyncio.run(_gr.presence("The Island", "Zed", "joined"))
    check("a joining player is not whispered a count nobody measured",
          _sent and not any("survivor" in c or "cannot tell" in c for _, c in _sent),
          _sent)
    _gr.map_up = {"The Island": True, "Ragnarok": False}
    _gr.online_total = _gr.measured_total()
    del _sent[:]
    asyncio.run(_gr.presence("The Island", "Yan", "joined"))
    check("and is whispered only the maps that answered",
          "3 survivors" in _sent[-1][1] and "Ragnarok" not in _sent[-1][1], _sent)

    # The setting that switches the poller on, switched off: no pass, no numbers.
    bot.ONLINE_POLL_SECONDS = 0
    _pass["n"] = 0
    del _seen[:]
    _off, _offsleep = _ghost_relay()
    asyncio.run(_ghost_run(_off, _offsleep))
    check("with the poller off nothing is polled and the total stays unknown",
          _seen == [] and _off.online_total is None and _off.status_data()["total"] is None,
          [_seen, _off.online_total])
    check("and the page says so with a dash",
          "Players online</div><div class=v>&mdash;</div>" in _off.status_html())
finally:
    bot.SERVERS, bot.rcon, bot.ONLINE_POLL_SECONDS = _g_servers, _g_rcon, _g_poll
    bot.WELCOME_ENABLED = _g_welcome
    bot.LIVE = _g_live


# ---------------------------------------------------------------- bot.main

_real_df = bot.discord_forever
_real_port = bot.STATUS_PORT
_real_servers = bot.SERVERS
_real_poll = bot.ONLINE_POLL_SECONDS


async def _df_boom(relay):
    await asyncio.sleep(0.05)
    raise RuntimeError("boom")


bot.discord_forever = _df_boom
bot.STATUS_PORT = 0
bot.SERVERS = {}
bot.ONLINE_POLL_SECONDS = 0
_left = []


async def _main_and_count():
    try:
        await bot.main()
    except RuntimeError:
        pass
    await asyncio.sleep(0)
    _left.extend(t for t in asyncio.all_tasks() if t is not asyncio.current_task())


try:
    asyncio.run(_main_and_count())
    check("a relay that fails leaves nothing of itself running", _left == [], _left)
    check("and stops claiming to be the live relay", bot.LIVE is None, bot.LIVE)
finally:
    bot.discord_forever = _real_df
    bot.STATUS_PORT = _real_port
    bot.SERVERS = _real_servers
    bot.ONLINE_POLL_SECONDS = _real_poll


# ---------------------------------------------------------------- discord_forever

class LoginFailure(Exception):
    pass


_saved = (bot.DISCORD_TOKEN, bot.DISCORD_CHANNEL_ID, bot.ADMIN_CHANNEL_ID,
          bot.TRIBELOG_CHANNEL_ID)
try:
    bot.DISCORD_TOKEN, bot.DISCORD_CHANNEL_ID = "", 0
    bot.ADMIN_CHANNEL_ID = bot.TRIBELOG_CHANNEL_ID = 0
    sleep, asked = sleeper(2)
    try:
        asyncio.run(bot.discord_forever(bot.Relay(), sleep=sleep))
    except Stop:
        pass
    check("with no token Discord waits for one instead of exiting",
          bot.DISCORD_STATUS["state"] == "off" and asked == [30, 30], (bot.DISCORD_STATUS,
                                                                       asked))

    # Only an admin channel set is enough to connect - it used to need the chat one.
    bot.DISCORD_TOKEN, bot.ADMIN_CHANNEL_ID = "t", 42

    async def bad_token(relay):
        raise LoginFailure("Improper token has been passed.")

    drain()
    bot._DISCORD_SAID[0] = None
    sleep, asked = sleeper(3)
    try:
        asyncio.run(bot.discord_forever(bot.Relay(), sleep=sleep, connect=bad_token))
    except Stop:
        pass
    _dev = [e for e in drain() if e["event"] == "discord.failed"]
    check("an admin channel alone is enough to try connecting", len(asked) == 3, asked)
    check("a rejected token is said in words an admin can act on",
          _dev and "rejected the bot token" in _dev[0]["text"], _dev)
    check("at error level", _dev and _dev[0]["level"] == "error", _dev)
    check("said once and then quietly retried, not three hundred times a day",
          len(_dev) <= 2, [e["text"] for e in _dev])
    check("retried slowly, since a bad token does not fix itself",
          asked[0] >= 120, asked)
finally:
    (bot.DISCORD_TOKEN, bot.DISCORD_CHANNEL_ID, bot.ADMIN_CHANNEL_ID,
     bot.TRIBELOG_CHANNEL_ID) = _saved


# ---------------------------------------------------------------- the REST fallback

class FakeDiscord:
    def __init__(self, status=200):
        self.status, self.calls = status, []

    async def __call__(self, method, url, headers, payload):
        self.calls.append((method, url, headers.get("Authorization"), payload))
        if self.status != 200:
            return self.status, {"message": "Unknown Channel"}
        return 200, {"id": str(len(self.calls))}


def run_fallback(http, relay_up=False, passes=3, token="tok", channel=99):
    sleep, _asked = sleeper(passes)
    said = []
    try:
        asyncio.run(discordrest.fallback_loop(
            lambda: (token, channel), lambda: relay_up, announce.pop_all,
            lambda ev, text: said.append((ev, text)), http=http, sleep=sleep,
            grace=0))
    except Stop:
        pass
    return said


drain()
announce.say("ark.apply_start", "Applying ARK build 1 in one restart.")
announce.say("ark.phase", "stopping the cluster", slot="apply")
announce.say("ark.phase", "starting the cluster", slot="apply")
_d = FakeDiscord()
run_fallback(_d)
_posts = [c for c in _d.calls if c[0] == "POST"]
check("with the relay down, admin notices still reach the admin channel",
      len(_posts) >= 1 and "/channels/99/messages" in _posts[0][1], _d.calls)
check("using the bot token directly", _posts and _posts[0][2] == "Bot tok", _posts)
check("and a story in a slot is edited in place there too",
      any(c[0] == "PATCH" for c in _d.calls) or len(_posts) == 2, _d.calls)
check("nobody gets pinged by it",
      _posts and _posts[0][3].get("allowed_mentions") == {"parse": []}, _posts)

drain()
announce.say("ark.apply_start", "Applying.")
_d = FakeDiscord()
run_fallback(_d, relay_up=True)
check("while the relay holds the admin channel the fallback stays out of its way",
      _d.calls == [] and len(drain()) == 1, _d.calls)

drain()
announce.say("ark.apply_start", "Applying.")
_d = FakeDiscord(status=404)
_said = run_fallback(_d)
check("a channel Discord does not know is said, with what to check",
      _said and "channel ID" in _said[0][1], _said)
check("and the page has the same reason",
      discordrest.STATUS.get("state") == "failed"
      and "does not exist" in discordrest.STATUS.get("why", ""), discordrest.STATUS)
check("401 is the token, in plain words",
      "rejected the bot token" in discordrest.explain(401, 1))
drain()
_d = FakeDiscord()
run_fallback(_d, token="", passes=2)
check("with no token nothing is popped, so the relay delivers it later",
      _d.calls == [], _d.calls)


# ---------------------------------------------------------------- the boot watch

class Booting:
    def __init__(self):
        self.serving = False

    def __call__(self, store):
        if self.serving:
            return {"services": [{"service": "center", "state": "running",
                                  "health": "healthy"}]}
        return {"services": [
            {"service": "center", "state": "running", "health": "starting",
             "says": "Generating the world (8m so far)",
             "last_line": "Server log file not created yet... (510s elapsed)",
             "game_line": "Log file open, 10/04/26 12:00:00",
             "expect": "Its last full start took 15m; 6-16 min per map is normal.",
             "uptime_seconds": 510},
            {"service": "island", "state": "running", "health": "healthy"}]}


_real_plan = app.build_plan
app.build_plan = lambda store: {"maps": [{"instance": "center", "name": "The Center"}]}
try:
    drain()
    _b = Booting()
    _clock = [1000.0]

    async def _boot_sleep(seconds, _n=[0]):
        _n[0] += 1
        _clock[0] += seconds
        if _n[0] == 3:
            _b.serving = True
        if _n[0] > 3:
            raise Stop()

    try:
        asyncio.run(app.boot_watch({}, status=_b, sleep=_boot_sleep, say_every=0,
                                   now=lambda: _clock[0]))
    except Stop:
        pass
    _bev = [e for e in drain() if e["event"] == "cluster.boot"]
    check("a starting map is said by name, with what it last printed",
          _bev and "The Center" in _bev[0]["text"]
          and "510s elapsed" in _bev[0]["text"], _bev)
    check("and with what is normal, so slow does not read as stuck",
          _bev and "normal" in _bev[0]["text"], _bev)
    check("the serving map is left out", _bev and "island" not in _bev[0]["text"], _bev)
    check("unchanged progress is not said again", len(_bev) == 2,
          [e["text"][:40] for e in _bev])
    check("and the story ends when every map is serving",
          _bev and _bev[-1].get("slot_end") and "Every map is serving" in _bev[-1]["text"],
          _bev[-1:])
    check("all in one Discord message, edited in place",
          all(e.get("slot") == "boot" for e in _bev), _bev)
finally:
    app.build_plan = _real_plan


# ---------------------------------------------------------------- the page

_job = {"state": "done", "what": "apply", "ok": False, "refused": True,
        "finished": time.time(),
        "message": "the player count could not be read, so it is not known whether "
                   "anyone is on."}
_html = ui.render_pending([{"label": "Max players", "map": "", "key": "max_players",
                            "from": "70", "to": "250"}], job=_job)
check("a refused apply says why, where the button was pressed",
      "player count could not be read" in _html, _html[:400])
check("in amber, because nothing was touched", "class=warn" in _html, _html[:400])
check("and the buttons are still there to try again", "name=apply" in _html)
_failed = dict(_job, refused=False, message="the cluster did not start")
check("a failure part way is red, not amber",
      "class=problem><b class=kind>Broken.</b> <b>Apply failed" in ui.render_pending(
          [{"label": "x", "map": "", "key": "x", "from": "1", "to": "2"}], job=_failed))

_row = {"state": "running", "health": "starting", "says": "Generating the world",
        "last_line": "Server log file not created yet... (510s elapsed)",
        "game_line": "Log file open", "expect": "Its last full start took 15m."}
_bd = ui.boot_detail(_row)
check("the cluster table shows the last thing the server said",
      "510s elapsed" in _bd and "Log file open" in _bd and "15m" in _bd, _bd)
check("the Right now panel lists maps still starting",
      "Maps starting (1)" in ui.render_boot([dict(_row, label="The Center")]))
check("a relay that is waiting for maps says so instead of rendering nothing",
      "waiting for maps" in ui.render_relay({"state": "waiting", "why": "no map"}))
check("a relay that keeps failing is red, with the reason",
      'badge bad' in ui.render_relay({"state": "failing", "why": "boom"})
      and "boom" in ui.render_relay({"state": "failing", "why": "boom"}))
check("Discord trouble is shown under the relay",
      "rejected" in ui.render_relay({"total": 2, "reachable": 2, "discord": {
          "state": "failed", "why": "Discord rejected the bot token."}}))


# ---------------------------------------------------------------- progress

_docker = ("[2026-10-04 12:00:01] Waiting for server to complete initialization\n"
           "Server log file not created yet... (510s elapsed)\n\n----------\n")
check("the last line skips separators and blanks",
      progress.last_line(_docker) == "Server log file not created yet... (510s elapsed)",
      progress.last_line(_docker))
check("and drops the game log's timestamp prefix",
      progress.last_line("[2026.10.04-12.00.00:123][  0]Log file open") == "Log file open",
      progress.last_line("[2026.10.04-12.00.00:123][  0]Log file open"))
check("Full Startup is read from the game log",
      progress.full_startup_seconds("x\nFull Startup: 932.35 seconds\ny") == 932.35)


class _St:
    def __init__(self, m, size=10):
        self.st_mtime, self.st_size = m, size


_files = {"/l/ShooterGame.log": ("booting, no full startup yet", 300),
          "/l/ShooterGame_backup-2026.10.02.log": ("Full Startup: 932.35 seconds", 200),
          "/l/ShooterGame_backup-2026.09.30.log": ("Full Startup: 400.0 seconds", 100),
          "/l/other.txt": ("Full Startup: 1 seconds", 400)}
_prev = progress.previous_startup(
    "/l", listdir=lambda d: [p.rsplit("/", 1)[1] for p in _files],
    stat=lambda p: _St(_files[p][1]), read=lambda p: _files[p][0])
check("the previous start time comes from the newest log that has one", _prev == 932.35,
      _prev)
check("a boot inside its usual time says what usual is",
      "15m" in progress.expectation(600, 932.35))
check("one well past it says so",
      "longer than its last start" in progress.expectation(3000, 932.35))
check("with no history the typical range is given",
      "6-16 min" in progress.expectation(600, None))
check("nothing is said in the first minute", progress.expectation(30, 932.35) == "")


# ---- the relay's own status page follows the design language
#
# It is switched off inside Obelisk, where the web UI has the port, so the only people
# who see it are running the relay on its own - and it was the last page still drawn
# from its own set of colours. It cannot import ui.py: this file has to run with only
# the standard library beside it. So it repeats the token values, and this holds the
# two copies together.
import re as _re

_ui_tokens = dict(_re.findall(r"(--[a-z-]+):([^;}]+)", ui.CSS[:ui.CSS.index("*{box-sizing")]))
_bot_tokens = dict(_re.findall(r"(--[a-z-]+):([^;}]+)",
                               bot.STATUS_CSS[:bot.STATUS_CSS.index("*{box-sizing")]))
check("the status page declares tokens", len(_bot_tokens) >= 10, _bot_tokens)
_drift = {k: (v, _ui_tokens.get(k)) for k, v in _bot_tokens.items()
          if _ui_tokens.get(k) != v}
check("and every one of them is the web UI's value", not _drift, _drift)
_tok_end = bot.STATUS_CSS.index("*{box-sizing")
_stray = sorted(set(_re.findall(r"#[0-9a-fA-F]{3,8}\b", bot.STATUS_CSS[_tok_end:])))
check("with no literal colour below them", not _stray, _stray)

_saved_servers = bot.SERVERS
bot.SERVERS = {"The Island": ("h", 1), "Scorched Earth": ("h", 2), "Ragnarok": ("h", 3)}
try:
    _sr = bot.Relay()
    _sr.map_up = {"The Island": True, "Scorched Earth": True, "Ragnarok": False}
    # Ragnarok's 2 is the last count read before it stopped answering.
    _sr.online_by_map = {"The Island": 4, "Scorched Earth": 0, "Ragnarok": 2}
    _sr._stats_file = lambda: {}
    _bare_pg = _sr.status_html()
    _sr._stats_file = lambda: {
        "The Island": {"mem": "13.1 GB", "mem_pct": 82, "restarts": 0},
        "Scorched Earth": {"mem": "9.4 GB", "mem_pct": 47, "restarts": 2},
        "Ragnarok": {"mem": "0 GB", "mem_pct": 0, "restarts": 5}}
    _fed_pg = _sr.status_html()
finally:
    bot.SERVERS = _saved_servers


def _page_row(page, name):
    return page[page.index("<td>%s</td>" % name):].split("</tr>")[0]


check("a map that answers says Up, in a word and a class that draws a mark",
      "<td class=ok>Up</td>" in _page_row(_fed_pg, "The Island"), _page_row(_fed_pg, "The Island"))
check("a map that does not says Down",
      "<td class=bad>Down</td>" in _page_row(_fed_pg, "Ragnarok"), _page_row(_fed_pg, "Ragnarok"))
check("and its remembered player count is not printed as if it were current",
      "<td class='num dash'>&mdash;</td>" in _page_row(_fed_pg, "Ragnarok")
      and ">2<" not in _page_row(_fed_pg, "Ragnarok"), _page_row(_fed_pg, "Ragnarok"))
check("a measured zero is still a zero, dimmed",
      "<td class='num zero'>0</td>" in _page_row(_fed_pg, "Scorched Earth"),
      _page_row(_fed_pg, "Scorched Earth"))
check("memory past three quarters is marked, not only coloured",
      "<td class='num high'>13.1 GB" in _page_row(_fed_pg, "The Island")
      and "td.high::before" in bot.STATUS_CSS, _page_row(_fed_pg, "The Island"))
check("and so is a map that has been restarting",
      "<td class='num high'>2</td>" in _page_row(_fed_pg, "Scorched Earth"),
      _page_row(_fed_pg, "Scorched Earth"))
check("with no stats feed the columns are unknown, not empty",
      _page_row(_bare_pg, "The Island").count("<td class='num dash'>&mdash;</td>") == 2,
      _page_row(_bare_pg, "The Island"))
check("the page says why, opening with the word for its kind",
      "<div class=msg><b class=kind>Not set up.</b> Memory and restart" in _bare_pg,
      _bare_pg[-700:])
check("and explains the dash wherever there is one",
      "&mdash; means that number is not known" in _bare_pg
      and "&mdash; means that number is not known" in _fed_pg, _fed_pg[-400:])
check("and the total at the top counts only the maps that answered",
      "Players online</div><div class=v>4</div>" in _fed_pg, _fed_pg[:900])
check("the page still names itself and refreshes itself",
      "<meta http-equiv=refresh content=30>" in _fed_pg
      and "<h1>%s</h1>" % bot.CLUSTER_NAME in _fed_pg, _fed_pg[:300])


print("\nFAILURES: %s" % fails if fails else "\nall relay tests passed")
sys.exit(1 if fails else 0)
