"""T-0187 zbscore: one scorer for readings of GDZ scan pages against MathPix's lines in the TIFF's frame.

The page here is drawn and its MathPix response written by hand: the dataset never enters the repo. Planted errors
(one line dropped, five words swapped) must lower the score by exactly what was planted."""
import json
import pathlib
import random
import sys

import numpy as np
import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import zbscore as zs  # noqa: E402

TEXT = [
    "Zunächst wird der Beweis des Flächensatzes nach Zeuthen untersucht und festgestellt, daß die Mittel-",
    "punktsgleichung der Kegelschnitte dadurch hereinkommt, daß die Beweisführung des Parabelfalles",
    "zum Vorbild genommen wird; die Übertragung verlangt gerade den Beweis eines Satzes wie die",
    "Apolloniussche Gleichung. Ferner wird untersucht, für welche Kurven \\( f(x) \\) der Satz gilt",
    "\\[ x^{2} + y^{2} = r^{2} \\]",
    "und welche Folgerungen sich daraus für die Theorie der Kegelschnitte ergeben haben mögen.",
    "Schließlich zeigt der Verfasser, wie die Methode der Alten auf neuere Fragen übertragen wird.",
]
W, H, PITCH = 1800, 900, 100


def _page(tmp_path):
    """a TIFF with one band of ink per line and the MathPix response that reads it"""
    from PIL import Image
    ink = np.zeros((H, W), bool)
    lines = []
    for i, t in enumerate(TEXT):
        y = 80 + i * PITCH
        n = 1500 if i != 4 else 500
        x0 = 100 if i != 4 else 600
        for x in range(x0, x0 + n, 12):
            ink[y:y + 40, x:x + 8] = True
        cnt = [[x0 - 5, y + 50], [x0 - 5, y - 10], [x0 + n + 5, y - 10], [x0 + n + 5, y + 50]]
        latex = []
        if "\\(" in t:
            latex = [{"type": "latex", "value": "f(x)"}]
        if i == 4:
            latex = [{"type": "latex", "value": "x^{2} + y^{2} = r^{2}"}]
        lines.append({"type": "math" if i == 4 else "text", "text": t, "cnt": cnt, "data": latex,
                      "included": True, "after_hyphen": i == 1, "confidence": 1.0})
    tif = tmp_path / "page.tif"
    Image.fromarray(~ink).convert("1").save(tif)
    resp = {"image_width": W, "image_height": H, "line_data": lines, "text": "\n".join(TEXT),
            "data": [d for l in lines for d in l["data"]]}
    return tif, resp


def _truth_words(hyphens="printed"):
    return zs.words(zs.printed_text([{"text": t, "after_hyphen": i == 1} for i, t in enumerate(TEXT) if i != 4],
                                    hyphens))


def test_words_and_accuracy_are_glyphdrill4s():
    assert zs.words("Die \\( x_1 \\) Kurve $a$ und \\[ y \\] \\alpha ab 2a a") == ["die", "kurve", "und", "ab"]
    assert zs.accuracy(["a1", "bb", "cc"], ["bb", "cc", "dd"]) == pytest.approx(2 / 3)


def test_edit_distance_is_levenshtein():
    def dp(a, b):
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return prev[-1]
    rnd = random.Random(7)
    for _ in range(200):
        a = "".join(rnd.choice("abcä ") for _ in range(rnd.randint(0, 90)))
        b = "".join(rnd.choice("abcä ") for _ in range(rnd.randint(0, 90)))
        assert zs.edit_distance(a, b) == dp(a, b), (a, b)


def test_a_perfect_reading_scores_one_and_maths_is_not_text(tmp_path):
    tif, resp = _page(tmp_path)
    rd = tmp_path / "r.txt"
    rd.write_text("\n".join(t for i, t in enumerate(TEXT) if i != 4))     # the display left out: not an error
    row, _ = zs.score(tif, resp, rd, page="p")
    assert row["words"] == len(_truth_words()) and row["acc"] == 1.0 and row["cer"] == 0.0
    assert row["maths_lines"] == 2                   # the display and the line with an inline formula
    assert row["unmatched_lines"] is None            # plain text: no boxes, no lines to match


def test_the_planted_errors_lower_the_score_by_what_was_planted(tmp_path):
    tif, resp = _page(tmp_path)
    keep = [t for i, t in enumerate(TEXT) if i not in (4, 2)]               # line 3 dropped
    dropped = len(zs.words(TEXT[2]))
    text = "\n".join(keep)
    swapped = 0
    for w in ("Beweis", "Kegelschnitte", "Folgerungen", "Theorie", "Methode"):  # each once, each into a non-word
        assert text.count(w) >= 1
        text = text.replace(w, "Qqzzxv", 1)
        swapped += 1
    rd = tmp_path / "r.txt"
    rd.write_text(text)
    row, _ = zs.score(tif, resp, rd, page="p")
    n = len(_truth_words())
    assert row["acc"] == pytest.approx((n - dropped - swapped) / n)


def test_a_reading_with_boxes_is_scored_per_line(tmp_path):
    tif, resp = _page(tmp_path)
    lines = []
    for i, t in enumerate(TEXT):
        if i == 2:
            continue                                                        # dropped: an unmatched line
        y = 80 + i * PITCH
        lines.append({"text": t, "region": {"top_left_x": 100 // 2, "top_left_y": y // 2, "width": 1500 // 2,
                                            "height": 40 // 2}})
    rd = tmp_path / "r.lines.json"
    # the reading's own frame is half the TIFF's size: its boxes are scaled up to the TIFF's
    rd.write_text(json.dumps({"pages": [{"page": 1, "page_width": W // 2, "page_height": H // 2, "lines": lines}]}))
    row, per_line = zs.score(tif, resp, rd, page="p")
    assert row["unmatched_lines"] == 1
    assert [r["matched"] for r in per_line] == [True, True, False, True, True, True]
    assert all(r["acc"] == 1.0 for r in per_line if r["matched"])
    out = zs.tsv(row, per_line, with_lines=True)
    assert out.splitlines()[0] == "page\twords\tacc\tcer\tmaths_lines\tunmatched_lines"


def test_hyphens_joined_is_the_whole_page_text(tmp_path):
    tif, resp = _page(tmp_path)
    rd = tmp_path / "r.txt"
    rd.write_text("\n".join(t for i, t in enumerate(TEXT) if i != 4))
    printed, _ = zs.score(tif, resp, rd, page="p")
    joined, _ = zs.score(tif, resp, rd, page="p", hyphens="joined")
    assert joined["words"] == printed["words"] - 1              # mittel + punktsgleichung -> mittelpunktsgleichung
    assert joined["acc"] < 1.0 == printed["acc"]                # the scan's split word is not the joined one


def test_page_picks_one_page_of_a_multi_page_reading(tmp_path):
    tif, resp = _page(tmp_path)
    good = [{"text": t, "region": {"top_left_x": 100, "top_left_y": 80 + i * PITCH, "width": 1500, "height": 40}}
            for i, t in enumerate(TEXT) if i != 4]
    other = [{"text": "ganz andere Wörter stehen hier", "region": {"top_left_x": 100, "top_left_y": 80,
                                                                    "width": 1500, "height": 40}}]
    rd = tmp_path / "book.lines.json"
    rd.write_text(json.dumps({"pages": [{"page": 1, "page_width": W, "page_height": H, "lines": other},
                                        {"page": 2, "page_width": W, "page_height": H, "lines": good}]}))
    first, _ = zs.score(tif, resp, rd, page="p")
    second, _ = zs.score(tif, resp, rd, page="p", reading_page=2)
    assert first["acc"] < 0.1 and second["acc"] == 1.0
    with pytest.raises(ValueError, match="no page 7"):
        zs.score(tif, resp, rd, page="p", reading_page=7)


def test_stray_dollars_in_a_reading_cut_nothing(tmp_path):
    """a reader's "$" is a misread character, not a formula: two of them on a page once deleted every word between
    (glyphdrill4's 006/00000200, 0.3830 for a reading worth 0.94). The truth's maths is still stripped."""
    tif, resp = _page(tmp_path)
    lines = [t for i, t in enumerate(TEXT) if i != 4]
    clean = tmp_path / "clean.txt"
    clean.write_text("\n".join(lines))
    stray = list(lines)
    stray[0] = stray[0].replace("Beweis", "$ Beweis", 1)            # "§" read as "$" ...
    stray[5] = stray[5].replace("Methode", "Methode $", 1)          # ... and again four lines further down
    dirty = tmp_path / "dirty.txt"
    dirty.write_text("\n".join(stray))
    a, _ = zs.score(tif, resp, clean, page="p")
    b, _ = zs.score(tif, resp, dirty, page="p")
    # "$" is no letter, so the stray characters cost nothing here: the two readings score the same
    assert b["acc"] == a["acc"] == 1.0 and b["cer"] == a["cer"]
    assert b["words"] == a["words"] == len(_truth_words())
