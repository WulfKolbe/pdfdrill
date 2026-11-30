"""held-out2 lib:9b9d0d0e9249 p22 (inkdrill-11): a 10 pt body line and the
8 pt margin note beside it share a baseline; with no column gutter on the
page they were read as one line (`...Boltzmann's con- close to the same.`),
and the footnote marker of `1We` (6 pt over 8 pt) was read as a plain 1."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _g(ch, x, size, base=100.0, w=None):
    w = w or 0.5 * size
    return dm.GlyphNode(id="g%s" % x, page=1, rect=(x, base - 0.2 * size, x + w, base + 0.8 * size),
                        text=ch, cid=0, glyphname=ch, fontname="X+CMR%d" % int(size), family="text",
                        size=float(size), tex=dm.TexToken(ch, "atom", None, "corpus"),
                        matrix=(size, 0, 0, size, x, base))


def _word(s, x, size, base=100.0):
    out = []
    for ch in s:
        out.append(_g(ch, x, size, base))
        x += 0.5 * size
    return out, x


def _row():
    body, x = _word("Boltzmanns", 10.0, 10)
    body2, x = _word("con", x + 3.0, 10)
    note, _ = _word("closetothesame", x + 12.0, 8)
    return body + body2 + note


def test_a_size_change_across_an_em_cuts_the_row():
    out = dm._split_at_size_change([_row()])
    assert len(out) == 2
    assert "".join(g.text for g in out[1]) == "closetothesame"


def test_one_size_across_a_wide_gap_is_left_whole():
    a, x = _word("Boltzmanns", 10.0, 10)
    b, _ = _word("constant", x + 12.0, 10)
    assert len(dm._split_at_size_change([a + b])) == 1


def test_the_band_sweep_does_not_rejoin_them():
    out = dm._split_at_size_change([_row()])
    a, b = out
    ax0, ax1 = min(g.rect[0] for g in a), max(g.rect[2] for g in a)
    bx0, bx1 = min(g.rect[0] for g in b), max(g.rect[2] for g in b)
    assert dm._size_barrier(a, b, ax0, ax1, bx0, bx1)


def test_a_footnote_marker_six_over_eight_is_a_superscript():
    marker = _g("1", 0.0, 5.98, base=102.76)
    text, _ = _word("Wewill", 3.0, 7.97)
    assert dm._text_with_superscripts([marker] + text).startswith(r"\textsuperscript{1}")


def test_a_short_script_part_of_a_display_is_not_a_note():
    # 1805.01788 p3: `..(R_i^{l-1}` | `+ r_i^l)| X_{i,j}`, a text italic
    body, x = _word("minimizeAiwjRiland", 10.0, 9)
    tail, _ = _word("rilXij", x + 11.0, 7.3)
    assert len(dm._split_at_size_change([body + tail])) == 1
