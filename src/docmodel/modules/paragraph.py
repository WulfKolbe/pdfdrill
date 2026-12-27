"""
ParagraphProcessor (procOrder 13).

Walks the mathpix_lines stream within each page and groups consecutive lines
of type 'text' or 'title' into Paragraph DocObjects. A paragraph is broken
when:
  - A non-text line is encountered (equation, math, table, figure, header,
    page_info, footnote, TOC, etc.).
  - The page changes.
  - We enter or exit a LaTeX `abstract` environment (those lines belong to
    the Abstract DocObject, not to running prose).
  - The line's tesseract layout group (block_num, par_num) changes — the
    enriched keyless OCR path preserves the TSV hierarchy per line, which is
    the paragraph signal MathPix lines don't need (they carry no par_num, so
    their grouping is unaffected).

The Paragraph DocObject's surface realization spans the line anchors of the
first to the last contributing line, so all of the original OCR per-line
metadata (font, region, page, column) remains accessible via the stream.
"""
from __future__ import annotations
from docmodel.line_content import line_content, line_stated

import re
from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization
from ..text_utils import STATED_JOIN, doc_hyphen_compounds, join_stated


# Lines that always break a paragraph but never contribute to it.
_BREAK_TYPES = {
    "page_info", "section_header", "footnote",
    # An arXiv stamp down the left margin is not a sentence in section 1.
    "rotated_text",
    "table_of_contents_container", "table_of_contents_item",
    "table_of_contents_number", "table_of_contents_row",
    "table", "table_row", "table_column", "simple_cell", "complex_cell",
    "figure", "diagram", "chart",
    "equation", "math", "equation_number",
    "pseudocode", "qed_symbol", "figure_label", "caption",
    # 259 — a code listing interrupts prose exactly as a list does (248).
    "code",
    "column",  # sidenotes
    "abstract",
    # 248: a typed list item must END the paragraph it interrupts. It was in
    # neither _PROSE_TYPES nor here, so 80,035 lines across 882 documents were
    # invisible in both directions — they contributed nothing AND did not
    # break the prose run they sat inside, silently welding the text before a
    # list to the text after it.
    "list_item",
}

# Lines that may contribute to a paragraph.
_PROSE_TYPES = {"text", "title", "quote"}

# P9-14 / P9-21 — the page's own geometry lives in `docmodel.page_edges`,
# because `EquationProcessor` (procOrder 11) reads the same rules to pair a
# declined row with the equation number standing in its band. The names keep
# their leading underscore so every reader of this module finds them here.
from ..page_edges import (  # noqa: E402
    _body_edges, _edge_bands, _in_a_gutter, _is_not_a_sentence)

# A figure/table caption that MathPix types as plain `text` (its figure_label
# lines are often EMPTY): same column, same font, CONTINUOUS line numbering —
# the only separators are this lexical pattern and the vertical gap after the
# caption (1206.0238 p3: caption + next paragraph merged into one unit).
#: A line break STATED AT THE HEAD of a line: `text_display` says it
#: follows a break, which is nothing to say when the line starts a block.
_LEADING_BREAK = re.compile(r"^\s*\\\\(?![A-Za-z])\s*")

_CAPTION_START = re.compile(
    r"^(?:Figure|Fig\.?|Table|Tab\.?|Abbildung|Abb\.?|Tafel|Bild)"
    r"\s*\.?\s*\d+(?:\.\d+)*\s*[.:]", re.I)

_ABSTRACT_BEGIN = re.compile(r"\\begin\{abstract\}|\\section\*\{[Aa][Bb][Ss][Tt][Rr][Aa][Cc][Tt]\}")
_ABSTRACT_END = re.compile(r"\\end\{abstract\}")


def _is_first_line(x, page, edges: dict) -> bool:
    """True when the page itself says a paragraph starts at this line: its left
    edge sits an em or more right of its OWN column's body edge.

    Per column. The right column's edge is far right of the left column's, so
    measured against one page-wide edge every right-column line reads as
    indented.

    A SECOND SIGNAL WAS TRIED AND REJECTED BY MEASUREMENT. The idea was to
    require the PREVIOUS line to stop short of its column's right margin, on
    the reasoning that a paragraph's last line is short while a mid-paragraph
    line runs to the margin -- so a hanging indent or a wide inline equation
    would stop fooling the indent test. Scored against the genuine MathPix
    markdown of arxiv.2602.06992, whose paragraph boundaries are ground truth
    (2026-11-10, default text-layer route):

        variant                    paragraphs  truth starts  welds
        no indent rule                     12         6/238     10
        indent + short predecessor         69        33/238     15
        indent alone                       95        48/238      6

    The extra signal removed 23 breaks of which only 3 were wrong, so it cost
    20 correct paragraph starts to buy 3 -- and it WELDED more, not fewer. It
    is not in the code; this note is here so it is not re-invented.
    """
    if x is None or page not in edges:
        return False
    rec = edges[page]
    cols, em = rec[0], rec[1]
    lines_at = rec[3] if len(rec) > 3 else {}
    if not cols or not em:
        return False
    body = _column_body_edge(float(x), cols, em, lines_at)
    if body is None:
        return False
    off = float(x) - body
    #: RIGHT of the body edge by an em: an ordinary first-line indent.
    if off > em:
        return True
    #: LEFT of it by three quarters of an em: a HANGING indent, which is what
    #: a bibliography uses and which says "an entry begins here" just as
    #: plainly. 0864 p5 sets its references so, and without this the whole
    #: left column was one Paragraph of 54 lines.
    return off < -0.75 * em


def _column_body_edge(x: float, cols: list, em: float, lines_at: dict):
    r"""The body edge of the column `x` belongs to: its MOST FREQUENT edge.

    A column may own two edges, one em apart -- where paragraphs begin and
    where they continue -- and which is which is NOT decided by position. An
    ordinary indent puts the first line on the RIGHT; a hanging indent, as a
    bibliography uses, puts it on the LEFT. Both shapes occur in one corpus:

        lib:008d43e5db48   464 with 27 lines, 512 with 9   ordinary indent
        0864 p5 left       192 with 15 lines, 224 with 40  hanging indent

    What separates them is frequency, which `_body_edges` measures and now
    hands over: body text uses its edge on EVERY line, an indent once per
    paragraph. Taking the rightmost instead was pushed as 9255c818 and
    reverted an hour later in af1e996b -- it read 370 pages of ordinary prose
    as one paragraph per line, +56 % objects over the ten-document set.

    Columns are kept apart by a gap of more than two em, so a right-column
    line is never measured against the left column's edge -- which is how
    0864 p5's right column came to be split correctly by accident, against
    the wrong column entirely.
    """
    groups: list[list[float]] = []
    for e in sorted(cols):
        if groups and e - groups[-1][-1] <= 2.0 * em:
            groups[-1].append(e)
        else:
            groups.append([e])
    best = None
    for g in groups:
        d = min(abs(e - x) for e in g)
        if best is None or d < best[0]:
            best = (d, g)
    if best is None:
        return None
    g = best[1]
    if len(g) == 1:
        return g[0]
    #: AND WHERE THE EVIDENCE DOES NOT DECIDE, SAY SO.
    #:
    #: A column may carry three recurring edges, and then the most frequent is
    #: not necessarily the body. lib:008d43e5db48 p292 has 464 with 15 lines,
    #: 512 with 9 and 544 with 13 -- a narrative page of dialogue. Taking 464
    #: on a 15-to-13 margin makes every one of the 13 lines at 552 an indent
    #: of nearly three em, so a passage came out as one paragraph per line.
    #:
    #: A majority of 1.5 to 1 is the evidence this rule needs. Below it the
    #: page gets NO indent-based paragraph start at all: the blank-band rule
    #: and the reading's own grouping still apply, and a missed break is a
    #: smaller error than a break through the middle of a sentence. A lower
    #: layer that can only offer candidates must not have one chosen for it
    #: by a layer that knows less.
    ranked = sorted(g, key=lambda e: (-lines_at.get(e, 0), e))
    top, second = lines_at.get(ranked[0], 0), lines_at.get(ranked[1], 0)
    if top < 1.5 * second:
        return None
    return ranked[0]

#: T-0154 -- A PRINTED ENVIRONMENT OPENER. LaTeX sets an environment's FIRST
#: line flush left, with no `\parindent`, so "Theorem 0.0.1 (Landweber Exact
#: Functor Theorem).", "Definition 1.", "Remark 1.1.2." and
#: "Example 0.0.6 (Lubin-Tate Spectra)." stand ON their column's body edge
#: while being genuine paragraph starts. Nothing in the geometry can tell
#: them from a continuation; the printed label can, and the page prints it.
#: Of the reading's markers that `_column_states_an_indent` would otherwise
#: overrule, this keeps 65 on lib:c9daf79960c3, 46 on lib:d68e0271bd4d and
#: all 8 on 0864, and it matches NOTHING in lib:008d43e5db48's 181 German
#: prose lines -- which is the whole reason both halves of the rule exist.
_ENV_OPENER = re.compile(
    r"^\*{0,2}([A-Z][a-zA-Z]+(?:\s+[a-z]+)?)\s+(\d+(?:\.\d+)*)\s*\.?\s*[.(]")


def _begins_a_sentence(text: str) -> bool:
    r"""Could this line begin a paragraph at all?

    A sentence does not begin with a lowercase letter. Listing the paragraph
    starts the reading's marker ADDS showed this is the whole difference
    between the documents it helps and the one it hurts: of 244 added starts
    on lib:008d43e5db48, 116 begin lowercase -- "können Sie es. Warum würden
    Sie sich sonst...", "sen wiederum waren 32 selektiv für..." (a
    hyphenation fragment) -- against 17 of 395 on lib:c9daf79960c3, and
    c9's are continuations too ("thereby reduce to the case where \(R\) is a
    (reduced) local...").

    German makes the test stronger, not weaker: it capitalises its nouns, so
    a lowercase first letter is not a sentence's first word there either.

    A line that opens with markup, maths or a digit states nothing about
    case, so it is not refused here -- `\(()\) For every prime number`,
    `* If \(A\) is an \(\mathbb{E}_\infty\)-ring` and `23 OMDoc Resources`
    all begin blocks. Only an actual lowercase LETTER is evidence.
    """
    for ch in (text or "").lstrip("*_ \t"):
        if ch.isalpha():
            return not ch.islower()
        if ch.isdigit() or ch in "\\$([{<\u2018\u201c\u201e\"'":
            return True                  # markup, maths or a number: no claim
    return True                          # nothing to judge


def _column_states_an_indent(x, page, edges: dict) -> bool:
    r"""Does this line's COLUMN state an indent convention?

    True when the column owns two or more recurring edges AND
    `_column_body_edge` decides between them. The page then says where its
    paragraphs begin, by indenting them, and a line sitting ON the body edge
    is a continuation by the page's own evidence.

    Used for ONE thing: to overrule the reading's block marker where the page
    contradicts it. lib:008d43e5db48 p117 is the case -- body edge 464 with
    17 lines, indent 512 with 3, and a marked line at x = 465 that is the
    second sentence of a paragraph, not a new one. Measured over the markers
    the plain marker rule newly splits, this is true for 181 of 424 on that
    book and every one of the 181 is such a sentence.

    It is deliberately the SAME grouping and the SAME abstention as
    `_is_first_line` uses, so the two cannot disagree about which column a
    line is in or whether its evidence decides. Where the body edge is
    undecided (three edges and no majority -- lib:008d43e5db48 p292) this is
    False and the marker stands, because then the page states no convention
    to overrule it with.
    """
    if x is None or page not in edges:
        return False
    rec = edges[page]
    cols, em = rec[0], rec[1]
    lines_at = rec[3] if len(rec) > 3 else {}
    if not cols or not em:
        return False
    groups: list[list[float]] = []
    for e in sorted(cols):
        if groups and e - groups[-1][-1] <= 2.0 * em:
            groups[-1].append(e)
        else:
            groups.append([e])
    best = None
    for g in groups:
        d = min(abs(e - float(x)) for e in g)
        if best is None or d < best[0]:
            best = (d, g)
    if best is None or len(best[1]) < 2:
        return False
    return _column_body_edge(float(x), cols, em, lines_at) is not None


class _Run:
    """The state of one pass of ParagraphProcessor over a line stream: the
    paragraphs so far, the open one, the abstract latch, and what is read once
    per document (body edges, edge bands, abstract fences, hyphen compounds)."""

    def __init__(self, doc, stream, lines_stream):
        self.stream = stream
        self.items: list = []
        self.current: Optional[dict] = None
        self.current_page = None
        self.in_abstract = False
        self.edges = _body_edges(stream, _PROSE_TYPES)
        # P9-21 — the bands of the lines that stand at a body edge, once for
        # the document rather than once per candidate.
        self.bands = _edge_bands(stream, _PROSE_TYPES)
        # DOES THIS READING TYPE ITS ABSTRACT? It decides which fence closes
        # the abstract below, and it is a property of the READER, not of the
        # document, so it is answered once.
        self.typed_abstract = any(
            (stream.payload.get(a) or {}).get("type") == "abstract"
            for a in stream.anchors)
        # ...and where it does not, the fence is markup in text lines, read once by `abstract.text_fenced_abstracts`
        # for both modules: those lines are the Abstract's, and the fence ends at the next heading if no
        # `\end{abstract}` comes.
        from .abstract import text_fenced_abstracts
        self.fenced = {a for run in text_fenced_abstracts(stream) for a in run}
        self.compounds = doc_hyphen_compounds(doc, lines_stream)
        self.source = doc.meta.get("source")

    def flush(self) -> None:
        if self.current is not None and self.current["lines"]:
            self.items.append(self.current)
        self.current = None



class ParagraphProcessor(BaseModule):
    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        """Paragraphs of the line stream: one pass, one line at a time
        (`_step`), the open paragraph and the abstract latch in a `_Run`."""
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        st = _Run(doc, stream, self.LINES_STREAM)
        # EVERY TEXT THE READING HOLDS ONCE IS PRINTED ONCE: a line whose words an
        # object already carries (an abstract's or a margin note's child, a
        # heading's text, a caption a figure took) is not prose. See held_lines.
        from ..held_lines import stamp as _stamp_held
        for kind, n in sorted(_stamp_held(doc, stream).items()):
            self.bump(f"lines_held_by_{kind}", n)
        for anchor in stream.anchors:
            self._step(st, anchor)
        st.flush()
        return st.items

    def _step(self, st: "_Run", anchor) -> None:
        """One line: it ends the open paragraph, is skipped, or joins one."""
        payload = st.stream.payload[anchor]
        page = payload.get("_page")
        if page != st.current_page:
            st.flush()
            st.current_page = page
        text = line_content(payload)
        if self._held_or_fenced(st, anchor, payload, payload.get("type"), text):
            return
        line = self._not_prose(st, payload, page, text)
        if line is None:
            return
        if st.current is not None:
            self._breaks_before(st, line)
        if st.current is None:
            self._start(st, anchor, payload, line)
        else:
            self._extend(st, anchor, payload, line)

    def _held_or_fenced(self, st: "_Run", anchor, payload, ltype, text) -> bool:
        """True when the line belongs to an abstract, a list, a held object or
        a promoted heading, and so is no paragraph's; a caption edge ends the
        open paragraph and lets the line through."""
        if ltype == "abstract":
            st.in_abstract = True
            st.flush()
            self.bump("lines_typed_abstract")
            return True

        # WHERE A READING TYPES ITS ABSTRACT, THE TYPE IS THE FENCE AT BOTH
        # ENDS. `in_abstract` was latched on above and cleared only by
        # `_ABSTRACT_END` — the literal `\end{abstract}`, which only a
        # reading carrying LaTeX markup contains. MathPix types its
        # abstract as plain `text`, so the regex released the latch and in
        # the corpus this was written against the bug could not appear. The
        # glyph reader DOES type it, and the first such line then shut the
        # paragraph builder for the rest of the document: measured on the
        # owner's sensors-15-23763, `lines_skipped_inside_an_abstract` 874,
        # 4 Paragraph objects holding 460 of the reading's 69,566 prose
        # characters, a 66 KB markdown file down to 9 KB. Exactly the three
        # documents of the 15 with typed abstracts lost their text.
        if st.typed_abstract and st.in_abstract:
            st.in_abstract = False

        # 811 — a line the ListProcessor already folded into a ListItem is
        # not prose. 248 broke the paragraph on the `list_item` CONTAINER,
        # but a container's children are typed `text` — a prose type — so
        # they kept contributing, and the list text ended up in the model
        # twice: once as a ListItem, once inside a Paragraph. The stamp is
        # set (procOrder 10, before this one at 13) only for containers
        # whose content already holds the child's words, so nothing is lost.
        if payload.get("_held_by"):
            st.flush()
            self.bump("lines_skipped_as_held")
            return True

        if payload.get("_in_list_item"):
            st.flush()
            self.bump("lines_owned_by_a_list_item")
            return True

        # A float's caption is a paragraph of its own: a line that enters
        # or leaves a caption (`_caption_of`, held_lines) ends the paragraph
        # before it, so `caption_of` can name the whole paragraph and the
        # projections leave it to its float (docmodel-d3: 16 captions were
        # printed twice because their paragraph held other lines too).
        if st.current is not None and payload.get("_caption_of") != \
                (st.current["lines"][-1][2] or {}).get("_caption_of"):
            st.flush()
            self.bump("paragraphs_cut_at_a_caption_edge")

        # 811 — a `text` line HeaderProcessor promoted to a Section (a
        # back-matter label, or a number-series gap its own document
        # witnesses). Its type is still `text`, so without this it would be
        # a heading AND a paragraph, and the heading would read as the first
        # sentence of the prose beneath it.
        if payload.get("_promoted_heading"):
            st.flush()
            self.bump("lines_promoted_to_a_heading")
            return True


        if anchor in st.fenced:
            st.flush()
            self.bump("lines_skipped_inside_an_abstract")
            return True

        # Defensive: text-typed lines may also delimit the abstract (a typed reading's stray markup).
        if st.typed_abstract and ltype in _PROSE_TYPES:
            if _ABSTRACT_BEGIN.search(text):
                st.in_abstract = True
                st.flush()
                return True
            if _ABSTRACT_END.search(text):
                st.in_abstract = False
                st.flush()
                return True

        if st.in_abstract:
            # Skip while inside an abstract block.
            st.flush()
            self.bump("lines_skipped_inside_an_abstract")
            return True

        # a list item inside a footnote is the footnote's text: the block
        # stays one paragraph, `\footnotetext{` to its closing brace, so
        return False

    def _not_prose(self, st: "_Run", payload, page, text) -> "Optional[dict]":
        """The line's facts for the paragraph rules, or None when its type,
        its place in a gutter or its lack of a word make it no prose."""
        ltype = payload.get("type")
        if ltype == "list_item" and payload.get("_footnote_block"):
            ltype = "text"
        if ltype in _BREAK_TYPES:
            st.flush()
            self.bump("lines_of_a_breaking_type")
            return None
        if ltype not in _PROSE_TYPES:
            st.flush()
            self.bump("lines_of_a_non_prose_type")
            return None

        # Skip a "title" line whose only content is the literal word
        # 'Abstract' or 'ABSTRACT' (heading-like markers).
        stripped = text.strip()
        if ltype == "title" and re.match(r"^A[Bb][Ss][Tt][Rr][Aa][Cc][Tt]$", stripped):
            st.flush()
            return None

        group = (payload.get("block_num"), payload.get("par_num"))
        # The `footnote` record this line is a child of, stamped by
        # FootnoteProcessor (procOrder 2). See the chain below.
        block = payload.get("_footnote_block")
        # T-0154 -- THE READING SAYS A BLOCK BEGINS HERE. A leading "\n\n"
        # in MathPix's `text_display` is its own statement, named as such
        # in `text_utils.join_stated`; MathPix states it nowhere else, so it
        # is read from a MathPix reading only (`line_stated`, reading.md
        # section 7). See the chain below for why it beats a `subtype` that
        # claims a continuation.
        marks_block = line_stated(payload, st.source).get("block_start", False)
        region = payload.get("region") or {}
        y, h = region.get("top_left_y"), region.get("height")
        x0 = region.get("top_left_x")

        # P9-14 — a line standing in the page's equation-number gutter is
        # not a sentence. It ends the paragraph above it and starts none:
        # `flush` and `continue`, never `contribute`. Nothing is lost —
        # UnclaimedLineProcessor (procOrder 998) gives every record no
        # module claimed its own ReadingRecord object with its own type and
        # region, byte for byte, so the number stays in the model and stops
        # being prose.
        if _in_a_gutter(x0, page, st.edges):
            st.flush()
            self.bump("lines_in_an_equation_number_gutter")
            return None

        # P9-21 — a line with no word in it is not a sentence. Same
        # treatment as the gutter above, and for the same reason: `flush`
        # and `continue`, so procOrder 998 keeps the record untouched.
        # See `_is_not_a_sentence` for why this declines and never
        # promotes.
        if (ltype in _PROSE_TYPES
                and _is_not_a_sentence(text, x0, y, h, page, st.edges, st.bands)):
            st.flush()
            self.bump("lines_with_no_word_are_not_prose")
            return None
        return {"page": page, "text": text, "stripped": stripped, "group": group,
                "block": block, "marks_block": marks_block, "y": y, "h": h, "x0": x0}

    def _breaks_before(self, st: "_Run", line: dict) -> None:
        """End the open paragraph when this line starts a new one."""
        page, stripped, group, block = line["page"], line["stripped"], line["group"], line["block"]
        marks_block, y, h, x0 = line["marks_block"], line["y"], line["h"], line["x0"]
        if st.current is not None:
            if block != st.current.get("footnote_block"):
                # A BLOCK THE READING BRACKETED IS NOT CUT BY A LAYOUT
                # RULE, AND IT DOES NOT WELD TO WHAT IS AROUND IT.
                # Leaving a block changes the group, so flush; entering
                # one does too. Going from one block straight into the
                # next (two footnotes of one page) is the same change.
                st.flush()
            elif block is not None:
                # Inside one block: the reading already said these lines
                # belong together, so none of the rules below gets a
                # vote. On lib:d68e0271bd4d p18 the three children stand
                # at x = 171, 185 and 208 while the page's body edge is
                # 170.5 with an em of 31, so `_is_first_line` read the
                # third as an indent 37 px deep and started a paragraph
                # there -- cutting the `\footnotetext{` from its closing
                # brace. That happened to 76 of 156 blocks on that book
                # alone, and the cleanup abstained on every one of them.
                pass
            elif marks_block and _begins_a_sentence(stripped) and not (
                    _column_states_an_indent(x0, page, st.edges)
                    and not _ENV_OPENER.match(stripped)):
                # T-0154 -- THE READING'S OWN STATEMENT, BEFORE OUR
                # GEOMETRY. The reader marks the line that begins a
                # block, and until now nothing read that mark: on the
                # ten-document Gemma4 set 1757 marked lines were placed
                # MID paragraph (lib:c9daf79960c3 471, lib:d68e0271bd4d
                # 467, lib:008d43e5db48 424, BH3 284, 2312.11532 62,
                # 1805.01788 30, 0864 8, US6100897A 6,
                # lib:5a5c76391c9c 5).
                #
                # IT BEATS A STATED CONTINUATION, which is the whole
                # difficulty: the same record often says BOTH, and 407
                # of c9's 471 are that contradictory cell rather than
                # the clean one. The marker is the specific claim and
                # the subtype is mechanical -- c9 stamps
                # `continues_line_space` on 5243 of its 7545 prose
                # lines, including every "Theorem 0.0.1 (...)" that
                # opens a numbered environment. 0864 p2 l61 is the
                # worked case: "Definition 1. Let \(A\) and \(B\) be
                # maps..." at x = 1094 against a body edge of 1095, so
                # no indent for `_is_first_line` to see, immediately
                # after its predecessor, so no gap either. One
                # Paragraph held MathPix's four units.
                #
                # The mark is read as a BOUNDARY and nobody's text is
                # rewritten. Stripping it was tried and cost 8 of
                # texbook Appendix G's 34 numbered rules their line in
                # the projection, which is why `join_stated` leaves a
                # line that states no join to its caller verbatim.
                #
                # A footnote block's children are decided ABOVE and
                # never reach here: their first child carries the
                # block's "\n\n" and the block's own edges already
                # flush, so this cannot cut one in half again.
                #: ...UNLESS THE PAGE ITSELF SAYS OTHERWISE. See
                #: `_column_states_an_indent` and `_ENV_OPENER`: where
                #: the column indents its paragraphs and this line sits
                #: on the body edge without a printed environment label,
                #: the page's own convention is the better evidence and
                #: the mark is overruled. Measured on all ten documents
                #: of the Gemma4 set; the table is in
                #: tests/test_the_reading_says_where_a_paragraph_starts.py
                st.flush()
                self.bump("paragraphs_started_by_the_readings_marker")
            elif _is_first_line(x0, page, st.edges):
                # the page's own indent says a new paragraph starts here
                st.flush()
                self.bump("paragraphs_started_by_an_indent")
            elif group != (None, None) and group != st.current.get("group"):
                st.flush()
            elif (_CAPTION_START.match(stripped)
                    and st.current.get("kind") != "caption"):
                # a caption starts its OWN paragraph, never rides the tail
                # of the previous one
                st.flush()
            elif (y is not None and st.current.get("_last_y") is not None):
                # A PARAGRAPH ENDS AT A BLANK BAND, prose as well as
                # caption. It was gated to captions, and 0864 p4 read by
                # glyphdrill3 shows what that cost: one Paragraph holding
                # the results paragraph, the section heading "6 Conclusion"
                # and the Conclusion paragraph, with a rectangle 1479 px
                # tall over half the column. The same weld joined a
                # Conclusion to an "Acknowledgements" block on
                # lib:5a5c76391c9c p12.
                #
                # Nothing else in the data could stop it there: the heading
                # is typed `text` so it is prose, it is not indented, and
                # that reading states no block_num/par_num, so the group
                # test above skips itself. The gap is the signal that IS
                # present -- pitch about 61 px, the band above the heading
                # 187 px and above the Conclusion 137 px.
                #
                # A display between two prose runs does NOT depend on this:
                # `find_items` already flushes on any non-prose line type.
                #: THE JUMP'S SIZE, NOT ITS DIRECTION. This read
                #: `gap = y - _last_y` and tested `gap > 1.6 * ref`, which
                #: is downward only. Reading order jumps UP at every
                #: column break -- the foot of the left column to the head
                #: of the right -- and an upward jump is negative, so the
                #: paragraph ran on across it. On lib:d68e0271bd4d p400,
                #: the book's index, obj_e390e3cade20 held three lines at
                #: y 1937, 1973 and 322: a union box down the whole column
                #: that overlapped every object between, and most of that
                #: page's 15 overlap findings. Upwards the gap is stronger
                #: evidence, not weaker: running text never goes back up.
                gap = abs(y - st.current["_last_y"])
                pitches = st.current.get("_pitches") or []
                ref = sum(pitches) / len(pitches) if pitches else None
                if ((ref and gap > 1.6 * ref)
                        or (ref is None and h and gap > 1.8 * h)):
                    st.flush()

    def _start(self, st: "_Run", anchor, payload, line: dict) -> None:
        """Open a paragraph on this line."""
        page, text, stripped, y = line["page"], line["text"], line["stripped"], line["y"]
        group, block = line["group"], line["block"]
        # T-0156 — A BREAK BEFORE THE FIRST LINE HAS NO LINE TO BREAK.
        #
        # `text_display` states the break that PRECEDES its line, so
        # MathPix writes ` \\ sreyasi@mpi-inf.mpg.de` for a line that
        # follows one. Kept verbatim at the head of a block that
        # statement becomes a paragraph-leading `\\`, and LaTeX
        # answers "There's no line here to end" — 15 of the eight
        # e-prints' 146 errors, all in 1909.00741's author and
        # affiliation block, where every line carries one.
        #
        # The break is meaningful BETWEEN lines and says nothing at
        # the start of one, so it is dropped only there. The line's
        # own text is untouched: the reading's `text` field for that
        # line is `sreyasi@mpi-inf.mpg.de`, and this restores exactly
        # that.
        text = _LEADING_BREAK.sub("", text, count=1)
        st.current = {
            "page": page,
            "start_anchor": anchor,
            "end_anchor": anchor,
            "lines": [(anchor, text, payload)],
            "text": text,
            "from_line_index": payload.get("_line_index"),
            "to_line_index": payload.get("_line_index"),
            "group": group,
            "footnote_block": block,
            "kind": ("caption" if _CAPTION_START.match(stripped)
                     else "prose"),
            "_last_y": y,
            "_pitches": [],
        }

    def _extend(self, st: "_Run", anchor, payload, line: dict) -> None:
        """Join this line to the open paragraph by the join its subtype states."""
        text, y = line["text"], line["y"]
        if y is not None and st.current.get("_last_y") is not None:
            st.current["_pitches"].append(y - st.current["_last_y"])
        if y is not None:
            st.current["_last_y"] = y
        st.current["end_anchor"] = anchor
        st.current["lines"].append((anchor, text, payload))
        # 256/T-0010 — the line's own subtype states how it attaches to
        # the one before it. This used to be an unconditional space,
        # which put one into the middle of every hyphenation-broken
        # word: 31 of 143 stated no-space joins on Killing, Math. Ann.
        # 33 (1889) read "Transformations gruppen". The rule was already
        # written down in STATED_JOIN and already tested — against the
        # Dehyphenate MUTATOR, which no build command runs. props.text
        # is composed here, so the join has to be honoured here.
        # A line that states nothing keeps the join this composer
        # always did, verbatim: `text_display`'s own leading "\n\n"
        # is MathPix saying the line begins a block, and all 34
        # numbered rules of texbook Appendix G start one that way.
        action = STATED_JOIN.get(payload.get("subtype") or "")
        if action is None:
            st.current["text"] += " " + text
        else:
            prev_line = st.current["lines"][-2][2] if len(st.current["lines"]) > 1 else {}
            head, chunk, dropped = join_stated(
                st.current["text"], text, action,
                st.compounds,
                (prev_line or {}).get("text") or "")
            st.current["text"] = head + chunk
            if dropped:
                st.current["soft_breaks_joined"] = (
                    st.current.get("soft_breaks_joined", 0) + 1)
        st.current["to_line_index"] = payload.get("_line_index")

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        paragraph_no = self.bump("paragraphs_created")
        obj = DocObject(
            type="Paragraph",
            props={
                "paragraph_index": paragraph_no,
                "kind": item.get("kind", "prose"),
                "page": item["page"],
                "from_line_index": item["from_line_index"],
                "to_line_index": item["to_line_index"],
                "text": item["text"].strip(),
                "num_lines": len(item["lines"]),
                "bibkey": self.bibkey,
            },
        )
        # a paragraph made only of a float's caption lines is that caption:
        # the float prints it, so a projection does not print it again
        owners = {(ln[2] or {}).get("_caption_of") for ln in item["lines"]}
        if len(owners) == 1 and None not in owners:
            obj.props["caption_of"] = owners.pop()
            self.bump("paragraphs_that_are_a_float_caption")
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["start_anchor"],
            end=item["end_anchor"],
            role="surface",
        ))
        return obj
