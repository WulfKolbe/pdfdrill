"""A reading's text and formulas against a reference text, page by page: the text gate of a merged reading.

Per page: CER of the prose letters (maths and the page's furniture out), CER of the maths, and formulas exact (all,
display rows, inline, and those of more than one item). The measuring pieces are the group's own, pinned, so the
numbers match every other session's: `board_run` (drillgroup scripts: split_math, plain, letters, cer, norm_math,
leaves, without_furniture) and `from_tex` (cspdrill t0175 at 7f29eeb), loaded from the folders given.

    python3 -m pdfdrill.latexin.textgate reading.lines.json ref-1.tex [ref-2.tex ...] [--pages 1,5,9]
        [--board-run DIR] [--fexact DIR]

--pages picks the reading's pages (1-based) that the references stand for, in order; by default the first ones.
"""
from __future__ import annotations

import importlib
import json
import os
import re
import sys

BOARD_RUN = "~/drillgroup/scripts"
FEXACT = "~/drillgroup/work/run-files/cspdrill-7f29eeb"
_ENV = re.compile(r"^\\begin\{(\w+\*?)\}|\\end\{\w+\*?\}$")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def formula_units(span: str) -> list[str]:
    """A maths span -> its formula units: delimiters, environment and \\tag out; an aligned display splits into rows"""
    t = span.strip()
    t = re.sub(r"^\$\$?|\$\$?$|^\\[\[(]|\\[\])]$", "", t)
    t = _ENV.sub("", t.strip()); t = _ENV.sub("", t.strip())
    t = re.sub(r"\\tag\{[^{}]*\}", "", t)
    rows = [r.replace("&", " ").strip() for r in re.split(r"\\\\", t)] if re.search(r"\\\\", t) else [t.replace("&", " ").strip()]
    return [r for r in rows if r and not re.fullmatch(r"\;*\s*\\vdots|\\vdots", r)]


def page_row(ref: str, page: dict, br, fx) -> dict:
    """One page of a reading against its reference text; br is board_run, fx the module with from_tex"""
    def items(u):
        try:
            return fx.from_tex(u)
        except Exception:
            return None
    ref = _IMAGE.sub(" ", ref)
    rtext, rmath = br.split_math(ref)
    rl = br.letters(br.plain(rtext))
    hl = br.without_furniture(page, br.leaves(page))
    htext, hmath = br.split_math(" ".join(ln["text"] for ln in hl))
    rm = "".join(br.norm_math(re.sub(r"\\tag\{[^{}]*\}", "", x)) for x in rmath)
    hu = [h for h in (items(u) for x in hmath for u in formula_units(x)) if h]
    row = {"ref_letters": len(rl), "cer": br.cer(rl, br.letters(br.plain(htext))), "ref_maths": len(rm),
           "math_cer": br.cer(rm, "".join(br.norm_math(x) for x in hmath)), "spans": len(hmath),
           "formulas": [0, 0], "display": [0, 0], "inline": [0, 0], "multi": [0, 0]}
    for x in rmath:
        isd = x.startswith(("\\[", "\\begin", "$$"))
        for u in formula_units(x):
            it = items(u)
            ok = bool(it) and it in hu
            for k in ("formulas", "display" if isd else "inline") + (("multi",) if it and len(it) > 1 else ()):
                row[k][0] += ok; row[k][1] += 1
    return row


def load(board_run: str = BOARD_RUN, fexact: str = FEXACT):
    """The two pinned measuring modules, imported from their folders"""
    mods = []
    for d, name in ((board_run, "board_run"), (fexact, "t0175_patentme")):
        sys.path.insert(0, os.path.expanduser(d))
        try:
            mods.append(importlib.import_module(name))
        finally:
            sys.path.pop(0)
    return mods


def main(argv: list[str]) -> int:
    opts = {"--pages": None, "--board-run": BOARD_RUN, "--fexact": FEXACT}
    args = []
    it = iter(argv)
    for a in it:
        if a in opts:
            opts[a] = next(it)
        else:
            args.append(a)
    reading, refs = args[0], args[1:]
    br, fx = load(opts["--board-run"], opts["--fexact"])
    pages = json.load(open(reading, encoding="utf-8"))["pages"]
    pick = [int(p) - 1 for p in opts["--pages"].split(",")] if opts["--pages"] else list(range(len(refs)))
    f = lambda c: f"{c[0]}/{c[1]}"
    print("page\tref_letters\tcer\tref_maths\tmath_cer\tformulas_exact\tdisplay_rows_exact\tinline_exact\tmulti_token_exact\tspans")
    tot = {"formulas": [0, 0], "multi": [0, 0]}
    for ref, p in zip(refs, pick):
        r = page_row(open(ref, encoding="utf-8").read(), pages[p], br, fx)
        for k in tot:
            tot[k][0] += r[k][0]; tot[k][1] += r[k][1]
        print(f"{p + 1}\t{r['ref_letters']}\t{r['cer']:.4f}\t{r['ref_maths']}\t{r['math_cer']:.4f}\t{f(r['formulas'])}"
              f"\t{f(r['display'])}\t{f(r['inline'])}\t{f(r['multi'])}\t{r['spans']}")
    print(f"all formulas exact {f(tot['formulas'])} | multi-token exact {f(tot['multi'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
