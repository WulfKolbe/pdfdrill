"""glyphdrill4-order is used only when declared (PDFDRILL_GLYPHDRILL4, PATH or
glyphdrill4_home); undeclared, glyphlines keeps the reader's order."""
import os
import stat

from pdfdrill import gd4order


def test_nothing_declared_keeps_the_readers_order(tmp_path, monkeypatch):
    monkeypatch.delenv("PDFDRILL_GLYPHDRILL4", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(gd4order.config, "get", lambda k, d=None: d)
    lines = tmp_path / "x.lines.json"
    lines.write_text("{}")
    state, new, _ = gd4order.columns(lines, tmp_path / "x.pdf")
    assert state == "absent" and new is None


def test_exit_3_keeps_the_readers_order(tmp_path, monkeypatch):
    tool = tmp_path / "glyphdrill4-order"
    tool.write_text("#!/bin/sh\necho 'refused, the lines are unchanged: a scan (pdffonts lists no embedded font)' >&2\nexit 3\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL4", str(tmp_path))
    lines = tmp_path / "x.lines.json"
    lines.write_text("{}")
    state, new, msg = gd4order.columns(lines, tmp_path / "x.pdf")
    assert state == "kept" and new is None and "a scan" in msg


def test_a_refusal_that_is_not_a_scan_is_named(tmp_path, monkeypatch):
    tool = tmp_path / "glyphdrill4-order"
    tool.write_text("#!/bin/sh\necho 'refused, the lines are unchanged: gs: render failed' >&2\nexit 3\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL4", str(tmp_path))
    lines = tmp_path / "x.lines.json"
    lines.write_text("{}")
    state, new, msg = gd4order.columns(lines, tmp_path / "x.pdf")
    assert state == "kept-unexpected" and new is None and "render failed" in msg


def test_a_crash_is_a_failure(tmp_path, monkeypatch):
    tool = tmp_path / "glyphdrill4-order"
    tool.write_text("#!/bin/sh\necho 'Traceback: boom' >&2\nexit 1\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL4", str(tmp_path))
    lines = tmp_path / "x.lines.json"
    lines.write_text("{}")
    state, new, msg = gd4order.columns(lines, tmp_path / "x.pdf")
    assert state == "failed" and "exit 1" in msg
