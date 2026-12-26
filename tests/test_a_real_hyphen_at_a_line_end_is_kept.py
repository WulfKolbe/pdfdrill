"""A real hyphen at a line's end is kept; a hyphenation break is still joined.

MathPix states `continues_line_no_hyphen` for every hyphen at a line's end and
drops it from `text_display`, real compounds included: one two-column paper
read "state-of-theart", "lowresource", "Cat2Typenode2vec" (docmodel-d3). The
hyphen is real when TeX could not have put it there (the word already holds a
hyphen or a digit) or when the document writes the pair with a hyphen inside a
line elsewhere. All content here is invented.
"""
import contextlib
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from docmodel.text_utils import join_stated_lines, real_hyphen   # noqa: E402


def _line(i, text, display, subtype=None, y=0):
    d = {"id": f"l{i}", "type": "text", "text": text, "text_display": display,
         "region": {"top_left_x": 100, "top_left_y": 100 + 40 * i, "width": 800, "height": 30}}
    if subtype:
        d["subtype"] = subtype
    return d


def _build(tmp_path, pairs):
    """pairs: (raw text, display) per line; every line after the first states a no-hyphen join"""
    lines = [_line(i, t, d, "continues_line_no_hyphen" if i else None) for i, (t, d) in enumerate(pairs)]
    src = tmp_path / "x.lines.json"
    src.write_text(json.dumps({"pages": [{"page": 1, "image_id": "im-01", "page_width": 1000,
                                          "page_height": 1400, "lines": lines}]}))
    from docmodel import main as M
    from docmodel.main import DEFAULT_CONFIG_PATH
    from pdfdrill.model_io import load_model
    out = tmp_path / "x.docmodel.json"
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        M.run(str(src), DEFAULT_CONFIG_PATH, "X", str(out), [])
    doc = load_model(str(out))
    return " ".join(o.props.get("text") or "" for o in doc.objects.values() if o.type == "Paragraph")


def test_tex_cannot_hyphenate_a_word_with_a_hyphen_or_a_digit():
    assert real_hyphen("the up-to-the-", "minute plan")
    assert real_hyphen("a Foo2Bar-", "baz3 model")
    assert real_hyphen("with zebra-", "stripe-shaped marks")
    assert not real_hyphen("the gram-", "marian said")


def test_the_documents_own_spelling_decides():
    assert real_hyphen("a pebble-", "strewn path", frozenset({"pebble-strewn"}))
    assert not real_hyphen("a pebble-", "strewn path")


def test_a_raw_hyphen_the_display_dropped_comes_back():
    parts = [("one up-to-the", "", "one up-to-the-"), ("minute plan", "continues_line_no_hyphen", "minute plan")]
    assert join_stated_lines(parts) == "one up-to-the-minute plan"
    parts = [("the gram", "", "the gram-"), ("marian said", "continues_line_no_hyphen", "marian said")]
    assert join_stated_lines(parts) == "the grammarian said"


def test_a_paragraph_keeps_the_compound_and_joins_the_break(tmp_path):
    text = _build(tmp_path, [
        ("The pebble-strewn path ran past an up-to-the-", "The pebble-strewn path ran past an up-to-the"),
        ("minute sign and a pebble-", "minute sign and a pebble"),
        ("strewn wall where the gram-", "strewn wall where the gram"),
        ("marian waited for the Foo2Bar-", "marian waited for the Foo2Bar"),
        ("baz3 report.", "baz3 report."),
    ])
    assert "up-to-the-minute" in text, text
    assert "a pebble-strewn wall" in text, text
    assert "grammarian" in text, text
    assert "Foo2Bar-baz3" in text, text
    assert not re.search(r"gram-? marian|pebblestrewn|thminute|Foo2Barbaz3", text), text


def test_a_word_the_document_writes_whole_is_a_soft_break():
    # Word and InDesign break words TeX would not; the document's own word decides
    assert not real_hyphen("the two-dimen-", "sional case", frozenset({"dimensional"}))
    assert real_hyphen("the two-dimen-", "sional case")


def test_a_mark_after_the_right_piece_is_no_digit_of_the_word():
    assert not real_hyphen("the evalua-", "tion1 shows")
    assert not real_hyphen("the evalua-", "tion(3) shows")
    assert not real_hyphen("on Ro-", "bust04 data")
