"""T-0182: a table on the page is a table in our reading.

The rules a text line kept found 0 of MathPix's 48 tables on the judged table
pages of the three sets; the page's own drawn rules, banded by shared extent,
are what a table is read from now -- caption or not."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
pm = pytest.importorskip("pdfreader.project_mmd")


def _g(x, y0, y1, ch="a"):
    return dm.GlyphNode(id="g%s%s" % (x, y0), page=1, rect=(x, y0, x + 5, y1), text=ch, cid=0,
                        glyphname="a", fontname="X+CMR10", family="text", size=10.0,
                        tex=dm.TexToken(None, "atom", None, "corpus"), matrix=(10, 0, 0, 10, x, y0 + 2))


def _line(x0, y0, x1, y1, cells=((0, "ab"), (150, "cd"))):
    """A row: each cell a run of glyphs starting `dx` after x0."""
    gs = [_g(x0 + dx + 5 * k, y0, y1, ch) for dx, txt in cells for k, ch in enumerate(txt)]
    return dm.LineNode(id="l%s%s" % (x0, y0), page=1, rect=(x0, y0, x1, y1), type="text", glyphs=gs)


def _page(rules, lines, diagrams=()):
    p = dm.PageNode(page=1, rect=(0, 0, 600, 800), lines=lines, diagrams=list(diagrams))
    p.page_rules = rules
    return p


def _booktabs(top=500.0):
    rules = [(100, top, 400, top + 0.5), (100, top - 15, 400, top - 14.6),
             (100, top - 60, 400, top - 59.5)]
    rows = [_line(110, top - 13, 390, top - 3)] + [_line(110, top - 28 - 12 * k, 390, top - 20 - 12 * k)
                                                   for k in range(3)]
    return rules, rows


def test_a_booktabs_band_with_rows_and_no_caption_is_a_table():
    rules, rows = _booktabs()
    t = pm.table_regions(_page(rules, rows))
    assert len(t) == 1 and len(t[0]["lines"]) == 4 and t[0]["caption"] is None


def test_two_rules_around_one_line_are_not_a_table():
    rules = [(100, 500, 400, 500.5), (100, 485, 400, 485.4)]
    assert pm.table_regions(_page(rules, [_line(110, 488, 390, 498)])) == []


def test_a_band_inside_a_figure_is_the_figure():
    rules, rows = _booktabs()
    assert pm.table_regions(_page(rules, rows, diagrams=[(90, 400, 410, 510)])) == []


def test_a_grid_cut_at_its_column_rule_is_one_table():
    rules = [(100, 500, 250, 500.5), (100, 440, 250, 440.5), (255, 500, 400, 500.5), (255, 440, 400, 440.5)]
    rows = [_line(110, 480 - 12 * k, 390, 488 - 12 * k) for k in range(3)]
    t = pm.table_regions(_page(rules, rows))
    assert len(t) == 1 and t[0]["rect"][0] == 100 and t[0]["rect"][2] == 400


def test_a_drawn_rectangle_gives_its_top_and_bottom_edges():
    assert dm._edges_as_rules((10, 20, 110, 40)) == [(10, 39.6, 110, 40), (10, 20, 110, 20.4)]
    assert dm._edges_as_rules((10, 20, 110, 20.5)) == [(10, 20, 110, 20.5)]


def test_a_frame_with_nothing_ruled_inside_is_a_box_not_a_table():
    """lib:c57ac038ae5f p293: a framed algorithm and a boxed display."""
    rules = [(100, 500, 400, 500.4), (100, 440, 400, 440.4)]
    rows = [_line(110, 480 - 12 * k, 390, 488 - 12 * k) for k in range(3)]
    assert pm.table_regions(_page(rules, rows)) == []
    inside = rules + [(100, 470, 160, 470.4), (170, 470, 400, 470.4)]   # a head rule cut at a column
    assert len(pm.table_regions(_page(inside, rows))) == 1


def test_one_column_between_rules_is_not_a_table():
    rules, _ = _booktabs()
    rows = [_line(110, 487 - 12 * k, 390, 495 - 12 * k, cells=((0, "algorithm"),)) for k in range(4)]
    assert pm.table_regions(_page(rules, rows)) == []


def test_numbered_lines_are_a_listing_not_a_table():
    rules, _ = _booktabs()
    rows = [_line(110, 487 - 12 * k, 390, 495 - 12 * k, cells=((0, str(k + 1)), (30, "while"))) for k in range(4)]
    assert pm.table_regions(_page(rules, rows)) == []


def test_two_tables_one_under_the_other_split_at_their_double_rule():
    """lib:d68e0271bd4d p334: six framed tables stacked, each meeting the next
    at a double rule; read as one band, none matched MathPix's."""
    upper = [(100, 600, 400, 600.5), (100, 585, 400, 585.4), (100, 560, 400, 560.4), (100, 540, 400, 540.4)]
    lower = [(100, 537.6, 400, 538.0), (100, 520, 400, 520.4), (100, 500, 400, 500.4), (100, 480, 400, 480.4)]
    rows = ([_line(110, 588 - 12 * k, 390, 596 - 12 * k) for k in range(4)]
            + [_line(110, 525 - 12 * k, 390, 533 - 12 * k) for k in range(4)])
    t = pm.table_regions(_page(upper + lower, rows))
    assert len(t) == 2


def test_a_header_double_rule_stays_inside_its_table():
    rules = [(100, 600, 400, 600.5), (100, 585, 400, 585.4), (100, 582.6, 400, 583.0),
             (100, 560, 400, 560.4), (100, 540, 400, 540.4)]
    rows = [_line(110, 588, 390, 596)] + [_line(110, 565 - 12 * k, 390, 573 - 12 * k) for k in range(2)]
    assert len(pm.table_regions(_page(rules, rows))) == 1


def test_a_table_splits_into_cells_at_its_column_gutters():
    rules, rows = _booktabs()
    t = pm.table_regions(_page(rules, rows))[0]
    cells = pm.table_cells(_page(rules, rows), t)
    assert {(c["row"], c["col"]) for c in cells} == {(r, k) for r in range(4) for k in range(2)}


def test_a_glyph_outside_the_rules_is_not_a_cell():
    """lib:5fd87021b5be p166: the theorem number `6.6.` stands left of the
    rules on the first row's baseline."""
    rules, rows = _booktabs()
    outside = _line(60, rows[0].rect[1], 80, rows[0].rect[3], cells=((0, "66"),))
    rows[0].glyphs.extend(outside.glyphs)
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    assert all(c["rect"][0] >= 98 for c in pm.table_cells(p, t))


def _long_table(caption: bool):
    """heldout2 pomp_2024 p13's shape: a full-width top rule with `Table 1.` right above it, a bottom rule
    600 pt below, and between them only the head's rules, cut at a spanner (another width)."""
    rules = [(100, 700, 500, 700.8), (100, 100, 500, 100.8), (100, 670, 380, 670.5), (380, 670, 500, 670.5),
             (380, 685, 500, 685.5)]
    rows = [_line(110, 650 - 14 * k, 490, 658 - 14 * k) for k in range(36)]
    lines = ([_line(100, 703, 140, 711, cells=((0, "Table1."),))] if caption else []) + rows
    return _page(rules, lines)


def test_a_table_caption_joins_its_rules_at_any_distance():
    t = pm.table_regions(_long_table(caption=True))
    assert len(t) == 1 and t[0]["rect"][1] == 100 and t[0]["rect"][3] == 700.8
    assert len(t[0]["lines"]) == 36 and t[0]["caption"] == {"label": "table", "number": "1"}


def test_without_a_caption_two_rules_far_apart_stay_apart():
    # the quarter-page chain stands: a page's top and bottom furniture rules are no table
    assert all(r["rect"][3] - r["rect"][1] < 200 for r in pm.table_regions(_long_table(caption=False)))
