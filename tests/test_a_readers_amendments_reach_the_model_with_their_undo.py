"""The corrections a reader made (pdfreader --amend) reach the model, each with its undo (D-19, T-0217).

A line's `amendments` entry carries the value before, the value now, its source and the judge's ink before and after.
The model makes one `Amendment` object per entry, on the line's page and region, naming the object that holds the
line. An applied entry's field already holds `value`, so `before` is the undo; a candidate leaves the field unchanged.
The file's own `amendments_applied` record goes into the model's metadata. A reading without amendments gives none."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from docmodel import main as dm_main  # noqa: E402


def _line(lid, y, text, **kw):
    return {"id": lid, "type": "math", "text": text, "text_display": text, "confidence": 1.0,
            "region": {"top_left_x": 300, "top_left_y": y, "width": 900, "height": 60}, **kw}


def _entry(item, status, before, value):
    return {"item": item, "status": status, "field": "text", "span": None, "before": before, "value": value,
            "source": "an amendment run", "amendment_file": "x.amend.json", "judge": "inkcmp-formula",
            "ink_before": 0.30, "ink_after": 0.05, "evidence": {"anchor": "line", "anchor_iou": 0.9}}


def _reading(with_amendments=True):
    fixed = r"\[ a_{1}+b^{2}=c \]"
    offered = r"\[ x \leq y \]"
    lines = [
        _line("p1l1", 400, fixed, **({"amendments": [_entry("a1", "applied", r"\[ a1+b2=c \]", fixed)]}
                                     if with_amendments else {})),
        _line("p1l2", 600, r"\[ x < y \]", **({"amendments": [_entry("a2", "candidate", r"\[ x < y \]", offered)]}
                                               if with_amendments else {})),
    ]
    d = {"source": "pdfreader-test", "pages": [{"page": 1, "page_width": 2125, "page_height": 2750,
                                                "px_per_pt": 3.472222, "lines": lines}]}
    if with_amendments:
        d["amendments_applied"] = [{"file": "x.amend.json", "source": "an amendment run", "judge": "inkcmp-formula",
                                    "items": 2, "applied": 1, "candidates": 1}]
    return d


def _build(tmp_path, data):
    p = tmp_path / "p.lines.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    dm_main.run(str(p), str(ROOT / "src" / "docmodel" / "config.json"), "t", str(tmp_path / "p.docmodel.json"), [])
    return json.loads((tmp_path / "p.docmodel.json").read_text(encoding="utf-8"))


def _objects(m):
    o = m["objects"]
    return list(o.values()) if isinstance(o, dict) else o


def test_each_entry_is_an_amendment_with_its_undo(tmp_path):
    m = _build(tmp_path, _reading())
    objs = _objects(m)
    by_id = {o["id"]: o for o in objs}
    am = sorted((o for o in objs if o["type"] == "Amendment"), key=lambda o: o["props"]["item"])
    assert [a["props"]["status"] for a in am] == ["applied", "candidate"]
    applied, offered = (a["props"] for a in am)
    assert applied["before"] == r"\[ a1+b2=c \]" and applied["value"] == r"\[ a_{1}+b^{2}=c \]"
    assert applied["line_id"] == "p1l1" and applied["page"] == 1 and applied["region"]["top_left_y"] == 400
    assert (applied["ink_before"], applied["ink_after"]) == (0.30, 0.05) and applied["evidence"]["anchor"] == "line"
    assert by_id[applied["host"]]["type"] == "Equation"
    assert offered["value"] == r"\[ x \leq y \]"
    assert m["meta"]["amendments_applied"][0]["applied"] == 1


def test_amendments_change_nothing_else_in_the_model(tmp_path):
    def canon(m):
        text = json.dumps([o for o in _objects(m) if o["type"] != "Amendment"], sort_keys=True)
        names = {}
        return re.sub(r"\b(obj|a)_[0-9a-f]{12}\b", lambda x: names.setdefault(x.group(0), f"{x.group(1)}#{len(names)}"), text)
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    with_am, without = _build(tmp_path / "a", _reading(True)), _build(tmp_path / "b", _reading(False))
    assert not [o for o in _objects(without) if o["type"] == "Amendment"]
    assert "amendments_applied" not in without["meta"]
    assert canon(with_am) == canon(without)


def test_the_model_line_names_every_status(tmp_path):
    """The statuses are the reader's (pdfreader --amend). `model` says applied and offered, and names any other
    status with its count rather than leaving it out of the sum."""
    from pdfdrill import commands as C
    from pdfdrill.sidecar import Sidecar
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    sc = Sidecar(pdf)
    sc.set_evidence("model_object_counts", {"Equation": 2, "Amendment": 4})
    sc.set_evidence("model_source", "pdfreader-test")
    sc.set_evidence("model_path", "model.docmodel.json")
    sc.set_evidence("model_amendments", {"applied": 2, "candidate": 1, "withdrawn": 1})
    out = C._format_model(sc)
    assert "AMENDED: 2 place(s) the reader corrected (applied), 1 offered and not applied" in out
    assert "Other status: 1 withdrawn." in out
    sc.set_evidence("model_amendments", {})
    assert "AMENDED" not in C._format_model(sc)
