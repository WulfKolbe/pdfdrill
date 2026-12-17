"""Zapf Chancery is the face of `\\mathcal` under mathptmx and its kin, and it
reaches the PDF under several names: Adobe's ZapfChancery, URW's
URWChanceryL, TeX Gyre's Chorus, or a TeX stem (`pzcmi`, `uzcmi`, `qzcmi`).
A page that set it under TeX Gyre's name read `\\chi(H)` for `\\chi(\\mathcal{H})`."""
import pytest

texmap = pytest.importorskip("pdfreader.texmap")


@pytest.mark.parametrize("name", ["ZapfChancery-MediumItalic", "YPLDBN+URWChanceryL-MediItal",
                                  "HZKFQQ+TeXGyreChorus-MediumItalic", "pzcmi8r", "uzcmi8a",
                                  "qzcmi"])
def test_a_chancery_face_is_script(name):
    assert texmap.family_of(name) == "script"


@pytest.mark.parametrize("name", ["NimbusRomNo9L-Regu", "Helvetica",
                                  "TeXGyreTermes-Italic"])
def test_other_faces_are_not(name):
    assert texmap.family_of(name) != "script"
