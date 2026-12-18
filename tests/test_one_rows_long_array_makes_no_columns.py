r"""One row's long entry makes no columns of its own.

A three-column table (Transformation, Array, Description) whose Rotate row holds one long array,
`[\cos\theta \sin\theta \sin\theta \cos\theta 0 0]`, reaching 40 pt into the white before the Description column.
Each word space of that array was white in every row, the other rows' Description aligned beside them, and the
array was cut into five columns: the grid fell under half full and the table got no cells at all (TEDS 0).
The geometry is the page's, word by word, in points."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
pm = pytest.importorskip("pdfreader.project_mmd")
texmap = pytest.importorskip("pdfreader.texmap")

SIZE = 11.96


def _w(text, x0, x1, base):
    return dm.GlyphNode(id=f"g{x0}-{base}", page=1, rect=(x0, base - 0.25 * SIZE, x1, base + 0.7 * SIZE), text=text,
                        cid=-1, glyphname=None, fontname="ABCDEF+CMR12", family="text-cm", size=SIZE,
                        tex=texmap.TexToken(None, "unknown", None, "none"), matrix=(SIZE, 0, 0, SIZE, x0, base))


def _line(n, words, base):
    gs = [_w(t, a, b, base) for t, a, b in words]
    return dm.LineNode(id=f"l{n}", page=1, type="text", glyphs=gs,
                       rect=(gs[0].rect[0], gs[0].rect[1], gs[-1].rect[2], gs[0].rect[3]))


ROWS = [
    (740, [("Transformation", 96.0, 170.0), ("Array", 186.7, 216.3), ("Description", 346.2, 404.7)]),
    (725, [("Translate", 96.0, 143.8), ("[1", 186.7, 195.8), ("0", 199.0, 205.0), ("0", 208.0, 214.0),
           ("1", 217.0, 223.0), ("tx", 226.0, 236.0), ("ty]", 239.0, 254.5),
           ("Distance to translate the origin of", 346.2, 527.6)]),
    (712, [("coordinate system", 346.2, 440.0)]),
    (697, [("Scale", 96.0, 122.0), ("[sx", 186.7, 200.0), ("0", 203.0, 209.0), ("0", 212.0, 218.0),
           ("sy", 221.0, 233.0), ("0", 236.0, 242.0), ("0]", 245.0, 257.0),
           ("Factor to scale old coordinate sys-", 346.2, 527.6)]),
    (684, [("tem by", 346.2, 382.0)]),
    (669, [("Rotate", 96.0, 130.6), ("[cos", 186.7, 210.0), ("θ", 211.5, 218.0), ("sin", 221.0, 240.0),
           ("θ", 241.5, 248.0), ("sin", 251.0, 270.0), ("θ", 271.5, 279.7), ("cos", 285.3, 301.0),
           ("θ", 306.9, 312.3), ("0", 316.0, 321.8), ("0]", 325.2, 331.0),
           ("Rotate coordinate system by angle", 346.2, 527.6)]),
    (656, [("θ counterclockwise", 346.2, 441.2)]),
    (641, [("Skew", 96.0, 122.0), ("[1", 186.7, 195.8), ("tan", 198.0, 215.0), ("α", 216.0, 222.0),
           ("tan", 225.0, 242.0), ("β", 243.0, 249.0), ("1", 252.0, 258.0), ("0", 261.0, 267.0),
           ("0]", 270.0, 289.8), ("Skew the x axis by an angle α and the", 346.2, 527.6)]),
    (628, [("y axis by an angle β", 346.2, 450.0)]),
]


def test_a_long_array_in_one_row_stays_in_its_column():
    lines = [_line(n, words, base) for n, (base, words) in enumerate(ROWS)]
    page = SimpleNamespace(lines=lines, page_rules=[], page=1)
    t = {"rect": (90.0, 620.0, 533.6, 756.7), "lines": list(range(len(lines)))}
    cells = pm.table_cells(page, t)
    cols = {c["col"] + c.get("col_span", 1) for c in cells}
    assert max(cols) == 3, sorted((c["row"], c["col"], "".join(g.text for g in c["glyphs"])) for c in cells)
    rotate = [c for c in cells if any(g.text == "cos" for g in c["glyphs"])]
    assert len(rotate) == 1 and rotate[0]["col"] == 1
