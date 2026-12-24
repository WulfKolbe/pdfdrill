"""
FormulaProcessor (procOrder 12).

Inline math fragments inside text lines: `$ ... $`, `\\( ... \\)`,
`$$ ... $$`, `\\[ ... \\]`. Each becomes a Formula DocObject with a
character-level LaTeX stream, just like Equation but without the equation
number / standalone-line treatment.

Sub-line position is preserved on the realization via offset/length props
(same pattern as CitationProcessor). De-duplication: identical LaTeX content
yields one Formula DocObject with multiple realizations.
"""
from __future__ import annotations
from docmodel.line_content import line_content, scan_text

import re
from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization
from ..line_types import NO_TRANSCLUDE, family


# Longest patterns first so $$..$$ is not mistaken as $..$.
_MATH_RE = re.compile(
    r"\\\[[\s\S]*?\\\]"          # \[ ... \]
    r"|\$\$[\s\S]*?\$\$"         # $$ ... $$
    r"|\\\([\s\S]*?\\\)"         # \( ... \)
    r"|\$(?:[^$\n]|\\\$)*?\$"    # $ ... $
)


# A footnote/endnote reference superscript as MathPix renders it: an empty
# base `{ }` carrying just a number, e.g. `{ }^{1}` (sometimes with an adjacent
# digit from the surrounding text, like `4{ }^{1}` or `{ }^{1} 4`). This is NOT
# real math — it's a reference marker, handled by the footnote layer and
# substituted in body text — so FormulaProcessor must not turn it into a
# Formula object.
_FOOTNOTE_MARKER = re.compile(r"^\d*\s*\{\s*\}\s*\^\s*\{?\s*\d+\s*\}?\s*\d*$")


def _is_footnote_marker(body: str) -> bool:
    return bool(_FOOTNOTE_MARKER.match(body.strip()))


def _strip_delims(s: str) -> tuple[str, bool]:
    """Return (latex_body, is_display)."""
    if s.startswith("\\[") and s.endswith("\\]"):
        return s[2:-2], True
    if s.startswith("$$") and s.endswith("$$"):
        return s[2:-2], True
    if s.startswith("\\(") and s.endswith("\\)"):
        return s[2:-2], False
    if s.startswith("$") and s.endswith("$"):
        return s[1:-1], False
    return s, False


class FormulaProcessor(BaseModule):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # canonical latex -> Formula DocObject (for de-duplication).
        self._dedupe: dict[str, DocObject] = {}

    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        items: list[dict[str, Any]] = []

        for anchor in stream.anchors:
            payload = stream.payload[anchor]
            ltype = payload.get("type")
            # Skip display equations (handled by EquationProcessor).
            if ltype in ("equation", "math"):   # 249: visionocr emits "equation"
                continue
            # A table cell, a section heading, a title, a TOC entry and a
            # figure label are not sentences, so math occurring on them is
            # not an inline formula and has no transclusion site. The
            # object that owns the line already carries that math whole (a
            # Table's `mathpix_text`, a Section's `caption`), so a Formula
            # built here is a duplicate no prose names --- 381,597 of the
            # corpus's 1,315,050 non-equation inline-math occurrences, 29.0%.
            # See docmodel/line_types.py for the set and the measurement.
            if ltype in NO_TRANSCLUDE:
                self.bump("formula_lines_skipped_%s" % family(ltype))
                continue
            text = scan_text(payload, doc.meta.get("source"))
            if not text:
                continue
            for m in _MATH_RE.finditer(text):
                body, is_display = _strip_delims(m.group(0))
                body = re.sub(r"\s+", " ", body).strip()
                if not body:
                    continue
                # A bare footnote-reference superscript ({ }^{N}) is a marker,
                # not a formula — leave it for the footnote layer to handle.
                if _is_footnote_marker(body):
                    continue
                items.append({
                    "anchor": anchor,
                    "latex": body,
                    "display": is_display,
                    "offset": m.start(),
                    "length": m.end() - m.start(),
                    "page": payload.get("_page"),
                })
        return items

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        latex = item["latex"]
        if latex in self._dedupe:
            existing = self._dedupe[latex]
            # Just add an extra realization for this location.
            existing.add_realization(Realization(
                stream=self.LINES_STREAM,
                start=item["anchor"], end=item["anchor"],
                role="surface",
                props={"offset": item["offset"], "length": item["length"]},
            ))
            return None  # don't re-add

        fo_no = self.bump("formulas_created")
        latex_stream_name = f"latex_fo_{fo_no:04d}"
        latex_stream = doc.ensure_stream(latex_stream_name)
        char_anchors = [latex_stream.append(codepoint=ch) for ch in latex]

        obj = DocObject(
            type="Formula",
            props={
                "latex": latex,
                "display": item["display"],
                "page": item["page"],
                "bibkey": self.bibkey,
            },
        )
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["anchor"], end=item["anchor"],
            role="surface",
            props={"offset": item["offset"], "length": item["length"]},
        ))
        if char_anchors:
            obj.add_realization(Realization(
                stream=latex_stream_name,
                start=char_anchors[0], end=char_anchors[-1],
                role="latex_source",
            ))
        self._dedupe[latex] = obj
        return obj
