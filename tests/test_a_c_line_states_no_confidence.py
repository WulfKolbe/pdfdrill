"""A line the C route spliced in states no confidence: null, never ours' value.

`_c_line` built the C line from the line of ours it replaces, and kept that line's `confidence`. Where ours had left
glyphs unread (`complete: false`), that was 0.0 -- ours' verdict on ours' text, now read as "the C reading is certainly
wrong" (71 of 195 spliced lines on 305 outside pages). A missing confidence is unknown, so null."""
import pytest

C = pytest.importorskip("pdfdrill.cdisplay")


def _ln(text, conf, x=700, y=100, w=300, h=30):
    return {"id": "l1", "type": "math", "text": text, "text_display": text, "confidence": conf, "confidence_rate": conf,
            "complete": conf == 1.0, "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


def _splice(monkeypatch, ours):
    c = {"type": "math", "text": r"\[ \theta^{\ast n+\frac{1}{2}}=\theta^{n} \]",
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 40}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    return C.splice("x.pdf", {"pages": [{"page": 1, "lines": [ours]}]})


@pytest.mark.parametrize("conf", [0.0, 1.0])
def test_the_c_line_does_not_inherit_ours_confidence(monkeypatch, conf):
    data, n, _ = _splice(monkeypatch, _ln(r"\[ \theta\ast n+12 = \theta n \]", conf))
    assert n == 1
    line = data["pages"][0]["lines"][0]
    assert line["drill"]["source"].startswith("c-route")
    assert line["confidence"] is None and line["confidence_rate"] is None


def test_mathpix_merge_keeps_an_unknown_confidence_unknown(tmp_path):
    mm = pytest.importorskip("pdfreader.mathpix_merge")
    import json
    p = tmp_path / "x.lines.json"
    p.write_text(json.dumps({"pages": [{"page": 1, "lines": [
        {"type": "text", "text": "a", "region": {"top_left_x": 0, "top_left_y": 0, "width": 10, "height": 10}}]}]}))
    ref = mm.load(str(p))
    (e,) = [e for es in ref.by_page.values() for e in es]
    assert e.confidence is None
