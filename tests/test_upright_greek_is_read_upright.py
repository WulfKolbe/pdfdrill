r"""A Greek letter the page sets upright is upgreek's `\upeta`, and the projection loads upgreek for it.

A page set its upright Greek in STIX-Regular beside STIX-Italic for its italic Greek, and both read `\eta`. A
Unicode maths font says upright by code point: the plain Greek block against U+1D6FC ..

Written only once the judge loads upgreek (`texmap.UPGREEK_ON`): until then the letter stays `\eta`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

texmap = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("family,font,name,want", [
    ("text", "ABCDEF+STIX-Regular", "uni03B7", r"\upeta"),
    ("text", "ABCDEF+STIX-Regular", "uni03D5", r"\upphi"),
    ("text", "ABCDEF+STIX-Italic", "uni03B7", r"\eta"),
    ("unicode-math", "ABCDEF+LatinModernMath-Regular", "uni03B7", r"\upeta"),
    ("unicode-math", "ABCDEF+LatinModernMath-Regular", "u1D702", r"\eta"),
])
def test_the_greek_letter_is_set_as_the_page_sets_it(family, font, name, want, monkeypatch):
    monkeypatch.setattr(texmap, "UPGREEK_ON", True)
    assert texmap.project(family, name, -1, font).latex == want


def test_held_back_until_the_judge_loads_upgreek(monkeypatch):
    monkeypatch.setattr(texmap, "UPGREEK_ON", False)
    assert texmap.project("text", "uni03B7", -1, "ABCDEF+STIX-Regular").latex == r"\eta"


def test_a_capital_keeps_its_letter():
    assert texmap.project("text", "uni0397", -1, "ABCDEF+STIX-Regular").latex != r"\upEta"


def test_the_latex_projection_loads_upgreek_for_it():
    latex = pytest.importorskip("docops.projectors.latex")
    tex = "\\documentclass{article}\n\\begin{document}\n$\\upeta_{T}$\n\\end{document}\n"
    assert "\\usepackage{upgreek}" in latex._packages_the_body_needs(tex)
    assert "upgreek" not in latex._packages_the_body_needs(tex.replace("\\upeta", "\\eta"))
