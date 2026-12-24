r"""Text an included figure does not show is not read, a figure's labels are not prose, and a figure reference keeps
the punctuation after it.

A figure included from another PDF is a form XObject, clipped to its `/BBox`; the PDF it was cut from may hold a whole
page. pdfminer reads every character of the form, and its LTFigure reads `/BBox` [x0 y0 x1 y1] as [x y w h], so a box
that does not start at the origin came out larger than the page. `md` made the form's hidden copy of a caption a
heading, and glued a tree's node labels in front of the caption beside it. The structural-reference span took the
character after the number ("Fig. 3. Its" -> "Fig. 3Its", "(Fig. 3)" -> "(Fig. 3").
The PDF below is written by hand; its words are invented.
"""
import json

import pytest

pdfplumber = pytest.importorskip("pdfplumber")

from pdfdrill.commands import _form_text
from pdfdrill.nodes.reference_detector import _detect_structural_refs


def _pdf(path):
    form = (b"BT /F1 9 Tf 110 610 Td (Kq) Tj ET "              # inside the box: a label of the figure
            b"BT /F1 9 Tf 110 400 Td (Hidden caption words) Tj ET")   # outside it: never ink
    page = (b"q 1 0 0 1 100 -400 cm /Fm1 Do Q "
            b"BT /F1 10 Tf 72 100 Td (Visible body sentence here.) Tj ET")
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> /XObject << /Fm1 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(page) + page + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Type /XObject /Subtype /Form /BBox [100 600 200 650] /Resources << /Font << /F1 5 0 R >> >> "
        b"/Length %d >>\nstream\n" % len(form) + form + b"\nendstream",
    ]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    path.write_bytes(bytes(out))


def test_a_form_s_text_outside_its_box_is_clipped_and_inside_it_is_a_figure_label(tmp_path):
    p = tmp_path / "f.pdf"
    _pdf(p)
    with pdfplumber.open(p) as doc:
        clipped, inside = _form_text(doc.pages[0])
    assert "".join(t for *_, t in sorted(clipped, key=lambda k: k[0])) == "Hidden caption words"
    assert {t for *_, t in inside} == {"K", "q"}


def test_md_reads_neither_the_clipped_text_nor_the_label(tmp_path, monkeypatch):
    from pdfdrill.commands import _extract_pdfplumber_chars, _chars_json_path
    from pdfdrill.nodes.ingest_pdfplumber import IngestPdfplumberNode
    from pdfdrill.context import DocMeta, DocumentContext
    p = tmp_path / "f.pdf"
    _pdf(p)
    _extract_pdfplumber_chars(p)
    raw = json.loads(_chars_json_path(p).read_text(encoding="utf-8"))
    texts = "".join(c["text"] for c in raw["pages"][0]["chars"])
    assert "Hidden" not in texts and "Visible" in texts
    node = IngestPdfplumberNode(_chars_json_path(p))
    ctx = node.run(DocumentContext(meta=DocMeta(source="f.pdf")))
    assert "Kq" not in ctx.graphemes and "Visible body sentence" in ctx.graphemes
    assert node.figure_chars == 2 and node.figure_pages == {1}


@pytest.mark.parametrize("text,ref", [("tree A of Fig. 3. Its leaves", "Fig. 3"), ("(D and E in Fig. 3).", "Fig. 3"),
                                      ("see Table 2, then", "Table 2")])
def test_a_figure_reference_ends_at_its_number(text, ref):
    (s,) = _detect_structural_refs(text)
    assert text[s.start:s.end] == ref
