r"""
T-0171, the pdfdrill side: `glyphscan --self-taught` (and `drill
--self-taught` on a scan) reads with gd3 and NO reader at read time.

Interface agreed with glyphdrill3-f3 (2026-11-27): `gd3-learn self PDF -o
OUT.trees`, exit 0 written, 3 refused ("refused: labels N, LOO X"), nothing
written then. What these tests hold: the model lane is never called on this
path; a teacher reading already on disk still teaches; a refusal is
remembered; the exit codes map as agreed.
"""
import json
import os
import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from pdfdrill import gd3 as GD3
from pdfdrill import commands as C
from pdfdrill import probes as PROBES


def _tool(tmp_path, code, stderr, writes):
    tool = tmp_path / "gd3-learn"
    body = ["#!/usr/bin/env python3", "import sys",
            "a = sys.argv; out = a[a.index('-o') + 1]"]
    if writes:
        body.append("open(out, 'w').write('S self-taught\\n')")
    body += [f"sys.stderr.write({stderr!r} + '\\n')", f"sys.exit({code})"]
    tool.write_text("\n".join(body) + "\n")
    tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    return tool


@pytest.mark.parametrize("code,writes,state", [(0, True, "learned"), (3, False, "rejected"),
                                               (2, False, "failed")])
def test_the_exit_codes_map_as_agreed(monkeypatch, tmp_path, code, writes, state):
    tool = _tool(tmp_path, code, "refused: labels 51, LOO 0.66" if code == 3 else "ok", writes)
    monkeypatch.setattr(GD3, "learn_tool", lambda: tool)
    out = tmp_path / "d.trees"
    got, msg = GD3.learn_self(tmp_path / "x.pdf", out)
    assert got == state
    assert out.is_file() == (state == "learned")
    assert not out.with_suffix(".part").exists()
    if code == 3:
        assert msg == "refused: labels 51, LOO 0.66"


def _scan(tmp_path, monkeypatch):
    pdf = tmp_path / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    monkeypatch.setattr(GD3, "available", lambda: True)
    monkeypatch.setattr(PROBES, "ensure", lambda p, sc: None)
    sc = C.Sidecar(pdf)
    sc.set_evidence("text_layer", False)
    sc.set_evidence("pages", 3)
    sc.save()
    from pdfdrill import gemma_reader as GR

    def no_reader(*a, **k):
        raise AssertionError("the model lane was called")
    monkeypatch.setattr(GR, "fetch_gemma", no_reader)
    monkeypatch.setattr(GD3, "pick_pages", lambda *a, **k: [1, 2, 3])
    reading = {"pages": [{"page": 1, "lines": [{"text": "a word", "source": "self-taught"}]}]}
    seen = {}

    def fake_lines(p, refs=None, **k):
        seen["refs"] = refs
        return json.loads(json.dumps(reading))
    monkeypatch.setattr(GD3, "lines", fake_lines)
    return pdf, sc, seen


def test_an_accepted_self_taught_dictionary_reads_the_scan(monkeypatch, tmp_path):
    pdf, sc, seen = _scan(tmp_path, monkeypatch)

    def learned(p, out):
        out.write_text("S self-taught\n")
        return "learned", "gd3-learn self: 912 labels, LOO 0.94"
    monkeypatch.setattr(GD3, "learn_self", learned)
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert "taught by the document itself" in out, out
    assert seen["refs"] is not None and seen["refs"].is_file()
    assert json.loads(Path(C._gr_lines_target(pdf)).read_text())["pages"][0]["lines"][0]["text"] == "a word"


def test_a_refusal_is_remembered_and_not_retried(monkeypatch, tmp_path):
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    calls = {"n": 0}

    def refused(p, out):
        calls["n"] += 1
        return "rejected", "refused: labels 51, LOO 0.66"
    monkeypatch.setattr(GD3, "learn_self", refused)
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert "refused by gd3-learn" in out and seen["refs"] is None, out
    assert GD3.self_refused_path(sc.blob_dir, pdf).is_file()
    out2 = C.cmd_glyphscan(pdf, self_taught=True)
    assert calls["n"] == 1 and "refused before" in out2


@pytest.mark.parametrize("mode", ["self_taught", "hybrid"])
@pytest.mark.parametrize("state, word, exit_code", [("failed", "failed", 1), ("rejected", "refused", 0)])
def test_a_reading_without_its_dictionary_says_so_on_the_page(monkeypatch, tmp_path, mode, state, word, exit_code):
    """arXiv 1304.3523 p17: gd3-learn failed, the exit code was 0 and only the report had a line about it."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    monkeypatch.setattr(GD3, "learn_self", lambda p, out: (state, "no page could be read"))
    out = C.cmd_glyphscan(pdf, **{mode: True})
    assert getattr(out, "exit_code", 0) == exit_code, out
    doc = json.loads(Path(C._gr_lines_target(pdf)).read_text())
    assert doc["gd3"]["dictionary_state"] == word and "no page could be read" in doc["gd3"]["dictionary_note"]
    note = "read without its dictionary: gd3-learn failed" if state == "failed" else None
    assert doc["pages"][0].get("reader_note") == note            # a refusal is an answer, no defect of the page


def _teacher(sc, pdf):
    teacher = GD3.reading_path(sc.blob_dir, pdf)
    teacher.parent.mkdir(parents=True, exist_ok=True)
    teacher.write_text(json.dumps({"source": "gemma", "pages": [
        {"page": 1, "page_width": 2125, "lines": [{"text": "x"}]}]}))
    return teacher


def test_self_taught_never_uses_a_teacher_on_disk(monkeypatch, tmp_path):
    """Audit A07: --self-taught FAILS CLOSED. A teacher reading on disk does
    not teach; `gd3-learn self` does, or nothing does."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    _teacher(sc, pdf)
    monkeypatch.setattr(GD3, "learn", lambda *a: pytest.fail("a teacher taught"))
    calls = {"n": 0}

    def learned(p, out):
        calls["n"] += 1
        out.write_text("L doc 0.1\nS self-taught\nR doc 0 A e\n")
        return "learned", "ok"
    monkeypatch.setattr(GD3, "learn_self", learned)
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert calls["n"] == 1 and "teacher:" not in out, out
    assert seen["refs"] == GD3.self_trees_path(sc.blob_dir, pdf)


def test_a_teachers_dictionary_is_not_read_under_self_taught(monkeypatch, tmp_path):
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    GD3.trees_path(sc.blob_dir, pdf).write_text("L doc 0.1\nR doc 0 A e\n")
    monkeypatch.setattr(GD3, "learn_self", lambda p, out: ("rejected", "refused: labels 9, LOO 0.1"))
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert seen["refs"] is None, out


def test_an_unmarked_dictionary_is_never_used(monkeypatch, tmp_path):
    """A file at the self-taught path that does not say `S self-taught` is
    not read with, and is learned again."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    GD3.self_trees_path(sc.blob_dir, pdf).write_text("L doc 0.1\nR doc 0 A e\n")

    def unmarked(p, out):
        out.write_text("L doc 0.1\nR doc 0 A e\n")
        return "learned", "ok"
    monkeypatch.setattr(GD3, "learn_self", unmarked)
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert seen["refs"] is None and "NOT marked self-taught" in out, out


def test_hybrid_keeps_the_teacher(monkeypatch, tmp_path):
    """Today's behaviour, now under --hybrid: a teacher on disk teaches and
    nothing is read for it."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    _teacher(sc, pdf)

    def learn(p, reading, out):
        out.write_text("dict\n")
        return "learned", "ok"
    monkeypatch.setattr(GD3, "learn", learn)
    monkeypatch.setattr(GD3, "learn_self", lambda *a: pytest.fail("self-taught not needed"))
    out = C.cmd_glyphscan(pdf, hybrid=True)
    assert "teacher:" in out and seen["refs"] is not None, out


def test_a_new_gd3_does_not_trust_an_old_refusal(monkeypatch, tmp_path):
    """Audit A08: dictionaries and refusals are keyed by the PDF and the gd3
    that learned them (commit, or its programs' sha256, plus data sums)."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    monkeypatch.setattr(GD3, "identity", lambda: "aaaaaaaaaaaa")
    old = GD3.self_refused_path(sc.blob_dir, pdf)
    old.write_text("refused: labels 9, LOO 0.1\n")
    monkeypatch.setattr(GD3, "identity", lambda: "bbbbbbbbbbbb")
    assert GD3.self_refused_path(sc.blob_dir, pdf) != old
    calls = {"n": 0}

    def refused(p, out):
        calls["n"] += 1
        return "rejected", "refused: labels 9, LOO 0.1"
    monkeypatch.setattr(GD3, "learn_self", refused)
    C.cmd_glyphscan(pdf, self_taught=True)
    assert calls["n"] == 1


def test_the_reading_records_learning_and_reading_seconds(monkeypatch, tmp_path):
    """A23: seconds_learn (once per document) apart from seconds_read."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)

    def learned(p, out):
        out.write_text("S self-taught\n")
        return "learned", "ok"
    monkeypatch.setattr(GD3, "learn_self", learned)
    C.cmd_glyphscan(pdf, self_taught=True)
    prov = json.loads(Path(C._gr_lines_target(pdf)).read_text())["gd3"]
    assert prov["mode"] == "self-taught" and prov["self_taught"] is True
    assert isinstance(prov["seconds_learn"], float) and isinstance(prov["seconds_read"], float)


def test_without_the_flag_nothing_changes(monkeypatch, tmp_path):
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    monkeypatch.setattr(GD3, "learn_self", lambda *a: pytest.fail("self-taught without the flag"))
    from pdfdrill import vision_router as VR
    monkeypatch.setattr(VR, "cost_of", lambda task: ("makora", "metered"))
    out = C.cmd_glyphscan(pdf)
    assert "NO FREE READER" in out and seen["refs"] is None


def test_status_does_not_advise_boxes_over_a_gd3_reading(monkeypatch, tmp_path):
    """`drill --self-taught` on US6100897A p18 read 210 lines with text and
    then ended with `Lane [free]: ... gemmaocr --geometry-only`, advice that
    would write boxes without words over that reading."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    sc = C.Sidecar(pdf)
    sc.set_evidence("glyphscan_lines", 210)
    sc.set_evidence("glyphscan_dictionary", True)
    sc.add_fact(C.SIZE_KNOWN)
    sc.save()
    Path(C._gr_lines_target(pdf)).write_text('{"pages": [{"page": 1, "lines": [{"text": "x"}]}]}')
    out = C.cmd_status(pdf)
    assert "read by gd3" in out and "geometry-only" not in out, out


def _drill_with(monkeypatch, tmp_path, flag):
    """`drill <flag>` on a scan whose glyphscan writes no text; every other
    step stubbed. Returns (report text, the lanes that ran)."""
    from pdfdrill import cli as CLI
    from pdfdrill import ocr_router as OR2
    from types import SimpleNamespace
    d = tmp_path / "scan"
    d.mkdir()
    pdf = d / "scan.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    ran = []
    for name in ("cmd_size", "cmd_fonts", "cmd_abstract", "cmd_toc", "cmd_md",
                 "cmd_model", "cmd_geometry", "cmd_inspect", "cmd_status"):
        monkeypatch.setattr(C, name, lambda *a, _n=name, **k: (ran.append(_n), f"{_n} ok")[1])
    monkeypatch.setattr(C, "cmd_gemmaocr", lambda *a, **k: (ran.append("cmd_gemmaocr"), "lane ran")[1])

    def gs(p, self_taught=False, hybrid=False, **k):
        ran.append(f"glyphscan self={self_taught} hybrid={hybrid}")
        sc = C.Sidecar(p)
        sc.set_evidence("glyphscan_lines", 0)
        sc.save()
        return "no line carries text"
    monkeypatch.setattr(C, "cmd_glyphscan", gs)
    monkeypatch.setattr(GD3, "available", lambda: True)
    dec = SimpleNamespace(lane="geometry", cost="free", underlay=None, command="pdfdrill gemmaocr x --geometry-only")
    monkeypatch.setattr(OR2, "route_for_sidecar", lambda sc: dec)
    monkeypatch.setattr(OR2, "format_decision", lambda dec, name: f"{name}: scan → geometry")
    monkeypatch.setattr(OR2, "free_reading_for", lambda dec: None)
    try:
        out = CLI._do_drill([str(pdf), flag])
    except SystemExit:
        out = ""
    return str(getattr(out, "text", out)), ran


def test_drill_self_taught_with_no_text_runs_no_other_lane(monkeypatch, tmp_path):
    """Audit A07, at cli.py's "the lane above runs as before": on a free lane
    that lane could be a model. --self-taught reports NO READING and stops."""
    out, ran = _drill_with(monkeypatch, tmp_path, "--self-taught")
    assert "glyphscan self=True hybrid=False" in ran, ran
    assert "cmd_gemmaocr" not in ran and "cmd_model" not in ran, ran
    assert "NO READING" in out, out


def test_drill_hybrid_falls_back_to_the_routed_lane(monkeypatch, tmp_path):
    out, ran = _drill_with(monkeypatch, tmp_path, "--hybrid")
    assert "glyphscan self=False hybrid=True" in ran and "cmd_gemmaocr" in ran, ran


def test_a_reading_with_no_text_still_reports_its_seconds(monkeypatch, tmp_path):
    """A23 where nothing is written: a refused scan whose compiled-in reading
    has no text (17bb) still says what learning and reading cost."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    monkeypatch.setattr(GD3, "learn_self", lambda p, out: ("rejected", "refused: labels <= 434"))
    empty = {"pages": [{"page": 1, "lines": [{"text": "", "type": "text"}] * 3}]}
    monkeypatch.setattr(GD3, "lines", lambda *a, **k: json.loads(json.dumps(empty)))
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert "NO LINE CARRIES TEXT" in out and "Learning" in out and "reading" in out, out


def test_a_cleaner_that_failed_is_on_the_page_on_stderr_and_in_the_exit_code(monkeypatch, tmp_path, capsys):
    """GD3_CLEAN=/bin/false: gd3 reads the raw page, says so on stderr and exits 0 (glyphdrill4-49, 2026-12-13)."""
    read = GD3.lines                     # `_scan` puts a fake in its place
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    monkeypatch.setattr(GD3, "lines", read)
    gd3 = tmp_path / "gd3"
    said = "gd3: scan.pdf page 2: GD3_CLEAN /bin/false not used (exit 1): the raw page is read"
    doc = {"pages": [{"page": n, "lines": [{"text": "word", "type": "text", "region": {}}]} for n in (1, 2)]}
    gd3.write_text("#!/usr/bin/env python3\nimport sys\n"
                   "sys.stderr.write('gd3: scan.pdf page 1: cleaned by GD3_CLEAN (x)\\n%s\\n')\nprint(%r)\n" % (said, json.dumps(doc)))
    gd3.chmod(0o755)
    monkeypatch.setattr(GD3, "binary", lambda: gd3)
    monkeypatch.setattr(GD3, "learn_self", lambda p, out: ("rejected", "refused: labels <= 434"))
    out = C.cmd_glyphscan(pdf, self_taught=True)
    assert getattr(out, "exit_code", 0) == 1, out
    err = capsys.readouterr().err
    assert said in err and "cleaned by" not in err
    made = [json.loads(f.read_text()) for f in tmp_path.rglob("*lines.json")]
    notes = {p["page"]: p.get("reader_note") for d in made for p in d["pages"]}
    assert "raw page is read" in notes[2] and notes[1] is None
    assert [p.get("cleaner_failed") for p in made[0]["pages"]] == [None, True]
    assert not GD3.self_refused_path(sc.blob_dir, pdf).exists()     # a refusal learned from raw pages is not remembered


def test_gd3_s_own_mark_and_a_failed_self_taught_step_are_on_the_page(monkeypatch, tmp_path):
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    line = {"text": "word", "type": "text", "region": {}}
    doc = {"pages": [{"page": 1, "lines": [line]}, {"page": 2, "lines": [line], "cleaner_failed": True}]}
    monkeypatch.setattr(GD3, "lines", lambda *a, **k: json.loads(json.dumps(doc)))
    monkeypatch.setattr(GD3, "learn_self", lambda p, out: ("failed", "gd3-learn self exit 1"))
    assert C.cmd_glyphscan(pdf, self_taught=True).exit_code == 1
    pages = [json.loads(f.read_text()) for f in tmp_path.rglob("*lines.json")][0]["pages"]
    assert [p.get("cleaner_failed") for p in pages] == [None, True] and all(p["self_taught_failed"] is True for p in pages)


@pytest.mark.parametrize("code, marked", [(3, False), (2, True), (None, True)])
def test_a_refusal_is_an_answer_and_a_crash_or_a_missing_tool_is_a_failure(monkeypatch, tmp_path, code, marked):
    """gd3-learn's exit 3 (too few glyphs for a dictionary): exit 0, no page marked, the document says `refused`.
    The reading is written either way."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    tool = None if code is None else _tool(tmp_path, code, "refused: labels 51, LOO 0.66", False)
    monkeypatch.setattr(GD3, "learn_tool", lambda: tool)
    doc = {"pages": [{"page": 1, "lines": [{"text": "word", "type": "text", "region": {}}]}]}
    monkeypatch.setattr(GD3, "lines", lambda *a, **k: json.loads(json.dumps(doc)))
    out = C.cmd_glyphscan(pdf, self_taught=True)
    made = json.loads(next(tmp_path.rglob("*lines.json")).read_text())
    assert getattr(out, "exit_code", 0) == int(marked), out
    assert made["pages"][0].get("self_taught_failed", False) is marked and ("reader_note" in made["pages"][0]) is marked
    assert made["gd3"]["dictionary_state"] == ("failed" if marked else "refused")


@pytest.mark.parametrize("code, writes", [(0, True), (3, False)])
def test_what_was_learned_from_raw_pages_is_neither_kept_nor_remembered(monkeypatch, tmp_path, capsys, code, writes):
    """GLYPHDRILL3 e752fb4: the cleaner failed while gd3-learn read, and its exit code says nothing of it."""
    pdf, sc, seen = _scan(tmp_path, monkeypatch)
    said = "gd3-learn: cleaner failed on 1 of 3 pages, read raw: 2"
    tool = _tool(tmp_path, code, said + "\ngd3-learn: refused: labels 51", writes)
    monkeypatch.setattr(GD3, "learn_tool", lambda: tool)
    doc = {"pages": [{"page": 1, "lines": [{"text": "word", "type": "text", "region": {}}]}]}
    monkeypatch.setattr(GD3, "lines", lambda *a, **k: json.loads(json.dumps(doc)))
    out = C.cmd_glyphscan(pdf, self_taught=True)
    made = json.loads(next(tmp_path.rglob("*lines.json")).read_text())
    assert out.exit_code == 1 and made["pages"][0]["self_taught_failed"] is True and said in made["gd3"]["dictionary_note"]
    assert said in capsys.readouterr().err
    assert not GD3.self_trees_path(sc.blob_dir, pdf).exists() and not GD3.self_refused_path(sc.blob_dir, pdf).exists()
