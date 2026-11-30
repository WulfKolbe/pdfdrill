"""A TeX extension glyph in a font of an unknown name is still that glyph
(glyphdrill4-72, coordinator). The owner's lawrence05a.pdf embeds Computer
Modern's extension font as `WJAAAA+Fs`; `family_of` calls that text, and its
`parenleftBig` answered UNKNOWN, so p7's big parentheses vanished."""
import pytest

texmap = pytest.importorskip("pdfreader.texmap")


def test_a_big_parenthesis_in_a_renamed_font_is_a_delimiter():
    for name in ("parenleftBig", "parenrightBig"):
        tok = texmap.project("text", name, -1, "WJAAAA+Fs")
        assert tok.latex is not None and tok.kind == "delimiter", (name, tok)


def test_a_text_letter_in_a_renamed_font_is_not_taken_for_maths():
    tok = texmap.project("text", "a", -1, "WJAAAA+Fs")
    assert tok.kind != "delimiter" and tok.kind != "bigop"
