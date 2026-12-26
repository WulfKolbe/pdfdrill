r"""The preflight token is the owner's and is in no file a session reads.

Until 2026-12-26 the token was a checksum of SKILL.md printed at its end, so any
agent that read the file could ack the gate itself, and one did for months. Owner,
2026-12-26: the token is set by the owner at a terminal and stored only as a
sha256. This holds the files a session reads to that, and `--set-token` to a person.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from pdfdrill import cli, preflight as PF  # noqa: E402

TOKEN = re.compile(r"DRILL-[0-9a-f]{8}")
FILES = [".claude/skills/pdfdrill/SKILL.md", ".claude/skills/pdfdrill/commands.yaml",
         "src/pdfdrill/skill/SKILL.md", "src/pdfdrill/skill/commands.yaml",
         "src/pdfdrill/_help_generated.txt"]


def test_no_token_in_the_skill_the_manifest_or_the_help():
    for f in FILES:
        assert not TOKEN.search((ROOT / f).read_text(encoding="utf-8")), f


def test_preflight_prints_no_token_and_tells_an_agent_not_to_ack(tmp_path, monkeypatch):
    monkeypatch.setattr(PF, "marker_dir", lambda: tmp_path)
    out = cli._do_preflight([])
    assert not TOKEN.search(out) and "PDFDRILL_NO_PREFLIGHT=1" in out
    assert "no owner token is set" in cli._do_preflight(["--ack", "DRILL-0123abcd"])


def test_set_token_is_for_a_person_at_a_terminal(tmp_path, monkeypatch):
    monkeypatch.setattr(PF, "marker_dir", lambda: tmp_path)
    monkeypatch.setattr(PF, "interactive", lambda: False)
    assert "not one. Nothing changed." in cli._do_preflight(["--set-token"])
    assert not (tmp_path / "preflight-owner.sha256").exists()
