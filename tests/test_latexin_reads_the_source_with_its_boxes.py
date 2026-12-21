r"""latexin: the author's source becomes a lines.json reading, each source line with the page and box it was set in.

The boxes come from SyncTeX. The test holds them to the compile's own text layer: every prose line's box must hold
most of the line's words. The source pulls in a file with `\input` whose argument spans a comment-only line, which
stopped compiling when the inputs were inlined with their comments stripped (a stripped comment leaves an empty line,
and an empty line inside an argument is a paragraph break).
"""
import html
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import reading  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None or shutil.which("pdftotext") is None,
                                reason="no pdflatex or pdftotext")

MAIN = r"""\documentclass{article}
\newcommand{\note}[1]{\textbf{#1}}
\begin{document}
\section{Introduction}
The first paragraph of this short document explains what the reader
will find in the sections that follow, and why the order was chosen.
\input{part}
\begin{equation}
  a^2 + b^2 = c^2
\end{equation}
A last paragraph closes the document with a sentence that is long enough
to be broken across two lines of the printed page by the engine.
\end{document}
"""
PART = r"""Here an included file continues the text with a sentence of its own,
\note{a bold remark that spans
% a comment line inside the argument
two source lines} and a few more words after it.
"""
W = re.compile(r"[A-Za-z]{4,}")


def _words(pdf):
    out, page = [], 0
    for l in subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout.splitlines():
        if "<page " in l:
            page += 1
        m = re.search(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*)</word>', l)
        if m:
            out.append((page, *map(float, m.groups()[:4]), html.unescape(m.group(5))))
    return out


def test_each_prose_line_is_boxed_where_it_was_set(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(MAIN)
    (src / "part.tex").write_text(PART)
    c = reading.compile_source(str(src), str(tmp_path / "build"))
    assert c.engine == "pdflatex"
    lj = reading.to_lines_json(c)
    assert len(lj["pages"]) == 1
    lines = lj["pages"][0]["lines"]
    assert {"section_header", "text", "math"} <= {l["type"] for l in lines}, [(l["type"], l["text"]) for l in lines]
    words, s = _words(c.pdf), reading.PX_PER_PT
    prose = [l for l in lines if l["type"] == "text" and len(W.findall(re.sub(r"\\[A-Za-z]+", " ", l["text"]))) >= 3]
    assert len(prose) >= 5, [l["text"] for l in lines]
    for l in prose:
        r = l["region"]
        x0, y0 = r["top_left_x"] / s, r["top_left_y"] / s
        x1, y1 = x0 + r["width"] / s, y0 + r["height"] / s
        inside = {w.lower() for (pg, a, b, c2, d, t) in words if pg == 1
                  and x0 - 6 <= (a + c2) / 2 <= x1 + 6 and y0 - 2 <= (b + d) / 2 <= y1 + 2 for w in W.findall(t)}
        want = [w.lower() for w in W.findall(re.sub(r"\\[A-Za-z]+", " ", l["text"]))]
        assert sum(w in inside for w in want) >= 0.5 * len(want), (l["text"], sorted(inside))


def test_inlined_inputs_keep_their_comments_for_the_compile(tmp_path):
    from pdfdrill import latex_source
    (tmp_path / "paper.tex").write_text("a\n% \\input{gone}\n\\input{part}\nz\n")
    (tmp_path / "part.tex").write_text("b%\n% only a comment\nc\n")
    (tmp_path / "gone.tex").write_text("must not appear\n")
    kept = latex_source.expand_inputs(str(tmp_path / "paper.tex"), str(tmp_path), keep_comments=True)
    assert "% only a comment" in kept and "must not appear" not in kept and "% \\input{gone}" in kept
    stripped = latex_source.expand_inputs(str(tmp_path / "paper.tex"), str(tmp_path))
    assert "%" not in stripped and "must not appear" not in stripped
