r"""A bold accent over a bold letter is read inside the bold alphabet.

`\hat` takes the current maths family, so `\mathbf{\hat{n}}` prints the hat from the bold font and
`\hat{\mathbf{n}}` from the roman one. The reading wrote `\hat{\mathbf{n}}` for both, and a page that printed a bold hat
(Times-Bold over a Times-Bold `n`) was redrawn with a roman one. The accent glyph's own face says which was printed.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

BODY = r"""The unit normal of the wall and the field at it are related by
\[ A = \hat{\mathbf{n}} \cdot \mathbf{V} \]
and in the other convention the hat is set inside the bold alphabet,
\[ B = \mathbf{\hat{n}} \cdot \mathbf{V} \]
which prints a bold hat over the same letter."""


def _displays(tmp_path, package):
    (tmp_path / "a.tex").write_text(
        "\\documentclass{article}%s\\pagestyle{empty}\\begin{document}\n%s\n\\end{document}\n" % (package, BODY))
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    # the formula lines, however the line is typed
    return [" ".join(l["text"].split()) for p in out["pages"] for l in p["lines"] if "\\cdot" in l["text"]]


@pytest.mark.parametrize("package", [r"\usepackage{mathptmx}", ""], ids=["times", "computer-modern"])
def test_the_hat_keeps_the_face_it_was_printed_in(tmp_path, package):
    roman, bold = _displays(tmp_path, package)
    assert r"\hat{\mathbf{n}}" in roman, roman
    assert r"\mathbf{\hat{n}}" in bold, bold
