"""The C route's reading of a display replaces ours only if it keeps the limits ours read on a big operator and the
words ours set as text. On 305 outside pages the judge found three pages the splice made worse; two of them were a
C reading that made a sum's limits the lower row of a binomial, and one that wrote the `if` of a cases block in maths
italics, glued to the formula after it."""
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


def test_a_reading_that_lost_a_sums_limits_is_refused(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ g(u) = \Bigl( a\,\partial_u + \sum\limits_{k<n} b_k\,\partial_k \Bigr) \frac12 \]",
                      r"\[ g(u)=\binom{a\partial_{u}+\sum\quad b_{k}\partial_{k}}{k<n}\frac{1}{2} \]")
    assert n == 0


def test_limits_written_nolimits_are_limits(monkeypatch):
    _, n, _ = _splice(monkeypatch, r"\[ Y = \prod\limits_{k} \frac{\prod_{r=1}^{n}(t_r - y_k)}{2} \]",
                      r"\[ Y=\prod_{k}\frac{\prod\nolimits_{r=1}^{n}(t_{r}-y_{k})}{2} \]")
    assert n == 1


def test_a_reading_that_set_a_text_word_in_maths_is_refused(monkeypatch):
    ours = r"\[ f(u)2 + 1 \quad if\ f(u) \leq 1 \]"            # a fraction read flat: the splice would take it
    _, n, _ = _splice(monkeypatch, ours, r"\[ \frac{f(u)}{2}+1\quad if\ f(u)\leq1 \]")
    assert n == 1
    _, n, _ = _splice(monkeypatch, ours, r"\[ \frac{f(u)}{2}+1\quad iff(u)\leq1 \]")
    assert n == 0


@pytest.mark.parametrize("text,words", [(r"a \text{ if } b", {"if": 1}), (r"x\quad where\ y", {"where": 1}),
                                        (r"\mathrm{d}x", {}), (r"\mathrm{Im}[z]", {"Im": 1})])
def test_text_words_are_the_words_set_as_text(text, words):
    assert dict(C._text_words(text)) == words


def test_a_word_the_reading_sets_as_its_control_word_is_kept(monkeypatch):
    # ours sets an operator's name upright as text, the C route as the operator itself: no word is lost
    ours = r"\[ g(u)2 = \nabla \mathbf{v}_{\mathrm{cos}} \]"   # a fraction read flat: the splice would take it
    _, n, _ = _splice(monkeypatch, ours, r"\[ \frac{g(u)}{2}=\nabla\mathbf{v}_{\cos} \]")
    assert n == 1
    _, n, _ = _splice(monkeypatch, ours, r"\[ \frac{g(u)}{2}=\nabla\mathbf{v}_{cos} \]")   # the word in italics
    assert n == 0


def test_a_reading_that_hung_a_display_on_a_relation_other_than_equals_is_refused(monkeypatch):
    ours = r"\[ |G(u)| \ll_{a,b} Q_{u}^{\frac{1}{2} - \frac{1}{3k}} . \]"
    _, n, _ = _splice(monkeypatch, ours, r"\[ |G(u)|\ll_{a,b}Q_{u}^{\frac{1}{2}-\frac{1}{3k}+\frac{1}{5}}. \]")   # more fractions
    assert n == 1
    _, n, _ = _splice(monkeypatch, ours, r"\[ {}_{|G(u)|\ll_{a,b}Q}\tfrac{1}{u^{2}}-\frac{1}{3k}+\frac{1}{5}. \]")
    assert n == 0
    _, n, _ = _splice(monkeypatch, r"\[ 0 \rightarrow A_{u} \rightarrow B_{u} \rightarrow C_{u}/D_{u} 3 \]",
                      r"\[ {}^{0\rightarrow A_{u}\rightarrow B_{u}\rightarrow\frac{C_{u}}{D_{u}}}3 \]")
    assert n == 0


def test_a_reading_that_is_no_display_is_refused(monkeypatch):
    ours = r"\[ X(u) \hspace{3em} P(u) = Y 2 \]"                    # a fraction read flat: the splice would take it
    _, n, _ = _splice(monkeypatch, ours, r"\[ X(u)\qquad P(u)=\frac{Y}{2} \]")
    assert n == 1
    _, n, _ = _splice(monkeypatch, ours, r"X(u) P(u) Y 2 // ")
    assert n == 0


def test_a_script_ours_hung_on_nothing_lets_a_set_reading_in(monkeypatch):
    # ours found no base left of a limit wider than its integral and hung it on an empty group
    ours = r"\[ {}_{V}\!\int_{k}^{\delta}\: g \wedge h = 0 \]"
    _, n, _ = _splice(monkeypatch, ours, r"\[ \int_{V_{k}^{\delta}} g\wedge h=0 \]")
    assert n == 1
    _, n, _ = _splice(monkeypatch, ours, r"\[ {}_{V}\int_{k}^{\delta}g\wedge h=0 \]")    # the C reading has it too
    assert n == 0
