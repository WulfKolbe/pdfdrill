r"""A big operator printed at TEXT size in a displayed line is read at text size, its scripts beside it.

A display may set a sum the way a line of prose does: the small sign with its index at its right, `\textstyle\sum_{n}`
(2507.11259 p30 sets five such in its displays). The reading wrote a plain `\sum_{n}`, and in `\[..\]` that is the
DISPLAY sum with the `n` under it: a larger sign and its index a line lower than printed. The glyph says which it is
(`summationtext` against `summationdisplay`), as it already did for integrals.

Where TeX sets text style anyway (a fraction's numerator or denominator, `cases`, a matrix) the small sign is what
plain `\sum` prints there, and the reading keeps it plain.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

BODY = r"""The total weight of the chain is the sum over its pieces, taken one at a time,
\[ W = \textstyle\sum_{n} w_{n} + \prod_{k} c_{k} \]
while the full partition function sums over every configuration of the lattice at once,
\[ Z = \sum_{n=1}^{N} e^{-\beta E_{n}} \]
and the mean energy is the weighted average over the same configurations,
\[ U = \frac{\sum_{n} E_{n} e^{-\beta E_{n}}}{Z} \]
and the two agree in the limit of a single site."""


def _displays(tmp_path):
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % BODY)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    return [l["text"] for p in out["pages"] for l in p["lines"] if l["text"].startswith("\\[")]


def test_the_text_sum_reads_text_size_and_the_display_sum_does_not(tmp_path):
    first, second, third = _displays(tmp_path)
    assert r"{\textstyle\sum}_{n}" in first, first
    # the product in the same line is printed at text size too (\textstyle holds to the end of the display)
    assert r"{\textstyle\prod}_{k}" in first, first
    assert r"\textstyle" not in second and r"\sum" in second, second


def test_a_sum_inside_a_fraction_stays_plain(tmp_path):
    third = _displays(tmp_path)[2]
    assert r"\frac" in third and r"\sum" in third and r"\textstyle" not in third, third
