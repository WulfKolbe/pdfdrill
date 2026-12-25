"""Lines whose text an object already holds, so no Paragraph prints them again.

Every text the reading holds once is printed once. docmodel-d3 measured on 110
library files that it was not: Diagram captions 338 of 338, Picture 66 of 66,
Table 61 of 61 and Abstract 90 of 92 stood in the Markdown twice, once in their
object and once in a Paragraph. The object took the text from a line; the line
stayed prose, because taking a line's text never claimed the line.

Two shapes, both stated by the reading:

  * A CHILD LINE OF AN OWNED LINE. MathPix hangs an abstract's, a margin
    note's, a heading's and a complex table cell's text off the container as
    `children_ids`. The owning module joins the children into its object; the
    children are typed `text`, so ParagraphProcessor composed them again.
    Held: every text child of a line an Abstract or a Sidenote realizes; the
    first child of a heading a Section realizes (the Section's title is read
    from it); a child of a TableCell whose words the cell already carries.
  * A CAPTION A FIGURE TOOK (marked, not held). Picture, Diagram and Table read their caption
    from `\\caption{}` in the float's own `text_display`, from `caption_id`, or
    from a labelled neighbour; the same words stand as a `figure_label` line
    (its text in its children) or as `text` lines beside the float: the lines
    within a few lines of the float, on its page, whose words all stand in the
    caption the object carries. These are NOT held: the caption keeps its own
    box as a Paragraph (pagecheck's reference counts it as a unit of its own:
    holding it cost the board fixture 0864 p3 one matched unit). The lines are
    marked `_caption_of: <float id>`, the Paragraph built from them carries
    `caption_of`, and a projection prints it once, with its float
    (`docops.projectors.common.printed_with_its_float`). A caption no figure
    took is not marked, and stays a paragraph (`caption_unattached`).
  * THE DOCUMENT TITLE. `page._extract_title` copies the front matter's
    `title` line into `meta["title"]`, which every projection prints as the
    title; the line itself was a Paragraph too. Held: a `title` line on the
    first pages whose words are the meta title's.

A FOOTNOTE BLOCK is not held: the footnote module leaves its lines unclaimed
on purpose, and `pdfdrill model`'s cleanup (`heading_cleanup.
extract_footnote_paragraphs`) adopts the Paragraph built over them into the
Footnote, which is what removes the second copy there (measured on three
library models: Markdown footnotes printed twice 4, 6, 4 -> 0, 0, 0).

`stamp(doc, stream)` marks each held line `_held_by: <object type>`;
ParagraphProcessor skips those lines and UnclaimedLineProcessor counts them as
claimed. Caption lines are marked `_caption_of` instead (above).
"""
from __future__ import annotations

import re

from docmodel.line_content import line_content

from .modules._captions import parse_caption, printed_label

#: Objects that span lines without holding their text (see unclaimed.py).
_CONTAINERS = frozenset({"Page", "Document", "Paragraph", "ReadingRecord"})
#: Owners that join ALL their line's text children into their own text.
_ALL_CHILDREN = frozenset({"Abstract", "Sidenote"})
_FLOATS = frozenset({"Picture", "Diagram", "Table"})
#: How far from the float a caption line may stand, in stream lines.
_CAPTION_WINDOW = (4, 6)
#: The pages `page._extract_title` reads the document title from.
_FRONT_PAGES = 5
_MIN = 12


def _norm(s: str) -> str:
    s = re.sub(r"\\[()\[\]]|[{}$]", " ", s or "")
    return re.sub(r"\s+", " ", s).strip().lower()


def _body(s: str) -> str:
    return _norm(parse_caption(s or "")[2])


def _part_of(line: str, cap: str) -> bool:
    """The line's words, all of them, stand in the caption: its first line or
    a continuation. "Hier steht: <caption>, und mehr." is not part of it.
    (It was `line[:40] in cap or cap[:40] in line`, which took that sentence
    and printed it nowhere -- docmodel-d3, 2 of 663 captions in 898 files.)"""
    if len(line) < _MIN or len(cap) < _MIN:
        return False
    # a word broken at the line's end ("corre-") is whole in the caption
    return line in cap or (line.endswith("-") and line[:-1] in cap)


def stamp(doc, stream) -> dict:
    """Mark the held lines `_held_by`; return {object type: lines held}."""
    anchors = list(stream.anchors)
    index = {a: i for i, a in enumerate(anchors)}
    by_id = {}
    for a in anchors:
        lid = stream.payload[a].get("id")
        if lid:
            by_id[lid] = a
    owner: dict = {}                  # anchor -> object, the narrowest first
    for obj in doc.objects.values():
        if obj.type in _CONTAINERS:
            continue
        for rz in obj.realizations:
            if rz.stream != getattr(stream, "name", rz.stream):
                continue
            i, j = index.get(rz.start), index.get(rz.end)
            if i is None or j is None:
                continue
            if j < i:
                i, j = j, i
            for k in range(i, j + 1):
                owner.setdefault(anchors[k], obj)
    held: dict = {}
    captions: dict = {}               # anchor -> the float's id

    def hold(a, kind: str) -> None:
        if a is not None and a not in held:
            held[a] = kind

    # 1. children of an owned line
    for a in anchors:
        pl = stream.payload[a]
        kids = pl.get("children_ids") or []
        obj = owner.get(a)
        if not kids or obj is None:
            continue
        kid_anchors = [by_id.get(c) for c in kids]
        if obj.type in _ALL_CHILDREN:
            for ka in kid_anchors:
                if ka is not None and stream.payload[ka].get("type") == "text":
                    hold(ka, obj.type)
        elif obj.type == "Section" and pl.get("type") == "section_header":
            hold(kid_anchors[0], "Section")
        elif obj.type == "TableCell":
            cell = _norm(str(obj.props.get("text") or ""))
            for ka in kid_anchors:
                if ka is None:
                    continue
                t = _norm(line_content(stream.payload[ka]))
                if t and t in cell:
                    hold(ka, "TableCell")

    # 1c. the title the projections print from `meta["title"]`
    title = _norm(str(doc.meta.get("title") or ""))
    if len(title) >= 3:
        for a in anchors:
            pl = stream.payload[a]
            if pl.get("type") != "title" or (pl.get("_page") or 1) > _FRONT_PAGES:
                continue
            kids = [by_id.get(c) for c in (pl.get("children_ids") or [])]
            kids = [ka for ka in kids if ka is not None]
            words = line_content(pl)
            if not words.strip() and kids:
                words = " ".join(line_content(stream.payload[ka]) for ka in kids)
            w = _norm(words)
            if w and w in title:
                hold(a, "Title")
                for ka in kids:
                    hold(ka, "Title")

    # 2. captions a float took
    for obj in doc.objects.values():
        if obj.type not in _FLOATS or not obj.realizations:
            continue
        cap = _body(str(obj.props.get("caption") or ""))
        if len(cap) < _MIN:
            continue
        at = index.get(obj.realizations[0].start)
        if at is None:
            continue
        page = stream.payload[anchors[at]].get("_page")
        lo, hi = max(0, at - _CAPTION_WINDOW[0]), min(len(anchors), at + _CAPTION_WINDOW[1] + 1)
        for k in range(lo, hi):
            a = anchors[k]
            pl = stream.payload[a]
            if k == at or a in held or pl.get("_page") != page:
                continue
            if pl.get("type") not in ("figure_label", "caption", "text"):
                continue
            kids = [by_id.get(c) for c in (pl.get("children_ids") or [])]
            kids = [ka for ka in kids if ka is not None]
            words = line_content(pl)
            if not words.strip() and kids:
                words = " ".join(line_content(stream.payload[ka]) for ka in kids)
            if _part_of(_body(words), cap):
                for x in [a] + kids:
                    if x not in held:
                        captions.setdefault(x, obj.id)
                # the label the line prints, when the float read none: its
                # caption paragraph is not printed, so the float has to say it
                kind, num, _ = parse_caption(words.strip())
                if num and obj.props.get("refnum") in (None, ""):
                    obj.props["kind"] = obj.props.get("kind") or kind
                    obj.props["refnum"] = num
                    obj.props["label"] = printed_label(words.strip())

    counts: dict = {}
    for a, kind in held.items():
        stream.payload[a]["_held_by"] = kind
        counts[kind] = counts.get(kind, 0) + 1
    for a, fid in captions.items():
        stream.payload[a]["_caption_of"] = fid
        counts["caption_lines"] = counts.get("caption_lines", 0) + 1
    return counts
