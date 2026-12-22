"""T-0184: `pdfdrill snip --preset zbmath` sends the zbMATH Open OCR dataset's /v3/text request exactly
(Zenodo 10.5281/zenodo.14253145), and `pdfdrill snip --read` turns one such response into lines.json offline.

No test here calls MathPix. The dataset is under zbMATH terms and never enters the repo: the reader is tested on a
hand-built response of the same shape, and on the first 20 pages of volume 006 where the dataset is on this machine
(work/zbmath/data, git-ignored). It reads the ORIGINAL, never a copy under work/run-files: a cleanup by folder age took
that copy, and a gate that skips when its input is gone went silent instead of failing (pdfdrill-85, 2026-12-22)."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import mathpix_snip  # noqa: E402

#: the published request's options, as T-0184 quotes them
PUBLISHED = {
    "formats": ["text", "data", "html", "latex_normal"],
    "data_options": {"include_asciimath": True, "include_latex": True},
    "include_line_data": True,
    "include_detected_alphabets": True,
}


def _tif(tmp_path):
    p = tmp_path / "page.tif"
    p.write_bytes(b"II*\x00" + b"\x00" * 12)
    return p


def test_the_preset_is_the_published_request_key_for_key(tmp_path, monkeypatch):
    monkeypatch.setattr(mathpix_snip.net, "urlopen",
                        lambda *a, **k: pytest.fail("build_payload must not touch the network"))
    body = mathpix_snip.build_payload(str(_tif(tmp_path)), preset="zbmath")
    src = body.pop("src")
    assert src.startswith("data:image/tif;base64,")
    assert body == PUBLISHED
    # the default request is not the preset: no key of ours leaks into it
    default = mathpix_snip.build_payload(str(_tif(tmp_path)))
    assert "math_inline_delimiters" in default and "math_inline_delimiters" not in body


def test_the_preset_is_a_copy(tmp_path):
    a = mathpix_snip.build_payload(str(_tif(tmp_path)), preset="zbmath")
    a["formats"].append("x")
    a["data_options"]["include_latex"] = False
    b = mathpix_snip.build_payload(str(_tif(tmp_path)), preset="zbmath")
    b.pop("src")
    assert b == PUBLISHED


def test_an_unknown_preset_is_refused(tmp_path):
    with pytest.raises(ValueError):
        mathpix_snip.build_payload(str(_tif(tmp_path)), preset="nope")


#: a response of the dataset's shape: two prose lines (one with inline maths), a display, and an equation number
#: MathPix could not read (no text, an error_id)
RESPONSE = {
    "image_width": 2424, "image_height": 3504, "request_id": "r1", "version": "RSK-M116p1",
    "detected_alphabets": {"en": True, "ru": False},
    "data": [{"type": "asciimath", "value": "x"}, {"type": "latex", "value": "x"},
             {"type": "asciimath", "value": "a+b"}, {"type": "latex", "value": "a+b"}],
    "line_data": [
        {"type": "text", "text": "\nzunächst gilt", "cnt": [[112, 261], [112, 188], [2083, 188], [2083, 261]],
         "data": [], "included": True, "confidence": 0.9, "confidence_rate": 0.99, "after_hyphen": False},
        {"type": "text", "text": "für \\( x \\) gilt", "cnt": [[112, 325], [112, 251], [2083, 244], [2083, 318]],
         "data": [{"type": "asciimath", "value": "x"}, {"type": "latex", "value": "x"}], "included": True},
        {"type": "math", "text": "\\[ a+b \\]", "cnt": [[900, 400], [900, 340], [1300, 340], [1300, 400]],
         "data": [{"type": "asciimath", "value": "a+b"}, {"type": "latex", "value": "a+b"}], "included": True},
        {"type": "equation_number", "cnt": [[2000, 400], [2000, 340], [2080, 340], [2080, 400]],
         "included": False, "error_id": "image_not_supported"},
    ],
}


def test_every_line_data_entry_is_accounted_for():
    lj, a = mathpix_snip.response_to_lines(RESPONSE)
    page = lj["pages"][0]
    assert (page["page_width"], page["page_height"]) == (2424, 3504)
    assert [l["type"] for l in page["lines"]] == ["text", "text", "math", "equation_number"]
    assert a["unread"] == {"equation_number/image_not_supported": 1}
    assert a["written"] == a["line_data"] == 4
    assert a["maths"] == a["maths_in_response"] == 2 and a["maths_unpaired"] == 0
    second = page["lines"][1]
    assert second["snip"]["latex"] == ["x"]
    # the box is the contour's, in the image's pixel frame
    assert second["region"] == {"top_left_x": 112, "top_left_y": 244, "width": 1971, "height": 81}
    assert page["lines"][0]["text"] == "zunächst gilt"
    assert page["snip"]["detected_alphabets"] == ["en"]


def test_snip_read_writes_into_the_current_directory_not_beside_the_response(tmp_path, monkeypatch):
    from pdfdrill.commands import cmd_snip_read
    data = tmp_path / "dataset"
    data.mkdir()
    (data / "00000001.json").write_text(json.dumps(RESPONSE))
    run = tmp_path / "run"
    run.mkdir()
    monkeypatch.chdir(run)
    out = cmd_snip_read(str(data / "00000001.json"))
    assert sorted(p.name for p in data.iterdir()) == ["00000001.json"]
    written = json.loads((run / "00000001.lines.json").read_text())
    assert len(written["pages"][0]["lines"]) == 4
    assert "lines 4, unread equation_number/image_not_supported 1" in out
    assert "NOT ACCOUNTED" not in out
    (data / "plain.json").write_text(json.dumps({"text": "x"}))
    from pdfdrill.commands import SnipReadFailed
    with pytest.raises(SnipReadFailed, match="has no line_data"):
        cmd_snip_read(str(data / "plain.json"))


ZBMATH = ROOT / "work" / "zbmath" / "data"
DATASET = ZBMATH / "jsons_united" / "006"


@pytest.mark.skipif(not ZBMATH.is_dir(), reason="the zbMATH dataset is local only (zbMATH terms): a fresh clone has none")
def test_the_gate_on_the_local_dataset_copy():
    # the dataset is here, so its pages must be: a missing input FAILS, it does not skip
    files = [DATASET / f"{n:08d}.json" for n in range(1, 21)]
    assert all(f.is_file() for f in files), [f.name for f in files if not f.is_file()]
    for f in files:
        resp = json.loads(f.read_text())
        _lj, a = mathpix_snip.response_to_lines(resp)
        assert a["written"] == a["line_data"], f.name
        assert a["maths"] == a["maths_in_response"], f.name
        assert a["maths_unpaired"] == 0, f.name
