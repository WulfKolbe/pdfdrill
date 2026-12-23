"""A reading's regions are in the frame its pages declare: `px_per_pt` beside `page_width` means pixels at that
scale, whoever wrote the reading. The frame was taken from the reader's NAME, and our own glyph reader's pages
(`pdfminer-docmodel`, 3.47 px/pt on a 2125 x 2750 page) were cropped as points: `top_left_y=2227&units=pt` on a page
about 830 pt tall, a crop of nothing (the image server scales `units=pt` by pyramid_dpi/72)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.main import declared_px_per_pt
from docmodel.mathpix import image_ref

REGION = {"top_left_x": 828, "top_left_y": 2227, "width": 505, "height": 31}


def test_a_page_that_declares_pixels_is_cropped_in_pixels_whatever_its_reader():
    url = image_ref("acta-11", REGION, "pdfminer-docmodel", 3.472222)
    assert "units=pt" not in url and "top_left_y=2227" in url, url


def test_a_reading_that_declares_nothing_keeps_the_frame_of_its_name():
    assert "units=pt" in image_ref("acta-11", REGION, "pdfminer-docmodel")
    assert "units=pt" not in image_ref("acta-11", REGION, "glyphdrill3")


def test_only_a_unanimous_positive_declaration_counts():
    assert declared_px_per_pt({"pages": [{"px_per_pt": 3.472222}, {"px_per_pt": 3.472222}]}) == 3.472222
    assert declared_px_per_pt({"pages": [{"px_per_pt": 3.472222}, {}]}) is None
    assert declared_px_per_pt({"pages": [{"px_per_pt": 3.47}, {"px_per_pt": 5.555556}]}) is None
    assert declared_px_per_pt({"pages": [{"px_per_pt": 0}]}) is None
    assert declared_px_per_pt({"pages": []}) is None
