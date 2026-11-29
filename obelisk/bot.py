#!/usr/bin/env python3
"""
Obelisk - cross-map chat relay, scheduler and status page for an
ARK: Survival Ascended cluster.

Polls every map over RCON (GetChat), rebroadcasts global chat to the other
maps (ServerChat) and mirrors it to a Discord channel. Messages typed in
that Discord channel are pushed into every map. No in-game plugin needed.

Env:
  SERVERS            "Label=host:port,Label=host:port,..."   (required)
  RCON_PASSWORD      admin/RCON password shared by all maps  (required)
  DISCORD_TOKEN      bot token  (optional - without it, only map<->map relay runs)
  DISCORD_CHANNEL_ID numeric channel id for the relay channel (required if token set)
  DISCORD_TRIBELOG_CHANNEL_ID  optional channel for tribe logs (tames, deaths, raids...)
  JOIN_LEAVE         TRUE (default) posts "joined/left <map>" notices to the relay channel
  DISCORD_ADMIN_CHANNEL_ID  optional admin channel: receives AdminCmd lines + map up/down alerts,
                     and accepts !players / !broadcast <msg> / !save [map] / !rcon <map|all> <cmd>
  DISCORD_ADMIN_ROLE_ID     optional: only members with this role may use admin commands
                     (if unset, anyone who can post in the admin channel may)
  POLL_SECONDS       how often to poll each map (default 2)
  GAME_FORMAT        in-game line format (default "[{label}] {name}: {msg}")
  DISCORD_FORMAT     Discord line format (default "**[{label}] {name}**: {msg}")
"""
import asyncio, json, logging, os, re, struct, sys, time

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
log = logging.getLogger("obelisk")

SERVERS = {}
for item in os.environ.get("SERVERS", "").split(","):
    item = item.strip()
    if not item or "=" not in item:
        continue
    label, hp = item.split("=", 1)
    host, port = hp.rsplit(":", 1)
    SERVERS[label.strip()] = (host.strip(), int(port))

RCON_PASSWORD = os.environ.get("RCON_PASSWORD", "")
DISCORD_TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
DISCORD_CHANNEL_ID = int(os.environ.get("DISCORD_CHANNEL_ID", "0") or 0)
TRIBELOG_CHANNEL_ID = int(os.environ.get("DISCORD_TRIBELOG_CHANNEL_ID", "0") or 0)
JOIN_LEAVE = os.environ.get("JOIN_LEAVE", "TRUE").upper() == "TRUE"
ADMIN_CHANNEL_ID = int(os.environ.get("DISCORD_ADMIN_CHANNEL_ID", "0") or 0)
ADMIN_ROLE_ID = int(os.environ.get("DISCORD_ADMIN_ROLE_ID", "0") or 0)
POLL_SECONDS = float(os.environ.get("POLL_SECONDS", "2"))
GAME_FORMAT = os.environ.get("GAME_FORMAT", "[{label}] {name}: {msg}")
DISCORD_FORMAT = os.environ.get("DISCORD_FORMAT", "**[{label}] {name}**: {msg}")

# ---- player-facing chat commands (typed in-game by any player) ----
# Blank by default - set DISCORD_INVITE in the stack .env to enable !discord.
DISCORD_INVITE = os.environ.get("DISCORD_INVITE", "").strip()
# Reply shown for !help / !list. Keep it one line, plain ASCII (in-game chat is picky).
PLAYER_HELP_MSG = os.environ.get(
    "PLAYER_HELP_MSG",
    "Commands: !help (list), !online (who is on), !discord (invite)").replace("\\n", "\n")
# Welcome broadcast to a map when a player joins it. {name} and {label} are filled in.
WELCOME_ENABLED = os.environ.get("WELCOME_ENABLED", "TRUE").upper() == "TRUE"
# Use \n to force a line break; each line is sent as its own chat row.
WELCOME_MSG = os.environ.get(
    "WELCOME_MSG",
    "Welcome {name} to {cluster} - {label}!|Type !help in chat for commands.").replace("\\n", "\n")

# ---- scheduled wild-dino wipes (single source: .env; warns players in-game) ----
def _hhmm_to_min(x):
    """"03:15" as minutes past midnight, or None for anything this cannot read.

    None rather than an exception, because the caller is a scheduling loop and the
    input is a settings file a person can edit by hand. int("ab") raised out of
    maintenance_loop on every pass, and the manager gathers its tasks without
    return_exceptions - so one mistyped clock time took down the web UI, the backup
    scheduler and the world sweep along with it.
    """
    x = str(x or "").strip()
    if ":" not in x:
        return None
    h, m = x.split(":", 1)
    try:
        total = int(h) * 60 + int(m)
    except (TypeError, ValueError):
        return None
    # A number is not yet a time. "-1:00" and "30:00" both parse, and both would
    # schedule a wipe at an hour nobody picked once the loop takes them modulo a day.
    return total if 0 <= total < 1440 else None
WIPE_TIMES = [x.strip() for x in os.environ.get("WIPE_TIMES","").split(",") if x.strip()]
WIPE_WARN_MINUTES = sorted({int(x) for x in os.environ.get("WIPE_WARN_MINUTES","10,5,1").split(",") if x.strip()}, reverse=True)
# How often to refresh the cluster-wide online count (seconds). 0 disables the poller.
ONLINE_POLL_SECONDS = int(os.environ.get("ONLINE_POLL_SECONDS", "60"))
# Read-only status page. 0 disables. Optional host stats feed for memory/restarts.
CLUSTER_NAME = os.environ.get("CLUSTER_NAME", "ARK Cluster")
STATUS_PORT = int(os.environ.get("STATUS_PORT", "8088"))
STATS_FILE = os.environ.get("STATS_FILE", "/home/pok/shared/cluster_stats.json")

# A cluster that hasn't been created yet is the normal state on a fresh install, not an
# error: Obelisk is the thing you use to create it. Importing this module must therefore
# never kill the process - the entrypoint keeps serving the setup UI and starts the relay
# only once there are maps to relay between.
CLUSTER_CONFIGURED = bool(SERVERS and RCON_PASSWORD)

# ---------------------------------------------------------------- Source RCON
SERVERDATA_AUTH, SERVERDATA_EXECCOMMAND, SERVERDATA_RESPONSE_VALUE = 3, 2, 0

async def rcon(host, port, command, timeout=6.0):
    """Open a connection, auth with the environment's password, run one command."""
    return await rcon_with(host, port, RCON_PASSWORD, command, timeout)


def can_whisper(player):
    """Is this name one a ServerChatToPlayer line can actually address?

    The name goes inside double quotes and ARK's console has no escape for a double
    quote inside them - so a name containing one ends the quoted section early and the
    rest becomes part of the message. A newline ends the command outright.

    There is no encoding that fixes this, which is why the answer is a question rather
    than a sanitiser: stripping the quote would build a well-formed command addressed
    to a *different* name, and a command that reaches nobody while reporting success is
    the failure this whole feature is built to avoid.
    """
    name = str(player or "")
    return bool(name.strip()) and '"' not in name and not any(
        c in name for c in "\r\n\x00")


def whisper_command(player, text):
    """The RCON line that says `text` to one player by name.

    Written down once. The relay has whispered welcomes this way since before the web
    UI existed - name quoted because names have spaces in them, message bare to the end
    of the line - and a second spelling of it somewhere else is a second spelling that
    is subtly wrong on a Tuesday.

    Raises for a name this cannot address. Callers refuse; they do not send something
    malformed and call it sent.
    """
    if not can_whisper(player):
        raise ValueError("a player name containing a quote or a line break cannot be "
                         "addressed by ServerChatToPlayer")
    # Whitespace in the message is collapsed rather than rejected: a newline would end
    # the command and leave the rest hanging, and nobody typing into a one-line box
    # means anything by one.
    return 'ServerChatToPlayer "%s" %s' % (str(player).strip(),
                                           " ".join(str(text).split()))


async def rcon_with(host, port, password, command, timeout=6.0):
    """The same, with the password passed in.

    Obelisk knows the admin password from its own store; the module global is only set
    when the relay is running from a generated stack's environment. Anything driving
    RCON from the manager has to supply it, or it authenticates with an empty string
    and every command fails while the maps look fine.
    """
    reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout)
    try:
        async def send(pid, ptype, body):
            payload = struct.pack("<ii", pid, ptype) + body.encode("utf-8", "replace") + b"\x00\x00"
            writer.write(struct.pack("<i", len(payload)) + payload)
            await writer.drain()
        async def recv():
            raw = await asyncio.wait_for(reader.readexactly(4), timeout)
            (size,) = struct.unpack("<i", raw)
            data = await asyncio.wait_for(reader.readexactly(size), timeout)
            pid, ptype = struct.unpack("<ii", data[:8])
            return pid, ptype, data[8:-2].decode("utf-8", "replace")
        await send(1, SERVERDATA_AUTH, password)
        pid, ptype, _ = await recv()
        if ptype == SERVERDATA_RESPONSE_VALUE:      # some servers send an empty value packet first
            pid, ptype, _ = await recv()
        if pid == -1:
            raise PermissionError("RCON auth failed")
        await send(2, SERVERDATA_EXECCOMMAND, command)
        _, _, body = await recv()
        return body
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass

# ---------------------------------------------------------------- chat parsing
# ASA GetChat lines look like:  "PlayerName (CharacterName): hello"  or "SERVER: text"
CHAT_RE = re.compile(r"^(?P<player>.+?) \((?P<char>.+?)\): (?P<msg>.+)$")
IGNORE = ("Server received, But no response!!", "AdminCmd", "RCON: Not connected")

# ASA also pushes presence through the chat feed:
#   "2026.08.31_06.01.54: Bethii_94 [UniqueNetId:abc... Platform:None] joined"
PRESENCE_RE = re.compile(r"(?P<name>[^:\[\]]+?)\s*\[UniqueNetId:[^\]]*\]\s*(?P<what>joined|left)\b", re.I)

NETID_RE = re.compile(r"\s*\[UniqueNetId:[^\]]*\]\s*")
TS_PREFIX_RE = re.compile(r"^\s*\d{4}\.\d{2}\.\d{2}[_\-][\d.:]+:\s*")

def clean_name(raw):
    """'2026.08.31_06.19.15: SomePlayer [UniqueNetId:abc Platform:None]' -> 'SomePlayer'"""
    n = NETID_RE.sub(" ", raw)
    n = TS_PREFIX_RE.sub("", n)
    n = re.sub(r"\s*\[[^\]]*\]\s*$", "", n)          # any other trailing [..] block
    return n.strip(" :") or raw.strip()

def parse_presence(text):
    """Join/leave events hidden in GetChat output -> [(name, 'joined'|'left')]."""
    out = []
    for line in text.splitlines():
        m = PRESENCE_RE.search(line)
        if m:
            name = m.group("name").split(":")[-1].strip()      # drop any "timestamp:" prefix
            out.append((name, m.group("what").lower()))
    return out

def parse_chat(text):
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or any(x in line for x in IGNORE) or "[UniqueNetId:" in line:
            continue
        if line.startswith("SERVER:"):         # our own relays / admin broadcasts -> never re-relay
            continue
        m = CHAT_RE.match(line)
        if not m:
            continue
        msg = m.group("msg").strip()
        if not msg or msg.startswith("/"):    # slash commands are not chat
            continue
        out.append((m.group("char").strip() or m.group("player").strip(), msg))
    return out

# ---------------------------------------------------------------- game log parsing
# GetGameLog lines look like:
#   [2026.08.31-05.10.12]: Tribe Alpha, ID 123: Day 5, 12:34:56: <RichColor Color="1,1,0,1">Bob Tamed a Dodo - Lvl 10!</>
#   [2026.08.31-05.10.12]: Bob joined this ARK!
LOG_TS_RE = re.compile(r"^\[[\d.\-:]+\]:\s*")
RICH_RE = re.compile(r"<RichColor[^>]*>|</>")
JOIN_RE = re.compile(r"^(?P<name>.+?) (?P<what>joined|left) this ARK!?$", re.I)
TRIBE_RE = re.compile(r"^Tribe (?P<tribe>.+?), ID (?P<tid>\d+): Day (?P<day>\d+), (?P<clock>[\d:]+): (?P<msg>.+)$")

def tribe_color(msg):
    m = msg.lower()
    if "tamed" in m or "claimed" in m or "hatched" in m:      return 0x2ecc71   # green
    if "killed" in m or "destroyed" in m or "died" in m or "was auto-decay" in m: return 0xe74c3c  # red
    if "demolished" in m or "unclaimed" in m or "starved" in m: return 0xf1c40f # yellow
    return 0x5865f2                                             # blurple

def parse_gamelog(text):
    """Return (tribe_lines, join_events, admin_lines) from a GetGameLog response."""
    tribe, joins, admin = [], [], []
    for line in text.splitlines():
        line = LOG_TS_RE.sub("", RICH_RE.sub("", line.strip())).strip()
        if not line or "Server received, But no response" in line:
            continue
        if "AdminCmd" in line:
            admin.append(line)
            continue
        if line.startswith("Tribe "):
            m = TRIBE_RE.match(line)
            if m:
                tribe.append({"tribe": m.group("tribe"), "tid": m.group("tid"),
                              "day": m.group("day"), "clock": m.group("clock"), "msg": m.group("msg").strip()})
            else:
                tribe.append({"tribe": "", "tid": "", "day": "", "clock": "", "msg": line})
            continue
        m = JOIN_RE.match(line)
        if m:
            joins.append((m.group("name").strip(), m.group("what").lower()))
    return tribe, joins, admin

# ---------------------------------------------------------------- relay core
# One entry in a ListPlayers response: "0. Name, <netid>". The same expression the
# count has always used, kept as one object so the count and the roster cannot come to
# different conclusions about how many lines there are.
_PLAYER_LINE = re.compile(r"(?m)^\s*\d+\.\s+\S")


def parse_players(text):
    """Who an RCON ListPlayers response says is connected. [{"name", "netid"}].

    The netid was always in this text and was always thrown away one line later; the
    moderation card keys kick and ban on it, and it is whatever the platform hands
    over - 17 digits for Steam, 19 for Epic, 32 characters for EOS. Carried as an
    opaque string, because nothing here has any business caring which.

    **The count this produces has to be the count that was produced before**, on every
    shape of input, because the apply gate refuses to restart a cluster somebody is
    standing in and reads it through count_players. That is why the numbered form is
    found with the original expression rather than a tidier one, and why the
    comma-fallback is still here: a response this cannot read as numbered rows used to
    fall back to counting lines with a comma in them, and dropping that would report a
    busy cluster as empty. Those rows come back with the raw line as the name and no
    netid - a person we can see and cannot act on, which is the honest shape for them.
    """
    if not text:
        return []
    if "no players" in text.lower():
        return []

    out = []
    for m in _PLAYER_LINE.finditer(text):
        # The line the match landed on. `^\s*` can eat the newline before it, so the
        # line is found from the end of the match rather than its start.
        start = text.rfind("\n", 0, m.end()) + 1
        end = text.find("\n", m.end())
        line = text[start:end if end != -1 else len(text)].strip()
        body = line.split(".", 1)[1].strip() if "." in line else line
        if "," in body:
            name, _sep, netid = body.rpartition(",")
        else:
            name, netid = body, ""
        out.append({"name": name.strip() or body, "netid": netid.strip()})
    if out:
        return out

    return [{"name": ln.strip(), "netid": ""}
            for ln in text.splitlines() if ln.strip() and "," in ln]


def count_players(text):
    """How many players an RCON ListPlayers response says are connected.

    Module level because it is a text parser and two unrelated things need it: the relay,
    which shows a cluster population, and the update flow, which must not restart a
    server somebody is standing in. It lived inside the relay class, and reaching for it
    from outside as `bot.Bot._count_players` named a class that does not exist - so every
    map raised AttributeError, every map was reported as "did not answer", and Apply
    refused every time. Safe, and permanently broken.

    One line now, over the parser, so the number and the names can never disagree about
    how many people are on a map.
    """
    return len(parse_players(text))


def _coalesce_slots(items):
    """Drop stages a slot has already moved past, within one batch.

    The queue is polled every few seconds, so ten maps closing in quick succession
    arrive together. Editing one message ten times in a row to land on the tenth is ten
    API calls into a rate limit to show a number that was already stale - so only the
    last stage of each slot in a batch is worth sending. Anything without a slot is a
    moment rather than a story and every one of them is kept.

    A stage that ends its slot is never dropped: it is the line the channel is left
    showing.
    """
    items = list(items)
    last = {}
    for i, item in enumerate(items):
        slot = item.get("slot") or ""
        if slot and not item.get("slot_end"):
            last[slot] = i
    out = []
    for i, item in enumerate(items):
        slot = item.get("slot") or ""
        if slot and not item.get("slot_end") and last.get(slot) != i:
            continue
        out.append(item)
    return out


class Relay:
    def __init__(self):
        self.discord_send = None            # set by the Discord side when ready
        self.tribelog_send = None           # set by the Discord side if a tribelog channel is configured
        self.admin_send = None              # set by the Discord side if an admin channel is configured
        self._slot_messages = {}            # slot -> the admin message it is updating in place
        self.down = set()                   # labels currently unreachable (for one-shot alerts)
        self.broken = {}                    # label -> next retry time
        self.recent = {}                    # (label, name, what) -> time, for join/leave de-dupe
        self.online_by_map = {}             # label -> player count (refreshed by poll_online)
        self.online_names = {}              # label -> [{"name", "netid"}], same poll
        self.online_total = None            # players on the maps that answered the last
                                            # poll; None = no map answered (unknown, not 0)
        self.map_up = {}                    # label -> bool, RCON reachable
        self.last_refresh = 0.0             # epoch of last successful refresh

    async def broadcast(self, text, exclude=None):
        """Send a ServerChat to every map except `exclude`."""
        async def one(label, hp):
            try:
                await rcon(hp[0], hp[1], f"ServerChat {text}")
            except Exception as e:
                log.warning("ServerChat -> %s failed: %s", label, e)
        await asyncio.gather(*(one(l, hp) for l, hp in SERVERS.items() if l != exclude))

    async def poll_one(self, label, hp):
        if time.time() < self.broken.get(label, 0):
            return
        try:
            text = await rcon(hp[0], hp[1], "GetChat")
        except Exception as e:
            log.warning("GetChat %s failed (%s) - backing off 30s", label, e)
            self.broken[label] = time.time() + 30
            if label not in self.down:
                self.down.add(label)
                await self.admin_note(f"\u26a0\ufe0f **{label}** is not answering RCON ({e or 'timeout'})")
            return
        if label in self.down:
            self.down.discard(label)
            await self.admin_note(f"\u2705 **{label}** is back")
        for name, what in parse_presence(text):
            await self.presence(label, name, what)
        for name, msg in parse_chat(text):
            if msg.strip().startswith("!"):
                if await self.player_command(label, hp, name, msg):
                    continue                      # handled as a command; don't relay it
            log.info("[%s] %s: %s", label, name, msg)
            game_line = GAME_FORMAT.format(label=label, name=name, msg=msg)
            await self.broadcast(game_line, exclude=label)
            if self.discord_send:
                try:
                    await self.discord_send(DISCORD_FORMAT.format(label=label, name=name, msg=msg))
                except Exception as e:
                    log.warning("discord send failed: %s", e)

    async def say(self, hp, text):
        """Post into ONE map's in-game chat. A message may contain \\n line breaks;
        each line is sent as its own chat row (so ARK never wraps mid-word)."""
        for line in str(text).replace("|", "\n").split("\n"):
            line = line.strip()
            if not line:
                continue
            try:
                await rcon(hp[0], hp[1], f"ServerChat {line}")
            except Exception as e:
                log.warning("ServerChat (say) failed: %s", e)

    async def whisper(self, hp, player, text):
        """Send text to ONE player by name (private). Splits on | / newline into rows."""
        for line in str(text).replace("|", "\n").split("\n"):
            line = line.strip()
            if not line:
                continue
            try:
                await rcon(hp[0], hp[1], whisper_command(player, line))
            except Exception as e:
                log.warning("whisper failed: %s", e)

    async def announce(self, text):
        """Broadcast a notice to every map's in-game chat and the Discord relay channel."""
        await self.broadcast(text)
        if self.discord_send:
            try:
                await self.discord_send(text)
            except Exception as e:
                log.warning("announce discord failed: %s", e)

    async def wipe_wild(self):
        async def one(label, hp):
            try:
                await rcon(hp[0], hp[1], "DestroyWildDinos")
                log.info("DestroyWildDinos -> %s", label)
            except Exception as e:
                log.warning("DestroyWildDinos %s failed: %s", label, e)
        await asyncio.gather(*(one(l, hp) for l, hp in SERVERS.items()))

    async def _post_or_edit(self, send, ann, item):
        """Post an announcement, or edit the one this slot is already showing.

        The logic lives in post_or_edit() at module level, because the relay is not the
        only thing that posts to the admin channel any more: when the relay is down the
        manager posts through Discord's REST API instead, and the two must not disagree
        about how a slot is kept.
        """
        await post_or_edit(self._slot_messages, send, ann, item)

    async def announce_loop(self):
        """Mirror Obelisk's own announcements into the Discord admin channel.

        Polled rather than pushed, because the things being announced happen on worker
        threads - a backup, a restore, a cluster update - and the queue is the seam
        between them and this loop. Anything queued while Discord was down is delivered
        when it comes back, which is exactly when somebody is asking what happened.
        """
        from . import announce as ann
        while True:
            try:
                send = getattr(self, "admin_send", None)
                if send:
                    for item in _coalesce_slots(ann.pop_all()):
                        try:
                            await self._post_or_edit(send, ann, item)
                        except Exception as e:            # noqa: BLE001
                            log.warning("could not post announcement %s: %s",
                                        item.get("event"), e)
            except Exception as e:                        # noqa: BLE001 - never fatal
                log.warning("announce loop hiccup: %s", e)
            await asyncio.sleep(3)

    async def maintenance_loop(self):
        """Fire scheduled wild-dino wipes with in-game countdown warnings."""
        # Read every pass, not once on the way in. Obelisk seeds these globals from the
        # store, and the store is edited while this is running - so capturing the
        # schedule at startup meant an operator who set a wipe time after the manager
        # booted got nothing until they restarted it, which is not what "no restart
        # needed" on the settings page says. An empty schedule is a pass that does
        # nothing, not a loop that ends and cannot come back.
        # And the pass is guarded, the way every other long-lived loop in the
        # product is guarded. The parser above is the crash that was found; this is
        # the one that does not require knowing what the next one will be. bot.main()
        # gathers its tasks without return_exceptions and the manager gathers those,
        # so an exception escaping here does not stop the wipes - it stops the web UI,
        # the backup scheduler, the world sweep and the relay, all at once.
        fired, said = set(), None
        while True:
            try:
                targets = [t for t in (_hhmm_to_min(x) for x in WIPE_TIMES) if t is not None]
                if tuple(WIPE_TIMES) != said:
                    said = tuple(WIPE_TIMES)
                    log.info("wild-dino wipes at %s (warn %s min before)",
                             ", ".join(WIPE_TIMES) or "never - no times set",
                             WIPE_WARN_MINUTES)
                now = time.localtime()
                day = now.tm_yday
                cur = now.tm_hour * 60 + now.tm_min
                for T in targets:
                    for w in WIPE_WARN_MINUTES:
                        if cur == (T - w) % 1440:
                            k = (day, "warn", T, w)
                            if k not in fired:
                                fired.add(k)
                                await self.announce(f"\u26a0\ufe0f Wild dinos wipe in {w} minute{'s' if w != 1 else ''} - fresh spawns incoming!")
                    if cur == T:
                        k = (day, "wipe", T)
                        if k not in fired:
                            fired.add(k)
                            await self.announce("\U0001f996 Wiping wild dinos now - fresh spawns incoming!")
                            await self.wipe_wild()
                if len(fired) > 500:
                    fired = {x for x in fired if x[0] == day}
            except Exception as e:                    # noqa: BLE001 - never fatal
                log.warning("wipe schedule pass skipped: %s", e)
            await asyncio.sleep(20)


    async def refresh_online(self):
        """Ask every map who is connected; update the cached cluster count.

        online_total is this pass's measurement and nothing else: the sum over the maps
        that answered. online_by_map still holds a quiet map's last-known count (its
        readers all filter on map_up), but that remembered number must never reach a
        total presented as current - a map that crashed with five people on it would
        keep five ghosts in "Players online" until it came back. When no map answers
        the total is None: nobody was asked, which is not the same as nobody being on.
        """
        async def one(label, hp):
            try:
                txt = await rcon(hp[0], hp[1], "ListPlayers")
                return label, parse_players(txt)
            except Exception:
                return label, None            # unreachable: keep last known below
        results = await asyncio.gather(*(one(l, hp) for l, hp in SERVERS.items()))
        for label, players in results:
            self.map_up[label] = players is not None
            if players is not None:
                self.online_by_map[label] = len(players)
                self.online_names[label] = players
        self.online_total = self.measured_total()
        self.last_refresh = time.time()
        return self.online_total

    def measured_total(self):
        """Players on the maps that answered the last poll, or None if none did."""
        live = [n for l, n in self.online_by_map.items() if self.map_up.get(l)]
        return sum(live) if live else None

    async def poll_online(self, sleep=None):
        """Background refresh so join-time whispers cost no extra RCON calls."""
        sleep = sleep or asyncio.sleep
        if ONLINE_POLL_SECONDS <= 0:
            log.info("cluster online poller disabled")
            return
        log.info("cluster online poller every %ss", ONLINE_POLL_SECONDS)
        while True:
            try:
                await self.refresh_online()
            except Exception as e:
                log.warning("refresh_online failed: %s", e)
            await sleep(ONLINE_POLL_SECONDS)

    def online_summary(self):
        """One-line cluster population summary for in-game chat.

        Only maps that answered the last poll, the same rule the status page keeps.
        online_by_map holds a map's last-known count when it goes quiet, so every reader
        filters on map_up - this, online_total, the status page and the web UI's
        snapshot - or the page and the game could give a player two different answers
        about who is on. One poll, one answer.

        Nothing answering at all is not an empty cluster. It is the question not having
        been asked, and saying "you have the cluster to yourself" to somebody standing
        next to another player is a small lie the same shape as the big one.
        """
        live = {l: n for l, n in self.online_by_map.items() if self.map_up.get(l)}
        if not live:
            return ("I cannot tell who is online right now - no map answered the last "
                    "check.")
        total = sum(live.values())
        if total <= 0:
            return "No other survivors online right now - you have the cluster to yourself!"
        busy = sorted(((n, l) for l, n in live.items() if n > 0), reverse=True)
        where = ", ".join(f"{l} {n}" for n, l in busy)
        s = "s" if total != 1 else ""
        return f"{total} survivor{s} online across the cluster: {where}"

    # ---------------------------------------------------------- status page
    def _stats_file(self):
        """Optional JSON written by a host-side cron (docker stats / restart counts)."""
        try:
            if time.time() - os.path.getmtime(STATS_FILE) > 300:
                return {}
            with open(STATS_FILE, "r") as fh:
                return json.load(fh)
        except Exception:
            return {}

    def next_wipe_text(self):
        if not WIPE_TIMES:
            return "disabled"
        now = time.localtime()
        cur = now.tm_hour * 60 + now.tm_min
        mins = sorted(m for m in (_hhmm_to_min(t) for t in WIPE_TIMES) if m is not None)
        if not mins:
            return "disabled"
        nxt = next((m for m in mins if m > cur), mins[0] + 1440)
        left = nxt - cur
        return "%02d:%02d  (in %dh %02dm)" % ((nxt % 1440) // 60, nxt % 60, left // 60, left % 60)

    def status_data(self):
        stats = self._stats_file()
        maps = []
        for label in SERVERS:
            s = stats.get(label, {}) if isinstance(stats, dict) else {}
            up = bool(self.map_up.get(label))
            maps.append({
                "map": label,
                "up": up,
                # None, not the last-known count and not 0: a map that did not answer
                # the last poll has an unknown number of players on it.
                "players": self.online_by_map.get(label) if up else None,
                "mem": s.get("mem"), "mem_pct": s.get("mem_pct"),
                "restarts": s.get("restarts"), "uptime": s.get("uptime"),
            })
        return {
            "total": self.measured_total(),   # None when no map answered
            "maps_up": sum(1 for m in maps if m["up"]),
            "maps_total": len(maps),
            "next_wipe": self.next_wipe_text(),
            "wipe_times": ", ".join(WIPE_TIMES) if WIPE_TIMES else "disabled",
            "last_refresh": int(time.time() - self.last_refresh) if self.last_refresh else None,
            "stats_age": stats.get("_age_seconds") if isinstance(stats, dict) else None,
            "maps": maps,
        }

    def status_html(self):
        d = self.status_data()
        rows = []
        for m in d["maps"]:
            # A shape as well as a colour, and a word: a circle for up, a square for
            # down. docs/DESIGN.md does not let colour be the only thing telling a
            # state apart.
            cls, state = ("ok", "Up") if m["up"] else ("bad", "Down")
            # A map that is not answering has no player count: status_data() hands
            # back None for it, not the last number the relay read.
            if m["players"] is None:
                players = "<td class='num dash'>&mdash;</td>"
            else:
                players = "<td class='num%s'>%s</td>" % (
                    "" if m["players"] else " zero", m["players"])
            pct = m["mem_pct"]
            if m["mem"] is None:
                mem = "<td class='num dash'>&mdash;</td>"
            else:
                high = isinstance(pct, (int, float)) and pct >= 75
                memtxt = m["mem"] if pct is None else "%s <span class=pct>(%s%%)</span>" % (
                    m["mem"], pct)
                mem = "<td class='num%s'>%s</td>" % (" high" if high else "", memtxt)
            rs = m["restarts"]
            if rs is None:
                restarts = "<td class='num dash'>&mdash;</td>"
            else:
                again = isinstance(rs, int) and rs > 0
                restarts = "<td class='num%s'>%s</td>" % (" high" if again else " zero", rs)
            rows.append("<tr><td>%s</td><td class=%s>%s</td>%s%s%s</tr>"
                        % (m["map"], cls, state, players, mem, restarts))
        age = d["last_refresh"]
        agetxt = "just now" if age is None or age < 5 else "%ds ago" % age
        note = ""
        if all(m["mem"] is None for m in d["maps"]):
            note = ("<div class=msg><b class=kind>Not set up.</b> Memory and restart "
                    "columns need the host stats feed (cluster_stats.json). Everything "
                    "else on this page is live.</div>")
        if any(m["players"] is None for m in d["maps"]) or note:
            note += ("<div class=foot>&mdash; means that number is not known: the map "
                     "is not answering, or the host stats feed is not there.</div>")
        return ("""<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv=refresh content=30><title>%s Status</title><style>%s</style></head><body><div class=wrap>
<header><h1>%s</h1>
<div class=sub>Read-only status. This page refreshes itself every 30 seconds.</div></header>
<div class=cards>
<div class=card><div class=k>Players online</div><div class=v>%s</div></div>
<div class=card><div class=k>Maps up</div><div class=v>%s of %s</div></div>
<div class=card><div class=k>Next wild wipe</div><div class="v small">%s</div></div>
</div>
<table><tr><th>Map</th><th>State</th><th class=num>Players</th><th class=num>Memory</th><th class=num>Restarts</th></tr>
%s
</table>
%s
<div class=foot>Maps were last asked %s. Wipe schedule: %s.</div>
</div></body></html>""" % (CLUSTER_NAME, STATUS_CSS, CLUSTER_NAME,
                           # None is "no map answered", which is not zero players.
                           "&mdash;" if d["total"] is None else d["total"], d["maps_up"],
                           d["maps_total"], d["next_wipe"], "\n".join(rows), note, agetxt,
                           d["wipe_times"]))

    async def status_server(self):
        if STATUS_PORT <= 0:
            log.info("status page disabled")
            return
        try:
            from aiohttp import web
        except Exception as e:
            log.warning("status page unavailable (aiohttp missing): %s", e)
            return
        async def page(_req):
            return web.Response(text=self.status_html(), content_type="text/html")
        async def api(_req):
            return web.json_response(self.status_data())
        app = web.Application()
        app.router.add_get("/", page)
        app.router.add_get("/api/status", api)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", STATUS_PORT).start()
        log.info("status page on :%d", STATUS_PORT)

    async def player_command(self, label, hp, name, msg):
        """Handle an in-game !command from a player. Returns True if it was a command."""
        cmd = msg.strip().lower().split()[0]
        if cmd in ("!help", "!list", "!commands"):
            await self.say(hp, PLAYER_HELP_MSG)
            return True
        if cmd == "!discord":
            if DISCORD_INVITE:
                await self.say(hp, f"Join our Discord: {DISCORD_INVITE}")
            else:
                await self.say(hp, "No Discord invite is configured.")
            return True
        if cmd in ("!online", "!players", "!pop"):
            await self.refresh_online()       # explicit ask gets fresh numbers
            await self.say(hp, self.online_summary())
            return True
        return False                              # unknown ! - let it relay as normal chat

    async def presence(self, label, name, what):
        name = clean_name(name)
        key = (label, name, what)
        now = time.time()
        if now - self.recent.get(key, 0) < 20:          # same event seen twice (chat feed + game log)
            return
        self.recent[key] = now
        log.info("[%s] %s %s", label, name, what)
        if what == "joined" and WELCOME_ENABLED:
            hp = SERVERS.get(label)
            if hp:
                await self.whisper(hp, name, WELCOME_MSG.format(name=name, label=label, cluster=CLUSTER_NAME))
                if self.online_total:           # None (nothing answered) or 0: say nothing
                    await self.whisper(hp, name, self.online_summary())
        if JOIN_LEAVE and self.discord_send:
            arrow = "\u2192" if what == "joined" else "\u2190"
            try:
                await self.discord_send(f"{arrow} Player **{name}** {what} {label}")
            except Exception as e:
                log.warning("join/leave send failed: %s", e)

    async def admin_note(self, text):
        if self.admin_send:
            try:
                await self.admin_send(text)
            except Exception as e:
                log.warning("admin send failed: %s", e)

    async def poll_gamelog(self, label, hp):
        """Tribe logs -> tribelog channel; joined/left -> relay channel."""
        if time.time() < self.broken.get(label, 0):
            return
        if not (self.tribelog_send or self.admin_send or (JOIN_LEAVE and self.discord_send)):
            return
        try:
            text = await rcon(hp[0], hp[1], "GetGameLog")
        except Exception:
            return                                   # poll_one already logs/backs off for this map
        tribe, joins, admin = parse_gamelog(text)
        for line in admin:
            await self.admin_note(f"\U0001f6e0\ufe0f **[{label}]** {line}")
        if tribe and self.tribelog_send:
            for i in range(0, len(tribe), 10):
                try:
                    await self.tribelog_send(label, tribe[i:i + 10])
                except Exception as e:
                    log.warning("tribelog send failed: %s", e)
        for name, what in joins:
            await self.presence(label, name, what)

    async def poll_forever(self):
        log.info("relaying chat between: %s", ", ".join(SERVERS))
        while True:
            await asyncio.gather(*(self.poll_one(l, hp) for l, hp in SERVERS.items()))
            await asyncio.gather(*(self.poll_gamelog(l, hp) for l, hp in SERVERS.items()))
            await asyncio.sleep(POLL_SECONDS)

async def post_or_edit(slots, send, ann, item):
    """Post an announcement, or edit the one this slot is already showing.

    A slot is a story in progress. The first stage posts and the message is kept;
    every stage after it edits that same message, so a five-minute stop is one line
    in the channel that keeps changing rather than six that scroll past.

    Every way this can go wrong ends in a posted message rather than a silent one.
    The message can be deleted by hand, the edit can be rate-limited, Discord can
    have been restarted since - and a stop that says nothing is the failure this
    whole feature exists to remove, so a failed edit posts afresh.
    """
    text = ann.format_for_discord(item)
    slot = item.get("slot") or ""
    edited = False
    if slot:
        held = slots.get(slot)
        if held is not None:
            try:
                await held.edit(content=text[:1990])
                edited = True
            except Exception as e:                    # noqa: BLE001
                log.info("could not edit the %s status message, posting a new "
                         "one: %s", slot, e)
                slots.pop(slot, None)
    if not edited:
        msg = await send(text)
        if slot and msg is not None:
            slots[slot] = msg
    # The end of a story releases its slot, whichever way the last stage landed, so
    # the next stop starts a new message rather than quietly rewriting the one
    # somebody may still be reading.
    if slot and item.get("slot_end"):
        slots.pop(slot, None)


# ---------------------------------------------------------------- discord side
async def run_discord(relay):
    import discord
    intents = discord.Intents.default()
    intents.message_content = True
    client = discord.Client(intents=intents)

    @client.event
    async def on_ready():
        DISCORD_STATUS.update(state="connected", why="", since=time.time())
        missing = []
        # A missing chat channel used to `return` from here, which also skipped the
        # tribe-log and admin channels below - so a cluster with only an admin channel
        # set, or a chat channel ID with a typo in it, got no admin notices at all.
        ch = client.get_channel(DISCORD_CHANNEL_ID) if DISCORD_CHANNEL_ID else None
        if DISCORD_CHANNEL_ID and ch is None:
            log.error("Discord channel %s not found - is the bot in the server?", DISCORD_CHANNEL_ID)
            missing.append("chat relay channel %s" % DISCORD_CHANNEL_ID)
        if ch is not None:
            async def send(text):
                await ch.send(text[:1900], allowed_mentions=discord.AllowedMentions.none())
            relay.discord_send = send
            log.info("Discord ready as %s, relaying #%s", client.user, getattr(ch, "name", ch.id))
        if TRIBELOG_CHANNEL_ID:
            tl = client.get_channel(TRIBELOG_CHANNEL_ID)
            if tl is None:
                log.error("Tribelog channel %s not found / not visible to the bot", TRIBELOG_CHANNEL_ID)
                missing.append("tribe log channel %s" % TRIBELOG_CHANNEL_ID)
            else:
                async def send_tl(label, entries):
                    embeds = []
                    for e in entries:
                        title = f"{label}" + (f" \u2022 Tribe {e['tribe']}" if e['tribe'] else "")
                        em = discord.Embed(title=title[:256], description=e["msg"][:4000], color=tribe_color(e["msg"]))
                        foot = " ".join(x for x in (f"Day {e['day']} {e['clock']}" if e['day'] else "",
                                                     f"TribeID {e['tid']}" if e['tid'] else "") if x)
                        if foot:
                            em.set_footer(text=foot)
                        em.timestamp = discord.utils.utcnow()
                        embeds.append(em)
                    await tl.send(embeds=embeds, allowed_mentions=discord.AllowedMentions.none())
                relay.tribelog_send = send_tl
                log.info("Tribe logs -> #%s", getattr(tl, "name", tl.id))
        if ADMIN_CHANNEL_ID:
            ad = client.get_channel(ADMIN_CHANNEL_ID)
            if ad is None:
                log.error("Admin channel %s not found / not visible to the bot", ADMIN_CHANNEL_ID)
                missing.append("admin channel %s" % ADMIN_CHANNEL_ID)
            else:
                async def send_ad(text):
                    # Returns the message, which is what makes a live-updating status
                    # line possible: a bot editing its own message needs no permission
                    # beyond the one it already used to post it.
                    return await ad.send(
                        text[:1990], allowed_mentions=discord.AllowedMentions.none())
                relay.admin_send = send_ad
                log.info("Admin channel -> #%s (role gate: %s)", getattr(ad, "name", ad.id), ADMIN_ROLE_ID or "none")
        if missing:
            # Connected, but somewhere it was told to post is not visible to it. That
            # is a settings problem an admin can fix, so it is said where they look.
            why = ("connected as %s, but cannot see the %s. Check the ID, and that "
                   "the bot was invited to that server with View Channels and Send "
                   "Messages." % (client.user, ", ".join(missing)))
            DISCORD_STATUS.update(state="partial", why=why)
            _say_discord("discord.channel_missing", "Discord: " + why, "warning")
        else:
            _say_discord("discord.connected",
                         "Discord connected as %s." % client.user, "info")

    def is_admin(member):
        if not ADMIN_ROLE_ID:
            return True
        return any(r.id == ADMIN_ROLE_ID for r in getattr(member, "roles", []))

    def find_map(word):
        w = word.lower().replace("_", " ")
        for label in SERVERS:
            if label.lower() == w or label.lower().replace(" ", "") == w.replace(" ", ""):
                return label
        for label in SERVERS:                       # prefix match: "isl" -> The Island
            if label.lower().replace("the ", "").startswith(w.replace("the ", "")):
                return label
        return None

    async def run_admin_command(message):
        text = message.content.strip()
        parts = text.split(maxsplit=2)
        cmd = parts[0].lower()
        async def reply(t):
            await message.channel.send(t[:1990], allowed_mentions=discord.AllowedMentions.none())
        if cmd in ("!help", "!maps"):
            await reply("Maps: " + ", ".join(SERVERS) + "\n"
                        "`!players` \u2022 `!broadcast <msg>` \u2022 `!save [map|all]` \u2022 `!rcon <map|all> <command>`")
            return
        if not is_admin(message.author):
            await reply("You need the admin role to use that."); return
        if cmd == "!players":
            out = []
            for label, hp in SERVERS.items():
                try:
                    r = (await rcon(hp[0], hp[1], "ListPlayers")).strip()
                    names = [p["name"] for p in parse_players(r)]
                    out.append(f"**{label}**: " + (", ".join(names) if names else "nobody"))
                except Exception:
                    out.append(f"**{label}**: unreachable")
            await reply("\n".join(out)); return
        if cmd == "!broadcast":
            msg = text[len("!broadcast"):].strip()
            if not msg: await reply("Usage: `!broadcast <message>`"); return
            await relay.broadcast(f"[Admin] {msg}")
            await reply(f"Broadcast to all maps: {msg}"); return
        if cmd == "!save":
            target = find_map(parts[1]) if len(parts) > 1 and parts[1].lower() != "all" else None
            targets = [target] if target else list(SERVERS)
            res = []
            for label in targets:
                hp = SERVERS[label]
                try:
                    await rcon(hp[0], hp[1], "SaveWorld"); res.append(f"{label}: saved")
                except Exception:
                    res.append(f"{label}: failed")
            await reply("\n".join(res)); return
        if cmd == "!rcon":
            if len(parts) < 3: await reply("Usage: `!rcon <map|all> <command>`"); return
            targets = list(SERVERS) if parts[1].lower() == "all" else [find_map(parts[1])]
            if targets == [None]: await reply(f"Unknown map `{parts[1]}` - try `!maps`"); return
            res = []
            for label in targets:
                hp = SERVERS[label]
                try:
                    r = (await rcon(hp[0], hp[1], parts[2])).strip() or "(no output)"
                    res.append(f"**{label}**: {r[:400]}")
                except Exception as e:
                    res.append(f"**{label}**: failed ({e or 'timeout'})")
            log.info("[admin] %s ran %r on %s", message.author, parts[2], ",".join(targets))
            await reply("\n".join(res)); return

    @client.event
    async def on_message(message):
        if message.author.bot:
            return
        if ADMIN_CHANNEL_ID and message.channel.id == ADMIN_CHANNEL_ID:
            if message.content.startswith("!"):
                try:
                    await run_admin_command(message)
                except Exception as e:
                    log.warning("admin command failed: %s", e)
            return
        if message.channel.id != DISCORD_CHANNEL_ID:
            return
        content = message.clean_content.strip()
        if not content:
            return
        name = message.author.display_name
        log.info("[Discord] %s: %s", name, content)
        await relay.broadcast(GAME_FORMAT.format(label="Discord", name=name, msg=content))

    # The token the connection was made with. Settings are re-read into this module
    # every couple of minutes, and a token changed on the settings page used to sit
    # unused until the manager restarted - the same "saved, but nothing happened" the
    # settings bridge exists to remove.
    started_with = DISCORD_TOKEN

    async def watch_token():
        while True:
            await asyncio.sleep(30)
            if DISCORD_TOKEN != started_with:
                log.info("Discord token changed - reconnecting")
                await client.close()
                return

    watcher = asyncio.create_task(watch_token())
    try:
        await client.start(DISCORD_TOKEN)
    finally:
        watcher.cancel()
        relay.discord_send = relay.tribelog_send = relay.admin_send = None
        if not client.is_closed():
            await client.close()


# What the Discord side is doing, for the page. "off" until there is a token to use.
# The standalone status page's stylesheet. It follows docs/DESIGN.md, and it repeats the
# token values from ui.py rather than importing them: this file still has to run on its
# own, with nothing but the standard library beside it. test_relay holds the two copies
# to the same values, so a token changed in one place and not the other fails the suite.
STATUS_CSS = """
:root{color-scheme:dark;
  --bg:#111c28;--surface:#192635;--surface-raised:#213142;
  --border:#2c3d50;
  --ink:#e8edf2;--ink-muted:#a3b1c0;--ink-faint:#97a5b4;
  --ok:#7fd18f;
  --refused:#ffc46b;--refused-bg:#2e2614;--refused-border:#7d642f;
  --broken:#ff9d94;
  --unknown:#c9a0ff;
  --radius-sm:3px;--radius-md:4px;
  --sans:ui-sans-serif,system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
  --mono:ui-monospace,SFMono-Regular,Menlo,monospace}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--ink);font:15px/1.55 var(--sans);margin:0;padding:20px}
.wrap{max-width:860px;margin:0 auto}
header{background:var(--surface);margin:-20px -20px 14px;padding:16px 20px 12px;
  box-shadow:0 0 0 100vmax var(--surface),0 1px 0 100vmax var(--border);
  clip-path:inset(0 -100vmax -1px -100vmax)}
h1{font-size:26px;line-height:1.2;font-weight:700;margin:0 0 4px}
.sub{color:var(--ink-muted);font-size:12px}
.cards{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.card{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-md);padding:10px 16px;min-width:130px}
.card .k{color:var(--ink-muted);font:600 11px/1.4 var(--mono);text-transform:uppercase;letter-spacing:.7px}
.card .v{font:600 22px/1.3 var(--mono);margin-top:2px}
.card .v.small{font-size:16px;line-height:1.8}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-md);overflow:hidden}
th{text-align:left;font:600 11px/1.4 var(--mono);text-transform:uppercase;letter-spacing:.7px;color:var(--ink);background:var(--surface-raised);padding:6px 12px;border-bottom:1px solid var(--border)}
td{padding:4px 12px}
tr:nth-child(odd)>td{background:var(--surface-raised)}
.num{text-align:right;font-family:var(--mono);font-variant-numeric:tabular-nums}
td.zero{color:var(--ink-faint)}
td.dash{color:var(--unknown);font-weight:700}
td.ok,td.bad{font:600 13px/1.4 var(--mono)}
td.ok{color:var(--ok)}
td.bad{color:var(--broken)}
td.ok::before,td.bad::before,td.high::before{content:"";display:inline-block;width:8px;height:8px;margin-right:7px;background:currentColor}
td.ok::before{border-radius:50%}
td.bad::before{border-radius:1px}
td.high{color:var(--refused);font-weight:700}
td.high::before{border-radius:1px;transform:rotate(45deg)}
.pct{color:var(--ink-muted);font-size:12px;font-weight:400}
.msg{background:var(--refused-bg);border:1px solid var(--refused-border);border-radius:var(--radius-md);padding:10px 13px;margin:10px 0;font-size:13px}
.kind{font-weight:700;margin-right:4px;color:var(--refused)}
.foot{color:var(--ink-muted);font-size:12px;margin-top:10px}
@media (max-width:560px){table{display:block;overflow-x:auto}}
"""

DISCORD_STATUS = {"state": "off", "why": "", "since": 0.0}

# The last thing said about Discord, so a connection that fails every five minutes for
# a day is one line in the feed rather than three hundred.
_DISCORD_SAID = [None]


def _say_discord(event, text, level):
    if _DISCORD_SAID[0] == (event, text):
        return
    _DISCORD_SAID[0] = (event, text)
    try:
        from . import announce
        announce.say(event, text, level=level)
    except Exception as e:                               # noqa: BLE001 - never fatal
        log.warning("could not announce %s: %s", event, e)


def discord_failure(e):
    """A sentence for why the Discord connection failed, and whether retrying can help.

    A wrong token never starts working by itself, so it is retried slowly; a network
    blip is retried quickly. Both are retried, because a token fixed on the settings
    page should be picked up without anyone restarting anything.
    """
    name = e.__class__.__name__
    if name == "LoginFailure":
        return ("Discord rejected the bot token. Paste a fresh one from the Developer "
                "Portal (Bot -> Reset Token) into Settings -> Discord."), False
    if name == "PrivilegedIntentsRequired":
        return ("Discord refused the connection because Message Content Intent is off. "
                "Turn it on under Bot in the Developer Portal."), False
    return "Discord connection failed: %s: %s" % (name, e), True


async def discord_forever(relay, sleep=asyncio.sleep, connect=None):
    """Keep the Discord side connected, with backoff, and say so when it cannot be.

    It used to be one `client.start()` inside the relay's gather: a login failure
    raised out of it and took the whole relay down with it, and a token typed in after
    the relay started was never used at all.
    """
    connect = connect or run_discord
    failures = 0
    while True:
        if not (DISCORD_TOKEN and (DISCORD_CHANNEL_ID or ADMIN_CHANNEL_ID
                                   or TRIBELOG_CHANNEL_ID)):
            DISCORD_STATUS.update(state="off", why="no bot token or channel is set")
            await sleep(30)
            continue
        DISCORD_STATUS.update(state="connecting", why="")
        try:
            await connect(relay)
            failures = 0                                 # a clean close: token change
            await sleep(1)
            continue
        except asyncio.CancelledError:
            raise
        except Exception as e:                           # noqa: BLE001 - said below
            why, transient = discord_failure(e)
            log.error("%s", why)
        failures += 1
        delay = min(600, (10 if transient else 120) * 2 ** min(failures - 1, 6))
        DISCORD_STATUS.update(state="failed", why=why, since=time.time(),
                              retry_at=time.time() + delay)
        _say_discord("discord.failed",
                     "%s Retrying in %ds." % (why, delay) if failures == 1 else
                     "%s (still failing, retrying every few minutes)" % why,
                     "error")
        await sleep(delay)

# The relay that is actually running, so the rest of the process can read what it
# already knows. It polls every map for ListPlayers once a minute anyway; asking the
# servers a second time to draw a page would be paying twice for the same answer.
#
# A handle rather than a callback because there is exactly one relay per process and
# the web UI reads it, never writes it. None until main() runs - a manager with no
# cluster to relay between never starts one, and "no relay" has to be distinguishable
# from "nobody is playing".
LIVE = None


def online_roster():
    """Who the relay last saw, by map. ({label: [{"name","netid"}]}, age), or None.

    online_snapshot's rule, applied to the names: only maps that answered the last
    poll. A map that went quiet contributes nothing rather than the people who were
    standing on it a minute ago - a moderation card built on a stale roster would offer
    to kick somebody who may already be gone, from a map that is not answering anyway.

    A copy, all the way down, so a page cannot edit the relay's idea of who is online.
    """
    relay = LIVE
    if relay is None or not relay.last_refresh:
        return None
    up = getattr(relay, "map_up", None) or {}
    names = getattr(relay, "online_names", None) or {}
    return ({label: [dict(row) for row in rows]
             for label, rows in names.items() if up.get(label)},
            max(0.0, time.time() - relay.last_refresh))


def online_snapshot():
    """What the relay measured on its last pass. (by_map, total, age), or None.

    **Only maps that answered that pass.** online_by_map keeps a map's last-known
    count when it goes quiet, and a remembered number is not a measurement: a map that
    had nobody on it, gained players, then stopped answering would show a confident
    "0" next to an age of "just now". That is the exact mistake this whole feature
    exists to prevent, dressed as the feature working.

    The relay already knows which is which - map_up is set on the same line that keeps
    the old number - so the snapshot drops the ones that did not answer and adds up
    only what it kept. A caller then cannot tell a remembered number from a measured
    one, because it is never given a remembered one.

    A label with no map_up entry is treated as not measured. Nothing writes one without
    the other today, and "I have no record of asking" is not evidence of an answer.
    """
    relay = LIVE
    if relay is None or not relay.last_refresh:
        return None
    up = getattr(relay, "map_up", None) or {}
    by_map = {label: int(n) for label, n in relay.online_by_map.items()
              if up.get(label)}
    return (by_map, sum(by_map.values()),
            max(0.0, time.time() - relay.last_refresh))


async def main():
    """Run the relay until one of its parts fails, then stop all of them and raise.

    Its tasks used to be gathered bare. When one raised, gather handed the exception up
    and left the others running with nobody holding them - so a manager that restarted
    the relay would have had two pollers posting every chat line twice. Now a failure
    in any part cancels the rest before it is reported, which is what makes it safe for
    the manager to start this again.
    """
    global LIVE
    relay = Relay()
    LIVE = relay
    tasks = [asyncio.create_task(relay.poll_forever())]
    tasks.append(asyncio.create_task(relay.maintenance_loop()))
    tasks.append(asyncio.create_task(relay.announce_loop()))
    tasks.append(asyncio.create_task(relay.poll_online()))
    tasks.append(asyncio.create_task(relay.status_server()))
    # Always supervised, even with no token yet: discord_forever waits for one, so a
    # token typed into the settings page is picked up without restarting anything.
    tasks.append(asyncio.create_task(discord_forever(relay)))
    try:
        await asyncio.gather(*tasks)
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if LIVE is relay:
            LIVE = None

if __name__ == "__main__":
    if not CLUSTER_CONFIGURED:
        log.error("SERVERS and RCON_PASSWORD must be set to run the relay on its own; "
                  "run `python -m obelisk.app` for the full container entrypoint")
        sys.exit(1)
    asyncio.run(main())
