r"""A printed radical `√` becomes `\sqrt` only when a radicand follows.

A garbled reading wrote `√√52`; mapped to `\sqrt \sqrt 52`, the outer root
took a macro for its argument and xelatex stopped the whole document
("Missing { inserted"). A radical with nothing to take is the sign itself,
`\surd`. All content here is invented.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docops.projectors.latex_pipeline import sanitize_math   # noqa: E402


def test_a_radical_keeps_its_radicand():
    assert sanitize_math("x=√2") == r"x=\sqrt 2"
    assert sanitize_math("√{ab}") == r"\sqrt {ab}"


def test_a_radical_with_nothing_to_take_is_the_sign():
    assert sanitize_math("y=√√7") == r"y=\surd \sqrt 7"
    assert sanitize_math("a√").rstrip() == r"a\surd"


@pytest.mark.skipif(not shutil.which("xelatex"), reason="xelatex not installed")
def test_it_compiles(tmp_path):
    body = sanitize_math("y=-3√√7+a√")
    (tmp_path / "t.tex").write_text("\\documentclass{article}\\usepackage{amsmath}\\begin{document}\\("
                                    + body + "\\)\\end{document}\n")
    r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "t.tex"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-800:]
