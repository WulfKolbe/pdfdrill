"""
The pdfminer leg of the three-source merge — the RICH one.

MathPix gives clean LaTeX + a coarse paragraph box but FLATTENS every local
formatting decision: a bold key term, an italic definiendum, a small-font
footnote, a superscript, a colour change — all become one plain string. The
born-digital text layer, read through pdfminer.six's `LTChar`, still carries all
of it: per-glyph `fontname`, `size`, the CTM `matrix` (exact position/scale), and
the graphics-state colour. This module recovers that signal as **style runs**
and the **font/size changes** MathPix loses, in the MathPix top-left coordinate
convention so it fuses onto the same objects.

Layers:
  * `font_style(name)`         — subset-prefix-stripped {family,bold,italic,mono}
  * `char_records(pdf, pages)` — per-glyph {text,font,size,color,bbox,style} (needs
                                 pdfminer.six; degrades to [] when absent)
  * `font_runs(chars)`         — group adjacent same-style glyphs into runs (+region)
  * `dominant_style(chars)`    — the body font/size (most glyphs)
  * `emphasis_spans(runs,body)`— runs deviating from the body font (the local
                                 formatting MathPix drops), each tagged by kind

Pure functions have no pdfminer dependency; only `char_records` imports it lazily.
"""
from __future__ import annotations

import re

# ── font-name classification ────────────────────────────────────────────────
_SUBSET = re.compile(r"^[A-Z]{6}\+")          # "ABCDEF+" random subset tag
_BOLD_RE = re.compile(r"bold|black|heavy|semibold|cmbx|-bd\b|-bx\b", re.I)
_ITALIC_RE = re.compile(r"italic|oblique|slant|cmti|-it\b", re.I)
_MONO_RE = re.compile(r"mono|courier|typewriter|consol|cmtt|-tt\b", re.I)


def font_style(name: str) -> dict:
    """Classify a font NAME into {family, bold, italic, mono} — subset prefix
    stripped, robust to both TeX (CMBX10/CMTI10/CMTT10) and real-world
    (Arial-BoldMT, NimbusRomNo9L-RegularItalic) conventions."""
    low = _SUBSET.sub("", name or "").lower()
    fam = re.sub(r"\d+$", "", re.sub(r"[-\s].*$", "", low))   # family up to '-'/size
    return {"family": fam,
            "bold": bool(_BOLD_RE.search(low)),
            "italic": bool(_ITALIC_RE.search(low)),
            "mono": bool(_MONO_RE.search(low))}


# ── pdfminer extraction (lazy) ──────────────────────────────────────────────
def available() -> bool:
    try:
        import pdfdrill_pdfminer  # noqa: F401
        return True
    except Exception:
        return False


def _page_range(spec, n_pages):
    """'N' / 'N-M' / 'all' / None → a 0-based set of page indices (None = all)."""
    if not spec or str(spec).lower() == "all":
        return None
    out = set()
    for part in str(spec).split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.update(range(int(a) - 1, int(b)))
        elif part:
            out.add(int(part) - 1)
    return out


def _color_str(gs) -> str:
    """A stable colour string from a glyph's graphics state (fill colour)."""
    for attr in ("ncolor", "scolor"):
        c = getattr(gs, attr, None)
        if c is None:
            continue
        if isinstance(c, (int, float)):
            return f"g{round(float(c), 3)}"
        try:
            return "rgb" + ",".join(str(round(float(v), 3)) for v in c)
        except TypeError:
            return str(c)
    return "black"


def char_records(pdf_path: str, pages=None) -> list[dict]:
    """Per-glyph records in MathPix top-left convention (top = page_h − y1):
    {page, text, font, size, color, x0, top, x1, bottom, family, bold, italic,
    mono}. Returns [] if pdfminer.six is absent. Whitespace glyphs are kept
    (they carry spacing) but empty glyphs are skipped."""
    if not available():
        return []
    from pdfdrill_pdfminer.high_level import extract_pages
    from pdfdrill_pdfminer.layout import LTChar, LTTextContainer, LTTextLine

    want = _page_range(pages, None)          # 0-based indices to keep, or None=all
    recs: list[dict] = []

    def walk_line(line, page_no, page_h):
        for ch in line:
            if not isinstance(ch, LTChar):
                continue
            t = ch.get_text()
            if t == "":
                continue
            size = round(float(getattr(ch, "size", 0.0)), 2)
            font = getattr(ch, "fontname", "") or ""
            st = font_style(font)
            recs.append({
                "page": page_no, "text": t, "font": font, "size": size,
                "color": _color_str(getattr(ch, "graphicstate", None)),
                "x0": round(ch.x0, 2), "x1": round(ch.x1, 2),
                "top": round(page_h - ch.y1, 2), "bottom": round(page_h - ch.y0, 2),
                **st,
            })

    def walk(obj, page_no, page_h):
        if isinstance(obj, LTTextLine):
            walk_line(obj, page_no, page_h)
        elif isinstance(obj, LTTextContainer):
            for child in obj:
                walk(child, page_no, page_h)

    for idx, layout in enumerate(extract_pages(pdf_path)):
        if want is not None and idx not in want:
            continue
        page_h = layout.height
        for element in layout:
            walk(element, idx + 1, page_h)
    return recs


# pdfminer RETAINS roughly 7 MB per page behind `extract_pages` — measured
# 50 pages 384 MB, 150 -> 1129, 300 -> 2162, 491 -> 3316, i.e. linear in pages
# PROCESSED, not in pages live. On the 6216-page manual in a real library that
# projects to ~43 GB, which is what a batch rebuild was seen holding.
#
# Reopening the document every N pages drops those caches. Same 491 pages:
# 3316 MB -> 796 MB, and now bounded by the chunk rather than the book.
_PAGE_CHUNK = 100


def _iter_layouts_chunked(extract_pages, pdf_path: str, chunk: int = _PAGE_CHUNK):
    """Yield (absolute 0-based page index, layout), reopening every `chunk` pages.

    The absolute index matters: `extract_pages(page_numbers=…)` restarts its own
    enumeration at 0 for each call, so numbering pages from the chunk-local
    index would label page 101 as page 1 — and every downstream region, line id
    and page reference would point at the wrong page.
    """
    import gc
    start = 0
    while True:
        got = 0
        for local, layout in enumerate(
                extract_pages(pdf_path, page_numbers=range(start, start + chunk))):
            got += 1
            yield start + local, layout
        gc.collect()                      # release this chunk's document caches
        if got < chunk:
            return
        start += chunk


def iter_page_records(pdf_path: str):
    """Yield (page_no, page_w, page_h, [glyph records]) ONE PAGE AT A TIME.

    `char_records` returns every glyph of the document in one list: 1.3M glyphs
    of a 491-page book measured at 2.2 GB (~1.7 KB each), and the callers then
    copy them again. On the multi-thousand-page manuals in a real library that
    reaches tens of GB.

    `extract_pages` is already a generator, so nothing forced the whole document
    into memory except collecting it. Yielding per page lets the caller convert
    and release each one; peak becomes a single page.
    """
    if not available():
        return
    import gc
    from pdfdrill_pdfminer.high_level import extract_pages
    from pdfdrill_pdfminer.layout import (LTChar, LTFigure, LTImage, LTTextContainer,
                                  LTTextLine)

    def _turn_of(matrix) -> int:
        """+90, -90 or 0, from a glyph's text matrix (a, b, c, d, e, f)."""
        try:
            b = float(matrix[1])
        except (TypeError, IndexError, ValueError):
            return 0
        return 90 if b > 0 else (-90 if b < 0 else 0)

    for idx, layout in _iter_layouts_chunked(extract_pages, pdf_path):
        page_h = layout.height
        recs: list[dict] = []

        def walk_line(line):
            for ch in line:
                if not isinstance(ch, LTChar):
                    continue
                t = ch.get_text()
                if t == "":
                    continue
                font = getattr(ch, "fontname", "") or ""
                recs.append({
                    "page": idx + 1, "text": t, "font": font,
                    "size": round(float(getattr(ch, "size", 0.0)), 2),
                    "color": _color_str(getattr(ch, "graphicstate", None)),
                    "x0": round(ch.x0, 2), "x1": round(ch.x1, 2),
                    "top": round(page_h - ch.y1, 2),
                    "bottom": round(page_h - ch.y0, 2),
                    # A TURNED GLYPH IS NOT ON THE LINE THAT SHARES ITS y.
                    # pdfminer states it per glyph, from the text matrix, and
                    # this seam dropped it -- so the arXiv side stamp of
                    # arxiv.2209.02970 was clustered into 31 body lines.
                    # `chars_to_lines._turned_lines` is what needs it.
                    "upright": bool(getattr(ch, "upright", True)),
                    # WHICH WAY it is turned, because that is the reading
                    # order: a 90-degree turn advances up the page (toward
                    # smaller `top`), a -90 one advances down. Ordering a
                    # turned run the wrong way reads it backwards --
                    # '3202 raM 03 ]LC.sc[ 3v07920.9022:viXra' -- which is
                    # exactly what happened before this was carried.
                    "turn": _turn_of(getattr(ch, "matrix", None)),
                    **font_style(font),
                })

        def walk(obj):
            # A GLYPH INSIDE A FIGURE IS STILL TEXT THE DOCUMENT CONTAINS.
            #
            # This descended only into LTTextContainer, and LTFigure is NOT one
            # — so every glyph drawn inside a figure was never visited. An
            # included vector figure (`\includegraphics` of a PDF) becomes an
            # LTFigure, and its axis labels, diagram labels and captions-in-art
            # live there.
            #
            # MEASURED on page 1 of arxiv.2209.02970 (2026-11-10, owner's
            # report): 216 glyphs skipped — 203 BCDEEE+MicrosoftYaHei and 13
            # BCDFEE+MicrosoftYaHei — including ALL 11 Chinese characters on
            # that page (二郎神 闻仲 燃灯 太乙 余元) and the labels
            # "Fengshenbang Model" and "Erlangshen". pdfplumber's pdfminer, which
            # flattens figures, yields 3,438 chars for that page; this route
            # yielded 3,222. pdftotext finds them too. Page 10 of the same
            # document lost 184 of 316 latin characters the same way.
            #
            # It was SILENT because the glyphs never reached `_resolve_glyph`:
            # nothing counted them as dropped, so not even the unmapped-glyph
            # note at the end of `model` could mention them.
            #
            # An LTChar can sit DIRECTLY in an LTFigure, with no line container
            # around it, so that case is handled first — descending alone would
            # walk past it.
            if isinstance(obj, LTChar):
                walk_line([obj])
            elif isinstance(obj, LTTextLine):
                walk_line(obj)
            elif isinstance(obj, LTImage):
                # A RASTER THE PAGE PAINTS IS CONTENT, and this route reported
                # none of it: `arxiv.2209.02970.lines.json` holds 1,555 `text`
                # records, 1 `math`, and no image record on any of its 21
                # pages, while the page paints 3 images on p1 and a
                # 454 x 114 pt raster on p9. The owner reported it as "images
                # not separated". The box is carried, never the pixels --
                # `region` is what a crop needs.
                #
                # `kind` keeps the 4-tuple this function has always yielded, so
                # no caller breaks on an arity change; a consumer that wants
                # glyphs filters on it.
                recs.append({
                    "page": idx + 1, "kind": "image",
                    "name": str(getattr(obj, "name", "") or ""),
                    "x0": round(obj.x0, 2), "x1": round(obj.x1, 2),
                    "top": round(page_h - obj.y1, 2),
                    "bottom": round(page_h - obj.y0, 2),
                })
            elif isinstance(obj, (LTTextContainer, LTFigure)):
                for child in obj:
                    walk(child)

        for element in layout:
            walk(element)
        yield idx + 1, layout.width, page_h, recs


# ── run grouping + emphasis ─────────────────────────────────────────────────
_STYLE_KEYS = ("page", "font", "size", "bold", "italic", "mono", "color")


def _key(c) -> tuple:
    return tuple(c.get(k) for k in _STYLE_KEYS)


def _same_line(a, b, tol: float = 3.0) -> bool:
    return a["page"] == b["page"] and abs(a["top"] - b["top"]) <= tol


def font_runs(chars: list[dict]) -> list[dict]:
    """Group consecutive same-style glyphs (same font/size/bold/italic/color, on
    the same visual line) into runs. Each run carries the joined text and a
    union `region` in MathPix convention — so a bold key term inside body text
    surfaces as its OWN run (the local formatting MathPix flattens)."""
    runs: list[dict] = []
    cur: list[dict] = []

    def flush():
        if not cur:
            return
        # born-digital PDFs often render inter-word spacing as glyph POSITIONING,
        # not a space glyph — reinsert a space where the x-gap exceeds ~0.25em so
        # the run text is readable ("Formal Concepts", not "FormalConcepts").
        parts = [cur[0]["text"]]
        for prev, c in zip(cur, cur[1:]):
            gap = c["x0"] - prev["x1"]
            if not c["text"].isspace() and not prev["text"].isspace() \
                    and gap > 0.25 * (c.get("size") or 10):
                parts.append(" ")
            parts.append(c["text"])
        text = "".join(parts)
        x0 = min(c["x0"] for c in cur); x1 = max(c["x1"] for c in cur)
        top = min(c["top"] for c in cur); bot = max(c["bottom"] for c in cur)
        f = cur[0]
        runs.append({
            "page": f["page"], "text": text, "font": f["font"], "size": f["size"],
            "bold": f["bold"], "italic": f["italic"], "mono": f["mono"],
            "color": f["color"],
            "region": {"top_left_x": round(x0, 2), "top_left_y": round(top, 2),
                       "width": round(x1 - x0, 2), "height": round(bot - top, 2)},
        })

    for c in chars:
        if cur and (_key(c) != _key(cur[-1]) or not _same_line(c, cur[-1])):
            flush(); cur = []
        cur.append(c)
    flush()
    return runs


def dominant_style(chars: list[dict]) -> dict:
    """The body font: the (font, size) carrying the most glyphs."""
    from collections import Counter
    tally = Counter((c.get("font"), c.get("size")) for c in chars
                    if (c.get("text") or "").strip())
    if not tally:
        return {"font": None, "size": None}
    (font, size), _ = tally.most_common(1)[0]
    return {"font": font, "size": size}


def page_dims(pdf_path: str, pages=None) -> dict:
    """{page_no (1-based): (width_pt, height_pt)} for the PDF's pages — the
    denominators that normalise pdfminer regions to page fractions. {} if
    pdfminer.six is absent."""
    if not available():
        return {}
    from pdfdrill_pdfminer.high_level import extract_pages
    want = _page_range(pages, None)
    out: dict[int, tuple] = {}
    for idx, layout in enumerate(extract_pages(pdf_path)):
        if want is not None and idx not in want:
            continue
        out[idx + 1] = (round(layout.width, 2), round(layout.height, 2))
    return out


def _overlap(a, b) -> float:
    """Intersection area of two (x0,y0,x1,y1) fraction boxes (0 if disjoint)."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    return ix * iy


def fuse_emphasis(paragraphs: list[dict], runs: list[dict]) -> dict:
    """Assign each emphasis run to the same-page paragraph it overlaps MOST (all
    boxes in page fractions). A run overlapping no paragraph is left unassigned
    (it stays page-level only). Returns {paragraph_id: [run, ...]} preserving the
    runs' input (reading) order.

    `paragraphs`: [{id, page, frac:(x0,y0,x1,y1)}]; `runs`: [{page, frac, ...}].
    """
    out: dict[str, list[dict]] = {}
    by_page: dict[int, list[dict]] = {}
    for p in paragraphs:
        if p.get("frac"):
            by_page.setdefault(int(p["page"]), []).append(p)
    for r in runs:
        if not r.get("frac"):
            continue
        best, best_ov = None, 0.0
        for p in by_page.get(int(r["page"]), ()):
            ov = _overlap(r["frac"], p["frac"])
            if ov > best_ov:
                best_ov, best = ov, p
        if best is not None and best_ov > 0:
            out.setdefault(best["id"], []).append(r)
    return out


def attach_page_emphasis(doc, spans: list[dict]) -> int:
    """Attach the classified emphasis runs to each model `Page` (matched by
    `page_number`) as `props['font_emphasis']` — the headings / key-terms /
    footnotes MathPix flattened, now queryable per page. Keyed on page number
    only (no coordinate-system mix), idempotent. Returns #pages enriched."""
    by_page: dict[int, list[dict]] = {}
    for s in spans:
        rec = {k: s[k] for k in ("text", "kind", "font", "size", "region")
               if k in s}
        by_page.setdefault(int(s["page"]), []).append(rec)
    n = 0
    for o in doc.objects_of_type("Page"):
        pn = o.props.get("page_number") or o.props.get("page")
        if pn is None:
            continue
        got = by_page.get(int(pn))
        if got:
            o.props["font_emphasis"] = got
            n += 1
    return n


_DEFAULT_COLORS = {"black", "g0.0", "g0", "rgb0.0,0.0,0.0", "rgb0,0,0", ""}


def dominant_color(chars: list[dict]) -> str:
    """The body text colour — the colour of the most glyphs (usually black)."""
    from collections import Counter
    tally = Counter(c.get("color") or "black" for c in chars
                    if (c.get("text") or "").strip())
    return tally.most_common(1)[0][0] if tally else "black"


def emphasis_spans(runs: list[dict], body: dict, body_color: str | None = None) -> list[dict]:
    """Runs whose style DEVIATES from the body — the local formatting MathPix
    drops. Tagged `kind`: bold / italic / mono / smaller / larger / colored (or
    combined, e.g. 'bold+larger'). A colour that differs from the body colour and
    isn't a default black independently flags a run ('colored' — a red term, a
    link). Whitespace-only runs are ignored."""
    bsize = body.get("size")
    out: list[dict] = []
    for r in runs:
        if not (r.get("text") or "").strip():
            continue
        tags = []
        if r.get("bold"):
            tags.append("bold")
        if r.get("italic"):
            tags.append("italic")
        if r.get("mono"):
            tags.append("mono")
        if bsize and r.get("size"):
            if r["size"] > bsize + 0.5:
                tags.append("larger")
            elif r["size"] < bsize - 0.5:
                tags.append("smaller")
        col = r.get("color")
        if body_color and col and col != body_color \
                and col not in _DEFAULT_COLORS:
            tags.append("colored")
        if tags:
            out.append({**r, "kind": "+".join(tags)})
    return out


# ── heading cross-check (three-source structure agreement) ──────────────────
def _norm_heading(text: str) -> str:
    """Letters-only lowercase — so '2 Formal Concepts' == 'Formal Concepts' and a
    numbered/lettered caption matches its visual heading."""
    return re.sub(r"[^a-zà-ÿ]", "", (text or "").lower())


def heading_crosscheck(sections: list[dict], heading_runs: list[dict]) -> dict:
    """Cross-check pdfminer bold+larger runs (visual headings) against the model's
    Sections (MathPix/LaTeX structure). Returns:
      * confirmed — {section_id, text, font, size, region, page} where a Section's
        caption matches a visual heading (three-source agreement)
      * missed    — visual heading runs with NO matching Section (repair
        candidates: a heading MathPix flattened, e.g. 'A. Dataset Split Details')
    Matching is letters-only, so a numbered caption matches its heading.
    """
    sec_norm = []
    for s in sections:
        n = _norm_heading(s.get("caption") or s.get("title") or "")
        if n:
            sec_norm.append((n, s))
    confirmed, missed = [], []
    used = set()
    for r in heading_runs:
        rn = _norm_heading(r.get("text") or "")
        if not rn:
            continue
        hit = None
        for n, s in sec_norm:
            if s["id"] in used:
                continue
            if n == rn or (len(rn) >= 4 and (rn in n or n in rn)):
                hit = s
                break
        if hit is not None:
            used.add(hit["id"])
            confirmed.append({"section_id": hit["id"], "text": r.get("text"),
                              "font": r.get("font"), "size": r.get("size"),
                              "region": r.get("region"), "page": r.get("page")})
        else:
            missed.append(r)
    return {"confirmed": confirmed, "missed": missed}
