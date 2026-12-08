"""pdfdrill.texlines: every character of a published page matched to a glyph TeX set from the author's source"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import texlines as T  # noqa: E402

DUMP = r"""\vbox(100.0+0.0)x200.0
.\hbox(7.0+2.0)x200.0, glue set 1.0
..\T1/cmr/m/n/10 T
..\T1/cmr/m/n/10 h
..\T1/cmr/m/n/10 e
..\glue 3.33 plus 1.66
..\T1/cmr/m/n/10 ^^1c (ligature ffi)
..\T1/cmr/m/n/10 (+15) x
..\discretionary
...\T1/cmr/m/n/10 -
..\mathon
..\OML/cmm/m/it/10 a
..\OMS/cmsy/m/n/10 ^^@
..\mathoff
.\glue 12.0
.\hbox(7.0+2.0)x200.0
..\hbox(5.0+0.0)x5.0
...\OT1/cmr/m/n/10 1
..\T1/cmr/m/n/10 b
"""


def test_box_dump_lines_ligatures_maths_and_discretionaries():
    boxes, lines = T.parse_page(DUMP.strip("\n").split("\n"))
    assert len(boxes) == 4
    assert [T.line_text(L["items"]) for L in lines] == ["The ffix$a−$", "1b"]
    # the untaken discretionary's hyphen is not a glyph of the line; the expansion marker is gone
    assert [it[3] for it in lines[0]["items"] if it[0] == "g"] == ["T", "h", "e", "ffi", "x", "a", "−"]
    # a nested box's glyphs belong to the line that holds it
    assert lines[1]["boxes"] == [2, 3]


def test_shipped_page_ends_where_the_dump_ends():
    log = "x\nCompleted box being shipped out [1]\n\\vbox(1.0+0.0)x1.0\n.\\hbox(0.0+0.0)x0.0\n\n" \
          "Underfull \\vbox (badness 10000)\n\\vbox(626.0+0.0)x241.0\n"
    pages = T.shipped_pages(log)
    assert pages == [["\\vbox(1.0+0.0)x1.0", ".\\hbox(0.0+0.0)x0.0"]]


def test_a_raw_newline_glyph_does_not_end_the_page():
    """OMS slot 10 (⊗) is printed into the log as a line break: the dump goes on after it"""
    log = "Completed box being shipped out [1]\n\\vbox(1.0+0.0)x1.0\n.\\hbox(1.0+0.0)x1.0\n" \
          "..\\OML/cmm/m/it/12 V\n..\\OMS/cmsy/m/n/12 \n\n..\\OML/cmm/m/it/12 W\n"
    pages = T.shipped_pages(log)
    _, lines = T.parse_page(pages[0])
    assert T.line_text(lines[0]["items"]) == "V⊗W"


def test_published_cid_reads_through_its_maths_font():
    assert T.keys_of("(cid:12)", "ABCDEF+CMEX10") == ["|"]
    assert T.keys_of("(cid:12)", "XYZ+txexs") == ["|"]
    assert T.keys_of("(cid:205)", "XYZ+txexs") == ["#205"]          # no table names it: the slot
    assert T.keys_of("�LMX:cd") == ["#205"]                      # TeX's side of the same slot
    assert T.keys_of("ﬁ") == ["f", "i"]


def test_source_text_drops_markup_and_keeps_the_line_of_each_character(tmp_path):
    (tmp_path / "a.tex").write_text("x\n\\frac{a_{i1}}{r_{i1}} = \\rho_m % note\ny\n")
    s = T._Sources(tmp_path)
    text, owners = s.text([("a.tex", 2)])
    assert "ai1ri1=ρm" in text and "note" not in text
    assert owners[text.index("ρ")] == ("a.tex", 2)
    assert owners[0] == ("a.tex", 1)


DOC = r"""\documentclass{article}
\begin{document}
\section{Results}
The coefficient is defined by an efficient sum
\begin{equation}
  S_n = \sum_{i=1}^{n} \frac{a_i}{r_i} \label{eq:s}
\end{equation}
and equation~\ref{eq:s} holds for every $n \geq 1$, as shown in Section~\ref{sec:x}.
\section{More}\label{sec:x}
Office affairs fly first.
\end{document}
"""


@pytest.mark.skipif(not shutil.which("pdflatex"), reason="pdflatex is not installed")
def test_a_document_against_its_own_source_is_matched_and_verified(tmp_path):
    """the published PDF is the source's own compile: every character must match a TeX glyph, the
    prose and maths must be verified in their source lines, the numbers TeX made must be generated"""
    src = tmp_path / "texsrc"
    src.mkdir()
    (src / "paper.tex").write_text(DOC)
    env = dict(os.environ)
    for _ in range(2):
        subprocess.run(["pdflatex", "-interaction=nonstopmode", "paper.tex"], cwd=src, env=env,
                       capture_output=True, timeout=120)
    pub = tmp_path / "paper.pdf"
    shutil.copy(src / "paper.pdf", pub)
    for f in src.iterdir():
        if f.name != "paper.tex":
            f.unlink()
    doc = T.build(pub, src, tmp_path / "build", "paper")
    assert "error" not in doc, doc
    t = T.summary(doc)
    assert t["chars"] > 100
    assert t["unverified"] <= 0.02 * t["chars"], t
    chars = [c for p in doc["pages"] for ln in p["lines"] for c in ln["chars"]]
    line_of = {c["text"]: c.get("source", {}).get("line") for c in chars if c["status"] == "verified"}
    assert line_of.get("O") == 10                       # "Office": prose, its own source line
    lines = {ln["text"]: ln for p in doc["pages"] for ln in p["lines"]}
    sec = next(ln for t_, ln in lines.items() if t_.startswith("1") and "Results" in t_)
    assert sec["chars"][0]["status"] == "generated"     # the section number: TeX made it
    assert all(c["status"] == "verified" for c in sec["chars"][1:] if c["text"].strip())
    # the ffi ligature is three letters, each verified
    ffi = [ln for t_, ln in lines.items() if "Office" in t_][0]
    assert all(c["status"] == "verified" for c in ffi["chars"]), [(c["text"], c["status"]) for c in ffi["chars"]]


def test_a_display_named_by_its_last_line_is_searched_from_its_first(tmp_path):
    """SyncTeX names a display by the line that closes it; its first line is three lines up (0806.1585)"""
    (tmp_path / "a.tex").write_text("prose\nWe have\n$$ \\mathcal{H}_{k \\ell -1 +\n  m } \\simeq\nH^0 (K)\nK \\otimes\n"
                                    "\\delta_{\\ell} ).$$\nThen\n")
    text, owners = T._Sources(tmp_path).text([("a.tex", 7)])
    assert "ℋkl-1+m≃" in text, text                                  # ℓ folds to l on both sides
    assert ("a.tex", 3) in owners


def test_without_an_eqlists_export_the_author_macros_are_reported_off(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_EQLISTS", str(tmp_path / "none"))
    monkeypatch.setattr(T, "__file__", str(tmp_path / "src" / "pdfdrill" / "texlines.py"))
    fn, what = T.author_expander(tmp_path)
    assert fn is None and what.startswith("off:")


def test_of_two_alike_displays_the_one_its_box_names_wins(tmp_path):
    """2501.06662: the same display, once with ^{-1}, three lines apart; the TeX line belongs to the second"""
    (tmp_path / "a.tex").write_text("x\ny\n\\[ \\zeta_{M} = \\zeta_{N} \\]\nand\nso\n\\[ \\zeta_{M}^{-1} = \\zeta_{N}^{-1} \\]\nz\n")
    items = [("g", "OML", "cmm", c) for c in "ζM=ζN"]
    L = {"items": items, "source": {"file": "a.tex", "line": 6}, "sources": [("a.tex", 3), ("a.tex", 6)]}
    srcs = T._Sources(tmp_path)
    allhit, _ = T._verify_line(L, L["sources"], srcs)
    own, share = T._verify_line(L, [("a.tex", 6)], srcs)
    assert share >= 0.5 and {v[1] for v in own.values()} == {6}
    assert {v[1] for v in allhit.values()} == {3}            # what the alignment alone would have said
