"""textgate: a reading against its reference text. The pinned measuring modules are replaced by small stand-ins with
the same names, so what is tested is textgate's own part: which spans are formulas, how rows are split, what counts."""
import re
import types

from pdfdrill.latexin import textgate as G

_MATH = re.compile(r"\\\[.*?\\\]|\\\(.*?\\\)|\$[^$]+\$", re.S)


def _cer(a, b):
    d = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        p, d[0] = d[0], i
        for j, y in enumerate(b, 1):
            p, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, p + (x != y))
    return d[len(b)] / len(a) if a else None


BR = types.SimpleNamespace(
    split_math=lambda s: (_MATH.sub(" ", s), _MATH.findall(s)),
    plain=lambda s: s, letters=lambda s: "".join(c for c in s if c.isalpha()), cer=_cer,
    norm_math=lambda s: re.sub(r"\s+", "", s), leaves=lambda p: p["lines"], without_furniture=lambda p, ls: ls)
FX = types.SimpleNamespace(from_tex=lambda u: re.findall(r"\\[a-zA-Z]+|[^\s{}]", u) or None)

REF = ("Let $x+y$ be given and $z$ too.\n\\[\\begin{aligned} a & = b+c \\\\ d & = e \\tag{3}\\end{aligned}\\]\n"
       "![](images/fig.png) Hence the claim.")


def page(*texts):
    return {"lines": [{"text": t} for t in texts]}


def test_a_reading_equal_to_its_reference_is_exact_everywhere():
    r = G.page_row(REF, page("Let \\(x+y\\) be given and \\(z\\) too.",
                             "\\[\\begin{aligned} a & = b+c \\\\ d & = e\\end{aligned}\\]", "Hence the claim."), BR, FX)
    assert r["cer"] == 0 and r["formulas"] == [4, 4] and r["display"] == [2, 2] and r["inline"] == [2, 2]
    assert r["multi"] == [3, 3]                       # x+y and both rows; z is a single item


def test_a_lost_row_break_loses_both_rows_and_a_wrong_word_costs_letters():
    r = G.page_row(REF, page("Let \\(x+y\\) be given and \\(z\\) two.",
                             "\\[\\begin{aligned} a & = b+c d & = e\\end{aligned}\\]", "Hence the claim."), BR, FX)
    assert r["display"] == [0, 2] and r["multi"] == [1, 3]
    assert r["cer"] > 0


def test_rows_are_split_and_tags_and_environments_dropped():
    assert G.formula_units("\\[\\begin{aligned} a & = b \\\\ c & = d \\tag{2}\\end{aligned}\\]") == ["a   = b", "c   = d"]
    assert G.formula_units("$x$") == ["x"]
