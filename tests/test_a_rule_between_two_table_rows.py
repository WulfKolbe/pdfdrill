r"""A rule of a table is no fraction bar, though it has numbers right above and right below it."""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

TABLE = r"""\begin{tabular}{lcccc}\hline
Model & Cost & First & Second & Third\\ \hline
Large & $1.00x$ & $0.4769$ & $0.5397$ & $0.3238^{*}$\\ %s
Small & $1.03x$ & $0.4839^{***}$ & $0.5483^{***}$ & $0.3276^{*}$\\ %s
Tiny & $1.12x$ & $0.4910^{***}$ & $0.5563^{***}$ & $0.3315^{***}$\\ \hline
\end{tabular}"""


def _lines(tmp_path, body):
    (tmp_path / "a.tex").write_text("\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % body)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    return dm.build(str(tmp_path / "a.pdf"))[0].lines


@pytest.mark.parametrize("rules", [(r"\cline{2-2}", r"\cline{2-2}"), (r"\hline", r"\hline"), (r"\cline{3-5}", r"\cline{1-2}")])
def test_each_row_stays_a_row(tmp_path, rules):
    """lib:4035298a0439 p6: `1.03x` over `1.12x` with the rule of one cell between them made one line of two rows."""
    got = ["".join(g.text for g in sorted(ln.glyphs, key=lambda g: g.rect[0])) for ln in _lines(tmp_path, TABLE % rules)]
    for name, cost in (("Large", "1.00x"), ("Small", "1.03x"), ("Tiny", "1.12x")):
        own = [t for t in got if name in t]
        assert len(own) == 1 and cost in own[0] and sum(n in own[0] for n in ("Large", "Small", "Tiny")) == 1, got


def test_fractions_beside_each_other_stay_fractions(tmp_path):
    lines = _lines(tmp_path, r"\[ \frac{a+b+c+d}{e+f+g+h} + \frac{a+b+c+d}{e+f+g+h} + \frac{a+b+c+d}{e+f+g+h} = \frac{1.03x}{1.12x} \]")
    assert sum(r.role == "fraction" for ln in lines for r in ln.rules) == 4
