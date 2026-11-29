"""T-0178: a glyph wholly outside the CropBox is not on the page -- a
publisher's slug line above it, or held-out lib:4333fb33b38b p51's formula at
x -281..-143 -- and is not read. A letter the page edge cuts is printed."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")


def test_only_a_box_wholly_outside_is_out():
    box = (0.0, 0.0, 576.0, 792.0)
    assert not dm._wholly_outside((10, 10, 20, 20), box)
    assert dm._wholly_outside((10, 795, 20, 805), box)        # slug line above
    assert dm._wholly_outside((-281, 300, -143, 310), box)    # formula to the left
    # lib:7eb727c88efe p17: the edge cuts the `d` of `Claud`; it is printed
    assert not dm._wholly_outside((573.4, 494.8, 579.3, 505.3), box)


def test_a_box_in_another_frame_is_not_used():
    page = (0.0, 0.0, 612.0, 792.0)
    assert dm._visible_box((43, 87, 473, 747), page) == (43, 87, 473, 747)
    # a rotated page's box is stated in the unrotated frame
    assert dm._visible_box((0, 0, 792, 612), page) is None
    assert dm._visible_box(None, page) is None
