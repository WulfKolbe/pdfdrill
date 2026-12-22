r"""At TeX's smallest script size a script cannot shrink below its base.

sigma26-090 p28's (6.2) sets the exponent's numerator `b^T M^{-1} b` at 6 pt,
and `T` and `-1` at 6 pt too, 2.5 pt up. `_attach_scripts` took any full-size
glyph off the row for structure it does not model and refused the numerator,
so the display read flat."""
import pytest

dm = pytest.importorskip("pdfreader.docmodel_six")
st = pytest.importorskip("pdfreader.structure")
texmap = pytest.importorskip("pdfreader.texmap")


def _g(i, text, x0, x1, base, latex, family="math-italic", size=6.0):
    tex = texmap.TexToken(latex, "atom", None, "corpus")
    return dm.GlyphNode(
        id="s%d" % i, page=1, rect=(x0, base - 1.0, x1, base + size - 1.0),
        text=text, cid=0, glyphname=None, fontname="X+CMMI6", family=family,
        size=size, tex=tex, matrix=(size, 0, 0, size, x0, base), stream=i)


def _row(size_of_scripts):
    # measured: M at 236.7, `-1` at 244.3/250.0 raised 2.5 pt, b at 254.2
    return [_g(0, "M", 236.7, 243.6, 125.7, "M"),
            _g(1, "-", 244.3, 250.0, 128.2, "-", "math-symbol", size_of_scripts),
            _g(2, "1", 250.0, 253.7, 128.2, "1", "text", size_of_scripts),
            _g(3, "b", 254.2, 258.8, 125.7, "b")]


def test_a_same_size_superscript_at_six_points_is_a_script():
    tex = st.to_tex(_row(6.0), [])
    assert tex is not None and "M^{" in tex.replace(" ", "")


def test_a_same_size_raised_glyph_at_body_size_is_still_refused():
    rows = [_g(i, g.text, g.rect[0] * 1.8, g.rect[2] * 1.8, g.baseline * 1.0,
               g.tex.latex, g.family, 10.0) for i, g in enumerate(_row(6.0))]
    assert st.SCRIPTSCRIPT_PT < 10.0
    tex = st.to_tex(rows, [])
    assert tex is None or "M^{" not in tex.replace(" ", "")


def test_a_raised_digit_at_six_points_is_a_script():
    # lib:b5bb54d3f554 p163's `\tfrac{1}{k^2}`: a 5.98 pt `2` 1.73 pt
    # (0.29 em) over a 5.98 pt `k`. A raised LETTER that low is the held
    # bdac case and stays refused (test_a_second_level_script_keeps_its_run).
    k = _g(10, "k", 112.2, 115.0, 120.70, "k", size=5.98)
    two = _g(11, "2", 115.2, 118.2, 122.43, "2", "text", 5.98)
    tex = st.to_tex([k, two], [])
    assert tex is not None and "k^{2}" in tex.replace(" ", "")


def test_a_same_size_subscript_lowered_by_teX_s_own_shift_is_a_script():
    # outside lib:e1ccf949d3a6 p7's `T_{\beta_n}`: `\beta` and `n` both 4.98 pt, the `n` 0.996 pt (0.19995 em) lower.
    # Held to exactly 0.2 em, the rule missed it by 0.0003 pt and the whole formula fell to the flat fallback,
    # `(xn\frown t)t\in T\beta n`.
    beta = _g(20, "β", 322.19, 326.12, 651.481, r"\beta", size=4.9813)
    n = _g(21, "n", 326.12, 330.51, 650.485, "n", size=4.9813)
    tex = st.to_tex([beta, n], [])
    assert tex is not None and r"\beta_{n}" in tex.replace(" ", "")
    level = _g(22, "n", 326.12, 330.51, 651.481 - 0.10 * 4.9813, "n", size=4.9813)    # level, not lowered
    tex = st.to_tex([beta, level], [])
    assert tex is None or "_{" not in tex


# outside lib:61eb57d12999 p33, `H^{\eta_{K/F}(\prod_{v|\fc}\varsigma_v^{(\ord_v\fc)})}_{\ell,\mu} \pmod{\varpi}`, every
# glyph as the reader measured it: text, latex, kind, family, font, glyph name, size, rect, baseline, ink, stream.
_OUTSIDE_SPAN = [
    ('H', 'H', 'atom', 'math-italic', 'CMMI10', 'H', 9.9626, (308.563, 518.682, 316.845, 528.645), 520.6150, (308.951, 520.615, 317.340, 527.419), 862),
    ('ℓ', '\\ell', 'atom', 'math-italic', 'CMMI7', 'lscript', 6.9738, (316.840, 516.257, 320.175, 523.231), 517.6100, (317.000, 517.526, 319.901, 522.520), 882),
    ('η', '\\eta', 'atom', 'math-italic', 'CMMI7', 'eta', 6.9738, (317.649, 526.181, 321.754, 533.155), 527.5340, (317.977, 526.042, 321.603, 530.609), 863),
    (',', ',', 'atom', 'math-italic', 'CMMI7', 'comma', 6.9738, (320.175, 516.257, 322.541, 523.231), 517.6100, (320.956, 516.264, 321.842, 518.412), 883),
    ('K', 'K', 'atom', 'math-italic', 'CMMI5', 'K', 4.9813, (321.754, 525.234, 327.427, 530.215), 526.2000, (322.337, 526.200, 327.293, 529.602), 864),
    ('µ', '\\mu', 'atom', 'math-italic', 'CMMI7', 'mu', 6.9738, (322.541, 516.257, 327.385, 523.231), 517.6100, (322.890, 516.118, 327.046, 520.685), 884),
    ('/', '/', 'atom', 'math-italic', 'CMMI5', 'slash', 4.9813, (327.422, 525.234, 331.089, 530.215), 526.2000, (328.045, 524.955, 330.466, 529.936), 865),
    ('F', 'F', 'atom', 'math-italic', 'CMMI5', 'F', 4.9813, (331.089, 525.234, 335.410, 530.215), 526.2000, (331.672, 526.200, 335.801, 529.582), 866),
    ('(', '(', 'atom', 'text-cm', 'CMR7', 'parenleft', 6.9738, (336.771, 526.181, 339.884, 533.155), 527.5340, (337.573, 525.798, 339.386, 532.764), 867),
    ('∏', '\\prod', 'bigop', 'math-extension', 'CMEX7', 'producttext', 6.9738, (339.884, 528.580, 347.398, 535.554), 532.7640, (340.421, 525.790, 346.851, 532.764), 868),
    ('v', 'v', 'atom', 'math-italic', 'CMMI5', 'v', 4.9813, (347.397, 524.326, 350.994, 529.307), 525.2920, (347.850, 525.237, 350.590, 527.499), 869),
    ('|', '\\mid', 'atom', 'math-symbol', 'CMSY5', 'bar', 4.9813, (351.174, 524.326, 353.457, 529.307), 525.2920, (352.175, 524.047, 352.454, 529.028), 870),
    ('c', '\\mathfrak{c}', 'atom', 'fraktur', 'EUFM5', 'c', 4.9813, (353.457, 524.346, 356.747, 529.327), 525.2920, (354.368, 525.148, 356.087, 527.613), 871),
    ('ς', '\\varsigma', 'atom', 'math-italic', 'CMMI7', 'sigma1', 6.9738, (358.606, 526.181, 361.669, 533.155), 527.5340, (358.955, 526.788, 361.835, 530.609), 872),
    ('v', 'v', 'atom', 'math-italic', 'CMMI5', 'v', 4.9813, (361.669, 524.575, 365.266, 529.556), 525.5410, (362.122, 525.486, 364.862, 527.748), 880),
    ('(', '(', 'atom', 'text-cm', 'CMR5', 'parenleft', 4.9813, (362.205, 529.574, 364.903, 534.555), 530.5400, (362.952, 529.295, 364.417, 534.276), 873),
    ('o', None, 'unknown', 'text-cm', 'CMR5', 'o', 4.9813, (364.903, 529.574, 368.294, 534.555), 530.5400, (365.227, 530.485, 367.967, 532.772), 874),
    ('r', None, 'unknown', 'text-cm', 'CMR5', 'r', 4.9813, (368.294, 529.574, 370.992, 534.555), 530.5400, (368.672, 530.540, 370.680, 532.742), 875),
    ('d', None, 'unknown', 'text-cm', 'CMR5', 'd', 4.9813, (370.992, 529.574, 374.728, 534.555), 530.5400, (371.351, 530.485, 374.344, 533.997), 876),
    ('v', 'v', 'atom', 'math-italic', 'CMMI5', 'v', 4.9813, (374.728, 528.578, 378.325, 533.559), 529.5440, (375.181, 529.489, 377.921, 531.751), 877),
    ('c', '\\mathfrak{c}', 'atom', 'fraktur', 'EUFM5', 'c', 4.9813, (379.003, 529.594, 382.294, 534.575), 530.5400, (379.915, 530.396, 381.633, 532.861), 878),
    (')', ')', 'atom', 'text-cm', 'CMR5', 'parenright', 4.9813, (382.294, 529.574, 384.992, 534.555), 530.5400, (382.782, 529.295, 384.241, 534.276), 879),
    (')', ')', 'atom', 'text-cm', 'CMR7', 'parenright', 6.9738, (385.489, 526.181, 388.602, 533.155), 527.5340, (385.984, 525.798, 387.790, 532.764), 881),
    ('(modϖ)', '(\\operatorname{mod}\\mkern6mu \\varpi)', 'atom', 'math-symbol', 'CMR10', None, 9.9626, (393.529, 518.682, 432.222, 528.645), 520.6150, (394.515, 518.124, 396.827, 528.087), 885),
]


def _measured(rows):
    out = []
    for i, (text, latex, kind, family, font, name, size, rect, base, ink, stream) in enumerate(rows):
        out.append(dm.GlyphNode(
            id="s%d" % i, page=1, rect=rect, text=text, cid=0, glyphname=name, fontname="X+" + font,
            family=family, size=size, tex=texmap.TexToken(latex, kind, None, "corpus"),
            matrix=(1, 0, 0, 1, rect[0], base), stream=stream, ink=ink))
    return out


def test_a_roman_word_at_the_smallest_size_takes_its_subscript():
    # `\ord_v` at 5 pt: `ord` reaches the script pass as ONE roman node in CMR5, no maths letter, and the
    # same-size lowered `v` after it was refused -- the formula fell to the flat `ςv(ordvc)`
    tex = st.to_tex(_measured(_OUTSIDE_SPAN), [])
    assert tex is not None and r"\mathrm{ord}_{v}" in tex


def test_a_big_operator_inside_a_superscript_takes_no_limits_from_the_row():
    # the 7 pt `\prod` sits in the `H`'s superscript; counted as the row's own operator it took the `H`'s
    # scripts as its limits: `H\prod\limits_{\ell,\mu}^{\eta_{K/F}(_{v\mid c} ...)}`
    tex = st.to_tex(_measured(_OUTSIDE_SPAN), []).replace(" ", "")
    assert tex.startswith(r"H_{\ell,\mu}^{\eta_{K/F}")
    assert r"\prod_{v\mid\mathfrak{c}}" in tex and r"\limits" not in tex


# outside lib:0a4dcef5c4b2 p18, `\mathrm{ch}^{\overline{\beta}(E)}_3(E) > 0`, measured; the bar is over the `\beta` alone
_OVERLINE_SPAN = [
    ('c', None, 'unknown', 'text-cm', 'CMR10', 'c', 10.9091, (93.600, 479.913, 98.444, 490.822), 482.6400, (93.971, 482.520, 98.127, 487.527), 1065),
    ('h', None, 'unknown', 'text-cm', 'CMR10', 'h', 10.9091, (98.040, 479.913, 104.094, 490.822), 482.6400, (98.389, 482.640, 103.876, 490.211), 1066),
    ('β', '\\beta', 'atom', 'math-italic', 'CMMI8', 'beta', 7.9701, (104.160, 486.407, 108.910, 494.378), 488.4000, (104.413, 486.854, 108.942, 494.019), 1067),
    ('3', '3', 'atom', 'text-cm', 'CMR8', 'three', 7.9701, (104.160, 477.527, 108.393, 485.497), 479.5195, (104.511, 479.352, 108.034, 484.820), 1071),
    ('(', '(', 'atom', 'text-cm', 'CMR8', 'parenleft', 7.9701, (109.320, 486.407, 112.612, 494.378), 488.4000, (110.141, 486.407, 112.134, 494.378), 1068),
    ('E', 'E', 'atom', 'math-italic', 'CMMI8', 'E', 7.9701, (112.560, 486.407, 118.761, 494.378), 488.4000, (112.959, 488.400, 118.936, 493.820), 1069),
    (')', ')', 'atom', 'text-cm', 'CMR8', 'parenright', 7.9701, (119.280, 486.407, 122.572, 494.378), 488.4000, (119.758, 486.407, 121.743, 494.378), 1070),
    ('(', '(', 'atom', 'text-cm', 'CMR10', 'parenleft', 10.9091, (123.120, 479.913, 127.353, 490.822), 482.6398, (124.200, 479.913, 126.731, 490.822), 1072),
    ('E', 'E', 'atom', 'math-italic', 'CMMI10', 'E', 10.9091, (127.320, 479.913, 135.371, 490.822), 482.6398, (127.735, 482.640, 135.652, 490.058), 1073),
    (')', ')', 'atom', 'text-cm', 'CMR10', 'parenright', 10.9091, (135.960, 479.913, 140.193, 490.822), 482.6398, (136.582, 479.913, 139.113, 490.822), 1074),
    ('>', '>', 'atom', 'math-italic', 'CMMI10', 'greater', 10.9091, (143.520, 479.913, 151.997, 490.822), 482.6398, (144.426, 482.203, 151.091, 488.531), 1075),
    ('0', '0', 'atom', 'text-cm', 'CMR10', 'zero', 10.9091, (155.400, 479.913, 160.855, 490.822), 482.6398, (155.826, 482.400, 160.419, 489.905), 1076),
]
_OVERLINE_BAR = dm.RuleNode(id="r0", page=1, rect=(104.148, 494.988, 109.428, 495.348), role="overline")


def test_a_bar_covers_the_glyph_under_it_and_not_a_subscript_further_down():
    # the subscript `3` lies under the bar's width too, 2 pt below the `\beta`'s ink; `\overline{\beta 3}`
    # refused the span and it fell to the flat `chβ3(E)(E)>0`
    tex = st.to_tex(_measured(_OVERLINE_SPAN), [_OVERLINE_BAR])
    assert tex is not None
    assert r"\mathrm{ch}_{3}^{\overline{\beta}(E)}(E)" in tex.replace(" ", "")


def test_an_underline_is_under_its_glyph_and_not_under_a_superscript_further_up():
    # the overline case above, mirrored (drawn, not measured): `\underline{e}` with a 7 pt `2` 6 pt above
    # the `e`'s ink inside the bar's width -- the superscript of the `X` before it
    rows = [("X", "X", "atom", "math-italic", "CMMI10", "X", 9.9626, (100.0, 98.0, 108.0, 108.0), 100.0,
             (100.2, 100.0, 107.8, 106.8), 1),
            ("e", "e", "atom", "math-italic", "CMMI10", "e", 9.9626, (108.5, 98.0, 113.2, 108.0), 100.0,
             (108.7, 99.8, 113.0, 104.4), 2),
            ("2", "2", "atom", "text-cm", "CMR7", "two", 6.9738, (108.6, 108.0, 112.6, 115.0), 110.4,
             (108.8, 110.4, 112.4, 115.2), 3)]
    bar = dm.RuleNode(id="r1", page=1, rect=(108.5, 98.6, 113.2, 99.0), role="underline")
    tex = st.to_tex(_measured(rows), [bar])
    assert tex is not None and r"\underline{e}" in tex.replace(" ", "") and r"\underline{e2}" not in tex.replace(" ", "")


# outside lib:0a4dcef5c4b2 p22, the author's `\underline{q_n}\colon X\to X`, measured: the subscript is INSIDE the bar
_UNDERLINE_SPAN = [
    ('q', 'q', 'atom', 'math-italic', 'CMMI10', 'q', 10.9091, (237.239, 426.392, 242.105, 437.301), 429.1196, (237.676, 427.003, 242.170, 433.941), 752),
    ('n', 'n', 'atom', 'math-italic', 'CMMI8', 'n', 7.9701, (242.159, 425.447, 247.292, 433.418), 427.4399, (242.398, 427.360, 247.037, 430.955), 753),
    (':', ':', 'atom', 'text-cm', 'CMR10', 'colon', 10.9091, (249.000, 426.393, 252.022, 437.302), 429.1200, (249.938, 429.120, 251.095, 433.822), 754),
    ('X', 'X', 'atom', 'math-italic', 'CMMI10', 'X', 10.9091, (255.600, 426.393, 264.633, 437.302), 429.1200, (255.895, 429.120, 264.884, 436.571), 755),
    ('→', '\\rightarrow', 'atom', 'math-symbol', 'CMSY10', 'arrowright', 10.9091, (268.560, 425.847, 279.469, 440.029), 429.1200, (269.160, 429.000, 278.847, 434.695), 756),
    ('X', 'X', 'atom', 'math-italic', 'CMMI10', 'X', 10.9091, (282.480, 426.393, 291.513, 437.302), 429.1200, (282.775, 429.120, 291.764, 436.571), 757),
]


def test_an_underline_keeps_the_subscript_set_inside_it():
    # the stack rule must not cut what TeX set under one bar: the `n` overlaps the `q`'s ink
    bar = dm.RuleNode(id="r2", page=1, rect=(237.228, 425.268, 247.788, 425.748), role="underline")
    tex = st.to_tex(_measured(_UNDERLINE_SPAN), [bar])
    assert tex is not None and tex.replace(" ", "").startswith(r"\underline{q_{n}}:X\rightarrowX")


# outside lib:61eb57d12999 p12, the author's `\rho_{k,\ell}|_{\prod_{v|\ell}{U_{v}}}`, measured
_RESTRICTION_SPAN = [
    ('ρ', '\\rho', 'atom', 'math-italic', 'CMMI10', 'rho', 9.9626, (432.680, 658.390, 437.831, 668.353), 660.3230, (432.979, 658.171, 437.682, 664.726), 402),
    ('k', 'k', 'atom', 'math-italic', 'CMMI7', 'k', 6.9738, (437.829, 657.476, 442.064, 664.450), 658.8290, (438.352, 658.759, 441.783, 663.669), 403),
    (',', ',', 'atom', 'math-italic', 'CMMI7', 'comma', 6.9738, (442.232, 657.476, 444.598, 664.450), 658.8290, (443.013, 657.483, 443.898, 659.631), 404),
    ('ℓ', '\\ell', 'atom', 'math-italic', 'CMMI7', 'lscript', 6.9738, (444.598, 657.476, 447.933, 664.450), 658.8290, (444.758, 658.745, 447.659, 663.739), 405),
    ('|', '\\mid', 'atom', 'math-symbol', 'CMSY10', 'bar', 9.9626, (448.432, 658.390, 451.200, 668.353), 660.3230, (449.618, 657.832, 450.016, 667.795), 406),
    ('∏', '\\prod', 'bigop', 'math-extension', 'CMEX7', 'producttext', 6.9738, (451.199, 659.571, 458.713, 666.545), 663.7550, (451.736, 656.781, 458.166, 663.755), 407),
    ('v', 'v', 'atom', 'math-italic', 'CMMI5', 'v', 4.9813, (458.713, 655.317, 462.310, 660.298), 656.2830, (459.166, 656.228, 461.906, 658.490), 408),
    ('|', '\\mid', 'atom', 'math-symbol', 'CMSY5', 'bar', 4.9813, (462.490, 655.317, 464.773, 660.298), 656.2830, (463.491, 655.038, 463.770, 660.019), 409),
    ('ℓ', '\\ell', 'atom', 'math-italic', 'CMMI5', 'lscript', 4.9813, (464.773, 655.317, 467.748, 660.298), 656.2830, (465.072, 656.213, 467.333, 659.795), 410),
    ('U', 'U', 'atom', 'math-italic', 'CMMI7', 'U', 6.9738, (469.606, 657.171, 475.033, 664.145), 658.5240, (470.248, 658.385, 475.415, 663.287), 411),
    ('v', 'v', 'atom', 'math-italic', 'CMMI5', 'v', 4.9813, (475.033, 656.562, 478.630, 661.543), 657.5280, (475.486, 657.473, 478.226, 659.735), 412),
]


def test_a_big_operator_set_as_a_subscript_is_a_subscript():
    # a CMEX glyph hangs from its top: the 7 pt `\prod`'s reference point is 3.4 pt above the row while its ink is
    # lowered, and it was read `\mid^{\prod}{}_{{}_{v\mid\ell}...}`
    tex = st.to_tex(_measured(_RESTRICTION_SPAN), [])
    assert tex is not None and tex.replace(" ", "") == r"\rho_{k,\ell}\mid_{\prod_{v\mid\ell}U_{v}}"
