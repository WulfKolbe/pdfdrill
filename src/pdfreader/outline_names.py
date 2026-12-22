r"""A NAMELESS GLYPH OF A CM FONT IS NAMED BY ITS OUTLINE.

Word and other converters embed the Computer Modern fonts as Type0 fonts over a CIDFontType2 (TrueType) program with
Identity-H: the code in the content stream is a GLYPH ID of the embedded subset, the program carries no glyph names,
and no ToUnicode says what the glyph is. lib:7ab38efe8335 p4/p7 have 232 such `CMSY10` code 131 glyphs, all minus
signs, and read every one as `(cid:131)`; its code 12 was read as CMSY's slot 12 `\odot` where it draws `\Rightarrow`.
No table can fix this: the glyph id is the subset's own numbering, different in every document.

The outline is the identity. CMSY10's minus is a rectangle, its `\leq` a wedge over a bar; the embedded program draws
the same outlines as the system's own `cmsy10.pfb`, only in TrueType's quadratic curves. So each glyph of the embedded
subset is rasterised onto a 24 x 24 grid over its own bounding box, and compared with every glyph of the reference
font: the pixels that differ, plus how far the box's width, height and aspect ratio stray from the reference's. A
name is given only to a clear winner (score under `_ACCEPT`, the runner-up at least `_MARGIN` further away); anything
else stays nameless, as it was.

Nothing here runs without fontTools and the TeX fonts (`kpsewhich`): the module then answers with no names, and the
reading is what it was before.
"""
from __future__ import annotations

import io
import re
import shutil
import subprocess

_N = 24
_ACCEPT = 0.05
_MARGIN = 0.05
_REF: dict = {}          # reference font file name -> {glyph name: signature} (or None if unavailable)
_DOC: dict = {"key": None, "names": {}}
_CM_BASE = re.compile(r"^(CM(?:SY|MI|EX|R|BX|TI|SL|TT|SS|MIB|BSY)\d*)$")


def _family(basefont: str) -> str | None:
    base = (basefont or "").split("+")[-1]
    m = _CM_BASE.match(base.upper())
    return m.group(1).lower() if m else None


_PFB: dict = {}


def _pfb(family: str) -> str | None:
    if family not in _PFB:
        _PFB[family] = _find_pfb(family)
    return _PFB[family]


def _find_pfb(family: str) -> str | None:
    if not shutil.which("kpsewhich"):
        return None
    for name in (family, re.sub(r"\d+$", "", family) + "10"):
        try:
            p = subprocess.run(["kpsewhich", name + ".pfb"], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:                                      # noqa: BLE001
            p = ""
        if p:
            return p
    return None


def _contours(glyphset, glyph):
    from fontTools.pens.basePen import BasePen

    class _Poly(BasePen):
        def __init__(self, gs):
            super().__init__(gs)
            self.out, self.cur = [], []

        def _moveTo(self, p):
            self.cur = [p]

        def _lineTo(self, p):
            self.cur.append(p)

        def _curveToOne(self, a, b, c):
            x0, y0 = self.cur[-1]
            for i in range(1, 11):
                t = i / 10.0
                u = 1 - t
                self.cur.append((u ** 3 * x0 + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t ** 3 * c[0],
                                 u ** 3 * y0 + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t ** 3 * c[1]))

        def _qCurveToOne(self, a, b):
            x0, y0 = self.cur[-1]
            for i in range(1, 11):
                t = i / 10.0
                u = 1 - t
                self.cur.append((u * u * x0 + 2 * u * t * a[0] + t * t * b[0], u * u * y0 + 2 * u * t * a[1] + t * t * b[1]))

        def _closePath(self):
            if len(self.cur) > 2:
                self.out.append(self.cur)
            self.cur = []

        _endPath = _closePath

    pen = _Poly(glyphset)
    glyph.draw(pen)
    return pen.out


def _box(contours, em: float):
    """(x0, y0, w, h) of an outline in its own units, and (w/em, h/em); None for an empty glyph."""
    pts = [p for c in contours for p in c]
    if not pts:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    x0, y0 = min(xs), min(ys)
    w, h = max(max(xs) - x0, 1e-6), max(max(ys) - y0, 1e-6)
    return (x0, y0, w, h), (w / em, h / em, x0 / em)


def _bitmap(contours, box):
    """The outline's ink on an _N x _N grid over its own box (non-zero winding)."""
    import numpy as np
    x0, y0, w, h = box
    gx = x0 + (np.arange(_N) + 0.5) / _N * w
    gy = y0 + (np.arange(_N) + 0.5) / _N * h
    X, Y = np.meshgrid(gx, gy)
    X, Y = X.ravel()[None, :], Y.ravel()[None, :]
    a = np.concatenate([np.asarray(c, dtype=float) for c in contours])
    b = np.concatenate([np.roll(np.asarray(c, dtype=float), -1, axis=0) for c in contours])
    ax, ay, bx, by = a[:, :1], a[:, 1:], b[:, :1], b[:, 1:]
    cross = (bx - ax) * (Y - ay) - (X - ax) * (by - ay)
    wind = (((ay <= Y) & (by > Y) & (cross > 0)).sum(0) - ((ay > Y) & (by <= Y) & (cross < 0)).sum(0)).reshape(_N, _N)
    return wind != 0


def _signature(contours, em: float):
    """(bitmap, width/em, height/em, left edge/em) of an outline, or None for an empty glyph."""
    bx = _box(contours, em)
    if bx is None:
        return None
    return (_bitmap(contours, bx[0]),) + bx[1]


def _score(s, r) -> float:
    import math
    im, w, h, x = s
    rim, rw, rh, rx = r
    # ...and where the outline stands in its own advance: CMEX's left and right bracket extensions are the same bar,
    # 0.1 em apart (lib:7ab38efe8335 p4)
    return (float((im ^ rim).mean()) + 0.5 * abs(math.log((w / h) / (rw / rh)))
            + 0.25 * abs(math.log(w / rw)) + 0.25 * abs(math.log(h / rh)) + abs(x - rx))


#: A reference glyph whose width or height in em differs by more than e^_SIZE_CUT adds at least 0.25 * _SIZE_CUT
#: to the score: more than _ACCEPT + _MARGIN, so it can neither win nor be the close runner-up. It is never drawn.
_SIZE_CUT = 0.45


class _Ref(dict):
    """{name: (contours, box, (w/em, h/em, x0/em))}, rasterised only when a candidate of the right size asks."""

    def __init__(self):
        super().__init__()
        self.bits: dict = {}

    def sig(self, n):
        if n not in self.bits:
            c, box, wh = self[n]
            self.bits[n] = (_bitmap(c, box),) + wh
        return self.bits[n]


def _reference(family: str):
    path = _pfb(family)
    if path in _REF:
        return _REF[path]
    ref = None
    if path:
        try:
            from fontTools.t1Lib import T1Font
            try:
                from pdfreader import inkboxes
                inkboxes._fast_eexec()
            except Exception:                                  # noqa: BLE001
                pass
            t = T1Font(path)
            t.parse()
            cs = t.font["CharStrings"]
            em = 1.0 / t.font["FontMatrix"][0]
            ref = _Ref()
            for n in cs.keys():
                if n == ".notdef":
                    continue
                c = _contours(cs, cs[n])
                bx = _box(c, em)
                if bx is not None:
                    ref[n] = (c, bx[0], bx[1])
        except Exception:                                      # noqa: BLE001
            ref = None
    _REF[path] = ref
    return ref


def best_name(sig, ref) -> str | None:
    """The reference glyph a signature matches, if one clearly does."""
    import math
    if sig is None or not ref:
        return None
    _, w, h, _x = sig
    near = [n for n, (_c, _b, (rw, rh, _rx)) in ref.items()
            if abs(math.log(w / rw)) <= _SIZE_CUT and abs(math.log(h / rh)) <= _SIZE_CUT]
    ranked = sorted((_score(sig, ref.sig(n)), n) for n in near)
    if not ranked or ranked[0][0] >= _ACCEPT:
        return None
    if len(ranked) > 1 and ranked[1][0] - ranked[0][0] < _MARGIN:
        return None
    return ranked[0][1]


def _fonts_of(reader):
    seen = set()
    for page in reader.pages:
        stack = [page.get("/Resources")]
        while stack:
            res = stack.pop()
            try:
                res = res.get_object() if res is not None else None
            except Exception:                                  # noqa: BLE001
                res = None
            if not res:
                continue
            fonts = res.get("/Font")
            for f in (fonts.get_object().values() if fonts is not None else ()):
                f = f.get_object()
                if id(f) not in seen:
                    seen.add(id(f))
                    yield f
            xo = res.get("/XObject")
            for x in (xo.get_object().values() if xo is not None else ()):
                x = x.get_object()
                if x.get("/Subtype") == "/Form" and id(x) not in seen:
                    seen.add(id(x))
                    stack.append(x.get("/Resources"))


def _fonts(path: str) -> dict:
    """{basefont: (program, reference, memo)} for the nameless TrueType CM fonts of one PDF; {} where none can be read."""
    try:
        import os
        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime)
    except OSError:
        return {}
    if _DOC["key"] == key:
        return _DOC["names"]
    names: dict = {}
    try:
        from pypdf import PdfReader
        for f in _fonts_of(PdfReader(path)):
            if f.get("/Subtype") != "/Type0":
                continue
            base = str(f.get("/BaseFont", "")).lstrip("/")
            fam = _family(base)
            if fam is None:
                continue
            d = f["/DescendantFonts"][0].get_object()
            enc = f.get("/Encoding")
            if d.get("/Subtype") != "/CIDFontType2" or str(enc) != "/Identity-H":
                continue
            cmap = d.get("/CIDToGIDMap")
            if cmap is not None and str(cmap) != "/Identity":
                continue
            fd = d["/FontDescriptor"].get_object()
            if fd.get("/FontFile2") is None:
                continue
            ref = _reference(fam)
            if not ref:
                continue
            from fontTools.ttLib import TTFont
            tt = TTFont(io.BytesIO(fd["/FontFile2"].get_object().get_data()), lazy=True)
            names[base] = (tt, ref, {})
    except Exception:                                          # noqa: BLE001
        names = {}
    _DOC["key"], _DOC["names"] = key, names
    return names


_T1 = {"key": None, "names": frozenset()}


def is_type1(path: str, fontname: str) -> bool:
    """Is `fontname` in `path` a Type 1 font with its program embedded (/FontFile, or /FontFile3 of Type1C)?

    BaKoMa's move of TeX's slots 0-32 to 0xA1-0xC3 belongs to its TRUETYPE fonts. A real Type 1 CMSY10 under
    pdflatex sets `\\cdot` at code 1; one with a code from 128 has re-encoded itself, and that code is not a moved
    slot: glyphdrill3 read such a font's 183 as `\\leq` (BaKoMa 0xB7 = slot 20) where it was `\\cdot`."""
    if not path or not fontname:
        return False
    try:
        import os
        st = os.stat(path)
        key = (path, st.st_size, st.st_mtime)
    except OSError:
        return False
    if _T1["key"] != key:
        names = set()
        try:
            from pypdf import PdfReader
            for f in _fonts_of(PdfReader(path)):
                if f.get("/Subtype") != "/Type1":
                    continue
                fd = f.get("/FontDescriptor")
                fd = fd.get_object() if fd is not None else None
                if fd is None:
                    continue
                ff3 = fd.get("/FontFile3")
                if fd.get("/FontFile") is not None or (
                        ff3 is not None and str(ff3.get_object().get("/Subtype")) == "/Type1C"):
                    names.add(str(f.get("/BaseFont", "")).lstrip("/"))
        except Exception:                                      # noqa: BLE001
            names = set()
        _T1["key"], _T1["names"] = key, frozenset(names)
    return fontname in _T1["names"]


def glyph_name(path: str, fontname: str, gid: int) -> str | None:
    """The CM glyph name of glyph `gid` of `fontname` in `path`, when its outline says it; else None.

    Only the glyphs a page draws are matched, each once per document."""
    fonts = _fonts(path) if path else {}
    hit = fonts.get(fontname) if fonts else None
    if hit is None:
        return None
    tt, ref, memo = hit
    if gid not in memo:
        try:
            order = tt.getGlyphOrder()
            gs = tt.getGlyphSet()
            memo[gid] = best_name(_signature(_contours(gs, gs[order[gid]]), float(tt["head"].unitsPerEm)), ref)
        except Exception:                                      # noqa: BLE001
            memo[gid] = None
    return memo[gid]


def is_cm(fontname: str) -> bool:
    """Is this a Computer Modern font by name (`ABCDEF+CMSY10`)? The cheap gate before any PDF is opened."""
    return _family(fontname) is not None
