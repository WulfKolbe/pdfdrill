r"""Each table and drawing is cut from the author's own compile as a vector PDF, where its page prints the PDF's ink
(T-0214, latexout's pictures). The crop is kept only where it agrees by ink with the same rectangle of the PDF."""
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import merge, reading  # noqa: E402


def test_a_nested_tabular_does_not_close_the_outer_one():
    tex = "a\n\\begin{tabular}{c}\n\\multirow{2}{*}{\\begin{tabular}{c}x\\\\y\\end{tabular}} \\\\\nz\n\\end{tabular}\n"
    assert [e[:3] for e in merge.environments(tex)] == [(2, 5, "tabular")]
    assert [(a, b) for a, b, _ in merge.tabulars(tex)] == [(2, 5)]


def test_a_box_scaled_at_shipout_is_known():
    tex = ("\\resizebox{\\linewidth}{!}{%\n\\begin{tabular}{c}a\\end{tabular}}\n"
           "\\begin{tabular}{c}b\\end{tabular}\n"
           "\\begin{adjustbox}{width=\\linewidth}\n\\begin{tikzpicture}\\end{tikzpicture}\n\\end{adjustbox}\n")
    assert [e[3] for e in merge.environments(tex)] == [True, False, True]


def test_an_edge_on_a_caption_moves_back_to_the_table():
    q = merge.DPI / 72
    a = np.zeros((int(200 * q), int(200 * q)), bool)
    a[int(40 * q):int(48 * q), int(20 * q):int(180 * q)] = True       # a caption line
    a[int(51.5 * q):int(52 * q), int(20 * q):int(180 * q)] = True     # the table's top rule, 3.5 pt below it
    a[int(60 * q):int(120 * q), int(20 * q):int(180 * q)] = True      # the table
    x0, y0, x1, y1 = merge._open_edges(a, (16, 51.5 - 4, 184, 124))
    assert 48 <= y0 < 51.5, y0                                         # between caption and rule: neither cut nor taken


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("gs")), reason="no pdflatex or gs")
def test_a_table_is_cut_from_the_compile_and_agrees_with_the_page(tmp_path):
    pdfreader = pytest.importorskip("pdfreader.docmodel_six")
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(r"""\documentclass{article}
\pagestyle{empty}
\begin{document}
Some prose before the table, long enough to be a paragraph of its own on the page.
\begin{table}[h]
\centering
\caption{The results.}
\begin{tabular}{|l|r|r|}
\hline
Model & Accuracy & Recall \\ \hline
Baseline & 71.2 & 64.0 \\ \hline
Ours & 83.5 & 79.9 \\ \hline
\end{tabular}
\end{table}
Some prose after the table closes the page.
\end{document}
""")
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    r = pdfreader.to_lines_json(pdfreader.build(c.pdf))
    crops = tmp_path / "paper.crops"
    merge.merge(r, reading.to_lines_json(c), open(c.tex).read(), str(Path(c.tex).parent), c.pdf, c.pdf,
                crops_dir=str(crops))
    page = r["pages"][0]
    kept = [x for x in page.get("crops", []) if "file" in x]
    assert page["merge"]["crops"] == 1 and len(kept) == 1, page.get("crops")
    rec = kept[0]
    assert rec["ink"] >= merge.CROP_AGREE and rec["box"] == "SyncTeX"
    f = tmp_path / rec["file"]
    assert f.exists() and f.read_bytes().startswith(b"%PDF")
    assert f.stat().st_size < 12_000, f.stat().st_size   # what the box shows: the whole page made 19,913 bytes
    import pypdf
    h = float(pypdf.PdfReader(str(f)).pages[0].mediabox.height)
    assert 30 < h < 75, h                     # three rows and their rules; not the caption, not the prose
    tables = [l for l in page["lines"] if l.get("type") == "table"]
    if tables:
        assert tables[0].get("crop") == rec["file"]


def _png(path, w=64, h=64):
    """A small RGB PNG written with the standard library."""
    import struct
    import zlib
    rows = b"".join(b"\x00" + bytes(v for x in range(w) for v in (x * 4 % 256, y * 4 % 256, 128)) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


@pytest.mark.skipif(not (shutil.which("pdflatex") and shutil.which("gs")), reason="no pdflatex or gs")
def test_a_crop_keeps_the_image_it_shows_and_drops_the_one_it_does_not(tmp_path):
    import pypdf
    from pdfdrill import pdf_reading
    src = tmp_path / "src"
    src.mkdir()
    _png(src / "photo.png")
    (src / "paper.tex").write_text(r"""\documentclass{article}
\usepackage{graphicx}
\pagestyle{empty}
\begin{document}
\includegraphics[width=5cm]{photo}

\begin{tabular}{|l|c|}
\hline
Icon & \includegraphics[width=8mm]{photo} \\ \hline
Plain & 42 \\ \hline
\end{tabular}

\begin{tabular}{|l|r|}
\hline
Model & 71.2 \\ \hline
Ours & 83.5 \\ \hline
\end{tabular}
\end{document}
""")
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    lj = reading.to_lines_json(c)
    tex = open(c.tex).read()

    def images(f):
        xo = (pypdf.PdfReader(str(f)).pages[0].get("/Resources") or {}).get("/XObject") or {}
        return sum(xo[k].get_object().get("/Subtype") == "/Image" for k in xo)
    kept = {}
    for a, b, name, scaled in merge.environments(tex):
        bx = [merge._box(l) for l in lj["pages"][0]["lines"] if a < l["source_line"] <= b]
        sc = lj["pages"][0]["page_width"] / float(pypdf.PdfReader(c.pdf).pages[0].mediabox.width)
        box = (min(x[0] for x in bx) / sc - 4, min(x[1] for x in bx) / sc - 4,
               max(x[2] for x in bx) / sc + 4, max(x[3] for x in bx) / sc + 4)
        f = tmp_path / f"l{a}.pdf"
        merge._crop_pdf(c.pdf, 1, box, f)
        kept[a] = images(f)
    assert images(Path(c.pdf)) >= 1 and len(kept) == 2, kept
    icon, plain = sorted(kept)
    assert kept[icon] >= 1, "the image a table shows must stay"
    assert kept[plain] == 0, "an image the box does not show must go"
    assert pdf_reading.gs_binary()


def test_a_figures_image_is_cut_from_the_compile(tmp_path):
    pdfreader = pytest.importorskip("pdfreader.docmodel_six")
    src = tmp_path / "src"
    src.mkdir()
    _png(src / "plot.png", 96, 64)
    (src / "paper.tex").write_text(r"""\documentclass{article}
\usepackage{graphicx}
\pagestyle{empty}
\begin{document}
Some prose before the figure, long enough to be a paragraph of its own on the page.
\begin{figure}[h]
\centering
\includegraphics[width=5cm]{plot.png}
\caption{The plot.}
\end{figure}
Some prose after the figure closes the page.
\end{document}
""")
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    r = pdfreader.to_lines_json(pdfreader.build(c.pdf))
    crops = tmp_path / "paper.crops"
    merge.merge(r, reading.to_lines_json(c), open(c.tex).read(), str(Path(c.tex).parent), c.pdf, c.pdf,
                crops_dir=str(crops))
    kept = [x for x in r["pages"][0].get("crops", []) if "file" in x and x["env"] == "graphic"]
    assert len(kept) == 1, r["pages"][0].get("crops")
    import pypdf
    f = pypdf.PdfReader(str(tmp_path / kept[0]["file"])).pages[0]
    w, h = float(f.mediabox.width), float(f.mediabox.height)
    assert 140 < w < 160 and 90 < h < 110, (w, h)      # 5 cm wide at 3:2, and not the caption


def test_an_image_box_is_held_to_the_images_own_proportions(tmp_path):
    _png(tmp_path / "plot.png", 200, 50)
    assert abs(merge._image_ratio(r"\includegraphics[width=5cm]{plot}", str(tmp_path)) - 0.25) < 1e-9
    assert merge._image_ratio(r"\includegraphics{missing}", str(tmp_path)) is None
    assert merge._ROTATED.search(r"\includegraphics[width=3cm,angle=90]{plot}")
