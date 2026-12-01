"""held-out2 lib:31f55b2d27c8 p4 (the worst page of ours in state 145):
old TeX sets `\\"u` as a `u` and a separate dieresis on the SAME baseline.
`_rejoin_accents` looked for a base BELOW the accent, took the next line's
letter, and the prose read `Fur` / `$¨$ mus.`. An accent on its own letter
stays in its row, where `_compose_text_accents` joins them."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(ch, x, name=None, kind="atom", base=100.0, w=5.0):
    return dm.GlyphNode(id="g%s%s%s" % (ch, x, base), page=1, rect=(x, base - 2, x + w, base + 8), text=ch,
                        cid=0, glyphname=name or ch, fontname="X+CMR10", family="text", size=10.0,
                        tex=dm.TexToken(None, kind, None, "corpus"), matrix=(10, 0, 0, 10, x, base))


def test_an_accent_on_its_own_letter_stays_in_its_row():
    acc = _g("¨", 6.2, name="dieresis", kind="accent", base=100.5)
    row = [_g("F", 0), _g("u", 6), acc, _g("r", 12)]
    below = [_g("m", 6, base=88.0), _g("u", 12, base=88.0)]
    out = dm._rejoin_accents([row, below])
    assert any(g is acc for g in out[0])


def test_an_accent_with_no_letter_under_it_still_finds_its_base_below():
    acc = _g("~", 6.2, name="tilde", kind="accent", base=103.0)
    below = [_g("O", 6, base=100.0 - 2.6)]
    out = dm._rejoin_accents([[acc], below])
    assert len(out) == 1 and any(g is acc for g in out[0])
