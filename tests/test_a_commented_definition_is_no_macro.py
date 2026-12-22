r"""A definition the author commented out is no definition.

An outside document keeps `% \def\mathrm{ex}{\mathrm{ex}}` in its preamble; the macro readers parsed it, and every
`\mathrm{d}` of its formulas was expanded to `ex{d}` -- in the merge, injectlatex and the source model alike.
"""
from pdfdrill import latex_source as ls

_TEX = "\n".join([r"\documentclass{article}", r"% \def\mathrm{ex}{\mathrm{ex}}", r"%\usepackage{gone}",
                  r"\newcommand{\dd}{\mathrm{d}}", r"\def\pct{50\%}", r"\begin{document}", "x", r"\end{document}"])


def test_a_commented_definition_is_not_read(tmp_path):
    (tmp_path / "gone.sty").write_text(r"\newcommand{\Gone}{G}", encoding="utf-8")
    for macros in (ls.extract_macros(_TEX), ls.collect_macros(_TEX, str(tmp_path))):
        assert "mathrm" not in macros and "Gone" not in macros, macros
        assert macros["dd"]["body"] == r"\mathrm{d}" and macros["pct"]["body"] == r"50\%", macros
        assert ls.expand_math(r"\int_K \mathbf{x}\, \dd\mathbf{x}", macros) == r"\int_K \mathbf{x}\, \mathrm{d}\mathbf{x}"


def test_a_comment_after_a_line_break_is_a_comment():
    r"""`\\%` is a line break and then a comment: `(?<!\\)%` read the `%` as escaped and kept the definition after it
    (found by eqlists in its own reader). An escaped `\%`, after an odd run of backslashes, stays."""
    tex = "\n".join([r"\documentclass{article}", r"a \\% \def\mathrm{ex}{x}", r"\def\pct{50\%}",
                     r"\def\brk{a\\\%b}", r"\begin{document}", "x", r"\end{document}"])
    for macros in (ls.extract_macros(tex), ls.collect_macros(tex, ".")):
        assert "mathrm" not in macros, macros
        assert macros["pct"]["body"] == r"50\%" and macros["brk"]["body"] == r"a\\\%b", macros
    assert ls.strip_comments(r"a \\% c") == r"a \\" and ls.strip_comments(r"a \% c") == r"a \% c"
