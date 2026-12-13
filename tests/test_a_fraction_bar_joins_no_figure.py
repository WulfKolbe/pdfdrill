"""A formula above a drawing keeps its signs: its fraction bar is no line of the drawing (lib:265db6b0a169 p110)."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

DRAWING = r"\noindent\pdfliteral{q 1 0 0 1 0 -%d cm " + " ".join(
    f"{x} -14 m {x + 8} 14 l {x + 16} -14 l {x + 8} -6 l h f" for x in range(0, 200, 20)) + " Q}"


@pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")
@pytest.mark.parametrize("drawing", ["", DRAWING % 5, DRAWING % 10])
def test_the_formula_above_a_drawing_is_whole(tmp_path, drawing):
    body = r"\noindent The solutions of the equation are found to be these, for every $m$:\par\noindent" \
           r"$\displaystyle P(x)=(1-x)^{m/2}\frac{d^m}{dx^m}Q(x)$\par\vskip6pt " + drawing
    (tmp_path / "a.tex").write_text("\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % body)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    page = dm.build(str(tmp_path / "a.pdf"))[0]
    assert bool(page.diagrams) == bool(drawing)
    row = next(ln for ln in page.lines if any(r.role == "fraction" for r in ln.rules))
    names = [g.glyphname for g in row.glyphs]
    assert "minus" in names and "slash" in names


def test_a_bar_among_drawn_shapes_is_the_drawing_s():
    bar, curve, rule = (100.0, 50.0, 120.0, 50.4), (110.0, 55.0, 118.0, 63.0), (90.0, 40.0, 130.0, 40.4)
    assert dm._among_curves(bar, [rule, curve], 10.0)
    assert not dm._among_curves(bar, [rule, (110.0, 70.0, 118.0, 78.0)], 10.0)


def _row(*signs):
    """(character, font, x, y) as glyphs of ten points, all inside one figure"""
    from pdfreader import texmap as T
    return [dm.GlyphNode(id=f"{t}{x}", page=1, rect=(x, y - 2, x + 5, y + 8), text=t, cid=0, glyphname=None, fontname="A+" + font,
                         family=T.family_of(font), size=10.0, tex=T.UNKNOWN, matrix=(10, 0, 0, 10, x, y), stream=n, upright=True)
            for n, (t, font, x, y) in enumerate(signs)]


BODY = [("w", "NimbusRomNo9L-Regu", 500 + 6 * k, 900) for k in range(9)]


@pytest.mark.parametrize("signs, want", [
    # lib:24ebb7777b90 p263: `[T]_B`
    ([("[", "CMR10", 10, 50), ("T", "CMR10", 15, 50), ("]", "CMR10", 20, 50)], "[T]"),
    # lib:6e29eb223a57 p8: `<|im_..`
    ([(c, "TimesNewRomanPS-BoldMT", 10 + 5 * k, 50) for k, c in enumerate("<|im_s")], "<|im_s"),
    # lib:912a9f170ecc p1: `J = r \times p`
    ([("J", "KaTeX_Math-Italic", 10, 50), ("=", "KaTeX_Main-Regular", 18, 50), ("r", "KaTeX_Math-Italic", 26, 50)], "J=r"),
    # 2404.02905 p8: signs whose font names no character
    ([("\ufffd", "Helvetica", 10, 50), ("=", "Helvetica", 15, 50), ("(cid:7)", "Helvetica", 20, 50), ("a", "CMR10", 10, 90)], "=a"),
    # a mark far from any label, and a drawn row of dashes that begins at one
    ([("a", "CMR10", 10, 50), ("*", "CMR10", 40, 50)], "a"),
    ([("a", "CMR10", 10, 50)] + [("−", "CMSY10", 15 + 5 * k, 50) for k in range(5)], "a")])
def test_a_row_inside_a_figure_keeps_its_signs(signs, want):
    kept = dm._outside_figures(_row(*signs, *BODY), [(0, 0, 200, 200)])
    assert "".join(g.text for g in kept if g.rect[1] < 200) == want
