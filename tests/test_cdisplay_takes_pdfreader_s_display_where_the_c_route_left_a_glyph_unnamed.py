r"""Rule (a): a C-route display holding \text{X}, X a non-ASCII letter, read a maths glyph it has no name for as a
letter. Where pdfreader reads a display over the same box, the splice takes pdfreader's; otherwise the C line.
Invented lines; the C route, pdfreader and the tool lookup are stand-ins."""
from pathlib import Path

from pdfdrill import cdisplay as C


def _ln(i, text, x0, y0, x1, y1, kind="math"):
    return {"id": i, "type": kind, "text": text,
            "region": {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}}


C_LINE = r"\[ \left(\text{ż} a+b=c\right) \]"
PR_LINE = r"\[ \left(\frac{a}{2}+b=c\right) \]"


def _run(monkeypatch, c_text, pr_lines):
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "stand-in")
    monkeypatch.setattr(C, "pdfreader_bin", lambda: Path("pdfreader"))
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [_ln("c1", c_text, 100, 100, 900, 200)])
    monkeypatch.setattr(C, "_pr_page", lambda pdf, page: pr_lines)
    ours = [_ln("o1", r"\[ \left( a + b \]", 100, 100, 900, 200)]     # unbalanced: ours failed the display
    data = {"pages": [{"page": 1, "lines": ours}]}
    out, n, _ = C.splice(Path("x.pdf"), data)
    return out["pages"][0]["lines"], n


def test_pdfreader_s_display_replaces_a_c_display_with_an_unnamed_glyph(monkeypatch):
    lines, n = _run(monkeypatch, C_LINE, [_ln("p1", PR_LINE, 110, 105, 890, 195)])
    assert n == 1 and lines[0]["text"] == PR_LINE
    assert lines[0]["drill"]["source"].startswith("pdfreader ")


def test_without_a_pdfreader_display_there_the_c_line_is_kept(monkeypatch):
    lines, n = _run(monkeypatch, C_LINE, [_ln("p1", "a line of words", 110, 105, 890, 195, "text")])
    assert n == 1 and lines[0]["text"] == C_LINE and lines[0]["drill"]["source"].startswith("c-route ")


def test_a_c_display_with_every_glyph_named_stays_the_c_route_s(monkeypatch):
    named = r"\[ \left(\text{if} a+b=c\right) \]"
    lines, n = _run(monkeypatch, named, [_ln("p1", PR_LINE, 110, 105, 890, 195)])
    assert lines[0]["text"] == named
