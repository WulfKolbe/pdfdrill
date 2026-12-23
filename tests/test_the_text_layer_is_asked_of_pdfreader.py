"""Whether a PDF has a text layer is asked of pdfreader (D-13), and of Poppler's pdftotext only where pdfreader cannot
answer. Asked of pdftotext alone, a machine without Poppler (a release under a minimal PATH) took every born page for
a scan, and the born-digital lane passed it by without a line."""
import json
import stat
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import word_boxes


def _fake(tmp_path: Path, words: list) -> Path:
    """A stand-in for `pdfreader --words FILE`: its one result line."""
    exe = tmp_path / "bin" / "pdfreader"
    exe.parent.mkdir(exist_ok=True)
    res = json.dumps({"status": "read", "page_list": [{"page": 1, "width": 612, "height": 792, "words": words}]})
    exe.write_text(f"#!{sys.executable}\nprint({res!r})\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


def _pdf(tmp_path: Path) -> Path:
    p = tmp_path / "x.pdf"
    p.write_bytes(b"%PDF-1.4\n%%EOF\n")
    return p


def test_a_born_page_has_a_text_layer_without_poppler(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path, [{"text": "From", "x0": 72, "y0": 61, "x1": 98,
                                                                    "y1": 72}])))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    assert word_boxes.has_text_layer(_pdf(tmp_path))


def test_a_scan_has_none(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path, [])))
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    assert not word_boxes.has_text_layer(_pdf(tmp_path))


def test_with_neither_reader_a_line_says_so(tmp_path, monkeypatch, capsys):
    from pdfdrill import pdfreader_info
    monkeypatch.setattr(pdfreader_info, "binary", lambda: None)
    monkeypatch.setenv("PATH", str(tmp_path / "nothing-here"))
    assert not word_boxes.has_text_layer(_pdf(tmp_path))
    assert "neither pdfreader nor Poppler's pdftotext" in capsys.readouterr().err
