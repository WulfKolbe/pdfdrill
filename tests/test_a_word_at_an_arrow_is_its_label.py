r"""1511.08771 p112 sets `\underset{\text{Removing}}{\Longrightarrow}` between two Dynkin diagrams. The word is
wider than the arrow and 1 em under it; sorted by x with it, the row read `Re=m\Rightarrow oving`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfreader import docmodel_six as dm
from pdfreader.texmap import TexToken


def g(text, x, w, base=609.3, size=10.9, tex=None, family="text-sans"):
    return dm.GlyphNode(
        id=f"g{x}-{base}", page=1, rect=(x, base - 0.2 * size, x + w, base + 0.8 * size),
        text=text, cid=0, glyphname=text, fontname="F", family=family, size=size,
        tex=TexToken(tex or text, "atom", None, "t"), matrix=(1, 0, 0, 1, x, base))


ARROW = [g("=", 172.1, 8.5), g("⇒", 177.6, 10.9, tex=r"\Rightarrow", family="math-symbol")]


def word(text, cx, base, size=8.0, w=4.1):
    x = cx - 0.5 * w * len(text)
    return [g(c, x + n * w, w, base, size) for n, c in enumerate(text)]


def tex(glyphs):
    return [x.tex.latex for x in sorted(glyphs, key=lambda x: x.rect[0])]


def test_a_word_under_a_long_arrow():
    out = dm._label_relations_with_words(ARROW + word("Removing", 180.5, 598.7))
    assert tex(out) == [r"\underset{\text{Removing}}{\Longrightarrow}"]
    assert out[0].baseline == 609.3 and out[0].rect[0] <= 164.2      # the box holds the word


def test_a_word_over_an_equals_sign():
    out = dm._label_relations_with_words([g("=", 100, 8.5)] + word("def", 104.2, 616.5, 7.0, 3.0))
    assert tex(out) == [r"\overset{\text{def}}{=}"]


def test_an_arrow_alone_is_left():
    assert tex(dm._label_relations_with_words(list(ARROW))) == ["=", r"\Rightarrow"]


def test_a_word_of_the_next_line_is_no_label():
    # body size; off the centre; part of a longer line; two letters
    for w in (word("Removing", 180.5, 596.0, 10.9, 5.4), word("Removing", 200.0, 598.7),
              word("Removing", 180.5, 598.7) + word("xy", 203.5, 598.7), word("xy", 180.5, 598.7)):
        assert len(dm._label_relations_with_words(ARROW + w)) == len(ARROW + w)
