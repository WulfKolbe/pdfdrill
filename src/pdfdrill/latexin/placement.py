"""Line placement: how many of a reference's prose words a reading puts on the right line.

A text gate (character error rate, formulas exact) reads a page as one string, so a word set on the line
above or below scores the same as one set where the print has it. This measure sees the line.

The lines come from a geometric reading (pdfreader's), whose line ids name printed lines. A reading built
on it (one that keeps its ids, and names the lines it merged in `merged_ids`) is measured against it:

- each reference prose word and inline formula (3 or more characters: a word's letters, a formula's
  letters and digits with command names left out) is aligned to the geometric reading's text; the line
  holding at least half of its characters, and most of them, is its true line;
- the same token is aligned to the measured reading; it is placed right when the line holding most of its
  characters there stands for its true line. A token it does not place at all counts wrong.

The share placed right, words and formulas each over the tokens that have a true line, is the measure. The geometric
reading against itself scores 1; a reading with none of its ids scores 0.

    python3 -m pdfdrill.latexin.placement geometric.lines.json reading.lines.json ref-1.tex [ref-2.tex ...]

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
    """a text as its prose words and inline formulas, in order: (kind, the characters it is aligned by).
    Displays are not counted: a display has lines of its own."""
    out: list[tuple[str, str]] = []
    k = 0
    for m in _MATH_SPAN.finditer(text):
        out += [("word", letters(w)) for w in prose(text[k:m.start()]).split()]
        span = m.group(0)
        if span.startswith("\\(") or (span.startswith("$") and not span.startswith("$$")):
            out.append(("formula", _maths(span[2:-2] if span.startswith("\\(") else span[1:-1])))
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


def _majority(ref: str, rown: list[int], hyp: str, hown: list[frozenset]) -> dict[int, frozenset]:
    """each token's line: the one holding most of its characters, if it holds at least half of them. A token
    whose characters only meet a line by chance (a garbled line shares a few letters with anything) has none."""
    votes: dict[int, list[frozenset]] = collections.defaultdict(list)
    for a, b, n in difflib.SequenceMatcher(None, ref, hyp, autojunk=False).get_matching_blocks():
        for k in range(n):
            votes[rown[a + k]].append(hown[b + k])
    size = collections.Counter(rown)
    out = {}
    for w, v in votes.items():
        line, n = collections.Counter(v).most_common(1)[0]
        if 2 * n >= size[w]:
            out[w] = line
    return out


def page_placement(ref: str, geometric: dict, reading: dict) -> dict[str, tuple[int, int]]:
    """on one page, per kind ("word", "formula"): (placed right, counted). Counted is every token of 3 or
    more characters that has a true line; one the measured reading does not place (lost, or moved out of
    order) counts wrong. `page_unplaced` names how many of the wrong ones those are."""
    toks = [t for t in tokens(ref) if len(t[1]) >= 3]
    rown = [i for i, (_, chars) in enumerate(toks) for _ in chars]
    ref_chars = "".join(chars for _, chars in toks)
    true = _majority(ref_chars, rown, *_stream(geometric, False))
    got = _majority(ref_chars, rown, *_stream(reading, True))
    res = {"word": [0, 0, 0], "formula": [0, 0, 0]}
    for i in true:
        r = res[toks[i][0]]
        r[0] += i in got and next(iter(true[i])) in got[i]
        r[1] += 1
        r[2] += i not in got
    return {k: (v[0], v[1]) for k, v in res.items()} | {"unplaced": (res["word"][2], res["formula"][2])}


def placement(refs: list[str], geometric: dict, reading: dict) -> list[dict[str, tuple[int, int]]]:
    """per page, per kind, (placed right, counted), and "unplaced": (words, formulas); one reference text
    per page"""
    return [page_placement(r, g, m) for r, g, m in zip(refs, geometric["pages"], reading["pages"])]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__.strip().splitlines()[-3])
        return 2
    geometric = json.load(open(argv[0], encoding="utf-8"))
    reading = json.load(open(argv[1], encoding="utf-8"))
    refs = [open(p, encoding="utf-8").read() for p in argv[2:]]
    rows = placement(refs, geometric, reading)
    print("page\twords_right\twords\tformulas_right\tformulas\tunplaced_words\tunplaced_formulas")
    for i, row in enumerate(rows, 1):
        print(f"{i}\t{row['word'][0]}\t{row['word'][1]}\t{row['formula'][0]}\t{row['formula'][1]}"
              f"\t{row['unplaced'][0]}\t{row['unplaced'][1]}")
    for kind in ("word", "formula"):
        R, N = sum(row[kind][0] for row in rows), sum(row[kind][1] for row in rows)
        print(f"all {kind}s: placed right {R}/{N} = {R / max(1, N):.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
