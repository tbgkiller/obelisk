# Changelog

## Unreleased — initial public release

Obelisk is published from a single initial commit. It grew out of running a real ten-map
ASA cluster, and the private history of that cluster is not part of this repo. The
reasoning worth keeping from that development is recorded below, because the decisions
explain why the code looks the way it does.

### The design language

`docs/DESIGN.md` is the spec for how the web UI looks and reads: what each colour means,
the token values, the components, and the voice. The stylesheet in `obelisk/ui.py` now
draws every colour from tokens declared once at its top.

What changed on the page: a lighter night-blue ground and a cyan main button, both taken
from the icon; 15px text; fixed-width labels and numbers; sections with a title strip;
settings rows with the label beside the field; striped tables; a visible keyboard focus
ring; and borders and small text that meet a contrast floor they did not before.

Colour now means one thing. The cyan is the main button and nothing else: the step in
progress, a running activity row, the "changed" tag and the setup steps no longer borrow
it. Under Apply, "players are online" is drawn as a refusal and "a map did not answer" as
an unknown; both used to be the red of a fault.

Every message now opens with the word for its kind - "Not applied.", "Broken.",
"Unknown.", "Done." - so the kind does not rest on the colour of its box. Each of about
ninety messages was read and given its real kind on the way: an available update, a
missing admin password and a rejected setting are no longer drawn as faults, a version
check that failed is an unknown rather than a footnote, and a finished action says
"Done." in green.

A page has one filled button. Every plain button used to be filled, so the Cluster page
with a change waiting offered three and the Data page five. The rest are now an outline
(a section's own main action) or underlined text. On the Cluster page the plan's Launch
steps back to an outline whenever the pending panel is showing its Apply now.

The relay's standalone status page follows the same language. A map that is not
answering now shows a dash for its player count rather than the last number read.

The Activity feed is a ruled list. Each row says what kind it is in a word with a shaped
mark - Done, Broken, Refused, Unknown - where it used to print Discord's emoji and lean
on the colour of a left edge. The verdict still comes from the one icon table the
channel reads.

Six small things the comparison asked for that needed no new machinery: a count of
waiting changes on the Cluster tab, a footer with the build, the background jobs and the
last backup, the running value under a setting whose change is waiting, the game default
under a setting that differs from it, a count of unsaved edits beside Save, and a copy
button beside the command the setup steps ask for. `docs/DESIGN.md` section 7 lists the
rest, and what each of them would need.

The header says whether anything is wrong, on every page: "no problems", a count that
links to the Cluster page, or "map status not known". It borrows the reading the
restart-loop watch already takes every two minutes rather than asking Docker on each
page, and it stops trusting that reading after five minutes - an old answer is shown as
unknown, never as fine.

### The settings engine

Every setting is declared once with a label, help text, type, range and target. The admin
UI, the API, validation and `docs/SETTINGS.md` all derive from that one list, so adding a
setting never means touching UI code, and a hand edit gets exactly the same checks as an
API call.

Rules the cluster learned the hard way are encoded as validation rather than left as lore:

- A server name starting with `#` runs fine and never appears in the server browser.
- Non-ASCII names do the same thing.
- Stacking mods must load first, or a later mod wins a conflicting remap.
- MOTD only works through the environment, because the server image regenerates that INI
  section on every start — setting it in the shared INI does nothing.

Obelisk refuses these with a reason instead of letting you discover them in production.

The importer was checked against a real hand-written `.env`: all 28 keys regenerate
identically, so adopting Obelisk does not silently change a running cluster.

### The cluster generator

A cluster is "pick your maps", not ten hand-maintained compose service blocks. Ports are
assigned from a base, the first map is the update master the others wait on, and per-map
overrides still work.

The generator was diffed against the hand-written compose file it replaced, service by
service and key by key. That comparison caught three environment keys the first version
dropped — `INSTANCE_NAME`, `UPDATE_COORDINATION_ROLE` and `UPDATE_COORDINATION_PRIORITY` —
two of which are how the cluster avoids ten containers downloading the same 30 GB at once.
Without that check the generated stack would have looked correct and behaved badly.

### The host runner

The container deliberately has no docker socket and no access to `/boot`. Anything needing
either goes through a host-side runner with an explicit action whitelist, so the blast
radius of the web UI stays small.

`verify_mods` compares mods across three layers — the settings, the running server and what
is actually on disk — and names the layer that disagrees: an unapplied change, a mod that
never finished downloading, leftovers from a removed mod, or a stacking mod demoted out of
first place. Mods are the part of an ARK cluster most likely to be quietly wrong; the
server downloads them itself and logs nothing useful about it. Establishing that seven mods
were present and loaded once took an hour inside a container. It is now one action.

### The repo is the product

Everything specific to one deployment lives outside the tracked tree. Schema defaults are
neutral — vanilla rates, no wipe schedule, `/mnt/user/appdata/ark`, `UTC` — and a test
fails if a personal default creeps back in. That guard is structural rather than a word
list, so it catches new personal data instead of only the examples someone thought to add.

Operator-specific configuration is supplied through the settings store or imported from an
existing `.env` with `python -m obelisk.import_env`. That importer is the supported way to
bring an existing cluster in.

### Known gaps

- The admin UI and the packaged image are not finished. Nothing here is ready to point at
  someone else's live cluster.
- `host/prepare-appdata.sh` seeds INI templates from a `config/` directory that this repo
  does not ship. The copy is guarded, so the script runs and simply skips seeding; supply
  your own templates there if you want that step to do something.
