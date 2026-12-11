r"""`drill` reads a born page with the board's tools whenever they are found.

The board read born pages with pdfread, the C route and blob2tex; `pdfdrill
drill` read them with pdfminer alone, and held-out lib:8ca48a6a4709 p130 came
out with 8 unread characters on the drill and none on the board (coordinator,
2026-12-11)."""
import os
import stat

from pdfreader import pdfread_source as ps
from pdfdrill import cdisplay


def _exe(path):
    path.write_text("#!/bin/sh\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def test_pdfread_on_path_is_the_reader_when_nothing_is_asked(tmp_path, monkeypatch):
    _exe(tmp_path / "pdfread")
    monkeypatch.setenv("PATH", str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.delenv("PDFREAD", raising=False)
    monkeypatch.delenv("PDFDRILL_READER", raising=False)
    assert ps.binary() == str(tmp_path / "pdfread")
    assert ps.wanted()
    monkeypatch.setenv("PDFDRILL_READER", "pdfminer")
    assert not ps.wanted()


def test_no_pdfread_means_pdfminer(monkeypatch):
    monkeypatch.delenv("PDFDRILL_READER", raising=False)
    monkeypatch.setattr(ps, "binary", lambda: None)
    assert not ps.wanted()


def test_the_c_route_is_the_pdfread_binary_and_blob2tex_is_found_on_path(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    _exe(bin_ / "pdfread")
    _exe(bin_ / "blob2tex")
    (bin_ / "metrics-cm-v2.tsv").write_text("x\n")
    monkeypatch.setenv("PATH", str(bin_) + os.pathsep + os.environ.get("PATH", ""))
    for v in ("PDFREAD", "PDFDRILL_C_ROUTE", "PDFDRILL_BLOB2TEX", "PDFDRILL_BLOB2TEX_METRICS"):
        monkeypatch.delenv(v, raising=False)
    c, b, m = cdisplay.configured()
    assert c == bin_ / "pdfread" and b == bin_ / "blob2tex" and m == bin_ / "metrics-cm-v2.tsv"


def test_doctor_names_every_missing_tool_and_the_install(monkeypatch):
    from pdfdrill import commands, gd4order
    monkeypatch.setattr(ps, "binary", lambda: None)
    monkeypatch.setattr(cdisplay, "blob2tex", lambda: None)
    monkeypatch.setattr(gd4order, "tool", lambda: None)
    monkeypatch.delenv("PDFDRILL_C_ROUTE", raising=False)
    out = "\n".join(commands._doctor_board_tools())
    assert out.count("[MISSING]") == 4
    assert "make install" in out and "glyphdrill4_home" in out
