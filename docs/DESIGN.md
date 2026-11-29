# Obelisk design language

This is how Obelisk's web UI looks, reads and behaves. Follow it for every change to a
page, a message, a button or a colour. [CLAUDE.md](../CLAUDE.md) makes it a standing rule.

It was written down from the UI as it already is (`obelisk/ui.py`, the `CSS` string at the
top). Where the two disagree, the CSS was usually right and this file is out of date: fix
the file in the same pull request. Where the CSS has drifted from this file (see
[Known drift](#known-drift)), new work follows this file.

The one-sentence version: **a quiet dark page where colour always means something, and
every sentence tells an admin what happened, why, and what to do next.**

## Who it is for

One person running an ARK cluster on a home server, often from a phone, often while
something is going wrong. They are not a developer. They have an Unraid Docker tab, not a
terminal. They will read one sentence, not a paragraph, and they will act on it.

Everything below follows from that: calm surfaces, colour reserved for state, plain
words, and no action that hides what it did.

## 1. Colour

The page is dark (`color-scheme:dark`) and has no light theme. Colour is a vocabulary,
not decoration. If something is coloured, it is telling you a state.

### Surfaces and text

| Role | Value | Used for |
|---|---|---|
| Page background | `#12151a` | `body`, sticky header and toolbar, inputs, list rows |
| Raised surface | `#1a1f27` | `fieldset`, `table`, index pills |
| Panel surface | `#161b22` | dashboard `.panel`, activity `.ev` |
| Sunken / code | `#0f1620` | `pre`, `code` inside callouts |
| Read-only input | `#171b22` | `input[readonly]`, with a dashed border |
| Border | `#262d38` | fieldsets, tables, nav underline, tags |
| Inner divider | `#20262f` / `#232b36` | rows inside a fieldset or table |
| Control border | `#303845` | inputs, chips, row buttons; `#3d4757` on hover |
| Text | `#e6e9ef` | body text, labels, active tab |
| Secondary text | `#a9b4c4` | chips, row buttons, note text |
| Muted text | `#8b94a3` | help, legends, table headers, inactive tabs |
| Faint text | `#5b6472` | timestamps, counts, footer, steps not reached |

### The state colours

Six meanings. Each has a text colour, a border and a dark tinted fill, so the same state
looks the same whether it is a banner, a badge, a chip or a button.

| Meaning | Text | Border | Fill | Classes |
|---|---|---|---|---|
| **Neutral / information.** It worked, or here is a fact. | `#a9b4c4` | `#2b3542` | `#1d2530` | `.note` |
| **Action / in progress / changed.** The thing to press, the step running now, a value you edited. | `#7fb2ff` | `#2f6feb` | `#17324a` | `button`, `.st.now`, `.ev.busy`, `.tag.chg`, `.callout` |
| **Good / done / current.** | `#7fd18f` | `#2f7d45` | `#16351f` | `.badge.good`, `.chip.ok`, `.st.done`, `.current`, `.staged` |
| **Amber: did not happen, nothing broke.** Refused, not set up, waiting, newer version available, a reversible removal. | `#ffc46b` (`#e8c37a` in banners) | `#7d642f` | `#2a2519` / `#1b1710` | `.warn`, `.badge.new`, `.chip.new`, `.newer`, `.whoact.bite` |
| **Red: broke, or cannot be undone lightly.** A failure part way, a crash, a ban. | `#ff9d94` (`#ffb4ab` in banners) | `#7d2f2f` | `#2a1d1f` / `#38191b` | `.problem`, `.badge.bad`, `.chip.bad`, `.st.bad`, `.ev.err`, `.whoact.worst` |
| **Purple: not known.** Could not check, did not answer. | `#c9a0ff` | `#4d3f7d` | `#2b2440` | `.unknown`, `.badge.unk`, `.chip.unk` |

Rules:

- **Unknown is never green and never quiet.** "Could not check" gets purple. A checker
  that said "up to date" about a question it never asked is the failure this colour
  exists to prevent.
- **Amber is not red.** A refusal touched nothing; a failure part way did. Using red for
  "not set up" makes an unconnected cloud read as an outage. Using grey makes it read as
  done.
- **Weight matches consequence.** Talking to a player is neutral, kicking is amber,
  banning is red. Two actions with different costs never share a colour, especially when
  they sit next to each other.
- Blue is the one primary action on a form. A form has at most one solid blue button.
- Never introduce a new colour for a new component. Pick the meaning, then use its row.

### Other shades in use

These are the same meanings in a second strength (hover, a stronger fill, a lighter
text on a tint). Use them only in the role listed.

| Value | Meaning | Role |
|---|---|---|
| `#fff` | Action | Text on a solid blue button |
| `#151d2b` | Action | Fill of a running activity event (`.ev.busy`) |
| `#b8c6d9` | Action | Step text inside the callout |
| `#2a3140` / `#2a2f36` | Neutral | Track of a stepper step not reached, and of a progress bar |
| `#16241b` / `#27452f` / `#a9d8b5` | Good | Fill, border and text of `.staged` |
| `#3a2f14` | Amber | Fill of `.badge.new` |
| `#4a3f22` | Amber | Border of the `.warn` banner |
| `#a1812f` | Amber | Hover border of an amber row button |
| `#e5534b` | Red | Solid red: the failed step's bar, the error event's left border |
| `#1e1618` | Red | Fill of an error activity event |
| `#1d1214` | Red | Hover fill of a red row button |
| `#4a2b2e` | Red | Border of the `.problem` banner |
| `#a13a3a` | Red | Hover border of a red row button |

`obelisk/test_design.py` fails CI when `ui.CSS` uses a colour this file does not list.
To add one, give it a meaning and a role here first.

## 2. Type

- **Family:** `ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif`.
  Monospace (`ui-monospace, SFMono-Regular, Menlo, monospace`) only for `code`, `pre`,
  textareas that hold ids or ini lines, and server output.
- **Base:** 14px, line-height 1.55.
- **Scale:** use these sizes and no others.

| Size | Use |
|---|---|
| 19px | Page title (`h1`), one per page |
| 15px | Callout heading (`.callout strong`) |
| 14px | Body text, labels, inputs, buttons |
| 13px | Banners (`.note`, `.warn`, `.problem`), nav tabs, callout steps, section headings (`.areah`) |
| 12px (12.5px for textareas) | Help text, chips, row buttons, small tables, `pre` |
| 11px | Legends, table headers, panel titles, timestamps, counts, footer |
| 10px | `.tag` only |

- **Small caps labels:** legends, table headers, panel titles and section headings are
  uppercase, letter-spacing `.6px` (`.4px` for `.areah`), muted colour. Body text is
  never uppercase.
- **Weight:** 600 for labels, buttons, the active tab and the bold lead of a banner. 700
  only for the stepper's current or failed step. Everything else is 400 or 500.
- **Numbers** in tables and counts are right-aligned with `font-variant-numeric:
  tabular-nums` (`.num`, `.count`, `.evtime`).
- **Help text** stops at `max-width:62ch` so it stays readable on a wide screen.

## 3. Space and shape

- **Page:** `padding:24px`, content column `max-width:940px`, centred.
- **Spacing steps:** 2, 4, 6, 8, 10, 12, 14, 16, 22, 26px. Gaps between items in a row
  are 6 to 10px; between blocks, 10 to 16px; between sections (`.area`), 26px.
- **Radii:**

| Radius | Use |
|---|---|
| 4px | `.tag`, inline `code` |
| 6px | chips, row buttons, `pre` |
| 7px | inputs, buttons |
| 8px | banners, list rows, map pickers |
| 9 to 10px | fieldsets, tables, panels, cards, callouts |
| 999px | badges and index pills |

- **Borders** are always 1px solid. Dashed means "not live": a read-only input, a map
  that did not answer (`.whorow.quiet`). Dotted underlines mark a link in a place where
  a link would otherwise look like text (`.maplink`, `.jump a`). The activity feed uses a
  3px left border to carry state.
- **No shadows, no gradients.** Depth is a one-step change of surface colour and a border.
- **Motion:** one animation, the `pulse` on the step running now. Width transitions on
  progress bars. Nothing else moves.

## 4. Layout

- **Header:** title, then the four tabs (Cluster, Settings, Data, Activity). The header
  is sticky. On the settings page, the search and Save toolbar is sticky directly under
  it, at `top:var(--topH)` measured by `STICKY_JS`. Never hardcode that offset.
- **Sections:** a long page is split into areas (`.area` with an `.areah` heading) that
  match the jump links at the top (`.jump`). A heading names the section you are in.
- **Every multi-item row wraps** (`flex-wrap:wrap`). The page has to work on a phone, and
  a row with no give breaks first there.
- **One answer, one place.** If two pages would render the same table, it belongs on one
  of them. Two places for an answer are two places for it to disagree with itself.

## 5. Components

Use these. Before adding a component, check this list; before adding a class, check that
the name is not already taken further down the stylesheet (equal specificity, later
wins, which is how player names once inherited a mod's look).

- **Fieldset** (`fieldset` + `legend`): the unit of a page. A raised box with an
  uppercase legend. Settings groups' legends are a `.gtoggle` button that collapses the
  group.
- **Field** (`.f`): label, control, then `.help` underneath. Help says what the setting
  does in the admin's terms and what happens if they change it.
- **Inputs:** page-background fill, `#303845` border, 7px radius, `max-width:460px`.
  Read-only inputs are dashed and muted. Changed values get a `.tag.chg`.
- **Buttons:**
  - `button`: solid blue, white text. The primary action, one per form.
  - `button.ghost`: grey. Secondary actions (Discard, Expand all, Save this map).
  - `.whoact` with `.talk`, `.bite`, `.worst`: small outlined row actions, neutral,
    amber, red by consequence.
  - Disabled is `opacity:.45` and says why next to it (see Voice). A form that is
    submitting sets `data-busy`.
- **Banners** (`.note`, `.warn`, `.problem`, `.staged`): one block of 13px text on the
  state's tint. Lead with a bold sentence that is the whole message; the rest is the
  reason and the next step. Pick the class by meaning (section 1), never by how loud
  you want it to be.
- **Callout** (`.callout`): blue-bordered, for the one thing a person must do before
  anything else on the page works, such as getting the setup code. A bold heading
  phrased as the action, then numbered `.steps`. At most one per page.
- **Numbered steps** (`ol.steps`): for instructions a person follows outside Obelisk.
  One action per step, in their words, naming exactly what they will see.
- **Table:** raised, rounded, uppercase muted headers, inner dividers, last row without
  a border. Numbers in `.num`.
- **Badge** (`.badge.good|bad|new|unk`): a pill for the state of one thing (a version, a
  map).
- **Chip** (`.chip.ok|bad|new|unk`): small outlined label in a wrapping `.chips` row, for
  many things at once (mods).
- **Stepper** (`.stepper` > `.st.done|now|bad`): progress of a multi-step job. The phases
  are defined once (`PRIME_PHASES`, `APPLY_PHASES`, `STOP_PHASES`).
- **Activity event** (`.ev`, `.ev.err|warn|busy`): time, icon, name, sentence, optional
  fields and a `details` for the raw output.
- **List rows** (`.whorow`): a bordered row with the name on the left and actions pushed
  right (`.whoacts`). Confirmations replace the row's buttons in place; they are not a
  dialog and not a banner at the top of the page.
- **Panel** (`.panel` + `.ptitle`): a smaller box on the dashboard.
- **Server output** (`pre`): shown as the server said it, wrapped, never scrolled
  sideways.

## 6. Voice and copy

Obelisk speaks like a calm colleague standing next to the admin. The same rules apply to
the UI, the Activity feed and Discord announcements.

- **Plain words, whole sentences.** "No map answered the last poll, so this is not an
  empty cluster, it is an unanswered question." Not "Poll failed (0/10)".
- **Say what happened, why, and what to do next**, in that order. A message with no next
  step is unfinished.
- **Use the admin's world, not ours.** "Open the **Docker** tab. Left-click the
  **Obelisk** icon and choose **Console**." Name the button they will press, in bold, as
  it is labelled on their screen. Give a shell command as the fallback, not the first
  route.
- **Never claim what you have not checked.** "Not known" is an answer; "up to date" when
  the check failed is a lie. A dash in a table means not known, and the page says so.
- **Announce after, not before** (CLAUDE.md rule 4). "Applying now" only once it is. A
  refusal is said with its reason, on the page where the button was pressed and in the
  Activity feed. A button that does nothing must say why.
- **Confirmations say the cost and the undo.** "Ban Alice from the whole cluster? They are
  removed from every map, not just The Island, and stay out until somebody unbans them.
  Nothing they built is deleted. Nothing has been done yet." Match the guard to the
  damage: a click-through for a kick, typing the name for a ban.
- **Name the thing a person might confuse it with.** "This is not your in-game admin
  password."
- **Times and counts are concrete.** "Next try in about 3 minutes." "2 changes pending."
  Pluralise properly. Stamp results with the time they happened, so this morning's
  banner is not read as this minute's.
- **Sentence case** for buttons, legends in source, headings and labels. Buttons are
  verbs: "Apply now", "Save changes", "Yes, kick Alice". A confirming button repeats the
  action and the target.
- **No jargon without its meaning.** If a term is unavoidable (RCON, prime, stage), the
  help text says what it is the first time.
- **Write each sentence once.** A reason shown in two places is one constant
  (`NO_RELAY_WHY`, `DASH_MEANS`), so the two can never drift.

## 7. How to change the UI

1. Use an existing component and an existing colour row. If neither fits, add it to this
   file in the same pull request, with the meaning it carries.
2. Put styles in `ui.CSS`. Inline `style=` is for one-off spacing only, never colour.
3. A comment above a CSS rule says why it looks that way when the reason is not obvious.
   Several in the stylesheet record a bug the look prevents; keep them.
4. `obelisk/test_design.py` keeps the stylesheet to the colours listed here.
   `obelisk/test_ui.py` checks rendered output and some CSS rules. Add a check when a
   look carries meaning that would be easy to lose (the kick and ban colours are
   examples).
5. Look at it at phone width before calling it done.

## Known drift

Values in the code today that do not match this file. Fix them when you are next in that
code; do not copy them.

- `.ok` is `#3fb950` and the read-only status page in `obelisk/bot.py` uses `#3fb950`,
  `#f85149` and `#d29922` for good, bad and warning. The admin UI's state colours above
  are the standard.
- `.ev.warn` uses `#d29922` for its border where amber elsewhere is `#7d642f`.
- `.evbar` progress fill is `#5b9`; it should be the good or action colour.
- A few rejection messages use inline `style="color:#ff9d94"` instead of a class.
- Some counts still read "map(s)" and "minute(s)". New copy pluralises properly.
- The colours are literal hex values repeated through the stylesheet rather than CSS
  custom properties. Moving to `--` tokens named after the meanings above (for example
  `--amber-text`) would be a welcome refactor, but `test_ui.py` asserts some literal
  rules, so it needs those checks updated in the same change.
