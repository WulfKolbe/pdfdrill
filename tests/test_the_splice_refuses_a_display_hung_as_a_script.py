r"""A C reading that hangs a whole display as a script is not taken by the splice.

The C route read a pair of displays of 2507.11259 p30 as the sub- and superscript of a lone bar,
`|_{\iota_{-}^{\pm}=\alpha_{-}^{\pm}\mp\int ..}^{\iota_{+}^{\pm}=..}`: every symbol set a script size down and a
line lower or higher than printed. A limit, an evaluation bar or a norm's space holds a few symbols, or a relation
only inside its own brackets.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill import cdisplay  # noqa: E402


def test_two_displays_hung_from_a_bar_are_refused():
    assert cdisplay.hung_display(
        r"\[ |_{\iota_{-}^{\pm}=\alpha_{-}^{\pm}\mp\int_{r}^{\infty}\Biggl[\Bigl(L(\phi_{-},\overline{\phi}_{+})"
        r"+\sum b\Bigr)\Biggr]dr.}^{\iota_{+}^{\pm}=\alpha_{+}^{\pm}\mp\int_{r}^{\infty} c} \]")


def test_limits_and_an_evaluation_bar_are_scripts():
    assert not cdisplay.hung_display(r"\[ \sum_{n=1}^{N} a_{n} = \prod_{k=1}^{K} b_{k} + \Bigl. f(x)\Bigr|_{x=0}^{x=1} \]")


def test_a_norm_over_a_set_is_a_script():
    # the relation lies inside the set the subscript names
    assert not cdisplay.hung_display(r"\[ \|r^{-1}Y_{0}\|_{L^{2}(\{|x|\geq b^{-d-3}\})}^{2}\sim C \]")


def test_a_long_limit_under_a_big_operator_is_a_script():
    # an index set with its relations under \bigwedge, \sum or \sup may hold much of a line
    for t in (r"\[ \bigwedge\nolimits_{B\in\mathcal{B}}\xi(B,w)\wedge\bigwedge\nolimits_{B\in\mathcal{B}^{\prime},"
              r"B^{\prime}\in\mathrm{subc}_{\mathcal{T}}(B)}\neg\xi(B^{\prime},w) \]",
              r"\[ \pi_{f(i)}=\sum_{\pi_{f(i-1)}<j\leq\pi_{f(i)}}\pi_{j} \]",
              r"\[ C_{l}\geq\sup_{x\in\mathbb{R}_{\geq0}^{|R_{q}|},\mathbf{1}^{\top}x>0}\frac{\mathbf{1}^{\top}Tx}{\mathbf{1}^{\top}x} \]"):
        assert not cdisplay.hung_display(t), t


def test_a_display_hung_from_an_empty_group_is_refused():
    assert cdisplay.hung_display(r"\[ {}_{k=1}^{\forall_{j-q\geq1}\mathcal{M}(j,q|x)=d_{0}+\sum^{j-q-1}"
                                 r"\frac{c_{k}|}{|d_{k}}}+\frac{2j(j-q)}{-1+\tfrac{m(j,q|x)}{x}} \]")


def test_a_relation_hung_from_an_empty_group_is_hung_whatever_its_share():
    """The left side and its relation set as a script of `{}`, the rest of the display outside it (share 0.3)."""
    t = r"\[ {}_{\|P_{n}(x)-y\|\leq3c}-_{2n}\sqrt{\frac{a_{1}-a_{0}}{b_{1}-b_{0}+c_{1}-c_{0}}} \]"
    assert cdisplay.hung_display(t)


def test_a_prescript_without_a_relation_is_not_hung():
    assert not cdisplay.hung_display(r"\[ {}_{1}F_{0}(a;;x) = \sum_{k} \frac{(a)_{k}x^{k}}{k!} \]")
