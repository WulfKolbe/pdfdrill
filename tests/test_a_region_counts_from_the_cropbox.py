"""Every pixel region in our lines.json counts x from the page's CropBox.

`_px_region` subtracts `page.rect[0]`; six records built their region by hand
as `round(x0 * k)` and set themselves that far right on a page whose CropBox
does not start at 0 -- 14 of the three sets' judged pages do (board
lib:d68e0271bd4d p334 at 43 pt, held-out lib:1a9ef681a685 p391 at 89 pt).
Among them were judged leaves: the split head and prose of a run-in heading,
a split equation number, a QED symbol."""
import pathlib
import re

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")

SRC = pathlib.Path(dm.__file__)


def test_no_region_takes_x_without_the_cropbox_origin():
    text = SRC.read_text(encoding="utf-8")
    bad = [m.group(0) for m in re.finditer(r'"top_left_x":\s*round\(([^()]*)\)', text)
           if "rect[0]" not in m.group(1)]
    assert bad == [], bad


def test_a_container_region_on_a_cropped_page_starts_at_its_ink():
    page = dm.PageNode(page=1, rect=(43.0, 87.0, 473.0, 747.0), lines=[])
    r = dm._px_region((96.1, 600.0, 125.9, 610.0), page, 2.0)
    assert r["top_left_x"] == round((96.1 - 43.0) * 2.0)
