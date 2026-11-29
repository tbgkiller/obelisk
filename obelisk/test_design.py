"""
The design language is written down, and the stylesheet cannot quietly leave it.

docs/DESIGN.md gives every colour in the admin UI a meaning: amber is "did not happen,
nothing broke", red is "broke", purple is "not known". A colour picked by taste for a
new screen is how a refusal ends up reading as an outage. So every colour in ui.CSS
must be one the design file lists. Adding a colour means giving it a meaning there
first, in the same pull request.
"""

import os
import re
import sys

from . import ui

fails = []
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DESIGN = os.path.join(ROOT, "docs", "DESIGN.md")
CLAUDE = os.path.join(ROOT, "CLAUDE.md")
HEX = re.compile(r"#[0-9a-fA-F]{3,6}\b")


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else " :: %s" % (detail,)))
    if not cond:
        fails.append(name)


check("docs/DESIGN.md exists", os.path.isfile(DESIGN), DESIGN)
doc = open(DESIGN, encoding="utf-8").read().lower() if os.path.isfile(DESIGN) else ""

used = sorted(set(c.lower() for c in HEX.findall(ui.CSS)))
check("ui.CSS has colours to check", len(used) > 20, used)
missing = [c for c in used if c not in doc]
check("every colour in ui.CSS is listed in docs/DESIGN.md", not missing, missing)

# The check must be able to fail: a colour nobody would pick is not in the file.
check("a planted colour is caught", "#c0ffee" not in doc)

claude = open(CLAUDE, encoding="utf-8").read() if os.path.isfile(CLAUDE) else ""
check("CLAUDE.md points at the design language", "docs/DESIGN.md" in claude)

print("\n%d failure(s)" % len(fails) if fails else "\nall passed")
sys.exit(1 if fails else 0)
