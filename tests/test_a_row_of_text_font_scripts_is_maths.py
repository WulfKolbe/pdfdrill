r"""A display row set in a text italic with text digits for scripts is maths: its scripts count as maths.

A row with fractions is kept whole when enough of it is maths. A page set `(x_{1\varepsilon} + \frac{1}{2}
x_1^2 e_{\infty 1} + ..)` with its letters in Times italic and its scripts in Times digits: only the `+` counted, the
row fell apart into `\textit{x}\textsuperscript{2}1` pieces. And the row's size is its bases', not its script digits',
which outnumber them. The glyphs are the page's (lib:5ff8fa17ee85 p7, (3.2))."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")

G = [
    ('(', 'parenleft', 'text-cm', 40, 'CMR10', 9.96, (70.05, 374.51, 73.93, 384.47), 376.45),
    ('x', 'x', 'text', 120, 'NimbusRomNo9L-Medi', 9.96, (73.92, 374.36, 78.90, 384.33), 376.45),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (78.90, 373.35, 82.58, 380.72), 374.94),
    ('ε', 'epsilon', 'text', 101, 'StandardSymL-Slant_167', 7.37, (82.58, 373.19, 85.82, 380.57), 374.94),
    ('+', 'plus', 'text-cm', 43, 'CMR10', 9.96, (88.31, 374.51, 96.06, 384.47), 376.45),
    ('2', 'two', 'text', 50, 'NimbusRomNo9L-Regu', 7.37, (98.63, 371.42, 102.32, 378.79), 373.01),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (98.63, 378.78, 102.32, 386.15), 380.37),
    ('x', 'x', 'text', 120, 'NimbusRomNo9L-ReguItal', 9.96, (103.52, 374.52, 107.94, 384.48), 376.44),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (107.94, 372.39, 111.63, 379.76), 373.98),
    ('2', 'two', 'text', 50, 'NimbusRomNo9L-Regu', 7.37, (107.97, 378.97, 111.66, 386.34), 380.56),
    ('e', 'e', 'text', 101, 'NimbusRomNo9L-Medi', 9.96, (112.15, 374.36, 116.58, 384.33), 376.44),
    ('∞', 'infinity', 'text', 165, 'StandardSymL', 7.37, (116.58, 373.26, 121.83, 380.63), 374.94),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (121.83, 373.35, 125.52, 380.72), 374.94),
    ('+', 'plus', 'text-cm', 43, 'CMR10', 9.96, (127.40, 374.51, 135.15, 384.47), 376.44),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (137.72, 378.78, 141.41, 386.15), 380.37),
    ('2', 'two', 'text', 50, 'NimbusRomNo9L-Regu', 7.37, (137.72, 371.42, 141.41, 378.79), 373.01),
    ('y', 'y', 'text', 121, 'NimbusRomNo9L-ReguItal', 9.96, (142.60, 374.52, 147.03, 384.48), 376.44),
    ('2', 'two', 'text', 50, 'NimbusRomNo9L-Regu', 7.37, (147.03, 378.97, 150.71, 386.34), 380.56),
    ('1', 'one', 'text', 49, 'NimbusRomNo9L-Regu', 7.37, (147.03, 372.39, 150.71, 379.76), 373.98),
    ('e', 'e', 'text', 101, 'NimbusRomNo9L-Medi', 9.96, (151.21, 374.36, 155.63, 384.33), 376.44),
    ('∞', 'infinity', 'text', 165, 'StandardSymL', 7.37, (155.63, 373.26, 160.89, 380.63), 374.94),
    ('2', 'two', 'text', 50, 'NimbusRomNo9L-Regu', 7.37, (160.89, 373.35, 164.58, 380.72), 374.94),
]
BARS = [(98.63, 378.94, 102.32, 378.94), (137.72, 378.94, 141.41, 378.94)]


def _line():
    gs = [dm.GlyphNode(id=f"g{i}", page=1, rect=r, text=t, cid=cid, glyphname=n, fontname="ABCDEF+" + f,
                       family=fam, size=s, tex=texmap.project(fam, n, cid, "ABCDEF+" + f),
                       matrix=(s, 0, 0, s, r[0], b))
          for i, (t, n, fam, cid, f, s, r, b) in enumerate(G)]
    rules = [dm.RuleNode(id=f"r{i}", page=1, rect=r, role="fraction") for i, r in enumerate(BARS)]
    return dm.LineNode(id="l", page=1, rect=(70.05, 371.42, 164.58, 386.34), type="text", glyphs=gs, rules=rules)


def test_the_row_is_one_formula():
    spans = _line().spans
    assert [s.kind for s in spans] == ["math"], [(s.kind, "".join(g.text for g in s.glyphs)) for s in spans]
