r"""Every text the reading holds once is printed once.

An object that takes a line's words did not claim the line, so the line was
composed into a Paragraph as well, and the Markdown printed it twice:
docmodel-d3 measured on 110 library files that Diagram captions 338 of 338,
Picture 66 of 66, Table 61 of 61 and Abstract 90 of 92 stood there twice. `docmodel.held_lines` marks a line whose words an object
already carries; ParagraphProcessor skips it and UnclaimedLineProcessor counts
it as claimed. A caption a figure took stays a Paragraph marked `caption_of`,
which the projections leave to the figure. Footnotes are deduplicated by the module pipeline itself
(FootnoteAdoptionProcessor); this test runs no footnote step of its own.

The reading below is invented and has the shapes MathPix writes: an abstract
container with its text as children, a diagram whose `text_display` carries
`\caption{}` while the same caption stands as a `figure_label` line with text
children, a caption no figure took, a footnote block, a title line that is
the document's title, and plain prose. Each
sentence must occur in the Markdown exactly once.
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel import main as M                                  # noqa: E402
from docmodel.core import Document                              # noqa: E402
from docops.base import OperatorConfig                          # noqa: E402
from docops.projectors.markdown import MarkdownProjector        # noqa: E402
from pdfdrill import heading_cleanup as _hc                     # noqa: E402

ABSTRACT = "We describe a loom that reads punched cards and weaves any pattern."
PROSE = "The second hall held forty looms and one card punch for every ten."
CAPTION = "Fig. 1. The card reader of the loom with its forty needles shown."
LONE = "Fig. 2. A pattern card from the third hall, punched by hand alone."
NOTE = "The hall was rebuilt after the flood of the following spring season."


def _line(i, typ, text="", y=0, **kw):
    ln = {"id": f"l{i}", "type": typ, "text": text, "text_display": text,
          "region": {"top_left_x": 100, "top_left_y": y, "width": 1400, "height": 40},
          "confidence": 1, "conversion_output": True}
    ln.update(kw)
    return ln


def _reading():
    lines = [
        _line(0, "title", "Notes on Looms", 100),
        _line(1, "abstract", "", 200, children_ids=["l2"]),
        _line(2, "text", ABSTRACT, 200, parent_id="l1"),
        _line(3, "section_header", "1 Introduction", 300, children_ids=["l4"]),
        _line(4, "text", "1 Introduction", 300, parent_id="l3"),
        _line(5, "text", PROSE, 400),
        _line(6, "diagram", "", 500,
              text_display="\\begin{figure}\\includegraphics{x}\\caption{%s}\\end{figure}" % CAPTION),
        _line(7, "figure_label", "", 900, children_ids=["l8"]),
        _line(8, "text", CAPTION, 900, parent_id="l7"),
        _line(9, "figure_label", LONE, 1000),
        _line(10, "text", PROSE.replace("second", "third"), 1100),
        _line(11, "footnote", "", 2600, children_ids=["l12"]),
        _line(12, "text", "\\footnotetext{${ }^{1}$ %s}" % NOTE, 2600, parent_id="l11"),
    ]
    return {"pages": [{"page": 1, "image_id": "loom-1", "page_width": 1700,
                       "page_height": 2800, "lines": lines}]}


def _markdown(tmp_path, reading=None):
    src = tmp_path / "r.lines.json"
    src.write_text(json.dumps(reading or _reading()), encoding="utf-8")
    out = tmp_path / "m.json"
    with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
        M.run(str(src), M.DEFAULT_CONFIG_PATH, "loom", str(out), [])
        doc = Document.from_dict(json.loads(out.read_text(encoding="utf-8")))
        # the cleanup `pdfdrill model` runs after the build; the footnote
        # repair is not part of it any more -- the modules adopt the footnote
        # block's Paragraph into its Footnote themselves (FootnoteAdoptionProcessor)
        _hc.clean_heading_residuals(doc)
        md = MarkdownProjector(OperatorConfig(op="projector", classname="MarkdownProjector",
                                              params={})).project(doc)
    return doc, md


def _count(md, sentence):
    words = re.escape(sentence.split(". ", 2)[-1][:40])
    return len(re.findall(words, md))


def test_every_sentence_is_printed_once(tmp_path):
    _doc, md = _markdown(tmp_path)
    for s in (ABSTRACT, PROSE, CAPTION, LONE, NOTE):
        assert _count(md, s) == 1, (s, _count(md, s))
    assert md.count("Notes on Looms") == 1, md[:200]       # the title, as the title


def test_a_caption_no_figure_took_stays_a_paragraph(tmp_path):
    doc, _md = _markdown(tmp_path)
    kept = [o for o in doc.objects.values()
            if o.type == "Paragraph" and o.props.get("caption_unattached")]
    assert any("pattern card" in str(o.props.get("text")) for o in kept)


def test_no_paragraph_carries_a_held_line(tmp_path):
    doc, _md = _markdown(tmp_path)
    paras = [o for o in doc.objects.values() if o.type == "Paragraph"]
    assert not any("punched cards" in str(o.props.get("text")) for o in paras)


def test_a_caption_a_figure_took_keeps_its_box_and_names_its_figure(tmp_path):
    """The caption stays a Paragraph, so the model keeps its box (pagecheck
    counts it as a unit of its own); it names the figure that prints it."""
    doc, _md = _markdown(tmp_path)
    cap = [o for o in doc.objects.values()
           if o.type == "Paragraph" and "forty needles" in str(o.props.get("text"))]
    assert len(cap) == 1 and cap[0].realizations
    fig = doc.objects.get(cap[0].props.get("caption_of"))
    assert fig is not None and fig.type == "Diagram"


WARP = "Fig. 3. The warp beam of the loom, seen from the side, with its brake and lever."
AFTER = "The weaver stood at the brake whenever the warp was let out by a turn."
QUOTE = ("As the plate puts it: the warp beam of the loom, seen from the side, "
         "with its brake and lever, and more besides.")


def _reading_with_a_caption_in_running_lines():
    """A caption set as two `text` lines that the reader joins straight on into
    prose (`line_break: space`), and a
    sentence that quotes the caption inside more words."""
    lines = [
        _line(0, "text", PROSE, 300),
        _line(1, "diagram", "", 400,
              text_display="\\begin{figure}\\includegraphics{x}\\caption{%s}\\end{figure}" % WARP),
        _line(2, "text", "Fig. 3. The warp beam of the loom, seen from the si-", 900),
        _line(3, "text", "de, with its brake and lever.", 940),
        _line(4, "text", AFTER, 980, line_break="space"),
        _line(5, "text", QUOTE, 1100),
    ]
    return {"pages": [{"page": 1, "image_id": "loom-2", "page_width": 1700,
                       "page_height": 2800, "lines": lines}]}


def test_a_caption_running_into_prose_is_printed_once(tmp_path):
    """docmodel-d3 on 2ff251a0: 16 captions stood twice because the paragraph
    that held them held other lines too, so no `caption_of` was set."""
    doc, md = _markdown(tmp_path, _reading_with_a_caption_in_running_lines())
    assert md.count("with its brake and lever.") == 1, md   # the caption; the quote goes on ", and"
    assert md.count("The weaver stood at the brake") == 1, md


def test_a_sentence_that_quotes_a_caption_is_not_the_caption(tmp_path):
    """docmodel-d3 on 2ff251a0: the rule asked "contains" where it meant "is part
    of", and a sentence holding the caption inside more words was printed nowhere."""
    doc, md = _markdown(tmp_path, _reading_with_a_caption_in_running_lines())
    assert md.count("As the plate puts it") == 1, md


def test_the_figure_prints_the_label_its_caption_paragraph_carried(tmp_path):
    """docmodel-d3 on 2ff251a0: the caption paragraph is left to the figure, and
    the figure kept only the caption's body, so "Figure 1." was printed nowhere."""
    _doc, md = _markdown(tmp_path)
    # as the page prints it: "Fig. 1.", not the normalised "Fig 1." (docmodel-d3)
    assert md.count("Fig. 1. The card reader") == 1, md
    assert "Fig 1." not in md, md


RULE = "A loom is threaded when every warp end passes"
ITEMS = ("(i) through one heddle of its own shaft,",
         "(ii) through one dent of the reed,",
         "(iii) and is tied to the cloth beam.")


def _reading_with_a_list_in_a_footnote():
    """A footnote whose body goes on as `list_item` lines, children of the
    `footnote` record like its first text line."""
    lines = [
        _line(0, "text", PROSE, 300),
        _line(1, "footnote", "", 2400, children_ids=["l2", "l3", "l4", "l5"]),
        _line(2, "text", "\\({ }^{1}\\) " + RULE, 2400, parent_id="l1"),
    ] + [_line(3 + i, "list_item", t, 2440 + 40 * i, parent_id="l1")
         for i, t in enumerate(ITEMS)]
    return {"pages": [{"page": 1, "image_id": "loom-3", "page_width": 1700,
                       "page_height": 2800, "lines": lines}]}


def test_a_list_inside_a_footnote_is_the_footnote(tmp_path):
    """lib:e8868a147969: ListProcessor took a footnote's list lines, its
    Paragraph kept "\\footnotetext{ ... passes" with no closing brace, the
    footnote repair could not take it, and the footnote stood twice."""
    doc, md = _markdown(tmp_path, _reading_with_a_list_in_a_footnote())
    assert md.count("every warp end passes") == 1, md
    assert md.count("one dent of the reed") == 1, md
    assert "footnotetext" not in md, md
    assert not any(o.type == "ListItem" for o in doc.objects.values())


def test_a_footnote_anchor_that_opens_maths_leaves_it_open():
    """docmodel-d3: `\\({ }^{11} x^{2}\\) Elf.` lost its `\\(` with the anchor
    and kept the `\\)` -- maths closed that was never opened."""
    from docmodel.footnote_adoption import _strip_anchor
    assert _strip_anchor(r"\({ }^{11} x^{2}\) Elf.") == ("11", r"\(x^{2}\) Elf.")
    assert _strip_anchor(r"\({ }^{5}\) A relation") == ("5", "A relation")
    # the number outside maths: the next `\(` keeps its backslash (docmodel-d3)
    assert _strip_anchor(r"{ }^{5} \(z\) lose.") == ("5", r"\(z\) lose.")


def test_a_footnotes_latex_list_reaches_markdown_as_a_list():
    """lib:e8868a147969: a footnote whose content carries MathPix's
    `\\begin{itemize} \\item[(i)] ...` printed it raw in the Markdown."""
    from docmodel.core import DocObject
    fn = DocObject(type="Footnote", props={"refnum": "1", "content": (
        r"A loom is threaded when every warp end passes \begin{itemize}"
        r" \item[(i)] through one heddle, \item[(ii)] through one dent, \end{itemize}")})
    out = MarkdownProjector(OperatorConfig(op="projector", classname="MarkdownProjector",
                                           params={}))._prose(fn, "Footnote")
    assert "\\item" not in out and "itemize" not in out, out
    assert out.splitlines() == ["[^1]: A loom is threaded when every warp end passes",
                                "    - (i) through one heddle,",
                                "    - (ii) through one dent,"], out
