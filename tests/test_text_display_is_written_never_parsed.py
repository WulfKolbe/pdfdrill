r"""A reading whose `text_display` says something else builds the same model (contracts/reading.md section 7).

`text_display` is a presentation string: a fragment of the page's LaTeX document, written and never parsed. Parsers read
`text` through `docmodel.line_content`. MathPix leaves `text` empty on four line types and puts their content in
`text_display` alone, and it states three facts of structure nowhere else (a block starts here, a heading's command, a
figure's caption); those are read from a MathPix reading only. So:

- another reader's reading: any `text_display` gives the same model;
- a MathPix reading: a `text_display` that differs in anything but those facts gives the same model.

Before this, 58 parsers read `text_display or text`, and MathPix's text_display drops the opening `\(` of a span that
starts a line: on one library document 118,333 inline formulas had no host line (inkdrill 694).
"""
import copy
import pytest
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from docmodel import main as dm_main  # noqa: E402
from docmodel.line_content import TD_ONLY, line_content, line_stated  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


def _model(lines: dict, tmp_path: Path, name: str) -> list:
    d = tmp_path / name                 # the same file name in two folders: ids and image names come from the name
    d.mkdir()
    p = d / "p.lines.json"
    p.write_text(json.dumps(lines), encoding="utf-8")
    out = dm_main.run(str(p), str(ROOT / "src" / "docmodel" / "config.json"), "t", str(d / "p.docmodel.json"), [])
    objs = out.get("objects") if isinstance(out, dict) else None
    text = json.dumps(objs if objs is not None else out, sort_keys=True, default=str)
    names = {}                          # object and anchor ids are random (core.new_id): name them by first appearance
    text = re.sub(r"\b(obj|a)_[0-9a-f]{12}\b", lambda m: names.setdefault(m.group(0), f"{m.group(1)}#{len(names)}"), text)
    return json.loads(text)


def test_another_readers_text_display_is_never_read(tmp_path):
    lines = json.loads((FIX / "ratchet-1805.01788.lines.json").read_text(encoding="utf-8"))
    # declared as a reader that states structure in fields (Gemma4, the fixture's own producer, writes MathPix's format
    # and keeps its display statements -- line_content.is_mathpix); the rule depends on the declared producer only
    lines["source"] = "pdfreader-f24b6a4-static"
    other = copy.deepcopy(lines)
    n = 0
    for pg in other["pages"]:
        for i, ln in enumerate(pg.get("lines") or []):
            if i % 2 == 0:
                ln["text_display"] = "\n\n\\section*{not on the page} \\(x\\) \\caption{nor this}"
                n += 1
    assert n > 30
    assert _model(lines, tmp_path, "a") == _model(other, tmp_path, "b")


def test_a_mathpix_reading_is_read_as_before(tmp_path):
    """MathPix states in `text_display` alone what later stages read: the `\\footnotetext{` wrapper a footnote block
    spells across its children, `\\section*{Abstract}`, `\\title{`, a hyphen its `subtype` says the break ate. So a
    MathPix line is read as before (`text_display or text`); the rule is for our own readers' text_display.
    Reading `text` for MathPix changed 1,317 objects on 12 MathPix documents (T-0216 model diff)."""
    from docmodel.line_content import scan_text
    lines = json.loads((FIX / "mathpix-pdf-route-1805.01788-p3.lines.json").read_text(encoding="utf-8"))
    assert not lines.get("source")                      # undeclared: the model takes it as MathPix's
    other = copy.deepcopy(lines)
    for pg in other["pages"]:
        for ln in pg.get("lines") or []:
            if ln.get("type") == "text" and (ln.get("text") or "").strip():
                ln["text_display"] = " words that are not on the page"
                break
    assert _model(lines, tmp_path, "a") != _model(other, tmp_path, "b")
    ln = {"type": "text", "text": "func-", "text_display": " func", "subtype": "continues_line_no_hyphen"}
    assert line_content(ln) == " func"                                   # unstamped: MathPix, or a model built before
    assert scan_text(ln, "mathpix") == scan_text(ln, None) == " func"
    assert line_content({**ln, "_own_reader": True}) == scan_text(ln, "pdfreader-f24b6a4-static") == "func-"


def test_the_four_types_mathpix_leaves_empty_are_read_from_text_display():
    """For a scan of another reader's raw line (scan_text): `text`, except the four types MathPix leaves `text` empty on."""
    from docmodel.line_content import scan_text
    other = "pdfreader-f24b6a4-static"
    assert scan_text({"type": "table_spanning_cell", "text": "", "text_display": " Semantic System "}, other) == "Semantic System"
    assert scan_text({"type": "qed_symbol", "text": "", "text_display": " \\(\\square\\)"}, other) == "\\(\\square\\)"
    assert scan_text({"type": "text", "text": "", "text_display": "\\(x\\)"}, other) == ""


def test_stated_facts_are_read_from_mathpix_only():
    ln = {"type": "section_header", "text": "2.1 Trees", "text_display": "\n\n\\subsection*{2.1 Trees}"}
    assert line_stated(ln, "mathpix") == {"block_start": True, "heading_cmd": "subsection"}
    assert line_stated(ln, None) == {"block_start": True, "heading_cmd": "subsection"}   # undeclared = MathPix
    assert line_stated(ln, "pdfreader-7601cf6-static") == {}


def test_a_mathpix_display_whose_spans_do_not_balance_gives_way_to_text():
    """MathPix's display can drop the opening `\\(` of a span that starts a line; a span read from it would run on into
    the prose. Then the line is read from `text`, whose delimiters balance (invented line)."""
    from docmodel.line_content import scan_text
    ln = {"type": "text", "text": "\\(a+b\\) is the sum of the two", "text_display": "\na+b\\) is the sum of the two"}
    assert line_content(ln) == scan_text(ln, "mathpix") == "\\(a+b\\) is the sum of the two"
    ok = {**ln, "text_display": "\n\\(a+b\\) is the sum of the two"}
    assert line_content(ok) == scan_text(ok, "mathpix") == "\n\\(a+b\\) is the sum of the two"
    both = {**ln, "text": "a+b\\) is"}                      # neither balances: as before
    assert line_content(both) == both["text_display"]


#: the three shapes MathPix writes when its display carries one span across a line break (measured on one library
#: document: 43,388 of 267,319 lines with spans, 21,694 opening halves and 21,694 closing halves; letters invented)
_SPLIT_SPAN = [
    # an opening half: the display opens the span and leaves it open, `text` closes it on this line
    ("a. b.c.d \\(\\mathrm{x y}_{i} \\leq", "a. b.c.d \\(\\mathrm{x y}_{i} \\leq\\)"),
    # its closing half: the display closes a span it never opened here, `text` opens it again
    (" \\alpha{u} \\beta{v} \\gamma{w}_{k}(\\delta{t})\\)", "\\(\\alpha{u} \\beta{v} \\gamma{w}_{k}(\\delta{t})\\)"),
    # an opening half after a block start
    ("\n\nwords of the line \\(\\mathbf{p q r}_{n} \\times", "words of the line \\(\\mathbf{p q r}_{n} \\times\\)"),
]


@pytest.mark.parametrize("display, text", _SPLIT_SPAN)
def test_a_span_mathpix_carries_across_a_line_break_is_read_per_line(display, text):
    from docmodel.line_content import scan_text
    ln = {"type": "text", "text": text, "text_display": display}
    assert line_content(ln) == scan_text(ln, "mathpix") == text
