"""
ListProcessor (procOrder 10).

248 — MathPix TYPES list items, and until now this module ignored that and
re-derived them lexically. `"list_item"` appeared nowhere in src/: 80,035 lines
across 882 of 1,350 corpus documents, skipped by `type != "text": continue`.

The container carries the structure, not the words: 75% have EMPTY text and
`children_ids` pointing at the lines that hold them — usually `text`, but also
math, equation_number, nested list_item and diagram. So the old scan was not
missing the items (the children are text lines and do start with markers); it
was missing their BOUNDARIES. A two-line item became one item plus a stray
paragraph, an item whose marker MathPix consumed became nothing, and nesting
was invisible.

Containers are read first. A text line already claimed by a container is not
scanned again, so nothing is counted twice. Lines outside any container still
go through the lexical path, which is the only thing that works on documents
MathPix typed no list_item for at all.

Detects list items inside text lines by looking at a leading marker:
  - Bullets: -, *, •, ○, ▪, etc.
  - Numbered: '1.', '2)', ...
  - Lettered: 'a.', 'b)', ...
Each becomes a ListItem DocObject. Adjacent items at the same nesting level
could in principle be grouped into a List object, but the simple TS port did
not do this; we keep parity.
"""
from __future__ import annotations
from docmodel.line_content import line_content

import re
from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization
from ..page_edges import _body_edges
from ..text_utils import STATED_JOIN, join_stated_lines


_BULLET = re.compile(r"^([•○▪\-*\u2022\u2023\u25E6\u2043\u2219])\s+")
_NUMBERED = re.compile(r"^(\d+[.)])\s+")
_LETTERED = re.compile(r"^([a-zA-Z][.)])\s+")

# "Strong" bullet glyphs (NOT '-'/'*', too ambiguous mid-line). When one of
# these appears *mid-line*, the line is a run of bullet items the OCR merged
# without a linefeed — split it into separate items.
_STRONG_BULLET = re.compile("[•‣◦⁃∙▪●○∙]")


#: Headings that open a bibliography. The span ends at the NEXT heading, so a
#: lettered list in an appendix after the references is still reachable.
_BIB_HEADINGS = frozenset({"references", "bibliography", "reference list",
                           "works cited", "literature", "literatur"})


def _bibliography_span(stream) -> tuple:
    """`(start, stop)` indices into `stream.anchors` covering the bibliography,
    or `(len, len)` when the document has none.

    The heading is the witness — typed by MathPix as `section_header`, or
    promoted from a plain `text` line by HeaderProcessor (procOrder 8, before
    this module at 10), which is how a document whose `References` MathPix typed
    `text` still gets its bibliography recognised (811).
    """
    n = len(stream.anchors)
    start = n

    def _caption(pl) -> str:
        kids = pl.get("children_ids") or []
        if kids:
            for a in stream.anchors:                     # child text, if any
                c = stream.payload[a]
                if c.get("id") == kids[0]:
                    return str(c.get("text") or pl.get("text") or "")
        return str(pl.get("text") or "")

    def _is_heading(pl) -> bool:
        return pl.get("type") == "section_header" or bool(pl.get("_promoted_heading"))

    for i, a in enumerate(stream.anchors):
        pl = stream.payload[a]
        if not _is_heading(pl):
            continue
        cap = _caption(pl).strip().lower().rstrip(".:").strip()
        if cap in _BIB_HEADINGS:
            start = i
            break
    if start == n:
        return (n, n)
    stop = n
    for j in range(start + 1, n):
        if _is_heading(stream.payload[stream.anchors[j]]):
            stop = j
            break
    return (start, stop)


def _detect_marker(text: str) -> Optional[str]:
    for rx in (_BULLET, _NUMBERED, _LETTERED):
        m = rx.match(text)
        if m:
            return m.group(1)
    return None


def _split_bullets(text: str) -> list[tuple[str, str]]:
    """Return [(marker, content)] for a line.

    If a strong bullet glyph appears mid-line (merged bullets, no linefeed),
    split into one item per segment. Otherwise a single leading-marker item,
    or [] when the line isn't a list item.
    """
    if text and _STRONG_BULLET.search(text[1:]):
        segs = [s.strip() for s in _STRONG_BULLET.split(text) if s.strip()]
        return [("•", s) for s in segs]
    marker = _detect_marker(text)
    if marker:
        content = re.sub(r"^" + re.escape(marker) + r"\s+", "", text).strip()
        return [(marker, content)]
    return []


#: T-0154 — HOW FAR LEFT OF ITS MARKER A CONTINUATION MAY STAND, in em.
#:
#: A list item's continuation hangs under its marker, or at the marker's own
#: edge. It is never many em to the LEFT. The reading says otherwise where it
#: stamps `continues_line_*` across a centred heading onto the body column
#: beneath it, and the tail walk below believed it: on BH3 p37 the ListItem
#: read "Projektionen in Zeit und Raum Aus der Exponentenmenge ..." and 48 of
#: that page's lines sat inside two items.
#:
#: MEASURED over the ten-document Gemma4 set at 6980ef0, all 24 lexical items
#: with a stated tail: 18.8, 10.3 and 9.5 em of outdent (a running head with
#: its folio, and two chapter headings), then a gap, then 1.8 em and below for
#: the remaining 21 — real bullets, real hanging indents, real sub-lists.
#: Nothing lies between 1.8 and 9.5 em, so every threshold in that range
#: answers identically and this one is not tuned.
#:
#: Only the TAIL is refused. The marker line stays a one-line item and the
#: prose goes back to `ParagraphProcessor`, which has its own measured rules
#: for where a paragraph begins. Whether a centred `1. ` line is a heading
#: rather than a list item at all is a separate question, left open.
_OUTDENT_EM = 4.0

#: What `ParagraphProcessor` counts as prose when it measures a page's edges.
#: Named here rather than imported so this module does not depend on that one;
#: `docmodel.page_edges` is the shared measurement both of them read.
_PROSE_TYPES = {"text", "title", "quote"}


class ListProcessor(BaseModule):
    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        items: list[dict[str, Any]] = []
        global_index = 0
        # T-0154 — the page's own em, for the outdent test on the tail walk
        # below. `_body_edges` is keyed by page and abstains where a page has
        # too few prose lines to measure; `_em_of` then answers None and the
        # test is not applied.
        page_edges = _body_edges(stream, _PROSE_TYPES)

        def _em_of(page) -> "float | None":
            e = page_edges.get(page)
            return float(e[1]) if e and e[1] else None

        # ---- 248: the typed containers first --------------------------------
        by_id: dict[str, dict] = {}
        anchor_by_id: dict[str, Any] = {}
        for a in stream.anchors:
            pl = stream.payload[a]
            lid = pl.get("id")
            if lid:
                by_id[lid] = pl
                anchor_by_id[lid] = a
        claimed: set = set()          # text lines a container already owns
        for anchor in stream.anchors:
            payload = stream.payload[anchor]
            if payload.get("type") != "list_item":
                continue
            # A list INSIDE A FOOTNOTE is the footnote's text. FootnoteProcessor
            # (procOrder 2) stamped the block's lines `_footnote_block`; taken
            # here, they cut the block's Paragraph after its first line, the
            # `\footnotetext{` lost its closing brace, and the footnote repair
            # could not take it -- the footnote stood twice (lib:e8868a147969).
            if payload.get("_footnote_block"):
                self.bump("list_lines_left_to_their_footnote")
                continue
            marker, content, kids = self._from_container(payload, by_id)
            for cid in kids:
                claimed.add(cid)
            if not content:
                continue
            # 811 — TELL THE PARAGRAPH PROCESSOR. `claimed` stops THIS module
            # scanning a child twice, but ParagraphProcessor reads the stream
            # for itself: 248 put the `list_item` CONTAINER in its break types
            # and the children are typed `text`, which is a prose type, so every
            # one of them also landed in a Paragraph. The list text then exists
            # twice — as a ListItem and inside a paragraph — which is what a
            # consumer sees as "list items duplicated inside paragraphs".
            # Measured: 167,312 such lines in 899 of 1,500 documents.
            #
            # Stamped only for a container that PRODUCED content, and
            # `_from_container` folds every text child into that content, so
            # dropping them from the prose run loses nothing. Non-text children
            # (math, equation_number, nested items) are break types already;
            # stamping them changes nothing.
            for cid in kids:
                child = by_id.get(cid)
                if child is not None:
                    child["_in_list_item"] = True
            global_index += 1
            items.append({
                "anchor": anchor,
                "marker": marker,
                "content": content,
                "page": payload.get("_page"),
                "line_index": payload.get("_line_index"),
                "list_index": global_index,
                "source": "typed",
                "child_ids": kids,
            })

        # ---- the lexical path, for lines no container claimed ---------------
        bib = _bibliography_span(stream)
        for idx, anchor in enumerate(stream.anchors):
            payload = stream.payload[anchor]
            if payload.get("type") != "text":
                continue
            if payload.get("id") in claimed:
                continue
            # 811 — NOT INSIDE THE BIBLIOGRAPHY. A reference entry begins with
            # an author initial, and `_LETTERED` reads `D. Al-Jumeily, A.
            # Hussain, H. Tawfik, J. Hind (Eds.), Proceedings of the 10th…` as
            # a lettered list item with marker `D.`. Measured over the corpus's
            # lines.json: 6,153 such lines in 442 of 1,500 documents. Only the
            # LEXICAL path is suppressed — a list MathPix actually typed inside
            # an appendix still becomes one through the container path above.
            if bib[0] <= idx < bib[1]:
                self.bump("lexical_items_refused_in_bibliography")
                continue
            if payload.get("_footnote_block"):         # a footnote's text, as above
                self.bump("list_lines_left_to_their_footnote")
                continue
            text = (payload.get("text") or "").strip()
            # One line may carry several bullets the OCR merged (no linefeed):
            # _split_bullets returns one (marker, content) per item.
            bullets = _split_bullets(text)
            if not bullets:
                continue
            # T-0010 a — A CONTINUATION LINE CANNOT START A LIST ITEM, and
            # lines.json says which lines continue. This path reads a leading
            # token lexically, so it reads German prose abbreviations and
            # broken formulas as markers: on Killing, Math. Ann. 33 it made
            # items out of "z. B. \(\omega_\alpha=...\)" (marker "z."),
            # "- 1 ; für \(\mu,\nu=1\ldots l\)" (marker "-") and the inline
            # enumeration "a) ganz allgemeine Transformationen, b) die
            # Haupttransformationen" — 6 of its 7 lexical items. Every one of
            # the six carries `continues_line_space`/`_newline`: MathPix says
            # the line continues the sentence above it, so the token is not a
            # marker. All 22 genuine rules of texbook Appendix G carry no
            # subtype at all, so none of them is touched.
            #
            # This guard matters more since the claim below: a refused item
            # used to be harmless duplication, and would now take its line out
            # of the prose entirely.
            if payload.get("subtype") in STATED_JOIN:
                self.bump("lexical_items_refused_on_a_continuation_line")
                continue
            # T-0010 a — AND CLAIM THE REST OF THE ITEM. 811 stamped the
            # container path's children so ParagraphProcessor would not compose
            # them a second time, and left this path unstamped, so every
            # lexically-detected item kept being composed twice: once as the
            # ListItem (its marker line alone, cut mid-sentence) and once inside
            # a Paragraph that ran on through the whole list. On texbook
            # Appendix G one Paragraph held 46 lines — rules 6 to 22 — while
            # those same rules each stood as a ListItem beside it.
            #
            # The continuation lines are not a guess: a line whose own subtype
            # is `continues_line_*` says it continues the line before it. Those
            # belong to this item, are folded into its content with the stated
            # join, and are stamped so prose does not take them again.
            tail: list[tuple[str, str]] = []
            tail_ids: list[str] = []
            tail_end = anchor
            for nxt_anchor in stream.anchors[idx + 1:]:
                nxt = stream.payload[nxt_anchor]
                if nxt.get("type") != "text":
                    break
                if nxt.get("subtype") not in STATED_JOIN:
                    break
                if nxt.get("id") in claimed:
                    break
                nxt_text = (line_content(nxt)).strip()
                if not nxt_text or _split_bullets(nxt_text):
                    break        # a new item starts here; it is not our tail
                # T-0154 — AND IT DOES NOT STAND LEFT OF THE MARKER. See
                # `_OUTDENT_EM`: a continuation hangs under its marker or at
                # the marker's edge, never many em to its left. The reading
                # stamps the join across a centred heading onto the body
                # column under it, and believing that took the whole rest of
                # the page into the item.
                em = _em_of(payload.get("_page"))
                mx = (payload.get("region") or {}).get("top_left_x")
                nx = (nxt.get("region") or {}).get("top_left_x")
                if (em and mx is not None and nx is not None
                        and float(mx) - float(nx) > _OUTDENT_EM * em):
                    self.bump("tails_refused_left_of_their_marker")
                    break
                tail.append((nxt_text, nxt.get("subtype") or ""))
                tail_end = nxt_anchor
                if nxt.get("id"):
                    tail_ids.append(nxt.get("id"))
            for i, (marker, content) in enumerate(bullets):
                if not content:
                    continue
                global_index += 1
                # only the LAST bullet on the line continues onto the next one
                if tail and i == len(bullets) - 1:
                    content = join_stated_lines([(content, "")] + tail)
                items.append({
                    "anchor": anchor,
                    # the surface runs to the last line folded in, so the item's
                    # geometry covers what its content now says
                    "end_anchor": (tail_end if tail and i == len(bullets) - 1
                                   else anchor),
                    "marker": marker,
                    "content": content,
                    "page": payload.get("_page"),
                    "line_index": payload.get("_line_index"),
                    "list_index": global_index,
                    "source": "lexical",
                    "child_ids": list(tail_ids),
                })
            if payload.get("id"):
                payload["_in_list_item"] = True
                self.bump("lexical_marker_lines_claimed")
            for lid in tail_ids:
                ch = by_id.get(lid)
                if ch is not None:
                    ch["_in_list_item"] = True
                    self.bump("lexical_continuation_lines_claimed")
        return items

    @staticmethod
    def _from_container(payload: dict, by_id: dict) -> tuple:
        """(marker, content, child ids) for a typed `list_item` line.

        The container's own text is used when it has one (25% of them do);
        otherwise the content is its `text` children joined — which is what
        makes a two-line item ONE item instead of an item plus a stray
        paragraph. Non-text children (math, equation_number, nested items) are
        claimed so nothing scans them twice, but they are not folded into the
        content string: an equation inside a list item is an Equation, and
        flattening it into prose would lose it.
        """
        kids = list(payload.get("children_ids") or [])
        own = (payload.get("text") or "").strip()
        parts: list[tuple[str, str]] = []
        text_kids: list[str] = []
        for cid in kids:
            ch = by_id.get(cid)
            if not ch or ch.get("type") != "text":
                continue
            text_kids.append(cid)
            t = (ch.get("text") or "").strip()
            if t:
                parts.append((t, ch.get("subtype") or ""))
        # 256/T-0010 — a two-line item's second line states how it joins the
        # first. Joined with a space here, "bound" + "ary item" came out as
        # "bound ary item" (texbook Appendix G, rule at line 57).
        raw = own or join_stated_lines(parts)
        if not raw:
            return "", "", text_kids
        marker = _detect_marker(raw) or "\u2022"
        content = re.sub(r"^" + re.escape(marker) + r"\s+", "", raw).strip() \
            if _detect_marker(raw) else raw
        return marker, content, text_kids

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        obj = DocObject(
            type="ListItem",
            props={
                "marker": item["marker"],
                "content": item["content"],
                "page": item["page"],
                "line_index": item["line_index"],
                "list_index": item["list_index"],
                # 248: which path found it — a typed container or the lexical
                # fallback. Without it the two are indistinguishable after the
                # fact, and the whole point of the change is measurable only
                # if they are not.
                "detected_by": item.get("source", "lexical"),
                "bibkey": self.bibkey,
            },
        )
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["anchor"], end=item.get("end_anchor") or item["anchor"],
            role="surface",
        ))
        self.bump("list_items_created")
        return obj
