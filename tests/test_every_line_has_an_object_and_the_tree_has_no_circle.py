r"""Every line of a reading reaches an object, and every flow object reaches the Document, along no circle.

docmodel's step 6 test plan (2026-12-25), measured on pdfdrill 4564a259, found three ways to lose them:
1. A table of contents realized every line from its first entry to its last: contents pages at the front and again
   at chapter openings gave it most of a book, and the page numbers, captions and prose between were left to no
   object (4,550 lines in 40 files).
2. A line no object held was owned by its Page, which then took that line's children: Page cycles, and in two files
   nearly every flow object out of the Document's reach. Two objects whose lines list each other as children became
   each other's parent.
3. An abstract opened by `\section*{Abstract}` on a text line closed only at `\end{abstract}`, which never came: the
   rest of the document, the abstract included, went into no object.
All content below is invented.
"""
import json
from pathlib import Path

import docmodel
from docmodel import main as DM
from docmodel.core import Document, DocObject, Realization
from docmodel.modules.document_structure import DocumentStructureProcessor
from docops.base import OperatorConfig
from docops.projectors.markdown import MarkdownProjector


def _ln(i, kind, text, y, **kw):
    d = {"id": i, "type": kind, "text": text, "text_display": text, "line": int(i[1:]), "column": 0,
         "region": {"top_left_x": 100, "top_left_y": y, "width": 1500, "height": 50},
         "cnt": [[100, y], [1600, y], [1600, y + 50], [100, y + 50]], "font_size": 10, "is_printed": True,
         "is_handwritten": False, "conversion_output": True, "confidence": 1, "confidence_rate": 1,
         "parent_id": None, "children_ids": []}
    d.update(kw)
    return d


def _build(tmp_path, pages):
    lj = tmp_path / "r.lines.json"
    lj.write_text(json.dumps({"pages": [{"image_id": f"inv-{n}", "page": n, "page_width": 2000, "page_height": 3000,
                                         "lines": lines} for n, lines in enumerate(pages, 1)]}), encoding="utf-8")
    DM.run(str(lj), str(Path(docmodel.__file__).parent / "config.json"), "inv", str(tmp_path / "r.docmodel.json"), [])
    doc = Document.from_dict(json.loads((tmp_path / "r.docmodel.json").read_text(encoding="utf-8")))
    md = MarkdownProjector(OperatorConfig(op="projector", classname="MarkdownProjector", params={})).project(doc)
    return doc, md


def _lines_without_an_object(doc):
    st = doc.stream("mathpix_lines")
    pos = {a: i for i, a in enumerate(st.anchors)}
    held = set()
    for o in doc.objects.values():
        if o.type in ("Page", "Document"):
            continue
        for rz in o.realizations:
            if rz.stream == "mathpix_lines" and rz.start in pos and rz.end in pos:
                i, j = sorted((pos[rz.start], pos[rz.end]))
                held.update(range(i, j + 1))
    return [st.payload[st.anchors[i]].get("id") for i in range(len(st.anchors)) if i not in held]


def assert_a_tree(doc):
    """Every flow object below the Document; no object its own ancestor."""
    root = [o for o in doc.objects.values() if o.type == "Document"]
    seen, todo = set(), [o.id for o in root]
    while todo:
        k = todo.pop()
        if k in seen or k not in doc.objects:
            continue
        seen.add(k)
        todo += doc.objects[k].children
    flow = [o for o in doc.objects.values() if "flow_index" in o.props]
    assert [o.id for o in flow if o.id not in seen] == []
    for o in doc.objects.values():
        chain, x = set(), o
        while x is not None:
            assert x.id not in chain, f"{o.id} has a circle above it"
            chain.add(x.id)
            x = doc.objects.get(x.parent) if x.parent else None


def test_a_toc_realizes_its_entries_and_not_the_pages_between(tmp_path):
    doc, md = _build(tmp_path, [
        [_ln("l1", "table_of_contents_row", "1 Measuring the samples ..... 3", 100),
         _ln("l2", "table_of_contents_row", "2 The second series ..... 9", 160)],
        [_ln("l3", "page_info", "3", 50),
         _ln("l4", "text", "The samples were dried for a whole day before weighing.", 200),
         _ln("l5", "figure_label", "Fig. 2. The balance used for every weighing.", 400)],
        [_ln("l6", "table_of_contents_row", "2.1 Drying ..... 9", 100),
         _ln("l7", "text", "The second series followed one week later in the same room.", 300)]])
    toc = [o for o in doc.objects.values() if o.type == "Toc"]
    assert len(toc) == 1 and len(toc[0].realizations) == 2
    assert _lines_without_an_object(doc) == []
    assert "dried for a whole day" in md and "Fig. 2. The balance" in md and "one week later" in md
    assert_a_tree(doc)


def test_an_abstract_that_never_closes_ends_at_the_next_heading(tmp_path):
    doc, md = _build(tmp_path, [
        [_ln("l1", "text", r"\section*{Abstract}", 100),
         _ln("l2", "text", "We weigh dried samples twice and compare the two series.", 160),
         _ln("l3", "section_header", r"\section{Introduction}", 260),
         _ln("l4", "text", "Weighing is older than writing, and its errors are well known.", 330)],
        [_ln("l5", "text", "The balance stood in a room kept at one temperature.", 100)]])
    ab = [o for o in doc.objects.values() if o.type == "Abstract"]
    assert len(ab) == 1 and ab[0].props["text"] == "We weigh dried samples twice and compare the two series."
    assert "older than writing" in md and "one temperature" in md
    assert _lines_without_an_object(doc) == []
    assert_a_tree(doc)


def test_a_closed_abstract_stays_as_it_was(tmp_path):
    doc, md = _build(tmp_path, [[
        _ln("l1", "text", r"\begin{abstract}", 100),
        _ln("l2", "text", "We weigh dried samples twice.", 160),
        _ln("l3", "text", r"\end{abstract}", 220),
        _ln("l4", "text", "Weighing is older than writing.", 330)]])
    ab = [o for o in doc.objects.values() if o.type == "Abstract"]
    assert len(ab) == 1 and ab[0].props["text"] == "We weigh dried samples twice."
    assert "older than writing" in md and md.count("We weigh dried samples twice.") == 1


def test_two_objects_listing_each_other_as_children_make_no_circle():
    doc = Document()
    st = doc.ensure_stream("mathpix_lines")
    a = st.append(id="s1", type="column", children_ids=["d1"], _page=1)
    b = st.append(id="d1", type="diagram", children_ids=["s1"], _page=1)
    side = doc.add(DocObject(type="Sidenote", props={}))
    side.add_realization(Realization(stream="mathpix_lines", start=a, end=a, role="surface"))
    diag = doc.add(DocObject(type="Diagram", props={}))
    diag.add_realization(Realization(stream="mathpix_lines", start=b, end=b, role="surface"))
    p = DocumentStructureProcessor.__new__(DocumentStructureProcessor)
    p.counters, p.bibkey = {}, "inv"
    p._link_reading_children(doc)
    assert (side.parent, diag.parent) in ((None, side.id), (diag.id, None))
