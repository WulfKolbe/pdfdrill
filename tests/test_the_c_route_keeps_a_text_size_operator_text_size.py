r"""A display the C route reads keeps the size ours read for its big operators.

Ours reads a sum printed with the small sign (`summationtext`) in a display as `{\textstyle\sum}`. When the splice
hands that display to the C route, its reading writes `\sum\nolimits`, and in a display that prints the LARGE sign
(`summationdisplay`): pdflatex sets `\[ \sum\nolimits_{\pm} b \]` with summationdisplay and
`\[ {\textstyle\sum}_{\pm} b \]` with summationtext. The two readings must print the same ink.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill import cdisplay  # noqa: E402


def _c(text):
    return {"text": text, "text_display": text}


def test_the_c_reading_takes_the_text_size_ours_read():
    new = _c(r"\[ x = \Bigl(L + \sum\nolimits_{\pm} b \Bigr) \]")
    cdisplay._text_size_ops(new, [{"text": r"\[ x = \Bigl(L + {\textstyle\sum}\pm b \]"}])
    assert new["text"] == r"\[ x = \Bigl(L + {\textstyle\sum}_{\pm} b \Bigr) \]"
    assert new["text_display"] == new["text"]


def test_inside_a_fraction_the_c_reading_stands():
    # a fraction's numerator is set at text style: `\sum\nolimits` there already prints the small sign
    text = r"\[ y = \frac{\Gamma(\sum\nolimits_{z} a_{z})}{2} + {}\sum\nolimits_{k} b \]"
    new = _c(text)
    cdisplay._text_size_ops(new, [{"text": r"\[ y = {\textstyle\sum} z a + {\textstyle\sum}_{k} b \]"}])
    assert r"\frac{\Gamma(\sum\nolimits_{z} a_{z})}{2}" in new["text"]
    assert r"{\textstyle\sum}_{k} b" in new["text"]


def test_a_sign_ours_read_at_both_sizes_is_left_to_the_c_route():
    text = r"\[ \sum\nolimits_{a} f + \sum_{b}^{c} g \]"
    new = _c(text)
    cdisplay._text_size_ops(new, [{"text": r"\[ {\textstyle\sum}_{a} f + \sum_{b}^{c} g \]"}])
    assert new["text"] == text


def test_nothing_ours_read_at_text_size_changes_nothing():
    text = r"\[ \sum_{n=1}^{N} a_{n} \]"
    new = _c(text)
    cdisplay._text_size_ops(new, [{"text": r"\[ \sum_{n=1}^{N} a_{n} \]"}])
    assert new["text"] == text


def test_inside_a_script_the_c_reading_stands():
    # an exponent is set at script style: `\textstyle` there would set the operator's own scripts larger
    text = r"\[ a^{I} = (-1)^{\sum\nolimits_{j=1}^{r}(i_{j}-1)} a_{N} \]"
    new = _c(text)
    cdisplay._text_size_ops(new, [{"text": r"\[ a^{I} = (-1){\textstyle\sum}_{{}_{j=1} (i_{j} -1)}^{r} a_{N} \]"}])
    assert new["text"] == text
