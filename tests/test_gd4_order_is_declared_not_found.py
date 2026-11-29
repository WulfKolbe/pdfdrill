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
    tool.write_text("#!/bin/sh\necho 'refused: a scan' >&2\nexit 3\n")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PDFDRILL_GLYPHDRILL4", str(tmp_path))
    lines = tmp_path / "x.lines.json"
    lines.write_text("{}")
    state, new, msg = gd4order.columns(lines, tmp_path / "x.pdf")
    assert state == "kept" and new is None and "a scan" in msg
