r"""A bracket is a citation only when the bibliography has it.

lib:385081713e90 (docmodel-d3): "Work by the second [BC] and sixth [JW]
authors" printed `\cite{BC}`, `\cite{JW}` and a `\bibitem` with
"[unresolved: BC]" for each, and "[3, Lemma 5]" made a citekey "Lemma 5" with
its own `\bibitem{Lemma 5}` -- also "Figure 2", "Proposition 1", "Proof of
Lemma 3".

Two rules: a key has no space in it, so the part of a bracket after the
comma that has one is a locator (CitationProcessor); and once a document has
a bibliography, a stub Reference it never filled is no citation -- the LaTeX
prints the bracket as the page does and no `\bibitem` (latex_pipeline
`not_cited_keys` / `uncite`). A document with no filled Reference keeps its
stubs. The content below is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from docmodel.base_module import ModuleConfig                    # noqa: E402
from docmodel.core import Document, DocObject, Stream             # noqa: E402
from docmodel.modules.citation import CitationProcessor           # noqa: E402
from docops.projectors import latex_pipeline as LP                # noqa: E402


def _doc_with_line(text):
    d = Document()
    d.streams["mathpix_lines"] = st = Stream(name="mathpix_lines")
    st.append(type="text", text=text, _page=1, id="l1")
    return d


def _keys(doc):
    m = CitationProcessor(ModuleConfig.from_dict({"classname": "CitationProcessor",
                                                  "procOrder": 3}), "T")
    return [i["citekey"] for i in m.find_items(doc)]


def test_a_locator_after_the_comma_is_no_key():
    keys = _keys(_doc_with_line("as shown in [Weaver, Lemma 5] and [Loom, Proof of Lemma 3]."))
    assert keys == ["Weaver", "Loom"], keys


def test_a_key_with_a_blank_that_labels_an_entry_is_a_key():
    """docmodel-d3: "[Sh 87b]", "[Le 13]" are real keys -- each labels a
    line of the bibliography, which goes on with its author's name (the
    year may be on the next line). A sentence ("[Lemma 5] shows") is not an
    entry."""
    d = _doc_with_line("by [Wv 87b] and [Loom, Lemma 5], also [Lemma 5].")
    st = d.streams["mathpix_lines"]
    st.append(type="text", text="[Wv 87b] A. Weaver. On looms, Textile J. 3,", _page=2, id="l2")
    st.append(type="text", text="[Lemma 5] shows that the warp holds.", _page=2, id="l3")
    keys = _keys(d)
    assert "Wv 87b" in keys and "Lemma 5" not in keys, keys


def test_an_author_year_bracket_is_one_key_and_a_semicolon_splits():
    """docmodel-d3: "[Weaver and Spinner, 1901]" split at its comma kept the
    year alone as the key; "[Wv01; Sp02]" gave nothing."""
    keys = _keys(_doc_with_line(
        "as in [Weaver and Spinner, 1901], [Loom et al., 1902; Heddle 1903] and [Wv01; Sp02]."))
    assert keys == ["Weaver and Spinner, 1901", "Loom et al., 1902", "Heddle 1903",
                    "Wv01", "Sp02"], keys


def test_a_bracket_that_labels_an_entry_is_one_key():
    d = _doc_with_line("see [Weaver, Spinner, Loom] for this.")
    d.streams["mathpix_lines"].append(
        type="text", text="[Weaver, Spinner, Loom] A. Weaver. On looms.", _page=2, id="l2")
    assert "Weaver, Spinner, Loom" in _keys(d)


def test_a_bracket_against_a_word_is_mathematics_unless_it_labels_an_entry():
    """`k[S]`, `Var[Ma]` are maths in running text; `2[Wv21]` cites an entry."""
    d = _doc_with_line("the ring k[S] and Var[Ma] hold for [B]M25, as 2[Wv21] shows.")
    d.streams["mathpix_lines"].append(
        type="text", text="[Wv21] A. Weaver. On looms.", _page=2, id="l2")
    keys = _keys(d)
    assert "S" not in keys and "Ma" not in keys and "B" not in keys and "Wv21" in keys, keys


def test_a_cite_is_never_set_inside_a_word():
    """docmodel-d3, lib:5d06262a5be0: the key "Co" of "[Co, Section 2]" was
    placed in "Costello": `\\cite{Co}stello`."""
    from docops.projectors.citations import Sub, apply_subs
    sub = Sub(anchor=None, offset=0, length=2, source="Co", replacement=r"\cite{Co}", keys=("Co",))
    out = apply_subs("analogous to Costello [Co, Section 2]", [sub])
    assert out == r"analogous to Costello [\cite{Co}, Section 2]", out


def test_an_ellipsis_a_page_and_a_blank_after_the_bracket():
    """docmodel-d3 on e7c5919e: "[1, . . . , d]" and "[L1,...,Ln]" became
    citations; "p. 1619" passed as author and year; "[ Wv ;Sp]" put each key
    one blank early, so the first source was a blank."""
    keys = _keys(_doc_with_line("for i in [1, . . . , d] and [L1,...,Ln], see [p. 1619]."))
    assert keys == [], keys
    t = "the [ Wv ;Sp] rule"
    m = CitationProcessor(ModuleConfig.from_dict({"classname": "CitationProcessor",
                                                  "procOrder": 3}), "T")
    items = m.find_items(_doc_with_line(t))
    assert [(i["citekey"], t[i["offset"]:i["offset"] + i["length"]]) for i in items] \
        == [("Wv", "Wv"), ("Sp", "Sp")], items


def _refs(*refs):
    d = Document()
    for key, stub in refs:
        d.add(DocObject(type="Reference", props={"citekey": key, "stub": stub,
                        "raw_text": "" if stub else f"A. Weaver, On {key}, 1901."}))
    return d


def test_an_unfilled_bracket_in_a_document_with_a_bibliography_is_the_page_bracket():
    d = _refs(("Weaver1901", False), ("AB", True))
    assert LP.not_cited_keys(d) == {"AB"}
    body = LP.uncite(r"the second \cite{AB} author and \cite{Weaver1901,AB}", LP.not_cited_keys(d))
    assert body == r"the second [AB] author and \cite{Weaver1901}~[AB]", body
    bib = LP.bibliography_block(d)
    assert r"\bibitem{Weaver1901}" in bib and "{AB}" not in bib, bib


def test_a_document_without_a_bibliography_keeps_its_stubs():
    d = _refs(("AB", True))
    assert LP.not_cited_keys(d) == set()
    assert r"\bibitem{AB}" in LP.bibliography_block(d)


def test_an_author_year_key_never_reaches_cite_or_bibitem():
    """LaTeX splits `\\cite{}` at commas: `\\cite{Weaver and Spinner, 1901}`
    was two undefined keys (lib:f5adbf740d77). Unfilled, it prints as the
    page's bracket -- with a bibliography or without one."""
    for refs in ((("Weaver1901", False), ("Weaver and Spinner, 1901", True)),
                 (("Weaver and Spinner, 1901", True),)):
        d = _refs(*refs)
        keys = LP.not_cited_keys(d)
        assert "Weaver and Spinner, 1901" in keys, keys
        body = LP.uncite(r"model \cite{Weaver and Spinner, 1901}, and \cite{Weaver1901}", keys)
        assert "[Weaver and Spinner, 1901]" in body and "\\cite{Weaver and" not in body, body
        assert "Weaver and Spinner" not in LP.bibliography_block(d)
