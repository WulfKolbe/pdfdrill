"""`pdfdrill zbbeside`: a second reading of a zbMATH volume in its own frame, fitted into the TIFF's and shown
beside MathPix's (volume 77, glyphdrill3's D6 reads the Internet Archive's scan: scale about 0.9)."""
import json

import pytest

np = pytest.importorskip("numpy")
Image = pytest.importorskip("PIL.Image")
zb = pytest.importorskip("pdfdrill.zbbeside")

TEXTS = ["Einige bekannte Saetze ueber Koerper werden auf Algebren uebertragen",
         "Satz dass die Diskriminante des Restklassenringes genau dann verschwindet",
         "wenn mehrfache Nullstellen hat oder der Satz vom primitiven Element",
         "die Ergebnisse in der nachstehend besprochenen Arbeit ueber Konstruierbarkeit",
         "fragen benoetigt werden sind die Beweise so eingerichtet dass die Primfaktor",
         "zerlegung von Polynomen nicht benuetzt wird und daraus folgt der Satz"]


def _line(text, x0, y0, x1, y1):
    return {"type": "text", "text": text, "region": {"top_left_x": x0, "top_left_y": y0,
                                                     "width": x1 - x0, "height": y1 - y0}}


def _volume(tmp_path):
    W, H = 990, 1586                                   # the TIFF frame (half of volume 77's)
    vol = tmp_path / "zbmath-077"
    (vol / "inspect" / "pages").mkdir(parents=True)
    ink = np.full((H * 10 // 9, W * 10 // 9), 255, np.uint8)     # the 400 dpi render, 10/9 of the TIFF
    mp = []
    for i, t in enumerate(TEXTS):
        y0 = 100 + 60 * i
        mp.append(_line(t, 50, y0, 900, y0 + 30))
        r0, r1 = int((y0 + 10) * 10 / 9), int((y0 + 24) * 10 / 9)
        ink[r0:r1, int(60 * 10 / 9):int(890 * 10 / 9)] = 0            # the printed line's x-height band
    Image.fromarray(ink).save(vol / "inspect" / "pages" / "p1.png")
    (vol / "zbmath-077.lines.json").write_text(json.dumps({"pages": [
        {"page": 1, "page_width": W, "page_height": H, "snip": {"tif_number": 7}, "lines": mp}]}))
    rd = tmp_path / "m6"
    rd.mkdir()
    s, dx, dy = 0.9, -8.0, 12.0                          # TIFF = 0.9 * reading + offset
    lines = [_line(t, (50 - dx) / s, (100 + 60 * i - dy) / s, (900 - dx) / s, (130 + 60 * i - dy) / s)
             for i, t in enumerate(TEXTS)]
    (rd / "7.json").write_text(json.dumps({"pages": [{"page": 1, "page_width": 1100, "page_height": 1762,
                                                      "lines": lines}]}))
    return vol, rd


def test_the_reading_is_fitted_into_the_tiff_frame_and_shown_beside(tmp_path):
    vol, rd = _volume(tmp_path)
    before = sorted(p.name for p in vol.rglob("*"))
    out = tmp_path / "beside"
    msg = zb.cmd_zbbeside(str(vol), str(rd), out=str(out), name="d6")
    assert "1 fitted by their own lines" in msg, msg
    page = json.loads((out / "zbmath-077-d6.lines.json").read_text())["pages"][0]
    f = page["frame"]
    assert abs(f["sx"] - 0.9) < 0.005 and abs(f["sy"] - 0.9) < 0.01, f
    first = page["lines"][0]["region"]
    assert abs(first["top_left_x"] - 50) <= 4 and abs(first["top_left_y"] - 100) <= 6, first
    assert page["to_canonical"][0] == f["sx"] and page["tif_number"] == 7
    part = (out / "zbmath-077-d6.beside.p001-001.html").read_text()
    # quoted attributes: `height=30/>` is the value "30/", and no box was drawn (first build, page 20)
    assert part.count('class="mp"') == 6 and part.count('class="rd"') == 6
    assert "../zbmath-077/inspect/pages/p1.png" in part              # linked, not copied
    assert "zbmath-077-d6.beside.p001-001.html#p1" in (out / "zbmath-077-d6.beside.index.html").read_text()
    assert sorted(p.name for p in vol.rglob("*")) == before            # nothing written into the volume


def test_out_may_not_be_the_volume_or_the_reading(tmp_path):
    vol, rd = _volume(tmp_path)
    assert "folder of its own" in zb.cmd_zbbeside(str(vol), str(rd), out=str(vol))
    assert "folder of its own" in zb.cmd_zbbeside(str(vol), str(rd), out=str(rd))
