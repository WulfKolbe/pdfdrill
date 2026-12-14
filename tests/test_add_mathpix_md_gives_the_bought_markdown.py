r"""
The three commands a user types in drillui: `add x.pdf`, `mathpix`, `md` (2026-12-14, formulas as pictures). The paid
Markdown lay beside the PDF, and `md` gave a hundred bytes from an empty reading in the document's own folder. Since fb1de220 (2026-11-30) the folder holds a COPY of the PDF, so `model` and `md` work
in the folder and `mathpix` delivered outside it.
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdfdrill import cli, commands, mathpix_client, verdict        # noqa: E402
from pdfdrill.doclock import ensure_doc_folder                     # noqa: E402
from pdfdrill.sidecar import Sidecar                               # noqa: E402

PDF = b"%PDF-1.7 not-a-real-pdf\n%%EOF\n"
PAID_MD = "| Image | ours |\n| --- | --- |\n| $\\frac{1}{n}$ | $\\sqrt{x}$ |\n"
PAID = {"pages": [{"page": 1, "image_id": "x-1", "lines": [{"text": "$\\frac{1}{n}$", "type": "math", "confidence": 0.9}]}]}
#: as `_detect_lines_source` knows MathPix's: the image id is its pdf id
BOUGHT = {"pages": [{"page": 1, "image_id": "0f3a1c52-6d1e-4c8e-9b57-2a9a6f1f7c10-1", "page_width": 100, "page_height": 100, "lines": [
    {"id": "a", "text": "$\\frac{1}{n}$", "type": "math", "confidence": 0.9, "cnt": [[0, 0], [9, 0], [9, 9]], "region": {}}]}]}
#: our glyph reader fills MathPix's fields and names itself
OURS = {"source": "pdfminer-docmodel", "pages": [{"page": 1, "lines": [{"text": "title", "type": "text", "confidence": 1.0, "cnt": []}]}]}


@pytest.fixture
def doc(tmp_path, monkeypatch):
    """A PDF in a folder with a second one, already read by the free lane; MathPix answers without a network."""
    pdf = tmp_path / "test.pdf"
    pdf.write_bytes(PDF)
    (tmp_path / "other.pdf").write_bytes(PDF)
    inner = ensure_doc_folder(pdf)
    assert inner == tmp_path / "test" / "test.pdf"
    (inner.parent / "test.lines.json").write_text(json.dumps(OURS))
    (inner.parent / "test.md").write_text("title\n")
    sc = Sidecar(inner)
    sc.add_fact("MODEL_BUILT"), sc.add_fact("NEEDS_VISION_OCR")
    sc.set_evidence("model_source", "pdfminer-docmodel")
    sc.save()

    def fetch(path, force=False, **_):
        base, files = path[:-4], {}
        for ext, data in (("lines.json", json.dumps(PAID)), ("md", PAID_MD), ("tex.zip", "zip")):
            Path(f"{base}.{ext}").write_text(data)
            files[ext] = f"{base}.{ext}"
        return {"status": "downloaded", "pdf_id": "id", "files": files}
    monkeypatch.setattr(mathpix_client, "fetch_mathpix", fetch)
    monkeypatch.setattr(mathpix_client, "upload_preflight", lambda *a: (True, "", ""))
    return pdf


@pytest.mark.parametrize("named", ["the PDF", "its copy in the folder"])
def test_md_after_mathpix_is_the_bought_markdown_to_the_byte(doc, named):
    commands.cmd_mathpix(doc)
    inner = doc.parent / "test" / "test.pdf"
    target = doc if named == "the PDF" else inner
    for _ in range(2):                                             # and again: it must not take the file for its own
        out = cli._with_verdict(commands.cmd_md(target), target, md=True)
        assert "Markdown from MathPix" in out
        assert (inner.parent / "test.md").read_text() == PAID_MD
    assert doc.with_suffix(".md").read_text() == PAID_MD
    assert json.loads((inner.parent / "test.lines.json").read_text()) == PAID
    assert not Sidecar(inner).has("MODEL_BUILT") and not Sidecar(inner).has("NEEDS_VISION_OCR")


def test_what_was_replaced_is_kept(doc):
    commands.cmd_mathpix(doc)
    folder = doc.parent / "test"
    assert json.loads((folder / "test.before-mathpix.lines.json").read_text()) == OURS
    assert (folder / "test.before-mathpix.md").read_text() == "title\n"


def test_a_reading_bought_earlier_is_taken_in_by_the_next_command(doc):
    """The state the owner's folder is in: bought outside, an empty reading inside, and `mathpix` is not run again."""
    mathpix_client.fetch_mathpix(str(doc))
    ensure_doc_folder(doc)
    assert (doc.parent / "test" / "test.md").read_text() == PAID_MD


def test_a_bought_reading_in_the_folder_is_never_replaced(doc):
    inner = doc.parent / "test" / "test.lines.json"
    edited = json.loads(json.dumps(PAID))
    edited["pages"][0]["lines"][0]["text"] = "corrected by hand"
    inner.write_text(json.dumps(edited))
    mathpix_client.fetch_mathpix(str(doc))
    ensure_doc_folder(doc)
    assert json.loads(inner.read_text()) == edited
    # ...but one bought just now is what the user asked for; the other is kept
    commands.cmd_mathpix(doc)
    assert json.loads(inner.read_text()) == PAID
    assert json.loads((inner.parent / "test.before-mathpix.lines.json").read_text()) == edited


def test_another_document_of_that_name_gets_nothing(doc):
    (doc.parent / "test" / "test.pdf").write_bytes(PDF + b"another")
    commands.cmd_mathpix(doc)
    assert json.loads((doc.parent / "test" / "test.lines.json").read_text()) == OURS


def test_our_own_reading_is_not_taken_for_a_bought_one(tmp_path):
    own, paid = tmp_path / "a.lines.json", tmp_path / "b.lines.json"
    own.write_text(json.dumps(OURS)), paid.write_text(json.dumps(PAID))
    assert not mathpix_client._is_mathpix_output("lines.json", str(own))
    assert mathpix_client._is_mathpix_output("lines.json", str(paid))


class _SC:
    def __init__(self, words, images, source="pdfminer-docmodel"):
        self.layers = {"md": {"words": words}}
        self.e = {"model_source": source, "page_count_text": 9, "image_count": images}

    def get_evidence(self, k, d=None):
        return self.e.get(k, d)


def test_eight_words_on_nine_pages_of_pictures_are_no_success():
    assert "mathpix" in verdict.text_in_pictures(_SC(8, 462))
    assert verdict.decide(True, False, pictures="text: ..").state == verdict.DEGRADED
    assert verdict.text_in_pictures(_SC(3000, 462)) == ""          # an illustrated paper
    assert verdict.text_in_pictures(_SC(8, 0)) == ""               # nine nearly empty pages
    assert verdict.text_in_pictures(_SC(8, 462, "mathpix")) == ""


@pytest.mark.parametrize("command", ["glyphlines", "gemmaocr --geometry-only", "gemmaocr", "gemmaocr --rebuild",
                                     "glyphscan", "glyphscan --self-taught", "visionocr", "visionocr --ingest"])
def test_no_reader_replaces_a_bought_reading_unasked(tmp_path, monkeypatch, command):
    pdf, lines, md = (tmp_path / f"x{e}" for e in (".pdf", ".lines.json", ".md"))
    pdf.write_bytes(PDF), lines.write_text(json.dumps(BOUGHT)), md.write_text(PAID_MD)
    assert commands._is_mathpix_lines(lines)
    from pdfdrill import gemma_reader
    monkeypatch.setattr(gemma_reader, "read_preflight", lambda *a, **k: (True, "", ""))
    records = tmp_path / "records.json"
    records.write_text(json.dumps([{"page": 1, "number": "1", "latex": "x", "kind": "equation"}]))
    out = {"glyphlines": lambda: commands.cmd_glyphlines(pdf),
           "glyphscan": lambda: commands.cmd_glyphscan(pdf, self_taught="self" in command),
           "visionocr": lambda: commands.cmd_visionocr(pdf, ingest=str(records) if "ingest" in command else None),
           "gemmaocr": lambda: commands.cmd_gemmaocr(pdf, geometry_only="only" in command, rebuild="rebuild" in command),
           }[command.split()[0]]()
    assert "MathPix" in out and "--force" in out, out
    assert out.exit_code == 1                                             # a script must not take it for a reading
    assert "self" not in command or f"{command} x.pdf --force" in out     # the way past it is the same command
    assert json.loads(lines.read_text()) == BOUGHT and md.read_text() == PAID_MD


def test_visionocr_with_force_writes_and_keeps_the_bought_one(tmp_path, monkeypatch):
    pdf, lines, records = (tmp_path / n for n in ("x.pdf", "x.lines.json", "records.json"))
    pdf.write_bytes(PDF), lines.write_text(json.dumps(BOUGHT))
    records.write_text(json.dumps([{"page": 1, "number": "1", "latex": "x", "kind": "equation"}]))
    monkeypatch.setattr(commands, "cmd_model", lambda *a, **k: "")
    monkeypatch.setattr(commands, "cmd_eqnums", lambda *a, **k: "")
    assert "folded 1 equation" in commands.cmd_visionocr(pdf, ingest=str(records), force=True)
    assert json.loads((tmp_path / "x.lines.mathpix.bak.json").read_text()) == BOUGHT
    assert json.loads(lines.read_text()) != BOUGHT


def test_every_command_that_writes_a_reading_keeps_the_bought_one():
    """`--force` and `model --reader glyphs` read again on request: each place that writes parks the bought one first."""
    import re
    for name in ("commands", "gemma_reader"):
        src = (Path(commands.__file__).parent / f"{name}.py").read_text(encoding="utf-8")
        writes = [m.start() for m in re.finditer(r"^ +(?:target|lines_path)\.write_text\(|write_lines\(doc, Path\(targets", src, re.M)]
        assert len(writes) >= 2
        for at in writes:
            body = src[src.rindex("\ndef ", 0, at):at]
            assert ".mathpix.bak" in body, f"{name}.py: {body[5:60]}"
