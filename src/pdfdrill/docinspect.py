#!/usr/bin/env python3
"""
docinspect.py — a DevTools-style inspector view over a pdfdrill docmodel.

This is an ADDITIONAL lens on the same 600-DPI pyramid that the existing
OpenSeadragon viewer uses (tools/imageserver/). Where that viewer is a deep-zoom
image, this one overlays the *docmodel* on the page and lets you drill into every
element the way Chrome's "Inspect element" does:

  ┌───────────────────────────────┬───────────────────────────┐
  │  PAGE (pixel-faithful 600 DPI) │  ELEMENTS  (DOM-like tree) │
  │  every DocObject drawn as a    │  Document ▸ Page 3 ▸ …     │
  │  hover/click highlight box     │    [Diagram] Fig 1 …       │
  │        ── or ──                │    [Formula] 64.5×…        │
  │  REFLOW (arXiv/LaTeX2HTML-ish  ├───────────────────────────┤
  │  reading order, KaTeX + crops) │  INSPECTOR (selected elem) │
  │                                │  type · page · region ·   │
  │                                │  latex(KaTeX) · props ·   │
  │                                │  realizations · alignments │
  └───────────────────────────────┴───────────────────────────┘

Hovering an element in the tree highlights its box on the page (and vice
versa); selecting shows its full record. The reflow tab reconstructs a near-
identical reading-order HTML from the model (headings, prose, KaTeX math,
cropped figures) — the docmodel analogue of arXiv's LaTeX2HTML output, except
the source of truth is the layered docmodel rather than raw .tex.

DATA IN
  model.docmodel.json   the DocObject graph (streams / objects / alignments)
  <name>.tiddlers.json  optional, for the rendered templated content

IMAGE SOURCE (one of)
  --pages-dir DIR    page images at DIR/p{N}.png (a 600-DPI folder)
  --image-base URL   a mathpix_server.py origin (/pages/pN.png + /cropped/…)
  --embed            inline downscaled page images as data: URIs; figures are
                     cropped client-side from the page image (self-contained,
                     offline — this is the mode for the Claude.ai preview)

The core is pure-stdlib. --embed uses Pillow (already a pdfdrill dep) to
downscale the page images before inlining.

CLI
  python3 tools/docinspect.py MODEL.docmodel.json --pages-dir PAGES -o out.html
  python3 tools/docinspect.py MODEL.docmodel.json --embed --embed-dpi 120 -o out.html
"""
from __future__ import annotations
from docmodel.line_content import line_content

import argparse
import base64
import html
import io
import json
import os
import sys
from typing import Any, Optional

# ---------------------------------------------------------------------------
# Model loading + geometry
# ---------------------------------------------------------------------------

# Content object types that participate in the reading-order reflow, in the
# rough visual weight we give them.
_TEXTY = {"Abstract", "Paragraph", "ListItem", "Footnote", "Sidenote", "Caption"}
_IMAGEY = {"Picture", "Diagram", "Chart"}


# ---------------------------------------------------------------------------
# Bilingual documents
# ---------------------------------------------------------------------------
#
# `pdfdrill translate` replaces prose IN PLACE and keeps the original under
# `<field>_source`, so a translated model carries both languages on every prose
# object and the inspector can offer either. The props name is not always the
# rec key the renderers read (a Footnote's prose lives in `content` but renders
# from `text`), so the map is explicit.
#: model field -> the key the inspector RECORD carries it under. The set of
#: fields and the rule for what counts as a twin live in `docops.language`,
#: which the Markdown and LaTeX projections read too — two surfaces must not
#: hold two opinions about what a second language IS.
_ALT_FIELDS = {"text": "text", "caption": "caption",
               "content": "text", "raw_text": "raw_text"}

# code -> flag. Regional variants first (DeepL speaks EN-US / PT-BR), then the
# bare language. A language we have no flag for still gets a GLOBE, never an
# empty string — a blank option in a selector reads as a broken widget.
_FLAGS = {
    "en-us": "\U0001F1FA\U0001F1F8", "en-gb": "\U0001F1EC\U0001F1E7",
    "pt-br": "\U0001F1E7\U0001F1F7", "pt-pt": "\U0001F1F5\U0001F1F9",
    "zh-hans": "\U0001F1E8\U0001F1F3", "zh-hant": "\U0001F1F9\U0001F1FC",
    "en": "\U0001F1EC\U0001F1E7", "de": "\U0001F1E9\U0001F1EA",
    "fr": "\U0001F1EB\U0001F1F7", "es": "\U0001F1EA\U0001F1F8",
    "it": "\U0001F1EE\U0001F1F9", "nl": "\U0001F1F3\U0001F1F1",
    "pt": "\U0001F1F5\U0001F1F9", "ru": "\U0001F1F7\U0001F1FA",
    "uk": "\U0001F1FA\U0001F1E6", "pl": "\U0001F1F5\U0001F1F1",
    "cs": "\U0001F1E8\U0001F1FF", "sk": "\U0001F1F8\U0001F1F0",
    "sl": "\U0001F1F8\U0001F1EE", "hu": "\U0001F1ED\U0001F1FA",
    "ro": "\U0001F1F7\U0001F1F4", "bg": "\U0001F1E7\U0001F1EC",
    "el": "\U0001F1EC\U0001F1F7", "tr": "\U0001F1F9\U0001F1F7",
    "sv": "\U0001F1F8\U0001F1EA", "da": "\U0001F1E9\U0001F1F0",
    "nb": "\U0001F1F3\U0001F1F4", "no": "\U0001F1F3\U0001F1F4",
    "fi": "\U0001F1EB\U0001F1EE", "et": "\U0001F1EA\U0001F1EA",
    "lv": "\U0001F1F1\U0001F1FB", "lt": "\U0001F1F1\U0001F1F9",
    "ja": "\U0001F1EF\U0001F1F5", "ko": "\U0001F1F0\U0001F1F7",
    "zh": "\U0001F1E8\U0001F1F3", "ar": "\U0001F1F8\U0001F1E6",
    "he": "\U0001F1EE\U0001F1F1", "hi": "\U0001F1EE\U0001F1F3",
    "id": "\U0001F1EE\U0001F1E9",
}
_GLOBE = "\U0001F310"

# Enough prose to detect on. The detector's stopword fallback is weak on a
# handful of words, and a whole book is wasted work.
_LANG_SAMPLE_CHARS = 4000


def flag_for(code: str) -> str:
    """Flag emoji for a language code. Emoji, not an image file: the inspector
    is a SINGLE self-contained HTML (it is opened from disk, from drillui, and
    embedded as an artifact), and a referenced flag PNG would 404 in all three."""
    c = (code or "").strip().lower().replace("_", "-")
    if c in _FLAGS:
        return _FLAGS[c]
    return _FLAGS.get(c.split("-", 1)[0], _GLOBE)


def svg_inline(svg: Any, token: "str | None" = None) -> str:
    """A dvisvgm output reduced to its root `<svg>` element, ready for innerHTML.

    dvisvgm emits a full XML document — declaration, DOCTYPE, a generator
    comment — and none of that is markup a browser renders inside an element:
    it lands as literal text above the figure. Anything that is not an SVG at
    all yields "" rather than half-markup.

    `token` namespaces the internal ids. dvisvgm numbers its glyph paths per
    FILE, so every figure restarts at g0-1; inlined into one page the second
    figure's `<use href="#g0-48">` resolved to the FIRST figure's glyph and the
    figure rendered with the wrong letters — 33% of the glyph references on
    sample2020thesis. See `pdfdrill.svg_ids`.
    """
    from .svg_ids import inline_body
    return inline_body(svg, token)


def element_translations(props: dict) -> dict[str, str]:
    """rec-key -> the ORIGINAL-language string, for each prose field the
    translator replaced in place. `{}` for a monolingual object.

    An IDENTICAL twin is not a translation: transclusion materialisation also
    writes `text_source`, and treating that as a second language would put a
    language switch on every materialised paragraph in the library.
    """
    from docops import language
    out: dict[str, str] = {}
    for field, original in language.twins(props).items():
        out[_ALT_FIELDS.get(field, field)] = original
    return out


def _detect_lang(text: str) -> str:
    """ISO code for `text`, or "und". Uses the features package's multi-engine
    detector (which has a pure-Python stopword fallback, so this works with no
    optional deps installed and no network)."""
    try:
        from features.extract_language import language_of
        return language_of(text) or "und"
    except Exception:
        return "und"


def document_languages(model: dict, *, detect=None) -> list[dict]:
    """The document's languages, translated first — or `[]` when it is
    monolingual (and the selector must not appear at all).

    Detection is a LABEL, not the gate: the two languages demonstrably exist
    the moment an object carries a differing `_source` twin, so an undetectable
    sample degrades to a neutral flag rather than dropping the switch.
    """
    detect = detect or _detect_lang
    now_parts: list[str] = []
    was_parts: list[str] = []
    for obj in model.get("objects", []):
        pr = obj.get("props") or {}
        for field, _key in _ALT_FIELDS.items():
            src = pr.get(field + "_source")
            cur = pr.get(field)
            if (isinstance(src, str) and src.strip()
                    and isinstance(cur, str) and cur != src):
                if sum(map(len, now_parts)) < _LANG_SAMPLE_CHARS:
                    now_parts.append(cur)
                    was_parts.append(src)
    if not now_parts:
        return []
    # `translate --from EN --to PT-BR` STATES both languages, and records them.
    # Detecting them afterwards guesses at a fact already on file — and guesses
    # wrongly, since a detector returns a bare language and cannot tell PT-BR
    # from PT. Detection is the fallback for the undeclared half only (`--from`
    # is optional; DeepL can auto-detect the source).
    meta = model.get("meta") or {}
    rec_now, rec_was = meta.get("translated_lang"), meta.get("source_lang")
    now = str(rec_now) if rec_now else (detect("\n".join(now_parts)) or "und")
    was = str(rec_was) if rec_was else (detect("\n".join(was_parts)) or "und")
    return [
        {"code": now, "role": "translated", "flag": flag_for(now),
         "label": now.upper() if now != "und" else "translated"},
        {"code": was, "role": "original", "flag": flag_for(was),
         "label": was.upper() if was != "und" else "original"},
    ]


def load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _meta_px_per_pt(model: dict, page) -> Optional[float]:
    """The reading's px_per_pt for one page, from `meta['pages']`.

    The merged route builds `pages_meta` from Page OBJECTS, whose props are a
    contract-held set (`docmodel.prop_contract`); the factor is not one of them
    and does not become one for this. Where the merge left a `meta['pages']`
    entry the factor is read from there, and where it did not the frame stays
    undeclared — None, never a constant.
    """
    for pm in (model.get("meta") or {}).get("pages") or []:
        if pm.get("page") == page:
            v = pm.get("px_per_pt")
            return float(v) if isinstance(v, (int, float)) else None
    return None


def _int(v: Any) -> Optional[int]:
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return None


def build_stream_index(model: dict) -> dict:
    """anchor_id -> payload, plus per-stream ordered anchor id list."""
    payload_of: dict[str, dict] = {}
    order_of: dict[str, list[str]] = {}
    for name, st in model.get("streams", {}).items():
        anchors = st.get("anchors", [])
        order_of[name] = anchors
        pl = st.get("payload", {})
        for aid in anchors:
            payload_of[aid] = pl.get(aid, {})
    return {"payload": payload_of, "order": order_of}


def _region_to_box(region: dict) -> Optional[dict]:
    if not region:
        return None
    x = _int(region.get("top_left_x"))
    y = _int(region.get("top_left_y"))
    w = _int(region.get("width"))
    h = _int(region.get("height"))
    if None in (x, y, w, h):
        return None
    return {"x": x, "y": y, "w": w, "h": h}


def _union(a: Optional[dict], b: Optional[dict]) -> Optional[dict]:
    if a is None:
        return b
    if b is None:
        return a
    x0 = min(a["x"], b["x"])
    y0 = min(a["y"], b["y"])
    x1 = max(a["x"] + a["w"], b["x"] + b["w"])
    y1 = max(a["y"] + a["h"], b["y"] + b["h"])
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


def _author_latex(obj: dict) -> dict:
    r"""The author's own LaTeX for a maths object, and WHERE it was found.

    T-0080 item 2: the inspector shows `latex_original` as TEXT and renders
    `latex`. Reading `props["latex_original"]` alone would have shipped a
    feature that does nothing on the documents it is for: `cmd_injectlatex`
    attaches the author's form to the matched equation as a
    `provenance="tex"` REALIZATION, and only creates it in props when there was
    no MathPix scaffold to overlay onto. Measured on the two gate papers
    (1702.06385, 2210.01629v3, both after `pdfdrill injectlatex`): of 254
    maths objects, 0 carried `props["latex_original"]` and 27 carried it on a
    realization.

    `from` is part of the answer, not bookkeeping. When it is `"tex"`, the
    rendered `latex` beside it is the document's OWN reading (MathPix or
    geometry) while this text is the author's — two readings of one equation,
    and a reader comparing them has to know that is what they are looking at.
    `pdfdrill compare` is the surface that puts them side by side.
    """
    pr = obj.get("props") or {}
    if (pr.get("latex_original") or "").strip():
        return {"latex_original": pr["latex_original"], "orig_from": "props"}
    for r in obj.get("realizations") or []:
        rp = r.get("props") or {}
        if r.get("provenance") == "tex" and (rp.get("latex_original") or "").strip():
            out = {"latex_original": rp["latex_original"], "orig_from": "tex",
                   "orig_score": r.get("score")}
            # The author's READING, expanded and resolved — a second renderable
            # form of the same equation, beside the document's own. Without it
            # the author's LaTeX reaches the page as text only, and the owner's
            # goal for T-0080 ("an inspect page with pdf2mmd2's geometry AND
            # the author's LaTeX") is half met: 15, 12 and 9 objects on the
            # three gate documents carry a reading nothing rendered.
            author = (rp.get("latex") or "").strip()
            if author and author != (pr.get("latex") or "").strip():
                out["latex_author"] = author
            return out
    return {}


def _boxes_from_groups(groups: list, page: Optional[int],
                       inline: Optional[list] = None) -> list[dict]:
    """One box per realization, each the union of ITS OWN anchors on `page`.

    Ordered as the page reads them (top, then left), so the first is a stable
    choice for the single `bbox` every older caller still expects.
    """
    out: list[dict] = []
    for gi, group in enumerate(groups):
        box: Optional[dict] = None
        for pg, one in group:
            if one is None:
                continue
            if page is not None and pg is not None and pg != page:
                continue
            box = _union(box, one)
        if box is not None:
            #: AN INLINE REALIZATION'S BOX IS ITS HOST LINE'S, NOT ITS OWN.
            #: `\(m\)` inside a 69-character line realizes 5 characters of
            #: it -- `{'offset': 55, 'length': 5}` -- and the anchors it spans
            #: are that whole line, so the box drawn is 800 px wide. The owner
            #: read it as a Formula lying across a line of prose on
            #: 1805.01788 p4, which is exactly what it looks like.
            #:
            #: It is MARKED, not narrowed: the record carries no `cnt` and its
            #: `geometry` is the string "ink", so there is no sub-line
            #: geometry to cut it with and a box by character proportion would
            #: be a guess (D-11).
            if inline and gi < len(inline) and inline[gi]:
                box = dict(box, inline=True)
            out.append(box)
    out.sort(key=lambda b: (b["y"], b["x"]))
    return out


def object_boxes(obj: dict, sidx: dict, page: Optional[int]) -> list[dict]:
    """Every box this object occupies on `page` — one per realization.

    The overlay draws all of them, so a formula that appears 13 times shows 13
    rectangles instead of one meaningless hull. See the note in
    `object_geometry` on why a realization is the unit.
    """
    payload_of = sidx["payload"]
    order_of = sidx["order"]
    anchors = order_of.get("mathpix_lines", [])
    groups: list[list] = []
    inline: list = []
    for rz in obj.get("realizations", []):
        if rz.get("stream") != "mathpix_lines":
            continue
        start, end = rz.get("start"), rz.get("end")
        if start is None or end is None:
            continue
        try:
            i, j = anchors.index(start), anchors.index(end)
        except ValueError:
            continue
        if i > j:
            i, j = j, i
        group = []
        for aid in anchors[i : j + 1]:
            pl = payload_of.get(aid, {})
            group.append((pl.get("_page"), _region_to_box(pl.get("region") or {})))
        if group:
            groups.append(group)
            rp = rz.get("props") or {}
            inline.append("offset" in rp or "length" in rp)
    return _boxes_from_groups(groups, page, inline)


def object_geometry(obj: dict, sidx: dict) -> tuple[Optional[int], Optional[dict], str]:
    """
    Return (page, bbox_in_mathpix_points, text_preview) for a DocObject.

    Geometry is the union of the regions of the mathpix_lines anchors the object
    realizes; the text preview joins those lines. Falls back to props['region']
    for images that only realize into the 'cdn' stream.
    """
    payload_of = sidx["payload"]
    order_of = sidx["order"]
    # A Page object numbers itself `page_number`; everything else carries
    # `page`. Reading only the latter left every merged Page with page=None, so
    # the overlay's `e.page === curPage` filter never matched one and the frame
    # was never drawn — on a model where the Page was the only thing with a
    # rectangle, that is a view with nothing on it.
    page: Optional[int] = (obj.get("props", {}).get("page")
                           or obj.get("props", {}).get("page_number"))
    bbox: Optional[dict] = None
    texts: list[str] = []
    #: Every anchor's (page, box), so the union can be taken over ONE page.
    spans: list[tuple[Optional[int], Optional[dict]]] = []
    #: THE SAME, GROUPED BY REALIZATION — one group per occurrence.
    #:
    #: `FormulaProcessor` dedupes inline maths by its latex (`_dedupe`), so one
    #: DocObject carries one surface realization per place it appears: an inline
    #: `Y` on 0864 has 13 of them. Unioning all of a page's anchors then draws
    #: one rectangle round thirteen unrelated occurrences — on p1 that was
    #: [189,1142]..[1941,1928], across both columns, and the owner saw it as
    #: "some very large formual rectangles". MathPix's own reading of the same
    #: PDF does it too and worse (23 boxes over 120 pt, tallest 1640, against
    #: this reading's 27 and 1333), so it is this function, not a reader.
    #:
    #: A REALIZATION is the unit. Its own anchors still union, because a
    #: paragraph wholly on one page is one box over all its lines; two
    #: realizations never merge.
    groups: list[list[tuple[Optional[int], Optional[dict]]]] = []

    for rz in obj.get("realizations", []):
        if rz.get("stream") != "mathpix_lines":
            continue
        anchors = order_of.get("mathpix_lines", [])
        start, end = rz.get("start"), rz.get("end")
        if start is None or end is None:
            continue
        try:
            i, j = anchors.index(start), anchors.index(end)
        except ValueError:
            continue
        if i > j:
            i, j = j, i
        group: list[tuple[Optional[int], Optional[dict]]] = []
        for aid in anchors[i : j + 1]:
            p = payload_of.get(aid, {})
            one = (p.get("_page"), _region_to_box(p.get("region") or {}))
            spans.append(one)
            group.append(one)
            t = line_content(p)
            if t:
                texts.append(t)
        if group:
            groups.append(group)

    # THE UNION IS TAKEN OVER ONE PAGE, NOT OVER THE REALIZATION.
    #
    # An object's realization is a RANGE of anchors, and a paragraph — with
    # every inline Formula inside it — routinely runs across a page turn. The
    # union of that whole range mixes two pages' coordinate frames, and the
    # result is then drawn at `page`, which is one of them. On a scan, where
    # each page has its own pixel size, the box visibly hangs off the edge:
    # measured on a 20-page example, 14 Formula boxes, the worst reaching
    # 1.135 of its page's width. On a born-digital document, where every page
    # is the same size, it does not hang off — it is simply a box over the
    # wrong part of the right-looking page, which is worse, because nothing
    # in the picture says so.
    #
    # Every consumer of `bbox` assumes one page: the overlay filters
    # `e.page === curPage`, and `cropBlob` cuts it out of that page's bitmap.
    # So the box is the union of the anchors ON THE OBJECT'S OWN PAGE. The
    # PREVIEW still joins all of them, because the text does span the turn —
    # that part was never wrong.
    if page is None:
        page = next((pg for pg, _b in spans if pg is not None), None)
    boxes = _boxes_from_groups(groups, page)
    if boxes:
        # The first in reading order: a real rectangle round one occurrence.
        bbox = boxes[0]

    if bbox is None:
        # image objects: region lives directly on props
        bbox = _region_to_box(obj.get("props", {}).get("region") or {})

    preview = " ".join(texts).strip()
    return page, bbox, preview


def reading_order(objects: list[dict]) -> list[dict]:
    """Reading order: flow_index when present, else (page, y-top)."""
    def key(o: dict):
        pr = o.get("props", {})
        fi = pr.get("flow_index")
        if fi is not None:
            return (0, fi, 0)
        return (1, pr.get("page") or 0, 0)

    flow = [o for o in objects if o["type"] not in ("Page", "Document", "Citation")]
    return sorted(flow, key=key)


# ---------------------------------------------------------------------------
# Assemble the client-side element records
# ---------------------------------------------------------------------------

def _short_label(obj: dict, preview: str, shown: str | None = None) -> str:
    t = obj["type"]
    pr = obj.get("props", {})
    if t == "Section":
        return pr.get("caption") or preview[:60] or "section"
    if t == "Equation":
        ref = pr.get("refnum")
        head = f"({ref}) " if ref else ""
        return head + (pr.get("latex") or preview[:40] or "equation")
    if t == "Formula":
        return pr.get("latex") or preview[:40] or "formula"
    if t in _IMAGEY:
        ref = pr.get("refnum")
        cap = pr.get("caption") or ""
        head = f"Fig {ref}" if ref else t
        return f"{head} — {cap[:48]}" if cap else head
    if t == "Table":
        return "table"
    if t == "Abstract":
        return "Abstract"
    if t == "Toc":
        # 262 — KEPT: inspect.html shows what is on the page, derived or not.
        # NOT its first stored entry: those are the raw OCR lines of the printed
        # contents page, i.e. the untranslated original, which then showed as
        # German inside an English reading. A structural affordance, like the
        # "table" label above.
        return "contents"
    # The object's OWN prose, not the source-stream preview. `preview` is the
    # immutable source, which on a translated document is the ORIGINAL language:
    # labelling from it left the tree in German in both modes, so the language
    # selector visibly did nothing even though it was working.
    body = pr.get("text") or pr.get("content") or preview or ""
    return " ".join(str(body).split())[:60] or (shown or t).lower()


def collect_elements(model: dict, sidx: dict, *, with_blobs: bool = False):
    """Return (elements, pages_meta). Elements are the client records."""
    id_index = {o["id"]: o for o in model["objects"]}
    ro = reading_order(model["objects"])
    flow_rank = {o["id"]: i for i, o in enumerate(ro)}

    elements: list[dict] = []
    blobs: list[dict] = []
    for obj in model["objects"]:
        # Document has no place on a page. A REFERENCE does — add_reference_objects
        # gives each one a surface realization spanning its printed lines, so a
        # box is derivable (WDorg4 #1 -> page 169, 1200x72). It was excluded with
        # Document out of habit, which left an enriched 21-entry bibliography
        # invisible in the inspector while it sat in the model and the tiddlers.
        # Citation is still out: 148 more boxes on that book is its own decision.
        if obj["type"] in ("Document", "Citation"):
            continue
        page, bbox, preview = object_geometry(obj, sidx)
        #: Every occurrence, so the overlay draws one rectangle per place this
        #: object actually appears. Only carried when there is more than one —
        #: an inline formula deduped by latex has one realization per
        #: occurrence, and their hull is a rectangle round nothing.
        more_boxes = object_boxes(obj, sidx, page) if bbox is not None else []
        pr = obj.get("props", {})
        # THE READING'S OWN WORD FOR IT, on the box and in the tree.
        #
        # A record no module recognised is kept as a `ReadingRecord`
        # (docmodel.modules.unclaimed) because `DocObject.type` is a closed
        # vocabulary five readers enforce. That is a storage decision, and the
        # owner saw it leak onto the page: rectangles labelled "ReadingRecord"
        # where the reading says `column`, `gd3_block`, `gd3_white`. The label
        # named OUR container instead of THEIR stage, which is the one thing a
        # view for adjusting that stage must get right.
        #
        # `lines_type` is passed through verbatim — not prettified, not
        # title-cased, not mapped to a type this repo knows. `obj["type"]` is
        # untouched below, so `cat`, `is_structure`, `not_printed` and the
        # renderer registry all still see the object they were written for.
        shown_type = obj["type"]
        if obj["type"] == "ReadingRecord":
            shown_type = str(pr.get("lines_type") or "").strip() or "ReadingRecord"
        rec: dict[str, Any] = {
            "id": obj["id"],
            "type": shown_type,
            "page": page,
            "bbox": bbox,  # MathPix points — the FIRST occurrence (see object_boxes)
            **({"bboxes": more_boxes} if len(more_boxes) > 1 else {}),
            # How that rectangle was arrived at. Absent means MEASURED — the
            # object's own lines. "interpolated" means POSITIONED between two
            # measured neighbours, which is what gives a Formula or a Picture a
            # box at all (text matching cannot reach them). The inspector draws
            # it dashed, because a reader deciding whether a box is wrong needs
            # to know which of the two kinds it is looking at.
            "via": pr.get("region_via"),
            "label": _short_label(obj, preview, shown_type),
            "flow": flow_rank.get(obj["id"]),
            "realizations": [
                {"stream": r.get("stream"), "role": r.get("role")}
                for r in obj.get("realizations", [])
            ],
        }
        # type-specific payloads used by reflow + inspector
        if obj["type"] == "Amendment":
            # T-0217: a place the reader corrected (or offered to), with what stood there before -- the undo
            rec.update({k: pr.get(k) for k in ("status", "field", "span", "before", "value", "source", "judge",
                                                "ink_before", "ink_after", "line_id", "host") if k in pr})
        if obj["type"] in ("Formula", "Equation"):
            rec["latex"] = pr.get("latex", "")
            rec.update(_author_latex(obj))
            # a numbered Equation is display math by definition; a Formula
            # follows its own display flag (inline vs block).
            rec["display"] = True if obj["type"] == "Equation" else bool(pr.get("display"))
            rec["refnum"] = pr.get("refnum")
            rec["cdn_url"] = pr.get("cdn_url") or ""
            rec["image_id"] = pr.get("image_id")
        if obj["type"] == "Section":
            rec["level"] = pr.get("level", 1)
            rec["caption"] = pr.get("caption", "")
        if obj["type"] == "Abstract":
            rec["text"] = pr.get("text", preview)
        if obj["type"] in _TEXTY and obj["type"] != "Abstract":
            # A Footnote/ListItem keeps its prose in `content`, not `text`.
            # Falling straight through to `preview` served the raw SOURCE
            # stream, so on a translated document these elements rendered the
            # untranslated original while paragraphs beside them rendered the
            # translation — the same document in two languages at once.
            rec["text"] = pr.get("text") or pr.get("content") or preview
        if obj["type"] in _IMAGEY:
            rec["caption"] = pr.get("caption", "")
            rec["refnum"] = pr.get("refnum")
            rec["cdn_url"] = pr.get("cdn_url") or pr.get("url") or ""
            rec["image_id"] = pr.get("image_id")
        if obj["type"] == "Table":
            rec["raw_text"] = pr.get("raw_text", preview)
        # a trimmed props dump for the inspector (skip flow bookkeeping)
        skip = {"prev_in_flow", "next_in_flow", "flow_index"}
        rec["props"] = {k: v for k, v in pr.items() if k not in skip}
        # A locally rendered SVG (latex_code → dvisvgm, via `pdfdrill svg`) is a
        # better representation than the MathPix raster crop of the same figure.
        # Normalise here so the client has nothing to parse, and flag it with a
        # boolean rather than a second copy — a 55-diagram paper would otherwise
        # ship every SVG twice.
        from .svg_ids import safe_token
        inline = svg_inline(pr.get("svg"), safe_token(obj["id"]))
        if inline:
            rec["props"]["svg"] = inline
            rec["has_svg"] = True
        rec["preview"] = preview[:400]
        alt = element_translations(pr)
        if alt:                       # absent on a monolingual element
            rec["alt"] = alt
        # inkdrill scale: a page has thousands of components and tens of
        # structural objects. Tag every element so the client can toggle by
        # category and default to the suspicious ones, and route the bulk into
        # the flat blob layer instead of a DOM node each.
        from .ink_view import category as _cat, is_structure as _struct, suspicions as _susp
        rec["cat"] = _cat(obj["type"], pr)
        from .layoutgeom import not_printed as _not_printed
        _printed = not _not_printed(obj["type"], pr)
        if not _printed:
            # Stated on the element, so a reader of the tree and an audit of
            # the file answer "why has this no box?" the same way.
            rec["not_printed"] = True
        _s = _susp(pr, has_region=bbox is not None, printed=_printed)
        if _s:
            rec["susp"] = _s
        if _struct(obj["type"], pr):
            elements.append(rec)
        else:
            blobs.append({"id": rec["id"], "cat": rec["cat"], "bbox": bbox,
                          "suspicions": _s})

    # alignments touching each object (cross-stream provenance links)
    align_by_obj: dict[str, int] = {}
    for al in model.get("alignments", []):
        for side in ("a", "b", "left", "right", "source", "target"):
            oid = al.get(side)
            if isinstance(oid, str) and oid in id_index:
                align_by_obj[oid] = align_by_obj.get(oid, 0) + 1
    for rec in elements:
        rec["n_align"] = align_by_obj.get(rec["id"], 0)

    # P9-18 — THE FRAME IS DECLARED, NEVER INFERRED (the rule `pdfdrill.eqlist`
    # states for its own regions). These numbers are the READING's pixels: the
    # glyph reader's 0001124 p9 is 3400 x 4400 for a 612 x 792 pt page, and
    # calling that `pt_w`/`pt_h` had the coordinator reading a page 5.56x too
    # large — the task-654 defect again, a wrong unit that nothing contradicts.
    # The numbers were always right; the overlay places every box as
    # `100*x/px_w` percent, and a ratio needs no unit. The NAME is what a
    # reader believes, so it now says px, and the reading's own `px_per_pt`
    # rides along so the inspector can show the points too. None when the
    # reading does not state it: an undeclared frame is not a guessed one.
    pages_meta = []
    meta_pages = model["meta"].get("pages")
    if meta_pages:
        for pm in meta_pages:
            pages_meta.append({
                "page": pm.get("page"),
                "px_w": _int(pm.get("page_width")),
                "px_h": _int(pm.get("page_height")),
                "px_per_pt": pm.get("px_per_pt"),
            })
    else:
        # No meta['pages'] — a LaTeX-SOURCE model carries no page geometry of its
        # own. But the MERGED route adds a Page OBJECT per page holding the real
        # width/height it took from the lines.json, and those are the page
        # dimensions. Reading them is not cosmetic: the overlay places every box
        # as `100*x/px_w` percent, so a null px_w yields "Infinity%", which CSS
        # discards — the model is full of correct rectangles and the page shows
        # not one of them. A merged model looked exactly like a broken one.
        seen: dict = {}
        for o in model.get("objects", []):
            if o.get("type") != "Page":
                continue
            pr = o.get("props") or {}
            pg = pr.get("page_number")
            if pg is None or pg in seen:
                continue
            seen[pg] = {"page": pg,
                        "px_w": _int(pr.get("page_width")),
                        "px_h": _int(pr.get("page_height")),
                        "px_per_pt": _meta_px_per_pt(model, pg)}
        # Then any page that only the elements know about (no Page object, so no
        # dimensions either) — the tree and REFLOW still want it listed.
        for e in elements:
            pg = e.get("page")
            if pg is not None and pg not in seen:
                seen[pg] = {"page": pg, "px_w": None, "px_h": None,
                        "px_per_pt": None}
        pages_meta = [seen[p] for p in sorted(seen, key=lambda x: (x is None, x))]
    # Opt-in third value: 12 call sites expect the pair, and widening the
    # contract for all of them to serve one caller is how a refactor breaks
    # things it never needed to touch.
    return (elements, pages_meta, blobs) if with_blobs else (elements, pages_meta)


# ---------------------------------------------------------------------------
# Image sourcing
# ---------------------------------------------------------------------------

def _page_jpeg(png: str, embed_dpi: int, src_dpi: int) -> tuple[bytes, int, int]:
    """(JPEG, width, height) of a rendered page at `embed_dpi`, kept beside the render and used again while that has not
    changed. Slides of 27 x 15 inches are 64 million pixels a page at 400 dpi: shrinking nine of them took 50 of the 60
    seconds of every `inspect`, the second one included (2026-12-14)."""
    from PIL import Image
    kept = f"{os.path.splitext(png)[0]}.{embed_dpi}of{src_dpi}.jpg"
    try:
        # the render's own time is given to the JPEG, so any new render, an older file put back included, is seen
        if os.stat(kept).st_mtime_ns == os.stat(png).st_mtime_ns:
            with Image.open(kept) as im:
                size = im.size
            with open(kept, "rb") as f:
                return f.read(), size[0], size[1]
    except OSError:
        pass
    with Image.open(png) as im:
        w0, h0 = im.size
        scale = embed_dpi / float(src_dpi)
        w, h = max(1, int(w0 * scale)), max(1, int(h0 * scale))
        im = im.convert("RGB").resize((w, h), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=72, optimize=True)
    data = buf.getvalue()
    try:
        st = os.stat(png)
        part = f"{kept}.{os.getpid()}.part"
        with open(part, "wb") as f:
            f.write(data)
        os.utime(part, ns=(st.st_atime_ns, st.st_mtime_ns))
        os.replace(part, kept)
    except OSError:
        pass                                    # a folder that cannot be written costs time, not the page
    return data, w, h


def _rendered_numbers(pages_dir: Optional[str]) -> list[int]:
    """The page numbers rendered into `pages_dir` as p{N}.png, ascending."""
    import re as _re
    if not pages_dir or not os.path.isdir(pages_dir):
        return []
    return sorted(int(m.group(1)) for f in os.listdir(pages_dir)
                  for m in [_re.fullmatch(r"p(\d+)\.png", f)] if m)


def page_files(pages_meta: list[dict], pages_dir: Optional[str]) -> dict:
    """{reading page: the rendered page's number} where they differ.

    A PAGE EXTRACT KEEPS ITS ORIGINAL NUMBERS. A reading of page 207 of a
    book, beside a one-page PDF cut out of it, says `page: 207`; the render of
    that PDF is p1.png, and looking for p207.png found nothing, so every box
    sat on a blank page and the inspector blamed a missing Ghostscript. When
    NO reading page has a render of its own number and there are exactly as
    many renders as reading pages, the k-th reading page is the k-th render.
    Anything else is left as it is: a partial render must not shift pages."""
    nums = [pm["page"] for pm in pages_meta]
    have = _rendered_numbers(pages_dir)
    if (not nums or len(set(nums)) != len(nums) or len(have) != len(nums)
            or set(nums) & set(have)):
        return {}
    return dict(zip(sorted(nums), have))


def prepare_pages(
    pages_meta: list[dict],
    *,
    mode: str,
    pages_dir: Optional[str],
    image_base: Optional[str],
    embed_dpi: int,
    src_dpi: int,
) -> dict:
    """
    Return {page_number: {"src": <url|data-uri>, "img_w":..., "img_h":...}}.
    For --embed, downscale the folder PNGs to embed_dpi JPEGs and inline them.
    """
    out: dict[int, dict] = {}
    file_no = page_files(pages_meta, pages_dir) if mode != "image-base" else {}
    for pm in pages_meta:
        n = pm["page"]
        if mode == "image-base":
            out[n] = {"src": f"{image_base.rstrip('/')}/pages/p{n}.png",
                      "img_w": None, "img_h": None}
            continue
        # both folder and embed need the on-disk PNG
        png = (os.path.join(pages_dir, f"p{file_no.get(n, n)}.png")
               if pages_dir else None)
        if not png or not os.path.exists(png):
            out[n] = {"src": "", "img_w": None, "img_h": None}
            continue
        if mode == "pages-dir":
            # reference relatively; read dims for scaling
            try:
                from PIL import Image
                with Image.open(png) as im:
                    w, h = im.size
            except Exception:
                w = h = None
            out[n] = {"src": f"pages/p{n}.png", "img_w": w, "img_h": h}
        else:  # embed
            data, w, h = _page_jpeg(png, embed_dpi, src_dpi)
            b64 = base64.b64encode(data).decode("ascii")
            out[n] = {"src": f"data:image/jpeg;base64,{b64}", "img_w": w, "img_h": h}
    return out


# ---------------------------------------------------------------------------
# HTML rendering
# ---------------------------------------------------------------------------

_KATEX_CSS = "https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.css"
_KATEX_JS = "https://cdnjs.cloudflare.com/ajax/libs/KaTeX/0.16.9/katex.min.js"

_FONT_MIME = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf"}


def vendor_katex(katex_dir: str) -> Optional[dict]:
    """
    Read a KaTeX dist folder and return {'css':..., 'js':...} with the fonts
    inlined into the CSS as data: URIs — so math renders with no network at all.
    Returns None if the folder isn't a KaTeX dist.
    """
    css_p = os.path.join(katex_dir, "katex.min.css")
    js_p = os.path.join(katex_dir, "katex.min.js")
    fonts_d = os.path.join(katex_dir, "fonts")
    if not (os.path.exists(css_p) and os.path.exists(js_p)):
        return None
    css = open(css_p, "r", encoding="utf-8").read()
    if os.path.isdir(fonts_d):
        cache: dict[str, str] = {}
        for fn in os.listdir(fonts_d):
            ext = os.path.splitext(fn)[1].lower()
            mime = _FONT_MIME.get(ext)
            if not mime:
                continue
            with open(os.path.join(fonts_d, fn), "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("ascii")
            cache[fn] = f"data:{mime};base64,{b64}"
        # rewrite url(fonts/NAME.ext) -> url(data:...)
        import re
        def repl(m):
            path = m.group(1).strip("'\"")
            name = os.path.basename(path)
            return f"url({cache[name]})" if name in cache else m.group(0)
        css = re.sub(r"url\(([^)]+)\)", repl, css)
    js = open(js_p, "r", encoding="utf-8").read()
    return {"css": css, "js": js}


from .ink_view import blob_arrays as _blob_arrays, DEFAULT_OFF as _DEFAULT_OFF


def _ink_payload(ink_tree: Optional[dict],
                 page_filter: Optional[set],
                 ink_tables: Optional[dict] = None) -> Optional[dict]:
    """The merged ink tree in the compact shape the panel renders (B4).

    `region_list` is one row per REGION — that is what opens by default, tens
    of rows on a page with thousands of blobs. `kids` holds the rectangles,
    rendered only on expand: they must be IN the payload (there is no server to
    ask) but must not be in the DOM until asked for.

    Accepts either the sidecar's stored `ink_tree` (nodes + children) or the
    already-compact shape, so a caller does not have to know which it holds.
    """
    if not ink_tree:
        return None
    out: dict[str, Any] = {}
    for pg, tree in ink_tree.items():
        if page_filter is not None and _int(pg) not in page_filter:
            continue
        if "region_list" in tree:                      # already compact
            out[str(pg)] = tree
            continue
        rr = tree.get("residual_rects") or {}
        children = tree.get("children", {})
        summaries = tree.get("summaries") or {}
        rtype = {n["parent"]: n.get("parent_type", "")
                 for n in tree.get("nodes", [])}
        region_list = []
        for rid, ids in children.items():
            region_list.append([rid, rtype.get(rid, str(rid).split("#")[0]),
                                len(ids), summaries.get(rid)])
        # biggest first: the region worth opening is the one hiding the most
        region_list.sort(key=lambda r: (-r[2], str(r[0])))
        out[str(pg)] = {
            "components": tree.get("components", 0),
            "regions": tree.get("regions", len(region_list)),
            "region_list": region_list,
            # NO per-blob rectangles. `2x4 pt, 4x7 pt, 4x7 pt` says nothing at
            # this level, and shipping 11,708 of them to render 5 rows is the
            # cost the tree exists to remove. The individual extents belong to
            # a third level, which nothing asks for yet.
            "region_rects": tree.get("region_rects") or {},
            "residuals": {k: [] for k in ("orphan", "straddler", "tie")}
            | {k: [rr[str(i)] for i in v if str(i) in rr]
               for k, v in (tree.get("residuals") or {}).items()},
            "residual_counts": {k: len(v)
                                for k, v in (tree.get("residuals") or {}).items()},
        }
    # `inktables` already resolved the grid: 13x4 with its column widths. A
    # table region that expands to 52 anonymous rectangles throws that away and
    # makes the reader rebuild it by eye.
    for pg, rec in (ink_tables or {}).items():
        if str(pg) not in out:
            continue
        from .ink_tables import grid_metrics
        rects = out[str(pg)].get("region_rects") or {}
        tbls = {}
        for t_ in (rec.get("ink") or []):
            # Match the ink table to its REGION by geometry. A synthetic
            # `table#i` id matches no region in the tree, so the grid never
            # reached the row it belongs to.
            reg = t_.get("region") or {}
            if not reg or not rects:
                continue
            x0 = float(reg["top_left_x"]); y0 = float(reg["top_left_y"])
            box = (x0, y0, x0 + float(reg["width"]), y0 + float(reg["height"]))
            best, best_iou = None, 0.0
            for rid, r in rects.items():
                ix = max(0.0, min(box[2], r[2]) - max(box[0], r[0]))
                iy = max(0.0, min(box[3], r[3]) - max(box[1], r[1]))
                inter = ix * iy
                union = ((box[2]-box[0])*(box[3]-box[1])
                         + (r[2]-r[0])*(r[3]-r[1]) - inter)
                iou = inter / union if union > 0 else 0.0
                if iou > best_iou:
                    best, best_iou = rid, iou
            if best is None or best_iou < 0.3:
                continue
            tbls[best] = {"region_id": best, "n_rows": t_.get("n_rows"),
                          "n_cols": t_.get("n_cols"), "holes": t_.get("holes"),
                          **grid_metrics(t_.get("cells") or [])}
        if tbls:
            out[str(pg)]["tables"] = list(tbls.values())
    return out or None


def build_inspector_html(
    model: dict,
    *,
    pages: dict,
    title: str = "docinspect",
    image_mode: str = "embed",
    katex_inline: Optional[dict] = None,
    page_filter: Optional[set] = None,
    ink_tree: Optional[dict] = None,
    ink_tables: Optional[dict] = None,
    markdown: Optional[dict] = None,
    collected: Optional[tuple] = None,
) -> str:
    if collected is None:
        collected = collect_elements(model, build_stream_index(model), with_blobs=True)
    elements, pages_meta, blobs = collected
    if page_filter is not None:                       # --pages: keep only the range
        elements = [e for e in elements if e.get("page") in page_filter]
        blobs = [b for b in blobs if (b.get("bbox") or {}).get("page") in page_filter
                 or True]                             # blobs carry no page; kept
        pages_meta = [p for p in pages_meta if p.get("page") in page_filter]
    meta = model["meta"]

    payload = {
        "title": title,
        "bibkey": meta.get("bibkey", ""),
        "num_pages": meta.get("num_pages", len(pages_meta)),
        "image_mode": image_mode,
        "pages_meta": pages_meta,
        "pages": {str(k): v for k, v in pages.items()},
        "elements": elements,
        # [] on a monolingual document — the client hides the selector entirely.
        "languages": document_languages(model),
        # THE `md` PROJECTION ITSELF, per language, so the Reading view shows
        # what pdfdrill SHIPS rather than a fourth renderer's idea of it.
        # {tag: {code, role, text}} — empty when `inspect` built none.
        "markdown": markdown or {},
        # The blob layer: one flat typed array, one canvas, no DOM node each.
        "blobs": _blob_arrays(blobs),
        # B4: the merged ink tree, if `pdfdrill inktree` has run. Absent (not
        # empty) when it has not — an empty panel reads as "no ink found" when
        # the truth is "inkdrill never ran", and those are different statements.
        "ink": _ink_payload(ink_tree, page_filter, ink_tables),
        "cat_default_off": list(_DEFAULT_OFF),
    }
    data_json = json.dumps(payload).replace("</", "<\\/")

    counts: dict[str, int] = {}
    for e in elements:
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    subtitle = " · ".join(f"{v} {k}" for k, v in sorted(counts.items(), key=lambda x: -x[1]))

    if katex_inline:
        katex_head = f"<style>{katex_inline['css']}</style>"
        katex_script = f"<script>{katex_inline['js']}</script>"
    else:
        katex_head = (f'<link rel="stylesheet" href="{_KATEX_CSS}" crossorigin="anonymous">')
        katex_script = (f'<script src="{_KATEX_JS}" crossorigin="anonymous" '
                        f'onerror="window.__noKatex=1"></script>')

    # P9-15 — ONE GREPPABLE LINE SAYING WHAT THE PAGE HOLDS. CLAUDE.md's
    # acceptance contract names `grep -c 'data-id=' x.inspect.html` as the
    # concrete probe for an inspect page, and the page builds every box
    # client-side from `const DATA`, so that grep answered 0 on a perfect
    # 247 KB page — a probe that cannot fail. These counts are the ones the
    # client will draw, so a page that came out short says so from the shell.
    first = (pages_meta[0] if pages_meta else {}) or {}
    # The same count `build_from_paths` prints beside the file, by the same
    # rule: Page containers are the tree's furniture and not elements in it.
    # Two different numbers for one page would reinstate the defect that note
    # was written about — a count printed next to a file must be a count OF
    # that file.
    n_el = sum(1 for e in elements if e.get("type") != "Page")
    manifest = (
        "<!-- pdfdrill-inspect/1 bibkey=%s elements=%d pages=%d blobs=%d "
        "px_per_pt=%s -->"
        % (meta.get("bibkey", "") or "-", n_el, len(pages_meta),
           len(blobs), first.get("px_per_pt") or "undeclared"))

    return _TEMPLATE.replace("__MANIFEST__", manifest) \
                    .replace("__DATA__", data_json) \
                    .replace("__TITLE__", html.escape(title)) \
                    .replace("__SUBTITLE__", html.escape(subtitle)) \
                    .replace("__KATEX_HEAD__", katex_head) \
                    .replace("__KATEX_SCRIPT__", katex_script)


# The template is a single self-contained HTML doc. All UI is built client-side
# from the injected __DATA__ record so the same file works from a folder, a
# crop server, or fully inlined.
_TEMPLATE = r"""<!doctype html>
<html lang="en">
__MANIFEST__
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ · docinspect</title>
__KATEX_HEAD__
<style>
:root{
  --bg:#0f1216; --panel:#161b22; --panel2:#1b2027; --line:#2b333d;
  --ink:#d7dee8; --dim:#8b97a6; --faint:#5b6675;
  --accent:#5cc8ff;         /* inspect cyan */
  --accent2:#ffb454;        /* figure amber */
  --sel:#264056; --hl:rgba(92,200,255,.16);
  --mono:"SFMono-Regular",ui-monospace,"JetBrains Mono",Menlo,Consolas,monospace;
  --sans:ui-sans-serif,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%}
body{background:var(--bg);color:var(--ink);font:13px/1.5 var(--sans);overflow:hidden}
button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}

/* ---- top bar ---- */
.topbar{height:46px;display:flex;align-items:center;gap:14px;padding:0 14px;
  background:var(--panel);border-bottom:1px solid var(--line)}
.brand{font-weight:700;letter-spacing:.02em}
.brand .k{color:var(--accent)}
.crumb{color:var(--dim);font-family:var(--mono);font-size:12px}
.crumb b{color:var(--ink)}
.spacer{flex:1}
.seg{display:flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{padding:6px 12px;color:var(--dim);font-size:12px}
.seg button.on{background:var(--panel2);color:var(--accent)}
.tool{display:flex;align-items:center;gap:7px;color:var(--dim);font-size:12px}
/* WHAT AM I LOOKING AT. Beside the controls that change it, because that is
   where a reader looks when the screen changes under them. */
.stagesay{color:var(--dim);font-size:11.5px;white-space:nowrap;overflow:hidden;
  text-overflow:ellipsis;max-width:46ch}
.tool select{background:var(--panel2);color:var(--ink);border:1px solid var(--line);
  border-radius:6px;padding:4px 6px;font:inherit}
.inspectbtn{border:1px solid var(--line);border-radius:7px;padding:6px 10px;color:var(--dim);
  display:flex;align-items:center;gap:6px}
.inspectbtn.on{color:var(--accent);border-color:var(--accent)}

/* ---- layout ---- */
.wrap{display:flex;height:calc(100% - 46px)}
.stagewrap{flex:1;min-width:0;overflow:auto;background:
  repeating-conic-gradient(#12161b 0% 25%, #10141a 0% 50%) 0 0/22px 22px;
  padding:26px;display:flex;justify-content:center}
.side{width:430px;min-width:300px;max-width:60%;display:flex;flex-direction:column;
  background:var(--panel);border-left:1px solid var(--line)}
.dragbar{width:6px;cursor:col-resize;background:transparent}
.dragbar:hover{background:var(--line)}

/* ---- page stage ---- */
.stage{position:relative;box-shadow:0 6px 40px rgba(0,0,0,.6);background:#fff;
  align-self:flex-start}
.stage img{display:block;width:100%;height:auto}
.overlay{position:absolute;inset:0;pointer-events:none}
.box{position:absolute;pointer-events:auto;border:1px solid transparent;border-radius:2px}
.box[data-via="interpolated"]{border-style:dashed}
.box[data-inline="1"]{border-style:dashed;opacity:.75}
.box.sel{background:var(--hl);border-color:var(--accent);box-shadow:0 0 0 1px var(--accent);z-index:3}
.box.hl{background:var(--hl);border-color:var(--accent);z-index:2}
.box[data-cat="image"].hl,.box[data-cat="image"].sel{border-color:var(--accent2);
  box-shadow:0 0 0 1px var(--accent2)}
.tag{position:absolute;top:-18px;left:-1px;font:10px/1 var(--mono);white-space:nowrap;
  background:var(--accent);color:#04222f;padding:2px 5px;border-radius:3px 3px 3px 0;
  opacity:0;transition:opacity .08s}
.box.hl .tag,.box.sel .tag{opacity:1}
.box[data-cat="image"] .tag{background:var(--accent2);color:#3a2600}

/* ---- reflow ---- */
.reflow{max-width:820px;background:#fbfbf7;color:#181a1f;border-radius:4px;
  padding:56px 64px;box-shadow:0 6px 40px rgba(0,0,0,.6);
  font:16px/1.6 Georgia,"Times New Roman",serif;align-self:flex-start}
.reflow h1{font-size:24px;margin:.2em 0 .6em}
.reflow h2{font-size:19px;margin:1.3em 0 .4em;font-family:var(--sans);font-weight:700}
.reflow h3{font-size:16px;margin:1.1em 0 .3em;font-family:var(--sans);font-weight:700}
.reflow p{margin:.55em 0;text-align:justify}
.reflow .abstract{font-size:14px;background:#f0efe6;border-left:3px solid var(--accent2);
  padding:12px 16px;margin:1em 0}
.reflow .abstract b{font-family:var(--sans);display:block;margin-bottom:4px}
.reflow figure{margin:1.4em 0;text-align:center}
.reflow figure img{max-width:100%;border:1px solid #ddd;background:#fff}
.reflow figcaption{font:13px/1.4 var(--sans);color:#555;margin-top:6px}
.reflow .eqblock{margin:1em 0;text-align:center;overflow-x:auto}
.reflow .eqblock.numbered{position:relative;display:flex;align-items:center;justify-content:center}
.reflow .eqblock.numbered .eqmath{flex:1;overflow-x:auto}
.reflow .eqblock.numbered .eqnum{flex:none;font:14px/1 var(--sans);color:#444;padding-left:12px}
.reflow table{border-collapse:collapse;margin:1em auto;font:13px/1.4 var(--sans)}
.reflow td,.reflow th{border:1px solid #ccc;padding:4px 8px}
.reflow pre.table{font:12px/1.4 var(--mono);background:#f0efe6;padding:10px;overflow-x:auto;
  text-align:left}
.reflow [data-obj]{cursor:pointer;transition:background .1s;border-radius:2px}
.reflow [data-obj]:hover{background:rgba(92,150,200,.14)}
.reflow .reflow-el.hl{background:rgba(92,150,200,.14)}
.reflow [data-obj].sel{background:rgba(92,150,200,.22);box-shadow:0 0 0 2px rgba(92,150,200,.5)}
.katex-missing{font-family:var(--mono);font-size:.85em;background:#eee;padding:1px 4px;border-radius:3px}
.katex-refused{display:inline-flex;flex-wrap:wrap;gap:6px;align-items:baseline;
  border-left:3px solid #b3261e;background:#fdf1f0;padding:3px 7px;border-radius:3px;max-width:100%}
.kr-mark{font:600 11px/1.4 var(--sans);color:#b3261e;letter-spacing:.02em}
.kr-why{font:11px/1.4 var(--sans);color:#6b2b26}
.kr-src{font-family:var(--mono);font-size:.82em;color:var(--ink);word-break:break-all;min-width:0}
.katex-audit{margin:0 0 1rem;padding:.5rem .8rem;border-left:4px solid #5b6b7a;
  background:#f3f6f8;color:#2d3a45;font:12px/1.55 -apple-system,system-ui,sans-serif}
.katex-audit summary{cursor:pointer;font-weight:600}
.katex-audit ol{margin:.5rem 0 0;padding-left:1.4rem;max-height:16rem;overflow:auto}
.katex-audit li{margin:.2rem 0}
.katex-audit code{font-family:var(--mono);font-size:.9em;word-break:break-all}
/* A UA stylesheet already hides `[hidden]`, but this rule sets padding and a
   border on the same element, so say it here too rather than rely on it. */
.katex-audit[hidden]{display:none}

/* ---- sidebar: tree ---- */
.side h4{margin:0;padding:9px 12px;font:11px/1 var(--sans);letter-spacing:.08em;
  text-transform:uppercase;color:var(--faint);border-bottom:1px solid var(--line);
  display:flex;align-items:center;gap:8px}
.side h4 .count{color:var(--dim);font-family:var(--mono)}
.treewrap{flex:1;overflow:auto;padding:4px 0}
.filterbar{padding:6px 10px;border-bottom:1px solid var(--line)}
.filterbar input{width:100%;background:var(--panel2);border:1px solid var(--line);
  border-radius:6px;color:var(--ink);padding:5px 8px;font:12px var(--mono)}
.node{user-select:none}
.ctxmenu{position:fixed;z-index:9999;min-width:190px;padding:4px;border-radius:8px;
  background:var(--panel);border:1px solid var(--line);box-shadow:0 8px 24px #0008;font-size:12px}
.ctxmenu button{display:block;width:100%;text-align:left;padding:6px 10px;border:0;border-radius:5px;
  background:none;color:var(--fg);cursor:pointer;font:inherit}
.ctxmenu button:hover{background:var(--panel2)}
.ctxmenu .sep{height:1px;margin:4px 2px;background:var(--line)}
.ctxmenu .hint{padding:3px 10px 5px;color:var(--dim);font-size:11px}

.row{display:flex;align-items:center;gap:6px;padding:2px 10px 2px 0;cursor:pointer;
  white-space:nowrap;overflow:hidden}
.row:hover{background:var(--panel2)}
.row.sel{background:var(--sel)}
.row.hl{background:var(--panel2)}
.tw{width:14px;text-align:center;color:var(--faint);flex:none}
.badge{font:9px/1 var(--mono);padding:2px 4px;border-radius:3px;flex:none;
  background:#233; color:var(--dim);text-transform:uppercase;letter-spacing:.03em}
.b-Section{background:#1d3a2b;color:#7fe0a5}
.b-Formula{background:#3a2b1d;color:#ffcf8f}
.b-Equation{background:#3a2416;color:#ffbf6b}
.b-Picture,.b-Diagram,.b-Chart{background:#402a17;color:var(--accent2)}
.b-Table{background:#2a2340;color:#c3a7ff}
.b-Page{background:#1b2733;color:var(--accent)}
.b-Abstract{background:#3a1d33;color:#ff9fd6}
.lbl{overflow:hidden;text-overflow:ellipsis;color:var(--ink)}
.row.dim .lbl{color:var(--dim)}
.lblmono{font-family:var(--mono);font-size:11.5px}

/* ---- sidebar: inspector ---- */
.inspector{height:44%;min-height:150px;border-top:1px solid var(--line);
  display:flex;flex-direction:column;background:var(--panel2)}
.insphead{padding:8px 12px;border-bottom:1px solid var(--line);display:flex;
  align-items:center;gap:8px}
.insphead .t{font-weight:700}
.cmp-row{display:flex;gap:10px;align-items:flex-start;padding:10px}
.cmp-pane{flex:1 1 0;min-width:0;display:flex;flex-direction:column;gap:6px}
.cmp-head{font:10px/1.6 var(--sans);letter-spacing:.08em;text-transform:uppercase;
  color:var(--dim);border-bottom:1px solid var(--line);padding-bottom:3px}
.cmp-pane .stage{max-width:100%}
.cmp-reading{overflow:auto;max-height:78vh}
.mdview{padding:18px 26px;max-width:46rem;margin:0 auto;line-height:1.55}
.mdview h1{font-size:1.5em}.mdview h2{font-size:1.25em}.mdview img{max-width:100%}
.mdview table{border-collapse:collapse}.mdview td,.mdview th{border:1px solid var(--line);padding:2px 6px}
.mdnote{margin:0 0 12px;padding:6px 9px;border-left:3px solid #5b6b7a;
  font:11.5px/1.5 var(--sans);color:var(--dim)}
.mdraw{white-space:pre-wrap;font-family:var(--mono);font-size:11.5px}
.ihlang{font:10px/1.6 var(--sans);letter-spacing:.06em;padding:1px 7px;border-radius:10px;
  border:1px solid var(--line);color:var(--dim);white-space:nowrap;flex:0 0 auto}
.otherlang{margin:12px 0 0;padding:6px 8px;border:1px dashed var(--line);border-radius:4px}
.otherlang>summary{cursor:pointer;font:10px/1.6 var(--sans);letter-spacing:.06em;
  color:var(--dim);text-transform:uppercase}
.otherlang .sec{margin-top:8px}
.inspbody{overflow:auto;padding:10px 12px;font-size:12.5px}
.empty{color:var(--faint);padding:24px 12px;text-align:center}
.kv{display:grid;grid-template-columns:96px 1fr;gap:2px 10px;margin:2px 0}
.kv .k{color:var(--dim);font-family:var(--mono);font-size:11px}
.kv .v{font-family:var(--mono);font-size:11.5px;word-break:break-word}
.sec{margin:12px 0 4px;font:10px/1 var(--sans);letter-spacing:.08em;text-transform:uppercase;
  color:var(--faint)}
.chip{display:inline-block;font:10px/1 var(--mono);background:#233;color:var(--dim);
  border:1px solid var(--line);border-radius:4px;padding:3px 6px;margin:2px 3px 0 0}
.eqrender{background:#0c0f13;border:1px solid var(--line);border-radius:6px;padding:10px;
  margin:6px 0;overflow-x:auto;color:#eee}
.latexsrc{font-family:var(--mono);font-size:11px;color:var(--accent);background:#0c0f13;
  border:1px solid var(--line);border-radius:6px;padding:8px;white-space:pre-wrap;word-break:break-word}
.refentry{white-space:pre-wrap;padding-left:22px;text-indent:-22px;line-height:1.45}
.cropimg{max-width:100%;border:1px solid var(--line);border-radius:4px;background:#fff;margin-top:6px}
.txtprev{color:var(--dim);white-space:pre-wrap;max-height:160px;overflow:auto;
  border-left:2px solid var(--line);padding-left:8px}
.jump{margin-left:auto;font-size:11px;color:var(--accent)}
/* The flag carries the meaning, so give it room: emoji render small at the
   surrounding 11px control size and two flags must stay tellable apart. */
.langtool select{font-size:15px;line-height:1.1;padding:1px 4px}
.inktool label{font-size:11px;margin-right:8px;cursor:pointer}
.inktool .cat{font-size:11px;margin-right:6px;opacity:.55;cursor:pointer;
  border-bottom:2px solid transparent}
.inktool .cat.on{opacity:1;border-bottom-color:var(--accent)}
.inkcount{font-size:11px;color:var(--faint);margin-left:4px}
#blobCanvas{position:absolute;inset:0;pointer-events:none}
/* A dvisvgm figure is vector: let it scale to the column and stay on white,
   because dvisvgm draws in black with a transparent background. */
.svgfig{background:#fff;border:1px solid var(--line);border-radius:4px;padding:6px;
  max-width:100%;overflow:auto}
.svgfig svg{max-width:100%;height:auto;display:block;margin:0 auto}
.reflow .toc ul{list-style:none;padding-left:0;margin:4px 0}
.reflow .toc li{padding:1px 0;font:13px/1.5 var(--sans);cursor:pointer}
.hint{padding:6px 12px;color:var(--faint);font-size:11px;border-top:1px solid var(--line)}
</style>
</head>
<body>
<div class="katex-audit" id="katexAudit" hidden>counting what KaTeX refuses…</div>
<div class="topbar">
  <div class="brand">doc<span class="k">inspect</span></div>
  <div class="crumb"><b id="cb-key"></b> · <span id="cb-sub"></span></div>
  <div class="spacer"></div>
  <button class="inspectbtn" id="inspectToggle" title="Pick an element on the page">
    <span>⌖</span><span>Inspect</span>
  </button>
  <div class="seg" id="viewSeg">
    <button data-v="page" class="on" title="The photograph of the printed page, with the model's boxes over it. Evidence.">Page</button>
    <button data-v="reflow" title="Our text, laid out again, in the chosen language.">Reading</button>
    <button data-v="compare" title="This page's photograph beside this page's reading.">Compare</button>
  </div>
  <div class="seg" id="fmtSeg" style="display:none">
    <button data-f="html" class="on" title="Rendered from the model. Fast, page-by-page, and what Compare shows.">HTML</button>
    <button data-f="md" title="The `pdfdrill md` projection itself, rendered. A difference from HTML is a real difference in the pipeline.">Markdown</button>
  </div>
  <span class="stagesay" id="stageSay"></span>
  <div class="tool inktool" id="inkTool" style="display:none">
    <label title="Only elements with a measured QC signal — the default"><input
      type="checkbox" id="suspOnly" checked> suspicious only</label>
    <span id="catToggles"></span>
    <span class="inkcount" id="inkCount"></span>
  </div>
  <div class="tool langtool" id="langTool" style="display:none">
    <select id="langSel" title="Language of the TEXT — the tree, the inspector and Reflow. The page picture is the printed original and cannot change."></select>
  </div>
  <div class="tool" id="pageTool">Page
    <select id="pageSel"></select>
  </div>
</div>

<div class="wrap">
  <div class="stagewrap" id="stagewrap"></div>
  <div class="dragbar" id="dragbar"></div>
  <aside class="side">
    <h4>Elements <span class="count" id="elCount"></span></h4>
    <div class="filterbar"><input id="filter" placeholder="filter by type or text…"></div>
    <div class="treewrap" id="tree"></div>
    <div id="inkMount"></div>
    <div class="inspector">
      <div class="insphead"><span class="badge" id="ihBadge">—</span>
        <span class="t" id="ihTitle">Inspector</span>
        <span class="ihlang" id="ihLang" style="display:none"
              title="The language of the TEXT below. The page picture is the printed original and cannot change."></span>
        <button class="jump" id="jumpBtn" style="display:none">reveal ▸</button>
      </div>
      <div class="inspbody" id="inspBody"><div class="empty">Select an element to inspect it.</div></div>
    </div>
  </aside>
</div>

__KATEX_SCRIPT__
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/12.0.2/marked.min.js" crossorigin="anonymous"></script>
<script>
const DATA = __DATA__;

/* ---- Copy every element rectangle -------------------------------------- *
 * ALL pages and every boxed element, independent of the page selector and of
 * what is currently selected — the button says "all".
 *
 * The clipboard needs two paths. drillui serves this file from
 * http://<host>:<port>, which is NOT a secure context, so navigator.clipboard
 * is undefined there and the async API alone would leave the button dead
 * exactly where it is used. execCommand('copy') on a temporary textarea still
 * works on a plain-HTTP page, so it is the fallback, not an afterthought.
 */
function rectRows(){
  return DATA.elements.filter(e => e && e.bbox).map(e => ({
    id: e.id, type: e.type, page: e.page,
    x: e.bbox.x, y: e.bbox.y, w: e.bbox.w, h: e.bbox.h,
    label: e.label || ""
  }));
}

function copyToClipboard(text){
  if (navigator.clipboard && window.isSecureContext) {
    return navigator.clipboard.writeText(text).catch(() => legacyCopy(text));
  }
  return Promise.resolve(legacyCopy(text) ? undefined : Promise.reject());
}

function legacyCopy(text){
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.top = "-1000px";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  ta.setSelectionRange(0, ta.value.length);   /* iOS needs the explicit range */
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
  document.body.removeChild(ta);
  return ok;
}



const IMG = {}; DATA.pages && Object.entries(DATA.pages).forEach(([k,v])=>IMG[k]=v);
const PMETA = {}; DATA.pages_meta.forEach(p=>PMETA[p.page]=p);
const EL = DATA.elements;
const byId = {}; EL.forEach(e=>byId[e.id]=e);
const IMAGE_CATS = new Set(["Picture","Diagram","Chart"]);
let curPage = (DATA.pages_meta[0]||{}).page || 1;
/* A bilingual document opens on REFLOW. The page view is a bitmap of the
 * printed original, so on load it shows the source language while the selector
 * says the translation — read, correctly, as the selector lying. Monolingual
 * documents are unaffected and still open on the page. */
let curView = (DATA.languages && DATA.languages.length > 1) ? "reflow" : "page";
let selId = null, inspectMode=false;

/* ---------- language ------------------------------------------------------
 * A translated model holds BOTH languages: the translation in the prose field
 * and the original in its `_source` twin, which `collect_elements` hands over
 * as `e.alt`. DATA.languages is [translated, original] — or [] for the
 * monolingual documents, where the selector never appears at all.
 *
 * The choice is DOCUMENT state, not page state: it lives in a module variable
 * (so paging, switching Page/Reflow, filtering and re-rendering all keep it)
 * and in localStorage keyed by bibkey (so reopening the file keeps it too).
 * Having to re-pick the language on every page turn is exactly what this
 * avoids.
 *
 * Stored value is the ROLE, not the code or an index — two languages can
 * detect to the same code ("und" twice on unrecognised prose), and a role
 * still says what it means when read out of localStorage by hand. */
const LANGS = DATA.languages || [];
const LANG_KEY = 'docinspect.lang.' + (DATA.bibkey || DATA.title || '');
let curRole = 'translated';
if (LANGS.length > 1) {
  try { const s = localStorage.getItem(LANG_KEY);
        if (s === 'original' || s === 'translated') curRole = s; } catch (_) {}
}
function isOriginal(){ return LANGS.length > 1 && curRole === 'original'; }

/* The one accessor every renderer reads prose through. Falls back to the
 * translated value whenever this element has no twin for that field, so a
 * partly-translated document degrades per element instead of blanking. */
function L(e, key){
  if (isOriginal() && e && e.alt && e.alt[key] != null) return e.alt[key];
  return (e && e[key] != null) ? e[key] : '';
}

function oneLine(s, n){ return String(s == null ? '' : s).split(/\s+/)
  .filter(Boolean).join(' ').slice(0, n); }

function labelOf(e){
  if (!isOriginal() || !e || !e.alt) return e.label || '';
  if (IMAGE_CATS.has(e.type) && e.alt.caption != null){
    const head = e.refnum ? ('Fig ' + e.refnum) : e.type;
    return head + ' — ' + oneLine(e.alt.caption, 48);
  }
  const alt = e.alt.caption != null ? e.alt.caption : e.alt.text;
  return alt != null ? oneLine(alt, 60) : (e.label || '');
}

/* WHICH LANGUAGE THE PANEL IS SPEAKING, in the reader's own terms.
 *
 * OWNER, 2026-11-12: "Please try to show on the right side bar the selected
 * language while the image with the original is shown."
 *
 * The inspector already read in the chosen language -- every renderer goes
 * through `L` above -- and that was the defect: the photograph cannot change,
 * so a language choice had no visible effect anywhere and the control read as
 * dead. The panel now names its language every time it is drawn.
 *
 * An element with NO twin gets "same in both languages", not a language name:
 * a Formula is one string in both, and stamping it "EN . translation" would be
 * a claim about text nobody translated. */
/* THE PROJECTION, SHIPPED WITH THE PAGE, PER LANGUAGE.
 *
 * OWNER, 2026-11-12: "In the reflow view only rendered text is shown via
 * Markdown. You can choose if you show Markdown, HTML or LaTeX."
 *
 * Reflow was a FOURTH renderer: it built DOM straight from the model and
 * shared no code with `md`, `tiddlers` or `latex`, so it could disagree with
 * the Markdown pdfdrill actually ships and nothing would notice. `MD` carries
 * that projection, so the Reading view can show the output instead of a
 * second opinion about it — and a difference between the two formats is then a
 * real difference in the pipeline, visible to the person fixing it.
 *
 * LANGUAGE AND FORMAT ARE ORTHOGONAL: one control says WHICH text, the other
 * says HOW it is rendered. Conflating them is what made one selector look
 * broken. */
const MD = DATA.markdown || {};
const FMT_KEY = 'docinspect.fmt.' + (DATA.bibkey || DATA.title || '');
let curFmt = 'html';
try { const f = localStorage.getItem(FMT_KEY);
      if (f === 'html' || f === 'md') curFmt = f; } catch (_) {}

/* The projection for the language now chosen. Falls back to the only one there
 * is, so a monolingual document still renders. */
function mdForRole(){
  const keys = Object.keys(MD);
  if (!keys.length) return null;
  for (const k of keys){ if ((MD[k] || {}).role === curRole) return MD[k]; }
  return keys.length === 1 ? MD[keys[0]] : null;
}

function setFmt(f){
  curFmt = f;
  try { localStorage.setItem(FMT_KEY, f); } catch (_) {}
  const seg = document.getElementById('fmtSeg');
  if (seg) seg.querySelectorAll('button').forEach(
    b => b.classList.toggle('on', b.dataset.f === f));
  refreshStage();
}

function langChip(role){
  const l = LANGS.find(x => x.role === role) || {};
  const word = role === 'original' ? 'original' : 'translation';
  return (l.flag ? l.flag + ' ' : '') + (l.label || word) + ' · ' + word;
}
function inspectorLangTag(e){
  if (LANGS.length < 2) return '';
  if (!e || !e.alt || !Object.keys(e.alt).length) return 'same in both languages';
  return langChip(curRole);
}

/* THE VIEW NEVER MOVES UNDER THE READER.
 *
 * OWNER, 2026-11-12: "first shows the images with text, selection of English
 * select German text but showing not the image and toggle a few times switches
 * to G. For as user it remain unclear when I see a rendered page and when I see
 * the image."
 *
 * This used to jump from Page to Reflow on the first language change, because
 * the page view is a bitmap of the printed original and a language change
 * cannot show in it — "choosing a language and seeing nothing happen reads as a
 * broken control". True, and the cure was worse: the reader asks for a language
 * and the whole stage turns into something else, once, while a second ask does
 * nothing (already on Reflow). Two controls, one of them invisible, and no way
 * to tell a re-rendering from a photograph of the page.
 *
 * So: the language changes the TEXT — tree, inspector, Reflow — and the stage
 * caption (`stageSaying`) states what is on screen and in which language,
 * every time either one changes. Nothing is silent, and nothing moves. */
function setLang(role){
  curRole = role;
  try { localStorage.setItem(LANG_KEY, role); } catch (_) {}
  refreshStage();
  buildTree((document.getElementById('filter')||{}).value || '');
  if (selId && byId[selId]) renderInspector(byId[selId]);
}

/* ---------- KaTeX helper ---------- */
/* NOTE: the line above is a BOUNDARY. `tests/test_docinspect_lang_js.py`
 * slices the shipped language block between `const LANGS = …` and that exact
 * string so that it runs the real code instead of a copy — making it the
 * opener of this comment deleted the boundary and broke 11 tests.
 *
 * TWO failures, and they used to look identical. `katex-missing` means the
 * RENDERER is not here (offline, CDN blocked, `onerror` fired) and nothing was
 * tried; `katex-refused` means KaTeX loaded and refused THIS formula. One grey
 * box for both told a reader nothing about which of the two they were seeing.
 *
 * throwOnError:true is the whole of T-0080 item 2 — "a KaTeX-unrenderable
 * formula marked rather than shown as error text". With the default `false`,
 * KaTeX puts its own error INTO the output as red text containing the source,
 * so the catch below never fires, the formula looks rendered, and a count of
 * failures is zero. Measured over the drill library: 6,373 of 23,608 expanded
 * display equations are refused, every one of which was being shown as error
 * text.
 *
 * strict:false matches the measurement. KaTeX's default `strict:"warn"` only
 * warns, but `strict:true` THROWS on things that render perfectly well, so
 * leaving it unset here and set in the measure would make the page's count and
 * the measured count two different numbers. */
function katexWhy(msg){
  const s = String(msg||'');
  let m = /Undefined control sequence: (\\[A-Za-z@]+)/.exec(s);
  if(m) return m[1] + ' is not in KaTeX';
  m = /No such environment: (\S+)/.exec(s);
  if(m) return 'no ' + m[1] + ' environment in KaTeX';
  return s.replace(/^KaTeX parse error: /,'').split(' at position')[0].slice(0,140);
}
function renderMath(tex, display, into){
  if(window.__noKatex || !window.katex){
    into.innerHTML = '<span class="katex-missing" title="KaTeX did not load, so '
      + 'nothing was tried — this is not a claim about the formula">'
      + esc(tex)+'</span>'; return;
  }
  try{ window.katex.render(tex, into, {displayMode:!!display, throwOnError:true,
                                       strict:false}); }
  catch(e){
    const why = katexWhy(e && e.message);
    into.innerHTML = '<span class="katex-refused" title="'+esc(why)+'">'
      + '<span class="kr-mark">KaTeX cannot render this</span>'
      + '<span class="kr-why">'+esc(why)+'</span>'
      + '<code class="kr-src">'+esc(tex)+'</code></span>';
  }
}
function esc(s){return (s==null?'':String(s)).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));}

/* ---------- page geometry ---------- */
function pageScale(pn){
  // The page in the READING's units (px) plus the displayed image's pixel
  // size; the overlay uses %, so only the ratio matters. pxPerPt is the
  // reading's own declared factor, or null (P9-18).
  const pm = PMETA[pn]||{}; const im = IMG[pn]||{};
  return {pxW: pm.px_w, pxH: pm.px_h, imgW: im.img_w, imgH: im.img_h,
          src: im.src, pxPerPt: pm.px_per_pt};
}

/* ---------- hit test: the smallest box wins ---------- */
/* THE CLICK SELECTS THE SMALLEST BOX CONTAINING THE POINT, not the topmost.
 *
 * `renderPage` paints largest first so the smallest lands on top, which is the
 * right answer until two boxes have the SAME area. On the owner's 0864 that is
 * not rare: 42 near-identical pairs (23 Formula/Formula, 10 Reference/Reference,
 * 3 Formula/Paragraph at IoU > 0.95) and 41 overlapping pairs whose areas tie
 * within 2%. Among tied boxes the paint order decides, and it decides
 * arbitrarily -- so the rectangle that lit up belonged to one object while the
 * record shown belonged to another. He reported it as "Overlapping rectangle
 * make it hard to inspect the page!".
 *
 * Paint order cannot say "and if they tie, always the same one", so the hit
 * test is explicit and total: smallest area, then the more specific type, then
 * the lower id. The same click always selects the same object. The HIGHLIGHT
 * comes from this same pick instead of CSS :hover, which followed the overlay
 * stack and could therefore disagree with what a click would select. */
const PICK_RANK={Formula:0,Equation:1,Reference:2,Footnote:3,Caption:4,Link:5,
                 Table:6,Picture:7,Figure:8,Image:9,Toc:10,Abstract:11,
                 Section:12,Paragraph:13};
function boxAt(els,pn,fx,fy){
  let best=null,bA=0,bR=0,bI='';
  for(let k=0;k<els.length;k++){
    const e=els[k];
    if(!e||e.page!==pn||!e.bbox||e.type==='Page') continue;
    /* every occurrence, so clicking the 7th inline `Y` selects it */
    const bs=(e.bboxes&&e.bboxes.length)?e.bboxes:[e.bbox];
    for(let q=0;q<bs.length;q++){
      const b=bs[q];
      if(fx<b.x||fx>b.x+b.w||fy<b.y||fy>b.y+b.h) continue;
      const a=b.w*b.h, r=(e.type in PICK_RANK)?PICK_RANK[e.type]:50, i=String(e.id);
      if(best===null||a<bA||(a===bA&&(r<bR||(r===bR&&i<bI)))){ best=e;bA=a;bR=r;bI=i; }
    }
  }
  return best;
}
/* ---------- hit test ends ---------- */

/* ================= element hook contract =================================
   The thing an arXiv/LaTeXML render can't give us: every visible element —
   a reflow node, a page-overlay box, a tree row — carries a LIVE hook back
   to its docmodel object id, so a debugger / drillui / TiddlyWiki can
   address, highlight and inspect any of them. One index, one event bus. */
const NODES = {};                 // obj id -> [dom nodes] across all surfaces
const LISTEN = {select:[], hover:[]};
function emit(ev, ...a){ (LISTEN[ev]||[]).forEach(f=>{try{f(...a);}catch(_){} }); }
function nodesOf(id){ return (NODES[id]||[]).filter(n=>n.isConnected); }
function attachHooks(node, e, opts){
  node.dataset.objId=e.id; node.dataset.objType=e.type; node.classList.add('hooked');
  /* The page overlay passes {mouse:false}: its boxes overlap, so one shared hit
   * test on the stage decides what the pointer is on, instead of each box
   * claiming the events that land on top of it. Tree rows and reflow nodes do
   * not overlap and keep their own handlers. */
  if(!opts || opts.mouse!==false){
  node.addEventListener('mouseenter',()=>emit('hover',e.id,true));
  node.addEventListener('mouseleave',()=>emit('hover',e.id,false));
  node.addEventListener('click',ev=>{ev.stopPropagation();emit('select',e.id);});
  node.addEventListener('contextmenu',ev=>{ ev.preventDefault(); ev.stopPropagation();
    emit('select',e.id); openMenu(e, ev.clientX, ev.clientY); });
  }
  (NODES[e.id]=NODES[e.id]||[]).push(node);
  if(e.id===selId) node.classList.add('sel');
  return node;
}

/* ================= renderer registry (one module per object type) =========
   Mirrors src/docmodel/modules/. To support a new object type, register a
   module {type, render(e)->node, detail(e)->html}. The base '*' module
   renders a plain paragraph — the project's starting point — and every other
   type layers on independently. */
const REG = {};
function register(mod){ (Array.isArray(mod.type)?mod.type:[mod.type]).forEach(t=>REG[t]=mod); }
function rendererFor(t){ return REG[t] || REG['*']; }

// helpers shared by modules
function el(tag,cls){ const n=document.createElement(tag); if(cls)n.className=cls; return n; }
function sec(t){ return '<div class="sec">'+esc(t)+'</div>'; }
function kv(k,v){ return '<div class="kv"><span class="k">'+esc(k)+'</span><span class="v">'+esc(v)+'</span></div>'; }
function txt(s){ return '<div class="txtprev">'+esc(s||'')+'</div>'; }
function eqBlock(latex){ return sec('rendered')+'<div class="eqrender" data-eq="'+esc(latex||'')+'"></div>'; }
function latexSrc(latex){ return sec('latex')+'<div class="latexsrc">'+esc(latex||'')+'</div>'; }
/* The author's own form, as TEXT and never rendered: it still holds the macros
 * the author defined, which is exactly what no browser renderer can know (and
 * `docops.katex_notice` measures: 11,088 of 11,624 undefined occurrences
 * corpus-wide are the source document's own macros). Rendering it would put a
 * red error where the provenance belongs. */
function authorSrc(e){
  const src = (e.latex_original||'').trim();
  if(!src) return '';
  const head = e.orig_from==='tex'
    ? "author's latex · tex provenance"+(e.orig_score!=null?' · match '+e.orig_score:'')
    : "author's latex";
  let h = sec(head)+'<div class="latexsrc">'+esc(src)+'</div>';
  /* and the author's own READING, rendered. Two readings of one equation: the
   * block above is the document's (MathPix or geometry), this is the author's.
   * It is renderable at all only because the expansion now resolves the
   * commands that exist for LaTeX and not for a formula — 13 of these were
   * refused on 1702.06385 before that pass. */
  if((e.latex_author||'').trim())
    h += sec("author's reading · rendered")
       + '<div class="eqrender" data-eq="'+esc(e.latex_author)+'"></div>';
  return h;
}
function cropTag(){ return '<img class="cropimg" data-crop="1">'; }
function fillDeferred(host, e){   // resolve data-eq / data-crop placeholders post-insert
  host.querySelectorAll('[data-eq]').forEach(n=>renderMath(n.getAttribute('data-eq')||'',true,n));
  host.querySelectorAll('[data-crop]').forEach(n=>{ if(DATA.image_mode==='embed') cropFromPage(e,n); else if(e.cdn_url) n.src=e.cdn_url; });
}

function cropFromPage(el0, imgEl){          // client-side figure crop from the page image
  const g = pageScale(el0.page); if(!g.src) return;
  const im = new Image();
  im.onload=()=>{ const sx=im.naturalWidth/g.pxW, sy=im.naturalHeight/g.pxH;
    const b=el0.bbox||regionOf(el0); if(!b){ imgEl.src=g.src; return; }
    const c=document.createElement('canvas'); c.width=Math.max(1,b.w*sx); c.height=Math.max(1,b.h*sy);
    c.getContext('2d').drawImage(im, b.x*sx,b.y*sy,b.w*sx,b.h*sy, 0,0,c.width,c.height);
    imgEl.src=c.toDataURL('image/png'); };
  im.src=g.src;
}

/* ---- Copy the CONTENT of the selected element -------------------------- *
 * The rectangle is rarely what you want; the thing inside it is. What "the
 * thing" IS depends on the type, so the button resolves it rather than making
 * the reader translate:
 *     Formula / Equation  -> its LaTeX
 *     Table               -> the LaTeX source if we have it, else the cell text
 *     Picture / Diagram   -> the IMAGE, cropped from the page bitmap
 *     everything else     -> its text (or caption)
 *
 * Images cannot go through execCommand, and `navigator.clipboard.write` needs a
 * secure context — which drillui's http://<host>:<port> is not. So on plain
 * HTTP an image DOWNLOADS instead of silently failing: you still get the file.
 */
/* Types whose CONTENT is a picture. `Page` belongs here: its content is the
 * rendered page bitmap, so Ctrl+C on a page should hand over that image — it
 * previously fell through to "Copy rectangle" and returned coordinates for
 * something the user was pointing at as a picture. */
const _IMAGEY_TYPES = new Set(["Picture", "Diagram", "Chart", "EmbeddedImage",
                               "Page"]);

function cropBlob(e){                     /* page bitmap -> PNG blob of the bbox */
  return new Promise((resolve, reject) => {
    const g = pageScale(e.page);
    const b = e.bbox || regionOf(e);
    if (!g.src || !b) { reject(new Error("no page image")); return; }
    const im = new Image();
    im.onerror = () => reject(new Error("page image failed to load"));
    im.onload = () => {
      const sx = im.naturalWidth / g.pxW, sy = im.naturalHeight / g.pxH;
      const c = document.createElement("canvas");
      c.width = Math.max(1, Math.round(b.w * sx));
      c.height = Math.max(1, Math.round(b.h * sy));
      c.getContext("2d").drawImage(im, b.x * sx, b.y * sy, b.w * sx, b.h * sy,
                                   0, 0, c.width, c.height);
      c.toBlob(bl => bl ? resolve(bl) : reject(new Error("canvas encode failed")),
               "image/png");
    };
    im.src = g.src;
  });
}


function imageName(e){
  /* <bibkey>-p<page>-<type><refnum>.png — recognisable in a download folder,
   * unlike an opaque object id. */
  const key = (DATA.bibkey || "doc").replace(/[^A-Za-z0-9_.-]+/g, "_");
  const num = (e.refnum ? String(e.refnum).replace(/[^A-Za-z0-9]+/g, "") : "");
  return key + "-p" + (e.page == null ? "x" : e.page) + "-" +
         e.type.toLowerCase() + (num ? "-" + num : "") + ".png";
}

function saveBlob(blob, name){
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  return "saved " + name;
}

function copyImage(blob, name){
  if (window.isSecureContext && navigator.clipboard && window.ClipboardItem) {
    return navigator.clipboard
      .write([new ClipboardItem({"image/png": blob})])
      .then(() => "image copied");
  }
  return saveBlob(blob, name);        /* no clipboard image off a secure context */
}



/* ---- Copy actions: right-click and Ctrl-C, no toolbar buttons ------------ *
 * Native habits rather than chrome: right-click an element (on the page or in
 * the tree) for the copies that make sense for ITS type, and Ctrl-C copies the
 * selected element's primary content. The first menu entry IS what Ctrl-C does,
 * so the two never disagree.
 *
 * Ctrl-C yields to a real text selection: if the user has highlighted prose,
 * copying that is what they meant, and hijacking it would break the browser
 * behaviour this is meant to match.
 */
function copyActions(e){
  const pr = e.props || {};
  const acts = [];
  if ((e.type === "Formula" || e.type === "Equation") && (e.latex || "").trim())
    acts.push({label: "Copy math (LaTeX)", run: () => copyText(e.latex)});
  if (e.type === "Table") {
    const lx = (pr.latex_code || "").trim();
    if (lx) acts.push({label: "Copy table (LaTeX)", run: () => copyText(lx)});
    const tx = L(e, "raw_text") || e.preview || "";
    if (tx.trim()) acts.push({label: "Copy text", run: () => copyText(tx)});
  }
  /* A PICTURE leads with its image. Every element has a rectangle, but only a
   * picture has an IMAGE — and on a figure the caption came first, so Ctrl+C
   * copied the caption instead of the thing the user was pointing at. The
   * caption stays available, named for what it is. */
  if (_IMAGEY_TYPES.has(e.type) && (e.bbox || regionOf(e))) {
    const name = imageName(e);
    /* FILE first: a web page cannot put a file on the clipboard. The Async
     * Clipboard API carries image/png as bitmap DATA only — there is no file
     * flavour — so pasting yields pixels, never a .png. A download is the only
     * way to hand over an actual file, so it leads. */
    acts.push({label: "Save image (PNG file)",
               run: () => cropBlob(e).then(b => saveBlob(b, name))});
    if (window.isSecureContext && navigator.clipboard && window.ClipboardItem)
      acts.push({label: "Copy image (bitmap)",
                 run: () => cropBlob(e).then(b => copyImage(b, name))});
    /* Copy what is ON SCREEN: with the original selected, copying the
     * translation instead would hand over text the user cannot see. */
    const cap = L(e, "caption") || pr.caption || "";
    if (cap.trim()) acts.push({label: "Copy caption", run: () => copyText(cap)});
  } else {
    const txt = L(e, "text") || L(e, "caption") || pr.text || "";
    if (txt.trim() && e.type !== "Table")
      acts.push({label: "Copy text", run: () => copyText(txt)});
  }
  acts.push({label: "Copy rectangle", run: () => copyText(JSON.stringify(
    {id: e.id, type: e.type, page: e.page, ...(e.bbox || {})}))});
  acts.push({label: "Copy ALL rectangles", run: () =>
    copyText(JSON.stringify(rectRows(), null, 1))});
  return acts;
}

function copyText(t){ return Promise.resolve(copyToClipboard(t)).then(() => "copied"); }

let _menu = null;
function closeMenu(){ if (_menu) { _menu.remove(); _menu = null; } }

function openMenu(e, x, y){
  closeMenu();
  const acts = copyActions(e);
  const m = document.createElement("div");
  m.className = "ctxmenu";
  const hint = document.createElement("div");
  hint.className = "hint";
  hint.textContent = e.type + " · Ctrl+C = " + acts[0].label.replace("Copy ", "");
  m.appendChild(hint);
  acts.forEach((a, i) => {
    if (i === acts.length - 2) {
      const sep = document.createElement("div"); sep.className = "sep"; m.appendChild(sep);
    }
    const b = document.createElement("button");
    b.textContent = a.label;
    b.onclick = () => { closeMenu(); Promise.resolve(a.run()).catch(() => {}); };
    m.appendChild(b);
  });
  document.body.appendChild(m);
  /* keep it on screen */
  const r = m.getBoundingClientRect();
  m.style.left = Math.min(x, window.innerWidth - r.width - 6) + "px";
  m.style.top = Math.min(y, window.innerHeight - r.height - 6) + "px";
  _menu = m;
}

document.addEventListener("click", closeMenu);
document.addEventListener("scroll", closeMenu, true);
window.addEventListener("blur", closeMenu);
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") { closeMenu(); return; }
  const isCopy = (ev.ctrlKey || ev.metaKey) && (ev.key === "c" || ev.key === "C");
  if (!isCopy) return;
  const sel = window.getSelection && window.getSelection().toString();
  if (sel && sel.trim()) return;          /* a real text selection wins */
  const e = selId ? byId[selId] : null;
  if (!e) return;
  ev.preventDefault();
  const acts = copyActions(e);
  if (acts.length) Promise.resolve(acts[0].run()).catch(() => {});
});

function regionOf(e){ const r=(e.props||{}).region; if(!r)return null;
  return {x:+r.top_left_x,y:+r.top_left_y,w:+r.width,h:+r.height}; }

/* Prose carries its own inline math as LaTeX source (`\(x\)` / `$x$`), because
 * that is what the model stores. Setting it as textContent displayed the source
 * to the reader — a sentence reading "Here, \(\pi \in S_{n}\) is the
 * permutation" — while every other formula on the page was typeset. Split the
 * text and hand the math to the same renderer. */
const _INLINE_MATH = /\\\((.+?)\\\)|\$([^$]+)\$/g;
function fillProse(node, text){
  const s = String(text == null ? '' : text);
  let last = 0, m;
  _INLINE_MATH.lastIndex = 0;
  while ((m = _INLINE_MATH.exec(s)) !== null){
    if (m.index > last) node.appendChild(document.createTextNode(s.slice(last, m.index)));
    const span = el('span');
    renderMath(m[1] != null ? m[1] : m[2], false, span);
    node.appendChild(span);
    last = m.index + m[0].length;
  }
  if (last < s.length) node.appendChild(document.createTextNode(s.slice(last)));
  return node;
}

// ---- base: Paragraph / ListItem / Footnote / Sidenote / generic prose ----
register({ type:'*',
  render(e){ const n=el(e.type==='Paragraph'?'p':'div');
    return fillProse(n, L(e,'text')||e.preview||''); },
  detail(e){ return sec('text')+txt(L(e,'text')||e.preview); } });

register({ type:'Section',
  render(e){ const lv=Math.min(3,Math.max(1,e.level||1)); const n=el(lv===1?'h2':'h3'); n.textContent=L(e,'caption')||labelOf(e); return n; },
  detail(e){ return kv('level',e.level)+sec('caption')+txt(L(e,'caption')); } });

register({ type:'Abstract',
  render(e){ const n=el('div','abstract'); n.appendChild(el('b')).textContent='Abstract';
    return fillProse(n, L(e,'text')||e.preview||''); },
  detail(e){ return sec('text')+txt(L(e,'text')||e.preview); } });

register({ type:'Equation',       // numbered display equation (arXiv-style)
  render(e){ const n=el('div','eqblock numbered'); const m=el('div','eqmath'); renderMath(e.latex||'',true,m); n.appendChild(m);
    if(e.refnum!=null){ const t=el('span','eqnum'); t.textContent='('+e.refnum+')'; n.appendChild(t);} return n; },
  detail(e){ let h=''; if(e.refnum!=null)h+=kv('equation','('+e.refnum+')');
    h+=eqBlock(e.latex)+latexSrc(e.latex)+authorSrc(e)+kv('display','block');
    if(e.cdn_url)h+=sec('mathpix crop')+cropTag()+'<div class="latexsrc" style="margin-top:6px">'+esc(e.cdn_url)+'</div>'; return h; } });

register({ type:'Formula',        // inline or block math per its display flag
  /* An INLINE formula is a constituent of its paragraph, which now renders it in
   * place — emitting it again as a flow node of its own put a run of duplicate
   * fragments between a sentence and the display equation it introduces. It is
   * still a first-class element everywhere else: tree row, page box, inspector. */
  render(e){ if(!e.display) return null;
    const n=el('div','eqblock'); renderMath(e.latex||'',true,n); return n; },
  detail(e){ let h=eqBlock(e.latex)+latexSrc(e.latex)+authorSrc(e)
      +kv('display',e.display?'block':'inline');
    if(e.cdn_url)h+=sec('mathpix crop')+cropTag(); return h; } });

/* A rendered SVG is the AUTHOR's figure recompiled from its own LaTeX; the
 * crop is a photograph of it. Prefer the vector whenever `pdfdrill svg` has
 * produced one — the inspector used to ignore the field entirely and show the
 * MathPix raster even for figures that had been rendered. */
function svgNode(e){
  if(!e.has_svg) return null;
  const src=(e.props||{}).svg; if(!src) return null;
  const box=el('div','svgfig'); box.innerHTML=src; return box;
}

register({ type:['Picture','Diagram','Chart'],
  render(e){ const fig=el('figure'); const vec=svgNode(e);
    if(vec){ fig.appendChild(vec); }
    else { const img=el('img');
      if(DATA.image_mode==='embed') cropFromPage(e,img); else if(e.cdn_url) img.src=e.cdn_url;
      fig.appendChild(img); }
    const cap=L(e,'caption');
    if(cap){ const c=el('figcaption'); c.textContent=(e.refnum?('Figure '+e.refnum+'. '):'')+cap; fig.appendChild(c);} return fig; },
  detail(e){ let h=''; const cap=L(e,'caption'); if(cap)h+=sec('caption')+txt(cap);
    if(e.refnum!=null)h+=kv('figure',e.refnum); if(e.image_id)h+=kv('image_id',e.image_id);
    if(e.has_svg){ h+=kv('rendered','SVG (latex → dvisvgm)')
                 + sec('rendered svg')+'<div class="svgfig">'+((e.props||{}).svg||'')+'</div>'; }
    h+=sec('crop')+cropTag(); if(e.cdn_url)h+='<div class="latexsrc" style="margin-top:6px">'+esc(e.cdn_url)+'</div>'; return h; } });

/* The TOC is DERIVED, not authored: its stored entries are the raw OCR strings
 * of the printed contents page (German, and MathPix-triplicated), so rendering
 * them left a wholly untranslated block in the middle of an English reading.
 * Building it from the Section objects — which ARE translated — makes it switch
 * language for free and keeps it consistent with the headings it points at. */
/* A REFERENCE renders as the entry a reader would see, with its BibTeX record
 * beneath — the same split the Formula module uses for the KaTeX render and
 * the LaTeX source. `bibtex` is present once `pdfdrill bibfetch` or a gold
 * `bibsource` has run; before that the printed text is all there is, and
 * saying so is better than an empty pane. */
register({ type:'Reference',
  render(e){
    const n=el('div','refentry');
    const p=e.props||{};
    const num=p.number!=null?'['+p.number+'] ':'';
    n.textContent=num+(p.raw_text||e.preview||'');
    return n; },
  detail(e){
    const p=e.props||{};
    let h='';
    if(p.citekey) h+=kv('citekey',p.citekey);
    if(p.entry_type) h+=kv('type','@'+p.entry_type);
    if(p.author) h+=kv('author',p.author);
    if(p.year) h+=kv('year',p.year);
    if(p.number!=null) h+=kv('number',p.number);
    if(p.ref_source) h+=kv('source',p.ref_source);
    if(p.bibfetched) h+=kv('note','web-enriched (verify against the source)');
    const bt=(p.bibtex||'').trim();
    h+= bt ? sec('bibtex')+'<div class="latexsrc">'+esc(bt)+'</div>'
           : sec('bibtex')+txt('none yet — run `pdfdrill bibfetch`, or '
                               +'`pdfdrill bibsource` when the author’s '
                               +'.bbl/.bib is available');
    h+=sec('printed')+txt(p.raw_text||e.preview||'');
    return h; } });

register({ type:'Toc',
  render(e){
    const secs=EL.filter(x=>x.type==='Section'&&x.flow!=null).sort((a,b)=>a.flow-b.flow);
    if(!secs.length) return null;                      // nothing to derive it from
    const n=el('div','toc'); const ul=el('ul');
    secs.forEach(s=>{ const cap=L(s,'caption'); if(!cap) return;
      const li=el('li'); const lv=Math.min(4,Math.max(1,s.level||1));
      li.style.marginLeft=((lv-1)*14)+'px';
      li.textContent=(s.props&&s.props.section_number?s.props.section_number+'  ':'')+cap;
      attachHooks(li,s); ul.appendChild(li); });
    n.appendChild(ul); return n; },
  detail(e){ const n=(e.props&&e.props.entries||[]).length;
    return kv('derived from','the document sections')+kv('stored entries',n)
         + sec('note')+txt('The printed contents page is kept as raw entries; the '
         + 'list is rendered from the sections so it follows the selected language.'); } });

register({ type:'Table',
  render(e){ const vec=svgNode(e); if(vec) return vec;
    const n=el('pre','table'); n.textContent=L(e,'raw_text')||e.preview||''; return n; },
  detail(e){ let h=''; if(e.has_svg) h+=kv('rendered','SVG (latex → dvisvgm)')
      + sec('rendered svg')+'<div class="svgfig">'+((e.props||{}).svg||'')+'</div>';
    return h+sec('raw text')+txt(L(e,'raw_text')||e.preview); } });

/* ---------- BLOB LAYER: thousands of components, one canvas ---------------
 * A DOM node each is a rendering problem at 4,000 components, and a page
 * uniformly covered in rectangles shows nothing. So the blobs are drawn once
 * from flat typed arrays and hit-tested through a coarse grid — the structure
 * layer keeps its DOM and its right-panel linkage, which is what a reader
 * actually inspects. */
const BLOBS = (function(){
  const b = DATA.blobs || {n:0, categories:[]};
  const n = b.n || 0;
  return {n, x:Float32Array.from(b.x||[]), y:Float32Array.from(b.y||[]),
          w:Float32Array.from(b.w||[]), h:Float32Array.from(b.h||[]),
          cat:Uint8Array.from(b.cat||[]), susp:Uint8Array.from(b.susp||[]),
          id:b.id||[], categories:b.categories||[]};
})();
const CAT_ON = new Set(BLOBS.categories.filter(
  c => !(DATA.cat_default_off||[]).includes(c)));
let suspOnly = true;

function blobVisible(i){
  if (suspOnly && !BLOBS.susp[i]) return false;
  return CAT_ON.has(BLOBS.categories[BLOBS.cat[i]]);
}
function visibleBlobCount(){
  let k = 0; for (let i = 0; i < BLOBS.n; i++) if (blobVisible(i)) k++; return k;
}

/* A coarse uniform grid, not a quadtree: build is O(n) and a page's blobs are
 * roughly uniform, so the constant beats the structure. */
const HIT = {cell: 24, map: new Map()};
function buildHitIndex(sx, sy){
  HIT.map.clear();
  for (let i = 0; i < BLOBS.n; i++){
    if (!blobVisible(i)) continue;
    const gx = Math.floor(BLOBS.x[i]*sx/HIT.cell), gy = Math.floor(BLOBS.y[i]*sy/HIT.cell);
    const k = gx + "," + gy;
    let a = HIT.map.get(k); if (!a){ a = []; HIT.map.set(k, a); }
    a.push(i);
  }
}
function blobAt(px, py, sx, sy){
  const k = Math.floor(px/HIT.cell) + "," + Math.floor(py/HIT.cell);
  for (const i of (HIT.map.get(k) || [])){
    const x = BLOBS.x[i]*sx, y = BLOBS.y[i]*sy;
    if (px >= x && px <= x + BLOBS.w[i]*sx && py >= y && py <= y + BLOBS.h[i]*sy)
      return i;
  }
  return -1;
}

function drawBlobs(canvas, sx, sy){
  if (!BLOBS.n || !canvas.getContext) return 0;
  const g = canvas.getContext("2d");
  if (!g) return 0;
  g.clearRect(0, 0, canvas.width, canvas.height);
  let drawn = 0;
  g.lineWidth = 1;
  for (let i = 0; i < BLOBS.n; i++){
    if (!blobVisible(i)) continue;
    g.strokeStyle = BLOBS.susp[i] ? "rgba(200,40,40,.9)" : "rgba(60,120,220,.45)";
    g.strokeRect(BLOBS.x[i]*sx, BLOBS.y[i]*sy, BLOBS.w[i]*sx, BLOBS.h[i]*sy);
    drawn++;
  }
  buildHitIndex(sx, sy);
  return drawn;
}

/* ---------- STAGE: page view (boxes are hooked elements too) ---------- */
/* Without the page's size in points there is no scale, and `100*x/null` is
   "Infinity%" — CSS drops it and every box vanishes without a word. Say so
   instead: a view that draws nothing must not look like a model that contains
   nothing. */
/* THE PAGE FRAME IS NOT DRAWN (`e.type!=='Page'` in renderPage). 783 gave a
   merged Page a rectangle so the two lanes would agree, and on a model with one
   box it was the only thing visible — which read as progress. On a model with
   two hundred it is a rectangle around everything: it catches every stray hover
   and tells the reader nothing the page itself does not. The Page element stays
   in the tree, selectable, with its region in the record; it is simply not
   painted over the content. */
function noScale(stage,wrap,pn){
  const warn=el('div');
  warn.style.cssText='position:absolute;left:0;top:0;padding:6px 10px;'
    +'background:#b3261e;color:#fff;font:12px monospace;z-index:9';
  warn.textContent='page '+pn+': no page size in points — boxes cannot be placed';
  stage.appendChild(warn); wrap.appendChild(stage);
}

function renderPage(){
  const wrap=document.getElementById('stagewrap'); wrap.innerHTML='';
  const g=pageScale(curPage); const stage=el('div','stage');
  if(!g.src){ stage.innerHTML='<div style="padding:40px;color:#888;font:13px monospace">No image for page '+curPage+'</div>'; wrap.appendChild(stage); return; }
  const img=el('img'); img.src=g.src; stage.appendChild(img);
  const ov=el('div','overlay'); stage.appendChild(ov);
  const W=g.pxW, H=g.pxH;
  if(!W || !H){ noScale(stage,wrap,curPage); return; }
  /* Largest FIRST: a later sibling paints on top, so a page-sized box appended
   * after a figure covered it and swallowed every click — selecting the Page
   * when the user was pointing at the picture inside it. Ordering by area
   * descending puts the smallest, most specific box on top, which is what a
   * click should hit. */
  EL.filter(e=>e.page===curPage && e.bbox && e.type!=='Page')   // no page frame
    .slice()
    .sort((a,b)=>(b.bbox.w*b.bbox.h)-(a.bbox.w*a.bbox.h))
    .forEach(e=>{
    /* One rectangle per OCCURRENCE. `bboxes` is present when this object
     * appears more than once on the page — an inline formula deduped by its
     * latex carries one realization per place it appears, and a box round all
     * of them is a box round nothing. */
    (e.bboxes && e.bboxes.length ? e.bboxes : [e.bbox]).forEach(b=>{
      const d=el('div','box'); d.dataset.cat=IMAGE_CATS.has(e.type)?'image':'text';
      if(e.via) d.dataset.via=e.via;
      /* THE RECTANGLE OF AN INLINE OBJECT IS ITS HOST LINE'S, NOT ITS OWN.
       * `\(m\)` realizes 5 characters of a 69-character line, so the box is
       * the whole line and a Formula appears to lie across prose. There is no
       * sub-line geometry in the reading to cut it with, so it is drawn
       * DASHED and says what it is on click, instead of claiming an extent
       * the reading never stated. */
      if(b.inline) d.dataset.inline='1';
      d.style.left=(100*b.x/W)+'%'; d.style.top=(100*b.y/H)+'%';
      d.style.width=(100*b.w/W)+'%'; d.style.height=(100*b.h/H)+'%';
      const tag=el('div','tag');
      tag.textContent=e.type+(e.refnum?(' '+e.refnum):'')+(b.inline?' (in line)':'');
      if(b.inline) d.title='inline: this rectangle is the LINE that hosts '
        +e.type+', not its own extent — the reading states no sub-line geometry';
      d.appendChild(tag);
      attachHooks(d,e,{mouse:false}); ov.appendChild(d);
    });
  });
  /* ONE hit test for pointer and click, in CAPTURE so it runs before any box's
   * own handler and the topmost box cannot claim an event that belongs to a
   * smaller one underneath it. */
  let hlId=null;
  const pick=ev=>{
    const r=img.getBoundingClientRect();
    if(!r.width||!r.height) return null;
    return boxAt(EL,curPage,(ev.clientX-r.left)/r.width*W,(ev.clientY-r.top)/r.height*H);
  };
  const setHl=id=>{ if(id===hlId) return;
    if(hlId) emit('hover',hlId,false); hlId=id; if(id) emit('hover',id,true); };
  stage.addEventListener('mousemove',ev=>{ const h=pick(ev); setHl(h?h.id:null); });
  stage.addEventListener('mouseleave',()=>setHl(null));
  stage.addEventListener('click',ev=>{ const h=pick(ev);
    if(h){ ev.stopPropagation(); emit('select',h.id); } },true);
  stage.addEventListener('contextmenu',ev=>{ const h=pick(ev);
    if(h){ ev.preventDefault(); ev.stopPropagation(); emit('select',h.id);
           openMenu(h,ev.clientX,ev.clientY); } },true);
  wrap.appendChild(stage);
}

/* ---------- STAGE: reflow view — page-windowed virtualization ------------
   The flow (reading order) is chunked into page-aligned windows; only chunks
   near the viewport are hydrated (DOM built, KaTeX rendered, figures cropped).
   Far chunks collapse back to a measured-height spacer, so a 500-page document
   keeps a bounded DOM. Page is the window key — reliable from MathPix + the
   pdfminer.six merge. */
const MAX_CHUNK=40, KEEP=6;          // elements per chunk; hydrated window each side
let CHUNKS=[], CHUNK_OF={}, RIO=null, visChunks=new Set();

/* Types that are NOT blocks of the reading flow. A Link is an annotation over
 * the text, not a paragraph of it: the 34 hyperlinks of a printed contents page
 * all carry page 2, sat after the last element of the document, and produced a
 * "page 2" block at the end of a 42-page reflow. They keep their tree row, page
 * box and inspector record — only the reading flow excludes them. */
const REFLOW_SKIP = new Set(['Link']);

function buildChunks(){
  CHUNKS=[]; CHUNK_OF={};
  const flow=EL.filter(e=>e.flow!=null && !REFLOW_SKIP.has(e.type)).sort((a,b)=>a.flow-b.flow);
  let cur=null;
  flow.forEach(e=>{
    const pageBreak = cur && e.page!=null && e.page!==cur.p1;   // break at page boundary
    if(!cur || cur.els.length>=MAX_CHUNK || pageBreak){ cur={p0:e.page,p1:e.page,els:[],h:0}; CHUNKS.push(cur); }
    cur.els.push(e); if(e.page!=null) cur.p1=e.page;
    CHUNK_OF[e.id]=CHUNKS.length-1;
  });
}
function chunkLabel(ch){ return ch.p0==null?'':(ch.p0===ch.p1?('page '+ch.p0):('pages '+ch.p0+'–'+ch.p1)); }
function estimateH(ch){ return 30*ch.els.length+30; }

function renderReflow(){
  const wrap=document.getElementById('stagewrap'); wrap.innerHTML='';
  const doc=el('div','reflow'); buildChunks(); visChunks.clear();
  if(RIO) RIO.disconnect();
  RIO=new IntersectionObserver(onReflowIO,{root:wrap,rootMargin:'1400px 0px'});
  CHUNKS.forEach((ch,i)=>{
    const s=el('div','chunk'); s.dataset.chunk=i;
    if(ch.p0!=null){ const lab=el('div','pagebreak'); lab.textContent=chunkLabel(ch); s.appendChild(lab); }
    s.style.minHeight=(ch.h||estimateH(ch))+'px';
    ch.node=s; ch.hydrated=false; doc.appendChild(s); RIO.observe(s);
  });
  wrap.appendChild(doc);
}
function hydrateChunk(i){
  const ch=CHUNKS[i]; if(!ch||ch.hydrated) return; ch.hydrated=true;
  const frag=document.createDocumentFragment();
  ch.els.forEach(e=>{ const node=rendererFor(e.type).render(e); if(!node)return;
    node.classList.add('reflow-el'); attachHooks(node,e); frag.appendChild(node); });
  ch.node.appendChild(frag); ch.node.style.minHeight=''; ch.h=ch.node.offsetHeight;
}
function dehydrateChunk(i){
  const ch=CHUNKS[i]; if(!ch||!ch.hydrated) return;
  if(CHUNKS.length<=2*KEEP+2) return;                 // small docs: keep everything live
  ch.h=ch.node.offsetHeight;
  ch.els.forEach(e=>{ NODES[e.id]=(NODES[e.id]||[]).filter(n=>!ch.node.contains(n)); });
  ch.node.innerHTML=''; ch.hydrated=false;
  if(ch.p0!=null){ const lab=el('div','pagebreak'); lab.textContent=chunkLabel(ch); ch.node.appendChild(lab); }
  ch.node.style.minHeight=ch.h+'px';
}
function onReflowIO(entries){
  entries.forEach(en=>{ const i=+en.target.dataset.chunk;
    if(en.isIntersecting){ visChunks.add(i); hydrateChunk(i); } else visChunks.delete(i); });
  if(!visChunks.size) return;
  const lo=Math.min(...visChunks)-KEEP, hi=Math.max(...visChunks)+KEEP;
  CHUNKS.forEach((ch,i)=>{ if(ch.hydrated && (i<lo||i>hi)) dehydrateChunk(i); });
}

/* ---------- STAGE: the `md` projection, rendered -------------------------- */
/* The dollar-delimited math is lifted out before `marked` sees it (a Markdown
 * renderer treats `_` and `*` inside a formula as emphasis) and put back as
 * KaTeX afterwards. The dialect is MathPix's, which is what `md` emits:
 * `$…$` inline and a `$$` fence on its own line. */
function renderMarkdownView(){
  const wrap=document.getElementById('stagewrap'); wrap.innerHTML='';
  const host=el('div','mdview'); wrap.appendChild(host);
  const entry=mdForRole();
  if(!entry){
    host.innerHTML='<div class="empty">No Markdown projection was built for '
      +'this document. `pdfdrill inspect` embeds one when the model can be '
      +'projected.</div>';
    return;
  }
  const src=entry.text||'';
  if(!window.marked || !window.marked.parse){
    /* OFFLINE, OR A BLOCKED CDN. The projection is still the answer, so show
     * it as text and SAY why it is not rendered — a blank stage would read as
     * an empty document. */
    const note=el('div','mdnote');
    note.textContent='The Markdown renderer (marked) did not load — offline, '
      +'or the CDN is blocked — so this is the projection as text. It is the '
      +'same bytes `pdfdrill md --lang '+(entry.role||'')+'` writes.';
    const pre=el('pre','mdraw'); pre.textContent=src;
    host.appendChild(note); host.appendChild(pre);
    return;
  }
  const math=[];
  const keep=src
    .replace(/\$\$([\s\S]+?)\$\$/g,(m,t)=>{ math.push({tex:t,display:true});
      return '@@MDMATH'+(math.length-1)+'@@'; })
    .replace(/\$([^\n$]+?)\$/g,(m,t)=>{ math.push({tex:t,display:false});
      return '@@MDMATH'+(math.length-1)+'@@'; });
  let out;
  try { out = window.marked.parse(keep); }
  catch(_){ const pre=el('pre','mdraw'); pre.textContent=src;
            host.appendChild(pre); return; }
  host.innerHTML = out.replace(/@@MDMATH(\d+)@@/g,
    (m,i)=>'<span class="mdmath" data-i="'+i+'"></span>');
  host.querySelectorAll('.mdmath').forEach(sp=>{
    const f=math[+sp.dataset.i]; if(f) renderMath(f.tex, f.display, sp); });
}

/* ---------- STAGE: compare — the page beside our reading of it ------------ */
/* OWNER, 2026-11-12: "For as user it remain unclear when I see a rendered page
 * and when I see the image."
 *
 * One page, both sides, each labelled. Page-for-page rather than a scroll-
 * locked flow, because the page is the unit the two surfaces share: the
 * photograph has pages and so does the model. A continuous reading has no
 * position that can be held against a bitmap. */
function renderCompare(){
  const wrap=document.getElementById('stagewrap'); wrap.innerHTML='';
  const row=el('div','cmp-row');
  const left=el('div','cmp-pane'); left.classList.add('cmp-evidence');
  const lh=el('div','cmp-head');
  lh.textContent='printed page '+curPage+' — photograph';
  left.appendChild(lh);
  const g=pageScale(curPage); const stage=el('div','stage');
  if(g.src){ const img=el('img'); img.src=g.src; stage.appendChild(img); }
  else stage.innerHTML='<div class="empty">No image for page '+curPage+'</div>';
  left.appendChild(stage);

  const right=el('div','cmp-pane'); right.classList.add('cmp-reading');
  const l=LANGS.length>1?(LANGS.find(x=>x.role===curRole)||{}):null;
  const rh=el('div','cmp-head');
  rh.textContent='our reading of page '+curPage
    +(l?(' — '+((l.flag?l.flag+' ':'')+(l.label||''))):'');
  right.appendChild(rh);
  const doc=el('div','reflow');
  EL.filter(e=>e.page===curPage && e.flow!=null && !REFLOW_SKIP.has(e.type)
               && e.type!=='Page')
    .sort((a,b)=>a.flow-b.flow)
    .forEach(e=>{ const node=rendererFor(e.type).render(e); if(!node) return;
      node.classList.add('reflow-el'); attachHooks(node,e); doc.appendChild(node); });
  if(!doc.children.length)
    doc.innerHTML='<div class="empty">No model elements on page '+curPage+'</div>';
  right.appendChild(doc);

  row.appendChild(left); row.appendChild(right); wrap.appendChild(row);
}

/* ---------- TREE — lazy children, auto-collapse for long documents ---------- */
const TREE_EAGER=20;                 // pages: below this, expand all; above, collapse
let PAGE_NODE={};
function buildTree(filter){
  const host=document.getElementById('tree'); host.innerHTML=''; PAGE_NODE={};
  for(const id in NODES){ NODES[id]=NODES[id].filter(n=>!n.classList.contains('row')); }
  const f=(filter||'').toLowerCase();
  const eagerAll = DATA.num_pages<=TREE_EAGER || !!f;
  DATA.pages_meta.map(p=>p.page).forEach(pn=>{
    const kids=EL.filter(e=>e.page===pn && e.type!=='Page' &&
      (!f || e.type.toLowerCase().includes(f) || labelOf(e).toLowerCase().includes(f)));
    if(f && kids.length===0) return;
    const pnode=el('div','node'); const prow=el('div','row');
    prow.innerHTML='<span class="tw"></span><span class="badge b-Page">Page</span>'+
      '<span class="lbl lblmono">'+pn+' · '+kids.length+' el</span>';
    const cont=el('div'); cont.style.paddingLeft='16px';
    let built=false;
    function buildKids(){ if(built)return; built=true;
      kids.sort((a,b)=>(a.flow??1e9)-(b.flow??1e9)).forEach(e=>{
        const r=el('div','row'); const mono=e.type==='Formula'?' lblmono':'';
        r.innerHTML='<span class="tw"></span><span class="badge b-'+e.type+'">'+e.type.slice(0,4)+'</span>'+
          '<span class="lbl'+mono+'">'+esc(labelOf(e))+'</span>';
        attachHooks(r,e); cont.appendChild(r); }); }
    const tw=prow.querySelector('.tw'); let open=false;
    function setOpen(o){ open=o; if(open) buildKids(); cont.style.display=open?'':'none'; tw.textContent=open?'▾':'▸'; }
    tw.addEventListener('click',ev=>{ev.stopPropagation(); setOpen(!open);});
    prow.addEventListener('click',()=>{gotoPage(pn);syncPageSel();});
    pnode.appendChild(prow); pnode.appendChild(cont); host.appendChild(pnode);
    PAGE_NODE[pn]={setOpen}; setOpen(eagerAll);
  });

  /* Elements with NO page. The tree used to group ONLY by page, so anything
   * whose `page` is null vanished from it — on a LaTeX-source model, which has
   * no page geometry until `geometry` attaches it, that is most of the document
   * (101 of 131 on arXiv 2604.11744: 28 Equations, 23 Formulas, 28 Paragraphs).
   * The inspector looked empty while the model was perfectly healthy.
   *
   * They have no box to draw, but their CONTENT is what the inspector is for,
   * so they get their own group — labelled as unplaced rather than filed under
   * a page they do not belong to. */
  const loose=EL.filter(e=>e.page==null && e.type!=='Page' &&
    (!f || e.type.toLowerCase().includes(f) || labelOf(e).toLowerCase().includes(f)));
  if(loose.length){
    const pnode=el('div','node'); const prow=el('div','row');
    prow.innerHTML='<span class="tw"></span><span class="badge">no page</span>'+
      '<span class="lbl lblmono">'+loose.length+' el · not placed on a page</span>';
    const cont=el('div'); cont.style.paddingLeft='16px';
    let built=false;
    function buildLoose(){ if(built)return; built=true;
      loose.sort((a,b)=>(a.flow??1e9)-(b.flow??1e9)).forEach(e=>{
        const r=el('div','row'); const mono=e.type==='Formula'?' lblmono':'';
        r.innerHTML='<span class="tw"></span><span class="badge b-'+e.type+'">'+e.type.slice(0,4)+'</span>'+
          '<span class="lbl'+mono+'">'+esc(labelOf(e))+'</span>';
        attachHooks(r,e); cont.appendChild(r); }); }
    const tw=prow.querySelector('.tw'); let open=false;
    function setOpen(o){ open=o; if(open) buildLoose(); cont.style.display=open?'':'none';
                         tw.textContent=open?'▾':'▸'; }
    tw.addEventListener('click',ev=>{ev.stopPropagation(); setOpen(!open);});
    prow.addEventListener('click',ev=>{ev.stopPropagation(); setOpen(!open);});
    pnode.appendChild(prow); pnode.appendChild(cont); host.appendChild(pnode);
    setOpen(eagerAll);
  }
}
function revealInTree(id){ const e=byId[id]; if(!e||e.page==null)return; const p=PAGE_NODE[e.page]; if(p)p.setOpen(true); }

/* ---------- bus: one hover + one select handler drive every surface ---------- */
function onHover(id,on){ nodesOf(id).forEach(n=>n.classList.toggle('hl', on)); }
function onSelect(id){
  const e=byId[id]; if(!e) return; selId=id;
  if(e.page && e.page!==curPage && curView==='page'){ curPage=e.page; syncPageSel(); refreshStage(); }
  if(curView==='reflow' && CHUNK_OF[id]!=null) hydrateChunk(CHUNK_OF[id]);  // ensure the node exists
  revealInTree(id);                                                          // build+expand its tree page
  document.querySelectorAll('.sel').forEach(n=>{ if((n.dataset.objId)!==id) n.classList.remove('sel'); });
  nodesOf(id).forEach(n=>n.classList.add('sel'));
  const ns=nodesOf(id);
  const box=ns.find(n=>n.classList.contains('box')); if(box) scrollStageTo(box);
  const rn=ns.find(n=>n.classList.contains('reflow-el')); if(rn && curView==='reflow') scrollStageTo(rn);
  const row=ns.find(n=>n.classList.contains('row')); if(row) scrollTreeTo(row);
  renderInspector(e);
}

LISTEN.hover.push(onHover); LISTEN.select.push(onSelect);
function select(id){ emit('select',id); }           // back-compat wrapper

/* ---------- public API: address any element like a debugger ---------- */
window.docinspect = {
  version:'1', data:DATA, elements:EL, byId,
  select:(id)=>emit('select',id),
  highlight:(id,on=true)=>onHover(id,on),
  nodes:nodesOf,
  on:(ev,cb)=>{ (LISTEN[ev]=LISTEN[ev]||[]).push(cb); },
  register, rendererFor,
};

/* ---------- INSPECTOR (detail delegated to the type's module) ---------- */

/* BOTH LANGUAGES IN ONE PLACE, which is only possible here.
 *
 * The page view is a photograph and shows one language -- whichever the printer
 * set. Reflow shows one language -- whichever is chosen. The sidebar is the
 * only surface that can hold the pair, so it carries the OTHER language's text
 * under its own name, folded away so it never competes with the chosen one.
 *
 * The value comes from the opposite side every time: `e.alt[k]` holds the
 * ORIGINAL, `e[k]` the translation, so a block that always read `alt` would
 * show the original twice as soon as the original was the chosen language. */
const _ALT_SEC = {text: 'text', caption: 'caption', raw_text: 'raw text'};
function otherLanguage(e){
  if (LANGS.length < 2 || !e || !e.alt) return '';
  const otherRole = curRole === 'original' ? 'translated' : 'original';
  let inner = '';
  Object.keys(e.alt).forEach(k => {
    const v = otherRole === 'original' ? e.alt[k] : e[k];
    if (v == null || !String(v).trim()) return;
    inner += sec(_ALT_SEC[k] || k) + txt(v);
  });
  if (!inner) return '';
  return '<details class="otherlang"><summary>' + esc(langChip(otherRole))
       + '</summary>' + inner + '</details>';
}

function renderInspector(e){
  const badge=document.getElementById('ihBadge'); badge.textContent=e.type; badge.className='badge b-'+e.type;
  document.getElementById('ihTitle').textContent=labelOf(e)||e.type;
  const lt=document.getElementById('ihLang');
  if(lt){ const tag=inspectorLangTag(e); lt.textContent=tag; lt.style.display=tag?'':'none'; }
  const jb=document.getElementById('jumpBtn'); jb.style.display='';
  jb.onclick=()=>{ if(curView!=='page') setView('page'); curPage=e.page; syncPageSel(); refreshStage(); setTimeout(()=>select(e.id),0); };
  const b=e.bbox, pm=PMETA[e.page]||{}, g=pageScale(e.page);
  let px=''; if(b && g.imgW && pm.px_w){ const s=g.imgW/pm.px_w; px=' → '+Math.round(b.w*s)+'×'+Math.round(b.h*s)+' px @img'; }
  let h=kv('id',e.id)+kv('type',e.type)+kv('page',e.page);
  /* P9-18: the reading's own pixels, named as such, with the points beside
     them when the reading declared px_per_pt (400 dpi glyph reader 5.5556,
     250 dpi MathPix 3.4722). No factor stated -> no points shown, rather than
     a number computed from an assumed one. */
  if(b){ const k=pm.px_per_pt;
    const pt = k ? ' = '+(b.w/k).toFixed(1)+'×'+(b.h/k).toFixed(1)+' pt' : '';
    h+='<div class="kv"><span class="k">region px</span><span class="v">x '+b.x+' · y '+b.y+' · w '+b.w+' · h '+b.h+pt+px+'</span></div>'; }
  const body=document.getElementById('inspBody');
  body.innerHTML=h+rendererFor(e.type).detail(e)+otherLanguage(e)+provenance(e);
  fillDeferred(body, e);
}
function provenance(e){
  let h=sec('realizations')+'<div>';
  (e.realizations||[]).forEach(r=>{ h+='<span class="chip">'+esc(r.stream)+(r.role?(' · '+r.role):'')+'</span>'; });
  h+='</div>';
  if(e.n_align) h+=sec('alignments')+'<div><span class="chip">'+e.n_align+' cross-stream links</span></div>';
  /* Props a type renderer has already presented. Without the bibliography
   * keys here a Reference showed its record TWICE — once as the formatted
   * block, once squashed onto a single key/value line by this generic dump. */
  const shown=new Set(['page','region','latex','display','caption','refnum','cdn_url','url','image_id','raw_text','text','level','bibkey',
                       'bibtex','citekey','author','year','number','ref_source','entry_type','bibfetched']);
  const extra=Object.entries(e.props||{}).filter(([k,v])=>!shown.has(k)&&v!=null&&v!==''&&typeof v!=='object');
  if(extra.length){ h+=sec('props'); extra.forEach(([k,v])=>{ h+=kv(k,v); }); }
  return h;
}


/* ---------- view / page controls ---------- */
function setView(v){ curView=v;
  document.querySelectorAll('#viewSeg button').forEach(b=>b.classList.toggle('on',b.dataset.v===v));
  refreshStage();
}

/* ONE SENTENCE SAYING WHAT THE STAGE IS, in the reader's terms: a photograph of
 * the printed page, or text this program laid out again. The owner could not
 * tell which they were looking at, and the two views differ in exactly the way
 * that matters — one is EVIDENCE, the other is OUR READING of it.
 *
 * It also answers the question the language control raises in the page view,
 * where the picture cannot change: the choice still governs the tree and the
 * inspector, so the caption says so instead of leaving a dead-looking control
 * or yanking the view (see `setLang`). */
function stageSaying(){
  const l = LANGS.length > 1 ? (LANGS.find(x => x.role === curRole) || {}) : null;
  const tag = l ? ((l.flag ? l.flag + ' ' : '') + (l.label || '')) : '';
  if (curView === 'page'){
    const say = 'photograph of page ' + curPage + ', model boxes drawn over it';
    if (!l) return say;
    // Reading the ORIGINAL is the one case where picture and text agree, and
    // saying "the print is DE; DE applies to the tree" twice over reads as a
    // machine talking to itself.
    if (curRole === 'original') return say + ' — ' + tag + ', as printed';
    const orig = (LANGS.find(x => x.role === 'original') || {}).label || 'the original';
    return say + ' — the print is ' + orig + '; ' + tag
           + ' applies to the tree and inspector';
  }
  if (curView === 'compare'){
    const orig = (LANGS.find(x => x.role === 'original') || {}).label || '';
    return 'LEFT: photograph of page ' + curPage + ', as printed'
         + (orig ? ' in ' + orig : '')
         + ' · RIGHT: our reading of the same page'
         + (l ? ' in ' + tag : '');
  }
  const how = (curFmt === 'md')
    ? 'the `md` projection, rendered — the file `pdfdrill md` writes'
    : 'text re-rendered from the model';
  return how
         + (l ? ' · ' + tag + (curRole === 'original' ? ' original' : ' translation')
              : '');
}
function updateStageSay(){
  const el = document.getElementById('stageSay');
  if (el) el.textContent = stageSaying();
}

function refreshStage(){
  // drop stage nodes from the hook index before re-rendering (tree persists)
  for(const id in NODES){ NODES[id]=NODES[id].filter(n=>!n.classList.contains('box')&&!n.classList.contains('reflow-el')); }
  for(const id in NODES){ NODES[id]=NODES[id].filter(n=>!n.classList.contains('mdmath')); }
  if(curView==='page') renderPage();
  else if(curView==='compare') renderCompare();
  else if(curFmt==='md') renderMarkdownView();
  else renderReflow();
  updateStageSay();
}
function updateInkCount(){
  const el0 = document.getElementById('inkCount');
  if (el0) el0.textContent = visibleBlobCount() + ' / ' + BLOBS.n + ' components';
}
function syncPageSel(){ document.getElementById('pageSel').value=curPage; }

/* Choosing a page must reach that page in WHICHEVER view is open. The reflow is
 * one continuous document, so there is nothing to re-render for a page change —
 * the page selector drove only the page-image view, and once a bilingual
 * document started opening on Reflow the rest of the document became
 * unreachable from the control that exists to reach it. Here it scrolls. */
function gotoPage(pn){
  curPage = pn;
  if (curView === 'page'){ refreshStage(); return; }
  if (!CHUNKS.length) refreshStage();
  const i = CHUNKS.findIndex(c => c.p0 != null && pn >= c.p0 && pn <= c.p1);
  if (i < 0){ refreshStage(); return; }        // no chunk for it: fall back
  hydrateChunk(i);
  scrollStageTo(CHUNKS[i].node);
}

/* Scroll the STAGE, never the document. `scrollIntoView` walks every scrollable
 * ancestor, so on a page whose body can scroll it carried the fixed topbar —
 * the view switch, the page selector, the language flag — off the top of the
 * window: "after changing the page the outer frame vanishes". Adjusting the
 * container's own scrollTop cannot move anything outside it. */
function scrollWithin(wrap, node){
  if (!wrap || !node || !node.getBoundingClientRect || !wrap.getBoundingClientRect) return;
  wrap.scrollTop += node.getBoundingClientRect().top - wrap.getBoundingClientRect().top;
}
function scrollStageTo(node){ scrollWithin(document.getElementById('stagewrap'), node); }
function scrollTreeTo(node){ scrollWithin(document.getElementById('tree'), node); }

/* ---------- init ---------- */
function init(){
  document.getElementById('cb-key').textContent=DATA.bibkey||DATA.title;
  document.getElementById('cb-sub').textContent=DATA.__SUB__||'';
  document.getElementById('elCount').textContent=EL.filter(e=>e.type!=='Page').length;
  const sel=document.getElementById('pageSel');
  DATA.pages_meta.forEach(p=>{const o=document.createElement('option');o.value=p.page;o.textContent='p'+p.page;sel.appendChild(o);});
  sel.value=curPage;
  sel.addEventListener('change',()=>gotoPage(+sel.value));
  /* Language: only when the document HAS a second one. Its handler never
   * touches curPage, and nothing on the page path touches curRole — that
   * separation is what keeps the choice across page turns. */
  if(LANGS.length>1){
    const lt=document.getElementById('langTool'), ls=document.getElementById('langSel');
    LANGS.forEach(l=>{ const o=document.createElement('option');
      o.value=l.role; o.textContent=l.flag+' '+l.label;
      o.title=(l.role==='original'?'original':'translation')+' · '+l.code;
      ls.appendChild(o); });
    ls.value=curRole; lt.style.display='';
    ls.addEventListener('change',()=>setLang(ls.value));
  }
  document.querySelectorAll('#viewSeg button').forEach(b=>b.addEventListener('click',()=>setView(b.dataset.v)));
  /* The format control exists only when there is a projection to show. A
   * button that cannot do anything is the dead-control problem again. */
  const _fseg=document.getElementById('fmtSeg');
  if(_fseg && Object.keys(MD).length){
    _fseg.style.display='';
    _fseg.querySelectorAll('button').forEach(
      b=>{ b.classList.toggle('on', b.dataset.f===curFmt);
           b.addEventListener('click',()=>setFmt(b.dataset.f)); });
  }
  document.getElementById('filter').addEventListener('input',ev=>buildTree(ev.target.value));
  if (BLOBS.n){
    const tool = document.getElementById('inkTool');
    const host = document.getElementById('catToggles');
    tool.style.display = '';
    BLOBS.categories.forEach(c => {
      const el0 = document.createElement('span');
      el0.className = 'cat' + (CAT_ON.has(c) ? ' on' : '');
      el0.textContent = c;
      el0.addEventListener('click', () => {
        CAT_ON.has(c) ? CAT_ON.delete(c) : CAT_ON.add(c);
        el0.className = 'cat' + (CAT_ON.has(c) ? ' on' : '');
        refreshStage(); updateInkCount();
      });
      host.appendChild(el0);
    });
    const so = document.getElementById('suspOnly');
    so.addEventListener('change', () => {
      suspOnly = !!so.checked; refreshStage(); updateInkCount();
    });
    updateInkCount();
  }
  document.getElementById('inspectToggle').addEventListener('click',function(){
    inspectMode=!inspectMode; this.classList.toggle('on',inspectMode);
    document.getElementById('stagewrap').style.cursor=inspectMode?'crosshair':'';
  });
  // resizer
  const bar=document.getElementById('dragbar'), side=document.querySelector('.side');
  let drag=false; bar.addEventListener('mousedown',()=>{drag=true;document.body.style.userSelect='none';});
  window.addEventListener('mouseup',()=>{drag=false;document.body.style.userSelect='';});
  window.addEventListener('mousemove',e=>{ if(!drag)return;
    const w=Math.min(window.innerWidth*0.6,Math.max(300,window.innerWidth-e.clientX));
    side.style.width=w+'px'; });
  buildTree('');
  // setView, not renderPage: the initial view is a variable now (a bilingual
  // document opens on reflow), and a hard-coded first render left curView and
  // the stage disagreeing until the first interaction.
  setView(curView);
}
DATA.__SUB__="__SUBTITLE__";
/* ---- B4: the merged ink tree -------------------------------------------- *
 * A page carries thousands of ink components and tens of MathPix regions, so
 * the REGION is the row and the blobs are what a row opens. Rendering a node
 * per blob is what made this panel impossible before the tree existed; the
 * counts come from the payload, and `kids` is only touched on a click.
 *
 * The residuals sit ABOVE the regions and are never behind a click: the tree
 * is the product, the residuals are the audit, and a straddler nobody opens is
 * a straddler nobody looks at. */
function inkArea(b){ return Math.max(0, b[2]-b[0]) * Math.max(0, b[3]-b[1]); }
function inkMedian(xs){
  if (!xs.length) return 0;
  const s = xs.slice().sort((a, b) => a - b);
  return s[Math.floor(s.length / 2)];
}

function inkRender(){
  const ink = DATA.ink;
  if (!ink) return;                       // inkdrill never ran — no panel at all
  const mount = document.getElementById('inkMount');
  if (!mount) return;
  const panel = document.createElement('div');
  panel.className = 'treewrap';
  panel.setAttribute('id', 'inkPanel');
  mount.appendChild(panel);

  const draw = () => {
    panel.innerHTML = '';
    /* The page the READER is on, resolved at draw time. Opening on the first
     * page that happens to carry ink showed a reader on page 11 the 101
     * regions of page 8, and they had to touch the selector to see the 5 that
     * belong to the page in front of them. */
    const pg = String(typeof curPage !== 'undefined' ? curPage : inkFallback);
    const t = ink[pg];
    const head = document.createElement('h4');
    head.textContent = t
      ? 'Ink  page ' + pg + '  ' + t.components + ' blobs · '
        + (t.region_list || []).length + ' regions'
      : 'Ink  (no ink merged for page ' + pg + ')';
    panel.appendChild(head);
    if (!t) return;

    const res = t.residuals || {};
    /* The COUNT comes from residual_counts, never from the rect array: a tree
     * built before rects were recorded has the ids but no rectangles, and
     * counting the rects reported "straddler 0" for a page that has one. A
     * zero meaning "unknown" is the exact failure this audit exists to catch. */
    const rc = t.residual_counts || {};
    ['orphan', 'straddler', 'tie'].forEach(k => {
      const n = (k in rc) ? rc[k] : (res[k] || []).length;
      const row = document.createElement('div');
      row.className = 'inkresidual ' + k;
      /* Zero is reported too. "orphan 0" is a measurement; a missing line is
       * indistinguishable from a class that was never computed. */
      row.textContent = k + '  ' + n;
      panel.appendChild(row);
    });

    const byRegion = {};
    (t.tables || []).forEach(tb => { byRegion[tb.region_id] = tb; });

    (t.region_list || []).forEach(r => {
      const [rid, rtype, n, s] = r;
      const row = document.createElement('div');
      row.className = 'inkregion';
      row.dataset.rid = rid;
      /* A collapsed row has to be worth reading on its own. `2x4 pt, 4x7 pt,
       * 4x7 pt` says nothing folded or unfolded; a COUNT and a SHAPE do —
       * `footnote#99 — 80 blobs, median 4×7 pt, 2 holes`. inkdrill measured
       * the holes per component, so this is a projection, not a new number. */
      let summary = rtype + '  ' + n + ' blobs';
      if (s && s.n){
        summary += ', median ' + s.median_w + '×' + s.median_h + ' px';
        if (s.holes) summary += ', ' + s.holes + ' holes';
      }
      const tb = byRegion[rid];
      if (tb) summary += ' · grid ' + tb.n_rows + '×' + tb.n_cols;
      row.textContent = (n ? '▸ ' : '  ') + summary + '   ' + rid;

      const kidbox = document.createElement('div');
      kidbox.className = 'inkkids';
      row.addEventListener('click', () => {
        if (kidbox.children.length) {          // collapse: drop the DOM again
          while (kidbox.children.length) kidbox.removeChild(kidbox.children[0]);
          return;
        }
        if (tb){
          /* `inktables` already resolved 13x4 with the column widths. Showing
           * 52 anonymous rectangles instead throws that away and makes the
           * reader rebuild the grid by eye. */
          const g = document.createElement('div');
          g.className = 'inkgrid';
          g.textContent = 'grid ' + tb.n_rows + ' rows × ' + tb.n_cols
            + ' cols' + (tb.holes != null ? '  (' + tb.holes + ' holes)' : '')
            + (tb.col_widths && tb.col_widths.length ? '\ncolumn widths px  '
                + tb.col_widths.map(w => w.toFixed(1)).join(' / ') : '')
            + (tb.row_heights && tb.row_heights.length ? '\nrow heights px    '
                + tb.row_heights.map(h => h.toFixed(1)).join(' / ') : '');
          kidbox.appendChild(g);
          return;
        }
        if (!s || !s.n) return;
        const d = document.createElement('div');
        d.className = 'inksummary';
        d.textContent = s.n + ' blobs   median ' + s.median_w + '×' + s.median_h
          + ' px   largest ' + s.max_w + '×' + s.max_h + ' px'
          + '\n' + s.holes + ' holes   ' + s.area + ' px ink';
        kidbox.appendChild(d);
      });
      panel.appendChild(row);
      panel.appendChild(kidbox);
    });
  };
  const inkFallback = +Object.keys(ink).sort((a, b) => (+a) - (+b))[0];
  /* Redraw on every page change, not only on the selector's own event:
   * clicking an element or jumping to a page moves curPage without the
   * selector firing, and the panel would keep showing the page before. */
  const _goto = gotoPage;
  gotoPage = function(pn){ _goto(pn); draw(); };
  const sel = document.getElementById('pageSel');
  if (sel) sel.addEventListener('change', draw);
  draw();
}

/* ---- the count the gate asks for --------------------------------------- *
 * Over EVERY maths element, once, at load — not over what is on screen. The
 * inspector renders lazily (a detail pane, a reflow node, a page box), so a
 * tally accumulated by `renderMath` would depend on where the reader scrolled
 * and would read as "0 refused" on a document whose every formula is refused.
 *
 * This is the page's own count with the page's own KaTeX, which is the only
 * count that answers "does this document render here". */
function katexAudit(){
  const host = document.getElementById('katexAudit');
  if(!host) return;
  const maths = EL.filter(e=>(e.type==='Formula'||e.type==='Equation')
                             && (e.latex||'').trim());
  const withAuthor = maths.filter(e=>(e.latex_original||'').trim()).length;
  /* EVERY renderable form, not one per object: an equation that carries the
   * author's reading as well has TWO things the page renders, and counting
   * only the first hides exactly the half this work is about. */
  const forms = [];
  maths.forEach(e=>{
    forms.push({id:e.id, type:e.type, tex:e.latex, display:!!e.display,
                which:'latex'});
    if((e.latex_author||'').trim())
      forms.push({id:e.id, type:e.type, tex:e.latex_author, display:!!e.display,
                  which:"author's reading"});
  });
  const prov = ' ' + maths.length + ' formula' + (maths.length===1?'':'s')
    + ', ' + withAuthor + " with the author's latex beside them, "
    + forms.length + ' rendered form' + (forms.length===1?'':'s') + ' in all.';
  if(window.__noKatex || !window.katex){
    host.hidden = false;
    host.innerHTML = '<b>KaTeX did not load</b>, so nothing here was rendered '
      + 'and nothing was refused —' + esc(prov) + ' The marks on the page say '
      + 'the renderer is absent, not that a formula is wrong.';
    return;
  }
  const bad = [];
  forms.forEach(f=>{
    try{ window.katex.renderToString(f.tex, {displayMode:f.display,
                                             throwOnError:true, strict:false}); }
    catch(err){ bad.push({id:f.id, why:katexWhy(err && err.message),
                          tex:f.tex, type:f.type, which:f.which}); }
  });
  window.__katexRefused = bad;        // the hook a test or drillui reads
  if(!bad.length){
    /* NOTHING TO WARN ABOUT TAKES NO BAND OF THE PAGE (owner, 2026-10-29:
     * "2 warnings are spending valuable area of my screen"). The sentence
     * stays in the DOM — drillui and the gate read it, and so does anyone
     * who asks the element — but a page where every formula renders says so
     * by rendering, not by a banner above the document. */
    host.innerHTML = '<b>KaTeX 0.16.9 renders every formula in this document.</b>'
      + esc(prov);
    host.hidden = true;
    return;
  }
  const items = bad.map(b=>'<li><code>'+esc(b.id)+'</code> '+esc(b.type)+' ('
    + esc(b.which)+') — '+esc(b.why)
    + '<br><code>'+esc(b.tex.slice(0,300))+'</code></li>').join('');
  host.hidden = false;
  host.innerHTML = '<details open><summary>KaTeX 0.16.9 refused '+bad.length
    + ' of '+forms.length+' rendered form'+(forms.length===1?'':'s')
    + ' — each one listed, none hidden</summary>'
    + '<ol>'+items+'</ol></details>'
    + '<div style="margin-top:.4rem">Each is MARKED where it appears, not shown '
    + 'as error text.' + esc(prov) + '</div>';
}

init();
inkRender();
katexAudit();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_from_paths(
    model_path: str,
    *,
    out: Optional[str] = None,
    tiddlers: Optional[str] = None,
    pages_dir: Optional[str] = None,
    image_base: Optional[str] = None,
    embed: bool = False,
    embed_dpi: int = 120,
    src_dpi: int = 600,
    title: Optional[str] = None,
    katex_dir: Optional[str] = None,
    page_filter: Optional[set] = None,
    ink_tree: Optional[dict] = None,
    ink_tables: Optional[dict] = None,
    markdown: Optional[dict] = None,
    model: Optional[dict] = None,
    collected: Optional[tuple] = None,
) -> tuple[str, int, int, str, int]:
    """Reusable core behind the CLI and `pdfdrill inspect`: load the model,
    resolve the image source, and return (html, n_pages, n_elements, mode,
    n_pages_carrying_an_image).
    When `out` is given the html is also written there. No image source and no
    sibling viewer/pages → falls back to `embed` with missing PNGs (boxes-only,
    the tree/inspector still work), so it never hard-fails on a headless model."""
    # `model` / `collected` (collect_elements(..., with_blobs=True) of that model): given by a caller that builds
    # several page ranges of one model, so the whole model is read and walked once, not once per range (a
    # 431-page volume in 22 ranges: 21 minutes, two thirds of it the same walk repeated)
    if model is None:
        model = load_json(model_path)
    if collected is None:
        collected = collect_elements(model, build_stream_index(model), with_blobs=True)
    all_elements, pages_meta = collected[0], collected[1]
    if page_filter is not None:                       # --pages: restrict pages_meta
        pages_meta = [p for p in pages_meta if p.get("page") in page_filter]

    if image_base:
        mode = "image-base"
    elif embed:
        mode = "embed"
    elif pages_dir:
        mode = "pages-dir"
    else:
        guess = os.path.join(os.path.dirname(model_path), "viewer", "pages")
        if os.path.isdir(guess):
            pages_dir, mode = guess, "pages-dir"
        else:
            pages_dir, mode = guess, "embed"   # boxes-only if the folder is absent

    if mode in ("embed", "pages-dir") and not pages_dir:
        pages_dir = os.path.join(os.path.dirname(model_path), "viewer", "pages")

    pages = prepare_pages(
        pages_meta, mode=mode, pages_dir=pages_dir, image_base=image_base,
        embed_dpi=embed_dpi, src_dpi=src_dpi,
    )

    katex_inline = vendor_katex(katex_dir) if katex_dir else None

    ttl = title or model["meta"].get("bibkey", "docinspect")
    html_doc = build_inspector_html(model, pages=pages, title=ttl, image_mode=mode,
                                    katex_inline=katex_inline, page_filter=page_filter,
                                    ink_tree=ink_tree, ink_tables=ink_tables,
                                    markdown=markdown, collected=collected)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(html_doc)
    # ONE POPULATION, COUNTED ONCE.
    #
    # The two branches counted two different things, and an auditing session
    # (finding J) caught the gap: the unfiltered branch counted the MODEL's
    # objects minus the Pages, which still includes the Document; the page's own
    # `DATA.elements` is `collect_elements`, which drops Document and Citation
    # and KEEPS the Page containers. Measured on hilbert1902: the headline said
    # "133 elements" (143 objects − 10 Pages) over a payload holding 142
    # records — neither of them the 132 things a reader finds in the tree.
    #
    # A count printed next to a file must be a count OF that file. So both
    # branches now count the same list the payload is built from, minus the Page
    # containers, which are the tree's furniture and not elements in it.
    def _n_elements(els) -> int:
        return sum(1 for e in els if e.get("type") != "Page")

    if page_filter is not None:
        n_el = _n_elements(e for e in all_elements
                           if e.get("page") in page_filter)
    else:
        n_el = _n_elements(all_elements)
    # HOW MANY PAGES ACTUALLY CARRY AN IMAGE. `prepare_pages` substitutes an
    # empty src for every page whose PNG it cannot open, so a build with 40 of
    # 319 pages rendered is indistinguishable from a complete one unless
    # someone counts — and until 2026-10-22 nobody did: the caller's note fired
    # only when the pages folder was missing altogether.
    n_img = sum(1 for v in pages.values() if v.get("src"))
    return html_doc, len(pages), n_el, mode, n_img


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Build a DevTools-style docmodel inspector HTML.")
    ap.add_argument("model", help="path to model.docmodel.json")
    ap.add_argument("--tiddlers", help="optional tiddlers json (rendered content)")
    ap.add_argument("--pages-dir", help="folder of 600-DPI page images p{N}.png")
    ap.add_argument("--image-base", help="mathpix_server.py origin, e.g. http://localhost:8000")
    ap.add_argument("--embed", action="store_true", help="inline downscaled page images (self-contained)")
    ap.add_argument("--embed-dpi", type=int, default=120, help="target DPI for inlined pages (default 120)")
    ap.add_argument("--src-dpi", type=int, default=600, help="DPI the page PNGs were rendered at (default 600)")
    ap.add_argument("-o", "--out", help="output html path")
    ap.add_argument("--title", help="title (defaults to bibkey)")
    ap.add_argument("--vendor-katex", metavar="DIR",
                    help="a KaTeX dist folder (katex.min.js/.css + fonts/) to inline "
                         "for fully offline math; default uses the cdnjs CDN")
    args = ap.parse_args(argv)

    # keep the CLI's original "no image source" hard error (build_from_paths is
    # lenient — it falls back to boxes-only — but the CLI historically refused).
    if not (args.image_base or args.embed or args.pages_dir):
        guess = os.path.join(os.path.dirname(args.model), "viewer", "pages")
        if not os.path.isdir(guess):
            print("No image source: pass --pages-dir, --image-base, or --embed.",
                  file=sys.stderr)
            return 2

    out = args.out or (os.path.splitext(args.model)[0] + ".inspect.html")
    doc, n_pages, n_el, mode, n_img = build_from_paths(
        args.model, out=out, tiddlers=args.tiddlers, pages_dir=args.pages_dir,
        image_base=args.image_base, embed=args.embed, embed_dpi=args.embed_dpi,
        src_dpi=args.src_dpi, title=args.title, katex_dir=args.vendor_katex)
    print(f"Wrote {out} ({len(doc)//1024} KB) — {n_el} elements, "
          f"{n_img} of {n_pages} pages with an image, image mode: {mode}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
