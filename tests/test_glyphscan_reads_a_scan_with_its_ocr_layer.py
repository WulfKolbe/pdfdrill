r"""T-0171: a scan with its own OCR text layer is read by `gd3-overlay read`.

The layer teaches gd3 (GLYPHDRILL3 8962f5b); its lines say `overlay-adapted`
(contracts/evidence.md), a line the layer filled says `ocr-layer`. When the
tool is missing or refuses (exit 3), today's route reads the page and
lines.json says why, beside `reader_fallback`'s convention.
"""
import json
import os
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

gd3 = pytest.importorskip("pdfdrill.gd3")


def _tree(tmp_path, overlay_body=None):
    """A GLYPHDRILL3 tree with stub tools: gd3, gd3-learn, gd3-overlay."""
    t = tmp_path / "gd3tree"
    (t / "build").mkdir(parents=True)
    (t / "tools").mkdir()
    for p in (t / "build" / "gd3", t / "tools" / "gd3-learn"):
        p.write_text("#!/bin/sh\nexit 0\n")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    if overlay_body is not None:
        p = t / "tools" / "gd3-overlay"
        p.write_text("#!/bin/sh\n" + overlay_body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
    return t


_DOC = {"source": "glyphdrill3", "pages": [{"page": 1, "lines": [
    {"text": "Sekundäreigenschaften", "source": "overlay-adapted"},
    {"text": "filled", "source": "ocr-layer"},
    {"text": "unlabelled"}]}]}


def test_the_overlay_reading_keeps_each_lines_source(tmp_path, monkeypatch):
    body = ("cat > \"$4\" <<'EOF'\n" + json.dumps(_DOC) + "\nEOF\n"
            "echo 'gd3-overlay: pages 1'\nexit 0\n")
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL3", str(_tree(tmp_path, body)))
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    state, doc, msg = gd3.overlay_read(pdf, tmp_path / "out")
    assert state == "read", msg
    src = [l.get("source") for l in doc["pages"][0]["lines"]]
    assert src == ["overlay-adapted", "ocr-layer", "overlay-adapted"]


def test_a_refusal_is_a_fallback_with_its_reason(tmp_path, monkeypatch):
    body = "echo 'gd3-overlay: no text layer' >&2\nexit 3\n"
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL3", str(_tree(tmp_path, body)))
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    state, doc, msg = gd3.overlay_read(pdf, tmp_path / "out")
    assert state == "refused" and doc is None
    assert "exit 3" in msg and "no text layer" in msg


def test_a_tree_without_the_tool_says_so(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL3", str(_tree(tmp_path)))
    assert gd3.overlay_tool() is None
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    state, doc, msg = gd3.overlay_read(pdf, tmp_path / "out")
    assert state == "missing" and doc is None and "gd3-overlay" in msg


def test_the_kind_is_a_page_image_under_a_text_layer(monkeypatch):
    from pdfdrill import commands
    from pdfdrill import ocr_router
    imgs = [{"page": 1, "w_pt": 595.0, "h_pt": 842.0}]
    monkeypatch.setattr(ocr_router, "_images_and_page_size",
                        lambda pdf: (imgs, 595.0, 842.0))
    assert commands._scan_with_ocr_layer("x.pdf", True)
    assert not commands._scan_with_ocr_layer("x.pdf", False)
    imgs[0]["h_pt"] = 400.0                     # a figure, not the page
    assert not commands._scan_with_ocr_layer("x.pdf", True)


def test_without_the_evidence_the_fonts_say_there_is_text(monkeypatch):
    from pdfdrill import commands
    from pdfdrill import ocr_router
    monkeypatch.setattr(ocr_router, "_images_and_page_size",
                        lambda pdf: ([{"page": 1, "w_pt": 455.0, "h_pt": 672.0}],
                                     455.0, 672.0))
    monkeypatch.setattr(ocr_router, "font_names_for", lambda pdf: ["Times"])
    assert commands._scan_with_ocr_layer("x.pdf", None)
    monkeypatch.setattr(ocr_router, "font_names_for", lambda pdf: [])
    assert not commands._scan_with_ocr_layer("x.pdf", None)


def test_the_overlay_reading_names_the_tree_that_read_it(tmp_path, monkeypatch):
    """79f5fbd2 named the tree in the gd3 route's reading (gd3.home, gd3.found_by); the overlay route wrote
    neither, so a reading of lib:6ae3b9a1c24f p11 by the undeclared ~/GLYPHDRILL3 could not say which tree."""
    import json
    from pdfdrill import commands as C
    t = _tree(tmp_path, "exit 0\n")
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL3", str(t))
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    C._write_overlay_reading(pdf, C.Sidecar(pdf), json.loads(json.dumps(_DOC)), "", 1.0)
    prov = json.loads(Path(C._gr_lines_target(pdf)).read_text())["gd3"]
    assert prov["home"] == str(t) and prov["found_by"] == "declared"
