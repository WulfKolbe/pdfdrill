"""Line placement: how many of a reference's prose words a reading puts on the right line.

A text gate (character error rate, formulas exact) reads a page as one string, so a word set on the line
above or below scores the same as one set where the print has it. This measure sees the line.

The lines come from a geometric reading (pdfreader's), whose line ids name printed lines. A reading built
on it (one that keeps its ids, and names the lines it merged in `merged_ids`) is measured against it:

- each reference prose word, inline formula and display (3 or more characters: a word's letters, a
  formula's letters and digits with command names left out) is aligned to the geometric reading's text; the line
  holding at least half of its characters, and most of them, is its true line. A formula the geometric
  reading garbled takes its line from the prose words beside it (see `_anchored`);
- the same token is aligned to the measured reading; it is placed right when the line holding most of its
  characters there stands for its true line. A token it does not place at all counts wrong.

The share placed right, each kind over the tokens that have a true line, is the measure. The geometric
reading against itself scores 1; a reading with none of its ids scores 0.

    python3 -m pdfdrill.latexin.placement geometric.lines.json reading.lines.json ref-1.tex [ref-2.tex ...] [--pdf FILE]

one reference file per page, in page order.
"""
from __future__ import annotations

import collections
import difflib
import json
import re
import sys

# the reference's prose, as board_run reads it (drillgroup scripts/board_run.py: plain, split_math, letters)
_MATH_SPAN = re.compile(
    r"\$\$.+?\$\$|\$[^$]+\$|\\\((.+?)\\\)|\\\[(.+?)\\\]"
    r"|\\begin\{(?:equation|align|multline|gather|eqnarray)\*?\}.*?"
    r"\\end\{(?:equation|align|multline|gather|eqnarray)\*?\}", re.S)
_DROP_WHOLE = re.compile(
    r"\\(?:label|ref|eqref|cref|Cref|cite[a-zA-Z]*|footnote|protect|hspace|vspace|qquad|quad)"
    r"\s*\*?\s*(?:\{[^{}]*\})?")
_CMD = re.compile(r"\\[a-zA-Z@]+\*?")
_WRAP = re.compile(r"\\(?:textsuperscript|textsubscript|textbf|textit|textsc|textsf|texttt|textrm|textnormal|"
                   r"textup|textsl|emph|mathit|mathrm|mathbf|mathsf|mathtt|boldsymbol)\{([^{}]*)\}")


def prose(s: str) -> str:
    """a text with its maths out and its markup out: the glyphs of its words"""
    s = _DROP_WHOLE.sub(" ", _MATH_SPAN.sub(" ", s))
    while True:
        t = _WRAP.sub(r"\1", s)
        if t == s:
            break
        s = t
    s = _CMD.sub(" ", s)
    for ch in "{}$\\&":
        s = s.replace(ch, " ")
    return re.sub(r"\s+", " ", s.replace("\u00ad", "")).strip()


def letters(s: str) -> str:
    return "".join(c for c in s if c.isalpha())


def _maths(s: str) -> str:
    """an inline formula as its letters and digits, command names left out (as byletters aligns it)"""
    return "".join(c for c in re.sub(r"\\[a-zA-Z@]+", " ", s) if c.isalnum())


def tokens(text: str) -> list[tuple[str, str]]:
    """a text as its prose words, inline formulas and displays, in order: (kind, the characters it is aligned
    by). A display, its rows together, is one token: a reading that merges its rows names them in merged_ids."""
    out: list[tuple[str, str]] = []
    k = 0
    for m in _MATH_SPAN.finditer(text):
        out += [("word", letters(w)) for w in prose(text[k:m.start()]).split()]
        span = m.group(0)
        if span.startswith("\\(") or (span.startswith("$") and not span.startswith("$$")):
            out.append(("formula", _maths(span[2:-2] if span.startswith("\\(") else span[1:-1])))
        else:
            body = re.sub(r"^\\begin\{\w+\*?\}|\\end\{\w+\*?\}$|^\$\$|\$\$$|^\\\[|\\\]$", "", span.strip())
            out.append(("display", _maths(re.sub(r"\\tag\{[^{}]*\}", "", body))))
        k = m.end()
    out += [("word", letters(w)) for w in prose(text[k:]).split()]
    return out


def _stream(page: dict, groups: bool) -> tuple[str, list[frozenset]]:
    """the characters of each line's words and inline formulas, each with the geometric line ids the line
    stands for"""
    out: list[str] = []
    own: list[frozenset] = []
    for ln in page.get("lines", []):
        if ln.get("type") == "page_info":
            continue
        ids = frozenset([ln["id"]] + (list(ln.get("merged_ids") or []) if groups else []))
        for _, chars in tokens(ln.get("text") or ""):
            out.append(chars)
            own += [ids] * len(chars)
    return "".join(out), own


def _votes(ref: str, rown: list[int], hyp: str, hown: list[frozenset]) -> dict[int, collections.Counter]:
    """per token, how many of its characters each line of the reading holds"""
    votes: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    for a, b, n in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_matching_blocks():
        for k in range(n):
            votes[rown[a + k]][hown[b + k]] += 1
    return votes


def _majority(votes: dict[int, collections.Counter], rown: list[int]) -> dict[int, frozenset]:
    """each token's line: the one holding most of its characters, if it holds at least half of them. A token
    whose characters only meet a line by chance (a garbled line shares a few letters with anything) has none."""
    size = collections.Counter(rown)
    out = {}
    for w, v in votes.items():
        line, n = v.most_common(1)[0]
        if 2 * n >= size[w]:
            out[w] = line
    return out


def _anchored(toks: list[tuple[str, str]], true: dict[int, frozenset], votes: dict[int, collections.Counter],
              order: dict[frozenset, int]) -> dict[int, frozenset]:
    """a formula or display the geometric reading garbled gets its true line from the prose words beside it: the line of
    both, or of the one that has a line. Where they stand on different lines (a formula set on a line of its
    own), it is the line between them, both included, that holds most of the formula's own characters."""
    out = dict(true)
    words = [i for i, (kind, _) in enumerate(toks) if kind == "word"]
    for i, (kind, _) in enumerate(toks):
        if kind == "word" or i in true:
            continue
        before = next((j for j in reversed(words) if j < i), None)
        after = next((j for j in words if j > i), None)
        lines = [true[j] for j in (before, after) if j is not None and j in true]
        if not lines:
            continue
        if len(lines) == 1 or lines[0] == lines[1]:
            out[i] = lines[0]
            continue
        lo, hi = sorted(order[x] for x in lines)
        between = [(n, -order[x], x) for x, n in votes.get(i, {}).items() if lo <= order[x] <= hi]
        if between:
            out[i] = max(between)[2]
    return out


def page_placement(ref: str, geometric: dict, reading: dict) -> dict[str, tuple[int, int]]:
    """on one page, per kind ("word", "formula", "display"): (placed right, counted). Counted is every token of 3 or
    more characters that has a true line; one the measured reading does not place (lost, or moved out of
    order) counts wrong. "unplaced" names how many of the wrong ones those are, per kind."""
    toks = [t for t in tokens(ref) if len(t[1]) >= 3]
    rown = [i for i, (_, chars) in enumerate(toks) for _ in chars]
    ref_chars = "".join(chars for _, chars in toks)
    gs, gown = _stream(geometric, False)
    gvotes = _votes(ref_chars, rown, gs, gown)
    order = {frozenset([ln["id"]]): k for k, ln in enumerate(geometric.get("lines", []))}
    true = _anchored(toks, _majority(gvotes, rown), gvotes, order)
    got = _majority(_votes(ref_chars, rown, *_stream(reading, True)), rown)
    res = {"word": [0, 0, 0], "formula": [0, 0, 0], "display": [0, 0, 0]}
    for i in true:
        r = res[toks[i][0]]
        r[0] += i in got and next(iter(true[i])) in got[i]
        r[1] += 1
        r[2] += i not in got
    return {k: (v[0], v[1]) for k, v in res.items()} | {"unplaced": tuple(v[2] for v in res.values())}


def placement(refs: list[str], geometric: dict, reading: dict) -> list[dict[str, tuple[int, int]]]:
    """per page, per kind, (placed right, counted), and "unplaced": (words, formulas, displays); one reference text
    per page"""
    return [page_placement(r, g, m) for r, g, m in zip(refs, geometric["pages"], reading["pages"])]


def _prose(text) -> bool:
    """Three or more words outside the line's maths"""
    t = re.sub(r"\\\(.*?\\\)|\\\[.*?\\\]", " ", text or "", flags=re.S)
    return sum(1 for w in t.split() if any(c.isalpha() for c in w)) >= 3


def ink_bands(box, line_height: float) -> int:
    """How many printed-line bands of ink a box of the page holds: `box` is a 2-D array of grey values (0 black),
    cut from the page at the line's region. A row is ink where 1% of the box's width is dark; a band is a run of ink
    rows at least a quarter of a line high, and two bands lie apart by blank rows at least 0.15 of a line high. A tall
    bracket or a fraction in the line joins its rows into one band; a title in large type is one band."""
    import numpy as np
    a = np.asarray(box)
    if a.size == 0:
        return 0
    ink = (a < 128).sum(axis=1) >= max(1, 0.01 * a.shape[1])
    bands, run, gap = [], 0, 0
    for row in ink:
        if row:
            if run and gap >= 0.15 * line_height:
                bands.append(run); run = 0
            run += 1; gap = 0
        elif run:
            gap += 1
    if run:
        bands.append(run)
    return sum(1 for h in bands if h >= 0.25 * line_height)


def tall_text_lines(reading: dict, images: "list | None" = None, factor: float = 2.0) -> list[list[dict]]:
    """Per page, the text lines that span printed lines: a REVIEW LIST, not a gate (coordinator, 2026-12-24, from
    inkdrill-c0's word contest). Placement counts words by line and cannot see this: a display and the prose under
    it in one box placed every word right and rendered all wrong.

    A line is a candidate when it is taller than `factor` times the page's median text-line height and holds prose
    (three words outside its maths: a formula with its number, "1. \\(..\\)", is one printed line tall by its
    fractions). Height alone also takes large titles, inline matrices and stamps, about half of the hits on 50 outside
    pages (inkdrill-c0); so where `images` gives the page's grey image (2-D array, the reading's pixel frame) a
    candidate counts only when its box holds two or more bands of ink (`ink_bands`)."""
    out = []
    for pi, pg in enumerate(reading.get("pages") or []):
        lines = [ln for ln in pg.get("lines") or [] if ln.get("type") == "text" and isinstance(ln.get("region"), dict)]
        h = sorted(ln["region"]["height"] for ln in lines)
        med = h[len(h) // 2] if h else 0
        found = [ln for ln in lines if med and ln["region"]["height"] > factor * med and _prose(ln.get("text"))]
        img = images[pi] if images is not None and pi < len(images) else None
        if img is not None:
            def cut(r):
                return img[int(r["top_left_y"]):int(r["top_left_y"] + r["height"]),
                           int(r["top_left_x"]):int(r["top_left_x"] + r["width"])]
            found = [ln for ln in found if ink_bands(cut(ln["region"]), med) >= 2]
        out.append(found)
    return out


def page_images(pdf: str, reading: dict) -> list:
    """The reading's pages as grey arrays in its own pixel frame (Ghostscript, pdfdrill's rasteriser)"""
    import tempfile
    import numpy as np
    from pathlib import Path
    from PIL import Image
    from pdfdrill import pdf_reading
    out = []
    with tempfile.TemporaryDirectory(prefix="placement-") as d:
        for i, pg in enumerate(reading.get("pages") or []):
            ppt = float(pg.get("px_per_pt") or 0)
            dpi = max(pdf_reading.RASTER_MIN_DPI, round(72 * ppt)) if ppt else pdf_reading.RASTER_MIN_DPI
            png = pdf_reading.render_page(Path(pdf), int(pg.get("page") or i + 1), Path(d) / f"p{i}.png", dpi=dpi)
            im = Image.open(png).convert("L")
            if ppt and abs(dpi / 72 - ppt) > 1e-3:
                im = im.resize((round(im.width * 72 * ppt / dpi), round(im.height * 72 * ppt / dpi)))
            out.append(np.asarray(im))
    return out


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__.strip().splitlines()[-3])
        return 2
    pdf = None
    if "--pdf" in argv:
        i = argv.index("--pdf"); pdf = argv[i + 1]; argv = argv[:i] + argv[i + 2:]
    geometric = json.load(open(argv[0], encoding="utf-8"))
    reading = json.load(open(argv[1], encoding="utf-8"))
    refs = [open(p, encoding="utf-8").read() for p in argv[2:]]
    rows = placement(refs, geometric, reading)
    print("page\twords\tformulas\tdisplays\tunplaced (w/f/d)")
    for i, row in enumerate(rows, 1):
        print(f"{i}\t" + "\t".join("%d/%d" % row[k] for k in ("word", "formula", "display"))
              + "\t" + "/".join(map(str, row["unplaced"])))
    for kind in ("word", "formula", "display"):
        R, N = sum(row[kind][0] for row in rows), sum(row[kind][1] for row in rows)
        print(f"all {kind}s: placed right {R}/{N} = {R / max(1, N):.3f}")
    tall = tall_text_lines(reading, page_images(pdf, reading) if pdf else None)
    print(f"review: text lines spanning printed lines ({'two or more ink bands' if pdf else 'height only, no --pdf'}):"
          f" {sum(map(len, tall))}")
    for i, found in enumerate(tall, 1):
        for ln in found:
            print(f"  page {i} {ln.get('id')} height {ln['region']['height']}: {(ln.get('text') or '')[:70]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
