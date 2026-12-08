"""T-0189: `pdfdrill zbmath <vol>` makes a pdfdrill document of zbMATH Open OCR pages (GDZ TIFFs + MathPix /v3/text
JSONs paired by eqlists' map). The dataset never enters the repo: the page here is drawn, its TIFF written as CCITT G4
at 400 dpi as GDZ's are, its JSON a response of the dataset's shape."""
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
from pdfdrill import zbmath_doc as zd  # noqa: E402


def test_pages_and_stems():
    assert zd.parse_pages("12") == [12] and zd.parse_pages("5-7,9") == [5, 6, 7, 9] and zd.parse_pages(None) is None
    assert zd.stem_for("033", [12]) == "zbmath-033-p12"
    assert zd.stem_for("006", list(range(5, 25))) == "zbmath-006-p5-24"
    assert zd.stem_for("006", None) == "zbmath-006"


def _dataset(tmp_path):
    from PIL import Image
    from test_zbscore import _page
    data = tmp_path / "data"
    (data / "jsons_united" / "033").mkdir(parents=True)
    (data / "gdz" / "PPN245319514_0033").mkdir(parents=True)
    tif, resp = _page(tmp_path)
    g4 = data / "gdz" / "PPN245319514_0033" / "00000012.tif"
    Image.open(tif).convert("1").save(g4, compression="group4", dpi=(400, 400))
    (data / "jsons_united" / "033" / "00000008.json").write_text(json.dumps(resp))
    maps = tmp_path / "map"
    maps.mkdir()
    (maps / "033.tsv").write_text("json\ttif\toffset\thow\tsize\tlabel\ttext_ratio\n"
                                  "00000008\t00000012\t4\tlabel+text\t1\t1\t0.95\n00000009\t\t\tunmatched json\t\t\t\n"
                                  "\t00000004\t\tunmatched tif\t\t\t\n")
    return data, maps, resp


def test_one_page_becomes_a_document_with_its_reading(tmp_path, monkeypatch):
    pytest.importorskip("img2pdf")
    from pdfdrill.commands import cmd_zbmath, SnipReadFailed
    from pdfdrill import mathpix_snip
    monkeypatch.setenv("PDFDRILL_SANDBOX", "1")
    data, maps, resp = _dataset(tmp_path)
    out = cmd_zbmath("33", pages="12", out=str(tmp_path / "docs"), data=str(data), map_dir=str(maps))
    folder = tmp_path / "docs" / "zbmath-033-p12"
    pdf = folder / "zbmath-033-p12.pdf"
    assert "1 page (TIFF 12..12)" in out and "Built unified model" in out
    # the G4 stream is in the PDF as it is, the page 400 dpi
    raw = pdf.read_bytes()
    assert b"/CCITTFaxDecode" in raw
    from pypdf import PdfReader
    box = PdfReader(str(pdf)).pages[0].mediabox
    assert abs(float(box.width) - 1800 * 72 / 400) < 0.5
    lj = json.loads((folder / "zbmath-033-p12.lines.json").read_text())
    assert mathpix_snip.shape_problems(lj) == []
    pg = lj["pages"][0]
    assert pg["image_id"] == "zbmath-033-p12-1" and pg["snip"]["provenance"] == zd.PROVENANCE and pg["snip"]["tif"] == "00000012.tif"
    assert len(pg["lines"]) == len(resp["line_data"])
    side = json.loads((folder / "zbmath-033-p12.drill.json").read_text())
    assert side["evidence"]["reading_provenance"]["bought_by_pdfdrill"] is False
    assert (folder / "model.docmodel.json").is_file()
    # one page: one inspect page under inspect's own name, and the index linking it with the page's ink share
    assert "pdfdrill-inspect/1 " in (folder / "zbmath-033-p12.inspect.html").read_text()
    idx = (folder / "zbmath-033-p12.index.html").read_text()
    assert "pages=1 chunks=1 below95=0" in idx and 'href="zbmath-033-p12.inspect.html"' in idx and "(100%)" in idx
    assert side_after(folder)["evidence"]["inspect_path"] == "zbmath-033-p12.index.html"
    # `inspect` typed on a zbmath document (the drill UI) takes the same route: index, never one page of everything
    from pdfdrill.commands import cmd_inspect
    again = cmd_inspect(pdf)
    assert again.startswith("Docmodel inspector in 1 part") and "zbmath-033-p12.index.html" in again
    from pdfdrill.commands import _lines_source
    assert _lines_source(folder / "zbmath-033-p12.lines.json") == "mathpix-shaped"      # not a bought reading
    assert "cdn.mathpix.com" not in (folder / "model.docmodel.json").read_text()
    # a page the map does not pair is refused, nothing is written for it
    whole = cmd_zbmath("033", out=str(tmp_path / "docs"), data=str(data), map_dir=str(maps))
    assert "1 page" in whole and "1 TIFFs have no JSON in the map and are left out (4..4)" in whole
    with pytest.raises(SnipReadFailed, match="not in the map"):
        cmd_zbmath("033", pages="4", out=str(tmp_path / "docs"), data=str(data), map_dir=str(maps))
    assert not (tmp_path / "docs" / "zbmath-033-p4").exists()


def side_after(folder):
    return json.loads((folder / (folder.name + ".drill.json")).read_text())


def test_chunks_cover_every_page_once():
    assert zd.chunks(1) == [(1, 1)] and zd.chunks(20) == [(1, 20)]
    assert zd.chunks(431)[-1] == (421, 431) and sum(b - a + 1 for a, b in zd.chunks(431)) == 431
    assert zd.chunk_name("zbmath-006", 21, 40) == "zbmath-006.inspect.p021-040.html"


def test_a_missing_map_or_page_exits_non_zero(tmp_path):
    from pdfdrill import cli
    r = cli._do_zbmath(["999", "--data", str(tmp_path), "--map", str(tmp_path)])
    assert r.exit_code == 1 and "no map for volume 999" in r
    assert cli._do_zbmath([]).exit_code == 2
