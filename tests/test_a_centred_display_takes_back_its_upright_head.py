r"""A centred display with upright pieces outside its maths is one display (`docmodel_six._piece_maths`).

eqlists T1: 14 of ours' displays were found and could not be set; 13 of them
were typed `math` and written as text with `$..$` in it, because the line
began with a figure, a sign or an upright name: `0 $\rightarrow ..$`.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _centred(text):
    return dm._as_display(text, "math", "equation")


@pytest.mark.parametrize("line, want", [
    (r"0 $\rightarrow M \rightarrow 0,$", r"0 \rightarrow M \rightarrow 0,"),                 # 1205.3463 p12
    (r"1 $= \mu^{2} - \lambda^{2}.$", r"1 = \mu^{2} - \lambda^{2}."),                         # 1205.5935 p68
    (r"0 $\vee 0 = 0\qquad0 \vee 1 = 1$.", r"0 \vee 0 = 0\qquad0 \vee 1 = 1."),               # 2004.05631 p122
    (r"tr $|v\rangle\langle v|$", r"\operatorname{tr} |v\rangle\langle v|"),                  # 2004.05631 p29
    (r"\textit{F}\textsf{C} $= \mathsf{Set}$.", r"F\mathsf{C} = \mathsf{Set}."),              # 2004.05631 p114
    (r"\textbf{x} $= y$", r"\mathbf{x} = y"),
    (r"(1 $+ x)f(x) = y$", r"(1 + x)f(x) = y"),
    (r"$\chi : P \rightarrow [0,$ 1]", r"\chi : P \rightarrow [0, 1]"),                       # 2103.01507 p251
    (r"$A = B$ \textit{and} $C = D$", r"A = B\text{ \textit{and} }C = D"),                    # 2103.01507 p280
])
def test_the_upright_head_is_maths(line, want):
    assert _centred(line) == "\\[\n%s\n\\]" % want


@pytest.mark.parametrize("line", [
    r"\textbf{1} Let $G \leftarrow \{\varnothing\};$",          # 1602.06844 p5, an algorithm's line
    r"\textit{1.} $B \subseteq C;$",
    r"for $t = 1...T$ :",                                       # 1906.02691 p43
    r"1 if $x = y$",                                            # 2501.06662 p5, a row of cases
    r"1.5 2.5 ${}_{B}$ 1.5 2.5",                                # an axis
    r"b) $\forall x \in X$",
    r"s.t. $\Biggl\{$",
    r". . $.$",
    r"$P$ refl",                                                # 2510.15795 p7
    r"say $A = B$",
])
def test_what_is_no_formula_stays_as_it_is(line):
    assert _centred(line) == line


def test_a_line_not_found_centred_keeps_its_text():
    """Typed `math` for being mostly maths: the last line of a paragraph."""
    assert dm._as_display(r"0 $\rightarrow M$", "math", "text") == r"0 $\rightarrow M$"


def test_a_bracketed_label_before_an_equals_sign_is_no_number():
    """arxiv.1511.08771 p76: `(10) = \\mathbf{3}` names a representation."""
    assert _centred(r"(10) $= \mathbf{3}$") == "\\[\n(10) = \\mathbf{3}\n\\]"
    assert _centred(r"(10) $a = b$") == "\\[\na = b\\tag{10}\n\\]"


def test_a_number_after_an_upright_head_is_its_tag():
    """arxiv.2004.05631 p124, the number in small capitals."""
    assert _centred(r"\textit{UFX} $= U2^{X}$, (\textsc{5}.\textsc{14})") == \
        "\\[\n\\mathit{UFX} = U2^{X},\\tag{5.14}\n\\]"
    assert _centred(r"say $A = B$ (2)") == r"say $A = B$ (2)"


@pytest.mark.parametrize("text, want", [
    (r"\psi\notJ", r"\psi\not J"), (r"\notp+q", r"\not p+q"), (r"a\notin B", r"a\notin B"),
    (r"a\not= b", r"a\not= b"), (r"a\not\in B", r"a\not\in B"),
])
def test_a_slashed_letter_keeps_its_space(text, want):
    """arxiv.1510.06699 p47: the C reading's `\\notJ` is an undefined command."""
    from pdfdrill import cdisplay
    assert cdisplay._BARE_NOT.sub(lambda m: "\\not ", text) == want
