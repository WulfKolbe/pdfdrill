"""cutpages: a volume read as one text (no page marks) is cut into the pages a geometric reading has, each page's
share set into its own lines. Invented text only."""
from pdfdrill.latexin import cutpages as C

TEXT = """Every bounded sequence of real numbers has a convergent subsequence, a statement known to every student.
The proof divides the interval in halves and keeps a half holding infinitely many terms of the sequence:
\\[
a_{n} \\leqq b_{n}
\\]
Then the nested intervals shrink to a single point which is the limit we wanted to find here.
A second remark concerns monotone sequences, which converge as soon as they are bounded above.
"""


def line(i, text, y, kind="text"):
    return {"id": f"l{i}", "type": kind, "text": text,
            "region": {"top_left_x": 100, "top_left_y": y, "width": 1800, "height": 60}}


def reading():
    p1 = [line(1, "Every bounded sequence of real numhers has a convergent subsequence, a statement", 200),
          line(2, "known to every student. The proof divides the interval in halves and keeps", 300),
          line(3, "a half holding infinitely many terms of the sequence:", 400),
          line(4, "a_n < b_n", 500, "math")]
    p2 = [line(5, "Then the nested intervals shrink to a single point which is the limit", 200),
          line(6, "we wanted to find here. A second remark concerns monotone sequences, which", 300),
          line(7, "converge as soon as they are bounded above.", 400)]
    return {"pages": [{"page": 1, "page_height": 2000, "lines": p1}, {"page": 2, "page_height": 2000, "lines": p2}]}


def test_each_page_gets_its_own_words_and_the_display_stays_on_page_one():
    res, stats = C.place_pages(TEXT, reading())
    p1 = " ".join(l["text"] for l in res["pages"][0]["lines"])
    p2 = " ".join(l["text"] for l in res["pages"][1]["lines"])
    assert "numbers" in p1 and "a_{n} \\leqq b_{n}" in p1
    assert "Then" not in p1 and "Every" not in p2
    assert p2.startswith("Then the nested intervals") and p2.endswith("bounded above.")
    assert [s[0] for s in stats] == [1, 2]


def test_a_page_with_no_line_in_the_text_keeps_its_own_reading():
    d = reading()
    d["pages"].append({"page": 3, "page_height": 2000,
                       "lines": [line(9, "Quite another chapter about rings and ideals and modules entirely", 200)]})
    res, stats = C.place_pages(TEXT, d)
    assert res["pages"][2] == d["pages"][2] and stats[2] == (3, "no anchor")
