r"""A leaked `\author{…}` loses its command, not its names.

`clean_prose` deleted `\title`, `\author`, `\affiliation`, `\thanks` and the
rest WITH their arguments. A reading keeps its frontmatter as text lines
(`\author{Ada Lovelace \and …}`), so the LaTeX projection lost every author the
Markdown projection showed: measured on 110 library readings, 70 of 91 author
groups in 65 files. Only the first `\title` survived, as the document title;
every later one was gone. And a brace the reading left open deleted to the end
of the paragraph.

Now the command goes and its text stays. The one argument dropped is the
`\title` the preamble already prints. All content here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.core import Document, DocObject            # noqa: E402
from docops.base import OperatorConfig                   # noqa: E402
from docops.projectors import latex_pipeline as LP      # noqa: E402
from docops.projectors.latex import LaTeXProjector        # noqa: E402


def test_the_names_stay_and_the_separators_become_commas():
    out = LP.clean_prose(r"\author{Ada Lovelace \and Alan Turing\\ Analytical Society} rest")
    assert out == "Ada Lovelace, Alan Turing, Analytical Society rest"


def test_an_affiliation_and_a_date_keep_their_text():
    out = LP.clean_prose(r"\affiliation{Engine Works, Hall 2} \date{March 1843}")
    assert "Engine Works, Hall 2" in out and "March 1843" in out
    assert "\\affiliation" not in out and "\\date" not in out


def test_a_thanks_note_is_a_footnote():
    out = LP.clean_prose(r"\author{Ada\thanks{Funded by the loom guild.}} more")
    assert out == r"Ada\footnote{Funded by the loom guild.} more"


def test_only_the_title_the_preamble_prints_is_dropped():
    out = LP.clean_prose(r"\title{Notes on Engines} x \title{Part Two: Cards} y",
                         doc_title="Notes on Engines")
    assert "Notes on Engines" not in out
    assert "Part Two: Cards" in out and "\\title" not in out


def test_an_unclosed_brace_deletes_nothing_past_its_line():
    out = LP.clean_prose("\\author{Ada Lovelace, Engine Works\nThe next line stays.")
    assert out == "Ada Lovelace, Engine Works\nThe next line stays."
    out = LP.clean_prose("\\author{Ada Lovelace\n\nNext paragraph.} end")
    assert out == "Ada Lovelace\n\nNext paragraph.} end"


def test_an_author_block_over_several_lines_is_one_argument():
    out = LP.clean_prose("\\author{\nAda Lovelace \\\\\nEngine Works\n} rest")
    assert out == "Ada Lovelace, Engine Works rest"


def test_a_nested_title_is_read_whole():
    assert LP.leaked_title(r"\title{{\large Notes{on} Engines}} after") == r"{\large Notes{on} Engines}"
    assert LP.leaked_title(r"\title{Open brace" + "\nnext") is None


def test_the_projection_prints_the_authors_and_the_second_title():
    d = Document()
    d.meta["bibkey"] = "demo"
    d.add(DocObject(type="Paragraph", id="p1", props={
        "text": r"\title{Notes on Engines}" "\n"
                r"\author{Ada Lovelace \and Alan Turing}",
        "flow_index": 1, "page": 1}))
    d.add(DocObject(type="Paragraph", id="p2", props={
        "text": r"\title{Part Two: Cards} Body prose.", "flow_index": 2, "page": 2}))
    tex = LaTeXProjector(OperatorConfig(op="projector", classname="LaTeXProjector",
                                        params={})).project(d)
    body = tex.split("\\begin{document}", 1)[1]
    assert "\\title{Notes on Engines}" in tex
    assert "Notes on Engines" not in body.replace("\\maketitle", "")
    assert "Ada Lovelace, Alan Turing" in body
    assert "Part Two: Cards" in body and "Body prose." in body
