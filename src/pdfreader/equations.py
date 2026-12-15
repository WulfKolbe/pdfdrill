"""equations - equation entries for the evidence apparatus.

pdfdrill builds an evidence table per document, one row per equation:

    Identifier | Page | Conf. | LaTeX source | Rendered | Image

`Rendered` is the LaTeX compiled; `Image` is the crop from the original PDF.
inkdrill compares the two as INK, and every deviation becomes a residual the
user acts on. That comparison is only as good as the row it is given, so
this module's job is to produce rows that are honest about what they are:

    IDENTIFIER   stable across runs. Content-addressed like the docpack
                 anchors, not sequential, so re-reading a document does not
                 renumber everything and turn a diff into noise. The
                 human-readable `EQnnnn` is kept alongside for the table.

    CONFIDENCE   the fraction of the equation's maths that PROJECTED. An
                 equation with a deferred span is not wrong, it is partly
                 unread, and the number says which. The evidence table's
                 first row shows 0.672 against 1.000 elsewhere; that is
                 exactly this quantity and it points at the `cases`
                 construct 695 measured and did not reconstruct.

    REGION       in the same 250-dpi pixel space as lines.json and the crop
                 URLs, so the Image column needs no rescaling.

    KIND         "display" or "inline". They are scored differently: a
                 display equation is a whole line and its crop is
                 unambiguous, while an inline one shares its line with prose
                 and the crop carries neighbours.

CONTRACT
    equations(pages, bibkey) -> list[Equation]
    Equation.latex           None when nothing projected -- the row still
                             exists, because an equation that produced no
                             LaTeX is the most important row in the table.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from pdfreader import build_identity
from pdfreader import docmodel_six as docmodel
from pdfreader import project_mmd as mmd
from pdfreader import texmap


@dataclass
class Equation:
    ident: str                      # content-addressed
    label: str                      # EQnnnn, for the table
    page: int
    kind: str                       # "display" | "inline"
    latex: str | None
    confidence: float
    region: dict                    # pixels, 250 dpi, y down
    spans: int
    projected: int
    #: 893 — the same box measured from the glyphs' real OUTLINES rather than
    #: pdfminer's font boxes, or None when nothing on the row could be
    #: measured. ADDITIVE: `region` is the identity and stays pdfminer's.
    region_ink: dict | None = None
    structural_ok: "bool | None" = True
    line_id: str = ""
    deferred: list = field(default_factory=list)
    number_region: dict | None = None     # the right-margin (n), when present
    number: str = ""                      # its text, e.g. "(1.1)"

    def as_row(self) -> dict:
        """The evidence table's row."""
        return {
            "identifier": self.label,
            "ident": self.ident,
            "page": self.page,
            "kind": self.kind,
            "confidence": round(self.confidence, 3),
            "structural_ok": self.structural_ok,
            "latex": self.latex,
            "region": self.region,
            "region_ink": self.region_ink,
            "spans": self.spans,
            "projected": self.projected,
            "deferred": self.deferred,
            # 865 — THE REGION IS THE EQUATION; THE NUMBER IS ITS OWN BOX.
            # inkdrill measured the defect from the ink: 37 of 200 display
            # regions (18%) carried a blank run up to 1,946 px wide, which is
            # the right-margin equation number sitting inside the same
            # rectangle as the body. `sigma26-075 EQ0003` is
            # `\phi_{xy} = \sin\phi.` with `(1.1)` nearly two thousand
            # pixels away, under one region — so the rectangle said "column
            # width" where the LaTeX said "equation", and a crop of it shows
            # the number the LaTeX does not contain.
            "number_region": self.number_region,
            "number": self.number,
        }


def _ident(bibkey: str, page: int, region: dict, latex: str | None) -> str:
    blob = f"{bibkey}|{page}|{region['top_left_x']},{region['top_left_y']}," \
           f"{region['width']},{region['height']}|{latex or ''}"
    return "eq_" + hashlib.blake2b(blob.encode("utf-8"),
                                   digest_size=6).hexdigest()


def equations(pages: list, bibkey: str = "pdfdrill",
              px_per_pt: float = docmodel.PX_PER_PT) -> list[Equation]:
    """Every equation in the document, display and inline."""
    out: list[Equation] = []
    for page in pages:
        left = mmd._left_margin(page)
        run: list = []

        def flush_display():
            if run:
                out.append(_build_multi(page, run, bibkey, px_per_pt))
                run.clear()

        for line in page.lines:
            maths = [sp for sp in line.spans if sp.kind == "math"]
            if not maths:
                flush_display()
                continue
            if mmd.is_display(line, left):
                # CONSECUTIVE display lines are ONE equation. A `cases`
                # construct reaches the page as a fence line, a left-hand
                # side and one line per branch; scored separately each came
                # out at 1.000 while the construct as a whole was not
                # reconstructed at all. The reference evidence table shows
                # that same equation at 0.672, as one row.
                if run and _far_below(run[-1][0], line):
                    flush_display()
                run.append((line, maths))
            else:
                flush_display()
                for sp in maths:
                    out.append(_build(page, line, [sp], "inline", bibkey,
                                      px_per_pt))
        flush_display()
    for i, eq in enumerate(out, 1):
        eq.label = f"EQ{i:04d}"
    return out


def _far_below(prev, line) -> bool:
    """Is this display line a new equation rather than the next line of one?"""
    size = max((g.size for g in line.glyphs), default=10.0)
    return (prev.rect[1] - line.rect[3]) > 1.2 * size


def _build_multi(page, run, bibkey, px_per_pt) -> Equation:
    lines = [ln for ln, _ in run]
    spans = [sp for _, ms in run for sp in ms]
    # 890 — the spans GROUPED BY LINE, so `_build` can break the rows. One
    # entry per source line, in reading order; `_build` falls back to the flat
    # join when there is only one.
    rows = [list(ms) for _, ms in run]
    eq = _build(page, lines[0], spans, "display", bibkey, px_per_pt, rows=rows)
    # THE LINE RECT IS NOT THE EQUATION'S RECT. `_build` derives an inline
    # row's region from its math SPANS, which already exclude a right-margin
    # label; this path recomputed it from whole LINES, so every display row
    # inherited whatever else sat on those lines — in practice the equation
    # NUMBER, which `absorb_equation_numbers` has deliberately joined to the
    # display by this point. The reader already knows which glyphs those are
    # (`mmd.equation_number`, three conditions: parenthesised, ending at the
    # column's right margin, behind a wide gap), so the box can be split here
    # rather than inferred downstream from a gap in the ink.
    tag_ids, tag_rects = set(), []
    for ln in lines:
        tag = mmd.equation_number(ln, *mmd.number_column(page, ln)[::-1])
        if tag:
            tag_ids |= set(map(id, tag))
            tag_rects.append((min(g.rect[0] for g in tag),
                              min(g.rect[1] for g in tag),
                              max(g.rect[2] for g in tag),
                              max(g.rect[3] for g in tag)))
    body = [g for ln in lines for g in ln.glyphs
            if g.text.strip() and id(g) not in tag_ids]
    if body:
        rect = (min(g.rect[0] for g in body), min(g.rect[1] for g in body),
                max(g.rect[2] for g in body), max(g.rect[3] for g in body))
    else:
        # Nothing but a number: keep the old behaviour rather than emit an
        # empty box. A row with no body is a row worth seeing, not hiding.
        rect = (min(ln.rect[0] for ln in lines), min(ln.rect[1] for ln in lines),
                max(ln.rect[2] for ln in lines), max(ln.rect[3] for ln in lines))
    eq.region = docmodel._px_region(rect, page, px_per_pt)
    if tag_rects:
        nr = (min(r[0] for r in tag_rects), min(r[1] for r in tag_rects),
              max(r[2] for r in tag_rects), max(r[3] for r in tag_rects))
        eq.number_region = docmodel._px_region(nr, page, px_per_pt)
        eq.number = "".join(
            g.text for ln in lines
            for g in sorted((x for x in ln.glyphs if id(x) in tag_ids),
                            key=lambda x: x.rect[0])).strip()
    eq.ident = _ident(bibkey, page.page, eq.region, eq.latex)
    eq.line_id = ",".join(ln.id for ln in lines)
    return eq


# Delimiters that OPEN something. A construct carrying one with nothing to
# close it was not reconstructed, however well its pieces projected.
_UNBALANCED = ("\\Biggl", "\\Bigl", "\\biggl", "\\bigl", "\\left")


def _structural_penalty(latex: str | None) -> float:
    """How much of the STRUCTURE is missing, 0.0 to 1.0.

    Span projection alone says 1.000 for four fragments of a torn `cases`.
    An opener with no closer is the plainest evidence that the pieces were
    never assembled, and it is the case 695 measured and could not fix.
    """
    if not latex:
        return 0.0
    opens = sum(latex.count(c) for c in _UNBALANCED)
    closes = (latex.count("\\Biggr") + latex.count("\\Bigr")
              + latex.count("\\biggr") + latex.count("\\bigr")
              + latex.count("\\right"))
    if opens <= closes:
        return 0.0
    return min(1.0, (opens - closes) / max(opens, 1))


def _build(page, line, spans, kind, bibkey, px_per_pt,
           rows: "list | None" = None) -> Equation:
    parts, projected, deferred = [], 0, []
    for sp in spans:
        tex = docmodel.span_latex(sp)
        if tex is None:
            deferred.append({"span": sp.id,
                             "reason": docmodel.span_reason(sp)})
        else:
            projected += 1
            parts.append(tex)
    # 890 — THE ROWS OF A MULTI-LINE DISPLAY MUST ACTUALLY BREAK.
    #
    # `rows` is the spans grouped by their source LINE. Flattening them into
    # one sequence lost the row boundary: wzlxjtu-030 p1 sets `dA + A \wedge
    # \star A = 0` and `D\overline{A} + \overline{A} \wedge \star\overline{A}
    # = 0` as two separate lines (26 and 27, one baseline each, both display),
    # and `equations.json` ran them together while `page.md` — which groups
    # by baseline and emits `\begin{aligned}` — got them right. One reader,
    # the row logic in one of its two outputs, found by psred comparing our
    # own two projections of the same region rather than ours against
    # MathPix's.
    #
    # `project_mmd.to_markdown` does this at 1954 (732, wzlxjtu-009's
    # three-row display: "The content was never the problem; the row
    # structure was discarded at the last step before printing"). Same
    # treatment, same environment, in the artefact the corpus is addressed by.
    row_tex: "list | None" = None
    if rows and len(rows) > 1:
        row_tex = []
        for row in rows:
            got = [t for t in (docmodel.span_latex(sp) for sp in row)
                   if t is not None]
            if got:
                row_tex.append(" ".join(got))
    rect = (min(sp.rect[0] for sp in spans), min(sp.rect[1] for sp in spans),
            max(sp.rect[2] for sp in spans), max(sp.rect[3] for sp in spans))
    region = docmodel._px_region(rect, page, px_per_pt)
    # 893 — THE SAME REGION MEASURED FROM INK, as a SECOND field.
    #
    # `region` comes from pdfminer's boxes, which are the FONT's boxes: on
    # wzlxjtu-011 the font box is taller than the real outline by a median of
    # 4.48 pt and up to 12.28 pt, on an 10.9 pt body — so every region in the
    # corpus describes a box roughly 40% of a font size taller than the ink in
    # it. That is what makes a `\bigl(` appear to reach into the line above.
    #
    # ADDITIVE, AND DELIBERATELY NOT `region`. Identity is (document, page,
    # region). Re-measuring `region` would change the identity of every row in
    # the corpus: every crop filename, every inkdrill mark and every join in
    # every list keys on it. That is a corpus-wide re-cut and a mark
    # invalidation, and it is the operator's decision, not a side effect of
    # wiring a better measurement in. So the tighter box is offered beside the
    # one everything is addressed by, and a consumer that wants it asks.
    #
    # Absent when nothing on the row could be measured, rather than silently
    # equal to `region` — an equal value would read as "the ink agrees", which
    # is a different claim from "we did not measure".
    ink_rect = [docmodel.glyph_box(g) for sp in spans
                for g in getattr(sp, "glyphs", []) or []
                if getattr(g, "ink", None)]
    region_ink = None
    if ink_rect:
        region_ink = docmodel._px_region(
            (min(r[0] for r in ink_rect), min(r[1] for r in ink_rect),
             max(r[2] for r in ink_rect), max(r[3] for r in ink_rect)),
            page, px_per_pt)
        region_ink["glyphs_measured"] = len(ink_rect)
    if row_tex and len(row_tex) > 1:
        latex = (r"\begin{aligned} " + r" \\ ".join(row_tex)
                 + r" \end{aligned}")
    else:
        latex = " ".join(parts) if parts else None
    # Same gate as the markdown: an "equation" holding only delimiters or
    # nothing at all is not one. It is recorded with latex=None so the row
    # still exists in the evidence table -- an equation that produced
    # nothing is the most important row in it -- but it never claims to
    # have read something.
    if latex is not None and not mmd.has_content(latex):
        latex = None
        projected = 0
        deferred.append({"span": line.id, "reason": "no-content"})
    # Confidence is the PROJECTION fraction and nothing else. A structural
    # defect is reported SEPARATELY rather than folded into the number:
    # collapsing two different facts into one score is what makes a
    # benchmark unable to see its own errors, and the reference table's own
    # weighting is not known here. A consumer that wants one number can
    # combine them; one that wants to know WHY can read both.
    conf = projected / len(spans) if spans else 0.0
    # 892 — `structural_ok` MUST NOT BE TRUE ABOUT NOTHING.
    #
    # `_structural_penalty("")` is 0, so an equation that projected nothing
    # claimed sound structure. psred found 305 such rows on a subset
    # (playground F22) and named the empty `\left[ \right]` of wzlxjtu-011
    # EQ0008 as a separate case; measured on the corpus list it is 44,417 of
    # 283,949 rows — 15.6% — and EVERY one has no LaTeX at all. So it was
    # never 305 rows of oddity and the two reports are one defect: it is
    # among the largest untrue statements in the list.
    #
    # None, not False. False asserts the structure is BROKEN, which is
    # equally unknown; None says there was nothing to judge. A consumer
    # writing `if structural_ok:` gets the safe direction — not counted sound
    # — and one writing `is False` correctly does not fire.
    structural = (None if latex is None
                  else _structural_penalty(latex) == 0.0)
    if structural is False:
        deferred.append({"span": line.id, "reason": "unbalanced-delimiter"})
    return Equation(
        ident=_ident(bibkey, page.page, region, latex),
        label="", page=page.page, kind=kind, latex=latex,
        confidence=conf, structural_ok=structural,
        region=region, region_ink=region_ink,
        spans=len(spans), projected=projected,
        line_id=line.id, deferred=deferred)


def to_json(pages: list, bibkey: str = "pdfdrill") -> dict:
    """The evidence table as data, ready for the HTML report."""
    eqs = equations(pages, bibkey)
    return {
        "bibkey": bibkey,
        "counts": {
            "total": len(eqs),
            "display": sum(1 for e in eqs if e.kind == "display"),
            "inline": sum(1 for e in eqs if e.kind == "inline"),
            "complete": sum(1 for e in eqs
                            if e.confidence >= 0.999 and e.structural_ok),
            "unbalanced": sum(1 for e in eqs if not e.structural_ok),
            "partial": sum(1 for e in eqs if 0 < e.confidence < 0.999),
            "empty": sum(1 for e in eqs if e.confidence == 0),
        },
        "equations": [e.as_row() for e in eqs],
    }

def glyph_table(pages: list, eqs: list, px_per_pt: float = 250.0/72.0) -> dict:
    """The per-GLYPH table, keyed by equation identity. A second table, not
    more columns on the first: one equation has many glyphs, and flattening
    them into the equation row would denormalise the thing every consumer
    joins on.

    WHY IT MUST BE WRITTEN IN THE SAME PASS. Every field here is already in
    memory while the PDF is being read; none of it survives into
    `equations.json`. Recovering it later is not a transformation, it is a
    second full read of the corpus — 78 h of CPU to re-derive what this pass
    is holding and discarding.

    WHAT `rect` IS, AND IS NOT. It is pdfminer's box: the font's line box by
    height and the ADVANCE width, in PDF points, y UP. It is not the glyph's
    ink. Measured on sigma26-078: 5,108 glyphs, SIX distinct heights — one per
    font size — so the height carries no per-glyph information at all. A
    consumer wanting ink must rasterise or read the font program; this field
    will not substitute and the name says `rect`, not `ink_box`, for that
    reason.

    `order` is the content-stream position, which is DRAWING ORDER and is only
    meaningful because the reader walks `extract_pages(laparams=None)`
    (docmodel_six:1554) — pdfminer's layout analysis reorders glyphs, and a
    reordered stream makes the field a plausible lie rather than an absence.
    """
    by_page = {p.page: p for p in pages}
    out = []
    for e in eqs:
        page = by_page.get(e.page)
        if page is None:
            continue
        r = e.region
        top = page.rect[3]
        # The region is px@250dpi y-down; select in points, y-up.
        x0, x1 = r["top_left_x"] / px_per_pt, (r["top_left_x"] + r["width"]) / px_per_pt
        y1 = top - r["top_left_y"] / px_per_pt
        y0 = top - (r["top_left_y"] + r["height"]) / px_per_pt
        gs = [g for ln in page.lines for g in ln.glyphs
              if g.text.strip()
              and g.rect[0] >= x0 - 1 and g.rect[2] <= x1 + 1
              and g.rect[1] >= y0 - 1 and g.rect[3] <= y1 + 1]
        out.append({
            # The join key is the equation's IDENTITY, not its label: the
            # label renumbers on a re-read and would silently re-point.
            "identity": {"page": e.page, "region": e.region},
            "label": e.label,
            "glyphs": [{
                "text": g.text,
                "glyphname": g.glyphname,
                # R2 (CR-pdfminer-single-version) — can this name be read as
                # the font's own name for the glyph? False for a numbered
                # pseudo-name: pdfTeX Type 3/PK fonts state `/Differences`
                # names like `a44`, which the fork returns faithfully, so a
                # caller receives something shaped like an answer that names
                # nothing. A FLAG, not a gate: the name stays raw and no glyph
                # is suppressed. Font-aware, because `a44` is ZapfDingbats'
                # own real name for a glyph.
                "glyphname_reliable": texmap.glyphname_reliable(
                    g.glyphname, g.fontname),
                "font": g.fontname,
                "family": g.family,
                "size": round(g.size, 3),
                "baseline": round(g.baseline, 3),
                "order": g.stream,
                "rect_pt": [round(v, 3) for v in g.rect],
                "upright": g.upright,
            } for g in gs],
        })
    return {
        "schema": "pdfdrill.eqglyphs/1",
        # R6 — WHICH pdfminer wrote this. A machine running STOCK pdfminer
        # emits a complete-looking file with glyph identity silently missing;
        # without this, that is indistinguishable after the fact.
        "built_with": build_identity.identity(),
        "coordinates": {
            "rect_pt": "PDF points, y UP, origin page bottom-left",
            "rect_pt_is_not_ink": "pdfminer's box: font line box by height, "
                                  "ADVANCE width. 5,108 glyphs on one document "
                                  "have six distinct heights.",
            "order": "content-stream position = drawing order "
                     "(extract_pages(laparams=None))",
            "baseline": "text-space origin, not the box bottom",
        },
        "pages": {str(p.page): {"width_pt": round(p.rect[2] - p.rect[0], 3),
                                "height_pt": round(p.rect[3] - p.rect[1], 3)}
                  for p in pages},
        "counts": {"equations": len(out),
                   "glyphs": sum(len(r["glyphs"]) for r in out)},
        "equations": out,
    }
