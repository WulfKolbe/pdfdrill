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
