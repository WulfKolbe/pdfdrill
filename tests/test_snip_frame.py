"""T-0186: a /v3/text lines.json goes into a scan TIFF's pixel frame (snip_frame), and every box is checked against
its line's ink.

The page here is drawn: lines of differing length at a fixed pitch, which is what makes a one-pitch shift look
right to a per-box check and wrong to the whole page. The dataset never enters the repo; volume 006 is read where the
dataset is on this machine (work/zbmath/data, git-ignored), from the ORIGINAL, never a copy under work/run-files."""
import json
import pathlib
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import snip_frame as sf  # noqa: E402
from pdfdrill.mathpix_snip import response_to_lines  # noqa: E402

W, H, PITCH, LINE = 1200, 1700, 60, 30
LENGTHS = [1000, 1000, 1000, 640, 0, 1000, 1000, 820, 1000, 380, 0, 900, 1000, 1000, 560, 1000, 1000, 1000,
           700, 0, 1000, 1000, 450, 1000, 1000]


def page():
    """(ink, lines.json): each line a band of text-like ink, its box drawn round it as MathPix draws one"""
    ink = np.zeros((H, W), bool)
    lines = []
    for i, n in enumerate(LENGTHS):
        if not n:
            continue
        y = 100 + i * PITCH
        x0 = 100 + (40 if i in (5, 11, 20) else 0)
        for x in range(x0, x0 + n, 9):                      # letters: 6 px of ink, 3 px of space
            ink[y:y + LINE, x:x + 6] = True
        ink[y - 8:y, x0 + 50:x0 + 53] = True                 # an ascender reaching toward the line above
        lines.append({"region": {"top_left_x": x0 - 4, "top_left_y": y - 10, "width": n + 8,
                                 "height": LINE + 20}, "text": "x", "latex": []})
    return ink, {"pages": [{"page": 1, "page_width": W, "page_height": H, "lines": lines}]}


def test_equal_sizes_are_the_identity_and_every_box_holds_its_line():
    ink, lj = page()
    f = sf.fit_frame(lj, ink)
    assert (f["how"], f["sx"], f["sy"], f["dx"], f["dy"]) == ("identity", 1.0, 1.0, 0, 0)
    assert f["share"] == 1.0


def test_a_wrong_frame_fails_the_ink_check():
    ink, lj = page()
    regions = [l["region"] for l in lj["pages"][0]["lines"]]
    ok, n = sf.score(ink, regions, {"sx": 1, "sy": 1, "dx": 0, "dy": PITCH // 2})
    assert ok / n < 0.5


@pytest.mark.parametrize("dx,dy", [(-37, -53), (25, 40)])
def test_a_crop_or_pad_is_found_as_an_offset(dx, dy):
    ink, lj = page()
    moved = np.zeros((H + 60, W + 60), bool)
    moved[max(0, dy):, max(0, dx):][:H - max(0, -dy), :W - max(0, -dx)] = ink[max(0, -dy):, max(0, -dx):]
    f = sf.fit_frame(lj, moved)
    assert f["sx"] == 1.0 and abs(f["dx"] - dx) <= 4 and abs(f["dy"] - dy) <= 4, f
    assert f["share"] >= 0.95


def test_a_shift_by_one_line_pitch_is_found():
    """every box would sit on SOME line at the wrong frame; only the page's line lengths tell which"""
    ink, lj = page()
    moved = np.zeros_like(ink)
    moved[PITCH:] = ink[:-PITCH]
    f = sf.fit_frame(lj, np.pad(moved, ((0, 10), (0, 0))))
    assert abs(f["dy"] - PITCH) <= 4 and abs(f["dx"]) <= 4, f


def test_a_rescale_is_found():
    from PIL import Image
    ink, lj = page()
    small = np.asarray(Image.fromarray(ink).resize((int(W * 0.9), int(H * 0.9)), Image.NEAREST))
    f = sf.fit_frame(lj, small)
    assert abs(f["sx"] - 0.9) <= 0.011 and abs(f["dx"]) <= 6 and abs(f["dy"]) <= 6, f
    assert f["share"] >= 0.95


def test_the_lines_json_is_moved_and_logs_its_frame():
    ink, lj = page()
    moved = np.zeros((H + 60, W + 60), bool)
    moved[40:40 + H, 25:25 + W] = ink
    out, f = sf.to_tiff_frame(lj, moved)
    p = out["pages"][0]
    assert (p["page_width"], p["page_height"]) == (W + 60, H + 60)
    assert p["snip"]["frame"]["how"] and "tried" in p["snip"]["frame"]
    first = p["lines"][0]["region"]
    assert abs(first["top_left_x"] - (96 + 25)) <= 4 and abs(first["top_left_y"] - (90 + 40)) <= 4
    assert all(l["snip"]["ink_inside"] >= 0.9 for l in p["lines"])
    assert lj["pages"][0]["lines"][0]["region"]["top_left_x"] == 96      # the input is not changed


ZBMATH = ROOT / "work" / "zbmath" / "data"


@pytest.mark.skipif(not ZBMATH.is_dir(), reason="the zbMATH dataset is local only (zbMATH terms): a fresh clone has none")
def test_volume_006_is_the_identity_at_tiff_equals_json_plus_4():
    # the dataset is here, so a missing response or scan FAILS (read_text / tif_ink raise), it does not skip
    for n in range(1, 21):
        lj, _ = response_to_lines(json.loads((ZBMATH / "jsons_united" / "006" / f"{n:08d}.json").read_text()))
        f = sf.fit_frame(lj, sf.tif_ink(ZBMATH / "gdz" / "PPN245319514_0006" / f"{n + 4:08d}.tif"))
        assert f["how"] == "identity" and f["share"] >= 0.95, (n, f["share"])
