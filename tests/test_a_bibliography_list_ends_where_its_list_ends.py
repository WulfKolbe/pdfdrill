r"""A bibliography set as a LaTeX list ends where the list ends.

lib:385081713e90: MathPix printed the numbered references as `\item[10.] ...`
inside an itemize, and the page's last block (the authors' addresses) came
after `\end{itemize}` with no heading between. parse_bibliography read on to
the next section, so reference 10 carried `\item[10.]`, `\end{itemize}` and
every address; its `\bibitem` closed an itemize that `thebibliography` never
opened and xelatex stopped. The content below is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from docmodel.core import Document, Stream                        # noqa: E402
from pdfdrill.bibliography import parse_bibliography              # noqa: E402
from docops.projectors.latex_pipeline import _sanitize_bib_body   # noqa: E402


def _doc(lines):
    d = Document()
    d.streams["mathpix_lines"] = st = Stream(name="mathpix_lines")
    for typ, text in lines:
        st.append(type=typ, text=text, _page=1)
    return d


def test_the_list_end_closes_the_bibliography():
    d = _doc([
        ("section_header", "References"),
        ("text", r"\begin{itemize}"),
        ("text", r"\item[1.] A. Weaver, On looms, Textile J. 3 (1901), 1-9."),
        ("text", r"\item[2.] B. Spinner, On heddles, Textile J. 4 (1902), 10-19."),
        ("text", r"\end{itemize} Department of Weaving, Loomtown"),
        ("text", "Email address: weaver@example.org"),
    ])
    refs = parse_bibliography(d)
    assert [r["number"] for r in refs] == [1, 2], refs
    for r in refs:
        assert "\\item" not in r["raw_text"] and "itemize" not in r["raw_text"], r
        assert "Loomtown" not in r["raw_text"] and "example.org" not in r["raw_text"], r
    assert refs[0]["raw_text"].startswith("A. Weaver"), refs[0]


def test_a_bibitem_body_carries_no_list_markup():
    body = _sanitize_bib_body("\\item[10.] A. Weaver, On looms, 1901.\n\\end{itemize} Dept")
    assert "\\item" not in body and "itemize" not in body, body
    assert "A. Weaver, On looms, 1901." in body
