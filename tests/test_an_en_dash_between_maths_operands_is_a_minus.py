r"""A word processor's face has no minus: its text layer gives an en dash where the formula subtracts. In maths
the dash beside an operand, or alone in a script, is `-`; a range between figures keeps the page's dash."""
import pytest

from pdfreader.docmodel_six import _en_dash_minus


@pytest.mark.parametrize("tex, want", [
    (r"\mathrm{e}^{\text{--}}", r"\mathrm{e}^{-}"),
    (r"(A \text{--} x(t))", r"(A - x(t))"),
    (r"f(\text{--} I(t))", r"f(- I(t))"),
    (r"x_{0} \text{--} A", r"x_{0} - A"),
    (r"\alpha\text{--}\beta", r"\alpha-\beta"),
    (r"(A\;\text{--}\;x(t))", r"(A\;-\;x(t))"),
    (r"|\text{--}\mathbf{1}\rangle", r"|-\mathbf{1}\rangle"),
])
def test_a_dash_beside_an_operand_is_a_minus(tex, want):
    assert _en_dash_minus(tex) == want


@pytest.mark.parametrize("tex", [r"2\text{--}5", r"12 \text{--} 15", r"{}^{3\text{--}6}",
                                 r"\text{Hodgkin}\text{--}\text{Huxley}", r"\text{--}", r"\text{---}"])
def test_a_range_or_a_dash_between_words_stays(tex):
    assert _en_dash_minus(tex) == tex
