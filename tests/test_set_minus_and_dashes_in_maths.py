r"""U+2216 is SET MINUS, `\setminus`, not `\backslash`; and a dash inside maths is the text's dash: `--` there is two
binary minus signs (glyphdrill3's cross-check of texmap.json, 4 places on the board's 112 pages)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
texmap = pytest.importorskip("pdfreader.texmap")


def test_set_minus_is_its_command():
    assert dm._maths_char("∖") == r"\setminus"


@pytest.mark.parametrize("ch, name, tex", [("–", "endash", r"\text{--}"), ("—", "emdash", r"\text{---}")])
def test_a_dash_in_maths_is_the_text_dash(ch, name, tex):
    assert dm._maths_char(ch) == tex
    assert texmap.project("text", name, 0, "ABC+Times-Roman").latex == tex


def test_the_shipped_table_says_the_same():
    data = Path(texmap.__file__).resolve().parent / "data" / "texmap.json"
    chars = json.loads(data.read_text(encoding="utf-8"))["maths_chars"]
    assert (chars["∖"], chars["–"], chars["—"]) == (r"\setminus", r"\text{--}", r"\text{---}")
