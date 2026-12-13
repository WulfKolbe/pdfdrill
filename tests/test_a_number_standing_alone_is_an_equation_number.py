"""A line that is only `(3.91)`, at its column's edge by a display, is an equation number.

`_split_equation_numbers` splits a number off its display's line. A number that is a line of its
own stayed `text`: 269 of them beside 857 typed ones on the T1 pages (2026-12-12), e.g.
1511.08771 p71's (3.90), (3.91), (3.96), (3.97)."""
from pdfreader import docmodel_six as dm


def rec(i, typ, text, x, y, w, h=38):
    return {"id": str(i), "type": typ, "text": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


def types(*lines):
    col = {"id": "c", "type": "column", "text": "",
           "region": {"top_left_x": 250, "top_left_y": 100, "width": 1578, "height": 2600}}
    data = dm.join_aligned_rows({"pages": [{"lines": [col, *lines]}]})
    return {r["id"]: r["type"] for r in data["pages"][0]["lines"]}


DISPLAY = "\\[\n\\mu \\frac{dg}{d\\mu} = \\beta(g),\n\\]"


def test_beside_its_display():          # (3.96)
    assert types(rec(1, "math", DISPLAY, 934, 2210, 206, 86),
                 rec(2, "text", "(3.96)", 1728, 2234, 96))["2"] == "equation_number"


def test_under_a_display_that_fills_the_line():          # (3.91)
    assert types(rec(1, "math", DISPLAY, 250, 1325, 1578, 142),
                 rec(2, "text", "(3.91)", 1728, 1475, 96))["2"] == "equation_number"


def test_at_the_left_edge_over_its_display():          # leqno, 2103.01507 p302 (A.3.40)
    assert types(rec(1, "text", "(A.3.40)", 250, 400, 120),
                 rec(2, "math", DISPLAY, 600, 445, 500, 60))["1"] == "equation_number"


def test_beside_a_diagram():          # 2002.06055 p259 (9.1.5)
    assert types(rec(1, "text", "(9.1.5)", 250, 500, 110),
                 rec(2, "diagram", "", 600, 400, 500, 260))["1"] == "equation_number"


def test_the_end_of_a_paragraph_is_text():
    assert types(rec(1, "text", "as was shown in", 250, 300, 1578),
                 rec(2, "text", "(5)", 250, 346, 50),
                 rec(3, "text", "Next we show", 250, 392, 900))["2"] == "text"


def test_a_table_head_is_text():
    assert types(rec(1, "text", "(1)", 900, 300, 50),
                 rec(2, "text", "(2)", 1778, 300, 50))["2"] == "text"


def test_a_number_away_from_the_edge_is_text():
    assert types(rec(1, "math", DISPLAY, 300, 300, 200, 60),
                 rec(2, "text", "(5)", 900, 310, 50))["2"] == "text"


def test_beside_a_display_typed_as_text():          # 1510.06699 p47 (A1)
    assert types(rec(1, "text", "$x = y$ and $z = w$,", 500, 300, 800),
                 rec(2, "text", "(A1)", 1770, 300, 58))["2"] == "equation_number"


def test_a_word_in_brackets_is_text():
    assert types(rec(1, "math", DISPLAY, 934, 2210, 206, 86),
                 rec(2, "text", "(mod)", 1728, 2234, 96))["2"] == "text"
