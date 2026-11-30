"""T-0181 (rule 6, coordinator's go): a display our line pass splits across
its fences is read by the C route, when its pinned binaries are declared.
born-0058 (1609.05293 p10): `\\[ Card(Q_i) := \\Biggl\\{ \\]` and two case rows
beside it became the C route's one `\\begin{cases}` line."""
import pytest

C = pytest.importorskip("pdfdrill.cdisplay")


def _ln(i, text, x, y, w=300, h=30, typ="math"):
    return {"id": "l%d" % i, "type": typ, "text": text, "text_display": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


CASES = [_ln(1, r"\[ Card(Q_{i}) := \Biggl\{ \]", 700, 1841, 320, 40),
         _ln(2, r"$Card(Q_{1})$ if $i = 1$", 1040, 1851, 300, 30),
         _ln(3, r"$\prod Card(Q_{j}) \cdot Sel(C_{j})$ if $i > 1$", 1040, 1891, 380, 40)]


def test_fences_are_counted_by_their_spelling():
    assert C.fence_balance(r"\[ Card(Q_{i} ) := \Biggl\{ \]") == 1
    assert C.fence_balance(r"$Card(Q_{1} )$") == 0
    assert C.fence_balance(r"\{x\}") == 0
    assert C.fence_balance(r"\left( a \right] ") == 0


def test_a_cases_block_is_one_group_with_its_rows_beside_the_brace():
    assert C.split_groups(CASES) == [[0, 1, 2]]


def test_a_display_on_one_line_is_no_group():
    assert C.split_groups([_ln(1, r"\[ \left( a \right) \]", 100, 100)]) == []


def test_nothing_changes_without_the_binaries(monkeypatch):
    monkeypatch.delenv("PDFDRILL_C_ROUTE", raising=False)
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in CASES]}]}
    out, n, note = C.splice("x.pdf", data)
    assert n == 0 and note == "" and out["pages"][0]["lines"] == CASES


def test_the_c_routes_whole_display_replaces_the_group(monkeypatch):
    whole = {"type": "math", "text": r"\[ Card(Q_{i}):=\begin{cases}a&b\\c&d\end{cases} \]",
             "region": {"top_left_x": 721, "top_left_y": 1841, "width": 690, "height": 93}}
    piece = {"type": "math", "text": r"\[ \mathrm{if}i=1 \]",
             "region": {"top_left_x": 1313, "top_left_y": 1852, "width": 98, "height": 22}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [whole, piece])
    data = {"pages": [{"page": 1, "lines": [dict(x) for x in CASES]}]}
    out, n, _ = C.splice("x.pdf", data)
    lines = out["pages"][0]["lines"]
    assert n == 1 and len(lines) == 1
    assert lines[0]["text"] == whole["text"]
    assert lines[0]["drill"]["source"].startswith("c-route ")
    assert lines[0]["drill"]["replaced"] == ["l1", "l2", "l3"]
