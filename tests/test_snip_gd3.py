"""snip --read ... --tif ... --for gd3: the one reading gd3-learn takes for a PDF made of scans (agreed with
glyphdrill3-66, 2026-12-08): pages 1..n in argument order, page sizes in TIFF pixels, only type "text" lines as
{type, text, region}, MathPix's text with inline \\( .. \\) as written and hyphens as printed."""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))
from test_zbscore import TEXT, W, H, _page  # noqa: E402  (a drawn page and its MathPix response)


def test_gd3_reading_pages_in_order_text_lines_only(tmp_path, monkeypatch):
    from pdfdrill.commands import cmd_snip_read_gd3
    pairs = []
    for name in ("a", "b"):
        d = tmp_path / name
        d.mkdir()
        tif, resp = _page(d)
        if name == "b":
            resp["line_data"] = resp["line_data"][:3] + [dict(resp["line_data"][3], text=None)]
            del resp["line_data"][3]["text"]                    # a line MathPix could not read
        (d / "r.json").write_text(json.dumps(resp))
        pairs.append((str(d / "r.json"), str(tif)))
    monkeypatch.chdir(tmp_path)
    out = cmd_snip_read_gd3(pairs)
    d = json.loads((tmp_path / "gd3.mathpix.lines.json").read_text())
    assert [p["page"] for p in d["pages"]] == [1, 2]
    first = d["pages"][0]
    assert (first["page_width"], first["page_height"]) == (W, H)
    assert all(set(l) == {"type", "text", "region"} and l["type"] == "text" for l in first["lines"])
    texts = [l["text"] for l in first["lines"]]
    assert texts == [t for i, t in enumerate(TEXT) if i != 4]            # the display is no label
    assert any("\\( f(x) \\)" in t for t in texts) and texts[0].endswith("Mittel-")
    assert first["lines"][0]["region"]["top_left_x"] == 95                # the drawn box, identity frame
    assert len(d["pages"][1]["lines"]) == 3
    assert "page 2" in out and "total: text lines 9" in out
