r"""An inline formula prints once: in its sentence, not again as a `$…$` paragraph of its own.

A paragraph read from a PDF keeps its inline maths as `$…$` in its own text, and the same span is a `Formula` in the
flow. `pdfdrill latex` printed each one twice -- measured on 19 merged pages outside every set: 201 standalone `$…$`
paragraphs, 7 to 42 on each page with inline maths. The rule is footnotes.body_math_ids's: the formula sits on the
block's lines AND the block's text carries its latex. A formula no sentence prints keeps its own paragraph.
"""
from docmodel.base_module import ModuleConfig
from docmodel.core import Document
from docmodel.modules.formula import FormulaProcessor
from docmodel.modules.page import PageProcessor, ingest_lines_json
from docmodel.modules.paragraph import ParagraphProcessor
from docmodel.modules.document_flow import DocumentFlowProcessor
from docops.base import OperatorConfig
from docops.projectors import footnotes as fn
from docops.projectors.latex import LaTeXProjector


def _built(lines):
    doc = Document()
    doc.meta["bibkey"] = "T"
    ingest_lines_json(doc, {"pages": [{"page": 1, "image_id": "i", "lines": lines}]})
    for cls in (PageProcessor, ParagraphProcessor, FormulaProcessor):
        cls(ModuleConfig(classname=cls.__name__), bibkey="T", flags={}).process_document(doc)
    DocumentFlowProcessor(ModuleConfig(classname="DocumentFlowProcessor"), bibkey="T", flags={}).process_objects(doc)
    return doc


def _tex(doc):
    return LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector")).project(doc)


def test_a_formula_in_a_sentence_is_not_printed_again():
    doc = _built([{"id": "l1", "type": "text", "text": r"Matrices of size $N \times N$ with entries $W_{ij}$ here."}])
    inline = [o for o in doc.objects_of_type("Formula") if not o.props.get("display")]
    assert inline, "the reader's inline maths is a Formula in the flow"
    assert fn.prose_math_ids(doc) == {o.id for o in inline}
    body = _tex(doc).split("\\begin{document}")[1]
    assert body.count(r"N \times N") == 1
    assert "\n$N \\times N$\n" not in body


def test_a_display_formula_is_never_folded():
    doc = _built([{"id": "l1", "type": "text", "text": r"Before $a$ the display."},
                  {"id": "l2", "type": "math", "text": r"\[ a + b = c \]"}])
    folded = fn.prose_math_ids(doc)
    assert all(not doc.objects[i].props.get("display") for i in folded)


def test_the_plain_text_prints_a_formula_once_too():
    """The same class in the plain-text writer: `[F: N \\times N ]` after the sentence that already holds it."""
    from docops.projectors.plaintext import PlainTextProjector
    doc = _built([{"id": "l1", "type": "text", "text": r"Matrices of size $N \times N$ with entries $W_{ij}$ here."}])
    out = PlainTextProjector(OperatorConfig(op="projector", classname="PlainTextProjector")).project(doc)
    assert out.count(r"N \times N") == 1 and "[F:" not in out


def test_a_heading_that_carries_its_number_is_not_numbered_again():
    from docmodel.core import DocObject
    from docops.projectors.common import caption_carries_number
    from docops.projectors.llm_compact import LLMCompactProjector
    from docops.projectors.plaintext import PlainTextProjector
    assert caption_carries_number("1", "1 Introduction") and caption_carries_number("2.3", "2.3. Sheaves")
    assert not caption_carries_number("1", "Introduction") and not caption_carries_number("1", "10 Results")
    doc = Document()
    doc.meta["bibkey"] = "T"
    doc.add(DocObject(type="Section", props={"level": 1, "section_number": "1", "caption": "1 Introduction",
                                              "flow_index": 0}))
    for cls in (PlainTextProjector, LLMCompactProjector):
        out = cls(OperatorConfig(op="projector", classname=cls.__name__)).project(doc)
        assert "# 1 Introduction" in out and "1 1 Introduction" not in out, cls.__name__
