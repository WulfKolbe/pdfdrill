"""
Preflight gate: build/cost commands from a non-interactive caller are blocked
unless PDFDRILL_NO_PREFLIGHT=1 is set or the OWNER acked with the owner's token;
read-only bootstrap commands stay open.

The token used to be a checksum printed at the end of SKILL.md, so every agent
that read the file could ack the gate itself. Owner, 2026-12-26: the token is the
owner's, set at a terminal, and stored only as a sha256 -- it is in no file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import preflight as PF


SKILL = """# pdfdrill
Some prose the LLM must read.

<!-- PREFLIGHT-TOKEN:BEGIN -->
Attestation token: DRILL-0123abcd
<!-- PREFLIGHT-TOKEN:END -->
"""


def test_render_writes_no_token_into_the_skill():
    out = PF.render_token_block(SKILL)
    assert "DRILL-" not in out and PF.TOKEN_BEGIN not in out and "prose the LLM must read" in out


def test_attest_needs_the_owners_token(tmp_path, monkeypatch):
    monkeypatch.setattr(PF, "marker_dir", lambda: tmp_path)
    monkeypatch.delenv("PDFDRILL_PREFLIGHT_TOKEN", raising=False)
    assert PF.attest("anything-at-all") is False             # no owner token set: nothing attests
    assert PF.set_owner_token("short") is False              # 8+ characters
    assert PF.set_owner_token("loom-and-shuttle") is True
    assert "loom-and-shuttle" not in (tmp_path / "preflight-owner.sha256").read_text()
    assert PF.is_attested() is False
    assert PF.attest("DRILL-0123abcd") is False              # a SKILL-style token is no longer it
    assert PF.attest("loom-and-shuttle") is True
    assert PF.is_attested() is True


def test_an_old_skill_checksum_marker_attests_nothing(tmp_path, monkeypatch):
    import json, time
    monkeypatch.setattr(PF, "marker_dir", lambda: tmp_path)
    monkeypatch.setattr(PF, "_legacy_marker_path", lambda: tmp_path / "none.json")
    monkeypatch.delenv("PDFDRILL_PREFLIGHT_TOKEN", raising=False)
    (tmp_path / ".pdfdrill-preflight.json").write_text(
        json.dumps({"token": "DRILL-0123abcd", "ts": int(time.time())}))
    PF.set_owner_token("loom-and-shuttle")
    assert PF.is_attested() is False


def test_the_env_token_is_the_owners_too(tmp_path, monkeypatch):
    monkeypatch.setattr(PF, "marker_dir", lambda: tmp_path)
    PF.set_owner_token("loom-and-shuttle")
    monkeypatch.setenv("PDFDRILL_PREFLIGHT_TOKEN", "DRILL-0123abcd")
    assert PF.is_attested() is False
    monkeypatch.setenv("PDFDRILL_PREFLIGHT_TOKEN", "loom-and-shuttle")
    assert PF.is_attested() is True


def test_gate_blocks_build_allows_bootstrap():
    assert PF.is_gated("model") and PF.is_gated("mathpix") and PF.is_gated("latex")
    assert PF.is_gated("tiddlers") and PF.is_gated("make")
    # read-only bootstrap / introspection stay open
    for cmd in ("preflight", "doctor", "help", "size", "pdfinfo", "config",
                "skill", "steps", "plan", "status"):
        assert not PF.is_gated(cmd), f"{cmd} should be exempt"


def test_env_bypass(monkeypatch):
    monkeypatch.setenv("PDFDRILL_NO_PREFLIGHT", "1")
    assert PF.enforced() is False                            # gate disabled entirely


def test_the_bundled_skill_holds_no_token():
    text = PF.skill_text()
    assert text, "no bundled SKILL.md found"
    import re
    assert not re.search(r"DRILL-[0-9a-f]{8}", text) and PF.TOKEN_BEGIN not in text


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))


# ------------------------------------ 634 fix round 1: read-only flag forms

def test_a_read_only_flag_form_of_a_gated_command_is_not_blocked(monkeypatch):
    """`model` builds and can chain a paid MathPix call, so it is gated.
    `model --ledger` refuses a stale model instead of rebuilding it, so there
    is no path from it to a spend and the attestation must not stand in front
    of a read."""
    from pdfdrill import preflight as P
    monkeypatch.delenv("PDFDRILL_NO_PREFLIGHT", raising=False)
    monkeypatch.delenv("PDFDRILL_PREFLIGHT_TOKEN", raising=False)
    monkeypatch.setattr(P, "is_attested", lambda: False)
    assert P.blocks("model", ["doc.pdf"]) is True
    assert P.blocks("model", ["doc.pdf", "--ledger"]) is False
    # a command with no read-only form is unaffected by the flag's presence
    assert P.blocks("mathpix", ["doc.pdf", "--ledger"]) is True
    # and the default (no args) keeps the old behaviour exactly
    assert P.blocks("model") is True
    assert P.blocks("status") is False
