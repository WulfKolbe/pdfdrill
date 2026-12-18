r"""A capital Greek letter shaped like a Latin one is that Latin letter: LaTeX has no `\Alpha` .. `\Zeta`.

texmap answered `\Alpha`, `\Tau` and ten more for those names in maths italic; a pdflatex check of every control word
in the table found exactly these undefined (glyphdrill4-49), and a page reading one does not compile."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")

_LATIN = {"Alpha": "A", "Beta": "B", "Chi": "X", "Epsilon": "E", "Eta": "H", "Iota": "I", "Kappa": "K", "Mu": "M",
          "Nu": "N", "Rho": "P", "Tau": "T", "Zeta": "Z"}


@pytest.mark.parametrize("name", sorted(_LATIN))
def test_the_latin_shaped_capital_is_the_latin_letter(name):
    assert texmap.project("math-italic", name, -1, "ABCDEF+CMMI10").latex == _LATIN[name]


def test_a_capital_with_its_own_shape_keeps_its_command():
    assert texmap.project("math-italic", "Lambda", -1, "ABCDEF+CMMI10").latex == r"\varLambda"
    assert texmap.project("math-italic", "Omega", -1, "ABCDEF+Times-Italic").latex == r"\Omega"
