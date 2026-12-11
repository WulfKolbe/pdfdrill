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


def _ruled_wrapped(top=600.0):
    """Four rows between five full rules; in every row the second cell wraps onto a second line."""
    rules = [(100, top - 30 * k, 400, top - 30 * k + 0.4) for k in range(5)]
    rows = []
    for k in range(4):
        y = top - 30 * k
        rows.append(_line(110, y - 13, 390, y - 4, cells=((0, "ab"), (150, "cd"))))
        rows.append(_line(110, y - 25, 390, y - 16, cells=((150, "ef"),)))
    return rules, rows


def test_a_ruled_row_holds_its_wrapped_lines():
    """board lib:d68e0271bd4d p334: 18 lines between 11 rules are MathPix's 10 rows, not 18;
    the wrapped second line joins its cell above it."""
    rules, rows = _ruled_wrapped()
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    cells = pm.table_cells(p, t)
    assert {(c["row"], c["col"]) for c in cells} == {(r, k) for r in range(4) for k in range(2)}
    second = next(c for c in cells if c["row"] == 0 and c["col"] == 1)
    assert "".join(g.text for g in second["glyphs"]) == "cdef"


def test_without_inner_rules_every_line_is_a_row():
    rules, rows = _ruled_wrapped()
    p = _page([rules[0], rules[-1]], rows)
    t = pm.table_regions(p)
    if t:                                               # the band may or may not stand without inner rules
        assert max(c["row"] for c in pm.table_cells(p, t[0])) == 7


def test_a_gutter_of_one_monospaced_advance_cuts_every_column():
    """board RE4B-DE p559: a hex dump in DejaVu Sans Mono 8.97 pt, glyph boxes of one advance (5.4 pt), byte
    pairs one blank apart. The gutter is 0.602 em; sampled at whole points it was 5 samples or 6 by where it
    fell, and 16 columns read as 8."""
    def mono(x, y0, y1, ch):
        g = _g(x, y0, y1, ch)
        g.size = 8.9664
        g.rect = (x, y0, x + 5.4, y1)
        return g

    def row(y):
        gs = [mono(103.3 + 16.2 * k + 5.4 * j, y - 9, y, "6f"[j]) for k in range(8) for j in range(2)]
        gs += [mono(250 + 5.4 * j, y - 9, y, ".") for j in range(8)]        # the dump's ASCII column
        return dm.LineNode(id="h%s" % y, page=1, rect=(100, y - 9, 400, y), type="text", glyphs=gs)

    rules = [(100, 600, 400, 600.4), (100, 589, 400, 589.4), (100, 540, 400, 540.4)]
    p = _page(rules, [row(586 - 11 * k) for k in range(4)])
    t = pm.table_regions(p)[0]
    cells = pm.table_cells(p, t)
    assert max(c["col"] + c["col_span"] for c in cells) == 9


def test_a_wrapped_cell_reads_as_one_cell_and_is_set_as_its_lines():
    """The grid's cell is its lines joined by a blank, as MathPix writes it; the judge sets every leaf as one
    line in its box, so the cell's lines are its children (d68e p334: set as one line, 366 of 1408 glyphs went
    unpaired and the residual rose 0 -> 0.58)."""
    rules, rows = _ruled_wrapped()
    out = dm.to_lines_json([_page(rules, rows)])["pages"][0]["lines"]
    cell = next(l for l in out if l["type"] == "simple_cell" and l["cell_row"] == 0 and l["cell_column"] == 1)
    assert cell["text"] == "cd ef"
    kids = [l for l in out if l.get("parent_id") == cell["id"]]
    assert [k["text"] for k in kids] == ["cd", "ef"] and cell["children_ids"] == [k["id"] for k in kids]
    assert kids[0]["region"]["top_left_y"] < kids[1]["region"]["top_left_y"]
    table = next(l for l in out if l["type"] == "table")
    assert not set(table["children_ids"]) & {k["id"] for k in kids}


def test_a_booktabs_group_between_two_midrules_keeps_its_rows():
    """heldout2 2024.emnlp-main.153 p6: rules between GROUPS of rows; every line starts a first-column cell,
    so each is a row of its own (as one ruled row, the group read `20 930 930 812`, TEDS 0.89 -> 0)."""
    top = 600.0
    rules = [(100, top, 400, top + 0.4), (100, top - 15, 400, top - 14.6),
             (100, top - 55, 400, top - 54.6), (100, top - 95, 400, top - 94.6)]
    rows = [_line(110, top - 13, 390, top - 4)]
    rows += [_line(110, top - 28 - 12 * k, 390, top - 19 - 12 * k) for k in range(3)]
    rows += [_line(110, top - 68 - 12 * k, 390, top - 59 - 12 * k) for k in range(2)]
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    assert max(c["row"] for c in pm.table_cells(p, t)) == 5


def test_an_aligned_narrow_gutter_is_a_column():
    """board lib:d68e0271bd4d p334: `100 DC`, `209 QUIZ` -- two columns one word space (0.5 em) apart, the
    second starting at one x in every row. MathPix reads them as two columns."""
    rules, _ = _booktabs()
    rows = [_line(110, 487 - 12 * k, 390, 495 - 12 * k, cells=((0, "abc"), (20, "de"), (150, "fg")))
            for k in range(4)]
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    assert max(c["col"] + c["col_span"] for c in pm.table_cells(p, t)) == 3


def test_a_word_space_that_wanders_is_not_a_column():
    """...but a word space inside a cell falls at a different x in every row (`100 DC` must not teach the
    reader to cut `xml:id, type` in two)."""
    rules, _ = _booktabs()
    rows = [_line(110, 487 - 12 * k, 390, 495 - 12 * k,
                  cells=((0, "a" * (2 + 2 * k)), (5 * (2 + 2 * k) + 5, "de"), (150, "fg")))
            for k in range(4)]
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    assert max(c["col"] + c["col_span"] for c in pm.table_cells(p, t)) == 2


def test_a_unit_after_aligned_numbers_stays_in_its_cell():
    """heldout lib:a66626da9d06 p197: `85 %`, `56 %` -- the numbers right-aligned, the `%` one space after at
    one x in every row. Aligned, but no word starts there: one cell (cut, TEDS 0.50 -> 0.38)."""
    rules, _ = _booktabs()
    rows = [_line(110, 487 - 12 * k, 390, 495 - 12 * k, cells=((0, "ab"), (150, "85"), (165, "%")))
            for k in range(4)]
    p = _page(rules, rows)
    t = pm.table_regions(p)[0]
    assert max(c["col"] + c["col_span"] for c in pm.table_cells(p, t)) == 2


def _continued(caption: str):
    """1511.08771 p2709's shape: `Table 560 (continued)` over a double rule, one head line, a double rule,
    then the body to a closing rule far below and no rule between."""
    rules = [(100, 700, 500, 700.4), (100, 698.5, 500, 698.9), (100, 684, 500, 684.4), (100, 682.5, 500, 682.9),
             (100, 100, 500, 100.4)]
    head = _line(110, 687, 490, 696, cells=((0, "head"),))
    rows = [_line(110, 660 - 14 * k, 490, 668 - 14 * k) for k in range(30)]
    return _page(rules, [_line(200, 703, 300, 711, cells=((0, caption),)), head] + rows)


def test_a_continued_table_caption_is_a_caption():
    t = pm.table_regions(_continued("Table560(continued)"))
    assert len(t) == 1 and t[0]["caption"] == {"label": "table", "number": "560"}


def test_a_captioned_head_band_goes_on_to_its_closing_rule():
    t = pm.table_regions(_continued("Table560(continued)"))
    assert t[0]["rect"][1] == 100 and len(t[0]["lines"]) == 31


def test_a_line_that_merely_starts_with_table_n_is_no_caption():
    t = pm.table_regions(_continued("Table560shows"))
    assert all(r["rect"][3] - r["rect"][1] < 200 for r in t)


def _crossed(with_column_rule: bool = True):
    """lib:840d3e7b6fef p242's truth table: one rule under the head, a column rule after the first column
    drawn in one piece per row, no frame."""
    rules = [(100, 500, 300, 500.2)]
    if with_column_rule:
        rules += [(140, 486 + 14 * k, 140, 500 + 14 * k) for k in (-3, -2, -1, 0, 1)]
    head = _line(105, 503, 295, 511, cells=((0, "P"), (60, "Q"), (120, "PQ")))
    rows = [_line(105, 488 - 14 * k, 295, 496 - 14 * k, cells=((0, "tr"), (60, "fa"), (120, "tr")))
            for k in range(3)]
    return _page(rules, [head] + rows)


def test_a_head_rule_crossed_by_a_column_rule_is_a_table():
    t = pm.table_regions(_crossed())
    assert len(t) == 1 and len(t[0]["lines"]) == 4
    assert t[0]["rect"][0] == 100 and t[0]["rect"][2] == 300


def test_a_lone_rule_with_no_column_rule_is_no_table():
    assert pm.table_regions(_crossed(with_column_rule=False)) == []


def test_a_table_caption_between_two_rule_groups_parts_two_tables():
    """830_paper p7: Table 6's caption sits 56 pt under Table 5's bottom rule, inside the quarter-page chain."""
    def table(top):
        rules = [(100, top, 400, top + 0.4), (100, top - 13, 400, top - 12.6), (100, top - 15, 400, top - 14.6),
                 (100, top - 55, 400, top - 54.6)]
        rows = [_line(110, top - 11, 390, top - 3)] + [_line(110, top - 27 - 12 * k, 390, top - 19 - 12 * k)
                                                       for k in range(3)]
        return rules, rows
    r1, l1 = table(600)
    r2, l2 = table(510)
    cap = _line(100, 515, 400, 523, cells=((0, "Table6:"),))
    t = pm.table_regions(_page(r1 + r2, l1 + [cap] + l2))
    assert sorted(round(x["rect"][3]) for x in t) == [510, 600]
    assert all(len(x["lines"]) == 4 for x in t)


def test_a_rule_through_a_merged_line_parts_its_rows():
    """lib:b5bb54d3f554 p163: the reader joined `x | -2 1 3` and `f(x) | ...` into one line; the head rule
    runs between them."""
    rules = [(100, 500, 300, 500.2)] + [(140, 486 + 14 * k, 140, 500 + 14 * k) for k in (0, 1)]
    up = [_g(105 + 60 * k, 503, 511, ch) for k, ch in enumerate("abc")]
    down = [_g(105 + 60 * k, 489, 497, ch) for k, ch in enumerate("def")]
    ln = dm.LineNode(id="m", page=1, rect=(100, 489, 300, 511), type="text", glyphs=up + down)
    p = _page(rules, [ln])
    t = pm.table_regions(p)
    assert len(t) == 1
    cells = pm.table_cells(p, t[0])
    assert sorted({c["row"] for c in cells}) == [0, 1]
    assert {"".join(g.text for g in c["glyphs"]) for c in cells if c["row"] == 0} == {"a", "b", "c"}


def test_a_head_row_joined_with_the_prose_above_the_top_rule_is_the_tables():
    """lib:8ca48a6a4709 p130: the reader joined `following values.` (above the top rule) with the head
    row `A1(a) A2(a) ...` (below it) into one line."""
    rules = [(100, 500, 400, 500.4), (100, 486, 400, 486.4), (100, 460, 400, 460.4)]
    prose = [_g(60 + 5 * k, 506, 514, "p") for k in range(4)]
    head = [_g(110 + 60 * k, 489, 497, ch) for k, ch in enumerate("abcde")]
    merged = dm.LineNode(id="m", page=1, rect=(60, 489, 400, 514), type="text", glyphs=prose + head)
    body = _line(110, 470, 390, 478, cells=((0, "x"), (60, "y"), (120, "z"), (180, "u"), (240, "v")))
    p = _page(rules, [merged, body])
    t = pm.table_regions(p)
    assert len(t) == 1 and 0 in t[0]["lines"]
    cells = pm.table_cells(p, t[0])
    assert all(g.text != "p" for c in cells for g in c["glyphs"])
    assert {"".join(g.text for g in c["glyphs"]) for c in cells if c["row"] == 0} == set("abcde")


def test_a_tables_cells_stand_where_its_lines_stood():
    """The list's order is the reading order (order-score, state 164): cells appended after the page read the
    table last (held-out lib:2d00cd5eafc2 p195 0.98 -> 0.69). They stand where the lines they replace stood."""
    rules, rows = _ruled_wrapped()
    after = _line(110, 400, 390, 409, cells=((0, "zz"),))
    out = dm.to_lines_json([_page(rules, rows + [after])])["pages"][0]["lines"]
    leaves = [l for l in out if not l.get("children_ids") and l.get("text")]
    tab = next(l["id"] for l in out if l["type"] == "table")
    k_cell = max(n for n, l in enumerate(leaves) if str(l.get("parent_id", "")).startswith(tab))
    k_after = next(n for n, l in enumerate(leaves) if l["text"] == "zz")
    assert k_cell < k_after



def test_a_row_rule_drawn_in_pieces_is_one_rule():
    """heldout2 lib:482886358b85 p1: each row rule is four pieces (25, 304, 59, 70 pt) with a 0.5 pt square at
    every crossing; the 25 pt piece over the first column fell under the band's width floor and the table
    lost that column."""
    pieces = []
    for y in (600, 570, 540):
        xs = [(66.8, 91.9), (92.4, 396.6), (397.1, 456.1), (456.6, 526.9)]
        for a, b in xs:
            pieces.append((a, y, b, y + 0.4))
            pieces.append((b, y, b + 0.5, y + 0.5))
    for x in (66.4, 91.9, 396.6, 456.1, 526.9):      # the column rules, stopping short of each crossing
        for y0, y1 in ((540.5, 569.9), (570.5, 599.9)):
            pieces.append((x, y0, x + 0.5, y1))
    joined = [r for r in pm._joined_pieces(pieces) if r[2] - r[0] > 10 and r[3] - r[1] < 2]
    assert len(joined) == 3 and all(abs(r[0] - 66.8) < 0.01 and abs(r[2] - 527.4) < 0.01 for r in joined)


def test_a_head_rule_cut_at_a_spanner_stays_two_rules():
    """heldout2 pomp_2024 p13: the rule under the head is cut where a spanner's rule begins (52-447, 447-550 pt)
    and no column rule meets the cut; joined, it was a full-width rule that ended the table after its head."""
    rules = [(52.0, 669.0, 447.25, 669.5), (447.25, 669.0, 550.0, 669.5), (447.25, 687.1, 550.0, 687.6)]
    flat = sorted(r for r in pm._joined_pieces(rules) if abs(r[1] - 669.0) < 0.1)
    assert flat == [(52.0, 669.0, 447.25, 669.5), (447.25, 669.0, 550.0, 669.5)]
