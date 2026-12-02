"""A horizontal brace takes its content from the row over it and its label
from the row under it (held-out lib:a9db7ec66ffd p2: `\\underbrace{1}_{\\text{scalar}}`,
eq. (5) `R = \\underbrace{r_0}_{\\text{scalar}} + ...`)."""
from pdfreader import docmodel_six as dm


def _g(gid, x, w, base, ch, *, size=10.0, family="math-italic", name=None, latex=None):
    return dm.GlyphNode(id=gid, page=1, rect=(x, base - 0.2 * size, x + w, base + 0.7 * size),
                        text=ch, cid=0, glyphname=name if name is not None else ch,
                        fontname="X+MTMI", family=family, size=size,
                        tex=dm.TexToken(latex if latex is not None else ch, "atom", None, "corpus"),
                        matrix=(size, 0, 0, size, x, base))


def _tips(x0, x1, base):
    n = ("bracehtipupleft", "bracehtipdownright", "bracehtipdownleft", "bracehtipupright")
    m = (x0 + x1) / 2
    xs = (x0, m - 4.5, m, x1 - 4.5)
    return [dm.GlyphNode(id="t%d" % i, page=1, rect=(x, base - 3, x + 4.5, base + 10), text="", cid=0,
                         glyphname=nm, fontname="X+MTEX", family="math-extension", size=10.0,
                         tex=dm.TexToken(None, "fragment", None, "corpus"), matrix=(10, 0, 0, 10, x, base))
            for i, (x, nm) in enumerate(zip(xs, n))]


def test_the_brace_joins_content_and_a_label_wider_than_itself():
    r = _g("r", 104.6, 3.9, 679.5, "r")
    zero = _g("z", 108.5, 3.7, 678.0, "0", size=7.6, family="math-roman", name="zero", latex="0")
    eq = _g("e", 88.3, 7.8, 679.5, "=", family="math-roman", name="equal", latex="=")
    label = [_g("l%d" % i, 99.0 + 3.5 * i, 3.4, 664.1, ch, size=7.6, family="text", latex=None)
             for i, ch in enumerate("scalar")]
    groups = [[eq, r], _tips(99.7, 117.6, 673.9) + [zero], label]
    assert dm._join_horizontal_braces(groups) == 1
    made = [g for g in groups[0] if g.tex.latex and "underbrace" in g.tex.latex]
    assert [g.tex.latex for g in made] == [r"\underbrace{r_{0}}_{\text{scalar}}"]
    assert eq in groups[0] and not groups[1] and not groups[2]


def test_a_brace_in_its_contents_own_row_is_left_to_the_tip_merge():
    a = _g("a", 100.0, 5.0, 673.9, "a")
    groups = [_tips(99.7, 117.6, 673.9) + [a]]
    assert dm._join_horizontal_braces(groups) == 0


def test_the_joined_brace_owns_the_whole_drawing():
    """a9db p2 (8a489776): the joined glyph took the first content glyph's
    stream and ink, and the line's region lost the brace and its label."""
    r = _g("r", 104.6, 3.9, 679.5, "r")
    r.stream = 7
    label = [_g("l%d" % i, 99.0 + 3.5 * i, 3.4, 664.1, ch, size=7.6, family="text")
             for i, ch in enumerate("scalar")]
    groups = [[r], _tips(99.7, 117.6, 673.9), label]
    assert dm._join_horizontal_braces(groups) == 1
    made = groups[0][0]
    assert made.stream == -1 and made.id != r.id
    assert dm.glyph_box(made)[1] <= min(g.rect[1] for g in label)
