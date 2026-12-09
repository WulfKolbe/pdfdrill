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


def _pub(rows, page=1):
    """a published page: rows of (text, y, in_figure); one fake LTChar per character"""
    from types import SimpleNamespace as C
    chars = []
    for lid, (text, y, fig) in enumerate(rows):
        for k, ch in enumerate(text):
            chars.append((C(get_text=lambda ch=ch: ch, fontname="X+CMR10", x0=10.0 + 5 * k,
                            x1=15.0 + 5 * k, y0=y, y1=y + 8), lid, fig))
    return {"page": page, "chars": chars, "lines": [None] * len(rows), "height": 800}


def _tex(lines, page=1):
    return [{"page": page, "id": "t%d" % i, "items": [("g", "OT1", "cmr10", ch) for ch in t if ch != " "]}
            for i, t in enumerate(lines)]


def test_moved_pieces_are_matched_in_any_order():
    """2105.00377 p3: the end of a TeX line the text layer splits off came out unmatched,
    because one order-preserving alignment of the leftovers kept one order only"""
    tex = _tex(["alpha beta gamma delta", "Instead the edges", "complementary relation",
                "among the three segments"])
    pub = _pub([("alphabetagammadelta", 700, False), ("amongthethreesegments", 690, False),
                ("complementaryrelation", 680, False), ("Insteadtheedges", 670, False)])
    m = T.align_page(pub, tex)
    assert len(m) == len(pub["chars"])
    assert {tex[li]["id"] for li, _ in m.values()} == {"t0", "t1", "t2", "t3"}


def test_a_figures_text_is_not_aligned_with_texs():
    """text in an included graphic (an LTFigure) was matched to TeX glyphs of the same letters"""
    tex = _tex(["the theorem of Pythagoras"])
    pub = _pub([("thetheoremofPythagoras", 700, False), ("Pythagoras", 400, True)])
    m = T.align_page(pub, tex)
    fig = {i for i, (_, _, f) in enumerate(pub["chars"]) if f}
    assert fig and not (fig & set(m)) and len(m) == len(pub["chars"]) - len(fig)


def test_a_substitution_pairs_letters_or_unnamed_glyphs_only():
    """0806.1585 p14: maths TeX sets in another order was 'substituted' - { as }, | as 2"""
    tex = _tex(["abcd2efgh"])
    pub = _pub([("abcd|efgh", 700, False)])
    m = T.align_page(pub, tex)
    ch = [c.get_text() for c, _, _ in pub["chars"]]
    for i, (li, gi) in m.items():
        assert T.keys_of(ch[i]) == T.keys_of(tex[li]["items"][gi][3])
    tex = _tex(["abcgdef"])
    pub = _pub([("abcдdef", 700, False)])
    assert len(T.align_page(pub, tex)) == 7           # д for g: a letter for a letter


def test_a_glyph_name_names_the_character_its_variants_too():
    assert T.glyph_char("summationtext.1") == "∑"
    assert T.glyph_char("summationdisplay.1") == "∑"
    assert T.glyph_char("parenleft") == "("
    assert T.glyph_char("Delta") == "Δ"             # the letter, not the increment sign U+2206
    assert T.glyph_char("uni2211") == "∑"
    assert T.glyph_char("vector") is None


def _font_pdf(path, base, names):
    """a PDF with one font whose embedded program carries `dup N /name put` lines"""
    prog = b"/Encoding 256 array\n" + b"".join(b"dup %d /%s put\n" % (k, v.encode()) for k, v in names.items())
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Count 0 /Kids [] >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /ABCDEF+%s /FontDescriptor 4 0 R >>" % base.encode(),
            b"<< /Type /FontDescriptor /FontName /ABCDEF+%s /FontFile 5 0 R >>" % base.encode(),
            b"<< /Length %d >>\nstream\n" % len(prog) + prog + b"\nendstream"]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    path.write_bytes(bytes(out))
    return path


def test_an_unnamed_tex_slot_is_named_by_the_published_fonts_glyph_name(tmp_path):
    """1805.01788: newtx's LMX 0xcd is no table's; its font calls it summationtext.1"""
    from types import SimpleNamespace as C
    names = T.font_glyph_names(_font_pdf(tmp_path / "f.pdf", "txexs", {0xCD: "summationtext.1"}))
    assert names == {"txexs": {0xCD: "summationtext.1"}}
    tex = [{"page": 1, "id": "t0", "items": [("g", "LMX", "ntxexx/m/n/9", "�LMX:cd")]}]
    P = {"chars": [(C(fontname="ABCDEF+txexs"), 0, False)]}
    assert T.name_unnamed_slots(P, tex, {0: (0, 0)}, names) == 1
    assert tex[0]["items"][0][3] == "∑"


def test_scripts_in_texs_order_are_the_authors(tmp_path):
    """1904.01966 p19: V_{~\\mu}^{r} is set superscript first; every pair of the display came out
    swapped against the source, no run of two survived, and the line counted as generated"""
    (tmp_path / "a.tex").write_text("i.e.,%\n\\[\n\\delta V_{~\\mu}^{r}V_{r}^{~\\mu}+V_{~\\mu}^{r}"
                                    "\\delta V_{r}^{~\\mu}=0~.\n\\]\nRaising and lowering\n")
    g = lambda enc, c: ("g", enc, "cmm", c)
    items = [g("OML", c) for c in "δVrμVμr"] + [g("OT1", "+")] + [g("OML", c) for c in "VrμδVμr"] \
        + [g("OT1", "="), g("OT1", "0"), g("OML", ".")]
    hit, share = T._verify_line({"items": items}, [("a.tex", 4)], T._Sources(tmp_path))
    assert share == 1.0 and len(hit) >= 17
    # a line whose maths letters are NOT all in the source stays below the bar
    items = [g("OML", c) for c in "qVwxzk"]                  # only V is in the source
    _, share = T._verify_line({"items": items}, [("a.tex", 4)], T._Sources(tmp_path))
    assert share < 0.5
