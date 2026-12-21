r"""A display of four signs with bold letters is a display, not a heading.

`\mathbf{G} = \star\mathbf{F}` centred on its own row has a relation and its two sides in four signs. The test that
keeps one formula from being ranked a heading asked for five, and the bold letters made the row a `section_header`.
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="no pdflatex")

PROSE = ("The field strength of the electromagnetic field is a two-form on spacetime, and its dual is obtained "
         "with the Hodge star of the metric, which maps two-forms to two-forms in four dimensions. ")


def test_a_bold_relation_of_four_signs_is_a_display(tmp_path):
    body = (PROSE * 4 + "\n\nThe dual field is therefore\n\\[ \\mathbf{G} = \\star\\mathbf{F} \\]\nand both satisfy "
            "the same equations in the absence of sources. " + PROSE * 4 + "\n\n" + PROSE * 3)
    (tmp_path / "a.tex").write_text("\\documentclass{article}\\usepackage{amssymb}\\pagestyle{empty}"
                                    "\\begin{document}\n%s\n\\end{document}\n" % body)
    subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    out = dm.to_lines_json(dm.build(str(tmp_path / "a.pdf")))
    rows = [l for p in out["pages"] for l in p["lines"] if "\\star" in l["text"]]
    assert rows, "the display was not read"
    assert all(l["type"] != "section_header" for l in rows), [(l["type"], l["text"]) for l in rows]
    assert all(l["type"] in ("math", "equation") for l in rows), [(l["type"], l["text"]) for l in rows]
