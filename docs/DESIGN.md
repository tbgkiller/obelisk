# Obelisk design language

This is the spec for how the Obelisk web UI looks and reads. It covers tokens,
components and writing voice. It was settled by comparing the shipped look against one
change at a time and keeping what was preferred.

Obelisk is a dark page used by one admin on a home network, often when something is
wrong. Three things follow from that:

- **Calm.** Colour is spent only where it means something.
- **Readable.** Every piece of text and every control edge meets a contrast floor.
- **Plain.** Every message says what happened, why, and what to do next.

Status of this document: the visual rules in sections 1 to 5 restyle what the UI already
shows. Section 7 lists the behaviour chosen alongside them, and which of it is built. Section 8 maps the rules onto
the stylesheet in `obelisk/ui.py` and says what has been applied.

## 1. Colour

### 1.1 Meaning

Five colours carry meaning. Each means one thing and is used for nothing else.

| Token | Means | Use it for | Never for |
| --- | --- | --- | --- |
| `--action` | The main action | The fill of the one primary button on a view | Progress, tags, callouts, decoration |
| `--ok` | Working, and Obelisk checked | A serving map, a finished step, an up-to-date build | Anything nobody checked |
| `--refused` | Nothing broke, but it was held back or needs you | A refused Apply, players online, a rejected field value, a feature not set up, a warning before something that cannot be undone | A crash or a failed job |
| `--broken` | Something failed and needs fixing | A crash loop, a failing background job, Docker not connected | A refusal or an unknown |
| `--unknown` | Obelisk could not check | A map that did not answer, a version check that failed | Zero, empty, "none" |

Rules:

1. One filled `--action` button per page. A section's own main action is an outlined
   button when the page's filled one is elsewhere. Every other action is underlined text
   or a small outlined button.
2. In progress has no colour. The current step, a starting map and the "changed" tag are
   neutral `--ink`. They do not borrow `--action`.
3. A status colour is always paired with a word and a shaped mark: circle for ok, square
   for broken, hollow circle for unknown, diamond for refused. Meaning never rests on
   colour alone.
4. An unknown number is written `—` in `--unknown`, with a footnote saying why. Never `0`.
5. Players being online is a refusal (`--refused`). A map that did not answer is unknown
   (`--unknown`). Neither is `--broken`.

### 1.2 Tokens

```css
:root {
  color-scheme: dark;

  /* grounds */
  --bg:             #111c28;  /* page */
  --surface:        #192635;  /* sections, tables, the title band */
  --surface-raised: #213142;  /* title strips, table header row, stripes, neutral messages */
  --surface-sunk:   #0b131c;  /* code, log lines */

  /* lines */
  --border:         #2c3d50;  /* around boxes; decorative */
  --border-control: #7388a0;  /* inputs, small buttons, tags; holds 3:1 */

  /* text */
  --ink:            #e8edf2;  /* body text, headings */
  --ink-soft:       #c3cdd7;  /* secondary text in messages and cells */
  --ink-muted:      #a3b1c0;  /* help, table headers, inactive tabs, footnotes */
  --ink-faint:      #97a5b4;  /* dimmed zeros, steps not reached, footer */

  /* the main action */
  --action:         #39c4ec;
  --action-hover:   #7ad9f5;
  --on-action:      #04202b;  /* text on --action */
  --focus:          #7ad9f5;  /* 2px ring, 2px offset */

  /* status: text, tinted ground, edge */
  --ok:             #7fd18f;  --ok-bg:      #14301d;  --ok-border:      #2f7d45;
  --refused:        #ffc46b;  --refused-bg: #2e2614;  --refused-border: #7d642f;
  --broken:         #ff9d94;  --broken-bg:  #33181a;  --broken-border:  #b85353;
  --unknown:        #c9a0ff;  --unknown-bg: #272040;  --unknown-border: #7a67bd;
}
```

The page colour is the night blue of the Obelisk icon's sky, lightened two steps. The
action colour is the cyan of the icon's core.

### 1.3 Contrast

Measured against `--bg`, `--surface` and `--surface-raised`:

| Pair | Lowest ratio | Floor |
| --- | --- | --- |
| `--ink` | 11.3 : 1 | 4.5 |
| `--ink-muted` | 6.1 : 1 | 4.5 |
| `--ink-faint` | 5.3 : 1 | 4.5 |
| Status text (`--ok`, `--refused`, `--broken`, `--unknown`) | 6.3 : 1 | 4.5 |
| Status text on its own `-bg` | 7.3 : 1 | 4.5 |
| `--on-action` on `--action` | 8.2 : 1 | 4.5 |
| `--border-control` | 3.6 : 1 | 3 |
| `--focus` | 8.3 : 1 | 3 |

Any new colour must be checked against the same grounds before it ships.

## 2. Type

Two system stacks. Nothing is downloaded, so the UI works with no internet.

```css
--font-sans: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
--font-mono: ui-monospace, SFMono-Regular, Menlo, monospace;
```

Sans is for sentences. Mono is for labels and data: section titles, table headers, tags,
badges, state words, numbers, times, and anything the admin types or the server said.

| Style | Face | Size / line | Weight | Case | Used for |
| --- | --- | --- | --- | --- | --- |
| Page title | sans | 26 / 1.2 | 700 | sentence | One per page |
| Section title | mono | 16 / 1.3 | 650 | sentence | Title strip of a section or steps box |
| Body | sans | 15 / 1.55 | 400 | sentence | Default; field labels at 600 |
| Message | sans | 13 / 1.55 | 400 | sentence | Message boxes |
| Help | sans | 12 / 1.5 | 400 | sentence | Under a field; footnotes; "how long" beside a state |
| Table header | mono | 11 / 1.4 | 600 | UPPERCASE, +0.7px | Column headers |
| Tag | mono | 10 / 1.4 | 600 | UPPERCASE, +0.7px | Markers beside a label |
| Badge | mono | 11 / 1.4 | 700 | UPPERCASE, +0.6px | Status labels |
| State | mono | 13 / 1.4 | 600 | sentence | Map state words |
| Code | mono | 0.9em | 400 | as typed | Commands, keys, log lines |

Numbers in tables are right-aligned with tabular figures. Help text is at most 62
characters wide.

## 3. Space and shape

```css
--radius-sm: 3px;   /* tags, badges, code, small buttons */
--radius-md: 4px;   /* buttons, inputs, messages, sections, tables */
```

There are no pills, no shadows and no gradients.

| What | Value |
| --- | --- |
| Page margin | 20px |
| Gap between blocks | 10px |
| Section side padding | 16px |
| Settings row padding | 8px top and bottom |
| Table cell padding | 4px 12px |
| Button padding | 9px 16px; small 0 7px |
| Input padding | 7px 10px |
| Content width | 940px at most |
| Label column in settings | 160px, right-aligned, 20px from the field |

## 4. Components

### Header

The page title and the tabs sit on a `--surface` band across the top of the page, with a
`--border` line under it. The current tab is `--ink` at weight 600 with a 2px `--ink`
underline; other tabs are `--ink-muted`.

### Buttons

- **Primary** (`<button>`): `--action` fill, `--on-action` text, weight 600, `--radius-md`.
  One per page.
- **Section** (`class=second`): same size, `--ink` text, a 1px `--border-control` outline
  that turns `--ink` on hover. For a section's own main action when it is not the page's.
- **Secondary** (`class=ghost`): underlined `--ink` text, no box. Example: "Discard all"
  beside "Apply now".
- **Small row button:** 12px, 1px `--border-control` outline, `--radius-sm`. Example: "Start".
- **Disabled:** 45% opacity, and always beside one sentence saying why and what unlocks it.
- **Focus:** 2px solid `--focus` with a 2px offset, on every control.

Labels are a verb and its object in sentence case: "Apply now", "Stop cluster". Never
"OK", "Submit" or "Yes".

Which button is filled on each page:

| Page | Filled button |
| --- | --- |
| Setup and sign-in | Continue / Sign in |
| Settings | Save changes |
| Cluster | Apply now in the pending panel when changes are waiting; otherwise the plan's Launch cluster or Apply and restart |
| Data | Back up now |
| A map's page | None. Nothing on it is the one thing to press. |

A page may have no filled button. It may not have two.

### Messages

A box with the status ground and edge, `--radius-md`, 10px 13px padding. It opens with the
kind as a bold word in the status colour, followed by a full stop. The sentence after it
is in `--ink`, with its first clause in bold.

| Kind word | Ground, edge, word colour | When |
| --- | --- | --- |
| Note. | `--surface-raised`, `--border`, `--ink-muted` | A neutral fact |
| Done. | `--ok-bg`, `--ok-border`, `--ok` | It worked, and Obelisk checked |
| Not applied. / Not saved. | `--refused-bg`, `--refused-border`, `--refused` | A refusal |
| Broken. | `--broken-bg`, `--broken-border`, `--broken` | A failure |
| Unknown. | `--unknown-bg`, `--unknown-border`, `--unknown` | Obelisk could not check |

A refusal appears on the page where the button was pressed, directly above that button.
Do not stack more than two messages: if three things are wrong, say the cause.

Amber carries more than one case, so its kind word names which. These are the words in
use; pick the one that fits before coining another.

| Kind word | Case |
| --- | --- |
| Not applied. / Not saved. / Not started. / Not stopped. / Not restored. / Not sent. / Not signed in. / Not done. | An action was refused. "Not done." is the fallback when the caller only has a sentence. |
| Not set up. / Not connected. / Not available. / Not watching. / Not ready. | A feature is off, missing or waiting on a setting. |
| Not up to date. | A newer version exists. |
| Careful. / Confirm. / Cannot be undone. | A warning before an action, in rising order of weight. |
| Nothing to restore. | The thing asked for is not there. |

Neutral messages that report progress open with the action and a colon in place of
"Note.": "Working:", "Applying now:".

In code, a message is either `ui.say(kind, html, word)` or a literal that opens with
`<b class=kind>`. `test_ui` reads `ui.py` and `app.py` and fails on one that does not.

### Sections and settings rows

A section is a `--surface` box with a `--border` edge. Its title sits on a
`--surface-raised` strip across the top, with a `--border` line under the strip.

Settings rows have the label in a right-aligned left column and the field and help in the
right column. Rows are striped (`--surface` and `--surface-raised`) with no lines between
them. Below 460px wide, the label stacks above the field.

- Inputs sit on `--bg` with a `--border-control` edge.
- A read-only field has a dashed edge and `--ink-muted` text, and its help says where it
  can be changed.
- A tag sits under the label. "CHANGED" is outlined in `--border-control` with `--ink`
  text. Other tags are `--ink-muted` on `--border`.
- A row whose value differs from what is running has a 3px `--ink` bar down its left edge.
- Number fields are 110px wide. (Units beside them are proposed; see section 7.)

### Tables

A `--surface` box with a `--border` edge. The header row is on `--surface-raised` with
`--ink` text. Data rows are striped. Map names are normal weight with a dotted underline,
because they open the map's page. A zero in a count column is `--ink-faint`, so non-zero
counts stand out. The footnote under a table is 12px `--ink-muted`.

### State and badges

A state is a shaped mark and a word in the status colour, in mono.

| State | Mark | Example words |
| --- | --- | --- |
| ok | filled circle | Serving, Up to date |
| in progress | filled circle, `--ink` | Starting, Saving |
| refused | diamond | Held down, Not set up |
| broken | square | Crash loop, Crashed |
| unknown | hollow circle | Not known, Could not check |

A badge is a small square label: status ground, edge and text colour, mono capitals,
`--radius-sm`, 3px 8px padding.

A container that restarts every few seconds is broken, even though Docker calls it
running.

### Activity rows

The Activity feed is a ruled list, not a stack of cards. Each row has a head line and a
sentence under it:

- **Head:** the time in mono `--ink-faint`; the kind as a word with a shaped mark; the
  event name at the right in mono `--ink-muted`.
- **Sentence:** in `--ink`. Under it, any fields as `code`, and a "details" fold that
  opens by itself on a Broken row.
- Rows are separated by a `--border` line. A Broken row also has the `--broken-bg` ground.

| Kind word | Mark and colour | Events |
| --- | --- | --- |
| Done | circle, `--ok` | It finished and worked |
| Broken | square, `--broken` | It failed, or the announcer called it an error |
| Refused / Not set up / Partly done / Waiting / Warning | diamond, `--refused` | Held back or needs a look; the word says which |
| Unknown | hollow circle, `--unknown` | The check itself could not be made |
| Started / Working / Stopped / Update | no mark, `--ink-muted` | Progress and news |
| (none) | | A plain note. Nothing to flag needs no label. |

There are no emoji. Discord prints an icon per event and this page prints the word that
icon stands for: both read the one table in `announce.ICONS`, so they cannot disagree
about whether something worked. A job in progress is neutral, its bar included.

### Steps box

For anything the admin must do outside Obelisk. A `--surface` box with the instruction as
a title on a `--surface-raised` strip, then a numbered list. It is neutral: it does not
use `--action`. One action per step, five steps at most. Bold what to click; put what to
type in `code`.

### Progress

A row of 4px bars with a label under each. Done steps use `--ok`. The current step is
`--ink` at weight 700 and pulses; the pulse stops under `prefers-reduced-motion`. A failed
step uses `--broken`, and a Broken message under the bars says why. Show progress only
once the job has really started.

## 5. Voice

Every message answers three questions in this order: what happened, why, and what to do
next. Leave a part out only when it is truly empty, and then say so ("Nothing to do").

> **Not applied. 4 players are online.** Applying now would restart their servers, so
> nothing was changed. Wait until the cluster is empty, or tick "apply even with players
> online" and press Apply now again.

> **Broken. Ragnarok keeps crashing.** It restarted 5 times in 10 minutes, so Obelisk
> stopped restarting it. Open Ragnarok to read its last log lines.

> **Unknown. Aberration did not answer.** It is not known whether anyone is on it, so it
> is not counted as empty.

Rules:

1. Lead with the fact as a full sentence, with its number or name. "4 players are online",
   not "Cannot apply".
2. Say a refusal as a refusal and add "nothing was changed". The admin's first question
   is whether something broke.
3. Say unknown as unknown. Do not guess and do not round it to fine.
4. Say an action is happening only once it has started: after the lock is held, the last
   checks have passed and the call that does the work has been made. Say it once, not on
   every poll. (This is engineering rule 4 in `CLAUDE.md`.)
5. Give the next step as an instruction that names the button or page.
6. Use numbered steps for anything over two actions.
7. Use the words on the admin's screen: Docker tab, Console, Logs, map. Not container
   shell, stdout or service.
8. Short sentences, present tense, sentence case. No "please", "oops", "successfully",
   exclamation marks or emoji.
9. Give a time with its age when it is not live: "Player counts are from 40 seconds ago."
10. Show the raw error once, in `code`, after the plain sentence. Never instead of it.

There are no icons. State is a word and a shaped mark drawn in CSS. The logo in
`docs/obelisk.svg` is the app icon only and does not appear in the page header.

## 6. Decisions left at the shipped look

These were compared and no preference was given, so they stay as shipped:

- Healthy states keep their green.
- Sections keep their box and outline; messages keep their tinted fill.
- Headings are sans, not serif. Tabs, the page title and button labels are sans, not mono.
- Map state words are in sentence case, not capitals.
- The page title and the tabs stay on two lines.
- Rows that need attention are not tinted, and rows do not end in an arrow.
- Player names are not shown beside the count.
- Help text is always visible under every setting.

Compared and rejected: square corners, a warm or neutral grey page, a darker page,
underlined fields, outlined sections with no fill, mono for all text, a softer or
outlined action button.

## 7. Behaviour chosen alongside the look

These were chosen in the same comparison as the look, but each one is behaviour, not
styling. They are sorted by where they stand.

### Built

Each of these only displays something the app already knew.

| Where | What |
| --- | --- |
| Header | A summary beside the title: "no problems", "2 problems" (a link to the Cluster page), or "map status not known". A problem is a map that is looping or failing, Docker not answering, or a background job the loop guard is reporting. See "The remembered status" below. |
| Header | A count of waiting changes on the Cluster tab. It is the pending panel's own list, counted, so the tab and the panel cannot disagree. |
| Footer | The build, whether any background job is failing, and when the last backup was. Not shown before sign-in. |
| Settings | Under a field whose change is waiting: "Running now: `30`. This change is waiting to be applied." |
| Settings | Under a field that differs from the game default: "The game default is `1.0`." |
| Settings | Beside Save: "2 changes not saved", counted in the page as fields are edited. |
| Steps box | A copy button beside anything to type. It says "copied" only once the copy has worked. |

### The remembered status

Asking Docker about every map is too slow to do on every page. The restart-loop watch
already does it every two minutes, so it now keeps what it read, with the time, in
`app.CLUSTER_STATUS`. The Cluster page refreshes it too, since it asks for itself. No
new loop was added.

The summary is honest about being a memory:

- With no reading yet, or one older than five minutes (two passes of the watch and a
  little over), the maps are "not known". They are never assumed fine.
- A pass that fails keeps nothing, so the last reading ages out.
- For the first two minutes after Obelisk starts, pages other than Cluster say "map
  status not known", because the watch has not made its first pass.
- Background job failures are read live and counted even when the maps are not known.

Nothing acts on the remembered status. It is for display.

### Already there under another name

Looking at the code showed these existed before the comparison was run.

| Proposed | What the app has |
| --- | --- |
| "Show them" on the pending note | The pending panel lists every waiting change with its old and new value. |
| A "NEEDS RESTART" tag | Tags on each setting say what a change disturbs: "restarts the cluster", "staging only", "needs Obelisk restarted". |
| "Show last log lines" | A failing map's row has a "why it is failing" fold with the end of its log. |
| Elapsed time on the running step | The progress steps show elapsed time, and a booting map says whether its wait is normal. |

### Not built, and what each needs

| Proposed | Needs |
| --- | --- |
| The next restart in the header summary | "Next restart" has to be derived from the update window and the empty-cluster watch, like "applies itself at" below. |
| "How long" beside each map's state, and a memory bar | The remembered status could feed "how long". Memory needs figures the app does not collect. |
| A fix button in the row: "Start", "Check again" | New actions on the live cluster. Each needs its own handler, lock and refusal path under rule 4. |
| A link at the end of a message ("Open Ragnarok") | Each message has to know which page fixes it. That is per-message work, like the kind words were. |
| The time and a repeat count on a message | Messages are drawn fresh on each page load and nothing remembers when one first appeared. It needs stored state. |
| A consequence line on Apply, and "applies itself at 04:00" | "Applies itself" is only true for some settings of the update window and the empty-cluster watch. The line has to be derived from the engine, or it will promise something that does not happen. |
| Undo beside "Running now" | The settings page is one form; a second action inside it needs care not to post the whole page. |
| Reset beside the game default | The same. |
| Units beside number fields | The schema has no unit for its 194 settings. They would have to be written in. |
| Rough time left under the progress steps | A booting map already gets this. The other jobs have no history to estimate from. |

Two cautions from the comparison still apply to the table features: with "how long", a
row button and a memory bar all present, the map table is crowded at narrow widths, so
check it at 400px before shipping all three.

## 8. Mapping to the stylesheet

Before this spec, the `CSS` string in `obelisk/ui.py` held 54 distinct colours, 9 corner
radii and 7 font sizes, and defined no focus style. The table below is what moved it here.

Applied: every row of the table except the kind word, and the tokens are declared once
at the top of the stylesheet. `test_ui` fails if a literal colour appears below them, or
if `--action` is used by anything but the button.

Applied after the first pass:

- **Kind words.** Every message opens with the word for its kind.
- **Messages in the wrong colour.** Each message was read and given its real kind. The
  ones that moved: an available update, "before this cluster can start", a rejected
  setting, plan problems, the cloud and backup cautions, and the server image updating
  itself were red and are amber. A version check that failed, a count that has gone
  stale, and "no map answered" were grey or amber and are violet. Results of a finished
  action were grey notes and are green "Done." messages.

- **One filled button per page.** Section 4 lists which. `test_ui` and `test_app` count
  the filled buttons on each page.

- **The relay's own status page.** `obelisk/bot.py` cannot import `ui.py`, because it
  has to run on its own, so `STATUS_CSS` repeats the token values. `test_relay` fails
  if the two copies differ. That page is switched off inside Obelisk and only shows
  when the relay is run standalone.

- **Activity rows.** Drawn as section 4 describes. The old rows were cards with a
  coloured left edge and Discord's emoji.

Not applied yet:

- The "not built" part of section 7. Sections 1 to 5 are applied, except units beside
  number fields, which section 7 lists.

| Today | Change to |
| --- | --- |
| `#12151a` page, `#1a1f27` sections, `#161b22` / `#1d2530` panels | `--bg`, `--surface`, `--surface-raised` |
| 8 hairline greys | `--border`; `--border-control` on inputs and small buttons |
| `#303845` input edges (1.6 : 1) | `--border-control` (3.6 : 1 or better) |
| `#5b6472` timestamps, counts, footer (3.1 : 1) | `--ink-faint` (5.3 : 1 or better) |
| `#2f6feb` button, white text | `--action`, `--on-action` |
| `#2f6feb` on `.st.now`, `.ev.busy`, `.callout`, `.tag.chg`, `.index a:hover` | Neutral: `--ink` or `--border-control` |
| `.problem` under Apply for "players are online" | A `--refused` message |
| `.problem` under Apply for "maps did not answer" | An `--unknown` message |
| `.note`, `.warn`, `.problem` with no kind word | Add the kind word; set the sentence in `--ink` |
| Three greens, three ambers, three reds for status text | One each: `--ok`, `--refused`, `--broken` |
| Radii of 4 to 10px and 999px | `--radius-sm`, `--radius-md` |
| `legend`, `th`, `.tag` in tracked 11px capitals | Section titles in sentence case on a strip; `th` and tags in mono capitals |
| `button.ghost` filled grey | Underlined text |
| `.badge` pill | Small square label |
| No `:focus-visible` rule | 2px `--focus` ring on every control |
| 14px base | 15px base |
