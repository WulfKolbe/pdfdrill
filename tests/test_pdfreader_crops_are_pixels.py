"""pdfreader's pages are in 400 dpi pixels (`px_per_pt` 5.555556 beside `page_width`), as the glyph reader's are.
Its source names it `pdfreader-<commit>` (and `pdfreader modules/stream` before that): not in
`_PAGE_PIXEL_SOURCES`, `image_ref` appended `units=pt` and asked for a pixel region as points, a crop of nothing on
every page it read. Until the frame is read from the reading itself, the reader is named."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.mathpix import _is_page_pixel_source, image_ref

REGION = {"top_left_x": 536, "top_left_y": 897, "width": 1855, "height": 182}


def test_pdfreader_is_a_page_pixel_source_by_any_of_its_names():
    for name in ("pdfreader", "pdfreader-ad4a3a5", "pdfreader modules/stream", "pdfreader modules/scan"):
        assert _is_page_pixel_source(name), name


def test_a_pdfreader_crop_is_not_asked_for_in_points():
    url = image_ref("27fca2fa4e9371fb-9", REGION, "pdfreader-ad4a3a5")
    assert "units=pt" not in url and "top_left_y=897" in url, url


def test_a_name_that_only_begins_like_it_is_not_one():
    assert not _is_page_pixel_source("pdfreaderx")
    assert "units=pt" in image_ref("27fca2fa4e9371fb-9", REGION, "pdfminer-docmodel")
