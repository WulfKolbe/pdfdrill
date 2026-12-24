r"""A caption is a paragraph of its own in `md`, and a page turn is a line break.

Measured on a two-column paper's `md` (the text-layer route): a figure at the head of a page left its caption read as
the continuation of the sentence the page before broke off, "actions to beFig. 1. The pixel mask", and the projector
dropped the page break without a word, so two words met with no space ("tobuild"). All text below is invented.
"""
import json

from pdfdrill.context import DocMeta, DocumentContext
from pdfdrill.engine import SequentialEngine
from pdfdrill.nodes.emphasis_detector import EmphasisDetectorNode
from pdfdrill.nodes.ingest_pdfplumber import IngestPdfplumberNode
from pdfdrill.nodes.lines_paragraphs import LinesParagraphsNode
from pdfdrill.nodes.reference_detector import ReferenceDetectorNode
from pdfdrill.nodes.tokenizer import TokenizerNode
from pdfdrill.projectors.markdown import MarkdownProjector


def _line(text, top, size=10.0, font="ABCDEF+CMR10", x=72.0):
    out = []
    for ch in text:
        w = size * 0.5
        out.append({"text": ch, "x0": x, "x1": x + w, "top": top, "bottom": top + size, "y0": 800 - top - size,
                    "y1": 800 - top, "size": size, "height": size, "width": w, "fontname": font, "upright": True,
                    "non_stroking_color": [0]})
        x += w
    return out


def _md(tmp_path, pages):
    p = tmp_path / "c.chars.json"
    p.write_text(json.dumps({"source": "c.pdf", "total_pages": len(pages), "pages": [
        {"page_number": i + 1, "width": 600.0, "height": 800.0, "chars": [c for ln in pg for c in ln]}
        for i, pg in enumerate(pages)]}), encoding="utf-8")
    ctx = SequentialEngine([IngestPdfplumberNode(p), LinesParagraphsNode(), TokenizerNode(), EmphasisDetectorNode(),
                            ReferenceDetectorNode()], verbose=False).run(DocumentContext(meta=DocMeta(source="c.pdf")))
    return MarkdownProjector().project(ctx)


BODY = ["The orchard was planted along the northern slope in rows that",
        "follow the contour of the hill, so that every tree gets light and"]


def test_a_caption_at_the_head_of_a_page_does_not_continue_the_sentence_before_it(tmp_path):
    md = _md(tmp_path, [
        [_line(t, 100 + 12 * k) for k, t in enumerate(BODY)],
        [_line("Fig. 2. The rows seen from the valley floor in spring.", 100, size=9.0, font="ABCDEF+CMR9"),
         _line("water drains away towards the stream at the bottom of the field.", 140)]])
    assert "\nFig. 2. The rows seen from the valley floor in spring.\n" in md + "\n"
    assert "light andFig" not in md and "light and Fig" not in md


def test_a_page_turn_inside_a_paragraph_is_a_space(tmp_path):
    md = _md(tmp_path, [
        [_line(t, 100 + 12 * k) for k, t in enumerate(BODY)],
        [_line("water drains away towards the stream at the bottom of the field.", 100)]])
    assert "light and water drains" in md


def test_the_sentence_a_caption_interrupts_is_one_paragraph_and_the_caption_follows_it(tmp_path):
    md = _md(tmp_path, [
        [_line(t, 100 + 12 * k) for k, t in enumerate(BODY)],
        [_line("Fig. 2. The rows seen from the valley floor in spring.", 100, size=9.0, font="ABCDEF+CMR9"),
         _line("water drains away towards the stream at the bottom of the field.", 140),
         _line("A second paragraph begins here with a sentence of its own today.", 170, x=90.0)]])
    assert "every tree gets light and water drains away" in md
    para, cap = md.index("light and water drains"), md.index("Fig. 2. The rows")
    assert para < cap < md.index("A second paragraph")
    assert md.count("Fig. 2. The rows") == 1


def test_a_capital_after_the_caption_starts_a_new_paragraph(tmp_path):
    md = _md(tmp_path, [
        [_line("The orchard was planted along the northern slope in rows.", 100)],
        [_line("Fig. 2. The rows seen from the valley floor in spring.", 100, size=9.0, font="ABCDEF+CMR9"),
         _line("Water drains away towards the stream at the bottom of the field.", 140)]])
    assert md.index("in rows.") < md.index("Fig. 2. The rows") < md.index("Water drains")
