"""pdfreader reads a born-digital page first, and the glyph reader reads it when pdfreader cannot (D-13: pdfreader
replaces pdfdrill's own PDF reading; owner, 2026-12-21).

A fake binary stands in for pdfreader: it writes `<stem>.lines.json` into its working directory and prints its result
line, as pdfreader does. The tests hold the contract on every machine, with or without a built pdfreader."""
import json
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import commands

READING = {"source": "pdfreader-test", "pages": [{"page": 1, "page_width": 612, "page_height": 792,
                                                   "px_per_pt": 5.555556,
                                                   "lines": [{"type": "text", "text": "Let \\(X\\) be a curve."},
                                                             {"type": "text", "text": "Then it is."}]}]}


def _fake(tmp_path: Path, route: str = "local-stream", status: str = "read", lines: bool = True) -> Path:
    exe = tmp_path / "bin" / "pdfreader"
    exe.parent.mkdir()
    reading = json.dumps(READING) if lines else json.dumps({"pages": [{"page": 1, "lines": []}]})
    result = json.dumps({"status": status, "route": [{"page": 1, "route": route}], "requests": 0})
    exe.write_text("#!/usr/bin/env python3\nimport sys, pathlib\n"
                   f"stem = pathlib.Path(sys.argv[-1]).stem\n"
                   f"pathlib.Path(stem + '.lines.json').write_text({reading!r})\n"
                   f"print({result!r})\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    return exe


@pytest.fixture(autouse=True)
def _text_layer(monkeypatch):
    """The fake PDF has no text; the tests below are about a born-digital one."""
    from pdfdrill import word_boxes
    monkeypatch.setattr(word_boxes, "has_text_layer", lambda pdf: True)


@pytest.fixture
def pdf(tmp_path):
    p = tmp_path / "doc" / "p.pdf"
    p.parent.mkdir()
    p.write_bytes(b"%PDF-1.4\n%%EOF\n")
    return p


def test_a_born_digital_page_is_read_by_pdfreader_in_its_own_folder(tmp_path, pdf, monkeypatch):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path)))
    assert commands._write_pdfreader_lines(pdf)
    got = json.loads(commands._lines_json_path(pdf).read_text())
    assert got["source"] == "pdfreader-test"
    from pdfdrill.sidecar import blob_dir_for
    assert (blob_dir_for(pdf)[0] / "pdfreader" / "p.lines.json").exists()      # written in its own folder
    assert commands._pdfreader_route_note(pdf, "pdfreader-test").startswith("pdfreader-test (local-stream 1 page)")


def test_a_reading_from_another_pdfreader_commit_says_it_was_not_measured(tmp_path, pdf, monkeypatch):
    from pdfdrill.pdfreader_info import MEASURED_READER
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path)))
    assert commands._write_pdfreader_lines(pdf)
    assert commands._pdfreader_route_note(pdf, f"pdfreader-{MEASURED_READER}") == \
        f"pdfreader-{MEASURED_READER} (local-stream 1 page)"
    assert commands._pdfreader_route_note(pdf, "pdfreader-0000000").endswith(
        f"; NOT the measured pdfreader-{MEASURED_READER}")
    # a build kind after the commit (`-static`, `-dynamic`) is the same commit
    assert "NOT the measured" not in commands._pdfreader_route_note(pdf, f"pdfreader-{MEASURED_READER}-static")


def test_each_page_of_the_reading_names_its_image_as_pdfdrill_crops_it(tmp_path, pdf, monkeypatch):
    """pdfreader's pages name no page image; the model asks every crop by it, so a pdfreader reading gave every
    equation an empty crop. The page is named `<stem>-<NN>`, as the glyph reader names it."""
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path)))
    assert commands._write_pdfreader_lines(pdf)
    assert [p["image_id"] for p in json.loads(commands._lines_json_path(pdf).read_text())["pages"]] == ["p-01"]


def test_without_pdfreader_the_glyph_reader_is_named_and_reads(tmp_path, pdf, monkeypatch, capsys):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(tmp_path / "missing"))
    assert not commands._write_pdfreader_lines(pdf)
    assert "reading with the glyph reader" in capsys.readouterr().err
    assert not commands._lines_json_path(pdf).exists()


@pytest.mark.parametrize("route,status,lines,why", [
    ("mathpix", "read", True, "not local"),
    ("local-stream", "failed", True, "did not read"),
    ("local-stream", "read", False, "no text layer"),
])
def test_a_reading_that_is_not_local_or_not_there_is_refused(tmp_path, pdf, monkeypatch, capsys,
                                                             route, status, lines, why):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path, route, status, lines)))
    assert not commands._write_pdfreader_lines(pdf)
    assert why in capsys.readouterr().err
    assert not commands._lines_json_path(pdf).exists()


def test_an_existing_reading_is_never_displaced(tmp_path, pdf, monkeypatch):
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path)))
    commands._lines_json_path(pdf).write_text('{"source": "mathpix", "pages": []}')
    assert not commands._write_pdfreader_lines(pdf)
    assert json.loads(commands._lines_json_path(pdf).read_text())["source"] == "mathpix"


def test_a_scan_is_left_to_the_lanes_after_this_one(tmp_path, pdf, monkeypatch, capsys):
    """A PDF with no text layer is not read here: pdfreader would read it with its scan route, and the born-digital
    lane is the PDF's own text. Nothing is written; the lane says why it declines, and the caller's next lane
    decides."""
    from pdfdrill import word_boxes
    monkeypatch.setattr(word_boxes, "has_text_layer", lambda pdf: False)
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(_fake(tmp_path)))
    assert not commands._write_pdfreader_lines(pdf)
    assert not commands._lines_json_path(pdf).exists()
    from pdfdrill.sidecar import blob_dir_for
    assert not (blob_dir_for(pdf)[0] / "pdfreader").exists()
    assert "no text layer" in capsys.readouterr().err
