"""A reading compiles with amsmath + amssymb alone (coordinator's ruling, 2026-12-24). A name only another package
defines is written as the nearest one these two define, unless it is kept with its package (`NEEDS`), and the reading says so: each line that got one carries
`stand_in` (the names it replaced) and the reading's top level `stand_ins` (how often each). The stand-ins change the
ink (rsfs's script is not cmsy's calligraphic), which is the known price of the rule.

Only names with no exact amssymb equivalent are here; an exact one is written by the name table itself
(`pdfreader.texmap._MATHABX_PLAIN`)."""
import re

#: name -> the amsmath/amssymb name that stands in for it
STAND_IN = {"widecheck": "check"}       # mathabx: its wide inverted hat; the accent of one letter's width

#: name -> the package it is kept with, named in the reading's top-level `needs`. \mathscr stays (coordinator,
#: 2026-12-25): as \mathcal it cost 212 -> 260 on the six outside pages that use it, a letter shape the stand-in
#: itself made wrong, and mathrsfs is in every TeX distribution.
NEEDS = {"mathscr": "mathrsfs", "mathbbm": "bbm"}      # bbm: the indicator 𝟙, which no amssymb glyph draws
_NEEDED = re.compile(r"\\(" + "|".join(NEEDS) + r")(?![A-Za-z])")

_NAME = re.compile(r"\\(" + "|".join(STAND_IN) + r")(?![A-Za-z])")
_FIELDS = ("text", "text_display", "latex")


def apply(data: dict) -> int:
    """Replace the names in every line of a lines.json dict, in place; the number replaced."""
    total: dict = {}
    needs: set = set()
    for pg in data.get("pages") or []:
        for ln in pg.get("lines") or []:
            for f in _FIELDS:
                t = ln.get(f)
                if isinstance(t, str) and "\\" in t:
                    needs.update(NEEDS[n] for n in _NEEDED.findall(t))
            seen = set()
            for f in _FIELDS:
                t = ln.get(f)
                if not isinstance(t, str) or "\\" not in t:
                    continue
                found = _NAME.findall(t)
                if not found:
                    continue
                ln[f] = _NAME.sub(lambda m: "\\" + STAND_IN[m.group(1)], t)
                if f == "text":
                    for n in found:
                        total[n] = total.get(n, 0) + 1
                seen.update(found)
            if seen:
                ln["stand_in"] = sorted("\\" + n for n in seen)
    if needs:
        data["needs"] = sorted(set(data.get("needs") or []) | needs)
    if total:
        st = data.setdefault("stand_ins", {})
        for n, c in total.items():
            k = f"\\{n}\u2192\\{STAND_IN[n]}"
            st[k] = st.get(k, 0) + c
    return sum(total.values())
