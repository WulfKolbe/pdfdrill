"""The C route's reading of a display replaces ours only if it keeps every
relation sign ours read (=, <, >, \\leq, \\geq, \\in): a reading with fewer
has dropped or merged one, however much structure it gained elsewhere."""
import pytest

C = pytest.importorskip("pdfdrill.cdisplay")


def _ln(text, x=700, y=100, w=300, h=30):
    return {"id": "l1", "type": "math", "text": text, "text_display": text,
            "region": {"top_left_x": x, "top_left_y": y, "width": w, "height": h}}


def _splice(monkeypatch, ours, theirs):
    c = {"type": "math", "text": theirs,
         "region": {"top_left_x": 690, "top_left_y": 95, "width": 320, "height": 40}}
    monkeypatch.setattr(C, "configured", lambda: ("c", "b", "m"))
    monkeypatch.setattr(C, "identity", lambda paths: "pdf2mmd3 bin:x + blob2tex bin:y")
    monkeypatch.setattr(C, "_c_page", lambda cfg, pdf, page: [c])
    return C.splice("x.pdf", {"pages": [{"page": 1, "lines": [_ln(ours)]}]})


def test_a_flat_reading_with_its_relations_is_replaced(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ \theta\ast n+12 = \theta n \]",
                      r"\[ \theta^{\ast n+\frac{1}{2}}=\theta^{n} \]")
    assert n == 1


def test_a_reading_that_lost_a_relation_is_refused(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ \theta\ast n+12 = \theta n \leq 1 \]",
                      r"\[ \theta^{\ast n+\frac{1}{2}}=\theta^{n} 1 \]")
    assert n == 0


def test_a_sign_the_c_route_left_unread_is_not_a_lost_relation(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ |B1| \leq MM-2\eta||cc|-+d|1 \]",
                      r"\[ |B_{1}|\text{ ĺ }\frac{M^{2\eta}|c-d|}{M-|c|+1} \]")
    assert n == 1


def test_an_unread_sign_does_not_stand_in_for_two_relations(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ a1 \leq b2 = c3 \]",
                      r"\[ a_{1}\text{ ĺ }b_{2} c_{3} \]")
    assert n == 0


def test_not_equal_spelt_either_way_is_one_relation(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ a1 \not= b2 \leq c3 \]",
                      r"\[ a_{1}\neq b_{2}\leq\frac{c}{3} \]")
    assert n == 1


@pytest.mark.parametrize("text,count", [(r"a = b \leq c", 2), (r"x \in X, \int \infty", 1),
                                        (r"\left( a \right) \le b \geq c", 2),
                                        ("a ≤ b ∈ C", 2), (r"a \neq b", 1), (r"a \not= b", 1), (r"x \notin X \ne y", 2), (r"\nexists", 0), (r"a \varleq b \vargeq c", 2)])
def test_relations_are_counted_by_their_spelling(text, count):
    assert C._relations(text) == count
