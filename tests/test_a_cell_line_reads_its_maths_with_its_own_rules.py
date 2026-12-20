r"""Each line of a table cell reads its maths with its own line's rules, not with every rule in the cell.

arxiv.2407.03203 p21 sets a proof in one cell of a ruled table, a paragraph whose lines hold `\frac{d}{dx}
\int_a^x f'(t)\,dt` and `\int_a^b \frac{d}{dx} ...`. The cell re-read each line's maths on a line node carrying
the rules of ALL its lines: a fraction bar of another line, which no glyph of this one stands around, made the
structure pass refuse, and the flat fallback wrote `ddx \int ax`. Every `\int_a^b` of the cell, with no bar of its
own, read `\int ab` the same way. The page's own lines read all of them right.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

TABLE = r"""\begin{tabular}{|p{1.6cm}|p{9cm}|}\hline
Name & a theorem of calculus\\ \hline
Proof & Since $f$ is differentiable on $[a,b]$, it is continuous on $[a,b]$. By the second fundamental
theorem we have $\frac{d}{dx}\int_a^x f'(t)\,dt = f'(x)$ for all $x$ in the interval. Integrating both sides
from $a$ to $b$ we get $\int_a^b \frac{d}{dx}\int_a^x f'(t)\,dt\,dx = \int_a^b f'(x)\,dx$, and the left side
of this equation is equal to $\int_a^b f'(x)\,dx$, which proves the result.\\ \hline
Commit & 3ce43c18\\ \hline
\end{tabular}"""


def test_the_cells_fractions_and_limits_keep_their_structure(tmp_path):
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % TABLE)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    cells = [l["text"] for p in out["pages"] for l in p["lines"] if l.get("type") == "simple_cell"]
    proof = [t for t in cells if "differentiable" in t]
    assert proof, cells
    text = proof[0]
    assert "ddx" not in text and r"\int ab" not in text and r"\int ax" not in text, text
    assert text.count(r"frac{d}{dx}") == 2 and r"\int_{a}^{b}" in text, text
