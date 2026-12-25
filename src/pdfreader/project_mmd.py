"""project_mmd — project the docmodel to Mathpix-compatible Markdown / LaTeX.

Three things this adds over `docmodel.to_markdown`:

1. CROP LINKS in Mathpix's exact CDN syntax, so a region we cannot turn into
   LaTeX is still *visible* in any Markdown editor instead of being an HTML
   comment nobody renders:

       ![](https://cdn.mathpix.com/cropped/<id>g-<page>.jpg?height=H&width=W&top_left_y=Y&top_left_x=X)

   Verified against a real Mathpix `tex.zip`: its bundled crops are named
   `<uuid>-<page:03d>_<height>_<width>_<top_left_y>_<top_left_x>.jpg`, and page
   25's diagram file `025_885_748_204_592` matches that page's lines.json
   region h=885 w=748 y=204 x=592. Query-param order is the same.

   LaTeX uses the same URL inside \\includegraphics, as Mathpix does.

2. PAGE SEPARATORS, because Markdown and pdftotext both emit them when asked.

3. FONT / HEADING documentation. Headings are not tagged in a PDF; they are
   inferred from type size and weight relative to the page's body text, and the
   evidence is emitted so the inference can be audited rather than trusted.

COORDINATES. The docmodel works in PDF points with y increasing UPWARD. Mathpix
regions are page-image pixels with y increasing DOWNWARD from the top-left. The
conversion is done once, here, in `crop_url`.
"""
from __future__ import annotations

import os
import collections
import re
from dataclasses import dataclass

from pdfreader import docmodel_six as docmodel
from pdfreader import listings
from pdfreader import structure
from pdfreader import texmap
from pdfreader.docmodel_six import GlyphNode, LineNode, PageNode

# Shared with `docmodel.to_lines_json`, deliberately: a crop URL and the
# lines.json written by the same run must be in ONE coordinate space, or a
# server handed both rescales every rectangle off the page.
DEFAULT_PX_PER_PT = docmodel.PX_PER_PT


def crop_box(rect, page: PageNode,
             px_per_pt: float = DEFAULT_PX_PER_PT) -> tuple:
    """(left, top, width, height) in page-image pixels, y DOWN, for a rect
    given in PDF points, y up.

    836 — the conversion, separated from the URL that used to be the only
    thing that did it. `render_regions` wants the numbers; only a reader with
    a server wants them spelled into a query string.
    """
    x0, y0, x1, y1 = rect
    page_top = page.rect[3]
    return (int(round(x0 * px_per_pt)),
            int(round((page_top - y1) * px_per_pt)),
            max(1, int(round((x1 - x0) * px_per_pt))),
            max(1, int(round((y1 - y0) * px_per_pt))))


def crop_id(doc_id: str, page: int) -> str:
    """The one crop id, `<bibkey>-<page:02d>`.

    836, seam 3 of the integration spec. This used to be `{doc_id}g-{page}`,
    and pdfdrill's crop manifest has always written `<bibkey>-<page:02d>`, so
    the Markdown this reader produced could not resolve against the server
    pdfdrill's `inspect` feeds: 404, with a helpful message pointing at the
    wrong fix. The `g` and the unpadded page were the two halves of it.

    Both forms parse the same way at the server (`inspectserver.page_of`
    falls back to the trailing integer), so this is a rename, not a protocol
    change — but there is now ONE name, which is the point.
    """
    return f"{doc_id}-{page:02d}"


def crop_url(rect, page: PageNode, doc_id: str, base: str,
             px_per_pt: float = DEFAULT_PX_PER_PT) -> str:
    """A Mathpix-syntax crop URL for a rect given in PDF points (y up)."""
    left, top, width, height = crop_box(rect, page, px_per_pt)
    return (f"{base.rstrip('/')}/cropped/{crop_id(doc_id, page.page)}.jpg"
            f"?height={height}&width={width}"
            f"&top_left_y={top}&top_left_x={left}")


# ------------------------------------------------------------------ headings
@dataclass
class FontProfile:
    """The type sizes a document actually uses, measured not assumed."""
    body_size: float
    body_font: str
    sizes: collections.Counter
    fonts: collections.Counter

    # Above this ratio, size alone settles it: nothing that much larger than
    # body text is ordinary prose.
    CLEARLY_LARGER = 1.35

    def rank(self, size: float) -> int:
        """0 = body or smaller; 1,2,3 = progressively larger heading levels."""
        if size <= self.body_size * 1.08:
            return 0
        if size <= self.body_size * 1.25:
            return 1
        if size <= self.body_size * 1.6:
            return 2
        return 3

    def clearly_larger(self, size: float) -> bool:
        return size > self.body_size * self.CLEARLY_LARGER


def profile(pages: list[PageNode]) -> FontProfile:
    sizes: collections.Counter = collections.Counter()
    fonts: collections.Counter = collections.Counter()
    for p in pages:
        for ln in p.lines:
            for g in ln.glyphs:
                if g.is_math:
                    continue
                sizes[round(g.size, 1)] += 1
                fonts[g.fontname.split("+")[-1]] += 1
    if not sizes:
        return FontProfile(0.0, "", sizes, fonts)
    # Body text is the size MOST glyphs are set in, not the smallest: footnotes
    # and captions are smaller, and a document may have more of them than one
    # might guess.
    body_size = sizes.most_common(1)[0][0]
    body_font = fonts.most_common(1)[0][0] if fonts else ""
    return FontProfile(body_size, body_font, sizes, fonts)


# TeX font names do not contain the word "bold". Computer Modern's bold is
# CMBX ("bold extended"), so matching only on "bold" loses every heading in
# every Computer Modern document -- measured: 4 headings found where MathPix
# found 17, because `CMBX12` did not look bold.
#: The font-family tests live in `texmap` with `is_italic` and
#: `is_monospace`; this name stays because `structure` imports it.
_is_bold = texmap.is_bold


def _line_is_bold(lines) -> bool:
    """Is this heading candidate set in a bold TEXT face?

    Judged on the text glyphs only. A heading containing mathematics carries
    the maths font too -- `Exceptional Lie group $G_2$` is CMBX12 plus CMMI12
    -- and requiring every font on the line to be bold rejects exactly the
    headings that have maths in them.
    """
    fonts = {g.fontname.split("+")[-1]
             for l in lines for g in l.glyphs if not g.is_math}
    return bool(fonts) and all(_is_bold(f) for f in fonts)


def line_size(ln: LineNode) -> float:
    vis = [g for g in ln.glyphs if not g.is_math]
    return max((g.size for g in vis), default=0.0)


def heading_level(ln: LineNode, fp: FontProfile) -> int:
    """Markdown heading level for a line, or 0 for body text.

    A heading is larger than body text, or bold and short. Length matters
    because a bold run inside a paragraph is emphasis, not a heading.
    """
    # A heading may contain mathematics -- `The Groups Pin(n) and Spin(n)` is a
    # section title. Requiring type == "text" silently demoted every such
    # heading to body text.
    if not ln.glyphs or ln.rotated:
        return 0
    size = line_size(ln)
    if size <= 0:
        return 0
    rank = fp.rank(size)
    text = docmodel._run_text(ln.glyphs).strip()
    bold = _line_is_bold([ln])

    # A heading is a PHRASE. One or two characters in a bold face is a chart
    # label, a page number or an axis tick -- measured: a bold `m` and `n`
    # from inside a bar chart became `### m` and `### n`, and five single
    # digits elsewhere did the same.
    if len(text.strip()) < 3 or not any(c.isalpha() for c in text):
        return 0

    if rank == 0:
        # 814 — AT BODY SIZE, BOLDNESS IS THE ONLY EVIDENCE, and a sentence
        # ending is evidence against. This branch reads a bold line no larger
        # than the prose around it as a heading; a bold SENTENCE inside a
        # callout box satisfies it exactly. Measured on 2609.26891 p2, where
        # three lines of a bold aside became headings — `it's called — by the
        # LLM in a Python REPL.`, `able in the REPL.` A heading is a label and
        # does not end in a full stop. Only this weakest branch is guarded: a
        # line that is CLEARLY LARGER than the body is a heading whatever its
        # punctuation.
        if bold and 0 < len(text) <= 80 and not text.rstrip().endswith("."):
            return 3
        return 0
    if len(text) > 120:
        return 0          # a large-type paragraph is not a heading

    # Between body size and CLEARLY_LARGER, size is not enough on its own.
    # A LaTeX title page sets the author block a step above body size in plain
    # roman -- `Jean Gallier`, `University of Pennsylvania`, the postal address
    # -- and calling those headings turns an address into six section titles.
    # A real section heading at that ratio is bold (measured: every heading in
    # a Springer maths book, 12pt bold against 10pt body). Above the ratio,
    # boldness stops mattering: a 20.7pt roman article title is still a title.
    if not bold and not fp.clearly_larger(size):
        return 0
    return {1: 3, 2: 2, 3: 1}[rank]


#: A run-in heading is separated from the prose that follows it by LaTeX's
#: `\paragraph` space — 1 em. Measured on 2510.04618 p7-p9: the separator is
#: 9.96-10.21pt at a 10.0pt body size (1.00 em), while the ordinary inter-glyph
#: gap on the same pages has median 2.75pt and p90 3.71pt (0.37 em). 0.6 em sits
#: in the empty band between the two populations, so the test needs no absolute
#: constant — it scales with the line's own font.
_RUNIN_GAP_EM = 0.6

#: Longest a run-in heading may be. `Analysis: Medical and Text-to-SQL
#: Benchmark` is 41 characters; a bold clause longer than this inside prose is
#: emphasis, which is what the existing `heading_level` cap of 80 is for too.
_RUNIN_MAX_CHARS = 60

#: Markdown level for a run-in heading. It is LaTeX's `\paragraph` — the
#: unnumbered, bold, run-in sectioning command — which `docmodel`'s header
#: module already maps to level 4.
_RUNIN_LEVEL = 4


def runin_heading(ln: LineNode, fp: "FontProfile") -> int:
    r"""Index into `ln.glyphs` where a RUN-IN HEADING ends, or 0 for none.

    814 — a heading that shares its baseline with the prose it introduces.
    `\paragraph{Analysis: Finance Benchmark}` sets the title bold, at BODY
    SIZE, and lets the text continue on the same line after a 1 em space:

        **Analysis: Finance Benchmark** As shown in Table 2, ACE delivers …

    `heading_level` cannot see it. It asks whether the LINE is bold, and this
    line is bold only at the front, so the heading was read as the first three
    words of a paragraph — in every projection, and in the docmodel, where it
    became prose. Reported by a reader of 1-s2.0-S2590118425000565-main, whose
    own headings are worse: section, subsection and run-in are all at 8.0pt
    there, separated only by weight (Bold / Italic / Bold), so SIZE RANKING
    yields one level for the whole document and the tree is flat.

    The evidence is a bold prefix at body size, a gap of at least
    `_RUNIN_GAP_EM`, and non-bold text after it. The gap is what separates a
    heading from a sentence that merely opens in bold, and it is the feature a
    reader names first: "the text ends with a larger white space".
    """
    gl = ln.glyphs
    if not gl or ln.rotated or len(gl) < 8:
        return 0
    vis = [g for g in gl if not g.is_math]
    if not vis:
        return 0
    # Body size only. A LARGER bold prefix is an ordinary heading and belongs to
    # `heading_level`, which ranks it; claiming it here would flatten it to 4.
    size = max((g.size for g in vis), default=0.0)
    if size <= 0 or fp.rank(size) != 0:
        return 0

    n = 0
    while n < len(gl) and (gl[n].is_math or _is_bold(gl[n].fontname.split("+")[-1])):
        n += 1
    # `n` may have run on through leading maths; require real bold text in it.
    if not any(not g.is_math and _is_bold(g.fontname.split("+")[-1])
               for g in gl[:n]):
        return 0
    if n == 0 or n >= len(gl):
        return 0                       # all bold: an ordinary heading, not run-in

    wg = docmodel._word_gap(gl)          # measured on the whole line, not a slice
    head = docmodel._run_text(gl[:n], wg).strip()
    rest = docmodel._run_text(gl[n:], wg).strip()
    if not (3 <= len(head) <= _RUNIN_MAX_CHARS) or not any(c.isalpha() for c in head):
        return 0
    if len(rest) < 10:
        return 0                       # a bold label with a word after it
    # A heading is not a sentence. It may end in a colon (`Analysis:`); a full
    # stop means the bold run was a sentence set in bold.
    if head.endswith("."):
        return 0
    # The remainder must be ordinary text, or this is two bold things in a row.
    if _is_bold(gl[n].fontname.split("+")[-1]):
        return 0
    if (gl[n].rect[0] - gl[n - 1].rect[2]) < _RUNIN_GAP_EM * size:
        return 0
    return n


# --------------------------------------------------------------- projections
def _merge_heading_runs(pages: list[PageNode], fp: "FontProfile"):
    """Group consecutive heading lines of the same level into one heading.

    A heading that wraps is two LineNodes and one heading: `10.2.1
    "Prolongation" of Anti-de Sitter to Black Hole` / `Solutions` must not
    become two `###`. Lines are joined only when they share a level AND sit
    within 1.5 line-heights of each other, so two unrelated headings separated
    by body text stay apart.

    HEURISTIC, and known to merge a chapter number with its title
    (`Chapter 10` + `Three-Dimensional Gravity`). That reads correctly here but
    has not been checked on other documents.
    """
    out = []
    for p in pages:
        groups: list[tuple[int, list]] = []
        for ln in p.lines:
            lvl = heading_level(ln, fp)
            if groups and groups[-1][0] == lvl and lvl:
                prev = groups[-1][1][-1]
                gap = prev.rect[1] - ln.rect[3]
                if 0 <= gap <= 1.5 * max(line_size(ln), 1.0):
                    groups[-1][1].append(ln)
                    continue
            groups.append((lvl, [ln]))
        out.append((p, groups))
    return out


def _escape_text(t: str) -> str:
    """Escape characters that would be read as Markdown or maths syntax.

    A literal `$` in prose opens a maths span and silently swallows text up to
    the next one. Measured in this corpus: a stray `$` produced an unbalanced
    `$$` that made a renderer treat 681 characters of prose as an equation.
    """
    return t.replace("\\", "\\textbackslash{}").replace("$", r"\$")


# Commands that REQUIRE a following argument. Emitting one without its brace
# makes a renderer fail outright -- KaTeX answers "Missing argument for
# \widetilde" and shows an error box where the mathematics should be. A crop
# is a worse reader experience than correct LaTeX but a far better one than a
# broken renderer, so anything that fails this check is deferred instead.
#
# A COMMAND ENDS WHERE ITS NAME ENDS. Without `(?![A-Za-z])` the pattern read
# `\textbf{` as `\text` followed by `bf`, an argument-less `\text`, so every
# maths span with `\textbf`, `\textsc`, `\textit` or `\textrm` was cropped in
# the Markdown while `lines.json` carried its LaTeX (B2: 0864 p4's 18
# `\text{\textbf{\textsc{Opus}}}_{\text{spc}}`). And `\sqrt` takes its
# index first: `\sqrt[3]{...}` (6d90 p174) is complete.
_NEEDS_ARG = re.compile(
    r"\\(?:(?:widetilde|widehat|overline|underline|bar|hat|vec|tilde|check|"
    r"dot|ddot|mathbb|mathbf|mathrm|mathcal|mathfrak|mathscr|frac|text)"
    r"(?![A-Za-z])\s*(?!\{)|sqrt(?![A-Za-z])\s*(?![{\[]))")


def is_emittable(tex: str | None) -> bool:
    """Is this LaTeX structurally safe to put in the document?"""
    if not tex or not tex.strip():
        return False
    # Depth, not counts: `a}b{` balances by count and is still malformed.
    # Escaped braces are literal characters, not grouping: `\{ x \in S \}`
    # is a set, and counting its braces as grouping rejected every set in the
    # document.
    depth = 0
    i = 0
    while i < len(tex):
        ch = tex[i]
        if ch == "\\" and i + 1 < len(tex):
            i += 2                      # skip the escaped character
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    if depth != 0:
        return False
    if _NEEDS_ARG.search(tex + " "):
        return False
    return True


# Content that carries no mathematics: delimiters, spacing, punctuation and
# grouping, with nothing between them.
_NO_CONTENT = re.compile(
    r"^(?:\\(?:left|right|bigg?[lrm]?|Bigg?[lrm]?|mid|quad|qquad|,|;|:|!|\s)"
    r"|[\s(){}\[\].,;:|]|\\[{}|])*$")


_LEFT_RIGHT = re.compile(r"\\(left|right)(?![A-Za-z])")


def balance_delims(tex: str) -> str:
    r"""Close any `\left` that has no `\right`, and vice versa.

    An unmatched `\left` is a FATAL LaTeX error, not a cosmetic one: the
    whole document stops. wzlxjtu-011 emitted

        \begin{aligned}
        \left[ \tanh\!\Bigl( \\
        \sigma_{0} = \cosh \\
        \frac{1}{4} \log [
        \end{aligned}

    -- the row opens a bracket whose partner is on another row of the page.
    (`\Bigl(` beside it is fine: the `\big` family only sizes a delimiter and
    needs no partner. `\left` is the one that pairs.)

    Since 732 a fused run is emitted as `aligned`, and `\left`/`\right` may
    not span a `\\`, so every ROW has to balance by itself -- which is what
    this is applied to.

    `\left.` and `\right.` are LaTeX's own null delimiters: they pair without
    drawing anything. Repairing this way keeps the row and says nothing that
    is not on the page, where dropping it would cost the whole display and
    guessing the missing bracket would invent one.
    """
    opened = unmatched_right = 0
    for m in _LEFT_RIGHT.finditer(tex):
        if m.group(1) == "left":
            opened += 1
        elif opened:
            opened -= 1
        else:
            unmatched_right += 1
    if unmatched_right:
        tex = "\\left. " * unmatched_right + tex
    if opened:
        tex = tex + " \\right." * opened
    return tex


def has_content(tex: str | None) -> bool:
    r"""Does this LaTeX say anything, or is it only punctuation?

    Measured on the four-column comparison: of 836 display equations pdf2mmd
    emitted across 102 documents, 202 carried three tokens or fewer and 55
    were EMPTY. The rest of that tail was `igl(`, `igr)`, `iggl[` --
    a delimiter alone, on its own line, wrapped in `$$`.

    Those are not deferrals waiting to be counted. They are wrong answers
    shipped at full confidence, and the crop metric could never see them
    because a crop is a REFUSAL and these are emissions.
    """
    if not tex or not tex.strip():
        return False
    return not _NO_CONTENT.match(tex.strip())


#: ...with an optional capital before it: an appendix's `(A.2.6)` (held-out
#: lib:58b03e9a7cdb p263, read `($A$. $2$. $6$)` inside the display line)
_EQ_TAG = re.compile(r"^\(\s*(?:[A-Z]\.?|[IVXL]+\.)?[0-9]+(?:\.[0-9]+)*\s*[a-zA-Z]?\s*\)$")
#: Every non-space character `_EQ_TAG` can match; its `\s` is exactly
#: `str.isspace()` (checked over all of Unicode). A glyph text holding any
#: other character can never be part of an equation tag.
_EQ_TAGS = re.compile(r"^(?:\(\s*(?:[A-Z]\.?|[IVXL]+\.)?[0-9]+(?:\.[0-9]+)*\s*[a-zA-Z]?\s*\)\s*)+$")
_TAG_CHARS = frozenset("()0123456789.abcdefghijklmnopqrstuvwxyz"
                       "ABCDEFGHIJKLMNOPQRSTUVWXYZ")


def _dotted_before_maths(head: list, rest: list) -> bool:
    """Is this `(7.1.50)`, and nothing but mathematics after it on the line?

    The first row of a display broken over two is not centred, and its number
    may stand close: 2103.01507 p151 (7.1.50), 6.5 pt before the display. A
    sentence that opens with a reference goes on in words (p259 "(11.3.27)
    because the additional ..."); a list's `(5)` has no section in it.
    """
    if not re.match(r"^\(\w+\.\w", "".join(g.text for g in head).strip()):
        return False
    if sum(1 for g in rest if g.is_math) < 0.5 * len(rest):
        return False
    word = 0
    for g in rest:
        word = word + 1 if g.text.isalpha() and not g.is_math else 0
        if word > 4:
            return False
    return True


def equation_number(line, right: float, left: float | None = None) -> list:
    r"""The glyphs of a right-margin equation NUMBER, or [].

    An author's `(1)` at the right margin is a LABEL, not part of the
    expression. Absorbed into the maths it produced `L^{-1}dL \in g(1)`,
    `dL = Q + P(2)` and `= K_{0\ell i}(8)` -- readings that are wrong in a
    way no renderer can catch, because they compile.

    Three conditions together, measured on a real line: the run is a
    parenthesised number, it ENDS at the right margin (525..540 against a
    margin of 540.0), and a wide gap separates it from the mathematics
    (202pt on that line -- the trailing space of a display equation, not an
    inter-symbol gap).
    """
    gs = sorted((g for g in line.glyphs if g.text.strip()),
                key=lambda g: g.rect[0])
    if len(gs) < 3:
        return []
    # A LINE THAT IS NOTHING BUT THE NUMBER. The scan below walks back from
    # the end and stops at index 1, so it can only find a tag that has
    # mathematics before it ON THE SAME LINE. A display set on its own line
    # puts its number on a line of its own -- wzlxjtu-031 sets `(1)` at
    # x=286 with nothing else -- and that was never recognised, so it
    # reached the document as the stray text `(1)` after the equation.
    whole = "".join(g.text for g in gs).strip()
    if _EQ_TAG.match(whole) and gs[-1].rect[2] >= right - 2.0 * max(
            (g.size for g in gs), default=10.0):
        return list(gs)
    size = max(g.size for g in gs)
    # A NUMBER ON THE LEFT (`leqno`). 2103.01507 p118 sets (6.2.4)-(6.2.10)
    # at the column's left edge, 44-52 pt before the mathematics, and every
    # one of those displays stayed a `text` line with its number as prose
    # (P6). The same three conditions, mirrored: a parenthesised number, it
    # STARTS at the left edge, and three ems separate it from what follows.
    if left is not None and gs[0].rect[0] <= left + 0.5 * size:
        for i in range(1, len(gs) - 1):
            if gs[i].text.strip() != ")":
                continue
            head = gs[:i + 1]
            gap = gs[i + 1].rect[0] - gs[i].rect[2]
            # ...or less, when the display is CENTRED IN THE ROOM THE NUMBER
            # LEAVES: amsmath sets a display too wide to centre on the line
            # midway between its `leqno` number and the right margin.
            # 2103.01507 p114 (5.7.20): 4.8 pt after the number, 5.1 pt
            # before the margin; (5.7.18) 27.2 and 27.7. A sentence opening
            # `(i) Assume ...` runs on to the margin, or stops well short of it.
            rgap = right - gs[-1].rect[2]
            if (_EQ_TAG.match("".join(g.text for g in head).strip())
                    and (gap >= 3.0 * size
                         or (gap >= 0.4 * size and rgap >= 0.4 * size
                             and abs(gap - rgap) <= 0.3 * max(gap, rgap)
                             # 2502.19297 p5: `(3) Does .. of objects?` fills its line by chance
                             and 3 * sum(g.is_math for g in gs[i + 1:]) >= len(gs) - i - 1)
                         or (gap >= 0.4 * size and _dotted_before_maths(
                             head, gs[i + 1:])))):
                return head
            break
    # SPEED (EXACT): the suffix only grows as i falls, and `_EQ_TAG` admits
    # one `(`, one `)` and nothing outside `_TAG_CHARS`. Once the suffix holds
    # a second bracket or a foreign character no longer suffix can match, so
    # the walk stops there instead of re-joining every suffix (the join was
    # 4.3 M generator steps on 1805.01788 p3's three pages, board 118).
    opens = closes = 0
    for i in range(len(gs) - 1, 0, -1):
        t = gs[i].text
        opens += t.count("(")
        closes += t.count(")")
        if opens > 1 or closes > 1 or not all(
                c in _TAG_CHARS or c.isspace() for c in t):
            break
        run = gs[i:]
        if not _EQ_TAG.match("".join(g.text for g in run).strip()):
            continue
        if run[-1].rect[2] < right - 2.0 * size:
            return []                        # not at the margin
        # A ROW OF NUMBERS AND NOTHING ELSE names relations, it is no display: sigma26-082 p23 sets `(6.2)`, `(6.5)`
        # over the `=` signs of a drawn proof, each the relation used in that step.
        if _EQ_TAGS.match("".join(g.text for g in gs[:i]).strip()):
            return []
        gap = run[0].rect[0] - gs[i - 1].rect[2]
        # 739 — a number set FLUSH to the margin needs less of a gap.
        #
        # The three-em gap is the trailing space of a display equation, and a
        # wide display does not have it: wzlxjtu-068's fourth equation ends
        # `\Bigr)` at 541.5 and sets `(4)` from 551.4 to 563.0, the margin
        # exactly -- a 10.0pt gap against a 29.9pt test, so the tag was read
        # as mathematics and printed as `\Bigr)(4)`.
        #
        # What the gap rule protects against is a genuine `f(4)` at the end of
        # an expression, and there the `(` follows its function name with no
        # gap at all. So a run that ENDS ON the margin is accepted on a much
        # smaller separation; one that merely ends near it still needs three.
        # What the gap protects against is `f(1)`, a function APPLICATION, and
        # there the thing before the bracket is a NAME. `y(1)` must stay
        # mathematics however wide the gap; `\Bigr)(4)` cannot be an
        # application, because the expression has already closed.
        #
        # Gap alone cannot separate the two: wzlxjtu-068's real tag sits 10.0pt
        # (1.0 em) from the `\Bigr)` before it, while the synthetic `y(1)`
        # this file tests with sits 13pt from its `y`. The glyph before the
        # gap is what differs, and it is the thing to test.
        prev = gs[i - 1]
        applies = (prev.text or "").strip().isalpha()
        flush = run[-1].rect[2] >= right - 0.5 * size
        # ...or the display is CENTRED IN THE ROOM THE NUMBER LEAVES, as for a
        # `leqno` number above: 1510.06699 p37 (217) stands 5.0 pt after the
        # display's full stop, and the display 5.0 pt after the column's edge.
        lgap = gs[0].rect[0] - left if left is not None else 0.0
        centred = (gap >= 0.4 * size and lgap >= 0.4 * size
                   and abs(gap - lgap) <= 0.3 * max(gap, lgap))
        if gap < (0.6 * size if (flush and not applies) else 3.0 * size) \
                and not (flush and not applies and centred):
            return []                        # not separated from the maths
        return run
    return []


_OPS_CHARS = re.compile(r"[-+=<>/(){}\[\],.;:|*!'\d\s]")


def _fusable(text: str) -> bool:
    r"""Is this text piece part of the FORMULA either side of it?

    Operators, digits and punctuation are -- the display path already folds
    those. So is a LONE LETTER: a variable set in the roman font, which is how
    `= (x` came to sit between two maths spans in wzlxjtu-071 while being part
    of `\Delta_x = (x - T_{0n})^	op ...`.
    
    A WORD is not, however short. The test is that no run of letters is longer
    than one: `x` fuses, `as` does not, and prose can never be swallowed.
    """
    if not text.strip():
        return False
    rest = _OPS_CHARS.sub(" ", text)
    return all(len(w) == 1 and w.isalpha() for w in rest.split())


def _join_inline(parts: list) -> str:
    r"""Join a line's pieces, FUSING maths separated only by operators.

    One formula reaches this as several spans, because the roman font supplies
    its `=`, its parentheses, its digits and sometimes a variable. Emitted
    piece by piece, `\Delta_x = (x - T_{0n})^\top C_{0n}^{-1}(x - T_{0n})`
    came out of wzlxjtu-071 as

        $\Delta_{x}$ = (x $- \mathrm{T}_{0\mathrm{n}} )^{\top} ... $

    -- `$...$`, prose, `$...$` -- which a renderer sets in two styles and a
    reader cannot select as one expression.

    The display path already folds an operator-only run into the mathematics
    around it; this is the same rule for inline. The separator may be SEVERAL
    pieces (`=` and `(x` arrive apart), so the run between two maths spans is
    taken whole and fused only if every piece of it is fusable.
    """
    parts = [x for x in parts if x]
    out: list[str] = []
    i = 0

    def ismath(s):
        return s.startswith("$") and s.endswith("$") and len(s) > 2

    while i < len(parts):
        cur = parts[i]
        if not ismath(cur):
            out.append(cur)
            i += 1
            continue
        body = cur[1:-1].strip()
        j = i + 1
        while j < len(parts):
            k = j
            while k < len(parts) and not ismath(parts[k]):
                k += 1
            if k >= len(parts):
                break
            gap = parts[j:k]
            if gap and not all(_fusable(g) for g in gap):
                break
            body = " ".join([body] + [g.strip() for g in gap]
                            + [parts[k][1:-1].strip()])
            j = k + 1
        out.append("$%s$" % body)
        i = j
    return " ".join(out)


def _inline(tex: str | None) -> str:
    """An inline maths span, or nothing at all.

    Empty content must never be wrapped: `$` + `` + `$` is `$$`, which pairs
    with a display delimiter elsewhere and corrupts everything between.
    """
    # NOT gated on has_content, though `$\bigl($` is the same noise as
    # `$$\bigl($$`. Tried and reverted: a refused inline span becomes a
    # CROP, so gating it moved 306 crops onto the tally and the block count
    # did not change at all -- the fusion chain broke on the crop exactly as
    # it had on the inline. The right treatment is to drop the span
    # silently, which is a change to the caller, not here.
    if not is_emittable(tex):
        return ""
    # An inline span carries the same hazard as a display row and for the
    # same reason: it is a FRAGMENT of a line, so a `\left` whose partner sits
    # in the next span reaches the document alone. wzlxjtu-011 emitted a bare
    # `$\left[$`, which is a fatal error wherever it lands.
    return f"${balance_delims(tex.strip())}$"


def _left_margin(page: PageNode) -> float:
    """Where the body text block starts on the left.

    The most common left edge among lines, not the smallest: a display
    equation is indented, and taking the minimum would make the margin the
    equation's own left edge and hide every one of them.
    """
    edges = collections.Counter(
        round(ln.rect[0]) for ln in page.lines if not ln.rotated and ln.glyphs)
    return float(edges.most_common(1)[0][0]) if edges else page.rect[0]


def columns(page: PageNode) -> list:
    """The (left, right) bounds of each text column on this page.

    746 — A MARGIN IS A COLUMN'S PROPERTY, NOT A PAGE'S.
    `_left_margin` takes the mode of every line start and `_right_margin` the
    page-wide maximum, which are the same thing only on a one-column page.
    wzlxjtu-031 is two columns:

        left  column   starts  54, ends ~300   (28 lines)
        right column   starts 320, ends ~562   (24 lines)

    so the page margin came out 54 -- the LEFT column's, because it has more
    lines -- and every right-column line counted as "indented past the body
    margin" by 266pt, the test `is_display` uses to find a display equation.
    The right margin came out 562, so a LEFT-column equation number ending at
    300 was never flush to it and was read as mathematics instead of stripped.

    Columns are found by a gap in the sorted line starts wider than a line of
    text is tall; a one-column page yields one column and behaves exactly as
    before. Verified: wzlxjtu-031 and -033 give [(54,297),(317,562)], and
    -006, -014, -072 give a single column. 11 of the 102 documents are
    multi-column.

    WHAT THIS IS AND IS NOT WIRED INTO, with the numbers.
    The RIGHT bound is used for equation numbers, where it is correct and
    measured NEUTRAL -- no tag in a two-column document was being missed.
    The LEFT bound is NOT used by `is_display`, and that is a measurement,
    not an oversight:

        page-wide left   multi-column docs: 50 of 73 equations found
        per-column left  multi-column docs: 48 of 73   (wzlxjtu-031 +1,
                                                        others -3)

    `is_display` asks whether a line is indented past the body margin. With
    the page-wide margin every right-column line clears it by 266pt -- wrong
    in principle, and accidentally permissive in exactly the way a display in
    a narrow column needs, because such a display is often barely indented
    within its own column. Replacing it with the true column margin makes the
    test correct and the reading worse.
    
    What a column needs instead is a different question: not "is it indented"
    but "is it centred in its column" or "is it shorter than the column". That
    is a new criterion, not a new margin, and it is why the text layout worked
    in two columns while the equations did not.
    """
    lines = [ln for ln in page.lines if ln.glyphs and not ln.rotated]
    if not lines:
        return [(page.rect[0], page.rect[2])]
    size = max((g.size for ln in lines for g in ln.glyphs), default=10.0)
    starts = sorted(ln.rect[0] for ln in lines)
    cuts = [0]
    for i in range(1, len(starts)):
        if starts[i] - starts[i - 1] > 8.0 * size:
            cuts.append(i)
    cuts.append(len(starts))
    cols = []
    for a, b in zip(cuts, cuts[1:]):
        lo, hi = starts[a], starts[b - 1]
        mine = [ln for ln in lines if lo - 1 <= ln.rect[0] <= hi + 1]
        # A column is a BLOCK OF RUNNING TEXT, not any cluster of starts. Five
        # lines at least -- a stray equation number at x=525 on a one-column
        # page is three lines and was being called a column of its own.
        if len(mine) < 5:
            continue
        starts_c = collections.Counter(round(ln.rect[0]) for ln in mine)
        cols.append(float(starts_c.most_common(1)[0][0]))
    # A column's right edge is bounded by the NEXT column's left. Taking it
    # from the lines themselves cannot work on a mixed page: wzlxjtu-031 puts
    # a full-width section above a two-column body, so its left-column lines
    # end at 300 (17 of them) AND at 560 (42), and neither the mode nor the
    # maximum is the column's margin.
    right = max(ln.rect[2] for ln in lines)
    cols.sort()
    bounds = []
    for i, lo in enumerate(cols):
        hi = (cols[i + 1] - 2.0 * size) if i + 1 < len(cols) else right
        bounds.append((lo, hi))
    # Anything too narrow to be a text column is not one -- a run of equation
    # numbers at the right margin clusters like a column and is 15pt wide.
    page_w = page.rect[2] - page.rect[0]
    bounds = [b for b in bounds if b[1] - b[0] >= 0.20 * page_w]
    # And each column must hold a real share of the page's lines. Counting
    # start-CLUSTERS was not enough: wzlxjtu-009 put 4 lines and -052 put 2
    # in their supposed second column against 29 and 22 in the first, and
    # treating those pages as two-column cost 3 equations.
    bounds = [b for b in bounds
              if sum(1 for ln in lines if b[0] - 1 <= ln.rect[0] <= b[1] + 1)
              >= max(8, 0.15 * len(lines))]
    if not bounds:
        return [(_left_margin(page), _right_margin(page))]
    return [(bounds[0][0], right)] if len(bounds) == 1 else bounds


_CENTRED_OK = os.environ.get("PDF2MMD_CENTRED", "1") != "0"

# THE CACHE WAS KEYED ON `id(page)`, AND CPython REUSES ADDRESSES.
#
# `columns(page)` is pure and worth caching, but a freed PageNode's address is
# handed to the next one, so the cache answered a NEW page with an OLD page's
# column bounds. Measured: 400 freshly built PageNodes occupied 14 distinct
# addresses, so 386 of them were answered from another page's entry; alternating
# two geometries whose displays sit 300pt apart, the SAME geometry got
# `mark_display_continuations` = 1 or 0 depending on the allocator — 258 flips
# in 400 calls. It surfaced as one "order-dependent" test failure in a full
# base-install run (`test_mmd.py::TestDisplayContinuation`), which is the
# cheapest possible symptom of it: in a long-lived process (drillui, a corpus
# pass) the same defect silently mis-columns pages, and a wrong column makes
# `is_display` wrong, which decides whether an equation is a display or inline
# prose.
#
# The cache belongs to the page, so it lives ON the page: one entry, no key, no
# reuse, and it dies with the object. `_COLS_ATTR` is a dunder-free private
# attribute rather than a field, because the dataclass is serialised field by
# field and a cache is not part of the document.
_COLS_ATTR = "_cols_cache"
#: Kept so an external caller that cleared the cache between documents still
#: finds something to clear. Nothing reads it any more.
_COLS_CACHE: dict = {}


def column_of(page: PageNode, ln: LineNode) -> tuple:
    """The (left, right) bounds of the column this line sits in."""
    cols = getattr(page, _COLS_ATTR, None)
    if cols is None:
        cols = columns(page)
        try:
            setattr(page, _COLS_ATTR, cols)
        except (AttributeError, TypeError):      # a slotted/frozen page
            pass
    if len(cols) == 1:
        return cols[0]
    cx = 0.5 * (ln.rect[0] + ln.rect[2])
    best = min(cols, key=lambda c: 0.0 if c[0] <= cx <= c[1]
               else min(abs(cx - c[0]), abs(cx - c[1])))
    return best


def number_column(page: PageNode, ln: LineNode) -> tuple:
    """The (left, right) bounds an equation's number is held against: the column the line sits in.

    `columns` measures the page by itself, and loses the left column of 2508.06988 p3: its numbers, 65-79 pt after their
    displays and flush with the column's text, ended 263 pt before the only margin it knew. The layout has found the
    gutter long before (`page.column_edge`), so where that is known it decides. Only for the number: `is_display` was
    measured worse with a column's own margin (see `columns`).
    """
    left_, right_ = _column_by_gutter(page, ln) or column_of(page, ln)
    # A LIST OR A QUOTATION HAS A MARGIN OF ITS OWN: 1205.5935 p71 sets five numbers 25 pt before the page's, all five
    # ending at one place. Three numbers that stand alone at the end of their rows and end together are a margin.
    if ln.rect[2] < right_ - 1 and sum(abs(e - ln.rect[2]) <= 0.5 for e in _number_ends(page)) >= 3:
        right_ = ln.rect[2]
    return left_, right_


def _number_ends(page: PageNode) -> list:
    """Where the rows of the page end that end in a number in brackets, three ems or more after the rest."""
    out = []
    for r in page.lines:
        gs = sorted((g for g in r.glyphs if g.text.strip()), key=lambda g: g.rect[0])
        if r.rotated or len(gs) < 4 or gs[-1].text != ")":
            continue
        i = next((k for k in range(len(gs) - 2, 0, -1) if gs[k].text == "("), 0)
        if (i and _EQ_TAG.match("".join(g.text for g in gs[i:]))
                and gs[i].rect[0] - gs[i - 1].rect[2] >= 3.0 * gs[i].size):
            out.append(gs[-1].rect[2])
    return out


def _column_by_gutter(page: PageNode, ln: LineNode) -> "tuple | None":
    """The bounds of the line's column from the gutter the layout found, or None where it found none."""
    edge = getattr(page, "column_edge", None)
    if edge is None:
        return None
    rows = [r for r in page.lines if r.glyphs and not r.rotated]
    left = [r for r in rows if r.rect[2] <= edge + 1]
    right = [r for r in rows if r.rect[0] >= edge - 1]
    if len(left) < 5 or len(right) < 5:
        return None

    def bounds(side: list) -> tuple:
        starts = collections.Counter(round(r.rect[0]) for r in side)
        ends = collections.Counter(round(r.rect[2]) for r in side)
        end, n = ends.most_common(1)[0]
        hi = max(r.rect[2] for r in side)
        # justified text ends at the margin; one formula that runs over it is not the margin
        if n >= 3:
            hi = max(r.rect[2] for r in side if round(r.rect[2]) == end)
        return float(starts.most_common(1)[0][0]), hi
    if ln.rect[2] <= edge + 1:
        return bounds(left)
    if ln.rect[0] >= edge - 1:
        return bounds(right)
    return bounds(left)[0], bounds(right)[1]


def _display_size_fraction(ln: LineNode, size: float) -> bool:
    """Does the line set a fraction whose numerator and denominator are at
    the line's full size (a display's `\\frac`, not an inline `\\tfrac`)?"""
    for r in getattr(ln, "rules", None) or []:
        w, h = r.rect[2] - r.rect[0], r.rect[3] - r.rect[1]
        if w < 3 * max(h, 0.1) or getattr(r, "role", "") not in ("fraction", "unknown"):
            continue
        over = [g for g in ln.glyphs if g.text.strip()
                and g.rect[0] < r.rect[2] and g.rect[2] > r.rect[0]]
        up = [g for g in over if g.rect[1] >= r.rect[3] - 0.5]
        down = [g for g in over if g.rect[3] <= r.rect[1] + 0.5]
        if (up and down and max(g.size for g in up) >= 0.92 * size
                and max(g.size for g in down) >= 0.92 * size):
            return True
    return False


def is_display(ln: LineNode, left: float,
               right: float | None = None, centred_only: bool = False) -> bool:
    """True if this line is a displayed equation on its own.

    Two conditions, both needed. It must be INDENTED past the body margin,
    which is what centring a display equation does; and it must carry no
    prose, since a sentence with inline maths is not a display. An equation
    number is tolerated -- `(1.4)` sits at the right margin and is not prose.
    """
    if ln.rotated or not ln.glyphs:
        return False
    size = max(g.size for g in ln.glyphs)
    # 737 — the indent threshold, as a measured constant rather than a hair.
    #
    # wzlxjtu-006's second display begins with a `V` at x=86.2 on a page whose
    # body margin is 72.0 and whose type is 12pt: indented 14.2pt against a
    # test demanding more than 14.4. It failed by a TENTH OF A POINT, and a
    # display equation that fails here is emitted as an inline `$...$` in the
    # middle of the prose -- it does not become a crop, it does not appear in
    # any equation list, it simply stops being an equation.
    #
    # Swept over the 102 documents: 1.2 -> 1.1 -> 1.0 leaves the equations
    # delivered whole (41), the dialect-correct count (60) and the crops (418)
    # all unchanged, and recovers 5 display blocks and 8 fractions. One quad
    # of indent is the weakest claim that still separates a display from a
    # paragraph.
    #
    # 748 — HALF A QUAD, now that the margin is the COLUMN's. A display is
    # centred, so its indent is half the slack in its line, and in a 243pt
    # revtex column that slack is small: wzlxjtu-033's right-column display
    # starts at 326.4 against a column margin of 317.0 -- indented 9.4pt
    # against a 9.96pt test. Nine lines across the four twocolumn documents
    # failed by margins of that order, and none was gained.
    #
    # Safe at 0.5 because body text sits AT its column margin, indent zero,
    # and `is_display` refuses prose regardless. Measured over the corpus
    # with the per-column margin:
    #
    #     1.0 em   59 whole   82 correct   190 fractions
    #     0.5 em   61 whole   84 correct   201 fractions
    #
    # and on the four `twocolumn` documents, 33 of 51 -> 35 of 51.
    _IND = float(os.environ.get("PDF2MMD_INDENT", "0.5"))
    if not centred_only and (getattr(ln, "forced_display", False)
                             or _display_size_fraction(ln, size)):
        # ...OR IT SETS A FRACTION AT FULL SIZE, numerator and denominator at
        # the line's own size: `\frac` in a display, where inline maths sets
        # `\tfrac`. held-out lib:7e9f02b4f39f p287's `\frac{\langle F(y)-F(x),
        # ..\rangle}{\|F(y)-F(x)\|\cdot ..} = ..` is wider than its text
        # block, so it is neither indented nor centred, and it was written
        # inline: its fractions set small, 12 rule findings. The prose test
        # below still runs.
        # 734 -- claimed by the continuation row below it. The prose test
        # below still runs, so this promotes maths and never a sentence.
        pass
    elif centred_only or ln.rect[0] <= left + _IND * size:
        # 747 — OR CENTRED IN ITS COLUMN, which is what a display IS.
        #
        # Indentation is a one-column proxy for centring: with a wide text
        # block, a centred equation starts well right of the margin. In a
        # 243pt revtex column it need not, and the four twocolumn documents
        # in this corpus (030-033) set every one of their 51 displays as a
        # plain `equation` (23) or `align` (28) inside a column -- no
        # `widetext`, no `strip`, no `figure*`, nothing full-width.
        #
        # Centring is measured with the equation NUMBER excluded, because the
        # tag sits at the column's right margin and would make every numbered
        # display look flush-right rather than centred.
        if _CENTRED_OK and right is not None:
            gs = [g for g in ln.glyphs if g.text.strip()]
            tag = set(map(id, equation_number(ln, right, left)))
            body = [g for g in gs if id(g) not in tag]
            if not body:
                return False
            x0 = min(g.rect[0] for g in body)
            x1 = max(g.rect[2] for g in body)
            lgap, rgap = x0 - left, right - x1
            # 762 -- A WIDE DISPLAY IS STILL CENTRED, with barely any gap
            # to show for it. wzlxjtu-031's eleventh equation fills its
            # 245pt column: lgap 3.70, rgap 3.69 -- as symmetric as a
            # measurement gets, and a tenth of the em this test demanded on
            # each side. It was emitted as an inline `$...$` in the middle
            # of the prose, which is the 737 failure again: not a crop, not
            # in any equation list, simply no longer an equation.
            #
            # The floor was never what separates a display from prose --
            # the prose test below does that, and refuses any line with a
            # word on it. What the floor protects against is calling a
            # flush line centred, and a flush line has one gap at zero, so
            # the SYMMETRY carries the claim. Swept over the corpus:
            #
            #     1.00 em   correct 174   matched 314   crops 231
            #     0.35 em   correct 175   matched 315   crops 231
            #     0.25 em   correct 175   matched 315   crops 231
            #     0.00 em   correct 175   matched 315   crops 231
            #
            # Flat from 0 to 0.35 and it costs an equation at 0.6, so this
            # is not a threshold being tuned to one document. 0.25 em --
            # half the indent rule above, comfortably under 031's 0.37.
            _GAP = float(os.environ.get("PDF2MMD_CENTRE_GAP", "0.25"))
            # A `leqno` number at the left: the display is centred in what
            # the number leaves, from its right edge (2103.01507 p114).
            lead = [g for g in gs if id(g) in tag and g.rect[2] <= x0]
            lgap2 = x0 - max(g.rect[2] for g in lead) if lead else lgap
            # ...and a number at the right the same: TeX centres a display too
            # wide for its line in what the number leaves (1510.06699 p12's
            # (42): 6.3 pt to the column's edge, 6.0 pt to the number).
            trail = [g for g in gs if id(g) in tag and g.rect[0] >= x1]
            rgap2 = min(g.rect[0] for g in trail) - x1 if trail else rgap
            # ...OR IT CARRIES A NUMBER. `equation_number` has found one set
            # apart at the margin, and the prose test below still runs: the
            # first row of a display broken over two stands at the left, not
            # in the middle (2103.01507 p151 (7.1.50) `hocolim .. \to`).
            if tag and any(g.is_math for g in body):
                pass
            elif any(lg > _GAP * size and rg > _GAP * size
                   and abs(lg - rg) <= 0.5 * max(lg, rg)
                   for lg, rg in ((lgap, rgap), (lgap2, rgap), (lgap, rgap2))):
                pass                       # centred: it is a display
            else:
                return False
        else:
            return False
    inked = sorted((g for g in ln.glyphs if g.text.strip()),
                   key=lambda g: g.rect[0])
    for sp in ln.spans:
        if sp.kind != "text":
            continue
        word = docmodel._run_text(sp.glyphs).strip()
        if re.fullmatch(r"[(\[]?[\d.]+[)\]]?", word):
            continue                      # an equation number
        # AN OPERATOR NAME IS NO WORD, nor is one with its argument set tight
        # against it: lib:a5bfafbb1e44 p8's numbered (16) `\phi = arccosx`
        # was refused as prose for `arccosx`.
        if re.fullmatch(r"(?:%s)[A-Za-z]?" % "|".join(texmap.OPERATOR_NAMES), word):
            continue
        if len(re.findall(r"[A-Za-z]", word)) > 3:
            own = [g for g in sp.glyphs if g.text.strip()]
            # A WORD SET AS A SCRIPT is a label of the maths, not prose:
            # 1205.3463 p52 `Rf_{\mathrm{pro\acute{e}t}\ast}`, upright 8.0 pt
            # under a 10.9 pt line, 1.8 pt below its baseline.
            if own and all(g.size <= 0.8 * size for g in own):
                continue
            # A WORD SET OFF BY QUADS is `\quad\text{where}\quad`: 1205.5935
            # p57 `A = \sum_I A^I a_I \quad where \quad A^I = ..`, 11.0 and
            # 10.0 pt either side at 10 pt. A sentence spaces its words by a
            # third of an em. Two words at most, maths on both sides.
            if own and len(word.split()) <= 2:
                x0 = min(g.rect[0] for g in own)
                x1 = max(g.rect[2] for g in own)
                ids = set(map(id, own))
                lft = [g.rect[2] for g in inked
                       if id(g) not in ids and g.rect[2] <= x0 + 0.1]
                rgt = [g.rect[0] for g in inked
                       if id(g) not in ids and g.rect[0] >= x1 - 0.1]
                if (lft and rgt and x0 - max(lft) >= 0.9 * size
                        and min(rgt) - x1 >= 0.9 * size):
                    continue
            return False                  # prose: not a display
    return any(sp.kind == "math" for sp in ln.spans)


def _right_margin(page: PageNode) -> float:
    """Where the body text block ends on the right.

    Taken as the largest right edge among full-width text lines, which is the
    measure a line has to fall short of to have ended its paragraph.
    """
    edges = [ln.rect[2] for ln in page.lines
             if not ln.rotated and ln.glyphs]
    return max(edges) if edges else page.rect[2]





def _link_at(page: PageNode, rect) -> "docmodel.LinkNode | None":
    """The link annotation covering this span, if any."""
    cx = 0.5 * (rect[0] + rect[2])
    cy = 0.5 * (rect[1] + rect[3])
    for ln in page.links:
        if ln.rect[0] <= cx <= ln.rect[2] and ln.rect[1] <= cy <= ln.rect[3]:
            return ln
    return None



def _link_target(link) -> str | None:
    if link is None:
        return None
    if link.uri:
        return link.uri
    # An explicit destination ([page, x, y], docmodel_six._dest_text) is a
    # place on a page, not an anchor the Markdown has: `#[null, 152, 460]`
    # (lib:3c16fac66fdd p370) linked to nothing. Only a NAMED one is.
    if link.dest and not link.dest.startswith("["):
        return "#" + link.dest
    return None


def _linked_text(span, page: PageNode, word_gap: float) -> str:
    """The span's text, with the part a link COVERS wrapped.

    Only the glyphs inside the annotation rectangle are wrapped. Testing the
    span's centre instead swept up whatever shared the run: a footnote marker
    became part of its URL, `[1http://tiramisu-compiler.org/]`, and a trailing
    comma landed inside the citation, `[[39],]`.

    A citation carries the author's own BibTeX key, so `[22]` becomes
    `[[22]](#cite.polly)` -- the key survives into the Markdown instead of
    being discarded with the annotation.
    """
    glyphs = sorted(span.glyphs, key=lambda g: g.rect[0])
    if not glyphs:
        return ""

    def covering(g):
        if not page.links:
            return None
        cx = 0.5 * (g.rect[0] + g.rect[2])
        cy = 0.5 * (g.rect[1] + g.rect[3])
        for ln in page.links:
            if (ln.rect[0] <= cx <= ln.rect[2]
                    and ln.rect[1] <= cy <= ln.rect[3]):
                return ln
        return None

    # A RAISED, script-size glyph with no base is a marker -- a footnote
    # reference, not an exponent. Measured: size 5.98 against a 7.97 line and
    # a baseline 2.81pt higher, with a NORMAL advance (2.989) and a 0.50pt gap
    # to the next glyph. There is no missing space to restore: the PDF has
    # none, and the right rendering is a superscript.
    size = span.line_size or max(g.size for g in glyphs)
    bases = [g.baseline for g in glyphs]
    line_base = max(set(bases), key=bases.count)

    def raised(g) -> bool:
        return (g.size <= 0.85 * size
                and g.baseline >= line_base + 0.15 * size)

    # A marker is ISOLATED. Several raised runs alternating with ordinary
    # glyphs is not a row of footnote references -- it is two text blocks at
    # different baselines that were merged into one row, and wrapping each
    # fragment produces `L<sup>H</sup>e<sup>i</sup>v<sup>g</sup>`. Marking
    # none of them keeps the damage visible as plain text instead of dressing
    # it up.
    runs_up = 0
    prev_up = False
    for g in glyphs:
        up = raised(g)
        if up and not prev_up:
            runs_up += 1
        prev_up = up
    if runs_up > 2:
        def raised(g) -> bool:      # noqa: F811 - deliberate override
            return False

    out: list[str] = []
    run: list = []
    run_key = None

    def flush():
        if not run:
            return
        text = _escape_text(docmodel._run_text(run, word_gap))
        link, is_up = run_key
        if is_up and text.strip():
            text = f"<sup>{text}</sup>"
        target = _link_target(link)
        out.append(f"[{text}]({target})" if target and text.strip() else text)
        run.clear()

    for g in glyphs:
        key = (covering(g), raised(g))
        if run_key is None or key != run_key:
            flush()
            run_key = key
        run.append(g)
    flush()
    return "".join(out)


def _mostly_inside(rect, boxes, frac: float = 0.7) -> bool:
    """Is this span mostly covered by one of the crop rectangles?

    Centre-in-box was too coarse: a small crop of a stray radical overlapped
    the word `only` enough to contain its centre, and the word vanished from
    the prose. A span is part of a picture only if the picture really covers
    it.
    """
    w = max(rect[2] - rect[0], 0.01)
    h = max(rect[3] - rect[1], 0.01)
    area = w * h
    for b in boxes:
        ox = min(rect[2], b[2]) - max(rect[0], b[0])
        oy = min(rect[3], b[3]) - max(rect[1], b[1])
        if ox > 0 and oy > 0 and (ox * oy) / area >= frac:
            return True
    return False


def _crop_clusters(page: PageNode):
    """Merge deferred rectangles that OVERLAP into one crop each.

    A matrix is one object drawn as several baseline rows inside built-up
    fences. Each row defers separately, and because the tall fence glyphs
    belong to every row's rectangle the crops overlap on the page -- four
    stacked images for one `\\begin{array}`. Overlapping rectangles are one
    region: the first span in reading order carries the merged crop and the
    rest emit nothing.

    Returns {span_id: rect} for the carriers and {span_id: None} for the rest.
    """
    spans = [sp for ln in page.lines for sp in ln.spans
             if sp.kind == "math" and docmodel.span_latex(sp) is None]
    if len(spans) < 2:
        return {sp.id: sp.rect for sp in spans}

    boxes = {sp.id: list(sp.rect) for sp in spans}
    order = sorted(spans, key=lambda s: (-s.rect[3], s.rect[0]))
    parent = {sp.id: sp.id for sp in spans}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    changed = True
    while changed:
        changed = False
        ids = list({find(sp.id) for sp in spans})
        for i in range(len(ids)):
            for j in range(i + 1, len(ids)):
                a, b = boxes[ids[i]], boxes[ids[j]]
                if (a[0] < b[2] and b[0] < a[2]
                        and a[1] < b[3] and b[1] < a[3]):
                    ra, rb = find(ids[i]), find(ids[j])
                    parent[rb] = ra
                    boxes[ra] = [min(a[0], b[0]), min(a[1], b[1]),
                                 max(a[2], b[2]), max(a[3], b[3])]
                    changed = True
                    break
            if changed:
                break

    out: dict = {}
    seen: set = set()
    for sp in order:
        root = find(sp.id)
        if root in seen:
            out[sp.id] = None
        else:
            seen.add(root)
            out[sp.id] = tuple(boxes[root])
    return out



# `[^\W\d_]` is "any Unicode letter". Spelling the class out as A-Za-zÀ-ÿ
# missed the LIGATURES a typesetter emits as single glyphs -- `difﬁ-cult`
# breaks after U+FB01, and 31 such words stayed broken.
_LETTER = r"[^\W\d_]"
_HYPHEN_END = re.compile(rf"({_LETTER}{{2,}})[-\u00ad]$")
_WORD_START = re.compile(rf"^({_LETTER}+)([^\w].*)?$", re.S)


def dehyphenate(text: str, vocabulary: set[str] | None = None) -> str:
    """Rejoin words broken across a line by the typesetter's hyphen.

    `sci-\nentific` is one word; the hyphen belongs to the line break, not to
    the word. Measured against pdftotext on one paper: 138 words left broken
    here, 0 there.

    A hyphen at a line end is ambiguous -- `well-\nknown` keeps its hyphen.
    The evidence that settles it is whether the document uses the HYPHENATED
    form elsewhere, mid-line, where no line break forced it: `top-left` and
    `web-based` do, `compara-ble` and `iden-tify` do not.

    Requiring evidence for the JOINED form instead was the wrong way round
    and left 45 real breaks standing -- in a six-page paper a word often
    appears exactly once, in the sentence where it happened to be broken.
    """
    lines = text.split("\n")
    out: list[str] = []
    i = 0
    carry: str | None = None
    while i < len(lines):
        # A join can produce a line that ITSELF ends in a hyphen, because the
        # line it absorbed ended in one. Appending straight away left those
        # unexamined, so a second pass over the output found more work.
        cur = carry if carry is not None else lines[i]
        carry = None
        m = _HYPHEN_END.search(cur.rstrip())
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        n = _WORD_START.match(nxt.strip()) if m else None
        # The continuation must start LOWERCASE. Widening the class to any
        # Unicode letter (for ligatures) dropped that, and `end-\nNew` would
        # have joined across a sentence boundary.
        if (m and n and n.group(1)[:1].islower()
                and not cur.lstrip().startswith("```")):
            joined = m.group(1) + n.group(1)
            compound = f"{m.group(1).lower()}-{n.group(1).lower()}"
            if vocabulary is None or compound not in vocabulary:
                head = cur.rstrip()[: m.start()]
                rest = nxt.strip()[len(n.group(1)):]
                carry = head + joined + rest
                i += 1
                continue
        out.append(cur)
        i += 1
    if carry is not None:
        out.append(carry)
    return "\n".join(out)


def _vocabulary(text: str) -> set[str]:
    """Hyphenated compounds the document writes MID-LINE.

    A hyphen the typesetter inserted at a line break never appears mid-line;
    a real compound does. That is the evidence for keeping a hyphen.
    """
    flat = re.sub(r"[ \t]*\n[ \t]*", "\n", text)
    return {m.group(0).lower() for m in
            re.finditer(rf"{_LETTER}{{2,}}-{_LETTER}{{2,}}", flat)
            if "\n" not in m.group(0)}


def _column_margin(page: PageNode, line, fallback: float) -> float:
    """The right edge that this line's own column justifies to.

    Taken from the lines that START at the same place: a block of running
    text shares a left edge and justifies to a common right edge, whatever
    the rest of the page does.
    """
    key = round(line.rect[0] / 12.0)
    edges = [round(ln.rect[2] / 6.0) * 6.0 for ln in page.lines
             if ln.glyphs and round(ln.rect[0] / 12.0) == key]
    if len(edges) < 3:
        return fallback
    # The MODE, not the maximum: justified text clusters at its margin, and
    # one long line -- a full-width heading sharing the same left edge --
    # would otherwise set the margin for the whole block.
    return max(set(edges), key=edges.count)


def _is_gutter_only(group, fence_size: float) -> bool:
    """Is this row nothing but a listing's line number?

    A blank line inside a listing still gets a number from the layout tool,
    so the row carries the gutter glyph and no code. Measured: the gutter is
    4.98pt roman at x=305 while the code is 7.97pt NimbusMonL -- a different
    size AND a different face.

    Treating such a row as ordinary text closes the code fence and reopens it
    on the next line, chopping one listing into three:

        ```
        1 // Declare the iterators i, j and c.
        2 Var i(0, N-2), j(0, M-2), c(0, 3);
        ```
        3
        ```
        4 Computation bx(i, j, c), by(i, j, c);
        ```

    The number is the layout tool's, not the author's -- which is why Mathpix
    drops it deliberately -- so the blank line is what belongs in the output.
    """
    glyphs = [g for ln in group for g in ln.glyphs]
    if not glyphs or len(glyphs) > 4:
        return False
    if not all(g.text.strip().isdigit() for g in glyphs if g.text.strip()):
        return False
    if any(texmap.is_monospace(g.fontname) for g in glyphs):
        return False
    return max(g.size for g in glyphs) <= 0.8 * max(fence_size, 1.0)


def _all_deferred(lines) -> bool:
    """True if this group is maths and NONE of it could be projected."""
    saw = False
    for ln in lines:
        for sp in ln.spans:
            if sp.kind == "math":
                saw = True
                if docmodel.span_latex(sp) is not None:
                    return False
            else:
                word = docmodel._run_text(sp.glyphs, sp.word_gap).strip()
                if len(re.findall(r"[A-Za-z]", word)) > 3:
                    return False      # prose: not a stranded formula
    return saw


def _fuse_deferred_blocks(groups, left: float):
    """Join consecutive unprojectable display rows into ONE block.

    A matrix is a single object drawn as several baseline rows inside built-up
    fences. Deferring each row separately produced a stack of crops that
    OVERLAP on the page -- four of them for one `\begin{array}` -- because the
    tall fence glyphs belong to every row's rectangle. One crop per matrix is
    both correct and readable.
    """
    out: list = []
    run: list = []

    def flush():
        if not run:
            return
        if len(run) == 1:
            out.append((0, run[0]))
        else:
            merged = [ln for lines in run for ln in lines]
            out.append((0, merged))
        run.clear()

    for lvl, lines in groups:
        if lvl == 0 and _all_deferred(lines) and lines \
                and min(ln.rect[0] for ln in lines) > left + 4.0:
            run.append(lines)
            continue
        flush()
        out.append((lvl, lines))
    flush()
    return out


def _strip_gutter(glyphs, fence_size: float):
    """Drop a listing's line-number glyphs from a code line.

    The number is the layout tool's, not the author's -- `lstlisting`
    generates it -- which is why Mathpix omits it. Dropping it is therefore a
    defensible default for some consumers, but it must be all or nothing: a
    listing showing SOME of its numbers is worse than one showing none.
    """
    kept = [g for g in glyphs
            if texmap.is_monospace(g.fontname)
            or g.size > 0.8 * max(fence_size, 1.0)]
    return kept or glyphs


#: 734 — A ROW THAT BEGINS WITH A BINARY OPERATOR IS A CONTINUATION.
#:
#: `is_display` judges one line at a time, and its test is INDENT. That works
#: when every row of a display is indented, and a multi-row display is not
#: obliged to be: an author who pulls the continuation left (wzlxjtu-043 sets
#: `\hspace{-0.15cm}` on it) leaves the FIRST row barely indented and the
#: SECOND row indented far more. Measured on that page, column margin 397px,
#: 12pt type:
#:
#:     eq 1   row 1 x=427 (indent 30)   row 2 x=489    both display    correct
#:     eq 2   row 1 x=409 (indent 12)   row 2 x=507    row 1 INLINE    wrong
#:     eq 3   row 1 x=409 (indent 12)   row 2 x=507    row 1 INLINE    wrong
#:
#: The head of the equation -- the part carrying `\delta_1^c(0) =`, which is
#: what names it -- was read CORRECTLY and then emitted as an inline `$...$`
#: in the middle of the prose, while its own continuation stood beside it as
#: a display. Nothing was lost; the equation was cut in half.
#:
#: The evidence that fixes it is not a threshold. A row beginning `-`, `+` or
#: `=` CANNOT BEGIN AN EQUATION: a binary operator needs a left operand, and
#: the only place that operand can be is the line above. So a recognised
#: display row that starts with one claims the line above it, provided that
#: line is maths and not prose and stands directly over it.
#:
#: Walked upward, so a display of three rows claims both.
_CONTINUATION_HEAD = set("-+=<>±∓≤≥≈≡∼⩽⩾−")


def _starts_with_binary_operator(ln: "LineNode") -> bool:
    gs = [g for g in ln.glyphs if g.text and g.text.strip()]
    if not gs:
        return False
    first = min(gs, key=lambda g: g.rect[0])
    t = first.text.strip()
    return len(t) == 1 and t in _CONTINUATION_HEAD


def _is_prose(ln: "LineNode") -> bool:
    for sp in ln.spans:
        if sp.kind != "text":
            continue
        word = docmodel._run_text(sp.glyphs).strip()
        if re.fullmatch(r"[(\[]?[\d.]+[)\]]?", word):
            continue
        if len(re.findall(r"[A-Za-z]", word)) > 3:
            return True
    return False


def absorb_equation_numbers(page: PageNode) -> int:
    r"""Join a line that is ONLY an equation number to the display it labels.

    739 -- wzlxjtu-027 sets two numbered equations one under the other:

        L3  y=387  x= 932..1123   \bar\psi_A = \psi_A^\dagger \gamma_7
        L5  y=398  x=1823..1875   (1)
        L4  y=566  x= 924..1131   (\gamma_7)^\dagger = -\gamma_7
        L6  y=572  x=1823..1875   (2)

    Each number is on its equation's own band -- 11px apart in 12pt type --
    but 700px to the right of it, so band-building kept them as separate
    lines. Everything downstream then read the page wrong in two ways at
    once:

      * L3 and L4 became ADJACENT DISPLAY LINES WITH NOTHING BETWEEN THEM,
        so the run pass fused them into a single `aligned`. Two equations
        became one.
      * the numbers survived as lines of their own. `to_markdown` drops such
        a line, so the number was LOST; `to_latex` had no such rule, so it
        emitted `(1)` and `(2)` as loose prose after the two `equation`
        environments -- the number printed twice, once by LaTeX and once as
        text.

    Rejoined here, before anything groups or emits, both follow: a display
    carrying its own number cannot be a row of the one above it, and the
    number is attached to the equation it belongs to rather than floating.

    The test is deliberately narrow -- the line must be NOTHING but a number
    by `equation_number`'s own reckoning (parenthesised, at the column's
    right margin, behind a gap), it must overlap the display's vertical
    band, and it must lie to its right.
    """
    lines = [ln for ln in page.lines if not ln.rotated and ln.glyphs]
    joined = 0
    for tagln in list(lines):
        body = [g for g in tagln.glyphs if g.text.strip()]
        if not body:
            continue
        tag = equation_number(tagln, *number_column(page, tagln)[::-1])
        if len(tag) != len(body):
            continue                       # not a number on its own
        mid = 0.5 * (tagln.rect[1] + tagln.rect[3])
        host = None
        for ln in lines:
            if ln is tagln or not ln.glyphs:
                continue
            if ln.rect[2] > tagln.rect[0]:
                continue                   # not to the left of the number
            if not (ln.rect[1] <= mid <= ln.rect[3]):
                continue                   # not on this band
            if not any(sp.kind == "math" for sp in ln.spans):
                continue
            if host is None or ln.rect[2] > host.rect[2]:
                host = ln                  # the nearest one to its left
        if host is None:
            continue
        host.glyphs.extend(tagln.glyphs)
        host.glyphs.sort(key=lambda g: g.rect[0])
        host.rect = (host.rect[0], min(host.rect[1], tagln.rect[1]),
                     max(host.rect[2], tagln.rect[2]),
                     max(host.rect[3], tagln.rect[3]))
        page.lines.remove(tagln)
        lines.remove(tagln)
        joined += 1
    return joined


def mark_display_continuations(page: PageNode) -> int:
    """Promote the head of a display whose continuation was recognised alone.

    Returns how many lines were promoted. Sets `forced_display` on the line,
    which `is_display` accepts in place of the indent test -- the prose test
    still runs, so a sentence is never promoted.
    """
    lines = [ln for ln in page.lines if not ln.rotated and ln.glyphs]
    n = 0
    for i, ln in enumerate(lines):
        if i == 0 or not _starts_with_binary_operator(ln):
            continue
        if not is_display(ln, *column_of(page, ln)):
            continue
        j = i - 1
        while j >= 0:
            up = lines[j]
            if not any(sp.kind == "math" for sp in up.spans) or _is_prose(up):
                break
            size = max(g.size for g in up.glyphs)
            # directly above: the rows of one display share its leading
            if up.rect[1] - ln.rect[3] > 1.5 * size:
                break
            if is_display(up, *column_of(page, up)):
                break                      # already a display; nothing to do
            up.forced_display = True
            n += 1
            if not _starts_with_binary_operator(up):
                break                      # this one is the head
            j -= 1
    return n


def _projection_phase(fn):
    """SPEED (EXACT): a projection's own mutating passes first, then the rest
    of it as a read-only phase with spans memoised (`docmodel.spans_memo`).
    `absorb_equation_numbers` joins equation-number lines into their hosts and
    `mark_display_continuations` sets `forced_display`, which `_spans` does
    not read; both run here before the memo opens, and the projection's own
    call of them inside it changes nothing (absorbing is idempotent -- the
    joined tag lines are gone -- as `to_markdown` then `to_latex` already
    relied on)."""
    import functools as _ft

    @_ft.wraps(fn)
    def inner(pages, *a, **k):
        for _p in pages:
            absorb_equation_numbers(_p)
            mark_display_continuations(_p)
        with docmodel.spans_memo():
            return fn(pages, *a, **k)
    return inner


@_projection_phase
def to_markdown(pages: list[PageNode], doc_id: str = "pdfdrill",
                base: str = "http://localhost:8000",
                px_per_pt: float = DEFAULT_PX_PER_PT,
                page_separator: str = "\n---\n",
                crop_deferred: bool = True,
                keep_rotated: bool = False,
                line_numbers: bool = True,
                join_hyphens: bool = True) -> str:
    """Mathpix-flavoured Markdown: LaTeX where we have it, a crop where we don't."""
    for _p in pages:
        absorb_equation_numbers(_p)
        mark_display_continuations(_p)
    fp = profile(pages)
    grouped = {p.page: g for p, g in _merge_heading_runs(pages, fp)}

    # 750 — A LINE THAT IS NOTHING BUT AN EQUATION NUMBER LEAVES THE FLOW.
    #
    # The tag is a LABEL, not content, and the reader already strips one that
    # shares a line with its mathematics. A display set on its own line puts
    # its number on a line of its own, and that one survived: wzlxjtu-031
    # reached the document as `$C = \sum ... V_{m}^{s}$` followed by a bare
    # `(1)` -- correct mathematics with a stray number after it.
    #
    # Dropped here, before any emitter sees it, so the markdown and the LaTeX
    # agree. 7 such lines on that page alone.
    for _pg in pages:
        kept = []
        for lvl, group in grouped.get(_pg.page, []):
            live = []
            for ln in group:
                body = [g for g in ln.glyphs if g.text.strip()]
                tag = equation_number(ln, *number_column(_pg, ln)[::-1])
                if body and len(tag) == len(body):
                    continue                  # the whole line is the number
                live.append(ln)
            if live:
                kept.append((lvl, live))
        grouped[_pg.page] = kept
    out: list[str] = []
    for p in pages:
        if page_separator:
            out.append(page_separator)
        if p.invisible:
            out.append(f"*[page {p.page}: OCR text layer; not projected]*")
            continue
        margin = _right_margin(p)
        left = _left_margin(p)
        # The bottom of the display block last emitted, so an adjacent one
        # can join it rather than opening a new `$$`.
        last_display = None
        crops = _crop_clusters(p)
        # The page's usual LEADING. A gap wider than this is the author
        # separating things -- a caption from the paragraph after it, one
        # block from the next -- and Markdown needs a blank line to keep them
        # apart, since it joins adjacent lines by design.
        # Measured from CONSECUTIVE lines in reading order, which is
        # column-major, so both lines of a pair are in the same column.
        # Taking the sorted set of all row tops instead mixed the columns
        # together: on a two-column page the small offset BETWEEN the
        # columns became the modal gap -- 1.7pt against a real leading of
        # 10.9 -- so every line looked separated and every line became its
        # own paragraph.
        gaps = [a.rect[3] - b.rect[3]
                for a, b in zip(p.lines, p.lines[1:])
                if a.glyphs and b.glyphs and 0 < a.rect[3] - b.rect[3] < 60]
        leading = (max(set(round(g, 1) for g in gaps),
                       key=[round(g, 1) for g in gaps].count)
                   if gaps else 0.0)
        prev_top = None
        # Consecutive verbatim lines are ONE fenced block. Emitted as ordinary
        # lines each becomes its own paragraph, so a code listing arrives with
        # a blank line between every statement.
        fence_open = False
        fence_size = 0.0
        # Everything a crop covers is IN the picture. Emitting the text spans
        # of those lines as well duplicates them beside the image as stray
        # fragments -- `arbitrary ,` and a lone `0` next to a matrix that
        # already shows both.
        crop_boxes = [r for r in crops.values() if r is not None]
        # A figure belongs to a COLUMN, like a line. Placing it by y alone
        # put it at the top of the page while its caption -- correctly read
        # with the right column -- landed forty lines later. It is emitted
        # when the flow reaches a line of the same column below it.
        lefts = [ln.rect[0] for ln in p.lines if ln.glyphs]
        rights = [ln.rect[2] for ln in p.lines if ln.glyphs]
        _tw = (max(rights) - min(lefts)) if lefts else 1.0
        _mid = 0.5 * (min(lefts) + max(rights)) if lefts else 0.0

        def _col_of(rect) -> int:
            if (rect[2] - rect[0]) > 0.7 * _tw:
                return 2
            return 0 if 0.5 * (rect[0] + rect[2]) < _mid else 1

        # DISPLAY RUNS, decided in one pass BEFORE anything is emitted.
        #
        # Fusing incrementally during emission meant any material between two
        # display rows broke the chain -- an inline fragment, a crop -- and
        # incremental emission cannot see past it. Measured: 91.pdf stayed at
        # 25 blocks for 2 authored equations because `$\bigl($` sat between
        # its rows.
        #
        # Adjacency is computed over the DISPLAY groups ALONE, in page order,
        # so what lies between them is irrelevant to whether they belong to
        # one equation. This is the refactor 721 said was needed instead of
        # another threshold.
        # 730 — THE LOOK-AHEAD, replacing the vertical-gap threshold.
        #
        # Nothing inside a display says where it stops. The line AFTER it
        # announces itself, by starting at the body margin rather than the
        # display indent. That is the only statement of a display's end that
        # exists on the page, and it is the rule used here.
        #
        # The gap rule this replaces asked "are these two display rows close
        # enough vertically" (-1.5*size .. 2.0*size). It got both directions
        # wrong. A fraction, a sum's limits or a tall delimiter pushes two
        # rows of ONE equation further apart than 2.0*size, so the equation
        # split; and nothing stopped two genuinely separate displays with
        # prose between them from fusing, because the scan deliberately
        # looked only at display groups and ignored everything between.
        #
        # Measured over the 421 gold display equations of the PDF2LaTeX set:
        # stacked equations (fraction / operator limits / stacked rows) were
        # delivered whole 2 times in 281 under the gap rule.
        #
        # What may close a run, then, is exactly one thing: a return to the
        # body margin. An indented fragment (`$\bigl($`) does not -- it is
        # still inside the display, which is why 91.pdf's rows fell apart.
        # A crop does not. A heading does, and so does the page end.
        # ONE guard remains beside the margin rule, for the case the margin
        # cannot see: two displays with NOTHING between them -- no prose, no
        # fragment -- which is a real shape (a lemma's two equations) and
        # which the margin rule alone would fuse. It is a vertical gap, but a
        # generous one: rows of a single equation sit within about one
        # display leading of each other, while two equations are separated by
        # that plus a display skip. Swept over the gold set below.
        run_of: dict[int, int] = {}
        run_id = 0
        open_run = False
        prev_bottom = None
        _GAP = float(os.environ.get("PDF2MMD_RUN_GAP", "3.0"))

        def _at_margin(group) -> bool:
            """Does any line of this group BEGIN at the body margin?"""
            for ln in group:
                if ln.rotated or not ln.glyphs:
                    continue
                size = max(g.size for g in ln.glyphs)
                if ln.rect[0] <= left + 1.2 * size:
                    return True
            return False

        for gi, (lvl, group) in enumerate(grouped[p.page]):
            if not group:
                continue
            if not lvl and all(is_display(ln, *column_of(p, ln))
                               for ln in group):
                top = group[0].rect[3]
                size = max((g.size for ln in group for g in ln.glyphs),
                           default=10.0)
                if open_run and prev_bottom is not None \
                        and prev_bottom - top > _GAP * size:
                    open_run = False
                if not open_run:
                    run_id += 1
                    open_run = True
                run_of[gi] = run_id
                prev_bottom = group[-1].rect[1]
                # 739 -- A DISPLAY THAT CARRIES ITS OWN NUMBER IS AN EQUATION,
                # NOT A ROW. Two numbered equations set one under the other
                # are adjacent display lines with nothing between them, and
                # the run pass fused them into one `aligned` -- wzlxjtu-027
                # turned its (1) and (2) into a single two-row block, and
                # again its (5) and (6). A multi-row display carries ONE
                # number for the whole thing, so a number ends the run.
                if any(equation_number(ln, *number_column(p, ln)[::-1])
                       for ln in group):
                    open_run = False
                continue
            # Not a display. It ends the run only if it comes back to the
            # margin -- or is a heading, which always does.
            if lvl or _at_margin(group):
                open_run = False

        run_text: dict[int, list] = {}
        pending = sorted(p.diagrams, key=lambda d: -d[3])
        for gi, (lvl, group) in enumerate(grouped[p.page]):
            top = max(ln.rect[3] for ln in group)
            gcol = _col_of((min(ln.rect[0] for ln in group),
                            min(ln.rect[1] for ln in group),
                            max(ln.rect[2] for ln in group),
                            max(ln.rect[3] for ln in group)))
            ready = [d for d in pending
                     if d[3] > top and _col_of(d) in (gcol, 2)]
            for d in ready:
                pending.remove(d)
                out.append("")
                out.append(f"![diagram]({crop_url(d, p, doc_id, base, px_per_pt)})")
                out.append("")
            chunks = []
            for ln in group:
                if ln.rotated and not keep_rotated:
                    continue
                parts: list[str] = []
                for sp in ln.spans:
                    if sp.kind == "text":
                        # Frame decoration is not content: the corner glyphs
                        # of a listing box come from a drawing font and
                        # render as `(cid:7)`.
                        if sp.glyphs and all(texmap.is_drawing(g.fontname)
                                             for g in sp.glyphs):
                            continue
                        if _mostly_inside(sp.rect, crop_boxes):
                            continue      # already inside the picture
                        parts.append(_linked_text(sp, p, sp.word_gap))
                        continue
                    covered = _mostly_inside(sp.rect, crop_boxes)
                    tex = docmodel.span_latex(sp)
                    if covered and tex is not None:
                        continue          # the crop already shows it
                    if tex is not None and is_emittable(tex) and _inline(tex):
                        parts.append(_inline(tex))
                    elif crop_deferred:
                        rect = crops.get(sp.id, sp.rect)
                        if rect is None:
                            continue          # covered by a merged crop
                        url = crop_url(rect, p, doc_id, base, px_per_pt)
                        # The node id and reason go in the image ALT text, not
                        # in an HTML comment. Markdown viewers that run a
                        # typographer turn `--` into an en dash, which breaks
                        # `<!-- ... -->` and prints the comment as visible
                        # text. Alt text survives, and is what a reader sees
                        # when the image server is not running.
                        parts.append(
                            f"![{sp.id} {docmodel.span_reason(sp)}]({url})")
                    else:
                        parts.append(docmodel.span_text(sp))
                chunks.append(_join_inline(parts))
            # Rotated lines are excluded above, so a rotated group must not
            # qualify as verbatim either: a stamp whose font happens to
            # measure as monospace would otherwise be fenced back into the
            # body it was just filtered out of.
            verb = (all(ln.verbatim for ln in group)
                    and not any(ln.rotated for ln in group))
            if fence_open and not verb and _is_gutter_only(group, fence_size):
                # A blank code line still carries its number. Emitting an
                # empty line instead loses it, and a listing that shows 1, 2,
                # 4, 6 has a hole a reader cannot explain.
                if line_numbers:
                    out.append(docmodel._run_text(
                        sorted((g for ln in group for g in ln.glyphs),
                               key=lambda g: g.rect[0])).strip())
                else:
                    out.append("")
                continue
            if verb:
                # The fence's type size must be known BEFORE the first line
                # is rendered, or that line keeps its gutter number while
                # every other line loses it.
                fence_size = fence_size or max(
                    (g.size for ln in group for g in ln.glyphs
                     if texmap.is_monospace(g.fontname)), default=10.0)
                # 781 — THE GRID, WHERE THE PAGE IS ONE.
                #
                # `_run_text` reconstructs word breaks from a gap threshold,
                # which is right for prose and wrong for code: leading space
                # is not a gap between glyphs at all, so every indent was
                # lost (measured: kept on 24% of the gold set's lines). A
                # monospace listing has been measured into a grid by
                # `listings.accumulate`, and its rows already carry both the
                # indent and the interior runs of spaces.
                _rows = [listings.listing_of(p, ln) for ln in group]
                _lst = _rows[0] if _rows and all(
                    r is not None and r is _rows[0] for r in _rows) else None
                if _lst is not None:
                    _by = {x.id: x for x in _lst.lines}
                    _emit = []
                    for ln in group:
                        x = _by.get(ln.id)
                        if x is None:
                            continue
                        # A BLANK CODE LINE IS A LINE. Its number is the only
                        # mark it leaves on the page, and that number is
                        # grouped into this row; dropping it closes up the
                        # listing and moves every line after it.
                        for n in x.blank_before:
                            _emit.append(("%d " % n) if line_numbers else "")
                        _emit.append(
                            ((("%d " % x.number) if line_numbers
                              and x.number is not None else "")
                             + " " * x.indent + x.text).rstrip())
                        for n in x.blank_after:
                            _emit.append(("%d " % n) if line_numbers else "")
                    # A blank line keeps its trailing space DELIBERATELY: the
                    # number is the gutter, not the code, and `2` on its own
                    # reads as a line whose content is the digit 2.
                    texts = _emit
                else:
                    texts = [" ".join(
                        docmodel._run_text(
                            ln.glyphs if line_numbers
                            else _strip_gutter(ln.glyphs, fence_size),
                            ln.spans[0].word_gap if ln.spans else 0)
                        for ln in group).rstrip()]
                # Frame decoration is not code: the corner glyphs of a listing
                # box come from a drawing font and render as `(cid:7)`.
                texts = [re.sub(r"\(cid:\d+\)", "", t).rstrip() for t in texts]
                if not any(t.strip() for t in texts):
                    continue
                if not fence_open:
                    out.append("")
                    # 781i — EVERYTHING MEASURED, AT THE HEAD OF THE BLOCK.
                    #
                    # In an HTML comment, because markdown has no comment
                    # of its own and a renderer must not print this. It is
                    # the same text the .tex carries behind `%`, so the two
                    # projections cannot drift apart.
                    if _lst is not None:
                        out.append("<!--")
                        out += [x.replace("--", "&#45;&#45;")
                                for x in listings.describe(_lst, doc_id)]
                        out.append("-->")
                        out.append("")
                    out.append("```" + (_lst.language if _lst is not None
                                        else ""))
                    fence_open = True
                    fence_size = max(
                        (g.size for ln in group for g in ln.glyphs
                         if texmap.is_monospace(g.fontname)), default=10.0)
                out += texts
                continue
            if fence_open:
                out.append("```")
                out.append("")
                fence_open = False

            body = " ".join(c for c in chunks if c)
            if not body.strip():
                continue
            displayable = (
                not lvl
                and all(is_display(ln, *column_of(p, ln))
                        for ln in group)
                # Every maths span must actually project. A matrix is drawn
                # as separate rows with extensible fences; each row satisfies
                # "indented, no prose" and would become its own `$$` block of
                # `0 i 0 i`, which is not an equation. If any span defers, the
                # line falls through and becomes a crop instead.
                and all(is_emittable(docmodel.span_latex(sp))
                        for ln in group for sp in ln.spans
                        if sp.kind == "math")
            )
            if displayable:
                # A display equation is a block, not an inline span. Wrapping
                # it in $$ is what makes a renderer centre it on its own line
                # instead of running it into the surrounding paragraph.
                # Walk ALL spans in order, not just the maths ones. An
                # aligned equation sets its relation symbols in a text font
                # and in their own column; emitting only maths spans dropped
                # every `=` in the document, turning `X^{-1} = \bar X = a1...`
                # into `X^{-1} X a1...`.
                pieces = []
                tagged = {id(g) for ln in group
                          for g in equation_number(ln, *number_column(p, ln)[::-1])}
                for ln in group:
                    # 738 — A ROW WHOSE SPANS OVERLAP IN x CANNOT BE EMITTED
                    # SPAN BY SPAN, in any order.
                    #
                    # Spans are concatenated here, which assumes they tile the
                    # row left to right. They do not always: measured over the
                    # corpus, of 169 display lines carrying more than one span,
                    # 46 (27%) have their spans out of x order and 72 (43%)
                    # have spans that OVERLAP. wzlxjtu-068's fourth display:
                    #
                    #   span 0  math  x=[321.9,329.1]  'C'
                    #   span 1  text  x=[343.0,350.7]  '='
                    #   span 2  math  x=[380.1,445.1]  '0,0225·(1−δt'
                    #   span 3  text  x=[450.3,454.1]  ')'
                    #   span 4  math  x=[329.8,545.0]  'tot ∑ t ( ( sc +δt'
                    #
                    # Span 4 spans the whole row and is emitted last, so the
                    # sum and both big parens print AFTER the term they
                    # enclose. Sorting the spans by x cannot fix it -- span 4
                    # interleaves with every other span, which is what
                    # "overlapping" means.
                    #
                    # The precedent is in `docmodel_six` for fractions: "A
                    # line carrying a FRACTION cannot be segmented by x ...
                    # keep the line whole and let the structure pass do the
                    # splitting." An overlap says exactly the same thing, so
                    # the whole row goes to `to_tex` as one group and the
                    # ordering is decided there, by x, over all its glyphs.
                    _sp = [s for s in ln.spans if s.glyphs]
                    _xs = [(min(g.rect[0] for g in s.glyphs),
                            max(g.rect[2] for g in s.glyphs)) for s in _sp]
                    _ord = sorted(range(len(_sp)), key=lambda i: _xs[i][0])
                    _overlap = any(_xs[_ord[i + 1]][0] < _xs[_ord[i]][1] - 1
                                   for i in range(len(_ord) - 1))
                    # A text span of pure operators and digits is already
                    # folded into the mathematics below, so it is no reason to
                    # refuse the whole-row path -- `=` and `)` were sitting in
                    # text spans on the wzlxjtu-068 row and blocked it.
                    def _foldable(s):
                        if s.kind == "math":
                            return True
                        txt = docmodel._run_text(s.glyphs).strip()
                        return (not txt or re.fullmatch(
                            r"[-+=<>/(){}\[\],.;:|*!'\d\s]+", txt) is not None)

                    if _overlap and all(_foldable(s) for s in _sp):
                        keep = [g for s in _sp for g in s.glyphs
                                if id(g) not in tagged]
                        whole = structure.to_tex(
                            sorted(keep, key=lambda g: g.rect[0]),
                            list(ln.rules))
                        if whole:
                            pieces.append(whole)
                            continue
                    # Spans that do NOT overlap still have to be emitted
                    # left to right, and they were emitted in creation order.
                    # 46 of 169 multi-span display rows are out of x order.
                    # wzlxjtu-069's third display put `\min_{H\in\mathcal{H}
                    # (x)}` after the closing full stop -- every element
                    # present, the order wrong -- because the operator and its
                    # stacked subscript are built as a later span.
                    for sp in ([_sp[i] for i in _ord] if _sp else ln.spans):
                        if sp.glyphs and all(id(g) in tagged
                                             for g in sp.glyphs
                                             if g.text.strip()):
                            continue          # the equation number

                        if sp.kind == "math":
                            pieces.append(docmodel.span_latex(sp) or "")
                            continue
                        t = docmodel._run_text(sp.glyphs).strip()
                        if not t:
                            continue
                        if re.fullmatch(r"[-+=<>/(){}\[\],.;:|*!'\d\s]+", t):
                            pieces.append(t)          # operators and numbers
                        else:
                            pieces.append(rf"\text{{{_escape_in_text(t)}}}")
                inner = " ".join(x for x in pieces if x).strip()
                # A tag SHARING a span with the mathematics survives the span
                # filter above, so remove the token here. This strips only
                # what was positively identified by geometry -- a
                # parenthesised number, at the right margin, behind a gap of
                # more than three em -- and only when it is what the text
                # actually ends with.
                _tag = ""
                for ln in group:
                    tag = "".join(g.text for g in equation_number(ln, *number_column(p, ln)[::-1])).strip()
                    if tag and inner.rstrip().endswith(tag):
                        inner = inner.rstrip()[:-len(tag)].rstrip()
                    _tag = _tag or tag
                # 739 -- AND PUT IT BACK, AS `\tag`.
                #
                # The two projections need OPPOSITE things from the number
                # and were both doing the same thing with it. LaTeX numbers
                # an `equation` itself, so the page's own `(1)` must go --
                # printed as well it appears twice, with different values.
                # MARKDOWN NUMBERS NOTHING, so dropping it loses the label
                # the surrounding prose refers to: "substituting (3) into
                # (4)" with no (3) and no (4) anywhere on the page.
                #
                # `\tag{1}` is the one spelling that says "this equation is
                # numbered 1" without claiming to have counted it, and both
                # KaTeX and MathJax set it. MathPix emits no tag at all --
                # zero `\tag` over the whole corpus -- so this is a place
                # the projection can carry more than its reference does.
                if _tag:
                    inner = inner.rstrip() + r" \tag{%s}" % _tag.strip("()")
                extras = ""
                # A display block must SAY something. `$$ $$` and
                # `$$\bigr)$$` are not equations; they were 55 empty and
                # ~20 lone-delimiter rows of the 836 this file emitted
                # across 102 documents. Falling through here makes the line
                # a crop, which is a refusal and therefore cannot be wrong
                # in the way an emission can.
                if is_emittable(inner) and has_content(inner):
                    # FUSE with the display block immediately above when the
                    # two are adjacent on the page. A `cases`, an `align` or
                    # any multi-line display arrives as one group per LINE,
                    # and opening a new `$$` for each turned one authored
                    # equation into several blocks.
                    #
                    # Measured against the PDF2LaTeX gold set: the author's
                    # environment count is 421; this file emitted roughly
                    # four times that, while `equations.json` -- which has
                    # fused runs since 707 -- emitted 1.9x. The difference
                    # between the two outputs of the SAME tool was this.
                    top = group[0].rect[3]
                    size = max((g.size for ln in group for g in ln.glyphs),
                               default=10.0)
                    # One PLACEHOLDER per run, filled at the end.
                    #
                    # Patching `out` in place could not reach back past a
                    # crop or an inline fragment, so the run pass computed
                    # eight runs for a page while twenty-six blocks came
                    # out. The placeholder holds the run's position in the
                    # document; the text is accumulated separately and
                    # substituted once the page is done.
                    rid = run_of.get(gi)
                    if rid is not None:
                        if rid not in run_text:
                            run_text[rid] = []
                            out.append("")
                            out.append(f"\x00RUN{rid}\x00")
                            out.append("")
                        # Keep each fragment's BASELINE with it. A run holds
                        # two different things -- the rows of a multi-row
                        # display, and the pieces of a SINGLE row that the
                        # grouper split -- and only the baseline tells them
                        # apart. Without it `L^{-1}dL = Q+P` came back as
                        # `L^{-1} \\ dL = Q + P`: one line printed as two.
                        # The BASELINE, not the box top. A fragment carrying
                        # a fraction is taller than one that does not, so its
                        # `rect` top sits higher while it is on the very same
                        # line -- which is how `\mathcal{L}_{coset}` and
                        # `= -\frac{1}{4} eP...` were still printed as two
                        # rows after the box top was tried.
                        from collections import Counter as _C
                        _bl = _C(round(gg.baseline, 1)
                                 for ln2 in group for gg in ln2.glyphs)
                        _base = _bl.most_common(1)[0][0] if _bl else top
                        run_text[rid].append(
                            (_base, size, balance_delims(inner.strip())))
                        continue
                    out.append("")
                    out.append("$$")
                    out.append(balance_delims(inner.strip()))
                    out.append("$$")
                    if extras:
                        out.append(extras)
                    out.append("")
                    continue
            if lvl:
                out.append("")
                out.append("#" * lvl + " " + body)
                out.append("")
                continue
            if (prev_top is not None and leading > 0
                    and (prev_top - top) > 1.6 * leading):
                if out and out[-1].strip():
                    out.append("")
            prev_top = top
            out.append(body)
            # A line that stops well short of the right margin ended its
            # paragraph. Without this every line of an address block is
            # reflowed into one run-on paragraph, because Markdown joins
            # adjacent lines by design.
            # The margin is the one THIS line's own column justifies to, not
            # the page's widest edge. A narrow block -- an abstract set inside
            # a two-column page -- stops far short of the page margin on every
            # line, so every line looked like a paragraph end and the whole
            # abstract came out one line per paragraph.
            last = group[-1]
            size = max((g.size for g in last.glyphs), default=10.0)
            local = _column_margin(p, last, margin)
            # A line ending in a hyphen is mid-word: it cannot be the end of
            # a paragraph, whatever its length. Breaking there put a blank
            # line between the two halves and left the word broken for good.
            if (last.rect[2] < local - 1.5 * size
                    and not body.rstrip().endswith(("-", "\u00ad"))):
                out.append("")
        if fence_open:
            out.append("```")
            out.append("")
            fence_open = False
        for d in pending:
            out.append("")
            out.append(f"![diagram]({crop_url(d, p, doc_id, base, px_per_pt)})")
            out.append("")
        # Fill this page's run placeholders. Done per page, because a run
        # never spans a page break and the ids restart.
        for i, item in enumerate(out):
            if item.startswith("\x00RUN") and item.endswith("\x00"):
                rid = int(item[4:-1])
                # 732 — THE ROWS OF A FUSED RUN MUST ACTUALLY BREAK.
                #
                # The run pass gathers a multi-row display into one block,
                # which is right, and then joined the rows with a newline --
                # which LaTeX eats. wzlxjtu-009's second display is three
                # rows, `S_{AB}=...`, `N_{AB}=...`, `M^I_{AB}=...`; every
                # symbol came back, in order, run together as ONE line. The
                # content was never the problem; the row structure was
                # discarded at the last step before printing.
                frags = [f for f in run_text.get(rid, []) if f[2].strip()]
                rows: list[str] = []
                for top, size, txt in frags:
                    # same baseline as the fragment before it => same ROW,
                    # joined by a space; a new baseline => a new row.
                    if rows and abs(top - prev_top) <= 0.5 * max(size, 1.0):
                        rows[-1] = rows[-1] + " " + txt
                    else:
                        rows.append(txt)
                    prev_top = top
                if len(rows) > 1:
                    body = ("\\begin{aligned}\n" + " \\\\\n".join(rows)
                            + "\n\\end{aligned}")
                else:
                    body = rows[0] if rows else ""
                out[i] = "$$\n" + body + "\n$$" if body.strip() else ""
        out.append("")
    text = "\n".join(out)
    # Rejoin words the typesetter broke across a line. Done on the
    # finished text so the document itself supplies the evidence for
    # which joins are real.
    if join_hyphens:
        text = dehyphenate(text, _vocabulary(text))
    return text



_TEX_SPECIAL = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%",
                "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{",
                "}": r"\}", "~": r"\textasciitilde{}",
                "^": r"\textasciicircum{}"}



def _tex_color(rgb) -> str:
    """An xcolor operand: `\\textcolor[rgb]{r,g,b}` takes values in 0..1."""
    return ",".join(f"{v:.4g}" for v in rgb)


def _fill_under(page: PageNode, rect):
    """The background fill covering this rectangle, if any."""
    cx = 0.5 * (rect[0] + rect[2])
    cy = 0.5 * (rect[1] + rect[3])
    for fl in page.fills:
        if (fl.rect[0] <= cx <= fl.rect[2] and fl.rect[1] <= cy <= fl.rect[3]
                and fl.color):
            return fl.color
    return None


def _escape_tex(t: str) -> str:
    """Escape TeX specials in prose destined for a .tex file.

    Markdown only needed `$` guarded; LaTeX needs all ten. A code listing
    containing `\n` was emitted as a raw control sequence, so the document
    would not compile -- found by the package check, which reported `\n`,
    `\nSum` and friends as commands defined by no package.
    """
    return "".join(_TEX_SPECIAL.get(c, c) for c in t)


#: TeX specials that a TEXT run may contain and `\text{}` cannot.
#:
#: 754 -- prose inside a formula is wrapped in `\text{...}` and was put there
#: VERBATIM. wzlxjtu-073 sets `m_{ij} = \#\{k : (i,j,k) \in J\}`, and the `#`
#: reached the output as `\text{#}` -- a parameter character, which is
#: "Illegal parameter number" and takes the whole cell down. `_` is the same
#: hazard and the one you flagged first: an index named `gb_imp` inside
#: `\text{}` is "Missing $ inserted".
#:
#: NOT `\`, `{` or `}`: those arrive here only from a glyph the reader
#: projected, and rewriting them would break a run that is already LaTeX.
_TEXT_SPECIAL = {"#": r"\#", "%": r"\%", "&": r"\&", "_": r"\_",
                 "$": r"\$", "~": r"\textasciitilde{}",
                 "^": r"\textasciicircum{}"}


def _escape_in_text(t: str) -> str:
    return "".join(_TEXT_SPECIAL.get(c, c) for c in t)


def _opt(key: str, value: str) -> str:
    r"""One `lstlisting` option, braced when its value carries a bracket.

    781f — AND THE SAME TRAP A SECOND TIME. `\begin{lstlisting}[...]` ends
    its optional argument at the first unbraced `]`, so

        morekeywords=[1]{float,for},keywordstyle=[1]{\color{lstclr0}}

    ends at `[1]` and everything after it is silently dropped: the file
    still compiles, the listing still sets, and NOTHING IS COLOURED. It
    cost a round trip to see, because the only symptom is an absence.
    `moredelim` died of this in 781 and the lesson did not generalise --
    it is a property of the ARGUMENT, not of any one key.
    """
    if "[" in value or "]" in value:
        return "%s={%s}" % (key, value)
    return "%s=%s" % (key, value)


def _emphasis(glyphs) -> list[str]:
    r"""The LaTeX wrappers this span's FACE calls for, outermost first.

    T-0156 — the projection carried no emphasis at all, so every bold
    heading, italicised term and line of typewriter code rendered upright and
    plain. MEASURED on the board-18 judge outputs, which flag a glyph whose
    style in the ink differs from its style in the re-render: 4,804 glyphs
    across the 21 judged pages are the ink emphasised and our render plain —
    CMTT8 1,181 on one page of code, CMBX10 1,360 on another, CMTI10 170,
    NimbusRomNo9L-ReguItal 330, Optima-Bold 70. `style` is the dominant part
    of `flagged` on every page of the set, and on some the glyph term is 0.

    IT MOVES NO RESIDUAL. The judge computes that from glyph findings,
    unpaired glyphs and rules; `style` has a column of its own, `style_rate`.
    The reason to carry emphasis is T-0156's requirement that the projection
    be a faithful rendering of the page.

    EVERY GLYPH OF THE SPAN MUST AGREE. Same shape as the colour test at the
    emitter (`len(cols) == 1`): a property the whole span shares is wrapped
    once, and a span whose glyphs disagree is left alone rather than guessed
    at — otherwise one letter from a different subset sets a whole word bold.
    `texmap.is_bold` / `is_italic` / `is_monospace` stay the authority; they
    already know `NimbusRomNo9L-Medi` is Times bold (814) and `CMTT8` is a
    typewriter face.
    """
    live = [g for g in glyphs if (g.text or "").strip()]
    return texmap.emphasis_for(
        {g.fontname for g in live},
        [g.glyphname for g in live],
        any((g.text or "").islower() and ".sc" not in (g.glyphname or "")
            for g in live))


def _style(rgb, bold: bool, italic: bool, name: str) -> str:
    r"""A `listings` style, written the way listings writes one."""
    out = []
    if rgb is not None:
        out.append(r"\color{%s}" % name)
    if bold:
        out.append(r"\bfseries")
    if italic:
        out.append(r"\itshape")
    return "".join(out)


def _listing_tex(lst, doc_id: str = "") -> str:
    r"""A measured listing, written as the `lstlisting` that would set it.

    781 — THE LaTeX PROJECTION OF A LISTING HAD NO LISTING IN IT.

    Every code line went through the same span loop as prose, so a projected
    `.tex` said

        1 float b1[M], b2[M], out[N][M], avg[N][M]
        \textcolor[rgb]{0.5,0.5,0.5}{2 a = 1.5}
        3 for (i in 0..N)

    which compiles -- all 307 gold listings compiled -- and renders as ONE
    JUSTIFIED PARAGRAPH. The line breaks and the indentation, which in a
    listing are the content, are gone before LaTeX ever sees the file.

    781e — AND THE BODY IS THE PROGRAM, SO NOTHING GOES IN IT.

    The first repair carried colour with `moredelim` markers -- `!<for>!`
    written into the code. That is backwards for a listing. A listing is
    not an equation: an equation wants markup, and code wants a body a
    compiler could be handed unchanged. The styling is a HEADER property
    and `lstlisting` already has the vocabulary for it --
    `keywordstyle` with `morekeywords`, `commentstyle`, `stringstyle` --
    so the words go in the options and the body stays exactly what was
    read off the page.

    Everything written here was measured by `listings.accumulate`: the type
    size, the line numbers and their first value and step, the styled
    words, the comment and string styles, the background.
    `columns=fullflexible` + `keepspaces=true` is what makes LaTeX set the
    spaces we counted rather than re-space the line itself.
    """
    opts = [r"basicstyle=\ttfamily\fontsize{%.1f}{%.1f}\selectfont"
            % (lst.size, 1.2 * lst.size),
            "columns=fullflexible", "keepspaces=true"]
    if lst.language:
        opts.append("language=%s" % lst.language)
    if lst.numbers:
        opts += ["numbers=left", "firstnumber=%d" % lst.firstnumber,
                 "stepnumber=%d" % lst.stepnumber, r"numberstyle=\tiny"]
    decls: list[str] = []
    seen: dict = {}

    def colour(rgb) -> str:
        if rgb not in seen:
            seen[rgb] = "lstclr%d" % len(seen)
            decls.append(r"\definecolor{%s}{rgb}{%s}"
                         % (seen[rgb], _tex_color(rgb)))
        return seen[rgb]

    # The styled words, grouped by the style they were given: one
    # `keywordstyle` per group, which is how listings numbers them.
    groups: dict = {}
    for word, rgb, bold, italic in lst.keywords:
        # A keyword list is written INSIDE the environment's optional
        # argument, so a word carrying a brace or a bracket does not make a
        # bad listing -- it makes an unreadable file. Refuse it here as
        # well as upstream: one such word cost lst-095 its whole compile.
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", word):
            continue
        groups.setdefault((rgb, bold, italic), []).append(word)
    for i, (style, words) in enumerate(sorted(groups.items(),
                                              key=lambda kv: -len(kv[1])), 1):
        rgb, bold, italic = style
        name = colour(rgb) if rgb is not None else ""
        opts.append(_opt("morekeywords",
                         "[%d]{%s}" % (i, ",".join(sorted(set(words))))))
        opts.append(_opt("keywordstyle",
                         "[%d]{%s}" % (i, _style(rgb, bold, italic, name))))
    for kind, key in (("comment", "commentstyle"), ("string", "stringstyle")):
        st = lst.style_of(kind)
        if st is None:
            continue
        rgb, bold, italic = st
        name = colour(rgb) if rgb is not None else ""
        opts.append(_opt(key, "{%s}" % _style(rgb, bold, italic, name)))
    if lst.background:
        opts.append(r"backgroundcolor=\color{%s}" % colour(lst.background))
    note = ["%% " + x for x in listings.describe(lst, doc_id)]
    return "\n".join(note + decls
                      + [r"\begin{lstlisting}[" + ",".join(opts) + "]"]
                      + [t for _n, t in lst.rows()]
                      + [r"\end{lstlisting}"])


def _flush_eq(out: list, rows: list) -> None:
    r"""Emit the rows collected for one display as a single environment."""
    if not rows:
        return
    if len(rows) == 1:
        out.append(r"\begin{equation}")
        out.append(rows[0])
        out.append(r"\end{equation}")
    else:
        out.append(r"\begin{equation}")
        out.append(r"\begin{aligned}")
        out.append(" \\\\\n".join(rows))
        out.append(r"\end{aligned}")
        out.append(r"\end{equation}")
    rows.clear()


@_projection_phase
def to_latex(pages: list[PageNode], doc_id: str = "pdfdrill",
             base: str = "http://localhost:8000",
             px_per_pt: float = DEFAULT_PX_PER_PT,
             preamble: bool = True,
             unicode_fonts: bool = False,
             crop_ref=None) -> str:
    r"""LaTeX for these pages, with a PREAMBLE derived from the symbols used.

    836, seam 2 of the integration spec — `crop_ref(rect, page)` decides what
    goes inside `\includegraphics{}`. A COMPILED DOCUMENT NEEDS FILES: with no
    `crop_ref` this emitted 324 of 324 images as `http://localhost:8000/...`
    URLs, so the `.tex` compiled in nonstopmode with every image missing and
    looked like it had worked. The Markdown keeps the URLs — a reader with a
    server is the point there — and only the LaTeX is given files.

    A `crop_ref` returning "" or None drops the figure rather than emitting a
    reference to a file that was not written.

    With a PREAMBLE derived from the symbols actually used. We can do this
    because every symbol we emit was chosen from a known font, and the font
    says which package defines it -- the glyph/package correlation Mathpix
    did not keep. A document with no fraktur does not load amsfonts.
    """
    for _p in pages:
        absorb_equation_numbers(_p)
        mark_display_continuations(_p)
    fp = profile(pages)
    sect = {1: "section", 2: "subsection", 3: "subsubsection"}
    out: list[str] = []
    pending: list[str] = []
    prev_bottom = None
    for p in pages:
        out.append(f"% ---- page {p.page} ----")
        out.append(r"\newpage")
        _done: set = set()
        for ln in p.lines:
            # A code listing is projected whole, from the grid measured on
            # the page, not line by line through the prose path.
            _lst = listings.listing_of(p, ln)
            if _lst is not None:
                if id(_lst) not in _done:
                    _done.add(id(_lst))
                    _flush_eq(out, pending)
                    pending = []
                    out.append(_listing_tex(_lst, doc_id))
                continue
            lvl = heading_level(ln, fp)
            parts: list[str] = []
            raw: list[str] = []          # the same maths, without the `$`
            only_math = True
            # 739 -- THE NUMBER IS LaTeX'S TO PRINT, NOT OURS.
            #
            # `\begin{equation}` numbers the equation itself, so emitting the
            # page's own `(1)` puts the number in TWICE -- once as text and
            # once by LaTeX, with different values. The markdown path drops
            # the tag glyphs like this and the .tex path never did: a bare
            # `(1)` matches the "operators and numbers" test below, so it was
            # appended to the display body and came out inside the equation.
            #
            # The MARKDOWN does the opposite and shows it, because markdown
            # has no numbering of its own -- see `_tag_of` at the emitter.
            _tagged = {id(g) for g in
                       equation_number(ln, *number_column(p, ln)[::-1])}
            for sp in ln.spans:
                if sp.glyphs and all(id(g) in _tagged for g in sp.glyphs
                                     if g.text.strip()):
                    continue
                if sp.kind == "text":
                    txt = _escape_tex(
                        docmodel._run_text(sp.glyphs, sp.word_gap))
                    # Colour goes in the LaTeX, never in the Markdown --
                    # Markdown has no way to say it, and Mathpix drops it
                    # from the .md for the same reason.
                    cols = {g.color for g in sp.glyphs if g.color}
                    if len(cols) == 1 and txt.strip():
                        txt = (rf"\textcolor[rgb]{{{_tex_color(cols.pop())}}}"
                               rf"{{{txt}}}")
                    # T-0156 — and the FACE the page set it in. See
                    # `_emphasis`: the span is the unit and its glyphs must
                    # agree, exactly as the colour above.
                    if txt.strip():
                        for _cmd in reversed(_emphasis(sp.glyphs)):
                            txt = "%s{%s}" % (_cmd, txt)
                    back = _fill_under(p, sp.rect)
                    if back and txt.strip():
                        txt = (rf"\colorbox[rgb]{{{_tex_color(back)}}}"
                               rf"{{{txt}}}")
                    parts.append(txt)
                    if txt.strip():
                        # an operator or number between maths spans is part
                        # of the display; a word is not
                        if re.fullmatch(r"[-+=<>/(){}\[\],.;:|*!'\d\s]+",
                                        docmodel._run_text(sp.glyphs).strip()):
                            raw.append(docmodel._run_text(sp.glyphs).strip())
                        else:
                            only_math = False
                    continue
                tex = docmodel.span_latex(sp)
                if tex is not None and is_emittable(tex):
                    # The same hazard the markdown path was given in 738, and
                    # the .tex path never got: a span is a FRAGMENT of a line,
                    # so a `\left` whose partner lives in the next span reaches
                    # the document alone. Measured over the 102 page files, 2
                    # of them failed to compile on exactly this --
                    # `$\left[ \tanh\!\Bigl($` opening on one line and
                    # `$\right]$` closing four lines later.
                    parts.append(f"${balance_delims(tex)}$")
                    raw.append(balance_delims(tex))
                else:
                    only_math = False
                    ref = (crop_ref(sp.rect, p) if crop_ref is not None
                           else crop_url(sp.rect, p, doc_id, base, px_per_pt))
                    if not ref:
                        # the crop was not written; say so rather than point
                        # `\includegraphics` at a file that is not there
                        parts.append(
                            rf"% uncropped: {sp.id} {docmodel.span_reason(sp)}")
                    else:
                        parts.append(
                            "\n".join([
                                r"\begin{figure}[H]",
                                rf"  \includegraphics[alt={{}},max width=\textwidth]{{{ref}}}",
                                rf"  % unprojected: {sp.id} {docmodel.span_reason(sp)}",
                                r"\end{figure}",
                            ])
                        )
            body = " ".join(x for x in parts if x)
            # 751 — THE LaTeX PROJECTION HAD NO DISPLAY EQUATIONS AT ALL.
            #
            # Every maths span was emitted as inline `$...$`, so a page whose
            # markdown carries 11 `$$` blocks produced a `.tex` with ZERO
            # display environments -- wzlxjtu-031's first equation reached the
            # file as `$C = \sum ... V_{m}^{s}$` in the middle of a paragraph,
            # with its `(1)` beside it.
            #
            # Markdown cannot express much more than `$$`; LaTeX can say
            # exactly what the page shows, and this is the projection that
            # should. The SAME display test the markdown uses decides it, so
            # the two agree on what a display is.
            if (not lvl and body.strip()
                    and is_display(ln, *column_of(p, ln))):
                # Built from the RAW maths, not by unwrapping the joined
                # string: a display line is usually several spans, so the
                # joined body carries several `$...$` and cannot simply
                # have its delimiters stripped.
                if only_math and raw:
                    # ROWS OF ONE DISPLAY STAY ONE DISPLAY. Emitting an
                    # `equation` per LINE turned wzlxjtu-009's three-row
                    # `S_{AB}/N_{AB}/M^I_{AB}` into three separately numbered
                    # equations, where the markdown keeps it as one `aligned`.
                    # Consecutive display lines with nothing between them and
                    # no vertical gap are rows of the same display.
                    size = max((g.size for g in ln.glyphs), default=10.0)
                    if (pending and prev_bottom is not None
                            and prev_bottom - ln.rect[3] <= 1.5 * size):
                        pending.append(" ".join(raw))
                    else:
                        _flush_eq(out, pending)
                        pending = [" ".join(raw)]
                    prev_bottom = ln.rect[1]
                    continue
            _flush_eq(out, pending)
            pending = []
            if lvl:
                out.append(rf"\{sect[lvl]}{{{body}}}")
            else:
                out.append(body)
        _flush_eq(out, pending)
        pending = []
        out.append("")
    body = "\n".join(out)
    if not preamble:
        return body

    from pdfreader import texpackages
    # A Private Use codepoint is a FONT'S INTERNAL SLOT, not a character: the
    # PDF's ToUnicode said this glyph has no Unicode. No font outside that
    # document has it, so it sets nothing and LaTeX only warns -- the
    # character disappears from the output and nothing says so. Removed here
    # and named in the preamble instead. (HSVA-100jahre, U+F075.)
    body, private = texpackages.strip_private_use(body)
    pkgs = texpackages.packages_for(body)
    if "\\includegraphics" in body and "graphicx" not in pkgs:
        pkgs.append("graphicx")
    # `max width=` is ADJUSTBOX's key, exported into `\includegraphics` by its
    # `export` option -- plain graphicx does not define it, and every crop
    # emitted here uses it:
    #
    #     ! Package keyval Error: max width undefined.
    #
    # Found only by running PDFs from outside the test corpus, because the
    # corpus `.tex` files have their `\includegraphics` lines commented out
    # for inspection and never reached the key. 13 of 18 outside documents
    # failed on it.
    if "max width" in body and "adjustbox" not in pkgs:
        pkgs.append("adjustbox")
    # `[H]` is the `float` package's placement, not LaTeX's own. Every crop is
    # emitted as `\begin{figure}[H]`, so a page carrying one failed to compile
    # with "! LaTeX Error: Unknown float option `H'" -- recoverable, so a PDF
    # still appeared, which is why it went unnoticed. Declared where it is
    # used, on the same condition.
    if "[H]" in body and "float" not in pkgs:
        pkgs.append("float")
    if "lstlisting" in body and "listings" not in pkgs:
        pkgs.append("listings")
    if ("\\definecolor" in body or "\\textcolor" in body
            or "\\colorbox" in body) and "xcolor" not in pkgs:
        pkgs.append("xcolor")
    if unicode_fonts:
        pkgs.append("fontspec")
    # Characters the text font does not have. Prose does not go through
    # `texmap` -- a glyph the PDF names is written out as itself and is
    # DROPPED WITH A WARNING if the font lacks it, which no one reads.
    uni_lines, uni_pkgs, uni_lost = texpackages.unicode_decls(body)
    for name in uni_pkgs:
        if name not in pkgs:
            pkgs.append(name)
    unknown = texpackages.unknown_commands(body)

    # 749 — `twocolumn` WHEN THE PAGE IS TWO COLUMNS.
    #
    # The layout is measured, not guessed: `columns()` finds the text columns
    # on each page and the four documents that declare
    # `\documentclass[twocolumn]{revtex...}` are exactly the ones it reports
    # as two-column. Markdown has no way to say this; LaTeX does, and the
    # `.tex` output is the projection that can carry it.
    #
    # NOT a reconstruction of the author's preamble -- nothing here knows
    # what class or packages the author loaded, and the docmodel does not
    # keep one (its `latex`/`latex_original` pair is macro expansion, which
    # exists precisely so that no author preamble is needed). This is what
    # the PAGE shows, written in the only place that can express it.
    twocol = any(len(columns(p)) > 1 for p in pages)
    head = [r"\documentclass[twocolumn]{article}" if twocol
            else r"\documentclass{article}"]
    for name in pkgs:
        if name == "fontspec":
            # [no-math] so fontspec leaves the maths fonts alone: the symbols
            # projected here were chosen from the document's own TeX maths
            # fonts, and letting fontspec substitute would change them.
            head.append(r"\usepackage[no-math]{fontspec}")
        else:
            head.append(r"\usepackage[export]{adjustbox}" if name == "adjustbox"
                        else rf"\usepackage{{{name}}}")
    head += uni_lines
    head += texpackages.provides_for(body)
    if uni_lost:
        head.append("% WARNING: no translation for, and no font here sets: "
                    + " ".join("U+%04X %s" % (ord(c), c) for c in uni_lost)[:400])
    if private:
        head.append("%% WARNING: %d private-use codepoint(s) removed (a font's "
                    "own slot, not a character): %s"
                    % (len(private),
                       " ".join(sorted({"U+%04X" % ord(c) for c in private}))[:200]))
    if unknown:
        # Surfaced, not shipped: Mathpix output that will not compile is the
        # failure this exists to avoid.
        head.append("% WARNING: commands with no known package: "
                    + " ".join(sorted(r"\\" + u for u in unknown))[:400])
    head.append(r"\begin{document}")
    # A document whose body is only `\newpage` compiles to NOTHING: xelatex
    # says "No pages of output", which reads as a LaTeX fault rather than as
    # "this PDF had no text". Say it on the page instead. (733.)
    if not re.search(r"[^\s\\]", re.sub(r"(?m)^\s*%.*$", "",
                                    re.sub(r"\\newpage|\\clearpage", "", body))):
        body += ("\n\\textbf{No text was read from this PDF.} It has no text "
                 "layer on the pages converted, so there was nothing for a "
                 "glyph reader to project: the page is an image and needs "
                 "OCR.\n")
    return "\n".join(head) + "\n" + body + "\n" + r"\end{document}" + "\n"


#: Line types this classifier can justify from a measurement, in the vocabulary
#: pdfdrill's docmodel modules already read (`table.py` wants `simple_cell`,
#: `header.py` wants `section_header`, `code_listing.py` wants `code`…). A type
#: not listed here is one nothing measures yet; inventing it would produce a
#: Section the document does not contain, and every projection would carry it.
LINE_TYPES = ("text", "math", "equation", "equation_number", "section_header",
              "code", "diagram", "page_info", "title", "rotated_text",
              "authors", "abstract", "caption", "table",
              "footnote")


def _listing_rows(page: PageNode) -> dict:
    """{line index: the Listing it belongs to} for every line inside one.

    `listings.accumulate` measured these on the glyph grid — the monospace cell
    width, the drawn frame, the language. A listing's lines are the one thing
    this program reads BETTER than MathPix (674/676), and they reached pdfdrill
    as undifferentiated prose because nothing carried the fact across.
    """
    rows: dict = {}
    # A LISTING INSIDE A TABLE IS THE TABLE'S. lib:d68e0271bd4d p334 tabulates
    # attribute names in CMTT8 beside CMR7 numbers and words, unruled; eight
    # monospace glyphs on a grid made each block of rows a listing, typed
    # `code`, and rendered whole in typewriter (judge 7fae71f: 22 glyphs
    # typewriter where the page is plain). Measured over the page set, every
    # listing lay wholly inside table regions on that page and on one other
    # (p1521-yahya p1, triples in monospace columns), and outside one on
    # every other page.
    regions = None
    for lst in getattr(page, "listings", None) or []:
        a, b = getattr(lst, "line_start", -1), getattr(lst, "line_end", -1)
        if a < 0 or b < a:
            continue
        if regions is None:
            try:
                regions = [r["rect"] if isinstance(r, dict) else r.rect
                           for r in table_regions(page)]
            except Exception:                            # noqa: BLE001
                regions = []
        # Each line inside SOME region: a table's regions are bands cut at its
        # row breaks, and a block of rows straddles them.
        if regions and all(any(r[0] - 2 <= ln.rect[0] and ln.rect[2] <= r[2] + 2
                               and r[1] - 2 <= ln.rect[1] and ln.rect[3] <= r[3] + 2
                               for r in regions)
                           for ln in page.lines[a:b + 1]):
            continue
        # ONLY THE LISTING'S OWN LINES: `line_start..line_end` is a range in reading order, and a page that sets its
        # source beside what it typesets (fncom-16-1078150 p4: LaTeX in DejaVuSansMono on the left, the formulas on
        # the right) has the other column's lines inside that range. Typed `code`, the maths came out verbatim, its
        # `$` and backslashes as text. A line is the listing's if the listing counted it, lies in its box, or is
        # set mostly in a monospace face (the same page's second block of source lay outside both).
        ids, box = getattr(lst, "ids", None) or set(), getattr(lst, "rect", None)
        for i in range(a, b + 1):
            ln = page.lines[i]
            gs = [g for g in getattr(ln, "glyphs", None) or [] if (g.text or "").strip()]
            mono = bool(gs) and 2 * sum(1 for g in gs if texmap.is_monospace(g.fontname)) > len(gs)
            if (not ids and box is None) or mono or getattr(ln, "id", None) in ids or (box is not None and box[0] - 2 <= ln.rect[0]
                                                          and ln.rect[2] <= box[2] + 2 and box[1] - 2 <= ln.rect[1]
                                                          and ln.rect[3] <= box[3] + 2):
                rows[i] = lst
    return rows


def _rotation_of(ln: LineNode) -> int:
    """The line's rotation in degrees, from the glyph text matrix.

    `(a, b, c, d, e, f)` — `b` and `c` carry the rotation, and for the two
    cases that occur in documents (90 deg either way) their signs decide it.
    Anything else is reported as 0 rather than guessed at: a reader that
    rotates a crop by a wrong angle produces a picture of nothing.
    """
    g = next((g for g in ln.glyphs if g.text.strip()), None)
    if g is None:
        return 0
    a, b, c, d = (g.matrix + (0, 0, 0, 0))[:4]
    if abs(a) < 1e-6 and abs(d) < 1e-6:
        return 90 if b > 0 else 270
    return 0


def _running_lines(pages: list[PageNode]) -> set:
    """{(page number, line index)} for every running header, footer or folio.

    `page_info` in MathPix's vocabulary. On 1107.2723 the line
    `Signal & Image Processing : An International Journal (SIPIJ) Vol.2, No.2,
    June 2011` stands at the top of all 16 pages and became 16 Paragraphs,
    because nothing typed it and `text` becomes prose.

    TWO PROPERTIES, BOTH CHECKABLE WITHOUT READING THE WORDS: the line sits in
    the top or bottom margin band, and its text REPEATS across pages once the
    digits are removed — a folio changes on every page, the rest of the header
    does not. Neither alone is enough: a section heading can open a page, and a
    repeated word can appear mid-column.

    Below three pages this abstains. A line appearing on both pages of a
    two-page document is as likely to be a coincidence as a header, and the
    cost of being wrong is a paragraph deleted from the document.
    """
    if len(pages) < 3:
        return set()
    BAND = 0.15                       # of page height, top and bottom
    seen: dict = {}
    band_lines: list = []
    for p in pages:
        h = p.rect[3] - p.rect[1]
        if h <= 0:
            continue
        top_cut, bot_cut = p.rect[3] - BAND * h, p.rect[1] + BAND * h
        for i, ln in enumerate(p.lines):
            if not ln.glyphs:
                continue
            if not (ln.rect[3] >= top_cut or ln.rect[1] <= bot_cut):
                continue
            raw = docmodel._run_text(ln.glyphs).strip()
            # A bare folio normalises to nothing; it IS page_info, and the
            # repeat test cannot see it because every page differs.
            if raw and re.fullmatch(r"[\d\s.,:/–—-]+|[ivxlcdmIVXLCDM.\s]+", raw):
                band_lines.append(((p.page, i), None))
                continue
            key = re.sub(r"[^a-zäöüß]+", "", raw.lower())
            if len(key) < 6:
                continue              # too short to be evidence of anything
            seen.setdefault(key, set()).add(p.page)
            band_lines.append(((p.page, i), key))
    need = max(3, int(0.6 * len(pages)))
    out = set()
    for where, key in band_lines:
        if key is None or len(seen.get(key, ())) >= need:
            out.add(where)
    # A HEAD WHOSE PAGE NUMBER COUNTS. Board 2103.01507 p118 reads three
    # pages whose first lines are `ARNOLD CONJECTURE AND MORAVA K-THEORY 117`,
    # `118 M. ABOUZAID AND A.J. BLUMBERG`, `... 119`: odd and even heads
    # alternate, so neither repeats on enough pages, and the page holds 22 of
    # ours' 28 letter errors (glyphdrill4-72). The page number is the
    # evidence: the outermost line of a band holds n, and the outermost line
    # of the same band on the next page holds n + 1 (or the previous n - 1),
    # at the same height within half an em.
    def _outer(p, top):
        """(index, line) of the band's outermost line, or (None, None)."""
        cand = [(i, ln) for i, ln in enumerate(p.lines)
                if ln.glyphs and not getattr(ln, "rotated", False)]
        if not cand:
            return None, None
        i, ln = (max if top else min)(cand, key=lambda t: t[1].glyphs[0].baseline)
        h = p.rect[3] - p.rect[1]
        base = ln.glyphs[0].baseline
        if h <= 0 or (top and base < p.rect[3] - BAND * h) or (not top and base > p.rect[1] + BAND * h):
            return None, None
        return i, ln

    def _numbers(ln):
        """The page number a head carries: its FIRST or LAST token, when that
        token is a number (`118 M. ABOUZAID ...`, `... THEORY 117`, an
        article number `92:6 • Fang`). Numbers inside the line are not one:
        lib:7e9f02b4f39f p287's body line `Let q_3 be ...` and lib:
        4035298a0439 p6's table head `Robust04 GOV2` counted up by chance."""
        toks = docmodel._run_text(ln.glyphs).split()
        out = set()
        for tok in toks[:1] + toks[-1:]:
            tok = tok.strip("[](){}.,;•·|*")
            if re.fullmatch(r"\d{1,4}(?::\d{1,4})?", tok):
                out |= {int(x) for x in tok.split(":")}
        return out

    by_no = {p.page: p for p in pages}
    for p in pages:
        for top in (True, False):
            i, ln = _outer(p, top)
            if ln is None:
                continue
            ns = _numbers(ln)
            size = max((g.size for g in ln.glyphs), default=10.0)
            for d in (1, -1):
                q = by_no.get(p.page + d)
                if q is None:
                    continue
                j, other = _outer(q, top)
                if other is None or abs(other.glyphs[0].baseline - ln.glyphs[0].baseline) > 0.5 * size:
                    continue
                if any((n + d) in _numbers(other) for n in ns):
                    out.add((p.page, i))
                    out.add((q.page, j))

    # A BAND LINE ON THE ROW OF A RUNNING LINE IS ONE TOO. Board 1805.01788
    # p3 (glyphdrill4-72): the right head `SIGIR '18, July 8-12, 2018, Ann
    # Arbor, MI, USA` repeats and is typed; the left head, the paper's title,
    # stands on the same baseline across the gutter, appears on fewer pages
    # of a three-page extract than the repeat test needs, and was typed text
    # -- 55 of the page's 95 letter errors. Same baseline (within 0.2 em),
    # side by side (no x overlap), both in the band.
    by_page: dict = {}
    for (pg, i), _ in band_lines:
        by_page.setdefault(pg, []).append(i)
    lines_of = {p.page: p.lines for p in pages}
    # ...AND THE OUTERMOST ROW OF ITS BAND: nothing stands between it and the
    # page edge. lib:44e3840fd17e p378 is an index page; its last entry
    # `Generalized Likelihood Ratio Test, 107` shares a row with the left
    # column's `33`, which the bare-number test calls a folio, while the
    # real folio `355` stands below both.
    pages_of = {p.page: p for p in pages}
    for pg, idx in by_page.items():
        ls = lines_of.get(pg) or []
        p = pages_of[pg]
        mid = 0.5 * (p.rect[1] + p.rect[3])
        known = [ls[i] for i in idx if (pg, i) in out]
        for i in idx:
            if (pg, i) in out:
                continue
            ln = ls[i]
            base = ln.glyphs[0].baseline
            size = max((g.size for g in ln.glyphs), default=10.0)
            top = base > mid
            outer = any(o.glyphs and (o.glyphs[0].baseline > base + 0.2 * size if top
                                      else o.glyphs[0].baseline < base - 0.2 * size)
                        for o in ls if o is not ln)
            if outer:
                continue
            if any(abs(k.glyphs[0].baseline - base) <= 0.2 * size
                   and (k.rect[2] < ln.rect[0] or ln.rect[2] < k.rect[0])
                   for k in known):
                out.add((pg, i))
    return out


def _title_lines(pages: list[PageNode]) -> set:
    """{(page number, line index)} for the document title.

    796 typed a title set on three lines as THREE `Section`s. A title on three
    lines is one title, and MathPix ships it as one `title` line — pdfdrill's
    `_extract_title` already merges consecutive ones, so emitting the type is
    the whole fix.

    Established by: the largest type size on the first page carrying text, and
    the CONSECUTIVE run of lines at that size starting from the first of them.
    Consecutive is what makes it one title rather than every large line on the
    page; the run stops at the first line that is not title-sized, which is the
    authors block or the abstract.

    Abstains when the page has no size contrast — a page set entirely in one
    size has no title to find, and calling its first lines a title would delete
    them from the prose.

    AND ABSTAINS WHEN THE LARGEST LINE OPENS WITH A SECTION NUMBER, because
    then it is a heading and the page has no title. `_front_matter` bounds the
    author block by the first heading AFTER the title, so a heading taken for
    a title makes every line between it and the next heading an `authors`
    line.

    MEASURED on the 24 board-14 extracts: 11 of them are given a title and
    ALL ELEVEN ARE WRONG — every one is a mid-document extract with no title
    on it. Seven open with a section number:

        '3 Hardness of Optimization'          0864 p4        -> 20 `authors`
        '2 EQUITY-OF-ATTENTION FAIRNESS'      1805.01788 p3  ->  4 `authors`
        '5.1.2 GCC'                           RE4B-DE p559   ->  2 `authors`
        '195 Fernsehen macht Gewalt'          lib:008d p272
        '14.4.1 NUT Solution with Dual Mass'  lib:3fe71b p328
        '2 Related work'                      lib:5a5c76 p4
        '2.2 Innovations Needed for '         lib:69bc5c p16

    and the other four do not, so they stay: 'Index', 'Chapter 37',
    'DIETARY NITRATE AND CARDIOVASCULAR …' (84 `authors` lines) and
    'pm :4 34. 44,'. Those need a different rule and are left alone here.

    THE COST IS ASYMMETRIC, which is why the refusal is worth a false one. A
    title refused leaves the line `text`, which is what it already was. A
    heading accepted as a title costs every line after it, up to 84 of them,
    exported in the wrong field. A real title that opens with a number
    ('1000 Genomes …') loses its `title` type and nothing else.
    """
    for p in pages:
        sizes = [line_size(ln) for ln in p.lines if ln.glyphs and not ln.rotated]
        sizes = [s for s in sizes if s > 0]
        if len(sizes) < 4:
            continue
        top = max(sizes)
        body = collections.Counter(round(s, 1) for s in sizes).most_common(1)[0][0]
        if top < 1.15 * body:
            return set()              # no contrast: nothing here is a title
        run, started = set(), False
        #: A section counter: digits, optionally dotted, then a SPACE and a
        #: word. `3D Convolutional …` has no space after the digit and is
        #: therefore not one.
        secnum = re.compile(r"^\s*\d+(?:\.\d+)*\s+\S")
        for i, ln in enumerate(p.lines):
            if not ln.glyphs or ln.rotated:
                continue
            # A line of glyphs that are all whitespace has a size and no
            # text; it neither starts a title nor ends one, so it is passed
            # over rather than swept in. Two of them bracketed 1107.2723's
            # title and arrived as `title` lines with a body of " ".
            if not docmodel._run_text(ln.glyphs).strip():
                continue
            if line_size(ln) >= 0.95 * top:
                if not started and secnum.match(
                        docmodel._run_text(ln.glyphs).strip()):
                    return set()      # a heading, so this page has no title
                run.add((p.page, i))
                started = True
            elif started:
                break                 # the run ended; the rest is not title
        return run
    return set()


#: Headings whose block IS the abstract, by language. A label, not a guess: the
#: line must be a heading already (size rank) AND read as one of these. Extend
#: by adding the word a publisher actually prints, not a translation of it.
_ABSTRACT_LABELS = frozenset({
    "abstract", "zusammenfassung", "kurzfassung", "resume", "resumen",
    "riassunto", "sommario", "sumario", "samenvatting", "streszczenie",
    "sammanfattning", "resumo", "abstrakt", "annotacia",
})


#: The run-in labels that END an abstract. Same contract as
#: `_ABSTRACT_LABELS`: words a publisher PRINTS, extended by adding one, never
#: by translating. Needed because an abstract set without a sized heading has
#: no sized heading to end it either — on sigma26-075 the next real heading is
#: `1 Introduction`, so bounding the abstract by a heading swallowed the
#: keywords and the MSC classification into it (2 lines of 7).
_FRONT_MATTER_ENDERS = frozenset({
    "key words", "keywords", "key-words", "schlagworte", "stichworter",
    "palabras clave", "mots cles", "parole chiave",
    "mathematics subject classification", "msc", "ams subject classification",
    "subject classification", "pacs", "pacs numbers", "classification",
    "acknowledgements", "acknowledgments",
})


#: What a caption's first word can be, by language. As with `_ABSTRACT_LABELS`,
#: these are words a publisher prints — extend by adding one, not by translating.
_CAPTION_LABELS = {
    "table": "table", "tabelle": "table", "tabla": "table", "tabella": "table",
    "tabel": "table", "tabela": "table", "tabell": "table",
    "figure": "figure", "fig": "figure", "abbildung": "figure", "abb": "figure",
    "figura": "figure", "figuur": "figure", "bild": "figure",
}

#: `Table 2:` / `Abbildung 3.1.` / `Fig. 4 –` — a label word, a number, and a
#: separator. The separator matters: without it `Table 2 shows that …` in
#: running prose reads as a caption, and a sentence becomes a figure.
_CAPTION_RE = re.compile(
    # ...or in roman numerals, as REVTeX numbers them: 0802.3344's `TABLE I:` .. `TABLE III:`
    r"^\s*([A-Za-zÄÖÜäöü]+)\s*\.?\s*(\d+(?:[.\-]\d+)*|[IVXL]+)"
    # a table carried over a page break is captioned `Table 560 (continued)`
    # and nothing else (1511.08771 p2709), so `(cont...)` ends a caption too
    r"\s*(?:[-:.\u2013\u2014)]|\(\s*cont[a-z.]*\s*\)\s*$)",
    re.UNICODE)


def _caption_of(ln: LineNode) -> "dict | None":
    """`{"label": "table"|"figure", "number": "2"}` for a caption line, else None."""
    m = _CAPTION_RE.match(docmodel._run_text(ln.glyphs))
    if not m:
        return None
    kind = _CAPTION_LABELS.get(m.group(1).lower().rstrip("."))
    return {"label": kind, "number": m.group(2)} if kind else None


def _rule_clusters(page: PageNode) -> list:
    """Horizontal rules grouped into the bands a table draws.

    A ruled table is its rules: booktabs prints a top, a mid and a bottom, and
    the page carries nothing else of that shape at that width. Grouped by
    shared x-EXTENT first — two columns of tables interleave in y and cannot be
    separated by height alone — then by contiguity within the column.

    The gap that separates two tables is NOT reliably larger than the gap
    inside one: on 1909.00741 page 7 the body of one table is 73pt and the
    space to the next is 73pt too. So this returns candidate bands and lets the
    CAPTION decide which is which, rather than inventing a threshold that page
    already disproves.
    """
    rules = [r for ln in page.lines for r in ln.rules]
    horiz = [r for r in rules
             if (r.rect[2] - r.rect[0]) > 3 * max(r.rect[3] - r.rect[1], 0.1)]
    by_span: dict = {}
    for r in horiz:
        key = (round(r.rect[0] / 6.0), round(r.rect[2] / 6.0))
        by_span.setdefault(key, []).append(r)
    out = []
    for key, rs in by_span.items():
        if len(rs) < 2:
            continue                       # one rule is a separator, not a table
        rs.sort(key=lambda r: -r.rect[3])
        out.append(rs)
    return out


def _modal_leading(page: PageNode) -> float:
    """The page's usual line spacing — the gap a table's rows sit at, and the
    unit a bigger gap is measured against."""
    gaps = [a.rect[3] - b.rect[3]
            for a, b in zip(page.lines, page.lines[1:])
            if a.glyphs and b.glyphs and 0 < a.rect[3] - b.rect[3] < 60]
    if not gaps:
        return 0.0
    rounded = [round(g, 1) for g in gaps]
    return max(set(rounded), key=rounded.count)


def _split_at_double_rules(chain: list) -> list:
    """T-0182 -- tables set one under the other meet at a DOUBLE rule: the
    bottom rule of one and the top rule of the next, 1-4 pt apart
    (lib:d68e0271bd4d p334, six tables chained into one band). Split there
    when both sides keep three distinct rules, so a header's
    `\\hline\\hline` stays inside its table. `chain` is top first."""
    ys = []
    for r in chain:                       # distinct rules: duplicates share a y
        if not ys or abs(ys[-1][1] - r[1]) > 0.3:
            ys.append(r)
    cuts = [i for i in range(1, len(ys)) if 0.8 < ys[i - 1][1] - ys[i][3] < 4.0]
    pieces, start = [], 0
    for i in cuts:
        if i - start >= 3 and len(ys) - i >= 3:
            pieces.append(ys[start:i])
            start = i
    pieces.append(ys[start:])
    return pieces


def _joined_pieces(rules) -> list:
    """Horizontal rules drawn in pieces, one per cell, joined into one rule.

    heldout2 lib:482886358b85 p1 draws every row rule of its grid as four
    pieces (25, 304, 59 and 70 pt) with a 0.5 pt square at each crossing; the
    25 pt piece over the first column was under the band's width floor, so
    the band began at the second column and the column's rows (I-1 .. II-1)
    stayed lines outside the table. Pieces on one y that touch (a gap of at
    most 1 pt, the crossing squares included) are one rule WHERE A COLUMN
    RULE MEETS THE JOINT: heldout2 pomp_2024 p13 cuts the rule under its head
    at a spanner, with no column rule there, and joined it became a full-width
    rule that ended the table after its head. Rules that are not horizontal
    pass through unchanged.
    """
    flat, rest = [], []
    for r in rules:
        (flat if (r[2] - r[0]) >= (r[3] - r[1]) and (r[3] - r[1]) <= 1.5 else rest).append(tuple(r[:4]))
    cols = [r for r in rest if (r[3] - r[1]) > 3.0 and (r[3] - r[1]) > (r[2] - r[0])]

    def _crossed(a, r) -> bool:
        return any(v[0] <= r[0] + 1.0 and v[2] >= a[2] - 1.0
                   and v[1] - a[3] <= 1.5 and a[1] - v[3] <= 1.5 for v in cols)
    flat.sort(key=lambda r: (round(r[1], 1), round(r[3], 1), r[0]))
    out: list = []
    for r in flat:
        if out:
            a = out[-1]
            if (abs(a[1] - r[1]) <= 0.3 and abs(a[3] - r[3]) <= 0.3 and r[0] - a[2] <= 1.0
                    and (r[2] <= a[2] or _crossed(a, r))):
                out[-1] = (a[0], min(a[1], r[1]), max(a[2], r[2]), max(a[3], r[3]))
                continue
        out.append(r)
    return out + rest


def _page_rule_bands(page: PageNode) -> list:
    """T-0182 -- the bands of the page's OWN horizontal rules that a table
    draws: rules sharing an x-extent (to 6 pt), at least two, chained in y.

    From `page.page_rules`, every rule the page draws, not the rules a text
    line kept: on the 34 judged table pages of the three sets, line rules
    found 0 of MathPix's 48 tables, page rules 21 (inkdrill's raster route
    24, the two together 32). Returned as (x0, y0, x1, y1, n_rules), PDF
    points, y up.
    """
    rules = getattr(page, "page_rules", None) or []
    pw = page.rect[2] - page.rect[0]
    ph = page.rect[3] - page.rect[1]
    hz = [r for r in _joined_pieces(rules)
          if (r[2] - r[0]) > 3 * max(r[3] - r[1], 0.1) and (r[2] - r[0]) > 0.08 * pw]
    groups: dict = {}
    for r in hz:
        groups.setdefault((round(r[0] / 6.0), round(r[2] / 6.0)), []).append(r)
    # A TABLE CAPTION JOINS ITS RULES AT ANY DISTANCE: heldout2 pomp_2024 p13's Table 1 runs 600 pt from
    # its top rule (the caption right above it) to its bottom rule, with only the head's rules, cut at a
    # spanner, in between; a quarter page apart, the two were never one band and the table was 40 lines
    # of text. The caption is the anchor here as in `_captioned_table_regions`.
    lead = _modal_leading(page) or 12.0
    caps = [ln.rect for ln in page.lines
            if ln.glyphs and (c := _caption_of(ln)) and c["label"] == "table"]

    def _captioned(upper, lower) -> bool:
        w = upper[2] - upper[0]
        return any(min(c[2], upper[2]) - max(c[0], upper[0]) > 0.4 * min(w, c[2] - c[0])
                   and (0 <= c[1] - upper[3] <= 3 * lead or 0 <= lower[1] - c[3] <= 3 * lead)
                   for c in caps)
    def _holds_only_its_head(chain) -> bool:
        # A CAPTIONED TABLE'S HEAD IS NOT YET THE TABLE: 1511.08771 p2709
        # draws a double rule above and below its one head line, and its
        # closing rule 665 pt further down, under 49 body lines. The band
        # from caption to head rule holds one line; it goes on to the next
        # rule of its width.
        y0, y1 = min(r[1] for r in chain), max(r[3] for r in chain)
        return sum(1 for ln in page.lines
                   if ln.glyphs and ln.rect[1] >= y0 - 2.0 and ln.rect[3] <= y1 + 2.0) <= 1
    def _split_at_captions(chain) -> list:
        # A TABLE CAPTION BETWEEN TWO RULES PARTS TWO TABLES: 830_paper p7
        # sets Table 6 (caption, then rules) 56 pt under Table 5's bottom rule,
        # well inside the quarter-page chain, and the two read as one table
        # that took Table 6's head.
        parts, cur = [], [chain[0]]
        for a, b in zip(chain, chain[1:]):
            if any(b[3] < c[1] and c[3] < a[1]
                   and min(c[2], a[2]) - max(c[0], a[0]) > 0.4 * min(a[2] - a[0], c[2] - c[0])
                   for c in caps):
                parts.append(cur)
                cur = []
            cur.append(b)
        return parts + [cur]
    # COLUMN RULES JOIN TWO RULES AT ANY DISTANCE: eiii_2011 p6 (outside page) rules its station list as a grid
    # whose body rows draw only their column strokes, 16 pt pieces end to end, from the head's rule 650 pt down
    # to the closing one; the band stopped at the head and the table was its head alone. Two column rules running
    # unbroken from one rule to the other make them one table's.
    vert = sorted((r for r in rules if r[2] - r[0] < 1.5 and r[3] - r[1] > 4.0),
                  key=lambda r: (round(r[0], 1), r[1]))
    cols: list = []
    for r in vert:
        c = cols[-1] if cols else None
        if c and abs(c[0] - r[0]) < 0.5 and r[1] - c[3] < 1.0:
            c[3] = max(c[3], r[3])
        else:
            cols.append([r[0], r[1], r[2], r[3]])

    # Inner column rules, three at least, with rows of text standing across them: a page frame's own edges, a
    # side box's two rules (eiii_2011 p47's form) and the frames of two chart panels join rules too, round no rows.
    def _columned(upper, lower) -> bool:
        cs = [c for c in cols if upper[0] + 2.0 < c[0] < upper[2] - 2.0
              and c[1] <= lower[3] + 2.0 and c[3] >= upper[1] - 2.0]
        if len(cs) < 3:
            return False
        inside = [ln for ln in page.lines if ln.glyphs and ln.rect[1] >= lower[3] - 1.0 and ln.rect[3] <= upper[1] + 1.0]
        across = sum(1 for ln in inside
                     if any(any(g.rect[2] <= c[0] for g in ln.glyphs if (g.text or "").strip())
                            and any(g.rect[0] >= c[0] for g in ln.glyphs if (g.text or "").strip()) for c in cs))
        return across >= max(3, 0.5 * len(inside))

    out = []
    for rs in groups.values():
        if len(rs) < 2:
            continue
        rs.sort(key=lambda r: -r[3])
        cur = [rs[0]]
        for r in rs[1:] + [None]:
            if r is not None and (cur[-1][1] - r[3] < 0.25 * ph
                                  or _columned(cur[-1], r)
                                  or ((len(cur) == 1 or _holds_only_its_head(cur))
                                      and _captioned(cur[0], r))):
                cur.append(r)
                continue
            for piece in (q for part in _split_at_captions(cur) for q in _split_at_double_rules(part)):
                if len(piece) >= 2:
                    out.append((min(x[0] for x in piece), min(x[1] for x in piece),
                                max(x[2] for x in piece), max(x[3] for x in piece), len(piece)))
            cur = [r] if r is not None else []
    # ONE TABLE CUT AT ITS COLUMN RULES: a grid whose horizontal rules stop at
    # each vertical one yields side-by-side bands with the same top and
    # bottom (lib:912a9f170ecc p1, two bands 41 pt apart for MathPix's one
    # table).
    merged = True
    while merged:
        merged = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                a, b = out[i], out[j]
                if (abs(a[1] - b[1]) <= 2.0 and abs(a[3] - b[3]) <= 2.0
                        and max(a[0], b[0]) - min(a[2], b[2]) <= 0.1 * pw):
                    out[i] = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]),
                              max(a[3], b[3]), a[4] + b[4])
                    del out[j]
                    merged = True
                    break
            if merged:
                break
    return out


def _uncaptioned_tables(page: PageNode, taken: list) -> list:
    """T-0182 -- a ruled band holding rows is a table, caption or not.

    The caption rule above (`table_regions`) refuses a rule cluster with no
    caption, and the rules it reads are the ones a line kept; together they
    found none of MathPix's 48 tables on the judged pages. A band of the
    page's own rules is a table here when at least TWO text lines sit wholly
    inside it -- one rule pair around one line is a framed note or a
    signature line, not rows.
    """
    caps = [(i, ln, c) for i, ln in enumerate(page.lines)
            if ln.glyphs and (c := _caption_of(ln)) and c["label"] == "table"]
    lead = _modal_leading(page) or 12.0
    out = []
    for x0, y0, x1, y1, n in sorted(_page_rule_bands(page), key=lambda b: -b[3]):
        # TWO RULES WITH NOTHING BETWEEN THEM ARE A BOX, not a table: the top
        # and bottom edge of a framed algorithm or boxed display
        # (lib:c57ac038ae5f p293, both pages). A table draws a rule under its
        # head as well, whole or cut at its column rules (lib:091ad0a64004
        # p129, four pieces).
        if n < 3 and not any(
                r[2] - r[0] > 3 * max(r[3] - r[1], 0.1) and r[2] - r[0] > 6.0
                and y0 + 1.0 < r[1] and r[3] < y1 - 1.0
                and x0 - 2.0 <= r[0] and r[2] <= x1 + 2.0
                for r in (getattr(page, "page_rules", None) or [])):
            continue
        if any(min(x1, t[2]) - max(x0, t[0]) > 0 and min(y1, t[3]) - max(y0, t[1]) > 0
               for t in taken + [o["rect"] for o in out]):
            continue
        # a band inside a figure is the figure's frame or axes (2312.11532
        # p7's three charts), not a table
        if any(d[0] - 2 <= x0 and x1 <= d[2] + 2 and d[1] - 2 <= y0 and y1 <= d[3] + 2
               for d in (page.diagrams or [])):
            continue
        # A line MOSTLY inside the band is a row: the line reader merges a
        # row with what stands beside it (lib:5fd87021b5be p166's first row
        # carries the `6.6.` of the theorem before it), and a line two
        # leadings tall is two rows it merged (lib:8ca48a6a4709 p130).
        # ...or a line MOST OF WHOSE GLYPHS stand in the band: the reader
        # joined lib:8ca48a6a4709 p130's head row `A1(a) A2(a) ...` with the
        # prose line above the top rule (`following values.`); the line
        # crosses the rule, and its head glyphs are the table's.
        def _mostly_in(ln) -> bool:
            gs = [g for g in getattr(ln, "glyphs", None) or [] if (g.text or "").strip()]
            return bool(gs) and sum(1 for g in gs
                                    if x0 - 6.0 <= 0.5 * (g.rect[0] + g.rect[2]) <= x1 + 6.0
                                    and y0 - 2.0 <= 0.5 * (g.rect[1] + g.rect[3]) <= y1 + 2.0) > 0.5 * len(gs)
        inner = [i for i, ln in enumerate(page.lines)
                 if ln.glyphs and ((ln.rect[1] >= y0 - 2.0 and ln.rect[3] <= y1 + 2.0
                                    and min(ln.rect[2], x1 + 6.0) - max(ln.rect[0], x0 - 6.0)
                                    >= 0.6 * (ln.rect[2] - ln.rect[0]))
                                   or _mostly_in(ln))]
        rows = sum(2 if page.lines[i].rect[3] - page.lines[i].rect[1] > 1.6 * lead else 1
                   for i in inner)
        if rows < 2:
            continue
        cap = None
        for ci, cln, c in caps:
            # 0.4 of the NARROWER: pomp_2024 p13's `Table 1.` line is 84 pt over a 498 pt table
            if (min(cln.rect[2], x1) - max(cln.rect[0], x0)
                    > 0.4 * min(x1 - x0, cln.rect[2] - cln.rect[0])
                    and (0 <= cln.rect[1] - y1 <= 3 * lead or 0 <= y0 - cln.rect[3] <= 3 * lead)):
                cap = (ci, c)
                break
        # NO CAPTION, THEN COLUMNS: a ruled band with no table caption is a
        # table only where its rows stand in columns. An algorithm box, a
        # code listing, a title between two rules, a slide head or a plot's
        # frame is one column of text.
        if cap is None and not _column_gutter(page, inner, x0, x1):
            continue
        out.append({"rect": (x0, y0, x1, y1), "rules": [], "lines": inner,
                    "caption_index": cap[0] if cap else None,
                    "caption": cap[1] if cap else None})
    return out


def _column_gutter(page: PageNode, inner: list, x0: float, x1: float) -> bool:
    """T-0182 -- do these rows stand in columns? True when a vertical strip
    at least one em wide runs through the band with at most a fifth of the
    rows inking it (a spanning head may cross it) and at least two rows ink
    both sides of it. Glyphs, not lines: the line reader joins a row's
    cells into one line."""
    rows = []
    texts = []
    sizes = []
    for i in inner:
        gs = [g for g in page.lines[i].glyphs if (g.text or "").strip()]
        if gs:
            rows.append([(g.rect[0], g.rect[2]) for g in gs])
            texts.append([((g.rect[0] + g.rect[2]) / 2, g.text) for g in gs])
            sizes.extend(g.size for g in gs if g.size)
    if len(rows) < 2 or not sizes:
        return False
    em = sorted(sizes)[len(sizes) // 2]
    lo = int(min(a for r in rows for a, _ in r))
    hi = int(max(b for r in rows for _, b in r)) + 1
    if hi - lo < 3 * em:
        return False
    occ = []
    for x in range(lo, hi):
        occ.append(sum(1 for r in rows if any(a <= x + 0.5 <= b for a, b in r)))
    allow = len(rows) // 5
    x = 0
    n = len(occ)
    while x < n:
        if occ[x] > allow:
            x += 1
            continue
        y = x
        while y < n and occ[y] <= allow:
            y += 1
        if y - x >= em:
            gl, gr = lo + x, lo + y
            both = sum(1 for r in rows if any(b <= gl + 0.5 for _, b in r)
                       and any(a >= gr - 0.5 for a, _ in r))
            # a left column of bare integers is an algorithm's or a
            # listing's line numbering (lib:8bf5276a308c p9), not a column
            left = ["".join(t for c, t in tx if c < gl).strip().rstrip(":.")
                    for tx in texts]
            numbering = all(not w or w.isdigit() for w in left)
            if both >= 2 and not numbering:
                return True
        x = y
    return False


#: T-0182 cells: a column gutter is at least this many em of white that at
#: most a fifth of the rows ink (a spanning head may cross it); baselines
#: within this many em are one row.
CELL_GUTTER_EM = 0.6
#: ...and a narrower gutter is a column only where it is aligned (`_aligned_narrow_gutters`)
CELL_NARROW_EM = 0.2
CELL_ROW_EM = 0.4


def _line_base(ln: LineNode) -> float:
    """A line's baseline: the median baseline of its body-size glyphs."""
    gs = [g for g in ln.glyphs if (g.text or "").strip()]
    if not gs:
        return ln.rect[1]
    top = max(g.size for g in gs)
    bs = sorted(g.baseline for g in gs if g.size >= 0.85 * top)
    return bs[len(bs) // 2]


def table_cells(page: PageNode, t: dict) -> list:
    """T-0182 -- a table's cells: its rows (the reader's lines), cut at its columns
    (the white gutters that run through the rows). Each cell is
    `{"row", "col", "col_span", "rect", "glyphs", "lines"}`, PDF points,
    rows top first; `lines` are the indices of the lines its glyphs came from.

    Measured before building, on the judged table pages of the three sets
    (state 145): MathPix's cells found 637 of 996 where we read the table
    (64 %); a wrapped cell is still one row per line here.

    A caption line inside the band stays a line (lib:4333fb33b38b p51's
    `TABLE 2.1 ...` was cut into four cells at the columns under it). A row is
    cut only where it is white itself: a run that crosses a column cut is one
    cell spanning those columns."""
    idx = [i for i in t["lines"]
           if not ((c := _caption_of(page.lines[i])) and c.get("label") == "table")]
    src = {id(g): i for i in idx for g in page.lines[i].glyphs}
    # A GLYPH OUTSIDE THE TABLE'S RULES IS NOT THE TABLE'S: lib:5fd87021b5be
    # p166's theorem number `6.6.` stands left of the rules on the first
    # row's baseline and the reader joined them; its line then is not wholly
    # cells, and stays a line.
    tx0, tx1 = t["rect"][0] - 2.0, t["rect"][2] + 2.0
    # ...nor one above or below them: the prose that a row's line carried in
    # from over the top rule (lib:8ca48a6a4709 p130)
    ty0, ty1 = t["rect"][1] - 2.0, t["rect"][3] + 2.0

    def _in(g):
        return (tx0 <= (g.rect[0] + g.rect[2]) / 2 <= tx1
                and ty0 <= (g.rect[1] + g.rect[3]) / 2 <= ty1)

    gs = [g for i in idx for g in page.lines[i].glyphs if (g.text or "").strip() and _in(g)]
    if not gs:
        return []
    em = sorted(g.size for g in gs)[len(gs) // 2] or 10.0
    # ROWS ARE THE READER'S LINES: a line already holds its fractions and
    # scripts (lib:cf848287cc59 p282's `\tfrac12` and `U^\dagger` became rows
    # of their own when rows were baselines). Lines on one baseline -- a row
    # the reader read as several lines -- share a row.
    lines = sorted((i for i in idx if any((g.text or "").strip() for g in page.lines[i].glyphs)),
                   key=lambda i: -_line_base(page.lines[i]))
    row_of: dict = {}
    rows: list = []
    seps = _row_rules(page, t)
    for i in lines:
        b = _line_base(page.lines[i])
        # A RULED ROW IS THE SPACE BETWEEN TWO RULES: a cell that wraps puts two or three lines there
        # (board lib:d68e0271bd4d p334: 18 lines between 11 rules, MathPix's 10 rows). Without inner
        # rules, lines on one baseline share a row as before.
        slot = sum(1 for s in seps if s > b) if seps else None
        if rows and rows[-1][0] - b <= CELL_ROW_EM * em:
            rows[-1][1].append(i)
        else:
            rows.append([b, [i], slot])
        row_of[i] = len(rows) - 1
    by_row: list = [[] for _ in rows]
    for i in lines:
        by_row[row_of[i]].extend(g for g in page.lines[i].glyphs
                                 if (g.text or "").strip() and _in(g))
    # A RULE THROUGH A LINE PARTS ITS ROWS: the reader joined lib:b5bb54d3f554
    # p163's `x | -2 1 3` and `f(x) | 1/2 ...` into one line (its fractions
    # bridge the two baselines), but the head rule runs between them. Every
    # glyph wholly above the rule is one row, every glyph wholly below the next.
    hz = sorted({round(0.5 * (r[1] + r[3]), 1) for r in (getattr(page, "page_rules", None) or [])
                 if r[2] - r[0] > 3 * max(r[3] - r[1], 0.1)
                 and min(r[2], tx1) - max(r[0], tx0) > 0.5 * (tx1 - tx0)}, reverse=True)
    # the three splits below are a head-rule table's (`_head_rule_tables`), whose reader joined its rows across the
    # rule; in another table they cut maths apart: a root's sign from its bar, an integral from its limits
    head_rule = "col_starts" in t
    if hz:
        nrows, nby = [], []
        for row, rg in zip(rows, by_row):
            parts = [rg]
            for y in hz:
                last = parts[-1]
                up = [g for g in last if g.rect[1] >= y]
                down = [g for g in last if g.rect[3] <= y]
                # a glyph whose box reaches over the rule goes by its centre: 0802.3344 p10's CMSY minus has a box
                # 9 pt tall, and the head line joined to three rows stayed one row
                over = [g for g in last if g.rect[1] < y < g.rect[3]]
                if up and down and (len(up) + len(down) == len(last) or head_rule and len(over) <= 0.05 * len(last)):
                    up += [g for g in over if g.rect[1] + g.rect[3] >= 2 * y]
                    down += [g for g in over if g.rect[1] + g.rect[3] < 2 * y]
                    parts[-1:] = [up, down]
            for part in parts:
                nrows.append(row)
                nby.append(part)
        rows, by_row = nrows, nby
    # ...AND SO DOES A STRIP WHITE ACROSS THE WHOLE ROW, with no bar in it: under its head rule 0802.3344 p10's reader
    # joined three rows of table III into one line (their `\rho` rows align like a display), and the cell read them
    # letter by letter interleaved. A fraction's numerator and denominator have white between them too, and their
    # bar in it.
    bars = [0.5 * (r[1] + r[3]) for r in (getattr(page, "page_rules", None) or [])
            if r[2] - r[0] > 3 * max(r[3] - r[1], 0.1) and tx0 <= r[2] and r[0] <= tx1]
    bars += [0.5 * (r.rect[1] + r.rect[3]) for i in idx for r in page.lines[i].rules]
    nrows, nby = [], []
    for row, rg in (zip(rows, by_row) if head_rule else ()):
        cur, low = [], None
        for g in sorted(rg, key=lambda g: -g.rect[3]):
            if (cur and low - g.rect[3] >= 0.08 * em
                    and not any(g.rect[3] - 0.5 <= y <= low + 0.5 for y in bars)):
                nrows.append(row)
                nby.append(cur)
                cur, low = [], None
            cur.append(g)
            low = g.rect[1] if low is None else min(low, g.rect[1])
        if cur:
            nrows.append(row)
            nby.append(cur)
    if head_rule:
        rows, by_row = nrows, nby
    # ...AND BY BASELINES, where the scripts of one row reach into the next row's boxes (0802.3344 p10's `\rho_{11}`
    # over `\rho_{22}`, 10.4 pt apart): full-size glyphs on two baselines an em apart, no bar between them, are two
    # rows; a script goes with the row it is the script of (a subscript up to half an em under its base's baseline,
    # a superscript 0.15-0.7 em over it).
    nrows, nby = [], []
    for row, rg in (zip(rows, by_row) if head_rule else ()):
        top = max((g.size for g in rg), default=0.0)
        full = sorted({round(g.baseline, 1) for g in rg if g.size >= 0.9 * top}, reverse=True)
        lv: list = []
        for b in full:
            if lv and lv[-1][-1] - b < 0.6 * em:
                lv[-1].append(b)
            else:
                lv.append([b])
        base = [sum(v) / len(v) for v in lv]
        if (len(base) < 2 or any(a - b < 0.8 * em for a, b in zip(base, base[1:]))
                or any(b + 0.5 < y < a - 0.5 for a, b in zip(base, base[1:]) for y in bars)):
            nrows.append(row)
            nby.append(rg)
            continue

        def _level(g):
            if g.size >= 0.9 * top:
                return min(range(len(base)), key=lambda k: abs(base[k] - g.baseline))
            sub = [k for k in range(len(base)) if 0.0 <= base[k] - g.baseline <= 0.5 * em]
            sup = [k for k in range(len(base)) if 0.15 * em <= g.baseline - base[k] <= 0.7 * em]
            for pick in (sub, sup):
                if pick:
                    return min(pick, key=lambda k: abs(base[k] - g.baseline))
            return min(range(len(base)), key=lambda k: abs(base[k] - g.baseline))
        parts: list = [[] for _ in base]
        for g in rg:
            parts[_level(g)].append(g)
        for part in parts:
            if part:
                nrows.append(row)
                nby.append(part)
    if head_rule:
        rows, by_row = nrows, nby
    lo = int(min(g.rect[0] for g in gs))
    hi = int(max(g.rect[2] for g in gs)) + 1
    # THE GUTTERS, MEASURED EXACTLY: how many rows hold ink at x changes only at glyph edges. Sampled at
    # whole points, a gutter of one monospaced advance (board RE4B-DE p559's hex dump: 5.4 pt at 8.97 pt,
    # 0.602 em) covered five samples or six by where it fell, and 16 byte columns read as 8.
    ev: dict = {}
    for r in by_row:
        iv = sorted((g.rect[0], g.rect[2]) for g in r)
        merged: list = []
        for a, b in iv:
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        for a, b in merged:
            ev[a] = ev.get(a, 0) + 1
            ev[b] = ev.get(b, 0) - 1
    allow = len(by_row) // 5
    cuts = []
    n, start = 0, None
    xs = sorted(ev)
    white: list = []                     # the stretches white in EVERY row
    w0 = None
    for x in xs:
        n += ev[x]
        if n == 0 and w0 is None:
            w0 = x
        elif n > 0 and w0 is not None:
            white.append((w0, x))
            w0 = None
        if n <= allow and start is None:
            start = x
        elif n > allow and start is not None:
            if x - start >= CELL_GUTTER_EM * em - 1e-6 and start > xs[0]:
                # A GUTTER THAT A ROW CROSSES is cut where it is white in every row, if it is anywhere wide enough:
                # Baker12PhD p51 (outside page) has one array reaching 40 pt into the gutter before its Description
                # column, and the midpoint fell inside the array
                inner = [(a, b) for a, b in white if start - 1e-6 <= a and b <= x + 1e-6
                         and b - a >= CELL_NARROW_EM * em - 1e-6]
                if inner:
                    a, b = max(inner, key=lambda w: w[1] - w[0])
                    cuts.append((a + b) / 2)
                else:
                    cuts.append((start + x) / 2)
            start = None
    cuts = sorted(cuts + [c for c in _aligned_narrow_gutters(by_row, ev, em) if all(abs(c - k) > 1.0 for k in cuts)])
    # A COLUMN THAT ONE ROW ALONE INKS IS THAT ROW'S WORD SPACES, in a table of three rows or more: Baker12PhD p51's
    # long array `[\cos\theta \sin\theta \sin\theta \cos\theta 0 0]` made two. Of the two cuts round it, the one
    # where that row's own gap is narrower goes (a header row inks every real column, so a real one has two rows).
    while len(by_row) >= 3 and cuts:
        edges0 = [lo] + cuts + [hi + 1]
        lone = None
        def _crosses(row, e):
            # the row runs on over the cut: a glyph across it, or its two sides closer than a cell's gap
            if any(g.rect[0] < e < g.rect[2] for g in row):
                return True
            left = [g.rect[2] for g in row if g.rect[2] <= e]
            right = [g.rect[0] for g in row if g.rect[0] >= e]
            return bool(left and right) and min(right) - max(left) < 0.15 * em

        for c in range(1, len(edges0) - 1):
            who = {r for r, row in enumerate(by_row)
                   if not _crosses(row, edges0[c])
                   and any(edges0[c] <= (g.rect[0] + g.rect[2]) / 2 < edges0[c + 1] for g in row)}
            if len(who) == 1:
                lone = (c, who.pop())
                break
        if lone is None:
            break
        c, r = lone
        row = by_row[r]

        def _gap(e):
            left = [g.rect[2] for g in row if (g.rect[0] + g.rect[2]) / 2 < e]
            right = [g.rect[0] for g in row if (g.rect[0] + g.rect[2]) / 2 >= e]
            return (min(right) - max(left)) if left and right else float("inf")
        bound = [k for k in (c - 1, c) if 0 <= k < len(cuts)]
        cuts.pop(min(bound, key=lambda k: _gap(cuts[k])))
    # ...UNLESS THE TABLE KNOWS ITS COLUMNS: a head-rule table (`_head_rule_tables`) has them from where its head's
    # words and its rows start. 0802.3344 p10's gutter is 4.2 pt, a word space; by gutters the cut fell inside
    # `symmetry | operation`, which `symmetry | along` repeats under it.
    if t.get("col_starts"):
        cuts = [x - 0.5 for x in t["col_starts"]]
    # ...OR ITS COLUMN RULES: a ruled grid draws its columns. eiii_2011 p6 (outside page) has eleven, and four of
    # them hold a page number in one row of five; their gutters ran together and four columns read as one. Each
    # rule cuts only the rows it passes: a spanning head cell above the rules stays one cell.
    span_of: dict = {}
    if not t.get("col_starts"):
        rv = sorted((r for r in (getattr(page, "page_rules", None) or [])
                     if r[2] - r[0] < 1.5 and r[3] - r[1] > 4.0
                     and t["rect"][0] + 2.0 < 0.5 * (r[0] + r[2]) < t["rect"][2] - 2.0    # not the frame
                     and t["rect"][1] - 2.0 <= 0.5 * (r[1] + r[3]) <= t["rect"][3] + 2.0),  # nor another table's
                    key=lambda r: (round(r[0], 1), r[1]))
        chains: list = []
        for r in rv:
            c = chains[-1] if chains else None
            if c and abs(c[0] - r[0]) < 0.5 and r[1] - c[3] < 1.0:
                c[3] = max(c[3], r[3])
            else:
                chains.append([r[0], r[1], r[2], r[3]])
        th = t["rect"][3] - t["rect"][1]
        long_ = [c for c in chains if c[3] - c[1] >= 0.5 * th]
        _white = list(cuts)                    # the white gutters, through every row
        if len(long_) >= 2:
            # ...AS WELL AS ITS GUTTERS: rules may stand between column GROUPS only (2022.coling-1.279 p7, outside
            # page: Type | Benchmark | three models | three models), and the white between the columns of a group
            # still cuts. A gutter is white in every row, so no spanning cell crosses one.
            # Only a gutter with WHITE: a band 0.9 em wide (ink 0.45 em away on each side), within 2.5 em of where the gutters put it, that the ink of
            # every row but one keeps clear of (the one: a head word wider than its column, `NDCG@20` over
            # `MAP@100`'s gutter, lib:4035298a0439 p7, outside page, which the cut leaves whole). The gutter moves to
            # the band: placed by the gutters it fell between `0.5533` and its `***` (0.39 em). Inside one ruled
            # column, the white between a number and its unit is no such band, nor a word space in a cell (eiii_2011
            # p6's grid: 316 cells, 92 with every white cut); coling's columns within a group have 2 em of it.
            _rows_ink = [[(g.rect[0], g.rect[2]) for g in row if (g.text or "").strip()] for row in by_row]
            _h = 0.45 * em

            def _band(x):
                best = None
                for k in range(-50, 51):
                    y = x + k * 0.05 * em
                    blocked = sum(1 for ink in _rows_ink if any(a - _h < y < b + _h for a, b in ink))
                    if blocked <= 1 and (best is None or abs(y - x) < abs(best - x)):
                        best = y
                return best

            gutters = []
            for x in cuts:
                if any(abs(x - 0.5 * (c[0] + c[2])) <= 0.6 * em for c in long_):
                    continue
                # where no ink at all comes within 0.45 em the gutter stands as it is; only elsewhere it moves. A
                # narrower band cut a head table of five rows between its words (EMNLP101 p9, outside page: `ECB |
                # Dataset`, and the cells fell back to whole lines).
                _clear = not any(a - _h < x < b + _h for ink in _rows_ink for a, b in ink)
                y = x if _clear else _band(x)
                # ...and not the white a rule already cuts: ink between it and every rule, in a row the gutter cuts
                # (eiii p6's one ink between them is its head's `verfügbar`, across the gutter)
                cut_rows = [ink for ink in _rows_ink if y is not None and not any(a - _h < y < b + _h for a, b in ink)]
                if y is not None and all(any(min(y, r) < 0.5 * (a + b) < max(y, r) for ink in cut_rows for a, b in ink)
                                         for r in (0.5 * (c[0] + c[2]) for c in long_)):
                    gutters.append(y)
            cuts = []
            for c in sorted(long_, key=lambda c: c[0]):
                x = 0.5 * (c[0] + c[2])
                # a DOUBLE rule is one cut: its two strokes 2 pt apart made an empty column in every row (lib:2023a78eb00d
                # p263, outside page: `dimensions || subquotients`)
                if not cuts or x - cuts[-1] > 0.6 * em:
                    cuts.append(x)
                    span_of[x] = (c[1], c[3])
                else:
                    y0, y1 = span_of[cuts[-1]]
                    span_of[cuts[-1]] = (min(y0, c[1]), max(y1, c[3]))
            cuts = sorted(cuts + gutters)
            # ...AND A RULE CUTS A ROW ABOVE OR BELOW IT where the white is a gutter through that row too: a head row
            # set over vertical rules that start under it (lib:2023a78eb00d p263, outside page: `Abelian inner ideals |
            # dimensions | subquotients | TKK algebras` read as one cell). A head cell spanning the columns crosses
            # that white, and stays one cell.
            for x in list(span_of):
                if any(abs(w - x) <= 0.6 * em for w in _white):
                    del span_of[x]
    edges = [lo] + cuts + [hi + 1]

    def col_of(v):
        return max(c for c in range(len(edges) - 1) if edges[c] <= v)

    # ...WITHIN ONE RULED SLOT, a row that starts no first-column cell continues the row above: that is a
    # wrapped cell. A row that does start one is a row of its own, so a booktabs group between two
    # \midrule's stays its rows (heldout2 2024.emnlp-main.153 p6: one row of 20 930 930 812 ...).
    if seps and len(edges) > 2:
        merged: list = []
        for r, row in enumerate(by_row):
            starts = any(col_of((g.rect[0] + g.rect[2]) / 2) == 0 for g in row)
            if merged and not starts and rows[r][2] == merged[-1][0]:
                merged[-1][1].extend(rows[r][1])
                merged[-1][2].extend(row)
            else:
                merged.append([rows[r][2], list(rows[r][1]), list(row)])
        rows = [[None, m[1], m[0]] for m in merged]
        by_row = [m[2] for m in merged]

    out = []
    for r, row in enumerate(by_row):
        # runs per LINE, then the runs of one column joined across the row's lines, top line first
        runs: list = []
        for i in rows[r][1]:
            mine = sorted((g for g in row if src.get(id(g)) == i), key=lambda g: g.rect[0])
            if not mine:
                continue
            lr = [[mine[0]]]
            for g in mine[1:]:
                prev = lr[-1][-1]
                crosses = any(prev.rect[2] <= e <= g.rect[0]
                              and (e not in span_of
                                   or span_of[e][0] - 1.0 <= 0.5 * (g.rect[1] + g.rect[3]) <= span_of[e][1] + 1.0)
                              for e in cuts)
                if crosses and g.rect[0] - prev.rect[2] >= 0.15 * em:
                    lr.append([g])
                else:
                    lr[-1].append(g)
            for run in lr:
                span = (col_of((run[0].rect[0] + run[0].rect[2]) / 2), col_of((run[-1].rect[0] + run[-1].rect[2]) / 2))
                same = next((x for x in runs if x[0] == span), None)
                if same:
                    same[1].extend(run)
                else:
                    runs.append((span, run))
        runs = [run for _, run in sorted(runs, key=lambda x: x[0])]
        for run in runs:
            c0 = col_of((run[0].rect[0] + run[0].rect[2]) / 2)
            c1 = col_of((run[-1].rect[0] + run[-1].rect[2]) / 2)
            out.append({"row": r, "col": c0, "col_span": c1 - c0 + 1, "glyphs": run,
                        "lines": sorted({src[id(g)] for g in run if id(g) in src}),
                        "rect": (min(g.rect[0] for g in run), min(g.rect[1] for g in run),
                                 max(g.rect[2] for g in run), max(g.rect[3] for g in run))})
    return out


def _aligned_narrow_gutters(by_row: list, ev: dict, em: float) -> list:
    """Gutters narrower than CELL_GUTTER_EM that are still columns: white in EVERY row, and what stands right
    of them starts at one x (or what stands left of them ends at one x) in at least 0.8 of at least three rows.
    board lib:d68e0271bd4d p334 sets `209 QUIZ`, `100 DC` and `+ CMP*` one word space apart, and MathPix reads
    each as two columns; a word space inside a cell falls at a different x in every row and is not aligned."""
    out = []
    n, start = 0, None
    xs = sorted(ev)
    for x in xs:
        n += ev[x]
        if n == 0 and start is None:
            start = x
        elif n > 0 and start is not None:
            w = x - start
            if CELL_NARROW_EM * em <= w < CELL_GUTTER_EM * em - 1e-6 and start > xs[0]:
                rights, lefts, words, both = [], [], 0, 0
                for r in by_row:
                    rg = sorted((g for g in r if g.rect[0] >= x - 1e-6), key=lambda g: g.rect[0])
                    ls = [g.rect[2] for g in r if g.rect[2] <= start + 1e-6]
                    if rg and ls:
                        both += 1
                        rights.append(rg[0].rect[0])
                        lefts.append(max(ls))
                        head = "".join((g.text or "") for g in rg[:2])
                        words += len(head) >= 2 and head[:2].isalpha()
                # ...AND A WORD STARTS THERE: a unit after right-aligned numbers (heldout a66626da9d06 p197's
                # `85 %`) or an exponent's digit (4333fb33b38b p51's `-7e - 4`) is aligned too, and one cell
                # ...AND THE ALIGNED EDGE IS THE GUTTER'S OWN: Baker12PhD p51 (outside page) sets one long array
                # `[\cos\theta \sin\theta ...]` in one row, and each of its word spaces is white in every row; what
                # stands right of them in the other rows is the next column, 40 pt on, aligned with itself. Cut
                # there, the array went to five columns and the grid fell under half full: no cells at all.
                if both >= 3 and words >= 0.8 * both:
                    def aligned(v, at):
                        m = sorted(v)[len(v) // 2]
                        return sum(abs(a - m) <= 0.6 for a in v) >= 0.8 * len(v) and abs(m - at) <= 0.6
                    if aligned(rights, x) or aligned(lefts, start):
                        out.append((start + x) / 2)
            start = None
    return out


def _row_rules(page: PageNode, t: dict) -> list:
    """the y of a table's inner horizontal rules that run across at least 0.6 of it (a `\\cmidrule` under a
    spanner does not end a row), top first; [] when it draws fewer than two"""
    x0, y0, x1, y1 = t["rect"]
    w = x1 - x0
    ys = sorted({round((r[1] + r[3]) / 2, 1) for r in (getattr(page, "page_rules", None) or [])
                 if r[2] - r[0] >= 0.6 * w and (r[3] - r[1]) < 2.0 and min(r[2], x1) - max(r[0], x0) >= 0.6 * w
                 and y0 + 1.0 < (r[1] + r[3]) / 2 < y1 - 1.0}, reverse=True)
    return ys if len(ys) >= 2 else []


def table_regions(page: PageNode) -> list:
    """The page's tables: the captioned ones (below), then the ruled bands
    no caption names (T-0182). A captioned region narrower than a tenth of
    the page is a cluster of VERTICAL rules read as a table -- on
    lib:cf848287cc59 p282 two strips 11 pt wide beside the real table -- and
    gives way to the page's ruled band."""
    pw = page.rect[2] - page.rect[0]
    out = [t for t in _captioned_table_regions(page)
           if t["rect"][2] - t["rect"][0] >= 0.1 * pw]
    out = out + _uncaptioned_tables(page, [t["rect"] for t in out])
    out = out + _crossed_rule_tables(page, [t["rect"] for t in out])
    return out + _head_rule_tables(page, [t["rect"] for t in out])


def _head_rule_tables(page: PageNode, taken: list) -> list:
    r"""A table whose one rule is the rule under its head, with its caption beside it.

    `head \\ \hline rows` and nothing else, the caption below: 0802.3344's tables I-III. No band of two rules
    (`_uncaptioned_tables`), no column rule (`_crossed_rule_tables`), and `_captioned_table_regions` looks for a
    caption's rules BELOW it, so table I's caption took table II's rule and found one, not two: the rows read as
    prose lines. The rule alone says nothing -- a rule under a heading, a footnote rule. With a head line just above
    it, two rows at least in one band under it, a table's caption within three leadings of either end and columns
    through the rows, it is a table."""
    rules = getattr(page, "page_rules", None) or []
    caps = [(i, ln, c) for i, ln in enumerate(page.lines)
            if ln.glyphs and (c := _caption_of(ln)) and c["label"] == "table"]
    if not caps or not rules:
        return []
    lead = _modal_leading(page) or 12.0
    flat = [r for r in rules if r[2] - r[0] >= 40.0 and r[3] - r[1] <= 1.5]
    out: list = []
    for h in sorted(flat, key=lambda r: -r[3]):
        x0, x1, hy = h[0], h[2], 0.5 * (h[1] + h[3])
        if any(min(x1, t[2]) - max(x0, t[0]) > 0 and t[1] - 2.0 <= hy <= t[3] + 2.0
               for t in taken + [o["rect"] for o in out]):
            continue
        if any(d[0] - 2 <= x0 and x1 <= d[2] + 2 and d[1] - 2 <= hy <= d[3] + 2 for d in (page.diagrams or [])):
            continue

        def _within(ln) -> bool:
            gs = [g for g in getattr(ln, "glyphs", None) or [] if (g.text or "").strip()]
            return bool(gs) and sum(1 for g in gs if x0 - 6.0 <= g.rect[0] and g.rect[2] <= x1 + 6.0) >= 0.8 * len(gs)
        lines = sorted((i for i, ln in enumerate(page.lines) if ln.glyphs and _within(ln)),
                       key=lambda i: -page.lines[i].rect[3])
        ink = {i: [g for g in page.lines[i].glyphs if (g.text or "").strip()] for i in lines}
        # by glyphs, not lines: on p10 the reader joined the head and three rows into one line across the rule
        head = [i for i in lines if any(0.0 <= g.rect[1] - h[3] <= 0.8 * lead for g in ink[i])]
        if not head:
            continue
        rows, undergs, edge = [], [], h[1]
        for i in lines:
            under = [g for g in ink[i] if g.rect[3] <= h[1] + 1.0]
            if not under:
                continue
            ln = page.lines[i]
            if edge - max(g.rect[3] for g in under) > 1.6 * lead or _caption_of(ln):
                break
            # another rule under the head makes it a ruled band, the other detectors' case
            if any(r is not h and r[2] - r[0] >= 40.0 and r[3] - r[1] <= 1.5 and ln.rect[1] <= r[1] <= edge
                   and min(r[2], x1) - max(r[0], x0) > 0 for r in flat):
                rows = []
                break
            rows.append(i)
            undergs += under
            edge = min(g.rect[1] for g in under)
        # rows are the baselines of full-size glyphs half a leading apart; a script's baseline is none
        full = sorted({round(g.baseline, 1) for g in undergs
                       if g.size >= 0.9 * max((x.size for x in undergs), default=0.0)}, reverse=True)
        if sum(1 for a, b in zip(full, full[1:]) if a - b >= 0.5 * lead) < 1:
            continue
        rows = [i for i in rows if i not in head]
        top, bot = max(page.lines[i].rect[3] for i in head), edge
        # the nearest caption no table holds yet: table I's caption stands 15 pt over table II's head
        used = {o["caption_index"] for o in out}
        near = [(min(d for d in (bot - cln.rect[3], cln.rect[1] - top) if d >= 0), ci, c) for ci, cln, c in caps
                if ci not in used
                and min(cln.rect[2], x1) - max(cln.rect[0], x0) > 0.4 * min(x1 - x0, cln.rect[2] - cln.rect[0])
                and (0 <= bot - cln.rect[3] <= 3 * lead or 0 <= cln.rect[1] - top <= 3 * lead)]
        cap = min(near, key=lambda t: t[0])[1:] if near else None
        inner = head + rows
        if cap is None:
            continue
        # COLUMNS: a gutter, or a row that starts in the table's middle where a word of the head starts. REVTeX sets
        # its columns 4.2 pt apart (0802.3344 p10), half an em, and the gutter test asks for one; but there five rows
        # start at x 276.0, where `implied conditions` does.
        hg = sorted((g for i in head for g in ink[i] if 0.0 <= g.rect[1] - h[3] <= 0.8 * lead), key=lambda g: g.rect[0])
        em = max((g.size for g in hg), default=lead)
        starts = [g.rect[0] for k, g in enumerate(hg) if k == 0 or g.rect[0] - hg[k - 1].rect[2] > 0.15 * em]
        left = min(g.rect[0] for g in hg) if hg else x0
        firsts = [min(g.rect[0] for g in ink[i]) for i in rows if ink[i]]
        cols = sorted({s0 for s0 in starts if s0 > left + 2 * em and any(abs(f - s0) <= 1.0 for f in firsts)})
        if not cols and not _column_gutter(page, inner, x0, x1):
            continue
        out.append({"rect": (min(x0, min(page.lines[i].rect[0] for i in inner)), bot,
                             max(x1, max(page.lines[i].rect[2] for i in inner)), top),
                    "rules": [], "lines": inner, "caption_index": cap[0], "caption": cap[1],
                    # the columns the head and the rows agree on; a word space is as wide as their gutter
                    "col_starts": cols})
    return out


def _crossed_rule_tables(page: PageNode, taken: list) -> list:
    """A head rule crossed by a column rule is a table, with no frame at all.

    A truth table or a value table is often drawn with ONE horizontal rule
    under its head and one (or a double) vertical rule after its label column,
    and nothing else (lib:840d3e7b6fef p242's two truth tables,
    lib:b5bb54d3f554 p163's `x | -2 1 3` over `f(x) | ...`). No band of two
    horizontal rules exists, so `_uncaptioned_tables` never sees it. The
    region is the horizontal rule's width by the vertical rule's height; it is
    a table when a line stands on each side of the head rule inside it.
    """
    rules = getattr(page, "page_rules", None) or []
    vert = sorted((r for r in rules if r[2] - r[0] < 1.0 and r[3] - r[1] > 4.0),
                  key=lambda r: (round(r[0], 1), r[1]))
    cols: list = []                          # a column rule: its pieces chained in y
    for r in vert:
        c = cols[-1] if cols else None
        if c and abs(c[0] - r[0]) < 0.5 and r[1] - c[3] < 1.0:
            c[3] = max(c[3], r[3])
        else:
            cols.append([r[0], r[1], r[2], r[3]])
    out: list = []
    for h in sorted((r for r in rules if r[2] - r[0] > 3 * max(r[3] - r[1], 0.1)
                     and r[2] - r[0] >= 40.0), key=lambda r: -r[3]):
        hy = 0.5 * (h[1] + h[3])
        cross = [c for c in cols if h[0] + 2.0 < c[0] < h[2] - 2.0
                 and c[1] - 1.0 <= hy <= c[3] + 1.0 and c[3] - hy > 4.0 and hy - c[1] > 4.0]
        if not cross:
            continue
        x0, x1 = h[0], h[2]
        y0, y1 = min(c[1] for c in cross), max(c[3] for c in cross)
        if any(min(x1, t[2]) - max(x0, t[0]) > 0 and min(y1, t[3]) - max(y0, t[1]) > 0
               for t in taken + [o["rect"] for o in out]):
            continue
        if any(d[0] - 2 <= x0 and x1 <= d[2] + 2 and d[1] - 2 <= y0 and y1 <= d[3] + 2
               for d in (page.diagrams or [])):
            continue
        # most of a line's GLYPHS inside, not most of its width: a row with
        # its display's number far out right (840d p242's `(7.18)`) is a row
        def _inside(ln) -> bool:
            gs = [g for g in getattr(ln, "glyphs", None) or [] if (g.text or "").strip()]
            return bool(gs) and sum(1 for g in gs if x0 - 6.0 <= g.rect[0] and g.rect[2] <= x1 + 6.0) \
                >= 0.6 * len(gs)
        inner = [i for i, ln in enumerate(page.lines)
                 if ln.glyphs and y0 - 3.0 <= 0.5 * (ln.rect[1] + ln.rect[3]) <= y1 + 3.0
                 and _inside(ln)]
        gs = [g for i in inner for g in page.lines[i].glyphs
              if (g.text or "").strip() and x0 - 6.0 <= g.rect[0] and g.rect[2] <= x1 + 6.0]
        # a line on each side of the head rule: a head over a body
        if not (any(g.rect[1] > hy for g in gs) and any(g.rect[3] < hy for g in gs)):
            continue
        out.append({"rect": (x0, y0, x1, y1), "rules": [], "lines": inner,
                    "caption_index": None, "caption": None})
    return out


def _captioned_table_regions(page: PageNode) -> list:
    """The tables on this page: each a rectangle, its rules, and its caption.

    THE CAPTION IS THE ANCHOR, because the rules alone cannot say where one
    table ends and the next begins. On 1909.00741 page 7 the body of a table is
    73pt tall and the space to the next table is also 73pt: any threshold that
    splits them splits the body too. A caption does not have that problem — it
    names its table, and the next caption in the same column bounds it.

    Caption ABOVE or BELOW, because both are printed: a table caption sits
    above in most styles and a figure caption below, and a reader that assumes
    one loses the other. The caption taken is the NEAREST one in the column,
    on whichever side, that no closer rule separates from the table.

    A rule cluster with no caption yields no table. It is a rule cluster — a
    form, a letterhead, a signature line — and calling it a table would put an
    empty `tabular` into every projection of a letter.
    """
    clusters = _rule_clusters(page)
    if not clusters:
        return []
    caps = [(i, ln, c) for i, ln in enumerate(page.lines)
            if ln.glyphs and (c := _caption_of(ln)) and c["label"] == "table"]
    if not caps:
        return []
    out = []
    for rs in clusters:
        x0 = min(r.rect[0] for r in rs); x1 = max(r.rect[2] for r in rs)
        # captions in THIS column — x-overlap, not containment: a caption often
        # runs a little wider or narrower than the rules it names.
        col = [(i, ln, c) for i, ln, c in caps
               if min(ln.rect[2], x1) - max(ln.rect[0], x0) > 0.4 * (x1 - x0)]
        if not col:
            continue
        # ORDER, not the caption's own band. A caption line is often MERGED
        # with the table's header row — on 1909.00741 page 7 the line reading
        # `Table 2: Pool CL: Conservative AssessmentSystem Precisio…` is 37pt
        # tall and swallows the rules it should sit above. Its TOP is still
        # exactly where the table begins, so each caption owns the rules
        # between its own top and the next caption's top.
        col.sort(key=lambda t: -t[1].rect[3])
        for k, (ci, cln, c) in enumerate(col):
            # THE RULES SAY A TABLE IS HERE; THE CAPTIONS BOUND IT. Taking the
            # rules' own extent gave a rectangle 11.4pt tall — the band between
            # toprule and midrule — while the body sat 40pt below it, outside.
            # The band that contains a table is from its caption down to the
            # next caption in the column, and the rules inside that band are
            # what makes it a table rather than a paragraph.
            top_y = cln.rect[3]
            nxt = col[k + 1][1].rect[3] if k + 1 < len(col) else -1e9
            mine = [r for r in rs if nxt < r.rect[3] <= top_y]
            if len(mine) < 2:
                continue
            top = top_y
            # CONTAINED in this column, not merely overlapping it. The line
            # reader merges a two-column row into ONE full-width line, and such
            # a line overlaps a 240pt column by its whole width — so an overlap
            # test admitted it and the table came out 506pt wide, spanning both
            # columns. A line wider than the rules it sits under is not a row
            # of that table.
            band = [ln for ln in page.lines
                    if ln.glyphs and ln.rect[3] <= top and ln.rect[1] > nxt
                    and ln.rect[0] >= x0 - 6.0 and ln.rect[2] <= x1 + 6.0]
            band.sort(key=lambda ln: -ln.rect[3])
            # AND IT ENDS AT A GAP, not at the next caption. The next caption
            # can be most of a page away — Table 4's is 285pt below it — and a
            # band that runs that far swallows whatever sits between. A table
            # ends where its rows stop, which is the first vertical gap wider
            # than twice the leading.
            lead = _modal_leading(page) or 12.0
            inner = []
            for ln in band:
                if inner and inner[-1].rect[1] - ln.rect[3] > 2.0 * lead:
                    break
                inner.append(ln)
            last_rule = min(r.rect[1] for r in mine)
            bot = min([last_rule] + [ln.rect[1] for ln in inner])
            # PER TABLE, never back into the cluster. Widening `x0`/`x1`
            # themselves carried one table's extent into every later table in
            # the same cluster: Table 4 came out 506pt wide, spanning both
            # columns, because an earlier table had already stretched them.
            tx0 = min([x0] + [ln.rect[0] for ln in inner]) if inner else x0
            tx1 = max([x1] + [ln.rect[2] for ln in inner]) if inner else x1
            out.append({"rect": (tx0, bot, tx1, top), "rules": mine,
                        "caption_index": ci, "caption": c,
                        "lines": [page.lines.index(ln) for ln in inner]})
    return out


#: T-0156 — the longest an author block may be, in lines. MEASURED: the real
#: blocks in reach are 5 lines (0864 page 1), 4 (1805.01788 page 1) and 2
#: (`tests/test_line_types.py::TestFrontMatter`); the two runaway ones are 10
#: and 84. Any value in 5..9 answers the same on that population, and a real
#: block longer than this loses its `authors` type and stays `text`, which is
#: what it was before the type existed.
_AUTHORS_MAX = 8


def _front_matter(pages: list[PageNode], fp, titles: set, running: set) -> tuple:
    """({authors lines}, {abstract lines}) — both bounded, or neither.

    These two are the reason `title` was worth doing first: each is defined by
    what SURROUNDS it, and the title is the upper bound.

    `authors` runs from the line after the title to the first heading on that
    page. `abstract` runs from the line after a heading that READS as an
    abstract label to the next heading. Both stop at something measured.

    AND BOTH ABSTAIN WHEN THE BOUND IS MISSING. A front matter with no heading
    after the title has no measurable end to its author block, and taking "the
    rest of the page" would swallow the first section of the paper. Absent is
    the correct answer; `text` is what those lines already were.

    The abstract LABEL stays `section_header`. The heading is not the abstract,
    it names it, and a consumer that wants the heading gone can drop it —
    a consumer that needs it back cannot invent it.

    AND AN AUTHOR BLOCK IS SHORT. "The first heading after the title" is a
    weak bound: where the next heading is far down the page the block
    swallows everything between. lib:88d76967110e p170 exported EIGHTY-FOUR
    lines as `authors`, beginning "In 2006 Larsen et al. tested the effects
    of …", which is body prose.

    MEASURED, author-block length:

        lib:88d76967110e p170   84 lines    body prose
        lib:025faeafae2f p153   10 lines    body prose
        0864 page 1              5 lines    a REAL author block
        1805.01788 page 1        4 lines    a REAL author block
        `TestFrontMatter`        2 lines    a REAL author block

    so a block longer than `_AUTHORS_MAX` lines is not one, and the whole
    block is refused rather than truncated at an arbitrary line. The failure
    mode is benign and is the one this function already documents: the lines
    stay `text`, which is what they were.

    THE MARGIN WAS TRIED FIRST AND IS WRONG. An author block is centred on
    the two real title pages in reach — 1805.01788 page 1 has its author
    lines at x 238..388 against a margin of 186, and 0864 page 1 at 431..708
    against 190, so 0 of 4 and 0 of 5 start at the margin while 80 of 84 of
    lib:88d76967110e p170's do. It separates those perfectly and still
    breaks, because a FLUSH-LEFT front matter sets its authors AT the margin:
    `tests/test_line_types.py::TestFrontMatter` is exactly that document, and
    the margin rule deleted its author block. Two positives were not enough
    to see that; the suite was.

    """
    if not pages:
        return set(), set()
    page = next((p for p in pages if any(ln.glyphs for ln in p.lines)), None)
    if page is None:
        return set(), set()

    def is_heading(i: int, ln) -> bool:
        return bool(ln.glyphs and not ln.rotated
                    and (page.page, i) not in running
                    and (page.page, i) not in titles
                    and heading_level(ln, fp))

    idx = [i for i, ln in enumerate(page.lines)
           if ln.glyphs and docmodel._run_text(ln.glyphs).strip()]
    title_pos = [i for i in idx if (page.page, i) in titles]
    headings = [i for i in idx if is_heading(i, page.lines[i])]

    # 882 — AN ABSTRACT LABEL WITH NO FONT EVIDENCE AT ALL.
    #
    # The rule below bounds the author block by the first HEADING after the
    # title. SIGMA sets its abstract label as `Abstract.` in the body font, at
    # body size, not bold, run into the first sentence — so `heading_level` is
    # 0 and `runin_heading` is 0 (checked on sigma26-075, body CMR10 10.9 pt).
    # The first real heading is `1 Introduction`, pages down, and the author
    # block swallowed the whole abstract: five lines of it exported as
    # `authors`, which is not a near miss, it is the wrong field.
    #
    # So the label is read as a WORD, which is what `_ABSTRACT_LABELS` already
    # is — "a label, not a guess". The word must OPEN the line and be followed
    # by a period or a colon: that is what distinguishes the publisher's
    # `Abstract.` from a sentence that happens to begin "Abstract ideas …".
    # No font claim is made, because there is none to make.
    runin_abstract = None
    if title_pos:
        for i in (x for x in idx if x > max(title_pos)):
            m = re.match(r"\s*([A-Za-zÄÖÜäöüßа-я]+)\s*[.:]",
                         docmodel._run_text(page.lines[i].glyphs))
            if m and m.group(1).lower() in _ABSTRACT_LABELS:
                runin_abstract = i
                break

    authors: set = set()
    if title_pos:
        after = [i for i in idx if i > max(title_pos)]
        stop = next((h for h in headings if h > max(title_pos)), None)
        # Whichever bound comes FIRST. A run-in abstract label is as real an
        # end to the author list as a heading is, and on this layout it is the
        # only one that arrives before the body of the paper.
        if runin_abstract is not None:
            stop = runin_abstract if stop is None else min(stop, runin_abstract)
        if stop is not None:                      # bounded below by a heading
            block = {(page.page, i) for i in after if i < stop
                     and (page.page, i) not in running}
            # ...AND IT HAS TO BE SHORT. See this function's docstring: a
            # block of 84 lines is the body of the page, not an author list,
            # and the whole block is refused rather than cut at an arbitrary
            # line.
            authors = block if len(block) <= _AUTHORS_MAX else set()

    abstract: set = set()
    if runin_abstract is not None:
        nxt = next((h for h in headings if h > runin_abstract), None)
        # INCLUSIVE of the label line, unlike the sized-heading case below.
        # There the heading is a line of its own and stays `section_header` —
        # "the heading is not the abstract, it names it". Here the label is the
        # first few glyphs OF the abstract's first sentence, so excluding its
        # line would drop the sentence with it.
        end = nxt if nxt is not None else max(idx) + 1
        # …and ended by the next run-in label, whichever comes first. The
        # keywords and the MSC classification sit between the abstract and the
        # first heading and are set the same way: a label, a colon, a run-on
        # list. Without this the abstract ran to `1 Introduction` and took
        # both with it.
        for i in (x for x in idx if x > runin_abstract):
            m = re.match(r"\s*([A-Za-zÄÖÜäöüßа-я][A-Za-zÄÖÜäöüßа-я \-]{1,40}?)\s*[.:]",
                         docmodel._run_text(page.lines[i].glyphs))
            if m and " ".join(m.group(1).lower().split()) in _FRONT_MATTER_ENDERS:
                end = min(end, i)
                break
        abstract = {(page.page, i) for i in idx if runin_abstract <= i < end
                    and (page.page, i) not in running}
        return authors, abstract

    for h in headings:
        text = re.sub(r"[^a-zäöüßа-я]+", "",
                      docmodel._run_text(page.lines[h].glyphs).lower())
        if text not in _ABSTRACT_LABELS:
            continue
        nxt = next((x for x in headings if x > h), None)
        if nxt is None:
            break                                 # no end: do not guess one
        abstract = {(page.page, i) for i in idx if h < i < nxt
                    and (page.page, i) not in running}
        break
    return authors, abstract


def _footnote_lines(pages: list[PageNode], running: set) -> set:
    """{(page, line index)} for the footnote block at the foot of a page.

    A footnote is not where its MARKER is. The marker sits mid-paragraph and the
    body sits at the bottom of the column, so reading order places it wrongly
    and text matching places it on whatever prose is nearest. On 2510.04618 the
    footnote `We mention IBM CUGA as a rough contextual reference…` was absorbed
    into a Paragraph, because every line of that document is typed `text`.

    TWO MEASURED PROPERTIES, AND NOT THE ONE THE SPEC ASSUMED. The spec wrote
    "below the column's last body line, under a horizontal rule, at a size below
    body" — and that document draws NO footnote rule: its only rules are the
    table's, 300pt higher up. Requiring one would miss every footnote in it. So
    the rule is corroborating when present and never required; what is required
    is measurable without it:

        the line sits BELOW the lowest body-size line on the page, and
        its type size is SMALLER than the page's modal body size.

    Measured there: body 10.0pt, footnote 8.97pt, last body line at y 123 and
    the footnote at y 99 and 79.

    A page whose sizes are uniform has no footnote to find — abstaining is the
    answer, because calling its last lines a footnote deletes them from the
    prose.
    """
    out: set = set()
    for p in pages:
        live = [(i, ln) for i, ln in enumerate(p.lines)
                if ln.glyphs and not ln.rotated
                and docmodel._run_text(ln.glyphs).strip()
                and (p.page, i) not in running]
        if len(live) < 6:
            continue
        sizes = [line_size(ln) for _i, ln in live]
        body = collections.Counter(round(s, 1) for s in sizes).most_common(1)[0][0]
        if body <= 0:
            continue
        # PER COLUMN. On a two-column paper the left column's footnote is not
        # below the right column's last body line, so one floor for the page
        # finds nothing — 1909.00741 has four footnotes and yielded none.
        member = {}
        try:
            member = column_membership(p)
        except Exception:                        # noqa: BLE001
            member = {}
        groups: dict = {}
        for i, ln in live:
            groups.setdefault(member.get(i, 0), []).append((i, ln))
        for _col, mine in groups.items():
            # THE BODY LINE'S TOP, not its bottom. The line reader merges rows,
            # so the lowest body line on 2510.04618 page 8 is 28pt tall and its
            # BOTTOM (94.5) sits above the footnote at 99.1 — which excluded the
            # footnote's first line and kept only its second. A top is a firm
            # landmark whatever the line swallowed.
            tops = [ln.rect[3] for _i, ln in mine
                    if line_size(ln) >= 0.95 * body]
            if not tops:
                continue
            floor = min(tops)
            # ...and only a line with a TEXT size to compare: a display of
            # maths glyphs alone has `line_size` 0, which is not "smaller than
            # body" but unmeasured (held-out lib:2e7715ad935a p202's last line
            # `f = (2q, 3\binom{q}{2}, ..)` was typed a footnote and kept out of
            # the splice).
            cand = [(i, ln) for i, ln in mine
                    if ln.rect[3] < floor and 0 < line_size(ln) < 0.95 * body]
            out.update((p.page, i) for i, _ln in cand)
    return out


def _one_formula(ln: LineNode) -> bool:
    """Nothing but one formula: maths with a relation, a large operator or a number of its own, and between its spans
    at most a connective (`and`, `for all`)."""
    if ln.rotated or not ln.glyphs:
        return False
    maths = [sp for sp in ln.spans if sp.kind == "math"]
    # A RELATION AND ITS TWO SIDES ARE ENOUGH: `\mathbf{G} = \star\mathbf{F}` centred on its own row (1411.5002
    # p52) has four signs, and with five demanded its bold letters ranked it a heading. Below five only a relation
    # counts: `\log n\biggr)`, three signs of an inline formula broken across rows (2004.01231 p1), has none.
    count = sum(len(sp.glyphs) for sp in maths)
    if not maths or count < 3 or count < 5 and not any(g.text in docmodel._RELATIONS for sp in maths for g in sp.glyphs):
        return False
    rest, depth = [], 0
    for sp in ln.spans:
        # the words of a set's condition are the formula's: `D = \{d \in G \mid \exists r \in R such that d is the start
        # node of r\}` (2505.02322 p3)
        if sp.kind != "math" and not depth:
            rest.append(docmodel._run_text(sp.glyphs).strip())
        depth = max(0, depth + sum({"{": 1, "}": -1}.get(g.text or "", 0) for g in sp.glyphs))
    number = bool(rest) and bool(re.fullmatch(r"[.,;]?\s*[(\[][A-Za-z]?[\d.]+[a-z]?[)\]]", rest[-1]))
    if number:
        rest = rest[:-1]
    if any(w not in docmodel._CONNECTIVES for t in rest for w in re.findall(r"[^\s.,;:]+", t)) or (
            rest and ln.spans[0].kind != "math"):
        return False
    size = line_size(ln)
    row = sorted((g for g in ln.glyphs if g.text.strip()), key=lambda g: g.rect[0])
    # a number and much white before a formula is the number of a line of code (2303.03192 p7, `38   \Phi_i = ..`)
    first = next((i for i, g in enumerate(row) if not g.text.isdigit()), 0)
    if first and row[first].rect[0] - row[first - 1].rect[2] > 1.5 * size:
        return False
    if docmodel._is_item(row):
        return False
    listed = docmodel._listed([g for g in row if g.size >= 0.9 * size or g.tex.kind == "bigop"])
    return number or any((g.tex.kind == "bigop" or (g.text in docmodel._RELATIONS and g.size >= 0.9 * size))
                         and id(g) not in listed for sp in maths for g in sp.glyphs)


def _has_words(ln: LineNode) -> bool:
    return any(re.search(r"[A-Za-z]{2}", docmodel._run_text(sp.glyphs)) for sp in ln.spans if sp.kind != "math")


def _set_apart(p: PageNode, ln: LineNode, leading: float) -> bool:
    """More white over and under the line than between two lines of a paragraph. In a narrow column a display fills its
    line and is neither indented nor centred (1705.02519 p4, 1909.00741 p4); a paragraph that ends in `$x = y$.` has
    the line before it at the usual distance."""
    if leading <= 0:
        return False
    tag = {id(g) for g in equation_number(ln, _right_margin(p), _left_margin(p))}
    gs = [g for g in ln.glyphs if g.text.strip() and id(g) not in tag]
    size = line_size(ln)
    own = [g.baseline for g in gs if g.size >= 0.92 * size]
    if not own:
        return False
    base = sorted(own)[len(own) // 2]
    x0, x1 = min(g.rect[0] for g in gs), max(g.rect[2] for g in gs)
    for sign in (1, -1):
        near = [abs(b - base) for o in p.lines if o is not ln and not o.rotated
                and sum(1 for g in o.glyphs if g.text.strip()) > 3 and min(o.rect[2], x1) - max(o.rect[0], x0) > 0
                for b in (sorted(g.baseline for g in o.glyphs)[len(o.glyphs) // 2],) if sign * (b - base) > 0.3 * size]
        if near and min(near) < 1.2 * leading:
            return False
    return True


def _leading(p: PageNode) -> float:
    """The usual distance of two lines of the page's text."""
    rows = sorted((ln.rect[0], sorted(g.baseline for g in ln.glyphs)[len(ln.glyphs) // 2], line_size(ln))
                  for ln in p.lines if len(ln.glyphs) > 20 and not ln.rotated)
    gaps = sorted(d for a in rows for b in rows if abs(a[0] - b[0]) < 1 for d in (a[1] - b[1],) if 0.9 * a[2] < d < 2 * a[2])
    return gaps[len(gaps) // 2] if gaps else 0.0


#: the signs a continued row of a display begins with
_ROW_HEADS = docmodel._RELATIONS | set("+\u2212-\u2227\u2228\u00b7\u00d7\u222a\u2229\u2295\u2297")


#: words that begin a row of a display without being a name with an argument
_ROW_WORDS = re.compile(r"(?:min|max|minimi[sz]e|maximi[sz]e|subject|s\.t\.|inf|sup|find|over)\b", re.I)
_VERBS = frozenset(("is", "are", "be", "has", "have", "we", "let", "ist", "sind", "hat", "sei", "wir", "est", "sont"))


def _is_sentence(ln: LineNode) -> bool:
    """A short paragraph that is mostly maths: it begins with a word that is no name (`Let E = [a, b], ..`, `with
    \\Gamma = ..`), or a verb stands in it (`.. \\Rightarrow A ist invertierbar`)."""
    spans = [sp for sp in ln.spans if any(g.text.strip() for g in sp.glyphs)]
    words = [w for sp in spans if sp.kind != "math" for w in re.findall(r"[^\W\d_]+", docmodel._run_text(sp.glyphs))]
    if any(w.lower() in _VERBS for w in words):
        return True
    # more than three words in a row: `.. as required. Indeed, we can write ..` (1701.07696 p27)
    run = [len(re.findall(r"[^\W\d_]+", t)) for t in re.split("\0", "".join(
        "\0" if sp.kind == "math" else docmodel._run_text(sp.glyphs) + " " for sp in spans))]
    if max(run) > 3:
        return True
    if spans[0].kind == "math":
        return False
    first = docmodel._run_text(spans[0].glyphs).strip()
    if not re.match(r"[^\W\d_]{2}", first) or _ROW_WORDS.match(first):
        return False
    after = next((sp for sp in spans[1:] if sp.kind == "math"), None)       # `vconf(x, l) = ..`: the bracket touches
    here = [sp for sp in spans if after is None or sp.glyphs[0].rect[0] < after.glyphs[0].rect[0]]
    return after is None or after.glyphs[0].text not in "([" or (
        after.glyphs[0].rect[0] - max(g.rect[2] for g in here[-1].glyphs) > 0.15 * line_size(ln))


def _worded_displays(p: PageNode, leading: float) -> set:
    r"""The indices of the lines of a display that has words in it: `\text{minimize} \sum ..` over `\text{subject to}
    .. \geq \theta` (1805.01788 p4), `\equiv source-traceable(..)` (2606.17642 p5), `(e_i e_j)^2 = -1 where i \neq j`
    (2010.00989 p3). One word outside the connectives made a row text: neither a display nor a row of one, and 13 of
    the 55 long formulas that were not exact failed there first.

    Not the words decide but the place. Rows under each other that are mostly maths and stand in from their column's
    edge are one block (a row at the edge too, when it has no word); the block has a relation and the white of a
    display over and under it."""
    if leading <= 0:                                        # a page of formulas (1710.04811 p37)
        sizes = sorted(line_size(ln) for ln in p.lines if ln.glyphs)
        leading = 1.36 * sizes[len(sizes) // 2] if sizes else 1.0
    rows = []
    for i, ln in enumerate(p.lines):
        gs = [g for g in ln.glyphs if g.text.strip()]
        if ln.rotated or len(gs) < 5:
            continue
        maths = [g for sp in ln.spans if sp.kind == "math" for g in sp.glyphs if g.text.strip()]
        left, right = column_of(p, ln)
        size = line_size(ln)
        row = sorted(gs, key=lambda g: g.rect[0])
        words = len(maths) < len(gs)
        inset = ln.rect[0] - left
        # a row that cannot stand alone: `\wedge units-ok(Traj)` (2606.17642 p5), `subject to NDCG(..) \geq \theta`
        follows = (len(maths) < 0.5 * len(gs) and inset >= 1.2 * size
                   and (id(row[0]) in {id(g) for g in maths} and row[0].text in _ROW_HEADS
                        or re.match(r"subjectto|s\.t\.", "".join(g.text for g in row[:9]))))
        if (len(maths) < 0.5 * len(gs) and not follows or docmodel._is_item(row) or row[0].text in "\u2022\u2013\u2014*"
                or row[0].text.isdigit() and words
                or words and inset < 0.5 * size
                or any(docmodel.is_monospace(g.fontname) for g in row[:3])):
            continue
        if _is_sentence(ln):
            continue
        base = sorted(g.baseline for g in gs if g.size >= 0.92 * size)
        rows.append((i, ln, base[len(base) // 2], base[0], base[-1], follows))
    rows.sort(key=lambda r: -r[2])
    out: set = set()
    used: set = set()
    for k, r in enumerate(rows):
        if r[0] in used or r[5]:
            continue
        block = [r]
        for o in rows[k + 1:]:
            if (o[0] not in used and block[-1][2] - o[2] < 5 * leading and block[-1][1].rect[1] - o[1].rect[3] < leading
                    and min(o[1].rect[2], block[-1][1].rect[2]) > max(o[1].rect[0], block[-1][1].rect[0])
                    and column_of(p, o[1]) == column_of(p, r[1])):
                block.append(o)
        used.update(b[0] for b in block)
        mine = {b[0] for b in block}
        x0, x1 = min(b[1].rect[0] for b in block), max(b[1].rect[2] for b in block)
        near = [(sign, abs(b - edge)) for j, o in enumerate(p.lines) if j not in mine and not o.rotated
                and sum(1 for g in o.glyphs if g.text.strip()) > 3 and min(o.rect[2], x1) > max(o.rect[0], x0)
                for b in (sorted(g.baseline for g in o.glyphs)[len(o.glyphs) // 2],)
                for sign, edge in ((1, block[0][2]), (-1, block[-1][2])) if sign * (b - edge) > 0]
        if any(d < 1.2 * leading for _, d in near):
            continue
        if any(g.tex.kind == "bigop" or g.text in docmodel._RELATIONS for b in block
               for sp in b[1].spans if sp.kind == "math" for g in sp.glyphs):
            out |= mine
    return out


def classify_lines(pages: list[PageNode]) -> dict:
    """{(page number, line index): (type, extra fields)} for the whole document.

    THE ORDER IS THE ORDER OF CERTAINTY. A listing is bounded by a drawn
    rectangle or a monospace grid and does not depend on reading the text; a
    heading is a font-size rank; a display is an indent past the body margin.
    The softest test — "these glyphs are in a maths family" — runs last, so it
    can never overrule a harder one. Anything not established stays `text`,
    which is what an unread line has always been.

    One pass over the document, because the heading test needs the document's
    FONT PROFILE and the display test needs each page's margins: deciding a
    line's type in isolation is what makes a classifier disagree with itself
    from one page to the next.
    """
    fp = profile(pages)
    structure.reads(pages)
    # Document-level types FIRST: both are decided across pages, and both would
    # otherwise be claimed by `section_header`, which asks only about size. A
    # running header is often bold, and a title is by definition the largest
    # thing on the page.
    running = _running_lines(pages)
    titles = _title_lines(pages)
    authors, abstract = _front_matter(pages, fp, titles, running)
    footnotes = _footnote_lines(pages, running)
    out: dict = {}
    for p in pages:
        left, right = _left_margin(p), _right_margin(p)
        listings = _listing_rows(p)
        leading = _leading(p)
        worded = _worded_displays(p, leading)
        for i, ln in enumerate(p.lines):
            if not ln.glyphs:
                out[(p.page, i)] = ("text", {})
                continue
            if (p.page, i) in running:
                out[(p.page, i)] = ("page_info", {})
                continue
            # ONE FORMULA IS NO TITLE, NO AUTHOR AND NO HEADING, however large, bold or low on the page it stands:
            # `\mathcal{R}_V(\sigma) := ..` at the head of 0711.0273 p14 was a title, 1310.4843 p5's sum an author
            # With a word between its parts it needs the white of a display: 2505.02322 p3 has the line of a paragraph
            # `$s_{0..N} = [..]$, where $s_0 = q$ and $s_N = \mathcal{C}$.`
            if _one_formula(ln) and (_set_apart(p, ln, leading) or not _has_words(ln) and (
                    is_display(ln, left, right) or is_display(ln, *column_of(p, ln), centred_only=True))):
                out[(p.page, i)] = ("equation", {})
                continue
            if (p.page, i) in titles:
                out[(p.page, i)] = ("title", {})
                continue
            if (p.page, i) in authors:
                out[(p.page, i)] = ("authors", {})
                continue
            if (p.page, i) in abstract:
                out[(p.page, i)] = ("abstract", {})
                continue
            # A caption before a heading: `Table 2: …` set in bold can rank as
            # one, and a caption read as a section splits the document there.
            cap = _caption_of(ln)
            if cap:
                out[(p.page, i)] = ("caption",
                                    {"label": cap["label"],
                                     "number": cap["number"]})
                continue
            # AFTER caption, because a figure at the foot of a page puts its
            # caption below the last body line at a smaller size too — and the
            # caption has a LABEL, which is the harder evidence.
            if (p.page, i) in footnotes:
                out[(p.page, i)] = ("footnote", {})
                continue
            lst = listings.get(i)
            if lst is not None:
                extra = {}
                lang = getattr(lst, "language", None)
                if lang:
                    extra["language"] = lang
                out[(p.page, i)] = ("code", extra)
                continue
            level = heading_level(ln, fp)
            if level:
                out[(p.page, i)] = ("section_header", {"level": level})
                continue
            # 814 — AFTER the whole-line test, because a line that is bold all
            # the way across is an ordinary heading and `heading_level` ranks
            # it properly; only a line that is bold at the FRONT and plain
            # after a 1 em gap is a run-in heading. The line stays `text` — it
            # still holds prose — and carries where the heading ends, so
            # `to_lines_json` can emit the heading and the prose as the two
            # lines they logically are, each with its own rectangle.
            k = runin_heading(ln, fp)
            if k:
                out[(p.page, i)] = ("text", {"runin_split": k,
                                             "runin_level": _RUNIN_LEVEL})
                continue
            if ln.rotated:
                # SIDEWAYS TEXT IS ITS OWN KIND. Established by the CTM, not by
                # reading: the glyphs' text matrix is rotated off the page axis.
                # It is never part of the flow — it is a stamp, a margin note,
                # a spine title — and typing it `text` put an arXiv identifier
                # into the running prose of the paper it identifies.
                #
                # MathPix has no name for this, so the name is ours, and it
                # matches the property `pageprofile` already reports
                # (`rotated-text`). The angle rides along, because a reader
                # deciding whether to rotate a crop needs it and re-deriving it
                # from a rectangle is impossible.
                out[(p.page, i)] = ("rotated_text", {"rotation": _rotation_of(ln)})
                continue
            # ...or centred in ITS OWN column. The page's margins are the
            # most common line start and the widest line end, which on a
            # two-column page belong to one column: 1510.06699 p12's left
            # column displays (41)-(46) sit at 60-299 and were measured
            # against 317-562 (746 keeps the page margin for the indent test;
            # only the centring test is given the column).
            col = column_of(p, ln)
            if is_display(ln, left, right) or (
                    col != (left, right)
                    and is_display(ln, col[0], col[1], centred_only=True)):
                out[(p.page, i)] = ("equation", {})
                continue
            if i in worded:
                out[(p.page, i)] = ("equation", {"worded": True})
                continue
            if sum(1 for g in ln.glyphs if g.is_math) >= 0.6 * len(ln.glyphs):
                out[(p.page, i)] = ("math", {})
                continue
            # LAST, THE NODE'S OWN VERDICT. `LineNode.type` is already
            # "formula" for a line the span reader read as mathematics, and it
            # is a better signal than the glyph-family count for a line of
            # prose with one inline expression in it. Dropping to a literal
            # "text" here lost all 23 formula lines of 1107.2723 — a
            # classifier that knows less than the node it is classifying.
            # `formula` is spelled `math` HERE, in our own vocabulary, and
            # `to_lines_json` translates it to MathPix's `text` on the way out
            # (844, `_mp_type`). The sentence that used to stand here —
            # "`math` … is the word pdfdrill's modules read" — was exactly
            # backwards and is the whole defect: pdfdrill's `math` means
            # DISPLAY maths, `inlinectx.load_spans` skips it as such, and
            # `paragraph.py` excludes it from prose. So every prose line with
            # an inline expression was dropped as an equation AND mined as
            # one. Measured on arXiv 1102.1889: 961 Equations against the
            # author LaTeX's 83, the first five being the abstract.
            out[(p.page, i)] = ("math" if ln.type == "formula" else "text", {})
    return out


def column_membership(page: PageNode) -> dict:
    """{line index: column number} for every line with glyphs on this page.

    The CONTAINER MathPix makes a root and we had nothing for. Its export nests
    almost everything one level down from a `column` — 528 of 1269 lines on
    1909.00741 are `column -> text` — and that nesting is not decoration: it is
    the reading order of a two-column paper, stated rather than guessed by
    whoever consumes the flat list.

    Membership is decided by the line's own x-range against the column bounds
    `columns()` already measures, by OVERLAP rather than by midpoint: a wide
    line (a title, a full-width caption) straddles both columns and belongs to
    the one it covers most, which is the answer a reader would give.
    """
    cols = columns(page)
    if not cols:
        return {}
    # THE GROUPER'S OWN COLUMN EDGE (user report, arxiv.2209.02970 p10).
    # `columns()` cuts at a jump of 8 type sizes in the sorted line starts,
    # and centred formulas, indented code or a large heading fill that jump:
    # page 10's two columns became one container 0.76 of the page wide while
    # every row was split correctly at x 300.7. Where the build measured an
    # edge, the containers use it.
    # Only where the page BEHAVES as two columns at that edge: at least five
    # lines wholly on each side and few running through it. The grouper's
    # edge is harmless on a one-column page (no row is cut where none
    # crosses), but a container drawn from it there would be invented.
    edge = getattr(page, "column_edge", None)
    if len(cols) == 1 and edge is not None:
        _ls = [ln for ln in page.lines if ln.glyphs and not ln.rotated]
        _left = sum(1 for ln in _ls if ln.rect[2] <= edge)
        _right = sum(1 for ln in _ls if ln.rect[0] >= edge)
        _thru = len(_ls) - _left - _right
        if _left >= 5 and _right >= 5 and _thru <= 0.2 * len(_ls):
            cols = [(cols[0][0], edge), (edge, cols[0][1])]
    out: dict = {}
    for i, ln in enumerate(page.lines):
        if not ln.glyphs:
            continue
        x0, x1 = ln.rect[0], ln.rect[2]
        best, best_ov = 0, -1.0
        for k, (cl, cr) in enumerate(cols):
            ov = min(x1, cr) - max(x0, cl)
            if ov > best_ov:
                best, best_ov = k, ov
        out[i] = best
    return out


def font_report(pages: list[PageNode]) -> str:
    """Document the type sizes and fonts, and what was inferred from them.

    A PDF does not say which lines are headings. This table is the evidence
    behind that inference, so a wrong heading can be traced to the measurement
    that produced it rather than argued about.
    """
    fp = profile(pages)
    structure.reads(pages)
    total = sum(fp.sizes.values())
    rows = ["| size (pt) | glyphs | share | rank | meaning |",
            "|---:|---:|---:|---:|---|"]
    meaning = {0: "body / smaller", 1: "###", 2: "##", 3: "#"}
    for size, n in sorted(fp.sizes.items(), key=lambda kv: -kv[1])[:12]:
        r = fp.rank(size)
        rows.append(f"| {size} | {n} | {100.0 * n / max(total, 1):.1f}% | "
                    f"{r} | {meaning[r]} |")
    frows = ["", "| font | glyphs | share | bold? |", "|---|---:|---:|:--:|"]
    ftotal = sum(fp.fonts.values())
    for f, n in fp.fonts.most_common(12):
        frows.append(f"| `{f}` | {n} | {100.0 * n / max(ftotal, 1):.1f}% | "
                     f"{'yes' if _is_bold(f) else ''} |")
    head = [
        "## Font profile",
        "",
        f"Body text: **{fp.body_size} pt** in `{fp.body_font}` "
        f"(the size most glyphs are set in, not the smallest).",
        "",
        "Heading levels are inferred from size relative to body, or from a "
        "bold-only line short enough not to be a paragraph. Nothing in the PDF "
        "states them.",
        "",
    ]
    return "\n".join(head + rows + frows) + "\n"
