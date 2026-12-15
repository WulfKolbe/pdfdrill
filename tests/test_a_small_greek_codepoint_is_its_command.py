r"""A glyph named by a small Greek letter's code point is that letter's command (lib:a5bfafbb1e44 p8: STIX names
its Greek `uni03C8`, and the reading wrote `ψ_{so}(θ)`). Each symbol form in Unicode's own sense: U+03D5 ϕ is
`\phi`, U+03C6 φ is `\varphi`; U+03B5 ε is `\varepsilon`, U+03F5 ϵ is `\epsilon`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("name, tex", [
    ("uni03C8", r"\psi"), ("uni03B8", r"\theta"), ("uni03D1", r"\vartheta"), ("uni03D5", r"\phi"),
    ("uni03C6", r"\varphi"), ("uni03B5", r"\varepsilon"), ("uni03F5", r"\epsilon"), ("uni03C2", r"\varsigma"),
    ("uni03BF", "o"), ("uni0393", r"\Gamma"),
])
def test_the_code_point_names_the_letter(name, tex):
    assert texmap.unicode_latex(name) == tex
