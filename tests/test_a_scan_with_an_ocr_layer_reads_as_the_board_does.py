r"""Plain `pdfdrill glyphscan` on a scan with its own OCR layer reads with gd3's compiled-in fonts, as the board
does (`--no-dict`); `gd3-overlay read` runs only by `--overlay` (coordinator, 2026-12-20). pdfbench measured
the overlay on 18 outside OCR-layer pages against --no-dict: acc 0.9637 -> 0.9597, insertions 123 -> 240,
inline maths 345/410 -> 126/410. Each run names its route on stderr."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdfdrill import commands as C  # noqa: E402
from pdfdrill import gd3 as GD3  # noqa: E402
from pdfdrill import probes as PROBES  # noqa: E402

_LINES = {"pages": [{"page": 1, "lines": [{"text": "a word", "type": "text"}]}]}


def _layer_scan(tmp_path, monkeypatch):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(GD3, "available", lambda: True)
    monkeypatch.setattr(PROBES, "ensure", lambda p, sc: None)
    monkeypatch.setattr(C, "_scan_with_ocr_layer", lambda p, t: True)
    from pdfdrill import ocr_router as OR
    monkeypatch.setattr(OR, "scanned_images_for", lambda p, n: True)
    sc = C.Sidecar(pdf)
    sc.set_evidence("text_layer", True)
    sc.set_evidence("pages", 1)
    sc.save()
    seen = {}

    def lines(p, refs=None, **k):
        seen["lines"] = refs
        return json.loads(json.dumps(_LINES))

    def overlay(p, out):
        seen["overlay"] = True
        return "read", {"pages": [{"page": 1, "lines": [{"text": "x", "source": "overlay-adapted"}]}]}, ""
    monkeypatch.setattr(GD3, "lines", lines)
    monkeypatch.setattr(GD3, "overlay_read", overlay)
    monkeypatch.setattr(GD3, "pick_pages", lambda *a, **k: pytest.fail("a teacher was sought"))
    monkeypatch.setattr(C, "_overlay_reads_worse", lambda p, d: "")
    return pdf, seen


def test_the_default_reads_with_the_compiled_in_fonts(tmp_path, monkeypatch, capsys):
    pdf, seen = _layer_scan(tmp_path, monkeypatch)
    out = C.cmd_glyphscan(pdf)
    assert seen == {"lines": None}, seen                       # no overlay, no dictionary
    got = json.loads(Path(C._gr_lines_target(pdf)).read_text())
    assert "a word" in json.dumps(got)
    assert got["gd3"]["mode"] == "compiled-in" and got["gd3"]["dictionary"] is False
    assert getattr(out, "exit_code", 0) == 0
    err = capsys.readouterr().err
    assert "OCR layer is not used" in err and "--overlay" in err
    assert "route: gd3" in err and "compiled-in fonts" in err


def test_the_overlay_runs_by_its_flag(tmp_path, monkeypatch, capsys):
    pdf, seen = _layer_scan(tmp_path, monkeypatch)
    C.cmd_glyphscan(pdf, overlay=True)
    assert seen == {"overlay": True}, seen
    assert "route: gd3-overlay" in capsys.readouterr().err


def test_the_cli_passes_the_flag(monkeypatch, tmp_path):
    from pdfdrill import cli
    got = {}
    monkeypatch.setattr(C, "cmd_glyphscan", lambda pdf, **k: got.update(k) or "ok")
    monkeypatch.setattr(cli, "_pdf", lambda args: tmp_path / "x.pdf")
    cli._do_glyphscan(["x.pdf", "--overlay"])
    assert got["overlay"] is True
