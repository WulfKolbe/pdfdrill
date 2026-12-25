"""structure — rebuild maths structure from glyph geometry and rules.

This is the layout-tree unit. `docmodel` produced spans whose glyphs are
identified but whose vertical relationships were thrown away; 50.6 % of maths
spans deferred on exactly that. Here those relationships are recovered:

  U8 FRACTIONS  a rule with glyphs above and below is a `\\frac`. The rule's
                x-range bounds the numerator and denominator.
  U9 SCRIPTS    a glyph that is smaller than the row AND sits off the row's
                baseline is a super- or subscript of the nearest main glyph
                to its left.

DESIGN RULE, applied everywhere: when the geometry does not determine the
answer, return None and let the caller defer. A wrong `\\frac` or a
misattached `^{}` is valid LaTeX with different mathematics in it, and nothing
downstream can detect that. Silence is recoverable; a confident error is not.

LIMITS, stated rather than discovered later:
  - no radicals: `radicalbig` gives the sign, but the vinculum rule does not
    reliably bound the argument, so radical spans are refused outright
  - no matrices, no stacked limits above/below big operators
  - no \\left…\\right pairing across a whole expression
  - scripts attach to a single preceding glyph, not to a sub-expression
"""
from __future__ import annotations

import re
from collections import Counter
import sys
import unicodedata
from dataclasses import dataclass, field, replace

from pdfreader.docmodel_six import MATH_FAMILIES, GlyphNode, RuleNode, _maths_char, _name_char, glyph_latex
import os as _os
from pdfreader import texmap
from pdfreader.texmap import TexToken, math_space, is_sans_serif

# A script is smaller than its base. Measured on the corpus: 6.97pt scripts
# under 9.96pt bases, a ratio of 0.70, so 0.92 separates them with margin.
SCRIPT_SIZE_RATIO = 0.92
#: a big operator from the extension font at this share of the row is full size: cmex is loaded at a fixed 10 pt in
#: 11 and 12 pt documents (0.83 of 12), and an operator inside a script is at most 0.7 of its row
EXTENSION_FIXED_RATIO = 0.8
# Vertical offset, as a fraction of row size, beyond which a same-row glyph is
# considered shifted rather than level.
# How far two glyphs may sit apart in baseline and still count as one level.
#
# 0.12 em, by sweep. At 0.08 an author line refused to project because its
# two superscript markers -- an `a` in the body face and a `*` in STIXMath --
# sit 1.0pt apart at 7pt, which is 0.14em: different FONTS place a raised
# glyph differently, and both are the same superscript. At 0.16 the tolerance
# starts swallowing real script levels: Gallier fell 98.7% -> 79.9% and
# Mielke 85.6% -> 61.6%.
LEVEL_TOL = 0.12
#: A smaller glyph closer than this (in the row's size) to the row's baseline
#: is set ON it, at script size, not attached as a script. See `_attach_scripts`.
ON_BASELINE = 0.08


@dataclass
class Frac:
    rule: RuleNode
    num: list
    den: list
    num_rules: list = field(default_factory=list)   # nested bars, handed down
    den_rules: list = field(default_factory=list)


#: T-0156 — how much smaller than its neighbours a fraction's numerals must
#: be before it is `\tfrac` rather than `\frac`, and how close to full size
#: that neighbour must be. MEASURED on lib:6d90e8d27b8b p174: dominant size
#: 9.6, numerals 6.7, neighbours 9.6 — 0.70, which is CMR6 against a 9.6 pt
#: line. Over the 24 board-14 extracts the rule answers 49 of 118 fractions.
_TFRAC_NUMERAL = 0.85
_TFRAC_NEIGHBOUR = 0.9


#: How many enclosing levels are a root's or a bar's body (style-keeping).
_STYLE_KEEPING = [0]


def _is_text_style(num, den, rest, size: float, depth: int) -> bool:
    r"""Is this fraction set in TEXT style — script-size numerals?

    inkdrill-10 on p174: the page sets `\tfrac` inside a display line and
    our `\frac` sets it display-size, so the glyph findings on those numerals
    are correct — the numbers really are the wrong size in our rendering.

    THE NEAREST NEIGHBOUR DECIDES, not the page and not the largest glyph in
    reach, and the first two versions of the measurement were wrong in
    opposite directions because of it:

      * against the PAGE's dominant size, a fraction inside a superscript
        looks identical to a `\tfrac` — the whole subexpression is small.
        That version counted 51 and could not see the difference.
      * against the LARGEST neighbour within reach, a nested inner fraction
        finds a full-size glyph a few em away and counts itself. p174 has
        one, numerals at 4.8 inside an outer at 6.7.

    AND ONLY THE OUTERMOST, which `depth` gives: an inner fraction inherits
    its style, and `\tfrac` inside a `\tfrac` forces textstyle where the
    context is already script, making the inner one too big.
    """
    # A root's or a bar's BODY keeps the style around it: only a script or
    # a fraction changes it. lib:6d90e8d27b8b p174's `\sqrt[3]{c -
    # \tfrac34 t^4}` sits one depth level down, inside the root, so its
    # `\tfrac` was written `\frac`, set display-size, and the radical grew
    # with it (B11).
    if depth - _STYLE_KEEPING[0] > 0 or not num or not den or not rest or size <= 0:
        return False
    small = max(g.size for g in num + den)
    x0 = min(g.rect[0] for g in num + den)
    x1 = max(g.rect[2] for g in num + den)
    near = min(rest, key=lambda g: min(abs(g.rect[0] - x1), abs(x0 - g.rect[2])))
    if near.size < _TFRAC_NEIGHBOUR * size:
        # its own neighbourhood is small: a script...
        # ...UNLESS IT STRADDLES THE LINE'S BASELINE, numerator above and
        # denominator below, which a fraction in a script does not:
        # 1510.06699 p12 (48)'s `\tfrac{1}{2}{}^{0}A` has the small `0` of
        # the next term beside it.
        full = [g for g in rest if g.size >= _TFRAC_NEIGHBOUR * size and g.tex.kind not in ("bigop", "delimiter")]
        if not full:
            return False
        near = min(full, key=lambda g: min(abs(g.rect[0] - x1), abs(x0 - g.rect[2])))
        if not (max(g.baseline for g in den) < near.baseline - 0.1 * size
                and min(g.baseline for g in num) > near.baseline + 0.1 * size):
            return False
    return small < _TFRAC_NUMERAL * near.size


def _fraction_command(num, den, rest, size: float, depth: int) -> str:
    r"""`tfrac`, `dfrac` or `frac` for a fraction, by the size of its parts.

    `\tfrac` where the page set one (`_is_text_style`). `\dfrac` for an INNER
    fraction set at full size: below the outermost level a `\frac` renders
    one style smaller, and held-out lib:7e9f02b4f39f p287 sets
    `\frac{1 - \frac{-a^2+b^2+c^2}{2bc}}{..}` with the inner parts at the
    outer's 9.96 pt (the C route writes `\dfrac`, glyphdrill3-66; a417fd3's
    rule). Parts at 0.9 of the enclosing row's size or more are display
    style; where a `\frac` there renders full size already (a root's body in
    a display) `\dfrac` renders the same. Reach over the three sets: one
    page, 7e9f p287."""
    if _is_text_style(num, den, rest, size, depth):
        return "tfrac"
    if (depth > 0 and num and den and size > 0
            and max(g.size for g in num + den) >= 0.9 * size):
        return "dfrac"
    return "frac"


#: T-0154 — the separators that can end a term in a display row, and how far
#: off the row's own baseline a glyph may sit and still count as one.
_TERM_SEPARATORS = frozenset(",;")
_TERM_BASELINE_EM = 0.25


#: T-0154 — when two baselines inside one construct are two ROWS rather than a
#: base and its script. MEASURED on lib:c57ac038ae5f p293: the entries of
#: `[1 / -1/2]` sit 6.6 apart at one size (7.6) in one column; a superscript
#: sits to the RIGHT of its base and is smaller.
_ROW_GAP_EM = 0.35
_ROW_OVERLAP = 0.5
_ROW_SIZE_RATIO = 0.85
#: How close to the row's own baseline counts as ON it. MEASURED on
#: p293: a column vector's entries sit 0.26 em and 0.40 em off the row
#: baseline, while an ordinary bracketed expression has body glyphs at
#: 0.00. The first version reused _ROW_GAP_EM (0.35) and refused the
#: vector itself, so the two constants are separate on purpose.
_ON_BASELINE_EM = 0.1


#: T-0154 — the sized delimiter commands `texmap._SIZE_CMD` builds, by side.
_SIZED_LEFT = (r"\Biggl", r"\biggl", r"\Bigl", r"\bigl")
_SIZED_RIGHT = (r"\Biggr", r"\biggr", r"\Bigr", r"\bigr")


#: TeX's smallest script size: 5 pt under a 10 pt body, 6 pt under 10.95 and
#: 12 pt. A script cannot shrink below it, so at it a script is its base's size.
SCRIPTSCRIPT_PT = 6.5


def _unsized(latex: str, sides) -> "str | None":
    r"""`\bigl[` -> `[`, or None when it is not a sized delimiter of that side.

    Longest prefix first, so `\Biggl` is not read as `\Bigg` + `l`.
    """
    for prefix in sides:
        if latex.startswith(prefix):
            return latex[len(prefix):]
    return None


#: a matrix between content-sized fences, by its fences
_FENCED_MATRIX = {("(", ")"): "pmatrix", ("[", "]"): "bmatrix", (r"\{", r"\}"): "Bmatrix",
                  ("|", "|"): "vmatrix", (r"\|", r"\|"): "Vmatrix"}


def _matrix_env(entry_size: float, row_size: float) -> str:
    r"""`smallmatrix` where the page set the matrix at SCRIPT size, else `array`.

    Board state 45 scored the array commit: p293 0.0791 -> 0.0668, rules
    invented 7 -> 2, flagged 30 -> 21 — but unpaired 3/22 -> 5/24, and the two
    new ones are THE SAME GLYPHS ON BOTH SIDES, a `2` and a `/` on the two
    matrix rows. A glyph unpaired on both sides is a pairing failure, not a
    loss: it is in the ink and in our rendering, at positions that do not
    match.

    MEASURED, all 12 arrays on p293: entries 7.57 against a row of 9.96 —
    ratio 0.760, every one. The page sets these matrices at script size and
    `array` sets them full size, so LaTeX positions `1/2` by its own metrics
    and those glyphs land off the ink.

    Same discriminator as `\tfrac` (`_is_text_style`): the entries' size
    against the row's full-size glyphs, same 0.85. `smallmatrix` is amsmath's,
    which the preamble loads — verified for `\tfrac`, and the second time that
    dependency paid for being checked rather than assumed.
    """
    if row_size <= 0:
        return "array"
    # `matrix`, not `array`, at full size: `array` pads both outer edges
    # with \arraycolsep, `matrix` (what `pmatrix` uses) does not, so every
    # array was set 10 pt wider than the print's matrix (held-out
    # lib:a30b60dd1ebb p16 0.0178 -> 0.0144 with this alone).
    return "smallmatrix" if entry_size < _TFRAC_NUMERAL * row_size else "matrix"


def _merge_stacked_delimiters(glyphs: list[GlyphNode], depth: int,
                               rules=()):
    r"""A sized delimiter pair holding stacked rows is an ARRAY.

    `lib:c57ac038ae5f` p293 sets `t_0 = 3[1 / -1/2]` as `1` OVER `-1/2` inside
    one big bracket. Read in x order the two rows interleave to `−11/2`, which
    is what the reading carried, and the row then refused as a whole. MathPix
    writes `\left[\begin{array}{c} 1 \\ -1/2 \end{array}\right]`.

    `\left`/`\right` replaces the page's own `\big` size, because the array
    sets its own height and a fixed size would no longer fit it.

    ABSTAINS COMPLETELY rather than partly: if any row refuses, the whole run
    is left as it was, so the caller still sees the delimiters and the glyphs
    and can fall back. A half-built array would be `\begin{array}` with a
    missing row — valid LaTeX saying something else.

    A PAIR AROUND A FRACTION IS NOT AN ARRAY. lib:3fe71b4ef018 p328 sets
    `\Bigl(\frac{r_\circ}{r}\Bigr)^4`: numerator and denominator are two
    stacked rows inside the pair, so they were taken for an array, the
    fraction's bar found no glyphs, and `to_tex` deferred the whole display.
    A fraction rule between the two delimiters at the pair's own centre (the
    maths axis, within 0.2 em of the opener's ink centre) says the rows are
    a fraction; the pair is left alone and `_split_fractions` builds it.
    """
    gs = sorted(glyphs, key=lambda g: g.rect[0])
    bars = [r for r in (rules or ()) if r.role == "fraction"]
    size = _row_size(gs)
    #: The row's own baseline, by the vote `split_terms` uses: only the
    #: full-size glyphs, because a script cannot outvote its base.
    #: AND NOTHING BETWEEN A SIZED PAIR: the rows of a matrix are not the
    #: row. a30b p16's 2x2 `\biggl( .. \biggr)` put more glyphs on its
    #: bottom row (567.1) than the display had on its own (573.3), and the
    #: matrix was then refused for "sitting on the row's baseline".
    _pairs, _open = [], []
    for x in gs:
        if not (x.tex and x.tex.kind == "delimiter"):
            continue
        lat = x.tex.latex or ""
        if _unsized(lat, _SIZED_LEFT) is not None:
            _open.append(x)
        elif _unsized(lat, _SIZED_RIGHT) is not None and _open:
            _pairs.append((_open.pop().rect[2], x.rect[0]))
    # ...nor the pairs themselves, which are drawn raised (a30b's (89):
    # four `\biggl(` at 153.3 against a row at 139.3)
    _sized = {id(x) for x in gs if x.tex and x.tex.kind == "delimiter"
              and (_unsized(x.tex.latex or "", _SIZED_LEFT) is not None
                   or _unsized(x.tex.latex or "", _SIZED_RIGHT) is not None)}
    _outer = [x for x in gs if id(x) not in _sized
              and not any(a <= 0.5 * (x.rect[0] + x.rect[2]) <= b
                          for a, b in _pairs)] or gs

    def _vote(xs):
        full = [x for x in xs if x.size >= 0.85 * size] or xs
        votes: dict[float, int] = {}
        for x in full:
            votes[round(x.baseline, 1)] = votes.get(round(x.baseline, 1), 0) + 1
        return (max(votes.items(), key=lambda kv: kv[1])[0]
                if votes else None)
    row_baseline = _vote(_outer)

    def _under_a_bar(x) -> bool:
        cx = 0.5 * (x.rect[0] + x.rect[2])
        return any(r.rect[0] <= cx <= r.rect[2] for r in bars)
    # ...nor, for a pair OUTSIDE every fraction, that fraction's parts:
    # lib:58cb38b964dd p265's `\equiv \binom{j}{e_0+e_1} \frac{\hat v_1^i ..
    # + p\hat t_2}{..} + ...` has 12 full-size glyphs in the numerator against
    # 5 on the row, the vote fell on the numerator's baseline -- the
    # binomial's `j` -- and the binomial was refused for "sitting on the
    # row". A pair INSIDE a numerator keeps the vote that includes it: there
    # the numerator is its row (lib:7e9f02b4f39f p287's `\bigl\langle
    # \lambda(y'-x), \mu(z'-x)\bigr\rangle` came apart without this).
    _row_off_bars = (_vote([x for x in _outer if not _under_a_bar(x)])
                     if bars else row_baseline)
    out: list[GlyphNode] = []
    i = 0
    while i < len(gs):
        g = gs[i]
        lat = (g.tex.latex or "") if g.tex else ""
        opener = _unsized(lat, _SIZED_LEFT) if (
            g.tex and g.tex.kind == "delimiter") else None
        if opener is None:
            out.append(g)
            i += 1
            continue
        #: THE MATCHING CLOSER, BY NESTING DEPTH — not the last one in the
        #: row. Taking the outermost `\bigr]` let the first `\bigl[` of
        #: p293's row swallow the three terms after it, because that row
        #: carries four bracketed terms in a line. Depth-matching is what
        #: makes a pair a pair.
        j = closer = None
        level = 0
        for k in range(i + 1, len(gs)):
            o = gs[k]
            if not (o.tex and o.tex.kind == "delimiter"):
                continue
            if _unsized((o.tex.latex or ""), _SIZED_LEFT) is not None:
                level += 1
                continue
            c = _unsized((o.tex.latex or ""), _SIZED_RIGHT)
            if c is None:
                continue
            if level:
                level -= 1
                continue
            j, closer = k, c
            break
        if j is not None and bars:
            _ink = getattr(g, "ink", None) or g.rect
            _mid = 0.5 * (_ink[1] + _ink[3])
            if any(gs[i].rect[2] - 1 <= b.rect[0] and b.rect[2] <= gs[j].rect[0] + 1
                   and abs(0.5 * (b.rect[1] + b.rect[3]) - _mid) <= 0.2 * size
                   for b in bars):
                j = None
        # A BODY HOLDING HALF OF ANOTHER PAIR is not a matrix: a built-up
        # `\left(` whose `\right)` falls inside put `\right)` into an array
        # row (Uebungg02_solution p3's `G \cdot A`).
        if j is not None and any(
                (x.tex.latex or "").startswith(("\\left", "\\right"))
                for x in gs[i + 1:j] if x.tex):
            j = None
        _ref = (row_baseline if _under_a_bar(g) or _row_off_bars is None
                else _row_off_bars)
        rows = (_stacked_rows(gs[i + 1:j], size, _ref)
                if j is not None else None)
        if not rows:
            out.append(g)
            i += 1
            continue
        parts = []
        # against the ENTRY size: a smallmatrix's 6 pt entries are set
        # closer than 0.6 em of the row (held-out lib:75d36b26d9b3 p11)
        cuts = _matrix_columns(rows, max(e.size for r in rows for e in r))
        for r in rows:
            cells = [[] for _ in range(len(cuts) + 1)]
            for e in r:
                c = 0.5 * (e.rect[0] + e.rect[2])
                cells[sum(1 for x in cuts if x < c)].append(e)
            texs = [to_tex(cl, [], depth + 1) if cl else "" for cl in cells]
            if any(t is None for t in texs):
                parts = None
                break
            parts.append(" & ".join(texs))
        if not parts:
            out.append(g)
            i += 1
            continue
        #: `smallmatrix` TAKES NO COLUMN SPECIFICATION, so the `{c}` that
        #: `array` needs must be dropped for it rather than carried over —
        #: passed on, it is typeset as the body's first characters.
        _env = _matrix_env(max(g.size for r in rows for g in r), size)
        _spec = ("{%s}" % ("c" * (len(cuts) + 1))) if _env == "array" else ""
        # THE PAGE'S OWN SIZE. The delimiters were found as SIZED glyphs
        # (`bracketleftbig`), and `\left...\right` re-sized them to the
        # matrix: around lib:c57ac038ae5f p293's script-size column vectors
        # that is a smaller bracket than the page's `\bigl[`, and the judge
        # flagged the brackets, some 0.3 of a size out of place (B12).
        body = r"%s\begin{%s}%s%s\end{%s}%s" % (
            g.tex.latex, _env, _spec, " \\\\ ".join(parts), _env,
            gs[j].tex.latex)
        # A FENCE BUILT TALLER THAN \Bigg is the matrix environment's own: no
        # single glyph reaches it, so TeX built it to the content, which is
        # what `pmatrix` does. lib:2ffb2566c9f4 p77's rotation matrices stand
        # in parentheses of ~4.3 em written `\Biggl(` (3.0 em): the rendered
        # fence stood a line short of the page's. The page's own size (above)
        # still holds for every fence one glyph draws.
        _kind = _FENCED_MATRIX.get((_unsized(g.tex.latex or "", _SIZED_LEFT),
                                    _unsized(gs[j].tex.latex or "", _SIZED_RIGHT)))
        if (_kind and _env == "matrix" and (g.tex.latex or "").startswith(r"\Bigg")
                and all(x.rect[3] - x.rect[1] > 3.3 * max(x.size, 1.0) for x in (g, gs[j]))):
            body = r"\begin{%s}%s\end{%s}" % (_kind, " \\\\ ".join(parts), _kind)
        inner = gs[i:j + 1]
        #: IT SITS ON THE ROW'S BASELINE, NOT THE BRACKET'S. A big delimiter
        #: is drawn raised — p293's `bracketleftbig` has baseline 106.9 in a
        #: row whose baseline is 98.9 — so an atom that inherited the
        #: bracket's baseline stood 8pt above its row at full size, which is
        #: neither a script nor a sibling, and `_attach_scripts` refused the
        #: whole row. The array behaves as one large symbol on the row's own
        #: baseline; its height is in the rect. Only the full-size glyphs
        #: OUTSIDE the delimiters vote, for the reason `split_terms` gives.
        _outside = [x for x in gs if x not in inner]
        _full = [x for x in _outside if x.size >= 0.85 * size] or _outside
        _votes: dict[float, int] = {}
        for x in _full:
            _votes[round(x.baseline, 1)] = _votes.get(round(x.baseline, 1), 0) + 1
        _base = (max(_votes.items(), key=lambda kv: kv[1])[0] if _votes
                 else g.baseline)
        # the row's own vote, which leaves out EVERY pair's rows: with two
        # matrices on a30b p16's (81) the second's rows outvoted the `=`
        if _ref is not None and _pairs:
            _base = _ref
        out.append(GlyphNode(
            id=g.id, page=g.page,
            rect=(g.rect[0], min(x.rect[1] for x in inner),
                  gs[j].rect[2], max(x.rect[3] for x in inner)),
            text="", cid=-1, glyphname=None,
            fontname="<array>", family="math-extension", size=size,
            tex=TexToken(body, "atom",
                         "amsmath" if _env == "smallmatrix" else None,
                         "corpus"),
            matrix=(size, 0, 0, size, g.rect[0], _base),
            # 733 — the synthesised atom keeps the EARLIEST stream index of
            # the glyphs it replaces, as a fraction's does.
            stream=min((x.stream for x in inner if x.stream >= 0), default=-1),
        ))
        i = j + 1
    return out


def _matrix_columns(rows, size: float) -> list:
    """The x positions between a matrix's columns: gaps of at least 0.35 em
    of the entries (TeX's widest space inside an entry, a relation's, is
    0.28 em; held-out lib:75d36b26d9b3 p11's smallmatrix columns stand
    2.5 pt apart at 6 pt)
    that no row's ink crosses. a30b p16's 2x2 matrices `u^2 - \\tilde u^2 &
    -u^1 + \\tilde u^1` came out as one column, the entries run together."""
    spans = sorted((g.rect[0], g.rect[2]) for r in rows for g in r)
    cuts, reach = [], None
    for a, b in spans:
        if reach is not None:
            gap = a - reach
            mid = 0.5 * (a + reach)
            # A TIGHT MATRIX: lib:92cd92d46beb p20's `\bigl[ l_1 \; 0 \\
            # l_2 \; l_3 \bigr]` and `[g_1 g_2 / g_2 g_3]` stand 3.3 pt apart
            # at 10 pt (0.33 em) and were read as one column. Between 0.30
            # and 0.35 em -- still above a relation's 0.28 -- a gap is a
            # column only where EVERY row has ink on both sides of it.
            if gap >= 0.35 * size or (
                    gap >= 0.30 * size and len(rows) >= 2
                    and all(any(g.rect[2] <= mid for g in r)
                            and any(g.rect[0] >= mid for g in r) for r in rows)):
                cuts.append(mid)
        reach = b if reach is None else max(reach, b)
    return cuts


def _stacked_rows(glyphs, size: float, row_baseline: float | None = None):
    r"""The rows of a stacked construct, TOP FIRST, or None if it is one row.

    A higher baseline is a higher row: the y axis grows upward here, which the
    fraction pass already relies on — `\alpha_0 = \frac{1}{2}` comes from `1`
    at baseline 105.9 over `2` at 91.8.

    TWO TESTS, BECAUSE A SCRIPT ALSO MAKES A SECOND BASELINE. `[x^2]` is one
    row and `[1 / -1/2]` is two, and what separates them is not the baseline
    gap:

      * a stacked entry shares its sibling's COLUMN — the x-ranges overlap, as
        a fraction's numerator and denominator overlap their bar;
      * a stacked entry is the same SIZE as its sibling, where a script is
        smaller than its base.

    Both are required. Without the first, every parenthesised power becomes a
    one-column array; without the second, a raised limit beside a full-size
    operand does.
    """
    if not glyphs or size <= 0:
        return None
    #: A MATRIX ENTRY CARRIES SCRIPTS. Held-out lib:a30b60dd1ebb p16's
    #: `\biggl(u^2 - \tilde u^2 ...\biggr)`: banded glyph by glyph, every
    #: superscript was a row of its own, smaller than the next, and the whole
    #: matrix was refused as "a script, not a row". The rows are the bands of
    #: the FULL-SIZE glyphs; each smaller glyph joins the row whose baseline
    #: is nearest, within 0.8 of the entry size.
    big = max(g.size for g in glyphs)
    full = [g for g in glyphs if g.size >= _ROW_SIZE_RATIO * big]
    small = [g for g in glyphs if g.size < _ROW_SIZE_RATIO * big]
    if small and len(full) >= 2:
        rows = _stacked_rows(full, size, row_baseline)
        if not rows:
            return None
        for g in small:
            near = min(rows, key=lambda r: abs(r[0].baseline - g.baseline))
            if abs(near[0].baseline - g.baseline) > 0.8 * big:
                return None
            near.append(g)
        return [sorted(r, key=lambda g: g.rect[0]) for r in rows]
    bands: list[list[GlyphNode]] = []
    for g in sorted(glyphs, key=lambda g: -g.baseline):
        if bands and abs(bands[-1][0].baseline - g.baseline) <= _ROW_GAP_EM * size:
            bands[-1].append(g)
        else:
            bands.append([g])
    if len(bands) < 2:
        return None
    #: AND NOTHING MAY SIT ON THE ROW'S OWN BASELINE. This is the test that
    #: separates a column vector from an ordinary parenthesised expression,
    #: and it was missing: `\biggl(-\epsilon e_i^T r(y)) + \frac{1}{2}
    #: \epsilon^2 e_i^T Ae_i\biggr)` on p293 line 8 also puts glyphs on two
    #: bands of similar size in overlapping columns, so it was read as a
    #: 2-row array and a line that had assembled CORRECTLY —
    #: `\lim\limits_{\epsilon\rightarrow0} \frac{1}{\epsilon} ...` —
    #: flattened instead. Measured as 4 lost `\epsilon` on the board.
    #:
    #: A stacked entry is NOT on the row's baseline: `3[1 / -1/2]` has its
    #: two entries at 96.3 and 102.9 inside a row at 98.9, and nothing at
    #: 98.9 between the brackets. An ordinary bracketed expression has its
    #: body ON the baseline, with scripts and fractions around it.
    if row_baseline is not None:
        # ...EXCEPT THE MIDDLE ROW OF A MATRIX OF THREE OR MORE that spans the pair like every other row: Word sets
        # lib:2ffb2566c9f4 p78's 3x3 rotation matrices with the middle row on the line's baseline, and the
        # `R_x(\varsigma) =` before them on it too. A bracketed expression's scripts and fractions are narrower.
        _w = [max(g.rect[2] for g in b) - min(g.rect[0] for g in b) for b in bands]
        # (and no delimiter among the entries: 2004.05631 p88 nests bracketed matrices in its `\Biggl(`)
        # ...and columns: one expression per row is a stack, not a grid (lib:28a3d8248e2a p5's fraction)
        _grid = (len(bands) >= 3 and min(_w) >= 0.5 * max(_w)
                 and not any(g.tex is not None and g.tex.kind == "delimiter" for b in bands for g in b)
                 and bool(_matrix_columns(bands, max(g.size for b in bands for g in b))))
        for k, b in enumerate(bands):
            # a band of script-size entries is no body of the row: a
            # 5-row column vector of 6 pt digits (held-out lib:75d36b26d9b3
            # p11's K^0) has its middle entry on the row's baseline
            if (abs(b[0].baseline - row_baseline) <= _ON_BASELINE_EM * size
                    and max(g.size for g in b) >= _ROW_SIZE_RATIO * size
                    and not (_grid and 0 < k < len(bands) - 1)):
                return None
    for a, b in zip(bands, bands[1:]):
        ax0, ax1 = min(g.rect[0] for g in a), max(g.rect[2] for g in a)
        bx0, bx1 = min(g.rect[0] for g in b), max(g.rect[2] for g in b)
        over = min(ax1, bx1) - max(ax0, bx0)
        # ...unless the rows are a full em apart: a script is not, and a
        # block matrix's rows need not overlap (lib:f0ffab539f86 p3's
        # `\biggl(pI_n ; I_n\biggr)`, diagonal blocks, empty corners)
        apart = abs(a[0].baseline - b[0].baseline) >= 1.0 * size
        if over < _ROW_OVERLAP * min(ax1 - ax0, bx1 - bx0) and not apart:
            return None                   # side by side: a script, not a row
        sa, sb = max(g.size for g in a), max(g.size for g in b)
        if min(sa, sb) < _ROW_SIZE_RATIO * max(sa, sb):
            return None                   # one is smaller: a script
    return [sorted(b, key=lambda g: g.rect[0]) for b in bands]


def split_terms(glyphs: list[GlyphNode],
                rules: list[RuleNode] | None = None) -> list[list[GlyphNode]]:
    r"""A display row's independent terms, left to right.

    `lib:c57ac038ae5f` p293 sets four on one row —

        t_0 = 3[1 / -1/2],  \alpha_0 = 1/2,  x_1 = -4^{-1}[1/2],  r_1 = ...

    — and `to_tex` REFUSES the row while assembling the `\alpha_0` term alone
    correctly (`\alpha_{0} = \frac{1}{2} ,`). Measured over rows 27 and 28 of
    that page: 1 of 8 terms assembles on its own, and the single whole-row
    refusal then flattens all eight to glyph text in x order, losing `t_0`'s
    subscript, `\alpha_0`'s fraction and `-4^{-1}`'s exponent together.

    A BOUNDARY IS A SEPARATOR ON THE ROW'S OWN BASELINE, OUTSIDE EVERY RULE.
    Both halves of that are load-bearing, and each is a way to cut an
    expression in half rather than between two expressions:

      * `A_{i,j}` — the comma is a subscript. It sits off the dominant
        baseline, so the baseline test rejects it.
      * a vector `[1, 2]` over a fraction bar, or `\frac{a,b}{c}` — the comma
        lies within the x-span of the rule that binds it, so the rule test
        rejects it.

    The dominant baseline is the most common one in the row, which is what
    carries the terms; scripts and a fraction's operands are the minority by
    construction.
    """
    if not glyphs:
        return []
    gs = sorted(glyphs, key=lambda g: g.rect[0])
    size = _row_size(gs) or 1.0
    #: ONLY THE FULL-SIZE GLYPHS VOTE on where the row's baseline is. Counting
    #: every glyph let a subscript outvote its own base: `A_{i,j}` is one `A`
    #: at the baseline against `i , j` raised above it, so the majority
    #: baseline was the SUBSCRIPT's and the comma between two subscripts
    #: became a term boundary, cutting `A_{i,j}` in half. A script is smaller
    #: than its base by construction, so size settles it and a count cannot.
    body = [g for g in gs if g.size >= 0.85 * size] or gs
    counts: dict[float, int] = {}
    for g in body:
        counts[round(g.baseline, 1)] = counts.get(round(g.baseline, 1), 0) + 1
    dom = max(counts.items(), key=lambda kv: (kv[1], -abs(kv[0])))[0]
    spans = [(r.rect[0], r.rect[2]) for r in (rules or [])
             if r.role in ("fraction", "radical", "overline", "underline")]
    out: list[list[GlyphNode]] = []
    cur: list[GlyphNode] = []
    for g in gs:
        cur.append(g)
        if (g.text or "") not in _TERM_SEPARATORS:
            continue
        if abs(g.baseline - dom) > _TERM_BASELINE_EM * size:
            continue                      # a script's comma, not a separator
        mid = 0.5 * (g.rect[0] + g.rect[2])
        if any(x0 - 1 <= mid <= x1 + 1 for x0, x1 in spans):
            continue                      # bound by a rule: not top level
        out.append(cur)
        cur = []
    if cur:
        out.append(cur)
    return out


def _row_size(glyphs: list[GlyphNode]) -> float:
    return max(g.size for g in glyphs) if glyphs else 0.0


def _nested_in(r, o) -> bool:
    r"""Is fraction bar `r` inside the numerator or denominator of the WIDER
    bar `o`? 3fe71b4ef018 p328's (14.4.17) has a `\frac14` in each part of
    its main fraction; taken in x order the main bar took their digits, the
    small bars found nothing, and the display was refused (P10)."""
    if r is o or (o.rect[2] - o.rect[0]) <= (r.rect[2] - r.rect[0]):
        return False
    if not (o.rect[0] - 1 <= r.rect[0] and r.rect[2] <= o.rect[2] + 1):
        return False
    w = max(o.rect[2] - o.rect[0], 1.0)
    return abs(0.5 * (r.rect[1] + r.rect[3]) - 0.5 * (o.rect[1] + o.rect[3])) < 0.5 * w


def _split_fractions(glyphs: list[GlyphNode], rules: list[RuleNode]):
    """Partition a span into fraction groups and the glyphs between them.

    A fraction's extent is its RULE's x-range: that is what the typesetter
    drew, so it needs no inference. Glyphs inside that range go above or below
    by baseline; glyphs outside stay at this level.
    """
    fracs: list[Frac] = []
    consumed: set[int] = set()
    bars = [r for r in rules if r.role == "fraction"]
    nested = {id(r): o for r in bars for o in bars if _nested_in(r, o)}
    for r in sorted(rules, key=lambda r: r.rect[0]):
        if r.role not in ("fraction",):
            continue
        if id(r) in nested:
            continue                     # a bar inside another: handed down
        x0, x1 = r.rect[0], r.rect[2]
        mid = 0.5 * (r.rect[1] + r.rect[3])
        num, den = [], []
        for i, g in enumerate(glyphs):
            if i in consumed:
                continue
            cx = 0.5 * (g.rect[0] + g.rect[2])
            if cx < x0 - 1 or cx > x1 + 1:
                continue
            (num if g.baseline > mid else den).append(i)
        if not num or not den:
            continue                     # not a fraction after all; abstain
        consumed |= set(num) | set(den)
        mine = [q for q in bars if nested.get(id(q)) is r]
        fracs.append(Frac(r, [glyphs[i] for i in num], [glyphs[i] for i in den],
                          [q for q in mine if 0.5 * (q.rect[1] + q.rect[3]) > mid],
                          [q for q in mine if 0.5 * (q.rect[1] + q.rect[3]) < mid]))
    rest = [g for i, g in enumerate(glyphs) if i not in consumed]
    return fracs, rest


def _weave_underscores(triples, unders, depth: int) -> str | None:
    r"""Emit the row with its underscore rules back in x-order.

    AN UNDERSCORE INSIDE A SCRIPT GOES INSIDE THE SCRIPT. This wove every
    underscore at ROW level, sorted by x against the x of each term's BASE --
    but a script's glyphs are consumed into `^{...}`, so an underscore sitting
    among them always sorts after the whole term and is emitted behind it:

        gold   y_{t}^{imp\_tot}          y_{t,est}^{gb\_imp}
        got    y_{t}^{imp tot}\_         y_{t,est}^{gb exp}\_

    which is not a near miss. The identifier `imp_tot` became `imp tot`, two
    tokens, and a stray `\_` landed outside the group -- so the name is wrong
    AND the underscore is attached to whatever follows. Measured on the two
    documents in this corpus whose variable names carry underscores,
    wzlxjtu-067 and wzlxjtu-068, every one of them was misplaced this way.

    An underscore whose centre lies within a script group's x-span is handed
    to that group's own `to_tex`, which welds it in by this same function one
    level down. Only the ones left over are woven at row level.
    """
    def _inside(gs):
        """The underscore rules whose centre falls within these glyphs."""
        if not gs:
            return []
        x0 = min(g.rect[0] for g in gs)
        x1 = max(g.rect[2] for g in gs)
        return [r for r in unders
                if x0 - 1 <= 0.5 * (r.rect[0] + r.rect[2]) <= x1 + 1]

    taken: set[int] = set()
    items: list[tuple[float, str]] = []
    for base, sup, sub in triples:
        if base is None:
            continue
        lit = glyph_latex(base)
        if lit is None:
            return None
        part = lit
        if sub:
            mine = _inside(sub)
            s = _script_tex(sub, list(mine), depth + 1)
            if s is None:
                return None
            taken.update(id(r) for r in mine)
            part += f"_{{{s}}}"
        if sup:
            mine = _inside(sup)
            s = _script_tex(sup, list(mine), depth + 1)
            if s is None:
                return None
            taken.update(id(r) for r in mine)
            part += f"^{{{s}}}"
        items.append((base.rect[0], part))
    for r in unders:
        if id(r) in taken:
            continue
        items.append((r.rect[0], r"\_"))
    items.sort(key=lambda t: t[0])
    # The SECOND join site, and it had no guard either. `P` `\cdot` `y` came
    # out as `P\cdoty`: the pieces loop below guards its own joins, but a row
    # carrying scripts or underscores is assembled HERE instead, so the same
    # hazard reappeared in a path the first fix never touched.
    parts: list[str] = []
    for _, piece in items:
        if parts and piece[:1].isalpha() and _ends_in_command(parts[-1]):
            parts.append(" ")
        parts.append(piece)
    return "".join(parts)


def _level(g: GlyphNode) -> float:
    r"""The height a script is judged against: the base's baseline, except
    for an operator that HANGS from its reference point.

    A display `\sum` from CMEX is drawn below the point TeX places it at:
    on lib:1a36bfe66b9c p154 its ink runs 549.0-563.0 with the reference at
    563.0, the TOP. Limits far above or below come out right against either
    height; a mark between the axis and the top does not. That page's
    `\sum'_{n \equiv d(v)}` has its prime at 561.5, which against 563.0 is
    "below", joined the subscript, and the display was refused (3 of the
    board's early refusals, B2c). Against the ink's middle, 556.0, it is the
    superscript MathPix reads.
    """
    # Only the DISPLAY size. A text-size `\sum` hangs the same way, but its
    # scripts are set beside it as an ordinary atom's are: 1805.01788 p3's
    # `\sum_m` (txexs `summationtext.1`, ink 478.8-486.7) has its `m` at
    # 483.9, above the ink's middle and a subscript all the same; measured,
    # the unrestricted rule turned 12 accepted `\sum_{m}` into `\sum^{m}`.
    k = g.ink
    if ("display" in (g.glyphname or "") and g.tex.kind == "bigop" and k is not None
            and abs(k[3] - g.baseline) <= 0.05 * g.size and k[1] < g.baseline):
        return 0.5 * (k[1] + k[3])
    return g.baseline


#: white before a left index, in sizes of the row: more than an index keeps from its own base. Behind a slanted letter
#: a raised one stands up to 0.22 off (309 pages)
_LEFT_LOW, _LEFT_HIGH = 0.1, 0.3


def _attach_scripts(glyphs: list[GlyphNode]):
    r"""(base, superscripts, subscripts) of a row, as `_scripts_by_base` binds them, with left indices on their letter.

    A script standing off the sign before it and against a letter that has a right index of its own is the letter's:
    `{}_{1}F_{1}`, written with an empty base. lib:265db6b0a169 p110 had `\dfrac{1}{\Gamma(c)}_{1}F_{1}`.
    """
    triples = _scripts_by_base(glyphs)
    if not triples:
        return triples
    size, out = _row_size(glyphs), []
    for n, (base, sup, sub) in enumerate(triples):
        after = triples[n + 1] if n + 1 < len(triples) else (None, [], [])
        marks = sup + sub
        if (base is not None and base.tex.kind != "bigop" and bool(sup) != bool(sub) and after[0] is not None
                and (after[0].text or "").isalpha() and after[2]):
            before = min(g.rect[0] for g in marks) - base.rect[2]
            behind = after[0].rect[0] - max(g.rect[2] for g in marks)
            if before > (_LEFT_HIGH if sup else _LEFT_LOW) * size and -0.05 * size < behind < min(before, 0.1 * size):
                out += [(base, [], []), (None, sup, sub)]
                continue
        out.append((base, sup, sub))
    return out


class _Rows(list):
    """Limits set in several rows under or over one operator: the glyphs, with `rows` top first."""

    def __init__(self, glyphs, rows, size):
        super().__init__(glyphs)
        self.rows, self.size = rows, size


#: how far a limit row's middle may stand off its operator's, in sizes of the row
_LIMIT_OFF_CENTRE = 0.12


def _centred_limits(glyphs, ops, size: float | None = None) -> dict:
    r"""{operator: (rows over it, rows under it)}, as indices, for the limits TeX CENTRED on their operator.

    TeX ships an operator with limits as one box: upper limit, operator, lower limit, each row centred. So the glyphs
    emitted directly after the operator that stand below it are its lower limit, those directly before it and above it
    are its upper one, and the middle of each row says whether that is true. Neither alone is enough (see the notes in
    `_scripts_by_base`): the stream names an owner for every script, x cannot tell two limits that touch. A limit wider
    than its operator reaches over its neighbours (`size` is the row's; a whole page has none, and each operator
    stands for its own), 1705.09391 p5's `\sum_{k=\max(0,a_i+b_j-n)}^{\min(a_i,b_j)}`.
    """
    order = sorted((i for i, g in enumerate(glyphs) if getattr(g, "stream", -1) >= 0), key=lambda i: glyphs[i].stream)
    place = {i: k for k, i in enumerate(order)}
    found = {}
    row_size = size
    ops = [i for i in ops if not row_size or glyphs[i].size >= SCRIPT_SIZE_RATIO * row_size]      # not the `\\max` inside a limit
    for i in ops:
        if i not in place:
            continue
        op = glyphs[i]
        size = row_size or op.size
        ink = op.ink if op.tex.kind == "bigop" and op.ink is not None else None
        low = ink[1] if ink else op.baseline
        # a sum of the extension font hangs from its reference point: that is its top
        high = ink[3] if ink else op.baseline + (0.0 if op.tex.kind == "bigop" and op.family == "math-extension" else 0.4) * op.size
        sides = []
        for step in (-1, 1):
            run = []
            k = place[i] + step
            while 0 <= k < len(order):
                g = glyphs[order[k]]
                if g.size >= SCRIPT_SIZE_RATIO * size or (row_size and order[k] in ops):
                    break
                if not (g.baseline + 0.4 * g.size <= low if step > 0 else g.baseline >= high - 0.1 * size):
                    break
                run.append(order[k])
                k += step
            run = run if step > 0 else run[::-1]
            rows: list[list] = []
            for j in run:
                g = glyphs[j]
                if rows:
                    big = max((glyphs[m] for m in rows[-1]), key=lambda h: h.size)
                    if big.baseline - g.baseline >= 0.7 * big.size and g.rect[0] < glyphs[rows[-1][-1]].rect[2]:
                        rows.append([j])
                        continue
                    rows[-1].append(j)
                else:
                    rows.append([j])
            ends = [(min(glyphs[j].rect[0] for j in r), max(glyphs[j].rect[2] for j in r)) for r in rows]
            if all(b <= op.rect[0] + 0.05 * size or a >= op.rect[2] - 0.05 * size for a, b in ends):
                rows = []                # beside the operator: a neighbour's script, or a mark of its own
            elif any(abs(a + b - op.rect[0] - op.rect[2]) > 2 * _LIMIT_OFF_CENTRE * size for a, b in ends):
                break                    # something is over or under it that is not centred: not this shape
            sides.append(rows)
        if len(sides) == 2 and any(sides):
            found[i] = tuple(sides)
    return found


def _is_a_letter(g: GlyphNode) -> bool:
    """A Latin or Greek letter of a maths font, in any of its alphabets: what a subscript of its own size may hang on.
    Not a bracket (s42256-022-00556-7 p2's `(`) nor an accent the PDF gives some other sign (lib:5a5c76391c9c p4)."""
    t = unicodedata.normalize("NFKC", g.text or "")
    return g.is_math and len(t) == 1 and t.isalpha() and ord(t) < 0x400


def _word_operators(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    r"""A WORD WITH A ROW CENTRED UNDER OR OVER IT IS AN OPERATOR, `\operatorname*{word}`: lib:2fc194213cbc p3 sets
    `\underset{\Sigma:\partial\Sigma=\Gamma}{\text{minimize}} \text{Area}(\Sigma)`, and read letter by letter the
    row under `minimize` followed it inline. Four or more tight upright letters of one text face on one baseline,
    and smaller glyphs below or above whose middle is the word's (within a quarter of its width), each inside the
    word's reach; `_limits_on_operators` then hangs them on it as it does on `\max`."""
    from pdfreader.texmap import is_italic
    gs = sorted(glyphs, key=lambda g: g.rect[0])

    def letter(g):
        return (g.family in ("text", "text-cm") and len(g.text or "") == 1 and g.text.isascii()
                and g.text.isalpha() and not is_italic(g.fontname))

    runs, run = [], []
    # the letters alone: the limit's glyphs lie between them in x
    for g in [x for x in gs if letter(x)]:
        if (letter(g) and run and g.fontname == run[-1].fontname and abs(g.baseline - run[-1].baseline) <= 0.05 * g.size
                and abs(g.size - run[-1].size) <= 0.05 * g.size and g.rect[0] - run[-1].rect[2] < 0.12 * g.size):
            run.append(g)
            continue
        if len(run) >= 4:
            runs.append(run)
        run = [g] if letter(g) else []
    if len(run) >= 4:
        runs.append(run)
    if not runs:
        return glyphs
    merged, gone = {}, set()
    for run in runs:
        x0, x1, size, base = run[0].rect[0], run[-1].rect[2], run[0].size, run[0].baseline
        ids = {id(g) for g in run}
        for side in (-1, 1):
            # 0.9: a limit under a text word is set at the word's script size, lib:2fc1's 7.3 pt under 9 pt
            lim = [g for g in glyphs if id(g) not in ids and g.size < 0.9 * size
                   and side * (g.baseline - base) >= 0.4 * size and side * (g.baseline - base) <= 2.0 * size
                   and x0 - 0.5 * size <= 0.5 * (g.rect[0] + g.rect[2]) <= x1 + 0.5 * size]
            if len(lim) < 1:
                continue
            a, b = min(g.rect[0] for g in lim), max(g.rect[2] for g in lim)
            if abs(0.5 * (a + b) - 0.5 * (x0 + x1)) <= 0.25 * (x1 - x0):
                word = "".join(g.text for g in run)
                g = run[0]
                merged[id(g)] = GlyphNode(
                    id=g.id, page=g.page, rect=(x0, min(x.rect[1] for x in run), x1, max(x.rect[3] for x in run)),
                    text=word, cid=-1, glyphname=None, fontname=g.fontname, family=g.family, size=g.size,
                    tex=TexToken(r"\operatorname*{%s}" % word, "atom", None, "corpus"), matrix=g.matrix, upright=True,
                    stream=min((x.stream for x in run if x.stream >= 0), default=-1))
                gone.update(ids - {id(g)})
                break
    if not merged:
        return glyphs
    return [merged.get(id(g), g) for g in glyphs if id(g) not in gone]


def _limits_on_operators(glyphs: list[GlyphNode], rules) -> list[GlyphNode]:
    r"""The row without the limits centred on its operators; each operator is a copy that carries its own.

    Before anything is joined: two limit rows lie over each other, and by x their letters mix (0711.0273 p6's
    `\sum_{\text{causal, triangulated} \atop \text{spacetimes }g\in G}` was joined to `sp`, `ac`, `et`). Limits with a rule
    in them, a fraction or an overline, stay in the row: the rule's own pass has to see them.
    """
    ops = [i for i, g in enumerate(glyphs) if g.tex is not None and texmap.may_take_limits(g.tex.latex, g.glyphname)]
    if not ops:
        return glyphs
    carried, gone = {}, set()
    for i, sides in _centred_limits(glyphs, ops).items():
        js = [j for rows in sides for r in rows for j in r]
        x0, x1 = min(glyphs[j].rect[0] for j in js), max(glyphs[j].rect[2] for j in js)
        levels = [glyphs[j].baseline for j in js]
        if any(r.rect[0] < x1 and r.rect[2] > x0 and min(levels) - 1 <= r.rect[1] <= max(levels) + glyphs[js[0]].size
               for r in rules) or getattr(glyphs[i], "limits", None):
            continue
        op = replace(glyphs[i])
        op.limits = tuple([[glyphs[j] for j in r] for r in rows] for rows in sides)
        carried[i] = op
        gone.update(js)
    if not carried:
        return glyphs
    return [carried.get(i, g) for i, g in enumerate(glyphs) if i not in gone]


def _scripts_by_base(glyphs: list[GlyphNode]):
    """Split a row into (main glyph, superscripts, subscripts) triples.

    Returns None when a script cannot be attributed — a script with no glyph
    to its left has no base, and guessing one would invent a relationship.
    """
    if not glyphs:
        return []
    size = _row_size(glyphs)
    # A big operator is RAISED above the text baseline by design, so that it
    # and its limits centre on the maths axis. Judged by baseline alone it is
    # a full-size glyph off the row, which this function refuses -- so every
    # inline `\sum_{J}` deferred. It counts as a main glyph whatever its
    # baseline, and its scripts are measured against ITS baseline.
    # A big DELIMITER is off the row baseline for the same reason a big
    # OPERATOR is: it is grown about the maths axis, not set on the line.
    # `\left( ... \right)` around a two-level expression puts its parens at
    # 12pt on a baseline 10pt above the row, and the guard below -- which
    # refuses a full-size glyph off the row -- then refused the whole span.
    #
    # Measured on the PDF2LaTeX dataset: `script-attachment` was 299 of 448
    # crops, the largest cause by a wide margin, and this is one of its
    # shapes.
    # ...but a SCRIPT-SIZE delimiter from a text-size font is a script's own
    # glyph: lib:382635c9325b p3's `\mathbb{Z}^{|V|+2g}` sets its bars in
    # CMSY7 at the exponent's 6.97 pt on its baseline, and taken for bases
    # they split it into `\mathbb{Z}|^{V} |^{+2g}`. A grown delimiter is
    # at the row's size or bigger, or comes from the extension font.
    bigops = {i for i, g in enumerate(glyphs)
              # a big operator SMALLER than a script is inside one: outside lib:61eb57d12999 p33 sets
              # `H^{\\eta_{K/F}(\\prod_{v|\\mathfrak{c}} ...)}_{\\ell,\\mu}`, and its 7 pt `\\prod` took the
              # `H`'s own scripts as its limits
              if (g.tex.kind == "bigop" and g.size >= SCRIPT_SIZE_RATIO * size)
              # ...and the extension font's down to `EXTENSION_FIXED_RATIO`: amsmath (exscale) keeps cmex at 10 pt
              # beside a 12 pt body, and outside page 2ffb87b2 p18's text-style `\\int_0^\\tau` in LMMathExtension10
              # at 9.96 pt stood on a 11.96 pt row as a small glyph on its baseline: four inline formulas refused
              or (g.tex.kind == "bigop" and g.family == "math-extension" and g.size >= EXTENSION_FIXED_RATIO * size)
              or (g.tex.kind == "delimiter"
                  and (g.size >= SCRIPT_SIZE_RATIO * size
                       or g.family == "math-extension"))}
    # ...and AS A SCRIPT it is judged by where its ink is, not by its reference point: a CMEX glyph hangs from
    # its top (see `_level`), so outside lib:61eb57d12999 p12's `\\rho|_{\\prod_{v|\\ell} U_v}` had its 7 pt
    # `\\prod` 3.4 pt ABOVE the row by reference while its ink is lowered, and it became `\\mid^{\\prod}`. Its
    # level is the ink's middle less its own maths axis, a quarter of its size.
    glyphs = [replace(g, matrix=tuple(g.matrix[:5]) + (0.5 * (g.ink[1] + g.ink[3]) - 0.25 * g.size,))
              if (g.tex.kind == "bigop" and i not in bigops and g.family == "math-extension" and g.ink) else g
              for i, g in enumerate(glyphs)]
    main_idx = [i for i, g in enumerate(glyphs)
                if g.size >= SCRIPT_SIZE_RATIO * size or i in bigops]
    # PUNCTUATION ON A BASE'S BASELINE is the sentence's, whatever its size:
    # held-out Chats-5 p6 sets its maths in LatinModernMath at 13.14 pt and
    # its prose in DejaVuSerif at 10.91, so the period ending `J_k = [q^k,
    # q^{k-1})` was smaller than a base and taken for a script; one on the
    # baseline has no base to hang from, and the span deferred. A lowered
    # subscript comma is off the baseline and stays a script.
    _bases = {round(glyphs[i].baseline, 1) for i in main_idx}
    main_idx += [i for i, g in enumerate(glyphs)
                 if i not in main_idx and (g.text or "").strip() in (".", ",", ";", ":")
                 and any(abs(g.baseline - b) <= 0.05 * size for b in _bases)]
    main_idx.sort()
    if not main_idx:
        # Every glyph is a script and there is no base -- a marker group that
        # follows a WORD, whose last letter belongs to the prose. LaTeX spells
        # that with an empty group: `${}^{a,*}$`. Attributing the word's last
        # letter to the maths instead broke the name and moved the marker:
        # `Montañ $\mathrm{o}^{\mathrm{a},*}$`.
        return [(None, list(glyphs), [])] if all(
            g.baseline >= glyphs[0].baseline - 0.01 for g in glyphs) else None
    # The row's baseline is the one MOST glyphs sit on, not the highest.
    # Taking the maximum lets a single full-size element that happens to sit
    # high -- a fraction, a raised full-size script -- redefine the row and
    # push every real base into a subscript.
    from collections import Counter
    # A BIG OPERATOR OR DELIMITER DOES NOT GET A VOTE. It is grown about the
    # maths axis, not set on the line -- this file says so two comments up --
    # so its baseline is off the row BY DESIGN and is no evidence of where
    # the row is. On a short row it can outvote the row itself.
    #
    # wzlxjtu-101's third display is `w_i = \left\{ \begin{array}{rcl} v_c,
    # && b_i = 1 \\ 0, && b_i = 0 \end{array} \right.`, whose brace is
    # centred between the two array rows. One span of it holds exactly two
    # glyphs:
    #
    #     braceleftbigg  base=484.31      one  base=476.04
    #
    # -- one vote each, and the brace won the tie on insertion order. The
    # row's baseline became the brace's, `1` was 8.27pt off it, and a
    # full-size glyph off the row is a refusal: the whole band deferred as
    # `script-attachment`, taking `v_c, b_i = 1` -- the first case of the
    # construct -- out of the document.
    voters = [i for i in main_idx if i not in bigops] or main_idx
    votes = Counter(round(glyphs[i].baseline / max(LEVEL_TOL * size, 0.01))
                    for i in voters)
    top = votes.most_common(1)[0][0]
    base_line = top * max(LEVEL_TOL * size, 0.01)
    # a full-size glyph that is nonetheless shifted is still a script
    main_idx = [i for i in main_idx
                if i in bigops
                or abs(glyphs[i].baseline - base_line) <= LEVEL_TOL * size]
    if not main_idx:
        return None
    # A SCRIPT-SIZE GLYPH ON THE BASELINE IS NOT A SCRIPT. lib:c9daf79960c3
    # p68 sets an 8 pt `k` 0.61 pt (0.05 em) off a 12 pt arrow's baseline
    # (board 117); read as a script it came out `\rightarrow^{k}`, set 0.54
    # of a size too high. A TeX superscript stands ~0.3 em up and a
    # subscript ~0.15 em down; within ON_BASELINE of the row, directly after
    # a main glyph, the glyph is a main glyph of its own, set
    # `{\scriptstyle ...}` (the glyph's `scriptstyle` mark).
    # Not a subscript (it is not below the row), not the rest of a word in
    # the base's own face (small capitals), not under an accent, and truly
    # smaller than what it follows.
    def _face(g):
        return (g.fontname or "").split("+")[-1]
    _on = [i for i, g in enumerate(glyphs)
           if i not in main_idx and i not in bigops and i - 1 in main_idx
           and (g.text or "").strip()
           and base_line - 0.01 <= g.baseline < base_line + ON_BASELINE * size
           and _face(g) != _face(glyphs[i - 1])
           and glyphs[i - 1].tex.kind != "accent"
           and glyphs[i - 1].size >= 1.25 * g.size]
    if _on:
        for i in _on:
            object.__setattr__(glyphs[i], "scriptstyle", True)
        main_idx = sorted(set(main_idx) | set(_on))

    # BINDING BY EMISSION ORDER WAS TRIED HERE AND REVERTED.
    #
    # 725 and 726 both concluded that `_attach_scripts` binding by x rather
    # than by stream was what blocked `_merge_stream_lines`; 696 had reached
    # the same conclusion from the other direction. Implemented -- a script
    # attaches to the main glyph most recently emitted before it, falling
    # back to x where any glyph lacks a stream index -- and measured:
    #
    #     merge OFF   blocks 817 -> 801   crops 548 -> 588   proj 86.4 -> 85.4
    #     merge ON    blocks  95          crops 1349         proj 60.9
    #
    # The merge still collapsed. The stream path WAS being taken (every
    # glyph on those pages carries an index) and it still refused, so the
    # binding rule was never the blocker.
    #
    # Instrumented, 17 of 18 refusals on 91.pdf are the "same baseline but
    # excluded" case below, not the off-baseline guard: a merged display
    # line contains whole sub-expressions set at script size on their OWN
    # baselines -- a fraction's numerator and denominator -- and this pass
    # models one baseline with scripts around it. That is a different pass,
    # not a different binding rule.
    #
    # The plan in 725/726 is falsified. Recorded here rather than in a note
    # alone, because the next person to read those notes will otherwise
    # implement it again.

    # 733 — BINDING BY STREAM INSIDE THIS PASS WAS TRIED AGAIN, AND AGAIN
    # IT IS NOT THE FIX. Recorded with numbers so it is not attempted a
    # fourth time.
    #
    # The stream genuinely carries the box structure -- measured on
    # wzlxjtu-010, `\sigma'=2\eta\sqrt{N_0^2+N_3^2}`:
    #
    #   by x       sigma prime equal two eta radicalBig N zero two plus N three two
    #   by stream  radicalBig sigma prime equal two eta N two zero plus N two three
    #
    # `N two zero` is base, superscript, subscript in TeX's own order, while
    # by x the two scripts are 1.2pt apart and stacked. It looks decisive.
    # It is not, because THIS PASS NEVER HAD TO ORDER THEM: it takes every
    # glyph between one main glyph and the next and sorts them into sup and
    # sub by BASELINE, so their order among themselves never mattered.
    #
    # Implemented as attach-by-stream / order-by-x, whole corpus:
    #
    #     attachment by x       whole 34   crops 452   flat exact 18
    #     attachment by stream  whole 28   crops 481   flat exact 13
    #
    # It loses, because the most recent main glyph IN THE STREAM is not
    # always the base: a producer ships an extensible glyph ahead of the run
    # it covers (`radicalBig` first, at x=286.3, before the `sigma` at 248.7
    # that starts the expression), and a script following it in the stream
    # then binds to the wrong thing.
    #
    # Where the stream DOES decide is one step earlier, in which glyphs form
    # a row at all -- see the band merge in docmodel_six. Same corpus, same
    # day: whole 34 -> 38. The evidence was always about grouping, never
    # about binding, and that is the distinction three notes have missed.

    # 740 — CLAIMING A LIMIT THAT OVERHANGS ITS OPERATOR WAS TRIED AND
    # LOSES. Recorded with the numbers, because it is correct in isolation.
    #
    # Scripts are claimed from the x-range AFTER a main glyph, which is right
    # for `x^2` and wrong for a stacked limit: TeX centres the condition under
    # the operator, so a condition wider than the operator begins to its LEFT.
    # `\sup_{C^\beta(F_0)}` on wzlxjtu-070 sets `C` at [204.4,210.4] against a
    # `\sup` at [209.4,227.0] and came out
    #
    #     {}_{C}\!\sup_{{}^{\beta}(F_{0})}
    #
    # -- the `C` an orphan with an empty base. Claiming script-size glyphs
    # that overlap the operator horizontally fixes that line exactly, to
    # `\sup_{C^{\beta}(F_{0})}`. Whole corpus, against the same build:
    #
    #     without   whole 47   crops 418   dialect-correct 69
    #     with      whole 46   crops 422   dialect-correct 67
    #     below the baseline only   whole 46   crops 422   correct 68
    #
    # It takes scripts that belong to the preceding term more often than it
    # rescues a limit, and restricting it to the lower limit recovers only
    # half the loss. The shape is real and the rule is not sharp enough to
    # separate it from an ordinary neighbouring script; that needs to come
    # from somewhere other than x-overlap.

    # 741 — A LIMIT IS CENTRED ON ITS OPERATOR, SO IT BEGINS TO ITS LEFT.
    #
    # Scripts are claimed from the x-range AFTER a main glyph, which is right
    # for `x^2` and for `\log_2`, and wrong for every operator that takes
    # LIMITS: TeX centres those below the word, so a condition wider than the
    # word starts left of it. `\sup_{C^\beta(F_0)}` on wzlxjtu-070 sets `C` at
    # [204.4,210.4] against a `\sup` at [209.4,227.0], and the `C` became an
    # orphan with an empty base: `{}_{C}\!\sup_{{}^{\beta}(F_{0})}`.
    #
    # 740 tried this for every `bigop` and LOST -- whole 47 -> 46, crops 418
    # -> 422 -- because `bigop` also covers `\sin`, `\log`, `\tanh`, whose
    # scripts sit BESIDE them, so claiming backwards stole the preceding
    # term's scripts. The distinction is not geometric and cannot be
    # recovered from the page: both are upright roman letter runs. It is a
    # property of the operator, and LaTeX states it: `texmap.takes_limits`
    # answers from a table taken out of `amsopn.sty`, where every name is
    # declared `\qopname\relax m{...}` (movable limits) or `o{...}`. Nothing
    # here is inferred from the page.
    # WHICH operator a left-overhanging limit belongs to is decided by the
    # STREAM, not by x. Two limit operators in one row make x useless:
    # wzlxjtu-072 sets `\max \biggl( \sup_{t \leq -\eta_{\beta,j}} ...` as
    #
    #     s649  m (\max)   x=[135.0,155.3]
    #     s652  s (\sup)   x=[170.7,187.1]
    #     s655  t          x=[163.3,166.4]      the condition
    #     s656  lessequal  x=[166.4,173.0]
    #
    # -- the condition BEGINS to the left of the `\sup` it belongs to, and so
    # falls inside `\max`'s reach; by x alone it went to `\max`. TeX emitted
    # it after the `\sup`, which is the statement of what it belongs to, and
    # the nearest limit operator preceding it in the stream is the owner.
    # DECIDING THE OWNER BY STREAM WAS TRIED AND LOSES, with the numbers here
    # because the case for it is strong and it is correct on the row it was
    # built for.
    #
    # Two limit operators in one row make x useless. wzlxjtu-072 sets
    # `\max \biggl( \sup_{t \leq -\eta_{\beta,j}} ...`:
    #
    #     s649  m (\max)   x=[135.0,155.3]
    #     s652  s (\sup)   x=[170.7,187.1]
    #     s655  t          x=[163.3,166.4]     the condition
    #
    # The condition BEGINS left of the `\sup` it belongs to and inside
    # `\max`'s reach, so by x it goes to `\max`. TeX emitted it after the
    # `\sup`, and "the nearest limit operator preceding it in the stream"
    # names the right one. Implemented -- both as the sole test and paired
    # with a widened x window -- it fixes that display exactly, to
    # `\max \sup_{t\leq-\eta_{\beta,j}} \{...\}^{+} ; \sup_{...}`, and over
    # the corpus:
    #
    #     x only              whole 50   stacked exact 12   correct 72
    #     stream names owner  whole 48   stacked exact 10   correct 70
    #
    # The stream names an owner for every script in the row, including ones
    # no operator should claim, and the rule has no way to decline. What it
    # needs is a notion of where a limit group ENDS, which emission order
    # does not carry either. Not the binding rule -- the extent.
    limit_ops = [i for i in main_idx
                 if i in bigops and texmap.may_take_limits(
                     glyphs[i].tex.latex, glyphs[i].glyphname)]

    # 760 -- AND THE STREAM DOES DECIDE WHOSE, NOW THAT IT IS THE STREAM.
    #
    # The note above records stream ownership as tried and beaten (whole
    # 50 -> 48). That experiment ran against an index built from
    # `extract_pages`, which REORDERS at the BT/ET boundary -- 746 measured
    # it and moved the index to `render_char`. The rule was judged on a
    # stream that was not the stream.
    #
    # What x cannot do, on wzlxjtu-031's first display:
    #
    #     stream 179  infinity  x=156.54  base=730.34   upper of sum1
    #     stream 180  SUM 1     x=153.32  base=727.35
    #     stream 181  s   182 =   183 1                 lower of sum1
    #     stream 184  SUM 2     x=173.07
    #     stream 185..189  | m | < s                    lower of sum2
    #
    # sum1's `s=1` ends at x=168 and sum2's `|m|<s` begins at x=169.4 -- 1.4pt
    # apart, well inside the 0.3 em contiguity that holds a condition
    # together. So the backward walk from sum2 ran through sum2's own limit,
    # through sum1's, and took the `\infty` too:
    #
    #     C = \sum \sum\limits_{s=1 \mid m\mid<s}^{\infty} C_m^s V_m^s
    #
    # one bare operator and one carrying everything. TeX's vbox order for a
    # display operator is UPPER, OPERATOR, LOWER, so the stream says which
    # operator emitted each limit and the baseline says which side it is on.
    # This is ownership only -- the x window and the contiguity run still
    # decide WHETHER a glyph is a limit at all.
    # THE LIMITS TEX CENTRED ARE THEIR OPERATOR'S, wherever they reach to: no
    # neighbour takes one, and the operator takes no other script over or under it.
    centred = _centred_limits(glyphs, limit_ops, size)
    placed = {j for sides in centred.values() for rows in sides for r in rows for j in r}
    main_idx = [i for i in main_idx if i not in placed]

    _has_stream = all(getattr(g, "stream", -1) >= 0 for g in glyphs)
    _op_by_stream = sorted(((glyphs[i].stream, i) for i in limit_ops)) \
        if _has_stream else []

    def _stream_owner(j: int):
        """The limit operator that emitted glyph j, or None if unknown."""
        if not _op_by_stream:
            return None
        s = glyphs[j].stream
        before = [i for st, i in _op_by_stream if st < s]
        after = [i for st, i in _op_by_stream if st > s]
        if before and glyphs[j].baseline < glyphs[before[-1]].baseline:
            return before[-1]            # below the operator: a lower limit
        if after and glyphs[j].baseline > glyphs[after[0]].baseline:
            return after[0]              # above it: an upper limit
        return before[-1] if before else (after[0] if after else None)

    claimed: dict[int, list] = {}
    for i in limit_ops:
        if i in centred or getattr(glyphs[i], "limits", None):
            continue
        ox0, ox1 = glyphs[i].rect[0], glyphs[i].rect[2]
        for j in range(i - 1, -1, -1):
            if j in main_idx:
                break
            if j in placed:
                continue
            g = glyphs[j]
            if g.size >= SCRIPT_SIZE_RATIO * size:
                break
            # BOTH, not either. The stream names the owner -- which operator
            # the condition was emitted after -- and that is what x cannot
            # do when two limit operators share a row: wzlxjtu-072 sets
            # `\max \biggl( \sup_{t \leq -\eta_{\beta,j}}` with the condition
            # beginning at 163.3, left of its own `\sup` at 170.7 and inside
            # `\max`'s reach at 135.0. But the stream alone is too generous:
            # it names an owner for a glyph anywhere in the row, and trusting
            # it without a distance cost 2 whole equations and 2 stacked ones.
            # So the stream decides WHOSE, and x still decides WHETHER -- with
            # a wider window once the stream has agreed, since `t` falls 1.6pt
            # short of overlapping the operator it demonstrably belongs to.
            # 0.25 em of reach, and no more. wzlxjtu-011's fifth display is
            # `\lim_{\phi^0_0 \rightarrow -\infty} f(\phi^0_0)`, whose `\phi`
            # is the leftmost glyph of a condition wider than the `\lim` and
            # falls outside this window -- it is emitted as the orphan
            # `{}_{\phi}` while the rest of the condition is claimed. Widening
            # the window to reach it was measured at 1.0 and 2.0 em: both cost
            # a whole equation and a stacked one (53 -> 52) elsewhere. The
            # fix for that row is not a bigger window.
            # EXTENT BY CONTIGUITY once the run has started. The window is
            # how a condition is RECOGNISED; it is not how far one reaches.
            # TeX sets the condition as one horizontal list, so its glyphs
            # abut: wzlxjtu-011's `\lim_{\phi^0_0 \rightarrow -\infty}` has
            # its `\phi` at [175.1,180.1] against a window opening at 180.3 --
            # 0.2pt short -- and touching the `0` already claimed at 180.1.
            # Widening the window instead was measured at 1.0 and 2.0 em and
            # cost a whole equation each time; adjacency to what is already
            # claimed costs nothing, because it cannot wander.
            owner = _stream_owner(j)
            if owner is not None and owner != i:
                break                    # emitted by a different operator
            run = claimed.get(i)
            if run:
                nearest = glyphs[run[0]].rect[0]
                if g.rect[2] < nearest - 0.3 * size:
                    break
            elif not (g.rect[2] > ox0 - 0.25 * size and g.rect[0] < ox1):
                break
            claimed.setdefault(i, []).insert(0, j)

    # A LIMIT REACHES OVER ITS OPERATOR; an exponent that ends before one does
    # not. 0806.1585 p31 `e^{ik\varphi(y)} \det^{-\frac{1}{2}}`: the `)` ends
    # within the window and drew the whole exponent of `e` onto the `\det`. So a
    # run that stops short of the operator, and that nothing over or under the
    # operator goes on from, is given back to the base it hangs on.
    for i, js in list(claimed.items()):
        end = max(glyphs[j].rect[2] for j in js)
        if end > glyphs[i].rect[0]:
            continue
        level = glyphs[js[-1]].baseline
        if not any(abs(glyphs[j].baseline - level) <= 0.5 * size
                   and glyphs[j].size < SCRIPT_SIZE_RATIO * size
                   and glyphs[j].rect[0] - end <= 0.3 * size
                   for j in range(i + 1, len(glyphs))):
            del claimed[i]

    stolen = {j for js in claimed.values() for j in js} | placed
    out = []
    for pos, i in enumerate(main_idx):
        nxt = main_idx[pos + 1] if pos + 1 < len(main_idx) else len(glyphs)
        sup, sub = [], []
        for j in claimed.get(i, []):
            g = glyphs[j]
            (sup if g.baseline > _level(glyphs[i]) + LEVEL_TOL * size
             else sub).append(g)
        last_at = None                   # the list the previous script joined
        last_sz = None
        near_at = near_g = None          # the last second-level script
        for j in range(i + 1, nxt):
            if j in stolen:
                continue
            g = glyphs[j]
            # Only a SMALLER glyph may be a script. A full-size glyph sitting
            # off the row baseline is structure this pass does not model --
            # a fraction whose numerator escaped its rule's x-range, a stacked
            # limit, a matrix row. Calling it a script produced `+^{( -}` from
            # `+\frac{(-1)^{s}}{2}`: confident, valid, wrong.
            if (g.size >= SCRIPT_SIZE_RATIO * size and j not in bigops
                    and not (g.glyphname == "prime"
                             and g.baseline > glyphs[i].baseline + 0.05 * size)
                    # ...and so is a glyph raised over a base at that size:
                    # a DIGIT OR SIGN by 0.25 em (lib:b5bb54d3f554 p163's
                    # `\tfrac{1}{k^2}`, a 6 pt `2` 0.29 em over a 6 pt `k`),
                    # a LETTER by 0.35 em (sigma26-090 p28's (6.2), `b^T`'s
                    # `T` at 6 pt, 0.42 em up). A letter 0.29 em over a
                    # letter stays refused: the held bdac rule,
                    # test_a_full_size_raised_letter_is_still_refused
                    # ...and one LOWERED under it, by 0.2 em: 0711.0273 p6's
                    # `\\mathcal{G}_{a,N}` in a limit, all 6 pt, 0.33 em down
                    and not (glyphs[i].size <= SCRIPTSCRIPT_PT and g.size <= glyphs[i].size + 0.1
                             # ...or a roman word: `\\mathrm{ord}_v` at 5 pt reaches here as ONE node `ord` in
                             # CMR5, no maths letter (outside lib:61eb57d12999 p33,
                             # `\\varsigma_v^{(\\mathrm{ord}_v \\mathfrak{c})}`, fell to the flat fallback)
                             and (_is_a_letter(glyphs[i]) or ((glyphs[i].text or "").isascii()
                                                              and (glyphs[i].text or "").isalpha()))
                             # 0.17, not 0.2: TeX lowers it 0.2 em exactly, and outside lib:e1ccf949d3a6 p7's
                             # `T_{\\beta_n}` measured 0.19995 em -- the whole formula fell to the flat fallback,
                             # `(xn\\frown t)t\\in T\\beta n`. Level is within LEVEL_TOL, 0.12.
                             and g.baseline <= glyphs[i].baseline - 0.17 * size)
                    and not (glyphs[i].size <= SCRIPTSCRIPT_PT
                             and g.baseline >= glyphs[i].baseline
                             + (0.35 if (g.text or "").strip().isalpha() else 0.25) * size)):
                # A RAISED PRIME is a superscript at any size: at TeX's
                # smallest script size (5 pt) it cannot shrink below its
                # base -- lib:bdac87f1694c p50's `N_{i'}` sets the `i` and its
                # prime both at 5 pt.
                return None
            # T-0159 — A BIG DELIMITER'S SCRIPT BELONGS TO THE ROW, NOT TO
            # THE DELIMITER, and that is the one place this reference is not
            # the base's own baseline.
            #
            # This file says two comments above that a big delimiter "is off
            # the row baseline for the same reason a big OPERATOR is: it is
            # grown about the maths axis, not set on the line". For an
            # OPERATOR that makes its own baseline the right reference —
            # `\sum_j^n` centres its limits on its axis, so a limit below
            # that axis is a subscript however it sits against the row. A
            # DELIMITER has no limits: the exponent of `\right)` is an
            # ordinary script of the bracketed group and sits on the ROW's
            # levels.
            #
            # MEASURED on arxiv.1710.04811 page 37, line p37l23, and checked
            # against the author with the frozen labeller (drillgroup
            # eq_calibrate.py at 1ae04df):
            #
            #     parenrightbig   baseline 372.50   +9.70 from the row
            #     the `2` after   baseline 369.82   +7.02 from the row
            #
            #     against the delimiter   -2.68  -> subscript   (wrong)
            #     against the row         +7.02  -> superscript (the author's)
            #
            # The author wrote `\left(S_R^2\right)^2`; we wrote
            # `\bigl(S_{R}^{2} \bigr)_{2}`, on two objects of that page, and
            # the judge scored BOTH 0.0000 — sub and super are not identical
            # ink, so that zero is the T-0158 judge defect, not a pass.
            #
            # The inner exponents of the same line, +4.95 over an `S` at
            # +0.02, were never affected: only a script after a RAISED
            # delimiter is.
            _ref = (base_line if glyphs[i].tex.kind == "delimiter"
                    else _level(glyphs[i]))
            if g.baseline > _ref + LEVEL_TOL * size:
                sup.append(g); last_at, last_sz = sup, g.size
            elif g.baseline < _ref - LEVEL_TOL * size:
                sub.append(g); last_at, last_sz = sub, g.size
            elif (_touch := min(
                    ((abs(g.rect[0] - L[-1].rect[2]), k, L) for k, L in enumerate((sub, sup))
                     if L and g.size < L[-1].size - 0.5
                     and g.rect[0] - L[-1].rect[2] <= 0.1 * size),
                    default=None)) is not None:
                # A SECOND-LEVEL SCRIPT TOUCHING ITS SCRIPT, before the sign
                # test below: heldout2 lib:1ba511ec5a58 p133 sets
                # `\mathbf{W}_{n'}` with the prime in CMSY5 (4.98 pt) against
                # the CMMI7 `n` (6.97 pt), 0.50 pt over the `W`'s baseline:
                # displaced, it was read as the `W`'s own superscript,
                # `\mathbf{W}_{n}^{\prime}`. Smaller than the script it
                # touches, it is that script's script (as the branch below).
                # The script it TOUCHES, not the last in x: in the display
                # `\mathbf{W}_{n'}^{t}` the `t` stands over the `n` and ends
                # 1.8 pt before the prime, which starts where the `n` ends.
                last_at = _touch[2]
                last_at.append(g); last_sz = g.size
                near_at, near_g = last_at, g
            elif abs(g.baseline - _ref) >= 0.05 * size:
                # A SMALLER GLYPH THAT IS DISPLACED AT ALL is a script, and
                # which one is the SIGN of the displacement.
                #
                # `LEVEL_TOL * size` is how far a FULL-SIZE glyph may stray
                # and still be on the row. Applied to a script it is simply
                # too big: wzlxjtu-033 sets `\phi_{\bar z \ldots \bar z}` with
                # the subscript 1.5pt below a row baseline of 742.63, against
                # a tolerance of 2.49 -- so a plain subscript fell in the gap
                # and refused the display. Everything reaching here is already
                # script-size, having survived the full-size test above; the
                # only question left is up or down, and the page answers it.
                (sup if g.baseline > _ref else sub).append(g)
                last_at = sup if g.baseline > _ref else sub
                last_sz = g.size
            elif last_at is not None and last_sz and g.size < last_sz - 0.5:
                # A SECOND-LEVEL SCRIPT sits near the ROW's baseline.
                #
                # `\partial_{\phi^0}` lowers the `\phi` to 8pt and then raises
                # its `0` to 6pt -- and the raise cancels the lower, so the
                # `0` lands at 528.07 against a row baseline of 527.81. By
                # level it is neither above the row nor below it, and this
                # refused the whole display as "same baseline but excluded".
                #
                # Its SIZE says what it is. TeX shrinks at every script level
                # (12 -> 8 -> 6), so a glyph smaller than the script before it
                # belongs to that script, not to the row, and the recursion
                # into `to_tex` places it correctly one level down.
                last_at.append(g); last_sz = g.size
                near_at, near_g = last_at, g
            elif (near_at is not None
                  and abs(g.size - near_g.size) <= 0.5
                  and abs(g.baseline - near_g.baseline) < 0.05 * size):
                # ...AND SO DOES THE REST OF IT. A second-level script's own
                # run is interleaved by x with its sibling: lib:bdac87f1694c
                # p50's `\delta_{N_i g_L g g_L^{-1}, N_i}` sets `-` and `L`
                # at one x and the `1` after the `L`, so the `1` follows a
                # glyph of its own size and was refused, and the display
                # with it. It is on the level of the `-` and its size: the
                # same script.
                near_at.append(g); last_at, last_sz = near_at, g.size
            elif (last_at is not None and last_sz
                  and abs(g.size - last_sz) <= 0.5
                  and abs(g.baseline - last_at[-1].baseline) >= 0.05 * size):
                # A SCRIPT OF THE SCRIPT BEFORE IT, ONE LEVEL DOWN.
                # lib:bdac87f1694c p50 sets `\delta_{N_{i'} ...}`: inside the
                # subscript `N_{i'}` the prime is raised off its `i` back to
                # the level of the `N`, and is the `i`'s size, not smaller.
                # Level with the base and not smaller, it was refused. Off
                # the baseline of the script it follows, it is that script's
                # own script, and the recursion places it.
                last_at.append(g)
            else:
                return None              # same baseline but excluded: unclear
        # P10 — TWO SCRIPT LEVELS BESIDE ONE OPERATOR. A text-size \sum hangs
        # from its reference point, so 1805.01788 p3's `\sum_{l=1}^{m}` had
        # its `m` (upper right) and `l=1` (lower right) both below it: two
        # subscripts, refused. Relative to each other the higher is `^`.
        if (not sup and sub and glyphs[i].tex.kind == "bigop"):
            lv = sorted({round(g.baseline, 1) for g in sub})
            if len(lv) >= 2:
                gmax, kmax = max((b - a, k) for k, (a, b) in enumerate(zip(lv, lv[1:])))
                if gmax > 0.3 * glyphs[i].size:
                    cut = lv[kmax]
                    sup = [g for g in sub if round(g.baseline, 1) > cut]
                    sub = [g for g in sub if round(g.baseline, 1) <= cut]
        over, under = getattr(glyphs[i], "limits", None) or [
            [[glyphs[j] for j in r] for r in rows] for rows in centred.get(i, ((), ()))]
        for rows, side in ((over, sup), (under, sub)):
            side[:0] = [g for r in rows for g in r]      # a mark beside the operator stays behind them
        if len(over) > 1 and len(sup) == sum(map(len, over)):
            sup = _Rows(sup, over, size)
        if len(under) > 1 and len(sub) == sum(map(len, under)):
            sub = _Rows(sub, under, size)
        out.append((glyphs[i], sup, sub))

    # 735 — A LEADING SCRIPT IS NOT A REASON TO DROP THE ROW.
    #
    # This refused whenever the leftmost glyph was a script, and it was the
    # largest single cause of deferral after the band merge: 4,573 of them
    # across the 102 documents, each one taking a whole display with it.
    #
    # The row is not unreadable. LaTeX has a spelling for a script with no
    # base -- `{}^{x}` -- and this pass ALREADY emits it, three branches up,
    # for a marker group whose base belongs to the prose. What was missing is
    # that a row can begin that way and still be a row: `(\phi^0)'` whose
    # prime was carried in from another band, a continuation whose base sits
    # on the line above.
    #
    # Emitting `{}` is not a guess. It says exactly what is true -- these
    # scripts have no base HERE -- which is the distinction this file keeps:
    # a wrong `\frac` is worse than a crop, and an honest `{}` is neither.
    if main_idx and main_idx[0] != 0:
        lead_sup, lead_sub = [], []
        for _j, g in enumerate(glyphs[:main_idx[0]]):
            if _j in stolen:
                continue
            if g.size >= SCRIPT_SIZE_RATIO * size:
                return None              # a full-size leading glyph is structure
            if g.baseline > base_line + LEVEL_TOL * size:
                lead_sup.append(g)
            elif g.baseline < base_line - LEVEL_TOL * size:
                lead_sub.append(g)
            else:
                return None
        # Every leading script may have been claimed by a big operator to its
        # right, in which case there is no leading group left to emit -- and
        # an empty one crashes the caller on `(sup or sub)[0]`.
        if lead_sup or lead_sub:
            return [(None, lead_sup, lead_sub)] + out
        return out
    return out


# Computer Modern builds `\mapsto` from TWO glyphs: the bar (`mapsto`) and an
# arrow (`arrowright`). Projected separately they read `\mapsto \rightarrow`,
# which is one arrow too many.
_TWO_GLYPH = {("mapsto", "arrowright"): r"\mapsto",
              ("mapsto", "arrowdblright"): r"\Mapsto"}
#: the long arrows, whose parts overlap by 3mu (`\joinrel`): 2608.09819 p18's `\longrightarrow` was `-\!\rightarrow`
_LONG_ARROW = {("minus", "arrowright"): r"\longrightarrow", ("arrowleft", "minus"): r"\longleftarrow",
               ("arrowleft", "arrowright"): r"\longleftrightarrow", ("equal", "arrowdblright"): r"\Longrightarrow",
               ("arrowhookleft", "arrowright"): r"\hookrightarrow", ("arrowleft", "arrowhookright"): r"\hookleftarrow",
               ("arrowdblleft", "equal"): r"\Longleftarrow", ("arrowdblleft", "arrowdblright"): r"\Longleftrightarrow"}

# `negationslash` is a ZERO-WIDTH overlay: TeX draws it across the relation it
# negates, so the pair is one symbol. Its box says nothing about which side the
# relation is on -- measured, it appears immediately before an `equal` in some
# places and immediately after one in others -- so both orders are accepted and
# the neighbour it TOUCHES is the one it belongs to.
_NEGATED = {
    "equal": r"\neq", "element": r"\notin", "similar": r"\nsim",
    "equivalence": r"\not\equiv", "propersubset": r"\not\subset",
    "propersuperset": r"\not\supset", "reflexsubset": r"\nsubseteq",
    "lessequal": r"\nleq", "greaterequal": r"\ngeq",
    "bar": r"\nmid", "arrowright": r"\nrightarrow",
}


#: what a fraction part's LaTeX starts with: TeX sets \\nulldelimiterspace either side of it
_FRACTION_HEADS = (r"\frac", r"\tfrac", r"\dfrac", r"\cfrac", r"\binom", r"\tbinom", r"\dbinom", r"\genfrac")


#: how deep inside a sub- or superscript the current to_tex call is. TeX drops its medium and thick
#: spaces in script style; a radicand, a numerator or a matrix cell keeps them, so `depth` cannot say it.
_SCRIPT_DEPTH = [0]


def _script_tex(glyphs, rules, depth):
    """to_tex for a sub- or superscript: in script style"""
    if isinstance(glyphs, _Rows):
        # `\\atop` sets its rows a size smaller than the limit, `\\substack` does not
        parts = [_script_tex(r, rules, depth) for r in glyphs.rows]
        if any(p is None for p in parts):
            return None
        small = len(parts) == 2 and _SCRIPT_DEPTH[0] == 0 and max(g.size for g in glyphs) <= 0.6 * glyphs.size
        return rf"{parts[0]}\atop {parts[1]}" if small else r"\substack{%s}" % r" \\ ".join(parts)
    _SCRIPT_DEPTH[0] += 1
    try:
        return to_tex(glyphs, rules, depth)
    finally:
        _SCRIPT_DEPTH[0] -= 1


def _script_runs(sup, sub) -> "list | None":
    r"""The script groups of one base left to right, when they stand ONE AFTER THE OTHER: `h_{b}{}^{\mu}`,
    a tensor's index order. None when they are stacked, as `x_{i}^{2}` is: there both start at the base."""
    marks = sorted([(g.rect[0], 1, g) for g in sup] + [(g.rect[0], 0, g) for g in sub],
                   key=lambda m: m[:2])
    runs: list = []
    for _x, up, g in marks:
        if runs and runs[-1][0] == up:
            runs[-1][1].append(g)
        else:
            runs.append((up, [g]))
    for (_u, a), (_v, b) in zip(runs, runs[1:]):
        if min(g.rect[0] for g in b) < max(g.rect[2] for g in a) - 0.1:
            return None
    return runs


def _nested_sup(sup, base) -> "tuple | None":
    r"""`{T^{\ast}}^{a}`: a superscript set on a base that already has one stands a little higher than it.
    (inner, outer), or None. 1510.06699 p12 (42): `\ast` 4.08 pt up, the `a` after it 4.92 pt, both 7 pt.
    A script of the script stands a full script's raise higher, and is smaller where the font has it."""
    gs = sorted((g for g in sup if (g.text or "").strip()), key=lambda g: g.rect[0])
    if len(gs) < 2 or max(g.size for g in gs) - min(g.size for g in gs) > 0.5:
        return None
    low = gs[0].baseline
    k = next((i for i, g in enumerate(gs) if abs(g.baseline - low) > 0.05), None)
    if k is None or any(abs(g.baseline - gs[k].baseline) > 0.05 for g in gs[k:]):
        return None
    if not 0.05 * base.size <= gs[k].baseline - low <= 0.12 * base.size:
        return None
    return gs[:k], gs[k:]


def _hang_scripts(part: str, base, sup, sub, depth: int) -> "str | None":
    """`part` with its scripts; None when one of them cannot be read."""
    runs = None
    if sup and sub and base is not None and base.tex.kind != "bigop" and not texmap.may_take_limits(
            base.tex.latex, base.glyphname):
        runs = _script_runs(sup, sub)
    for k, (up, gs) in enumerate(runs or [(0, sub), (1, sup)]):
        if not gs:
            continue
        if runs and k:
            part += "{}"
        nested = _nested_sup(gs, base) if up and base is not None else None
        if nested:
            inner, gs = nested
            s = _script_tex(inner, [], depth + 1)
            if s is None:
                return None
            part = f"{{{part}^{{{s}}}}}"
        s = _script_tex(gs, [], depth + 1)
        if s is None:
            return None
        part += f"{'^' if up else '_'}{{{s}}}"
    return part


def _merge_negations(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    """Fuse a negation slash with the relation it strikes through.

    Decided in one pass and built in a second. Building as it went emitted the
    relation twice whenever the slash's partner was the PRECEDING glyph: that
    glyph had already been appended, giving `= \\neq`.
    """
    replace: dict[int, str] = {}
    drop: set[int] = set()
    for i, g in enumerate(glyphs):
        # ...OR AN ORDINARY SLASH STRUCK THROUGH THE RELATION: held-out
        # ws2526ueb00 p2 overstrikes `\in` with CMMI12's `slash`, drawn wholly
        # inside the `\in`'s box, and it came out `\in\!/`. A division slash
        # stands beside its neighbour, never inside it.
        _struck = (g.glyphname == "slash" and g.rect[2] > g.rect[0])
        if (g.tex.kind != "overlay" and not _struck) or i in drop:
            continue
        for j in (i + 1, i - 1):        # `\not` precedes, so look right first
            if not 0 <= j < len(glyphs) or j in drop or j in replace:
                continue
            n = glyphs[j]
            latex = _NEGATED.get(n.glyphname or "")
            if not latex:
                continue
            if _struck:
                inside = min(g.rect[2], n.rect[2]) - max(g.rect[0], n.rect[0])
                if inside < 0.6 * (g.rect[2] - g.rect[0]):
                    continue
            gap = max(g.rect[0], n.rect[0]) - min(g.rect[2], n.rect[2])
            if gap <= 0.35 * max(g.size, n.size):
                replace[j] = latex
                drop.add(i)
                break

    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in drop:
            continue                     # the slash itself is consumed
        if i in replace:
            out.append(GlyphNode(
                id=g.id, page=g.page, rect=g.rect, text=g.text, cid=-1,
                glyphname=g.glyphname, fontname=g.fontname, family=g.family,
                size=g.size, tex=TexToken(replace[i], "atom", None, "corpus"),
                matrix=g.matrix, upright=g.upright, stream=g.stream))
            continue
        out.append(g)
    return out


def _merge_mapsto(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    """Collapse the glyph PAIRS that TeX uses to build one symbol."""
    out: list[GlyphNode] = []
    i = 0
    while i < len(glyphs):
        if i + 1 < len(glyphs):
            key = (glyphs[i].glyphname, glyphs[i + 1].glyphname)
            latex = _TWO_GLYPH.get(key)
            # the same size, not the same float: lib:2fc194213cbc p3's hook was 8.966399999999908 beside the
            # arrow's 8.966400000000021, and the pair went out as U+FFFD and `\rightarrow`
            if (key in _LONG_ARROW and abs(glyphs[i].size - glyphs[i + 1].size) <= 0.01 * glyphs[i].size
                    and abs(glyphs[i].baseline - glyphs[i + 1].baseline) < 0.02 * glyphs[i].size
                    and -0.25 * glyphs[i].size < glyphs[i + 1].rect[0] - glyphs[i].rect[2] < -0.1 * glyphs[i].size):
                latex = _LONG_ARROW[key]
            if latex and (glyphs[i + 1].rect[0] - glyphs[i].rect[2]
                          < 0.6 * glyphs[i].size):
                a, b = glyphs[i], glyphs[i + 1]
                out.append(GlyphNode(
                    id=a.id, page=a.page,
                    rect=(a.rect[0], min(a.rect[1], b.rect[1]),
                          b.rect[2], max(a.rect[3], b.rect[3])),
                    text=a.text + b.text, cid=-1, glyphname=key[0],
                    fontname=a.fontname, family=a.family, size=a.size,
                    tex=TexToken(latex, "atom", None, "corpus"),
                    matrix=a.matrix, upright=a.upright,
                    stream=min((x.stream for x in (a, b) if x.stream >= 0),
                               default=-1)))
                i += 2
                continue
        out.append(glyphs[i])
        i += 1
    return out


#: accents that stretch over several glyphs; every other accent covers one
_WIDE_ACCENT = re.compile(r"\\(?:wide|over|under)")


#: a bold alphabet around one letter, as `to_tex` writes a bold base
_BOLD_ALPHABET = re.compile(r"(\\mathbf|\\boldsymbol)\{(\\?[A-Za-z]+)\}")
#: the accents that take the current maths family (class 7): set inside a bold alphabet, they are bold
_FAMILY_ACCENTS = frozenset({r"\hat", r"\tilde", r"\bar", r"\vec", r"\dot", r"\ddot", r"\check",
                             r"\breve", r"\acute", r"\grave", r"\mathring"})


def _merge_accents(glyphs: list[GlyphNode],
                   depth: int = 0) -> list[GlyphNode]:
    """Wrap the glyphs an accent sits over.

    A wide accent is a SEPARATE glyph drawn above its base: `\\widehat{\\otimes}`
    is cmex10's `hatwide` over cmsy10's `circlemultiply`. Projected side by
    side it yields `\\widehat \\otimes`, which is not valid LaTeX -- `\\widehat`
    takes an argument -- and because the accent sits on its own raised
    baseline the span defers instead.

    The base is whatever the accent SPANS horizontally. An accent may also
    carry zero advance width, in which case its box says nothing about extent,
    so the nearest glyph below it is taken instead.
    """
    accents = [i for i, g in enumerate(glyphs) if g.tex.kind == "accent"
               and g.tex.latex]
    if not accents:
        return glyphs

    consumed: set[int] = set()
    wrapped: dict[int, tuple[str, list[int]]] = {}
    for i in accents:
        a = glyphs[i]
        width = a.rect[2] - a.rect[0]
        under = []
        for j, g in enumerate(glyphs):
            if j == i or j in consumed or g.tex.kind == "accent":
                continue
            # A CMEX accent carries its raise INSIDE the glyph, so its origin
            # sits on the text baseline -- exactly level with the letter it
            # covers. Measured: `tildewide` and its `gamma` both at 675.7.
            # Requiring the base to be strictly lower found nothing, and every
            # `\widetilde{\gamma}` deferred. Only a base clearly ABOVE the
            # accent is excluded.
            if g.baseline > a.baseline + 0.3 * a.size:
                continue
            # 774 -- A SUBSCRIPT IS NOT UNDER THE ACCENT.
            #
            # The base is whatever the accent spans horizontally, tested by
            # CENTRE-IN-RANGE, and a subscript's centre falls in that range
            # too. Page 673 of Obertelli & Sagawa sets the beta-equilibrium
            # reaction `n + e^+ \rightleftharpoons p + \bar{\nu}_e`:
            #
            #     nu      [243.98, 248.90]  10.0pt   centre 246.44
            #     macron  [246.65, 249.96]  10.0pt   window [245.15, 251.46]
            #     e       [248.90, 252.00]   7.0pt   centre 250.45  <- swept in
            #
            # and it came out `\bar{\nu_{e}}` -- the bar drawn over the
            # subscript as well, which is a different symbol. MathPix reads
            # the same snippet `\bar{\nu}_e`, and the page agrees with
            # MathPix.
            #
            # TeX SCALES AN ACCENT TO ITS BASE, so a base is never materially
            # smaller than the accent over it; 7.0 against 10.0 is a script.
            # The baseline says the same thing -- the `e` sits 1.49pt low
            # where a base is exactly level (the CMEX note above) -- but the
            # size has the clearer margin, 0.70 against a 0.92 threshold, and
            # it is scale-free: an accent inside an exponent is set small
            # along with everything it covers.
            if g.size < SCRIPT_SIZE_RATIO * a.size:
                continue
            if width > 0.1 * a.size:
                cx = 0.5 * (g.rect[0] + g.rect[2])
                # A BASE TOUCHES ITS ACCENT. The window's 0.15 em margins let
                # a glyph whose centre sits just outside the accent in; on
                # lib:58cb38b964dd p265 `|\widehat{v}_1|` the bar [467.44,
                # 470.21] ends before the hat [470.31, 475.84] begins, yet
                # its centre 468.825 lies 0.01 inside the margin, and it came
                # out `\widehat{|v}_1|`. A glyph with no horizontal overlap
                # with the accent is beside it, not under it.
                if g.rect[2] <= a.rect[0] or g.rect[0] >= a.rect[2]:
                    continue
                if a.rect[0] - 0.15 * a.size <= cx <= a.rect[2] + 0.15 * a.size:
                    under.append(j)
            else:
                # zero-width accent: it marks a position, not an extent
                if abs(g.rect[0] - a.rect[0]) <= 0.6 * a.size:
                    under.append(j)
                    break
        if not under:
            continue
        # A NARROW ACCENT COVERS WHAT IT IS OVER, not what it touches: `\vec`,
        # `\tilde`, `\bar` keep a glyph only if they overlap at least half
        # of its width. aflb472m968 p3's arrow overlapped the `)` of `(t)`
        # by 1.5 of its 3.8 pt and read `(t\vec{)i}`; a macron drawn over
        # `xy` overlaps both whole and still reads `\bar{xy}`.
        if len(under) > 1 and not _WIDE_ACCENT.match(a.tex.latex or ""):
            kept = [j for j in under
                    if (min(glyphs[j].rect[2], a.rect[2]) - max(glyphs[j].rect[0], a.rect[0]))
                    >= 0.5 * max(glyphs[j].rect[2] - glyphs[j].rect[0], 1e-6)]
            under = kept or under
        consumed.update(under)
        consumed.add(i)
        wrapped[min(under)] = (a.tex.latex, sorted(under), a)

    if not wrapped:
        return glyphs

    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in wrapped:
            cmd, idxs, acc = wrapped[i]
            # ordinary recursion: the accent itself is already consumed,
            # so this cannot re-enter on the same glyph
            inner = to_tex([glyphs[k] for k in idxs], [], depth + 1)
            if inner is None:
                return glyphs              # cannot build it: let the span defer
            tex = rf"{cmd}{{{inner}}}"
            # A BOLD ACCENT OVER A BOLD LETTER IS INSIDE THE ALPHABET: `\hat` is a variable-family accent, so
            # `\mathbf{\hat{n}}` takes it from the bold font and `\hat{\mathbf{n}}` from the roman one (pdflatex,
            # mathptmx: NimbusRomNo9L-Medi against -Regu). Held-out lib:55414ef637fe p63 prints Times-Bold hats over
            # its bold `n`; we wrote the roman hat. Not the CMEX wide accents, which keep their family.
            m = _BOLD_ALPHABET.fullmatch(inner)
            if m and cmd in _FAMILY_ACCENTS and texmap.is_bold(acc.fontname or ""):
                tex = rf"{m.group(1)}{{{cmd}{{{m.group(2)}}}}}"
            base = glyphs[idxs[0]]
            rect = (min(glyphs[k].rect[0] for k in idxs),
                    min(glyphs[k].rect[1] for k in idxs),
                    max(glyphs[k].rect[2] for k in idxs),
                    max(glyphs[k].rect[3] for k in idxs))
            out.append(GlyphNode(
                id=base.id, page=base.page, rect=rect, text=base.text,
                cid=-1, glyphname=base.glyphname, fontname=base.fontname,
                family=base.family, size=base.size,
                tex=TexToken(tex, "atom", None, "corpus"),
                matrix=base.matrix, upright=base.upright,
                stream=min((glyphs[k].stream for k in idxs
                            if glyphs[k].stream >= 0), default=-1)))
            continue
        if i in consumed:
            continue
        out.append(g)
    return out


#: A small capital is set at about 0.7-0.85 of its word's capital, on the SAME
#: baseline. Measured on 0864 p4: 7.17 pt after an 8.97 pt capital, 0.80.
SMALL_CAPS_RATIO = (0.6, 0.9)


def _merge_small_caps(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    r"""A capital followed by SMALLER capitals on its own baseline, in the same
    face, is one small-capital word: `\textsc{Opus}`. (B2; see the commit.)"""
    from pdfreader.project_mmd import _is_bold
    from pdfreader.texmap import is_italic, latin_capital

    def cap(g: GlyphNode) -> bool:
        return (g.family not in MATH_FAMILIES and not is_italic(g.fontname)
                and latin_capital(g.text))

    def face(g: GlyphNode) -> str:
        return (g.fontname or "").split("+")[-1]

    lo, hi = SMALL_CAPS_RATIO
    out: list[GlyphNode] = []
    i = 0
    while i < len(glyphs):
        g = glyphs[i]
        if not cap(g):
            out.append(g)
            i += 1
            continue
        run: list[GlyphNode] = []
        j = i + 1
        while j < len(glyphs):
            n = glyphs[j]
            last = run[-1] if run else g
            if (not cap(n) or face(n) != face(g)
                    or not (lo * g.size <= n.size <= hi * g.size)
                    or (run and abs(n.size - run[0].size) > 0.05 * run[0].size)
                    or abs(n.baseline - g.baseline) > 0.05 * g.size
                    or n.rect[0] - last.rect[2] > 0.28 * g.size):
                break
            run.append(n)
            j += 1
        if not run:
            out.append(g)
            i += 1
            continue
        word = g.text + "".join(x.text.lower() for x in run)
        body = rf"\textsc{{{word}}}"
        if _is_bold(g.fontname):
            body = rf"\textbf{{{body}}}"
        members = [g] + run
        rect = (g.rect[0], min(x.rect[1] for x in members),
                run[-1].rect[2], max(x.rect[3] for x in members))
        out.append(GlyphNode(
            id=g.id, page=g.page, rect=rect, text=g.text + "".join(x.text for x in run),
            cid=-1, glyphname=None, fontname=g.fontname, family=g.family,
            size=g.size, tex=TexToken(rf"\text{{{body}}}", "atom", "amsmath", "corpus"),
            matrix=g.matrix, upright=True,
            stream=min((x.stream for x in members if x.stream >= 0), default=-1)))
        i = j
        # ITS SCRIPT, IN THE PAGE'S TEXT FONT, IS TEXT. inkdrill-80 counted the
        # judge's findings for this word: OPUS matched the page exactly and the
        # +27 were exactly the subscripts `spc` and `mon`, which the print sets
        # in its TEXT face and `\mathrm{...}` sets in Computer Modern (a
        # `\usepackage{times}` reading leaves maths in CM). The run must follow
        # the word directly, be upright text letters smaller than its capital,
        # and sit off the word's baseline — the shape of a script and nothing
        # else; `_attach_scripts` still decides that it is one.
        k = i
        script: list[GlyphNode] = []
        while k < len(glyphs):
            n = glyphs[k]
            prev = script[-1] if script else run[-1]
            if (n.family not in ("text", "text-cm") or is_italic(n.fontname)
                    or len(n.text) != 1 or not n.text.isascii()
                    or not n.text.isalpha()
                    or n.size >= SCRIPT_SIZE_RATIO * g.size
                    or abs(n.baseline - g.baseline) < 0.05 * g.size
                    or (script and abs(n.baseline - script[0].baseline) > 0.05 * g.size)
                    or n.rect[0] - prev.rect[2] > 0.28 * g.size):
                break
            script.append(n)
            k += 1
        if script:
            txt = "".join(x.text for x in script)
            cmd = "textbf" if _is_bold(script[0].fontname) else "text"
            srect = (script[0].rect[0], min(x.rect[1] for x in script),
                     script[-1].rect[2], max(x.rect[3] for x in script))
            out.append(GlyphNode(
                id=script[0].id, page=script[0].page, rect=srect, text=txt,
                cid=-1, glyphname=None, fontname=script[0].fontname,
                family=script[0].family, size=script[0].size,
                tex=TexToken(rf"\{cmd}{{{txt}}}", "atom", "amsmath", "corpus"),
                matrix=script[0].matrix, upright=True,
                stream=min((x.stream for x in script if x.stream >= 0), default=-1)))
            i = k
    return out


#: the font of the running text of the document being written, as `project_mmd.profile` measures it ("" = not known)
_RUNNING_TEXT = [""]


def reads(pages) -> None:
    """`pages` are written next: a letter of their maths is compared with THEIR running text"""
    from pdfreader.project_mmd import profile
    _RUNNING_TEXT[0] = profile(pages).body_font


def _in_running_text(g: GlyphNode) -> bool:
    return bool(_RUNNING_TEXT[0]) and (g.fontname or "").split("+")[-1] == _RUNNING_TEXT[0]


# the names LaTeX itself defines as commands (amsopn.sty's `\DeclareMathOperator` list, as texmap holds it)
_OPERATOR_COMMANDS = frozenset(n for n in __import__("pdfreader.texmap", fromlist=["OPERATOR_NAMES"]).OPERATOR_NAMES
                               if n.isalpha() and n.isascii() and not n.startswith("var"))


def _word_tex(name: str, g: GlyphNode) -> str:
    r"""An upright word inside maths, in the face the page set it in (`g` is one of its letters).

    IN THE PAGE'S OWN TEXT FACE. `\mathrm` and `\mathbf` set Computer Modern
    whatever the document's text font is; a run the page set in a non-CM text
    face (0864 p4's `\bar{f}_{spc}`, Times) is `\text`, which takes the
    document's face. Every `\mathrm{spc}` on that page was flagged on ink,
    every `\text{spc}` beside it was not (B12).

    TYPEWRITER is `\mathtt` in Computer Modern's own (arxiv.1701.07696 p25's
    `smd`, CMTT10) and `\texttt` in another (arxiv.2302.07348 p13's `nneg`,
    NimbusMonL). Computer Modern's SANS is `\mathsf`: held-out
    lib:26f20cb8f3e8 p38's `\mathrm{Fun}(\mathcal{C}, \text{Sets})` is CMSS12
    on the page and was set in roman. A run in another sans (a conference paper, p1's
    Helvetica author names) keeps `\text`, the document's own face; `\mathsf`
    there set CM Sans and was further from the page (.0310 -> .0360).
    """
    from pdfreader.project_mmd import _is_bold
    from pdfreader.texmap import family_of, is_monospace

    font = (g.fontname or "").rsplit("+", 1)[-1]
    bold, own = _is_bold(g.fontname), g.family == "text" and family_of(font) == "text"
    if is_monospace(font) and not bold:
        return (r"\mathtt{%s}" if re.match(r"CMTT|LMMono|SFTT", font) else r"\texttt{%s}") % name
    if not bold and is_sans_serif(g.fontname or "") and re.search(r"cmss|lmsans|sfss|sfsx", font.lower()):
        return r"\mathsf{%s}" % name
    if own:
        return (r"\text{\textbf{%s}}" if bold else r"\text{%s}") % name
    return (r"\mathbf{%s}" if bold else r"\mathrm{%s}") % name


def _merge_function_names(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    r"""A spelled-out function name is one word in its own face.

    1805.01788 p3's equation (1) opens `unfairness(\rho^1, ..., \rho^m)`, the
    word set in the TEXT italic (LinLibertineTI) flush against its `(`. Read
    letter by letter it was ten maths variables, `unfairness`, with maths
    italic spacing between them. Four or more letters of one text face, with
    no gap between them, standing directly before a `(`, are one
    `\mathit{...}` (`\mathrm{...}` when upright): the face the page used.
    """
    from pdfreader.texmap import is_italic

    def letter(g: GlyphNode) -> bool:
        return (g.family in ("text", "text-cm") and len(g.text) == 1
                and g.text.isascii() and g.text.isalpha())

    out: list[GlyphNode] = []
    i = 0
    while i < len(glyphs):
        j = i
        while (j + 1 < len(glyphs) and letter(glyphs[i]) and letter(glyphs[j + 1])
               and glyphs[j + 1].fontname == glyphs[i].fontname
               # a word's letters share a BASELINE: a fraction's numerator
               # and denominator interleave in x (ldow p6's `T\mathit{oTko}`)
               and abs(glyphs[j + 1].baseline - glyphs[i].baseline) <= 0.1 * glyphs[i].size
               and glyphs[j + 1].rect[0] - glyphs[j].rect[2]
               < 0.12 * glyphs[i].size):
            j += 1
        nxt = glyphs[j + 1] if j + 1 < len(glyphs) else None
        # ...AND ON A CM PAGE TWO LETTERS ARE ENOUGH: CM sets maths letters
        # in CMMI, so letters of its TEXT italic inside maths are a word, not
        # variables. ldow2014_paper_03 p6's `Cat (E_{i,j})`, `Tok (E_{i,j})`
        # in CMTI read as maths letters (judge: page text italic, ours maths
        # italic, 36 style findings).
        cm_word = (letter(glyphs[i]) and glyphs[i].family == "text-cm"
                   and is_italic(glyphs[i].fontname) and j - i + 1 >= 2)
        if (letter(glyphs[i]) and nxt is not None and nxt.text == "("
                and ((j - i + 1 >= 4
                      and nxt.rect[0] - glyphs[j].rect[2] < 0.12 * glyphs[i].size)
                     or (cm_word
                         and nxt.rect[0] - glyphs[j].rect[2] < 0.4 * glyphs[i].size))):
            run = glyphs[i:j + 1]
            word = "".join(g.text for g in run)
            g = run[0]
            # `\text` only in the running text's own font
            tex = rf"\mathit{{{word}}}" if is_italic(g.fontname) else _word_tex(word, g)
            if tex.startswith(r"\text{") and not _in_running_text(g):
                tex = rf"\mathrm{{{word}}}"
            out.append(GlyphNode(
                id=g.id, page=g.page,
                rect=(g.rect[0], min(x.rect[1] for x in run),
                      run[-1].rect[2], max(x.rect[3] for x in run)),
                text=word, cid=-1, glyphname=None, fontname=g.fontname,
                family=g.family, size=g.size,
                tex=TexToken(tex, "atom", None, "corpus"),
                matrix=g.matrix, upright=True,
                stream=min((x.stream for x in run if x.stream >= 0), default=-1)))
            i = j + 1
            continue
        out.append(glyphs[i])
        i += 1
    return out


def _merge_operator_runs(glyphs: list[GlyphNode]) -> list[GlyphNode]:
    """Collapse runs of upright letters into one operator token.

    `Spin`, `Cl`, `Tr`, `det` are set in an UPRIGHT text face inside
    mathematics. Emitted letter by letter they become `S p i n`, which is a
    product of four variables, not an operator name. LaTeX writes them
    `\\mathbf{Spin}` or `\\mathrm{Cl}`, and the face says which: bold for a
    group name, roman for an operator.

    Italic letters are NOT merged: those are variables, and each can carry its
    own script.
    """
    from pdfreader.project_mmd import _is_bold
    from pdfreader.texmap import family_of, is_italic

    def upright(g: GlyphNode) -> bool:
        if g.family in MATH_FAMILIES:
            return False
        if is_italic(g.fontname):
            return False
        # ...or a LIGATURE of them: 2103.01507's `\mathrm{mfib}` has one glyph
        # for its `fi`, and was read `\mathrm{m}fi\mathrm{b}`, the `fi` italic
        return g.text.isalpha() and g.text.isascii() and (
            len(g.text) == 1 or g.text in ("ff", "fi", "fl", "ffi", "ffl"))

    # A RUN FOLLOWS ITS OWN BASELINE. Each glyph's successor is the next glyph in x on its baseline, past the
    # glyphs of other rows: 2507.21892 p6 stacks `tokens` over `tokens` letter for letter, and walking the row
    # in x order (with up to three glyphs set aside) cut them `toke`+`ns` and `tok`+`ens`.
    def _next_on_line(i: int):
        g = glyphs[i]
        for k in range(i + 1, min(len(glyphs), i + 16)):
            o = glyphs[k]
            if abs(o.baseline - g.baseline) <= 0.05 * g.size:
                return k
            if o.rect[0] - g.rect[2] > 0.28 * g.size:
                return None
            # ...but never past a SMALLER glyph within the row (a script of it): the raised small `A` of the LaTeX
            # logo sits between `L` and `T`, and passing it read `LT^{A}`. A larger glyph (the arrow under `onto`)
            # or one a whole row away (the other `tokens`) is passed.
            if (o.size < 0.9 * g.size
                    and not (o.baseline - g.baseline >= 0.7 * g.size or g.baseline - o.baseline >= 0.7 * o.size)):
                return None
        return None

    taken: set = set()
    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in taken:
            continue
        if not upright(g):
            out.append(g)
            continue
        idx = [i]
        k = _next_on_line(i)
        while k is not None and k not in taken:
            n = glyphs[k]
            if (not upright(n) or n.fontname != g.fontname
                    or abs(n.size - g.size) > 0.05 * g.size
                    or n.rect[0] - glyphs[idx[-1]].rect[2] > 0.28 * g.size):
                break
            idx.append(k)
            k = _next_on_line(k)
        run = [glyphs[x] for x in idx]
        if len(run) < 2:
            if (_in_running_text(g) and g.family == "text" and len(g.text) == 1 and g.tex.latex is None and not _is_bold(g.fontname)
                    and any(x.size * SCRIPT_SIZE_RATIO >= g.size for x in glyphs)):
                g = replace(g, tex=TexToken(_word_tex(g.text, g), "atom", None, "corpus"))
            out.append(g)
            continue
        taken.update(idx)
        name = "".join(x.text for x in run)
        tex = _word_tex(name, g)
        # AN OPERATOR NAME IS ITS COMMAND: lib:2ffb2566c9f4 p78's matrices are Word's, their `cos` and `sin` in
        # Times-Roman, and `\text{cos}\varsigma` set no thin space before its argument. `\cos` does, in the
        # page's maths roman (a non-bold, upright, non-typewriter word only; `\operatorname` names stay words).
        if (name in _OPERATOR_COMMANDS and not _is_bold(g.fontname) and tex.startswith((r"\text{", r"\mathrm{"))):
            tex = "\\" + name
        rect = (run[0].rect[0], min(x.rect[1] for x in run),
                run[-1].rect[2], max(x.rect[3] for x in run))
        out.append(GlyphNode(
            id=run[0].id, page=run[0].page, rect=rect, text=name,
            cid=-1, glyphname=None, fontname=g.fontname, family=g.family,
            size=g.size, tex=TexToken(tex, "atom", None, "corpus"),
            matrix=run[0].matrix, upright=True,
            stream=min((x.stream for x in run if x.stream >= 0), default=-1)))
    return out


import os


def _merge_radicals(glyphs: list[GlyphNode], rules: list[RuleNode], depth: int):
    r"""Build `\sqrt{...}` where the radicand is itself a fraction.

    `_merge_overlines` handles the plain root: a radical sign with a VINCULUM
    over its argument, the vinculum being an `overline` rule starting at the
    sign's right edge. That covers `\sqrt{\gamma}` and it covered 8 of the 70
    roots this corpus contains.

    The other 62 are `\sqrt{a \over b}`, and they have NO vinculum to find.
    Measured on wzlxjtu-025, which sets `x_* = \sqrt{9+2\mu^2 \over 2(8-N_f)}`:
    page 1 carries nine rule objects in total and exactly one anywhere near
    the radical --

        radicalBigg  x=[435.9,447.9]  y=[368.1,380.1]
        LTLine       x=[447.9,500.5]  y=375.52          role "fraction"

    -- which is the radicand's own FRACTION BAR, at mid height, with glyphs
    above and below it. The producer draws no separate vinculum at all.

    The bar is still decisive about EXTENT: TeX sizes it to the radicand, and
    it begins exactly at the sign's right edge, 447.9 to 447.9. So the
    radicand is what lies within the bar's x-range at the sign's height --
    and the bar is handed DOWN to the recursive call rather than consumed,
    so the fraction inside the root is still built by the machinery that
    already builds fractions.

    Without this the radical stayed unpaired, `to_tex` refused the span, and
    the reading stopped dead at `x_{\ast} =`.
    """
    if not rules:
        return glyphs, set()
    size = max((g.size for g in glyphs), default=10.0)
    used: set[int] = set()
    consumed: set[int] = set()
    built: dict[int, tuple[str, RuleNode, list[int]]] = {}
    for i, g in enumerate(glyphs):
        if i in consumed or not (g.glyphname or "").startswith("radical"):
            continue
        # A root that DRAWS its vinculum is `_merge_overlines`'s, which hands the fraction under the bar down to the
        # radicand. Paired here with that fraction's bar instead, the vinculum was left over and the span refused:
        # arxiv.2605.12061 p27's `\sqrt{\frac{d_{full}}{n_G}}`, a vinculum at 556.4 from the sign's edge at 242.7.
        if any(q.role == "overline" and abs(q.rect[0] - g.rect[2]) <= 0.6 * size
               and g.rect[1] - size <= 0.5 * (q.rect[1] + q.rect[3]) <= g.rect[3] + size for q in rules):
            continue
        for ri, r in enumerate(rules):
            if r.role != "fraction" or ri in used:
                continue
            mid = 0.5 * (r.rect[1] + r.rect[3])
            if abs(r.rect[0] - g.rect[2]) > 0.6 * size:
                continue
            # Measured against the sign's BASELINE, not its box. An
            # extensible radical's bbox is its hook only: `radicalBigg` on
            # wzlxjtu-025 reports y=[368.1,380.1], twelve points, while the
            # display fraction it covers has its bar at 357.13 -- eleven
            # points BELOW the box supposed to contain it. Testing
            # containment rejected every root of this shape.
            if abs(mid - g.baseline) > 2.0 * size:
                continue
            # The radicand is what the BAR spans, at the bar's own height:
            # both halves of the fraction. Taking the window around the sign
            # instead missed the denominator entirely.
            inner = [j for j, h in enumerate(glyphs)
                     if j != i and j not in consumed
                     and r.rect[0] - 1 <= 0.5 * (h.rect[0] + h.rect[2])
                     <= r.rect[2] + 1
                     and abs(h.baseline - mid) <= 2.5 * size]
            if not inner:
                continue
            consumed.add(i)
            consumed.update(inner)
            used.add(ri)
            built[min([i] + inner)] = (i, r, sorted(inner))
            break
    if not built:
        return glyphs, set()
    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in built:
            si, r, idxs = built[i]
            body = to_tex([glyphs[k] for k in idxs], [r], depth + 1)
            if body is None:
                return glyphs, set()
            # The SIGN is what the root sits on -- its size and its baseline.
            # Built from the first radicand glyph instead, the atom inherited
            # a numerator's 8pt and a numerator's baseline, so `_attach_scripts`
            # read the whole root as a script of whatever followed it and the
            # span refused: `\sqrt{\frac{9+2\mu^2}{2(8-N_f)}}` assembled
            # correctly and was thrown away one pass later.
            base = glyphs[si]
            # the root's box is the SIGN's and the radicand's: from the radicand alone, the gap before
            # the root counted the sign as space (state 161: `=\\quad\\sqrt`)
            whole = idxs + [si]
            out.append(GlyphNode(
                id=base.id, page=base.page,
                rect=(min(glyphs[k].rect[0] for k in whole),
                      min(glyphs[k].rect[1] for k in whole),
                      max(glyphs[k].rect[2] for k in whole),
                      max(glyphs[k].rect[3] for k in whole)),
                text=base.text, cid=-1, glyphname=base.glyphname,
                fontname=base.fontname, family=base.family, size=base.size,
                tex=TexToken(rf"\sqrt{{{body}}}", "atom", None, "corpus"),
                matrix=base.matrix, upright=base.upright,
                stream=min((glyphs[k].stream for k in idxs
                            if glyphs[k].stream >= 0), default=-1)))
            continue
        if i in consumed:
            continue
        out.append(g)
    return out, {id(rules[u]) for u in used}


def _merge_overlines(glyphs: list[GlyphNode],
                     rules: list[RuleNode], depth: int):
    """Wrap the glyphs a bar sits over, and report which bars were used.

    `\\bar{x}` and `\\overline{A}` are a rule with glyphs BELOW it and nothing
    above. The conjugate in a Cayley-algebra text is written that way
    throughout, and ignoring the rule turned every `\\bar{x}` into a plain `x`
    -- the bar vanished with no trace that anything had been dropped.
    """
    bars = [r for r in rules if r.role == "overline"]
    if not bars:
        return glyphs, set()

    used: set[int] = set()
    consumed: set[int] = set()
    wrapped: dict[int, tuple[str, list[int], int]] = {}
    # THE RULES UNDER A BAR GO DOWN WITH ITS GLYPHS. The body was built with
    # no rules at all, so a fraction inside a root -- lib:6d90e8d27b8b p174,
    # `\sqrt[3]{3c - \frac{3}{4}t^4}` -- lost its bar: the digits were taken
    # into the root, the bar stayed at this level with nothing above or below
    # it, and the span was refused (3 of the board's early refusals, B2c).
    below: dict[int, list[RuleNode]] = {}
    roots: dict[int, list[int]] = {}
    for bi, r in enumerate(bars):
        mid = 0.5 * (r.rect[1] + r.rect[3])
        below[bi] = [q for q in rules if q is not r and q.role == "fraction"
                     and 0.5 * (q.rect[1] + q.rect[3]) < mid
                     and r.rect[0] - 1 <= q.rect[0] and q.rect[2] <= r.rect[2] + 1]
        # A FRACTION BAR BETWEEN THE OVERLINE AND A GLYPH ENDS THE OVERLINE'S
        # REACH. lib:3fe71b4ef018 p328 sets `\frac{\bar\Delta}{\bar\rho^2}`:
        # the bar over the numerator took the denominator's rho and 2 too,
        # and the group refused. A fraction rule under this bar that is NOT
        # inside its x-range (that case, \overline{\frac..}, is `below`)
        # but overlaps it cuts off every glyph beneath it.
        _cut = [0.5 * (q.rect[1] + q.rect[3]) for q in rules
                if q is not r and q.role == "fraction"
                and q not in below[bi]
                and 0.5 * (q.rect[1] + q.rect[3]) < mid
                and q.rect[0] < r.rect[2] and r.rect[0] < q.rect[2]]
        _floor = max(_cut) if _cut else None
        under = [i for i, g in enumerate(glyphs)
                 if i not in consumed and g.baseline < mid
                 and (_floor is None or g.baseline > _floor)
                 and r.rect[0] - 1 <= 0.5 * (g.rect[0] + g.rect[2])
                 <= r.rect[2] + 1]
        # THE BAR COVERS WHAT HANGS TOGETHER BELOW IT, not all that lies under its width at any depth:
        # outside lib:0a4dcef5c4b2 p18's `\\mathrm{ch}^{\\overline{\\beta}(E)}_3` has the subscript `3`
        # under the `\\beta`'s bar, 2 pt (0.25 em) below its ink, and `\\overline{\\beta 3}` refused the whole
        # span. A script inside the bar (`\\overline{A_i}`) overlaps its base's ink; a fraction under the
        # bar is the `below` case and keeps everything.
        if len(under) > 1 and not below[bi] and all(glyphs[i].ink for i in under):
            keep, low = [], None
            for i in sorted(under, key=lambda i: -glyphs[i].ink[3]):
                g = glyphs[i]
                if low is None or g.ink[3] >= low - 0.15 * g.size:
                    keep.append(i)
                    low = g.ink[1] if low is None else min(low, g.ink[1])
            under = sorted(keep)
        if not under:
            continue
        # A RADICAL is this same shape with a sign in front of it: TeX draws
        # `\sqrt{x}` as the radical glyph plus a vinculum over the radicand,
        # and the vinculum is an overline in every respect the classifier can
        # see. Told apart by what stands immediately to the bar's LEFT.
        #
        # `to_tex` refused any span containing a radical outright ("see
        # LIMITS"), which cost 828 spans across the 102 documents -- the
        # author wrote 70 roots in 41 equations, 9.7% of the corpus, and not
        # one of them could ever be read. The machinery was already here.
        size = max((g.size for g in glyphs), default=10.0)
        sign = None
        for i, g in enumerate(glyphs):
            if i in consumed or not (g.glyphname or "").startswith("radical"):
                continue
            if abs(g.rect[2] - r.rect[0]) > 0.6 * size:
                continue
            if not (g.rect[1] - size <= mid <= g.rect[3] + size):
                continue
            sign = i
            break
        if sign is not None:
            # ITS INDEX: a smaller glyph centred over the SIGN itself, not
            # over the bar (6d90 p174's `\sqrt[3]{...}` came out `=^{3}
            # \sqrt{...}`: the 3 was left to hang on the glyph before it).
            sg = glyphs[sign]
            idx = [i for i, g in enumerate(glyphs)
                   if i not in consumed and i != sign and i not in under
                   and g.size <= 0.7 * sg.size
                   and sg.rect[0] <= 0.5 * (g.rect[0] + g.rect[2]) <= sg.rect[2]]
            consumed.add(sign)
            consumed.update(under)
            consumed.update(idx)
            used.add(bi)
            roots[min([sign] + under + idx)] = sorted(idx)
            wrapped[min([sign] + under + idx)] = (r"\sqrt", sorted(under), bi)
            continue
        consumed.update(under)
        used.add(bi)
        wrapped[min(under)] = (r"\overline", sorted(under), bi)

    if not wrapped:
        return glyphs, set()

    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in wrapped:
            cmd, idxs, bi = wrapped[i]
            _STYLE_KEEPING[0] += 1
            try:
                inner = to_tex([glyphs[k] for k in idxs], below[bi], depth + 1)
            finally:
                _STYLE_KEEPING[0] -= 1
            if inner is None:
                return glyphs, set()
            if roots.get(i):
                deg = to_tex([glyphs[k] for k in roots[i]], [], depth + 1)
                if deg is None:
                    return glyphs, set()
                cmd = rf"\sqrt[{deg}]"
            # ON THE ROW, not on the first glyph's place: in `\|x\| = \sqrt{\sum_{I\in\hat W} ([x]_I)^2}` the sum's
            # lower limit begins left of the sum, and the root was an index of the `=`
            full = 0.9 * max(glyphs[k].size for k in idxs)
            base = next((glyphs[k] for k in idxs if glyphs[k].size >= full and glyphs[k].tex.kind != "bigop"
                         and glyphs[k].family != "math-extension"), glyphs[idxs[0]])
            matrix, size_ = base.matrix, base.size
            # ...and a root over a FRACTION has no glyph on the row: its first full-size glyph is the numerator's, and
            # the root hung as a script of what stood before it (arxiv.2306.03667 p10's `4\pi^{\sqrt{\dfrac{K_\Phi}
            # {\delta}}}`). TeX centres the bar on the maths axis, a quarter em over the row's baseline.
            if cmd.startswith(r"\sqrt") and below[bi]:
                row = min(0.5 * (q.rect[1] + q.rect[3]) for q in below[bi]) - 0.25 * base.size
                if not any(glyphs[k].size >= full and abs(glyphs[k].baseline - row) < 0.15 * base.size for k in idxs):
                    matrix = tuple(matrix[:5]) + (row,) + tuple(matrix[6:])
                    # ...in the SIGN's size: a text-style fraction's numerator is a script size, and the root read as
                    # a script of the `\pi` before it all the same
                    size_ = max(size_, glyphs[i].size)
            # the box takes in the radical sign and its index too (glyph i is the group's leftmost)
            whole = list(idxs) + list(roots.get(i, [])) + [i]
            bar = bars[bi].rect   # and the bar: it overhangs the letters it covers
            out.append(GlyphNode(
                id=base.id, page=base.page,
                rect=(min([glyphs[k].rect[0] for k in whole] + [bar[0]]),
                      min(glyphs[k].rect[1] for k in whole),
                      max([glyphs[k].rect[2] for k in whole] + [bar[2]]),
                      max(glyphs[k].rect[3] for k in whole)),
                text=base.text, cid=-1, glyphname=base.glyphname,
                fontname=base.fontname, family=base.family, size=size_,
                tex=TexToken(rf"{cmd}{{{inner}}}", "atom", None, "corpus"),
                matrix=matrix, upright=base.upright,
                stream=min((glyphs[k].stream for k in idxs
                            if glyphs[k].stream >= 0), default=-1)))
            continue
        if i in consumed:
            continue
        out.append(g)
    return out, ({id(bars[b]) for b in used}
                 | {id(q) for b in used for q in below[b]})


def _merge_underlines(glyphs: list[GlyphNode],
                      rules: list[RuleNode], depth: int):
    r"""Wrap the glyphs a bar sits UNDER, and report which bars were used.

    T-0162 — the mirror of `_merge_overlines`. `\underline{e}` is a rule with
    glyphs ABOVE it and nothing below, and until `_rule_role` grew a branch
    for that shape no such rule was ever classified, so this pass had nothing
    to do and no `\underline` was emitted anywhere in the corpus.

    MEASURED AND CHECKED AGAINST THE AUTHOR (standing rule, 2026-11-23):
    arxiv.gr-qc_0212041 p1 draws three of them, 4.7 pt wide, each exactly
    spanning a CMMI10 `e`; the author's own source (CG.tex from the e-print)
    holds exactly three `\underline`, every one `\underline{e}`.

    NO RADICAL CASE, which is the one way this is not a mirror: TeX draws a
    vinculum OVER a radicand, never under it, so the sign-to-the-left test
    that `_merge_overlines` needs has no counterpart here.
    """
    bars = [r for r in rules if r.role == "underline"]
    if not bars:
        return glyphs, set()

    used: set[int] = set()
    consumed: set[int] = set()
    wrapped: dict[int, tuple[str, list[int]]] = {}
    for bi, r in enumerate(bars):
        mid = 0.5 * (r.rect[1] + r.rect[3])
        over = [i for i, g in enumerate(glyphs)
                if i not in consumed and g.baseline > mid
                and r.rect[0] - 1 <= 0.5 * (g.rect[0] + g.rect[2])
                <= r.rect[2] + 1]
        # the mirror of the overline's rule: the bar is under what hangs together ABOVE it, not under a
        # superscript further up that only shares its width (found by searching from lib:0a4dcef5c4b2 p18)
        if len(over) > 1 and all(glyphs[i].ink for i in over):
            keep, high = [], None
            for i in sorted(over, key=lambda i: glyphs[i].ink[1]):
                g = glyphs[i]
                if high is None or g.ink[1] <= high + 0.15 * g.size:
                    keep.append(i)
                    high = g.ink[3] if high is None else max(high, g.ink[3])
            over = sorted(keep)
        if not over:
            continue
        consumed.update(over)
        used.add(bi)
        wrapped[min(over)] = (r"\underline", sorted(over))

    if not wrapped:
        return glyphs, set()

    out: list[GlyphNode] = []
    for i, g in enumerate(glyphs):
        if i in wrapped:
            cmd, idxs = wrapped[i]
            inner = to_tex([glyphs[k] for k in idxs], [], depth + 1)
            if inner is None:
                return glyphs, set()
            base = glyphs[idxs[0]]
            out.append(GlyphNode(
                id=base.id, page=base.page,
                rect=(min(glyphs[k].rect[0] for k in idxs),
                      min(glyphs[k].rect[1] for k in idxs),
                      max(glyphs[k].rect[2] for k in idxs),
                      max(glyphs[k].rect[3] for k in idxs)),
                text=base.text, cid=-1, glyphname=base.glyphname,
                fontname=base.fontname, family=base.family, size=base.size,
                tex=TexToken(rf"{cmd}{{{inner}}}", "atom", None, "corpus"),
                matrix=base.matrix, upright=base.upright,
                stream=min((glyphs[k].stream for k in idxs
                            if glyphs[k].stream >= 0), default=-1)))
            continue
        if i in consumed:
            continue
        out.append(g)
    # ids, not indices — the caller filters with `id(r)`, exactly as it does
    # for `_merge_overlines` and `_merge_radicals`.
    return out, {id(bars[b]) for b in used}


#: HOW OFTEN THIS READER BUILDS NOTHING — B2's instrument.
#:
#: `to_tex` returns None when `_attach_scripts` cannot attribute a script, and
#: the row then carries NO structure at all. That refusal was invisible: it is
#: not a wrong answer, so no test and no board number reports it, and B2 was
#: argued for three attempts without anyone able to say how often it happens.
#:
#: MEASURED, 2026-11-24, over the 21 born pages of board75, through
#: `project_mmd.to_markdown` — THE PATH THE PIPELINE TAKES:
#:
#:     1237 groups offered to `to_tex`, 25 refused        2.0%
#:     and 18 of those 25 are on ONE page, 0864 p4       11.0% of its 164
#:     1511.08771 p2709 2/98, lib:3fe71b4ef018 p328 3/53,
#:     lib:6d90e8d27b8b p174 2/68, every other born page 0.
#:
#: A FIRST VERSION OF THIS MEASUREMENT SAID 19%, and it was measuring
#: something the pipeline never does: it fed WHOLE ROWS to `_attach_scripts`,
#: while the projection feeds it SPANS, which are smaller and succeed far more
#: often. The counter lives here, at the real call, for that reason — a figure
#: taken by calling an inner function directly is not this reader's behaviour.
#:
#: So B2's defect is RARE and CONCENTRATED, which is itself the finding: it
#: lives on pages whose rows merge two printed lines (0864 p4 is a two-column
#: paper whose figure captions run into small-caps body lines).
#:
#: `reset_report()` then read `REPORT` around a build to get the same number
#: for any document. Counting only — it changes no decision.
REPORT = {"rows": 0, "refused": 0}


def reset_report() -> None:
    REPORT.update(rows=0, refused=0)


def _by_character(g: GlyphNode) -> str | None:
    r"""The command of the character the page itself names, where no table has the font or the glyph has no name.

    A browser's print embeds KaTeX's fonts without glyph names: lib:912a9f170ecc p1's `J_x = \frac{\mathrm{i}}{\hbar}(..)` had
    no answer for its `J` and its `\hbar`, and every row came out in drawing order. Also lib:2e7715ad935a p202's digits
    (MT2MIT `one`) and Chats-5 p6's `\mathcal{B}` (LatinModernMath U+212C). Never
    - a private-use or control code, or the bare code of a symbol font: that is no character;
    - a character the glyph's name contradicts (fncom-16-1078150 p3 enters a Gamma as a W with a circumflex), nor a
      named letter of a symbol font, whose name stands for another sign (lib:3c16fac66fdd p370: MT2SYT's
      `quotedblbase` is drawn as an h with a stroke);
    - an accent, a root, a piece of a bracket: those are built, not written;
    - a letter of a text face: `_merge_function_names` and `glyph_latex` write it upright, bold or in its family."""
    import unicodedata
    ch = re.sub("[\ufe00-\ufe0f]", "", (g.text or "").strip())
    if len(ch) != 1 or g.family == "math-extension" or (g.glyphname or "").startswith(("radical", "negationslash")):
        return None
    if not g.glyphname and g.family == "math-symbol" and re.match(r"(?:.*\+)?CMB?SY\d", g.fontname or "") and "A" <= ch <= "Z":
        return r"\mathcal{%s}" % ch            # 0864 p4's `\mathcal{B}`: no name, but the code is the letter's
    kind = unicodedata.category(ch)
    if kind[0] in "CMZ" or "\u239b" <= ch <= "\u23b3" or ch in "\ufffd\u221a" or not ch.isascii() and ord(ch) == g.cid:
        return None
    named = (_name_char(g.glyphname) or _name_char(g.glyphname.rstrip("0123456789"))) if g.glyphname else ch
    if named != ch and (named or g.family != "math-italic"):
        return None
    if ch.isascii():
        return ch if ch.isalnum() and g.family in ("math-italic", "unicode-math") else None
    if kind[0] == "L" and g.family not in ("math-italic", "unicode-math"):
        return _BY_LETTER.get(ch)
    if ch == "\u2223" and "KaTeX" in (g.fontname or ""):
        return "|"                              # KaTeX sets the typed `|` with this sign, without a relation's space
    tex = _maths_char(ch)
    return tex if tex.isascii() and (tex.startswith("\\") and tex[1:].isalpha() or re.fullmatch(r"\\math[a-z]+\{[A-Z]\}", tex)
                                     or g.family in ("math-italic", "unicode-math") and tex not in "\\%&#$_^~") else None


#: the letters that are signs in a text face too
_BY_LETTER = {"\u210f": r"\hbar", "\u2113": r"\ell", "\u2111": r"\Im", "\u211c": r"\Re", "\u2118": r"\wp", "\u2135": r"\aleph"}


def _answered(g: GlyphNode) -> GlyphNode:
    """The glyph, with its character's command where it had no answer: one such sign cost the whole formula its layout."""
    if g.tex.kind != "unknown" or not (g.text or "").strip() or glyph_latex(g) is not None:
        return g
    tex = _by_character(g)
    return g if tex is None else replace(g, tex=TexToken(tex, "atom", None, "character"))


#: commands the structure writes in another shape than the sign's own, and those that are no sign
_RESHAPED = frozenset(("sqrt", "surd", "prime", "cdot", "cdots", "ldots", "dots", "vdots", "ddots", "not", "neq", "ne", "overline", "bar", "hat",
                       "widehat", "tilde", "widetilde", "vec", "dot", "ddot", "acute", "grave", "check", "breve", "mid", "vert", "lvert",
                       "rvert", "Vert", "lVert", "rVert", "left", "right", "big", "Big", "bigg", "Bigg", "bigl", "bigr", "Bigl", "Bigr",
                       "biggl", "biggr", "Biggl", "Biggr", "underbrace", "overbrace", "text", "mathrm", "mathbf", "mathit", "boldsymbol",
                       "mathsf", "mathtt", "limits", "nolimits", "displaystyle", "textstyle", "mathop", "mathbin", "mathrel", "mathord"))


#: one command for two signs of the row
_COMPOSED = {"\\neq": "=", "\\ne": "=", "\\mapsto": "\\rightarrow", "\\longmapsto": "-\\rightarrow", "\\longrightarrow": "-\\rightarrow",
             "\\longleftarrow": "-\\leftarrow", "\\Longrightarrow": "=\\Rightarrow", "\\Longleftarrow": "=\\Leftarrow",
             "\\hookrightarrow": "\\rightarrow", "\\longleftrightarrow": "\\leftarrow\\rightarrow",
             "\\Longleftrightarrow": "\\Leftarrow\\Rightarrow", "\\models": "="}


#: the fences a matrix environment draws (`_FENCED_MATRIX`), as signs
_MATRIX_FENCES = {"pmatrix": ("(", ")"), "bmatrix": ("[", "]"), "Bmatrix": ("\\{", "\\}"),
                  "vmatrix": ("|", "|"), "Vmatrix": ("\\|", "\\|")}


def _matrix_fences(tex: str) -> str:
    r"""`\begin{pmatrix}..\end{pmatrix}` -> ` ( .. ) `: the fences the environment draws, as signs"""
    return re.sub(r"\\(begin|end)\{([pbBvV]matrix)\}", lambda m: " %s " % _MATRIX_FENCES[m[2]][m[1] == "end"], tex)


def _signs_in(tex: str) -> Counter:
    """How often each letter, figure, sign and command stands in a piece of LaTeX, without its spacing and braces.
    A `pmatrix` holds its parentheses as `\\left(..\\right)` holds them."""
    tex = _matrix_fences(tex)
    tex = re.sub(r"\\(?:hspace|vspace|kern|mkern|begin|end)\*?\{[^{}]*\}", " ", tex)
    found = re.findall(r"\\[A-Za-z]+|[A-Za-z0-9]|[^\W\d_]|[+\-=/<>,;!?()\[\]]", re.sub(r"\\[^A-Za-z{}]", " ", tex))
    return Counter(t for t in found if t.lstrip("\\") not in _RESHAPED or t[0] != "\\")


def lost_signs(glyphs, tex: str) -> list[str]:
    """The signs of a row that its LaTeX does not hold. A formula without one of them says something else than the print:
    such a row is better left in pieces."""
    want: Counter = Counter()
    for g in glyphs:
        if (g.text or "").strip() or g.glyphname:
            tex_of = glyph_latex(_answered(g)) or g.text or ""
            # an accent is written as the command around its letter, and `(cid:126)` is no text
            if tex_of.startswith("(cid:") or all(unicodedata.category(c) in ("Lm", "Mn", "Sk") for c in tex_of):
                continue
            want.update(_signs_in(tex_of))
    whole = re.sub(r"\\[A-Za-z]+", lambda m: m[0] + " " + _COMPOSED.get(m[0], ""), _matrix_fences(tex))
    return sorted((want - _signs_in(whole)).elements())


#: (font, glyph name) of every sign whose character in the PDF is another one than its name's, as named on stderr
MISNAMED: dict = {}

#: one sign under two code points
_SAME_SIGN = ("\u2225\u2016", "\u0394\u2206", "\u03a9\u2126", "\u03bc\u00b5", "\u01eb\u03f5", "\u03b5\u03f5", "\u03c6\u03d5", "*\u2217",
              "\u2219\u2022", "\u22c5\u00b7", "-\u2212", "|\u2223", "'\u2032", "^\u02c6", "~\u223c\u02dc", "/\u2215", ":\u2236", "\\\u2216")


def wrong_character(g: GlyphNode) -> tuple[str, str] | None:
    r"""(the PDF's character, the character of the glyph's name) where the two contradict each other.

    fncom-16-1078150 p3 prints a Gamma that its font's Unicode entry calls a W with a circumflex; lib:8fb4c29480b2 p4's
    CMMI12 enters theta as omega and delta as the partial sign. The reading goes by the name; this only says how often
    the PDF is wrong. No contradiction: a font without entries (its character is the bare code), an accent this reader
    has joined to its letter, two code points of one sign, and the pieces of a bracket."""
    import unicodedata
    ch = re.sub("[\ufe00-\ufe0f]", "", (g.text or "").strip())
    if len(ch) != 1 or not g.glyphname or ord(ch) == g.cid or unicodedata.category(ch)[0] == "C" or "\u239b" <= ch <= "\u23b3":
        return None
    name = _name_char(g.glyphname) or _name_char(g.glyphname.rstrip("0123456789"))
    if len(name) != 1 or unicodedata.category(name)[0] == "C":
        return None
    nf = unicodedata.normalize("NFKC", ch), unicodedata.normalize("NFKC", name)
    if nf[0] == nf[1] or unicodedata.normalize("NFD", ch)[0] == name or any(ch in s and name in s for s in _SAME_SIGN):
        return None
    return ch, name


def note_wrong_characters(glyphs) -> None:
    """Name every wrong character once for its font, on stderr."""
    for g in glyphs:
        key = ((g.fontname or "").split("+")[-1], g.glyphname, g.text)
        if key in MISNAMED:
            continue
        MISNAMED[key] = wrong = wrong_character(g)
        if wrong:
            print(f"pdfreader: the PDF calls the sign {key[1]} of the font {key[0]} {wrong[0]} (U+{ord(wrong[0]):04X}), "
                  f"its name says {wrong[1]}: read as {g.tex.latex or 'unknown'}", file=sys.stderr)


def to_tex(glyphs: list[GlyphNode], rules: list[RuleNode] | None = None,
           depth: int = 0) -> str | None:
    """LaTeX for a glyph group, or None if the geometry is not decisive."""
    if depth > 6:
        return None
    # A BLANK GLYPH IS NO PART OF THE ROW: Word sets a space glyph before a
    # display (lib:4333fb33b38b p51's (2.10) and (2.11)) that overlaps the
    # first letter, and measured as a part it wrote a negative gap, `\!V`.
    # It carries no ink and no LaTeX. A glyph with NO text is not blank: a
    # fence's extension piece has none, and it must still defer its span.
    glyphs = [g for g in glyphs
              if not (g.text and not g.text.strip() and not (g.tex and g.tex.latex))]
    # 734 — SORTING BY STREAM HERE WAS TRIED AND LOSES. The numbers, so
    # it is not tried a fourth time, and the distinction, which is real.
    #
    # The stream IS reading order inside a horizontal list. Measured,
    # wzlxjtu-009:
    #
    #   x        psi macron A ... psi B T      sigma A three B
    #   stream   macron psi A ... psi T B      sigma three A B
    #   author   \bar\psi_A ... \psi_B^T        \sigma^3_{AB}
    #
    # The accent precedes its base and the superscript precedes the
    # subscript, exactly as written -- and x cannot recover either, because
    # `\sigma`'s two scripts are 1.2pt apart and stacked.
    #
    # But a VERTICAL box is not shipped in reading order. TeX builds
    # `\prod_{i=0}^{3}` as a vbox and ships it top to bottom: upper limit,
    # operator, lower limit. Sorting the row by stream therefore puts the
    # limit before the operator that owns it:
    #
    #   gold   L=\prod_{i=0}^3 e^{\phi^i K^i}
    #   got    L =^{3} \prod_{i=0} e^{\phi^i K^i}
    #   gold   4(S_0^2+S_3^2)
    #   got    4 \bigl(S^{2}\bigr)_{0} + S_3^2
    #
    # Whole corpus: 38 delivered whole by x order, 34 by stream order, and
    # 6 equations lost against 1 gained -- every loss a stacked construction.
    #
    # So the stream decides WHICH GLYPHS BELONG TOGETHER, which is a local
    # question it answers exactly (see the band merge in docmodel_six,
    # whole 34 -> 38); x decides WHAT ORDER THE ROW READS IN, because that
    # is the question the page answers and the stream does not.
    glyphs = [_answered(g) for g in sorted(glyphs, key=lambda g: g.rect[0])]
    if not glyphs:
        return ""
    glyphs = _limits_on_operators(glyphs, rules or [])
    glyphs = _merge_mapsto(glyphs)
    glyphs = _merge_negations(glyphs)
    glyphs = _merge_accents(glyphs, depth)
    glyphs = _merge_small_caps(glyphs)
    glyphs = _merge_function_names(glyphs)
    glyphs = _merge_operator_runs(glyphs)
    if any(g.tex.kind == "fragment" for g in glyphs):
        return None

    rules = rules or []
    glyphs, used_rad = _merge_radicals(glyphs, rules, depth)
    rules = [r for r in rules if id(r) not in used_rad]
    glyphs, used_bars = _merge_overlines(glyphs, rules, depth)
    # A radical that found no vinculum is still structure this pass cannot
    # describe, and it defers exactly as it always did. The check moved BELOW
    # the merge rather than away: what changed is that a root which WAS
    # assembled no longer counts against the span.
    if any(g.glyphname and g.glyphname.startswith("radical") for g in glyphs):
        return None                      # see LIMITS
    rules = [r for r in rules if id(r) not in used_bars]
    glyphs, used_unders = _merge_underlines(glyphs, rules, depth)
    rules = [r for r in rules if id(r) not in used_unders]

    # Any rule still unaccounted for is structure this pass does not model.
    # Ignoring it is how `\bar{x}` became `x`: valid output, silently missing
    # the bar, with nothing to show a reader that anything was lost.
    # A separator is a frame edge or a rule between blocks: it says nothing
    # about the mathematics beside it, so it neither composes nor blocks.
    # An underscore is CONTENT, not structure: it is drawn as a rule but it
    # is a character. It joins the glyph stream in x-order rather than
    # blocking the span.
    unders = [r for r in rules if r.role == "underscore"]
    rules = [r for r in rules if r.role not in ("separator", "underscore")]
    if any(r.role not in ("fraction",) for r in rules):
        return None

    # T-0154 — a delimiter pair holding stacked rows becomes one array
    # atom before anything else reads the row, so its entries are never
    # walked in x order and interleaved.
    glyphs = _merge_stacked_delimiters(glyphs, depth, rules)

    fracs, rest = _split_fractions(glyphs, rules)

    # A fraction rule that did not resolve into a numerator AND a denominator
    # must not be ignored. If it is, its numerator and denominator fall through
    # to `_attach_scripts` as ordinary glyphs on different baselines and come
    # out as `1_{\beta\gamma}` -- valid LaTeX with the fraction silently gone.
    # Deferring keeps the rectangle and the reason instead.
    if any(r.role == "fraction" for r in rules) and \
            len(fracs) != sum(1 for r in rules if r.role == "fraction"
                              and not any(_nested_in(r, o) for o in rules
                                          if o.role == "fraction")):
        return None

    if fracs:
        # A fraction is a single object in its row, so it must take part in
        # script attachment rather than short-circuiting it. Emitting `rest`
        # glyph-wise here would silently drop the scripts on the fraction's
        # neighbours — turning `\Gamma_{\alpha}^{\star}` into
        # `\Gamma \alpha \star`, which is valid LaTeX saying something else.
        row: list[GlyphNode] = list(rest)
        size = _row_size(glyphs)
        def _unders_in(gs):
            # AN UNDERSCORE IN A NUMERATOR OR DENOMINATOR GOES INTO IT: woven at row level it sorted after the
            # whole fraction, ldow2014_paper_03 p6's `co-occurrence_count` over `count(M_t)` read
            # `\frac{co\text{-}occurrence\hspace{..}count..}{..}\_`
            if not gs:
                return []
            x0, x1 = min(g.rect[0] for g in gs), max(g.rect[2] for g in gs)
            y0, y1 = min(g.rect[1] for g in gs), max(g.rect[3] for g in gs)
            return [u for u in unders if x0 - 1 <= 0.5 * (u.rect[0] + u.rect[2]) <= x1 + 1
                    and y0 - 0.3 * (y1 - y0) <= 0.5 * (u.rect[1] + u.rect[3]) <= y1]
        for f in fracs:
            _nu, _du = _unders_in(f.num), _unders_in(f.den)
            _du = [u for u in _du if all(u is not v for v in _nu)]
            unders = [u for u in unders if all(u is not v for v in _nu + _du)]
            num = to_tex(f.num, list(f.num_rules) + _nu, depth + 1)
            den = to_tex(f.den, list(f.den_rules) + _du, depth + 1)
            if num is None or den is None:
                return None
            mid = 0.5 * (f.rule.rect[1] + f.rule.rect[3])
            # T-0156 — `\tfrac` where the page set one; see `_is_text_style`.
            _cmd = _fraction_command(f.num, f.den, rest, size, depth)
            # A FRACTION IN A SCRIPT IS SCRIPT-SIZED. Its node took the ROW's
            # size, so lib:6d90e8d27b8b p174's `e^{(\frac12 t^2 - t)}` -- a
            # 4.8 pt fraction in a 6.72 pt exponent -- became a full-size
            # atom off the baseline and the whole row was refused (written
            # as characters, `ece(21t2-t)`). TeX sets a fraction's parts one
            # step below its own level (scriptscript in a script, ratio 0.7),
            # so the node's size is theirs / 0.7, capped at the row's; inside
            # a script `\frac` shrinks by itself, and `\tfrac` would not.
            _part = max((g.size for g in f.num + f.den), default=size)
            fsize = min(size, _part / 0.7)
            if fsize < SCRIPT_SIZE_RATIO * size:
                _cmd = "frac"
            else:
                fsize = size
            row.append(
                GlyphNode(
                    id=f.rule.id, page=f.rule.page,
                    rect=(f.rule.rect[0], mid - fsize, f.rule.rect[2], mid + fsize),
                    text="", cid=-1, glyphname=None,
                    fontname="<fraction>", family="math-extension", size=fsize,
                    tex=TexToken(
                        rf"\{_cmd}{{{num}}}{{{den}}}", "atom",
                        "amsmath" if _cmd == "tfrac" else None, "corpus"),
                    # the bar sits on the maths axis, about a quarter of the
                    # type size above the baseline it shares with its row
                    matrix=(fsize, 0, 0, fsize, f.rule.rect[0], mid - 0.25 * fsize),
                    # 733 — the synthesised atom keeps the EARLIEST stream
                    # index of the glyphs it replaces, so a row carrying a
                    # fraction can still be read in emission order. Without
                    # it every such row fell back to the x walk, which is
                    # exactly the row that needs the stream most.
                    stream=min((g.stream for g in (f.num + f.den)
                                if g.stream >= 0), default=-1),
                )
            )
        glyphs = sorted(row, key=lambda g: g.rect[0])
        rules = []

    triples = _attach_scripts(glyphs)
    if depth == 0:
        REPORT["rows"] += 1
    if triples is None:
        if depth == 0:
            REPORT["refused"] += 1
        return None
    if unders:
        return _weave_underscores(triples, unders, depth)

    out: list[str] = []
    bases: list = []
    reach: list = []
    wide: list = []       # its limits were found centred and reach past the operator
    start: list = []      # where each part BEGINS: its base, or the limits that overhang it
    classes: list = []
    fracs: list = []
    for base, sup, sub in triples:
        if base is None:                 # a marker group with an empty base
            lit = "{}"
        else:
            lit = glyph_latex(base)
            if lit is None:
                return None
            if getattr(base, "scriptstyle", False):
                lit = r"{\scriptstyle %s}" % lit
        part = lit
        # `\limits` WHEN THE PAGE PUTS THEM THERE.
        #
        # `\lim_{x}` sets its condition BELOW in display style and BESIDE in
        # inline style -- same source, two renderings -- and a span projected
        # here becomes `$...$` or `$$...$$` depending on what the row was.
        # So `\lim_{...}` alone cannot express what the page shows: an inline
        # `\lim` whose condition is underneath needs `\lim\limits_{...}`, and
        # in display `\limits` is what it would have done anyway.
        #
        # Emitted whenever the scripts are UNDER the operator rather than
        # beside it, which is a measurement, not an assumption: their centres
        # fall within its x-range. The same test the claim above uses.
        if base is not None and texmap.may_take_limits(
                base.tex.latex, base.glyphname):
            # A BESIDE script sits entirely to the RIGHT of the operator; an
            # UNDER one is centred on it and so begins left of its right edge.
            # Requiring every script to fall INSIDE the operator was tried and
            # never fired: a condition is usually WIDER than the word it sits
            # under -- `\lim` spans [183.3,199.6] while
            # `\phi^0_0 \rightarrow -\infty` runs [175.1,207.8].
            marks = sup + sub
            # A LIMIT UNDER AND A MARK BESIDE: `\sideset{}{'}\sum_{...}`.
            # lib:1a36bfe66b9c p154 sets the prime of a restricted sum at the
            # operator's upper RIGHT while its condition is centred under it;
            # `\limits` alone put the prime on top (the judge's one unpaired
            # glyph of that page, 47 px left of and 24 px above the print's).
            if (sub and sup and base.tex.kind == "bigop"
                    and min(g.rect[0] for g in sub) < base.rect[2] - 0.1
                    and min(g.rect[0] for g in sup) >= base.rect[2] - 0.1):
                s_up = _script_tex(sup, [], depth + 1)
                if s_up is None:
                    return None
                part = rf"\sideset{{}}{{^{{{s_up}}}}}{part}\limits"
                sup = []
            # BESIDE, NOT UNDER, when the scripts only touch the operator's
            # right edge: 1805.01788 p3's text-style `\sum_{l=1}^{m}` in a
            # fraction has its `l` 0.1 pt left of the edge (kerned), and
            # `\limits` set the limits above and below it -- six misplaced
            # glyphs (P10). An under-limit overlaps the operator by far more.
            elif marks and min(g.rect[0] for g in marks) < base.rect[2] - max(
                    0.1, 0.25 * (base.rect[2] - base.rect[0])):
                part += r"\limits"
            # ...AND `\nolimits` WHEN THEY ARE BESIDE IT: a display sets a plain `\lim_{..}` under the
            # operator, and held-out 0111016 p7 sets `\rho(x) = \lim_{\Delta L \to 0} \frac{..}{..}` with its
            # condition at the right of `lim` (the judge found `\rightarrow 0` 0.7 em to the left).
            # Inline it changes nothing, and `to_lines_json` takes it out of every `$..$` again. Not on a
            # text-size glyph (`summationtext`): the page set that one at text style, in a fraction or
            # inline, where the scripts are beside by TeX's default (1805.01788 p3's `\frac{\sum_{l=1}^{m}..}`).
            elif marks and "text" not in (base.glyphname or ""):
                part += r"\nolimits"
        bases.append(base if base is not None else (sup or sub)[0])
        # where the part ENDS: its scripts reach past the base (`\mathbf{I}_{\infty o}` ends at the
        # o, not the I). A gap measured from the base counted the subscript as space, harmless
        # while every gap of 0.08 em or more was one blank; a `\quad` band put one after every
        # subscripted symbol (held-out lib:5ff8fa17ee85 p6, 17 -> 34 spacing flags).
        reach.append(max(g.rect[2] for g in ([base] if base is not None else []) + list(sup) + list(sub)))
        # A LIMIT WIDER THAN ITS OPERATOR makes the part wider, and TeX puts what precedes it
        # before the limit: 2103.01507 p289's `=\coprod\limits_{p+q=n}` was measured from the
        # `\coprod` and got the overhang a second time, as `\hspace{0.62em}`.
        start.append(min(g.rect[0] for g in [bases[-1]]
                         + (list(sup) + list(sub) if part.endswith(r"\limits") else [])))
        wide.append(part.endswith(r"\limits") and start[-1] < bases[-1].rect[0])
        # TeX's atom class of the part: its base's command decides (scripts do not change it)
        classes.append(texmap.atom_class(lit, base.tex.kind if base is not None and base.tex else None))
        fracs.append(bool(lit) and lit.lstrip().startswith(_FRACTION_HEADS))
        part = _hang_scripts(part, base, sup, sub, depth)
        if part is None:
            return None
        out.append(part)

    _three_dots(out, bases, reach, start, wide, classes, fracs)
    # Join by the MEASURED gap, not with a blank. A LaTeX space emits no
    # glyph -- every one is a pure advance of the current point -- and the
    # advances are quantised in em, so the command is recoverable. Joining
    # with " " lost `\!` (a deliberate NEGATIVE space) and could not tell
    # `$ab$` from `$a\quad b$`.
    pieces: list[str] = []
    for i, part in enumerate(out):
        if i:
            prev, cur = bases[i - 1], bases[i]
            size = max(prev.size, cur.size, 1.0)
            # only what TeX would NOT have put there is written: the gap less its own atom space,
            # and less the italic correction TeX adds after an italic letter that carries no script
            raw = g_em = (cur.rect[0] - reach[i - 1]) / size
            if start[i] < cur.rect[0] and g_em > 0:
                raw = g_em = (start[i] - reach[i - 1]) / size
                # a limit that reaches over what stands before its operator (1705.09391 p5: two limits
                # wider than their `\\sum` beside each other) is drawn back over it
                if not (wide[i] and g_em < -0.1):
                    raw = g_em = max(0.0, g_em)
            # TeX's \\nulldelimiterspace (1.2 pt) stands either side of a fraction, outside its bar;
            # like the italic correction below it explains a gap and never makes one negative
            if g_em > 0:
                g_em -= min(g_em, (fracs[i - 1] + fracs[i]) * 1.2 / size)
            # cmmi's italic correction, which TeX adds after a letter without scripts; it explains
            # a gap and never makes one negative (another font's letter may have none)
            font = (prev.fontname or "").upper()
            if g_em > 0 and reach[i - 1] == prev.rect[2] and ("CMMI" in font or "CMSY" in font or "CMBSY" in font):
                g_em -= min(g_em, texmap.italic_correction(prev.tex.latex if prev.tex else None))
            # cmex's and esint's integral sign carries one too (0.444 em displayed, 0.194 in text)
            elif g_em > 0 and reach[i - 1] == prev.rect[2] and ("CMEX" in font or "ESINT" in font):
                g_em -= min(g_em, texmap.integral_italic_correction(
                    prev.tex.latex if prev.tex else None, (prev.rect[2] - prev.rect[0]) / size))
            # TeX's \\scriptspace (0.5 pt) follows every sub- and superscript
            elif g_em > 0 and reach[i - 1] > prev.rect[2]:
                g_em -= min(g_em, 0.5 / size)
            gap = texmap.math_space_between(g_em, classes[i - 1], classes[i],
                                            script=_SCRIPT_DEPTH[0] > 0)
            if gap == "" and raw >= 0.08:
                gap = " "   # the glyphs do not touch: a blank keeps the source readable
            # A multi-letter command needs a separator before a letter, or
            # `\quad` + `b` becomes the undefined control sequence
            # `\quadb`. TeX ends a control word at the first non-letter.
            if gap[-1:].isalpha() and part[:1].isalpha():
                gap += " "
            # The same hazard on the OTHER side, and it is the common one.
            # This test asked whether the GAP ends in a letter, which catches
            # `\quad` + `b`; it never asked whether the PREVIOUS PART does.
            # A measured gap of zero -- which 694 renders as "" so that `$ab$`
            # stays `$ab$` -- then glues `\mid` to the letter after it:
            # `|x - y|` came out as `\midx - y\mid`, an undefined command.
            # Measured: 66 occurrences across 19 of 30 documents, `\right`,
            # `\mid`, `\in`, `\ell` and `\langle` among them.
            elif not gap and part[:1].isalpha() and _ends_in_command(
                    pieces[-1] if pieces else ""):
                gap = " "
            pieces.append(gap)
        pieces.append(part)
    return "".join(pieces)


def _three_dots(out: list, bases: list, reach: list, *rest: list) -> None:
    r"""Three dots a thin space apart are one sign, `\cdots` or `\ldots`; the lists of the row's parts are changed in place.

    TeX sets them as one Inner atom of three points. Written as `\cdot\,\cdot\,\cdot` each is a binary operator with
    an operator's space around it, wider than the print: 1205.5935 p59's `a^{i_1} \wedge \cdots \wedge a^{i_r}`.
    Not four or more: leaders, or a sentence's end.
    """
    start, _, classes, _ = rest
    i = 0
    while i < len(out):
        j = i
        while j < len(out) and out[j] == out[i] and out[i] in (r"\cdot", "."):
            j += 1
        if j - i == 3:
            gaps = [(bases[k + 1].rect[0] - bases[k].rect[2]) / max(bases[k].size, 1.0) for k in (i, i + 1)]
            if all(0.1 <= g <= 0.24 for g in gaps) and abs(gaps[0] - gaps[1]) <= 0.04:
                out[i] = r"\cdots" if out[i] == r"\cdot" else r"\ldots"
                classes[i], reach[i] = "Inner", reach[i + 2]
                bases[i] = replace(bases[i], rect=bases[i].rect[:2] + bases[i + 2].rect[2:])
                for part in (out, bases, reach, *rest):
                    del part[i + 1:i + 3]
                j = i + 1
        i = max(j, i + 1)


_COMMAND_TAIL = re.compile(r"\\[a-zA-Z]+$")


def _ends_in_command(text: str) -> bool:
    """Does this piece end with a multi-letter control word?

    TeX ends a control word at the first NON-LETTER, so a letter placed
    straight after one extends its name instead of following it.
    """
    return bool(_COMMAND_TAIL.search(text))


def span_to_tex(span) -> str | None:
    """Entry point for a docmodel Span. None means: defer, keep the blobs."""
    if span.kind != "math" or not span.glyphs:
        return None
    body = to_tex(span.glyphs, span.rules)
    if body is None:
        return None

    # A span made up ENTIRELY of raised, script-size glyphs is a marker group
    # whose base is the word before it -- `Montaño` with `a,*` above the line.
    # Judged inside the span the glyphs all look full size, because they are
    # full size relative to EACH OTHER; the raise is only visible against the
    # LINE. LaTeX spells a script with no base as an empty group.
    size = getattr(span, "line_size", 0.0) or 0.0
    # ...but NOT A FRACTION: its parts are small and its bar sits above the
    # baseline, and held-out lib:a9647f8e368f p267's inline text-style
    # `\frac{f}{\ell^{m}}` (parts 6.97 pt in a 9.96 pt line) read as a marker,
    # `{}^{\frac{f}{\ell^{m}}}`.
    fraction = any(getattr(r, "role", "") == "fraction" for r in (span.rules or ()))
    if size > 0 and len(span.glyphs) <= 4 and not fraction:
        base = min(g.baseline for g in span.glyphs)
        # ...against the line's TYPE, not its brackets: lib:4333fb33b38b
        # p51's `V \cong (u + S \cdot v)` stands beside a 12.9 pt
        # parenthesis, and measured against that every 10 pt operator read
        # as a marker, `{}^{+}` `{}^{\cdot}` `{}^{\cong}`. (Asking for a
        # raise above the line's median baseline instead lost real markers:
        # lib:23d55c36a863 p190's `{}^{8.6}`.)
        size = getattr(span, "line_size_plain", 0.0) or size
        if (all(g.size <= 0.85 * size for g in span.glyphs)
                and base >= span.rect[1] - 0.01
                and all(g.baseline >= base - 0.01 for g in span.glyphs)):
            return "{}^{" + body + "}"
    return body
