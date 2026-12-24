r"""What a reading holds reaches the Markdown and the LaTeX: code listings, captions no figure took, and a
Gemma4 reading's crops in its own pixels.

docmodel's reading by eye of 2026-12-24 found three losses:
1. A `CodeListing` carries its program as `code` (lines.json) or `body` (the author's LaTeX). The Markdown branch
   read `content`/`text`, the LaTeX projector was never handed the type, and the flow gave a listing no place:
   249 of 257 listings in a 38-document sample left no text in the Markdown.
2. A `figure_label` line ("Fig. 1. ...") on a page whose figure was read as no line at all was kept as a
   `ReadingRecord`, which no projection renders.
3. A Gemma4 reading is in page pixels, and its crops were asked for in points.
All content below is invented.
"""
import json

from docmodel import main as DM
from docmodel.core import Document
from docmodel.mathpix import image_ref
from docops.base import OperatorConfig
from docops.projectors.latex import LaTeXProjector
from docops.projectors.markdown import MarkdownProjector


def _ln(i, kind, text, y, **kw):
    d = {"id": i, "type": kind, "text": text, "text_display": text, "line": int(i[1:]), "column": 0,
         "region": {"top_left_x": 100, "top_left_y": y, "width": 1500, "height": 50},
         "cnt": [[100, y], [1600, y], [1600, y + 50], [100, y + 50]], "font_size": 10, "is_printed": True,
         "is_handwritten": False, "conversion_output": True, "confidence": 1, "confidence_rate": 1,
         "parent_id": None, "children_ids": []}
    d.update(kw)
    return d


def _project(tmp_path, lines):
    lj = tmp_path / "r.lines.json"
    lj.write_text(json.dumps({"pages": [{"image_id": "inv-1", "page": 1, "page_width": 2000, "page_height": 3000,
                                         "lines": lines}]}), encoding="utf-8")
    import docmodel
    from pathlib import Path
    cfg = str(Path(docmodel.__file__).parent / "config.json")
    DM.run(str(lj), cfg, "inv", str(tmp_path / "r.docmodel.json"), [])
    doc = Document.from_dict(json.loads((tmp_path / "r.docmodel.json").read_text(encoding="utf-8")))
    md = MarkdownProjector(OperatorConfig(op="projector", classname="MarkdownProjector", params={})).project(doc)
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector", params={})).project(doc)
    return doc, md, tex


def test_a_listing_is_in_the_markdown_and_the_latex_where_it_was_read(tmp_path):
    doc, md, tex = _project(tmp_path, [
        _ln("l1", "text", "The routine below sums the weights of every edge in the graph.", 100),
        _ln("l2", "code", "total = 0\nfor e in edges:\n    total += e.weight", 200),
        _ln("l3", "text", "Its cost grows with the number of edges and nothing else.", 400)])
    assert "    total += e.weight" in md and "    total += e.weight" in tex
    assert md.index("sums the weights") < md.index("total = 0") < md.index("Its cost grows")


def test_a_caption_no_figure_took_stays_as_a_paragraph(tmp_path):
    doc, md, tex = _project(tmp_path, [
        _ln("l1", "text", "The samples were dried for a whole day before weighing.", 100),
        _ln("l2", "figure_label", "Fig. 4. The balance used for every weighing.", 200),
        _ln("l3", "text", "The second series followed one week later in the same room.", 300)])
    assert "The balance used for every weighing." in md and "The balance used for every weighing." in tex
    assert md.index("dried for a whole day") < md.index("The balance used") < md.index("second series")


def test_a_gemma4_reading_s_crop_is_asked_for_in_its_pixels():
    r = {"top_left_x": 1847, "top_left_y": 100, "width": 200, "height": 100}
    assert "units=pt" not in image_ref("inv-1", r, source="gemma4-ink-yolo")
    assert DM.declared_source({"source": {"gemma4": "a-model", "prompt": "p.md"}, "pages": []}) == "gemma4"
