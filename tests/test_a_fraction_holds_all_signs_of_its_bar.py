"""A fraction is written from all signs over and under its drawn bar, or not at all (lib:265db6b0a169 p110: 1/\Gamma(c))"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402
from pdfreader import texmap as T  # noqa: E402

BAR = dm.RuleNode(id="r", page=1, rect=(10, 100, 32, 100), role="fraction")


def _g(t, x, y, font="CMMI10", name=None):
    fam = T.family_of(font)
    return dm.GlyphNode(id=f"{t}{x}", page=1, rect=(x, y - 2, x + 5, y + 8), text=t, cid=ord(t), glyphname=name or t,
                        fontname="A+" + font, family=fam, size=10.0, tex=T.project(fam, name or t, ord(t), font),
                        matrix=(1, 0, 0, 1, x, y), stream=1, upright=True)


ONE, BIG, OPEN, C, CLOSE = (_g("1", 18, 106, "CMR10", "one"), _g("G", 16, 88), _g("(", 18, 88, "Helvetica", "parenleft"),
                            _g("c", 21, 88), _g(")", 26, 88, "Helvetica", "parenright"))


def _span(kind, glyphs, rules=()):
    return dm.Span(id="s", kind=kind, rect=(0, 0, 1, 1), glyphs=glyphs, rules=list(rules), line_size=10.0)


def _written(spans):
    from pdfreader.structure import span_to_tex
    return [span_to_tex(s) or "" for s in dm._whole_fractions(spans, [BAR])]


def test_a_part_of_the_signs_makes_no_fraction():
    out = _written([_span("math", [BIG]), _span("text", [OPEN]), _span("math", [ONE, C], [BAR]), _span("text", [CLOSE])])
    assert not any("frac" in t for t in out)


def test_all_signs_make_one_and_neighbours_do_not_matter():
    after = _g("x", 40, 97)
    out = _written([_span("math", [ONE, BIG, C], [BAR]), _span("text", [after])])
    assert r"\frac{1}{Gc}" in out[0].replace(" ", "")
