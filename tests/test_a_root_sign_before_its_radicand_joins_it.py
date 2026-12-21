r"""A root sign set aside from the line's runs rejoins the radicand that stands right after it.

A radical is not projected on its own: it is held out of run-building, so that a sign hanging from another row cannot
split a word, and then rejoins the maths run it abuts. The gap was measured from the sign's LEFT edge to a glyph's
RIGHT edge only. A sign stands before its radicand, its right edge on the radicand's left: in a line of prose
`$\sqrt{-P\widetilde{Q}}$` (a taller `radicalBig` sign, because of the tilde) measured 18.5pt from its own run, stayed
alone, and read `\overline{-P\widetilde{Q}}` with an empty `\sqrt{}` at the end of the line.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

BODY = r"""For two conformal points $P, Q$ the number $\sqrt{-P\,\widetilde{Q}} = |p - q|/\sqrt{2}$ is their
distance, and we use it throughout the rest of this section without further comment."""


def test_the_sign_and_its_bar_read_one_root(tmp_path):
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % BODY)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    text = " ".join(l["text"] for p in out["pages"] for l in p["lines"])
    assert r"\overline" not in text and r"\sqrt{}" not in text, text
    assert r"\sqrt{-P" in text and r"\sqrt{2}" in text, text


DISPLAY = r"""Both the full and the residual class are measured at their own scale,
\[ \sqrt{\frac{d_{\mathrm{full}}}{n_G}} \qquad \sqrt{\frac{d_{\mathrm{res}}}{n_G}} \]
and the second is the smaller one by construction."""


def test_a_root_over_a_fraction_keeps_its_vinculum_and_its_fraction(tmp_path):
    r"""Joined to its radicand, a sign that draws its vinculum over a fraction was paired with the FRACTION's bar by
    the pass for roots without a vinculum (arxiv.2605.12061 p27): the vinculum was left over and both roots read
    flat, `\sqrt dfullnG`."""
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % DISPLAY)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    text = " ".join(l["text"] for p in out["pages"] for l in p["lines"])
    assert text.count("\\sqrt{\\") == 2 and text.count("frac{d_") == 2, text
    assert r"\overline" not in text and r"\sqrt{}" not in text, text


INLINE = r"""Each step of the walk is bounded, since $\|\Phi(j\delta) - \Phi((j-1)\delta)\| \leq 4\pi\sqrt{\frac{K_\Phi}{\delta}}$
holds for every index, and we sum over all of them in the next step of the argument."""


def test_a_root_over_a_text_fraction_stands_on_the_row(tmp_path):
    r"""A root over a text-style fraction has no glyph on the row; it took the numerator's place and size and hung
    as a script of the sign before it (arxiv.2306.03667 p10's `4\pi^{\sqrt{\dfrac{K_\Phi}{\delta}}}`)."""
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % INLINE)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    text = " ".join(l["text"] for p in out["pages"] for l in p["lines"])
    assert "frac{K_{\\Phi}}{\\delta}" in text, text
    assert "\\pi\\sqrt{" in text and "\\pi^{" not in text, text
