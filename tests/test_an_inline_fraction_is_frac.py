r"""Inside `$..$` a `\tfrac` is written `\frac`: inline maths is text style already, so the two set the same, and the
source and the reference write `\frac`. A display keeps the `\tfrac` its measured numerals call for."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def test_inline():
    assert dm._inline_frac(r"where $p = \tfrac{1}{3}$, and $q = \tfrac{2}{3}$") == \
        r"where $p = \frac{1}{3}$, and $q = \frac{2}{3}$"


def test_a_display_keeps_it():
    assert dm._inline_frac(r"\[ x = \tfrac{1}{3} \]") == r"\[ x = \tfrac{1}{3} \]"


def test_an_escaped_dollar_is_no_maths():
    assert dm._inline_frac(r"costs \$5 and $\tfrac{a}{b}$") == r"costs \$5 and $\frac{a}{b}$"
