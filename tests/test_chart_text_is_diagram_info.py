"""Text drawn in a figure is the figure's: `diagram_info` under a `diagram`
line (board 2312.11532 p7, Figure 3's 43 chart lines read as body text).
A sub-caption `(a) ...` and a paragraph's wrapped last word stay text."""
from types import SimpleNamespace as NS

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def _ln(x0, y0, x1, y1, size=8.0):
    g = NS(size=size)
    return NS(rect=(x0, y0, x1, y1), glyphs=[g])


def _out_and_page():
    lines = [_ln(110, 600, 130, 608),          # `k=5` inside the plot
             _ln(80, 650, 90, 700),            # rotated axis name, 2 em left
             _ln(100, 560, 190, 570),          # `(a) 20NG-NPMI.` sub-caption
             _ln(200, 590, 260, 600),          # `bottom-left.` beside it
             _ln(60, 300, 500, 310, 10.0)]     # body text far below
    page = NS(page=2, rect=(0, 0, 600, 800), lines=lines, diagrams=[(100, 580, 250, 740)])
    texts = [("text", "k=5"), ("rotated_text", "NPMI"), ("text", "(a) 20NG-NPMI."),
             ("text", "bottom-left."), ("text", "Body text of the page, long enough.")]
    recs = [{"id": "L%d" % i, "type": t, "text": x, "_i": i} for i, (t, x) in enumerate(texts)]
    return {"pages": [{"lines": recs}]}, page


def test_chart_labels_go_under_a_diagram_line():
    out, page = _out_and_page()
    dm._add_diagram_containers(out, [page], 1.0)
    recs = {r["id"]: r for r in out["pages"][0]["lines"]}
    dia = [r for r in out["pages"][0]["lines"] if r["type"] == "diagram"]
    assert len(dia) == 1 and set(dia[0]["children_ids"]) == {"L0", "L1"}
    assert recs["L0"]["type"] == recs["L1"]["type"] == "diagram_info"
    assert recs["L0"]["parent_id"] == dia[0]["id"]


def test_a_subcaption_a_sentence_end_and_body_text_stay_text():
    out, page = _out_and_page()
    dm._add_diagram_containers(out, [page], 1.0)
    recs = {r["id"]: r for r in out["pages"][0]["lines"]}
    assert recs["L2"]["type"] == "text" and recs["L3"]["type"] == "text"
    assert recs["L4"]["type"] == "text"
