"""T-0188: `snip --read` writes the PDF route's MathPix lines.json, field for field, one file per document.

One schema (mathpix_snip.shape_problems) is held to both routes: a page MathPix read from a PDF
(tests/fixtures/mathpix-pdf-route-1805.01788-p3.lines.json, arXiv 1805.01788 p3, /v3/pdf as stored) and snip's
output from hand-built /v3/text responses. No call to MathPix."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
from pdfdrill import mathpix_snip as ms  # noqa: E402
from test_snip_zbmath import RESPONSE  # noqa: E402
from test_zbscore import TEXT, W, H, _page  # noqa: E402

PDF_ROUTE = ROOT / "tests" / "fixtures" / "mathpix-pdf-route-1805.01788-p3.lines.json"


def test_the_pdf_routes_file_has_the_shape():
    assert ms.shape_problems(json.loads(PDF_ROUTE.read_text())) == []


def test_snips_file_has_the_same_shape_and_field_types(tmp_path, monkeypatch):
    from pdfdrill.commands import cmd_snip_read
    (tmp_path / "a.json").write_text(json.dumps(RESPONSE))
    (tmp_path / "b.json").write_text(json.dumps(dict(RESPONSE, request_id="r2")))
    monkeypatch.chdir(tmp_path)
    out = cmd_snip_read([str(tmp_path / "a.json"), str(tmp_path / "b.json")])
    d = json.loads((tmp_path / "a.lines.json").read_text())
    assert ms.shape_problems(d) == [], ms.shape_problems(d)
    assert [p["page"] for p in d["pages"]] == [1, 2] and "2 pages" in out
    assert [p["image_id"] for p in d["pages"]] == ["a-1", "a-2"]                  # named after the file
    pdf = json.loads(PDF_ROUTE.read_text())
    ref_line = next(l for l in pdf["pages"][0]["lines"] if l["type"] == "text")
    for l in d["pages"][0]["lines"]:
        assert set(ms.LINE_FIELDS) <= set(l) and set(l) - set(ref_line) <= {"snip"}
        for k in ms.LINE_FIELDS:
            if l[k] is not None and ref_line.get(k) is not None:
                assert type(l[k]) is type(ref_line[k]) or {type(l[k]), type(ref_line[k])} <= {int, float}, k
    assert set(d["pages"][0]) - set(pdf["pages"][0]) == {"snip", "source"}       # source: per page, as our readers do


def test_each_field_is_derived_as_documented():
    lj, a = ms.response_to_lines(RESPONSE, page=3, name="x.json")
    pg = lj["pages"][0]
    assert pg["image_id"] == "" and pg["languages_detected"] == [] and pg["snip"]["detected_alphabets"] == ["en"]
    first, second, display, unread = pg["lines"]
    assert first["text"] == "zunächst gilt" and first["text_display"] == "\nzunächst gilt"
    assert first["conversion_output"] is True and first["line"] == 1 and first["column"] == 0
    assert first["font_size"] is None and first["is_printed"] is True and first["is_handwritten"] is False
    assert second["snip"]["latex"] == ["x"] and display["type"] == "math"
    # an entry MathPix could not read is a line, as the PDF route keeps its unread lines
    assert unread["type"] == "equation_number" and unread["text"] == "" and unread["conversion_output"] is False
    assert unread["snip"]["error_id"] == "image_not_supported"
    assert a["written"] == a["line_data"] == 4 and a["unread"] == {"equation_number/image_not_supported": 1}
    assert len({l["id"] for l in pg["lines"]}) == 4
    assert ms.response_to_lines(RESPONSE, page=3)[0]["pages"][0]["lines"][0]["id"] == first["id"]   # stable


def test_with_scans_the_boxes_go_into_each_scans_frame(tmp_path, monkeypatch):
    from pdfdrill.commands import cmd_snip_read
    reads, tifs = [], []
    for name in ("a", "b"):
        d = tmp_path / name
        d.mkdir()
        tif, resp = _page(d)
        (d / "r.json").write_text(json.dumps(resp))
        reads.append(str(d / "r.json"))
        tifs.append(str(tif))
    monkeypatch.chdir(tmp_path)
    cmd_snip_read(reads, out="doc.lines.json", tifs=tifs)
    d = json.loads((tmp_path / "doc.lines.json").read_text())
    assert ms.shape_problems(d) == []
    p = d["pages"][1]
    assert (p["page"], p["page_width"], p["page_height"]) == (2, W, H)
    assert p["snip"]["frame"]["how"] == "identity"
    assert [l["text"] for l in p["lines"]] == TEXT                       # every type kept; readers pick their own
    assert all(l["snip"]["ink_inside"] >= 0.9 for l in p["lines"])
    import pytest
    from pdfdrill.commands import SnipReadFailed
    with pytest.raises(SnipReadFailed, match="one --tif per --read"):
        cmd_snip_read(reads, tifs=tifs[:1])


def test_a_failure_exits_non_zero_and_writes_nothing(tmp_path, monkeypatch):
    """rule 4: `snip --read MISSING.json` printed "Cannot read" and exited 0"""
    from pdfdrill import cli
    monkeypatch.chdir(tmp_path)
    r = cli._do_snip(["--read", str(tmp_path / "missing.json")])
    assert r.exit_code == 1 and "Cannot read" in r
    assert cli._do_snip(["--read", "x.json", "--for", "gd3"]).exit_code == 2
    assert list(tmp_path.iterdir()) == []
