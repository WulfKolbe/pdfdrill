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


def test_a_superscript_set_by_a_command_is_put_after_the_subscript():
    r"""The author's `{\rm f}` comes out of the macros as `\mathrm{f}`, unbraced: `x^\mathrm{f}_{i}` is the
    reader's `x_{i}^{f}`. The superscript was taken to be `\mathrm` alone, so the order was not swapped (6 refusals
    in 2 documents of an outside-page census)."""
    k = merge._key
    assert k(r"\mu^\mathrm{f}_{\beta_c}") == k(r"\mu_{\beta_{c}}^{f}")
    assert k(r"x^\frac{1}{2}_{i}") == k(r"x_{i}^{\frac{1}{2}}")
    assert k(r"x^\alpha_i") == k(r"x_i^\alpha")
    assert not merge._alike(k(r"x^\mathrm{f}_{i}"), k(r"x_{f}^{i}"))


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


def _line(text, y, kind="text", n=None):
    l = {"text": text, "type": kind, "region": {"top_left_x": 100, "top_left_y": y, "width": 1500, "height": 40}}
    if n is not None:
        l["source_line"] = n
    return l


def test_a_macro_the_body_defines_and_a_footnote_line_take_the_authors_formula():
    r"""`\newcommand{\Asup}{..}` after `\begin{document}` holds from there on: read from the preamble alone, every
    formula using it was refused. An abstract, a footnote or a caption line is prose like any other; and the author's
    `\hyperref[label]{\lambda}` round a symbol is a link, not mathematics."""
    tex = "\n".join([r"\documentclass{article}", r"\usepackage{hyperref}", r"\begin{document}",
                     r"\newcommand{\Asup}{{\mathsf a_9}}", r"\newcommand{\llambda}{{\hyperref[c]{\lambda}}}",
                     r"We take $B_{\Asup r}(U_r)$ here.", r"A note on $\llambda x$ only."])
    macros = merge.author_macros(tex, ".")
    page = {"lines": [_line(r"We take $B_{\mathsf{a}_{9} r}(U_{r})$ here.", 100),
                      _line(r"A note on $\lambda x$ only.", 200, kind="footnote")]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=6), _line("", 200, n=7)]}
    assert merge.merge_inline(page, src, tex, macros) == 2
    assert page["lines"][0]["text"] == r"We take $B_{{\mathsf a_9} r}(U_r)$ here."
    assert page["lines"][1]["text"] == r"A note on ${{\lambda}} x$ only." and "hyperref" not in page["lines"][1]["text"]


def test_a_display_takes_the_authors_symbol_without_its_link():
    r"""The display merge expands the author's `\Amax` to `{\hyperref[eqn-f-def]{\mathsf A_8}}` too; the link is
    no mathematics, and a projection without hyperref would stop at it."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"\newcommand{\Amax}{{\hyperref[f]{\mathsf A_8}}}",
                     "Some prose.", r"\[", r"\Amax := \frac{1}{\xi}", r"\]", r"\end{document}"])
    page = {"lines": [_line("\\[\n\\mathsf{A}_{8} := \\frac{1}{\\xi}\n\\]", 300, kind="math")]}
    n = merge.merge_displays_by_text(page, {5, 6, 7}, tex, merge.author_macros(tex, "."))
    text = page["lines"][0]["text"]
    assert n == 1 and "hyperref" not in text and r"\mathsf A_8" in text, (n, text)


def test_a_token_the_reader_set_beside_the_formula_goes_into_it():
    r"""The reader sets a bold letter, an operator's name or `#` beside the formula as prose (`\textbf{x} $\in
    \mathbb{R}^n$`, `Im $f'(z) \le 0$`, `# $\Xi$`); the author's formula holds it. 84 census formulas were refused
    for it: the prose beside them is read by key now, and an operator's wrapper (`\operatorname`, `\mathop`,
    `\text`) is no token of its own."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"for every $\mathbf{x} \in \mathbb{R}^n$ we",
                     r"and $\operatorname{Im} f'(z) \le 0$ for",
                     r"so $\#\Xi^+ = \infty$ iff",
                     r"take $f : U \to \mathbf{R}$ where",
                     r"and $\operatorname{vol}(K) = 1$ here"])
    macros = merge.author_macros(tex, ".")
    page = {"lines": [_line(r"for every \textbf{x} $\in \mathbb{R}^{n}$ we", 100),
                      _line(r"and Im $f^{\prime}(z) \leq 0$ for", 200),
                      _line(r"so # $\Xi^{+} = \infty$ iff", 300),
                      _line(r"take $f : U \rightarrow$ \textbf{R} where", 400),
                      _line(r"and $\mathrm{vol}(K) = 1$ here", 500),
                      _line(r"by Sim $f'(z) \le 0$ for", 600)]}
    src = {"page_height": 2750, "lines": [_line("", 100 * i, n=i + 2) for i in range(1, 6)] + [_line("", 600, n=4)]}
    assert merge.merge_inline(page, src, tex, macros) == 5
    got = [l["text"] for l in page["lines"]]
    assert got[0] == r"for every $\mathbf{x} \in \mathbb{R}^n$ we", got[0]
    assert got[1] == r"and $\operatorname{Im} f'(z) \le 0$ for", got[1]
    assert got[2] == r"so $\#\Xi^+ = \infty$ iff", got[2]
    assert got[3] == r"take $f : U \to \mathbf{R}$ where", got[3]
    assert got[4] == r"and $\operatorname{vol}(K) = 1$ here", got[4]
    assert got[5] == r"by Sim $f'(z) \le 0$ for", got[5]          # `Sim` is not the author's `Im`: stays as read


def test_a_formula_cut_inside_the_authors_text_is_not_taken():
    r"""`$\{z \in \mathbf{R} : \text{$z$ is regular}\}$` is cut by the source's `$` scan at the inner `$`; the
    fragment ends in an open `\text{`, and a line that took it would carry `\text{$` (measured, two census lines)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"the set $\{(m,z) \in M \times \mathbf{R} : \text{$z$ is not regular}\}$ and"])
    page = {"lines": [_line(r"the set $\{(m, z) \in M \times$ \textbf{R} : $z$ is not regular$\}$ and", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    merge.merge_inline(page, src, tex, {})
    assert r"\text{$" not in page["lines"][0]["text"], page["lines"][0]["text"]


def test_a_paragraph_on_one_source_line_gives_its_formulas():
    r"""An author who writes a paragraph on one source line gets one SyncTeX box for all of it; taller than a quarter
    of the page, it was dropped as a float, and the paragraph's formulas had no source line (30 on one outside page)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"The map $f \to g$ is fine."])
    page = {"lines": [_line(r"The map $f \rightarrow g$ is fine.", 1800)]}
    big = {"text": "", "type": "text", "source_line": 3,
           "region": {"top_left_x": 100, "top_left_y": 1746, "width": 1500, "height": 715}}
    assert merge.merge_inline(page, {"page_height": 2750, "lines": [big]}, tex, {}) == 1
    assert page["lines"][0]["text"] == r"The map $f \to g$ is fine."


def test_a_formula_the_reader_broke_into_pieces_is_the_authors_one():
    r"""The reader breaks one formula at a letter it sets as prose: `$\mathbf{F}[C_i] \circ$ \textbf{ID}
    $\rightarrow \mathbf{F}[C$]`, `$f$ : $[1, \infty] \rightarrow [0,$ 1]`. The pieces with the prose between read as
    the author's one formula (125 census refusals). Two formulas with a word between stay two."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"we have $\mathbf{F}[C_i]\circ\mathbf{ID}\to\mathbf{F}[C]$ on",
                     r"any $f\colon[1,\infty]\to[0,1]$ with",
                     r"if $a = b$ and $c = d$ then"])
    page = {"lines": [_line(r"we have $\mathbf{F}[C_{i}] \circ$ \textbf{ID} $\rightarrow \mathbf{F}[C$] on", 100),
                      _line(r"any $f$ : $[1, \infty] \rightarrow [0,$ 1] with", 200),
                      _line(r"if $a = b$ and $c = d$ then", 300)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3), _line("", 200, n=4), _line("", 300, n=5)]}
    merge.merge_inline(page, src, tex, {})
    got = [l["text"] for l in page["lines"]]
    assert got[0] == r"we have $\mathbf{F}[C_i]\circ\mathbf{ID}\to\mathbf{F}[C]$ on", got[0]
    assert got[1] == r"any $f\colon[1,\infty]\to[0,1]$ with", got[1]
    assert got[2] == r"if $a = b$ and $c = d$ then", got[2]


def test_the_prose_between_two_merged_formulas_keeps_its_spaces():
    r"""The edge taken out of the prose before a formula (`\textbf{q} $\in ..$`) cut off the space that began the
    prose kept since the formula before: `$\mathbf{R}^n$that projects` (b80c4d6a, three census lines)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"for $x \in A$ that is, every $\mathbf{q} \in \mathbb{R}^n$ then"])
    page = {"lines": [_line(r"for $x \in A$ that is, every \textbf{q} $\in \mathbb{R}^{n}$ then", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 2
    assert page["lines"][0]["text"] == r"for $x \in A$ that is, every $\mathbf{q} \in \mathbb{R}^n$ then", page["lines"][0]["text"]


def test_a_short_piece_scores_with_the_edge_its_prose_holds():
    r"""`$M \times$ \textbf{R}` against the author's `M \times \mathbf R` reads 0.67 as a piece alone, under the 0.8
    the merge asks; the prose beside it holds the rest. The score counts the edge the prose holds (about 40 census
    formulas). A piece whose rest is nowhere beside it stays as read."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"of $M \times \mathbf{R}$, the front", r"we fix a $t \in \mathbf{T}$ here",
                     r"use $v \in \prod^\omega \mathcal{M}_n$ to"])
    page = {"lines": [_line(r"of $M \times$ \textbf{R}, the front", 100),
                      _line(r"we fix a $t \in$ \textbf{T} here", 200),
                      _line(r"use $v\,\in$", 300)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3), _line("", 200, n=4), _line("", 300, n=5)]}
    assert merge.merge_inline(page, src, tex, {}) == 2
    got = [l["text"] for l in page["lines"]]
    assert got[0] == r"of $M \times \mathbf{R}$, the front", got[0]
    assert got[1] == r"we fix a $t \in \mathbf{T}$ here", got[1]
    assert got[2] == r"use $v\,\in$", got[2]


def test_at_one_score_the_formula_that_takes_less_from_the_prose_wins():
    r"""After "dividing it by 2," the piece `$B_{X}$` is the author's `B_X`; a `2 B_X` on the same source line scores
    as well by taking the prose's 2. The tie refused, and an outside page lost its formula; the exact one wins."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"so $2 B_X$ is wide; after dividing it by 2, $B_X$ contains"])
    page = {"lines": [_line(r"so $2 B_X$ is wide; after dividing it by 2, $B_{X}$ contains", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    merge.merge_inline(page, src, tex, {})
    assert page["lines"][0]["text"].endswith(r"dividing it by 2, $B_X$ contains"), page["lines"][0]["text"]


def test_one_pdf_formula_that_is_several_of_the_authors():
    r"""The reader joins what the author wrote apart: `$\mathbb{P}, \mathbb{E},$` for `$\mathbb{P}$, $\mathbb{E}$,`,
    `$\text{level}\text{-}d$` for `level-$d$`, `$(\mu$-semistable)` for `($\mu$-semistable)` (73 census refusals).
    A formula the author's prose cannot fill out stays as read."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"are denoted by $\mathbb{P}$, $\mathbb{E}$, and $\mathbb{V}$ respectively.",
                     r"The first level-$d$ inequality was",
                     r"is stable ($\mu$-semistable) if",
                     r"take $x$ and $y$ here", r"unramified outside $\mathfrak{p}$,", r"$\Xi$ is"])
    page = {"lines": [_line(r"are denoted by $\mathbb{P}, \mathbb{E},$ and $\mathbb{V}$ respectively.", 100),
                      _line(r"The first $\text{level}\text{-}d$ inequality was", 200),
                      _line(r"is stable $(\mu$-semistable) if", 300),
                      _line(r"take $x + y$ here", 400),
                      _line(r"unramified outside $\mathfrak{p},\,\Xi$ is", 500)]}
    src = {"page_height": 2750, "lines": [_line("", 100 * i, n=i + 2) for i in range(1, 5)] + [
        {"text": "", "type": "text", "source_line": n, "region": {"top_left_x": 100, "top_left_y": 500, "width": 1500,
                                                                 "height": 40}} for n in (7, 8)]}
    merge.merge_inline(page, src, tex, {})
    got = [l["text"] for l in page["lines"]]
    assert got[0] == r"are denoted by $\mathbb{P}$, $\mathbb{E}$, and $\mathbb{V}$ respectively.", got[0]
    assert got[1] == r"The first level-$d$ inequality was", got[1]
    assert got[2] == r"is stable ($\mu$-semistable) if", got[2]
    assert got[3] == r"take $x + y$ here", got[3]                  # `+` is not the author's `and`
    assert got[4] == r"unramified outside $\mathfrak{p}$, $\Xi$ is", got[4]   # the source's line break is a space


def test_a_formula_over_two_source_lines_is_one_line_of_the_reading():
    r"""An author's formula that runs over two source lines kept the line break in the reading's line (6 census
    lines: `$K_X - f^{\ast} K_Y \equiv` / `K_{X/Y}$`); in a line of the reading it is a space."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"Since $K_X - f^* K_Y \equiv", r"K_{X/Y}$, we get"])
    page = {"lines": [_line(r"Since $K_{X} - f^{\ast} K_{Y} \equiv K_{X/Y}$, we get", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3), _line("", 100, n=4)]}
    assert merge.merge_inline(page, src, tex, {}) == 1
    assert page["lines"][0]["text"] == r"Since $K_X - f^* K_Y \equiv K_{X/Y}$, we get", page["lines"][0]["text"]


def test_a_letter_read_as_another_is_another_formula():
    r"""The merge allows a command misread as another (`\in` for `\infty`), not a letter or digit read as another:
    the PDF's `$\mathcal{O}_{X} (m)$` took the author's `\mathcal O_X(1)` from the same source line (an outside page;
    the author's `\mathcal O_X(m)` stood in a longer formula broken over two lines)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"Let $\mathcal{O}_X(1)$ be ample and $x \in [0,\infty)$."])
    page = {"lines": [_line(r"Let $\mathcal{O}_{X} (m)$ be ample and $x \in [0,\in)$.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 1
    assert page["lines"][0]["text"] == r"Let $\mathcal{O}_{X} (m)$ be ample and $x \in [0,\infty)$.", page["lines"][0]["text"]


def test_a_paragraph_is_named_by_the_blank_line_that_ends_it():
    r"""TeX breaks a paragraph into lines at its `\par`; SyncTeX names those lines by the blank source line that ended
    the paragraph. A paragraph the author wrote on one long source line had its formulas one line above every box
    (an outside page: `Given a $C^*$-algebra $A$, ...` refused, 'no $ formula on the boxed source lines')."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", "",
                     r"Given a $C^*$-algebra $A$, its completion $\overline{A}^{T(A)}$ is a factor.", "", "Next."])
    page = {"lines": [_line(r"Given a $C^{\ast}$-algebra $A,$ its completion $\overline{A}^{T (A)}$ is a factor.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=5)]}
    assert merge.merge_inline(page, src, tex, {}) == 3, page["lines"][0]["text"]
    assert page["lines"][0]["text"] == r"Given a $C^*$-algebra $A,$ its completion $\overline{A}^{T(A)}$ is a factor.", \
        page["lines"][0]["text"]


def test_a_caption_is_named_by_the_brace_that_closes_it():
    r"""A `\caption{..}` over source lines is set when its argument closes; SyncTeX names the caption's lines by the
    line holding the closing `}` alone (an outside page: every formula of a figure's caption refused, 'no source line
    in box')."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", "", r"\begin{figure}", r"\caption{\label{f}",
                     r"Since $\mathsf f_{z,r}$ is large on $U_{z,r}$, the path is short.", "}", r"\end{figure}"])
    page = {"lines": [_line(r"Since $\mathsf{f}_{z,r}$ is large on $U_{z,r},$ the path is short.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=7)]}
    merge.merge_inline(page, src, tex, {})
    assert page["lines"][0]["text"] == r"Since $\mathsf f_{z,r}$ is large on $U_{z,r},$ the path is short.", \
        page["lines"][0]["text"]


def test_the_lines_above_a_display_are_named_by_the_line_that_opens_it():
    r"""A display breaks its paragraph: SyncTeX names the lines above it by the source line holding `\[`, which has no
    `$` of its own (an outside page: `Now if $\mathbb{E}$ is ... on $U$, then` refused, 'no $ formula on the boxed
    source lines')."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", "",
                     r"Now if $\mathbb E$ is a $\hat{\mathbb Z}_p$-local system on $U$, then", r"\[", r"a = b", r"\]", "holds.", ""])
    page = {"lines": [_line(r"Now if $\mathbb{E}$ is a $\hat{\mathbb{Z}}_{p}$-local system on $U$, then", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=5)]}
    merge.merge_inline(page, src, tex, {})
    assert page["lines"][0]["text"] == r"Now if $\mathbb E$ is a $\hat{\mathbb Z}_p$-local system on $U$, then", \
        page["lines"][0]["text"]


def test_an_item_is_named_by_the_next_item_and_an_argument_by_its_closing_line():
    r"""SyncTeX names a paragraph's lines by the source line where TeX ends it: an `\item`'s by the next `\item`, a
    caption's or a footnote's by the line holding its closing `}` even with text before it (outside pages: 14
    formulas of one list item refused, a figure's caption over two lines)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"\begin{itemize}",
                     r"\item There are $\ve_k$-accurate cones with $C_\infty$ fixed.", r"\item Next.", r"\end{itemize}"])
    page = {"lines": [_line(r"There are $\varepsilon_{k}$ -accurate cones with $C_{\infty}$ fixed.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=5)]}
    macros = merge.author_macros(r"\newcommand{\ve}{\varepsilon}" + "\n" + tex, ".")
    assert merge.merge_inline(page, src, tex, macros) == 2, page["lines"][0]["text"]
    assert page["lines"][0]["text"] == r"There are $\varepsilon_k$ -accurate cones with $C_\infty$ fixed.", \
        page["lines"][0]["text"]
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"\begin{figure}",
                     r"\caption{An example with $n=6$ at the top $Z_6^*$ drawn.", r"The circles are blue.}", r"\end{figure}"])
    page = {"lines": [_line(r"An example with $n = 6$ at the top $Z_{6}^{\ast}$ drawn.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=5)]}
    merge.merge_inline(page, src, tex, {})
    assert page["lines"][0]["text"] == r"An example with $n=6$ at the top $Z_6^*$ drawn.", page["lines"][0]["text"]


def test_a_reading_in_mathpix_delimiters_is_merged_too():
    r"""pdfreader, like MathPix, sets inline maths as `\(..\)`; the merge read `$..$` only, and every inline formula of
    a pdfreader reading was refused unseen (an 87-page census: 0 inline merged). The merged line is written in `$..$`,
    the reader's text kept in `text_pdf`."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"Let $\mathcal O_X(m)$ be ample on $X$.", ""])
    page = {"lines": [_line(r"Let \(\mathcal{O}_{X} (m)\) be ample on \(X\).", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 2, page["lines"][0]["text"]
    assert page["lines"][0]["text"] == r"Let $\mathcal O_X(m)$ be ample on $X$.", page["lines"][0]["text"]
    assert page["lines"][0]["text_pdf"] == r"Let \(\mathcal{O}_{X} (m)\) be ample on \(X\)."


def test_an_operator_name_set_as_prose_joins_the_pieces_it_cut():
    r"""A reader sets the author's `\log` as the word "log" between two pieces of maths: `$x\geq$ log${}_{1/p}n$` is
    the author's one `$x \ge \log_{1/p} n$`. The run of pieces was read, but "log" keyed as three letters against
    the author's one command, and the run was refused (a census of pdfreader readings, 12 formulas)."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"never take $x \ge \log_{1/p} n$ when $d\le \min(1,\log n)$ holds.", ""])
    page = {"lines": [_line(r"never take \(x\geq\) log\({}_{1/p}n\) when \(d\leq\) min\((1,\) log \(n)\) holds.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 2, page["lines"][0]["text"]
    assert page["lines"][0]["text"] == r"never take $x \ge \log_{1/p} n$ when $d\le \min(1,\log n)$ holds."


def test_an_operator_name_is_no_licence_for_another():
    r"""The letters stand for the command on both sides, so `\lim` is never taken for a PDF's `log`: a letter read as
    another refuses, as it does for any formula."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"so $\lim_n a_n = 0$ here.", ""])
    page = {"lines": [_line(r"so \(\log_{n}a_{n}=0\) here.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 0, page["lines"][0]["text"]


def test_a_letter_whose_alphabet_the_reader_lost_takes_the_authors():
    r"""The reader reads the letter and loses its alphabet: `\hat\lambda` for the author's `\boldsymbol{\hat\lambda}`,
    `S` for `\mathfrak S` (63 of 74 edge refusals in a census of pdfreader readings). The author's key without the
    alphabets the PDF's formula never names reads alike, and the author's formula, alphabet and all, is written."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"with $\boldsymbol{\hat\lambda}$ and $\mathfrak S(\mathcal H)\le 1$ here.", ""])
    page = {"lines": [_line(r"with \(\hat{\lambda}\) and \(S(\mathcal{H})\leq1\) here.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 2, page["lines"][0]["text"]
    assert page["lines"][0]["text"] == r"with $\boldsymbol{\hat\lambda}$ and $\mathfrak S(\mathcal H)\le 1$ here."


def test_an_alphabet_the_reader_named_is_never_another():
    r"""One way only: the PDF's `\mathcal S` names an alphabet, and the author's `\mathfrak S` is another letter."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}", r"so $\mathfrak S_n$ acts.", ""])
    page = {"lines": [_line(r"so \(\mathcal{S}_{n}\) acts.", 100)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3)]}
    assert merge.merge_inline(page, src, tex, {}) == 0, page["lines"][0]["text"]


def test_one_formula_over_two_lines_is_cut_where_the_lines_break():
    r"""The reader ends a line with `$(K_{X} + B +$` and begins the next with `$N + M + P)$`; the author wrote
    `(K_X+B+N+M+P)` once. Each piece alone is a part of it and was refused; the two read together are it, and the
    author's formula is cut where its halves read as the pieces, outside every group."""
    tex = "\n".join([r"\documentclass{article}", r"\begin{document}",
                     r"the divisor $(K_X+B+N+M+P)$ is nef and $\frac{a}{b+c}$ is", r"positive."])
    page = {"lines": [_line(r"the divisor $(K_{X} + B +$", 100), _line(r"$N + M + P)$ is nef and $\frac{a}{b+$", 145),
                      _line(r"$c}$ is positive.", 190)]}
    src = {"page_height": 2750, "lines": [_line("", 100, n=3), _line("", 145, n=3), _line("", 190, n=4)]}
    merge.merge_inline(page, src, tex, {})
    got = [l["text"] for l in page["lines"]]
    assert got[0] == r"the divisor $(K_X+B+$", got
    assert got[1].startswith(r"$N+M+P)$ is nef and"), got
    assert r"$\frac{a}{b+$" in got[1] and got[2] == r"$c}$ is positive.", got   # a group is never cut
