"""DH2017-abstracts p433 separates its words with tab glyphs that touch their
neighbours, so a row that spans both columns had one gap above 0.2 pt -- the
gutter -- and the "1.6 x the typical gap" test could never call it a gutter.
Prose whose spaces are glyphs is now cut there; a display's single gap is not."""
from types import SimpleNamespace

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _row(words, x0, gap_at=None, gutter=14.4):
    out, x = [], x0
    for wi, w in enumerate(words):
        if gap_at is not None and wi == gap_at:
            x += gutter
        for ch in w:
            out.append(SimpleNamespace(text=ch, rect=(x, 100.0, x + 5.0, 110.0), size=10.3))
            x += 5.1
        out.append(SimpleNamespace(text="\t", rect=(x, 100.0, x + 2.2, 110.0), size=10.3))
        x += 2.3
    return out


def test_tab_spaced_prose_across_the_gutter_is_cut():
    words = ["Cunningham,", "Anne", "Teresa", "Un-", "present", "our", "results"]
    row = _row(words, 200.0, gap_at=4)
    edge = next(g.rect[0] for g in row if g.text == "p") - 3.0
    parts = dm._split_at_columns([row], edge)
    assert len(parts) == 2
    assert "".join(g.text for g in parts[1]).startswith("present")


def test_a_display_with_one_gap_is_not_cut():
    # glyphs touching and no whitespace glyphs, one gap: lib:1686745e92c9
    # p38's `\biggl(1 + \frac{1}{n^2-1}` | `\biggr)^{n-1}` stays whole
    row = [SimpleNamespace(text=c, rect=(200.0 + 6 * i + (14.0 if i >= 6 else 0), 100,
                                         206.0 + 6 * i + (14.0 if i >= 6 else 0), 110), size=10.3)
           for i, c in enumerate("(1+1/n)^{n-1}")]
    edge = row[6].rect[0] - 3.0
    assert len(dm._split_at_columns([row], edge)) == 1
