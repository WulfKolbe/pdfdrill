"""
EquationProcessor (procOrder 11).

Display equations (lines of type='equation' or type='math') get particularly
rich treatment, since equations are the canonical case for multi-stream
realizations:

  1. Surface realization in `mathpix_lines` — where the equation sits in OCR
     output (one anchor, the whole line).
  2. LaTeX-source realization in a per-equation character-level stream
     `latex_eq_<n>` — character anchors for each codepoint of the normalized
     LaTeX. This is the stream you'd address from a structural LaTeX parser
     (Fraction-of-1-over-2, etc.).
  3. CDN realization — opaque pointer to the MathPix-rendered image URL.

A nearby `equation_number` line (±3 lines around) provides the refnum.
"""
from __future__ import annotations
from docmodel.line_content import line_content

import re
from bisect import bisect_left, bisect_right
from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization, Range, Alignment
from ..mathpix import crop_url, image_ref


_OUT_DOLLAR = re.compile(r"^\$\$([\s\S]*)\$\$$")
_OUT_INLDOL = re.compile(r"^\$([\s\S]*)\$$")
_OUT_PAREN = re.compile(r"^\\\(([\s\S]*)\\\)$")
_OUT_BRACK = re.compile(r"^\\\[([\s\S]*)\\\]$")
_BEGIN_EQ = re.compile(r"\\begin\{equation\}")
_END_EQ = re.compile(r"\\end\{equation\}")


#: Environments that belong to the DOCUMENT, not to a formula. MathPix closes
#: a list on the line that carries the last equation in it, so its `math` line
#: reads "\\[ …maths… \\] \\end{itemize}" — verified in its own lines.json, not
#: inferred. For a document reconstruction that is arguably right; as the
#: EQUATION's body it is wrong, and this module lifts the line wholesale.
#:
#: The cost of leaving it: the trailing token also DEFEATS the wrapper strip
#: below, because `_OUT_BRACK` requires the value to END with \\]. So the
#: equation kept its \\[ … \\] delimiters as well, and every one of these
#: failed to compile with "Bad math environment delimiter".
_DOC_ENVS = ("itemize", "enumerate", "description", "document", "proof",
             "remark", "example", "definition", "theorem", "lemma",
             "corollary", "proposition", "exercise", "quote", "center")
_TRAILING_END = re.compile(
    r"\s*\\end\{(" + "|".join(_DOC_ENVS) + r")\}\s*$")
#: The MIRROR case, which the first version left behind: MathPix also OPENS a
#: list on the line carrying the first equation in it —
#:     \\begin{itemize} \\item[] \\[ C=\\gamma T+\\alpha T^{3} \\]
#: an unmatched BEGIN at the head rather than an unmatched END at the tail.
#: Four of the corpus's remaining environment failures were exactly this.
_LEADING_BEGIN = re.compile(
    r"^\s*\\begin\{(" + "|".join(_DOC_ENVS) + r")\}\s*(?:\\item\s*(?:\[[^]]*\])?\s*)*")


def _strip_trailing_structure(s: str) -> str:
    """Drop trailing \\end{...} tokens whose \\begin is not in this value.

    UNMATCHED only: a value that genuinely opens and closes an environment
    keeps both. Removing a closer whose opener is present would corrupt a
    balanced value to fix an unbalanced one.
    """
    while True:
        m = _LEADING_BEGIN.match(s)
        if m and not re.search(r"\\end\{" + m.group(1) + r"\}", s[m.end():]):
            s = s[m.end():].lstrip()
            continue
        m = _TRAILING_END.search(s)
        if not m:
            return s
        env = m.group(1)
        head = s[:m.start()]
        if re.search(r"\\begin\{" + env + r"\}", head):
            return s                     # balanced here; leave it alone
        s = head.rstrip()


def _normalize_latex(raw: str) -> str:
    if not raw:
        return ""
    s = _strip_trailing_structure(raw.strip())
    for rx in (_OUT_BRACK, _OUT_PAREN, _OUT_DOLLAR, _OUT_INLDOL):
        m = rx.match(s)
        if m:
            s = m.group(1)
            break
    s = _BEGIN_EQ.sub("", s)
    s = _END_EQ.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


_MATH_WRAP = (("\\(", "\\)"), ("\\[", "\\]"), ("$$", "$$"), ("$", "$"))


def normalize_equation_number(raw) -> str:
    """The printed equation number, without its wrapping.

    MathPix emits the number bare — `(2.4)` — or wrapped in inline-math
    delimiters — `\\((2.5)\\)`. Stripping paren CHARACTERS turned the second
    into `\\2.5\\`, which `eqnums` then re-wrapped as `(\\2.5\\)`: a number
    with a backslash in it, matching nothing downstream. Remove the DELIMITER
    PAIR first, then the parens.
    """
    t = (raw or "").strip()
    if not t:
        return ""
    changed = True
    while changed:                       # `\(($x$)\)` style nesting
        changed = False
        for open_, close in _MATH_WRAP:
            # >=, not >: `\(\)` is an EMPTY wrapper and must collapse to "",
            # not leave its own backslashes behind as if they were a number.
            if len(t) >= len(open_) + len(close) and t.startswith(open_) and t.endswith(close):
                t = t[len(open_):-len(close)].strip()
                changed = True
    t = re.sub(r"[()]", "", t).strip()
    # An equation number never contains a backslash, so any left here is damage,
    # not content: models built before this fix hold `\\2.5\\` in `refnum`
    # (the old code deleted the parens and kept the delimiters' backslashes).
    # Stripping them repairs those in place, without a rebuild.
    return t.replace("\\", "").strip()


#: 254 — the absorbed equation number. When MathPix does not emit a separate
#: `equation_number` line, the printed number is sometimes swept into the maths
#: body instead, so the equation renders as `... = 1 + \\frac{1}{2} t e_\\infty .(106)`
#: with the number inside the formula AND `equation_number` empty. 1,047 lines
#: in 63 documents corpus-wide (of 130,019 `math` lines); 29 of those documents
#: carry a full numbering sequence and not one `equation_number` line, so the
#: loss is per-document, not per-equation.
#:
#: The discriminator is the SEPARATOR before the paren. An absorbed number is
#: set off from the maths by space, a spacing macro or sentence punctuation
#: (`\\quad (2.14)`, `.(106)`); a group order or function application is glued
#: to its identifier (`S O(8)`, `\\mathrm{Cl}(8)`, `\\mathrm{H}(2)`) and must be
#: left alone. Without that gate the naive trailing-`(N)` test misfires on 74
#: lines of ordinary algebra.
_ABSORBED_EQNUM = re.compile(
    r"(?P<sep>\\quad|\\qquad|\\hspace\{[^}]*\}|\\,|\\;|\\ |~|\s|[.,;])\s*"
    r"\(\s*(?P<num>\d+(?:\.\d+)*[a-zA-Z]?)\s*\)\s*$")
#: Sentence punctuation is part of the DISPLAYED equation ("… t e_\\infty .");
#: a spacing macro is only the gap the number was set in. Keep the first, drop
#: the second — stripping the period too would silently edit the maths.
_KEEP_SEP = frozenset(".,;")
#: Display/inline math delimiters that may trail the number.
_MATH_TAIL = re.compile(r"(?:\\\)|\\\]|\$\$|\$)\s*$")


def absorbed_equation_number(latex: str) -> tuple[str, str]:
    """Split a trailing, separated `(N)` off the end of a math body.

    Returns `(refnum, latex_without_it)`, or `("", latex)` when there is none.
    Only ever called for equations that found NO `equation_number` line, so a
    correctly-emitted number is never second-guessed.
    """
    if not latex:
        return "", latex
    tail = _MATH_TAIL.search(latex)
    delim = latex[tail.start():] if tail else ""
    core = latex[:tail.start()] if tail else latex
    body = core.rstrip()
    m = _ABSORBED_EQNUM.search(body)
    if not m:
        return "", latex
    sep = m.group("sep")
    cut = m.start() + (len(sep) if sep in _KEEP_SEP else 0)
    return m.group("num"), (body[:cut].rstrip() + delim)


#: Environments whose ROWS are separate numbered equations. `cases`, `split`
#: and `multline` are deliberately absent: each is ONE equation set over
#: several lines, and splitting one would invent equations the book never
#: printed.
_MULTI_EQ_ENVS = frozenset({
    "aligned", "align", "align*", "alignat", "alignat*",
    "gather", "gathered", "gather*", "eqnarray", "eqnarray*",
})
_ENV_OPEN = re.compile(r"\\begin\{([A-Za-z*]+)\}")
#: Environments whose opener carries a MANDATORY argument the body does not:
#: `array`'s column spec and `alignat`'s column count. `\begin{array}{ll}` is
#: matched by `_ENV_OPEN` up to the closing brace of the NAME, so without this
#: the `{ll}` became the first characters of the first row — which typeset
#: `{ll} x_1<x_2<x_3` as the first numbered equation of Hilbert's page 96.
_ENV_ARG = {"array": 1, "alignat": 1, "alignat*": 1}
_CMD_NAME = re.compile(r"[A-Za-z]+")
#: An alignment point that is real, not the escaped literal `\&`.
_LIVE_AMP = re.compile(r"(?<!\\)&")


def _after_env_args(latex: str, pos: int, env: str) -> int:
    r"""Past the opener's own arguments: `[t]` and then `{ll}`, if it takes one.

    Only for the environments that DECLARE one (`_ENV_ARG`). A brace group is
    ordinary content elsewhere — `\begin{gathered} {x \over y} \\ z` — and
    skipping it there would eat the first row's first term.
    """
    if env not in _ENV_ARG:
        return pos
    i = pos
    while i < len(latex) and latex[i].isspace():
        i += 1
    if i < len(latex) and latex[i] == "[":                 # optional [t]
        j = latex.find("]", i)
        if j < 0:
            return pos
        i = j + 1
        while i < len(latex) and latex[i].isspace():
            i += 1
    if i >= len(latex) or latex[i] != "{":
        return pos                                        # no spec: unchanged
    depth = 0
    for j in range(i, len(latex)):
        if latex[j] == "{":
            depth += 1
        elif latex[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return pos                                            # unbalanced: unchanged


def alignment_rows(latex: str, envs=_MULTI_EQ_ENVS) -> list[str]:
    r"""The rows of a multi-equation alignment, or `[]` when it is not one.

    Splits on `\\` at environment depth 0 ONLY. A `\\` inside a nested
    `array`, `matrix` or `cases` is that environment's own row break and
    belongs to the formula; cutting there would take a matrix apart. The same
    holds at brace depth: the `\\` of `\substack{a \\ b}` is the stack's,
    and counting it gave a four-row block five rows (docmodel-d3).

    `envs` is which environments count as an alignment, and the default is the
    only safe answer when the LaTeX is all there is to go on. `numbered_rows`
    widens it, because the printed numbers are evidence the environment name
    cannot supply.
    """
    m = _ENV_OPEN.search(latex or "")
    if not m or m.group(1) not in envs:
        return []
    end = latex.rfind("\\end{%s}" % m.group(1))
    if end <= m.end():
        return []
    body = latex[_after_env_args(latex, m.end(), m.group(1)):end]
    rows: list[str] = []
    cur: list[str] = []
    depth = braces = i = 0
    while i < len(body):
        if body[i] != "\\":
            if body[i] == "{":
                braces += 1
            elif body[i] == "}":
                braces = max(0, braces - 1)
            cur.append(body[i])
            i += 1
            continue
        if body.startswith("\\\\", i):
            if depth or braces:
                cur.append("\\\\")
            else:
                rows.append("".join(cur))
                cur = []
            i += 2
            continue
        cmd = _CMD_NAME.match(body, i + 1)
        if not cmd:                       # an escaped character: \& \{ \%
            cur.append(body[i:i + 2])
            i += 2
            continue
        if cmd.group(0) == "begin":
            depth += 1
        elif cmd.group(0) == "end":
            depth -= 1
        cur.append(body[i:cmd.end()])
        i = cmd.end()
    rows.append("".join(cur))
    return [r.strip() for r in rows if r.strip()]


#: `array` is the one environment MathPix uses BOTH ways: as a matrix body and
#: as a plain column alignment of several separately numbered equations. The
#: name cannot tell them apart, which is why `_MULTI_EQ_ENVS` leaves it out and
#: `alignment_rows` answers `[]` for a bare one.
_NUMBERED_ROW_ENVS = _MULTI_EQ_ENVS | {"array"}

#: An `array` wrapped in a fence is a matrix, whatever is printed beside it.
_FENCED_ARRAY = re.compile(r"(?:\\left\s*[\(\[\|]|\\left\\[\{\|]|[\(\[]|\\\{)\s*$")


#: How many numbers above and below a formula's band the pairing considers.
#: Every number inside the band is a candidate; beyond it, a formula whose
#: NEAR nearest numbers on each side are all taken gets none -- a number
#: further away than that belongs to some other formula.
NEAR_NUMBERS = 3


#: How many numbers inside one formula's band the pairing considers. The
#: library's fullest page has 18 numbers beside 17 formulas (docmodel-d3); a
#: band holding more keeps MAX_BAND_NUMBERS // 2 on each side of the
#: formula's centre, by order (not the nearest by distance: with uneven
#: spacing the two differ), so formulas times numbers stays bounded.
MAX_BAND_NUMBERS = 32


def _near_numbers(nums, ys, ey, eys):
    """The numbers a formula may pair with: those inside its band (at most
    MAX_BAND_NUMBERS: half on each side of its centre, by order), and the
    NEAR_NUMBERS nearest above and below. `nums` sorted by height, `ys`
    their heights; binary searches find the band (no scan of the page)."""
    lo, hi = (eys if eys is not None else (ey, ey))
    a, b = bisect_left(ys, lo), bisect_right(ys, hi)
    if b - a > MAX_BAND_NUMBERS:
        c = min(max(bisect_left(ys, ey), a + MAX_BAND_NUMBERS // 2), b - MAX_BAND_NUMBERS // 2)
        a, b = c - MAX_BAND_NUMBERS // 2, c + MAX_BAND_NUMBERS // 2
    return nums[max(0, a - NEAR_NUMBERS):b + NEAR_NUMBERS]


def _owners(formulas, numbers) -> dict:
    """{formula index: [numbers it owns]} on one page, by a sweep down the page.

    `formulas` are ((y0, y1), anchor, payload), `numbers` (y, text, id, xspan,
    column). A number is owned by a formula whose box holds its height, in a
    column not stated otherwise, the nearest across the page. Both lists are
    sorted by height once; the formulas open at the number's height are the
    only ones looked at, so the cost is the sort plus the overlap of formula
    boxes, never formulas times numbers (code doctrine, 2026-12-26).
    """
    order = sorted(range(len(formulas)), key=lambda i: formulas[i][0][0])
    active: list = []
    nxt = 0
    out: dict = {}
    for n in sorted(numbers, key=lambda n: n[0]):
        while nxt < len(order) and formulas[order[nxt]][0][0] <= n[0]:
            active.append(order[nxt])
            nxt += 1
        active = [i for i in active if formulas[i][0][1] >= n[0]]
        best = None
        for i in active:
            p = formulas[i][2]
            if not _same_column(p.get("column"), n[4]):
                continue
            ex, nx = _xspan(p), n[3]
            h = (max(0.0, nx[0] - ex[1], ex[0] - nx[1]) if ex and nx else 0.0)
            if best is None or (h, i) < best:
                best = (h, i)
        if best:
            out.setdefault(best[1], []).append(n)
    return out


def _same_column(a, b):
    """Two lines in one column, or a column not stated on either."""
    return a is None or b is None or a == b


def _xspan(p):
    """(left, right) of a line's region, or None."""
    r = p.get("region") or {}
    x = r.get("top_left_x")
    return None if x is None else (float(x), float(x) + float(r.get("width") or 0))


def numbered_rows(latex: str, count: int) -> list[str]:
    r"""The rows of a block that prints `count` numbers inside its own box.

    The question `alignment_rows` cannot answer is whether a `\begin{array}`
    is a matrix or a column alignment of separate equations. The printed page
    answers it: a matrix drawn as one object does not have three equation
    numbers printed down the inside of its own box, one per row. So an `array`
    IS an alignment when the document numbered its rows individually — and
    `count` rows against `count` numbers is the same unambiguous-evidence test
    `_split_plan` already applies, not a new licence to guess.

    Measured case (Hilbert 1902, Grundlagen der Geometrie, book p.96): one
    MathPix `math` line at y 1061 h 170 holding `\begin{array}{ll}` with three
    rows, and (1) (2) (3) printed at y 1057/1120/1182 — all three centres
    inside the box. `alignment_rows` returned `[]`, the block was left to the
    nearest-number fallback, and each of the three landed one object too high:
    (1) on the line above, which prints no number, (2) on the array and (3) on
    the `gathered` block below it. (4), two lines further down, was right — by
    accident of being last. One refnum per DocObject was never the limit; the
    split
    that gives each row its own object and its own number already existed and
    declined to fire.

    `[]` whenever the evidence is short of that: fewer than two numbers (one
    number on a block is the ordinary case and the geometric pairing's job), a
    row count that disagrees, or a fenced `array`, which is a matrix.
    """
    if count < 2:
        return []
    m = _ENV_OPEN.search(latex or "")
    if m and m.group(1) == "array" and _FENCED_ARRAY.search(latex[:m.start()]):
        return []
    rows = alignment_rows(latex, _NUMBERED_ROW_ENVS)
    return rows if len(rows) == count else []


_TALL_ROW = re.compile(r"\\(?:sum|prod|int|iint|oint|frac|dfrac|tfrac|begin)(?![A-Za-z])")


def _rows_named(ys, top, height, weights):
    """The row each number stands on, the box cut in proportion to `weights`;
    None unless every number names a row of its own, in order, clear of the
    row's edges by a tenth of the row -- a number on a boundary names no row."""
    unit = height / sum(weights)
    edges = [top]
    for w in weights:
        edges.append(edges[-1] + w * unit)
    at = []
    for y in ys:
        i = min(len(weights) - 1, max(0, bisect_right(edges, y) - 1))
        if min(y - edges[i], edges[i + 1] - y) < 0.1 * (edges[i + 1] - edges[i]):
            return None
        at.append(i)
    if any(b <= a for a, b in zip(at, at[1:])):
        return None
    return at


def grouped_rows(latex: str, ys: list, region: dict) -> list[str]:
    r"""The parts of a block that prints FEWER numbers than it has rows.

    A derivation `a = b \\ = c \\ \propto d` may number only some of its
    rows: lib:be3d41d61f92 p8 printed (33) and (34) beside rows 2 and 3 of a
    three-row `aligned`, `numbered_rows` found 3 rows against 2 numbers, the
    block stayed whole and (34) was lost (docmodel-d3). Each number takes the
    row at its height (`_rows_named`); a part runs from the row after the
    previous numbered row to its own, and the rows after the last number join
    the last part. The bands are an estimate, and a doubtful case stays whole
    as before.
    """
    count = len(ys)
    if count < 2:
        return []
    m = _ENV_OPEN.search(latex or "")
    if m and m.group(1) == "array" and _FENCED_ARRAY.search(latex[:m.start()]):
        return []
    rows = alignment_rows(latex, _NUMBERED_ROW_ENVS)
    top = float(region.get("top_left_y") or 0)
    height = float(region.get("height") or 0)
    if len(rows) <= count or height <= 0:
        return []
    # Two estimates of where the rows lie: equal bands, and bands in which a
    # row with a big operator, a fraction or an inner environment counts
    # double. Equal bands put lib:9c3ed0f761c9 p11 (14) on the row above its
    # own; weighted bands refuse a block whose rows print equally tall in
    # spite of a `\sum` (docmodel-d3). One that passes alone, or two that
    # agree, decide; two that disagree leave the block whole.
    found = {tuple(a) for a in (
        _rows_named(ys, top, height, [1.0] * len(rows)),
        _rows_named(ys, top, height, [2.0 if _TALL_ROW.search(r) else 1.0 for r in rows]))
        if a is not None}
    if len(found) != 1:
        return []
    at = list(found.pop())
    out, start = [], 0
    for k, end in enumerate(at):
        last = len(rows) - 1 if k == count - 1 else end
        part = rows[start:last + 1]
        out.append(standalone_row(part[0]) if len(part) == 1
                   else "\\begin{aligned} %s \\end{aligned}" % " \\\\ ".join(r.strip() for r in part))
        start = last + 1
    return out


def standalone_row(row: str) -> str:
    r"""One alignment row as a formula in its own right.

    The leading `&` was the alignment point against its neighbours and means
    nothing alone. An `&` still inside the row DOES mean something, and outside
    an alignment environment it is a fatal `Misplaced alignment tab`, so such a
    row keeps a one-row `aligned` around it.
    """
    r = re.sub(r"^&\s*", "", row.strip())
    if _LIVE_AMP.search(r):
        return "\\begin{aligned} %s \\end{aligned}" % r
    return r


def number_bands(region: dict, ys: list) -> list[dict]:
    """Divide a block's box into one band per number.

    Cut at the MIDPOINT between consecutive number y-centres rather than into
    equal parts: the rows of an alignment are not equally tall (a fraction is
    twice a bare identifier), and the publisher sets each number on its own
    row's centre, so the numbers are the only evidence on the page for where
    one row ends and the next begins.
    """
    top = int(region.get("top_left_y") or 0)
    height = int(region.get("height") or 0)
    edges = [float(top)]
    for a, b in zip(ys, ys[1:]):
        edges.append(min(max((a + b) / 2.0, edges[-1]), top + height))
    edges.append(float(top + height))
    # INTEGER PIXELS, like every other region in the corpus. A MathPix region
    # is a pixel box and the whole pipeline reads it back with `int(...)` on a
    # STRINGIFIED field: a tiddler carrying "286.0" raises `invalid literal for
    # int()` where "675" does not, and `render_crops` counts that as a skipped
    # row — so the two rows this change exists to recover were the only two in
    # BH3FR's report with no scan beside them. Rounding the EDGES and taking
    # differences keeps the bands tiling the block exactly.
    cuts = [int(round(e)) for e in edges]
    out = []
    for lo, hi in zip(cuts, cuts[1:]):
        band = dict(region)
        band["top_left_y"] = lo
        band["height"] = max(hi - lo, 0)
        out.append(band)
    return out


#: P9-22 — the page's geometry, from the one module that holds it. The rules
#: are `ParagraphProcessor`'s (procOrder 13), read here at 11 so that the two
#: modules cannot disagree about what a gutter or a body edge is.
from ..page_edges import (  # noqa: E402
    _body_edges, _edge_bands, _in_a_gutter, _is_not_a_sentence)

#: P9-22 — prose-typed records, the same set `ParagraphProcessor` claims.
_PROSE_TYPES = {"text", "title", "quote"}

#: P9-22 — AN EQUATION NUMBER IS PRINTED IN BRACKETS. That is a typesetting
#: convention, checkable in the ink, and not a guess about mathematics — which
#: is the whole reason this pass is allowed to use the number as evidence.
#:
#: It is here because the first version had no such test and the library said
#: so: over 120 random readings it promoted 6 rows, ALL SIX from one page
#: (1511.08771 p65), and all six wrong — a table of tuples against counts,
#: `(010000),` paired with `351`, `(1000),` with `5`. P9-14's fragment column
#: found that narrow recurring numeric column and called it an equation-number
#: gutter; its docstring says a two-column page cannot trip it, and that is
#: true of a page of PROSE columns but not of a narrow column of bare numbers.
#: `351` is not an equation number. `(13)` is.
#:
#: `C…J` is admitted because it is what a reader without the soft zone gate
#: makes of `(13)` — measured on this very page before glyphdrill3 74f8d70.
#: The consequence is accepted and stated: a number too badly read to show its
#: brackets cannot serve as evidence, and its row stays a ReadingRecord.
_EQ_NUMBER = re.compile(r"^[\(\[Cc]\s?\d{1,3}(?:[.\-]\d{1,3})?\s?[\)\]Jj]$")


def _band(region) -> "tuple[float, float] | None":
    y, h = (region or {}).get("top_left_y"), (region or {}).get("height")
    if y is None:
        return None
    return float(y), float(y) + float(h or 0)


def _overlap(a, b) -> bool:
    return a is not None and b is not None and a[0] < b[1] and b[0] < a[1]


class EquationProcessor(BaseModule):
    #: 249 — BOTH, and "equation" is not dead. It occurs ZERO times in the
    #: 3,998,456 MathPix line objects of the corpus, which is why out/245
    #: listed it as a literal that never occurs — but that scan read
    #: *.lines.json only, and MathPix is not the only producer of lines. The
    #: visionocr / LLM-delegation route emits `type: "equation"` directly
    #: (tests/test_visionocr.py builds exactly that shape). Removing it broke
    #: two tests immediately.
    #:
    #: "absent from the corpus" is not "absent from the inputs", and the
    #: corpus is one producer's output.
    EQ_TYPES = {"equation", "math"}

    def _promote_by_equation_number(self, anchors, stream):
        """P9-22 — a declined row with an equation NUMBER in its band is an
        equation, and the number is the evidence.

        `EQ_TYPES` is {"equation", "math"}, so a display row the reader typed
        `text` could never become an Equation: `ParagraphProcessor` declines it
        (P9-21) and it ends as a `ReadingRecord`. Correct, but it leaves the
        owner's actual question unanswered -- on 0001124 p9, 3 of 8 display
        rows were inside an Equation box before this pass and the two misses
        were equation 14 (one record) and equation 20 (three records on one
        row).

        WHY THIS IS NOT THE RULE THAT WAS MEASURED AND THROWN AWAY. A
        line-local promoting test -- inset, alone in its band, few long words
        -- was built first and abandoned: over 33 random library documents it
        picked 500 lines of which about a third were PAGE NUMBERS (17, 18, 31,
        244, ii). Nothing inside a line separates `17` from `2m2G`.

        This pass asks a different question. Not "does this line look like
        mathematics" but "is there a printed equation number standing beside
        it". The numbers come from P9-14's fragment column, which is itself a
        repetition rule: an x the page returns to where every line is narrow.
        A page number is not in that column -- it stands alone in the header
        or the footer with nothing beside it -- so it cannot be promoted here,
        and page 9's `9` stays a `ReadingRecord`. That is the whole reason the
        evidence is the neighbour and never the line.

        TWO RESTRAINTS, both of them cases where the evidence is ambiguous:

          * a band already holding a `math`-typed record keeps its number for
            that record. On p9 equation 16 is `F_t(x) = …` (typed `math`, m7)
            and `F_0(x) = x.` (typed `text`, l21) on one row: l21 is promoted,
            and `(16)` stays with the reading's own maths.
          * a band holding several declined rows promotes all of them and
            numbers none. Equation 20 is three records; one number cannot
            label three Equations, and guessing which gets it would be
            inventing a fact.

        Returns (anchors to promote, anchor -> (number text, number anchor)).
        """
        edges = _body_edges(stream, _PROSE_TYPES)
        bands = _edge_bands(stream, _PROSE_TYPES)
        numbers: dict = {}
        cands: dict = {}
        maths: dict = {}
        for anchor in anchors:
            payload = stream.payload[anchor] or {}
            page = payload.get("_page")
            band = _band(payload.get("region"))
            if band is None:
                continue
            if payload.get("type") in self.EQ_TYPES:
                maths.setdefault(page, []).append(band)
                continue
            if payload.get("type") not in _PROSE_TYPES:
                continue
            region = payload.get("region") or {}
            x = region.get("top_left_x")
            if _in_a_gutter(x, page, edges):
                num_text = (payload.get("text") or "").strip()
                if _EQ_NUMBER.match(num_text):
                    numbers.setdefault(page, []).append(
                        (anchor, band, num_text))
            elif _is_not_a_sentence(payload.get("text"), x, region.get("top_left_y"),
                                    region.get("height"), page, edges, bands):
                cands.setdefault(page, []).append((anchor, band))

        promote: set = set()
        refnum_by_band: dict = {}
        for page, nums in numbers.items():
            for num_anchor, num_band, num_text in nums:
                rows = [(a, b) for a, b in cands.get(page, ()) if _overlap(b, num_band)]
                if not rows:
                    continue
                promote.update(a for a, _b in rows)
                if len(rows) == 1 and not any(
                        _overlap(mb, num_band) for mb in maths.get(page, ())):
                    refnum_by_band[rows[0][0]] = (num_text, num_anchor)
        return promote, refnum_by_band

    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        anchors = stream.anchors

        # Number equations by page + vertical position, not stream proximity.
        # MathPix often emits all of a page's `math` lines first and then all
        # its `equation_number` lines, so a +-N stream-index window only catches
        # the first equation per page (this left 12/13 equations of arXiv
        # 2312.11532 unnumbered, incl. eq 9, when running `model` alone).
        # 823 — the SPLIT is planned first, because it consumes numbers the
        # greedy pairing below would otherwise hand to a neighbour. One MathPix
        # `math` line can hold several separately-numbered rows; before this,
        # each line took at most ONE number, which dropped 4,826 printed
        # numbers across 307 of 1,506 documents (9.8% of every number the
        # corpus prints) and, worse, left the surviving equation carrying the
        # other rows' formulae under its own label. BH3FR p108 is the shape:
        # `\begin{aligned} & r=… \\ & m=… \end{aligned}` with (25) at
        # y=327 and (26) at y=513 — (25) vanished and (26) claimed both rows.
        # P9-22 — WHICH DECLINED ROWS ARE EQUATIONS, decided by the number
        # standing beside them and not by anything inside the line.
        promote, refnum_by_band = self._promote_by_equation_number(anchors, stream)

        splits = self._split_plan(anchors, stream)
        consumed = {na for rows in splits.values() for (_t, na, _r, _g) in rows}
        refnum_by_anchor = self._match_equation_numbers(
            anchors, stream, skip_eq=set(splits), skip_num=consumed)

        items: list[dict[str, Any]] = []
        for i, anchor in enumerate(anchors):
            payload = stream.payload[anchor]
            if payload.get("type") not in self.EQ_TYPES and anchor not in promote:
                continue
            if anchor in splits:
                items.extend(self._split_items(anchor, payload, splits[anchor]))
                continue
            if anchor in promote:
                # P9-22 — the number from this row's gutter, or none. A
                # promoted row never goes looking for a number elsewhere on
                # the page: the evidence that made it an Equation is the
                # number in its own band, and nothing else may stand in.
                refnum, refnum_anchor = refnum_by_band.get(anchor, ("", None))
                self.bump("equations_promoted_from_a_declined_row")
                if refnum:
                    self.bump("equations_promoted_with_their_number")
                latex_raw = line_content(payload)
                items.append({
                    "anchor": anchor,
                    "page": payload.get("_page"),
                    "image_id": payload.get("_image_id"),
                    "region": payload.get("region"),
                    "refnum": refnum,
                    "refnum_anchor": refnum_anchor,
                    "refnum_source": "gutter" if refnum else "",
                    "latex_raw": latex_raw,
                    "latex": _normalize_latex(latex_raw),
                    "confidence": payload.get("confidence"),
                    "confidence_rate": payload.get("confidence_rate"),
                    # NO PROVENANCE PROP IS SET HERE ON PURPOSE. A consumer
                    # that wants to know this row was never typed `math` by
                    # the reader would need a prop, and props are a
                    # contract-held set (`docmodel.prop_contract`,
                    # docs/layers/PROPS.md). Inventing `promoted` here would
                    # be silently dropped — measured: the key never reached
                    # the object — which is worse than not claiming it.
                    # Registering one is its own change.
                })
                continue
            paired = refnum_by_anchor.get(anchor)
            refnum, refnum_anchor = paired if paired else ("", None)
            if not refnum:
                refnum = self._refnum_near(
                    anchors, stream, i,
                    used={n for n, _a in refnum_by_anchor.values()}
                        | {t for rows in splits.values() for (t, _a, _r, _g) in rows})
            latex_raw = line_content(payload)
            # 254 — last resort: the number MathPix swept into the maths.
            absorbed = ""
            if not refnum:
                absorbed, stripped = absorbed_equation_number(latex_raw)
                if absorbed:
                    refnum, latex_raw = absorbed, stripped
                    self.bump("equation_numbers_recovered")
            items.append({
                "anchor": anchor,
                "page": payload.get("_page"),
                "image_id": payload.get("_image_id"),
                "region": payload.get("region"),
                "refnum": refnum,
                "refnum_anchor": refnum_anchor,
                # Provenance: this number was read out of the formula body, not
                # from an `equation_number` line. A consumer that cares which
                # numbers MathPix actually stated can tell the two apart.
                "refnum_source": "absorbed" if absorbed else ("line" if refnum else ""),
                "latex_raw": latex_raw,
                "latex": _normalize_latex(latex_raw),
                # MathPix's own doubt about this line. It was in the payload
                # all along and was being dropped here, so nothing downstream
                # could consult it: 0902.0431_EQ0516 reads at confidence 0.041
                # with 19 of 48 array cells wrong or missing, and the report
                # showed it as a clean equation (out/063).
                "confidence": payload.get("confidence"),
                "confidence_rate": payload.get("confidence_rate"),
            })
        return items

    def _split_plan(self, anchors, stream) -> dict:
        """Which math lines hold more than one numbered equation.

        A line splits only when the evidence is unambiguous: the numbers lie
        INSIDE its own box (not merely near it), its LaTeX is a multi-equation
        alignment, and it has exactly as many rows as there are numbers. Any
        other count is left to the greedy pairing exactly as before and
        counted, because a guess about which row a number belongs to is the
        misattribution this change exists to remove.

        Returns {equation_anchor: [(number, number_anchor_id, row, region)]}.
        """
        def box(p):
            r = p.get("region") or {}
            top = r.get("top_left_y")
            if top is None:
                return None
            return float(top), float(top) + float(r.get("height") or 0)

        eqs: dict = {}
        nums: dict = {}
        for a in anchors:
            p = stream.payload[a]
            b = box(p)
            if b is None:
                continue
            pg = p.get("_page")
            if p.get("type") in self.EQ_TYPES:
                eqs.setdefault(pg, []).append((b, a, p))
            elif p.get("type") == "equation_number":
                t = normalize_equation_number(line_content(p))
                if t:
                    nums.setdefault(pg, []).append(
                        ((b[0] + b[1]) / 2.0, t, getattr(a, "id", a), _xspan(p), p.get("column")))

        # A NUMBER IS INSIDE THE FORMULA IN ITS OWN COLUMN. Of the formulas whose
        # box holds its height, the nearest across the page owns it: on
        # lib:5d5336d78d87 p5 the left column's (7) stood at the height of the
        # right column's two-row `gathered`, which then faced three numbers for
        # two rows, did not split, and lost (10) (docmodel-d3). A column the
        # reading STATES decides before distance: a left-aligned formula ends far
        # from its own number at the column's edge, nearer to the other column's
        # formula, and two numbers swapped across the columns (docmodel-d3).
        plan: dict = {}
        for pg, here in eqs.items():
            owned = _owners(here, nums.get(pg, []))
            for k, ((y0, y1), a, p) in enumerate(here):
                # by position, then text; twins (the same number printed twice
                # at one place) keep stream order. The whole tuple ended in the
                # anchor's RANDOM id, so twins swapped from run to run and 12
                # builds of one reading gave three models (docmodel-d3).
                inside = sorted((n[:3] for n in owned.get(k, [])),
                                key=lambda n: (n[0], n[1]))
                if len(inside) < 2:
                    continue
                latex = _normalize_latex(
                    line_content(p))
                rows = [standalone_row(r) for r in numbered_rows(latex, len(inside))]
                if not rows:
                    rows = grouped_rows(latex, [n[0] for n in inside], p.get("region") or {})
                    if rows:
                        self.bump("equations_split_grouped")
                if not rows:
                    self.bump("equation_number_blocks_unsplit")
                    continue
                bands = number_bands(p.get("region") or {},
                                     [n[0] for n in inside])
                plan[a] = [(t, na, row, band)
                           for (_y, t, na), row, band
                           in zip(inside, rows, bands)]
                self.bump("equations_split")
                self.bump("equation_numbers_recovered_by_split", len(inside) - 1)
        return plan

    def _split_items(self, anchor, payload, rows) -> list:
        """One item per numbered row of a split block.

        Every row surfaces on the SAME line anchor — a Realization is
        many-to-one, so this needs no change to the line stream and the block
        stays addressable as the one thing MathPix actually emitted.
        """
        out = []
        for k, (num, num_anchor, row, region) in enumerate(rows):
            out.append({
                "anchor": anchor,
                "page": payload.get("_page"),
                "image_id": payload.get("_image_id"),
                "region": region,
                "refnum": num,
                "refnum_anchor": num_anchor,
                "refnum_source": "line",
                "latex_raw": row,
                "latex": _normalize_latex(row),
                "confidence": payload.get("confidence"),
                "confidence_rate": payload.get("confidence_rate"),
                "split_index": k,
                "split_count": len(rows),
            })
        return out

    def _match_equation_numbers(self, anchors, stream,
                                skip_eq=frozenset(),
                                skip_num=frozenset()) -> dict:
        """Pair each math/equation line with the same-page `equation_number`
        line whose region y-center is closest (greedy nearest-pair, each number
        used once). Returns {equation_anchor: ("N", number_anchor)}.

        The number's ANCHOR travels with it so a consumer can point an Alignment
        at the span the string was derived from. Returning the bare string made
        the rewritten value the only record of the input — which is precisely
        why a bad rewrite could not be detected or recovered.
        """
        def y_center(p):
            r = p.get("region") or {}
            top = r.get("top_left_y")
            return None if top is None else top + (r.get("height") or 0) / 2.0

        def x_span(p):
            r = p.get("region") or {}
            x = r.get("top_left_x")
            return None if x is None else (float(x), float(x) + float(r.get("width") or 0))

        def y_span(p):
            r = p.get("region") or {}
            top = r.get("top_left_y")
            return None if top is None else (float(top), float(top) + float(r.get("height") or 0))

        eqs_by_page: dict = {}
        nums_by_page: dict = {}
        for a in anchors:
            p = stream.payload[a]
            yc = y_center(p)
            if yc is None:
                continue
            pg = p.get("_page")
            if p.get("type") in self.EQ_TYPES:
                if a in skip_eq:          # 823 — already split, row by row
                    continue
                eqs_by_page.setdefault(pg, []).append((yc, a, x_span(p), y_span(p), p.get("column")))
            elif p.get("type") == "equation_number":
                t = normalize_equation_number(line_content(p))
                if t and getattr(a, "id", a) not in skip_num:
                    # the anchor's ID (a string): props are serialised to JSON,
                    # and an Anchor object round-trips as its repr, which then
                    # matches nothing.
                    nums_by_page.setdefault(pg, []).append(
                        (yc, t, getattr(a, "id", a), x_span(p), p.get("column")))

        def key(ey, exs, eys, ny, nxs, ec=None, nc=None):
            """A NUMBER BELONGS TO THE FORMULA IN ITS OWN COLUMN. By height alone,
            on a two-column page the number of the formula in the other column
            can be the nearer one: lib:5d5336d78d87 p5 printed (5) and (9)
            swapped, and 21 of 1,672 numbers on a line of their own in 898
            library files (7 files) came from the other column (docmodel-d3).
            A number within the formula's vertical band ranks by horizontal
            distance; any other ranks after it, by height as before.

            The band is the formula's own height, as `_split_plan` reads it. It
            had 20 units of slack, and a line ending at the top edge of a formula
            and standing over it (h = 0) beat the formula's own number beside it:
            a library page numbered a formula with the output line above it
            instead of its (57)."""
            in_band = eys is not None and eys[0] <= ny <= eys[1]
            other = 0 if _same_column(ec, nc) else 1      # a stated column first
            if in_band and exs and nxs:
                h = max(0.0, nxs[0] - exs[1], exs[0] - nxs[1])
                return (other, 0, h, abs(ey - ny))
            return (other, 1, abs(ey - ny), 0.0)

        out: dict = {}
        for pg, eqs in eqs_by_page.items():
            nums = sorted(nums_by_page.get(pg, []), key=lambda n: n[0])
            ys = [n[0] for n in nums]
            pairs = sorted(
                ((key(ey, exs, eys, ny, nxs, ec, nc), ea, ny, nt, na)
                 for (ey, ea, exs, eys, ec) in eqs
                 for (ny, nt, na, nxs, nc) in _near_numbers(nums, ys, ey, eys)),
                key=lambda t: t[0],
            )
            used_num: set = set()
            for _k, ea, ny, nt, na in pairs:
                if ea in out or na in used_num:
                    continue
                out[ea] = (nt, na)
                used_num.add(na)
        return out

    @staticmethod
    def _refnum_near(anchors, stream, i: int, used: "set | None" = None) -> str:
        """Positional fallback: the nearest `equation_number` in a ±3 stream
        window, for an equation the geometric pass could not place.

        `used` is the set of numbers the geometric pass already assigned, and
        skipping them is the whole point: the two algorithms had no shared
        bookkeeping, so on a page with 3 equations and 2 numbers this handed
        (2.5) to a THIRD equation that already belonged to another — two
        equations printing the same number and the next one printing none.
        """
        used = used if used is not None else set()
        lo, hi = max(0, i - 3), min(len(anchors), i + 4)
        # ...on the equation's own page: a window of stream lines reaches across a page break, and an equation at the
        # top of a page took the number printed at the foot of the one before (docmodel-d3's invented fixture)
        page = stream.payload[anchors[i]].get("_page") if 0 <= i < len(anchors) else None
        for j in range(lo, hi):
            p = stream.payload[anchors[j]]
            if p.get("type") == "equation_number" and p.get("_page") == page:
                t = normalize_equation_number(line_content(p))
                if t and t not in used:
                    return t
        return ""

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        # 1) Build a per-equation char-level stream for the normalized LaTeX.
        eq_no = self.bump("equations_created")
        latex_stream_name = f"latex_eq_{eq_no:04d}"
        latex_stream = doc.ensure_stream(latex_stream_name)
        latex_anchors = [latex_stream.append(codepoint=ch) for ch in item["latex"]]

        obj = DocObject(
            type="Equation",
            props={
                "refnum": item["refnum"],
                "refnum_anchor": item.get("refnum_anchor"),
                # T-0156 — WHICH PATH GAVE THE NUMBER: "line" (an
                # `equation_number` line nearby), "gutter" (the row's own
                # band, for a promoted row) or "absorbed" (split off the end
                # of the maths by `absorbed_equation_number`).
                #
                # It was computed on all three branches and asserted by
                # `test_absorbed_eqnum` — on the ITEM — and then not copied
                # here, so NO model on disk carried it. A census of 8,854
                # refnums across 400 library models found it recorded on
                # none, and the attribution it exists for had to be guessed
                # from `refnum_anchor` instead. That proxy said `3 cdot 4`
                # came from the absorbed path, which its pattern
                # (`\d+(?:\.\d+)*[a-zA-Z]?`) cannot produce.
                #
                # A provenance field that never reaches the model reads as
                # evidence of nothing, and is worse than its absence.
                # NAMED `refnum_origin`, NOT `refnum_source`, and the name
                # is load-bearing. `_prefer_arxiv_source` decides whether to
                # rebuild a model from the author's LaTeX by scanning every
                # object's props for a key ENDING IN `_source` with a
                # non-empty value, as the mark of an enrichment a rebuild
                # cannot reproduce. Carrying this through as `refnum_source`
                # made 8 equations on 1909.00741 (which has no `ref_source`)
                # refuse the author's source where it had been used — a prop
                # NAME silently deciding which document gets built.
                "refnum_origin": item.get("refnum_source") or "",
                "latex": item["latex"],          # convenient copy
                "latex_raw": item["latex_raw"],
                "page": item["page"],
                "image_id": item["image_id"],
                "region": item["region"],
                "confidence": item.get("confidence"),
                "confidence_rate": item.get("confidence_rate"),
                # 823 — this equation is one row of a block MathPix emitted as
                # a single line. A reader comparing against the scan needs to
                # know that its crop is a BAND of a taller box, not the box.
                "split_index": item.get("split_index"),
                "split_count": item.get("split_count"),
                # source-aware crop: MathPix pixels via cdn.mathpix.com, or OUR
                # local pyramid in PDF points (pdfminer/DRILLPDFse) — never mixed.
                "cdn_url": image_ref(item["image_id"], item["region"],
                                     doc.meta.get("source", "mathpix"), doc.meta.get("px_per_pt")),
                "bibkey": self.bibkey,
            },
        )
        # surface in the OCR line stream
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["anchor"], end=item["anchor"],
            role="surface",
        ))
        # latex source as a char-level realization
        if latex_anchors:
            obj.add_realization(Realization(
                stream=latex_stream_name,
                start=latex_anchors[0], end=latex_anchors[-1],
                role="latex_source",
            ))
        # rendered image (no anchor range, just a URL pointer)
        if obj.props["cdn_url"]:
            obj.add_realization(Realization(
                stream="cdn",
                role="image",
                props={"url": obj.props["cdn_url"]},
            ))

        # The rendering relationship "this latex source produces this CDN
        # image" is expressed both as the cdn-role Realization above AND as
        # an Alignment of kind 'render'. The cdn side of the Range has no
        # anchors (the URL is the substance), which is now a first-class
        # case the Range type supports.
        if latex_anchors and obj.props["cdn_url"]:
            doc.add_alignment(Alignment(
                kind="render",
                left=Range(latex_stream_name, latex_anchors[0], latex_anchors[-1]),
                right=Range("cdn", None, None),
                props={"target_url": obj.props["cdn_url"]},
            ))

        return obj
