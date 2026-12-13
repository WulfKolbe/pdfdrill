"""A large operator's row follows from its ink on the maths axis, in every font TeX takes it from."""
import re
import subprocess

import pytest

from pdfreader import docmodel_six as dm


@pytest.mark.parametrize("font,name,want", [
    ("ABCDEF+txexs", "summationdisplay.1", 1.02), ("ABCDEF+txexs", "summationdisplay", 0.87),
    ("ABCDEF+txexs", "summationtext.1", 0.69), ("ABCDEF+txex", "productdisplay", 1.02),
    ("ABCDEF+pxex", "integraldisplay", 1.41), ("ABCDEF+txexs", "uni222B.updsp", 1.35),
    ("ABCDEF+CMEX10", "summationdisplay", 0.95), ("ABCDEF+CMEX10", "integraldisplay", 1.36)])
def test_the_raise(font, name, want):
    assert dm._bigop_raise(name, r"\sum", "math-extension", font) == want


@pytest.mark.parametrize("font", ["txexs", "txex", "pxex"])
def test_it_is_the_afms_box_centred_on_the_axis(font):
    try:
        path = subprocess.run(["kpsewhich", font + ".afm"], capture_output=True, text=True).stdout.strip()
    except FileNotFoundError:
        path = ""
    if not path:
        pytest.skip("the font's AFM is not installed")
    n = 0
    for name, y0, y1 in re.findall(r"N\s+(\S+)\s*;\s*B\s+\S+\s+(-?[\d.]+)\s+\S+\s+(-?[\d.]+)", open(path).read()):
        got = dm._tx_raise(name, font)
        if got is not None and re.match(r"(integral|summation|product|union|circle\w+(text|display)|uni22)", name):
            assert got == pytest.approx(0.25 - (float(y0) + float(y1)) / 2000, abs=0.03), name
            n += 1
    assert n > 10
