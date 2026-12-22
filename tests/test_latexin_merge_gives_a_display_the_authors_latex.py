r"""The merge gives each display line of the PDF reading the author's LaTeX of the display set in its place.

T-0214. The source is compiled with SyncTeX (latexin); the PDF reading is the drill's own reading of a PDF. On a page
whose ink agrees, a display line of the reading takes the author's display, macros expanded, the page's equation
number kept; rows the reader split off one display are folded into it and kept for audit; prose is untouched.
Here the "library PDF" is the compile itself, so the page agrees by construction.
"""
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import merge, reading  # noqa: E402

pytestmark = pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("gs")), reason="no pdflatex or gs")

TEX = r"""\documentclass{article}
\usepackage{amsmath}
\newcommand{\norm}[1]{\lVert #1 \rVert}
\pagestyle{empty}
\begin{document}
The first paragraph introduces a bound on the norm of a vector, which the
next display states in the form the rest of the argument uses.
\begin{equation}\label{eq:bound}
  \norm{x}^2 \le \sum_{k=1}^{n} \frac{a_k^2}{1+k^2}
\end{equation}
Between the two displays there is a sentence that explains the change of
variables, so that the second display can be read on its own.
\begin{align*}
  f(x) &= \int_0^1 \frac{x^2}{1+t}\,dt \\
       &= x^2 \log 2
\end{align*}
A last paragraph closes the page: the bound holds for every $\norm{y}^2 \le r$ in the
ball, and for no other vector of the space.
\end{document}
"""


def test_each_display_takes_the_authors_latex(tmp_path):
    pdfreader = pytest.importorskip("pdfreader.docmodel_six")
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    tex = open(c.tex).read()
    pdf_reading = pdfreader.to_lines_json(pdfreader.build(c.pdf))
    prose_before = [l["text"] for p in pdf_reading["pages"] for l in p["lines"] if l.get("type") == "text"]
    merged = merge.merge(pdf_reading, reading.to_lines_json(c), tex, str(Path(c.tex).parent), c.pdf, c.pdf)
    page = merged["pages"][0]
    assert page["merge"]["ink"] >= merge.INK_AGREE and page["merge"]["merged"] == 2, page["merge"]
    shown = [l for l in page["lines"] if "text_pdf" in l]
    texts = [" ".join(l["text"].split()) for l in shown]
    # the macro is expanded; the sum and fraction are the author's
    assert any(r"\lVert x \rVert^2 \le \sum_{k=1}^{n} \frac{a_k^2}{1+k^2}" in t for t in texts), texts
    # the page's equation number survives, though the source names it only by \label: as the reading wrote it, a
    # \tag in the display or an equation_number line of its own
    bound = next(l for l in shown if r"\sum_{k=1}" in l["text"])
    assert r"\label" not in bound["text"]
    assert bound["text"].count(r"\tag{") == bound["text_pdf"].count(r"\tag{")
    assert r"\tag{" in bound["text"] or any(l.get("type") == "equation_number" and "1" in l["text"]
                                              for l in page["lines"]), [(l["type"], l["text"]) for l in page["lines"]]
    # the two-row align is one aligned display; any row the reader split off is folded into it, not lost
    al = next(l for l in shown if r"\int_0^1" in l["text"])
    assert r"\begin{aligned}" in al["text"] and r"x^2 \log 2" in al["text"]
    # an inline formula takes the author's too, its macro expanded; the prose around it is the PDF reading's
    after = [l for l in page["lines"] if l.get("type") == "text"]
    assert any(r"$\lVert y \rVert^2 \le r$" in l["text"] and l["drill"]["merged_inline"] == 1 for l in after), \
        [l["text"] for l in after]
    assert page["merge"]["inline"] >= 1
    prose = re.compile(r"\$[^$]*\$")
    assert [prose.sub("$", l["text"]) for l in after] == [prose.sub("$", t) for t in prose_before]


def test_a_page_of_other_ink_is_merged_by_text_alone(tmp_path):
    """The page-level fallback: where the compile prints other ink (here the page is moved down 9 cm), no box holds,
    and a display takes the author's LaTeX only when its key reads exactly alike."""
    pdfreader = pytest.importorskip("pdfreader.docmodel_six")
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    other = tmp_path / "other"
    other.mkdir()
    (other / "paper.tex").write_text(TEX.replace(r"\begin{document}", r"\begin{document}\vspace*{9cm}"))
    o = reading.compile_source(str(other), str(tmp_path / "build2"))
    pdf_reading = pdfreader.to_lines_json(pdfreader.build(o.pdf))
    prose = re.compile(r"\$[^$]*\$")
    before = [prose.sub("$", l["text"]) for l in pdf_reading["pages"][0]["lines"] if l.get("type") == "text"]
    merged = merge.merge(pdf_reading, reading.to_lines_json(c), open(c.tex).read(), str(Path(c.tex).parent),
                         o.pdf, c.pdf)
    m = merged["pages"][0]["merge"]
    assert m["ink"] < merge.INK_AGREE and "text alone" in m["why"], m
    by_text = [l for l in merged["pages"][0]["lines"] if (l.get("drill") or {}).get("merged") == "latexin display, by text"]
    assert any(r"\lVert x \rVert^2 \le \sum_{k=1}^{n}" in l["text"] for l in by_text), m
    assert [prose.sub("$", l["text"]) for l in merged["pages"][0]["lines"] if l.get("type") == "text"] == before


def test_the_key_reads_notation_alike_and_refuses_another_formula():
    k = merge._key
    # subscript and superscript in either order, font commands and \mid are notation
    assert k(r"\mathit{match}(n, q_{i}^{t} \mid n)") == k(r"match(n, q^t_i | n)")
    assert k(r"X_{+}^{t} = X^{t\,+1}.") == k(r"X^t_+ = X^{t+1}")
    # without boxes, one differing token is another formula: refused
    assert not merge._alike(k(r"h_{1}^{A}"), k(r"h^F_1"))
    assert merge._alike(k(r"\{F_{i}^{t}\}_{i}^{r}"), k(r"\{F^t_i\}_{i = 1}^r"))


def test_a_display_set_through_the_authors_alias_is_found():
    r"""`\beq .. \eeq` for `\begin{equation} .. \end{equation}`: every display of such a source was missed, and a
    page whose ink agreed merged none of them. The alias is written out where it stands, so no line number moves."""
    tex = "\n".join([r"\documentclass{article}", r"\def\beq{\begin{equation}}", r"\newcommand{\eeq}{\end{equation}}",
                     r"\newcommand*{\be}{\[}", r"\providecommand{\ee}{\]}", r"\begin{document}",
                     "Some prose.", r"\beq \label{a}", r"x^2 + y^2", r"\eeq", r"\be z \ee", r"\end{document}"])
    assert merge.displays(tex) == [(8, 10, "x^2 + y^2"), (11, 11, "z")]


def test_an_alias_used_only_in_prose_changes_nothing():
    tex = "\n".join([r"\documentclass{article}", r"\def\beq{\begin{equation}}", r"\begin{document}", "No display.",
                     r"\end{document}"])
    assert merge.displays(tex) == []


def test_a_page_the_source_does_not_set_says_why_nothing_merged():
    wrapper = "\\documentclass{article}\n\\usepackage{pdfpages}\n\\begin{document}\n\\includepdf[pages=1-last]{a.pdf}\n\\end{document}"
    assert "includes a ready PDF" in merge._why_nothing({"lines": []}, wrapper)
    assert "SyncTeX names no line" in merge._why_nothing({"lines": []}, "\\begin{document}x\\end{document}")
    assert merge._why_nothing({"lines": [{"source_line": 3}]}, wrapper) == ""


def test_the_source_model_reads_a_display_set_through_an_alias(tmp_path):
    r"""The same class on the arXiv-source route: `build_source_model` looked for `\begin{equation}` in the raw body
    and read 78 of one outside source's 403 displays."""
    from pdfdrill import latex_source as ls
    tex = tmp_path / "a.tex"
    tex.write_text("\n".join([r"\documentclass{article}", r"\def\beq{\begin{equation}}", r"\def\eeq{\end{equation}}",
                              r"\begin{document}", "Prose.", r"\beq x^2 + y^2 = z^2 \eeq", r"\end{document}"]))
    doc = ls.build_source_model(str(tex), bibkey="T")
    eqs = [o for o in doc.objects.values() if o.type == "Equation"]
    assert len(eqs) == 1 and "x^2 + y^2 = z^2" in (eqs[0].props.get("latex_original") or eqs[0].props.get("latex"))


def test_the_key_reads_primes_stars_and_bold_alike():
    """The source writes `f''`, `x^*`, `\\bm{x}`; the reader `f^{\\prime\\prime}`, `x^{\\ast}`, `\\boldsymbol{x}`
    (122, 56 and 20 refusals in an ink-agreeing merge census of 87 outside pages)."""
    k = merge._key
    assert k(r"f''_1(x)") == k(r"f_{1}^{\prime\prime}(x)")
    assert k(r"g'(x)") == k(r"g^{\prime}(x)") and k(r"x^*") == k(r"x^{\ast}")
    assert k(r"\bm{x}") == k(r"\boldsymbol{x}") and k(r"a \varleq b") == k(r"a \le b")
    assert k(r"f'(x)") != k(r"f(x)") and k(r"f''") != k(r"f'")
