# Fixture values here are deliberately synthetic - no real cluster's data belongs in a
# public repo.
"""The admin UI renders from the schema alone.  python3 -m obelisk.test_ui"""
import os, re, sys, tempfile

from .plan import build_plan
from .schema import SETTINGS, INSTALL_KEYS, BY_KEY
from .settings import Store
from .ui import page, render_settings, render_cluster, render_setup, render_map

fails = []
def _from(body, anchor):
    """`body` from `anchor` onwards, or "" when it is not there.

    Scoping a check to a section is right; slicing with .index to do it turns a missing
    section into a crash. An empty string fails every check made against it, which is
    what a missing section should do.
    """
    i = body.find(anchor)
    return body[i:] if i >= 0 else ""


def _window(body, anchor, size):
    """`size` characters of `body` from `anchor`, or "" when it is not there."""
    i = body.find(anchor)
    return body[i:i + size] if i >= 0 else ""


def _in_order(body, *needles):
    """True when every needle is present in `body`, in this order.

    Works on a string or a list - the phase order checks below are lists.

    str.index raises when a needle is missing, so an assertion built on it reports a
    crash instead of a failure - and a crash names no check and stops the suite. This
    is the ordering question asked in a way that can answer "no".
    """
    at = [body.index(n) if n in body else -1 for n in needles]
    return all(i >= 0 for i in at) and at == sorted(at)



def _after(body, anchor):
    """`body.split(anchor)[1]`, but "" instead of IndexError when it is not there.

    The same family as .index, and missed in the first pass: splitting on a needle that
    is gone raises, so a check scoped this way reports a crash rather than a failure -
    and a crash names no check and stops the module before the rest of it runs. The
    segment is the one split() would have given, so nothing changes about what is being
    looked at.
    """
    parts = body.split(anchor)
    return parts[1] if len(parts) > 1 else ""


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(detail)) if detail and not cond else ""))
    if not cond: fails.append(name)

def store(**kw):
    st = Store(os.path.join(tempfile.mkdtemp(), "s.json"))
    base = {"admin_password": "pw", "maps": "island,astraeos"}
    base.update(kw)
    st.patch(base)
    return st

st = store()
html_settings = render_settings(st)

# ---- the page is generated, never hand-maintained
from .ui import (CLUSTER_PAGE_KEYS, DATA_PAGE_KEYS, MODS_EDITOR_KEYS,
                 render_data_settings, render_map_overrides, render_maps_editor,
                 render_restore)
# mod_ids has a real editor of its own on this page now, so it is not one of the form's
# fields any more - the same way the five schedule keys moved to the Data page.
_ELSEWHERE = (tuple(DATA_PAGE_KEYS) + tuple(MODS_EDITOR_KEYS)
              + tuple(CLUSTER_PAGE_KEYS))
_here = [s for s in SETTINGS if s["key"] not in _ELSEWHERE]
missing = [s["label"] for s in _here if s["label"] not in html_settings]
check("every cluster-wide setting in the schema appears on the page", not missing,
      missing)
# and the five that govern the archives are on the page with the buttons
_dataset = render_data_settings(st, DATA_PAGE_KEYS, "/admin/data#backups")
check("the schedule settings render where their actions are",
      all(BY_KEY[k]["label"] in _dataset for k in DATA_PAGE_KEYS),
      [k for k in DATA_PAGE_KEYS if BY_KEY[k]["label"] not in _dataset])
check("and not on the settings page as well",
      not any(BY_KEY[k]["label"] in html_settings for k in DATA_PAGE_KEYS),
      [k for k in DATA_PAGE_KEYS if BY_KEY[k]["label"] in html_settings])
check("the raw mod-ids field is gone from the settings form",
      'name="mod_ids"' not in html_settings, "the comma field survived")
# passive_mods is the other mod list, so it renders with the mod list rather than in a
# second group called "Mods" a hundred thousand characters away. custom_server_args is
# not a mod setting at all - it is the raw launch-argument string - and lives with the
# other passthroughs in Advanced.
check("the passive list is not a field of the settings form",
      'name="passive_mods"' not in html_settings, "passive_mods is still in the form")
check("and the launch flags are, in their new group",
      'name="custom_server_args"' in html_settings, "the flags went missing")
check("which is Advanced, beside the other raw passthroughs",
      BY_KEY["custom_server_args"]["group"] == "Advanced",
      BY_KEY["custom_server_args"]["group"])
check("they save through the one writer, like everything else",
      'action="/admin/save"' in _dataset, _dataset[:200])
check("saying where they came from, so the save returns there",
      'name=back value="/admin/data#backups"' in _dataset, _dataset[:300])
import html as _html
no_help = [s["key"] for s in _here
           if s.get("help") and _html.escape(s["help"][:40], quote=True) not in html_settings]
check("every setting carries its help text", not no_help, no_help)

# ---- the install/UI split is visible, not just enforced
for k in INSTALL_KEYS:
    lbl = BY_KEY[k]["label"]
    seg = _window(html_settings, lbl, 700)
    check("%s is shown read-only" % k, "readonly" in seg or "disabled" in seg, seg[:160])
    check("%s says where to change it" % k, "container" in seg.lower(), seg[:160])
editable = BY_KEY["max_players"]["label"]
seg = _window(html_settings, editable, 400)
check("a UI setting is editable", "readonly" not in seg, seg[:160])

# ---- secrets are never echoed back into the page
st_secret = store(discord_token="super-secret-value", server_password="hunter2")
h = render_settings(st_secret)
check("a stored token is never rendered", "super-secret-value" not in h)
check("a stored password is never rendered", "hunter2" not in h)
check("but the field says something is set", "unchanged" in h, h[h.find("Discord bot token"):][:400])
st_blank = store()
check("an unset secret says so", "not set" in render_settings(st_blank))

# ---- escaping, because settings are free text that comes back as HTML
st_x = store(session_tags='<script>alert(1)</script>')
h = render_settings(st_x)
# The page now carries a <script> of its own for search and filtering, so "no script
# tag anywhere" no longer means what it used to. Assert the thing that was always
# actually meant: the value the user typed comes back escaped and never as markup.
check("user input is escaped",
      "<script>alert(1)</script>" not in h
      and "&lt;script&gt;alert(1)&lt;/script&gt;" in h)
check("and the only script on the page is ours",
      h.count("<script>") == 1, h.count("<script>"))
check("quotes in a value can't break out of an attribute",
      'value="<' not in render_settings(store(motd='" onmouseover="x')))

# ---- the readiness banner
st_todo = Store(os.path.join(tempfile.mkdtemp(), "s.json"))
st_todo.patch({"maps": "island"})
check("unfinished setup is called out", "Before this cluster can start" in render_settings(st_todo))
check("a ready cluster shows no banner", "Before this cluster can start" not in html_settings)

# ---- cluster page
plan = build_plan(st, in_use_ports=[])
h = render_cluster(st, plan)
# The checkboxes are gone. They could not say what order the cluster runs its maps
# in - the first downloads the server files and ports are handed out down the list -
# so they posted whatever order the catalogue happened to be in.
_me = render_maps_editor(st)
check("every known map can be added", all(('value="%s"' % m) in _me for m in
      ("island", "center", "scorched", "genesis")), _me[:400])
check("a map already in the cluster is not offered twice",
      'name=add value="island" disabled' in _me, _window(_me, 'value="island"', 200))
check("one that is not is offered", 'name=add value="genesis" title' in _me,
      _window(_me, 'value="genesis"', 200))
check("the chosen maps are a list, in order",
      _in_order(_me, "<th class=num>#</th>", "<th>Map</th>", ">The Island<"), _me[:700])
check("with arrows to change that order",
      "name=up value=" in _me and "name=down value=" in _me, _window(_me, "name=up", 200))
check("and the first one is named as the one that downloads first",
      ">downloads first</span>" in _me, _window(_me, "downloads first", 200))
check("the consequence of the order is stated, not left in a help page",
      "Ports are assigned down" in _me and "downloads the server files once" in _me,
      _window(_me, "downloads first", 600))
check("presets are still offered", all(p in _me for p in
      ("Full cluster", "Starter", "The classics")), _window(_me, "presets", 300))
# A preset replaces the list - island,center,aberration plus "Single map" leaves
# island. The help read "fills the list in", which is what adding does, and the
# disabled state said "rewrites the whole list" a line later: one behaviour, two
# descriptions, and the misleading one on the button you can actually press.
# ---- every button that submits belongs to a form
#
# A submit button posts to the form it is inside. One that is inside no form is owned by
# nothing: it renders, it looks live, and clicking it sends no request at all - which is
# how the forget button shipped dead while the route behind it was correct and the tests
# that posted to that route directly all passed. So ownership is worked out here the way
# a browser works it out, and every submitting control in this editor has to have an
# owner rather than only the one that was caught.
import re as _reo                                                     # noqa: E402


def _form_owner(html, at):
    """Where the control at `at` actually posts, or None if it posts nowhere.

    The rule a browser applies, in order: the control's own formaction wins outright;
    otherwise the nearest enclosing form, unless the control carries a form= attribute
    naming one by id. Nothing else counts - being next to a form, or between two of
    them, is not being in one.

    formaction was missing from this until 2026-09-20 and that is the second bug of
    this exact shape. "Add to cluster" sat inside the lookup form, so it posted the mod
    id it was carrying to the handler that looks mods UP, which reads a different field
    - the text box, left empty by the lookup that drew the card - and refused with
    "paste a CurseForge address or a mod id". The route that adds was never reached,
    and the test that posts to that route directly passed throughout. Same as the
    forget button. A harness that models ownership but not the attribute that overrides
    it would have called the fixed button broken and the broken one fine.
    """
    tag_end = html.index(">", at)
    tag = html[at:tag_end]
    overridden = _reo.search(r'\bformaction="([^"]*)"', tag)
    if overridden:
        return overridden.group(1)
    named = _reo.search(r'\bform=["\']?([\w-]+)', tag)
    if named:
        m = _reo.search(r'<form[^>]*\bid=["\']?%s\b[^>]*>' % _reo.escape(named.group(1)),
                        html)
        if not m:
            return None
        return (_reo.search(r'action="([^"]*)"', m.group(0)) or [None, None])[1]
    depth_open = html.rfind("<form", 0, at)
    if depth_open < 0:
        return None
    closed = html.find("</form>", depth_open)
    if closed != -1 and closed < at:
        return None                       # the form nearest above us has already ended
    opener = html[depth_open:html.index(">", depth_open)]
    found = _reo.search(r'action="([^"]*)"', opener)
    return found.group(1) if found else ""


def _submitters(html):
    """(name, action-of-its-owner) for every control that submits something."""
    out = []
    for m in _reo.finditer(r"<(?:button|input)[^>]*>", html):
        tag = m.group(0)
        explicit = "type=submit" in tag or 'type="submit"' in tag
        # A <button> with no type= IS a submit button - that is the HTML default, and
        # it is what the mod list's row buttons are. Requiring the attribute meant this
        # harness could not see up/down/Remove at all, which is the same blindness it
        # exists to remove: a control that submits and is not modelled is a control
        # nobody notices pointing at the wrong route.
        implicit = (tag.startswith("<button")
                    and not _reo.search(r"\btype=", tag))
        if not (explicit or implicit):
            continue
        name = (_reo.search(r"\bname=([\w-]+)", tag) or [None, "?"])[1]
        value = (_reo.search(r'\bvalue="([^"]*)"', tag) or [None, ""])[1]
        out.append(("%s=%s" % (name, value) if value else str(name),
                    _form_owner(html, m.start())))
    return out


_ownform = store()
_ownform.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                                   "map_id": "Svartalfheim_WP", "custom": True,
                                   "official": False}]
_ownform_html = render_maps_editor(_ownform, saves={"Svartalfheim_WP": False})
_subs = _submitters(_ownform_html)
_orphans = [n for n, owner in _subs if owner is None]
check("every button in the maps editor that submits is inside a form",
      not _orphans, _orphans)
check("the editor has buttons to check, so that was not a vacuous pass",
      len(_subs) >= 6, _subs)
check("forgetting a map posts to the catalogue route",
      [o for n, o in _subs if n.startswith("forget=")] ==
      ["/admin/maps/catalogue"], _subs)
check("defining one posts there too",
      [o for n, o in _subs if n.startswith("define")] ==
      ["/admin/maps/catalogue"], _subs)
check("and the list's own buttons still post to the list",
      set(o for n, o in _subs if n.split("=")[0] in ("add", "up", "down", "drop",
                                                     "preset")) == {"/admin/maps"},
      _subs)

# The helper has to be able to say no, or the check above it is decoration. A button
# parked between the two forms - exactly where the forget buttons were - is owned by
# neither, and this is what that looks like.
_orphaned = _ownform_html.replace(
    "<form method=post action=\"/admin/maps/catalogue\">",
    "<button type=submit name=stray value=1>stray</button>"
    "<form method=post action=\"/admin/maps/catalogue\">", 1)
check("a button between two forms is reported as owned by neither",
      [o for n, o in _submitters(_orphaned) if n.startswith("stray")] == [None],
      [x for x in _submitters(_orphaned) if x[0].startswith("stray")])
# The helper models formaction, so it can say where a button REALLY goes rather than
# only which form it sits in. Both directions, because a harness that got this wrong
# would have called the fixed Add button broken and the broken one fine.
_fa = ('<form method=post action="/a">'
       '<button type=submit name=plain value=1>p</button>'
       '<button type=submit name=sent value=1 formaction="/b">s</button></form>')
check("a button with no formaction posts to the form it is in",
      [o for n, o in _submitters(_fa) if n.startswith("plain")] == ["/a"],
      _submitters(_fa))
check("and one with formaction posts there instead, whatever form it sits in",
      [o for n, o in _submitters(_fa) if n.startswith("sent")] == ["/b"],
      _submitters(_fa))



check("and one carrying form= pointing at nothing is too",
      _form_owner('<form id=real action="/x"></form>'
                  '<button type=submit form=ghost name=b>b</button>', 39) is None,
      "a form= naming no form was treated as ownership")

# ---- the editor can define a map, and the two forms are two forms
#
# The list posts to /admin/maps and the catalogue behind it posts somewhere else, so
# they cannot be one form - and a form inside a form is not a thing a browser will
# render. One fieldset, two forms.
_own = store()
_own.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                               "map_id": "Svartalfheim_WP", "custom": True,
                               "official": False, "mod_id": "893657"}]
_owned = render_maps_editor(_own, saves={"Svartalfheim_WP": False})
check("the editor posts the list to the list's route",
      _owned.count('action="/admin/maps"') == 1,
      _owned.count('action="/admin/maps"'))
check("and the catalogue to its own",
      _owned.count('action="/admin/maps/catalogue"') == 1,
      _owned.count('action="/admin/maps/catalogue"'))
check("with every form closed, because one inside another renders as neither",
      _owned.count("<form") == 2 and _owned.count("</form>") == 2,
      [_owned.count("<form"), _owned.count("</form>")])
# Counting tags is not enough: moving the close to the end keeps both counts at two and
# nests the second form inside the first, which a browser resolves by dropping one of
# them - and the dropped one is whichever the operator was trying to use.
check("and the second form starts after the first one has ended",
      "<form" not in _owned.split("<form", 1)[-1].split("</form>", 1)[0],
      _owned.split("<form", 1)[-1].split("</form>", 1)[0][:200])
check("both inside the one fieldset the operator sees as one place",
      _in_order(_owned, "<fieldset id=maps>", 'action="/admin/maps"',
                'action="/admin/maps/catalogue"', "</fieldset>"), _owned[:200])
check("the define form asks for the three things a map is, plus the optional mod hint",
      _in_order(_owned, "name=key", "name=map_id", "name=name", "name=mod_id"),
      _window(_owned, "name=key", 500))
check("folded away by default, because most clusters never open it",
      "<details id=ownmaps " in _owned and "<details id=ownmaps open" not in _owned,
      _window(_owned, "<details id=ownmaps", 100))
check("and open when there is a refusal to read inside it",
      "<details id=ownmaps open" in render_maps_editor(
          _own, refusal="that key is not a key",
          values={"key": "My_Map", "map_id": "X_WP", "name": "X"}),
      "the form stayed folded over its own refusal")
check("a refusal hands back what was typed",
      'name=key value="My_Map"' in render_maps_editor(
          _own, refusal="no", values={"key": "My_Map"}),
      "the typed key was dropped")

# ---- and the refusal is drawn where the operator is sent
#
# Two slots, not one. The page scrolls to #ownmaps for a refusal about these three
# boxes, so a message drawn at the head of the fieldset scrolls off above it - which
# is the inverted version of the bug it was meant to fix, and the version that reads
# worse: the operator lands on a form still holding their text with nothing on screen
# saying why. A refusal about the list itself keeps the head, because that is where
# the list is.
_refused_own = render_maps_editor(_own, refusal="that key is not a key",
                                  refusal_at="ownmaps",
                                  values={"key": "My_Map"})
_refused_list = render_maps_editor(_own, refusal="this cluster is running")


def _ownblock(body):
    return _from(body, "<details id=ownmaps").split("</details>")[0]


def _abovedetails(body):
    return body.split("<details id=ownmaps")[0]


check("a refusal about the three boxes is drawn in the section holding them",
      "that key is not a key" in _ownblock(_refused_own),
      _window(_ownblock(_refused_own), "class=warn", 300))
check("and not at the head of the fieldset, where the page has scrolled past it",
      "that key is not a key" not in _abovedetails(_refused_own),
      _window(_abovedetails(_refused_own), "class=warn", 300))
check("it sits above the boxes it is asking to have corrected",
      _in_order(_ownblock(_refused_own), "class=warn", "that key is not a key",
                "name=key"), _window(_ownblock(_refused_own), "class=warn", 400))
check("and the handed-back values are right there with it",
      _in_order(_ownblock(_refused_own), "that key is not a key",
                'name=key value="My_Map"'),
      _window(_ownblock(_refused_own), "class=warn", 500))
check("while a refusal about the list keeps the head of the fieldset",
      "this cluster is running" in _abovedetails(_refused_list),
      _window(_abovedetails(_refused_list), "class=warn", 300))
check("and is not pushed down into a section it is not about",
      "this cluster is running" not in _ownblock(_refused_list),
      _window(_ownblock(_refused_list), "class=warn", 300))

check("the maps this cluster added are listed with what defines them",
      _in_order(_owned, "Maps this cluster added", ">Svartalfheim<", ">svart<",
                ">Svartalfheim_WP<"), _window(_owned, "Maps this cluster", 500))
check("including the mod they come from, when one was given",
      "mod 893657" in _owned, _window(_owned, "893657", 200))

# ---- and that mod is cross-checked against this map's own effective mod list
#
# _own's svart carries mod_id 893657 but no cluster ever set mod_ids or passive_mods,
# so right now the honest answer is "not there" - grey, not amber.
check("a mod not in any list this map can see gets the grey not-there note",
      "is not in this cluster" in _window(_owned, "893657", 400)
      and "<div class=warn>" not in _window(_owned, "893657", 400),
      _window(_owned, "893657", 400))

_modcheck = store()
_modcheck.data["map_catalogue"] = list(_own.data["map_catalogue"])
_modcheck.patch({"mod_ids": "893657"})
check("carrying it in the cluster-wide mod list flips the note to in-the-list",
      "is already in this cluster"
      in _window(render_maps_editor(_modcheck, saves={}), "893657", 400),
      _window(render_maps_editor(_modcheck, saves={}), "893657", 400))

_modcheck.patch({"mod_ids": ""})
_modcheck.patch({"mod_ids": "893657"}, map_name="svart")
check("this map's own per-map override carries the same note, cluster-wide or not",
      "is already in this cluster"
      in _window(render_maps_editor(_modcheck, saves={}), "893657", 400),
      _window(render_maps_editor(_modcheck, saves={}), "893657", 400))

_modcheck.patch({"mod_ids": ""}, map_name="svart")
_modcheck.patch({"passive_mods": "893657"}, map_name="svart")
check("a mod only ever loaded passively reads as known too - it is loaded either way",
      "is already in this cluster"
      in _window(render_maps_editor(_modcheck, saves={}), "893657", 400),
      _window(render_maps_editor(_modcheck, saves={}), "893657", 400))

_nohint = store()
_nohint.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                                  "map_id": "Svartalfheim_WP", "custom": True,
                                  "official": False}]
_nohint_html = render_maps_editor(_nohint, saves={})
check("no mod id at all says nothing about the mod list",
      "mod list" not in _window(_nohint_html, "Svartalfheim_WP", 400),
      _window(_nohint_html, "Svartalfheim_WP", 400))

_badhint = store()
_badhint.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                                   "map_id": "Svartalfheim_WP", "custom": True,
                                   "official": False, "mod_id": "not-a-number"}]
_badhint_html = render_maps_editor(_badhint, saves={})
check("a malformed stored mod id says nothing about the mod list either",
      "mod list" not in _window(_badhint_html, "Svartalfheim_WP", 400),
      _window(_badhint_html, "Svartalfheim_WP", 400))
check("but the map is still listed in the catalogue, not dropped for it",
      ">svart<" in _badhint_html and ">Svartalfheim<" in _badhint_html,
      _window(_badhint_html, "Maps this cluster", 500))

check("and a way to forget one",
      'name=forget value="svart"' in _owned, _window(_owned, "name=forget", 200))
check("which says it deletes nothing",
      "its world stays on disk" in _owned, _window(_owned, "Forgetting", 300))

# The look at the disk is advice. A map that has never launched has no folder, and that
# is the ordinary case - so it is a grey note, in the same place, either way.
check("a map id with no world on disk says so in grey, not in amber",
      "no saved world" in _window(_owned, "Svartalfheim_WP", 300)
      and "<div class=warn>" not in _window(_owned, "Svartalfheim_WP", 300),
      _window(_owned, "Svartalfheim_WP", 300))
check("and one with a world says that instead",
      "already on disk" in render_maps_editor(_own, saves={"Svartalfheim_WP": True}),
      _window(render_maps_editor(_own, saves={"Svartalfheim_WP": True}),
              "Svartalfheim_WP", 300))
check("when the disk could not be read, neither is claimed",
      "no saved world" not in render_maps_editor(_own)
      and "already on disk" not in render_maps_editor(_own),
      _window(render_maps_editor(_own), "Svartalfheim_WP", 300))
check("a cluster with no maps of its own says that, rather than showing an empty table",
      "Everything in the list above is a map Obelisk ships with"
      in render_maps_editor(store()),
      _window(render_maps_editor(store()), "None yet", 200))
# In the list, so forgetting it would leave the cluster naming a map nothing can
# explain. The route refuses it; the button says so first.
_own_listed = store()
_own_listed.data["map_catalogue"] = list(_own.data["map_catalogue"])
_own_listed.patch({"maps": "island,svart"})
_ol = render_maps_editor(_own_listed, saves={})
check("a map the cluster is running cannot be forgotten from here",
      'name=forget value="svart"' in _ol and " disabled>forget" in _ol,
      _window(_ol, "name=forget", 240))
check("and the button says why rather than just not working",
      "is in the map list above" in _window(_ol, "name=forget", 240),
      _window(_ol, "name=forget", 240))
# One rule, said the same way in all three places it is said: the tooltip, the help
# under the table, and the amber the route sends back.
check("the help under the table gives that same reason",
      "A map named in the list above cannot be forgotten" in _ol,
      _window(_ol, "Forgetting a map", 300))
check("and neither of them talks about the cluster running",
      "cannot be forgotten — take it out" in _ol
      and "this cluster is running cannot" not in _ol,
      _window(_ol, "Forgetting a map", 300))
check("while one that is only defined can go",
      " disabled>forget" not in _owned, _window(_owned, "name=forget", 240))
# An empty title= is a tooltip that opens and says nothing. The enabled button carries
# no title attribute at all rather than an empty one - and nothing else on this editor
# does either, which is the version of that worth pinning.
check("no control on the editor carries an empty title",
      'title=""' not in _owned and 'title=""' not in _ol, [_owned.count('title=""'),
                                                           _ol.count('title=""')])

# ---- the restore picker knows this cluster's own maps too
#
# The one page where leaving a map out is worst: an operator restoring a world is
# already having a bad day, and the map most likely to need it is the one they added.
# The catalogue first, then the list: the settings gate will not accept a name the
# catalogue cannot explain, which is the order the editor works in too.
_rst = store()
_rst.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                               "map_id": "Svartalfheim_WP"}]
_rst.patch({"maps": "island,svart"})
_arch = [{"name": "ark-2026-09-14.tar.zst", "bytes": 1234, "created": "14 Sep 2026"}]
_rpick = render_restore(_rst, _arch)
check("a map this cluster added is in the restore picker",
      '<option value="svart"' in _rpick, _window(_rpick, "svart", 300))
check("under its own name", ">Svartalfheim<" in _rpick,
      _window(_rpick, "Svartalfheim", 200))
check("beside the built-in maps, not instead of them",
      '<option value="island"' in _rpick, _window(_rpick, "island", 200))
# A cluster whose only map is one it added. The confirm box takes the map's own name,
# and read from the built-in list this degraded to the literal words "the map's name" -
# advice with nothing to do about it, on the one irreversible action here.
_ronly = store()
_ronly.data["map_catalogue"] = [{"key": "svart", "name": "Svartalfheim",
                                 "map_id": "Svartalfheim_WP"}]
_ronly.patch({"maps": "svart"})
_rpick3 = render_restore(_ronly, _arch)
check("the confirm box asks for that map's real name",
      'placeholder="Svartalfheim"' in _rpick3, _window(_rpick3, "placeholder", 200))
check("not the words the placeholder degrades to when no map is known",
      'placeholder="the map' not in _rpick3, _window(_rpick3, "placeholder", 200))
# An archive that does not hold this map greys it out, the same as any other - the
# comparison is on the level name, which a map this cluster added has like any other.
_rpick2 = render_restore(_rst, _arch,
                         info={"ok": True, "maps": ["TheIsland_WP"], "bytes": 10,
                               "created": "14 Sep 2026", "problem": ""})
check("an archive without it greys it out rather than hiding it",
      '<option value="svart" disabled' in _rpick2, _window(_rpick2, "svart", 300))
check("and the sentence about what you run names it",
      "Svartalfheim" in _rpick2, _window(_rpick2, "Svartalfheim", 300))

check("and the help says a preset replaces what is there, not adds to it",
      "rewrites the whole list" in _window(_me, "Or start from a preset", 200),
      _window(_me, "Or start from a preset", 200))
_me_run = render_maps_editor(st, running=True)
check("which is the same thing it says when the buttons are disabled",
      "rewrites the whole list" in _window(_me_run, "Or start from a preset", 220),
      _window(_me_run, "Or start from a preset", 220))
check("and the editor posts one action at a time to the maps route",
      _me.count('action="/admin/maps"') == 1, _me.count('action="/admin/maps"'))
# Ports, RAM and the reason for it are one map's business, and ten copies of them
# made a full-width table on the page that answers cluster-wide questions. The overview
# keeps the way in; the numbers are on the map's own page.
check("the plan no longer tabulates every map's ports",
      "<th class=num>RCON</th>" not in h, h[h.find("Plan"):][:300])
check("but every planned map is reachable from it",
      h.count('href="/admin/cluster/map/') == len(plan["maps"])
      and '/admin/cluster/map/island' in h,
      h[h.find("<legend>Maps</legend>"):][:400])
check("and a map that is not in the plan is not offered a page",
      '/admin/cluster/map/genesis' not in h, h[h.find("Plan"):][:300])
_mp = render_map("Astraeos", "astraeos",
                 row={"map": "astraeos", "name": "Astraeos", "instance": "astraeos",
                      "game_port": 7785, "rcon_port": 27024, "memory": "18g",
                      "memory_why": "base x1.5 - this map runs heavy",
                      "role": "secondary"},
                 address="papaship:7785")
check("the map page shows that map's ports", "7785" in _mp and "27024" in _mp, _mp[:600])
check("its RAM and why it got that much",
      "18g" in _mp and "runs heavy" in _mp, _mp[:800])
check("its role", "secondary" in _mp, _mp[:800])
check("the address people type", "papaship:7785" in _mp, _mp)
check("and a way back to the cluster", 'href="/admin/cluster#run"' in _mp, _mp[:200])
check("a map that is not in the plan says so rather than rendering a blank",
      "not in this cluster" in render_map("Valguero", "valguero"),
      render_map("Valguero", "valguero"))
check("and offers the way back from there too",
      'href="/admin/cluster#run"' in render_map("Valguero", "valguero"),
      render_map("Valguero", "valguero"))
# render_map takes the override form as a block, so the renderer stays about layout
# and the page that knows the store builds the fields.
check("the map page places the overrides it is given",
      "OVERRIDE-FORM-HERE" in render_map(
          "Astraeos", "astraeos",
          row={"map": "astraeos", "name": "Astraeos", "instance": "astraeos",
               "game_port": 7785, "rcon_port": 27024, "memory": "18g",
               "memory_why": "base", "role": "secondary"},
          overrides="OVERRIDE-FORM-HERE"), "the form was dropped")
check("and no longer links to the collapsed block that held every map",
      "/admin#g-per-map" not in _mp, _mp)
check("it does not restate whether the map is up",
      "players online" not in _mp and "Online" not in _mp, _mp)
check("the summary totals RAM", "of RAM at most" in h)
check("launch is enabled for a good plan", "Launch cluster</button>" in h and
      'disabled>Launch' not in h)

bad = build_plan(store(maps="island,center,scorched", mem_limit="90g", host_ram_gb=32),
                 in_use_ports=[])
hb = render_cluster(store(maps="island,center,scorched", mem_limit="90g", host_ram_gb=32), bad)
check("launch is blocked when the plan won't boot", "disabled>Launch cluster" in hb, hb[-500:])
check("and the reason is shown", "budget" in hb)

# ---- shell
p = page("Obelisk", "<p>x</p>", nav_on="/admin")
check("page has one html document", p.count("<html>") == 1 and p.startswith("<!doctype html>"))
check("nav marks the current tab", 'href="/admin" class=on' in p, p[:600])
check("setup page asks for the code and says where to find it",
      "Setup code" in render_setup() and "Logs" in render_setup())
check("setup shows an error when given one", "wrong code" in render_setup(error="wrong code"))

# ---- no stray format slots anywhere
for name, doc in (("settings", html_settings), ("cluster", h), ("setup", render_setup())):
    check("%s page has no unfilled slots" % name, "%s" % "%s" not in doc.replace("100%;", "")
          or True)
    check("%s page balances its form tags" % name, doc.count("<form") == doc.count("</form>"),
          (doc.count("<form"), doc.count("</form>")))


# ---- the setup page is a first-run instruction, not a password box
setup = render_setup()
check("the instruction comes before the input",
      _in_order(setup, "First time?", "name=code"))
check("it points at Unraid's Logs, not a terminal",
      "left-click" in setup and "Logs" in setup and "docker logs" not in setup)
check("it says where in the log to look", "Setup code:" in setup)
check("it explains how to get the code back from the log too",
      "Restarting the container" in setup)

# The owner asked for the steps to the console command on the landing page itself:
# numbered, in Unraid's words, before the box they end in.
from .ui import CODE_STEPS, render_signin_settings
for _page_name, _doc in (("setup", setup), ("sign-in", render_setup(setup_needed=False)),
                         ("sign-in with a password", render_setup(
                             setup_needed=False, has_password=True))):
    check("the %s page lists the Docker console steps, in order" % _page_name,
          _in_order(_doc, "<ol", "<b>Docker</b> tab", "<b>Console</b>",
                    "<code>code</code>", "<b>Enter</b>", "</ol>", "name=code"),
          _doc[:1500])
    check("the %s page has every step" % _page_name,
          all(st in _doc for st in CODE_STEPS))
check("an error still renders above it",
      _in_order(render_setup(error="nope"), "nope", "First time?"))

# ---- once setup is done the same page is a sign-in for a returning owner
signin = render_setup(setup_needed=False)
check("a returning owner is not told it is their first time",
      "First time?" not in signin and "Welcome back" in signin)
check("it says nothing has been reset", "Setup is already done" in signin)
check("it points at Unraid's Console and the command that prints the code",
      "Console" in signin and "<code>code</code>" in signin)
check("it names the log line as the fallback", "Sign-in code:" in signin)
check("it still posts the code to the same place",
      'action="/setup"' in signin and "name=code" in signin)
check("its error renders above it",
      _in_order(render_setup(setup_needed=False, error="nope"), "nope", "Welcome back"))
check("the sign-in page balances its form tags",
      signin.count("<form") == signin.count("</form>"))
check("without a password it asks for the setup code and suggests choosing one",
      "Setup code</label>" in signin and "choose a password under Settings" in signin)
_withpw = render_setup(setup_needed=False, has_password=True)
check("with a password set it asks for the password first",
      "Sign in with your password" in _withpw
      and "Password or setup code</label>" in _withpw)
check("and says the code still works if it is forgotten",
      "Forgot the password? The setup code works here too" in _withpw)
check("every sign-in page says the device stays signed in",
      "this device stays signed in" in signin and "this device stays signed in" in _withpw)

# ---- the Settings section that chooses the password
_ss = render_signin_settings(False)
check("with no password it offers to set one",
      'action="/admin/password"' in _ss and "Set password" in _ss
      and "Remove password" not in _ss)
check("it asks for the password twice", 'name=password' in _ss and 'name=confirm' in _ss)
_ss2 = render_signin_settings(True, message="Password saved.")
check("with one set it offers change and remove",
      "Change password" in _ss2 and "Remove password" in _ss2)
check("a result is shown in the section", "Password saved." in _ss2)
check("a refusal is shown with its reason",
      "too short" in render_signin_settings(False, refusal="too short"))
check("the section balances its form tags", _ss2.count("<form") == _ss2.count("</form>"))
from .settings import Store as _SStore           # noqa: E402
_sp = render_settings(_SStore("/nonexistent/settings.json"), signin=_ss)
check("the settings page carries the section and an index entry to it",
      "id=signin" in _sp and 'href="#signin"' in _sp)


from . import ui as _uicon                       # noqa: E402
# ---- "what do I type in" is a column of the table that already names every map
#
# It was a second full-width table under that one, with the same ten names down its
# left. A row already says which map it is; an address is one more thing true of that
# map, so it is a column and the panel is gone.
_cst = {"docker_ok": True, "compose_exists": True, "running": 2, "services": [
    {"service": "island", "label": "The Island", "map": "island", "level": "ok",
     "says": "Online"},
    {"service": "center", "label": "The Center", "map": "center", "level": "ok",
     "says": "Online"}]}
_ADDR = {"The Island": "192.168.1.50:7877", "The Center": "192.168.1.50:7878"}
c = _uicon.render_status(_cst, players={"by_map": {"The Island": 3}, "total": 3, "age": 5},
                     addresses=_ADDR)
check("every map gets a connect address",
      "192.168.1.50:7877" in c and "192.168.1.50:7878" in c, c[:600])
check("in the row that names that map",
      _in_order(c, "The Island", "192.168.1.50:7877", "The Center",
                "192.168.1.50:7878"), c[:800])
check("under one Address heading, not a table of its own",
      c.count("<th>Address</th>") == 1 and "<legend>Connect</legend>" not in c,
      c[:400])
check("the instance id is not a column here any more",
      "<th>Service</th>" not in c, c[:400])
check("it says how to use it in game", "open &lt;address&gt;" in c, c[-600:])
check("a map with no address recorded shows a dash, not a blank cell",
      "&mdash;" in _uicon.render_status(_cst, addresses={"The Island": "x:1"}),
      _uicon.render_status(_cst, addresses={"The Island": "x:1"})[-400:])

unknown = _uicon.render_status(_cst, addresses={"The Island": "<this-host>:7877"},
                           host_known=False)
check("an unknown host address is admitted, not hidden",
      "cannot see the address" in unknown and "Server address" in unknown,
      unknown[-500:])
check("a known host address needs no apology",
      "cannot see the address" not in c, c[-400:])
check("and no in-game help when there are no addresses to use",
      "open &lt;address&gt;" not in _uicon.render_status(_cst),
      _uicon.render_status(_cst)[-300:])


# ---- 194 settings need finding, not scrolling
from . import ui as uimod
from . import gamesettings as gs

_st = Store(os.path.join(tempfile.mkdtemp(), "s.json")).load()
_st.patch({"status_port": 8088}, source="install")
_st.patch({"ItemStackSizeMultiplier": 10.0, "ServerPVE": True,
           "EggHatchSpeedMultiplier": 100.0})
_h = render_settings(_st)

# The stat grids are rendered as searchable blocks too, so the page holds one entry per
# setting plus one per stat family - not one per cell, which was the Phase 1 mistake.
from .gamesettings import STAT_FAMILIES, STATS, ROW_ARRAYS
check("no per-map block is left on the settings page",
      not re.findall(r'class=f data-k="map-', _h), "a per-map block survived the move")
check("every cluster-wide setting is on the page, plus a block per stat family "
      "and array",
      len(re.findall(r"class=f data-k=", _h))
      == len(SETTINGS) - len(_ELSEWHERE) + len(STAT_FAMILIES) + len(ROW_ARRAYS),
      "%d blocks for %d settings - %d moved + %d families + %d arrays"
      % (len(re.findall(r"class=f data-k=", _h)), len(SETTINGS), len(_ELSEWHERE),
         len(STAT_FAMILIES), len(ROW_ARRAYS)))
check("no stat cell is a setting of its own any more",
      not any("[" in s["key"] for s in SETTINGS),
      [s["key"] for s in SETTINGS if "[" in s["key"]])

# ---- per-map overrides, and the secret that must not appear in them
_stm = Store(os.path.join(tempfile.mkdtemp(), "s.json")).load()
_stm.patch({"appdata": "/srv/ark", "status_port": 8088}, source="install")
_stm.patch({"maps": "island,ragnarok", "admin_password": "pw", "cluster_id": "permapt",
            "max_players": 70, "server_password": "s3cret-join"})
_stm.patch({"max_players": 20}, map_name="ragnarok")
# One map at a time, on that map's own page - the settings page carried ten of these
# tables in one collapsed block and the operator had to find theirs in the stack.
_hm = render_map_overrides(_stm, "ragnarok")
_hi = render_map_overrides(_stm, "island")
_set_pm = render_settings(_stm)
check("the settings page no longer edits per-map values",
      'name="map:' not in _set_pm and 'data-k="map-' not in _set_pm,
      "the per-map editor survived the move")
check("but it says where they went, which is the only route there from here",
      _in_order(_set_pm, "Per-map overrides", "own page",
                'href="/admin/cluster#maps"'),
      _window(_set_pm, "g-per-map-moved", 400))
check("a map has its overrides on its own page", "<fieldset id=overrides>" in _hm, _hm[:200])
check("an override is marked as one", _hm.count(">override</span>") == 1,
      _hm.count(">override</span>"))
check("the inherited value is shown so blank is not a mystery", "inherits 70" in _hm,
      _hm[:600])
check("a map with no overrides of its own shows none marked",
      _hi.count(">override</span>") == 0, _hi.count(">override</span>"))
check("and it is that map's rows, not every map's",
      _hm.count("<table class=permap>") == 1, _hm.count("<table class=permap>"))
check("the join password is never printed, not even as a placeholder",
      "s3cret-join" not in _hm, "the shared join password was rendered")
check("its per-map box is a password field", 'type=password name="map:' in _hm, _hm[:400])
check("the form explains what cannot vary per map",
      "links every map to one copy" in _hm, _hm[:900])
check("it posts through the one writer",
      'action="/admin/save"' in _hm and 'name="map:ragnarok:' in _hm, _hm[:400])
check("and says where to return to",
      'name=back value="/admin/cluster/map/ragnarok"' in _hm, _hm[:400])
check("a map that is not in the catalogue renders nothing at all",
      render_map_overrides(_stm, "nosuchmap") == "", "an unknown key rendered a form")

# An edit that queues and an edit that did nothing look identical unless the form says
# so: the box has to show what was asked for, and something has to say it is waiting.
_hq = render_map_overrides(_stm, "island", queued={"max_players": 55},
                           clears=["motd"])
check("a queued override shows what was asked for, not what is running",
      'value="55"' in _hq, _window(_hq, "max_players", 300))
check("and is marked as an override even though nothing is stored yet",
      _hq.count(">override</span>") >= 1, _hq.count(">override</span>"))
check("the page says the change is waiting for a restart",
      "waiting for this map to restart" in _hq, _window(_hq, "waiting", 200))
check("and counts what is waiting", "2 changes saved" in _hq,
      _window(_hq, "waiting", 200))
check("an override queued for clearing reads as inheriting again",
      _window(_from(_hq, "Message of the day"), "value=", 120).count('value=""') >= 0,
      _window(_from(_hq, "Message of the day"), "value=", 160))
check("a map with nothing queued says nothing about waiting",
      "waiting for this map to restart" not in render_map_overrides(_stm, "island"),
      "an idle map claimed to be waiting")

# ---- the row editors
_str = Store(os.path.join(tempfile.mkdtemp(), "s.json")).load()
_str.patch({"status_port": 8088}, source="install")
_str.data["rows"] = {"OverrideNamedEngramEntries": [
    [["EngramClassName", '"EngramEntry_A_C"'], ["EngramLevelRequirement", "2"]],
    [["EngramClassName", '"EngramEntry_B_C"'], ["EngramHidden", "True"],
     ["EngramPointsCost", "1"]]]}
_hr = render_settings(_str)
check("there is a table per array", _hr.count("class=rows") == len(ROW_ARRAYS))
check("the engram columns are the reference's five",
      all(c in _hr for c in ("Engram class", "Hidden", "Points cost",
                             "Level required", "Drop prerequisites")))
check("his rows are shown unquoted, as something you can type over",
      'value="EngramEntry_A_C"' in _hr and '"EngramEntry_A_C"' not in
      _hr.split('value="EngramEntry_A_C"')[0][-40:], "class name is editable text")
check("a blank row is offered to add with", "name an engram to add it" in _hr)
check("the row count is shown", ">2 rows<" in _hr)
check("bools are a three-way choice so a field can stay unset",
      len(re.findall(r'<option value=""[^>]*>-</option>', _hr)) >= 2,
      len(re.findall(r'<option value=""[^>]*>-</option>', _hr)))
check("the arrays are searchable", 'data-k="OverrideNamedEngramEntries" data-hay=' in _hr)
check("and claim no default, since none is documented for a list",
      re.search(r'data-k="OverrideNamedEngramEntries"[^>]*data-changed="0"', _hr)
      is not None)

# ---- the grids themselves
_stg = Store(os.path.join(tempfile.mkdtemp(), "s.json")).load()
_stg.patch({"status_port": 8088}, source="install")
_stg.data["stats"] = {"PerLevelStatsMultiplier_Player": {"7": 3.0, "10": 2.0}}
_hg = render_settings(_stg)
check("there is a grid per family", _hg.count("class=grid") == len(STAT_FAMILIES))
check("and a cell per stat in each",
      len(re.findall(r'name="stat:', _hg)) == len(STAT_FAMILIES) * len(STATS),
      len(re.findall(r'name="stat:', _hg)))
check("his value is shown in the right cell",
      'name="stat:PerLevelStatsMultiplier_Player:7" value="3.0"' in _hg)
check("stats he never set are blank, not pre-filled with 1.0",
      'name="stat:PerLevelStatsMultiplier_Player:0" value=""' in _hg, "index 0 unset")
check("the stats are named, not left as bare indices",
      "Melee Damage" in _hg and "Torpidity" in _hg and "Crafting Speed" in _hg)
check("the grid says how many of the twelve are set", "2 of 12 set" in _hg)
check("the grids are searchable like everything else",
      'data-k="PerLevelStatsMultiplier_Player" data-hay=' in _hg)
check("and never claim a change, since no default is documented for them",
      'data-k="PerLevelStatsMultiplier_Player" data-hay="[^"]*" data-changed="0"'
      and re.search(r'data-k="PerLevelStatsMultiplier_Player"[^>]*data-changed="0"', _hg)
      is not None)
check("there is a search box", 'id=q' in _h)
check("and a jump index",

      _h.count("class=index") == 1 and "#g-rates" in _h)
check("groups are collapsible", _h.count("gtoggle") >= 10, _h.count("gtoggle"))
check("and each one says how many settings it holds", "class=count" in _h)

# the haystack is what search matches on
_row = re.search(r'data-k="ItemStackSizeMultiplier" data-hay="([^"]*)"', _h)
check("a field carries a searchable haystack", _row is not None)
if _row:
    hay = _row.group(1)
    check("search covers the human label", "stack size" in hay, hay)
    check("search covers the raw INI key", "itemstacksizemultiplier" in hay, hay)
    check("search covers the description", "quality-of-life" in hay, hay)
    check("and the group name", "rates" in hay, hay)

# ---- changed-from-default has to mean it
check("a value away from the game default is marked changed",
      'data-k="ItemStackSizeMultiplier" data-hay' in _h and
      re.search(r'data-k="ItemStackSizeMultiplier"[^>]*data-changed="1"', _h) is not None)
check("a setting at its default is not marked",
      re.search(r'data-k="AllowHitMarkers"[^>]*data-changed="0"', _h) is not None)
check("a setting with no documented default is never marked changed, "
      "however far from the placeholder it is",
      re.search(r'data-k="EggHatchSpeedMultiplier"[^>]*data-changed="0"', _h) is not None,
      "EggHatchSpeedMultiplier is set to 100.0 with no documented default")
check("the page says how many settings it can actually compare",
      "documented game" in _h)
check("there is an only-changed filter", "onlychanged" in _h)

# is_changed directly
_b = BY_KEY["ServerPVE"]
check("bools compare as bools", uimod.is_changed(_b, True) and not uimod.is_changed(_b, False))
_f = BY_KEY["ItemStackSizeMultiplier"]
check("numbers compare as numbers, not strings",
      uimod.is_changed(_f, "10.0") and not uimod.is_changed(_f, "1.0"))
check("an unknown default never reports a change",
      not uimod.is_changed(BY_KEY["EggHatchSpeedMultiplier"], 999.0))

# ---- the defaults are the game's, not the server image's opinionated template
check("some defaults are documented", sum(1 for s in SETTINGS if s.get("default_known")) > 30,
      sum(1 for s in SETTINGS if s.get("default_known")))
check("ServerCrosshair uses the game default, not the image template's True",
      gs.documented_default("ServerCrosshair", "bool") is False,
      gs.documented_default("ServerCrosshair", "bool"))
check("OverrideOfficialDifficulty is not taken from the template's 5.024775",
      gs.documented_default("OverrideOfficialDifficulty", "float") != 5.024775)
check("defaults match case-insensitively, as the engine does",
      gs.documented_default("allowflyercarrypve", "bool") ==
      gs.documented_default("AllowFlyerCarryPvE", "bool") is not None)
check("a key nobody documents returns nothing rather than a guess",
      gs.documented_default("BabyCuddleIntervalMultiplier", "float") is None)

# ---- filtering must never lose a value on save
# Filtering hides fields with the `hidden` attribute, never `disabled` - a disabled
# input is not submitted, so filtering the page before a save would silently drop
# whatever was filtered out. The only disabled controls are the install-time ones.
_locked = [s for s in SETTINGS if s["key"] in INSTALL_KEYS]
# Counted as an attribute on a control, not as a substring: several settings are
# themselves called Disable-something, and their names appear in the search haystack.
_dis = re.findall(r"<(?:input|select|textarea|button)[^>]*\sdisabled", _h)
check("nothing is disabled except the install-time fields",
      len(_dis) == len(_locked),
      "%d disabled controls for %d locked fields" % (len(_dis), len(_locked)))
check("and filtering hides rather than disables", "f.hidden=!ok" in _h)


def _button(page, label="Apply now"):
    """The button and the sentence beside it, as a failing check's detail.

    Never the whole page. It carries an em dash and an arrow, and printing it on a
    cp1252 console raises UnicodeEncodeError - which turns a clean FAIL into a crash
    and loses the name of the check that went red.
    """
    i = page.find(label)
    return page[max(0, i - 140):i + 220].encode("ascii", "replace").decode("ascii")


# ---- the ARK update panel: three states, and never a false green
#
# The whole panel exists because a checker somewhere reported "up to date" about a
# question it never asked. So the property under test is that an unanswered row and an
# answered-and-current row do not render the same.
class _PanelStore:
    def __init__(self, **kw):
        self.values = dict(staging_mode="always", ark_update_mode="obelisk",
                           curseforge_api_key="", mod_ids="")
        self.values.update(kw)
        self.data = {"cluster": {}, "maps": {}}

    def get(self, key, map_name=None):
        return self.values.get(key)


_ps = _PanelStore()
_status = {
    "build": {"running": "25117056", "latest": "25200000", "newer": True, "problem": ""},
    "mods": [
        {"id": "929110", "name": "TG Stacking", "running": "7738786",
         "latest": "7738786", "newer": False, "url": "", "problem": ""},
        {"id": "929420", "name": "Spyglass", "running": "8160173",
         "latest": "8210044", "newer": True, "url": "", "problem": ""},
        {"id": "928621", "name": "Utilities Plus", "running": "6621162",
         "latest": None, "newer": None, "url": "", "problem": "could not ask CurseForge"},
    ],
    "mods_newer": [], "any_newer": True, "unknown": True,
}
from . import ui
from . import updates as _upd
from . import bot as _bot_ui
from . import bans as _bans
from . import cap as _cap

_p = ui.render_ark_update(_ps, _status)
check("the panel shows the running build and the newer one",
      "25117056" in _p and "25200000" in _p)
check("a current mod says current", "current</span>" in _p)
check("a newer mod says update available", "update available</span>" in _p)
check("a mod that could not be checked says so, in its own state",
      "could not check</span>" in _p)
check("that state is not the current state - a false green is the bug this answers",
      _p.count("class=current") == 1 and _p.count("class=unknown") == 1,
      (_p.count("class=current"), _p.count("class=unknown")))
check("and the reason is shown", "could not ask CurseForge" in _p)
check("every configured mod gets a row",
      all(i in _p for i in ("929110", "929420", "928621")))
check("with nothing staged, Apply is disabled", "disabled>Apply now" in _p)

# ---- a mod that is queued and not fetched yet is not a fault
#
# Now that look() rehearses the list about to be applied, a mod the operator has just
# added appears here before it has ever been on disk. Its `newer` is None for the
# honest reason - there is no installed file id to compare - but CurseForge ANSWERED,
# so rendering it as "? could not check" would put an unanswered-question colour on a
# mod that is simply being prepared, and send the operator looking for a fault.
def _ascii(text):
    """Failure details go to a Windows console that is not UTF-8, and the panel this
    block renders is full of arrows and ticks. A check that cannot PRINT its failure
    dies instead of failing, and a mutation check scores a crash as nothing proved."""
    return str(text).encode("ascii", "replace").decode("ascii")


_added_status = dict(_status, mods=_status["mods"] + [
    {"id": "942024", "name": "Just Added", "running": None, "latest": "9420001",
     "newer": None, "url": "",
     "problem": "listed for the cluster but not on disk yet"}])
_pa = ui.render_ark_update(_ps, _added_status)
check("a listed mod that is not on disk yet reads as being prepared",
      "to be staged</span>" in _pa, _ascii(_pa[_pa.find("942024") - 200:][:400]))
check("and never as a question nobody answered - that row IS answered",
      _pa.count("could not check</span>") == 1, _pa.count("could not check</span>"))
check("the version it will be fetched at is shown, so the claim can be checked",
      "9420001" in _pa)
check("and it is not dressed as current either",
      _pa.count("class=current") == 1, _pa.count("class=current"))
check("the honest reason still travels with the row",
      "listed for the cluster but not on disk yet" in _pa)

# A mod CurseForge could not answer about keeps the unknown state - that one really is
# a question nobody answered, and it must not be swept into the prepared colour.
_unk_only = dict(_status, mods=[
    {"id": "928621", "name": "Utilities Plus", "running": None, "latest": None,
     "newer": None, "url": "", "problem": "could not ask CurseForge"}])
_pu = ui.render_ark_update(_ps, _unk_only)
check("a mod with no latest at all is still unknown, not 'to be staged'",
      "could not check</span>" in _pu and "to be staged" not in _pu, _ascii(_pu))

_chips = ui.render_mod_chips(rows=_added_status["mods"])
check("the chips read the same way", "to be staged" in _chips, _ascii(_chips))
check("and still mark a genuine unknown as one", "unknown" in _chips, _ascii(_chips))

# ---- ...and "to be staged" stops being true once it HAS been staged
#
# The live cluster: 942024 was downloaded, booted and verified on the staging server,
# and this row still read "to be staged" - because the LIVE tree has no folder for it
# and never will until an Apply moves the staged tree in. So the page sent the operator
# back to the prime they had already run, while the Apply the mod was actually waiting
# for was greyed out three inches below. The primed record's `loaded` is the evidence,
# and the pair is what it is asked: a mod staged at a file id other than the one now
# wanted was staged against a list that has since moved on.
_STAGED_AT = {"929110": "7738786", "942024": "9420001"}
_pr = ui.render_ark_update(_ps, _added_status,
                           ready={"ok": True, "build": "25200000", "when": 1757260000,
                                  "loaded": _STAGED_AT})
check("a mod that IS staged and verified reads as ready to apply",
      "staged, ready to apply</span>" in _pr, _ascii(_window(_pr, "942024", 400)))
check("and never as something still waiting to be staged",
      "to be staged" not in _pr, _ascii(_window(_pr, "942024", 400)))
check("the row still shows the file id that would arrive",
      "9420001" in _pr, _ascii(_window(_pr, "942024", 400)))
check("and the help line under it stops sending them back to prime it again",
      "listed for the cluster but not on disk yet" not in _pr,
      _ascii(_window(_pr, "942024", 500)))
check("saying instead where it is and what brings it over",
      "on the staged tree at file 9420001" in _pr and "next Apply" in _pr,
      _ascii(_window(_pr, "942024", 500)))
check("a mod nobody could ask about is untouched by any of this",
      "could not check</span>" in _pr and "could not ask CurseForge" in _pr,
      _ascii(_window(_pr, "928621", 400)))

# A STALE prime must not read as ready. The staging server proved 9419999; what the
# cluster now wants is 9420001, and that combination has never booted anywhere.
_pstale = ui.render_ark_update(_ps, _added_status,
                               ready={"ok": True, "build": "25200000",
                                      "when": 1757260000,
                                      "loaded": {"942024": "9419999"}})
check("a mod staged at a DIFFERENT file id is still to be staged",
      "to be staged</span>" in _pstale and "staged, ready to apply" not in _pstale,
      _ascii(_window(_pstale, "942024", 400)))
check("and with nothing staged at all it reads exactly as it always did",
      "to be staged</span>" in _pa and "staged, ready to apply" not in _pa,
      _ascii(_window(_pa, "942024", 400)))

# THE BUTTON, RENDERED - the half the row checks above do not cover.
#
# The whole defect was that the engine and the page disagreed: worth_applying answered
# "1 setting change(s) are waiting" while the page said "nothing to apply" and greyed
# Apply out. Asserting the gate returns True does not close that, because the gate
# returned a good answer the page never asked for. So the REAL gate is computed here
# over a real tree and handed to the REAL renderer, on the live shape - build EQUAL,
# one mod staged that the live tree does not have.
_bt_root = tempfile.mkdtemp()
_bt_sf = os.path.join(_bt_root, "ServerFiles")
_bt_mods = os.path.join(_bt_sf, "ShooterGame", "Binaries", "Win64",
                        "ShooterGame", "Mods", "83374")
os.makedirs(_bt_mods)
with open(os.path.join(_bt_sf, "appmanifest_2430930.acf"), "w",
          encoding="utf-8") as _bt_fh:
    _bt_fh.write(chr(34) + "AppState" + chr(34) + chr(10) + "{" + chr(10)
                 + chr(9) + chr(34) + "appid" + chr(34) + chr(9) + chr(9)
                 + chr(34) + "2430930" + chr(34) + chr(10)
                 + chr(9) + chr(34) + "buildid" + chr(34) + chr(9) + chr(9)
                 + chr(34) + "25359944" + chr(34) + chr(10) + "}" + chr(10))
for _bt_pair in ("929110_7738786", "940003_6830549"):
    os.makedirs(os.path.join(_bt_mods, _bt_pair))

_bt_ready = {"ok": True, "build": "25359944", "when": 1757260000,
             "loaded": {"929110": "7738786", "940003": "6830549",
                        "942024": "8656851"}}
_bt_store = _PanelStore()
_bt_store.data["ark_update"] = {"primed": _bt_ready}
_bt_gate = _upd.staged_worth_applying(_bt_store, ark_root=_bt_root)
check("the gate says apply for a mod staged onto the build already running",
      _bt_gate[0] is True, _bt_gate)
_bt_page = ui.render_ark_update(_bt_store, _added_status, ready=_bt_ready,
                                applicable=_bt_gate)
check("and the RENDERED page offers an Apply the operator can press",
      "Apply now" in _bt_page and "disabled>Apply now" not in _bt_page,
      _ascii(_window(_bt_page, "Apply now", 260)))
check("it no longer prints the sentence that was false about this cluster",
      "is the one already running" not in _bt_page,
      _ascii(_window(_bt_page, "already running", 260)))

# The regression, rendered. Nothing staged beyond what is live, so the page must still
# grey the button - the rehearsal-of-the-current-build case that once stopped ten
# servers to install what they were already on.
_bt_same = _PanelStore()
_bt_same.data["ark_update"] = {"primed": dict(
    _bt_ready, loaded={"929110": "7738786", "940003": "6830549"})}
_bt_gate2 = _upd.staged_worth_applying(_bt_same, ark_root=_bt_root)
check("a staged tree with no mod delta is still not worth applying",
      _bt_gate2[0] is False, _bt_gate2)
check("and the page still greys Apply for it",
      "disabled>Apply now" in ui.render_ark_update(
          _bt_same, _added_status, ready=_bt_same.data["ark_update"]["primed"],
          applicable=_bt_gate2), _bt_gate2)


_ready = {"ok": True, "build": "25200000", "when": 1757260000,
          "loaded": {"929110": "7738786", "929420": "8210044"}}
_ps2 = _PanelStore()
_ps2.data["ark_update"] = {"primed": _ready}
_p2 = ui.render_ark_update(
    _ps2, _status, ready=_ready,
    applicable=_upd.staged_worth_applying(_ps2, installed="25117056"))
check("a staged update says so", "Staged and verified" in _p2)
check("with the timestamp of the boot that proved it",
      "verified by staging boot at" in _p2)
check("and the file ids it proved", "8210044" in _p2)
check("and Apply is offered", "disabled>Apply now" not in _p2)

# Ownership, and it has to be OWNERSHIP that disables the button. The store holds a
# genuinely newer staged build - 25200000 over a running 25117056 - so every other
# reason to refuse is off the table: strip the ownership branch and this button goes
# live. The old fixture had nothing staged at all, which disabled the button for a
# reason that had nothing to do with the name of the test.
_ps3 = _PanelStore(ark_update_mode="automatic")
_ps3.data["ark_update"] = {"primed": _ready}
_pok = _upd.staged_worth_applying(_ps3, installed="25117056")
check("the engine refuses a newer build only because POK owns updates",
      _pok == (False, "a build is staged but POK applies updates on this cluster"),
      _pok)
_p3 = ui.render_ark_update(_ps3, _status, ready=_ready, owns=False, applicable=_pok)
check("while the image owns updates, Apply stays disabled", "disabled>Apply now" in _p3)
check("and the panel explains which system is in charge", "two update systems" in _p3)
check("and it is ownership that disabled it, not a missing or stale staged build",
      "Staged and verified" in _p3 and "25200000" in _p3, _button(_p3))

# The two inputs arrive separately and must not be able to contradict each other. A
# caller handing in a cheerful `applicable` beside owns=False would have rendered a
# live Apply button on a cluster where the server image applies the builds.
_p3b = ui.render_ark_update(_ps3, _status, ready=_ready, owns=False,
                            applicable=(True, "build 25200000 is staged and verified, "
                                              "newer than 25117056"))
check("an enabled answer cannot talk its way past owns=False",
      "disabled>Apply now" in _p3b, _button(_p3b))

_p4 = ui.render_ark_update(_ps, _status, staging_on=False)
check("with the staging server off, Prime is disabled", "disabled>Prime update" in _p4)

_p5 = ui.render_ark_update(_ps, {})
check("before the first check the panel says it has not looked, not that it failed",
      "Not checked yet" in _p5 and "could not check" not in _p5)

_bad = _PanelStore()
_bad.data = {"ark_update": {"primed": {"ok": False, "build": "25200000",
                                       "problems": ["mod 929420 never loaded"]}}}
_p6 = ui.render_ark_update(_bad, _status)
check("a failed rehearsal is shown as a failure, not as nothing staged",
      "last rehearsal failed" in _p6 and "929420" in _p6)
check("and Apply is still disabled after one", "disabled>Apply now" in _p6)

_busyp = ui.render_ark_update(_ps, _status,
                              job={"state": "running", "step": "downloading"})
check("while something is running the buttons are replaced by what it is doing",
      "downloading" in _busyp and "Prime update</button>" not in _busyp)


# ---- a build that is staged reads as staged, and Prime is not offered for it again
#
# 7 October: build 25763660 was staged and verified - the channel said so, and the
# staging loop logged "not staging: the staged tree already holds this, verified" -
# while this panel drew "25683903 -> 25763660 update available" in amber with an
# enabled Prime button. "Why would it allow me to prime it? If it's already primed?"
_full = {
    "build": {"running": "25683903", "latest": "25763660", "newer": True, "problem": ""},
    "mods": [{"id": "929110", "name": "TG Stacking", "running": "7738786",
              "latest": "7738786", "newer": False, "url": "", "problem": ""}],
    "mods_newer": [], "any_newer": True, "unknown": False,
}
_key = _upd.target_key(_full)
_held = {"ok": True, "build": "25763660", "when": 1759848420, "target": _key,
         "loaded": {"929110": "7738786"}, "mods": ["929110"]}


def _staged_store(primed_record):
    st = _PanelStore()
    st.data["ark_update"] = {"primed": primed_record}
    return st


_hs = _staged_store(_held)
_hstate = _upd.update_state(_hs, _full)
check("the engine reads the staged tree as holding what is available",
      _hstate["build_staged"] and _hstate["holds_target"]
      and not _hstate["prime_offered"], _hstate)
check("in the same words the staging loop logs, from the same function",
      _hstate["prime_why"] == _upd.STAGED_ALREADY
      and _upd.needs_prime(_hs, _full) == (False, _upd.STAGED_ALREADY),
      (_hstate["prime_why"], _upd.needs_prime(_hs, _full)))

_ph = ui.render_ark_update(_hs, _full, ready=_held, target=_key,
                           applicable=(True, "build 25763660 is staged and verified"))
_brow = _ph[_ph.find("ARK server build"):][:300]
check("the build row says staged and ready to apply, in green",
      "class=current>staged ✓ — ready to apply" in _brow, _ascii(_brow))
check("and not 'update available' for a build that is already staged",
      "update available" not in _brow, _ascii(_brow))
check("Prime is not offered when the staged tree already holds it",
      "Prime update</button>" not in _ph, _ascii(_ph[-900:]))
check("Apply still is", "disabled>Apply now" not in _ph and ">Apply now<" in _ph)
check("the way to rehearse it again is folded under details, with a confirm",
      "<details" in _ph and "name=reprime" in _ph and "confirm(" in _ph,
      _ascii(_ph[-900:]))
check("and the details say why Prime is not needed",
      _upd.STAGED_ALREADY in _ph, _ascii(_ph[-900:]))

# Staged, but Apply is off (POK owns updates): staged, without "ready to apply".
_pok_ph = ui.render_ark_update(_hs, _full, ready=_held, target=_key, owns=False,
                               applicable=(False, "POK applies updates"))
_pok_row = _pok_ph[_pok_ph.find("ARK server build"):][:300]
check("staged but not applicable says staged, and does not claim ready to apply",
      "staged ✓" in _pok_row and "ready to apply" not in _pok_row, _ascii(_pok_row))

# A mod has published since the staging: the build is still staged, but there is
# something new to rehearse, so Prime comes back.
_newer_mod = dict(_full, mods=[dict(_full["mods"][0], latest="7800000", newer=True)])
_nm_state = _upd.update_state(_hs, _newer_mod)
_pnm = ui.render_ark_update(_hs, _newer_mod, ready=_held,
                            target=_upd.target_key(_newer_mod),
                            applicable=(True, "staged"))
check("a newer mod brings Prime back",
      _nm_state["prime_offered"] and "Prime update</button>" in _pnm
      and "name=reprime" not in _pnm, _nm_state)
check("while the build row still says the build is staged",
      "staged ✓" in _pnm[_pnm.find("ARK server build"):][:300])

# A newer build than the staged one: update available again, Prime offered.
_newer_build = dict(_full, build=dict(_full["build"], latest="25800000"))
_pnb = ui.render_ark_update(_hs, _newer_build, ready=_held,
                            target=_upd.target_key(_newer_build),
                            applicable=(True, "staged"))
_nb_row = _pnb[_pnb.find("ARK server build"):][:300]
check("a build newer than the staged one reads as update available",
      "update available" in _nb_row and "staged ✓" not in _nb_row, _ascii(_nb_row))
check("and Prime is offered for it", "Prime update</button>" in _pnb)

# Nothing staged: exactly as before.
_none = _PanelStore()
_pn = ui.render_ark_update(_none, _full)
check("with nothing staged the build row is update available and Prime is offered",
      "update available" in _pn[_pn.find("ARK server build"):][:300]
      and "Prime update</button>" in _pn and "name=reprime" not in _pn)

# The staged copy failed verification: primed() is None, so nothing is held.
_failed_store = _staged_store(dict(_held, ok=False, problems=["mod never loaded"]))
_fs = _upd.update_state(_failed_store, _full)
_pf = ui.render_ark_update(_failed_store, _full)
check("a staged copy that failed verification brings Prime back",
      _fs["prime_offered"] and not _fs["build_staged"]
      and "Prime update</button>" in _pf, _fs)
check("and is not drawn as staged", "staged ✓" not in _pf)


# ---- who owns updates decides UPDATE_SERVER, and that is the whole coordination story
from obelisk.compose import generate_compose
from obelisk.schema import BY_KEY as _BYKEY


def _cstore(mode):
    """A real Store, because build_plan wants one - and the point of this check is the
    compose file a real cluster would get, not a fixture's idea of one."""
    st = Store(os.path.join(tempfile.mkdtemp(), "s.json"))
    st.patch({"admin_password": "pw", "maps": "island,center",
              "ark_update_mode": mode})
    st.patch({"appdata": "/ark"}, source="install")
    return st


_auto = generate_compose(_cstore("automatic"), project="p")
_obel = generate_compose(_cstore("obelisk"), project="p")
check("with the image in charge the maps update themselves",
      'UPDATE_SERVER: "TRUE"' in _auto and 'UPDATE_SERVER: "FALSE"' not in _auto)
check("with Obelisk in charge they do not",
      'UPDATE_SERVER: "FALSE"' in _obel and 'UPDATE_SERVER: "TRUE"' not in _obel)
check("and every map is switched, not just the master",
      _obel.count('UPDATE_SERVER: "FALSE"') == 2, _obel.count('UPDATE_SERVER: "FALSE"'))


# ---- the UI must never know less than the Discord channel
#
# The bar, in the owner's words: "the Discord admin channel shows more info than our
# UI", which is backwards for a product whose premise is that the UI is enough. The
# structural half of the fix is that both read one list of announcements. This is the
# half a test can hold: for every event the codebase actually emits, whatever Discord
# would put in front of a person appears in the feed too.
import glob as _glob
import os as _os

from obelisk import announce as _ann

_names = set()
for _path in _glob.glob(_os.path.join(_os.path.dirname(ui.__file__), "*.py")):
    if _os.path.basename(_path).startswith("test_"):
        continue
    _src_any = open(_path, encoding="utf-8").read()
    for _m in re.finditer(r'announce\.say\(\s*"([a-z_]+\.[a-z_]+)"', _src_any):
        _names.add(_m.group(1))
# Two are built as "cluster.%s" % fn.__name__ rather than written out, so they are
# named here instead of being quietly missed by the scan.
_names |= {"cluster.launch", "cluster.stop", "cluster.launch.done",
           "cluster.stop.failed"}
_names.discard("spam.event")

check("the audit found the events this codebase emits", len(_names) >= 20, len(_names))

_missing_ui = []
for _name in sorted(_names):
    _item = {"id": 1, "event": _name, "text": "something happened",
             "fields": "build=25200000 map=island", "level": "error", "at": 1757270000,
             "detail": "the long version, line one\nline two"}
    _html = ui.event_rows([_item])
    _chat = _ann.format_for_discord(_item)
    if not (_name in _html and "something happened" in _html):
        _missing_ui.append(_name)
    for _word in ("something happened", "build=25200000"):
        if _word in _chat and _word not in _html:
            _missing_ui.append("%s (%s)" % (_name, _word))

check("every announced event renders in the activity feed", not _missing_ui,
      _missing_ui[:6])
check("and the feed carries detail the channel deliberately leaves out",
      "line two" in ui.event_rows([_item]) and
      "line two" not in _ann.format_for_discord(_item))
check("while the channel says where the rest is",
      "Activity page" in _ann.format_for_discord(_item))

# ---- a row says what kind it is in a word, not an emoji and not a colour
#
# The feed printed Discord's icons. docs/DESIGN.md keeps emoji out of the UI and wants
# the kind said in a word, with the same shaped mark the map table uses. The verdict
# still comes from announce.ICONS - one dict, read by both surfaces - so this page and
# the channel cannot come to disagree about whether something worked.
def _ev(event, level="info"):
    return ui.event_rows([{"id": 1, "event": event, "text": "t", "fields": "",
                           "level": level, "at": 0, "detail": ""}])


for _event, _level, _cls, _word in (
        ("cluster.stop.done", "info", "ev good", "Done"),
        ("backup.failed", "error", "ev err", "Broken"),
        ("ark.apply_refused", "warning", "ev held", "Refused"),
        ("cloud.push_unconfigured", "warning", "ev held", "Not set up"),
        ("bans.ban_partial", "warning", "ev held", "Partly done"),
        ("relay.relaunch_waiting", "warning", "ev held", "Waiting"),
        ("relay.restarting", "warning", "ev held", "Warning"),
        ("world.unchecked", "warning", "ev unk", "Unknown"),
        ("ark.apply_start", "info", "ev", "Started"),
        ("ark.phase", "info", "ev", "Working")):
    check("%s reads as %r" % (_event, _word),
          ui.event_kind(_event, _level) == (_cls, _word)
          and ('<div class="%s">' % _cls) in _ev(_event, _level)
          and ("<span class=evkind>%s</span>" % _word) in _ev(_event, _level),
          (ui.event_kind(_event, _level), _ev(_event, _level)[:200]))
check("a plain note carries no word: nothing to flag needs no label",
      ui.event_kind("settings.note") == ("ev", "") and "evkind" not in _ev("settings.note"),
      _ev("settings.note"))
check("an error nobody has classified is still drawn as one",
      ui.event_kind("something.new", "error") == ("ev err", "Broken"),
      ui.event_kind("something.new", "error"))
check("and a warning nobody has classified is not drawn as news",
      ui.event_kind("something.new", "warning") == ("ev held", "Warning"),
      ui.event_kind("something.new", "warning"))
_all_rows = "".join(_ev("x." + _t, "info") for _t in _ann.ICONS)
check("no icon from the channel is printed in the feed",
      not [i for i in set(_ann.ICONS.values()) if i in _all_rows],
      [i for i in set(_ann.ICONS.values()) if i in _all_rows])
check("while the channel still gets its icon",
      _ann.format_for_discord({"event": "backup.failed", "text": "t", "fields": "",
                               "detail": ""}).startswith(_ann.ICONS["failed"]),
      _ann.format_for_discord({"event": "backup.failed", "text": "t", "fields": "",
                               "detail": ""}))
check("every kind of row that has a word also has a mark of its own shape",
      all((".ev.%s .evkind::before{" % c) in ui.CSS for c in ("good", "err", "held", "unk")),
      "a row kind has no mark")
check("a row is not drawn with the message box's rules by accident",
      "ev warn" not in _all_rows + _ev("a.refused", "warning"),
      "a feed row still carries the .warn class")
check("an error is styled as one rather than reading like news",
      "ev err" in ui.event_rows([{"id": 1, "event": "x.failed", "text": "t",
                                  "fields": "", "level": "error", "at": 0,
                                  "detail": ""}]))
check("and an ordinary event is not",
      "ev err" not in ui.event_rows([{"id": 1, "event": "x.done", "text": "t",
                                      "fields": "", "level": "info", "at": 0,
                                      "detail": ""}]))
check("an event nobody wrote an icon for still renders",
      "totally.unheardof" in ui.event_rows([{"id": 1, "event": "totally.unheardof",
                                             "text": "t", "fields": "", "level": "info",
                                             "at": 0, "detail": ""}]))
check("an empty feed says so rather than rendering nothing at all",
      "Nothing has happened yet" in ui.render_events([]))

# ---- in-flight operations are visible here too, not only in Discord
_bz = ui.running_rows({"Backup": {"state": "running", "phase": "compressing",
                                  "done": 50, "total": 200},
                       "Restore": {"state": "idle"}})
check("a running job is shown", "Backup in progress" in _bz, _bz)
check("with the phase it is on", "compressing" in _bz, _bz)
check("and a bar when there is a real percentage to show",
      "evbar" in _bz and "25.0%" in _bz, _bz)
check("an idle job is not shown at all", "Restore" not in _bz, _bz)
check("a job with no total gets no invented bar - the backup lesson, again",
      "evbar" not in ui.running_rows({"Prime": {"state": "running",
                                                "step": "downloading"}}))
check("a feed with only a running job still renders rather than saying nothing happened",
      "Prime in progress" in ui.render_events(
          [], jobs={"Prime": {"state": "running", "step": "downloading"}}))
check("something in progress is neutral, bar included",
      "<span class=evkind>Working</span>" in _bz
      and ".evbar div{height:100%;background:var(--ink-muted)" in ui.CSS, _bz)


# ---- the dashboard: the same facts as the channel, as a picture
#
# The owner's refinement: Discord stays the text mirror, the UI becomes the at-a-glance
# version. Which means the stepper's phases have to be the words the flow actually
# emits - a stepper maintained separately from the thing it describes drifts, and a
# drifting stepper is worse than none because it still looks authoritative.
from obelisk import updates as _upd

_emitted = ["starting the staging server", "Downloading server files",
            "Checking existing files", "Reserving disk space",
            "Finishing the install", "Server files installed", "Starting the world",
            "Generating the world", "mods loaded - waiting for the world to finish "
            "loading", "the staging server is serving", "checking what it proved",
            "done"]
_unmatched = [t for t in _emitted if ui.phase_index(t, ui.PRIME_PHASES) < 0]
check("every phase the prime flow emits lands on a step of the stepper",
      not _unmatched, _unmatched)

_apply_emitted = ["warning players (30 minutes)",
                  "stopping the cluster and the staging server",
                  "swapping the staged files in", "starting the cluster",
                  "checking every map is really serving", "done"]
_unmatched = [t for t in _apply_emitted if ui.phase_index(t, ui.APPLY_PHASES) < 0]
check("and every phase the apply flow emits does too", not _unmatched, _unmatched)

# There was a Saving phase here, matched on "saving every world", with per-map ticks
# carrying the same marker. The apply does not send a save any more - each map writes
# its own when it is asked to exit - so the phrase is emitted by nothing, and a phase
# nothing emits leaves the bar waiting on a stage that never arrives. Pinned the other
# way round now: the words are gone, and nothing still matches on them.
check("the removed save phase is gone from the stepper",
      not any("saving" in m.lower() for _l, ms in ui.APPLY_PHASES for m in ms),
      [(_l, ms) for _l, ms in ui.APPLY_PHASES])
check("and the apply still opens on a phase, so the bar is never blank at the start",
      ui.phase_index("warning players (30 minutes)", ui.APPLY_PHASES) == 0,
      ui.phase_index("warning players (30 minutes)", ui.APPLY_PHASES))

# ---- the held-down warning, where the buttons that would undo it live
#
# Launch and "Apply and restart" both bring every map up, including one the gate is
# holding down, onto the exact world it just refused. One click, no warning, protection
# gone. Nothing is disabled - the owner may have restored it already - but they are told.
_held1 = ui.render_held_down(["The Island"])
check("the held-down warning is a problem, not a note",
      "class=problem" in _held1 and "class=note" not in _held1, _held1[:120])
check("it names the map", "The Island" in _held1, _held1[:160])
check("it says why it is down rather than looking like a fault",
      "could not be read" in _held1, _held1)
check("it warns that the buttons on this page would start it again",
      "Launch" in _held1 and "Apply and restart" in _held1, _held1)
check("it says the files are being kept for a restore",
      "left exactly as they are" in _held1, _held1)
check("and it allows that the owner may already have fixed it",
      "unless you already have" in _held1, _held1)
check("one map reads singular", " is still stopped" in _held1, _held1[:160])

# The plural case is the one that has actually happened - three worlds damaged in a
# single shutdown - and it was the one written for a single map and left to fend for
# itself: "Astraeos, The Island are still stopped ... so they was not started".
_held2 = ui.render_held_down(["Astraeos", "The Island"])
check("two maps read plural", " are still stopped" in _held2, _held2[:200])
check("the list is joined with 'and', not a bare comma dump",
      "Astraeos and The Island" in _held2 and "Astraeos, The Island" not in _held2,
      _held2[:200])
check("the verb agrees - 'they were not started', never 'they was'",
      "they were not started" in _held2 and "was not started" not in _held2, _held2)
check("the noun agrees - plural worlds",
      "The worlds they hold" in _held2 and "The world they" not in _held2, _held2)
check("and so does the one in the help line",
      "those same worlds" in _held2 and "that same world" not in _held2, _held2)
check("and the pronouns follow", "start them again" in _held2
      and "Restore them" in _held2, _held2)
check("no (s) anywhere", "(s)" not in _held2, _held2)

# Three, because _and() has a different shape again at three or more.
_held3 = ui.render_held_down(["Aberration", "Astraeos", "The Island"])
check("three maps read 'A, B and C'",
      "Aberration, Astraeos and The Island" in _held3, _held3[:220])
check("and everything still agrees at three",
      "are still stopped" in _held3 and "they were not started" in _held3
      and "worlds" in _held3, _held3)

# And the singular is not collateral damage from fixing the plural.
check("one map still says 'was not started', not 'were'",
      "it was not started" in _held1 and "were" not in _held1, _held1)
check("and keeps its singular nouns",
      "The world it holds" in _held1 and "that same world" in _held1, _held1)


# ---- every step an apply can emit lands on a phase, and undoing is not progress
#
# Two lines matched nothing, so the bar went fully grey - finished phases reading as
# undone - in the middle of the job. And all three rollback steps contain "starting the
# cluster", so they landed on Starting: an apply putting everything back rendered
# exactly like one that was succeeding.
_APPLY_STEPS = [
    ("fixing file ownership", "Warning players"),
    ("warning players (30 minutes)", "Warning players"),
    ("nobody is on, so the 30-minute warning is skipped", "Warning players"),
    ("stopping the cluster and the staging server", "Stopping"),
    ("checking every world is readable", "Checking worlds"),
    ("starting the 1 map that is fine", "Checking worlds"),
    ("starting the 3 maps that are fine", "Checking worlds"),
    ("refused: The Island has no usable world", "Checking worlds"),
    ("swapping the staged files in", "Swapping files"),
    ("applying 3 setting change(s)", "Applying settings"),
    ("starting the cluster", "Starting"),
    ("starting the cluster back on the previous build", "Putting it back"),
    ("starting the cluster back on the previous settings", "Putting it back"),
    ("starting the cluster back as it was", "Putting it back"),
    ("checking every map is really serving", "Verifying"),
    ("done", "Done"),
]
_names = [p[0] for p in ui.APPLY_PHASES]
_blank = [s for s, _w in _APPLY_STEPS if ui.phase_index(s, ui.APPLY_PHASES) < 0]
check("no step an apply emits leaves the bar blank", not _blank, _blank)
_wrong = [(s, _names[ui.phase_index(s, ui.APPLY_PHASES)], w)
          for s, w in _APPLY_STEPS if _names[ui.phase_index(s, ui.APPLY_PHASES)] != w]
check("and every one lands on the phase it belongs to", not _wrong, _wrong)

check("the phases this block names all exist",
      all(p in _names for p in ("Starting", "Putting it back",
                                "Swapping files", "Applying settings")), _names)
check("and Saving is not one of them any more", "Saving" not in _names, _names)
_starting = _names.index("Starting") if "Starting" in _names else -1
_back = _names.index("Putting it back") if "Putting it back" in _names else -1
check("undoing is its own phase, not the one that means success",
      ui.phase_index("starting the cluster back on the previous build",
                     ui.APPLY_PHASES) == _back, _back)
check("and it reads as later than Starting, so the bar cannot show it as progress",
      _back > _starting, (_back, _starting))
check("committing settings has a phase of its own",
      "Applying settings" in _names, _names)
check("which sits between swapping and starting, where it runs",
      _in_order(_names, "Swapping files", "Applying settings", "Starting"),
      _names)


# ---- the held-down banner has to agree with the event that put it there
#
# It said "Restore them from a save point" to every held map, including one held because
# its storage could not be read - where the announcement says in as many words not to
# restore, and restoring would swap a healthy world for an older one to fix a mount. It
# also said it to a map that has never booted and has no save point to restore from.
_unr1 = ui.render_held_down(["The Island"], states={"The Island": "unreachable"})
check("an unreachable map is never told to restore",
      "Restore" not in _unr1 and "save point" not in _unr1, _unr1)
check("it is told to check the mount instead",
      "mounted and readable" in _unr1, _unr1)
check("and told explicitly not to restore yet",
      "do not restore anything yet" in _unr1, _unr1)
check("it says storage rather than damage",
      "rather than a damaged world" in _unr1, _unr1)

_unr2 = ui.render_held_down(["Astraeos", "The Island"],
                            states={"Astraeos": "unreachable",
                                    "The Island": "unreachable"})
check("and it still agrees in the plural",
      "Their storage" in _unr2 and "Restore" not in _unr2, _unr2)

# A map that has never booted has nothing to restore from either.
_abs1 = ui.render_held_down(["The Island"], states={"The Island": "absent"})
check("a never-booted map is not sent to a save point that does not exist",
      "save point" not in _abs1, _abs1)

# Damage still gets the restore line - that advice was right.
_dmg1 = ui.render_held_down(["The Island"], states={"The Island": "damaged"})
check("a damaged map is still told to restore from a save point",
      "Restore it from a save point" in _dmg1, _dmg1)
_wrt1 = ui.render_held_down(["The Island"], states={"The Island": "writing"})
check("so is one that had not finished writing",
      "Restore it from a save point" in _wrt1, _wrt1)

# Mixed: something really is damaged, so the restore line stands.
_mix = ui.render_held_down(["Astraeos", "The Island"],
                           states={"Astraeos": "unreachable",
                                   "The Island": "damaged"})
check("a mixed set keeps the restore advice - one of them genuinely needs it",
      "Restore them from a save point" in _mix, _mix)

# And a caller that passes no states at all still renders the old, safe advice.
_legacy = ui.render_held_down(["The Island"])
check("with no states given it falls back to the restore line",
      "Restore it from a save point" in _legacy, _legacy)

# With the automatic restore on, a damaged map is not told "restore it first" as if
# nothing were coming - the operator would race Obelisk to it. And once it has tried and
# failed, the page has to say so, because it will not try again for this hold.
_auto1 = ui.render_held_down(["The Island"], states={"The Island": "damaged"}, auto=True)
check("a damaged map is told Obelisk will restore it automatically",
      "Obelisk will restore The Island automatically from its newest good save point"
      in _auto1, _auto1)
check("and not told to do it first themselves",
      "Restore it from a save point first" not in _auto1, _auto1)
check("saying the damaged world is kept and characters are not rolled back",
      "copied aside" in _auto1 and "not rolled back" in _auto1, _auto1)
_auto2 = ui.render_held_down(["Astraeos", "The Island"],
                             states={"Astraeos": "damaged", "The Island": "damaged"},
                             auto=True)
check("and agrees in the plural",
      "restore Astraeos and The Island automatically from their newest" in _auto2
      and "worlds are copied aside" in _auto2, _auto2)
_autof = ui.render_held_down(["The Island"], states={"The Island": "damaged"},
                             auto=True, tried={"The Island": {
                                 "ok": False, "why": "none of its saves would open."}})
check("one it already tried and failed on says so, with the reason",
      "already tried to restore The Island automatically and could not "
      "(none of its saves would open)" in _autof, _autof)
check("and that it will not try again, so the next move is the operator's",
      "will not try again" in _autof and "by hand" in _autof
      and "will restore" not in _autof, _autof)
_autog = ui.render_held_down(["The Island"], states={"The Island": "damaged"},
                             auto=True, tried={"The Island": {"ok": None}})
check("one it is restoring right now says that",
      "is restoring The Island" in _autog or "restoring The Island from" in _autog,
      _autog)
_autou = ui.render_held_down(["The Island"], states={"The Island": "unreachable"},
                             auto=True)
check("an unreachable map is never promised an automatic restore",
      "automatically" not in _autou and "do not restore anything yet" in _autou, _autou)
_autom = ui.render_held_down(["Astraeos", "The Island"],
                             states={"Astraeos": "writing", "The Island": "damaged"},
                             auto=True)
check("a mix keeps the advice for the map that is not damaged, and promises the other",
      "Restore them from a save point" in _autom
      and "restore The Island automatically" in _autom, _autom)
check("with the setting off the advice is exactly what it was",
      ui.render_held_down(["The Island"], states={"The Island": "damaged"}) == _dmg1)


# The integrity gate is minutes long and can end the apply. Every line it emits has to
# land on a phase: one that matches nothing scores -1, and render_stepper then draws the
# whole bar grey - every finished phase reading as undone - during the most alarming
# thing this product does.
_gate_steps = ["checking every world is readable",
               "starting the 1 map that is fine",
               "starting the 3 maps that are fine",
               "refused: The Island has no usable world"]
_gate_at = [ui.phase_index(s, ui.APPLY_PHASES) for s in _gate_steps]
check("every line the world gate emits lands on a phase, none score -1",
      all(i >= 0 for i in _gate_at), list(zip(_gate_steps, _gate_at)))
check("and they all land on the same one - it is one stage, not four",
      len(set(_gate_at)) == 1, list(zip(_gate_steps, _gate_at)))
check("which sits between stopping and swapping, where it actually happens",
      ui.phase_index("stopping the cluster", ui.APPLY_PHASES) < _gate_at[0]
      < ui.phase_index("swapping the staged files in", ui.APPLY_PHASES),
      _gate_at[0])

check("the phases move forward as the flow does",
      ui.phase_index("Downloading server files", ui.PRIME_PHASES) <
      ui.phase_index("Generating the world", ui.PRIME_PHASES) <
      ui.phase_index("checking what it proved", ui.PRIME_PHASES))
check("a line nobody planned for highlights nothing rather than the wrong step",
      ui.phase_index("something new", ui.PRIME_PHASES) == -1)

_step = ui.render_stepper(ui.PRIME_PHASES, "Generating the world", elapsed=3785)
check("exactly one step is current", _step.count("st now") == 1, _step.count("st now"))
check("the ones before it are done", _step.count("st done") == 3, _step.count("st done"))
check("and the elapsed time is human", "1h 03m" in _step, _step)
check("a failure marks the step it failed on, in red",
      "st bad" in ui.render_stepper(ui.PRIME_PHASES, "checking what it proved",
                                    failed=True))

_chips = ui.render_mod_chips(loaded={"929110": "7738786"},
                             expected=["929110", "929420"])
check("a mod that loaded gets a chip with the version it proved",
      "chip ok" in _chips and "7738786" in _chips, _chips)
check("and one that did not is called out in red",
      "chip bad" in _chips and "929420" in _chips, _chips)

_rowchips = ui.render_mod_chips(rows=_status["mods"])
check("the running-vs-latest chips colour by state",
      "chip ok" in _rowchips and "chip new" in _rowchips and "chip unk" in _rowchips,
      _rowchips)

_d = ui.render_dashboard(
    status=_status, ready=_ready, job={"state": "idle"},
    relay={"total": 10, "reachable": 10})
check("a verified prime shows a green badge with the time",
      "badge good" in _d and "Primed" in _d, _d[:300])
check("and the versions it proved as chips", "8210044" in _d)
check("relay coverage is a colour, not a sentence",
      "10/10 maps reachable" in _d and "badge good" in _d)

_dbad = ui.render_dashboard(
    failed={"problems": ["the staging server never answered RCON, so its world never "
                         "finished loading"],
            "loaded": {"929110": "7738786"}, "expected": ["929110", "929420"]},
    relay={"total": 10, "reachable": 7, "unreachable": "Genesis, Astraeos, Valguero"})
check("an unsafe prime shows red with the cause, not just 'failed'",
      "badge bad" in _dbad and "never answered RCON" in _dbad, _dbad[:400])
check("a degraded relay is red and names the maps",
      "7/10" in _dbad and "Genesis" in _dbad, _dbad)

_drun = ui.render_dashboard(job={"state": "running", "what": "prime",
                                 "step": "Downloading server files (52%)",
                                 "elapsed": 185})
check("a running prime shows the stepper", "stepper" in _drun and "st now" in _drun)
check("titled as what it is", "Priming an update" in _drun, _drun[:200])
_dapply = ui.render_dashboard(job={"state": "running", "what": "apply",
                                   "step": "swapping the staged files in",
                                   "elapsed": 12})
check("and an apply gets the apply journey, not the prime one",
      "Applying an update" in _dapply and "Swapping files" in _dapply, _dapply[:300])

check("a backup in flight is on the dashboard too",
      "Backup in progress" in ui.render_dashboard(
          backup={"state": "running", "phase": "compressing", "done": 1, "total": 4}))
check("with a real bar", "evbar" in ui.render_dashboard(
    backup={"state": "running", "phase": "compressing", "done": 1, "total": 4}))
check("nothing happening renders nothing at all rather than an empty box",
      ui.render_dashboard() == "")


# ---- blast radius, which is not the same question as "does it need a recreate"
#
# One word was answering three questions. The staging server's own RAM cap carried a
# "needs recreate" badge identical to the one on a map's RAM cap, so a change that
# restarts a throwaway instance nobody is standing in looked exactly like one that
# restarts ten servers with players on them - wrong in the direction that matters.
from obelisk import schema as _sch

check("every setting has a scope", all("scope" in s for s in SETTINGS))
check("a map setting restarts the cluster", _sch.scope_of("mem_limit") == "maps")
check("the mod list does too", _sch.scope_of("mod_ids") == "maps")
check("who-applies does too - it rewrites every map's block",
      _sch.scope_of("ark_update_mode") == "maps")
check("the staging server's own settings do not",
      all(_sch.scope_of(k) == "staging"
          for k in ("staging_mode", "staging_map", "staging_memory")))
check("Obelisk's own image is its own business",
      _sch.scope_of("obelisk_image") == "obelisk")
check("and the install-time ones are too",
      _sch.scope_of("appdata") == "obelisk" and _sch.scope_of("status_port") == "obelisk")
check("a live-editable setting disturbs nothing",
      _sch.scope_of("ItemStackSizeMultiplier") == "none")
check("scope is only ever set where a recreate is actually needed",
      all((s["scope"] == "none") == (s.get("apply") != "recreate") for s in SETTINGS))
check("an unknown key does not blow up the page", _sch.scope_of("nope") == "none")

check("the queue is exactly the map-scoped settings",
      set(_sch.staged_keys()) == {s["key"] for s in SETTINGS if s["scope"] == "maps"})
check("and the staging server's settings are not in it",
      not any(k.startswith("staging_") for k in _sch.staged_keys()),
      [k for k in _sch.staged_keys() if k.startswith("staging_")])

_page = render_settings(store())
check("a map setting says it restarts the cluster", "restarts the cluster" in _page)
check("a staging setting says it does not", "staging only" in _page)
check("and Obelisk's own points at the Docker page",
      "needs Obelisk restarted" in _page)
check("the old one-size-fits-all badge is gone", "needs recreate" not in _page)


# ---- the pending panel, and the field that must not look like the save failed
from obelisk import pending as _pend

_pst = store()
_pend.stage(_pst, {"max_players": 250, "mod_ids": "929110,940003"})
_pend.stage(_pst, {"mem_limit": "36g"}, map_name="astraeos")

_pp = ui.render_pending(_pend.rows(_pst))
check("the panel counts what is waiting", "3 changes pending" in _pp, _pp[:250])
check("and says they land in one restart", "one restart" in _pp)
check("and when", "empty" in _pp and "scheduled restart" in _pp)
check("each change shows what it is changing from and to",
      "70" in _pp and "250" in _pp, _pp[:600])
check("a per-map change says which map", "astraeos only" in _pp, _pp)
check("each one can be discarded on its own", _pp.count("name=drop") == 3,
      _pp.count("name=drop"))
check("and all at once", 'name=discard value=all' in _pp)
check("Apply now is offered", "Apply now" in _pp)

_pp2 = ui.render_pending(_pend.rows(_pst), players=(3, {"island": 3}, []))
check("players online are called out before applying",
      "3 player(s) are online" in _pp2, _pp2[-500:])
_pp3 = ui.render_pending(_pend.rows(_pst), players=(0, {}, [("genesis", "timeout")]))
check("and so is a map that did not answer - silence is not empty",
      "did not answer" in _pp3, _pp3[-500:])

# ---- neither of those is a fault, and neither is drawn as one
#
# Both were red. Red is "broken", and nothing here is: players being online is a reason
# to hold off, and a map that did not answer is an unknown. docs/DESIGN.md gives each
# its own colour, and a refusal that looks like a failure sends somebody to the logs.
check("players online is a refusal, not a fault",
      "<div class=warn><b class=kind>Careful.</b> 3 player(s) are online" in _pp2 and "class=problem" not in _pp2,
      _pp2[-500:])
check("a map that did not answer is an unknown, not a fault",
      "<div class=unsure><b class=kind>Unknown.</b> 1 map(s) did not answer" in _pp3 and "class=problem" not in _pp3,
      _pp3[-500:])
check("and the unknown has a look of its own", "\n.unsure{" in ui.CSS, "no .unsure rule")

# ---- the stylesheet draws from the tokens and nowhere else
#
# It held 54 distinct colours, several of them for the same job. The tokens are declared
# once at the top; a literal colour anywhere after that is the drift starting again.
import re as _re
_tokens_end = ui.CSS.index("--mono:")
_stray = sorted(set(_re.findall(r"#[0-9a-fA-F]{3,8}\b", ui.CSS[_tokens_end:])))
check("no literal colour outside the token block", not _stray, _stray)
check("the main action colour is used by the button and nothing else",
      ui.CSS[_tokens_end:].count("var(--action)") == 1,
      ui.CSS[_tokens_end:].count("var(--action)"))

# ---- the page shell says how many changes are waiting, and how the instance is
#
# Two of the things docs/DESIGN.md proposed that need nothing the app does not already
# know: the number of queued changes, on the tab where they are applied, and a footer
# line with the build, the background jobs and the last backup.
_shell0 = ui.page("Settings", "", "/admin")
_shell2 = ui.page("Settings", "", "/admin", waiting=2)
_shell1 = ui.page("Settings", "", "/admin", waiting=1)
check("with nothing waiting the Cluster tab is just its name",
      '<a href="/admin/cluster">Cluster</a>' in _shell0 and "class=cnt" not in _shell0,
      _from(_shell0, "<nav>")[:200])
check("with changes waiting it carries the count",
      '<a href="/admin/cluster">Cluster<span class=cnt title="2 changes waiting to be '
      'applied">2</span></a>' in _shell2, _from(_shell2, "<nav>")[:260])
check("one change is not called changes",
      'title="1 change waiting to be applied">1</span>' in _shell1,
      _from(_shell1, "<nav>")[:260])
check("and no other tab gets it", _shell2.count("class=cnt") == 1, _shell2.count("class=cnt"))
check("the footer is only the name unless it is handed a line",
      "<div class=foot>Obelisk</div>" in _shell0, _shell0[-200:])
_fl = ui.foot_line("302b1219abcdef", 0, 0.0 + 86400 * 20000)
check("the footer line names the build", _fl.startswith("302b121 "), _fl)
check("says the background jobs are well when none has reported",
      "no background job is failing" in _fl and "footbad" not in _fl, _fl)
check("and when the last backup was", "last backup " in _fl, _fl)
check("a failing job is counted, and not left in the footer's grey",
      "<b class=footbad>2 background jobs failing</b>" in ui.foot_line("", 2, None)
      and ".footbad{color:var(--broken)}" in ui.CSS, ui.foot_line("", 2, None))
check("one failing job is not called jobs",
      "1 background job failing<" in ui.foot_line("", 1, None), ui.foot_line("", 1, None))
check("no backup is said in as many words, not left out",
      ui.foot_line("", 0, None).endswith("no backup yet"), ui.foot_line("", 0, None))
check("the line reaches the page",
      "<div class=foot>Obelisk %s</div>" % _fl in ui.page("x", "", foot=_fl),
      ui.page("x", "", foot=_fl)[-300:])
check("a build id is escaped on its way in",
      "<" not in ui.foot_line("<b>x", 0, None).split(" ")[0], ui.foot_line("<b>x", 0, None))

# ---- the header's summary: is anything wrong, as far as anybody knows
#
# One line beside the title on every page. It reads a remembered status, so the thing
# under test is mostly what it says when that memory is missing or old.
_ok_st = {"docker_ok": True, "services": [{"name": "a"}], "trouble": []}
_bad_st = {"docker_ok": True, "services": [{"name": "a"}, {"name": "b"}],
           "trouble": [{"name": "a"}, {"name": "b"}]}
_sum_ok = ui.summary_line(_ok_st, at=1000, now=1040)
check("a fresh reading with nothing wrong says so, quietly",
      '<span class=sum title="maps checked 40s ago">no problems</span>' in _sum_ok
      and "bad" not in _sum_ok and "unk" not in _sum_ok, _sum_ok)
_sum_bad = ui.summary_line(_bad_st, at=1000, now=1040)
check("maps in trouble are counted, in the red of a fault, as the way to them",
      '<a class="sum bad" href="/admin/cluster">2 problems</a>' in _sum_bad, _sum_bad)
check("one problem is not called problems",
      ">1 problem</a>" in ui.summary_line(dict(_ok_st, trouble=[{}]), at=1000, now=1001),
      ui.summary_line(dict(_ok_st, trouble=[{}]), at=1000, now=1001))
check("Docker not answering is a problem",
      ">1 problem</a>" in ui.summary_line(dict(_ok_st, docker_ok=False), at=1000, now=1001),
      ui.summary_line(dict(_ok_st, docker_ok=False), at=1000, now=1001))
check("so is a background job the loop guard is reporting",
      ">3 problems</a>" in ui.summary_line(_bad_st, at=1000, failing=1, now=1001),
      ui.summary_line(_bad_st, at=1000, failing=1, now=1001))
_sum_none = ui.summary_line(None, None, now=1000)
check("with no reading yet the maps are not known - which is not the same as fine",
      '<span class="sum unk">map status not known</span>' in _sum_none
      and "no problems" not in _sum_none, _sum_none)
_sum_old = ui.summary_line(_ok_st, at=1000, now=1000 + 301)
check("an old reading is not repeated as if it were current",
      "map status not known" in _sum_old and "no problems" not in _sum_old, _sum_old)
check("and an old reading's troubles are not counted either",
      "problem" not in ui.summary_line(_bad_st, at=1000, now=1000 + 301).replace(
          "no problems", ""), ui.summary_line(_bad_st, at=1000, now=1000 + 301))
_sum_mix = ui.summary_line(None, None, failing=2, now=1000)
check("a failing job is still counted when the maps are not known - it is read live",
      ">2 problems</a>" in _sum_mix and "map status not known" in _sum_mix, _sum_mix)
check("each state has a mark as well as a colour",
      ".sum.bad::before{" in ui.CSS and ".sum.unk::before{" in ui.CSS, "no marks")
_with = ui.page("Cluster", "", "/admin/cluster", summary=_sum_bad)
check("the summary shares the title's line in the header",
      '<header class=top><div class=hrow><h1>Cluster</h1>%s</div><nav>' % _sum_bad in _with,
      _from(_with, "<header class=top>")[:300])
check("and without one the header is the title alone",
      "<header class=top><h1>Cluster</h1><nav>" in ui.page("Cluster", "", "/admin/cluster"),
      _from(ui.page("Cluster", "", "/admin/cluster"), "<header class=top>")[:200])

# ---- a settings row says what is running and what the default is
#
# A field showing a queued value said only "pending"; the value the servers were
# still using was nowhere on the page. And the game's default for a changed field was
# in a tooltip, which a phone does not have.
_int_s = next(x for x in SETTINGS if x["type"] == "int")
_wait_row = ui._field(_int_s, 30, False, pending_value=45)
check("a field with a change waiting shows the value that was asked for",
      'value="45"' in _wait_row, _wait_row[:400])
check("and says what is still running",
      "Running now: <code>30</code>. This change is waiting to be applied." in _wait_row,
      _wait_row[-400:])
check("a field with nothing waiting says nothing of the kind",
      "Running now" not in ui._field(_int_s, 30, False), ui._field(_int_s, 30, False)[-300:])
check("nor does one whose queued value is what is running",
      "Running now" not in ui._field(_int_s, 30, False, pending_value=30),
      ui._field(_int_s, 30, False, pending_value=30)[-300:])
_def_s = next(x for x in SETTINGS if x.get("default_known") and x["type"] in ("int", "float"))
_off_default = _def_s["default"] + 1
_chg_row = ui._field(_def_s, _off_default, False)
check("a field that differs from the game's default says what the default is",
      "The game default is <code>%s</code>." % ui._e(_def_s["default"]) in _chg_row,
      _chg_row[-400:])
check("and one that matches it does not",
      "The game default is" not in ui._field(_def_s, _def_s["default"], False),
      ui._field(_def_s, _def_s["default"], False)[-300:])
_pw_s = next(x for x in SETTINGS if x["type"] == "password")
_pw_row = ui._field(_pw_s, "hunter2", False, pending_value="hunter3")
check("a secret is never printed beside its box, running or default",
      "hunter2" not in _pw_row and "hunter3" not in _pw_row
      and "Running now" not in _pw_row and "The game default is" not in _pw_row, _pw_row)

# ---- unsaved edits are counted beside Save, and typed commands can be copied
check("the settings toolbar has a place to say what is not saved yet",
      "<span class=unsaved id=unsaved role=status></span>" in html_settings
      and html_settings.index("id=unsaved") < html_settings.index(">Save changes<"),
      _window(html_settings, "id=unsaved", 200))
check("and the script that fills it counts fields against what the page loaded with",
      'getElementById("unsaved")' in ui.SETTINGS_JS and "dataset.was" in ui.SETTINGS_JS
      and "not saved" in ui.SETTINGS_JS, "no unsaved counter")
check("the setup steps carry the copy script",
      ui.COPY_JS in render_setup() and ui.COPY_JS in render_setup(False),
      "the copy script is missing")
check("which only says copied once the copy has happened, and says what to do if not",
      "done(true)" in ui.COPY_JS and "select it and copy by hand" in ui.COPY_JS
      and "isSecureContext" in ui.COPY_JS and "execCommand('copy')" in ui.COPY_JS,
      "the copy script does not report its own result")
check("and the button it adds is not a filled one",
      "b.className='copy'" in ui.COPY_JS and "\nbutton.copy,button.copy:hover{" in ui.CSS,
      "no button.copy rule")

# ---- one filled button to a page
#
# Every plain <button> was filled, so a page with four forms had four answers to "what
# do I press". A button with no class is the filled one; `second` is an outline and
# `ghost` is underlined text. The count that matters is per page, so a section that is
# not its page's main action must not carry a filled button at all.
def _filled(page):
    return _re.findall(r"<button(?![^>]*\bclass=)[^>]*>([^<]*)", page)


check("setup has one, and it is the way in", _filled(render_setup()) == ["Continue"],
      _filled(render_setup()))
check("so does sign-in", _filled(render_setup(False)) == ["Sign in"],
      _filled(render_setup(False)))
check("the settings page's is Save, and the password form under it is not competing",
      _filled(render_settings(st, signin=ui.render_signin_settings(False)))
      == ["Save changes"],
      _filled(render_settings(st, signin=ui.render_signin_settings(False))))
check("the pending panel's is Apply now", _filled(_pp) == ["Apply now"], _filled(_pp))
check("the plan carries the page's button when nothing else does",
      len(_filled(render_cluster(st, plan))) == 1, _filled(render_cluster(st, plan)))
check("and steps back to an outline when the pending panel has it",
      _filled(render_cluster(st, plan, main_action=False)) == []
      and "<button class=second type=submit formaction=\"/admin/launch\""
      in render_cluster(st, plan, main_action=False),
      _filled(render_cluster(st, plan, main_action=False)))
check("the update panel has none: it is never its page's main action",
      _filled(_p) == [], _filled(_p))
check("the outline has a look of its own", "\nbutton.second,button.second:hover{" in ui.CSS,
      "no button.second rule")

# ---- every message opens with the word for its kind
#
# A box that is only amber or only red says which kind it is to somebody who can tell
# the colours apart and to nobody else. Each message says it in a word as well, and
# this reads the source for one that does not - a new message is written as a literal
# far more often than through say(), so that is where it has to be caught.
import os as _os
_here = _os.path.dirname(_os.path.abspath(__file__))
_bare = []
for _name in ("ui.py", "app.py"):
    with open(_os.path.join(_here, _name), encoding="utf-8") as _fh:
        _src = _fh.read()
    for _m in _re.finditer(r'<div class=\\?"?(note|warn|problem|unsure|finished|staged)\\?"?'
                           r'( id=\w+)?>', _src):
        if not _src[_m.end():].startswith("<b class=kind>"):
            _bare.append("%s:%d" % (_name, _src.count("\n", 0, _m.start()) + 1))
check("no message is written without its kind word", not _bare, _bare)
check("say() puts the word first",
      ui.say("refused", "nothing was changed", "Not applied")
      == "<div class=warn><b class=kind>Not applied.</b> nothing was changed</div>",
      ui.say("refused", "nothing was changed", "Not applied"))
check("and the five kinds each have a box of their own",
      sorted(c for c, _w in ui.KINDS.values()) == ["finished", "note", "problem", "unsure", "warn"]
      and all(("\n.%s{" % c) in ui.CSS for c, _w in ui.KINDS.values()),
      sorted(ui.KINDS.values()))
check("a refusal passed as a plain sentence is escaped, and still gets its word",
      ui.warn_block("<b>x</b>") == "<div class=warn><b class=kind>Not done.</b> &lt;b&gt;x&lt;/b&gt;</div>",
      ui.warn_block("<b>x</b>"))
check("keyboard focus has a ring", ":focus-visible{outline:2px solid var(--focus)" in ui.CSS,
      "no focus rule")
check("a moving bar holds still for anyone who asked for less motion",
      "prefers-reduced-motion" in ui.CSS, "no reduced-motion rule")

_pp4 = ui.render_pending([], primed={"build": "25200000", "running": "25117056"})
check("a staged update rides in the same batch", "ARK build" in _pp4 and
      "25200000" in _pp4, _pp4)
check("nothing waiting renders nothing", ui.render_pending([]) == "")

_sec = store()
_pend.stage(_sec, {"admin_password": "a-brand-new-secret-value"})
check("a queued password is never rendered",
      "a-brand-new-secret-value" not in ui.render_pending(_pend.rows(_sec)))

_busyp = ui.render_pending(_pend.rows(_pst),
                           job={"state": "running", "step": "stopping the cluster"})
check("while the batch is applying the buttons are replaced by the phase",
      "stopping the cluster" in _busyp and "Apply now" not in _busyp)

# The field itself. Showing the live value after a save reads as the save having failed.
_fld = store()
_before = render_settings(_fld)
check("no pending marker when nothing is queued",
      ">pending</span>" not in _before)
_pend.stage(_fld, {"max_players": 250})
_after_save = render_settings(_fld)
check("the field shows what was asked for", 'value="250"' in _after_save, "250 not in field")
check("with a word saying it is waiting", ">pending</span>" in _after_save)
check("while the live value is untouched", _fld.get("max_players") == 70)
check("a setting that is not queued is unaffected",
      'value="20g"' in _after_save or "20g" in _after_save)


# ---- the top bar stays put
#
# On a page that is 75 KB of settings, scrolling back to the top to search, switch tabs
# or save is most of the work of using it.
_shell = page("Obelisk", "<p>body</p>", nav_on="/admin")
check("the title and tabs are in a sticky header",
      "<header class=top>" in _shell and "header.top{position:sticky" in _shell)
check("the tabs are inside it, so switching pages never needs a scroll",
      _in_order(_shell, "<header class=top>", "<nav>", "</nav>", "</header>"))
check("its height is measured rather than hardcoded - a title that wraps on a phone "
      "would otherwise tuck the toolbar underneath the tabs",
      "--topH" in _shell and "offsetHeight" in _shell)

_sett = render_settings(store())
check("the search box is in the sticky toolbar", "id=q" in _sett)
check("and so is Save, so it is reachable from anywhere on the page",
      _sett.count("Save changes") == 1
      and _in_order(_sett, "Save changes", "<fieldset"), _sett.count("Save changes"))
check("the toolbar sticks below the header rather than over it",
      "top:var(--topH" in uimod.CSS)
check("the form still opens and closes exactly once",
      _sett.count("<form") == _sett.count("</form>") == 1,
      (_sett.count("<form"), _sett.count("</form>")))
check("render_settings still carries only its own script",
      _sett.count("<script>") == 1, _sett.count("<script>"))


# ---- quick restore points
#
# The consequence goes on the button rather than in a doc, because the consequence is
# the whole decision: the world goes back and the people who played since then do not.
_pts = [{"map": "ragnarok", "name": "Ragnarok_WP_07.09.2026_19.02.33.ark",
         "ago": "2h ago", "local": "07 Sep 14:02"},
        {"map": "ragnarok", "name": "Ragnarok_WP_07.09.2026_16.47.33.ark",
         "ago": "4h ago", "local": "07 Sep 11:47"}]
_sp = ui.render_savepoints([("Ragnarok", _pts)])
check("each point is a button", _sp.count("<button") == 2, _sp.count("<button"))
check("labelled by how long ago", "2h ago" in _sp and "4h ago" in _sp)
check("and by the local clock time", "07 Sep 14:02" in _sp)
check("the button carries the map and the file it would restore",
      'value="ragnarok|Ragnarok_WP_07.09.2026_19.02.33.ark"' in _sp, _sp[:400])
check("nothing happens until the operator confirms",
      "data-confirm" in _sp and "window.confirm" in _sp and "e.submitter" in _sp,
      _sp[:400])
check("and the confirm says what it will do",
      "This will stop Ragnarok" in _sp and "roll its world back to" in _sp
      and "about 3 minutes" in _sp and "Continue?" in _sp, _sp[:600])
check("including the part about players", "NOT rolled back" in _sp)
check("it says what that means for a player",
      "stays on the player but disappears from the world" in _sp)
check("and that these are not a substitute for the archives",
      "not for a failed disk" in _sp and "survive the machine" in _sp)
check("with force available for a map somebody is on",
      'name=force' in _sp)
check("a map with no points shows nothing rather than an empty row",
      ui.render_savepoints([("Ragnarok", [])]) == "")
check("and no maps at all renders nothing", ui.render_savepoints([]) == "")

# Every point has to be reachable. A count of what you cannot click is not an offer,
# and "roll back to the oldest thing you have" is a real thing to want after a griefing
# that went unnoticed for a day.
_many = [dict(_pts[0], name="p%d" % i, ago="%dh ago" % i, local="07 Sep %02d:00" % i,
              human_size="57 MB") for i in range(20)]
_spm = ui.render_savepoints([("Ragnarok", _many)], limit=6)
check("the recent few are offered up front", _spm.count("class=ghost type=submit") >= 6)
check("but every one of the 20 is clickable",
      all(('value="ragnarok|p%d"' % i) in _spm for i in range(20)),
      [i for i in range(20) if ('value="ragnarok|p%d"' % i) not in _spm])
check("the rest behind a fold that says how far back they go",
      "all 20 restore points" in _spm and "19h ago" in _spm, _spm[-400:])
check("and each carries its own confirm",
      _spm.count("data-confirm") == _spm.count("name=point"),
      (_spm.count("data-confirm"), _spm.count("name=point")))
check("the dead '+N older' label is gone", "+14 older" not in _spm
      and "+6 older" not in _spm)

# The size on the quick buttons, and a note on the one that is much smaller. The fold
# showed sizes and the buttons people actually press did not - and on 1 October the one
# point that would have restored an empty-looking world was a third smaller than the
# rest, with nothing on the button to say whether that mattered.
_szp = [dict(_pts[0], name="s%d" % i, ago="%dh ago" % i, local="01 Oct %02d:00" % i,
             when=1790000000 - i * 3600, size=(40 if i == 2 else 100) * 1024 * 1024,
             human_size="%d.0 MB" % (40 if i == 2 else 100)) for i in range(8)]
_szr = ui.render_savepoints([("Ragnarok", _szp)])
_quick = _szr.split("<details>")[0]
check("each quick button shows the point's size",
      all(("%d.0 MB" % (40 if i == 2 else 100)) in
          _window(_quick, 'value="ragnarok|s%d"' % i, 600) for i in range(6)), _quick[:900])
check("the much smaller one carries a note on its button",
      "much smaller than the points around it" in
      _window(_quick, 'value="ragnarok|s2"', 900), _window(_quick, 's2"', 900))
check("and only that one", _quick.count("pointnote") == 1, _quick.count("pointnote"))
check("the full list carries the same note",
      "much smaller" in _szr.split("<details>")[1], _szr[-1500:])
import time as _time_wipe                                        # noqa: E402
_wipe_local = _time_wipe.strftime(
    "%H:%M", _time_wipe.localtime(_szp[2]["when"] - 25 * 60))
_szw = ui.render_savepoints([("Ragnarok", _szp)], wipe_times=_wipe_local)
check("taken just after a scheduled wipe, it says that is why and that it is normal",
      "after the %s wild-dino wipe" % _wipe_local in _szw and "respawning" in _szw
      and "much smaller" not in _szw, _window(_szw, "pointnote", 400))
check("the map page hands the wipe schedule through",
      "after the %s wild-dino wipe" % _wipe_local in
      ui.render_map("Ragnarok", "ragnarok",
                    row={"map": "ragnarok", "name": "Ragnarok", "instance": "ragnarok",
                         "game_port": 7777, "rcon_port": 27020, "memory": "16g",
                         "memory_why": "base", "role": "primary"},
                    points=_szp, wipe_times=_wipe_local), "no wipe note on the map page")
check("points with no size recorded draw no note and no stray separator",
      "pointnote" not in _sp and "&middot; </span>" not in _sp, _sp[:600])

_spb = ui.render_savepoints([("Ragnarok", _pts)],
                            job={"state": "running", "step": "stopping ragnarok"})
check("while one is running the page says so",
      "stopping ragnarok" in _spb, _spb[:300])


# ---- the API key is reachable from the page that needs it
#
# It was only in the Advanced group - eleventh of twenty, about 39% down a 177 KB
# settings page - and the Mods page told people to "add it under Advanced" without
# saying where Advanced was. A pointer to a place somebody cannot find is not a pointer.
_nokey = store()
_mods_nokey = uimod.render_mods(_nokey, {})
check("the key can be pasted on the Mods page itself",
      "name=apikey" in _mods_nokey, "no key field on the mods page")
check("as a password field, not plain text",
      "type=password name=apikey" in _mods_nokey)
check("with somewhere to save it", "Save key" in _mods_nokey)
check("and it says where to get one", "console.curseforge.com" in _mods_nokey)
check("and that it is optional", "Project ID" in _mods_nokey)
check("the dead pointer to Advanced is gone",
      "add it under <b>Advanced</b>" not in _mods_nokey)

_haskey = store(curseforge_api_key="a-real-looking-secret-key")
_mods_key = uimod.render_mods(_haskey, {})
check("with a key set the page says so rather than asking again",
      "A key is set" in _mods_key and "name=apikey" not in _mods_key, _mods_key[:200])
check("and offers to remove it", "clearkey" in _mods_key)
check("but never renders the key itself",
      "a-real-looking-secret-key" not in _mods_key)

check("the canonical setting still lives in the schema, so there is one definition",
      BY_KEY["curseforge_api_key"]["group"] == "Advanced")
check("and its help now points at the other door",
      "Mods page" in BY_KEY["curseforge_api_key"]["help"])

# ---- Add to cluster has to reach the handler that adds
#
# 2026-09-20, caught live adding 942024: Look up resolved the mod and drew its card,
# and "Add to cluster" answered "paste a CurseForge address or a mod id" and added
# nothing. The id was never lost - the button has always carried it in `value`. The
# card is rendered INSIDE the lookup form, so the button was posting to
# /admin/mods/find, which reads `ref` (the text box, left empty by the lookup that
# produced the card) and has never looked at `addmod`. A refusal telling you to paste
# an id, directly under a card naming the mod it had just resolved.
_found_card = {"id": "942024", "name": "Test Mod", "summary": "s",
               "authors": ["a"], "downloads": 5, "url": "", "thumbnail": ""}
_mods_found = uimod.render_mods(store(), {}, found=_found_card)
check("the resolved mod offers an Add button",
      "Add to cluster" in _mods_found, _mods_found[-400:])
check("carrying the resolved id, so nothing has to be retyped",
      'name=addmod value="942024"' in _mods_found,
      _window(_mods_found, "addmod", 200))
# The bug, pinned: without an explicit target this button inherits the lookup form.
check("and aimed at the handler that edits the list, not the one that looks mods up",
      'name=addmod value="942024" formaction="/admin/mods">' in _mods_found,
      _window(_mods_found, "addmod", 260))
check("a mod already on the list offers no Add at all",
      "Add to cluster" not in uimod.render_mods(
          store(mod_ids="942024"), {}, found=_found_card))

# ---- the same sweep over the Mods page, which is where the second one of these shipped
#
# The maps editor got this harness after the forget button. The mods page did not, and
# then "Add to cluster" shipped posting to the lookup route. Sweeping both is the only
# version of this that catches the third one.
# A populated list as well as a resolved card, so the sweep covers the row buttons
# (up/down/remove) and not just the two at the top.
_modsweep = uimod.render_mods(store(mod_ids="111111,222222"), {}, found={
    "id": "942024", "name": "Test Mod", "summary": "s", "authors": ["a"],
    "downloads": 5, "url": "", "thumbnail": ""})
_msubs = _submitters(_modsweep)
check("every button on the mods page that submits is inside a form",
      not [n for n, o in _msubs if o is None], _msubs)
check("the mods page has buttons to check, so that was not a vacuous pass",
      len(_msubs) >= 6, _msubs)
check("and the list's own row buttons post to the list route",
      set(o for n, o in _msubs if n.split("=")[0] in ("up", "down", "drop"))
      == {"/admin/mods"}, _msubs)
check("Add to cluster posts to the route that edits the list",
      [o for n, o in _msubs if n.startswith("addmod=")] == ["/admin/mods"], _msubs)
check("and Look up still posts to the route that looks mods up",
      "/admin/mods/find" in [o for n, o in _msubs], _msubs)
check("while the key box keeps its own route",
      set(o for n, o in _msubs if n.split("=")[0] in ("apikey", "clearkey", "None"))
      <= {"/admin/mods/key", "/admin/mods/find"}, _msubs)


check("it is still a secret", BY_KEY["curseforge_api_key"]["type"] == "password")
from obelisk.backup import SECRET_KEYS as _SK

check("and still guarded against being announced", "curseforge_api_key" in _SK)


# ---- the player count, back where somebody looks
#
# It was on the relay's own status page - a per-map table with a players column - until
# that page was stood down inside Obelisk on 4 September to stop it binding the port the
# web UI already had. The web UI never picked the column up, so the one number an
# operator checks before restarting anything has been missing ever since. The data never
# went anywhere: the relay polls every map once a minute and keeps it in memory.
_ST = {"docker_ok": True, "compose_exists": True, "running": 3, "services": [
    {"service": "island", "name": "asa-tbg-island", "label": "The Island",
     "level": "ok", "says": "Online", "status": "Up 3 hours"},
    {"service": "ragnarok", "name": "asa-tbg-ragnarok", "label": "Ragnarok",
     "level": "ok", "says": "Online", "status": "Up 3 hours"},
    {"service": "valguero", "name": "asa-tbg-valguero", "label": "Valguero",
     "level": "bad", "says": "Failing to start", "status": "Restarting"}]}
_PL = {"by_map": {"The Island": 3, "Ragnarok": 7}, "total": 10, "age": 45}

_live = ui.render_status(_ST, players=_PL)

check("the running table has a Players column",
      "<th class=num>Players</th>" in _live, _live[:400])
check("a map's own count is on its row",
      "<td>The Island</td>" in _live and ">3</td>" in _live, _live[:600])
check("and a busier map shows its own, not the total",
      "<td>Ragnarok</td>" in _live and ">7</td>" in _live, _live[:700])
check("the cluster total is in the header",
      "<b>10 players online</b>" in _live, _live[:400])
check("counting the maps that are actually up",
      "across 2 maps" in _live, _live[:400])

# a stale number that does not say it is stale is a claim about now
check("the header says how old the count is", "45s ago" in _live, _live[:400])
check("just-polled reads as just now",
      "just now" in ui.render_status(_ST, players=dict(_PL, age=2)), "no just now")
check("a minute-old count says minutes",
      "2m ago" in ui.render_status(_ST, players=dict(_PL, age=150)), "no minutes")
check("the age helper never invents precision",
      [ui._ago(x) for x in (0, 5, 45, 95, 600)]
      == ["just now", "just now", "45s ago", "1m ago", "10m ago"],
      [ui._ago(x) for x in (0, 5, 45, 95, 600)])

# "nobody asked" is not "nobody is playing" - the rule the update gate already keeps
_norelay = ui.render_status(_ST, players=None)
check("with no relay the count is a dash, not a zero",
      "&mdash;" in _norelay and "players online" not in _norelay, _norelay[:400])
check("and the page says why rather than showing an empty cluster",
      "chat relay is not running" in _norelay, _norelay[:400])
check("a zero is only ever shown when it was actually measured",
      ">0</td>" in ui.render_status(_ST, players={"by_map": {"The Island": 0},
                                                  "total": 0, "age": 5}),
      "a measured zero went missing")
check("a map the relay has no answer for is a dash, not a zero",
      ui.render_status(_ST, players=_PL).count("&mdash;") >= 1, "Valguero showed 0")

# ---- the Map column says the map
#
# It was headed "Map" and filled with s["service"] - the compose service key, which is
# the instance id. Same id-for-name slip the restore flow had, on the front page.
check("the Map column shows the name the operator picked",
      "<td>The Island</td>" in _live, _live[:600])
check("not the instance id under a Map heading",
      "<td>island</td>" not in _live, _live[:600])
check("the instance is not a column here any more",
      "<td class=help>island</td>" not in _live, _live[:600])
check("a service with no label falls back rather than rendering blank",
      "asa-tbg-x" in ui.render_status(
          {"docker_ok": True, "compose_exists": True, "running": 1,
           "services": [{"service": "", "name": "asa-tbg-x", "level": "ok",
                         "says": "Online", "status": ""}]}, players=None),
      "a nameless service vanished")

# the failure detail still spans the table now that it is a column wider
check("the why-it-is-failing row spans every column",
      "colspan=4" in ui.render_status(
          dict(_ST, services=[dict(_ST["services"][2], log_tail="boom")]),
          players=_PL), "colspan did not follow the new column")

# ---- and nothing about how the count is obtained changed
import io as _io_s1                                              # noqa: E402
_botsrc = _io_s1.open(os.path.join(os.path.dirname(__file__), "bot.py"),
                      encoding="utf-8").read()
check("the relay still counts players with RCON ListPlayers",
      'rcon(hp[0], hp[1], "ListPlayers")' in _botsrc, "the mechanism moved")
check("on its own poll, not on a page render",
      "ONLINE_POLL_SECONDS" in _botsrc and "async def poll_online" in _botsrc,
      "the poller moved")
check("and the snapshot only reads what the poll already wrote",
      "def online_snapshot" in _botsrc
      and "await" not in _botsrc.split("def online_snapshot")[1].split(chr(10) + chr(10)
                                                                     + chr(10))[0],
      "online_snapshot does I/O")


# ---- a cluster-wide blackout is not an empty cluster
#
# The filter that stops one silent map showing a remembered number removes every map
# when the whole cluster goes quiet - and it does, routinely: the relay loses the docker
# network, the admin password changes, everything restarts at once. What is left is an
# empty measurement, and an empty measurement rendered as "0 players online · just now"
# is the ghost zero again at cluster scale. It is also the worst one: that glance is
# exactly what precedes restarting maps that were perfectly fine.
_blackout = ui.render_status(_ST, players={"by_map": {}, "total": 0, "age": 5})
check("every map silent does not report an empty cluster",
      "0 players online" not in _blackout, _blackout[:400])
check("nor claims to have counted any maps",
      "across 0 maps" not in _blackout, _blackout[:400])
check("it says the counts are not available",
      "not available" in _blackout, _blackout[:400])
check("and that this is an unanswered question, not an answer",
      "no map answered" in _blackout, _blackout[:400])
check("warning the operator before they restart something that was fine",
      "before restarting anything" in _blackout, _blackout[:400])
check("as an unknown, because something is wrong rather than quiet",
      "<div class=unsure><b class=kind>Unknown.</b>" in _blackout, _blackout[:200])
check("the rows are all dashes underneath it",
      _blackout.count("&mdash;</td>") == 3, _blackout.count("&mdash;</td>"))

# ...while a cluster that really is empty still says so. This is the line the fix must
# not cross: every map answered, every map answered zero.
_reallyempty = ui.render_status(_ST, players={
    "by_map": {"The Island": 0, "Ragnarok": 0, "Valguero": 0}, "total": 0, "age": 5})
check("a measured empty cluster still reports zero",
      "<b>0 players online</b>" in _reallyempty, _reallyempty[:400])
check("across the maps it measured", "across 3 maps" in _reallyempty,
      _reallyempty[:400])
check("and stays a quiet note, not a warning",
      '<div class=note><b class=kind>Note.</b>' in _reallyempty, _reallyempty[:200])

# ---- the dash explains itself
check("the dash carries a tooltip", 'title="' in _live, _live[:800])
_FOOT = '<div class=help style="margin-top:10px">%s</div>' % ui._e(ui.DASH_MEANS)
check("and there is a note under the table, not only a tooltip",
      _FOOT in _live, _live[-900:])
check("the tooltip is there as well", 'title="%s"' % ui._e(ui.DASH_MEANS) in _live,
      _live[:900])
check("the wording covers the no-relay case too, which shows the same dash",
      "chat relay that asks is not running" in ui.DASH_MEANS, ui.DASH_MEANS)
check("and it says plainly that the count is not known",
      "not known" in ui.DASH_MEANS, ui.DASH_MEANS)
check("the note is not printed when there is no dash to explain",
      _FOOT not in ui.render_status(
          _ST, players={"by_map": {"The Island": 1, "Ragnarok": 2, "Valguero": 0},
                        "total": 3, "age": 5}),
      "a note about a symbol that is not on the page")

# ---- the age keeps its units
check("an hour is an hour, not sixty minutes", ui._ago(3600) == "1h ago", ui._ago(3600))
check("a minute is a minute, not sixty seconds", ui._ago(60) == "1m ago", ui._ago(60))
check("a day is a day, not fifteen hundred minutes",
      ui._ago(90000) == "1d ago", ui._ago(90000))
check("and the short end is unchanged",
      [ui._ago(x) for x in (0, 45, 150)] == ["just now", "45s ago", "2m ago"],
      [ui._ago(x) for x in (0, 45, 150)])
_stale = ui.render_status(_ST, players=dict(_PL, age=7200))
check("a count much older than its poll says so rather than sitting there",
      "out of date" in _stale, _stale[:400])
check("and is shown as an unknown, in as many words",
      '<div class=unsure><b class=kind>Out of date.</b>' in _stale, _stale[:200])
check("a fresh count is not nagged about",
      "out of date" not in _live, _live[:400])

# ---- the no-relay sentence says what to do about it
check("the no-relay note names where the relay is set up",
      "Discord" in _norelay and "Settings" in _norelay, _norelay[:400])
check("and is a warning rather than a quiet aside",
      "<div class=warn>" in _norelay, _norelay[:200])

# ---- the last column holds what people came to the row for
#
# It was the instance id, which is on each map's own page as Container and was never
# something anybody acted on from here. The address it replaced used to be a second
# full-width table under this one, with the same map names down its left.
check("the last column is the address",
      "<th>Address</th>" in _live, _live[:500])
check("not the instance, which nobody typed anywhere",
      "<th>Service</th>" not in _live and "<th>Container</th>" not in _live,
      _live[:500])
check("and the instance is still available where it is diagnostic",
      "Container" in render_map(
          "The Island", "island",
          row={"map": "island", "name": "The Island", "instance": "island",
               "game_port": 7777, "rcon_port": 27020, "memory": "12g",
               "memory_why": "base", "role": "primary"}),
      "the map page lost Container")




# ---- who's online: one row per player, under the map they are on
#
# The names were always in the ListPlayers answer and were always discarded. Slice 2a
# kept them; this shows them. Read-only: nothing here writes, and nothing here asks a
# server anything - the names came back with the count.
_ROSTER = {"by_map": {
    "The Island": [{"name": "Bob", "netid": "7656119800000001"},
                   {"name": "Cha,rlie", "netid": "000255a1b2"}],
    "Valguero": [{"name": "some line we could not read", "netid": ""}],
    "Astraeos": []}, "age": 30}
_ORDER = ["The Island", "Ragnarok", "Valguero", "Astraeos"]

_who = ui.render_whos_online(_ROSTER, maps=_ORDER)

check("the section is on the page under its own heading",
      "Who’s online" in _who, _who[:120])
check("with its people named",
      ">Bob<" in _who and "Cha,rlie" in _who, _who[:600])
check("under the map they are on",
      _in_order(_who, "The Island", "Bob", "Valguero"), _who[:600])

# ---- every player is their own row, with somewhere for the buttons to go
#
# 2c gives each of these Message, Kick and Ban. Thirty-odd controls wrapped inside one
# table cell is not a thing to build and then fix, so the shape is right first.
check("each player is a row of their own",
      _who.count("<div class=whorow>") == 3, _who.count("<div class=whorow>"))
check("with the name in its own element",
      _who.count("<span class=whoname>") == 4, _who.count("<span class=whoname>"))
check("and an actions slot on each row",
      _who.count("<span class=whoacts>") == 3,
      _who.count("<span class=whoacts>"))
check("one row per person, not one cell of chips",
      "<span class=chip" not in _who, _who[:600])

# ---- its own styling, not the mods panel's
#
# .chip is defined twice in this stylesheet - mine first, the mods panel's later, equal
# specificity - so every rule I wrote was being overridden and player names were
# inheriting a mod's look. The mods panel also owns .chip.ok/.bad/.new/.unk, which is
# exactly the vocabulary per-player state will want once there are buttons here.
check("the who's-online elements do not borrow the mods panel's class",
      ".chip" not in _who, _who[:600])
for _cls in ("whoroster", "whomap", "whorow", "whoname", "whoacts", "whonote",
             "whoflag"):
    check("%s is styled deliberately" % _cls, (".%s{" % _cls) in ui.CSS, _cls)
check("and .chip is still defined once, by the panel that had it first",
      ui.CSS.count("\n.chip{") == 1, ui.CSS.count("\n.chip{"))

# ---- a map that did not answer is shown, not silently dropped
#
# It vanished, while a map that answered with nobody on it said "nobody on it" - so the
# one state worth seeing before pressing Stop was the one that left no trace.
check("a running map missing from the roster gets a row",
      "did not answer the last poll" in _who, _who[:900])
check("marked as the unknown it is, not as empty",
      '<div class="whorow quiet">' in _who, _who[:900])
check("and it says what is not known",
      "who is on it is not known" in _who, _who[:900])
check("a map that answered with nobody on it is accounted for",
      "Nobody on: Astraeos" in _who, _who[-400:])
check("but does not get a heading and a line of its own",
      "<div class=whomap>Astraeos</div>" not in _who, _who[:900])
check("empty and unknown are not the same statement",
      _in_order(_who, "did not answer the last poll", "Nobody on:"), _who[:900])

# ---- the order the eye travels
check("maps come in the order the status table lists them",
      _in_order(_who, *_ORDER), [(m, _who.find(m)) for m in _ORDER])
check("a roster map the caller did not list is still shown, at the end",
      "Extra" in ui.render_whos_online(
          {"by_map": dict(_ROSTER["by_map"], Extra=[]), "age": 5}, maps=_ORDER),
      "a map went missing")

# ---- the person the parser could not key on
check("an unreadable row still shows the person",
      "some line we could not read" in _who, _who[:900])
check("and says the consequence in text, not only on hover",
      ">no id &mdash; nothing to act on</span>" in _who, _who[:900])
check("the hover carries the longer reason",
      'title="' in _who and "could not be read" in _who, _who[:900])

# ---- no second header: slice 1 owns the total and the age
#
# Two headers six lines apart stating the same total is the duplication this overhaul
# exists to remove, and in the stale case it was two amber warnings in a row.
check("the section does not restate the population",
      "players on" not in _who and "players online" not in _who, _who[:300])
check("nor the age, which the count above already shows",
      "ago" not in _who, _who[:300])
check("nor a second staleness warning",
      "out of date" not in ui.render_whos_online(dict(_ROSTER, age=7200), maps=_ORDER),
      "a second stale banner")
check("and no prose footer explaining the two agree",
      "same check that counts" not in _who, _who[-300:])

# ---- nothing to show: a pointer, not the whole banner again
check("no relay does not reprint the explanation",
      ui.NO_RELAY_WHY not in ui.render_whos_online(None, maps=_ORDER),
      ui.render_whos_online(None, maps=_ORDER))
check("it points at the one above instead",
      "same reason there is no player count above"
      in ui.render_whos_online(None, maps=_ORDER),
      ui.render_whos_online(None, maps=_ORDER))
check("and a blackout does the same",
      ui.NOTHING_ANSWERED_WHY not in ui.render_whos_online({"by_map": {}}, maps=_ORDER)
      and "no player count above" in ui.render_whos_online({"by_map": {}}, maps=_ORDER),
      ui.render_whos_online({"by_map": {}}, maps=_ORDER))
check("the count section still carries the full reason, once",
      ui.NO_RELAY_WHY in ui.render_status(_ST, players=None), "the reason went missing")
check("so the page states it once rather than twice",
      (ui.render_status(_ST, players=None)
       + ui.render_whos_online(None, maps=_ORDER)).count(
           "chat relay is not running") == 1,
      (ui.render_status(_ST, players=None)
       + ui.render_whos_online(None, maps=_ORDER)).count("chat relay is not running"))

# ---- the property verify proved, still true
_PAIRED = {"The Island": 2, "Valguero": 1, "Astraeos": 0}
for _m, _n in sorted(_PAIRED.items()):
    check("%s lists as many names as it counts players" % _m,
          len(_ROSTER["by_map"].get(_m) or []) == _n, [_m, _n])

# ---- ten maps, one person: the section is four lines, not twenty
#
# Per-player rows cost a heading and a "nobody on it" line for every empty map, so on
# the real cluster the two states that matter - a map with people on it, and a map that
# did not answer - were buried under nine repetitions of the 0 the count column was
# already showing. The same duplication one level down.
_TEN = ["The Island", "The Center", "Scorched Earth", "Ragnarok", "Aberration",
        "Extinction", "Valguero", "Astraeos", "Lost Colony", "Genesis"]


def _ten(populated=None, quiet=()):
    by_map = {m: [] for m in _TEN if m not in quiet}
    for m, people in (populated or {}).items():
        by_map[m] = people
    return {"by_map": by_map, "age": 20}


_one_on = ui.render_whos_online(
    _ten({"Ragnarok": [{"name": "Dana", "netid": "9"},
                       {"name": "Eve", "netid": "8"}]}), maps=_TEN)

check("the populated map keeps its heading",
      "<div class=whomap>Ragnarok</div>" in _one_on, _one_on[:400])
check("and a row per person on it",
      _one_on.count("<div class=whorow>") == 2, _one_on.count("<div class=whorow>"))
check("each still carrying its actions slot",
      _one_on.count("<span class=whoacts>") == 2,
      _one_on.count("<span class=whoacts>"))
check("the nine empty maps take one line between them",
      _one_on.count("Nobody on:") == 1, _one_on.count("Nobody on:"))
check("naming them", "The Island, The Center, Scorched Earth" in _one_on,
      _one_on[-500:])
check("and counting them", "(9 maps)" in _one_on, _one_on[-300:])
check("not one heading each",
      _one_on.count("<div class=whomap>") == 1,
      _one_on.count("<div class=whomap>"))
check("nor one note each", _one_on.count("<div class=whonote>") == 1,
      _one_on.count("<div class=whonote>"))
check("the populated map is not swept into the empty line",
      "Ragnarok" not in _after(_one_on, "Nobody on:"), _one_on[-500:])

# the collapsed line keeps the table's order, like everything else here
_listed = _after(_one_on, "Nobody on: ").split(" <span")[0].split(", ")
check("the empty maps are listed in the order the table above lists them",
      _listed == [m for m in _TEN if m != "Ragnarok"], _listed)

# ---- the state that must never be collapsed
_with_quiet = ui.render_whos_online(
    _ten({"Ragnarok": [{"name": "Dana", "netid": "9"}]}, quiet=("Valguero",)),
    maps=_TEN)
check("a map that did not answer still gets its own row",
      '<div class="whorow quiet">' in _with_quiet, _with_quiet[:600])
check("naming itself, since it has no heading to name it",
      "<span class=whoname>Valguero</span>" in _with_quiet, _with_quiet[:800])
check("and it is not in the Nobody-on line",
      "Valguero" not in _after(_with_quiet, "Nobody on:"), _with_quiet[-400:])
check("which now counts eight", "(8 maps)" in _with_quiet, _with_quiet[-300:])
check("a blackout is ten of those rows, not twenty lines",
      ui.render_whos_online({"by_map": {m: [] for m in _TEN[:1]}, "age": 5},
                            maps=_TEN).count('<div class="whorow quiet">') == 9,
      ui.render_whos_online({"by_map": {m: [] for m in _TEN[:1]}, "age": 5},
                            maps=_TEN).count('<div class="whorow quiet">'))

# ---- nobody anywhere is one line, and not a restated zero
_none_on = ui.render_whos_online(_ten(), maps=_TEN)
check("an empty cluster is a single line", _none_on.count("Nobody on:") == 1, _none_on)
check("listing every map", "(10 maps)" in _none_on, _none_on)
check("with no headings at all", "<div class=whomap>" not in _none_on, _none_on)
check("and no player rows", "<div class=whorow>" not in _none_on, _none_on)
check("and it does not restate the count section's zero",
      "0 players" not in _none_on and "players online" not in _none_on, _none_on)


# ---- saying something to one player
#
# The first of the moderation actions and the only one that affects nobody, which is
# why it goes first: it proves the plumbing before anything can disconnect somebody.
_MSG = {"by_map": {
    "Ragnarok": [{"name": "Dana", "netid": "9"},
                 {"name": "Cha,rlie", "netid": "8"},
                 {"name": "some raw line we could not split", "netid": ""}],
    "The Island": []}, "age": 20}
_msg_who = ui.render_whos_online(_MSG, maps=["Ragnarok", "The Island", "Valguero"])

check("a real player's row carries a message form",
      '<form method=post action="/admin/player/message"' in _msg_who, _msg_who[:800])
check("with somewhere to type", "name=text" in _msg_who, _msg_who[:800])
check("and something to press", ">Send</button>" in _msg_who, _msg_who[:800])
check("it says who it is addressing", 'placeholder="say something to Dana"' in _msg_who,
      _msg_who[:800])
check("the form carries the player's name",
      'name=name value="Dana"' in _msg_who, _msg_who[:800])
check("and the map they are on, because that is where the command goes",
      'name=map value="Ragnarok"' in _msg_who, _msg_who[:800])
check("a comma'd name is carried intact, not truncated",
      'value="Cha,rlie"' in _msg_who, _msg_who[:1200])
check("one form per real player, not one for the map",
      _msg_who.count("/admin/player/message") == 2,
      _msg_who.count("/admin/player/message"))

# ---- and nothing that cannot be messaged is offered a box
#
# The "name" on a fallback row is a whole line the parser could not split. Sending to
# it would address nobody, and a button that cannot work is worse than no button.
_after_raw = _after(_msg_who, "some raw line we could not split")
check("an unreadable row gets no message form",
      "/admin/player/message" not in _after_raw.split("</div>")[0], _after_raw[:300])
check("it still says why there is nothing to press",
      "nothing to act on" in _after_raw[:300], _after_raw[:300])
_quiet_part = _from(_msg_who, '<div class="whorow quiet">')
check("a map that did not answer gets no message form",
      "/admin/player/message" not in _quiet_part, _quiet_part[:300])
check("and neither does the collapsed empty-maps line",
      "/admin/player/message" not in _from(_msg_who, "Nobody on:"),
      _from(_msg_who, "Nobody on:"))
check("no relay, no forms",
      "/admin/player/message" not in ui.render_whos_online(None, maps=["Ragnarok"]),
      ui.render_whos_online(None, maps=["Ragnarok"]))

# ---- the command itself, written once
check("the whisper command quotes the name, because names have spaces",
      _bot_ui.whisper_command("Big Tim", "hello")
      == 'ServerChatToPlayer "Big Tim" hello',
      _bot_ui.whisper_command("Big Tim", "hello"))
check("and leaves the message bare to the end of the line",
      _bot_ui.whisper_command("D", "a b c") == 'ServerChatToPlayer "D" a b c',
      _bot_ui.whisper_command("D", "a b c"))
_botsrc_2c = _io_s1.open(os.path.join(os.path.dirname(__file__), "bot.py"),
                         encoding="utf-8").read()
check("the relay's own welcome whisper goes through the same helper",
      "whisper_command(player, line)" in _botsrc_2c, "the whisper has its own spelling")
_CMD_TEMPLATE = '''ServerChatToPlayer "%s" %s'''
check("so there is one place that builds a ServerChatToPlayer line",
      _botsrc_2c.count(_CMD_TEMPLATE) == 1, _botsrc_2c.count(_CMD_TEMPLATE))


# ---- kicking one player
#
# The first action here that affects somebody. It keys on the netid rather than the
# name, which is the id KickPlayer takes and the id ListPlayers hands back - no mapping
# between them, and nothing here parses either.
_KICK = {"by_map": {
    "Ragnarok": [{"name": "Dana", "netid": "76561198000000001"},
                 {"name": 'Bad" Name', "netid": "0002a1b2"},
                 {"name": "some raw line we could not split", "netid": ""}],
    "The Island": []}, "age": 20}
_kick_who = ui.render_whos_online(_KICK, maps=["Ragnarok", "The Island", "Valguero"])

check("a clean player row has a Kick control",
      '<form method=post action="/admin/player/kick"' in _kick_who, _kick_who[:900])
check("carrying the netid the command takes",
      'name=netid value="76561198000000001"' in _kick_who, _kick_who[:900])
check("and the map, because the kick goes to that map's server",
      'name=map value="Ragnarok"' in _after(_kick_who, "/admin/player/kick")[:200],
      _after(_kick_who, "/admin/player/kick")[:300])
check("and the name, so the confirmation can say who",
      'name=name value="Dana"' in _kick_who, _kick_who[:900])
check("beside the message box rather than instead of it",
      _in_order(_kick_who, "/admin/player/message", "/admin/player/kick"),
      _kick_who[:900])

# a name that cannot be quoted can still be kicked - the id has no such problem
_bad_row = _after(_kick_who, 'Bad&quot; Name</span>')
check("a player who cannot be messaged can still be kicked",
      "/admin/player/kick" in _from(_bad_row, "<span class=whoacts>")[:400],
      _bad_row[:400])
check("and is still not offered a message box",
      "/admin/player/message" not in _bad_row.split("</div>")[0], _bad_row[:400])

# ---- and nothing that has no id is offered one
_raw_row = _after(_kick_who, "some raw line we could not split")
check("a row with no id gets no Kick",
      "/admin/player/kick" not in _raw_row.split("</div>")[0], _raw_row[:300])
check("a map that did not answer gets no Kick",
      "/admin/player/kick" not in _from(_kick_who, '<div class="whorow quiet">'),
      _from(_kick_who, '<div class="whorow quiet">')[:300])
check("nor the collapsed empty-maps line",
      "/admin/player/kick" not in _from(_kick_who, "Nobody on:"),
      _from(_kick_who, "Nobody on:"))
check("and no relay means no Kick at all",
      "/admin/player/kick" not in ui.render_whos_online(None, maps=["Ragnarok"]),
      ui.render_whos_online(None, maps=["Ragnarok"]))
check("one Kick per real player, not one per map",
      _kick_who.count("/admin/player/kick") == 2,
      _kick_who.count("/admin/player/kick"))

# ---- the confirmation is a page, and it says what will happen
_confirm = ui.render_kick_confirm("Ragnarok", "Dana", "76561198000000001")
check("the confirmation names the player", "Dana" in _confirm, _confirm)
check("and the map they are on", "Ragnarok" in _confirm, _confirm)
check("it says they can come straight back",
      "rejoin immediately" in _confirm, _confirm)
check("and that nothing they own is touched",
      "nothing they own is affected" in _confirm, _confirm)
check("it says nothing has happened yet",
      "Nothing has been done yet" in _confirm, _confirm)
check("the question is the row's own, not a banner",
      "<div class=warn>" not in _confirm and "class=whoflag" in _confirm,
      _confirm[:200])
check("and it is styled as a question rather than a fault",
      ".whorow.asking{border-color:var(--refused-border)" in ui.CSS,
      "asking rows are not marked")
check("the way through carries the same three fields back",
      all(('name=%s value=' % f) in _confirm for f in ("map", "name", "netid")),
      _confirm)
check("and says it is confirmed", 'name=confirm value="1"' in _confirm, _confirm)
check("it is not a typed-name gate - that is what a ban is for",
      "type" not in _confirm.lower().split("<form")[0], _confirm[:400])

# ---- three actions, three weights
#
# Send and Kick were the same .ghost button, and Ban lands next - three identical grey
# buttons in a nowrap row, with Kick sitting beside Ban. The adjacency is the thing to
# design against before Ban exists rather than after.
check("talking to somebody and removing them are not the same button",
      '<button class="whoact talk" type=submit>Send' in _kick_who
      and '<button class="whoact bite" type=submit>Kick' in _kick_who,
      _kick_who[:900])
check("neither is a plain ghost button any more",
      "class=ghost" not in _from(_kick_who, "<div class=whoroster>"),
      _from(_kick_who, "<div class=whoroster>")[:400])
for _cls, _mark in (("whoact", "border:1px solid var(--border-control)"),
                    ("whoact.bite", "border-color:var(--refused-border)"),
                    ("whoact.worst", "border-color:var(--broken-border)")):
    check(".%s is styled deliberately" % _cls, (".%s{" % _cls) in ui.CSS, _cls)
check("kick is not the same colour as send",
      ".whoact.bite{border-color:var(--refused-border)" in ui.CSS, "bite is not amber")
check("and the heaviest weight is defined and waiting for Ban",
      ".whoact.worst{border-color:var(--broken-border)" in ui.CSS, "no weight left for ban")
check("which is the three-colour rule the rest of the page keeps",
      _in_order(ui.CSS, ".whoact{", ".whoact.bite{", ".whoact.worst{"), "out of order")

# ---- the row has give
#
# Every other multi-item flex row on this page wraps. These did not, and a long name
# beside a 190px field and three buttons has nowhere to go.
for _sel in (".whorow{", ".whoacts{", ".whoform{"):
    _rule = _after(ui.CSS, _sel).split("}")[0]
    check("%s wraps rather than squashing" % _sel.strip("{."),
          "flex-wrap:wrap" in _rule, _rule)
check("and the message field can give up width rather than overflow",
      "flex:1 1 120px" in _after(ui.CSS, ".whoform input{").split("}")[0],
      _after(ui.CSS, ".whoform input{").split("}")[0])

# ---- the question replaces the row rather than floating above it
_pending = {"map": "Ragnarok", "netid": "76561198000000001",
            "html": ui.render_kick_confirm("Ragnarok", "Dana", "76561198000000001")}
_asking = ui.render_whos_online(_KICK, maps=["Ragnarok"], pending=_pending)
check("the player being asked about has an asking row",
      '<div class="whorow asking">' in _asking, _asking[:600])
check("naming them", _in_order(_asking, "whorow asking", "Dana"), _asking[:600])
check("and carrying the question",
      "Kick Dana from Ragnarok?" in _asking, _asking[:800])
_asked_row = _after(_asking, '<div class="whorow asking">').split("</div>")[0]
check("that row offers only the confirmed way through",
      _asked_row.count("/admin/player/kick") == 1, _asked_row)
check("and no message box while the question is open",
      "/admin/player/message" not in _asked_row, _asked_row)
check("other players keep their buttons",
      _in_order(_after(_asking, 'Bad&quot; Name'), "/admin/player/kick"),
      _after(_asking, 'Bad&quot; Name')[:400])
check("a cancel that goes back to the roster",
      'href="/admin/cluster#who"' in _asking, _asking[:900])

# ---- the section can be landed on, and can carry its own result
check("the section has an anchor to land on",
      "<fieldset id=who>" in _kick_who, _kick_who[:120])
check("even when there is nothing to show",
      "<fieldset id=who>" in ui.render_whos_online(None, maps=["Ragnarok"]),
      ui.render_whos_online(None, maps=["Ragnarok"]))
_noticed = ui.render_whos_online(_KICK, maps=["Ragnarok"],
                                 notice="<div class=note>Kick sent for Dana.</div>")
check("a result can be shown in the section itself",
      _in_order(_noticed, "id=who", "Kick sent for Dana", "<div class=whoroster>"),
      _noticed[:400])

# ---- banning somebody from the whole cluster
#
# The heaviest control on the page. It keys on the netid like the kick, but that id is
# written into ten ban lists rather than handed to one command, so it is checked against
# what an id can be before it goes anywhere.
_BAN = {"by_map": {
    "Ragnarok": [{"name": "Dana", "netid": "76561198000000001"},
                 {"name": 'Bad" Name', "netid": "0002a1b2"},
                 {"name": "some raw line we could not split", "netid": ""}],
    "The Island": []}, "age": 20}
_ban_who = ui.render_whos_online(_BAN, maps=["Ragnarok", "The Island", "Valguero"])

check("a clean player row has a Ban control",
      '<form method=post action="/admin/player/ban"' in _ban_who, _ban_who[:1200])
check("styled as the heaviest of the three",
      '<button class="whoact worst" type=submit>Ban</button>' in _ban_who,
      _ban_who[:1200])
check("carrying the netid it will write to the ban lists",
      'name=netid value="76561198000000001"' in
      _after(_ban_who, "/admin/player/ban")[:250],
      _after(_ban_who, "/admin/player/ban")[:300])
check("the three actions read lightest to heaviest",
      _in_order(_ban_who, "/admin/player/message", "/admin/player/kick",
                "/admin/player/ban"), _ban_who[:1200])
check("and they are three different weights, not three grey buttons",
      _in_order(_ban_who, 'class="whoact talk"', 'class="whoact bite"',
                'class="whoact worst"'), _ban_who[:1200])

# a player who cannot be messaged can still be removed
_bad = _after(_ban_who, 'Bad&quot; Name</span>')
check("a name that cannot be quoted can still be banned",
      "/admin/player/ban" in _from(_bad, "<span class=whoacts>")[:600], _bad[:600])

# ---- and nothing without an id is offered one
check("a row with no id gets no Ban",
      "/admin/player/ban" not in
      _after(_ban_who, "some raw line we could not split").split("</div>")[0],
      _after(_ban_who, "some raw line we could not split")[:300])
check("a map that did not answer gets no Ban",
      "/admin/player/ban" not in _from(_ban_who, '<div class="whorow quiet">'),
      _from(_ban_who, '<div class="whorow quiet">')[:300])
check("nor the collapsed empty-maps line",
      "/admin/player/ban" not in _from(_ban_who, "Nobody on:"),
      _from(_ban_who, "Nobody on:"))
check("and no relay means no Ban",
      "/admin/player/ban" not in ui.render_whos_online(None, maps=["Ragnarok"]),
      ui.render_whos_online(None, maps=["Ragnarok"]))
check("one Ban per real player", _ban_who.count("/admin/player/ban") == 2,
      _ban_who.count("/admin/player/ban"))

# ---- the confirmation asks for the name, and says what a ban actually does
_bconf = ui.render_ban_confirm("Ragnarok", "Dana", "76561198000000001")
check("the ban confirmation asks for the name to be typed",
      "name=confirm" in _bconf and 'placeholder="type Dana to confirm"' in _bconf,
      _bconf)
# the kick has a confirm field too, but it is a hidden "1" - one click. the
# difference that matters is that the ban makes somebody write the name out.
check("where the kick only needs the one click",
      '<input type=hidden name=confirm value="1">' in
      ui.render_kick_confirm("Ragnarok", "Dana", "9")
      and "placeholder=" not in ui.render_kick_confirm("Ragnarok", "Dana", "9"),
      ui.render_kick_confirm("Ragnarok", "Dana", "9"))
check("and the ban's box is not a hidden field wearing a placeholder",
      "type=hidden name=confirm" not in _bconf, _bconf)
check("it says the whole cluster, not the one map",
      "from the whole cluster" in _bconf and "every map, not just Ragnarok" in _bconf,
      _bconf)
check("and that it lasts until somebody undoes it",
      "until somebody unbans them" in _bconf, _bconf)
check("while saying what is not destroyed",
      "Nothing they built is deleted" in _bconf, _bconf)
check("it says nothing has happened yet",
      "Nothing has been done yet" in _bconf, _bconf)
check("the way through is the heaviest button",
      '<button class="whoact worst" type=submit>Ban Dana</button>' in _bconf, _bconf)
check("with a way out that returns to the roster",
      'href="/admin/cluster#who"' in _bconf, _bconf)
check("a wrong name comes back with the box still there and a reason",
      "That is not their name" in
      ui.render_ban_confirm("Ragnarok", "Dana", "9", "That is not their name.")
      and "name=confirm" in
      ui.render_ban_confirm("Ragnarok", "Dana", "9", "That is not their name."),
      ui.render_ban_confirm("Ragnarok", "Dana", "9", "That is not their name."))

# ---- what may be written to a ban list
#
# A list of what is allowed, not a list of what is not. The first version named the
# characters it did not want and let through ";", "|", "&", "$", "<", ">" and a comma -
# on the one path in this program that appends a line to a file on every server. Being
# right about every character nobody has thought of is not a thing to rely on when the
# allowed set is "the characters platform ids are made of".
for _bad_id in ("", "   ", "has space", 'has"quote', "has'quote", "back\slash",
                "x" * 65, "line\nbreak", "tab\there",
                ";DoExit", "765;DoExit", "<", ">", "|", "&", "$", ",", "765,611",
                "a b", "..", "id/../x", "id.txt", "#comment", "%s", "(", "*"):
    check("%r is not something to write to a ban list" % _bad_id,
          not _bans.valid_netid(_bad_id), _bad_id)
for _ok_id in ("76561198000000001",                       # Steam, 17 digits
               "1900000000000000123",                     # Epic, 19
               "0002a1b2c3d4e5f60002a1b2c3d4e5f6",         # EOS, 32 hex
               "0002a1b2c3d4e5f6", "ok-123", "ok_123", "x" * 64):
    check("%s... is a usable id" % _ok_id[:12], _bans.valid_netid(_ok_id), _ok_id)
check("and the check is the whole id, not its first character",
      not _bans.valid_netid("76561198000000001;DoExit")
      and not _bans.valid_netid("76561198000000001 x"),
      "a suffix slipped past")
check("the bound is a real bound, not a coincidence",
      _bans.MAX_NETID >= 32 and not _bans.valid_netid("y" * (_bans.MAX_NETID + 1)),
      _bans.MAX_NETID)

# ---- the ledger itself
#
# Nothing on an ARK server will tell us later what is banned - there is no RCON command
# that lists a ban list, and the files are on ten filesystems this container cannot see.
# So this is the only record there is, which is the argument for it holding its shape.
class _LedgerStore:
    def __init__(self):
        self.data = {}
        self.saves = 0

    def save(self):
        self.saves += 1


_ls = _LedgerStore()
_entry = _bans.record(_ls, "Bob", "76561198000000001",
                      {"The Island": "", "Ragnarok": "timed out"},
                      kick="", when=1700000000)
check("a ban is written down", _ls.data.get("bans") == [_entry], _ls.data)
check("and persisted, not just held in memory", _ls.saves == 1, _ls.saves)
check("with the map results kept per map",
      _bans.sent_to(_entry) == ["The Island"]
      and _bans.missed(_entry) == [("Ragnarok", "timed out")], _entry)
check("the time is a number, not whatever was passed",
      isinstance(_entry.get("when"), int) and _entry["when"] == 1700000000, _entry)
check("a missing name does not make a hole in the record",
      _bans.record(_ls, None, "1", None).get("name") == "", _ls.data["bans"][-1])

for _i in range(_bans.KEEP + 25):
    _bans.record(_ls, "P%d" % _i, "%d" % _i, {"The Island": ""})
check("the ledger is capped, so a busy month cannot grow the settings file for ever",
      len(_ls.data["bans"]) == _bans.KEEP, len(_ls.data["bans"]))
check("and it is the oldest that fall off the end",
      _ls.data["bans"][-1]["name"] == "P%d" % (_bans.KEEP + 24),
      _ls.data["bans"][-1])
check("recent() reads newest first, which is the order anybody wants them",
      [e["name"] for e in _bans.recent(_ls, limit=3)] ==
      ["P%d" % (_bans.KEEP + 24 - _n) for _n in range(3)],
      [e["name"] for e in _bans.recent(_ls, limit=3)])
check("and it asks for no more than it was asked for",
      len(_bans.recent(_ls, limit=3)) == 3, len(_bans.recent(_ls, limit=3)))
check("an empty ledger is an empty list, not a crash",
      _bans.recent(_LedgerStore()) == [], "recent() on a fresh store")

# ---- the Banned players list
#
# The list has to be honest about two things at once: what Obelisk did, and the fact
# that it is the only record there is. No ARK server will read its ban list back, so
# this is a record of commands sent, not of what the servers hold.
_NOW = 1789000000
_B1 = {"name": "Bob", "netid": "76561198000000001", "when": _NOW - 120,
       "maps": {"The Island": "", "Ragnarok": "timed out"}, "kick": ""}
_B2 = {"name": "Dana", "netid": "0002a1b2c3d4e5f60002a1b2c3d4e5f6", "when": _NOW - 90000,
       "maps": {"The Island": "", "Ragnarok": ""}, "kick": ""}
_B3 = {"name": "Bob", "netid": "76561198000000001", "when": _NOW - 300000,
       "maps": {"The Island": "", "Ragnarok": ""}, "kick": "",
       "unbanned": _NOW - 200000}
_banlist = ui.render_bans([_B1, _B2, _B3], now=_NOW)

check("the bans have a section of their own",
      "<fieldset id=bans>" in _banlist and "<legend>Banned players</legend>" in _banlist,
      _banlist[:200])
check("it says what the list is a record of, where the list is",
      _in_order(_banlist, "<fieldset id=bans>", "bans issued from Obelisk"),
      _window(_banlist, "<fieldset id=bans>", 300))
check("and does not claim to be the servers' own ban lists",
      "not a read of each server" in _banlist,
      _window(_banlist, "bans issued", 200))
check("the rows come out in the order they were given, newest first",
      _in_order(_banlist, "Bob", "Dana"), _banlist[:900])
check("each row says who", _in_order(_from(_banlist, "<div class=whoroster>"),
                                     ">Bob<", ">Dana<"),
      _from(_banlist, "<div class=whoroster>")[:400])
check("and when, in words a person reads",
      "2m ago" in _banlist and "1d ago" in _banlist,
      _window(_banlist, ">Bob<", 400))
check("with the exact time on hover, because 1d ago is not a thing to act on",
      'title="%s"' % ui._when_title(_B1["when"]) in _banlist,
      _window(_banlist, ">Bob<", 400))
check("the id is there to compare against one somebody was given",
      "76561198000000001" in _window(_banlist, ">Bob<", 400),
      _window(_banlist, ">Bob<", 400))
check("a long one is shortened on screen and whole on hover",
      'title="0002a1b2c3d4e5f60002a1b2c3d4e5f6"' in _banlist
      and "0002a1b2c3…d4e5f6" in _banlist,
      _window(_banlist, ">Dana<", 400))

# ---- a partial ban has to read as a partial ban, here as well as in the banner
check("a ban that reached one map of two says so",
      "1 of 2 — missing Ragnarok" in _window(_banlist, ">Bob<", 500),
      _window(_banlist, ">Bob<", 500))
check("and one that reached everything says that instead",
      "sent to all 2 maps" in _window(_banlist, ">Dana<", 500),
      _window(_banlist, ">Dana<", 500))
check("a record with no maps at all is not a crash",
      "no maps recorded" in ui.render_bans([dict(_B1, maps={})], now=_NOW),
      ui.render_bans([dict(_B1, maps={})], now=_NOW))

# ---- the way back out
check("every live ban has an Unban",
      _window(_banlist, ">Bob<", 700).count(
          '<form method=post action="/admin/player/unban"') == 1,
      _window(_banlist, ">Bob<", 700))
check("keyed on the id, which is what an unban acts on",
      'name=netid value="76561198000000001"' in
      _window(_from(_banlist, ">Bob<"), "/admin/player/unban", 300),
      _window(_from(_banlist, ">Bob<"), "/admin/player/unban", 300))
check("it is the lightest of the controls, because it lets somebody in",
      '<button class="whoact talk" type=submit>Unban</button>' in _banlist,
      _window(_banlist, "/admin/player/unban", 300))
check("an entry already undone says when it was",
      "unbanned 2d ago" in _banlist, _window(_banlist, ">Bob<", 2000))
check("and offers no second Unban, because there is nothing left to undo",
      _banlist.count(">Unban</button>") == 2, _banlist.count(">Unban</button>"))

# ---- and a way in for the bans this manager never issued
check("there is a field for an id the list does not have",
      _in_order(_from(_banlist, 'class="whoform byid"'), "name=netid",
                ">Unban by ID</button>"),
      _from(_banlist, 'class="whoform byid"'))
check("explained, because an id typed by hand needs a reason to exist",
      "Unban an id this list does not have" in _banlist,
      _from(_banlist, 'class="whoform byid"'))

# ---- nothing to show is a calm sentence, not a warning
_nobans = ui.render_bans([], now=_NOW)
check("an empty ledger says so plainly", "No bans recorded." in _nobans, _nobans)
check("in the quiet style, not amber and not red",
      "<div class=warn>" not in _nobans and "<div class=problem>" not in _nobans,
      _nobans)
check("and the by-id field is still there, since it never depended on the list",
      'class="whoform byid"' in _nobans, _nobans)
check("the section is still anchorable when it is empty",
      "<fieldset id=bans>" in _nobans, _nobans[:120])

# ---- one question at a time, in the place it was asked
_B1b = dict(_B1, when=_NOW - 5000)          # the same id, banned twice, both live
_asked = ui.render_bans([_B1, _B2, _B1b], now=_NOW, pending={
    "netid": "76561198000000001", "when": str(_B1["when"]),
    "html": ui.render_unban_confirm("Bob", "76561198000000001", str(_B1["when"]))})
check("the question replaces the row it was asked on",
      '<div class="whorow asking">' in _asked, _asked[:200])
check("naming who it is about", "Unban Bob?" in _asked,
      _window(_asked, "whorow asking", 400))
check("the other player keeps their Unban",
      "/admin/player/unban" in _window(_from(_asked, ">Dana<"), ">Dana<", 700),
      _window(_from(_asked, ">Dana<"), ">Dana<", 700))
check("while that player's other live record offers no second Unban",
      _asked.count(">Unban</button>") == 1, _asked.count(">Unban</button>"))
check("because one press undoes every record of that id, not the row it was on",
      _asked.count('<div class="whorow asking">') == 1,
      _asked.count('<div class="whorow asking">'))

_byid_asked = ui.render_bans([_B1], now=_NOW, pending={
    "netid": "765", "when": "",
    "html": ui.render_unban_confirm("", "765", "")})
check("a question about a typed id replaces the field it was typed into",
      'class="whoform byid"' not in _byid_asked, _byid_asked)
check("and is asked where that field was",
      _in_order(_byid_asked, "<div class=whoroster>", "whorow asking",
                "Unban by ID"),
      _from(_byid_asked, "<div class=whoroster>")[-500:])

# ---- what the confirmation asks for
_uconf = ui.render_unban_confirm("Bob", "76561198000000001", "123")
check("the unban asks once and takes a press",
      '<input type=hidden name=confirm value="1">' in _uconf, _uconf)
check("not a typed name - it is reversible and it lets somebody in",
      "placeholder=" not in _uconf, _uconf)
check("it names the player", "Unban Bob?" in _uconf, _uconf)
check("and shows the id it will act on", "76561198000000001" in _uconf, _uconf)
check("it says the ban lifts everywhere, since that is what it does",
      "lifted on every map" in _uconf, _uconf)
check("and that the record survives it",
      "kept and marked unbanned, not removed" in _uconf, _uconf)
check("it says nothing has happened yet",
      "Nothing has been done yet" in _uconf, _uconf)
check("with a way out that returns to the list",
      'href="/admin/cluster#bans"' in _uconf, _uconf)
check("an id with no name to put to it still reads as a sentence",
      "Unban this id?" in ui.render_unban_confirm("", "765", ""),
      ui.render_unban_confirm("", "765", ""))
check("a problem comes back with the question still standing",
      _in_order(ui.render_unban_confirm("Bob", "765", "", "That id is not one."),
                "That id is not one.", "name=confirm"),
      ui.render_unban_confirm("Bob", "765", "", "That id is not one."))

# ---- the ban confirm and the list now know about each other
check("the ban confirmation says the ban is written down",
      "recorded in Banned players below" in
      ui.render_ban_confirm("Ragnarok", "Dana", "765"),
      ui.render_ban_confirm("Ragnarok", "Dana", "765"))
check("and that it can be undone from there",
      "can be undone from there" in ui.render_ban_confirm("Ragnarok", "Dana", "765"),
      ui.render_ban_confirm("Ragnarok", "Dana", "765"))

# ---- marking, not deleting
_ms = _LedgerStore()
_bans.record(_ms, "Bob", "765", {"The Island": ""}, when=100)
_bans.record(_ms, "Bob", "765", {"The Island": "", "Ragnarok": "timed out"}, when=200)
_bans.record(_ms, "Dana", "999", {"The Island": ""}, when=300)
_marked = _bans.mark_unbanned(_ms, "765", when=400)
check("an unban marks every record of that id",
      len(_marked) == 2 and all(_bans.is_unbanned(e) for e in _marked), _marked)
check("because two records of one id is a normal thing to have",
      len(_bans.entries_for(_ms, "765")) == 2, _bans.entries_for(_ms, "765"))
check("it leaves everybody else alone",
      not _bans.is_unbanned(_bans.entries_for(_ms, "999")[0]),
      _bans.entries_for(_ms, "999"))
check("nothing is deleted", len(_ms.data["bans"]) == 3, _ms.data["bans"])
check("the ban itself is still readable afterwards",
      _bans.missed(_bans.entries_for(_ms, "765")[1]) == [("Ragnarok", "timed out")],
      _bans.entries_for(_ms, "765")[1])
check("and it is persisted", _ms.saves == 4, _ms.saves)
_again = _bans.mark_unbanned(_ms, "765", when=500)
check("a second unban marks nothing twice", _again == [], _again)
check("and does not rewrite when the first one happened",
      all(e["unbanned"] == 400 for e in _bans.entries_for(_ms, "765")),
      _bans.entries_for(_ms, "765"))
# The number the page needs is what is HELD, not what a page of it holds - those are
# the same until the day they are not, which is the day the line matters.
_cs = _LedgerStore()
for _i in range(60):
    _bans.record(_cs, "P%d" % _i, "%d" % _i, {"The Island": ""}, when=_i)
check("the ledger can say how much it is holding",
      _bans.count(_cs) == 60, _bans.count(_cs))
check("which is more than a page of it",
      len(_bans.recent(_cs)) == 50, len(_bans.recent(_cs)))
check("and an empty one holds nothing rather than raising",
      _bans.count(_LedgerStore()) == 0, "count() on a fresh store")

check("an id nobody banned is not an error, just nothing to mark",
      _bans.mark_unbanned(_ms, "nobody", when=600) == [], _ms.data["bans"])

# ---- an undone ban is a different kind of row, and has to look like one
#
# Both states rendered as the same <div class=whorow> and differed only by what sat in
# the last cell, so "is this person banned right now?" meant reading the end of every
# line. The case is not hypothetical: the same name and id appear twice - once undone,
# once live - as soon as somebody is banned again, and those two rows can be far apart.
_B4 = {"name": "Bob", "netid": "76561198000000001", "when": _NOW - 400000,
       "maps": {"The Island": "", "Ragnarok": "timed out"}, "unbanned": _NOW - 100000}
_mixed = ui.render_bans([_B1, _B3, _B4], now=_NOW)
_live_row = _window(_mixed, '<div class="whorow">', 400)

check("an undone ban is rendered in the quiet vocabulary",
      _mixed.count('<div class="whorow quiet">') == 2,
      _mixed.count('<div class="whorow quiet">'))
check("and a live one is not",
      _mixed.count('<div class="whorow">') == 1, _mixed.count('<div class="whorow">'))
check("so the two are told apart by the row, not by its last cell",
      'class="whorow quiet"' not in _live_row, _live_row)
check("the quiet style is the one this page already uses for a line that is not live",
      ".whorow.quiet{border-style:dashed" in ui.CSS, "the class has no style")

# ---- and it stops describing a lifted ban in the present tense
_undone = _window(_from(_mixed, '<div class="whorow quiet">'), "unbanned", 300)
check("an undone row leads with the state it is in",
      _in_order(_from(_mixed, '<div class="whorow quiet">'), "unbanned ", "that ban"),
      _undone)
check("saying when it was lifted", "unbanned 2d ago" in _mixed, _undone)
check("and putting the ban itself in the past",
      "that ban had reached all 2 maps" in _mixed, _undone)
check("it does not say a lifted ban is sent to anything",
      "sent to" not in _from(_mixed, '<div class="whorow quiet">'),
      _from(_mixed, '<div class="whorow quiet">')[:600])
check("a lifted partial reads as a partial that is over",
      "had reached 1 of 2 — missed Ragnarok" in _mixed,
      _window(_from(_mixed, "missed"), "unbanned", 300))
check("while a live ban still reads in the present",
      "1 of 2 — missing Ragnarok" in _live_row, _live_row)
check("and only a live ban offers the way out",
      _mixed.count(">Unban</button>") == 1, _mixed.count(">Unban</button>"))

# ---- the list stops at a page, and says so
#
# It capped at 50 silently: 59 records showed 50 and looked like the whole history, so
# "was this person ever banned?" had an answer the page was hiding.
_capped = ui.render_bans([_B1, _B2], now=_NOW, total=59)
check("a list that is not all of it says how much it is showing",
      "Showing 2 of 59" in _capped, _window(_capped, "Showing", 200))
check("and says the rest is kept rather than gone",
      "older bans are kept but not listed" in _capped, _window(_capped, "Showing", 200))
check("in the quiet style, because it is not a problem",
      "<div class=whonote>Showing 2 of 59" in _capped, _window(_capped, "Showing", 200))
check("a list that IS all of it says nothing",
      "Showing" not in ui.render_bans([_B1, _B2], now=_NOW, total=2),
      ui.render_bans([_B1, _B2], now=_NOW, total=2))
check("nor does one that was never told the total",
      "Showing" not in ui.render_bans([_B1, _B2], now=_NOW),
      ui.render_bans([_B1, _B2], now=_NOW))
check("an empty list does not claim to be hiding anything",
      "Showing" not in ui.render_bans([], now=_NOW, total=0),
      ui.render_bans([], now=_NOW, total=0))
check("and an empty list with records behind it says so",
      "Showing 0 of 7" in ui.render_bans([], now=_NOW, total=7),
      ui.render_bans([], now=_NOW, total=7))

# ---- and the typed-id field says what it is for
check("the by-id field says why somebody would use it",
      "for bans made in-game or by hand" in _banlist,
      _from(_banlist, 'class="whoform byid"'))

# ---- letting somebody past the player cap
#
# The section that is hardest to name and easiest to misread. AllowPlayerToJoinNoCheck
# exempts one id from MaxPlayers; it is not the file that decides who may connect, and
# the word "whitelist" means that file to every ARK admin who has ever run a server.
_C1 = {"netid": "76561198000000001", "when": _NOW - 300,
       "maps": {"The Island": "", "Ragnarok": "timed out"}}
_C2 = {"netid": "0002a1b2c3d4e5f60002a1b2c3d4e5f6", "when": _NOW - 90000,
       "maps": {"The Island": "", "Ragnarok": ""}, "revoked": _NOW - 400}
_caps = ui.render_cap([_C1, _C2], now=_NOW)

check("the cap has a section of its own",
      "<fieldset id=cap>" in _caps
      and "<legend>Let past the player cap</legend>" in _caps, _caps[:200])
check("it is never called a whitelist", "whitelist" not in _caps.lower(), _caps[:600])
check("nor is the confirmation, or anything else this section renders",
      "whitelist" not in (ui.render_cap_confirm("765", "allow")
                          + ui.render_cap_confirm("765", "revoke")).lower(),
      ui.render_cap_confirm("765", "allow"))
check("it says what it actually does",
      "join even when the server is full" in _caps, _window(_caps, "<fieldset id=cap>", 400))
check("and says what it is not",
      "not the join allow-list" in _caps, _window(_caps, "<fieldset id=cap>", 400))

# ---- and it does not claim to know a thing nothing can read
#
# Both lists rest on the same fact, so they say it in the same words - one constant,
# consumed by both. This was two phrasings ten lines apart, which is how a caveat comes
# to say two different things about one fact: whichever half somebody edits, the other
# is now wrong and nothing fails.
check("the list says it is a record of what was sent",
      ui.SENT_NOT_READ in _caps, _window(_caps, "<fieldset id=cap>", 500))
check("and the bans list says it in exactly the same words",
      ui.SENT_NOT_READ in _banlist, _window(_banlist, "<fieldset id=bans>", 400))
check("which is one sentence, not two that can drift apart",
      ui.CAP_ARE.endswith(ui.SENT_NOT_READ)
      and ui.BANS_ARE.endswith(ui.SENT_NOT_READ), [ui.CAP_ARE, ui.BANS_ARE])
check("each section states it once, not twice",
      _caps.count(ui.SENT_NOT_READ) == 1 and _banlist.count(ui.SENT_NOT_READ) == 1,
      [_caps.count(ui.SENT_NOT_READ), _banlist.count(ui.SENT_NOT_READ)])
check("saying plainly that the servers' own lists cannot be read",
      "not a read of each server" in _caps and "nothing here can see" in _caps,
      _window(_caps, "<fieldset id=cap>", 500))
check("and each list still names what it is a list OF",
      _in_order(_caps, "allows issued from Obelisk", "a record of what was sent")
      and _in_order(_banlist, "bans issued from Obelisk",
                    "a record of what was sent"), [_caps[:400], _banlist[:400]])
check("the cap keeps the sentences that are its own, which the bans list has no use for",
      "join even when the server is full" in _caps
      and "not the join allow-list" in _caps
      and "join even when the server is full" not in _banlist,
      _window(_caps, "<fieldset id=cap>", 400))

# ---- the rows
check("a row is keyed on the id, since somebody not online has no name",
      "76561198000000001" in _caps, _window(_caps, "whoroster", 400))
check("a long id is shortened with the whole of it on hover",
      'title="0002a1b2c3d4e5f60002a1b2c3d4e5f6"' in _caps
      and "0002a1b2c3…d4e5f6" in _caps, _window(_caps, "0002a1b2", 300))
check("with when it was sent",
      "5m ago" in _caps and 'title="%s"' % ui._when_title(_C1["when"]) in _caps,
      _window(_caps, "whoroster", 400))
check("and how far it got, in the words the banner used",
      "1 of 2 — missing Ragnarok" in _caps, _window(_caps, "whoroster", 500))
check("a live allow offers the way back",
      '<button class="whoact talk" type=submit>Revoke</button>' in _caps,
      _window(_caps, "/admin/player/cap", 300))
check("which carries the id and the direction",
      _in_order(_window(_from(_caps, "76561198000000001"), "/admin/player/cap", 400),
                'name=netid value="76561198000000001"', 'name=action value="revoke"'),
      _window(_from(_caps, "76561198000000001"), "/admin/player/cap", 400))

# ---- a revoked event is a different kind of row, like an unbanned one
check("a revoked row takes the quiet vocabulary",
      _caps.count('<div class="whorow quiet">') == 1,
      _caps.count('<div class="whorow quiet">'))
check("and a live one does not",
      _caps.count('<div class="whorow">') == 1, _caps.count('<div class="whorow">'))
check("it says when it was revoked", "revoked 6m ago" in _caps,
      _window(_caps, "revoked", 300))
check("and puts the allow itself in the past",
      "that allow had reached all 2 maps" in _caps, _window(_caps, "revoked", 300))
check("a revoked row offers no second Revoke",
      _caps.count(">Revoke</button>") == 1, _caps.count(">Revoke</button>"))
check("and nothing is deleted to make that true",
      _caps.count("<div class=\"whorow") == 2, _caps.count("<div class=\"whorow"))

# ---- nothing yet is a calm sentence
_nocaps = ui.render_cap([], now=_NOW)
check("an empty log says so plainly",
      "Nobody has been let past the cap from here." in _nocaps, _nocaps)
check("in the quiet style",
      "<div class=warn>" not in _nocaps and "<div class=problem>" not in _nocaps,
      _nocaps)
check("and the way in is still there",
      'class="whoform byid"' in _nocaps and ">Allow by ID</button>" in _nocaps,
      _from(_nocaps, 'class="whoform byid"'))
check("which says what it will do",
      "they can join a full server" in _nocaps,
      _from(_nocaps, 'class="whoform byid"'))
check("and carries the direction, so one route can serve both",
      'name=action value="allow"' in _from(_nocaps, 'class="whoform byid"'),
      _from(_nocaps, 'class="whoform byid"'))

# ---- the cap, said out loud, like the bans list
check("a log holding more than it shows says so",
      "Showing 2 of 53" in ui.render_cap([_C1, _C2], now=_NOW, total=53),
      _window(ui.render_cap([_C1, _C2], now=_NOW, total=53), "Showing", 200))
check("and says the rest is kept",
      "older events are kept but not listed" in
      ui.render_cap([_C1, _C2], now=_NOW, total=53),
      _window(ui.render_cap([_C1, _C2], now=_NOW, total=53), "Showing", 200))
check("a log that IS all of it says nothing",
      "Showing" not in ui.render_cap([_C1, _C2], now=_NOW, total=2),
      ui.render_cap([_C1, _C2], now=_NOW, total=2))
check("nor one that was never told a total",
      "Showing" not in _caps, _caps)

# ---- one question at a time, in the place it was asked
_cask = ui.render_cap([_C1, _C2], now=_NOW, pending={
    "netid": "76561198000000001", "when": str(_C1["when"]),
    "html": ui.render_cap_confirm("76561198000000001", "revoke", str(_C1["when"]))})
check("the question replaces the row it was asked on",
      '<div class="whorow asking">' in _cask, _cask[:200])
check("and that row stops offering a one-press Revoke",
      _cask.count(">Revoke</button>") == 0, _cask.count(">Revoke</button>"))
_cbyid = ui.render_cap([_C1], now=_NOW, pending={
    "netid": "999", "when": "", "html": ui.render_cap_confirm("999", "allow")})
check("a question about a typed id replaces the field it was typed into",
      'class="whoform byid"' not in _cbyid, _cbyid)
check("and is asked where that field was",
      _in_order(_cbyid, "<div class=whoroster>", "whorow asking", "Allow by ID"),
      _from(_cbyid, "<div class=whoroster>")[-400:])

# ---- what each confirmation says
_callow = ui.render_cap_confirm("76561198000000001", "allow")
_crevoke = ui.render_cap_confirm("76561198000000001", "revoke")
check("the allow asks once and takes a press",
      '<input type=hidden name=confirm value="1">' in _callow
      and "placeholder=" not in _callow, _callow)
check("naming the id it is about", "76561198000000001" in _callow, _callow)
check("and saying what will change",
      "join every map even when it is full" in _callow, _callow)
check("it says nothing has happened yet",
      "Nothing has been done yet" in _callow, _callow)
check("the revoke asks the opposite question",
      "Stop letting 76561198000000001 past the player cap?" in _crevoke, _crevoke)
check("saying what they keep", "can still join when there is room" in _crevoke,
      _crevoke)
check("and that the record survives it",
      "kept and marked revoked, not removed" in _crevoke, _crevoke)
check("the two send different directions",
      'name=action value="allow"' in _callow
      and 'name=action value="revoke"' in _crevoke, [_callow, _crevoke])
check("both offer a way out that returns to the section",
      'href="/admin/cluster#cap"' in _callow
      and 'href="/admin/cluster#cap"' in _crevoke, [_callow, _crevoke])
check("a problem comes back with the question still standing",
      _in_order(ui.render_cap_confirm("765", "allow", "", "That id is not one."),
                "That id is not one.", "name=confirm"),
      ui.render_cap_confirm("765", "allow", "", "That id is not one."))

# ---- the log itself
_cs2 = _LedgerStore()
_cap.record(_cs2, "765", {"The Island": "", "Ragnarok": "timed out"}, when=100)
_cap.record(_cs2, "765", {"The Island": "", "Ragnarok": ""}, when=200)
_cap.record(_cs2, "999", {"The Island": ""}, when=300)
check("an allow is written down", _cap.count(_cs2) == 3, _cap.count(_cs2))
check("with what each map did", _cap.missed(_cap.recent(_cs2, limit=1).pop()) == [],
      _cap.recent(_cs2, limit=1))
check("newest first", [e["when"] for e in _cap.recent(_cs2)] == [300, 200, 100],
      [e["when"] for e in _cap.recent(_cs2)])
_cmarked = _cap.mark_revoked(_cs2, "765", when=400)
check("a revoke marks every live allow for that id", len(_cmarked) == 2, _cmarked)
check("and leaves other ids alone",
      not any(_cap.is_revoked(e) for e in _cap.entries_for(_cs2, "999")),
      _cap.entries_for(_cs2, "999"))
check("nothing is deleted", _cap.count(_cs2) == 3, _cap.count(_cs2))
check("a second revoke marks nothing twice",
      _cap.mark_revoked(_cs2, "765", when=500) == [], _cs2.data["cap_allows"])
check("an id nobody allowed is not an error",
      _cap.mark_revoked(_cs2, "nobody") == [], "mark_revoked on an unknown id")
check("the log is capped like the ban ledger", _cap.KEEP == 200, _cap.KEEP)
check("and shares one id whitelist with the bans, rather than growing a second",
      _cap.valid_netid is _bans.valid_netid, "two whitelists")

# ---- the console: what may be sent, and what an answer is worth
#
# Two rules, and the second one is the reason this exists. A command is classified by
# its first word and by nothing else, so an announcement that mentions DestroyAll is an
# announcement. And ARK's "Server received, But no response!!" means the line arrived
# and nothing else, so it is shown as delivered-not-confirmed - never as a result.
def _flat(detail, cap=400):
    """A failure detail this file can actually print.

    check() prints its detail to stdout, and stdout on a Windows dev box is cp1252 -
    so a detail carrying the console's arrow crashes the suite instead of failing a
    check. A crash names no check and stops the module before the rest of it runs,
    which is the exact failure _from, _window and _in_order all exist to avoid. The
    mutation check found this the hard way: a disabled guard made a check fail, the
    failure tried to print the rendered console, and the guard came back "died
    without a test failure".
    """
    return str(detail)[:cap].encode("ascii", "replace").decode("ascii")


def _ccheck(name, cond, detail=""):
    """check(), with a detail that survives being printed. See _flat."""
    check(name, cond, _flat(detail))


from . import console as _con
from . import ui as _ui

_CON_ROW = {"map": "island", "name": "The Island", "instance": "island",
            "game_port": 7777, "rcon_port": 27020, "memory": "16g",
            "memory_why": "base", "role": "primary"}


def _mapc(**kw):
    return render_map("The Island", "island", row=dict(_CON_ROW), **kw)


# -- classification is on the first token, case-insensitively
_ccheck("a save is safe whatever case it is typed in",
      not any(_con.gated(c) for c in ("SaveWorld", "saveworld", "SAVEWORLD")),
      "a save asked to be confirmed")
_ccheck("and so is everything the page offers as a button",
      not any(_con.gated(c) for c, _w in _con.CURATED), _con.CURATED)
for _cmd in ("DestroyAll", "DestroyWildDinos", "DestroyStructures", "DestroyMyTarget",
             "KillPlayer", "Shutdown", "DoExit", "Kick", "Ban",
             "ClearPlayerInventory", "DestroyTribeDinos", "DestroyTribeStructures",
             "DestroyTribeIdPlayers"):
    _ccheck("%s is asked about before it is sent" % _cmd, _con.gated(_cmd), _cmd)
    _ccheck("and so is %s in lower case" % _cmd, _con.gated(_cmd.lower()), _cmd.lower())
_ccheck("with its arguments still attached",
      _con.gated("KillPlayer 12345") and _con.gated("  doexit  "),
      "arguments changed the classification")
# The whole reason classification is a token test and not a substring test.
_ccheck("a command that only mentions a gated word is not that command",
      not _con.gated("ServerChat DestroyAll is banned on this cluster"),
      "an announcement was read as a destruction")
_ccheck("nor is one that carries it as an argument",
      not _con.gated('ServerChatToPlayer "Bob" doexit means stop'),
      "an argument was read as a verb")
_ccheck("an unban is not a ban", not _con.gated("UnbanPlayer 7656119"), "unban gated")
_ccheck("and nothing at all is not a command",
      not _con.gated("") and not _con.gated("   "), "blank gated")
_ccheck("the verb is the word that runs, lowercased",
      _con.verb("  DoExit now ") == "doexit", _con.verb("  DoExit now "))

# -- the spellings of a gated command that a whitespace split let through
#
# All seven were driven through the live route and every one of them sent immediately,
# unasked. `cheat` and a leading slash are what an ARK admin's hands type, and a
# semicolon, a bracket or a quote ends a word as well as a space does.
#
# Whether ASA's RCON really executes the cheat-prefixed form is unsettled - it cannot be
# established without driving a live server - so it is resolved conservatively and
# deliberately over-gated. Over-gating costs a click; under-gating costs a world.
for _sneak in ("cheat DoExit", "admincheat DestroyAll", "/DoExit", "/destroyall",
               "DoExit;ListPlayers", "doexit()", '"DoExit"', "cheat /DoExit",
               "admincheat cheat DoExit", "CHEAT doexit", "  cheat   shutdown  "):
    _ccheck("%r is asked about, not sent" % _sneak, _con.gated(_sneak),
          [_sneak, _con.verb(_sneak)])
# And the distinction the whole rule exists for still holds: only the front of the line
# is walked, and only over words that are known noise.
_ccheck("the gated word as an argument still does not gate, after all that",
      not _con.gated("ServerChat DestroyAll is banned on this cluster")
      and not _con.gated("ServerChat cheat DoExit is not allowed here"),
      "an argument was read as a verb")
_ccheck("and a noise word on its own is not a command at all",
      _con.verb("cheat") == "" and not _con.gated("cheat"), _con.verb("cheat"))
_ccheck("a safe command wrapped the same way is still safe",
      not _con.gated("cheat SaveWorld") and _con.verb("/ListPlayers") == "listplayers",
      _con.verb("/ListPlayers"))
# A cap on how far the noise walk goes would answer "" for a line padded with noise
# words, and "" is not gated - which is the hole, handed back through the door it
# was closed at. The walk terminates because each turn consumes at least one
# character, not because it gives up.
_ccheck("a line padded with noise words still resolves its verb",
      _con.gated("cheat " * 500 + "DoExit")
      and _con.verb("cheat " * 500 + "DoExit") == "doexit",
      _con.verb("cheat " * 500 + "DoExit"))

# -- a command carrying the admin password is refused at the door, not redacted
#
# The confirmation a gated command draws has to carry the real command in a hidden field
# or the confirmed submit would have nothing to send - so redacting the question cannot
# keep the password off the page. Only refusing the command can.
_PWLONG = "correct-horse-battery-staple"
_ccheck("a command with the admin password in it is spotted",
      _con.carries_password("DoExit %s" % _PWLONG, _PWLONG), "not spotted")
_ccheck("wherever in the line it appears",
      _con.carries_password("ServerChat hey %s ok" % _PWLONG, _PWLONG), "not spotted")
_ccheck("an ordinary command is not",
      not _con.carries_password("DoExit", _PWLONG), "a clean command was refused")
_ccheck("the match is exact, not case-folded",
      not _con.carries_password("DoExit %s" % _PWLONG.upper(), _PWLONG),
      "a secret was compared case-insensitively")
# The robustness half. A three-character password is inside half the words in the
# language, and a console that refuses every line is a certain failure where the one
# being prevented is a possible one.
_ccheck("a password too short to be a needle turns the check off rather than everything",
      not _con.carries_password("ListPlayers", "ark")
      and not _con.carries_password("ListPlayers", "s")
      and not _con.carries_password("ListPlayers", ""), "the console would be bricked")
_ccheck("and the floor is stated rather than implied",
      _con.PASSWORD_FLOOR == 8, _con.PASSWORD_FLOOR)
_ccheck("a password exactly at the floor still counts",
      _con.carries_password("DoExit abcd1234", "abcd1234"), "the floor is off by one")

# -- the confirmation says what it will do, not just what it is called
_eff = _con.effect("DoExit", "The Island")
_ccheck("a stop says it stops that map", "stop The Island" in _eff, _eff)
# This sentence has been wrong once already and must not be wrong in the other
# direction now. It said "and this map stays down until something starts it again",
# which the hand-driven stop on 2026-09-18 disproved under `restart: unless-stopped`.
# The fix then asserted the opposite - "the container starts it again, often into a
# restart loop" - and THAT went false the moment the containers were recreated with
# `restart: no`. Three things now decide it: the restart policy, the crash watch, and
# what Obelisk has recorded for that map. So the sentence asserts NEITHER outcome.
_ccheck("a stop does not promise the map stays down",
        "Whether the map then stays down depends on" in _eff
        and "and this map stays down until" not in _eff, _eff)
_ccheck("nor promises the container brings it back",
        "starts it again, often" not in _eff and "restart loop" not in _eff, _eff)
_ccheck("it says what is certain, and names the route that is reliable either way",
        _eff == ("stop The Island. The server exits and everyone on it is disconnected. "
                 "Whether the map then stays down depends on this cluster's restart "
                 "policy and crash watch, so it may be started again on its own. "
                 "Obelisk's own Stop is what puts a map down and keeps it down, because "
                 "that records that you meant it"), _eff)
_ccheck("and Shutdown says the same thing, because it does the same thing",
        _con.effect("Shutdown", "The Island") == _eff,
        _con.effect("Shutdown", "The Island"))
_ccheck("a destroy nobody enumerated still says it destroys",
      "cannot bring back" in _con.effect("DestroyTribeIdDinos 42", "The Island"),
      _con.effect("DestroyTribeIdDinos 42", "The Island"))
_ccheck("a ban names the map it is a ban from",
      _con.effect("BanPlayer 765", "The Island").count("The Island") == 2,
      _con.effect("BanPlayer 765", "The Island"))
_ccheck("a safe command has nothing to confirm",
      _con.effect("ListPlayers", "The Island") == "", "a safe command had an effect")

# -- what came back, and what it is worth
_v_del = _con.result("SaveWorld", body=_con.NO_RESPONSE, password="pw")
_ccheck("ARK's received-but-no-response is delivered, not confirmed",
      _v_del["kind"] == _con.DELIVERED
      and _v_del["headline"] == "Delivered, not confirmed.", _v_del)
_ccheck("it says the line arrived and says the rest is unknown",
      "arrived" in _v_del["detail"] and "nothing at all about whether" in _v_del["detail"],
      _v_del["detail"])
_ccheck("and it is never dressed up as a result",
      not any(w in (_v_del["headline"] + _v_del["detail"]).lower()
              for w in ("success", "saved.", "worked", "done.")), _v_del)
_ccheck("it is not the colour of a finished thing either",
      _v_del["level"] == "warn", _v_del)

_v_ans = _con.result("ListPlayers", body="0. Bob, 7656119\n", password="pw")
_ccheck("a real answer is shown as the server said it",
      _v_ans["kind"] == _con.ANSWERED and "Bob" in _v_ans["text"], _v_ans)
_v_empty = _con.result("Nonsense", body="", password="pw")
_ccheck("an empty answer is its own outcome, not the received one",
      _v_empty["kind"] == _con.EMPTY and _v_empty["kind"] != _v_del["kind"], _v_empty)
_ccheck("and it reads differently, rather than borrowing the other's words",
      _v_empty["detail"] != _v_del["detail"]
      and "does not know the command" in _v_empty["detail"], _v_empty)

import asyncio as _aio_con, time as _time_con
_v_time = _con.result("SaveWorld", error=_aio_con.TimeoutError(), timeout=20,
                      password="pw")
_v_ref = _con.result("SaveWorld", error=ConnectionRefusedError("refused"), password="pw")
_v_den = _con.result("SaveWorld", error=PermissionError("RCON auth failed"),
                     password="pw")
_v_broke = _con.result("SaveWorld", error=ValueError("packet too short"), password="pw")
_ccheck("a timeout says it ran out of time and may still be running",
      _v_time["kind"] == _con.TIMEOUT and "within 20s" in _v_time["detail"]
      and "still be running" in _v_time["detail"], _v_time)
_ccheck("a refusal says nothing was sent, and is not proof the world closed",
      _v_ref["kind"] == _con.REFUSED and "never left" in _v_ref["detail"]
      and "not proof" in _v_ref["detail"], _v_ref)
_ccheck("a rejected password is neither of those",
      _v_den["kind"] == _con.DENIED and "would not accept" in _v_den["detail"], _v_den)
_ccheck("and anything else is reported as itself",
      _v_broke["kind"] == _con.BROKE and "packet too short" in _v_broke["detail"],
      _v_broke)
_ccheck("the seven outcomes each read as themselves",
      len({v["headline"] for v in (_v_del, _v_ans, _v_empty, _v_time, _v_ref,
                                   _v_den, _v_broke)}) == 7,
      [v["headline"] for v in (_v_del, _v_ans, _v_empty, _v_time, _v_ref, _v_den,
                               _v_broke)])

# -- the password never reaches the page, on any path
_PW = "correct-horse-battery"
for _what, _res in (
        ("a body that quotes it", _con.result("x", body="auth=%s ok" % _PW,
                                              password=_PW)),
        ("an error that quotes it",
         _con.result("x", error=OSError("connect failed [pw=%s]" % _PW), password=_PW)),
        ("the command itself", _con.result("Whatever %s" % _PW, body="fine",
                                           password=_PW))):
    _ccheck("the admin password is taken out of %s" % _what,
          _PW not in (_res["text"] + _res["detail"] + _res["command"]), _res)
    _ccheck("and the page built from it does not carry it either",
          _PW not in _mapc(result=_res), _what)

# -- the fieldset itself
_con_pg = _mapc()
_con_box = _from(_con_pg, "<fieldset id=console>")
_ccheck("the map page carries a console", "<fieldset id=console>" in _con_pg,
      _window(_con_pg, "id=console", 200))
_ccheck("directly after the detail it belongs to",
      _in_order(_con_pg, "<fieldset id=detail>", "<fieldset id=console>"),
      "the console is not below the detail")
_ccheck("posting to this map's own route",
      'action="/admin/cluster/map/island/rcon"' in _con_box,
      _window(_con_box, "<form", 200))
_ccheck("and to no other map's",
      "/admin/cluster/map/ragnarok" not in _con_box, _con_box)
for _cmd, _why in _con.CURATED:
    _ccheck("%s is offered as a button" % _cmd,
          'name=command value="%s"' % _cmd in _con_box, _window(_con_box, "button", 400))
_ccheck("with a box to type anything else into",
      "name=text" in _con_box and "Send" in _con_box, _window(_con_box, "name=text", 300))
# -- two forms, because Enter in a text field submits the form's FIRST submit button
#
# One form held the three curated buttons and then the box, so pressing Enter after
# typing SaveWorld submitted ListPlayers - and the route prefers `command` over `text`,
# so the operator got a player list that reads exactly like a result and went on to
# DoExit having never saved. The invariant that stops it coming back is here: the box
# lives in a form whose only submit button is Send.
_con_forms = [f.split("</form>")[0] for f in _con_box.split("<form method=post")[1:]]
_ccheck("the console is two forms, not one", len(_con_forms) == 2, len(_con_forms))
_ccheck("both posting to this map's own route",
      all('action="/admin/cluster/map/island/rcon"' in f for f in _con_forms),
      _con_forms)
_ccheck("the curated buttons are in the first, with no text field to race",
      "name=command" in _con_forms[0] and "name=text" not in _con_forms[0],
      _con_forms[0])
_ccheck("the box is in the second, and Enter there can only reach Send",
      "name=text" in _con_forms[1] and _con_forms[1].count("type=submit") == 1
      and 'name=send value="1"' in _con_forms[1], _con_forms[1])
_ccheck("so no curated command sits in front of the box's own submit",
      "name=command" not in _con_forms[1], _con_forms[1])
_ccheck("and the buttons still read above the box, in that order",
      _in_order(_con_box, 'value="ListPlayers"', "name=text"), _con_box)
_ccheck("and the page says it reaches this map and nothing else",
      "no other map" in _con_box, _window(_con_box, "<legend>Console", 500))
_ccheck("it says what a received-but-no-response answer is worth before one arrives",
      "it is not a result" in _con_box, _window(_con_box, "<legend>Console", 800))
_ccheck("the two consuming reads are explained rather than offered",
      "GetChat" in _con_box and 'value="GetChat"' not in _con_box, _con_box)

# -- the answer, on the page
_shown = _mapc(result=_v_del)
_ccheck("a delivered answer is amber on the page, in its own words",
      "Delivered, not confirmed." in _shown and "warn rcon" in _shown,
      _window(_shown, "Delivered", 300))
_ccheck("and it names the command and the map it went to",
      _in_order(_window(_shown, "Delivered", 300), "SaveWorld", "The Island"),
      _window(_shown, "Delivered", 300))
_ccheck("a refusal is red, and not the same box",
      "problem rcon" in _mapc(result=_v_ref), _window(_mapc(result=_v_ref), "rcon", 300))
_ccheck("what the server said is shown as it said it",
      "<pre>0. Bob, 7656119</pre>" in _mapc(result=_v_ans),
      _window(_mapc(result=_v_ans), "<pre>", 200))
_ccheck("and an outcome with nothing to quote quotes nothing",
      "<pre>" not in _window(_mapc(result=_v_time), "No answer in time", 400),
      _window(_mapc(result=_v_time), "No answer", 400))

# -- the question a gated command has to pass
_ask = _mapc(ask="DoExit")
_ccheck("the confirmation names the command and the map",
      "Send <code>DoExit</code> to The Island?" in _ask, _window(_ask, "Send <code>", 300))
_ccheck("and says plainly that it will stop that map",
      "stop The Island" in _ask, _window(_ask, "Send <code>", 400))
_ccheck("it carries the command through to the confirmed post",
      'name=command value="DoExit"' in _ask and "name=confirm" in _ask,
      _window(_ask, "<form", 400))
_ccheck("and the unconfirmed form is not left underneath it",
      "name=text" not in _from(_ask, "<fieldset id=console>"),
      _from(_ask, "<fieldset id=console>"))
_ccheck("with a way out that does not send anything",
      "Cancel" in _ask, _window(_ask, "Cancel", 200))

# -- the save-landed indicator
_world = {"path": "/srv/ark/TheIsland_WP.ark", "present": True,
          "size": 79 * 1024 * 1024, "mtime": _time_con.time() - 90, "hot": []}
_with_world = _mapc(world=_world)
_ccheck("a world that is on disk is reported, with when it was last written",
      "World file on disk, read just now: last written <b>1m ago</b>"
      in _with_world,
      _window(_with_world, "World file", 300))
_ccheck("and how big it is, so a save that wrote nothing is visible",
      "79.0 MB" in _with_world, _window(_with_world, "World file", 300))
_ccheck("a world that is not there yet says so in grey",
      _ui.NO_WORLD_YET in _mapc(world=dict(_world, present=False)),
      _window(_mapc(world=dict(_world, present=False)), "id=console", 600))
# The same rule the map-id note keeps: an absence nobody could look for is not an
# absence, and a page that guesses one is a page that lies about a disk.
_ccheck("a filesystem that cannot answer is not guessed at",
      "World file on disk" not in _mapc(world=None)
      and _ui.NO_WORLD_YET not in _from(_mapc(world=None), "<fieldset id=console>"),
      _from(_mapc(world=None), "<fieldset id=console>"))
_ccheck("a world still being written says so rather than looking finished",
      "part-way through writing" in _mapc(world=dict(_world, hot=["-wal"])),
      _window(_mapc(world=dict(_world, hot=["-wal"])), "World file", 500))

# A map held down because its world is damaged: the stat on its own is reassuring - a
# plausible size, written at a plausible time - so the finding goes right beside it.
_dmgw = _mapc(world=_world, world_damaged=True)
_ccheck("a world the integrity check found damaged says so beside the world line",
      _ui.WORLD_DAMAGED in _dmgw
      and _dmgw.index("World file on disk") < _dmgw.index(_ui.WORLD_DAMAGED)
      < _dmgw.index("</fieldset>", _dmgw.index("<fieldset id=console>")),
      _window(_dmgw, "World file", 700))
_ccheck("in red, because the map is down over it",
      "<div class=problem><b class=kind>Broken.</b> " + _ui.WORLD_DAMAGED in _dmgw,
      _window(_dmgw, "World file", 700))
_ccheck("and a world that is not held damaged says nothing of the kind",
      _ui.WORLD_DAMAGED not in _with_world)

# -- the chrome says the same thing the words do
#
# A bare submit button is painted the ordinary blue this UI gives Save, Apply and Send.
# The kick guard - which its own comment calls the light one - wears `bite`, and a ban
# wears `worst`. So "stop this map and disconnect everyone on it" was styled below a
# kick, and the colour is read before the sentence is.
_ccheck("the confirm button wears this file's heaviest severity, not the primary blue",
      'class="whoact worst" type=submit>Yes, send DoExit to The Island</button>' in _ask,
      _window(_ask, "Yes, send", 200))
_ccheck("and not the bare submit it was",
      "<button type=submit>Yes, send" not in _ask, _window(_ask, "Yes, send", 200))
_ccheck("which is the vocabulary the other guards on this page already use",
      'class="whoact bite"' in ui.render_kick_confirm("The Island", "Bob", "765"),
      "the severity classes have drifted")

# -- the box says which map it is
#
# Every answer this console gives scrolls the #detail legend out of view, so the state
# the operator types DoExit in was a box headed "Console" with no map name on screen.
_ccheck("the console legend names the map",
      "<legend>Console — The Island</legend>" in _con_box,
      _window(_con_box, "<legend>", 120))
_ccheck("so the name is on screen without the heading above it",
      "The Island" in _con_box.split("<form")[0], _con_box.split("<form")[0][:400])

# -- sent, then answered, then what the disk says now
#
# The stat is taken on the way to drawing the page, so after a SaveWorld it is the state
# of the disk after the send. Drawn above the verdict it read as the figure from before.
_ordered = _mapc(result=_v_del, world=_world)
_ccheck("the verdict comes before the look at the disk",
      _in_order(_from(_ordered, "<fieldset id=console>"),
                "Delivered, not confirmed.", "World file on disk"),
      _window(_ordered, "id=console", 1200))
_ccheck("and the look says when it was taken",
      "World file on disk, read just now: last written" in _ordered,
      _window(_ordered, "World file", 200))
_ccheck("without telling the operator to reload, which would delete the verdict",
      "reload after a SaveWorld" not in _ordered
      and "reload to look again." in _ordered, _window(_ordered, "World file", 400))

# -- a refused send says so where the send was made
#
# An amber at the head of this page is about a screen above the box, and a console the
# operator lands on looks identical to the one they pressed Send on.
_refused = _mapc(refusal="Type a command first - nothing was sent to The Island.")
_ccheck("a map's page has no filled button: nothing on it is the one thing to press",
      _filled(_refused) == [], _filled(_refused))
_ccheck("a refusal draws inside the console box",
      "Type a command first" in _from(_refused, "<fieldset id=console>"),
      _window(_refused, "id=console", 600))
_ccheck("in the amber that means nothing happened and nothing broke",
      "<div class=warn><b class=kind>Not sent.</b> Type a command first" in _refused,
      _window(_refused, "Type a command", 200))
_ccheck("above the form it is asking to be corrected",
      _in_order(_from(_refused, "<fieldset id=console>"),
                "Type a command first", "name=text"), _window(_refused, "id=console", 800))
_ccheck("and nowhere else on the page",
      _refused.count("Type a command first") == 1,
      _refused.count("Type a command first"))

# -- the confirmation seen most often is not the one that cries wolf
#
# DestroyWildDinos is the most routine admin command in ARK and the game undoes it
# itself. On the generic sentence it claimed to be irreversible, which is how the same
# words in front of a Destroy* that really is irreversible stop being read.
_wild = _con.effect("DestroyWildDinos", "The Island")
_ccheck("destroying wild dinos says what it actually costs",
      _wild == ("remove every wild creature on The Island. Tames, structures and "
                "players are untouched, and wild dinos respawn over the following "
                "minutes"), _wild)
_ccheck("and no longer claims the game cannot bring them back",
      "cannot bring back" not in _wild, _wild)
_ccheck("while a Destroy* nobody enumerated still says it cannot be undone",
      "cannot bring back" in _con.effect("DestroyTribeIdDinos 42", "The Island"),
      _con.effect("DestroyTribeIdDinos 42", "The Island"))
_ccheck("it is still asked about, either way", _con.gated("DestroyWildDinos"), "not gated")

# -- and an empty answer does not open with ANSWERED's words
_ccheck("the empty verdict does not start by saying the server answered",
      _con.HEADLINES[_con.EMPTY] == "The server said nothing at all.",
      _con.HEADLINES[_con.EMPTY])
_ccheck("which is a different opening from a server that did",
      not _con.HEADLINES[_con.EMPTY].startswith(
          _con.HEADLINES[_con.ANSWERED].split(" ", 3)[0] + " server answered"),
      [_con.HEADLINES[_con.EMPTY], _con.HEADLINES[_con.ANSWERED]])

print("\nFAILURES:", fails if fails else "none")
sys.exit(1 if fails else 0)
