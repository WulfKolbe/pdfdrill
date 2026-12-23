r"""Merge the author's source into the PDF reading: a display takes the author's LaTeX (T-0214, first cut).

The PDF reading (lines.json from the PDF alone) keeps every line, box and type. On a page where the compile of the
source prints the same ink as the PDF, each display line of the PDF reading is matched by box to the display
environment latexin set there, and its text becomes the author's display, macros expanded and written in the reading's
own form (`\[ .. \]`, `aligned` for an align). A page whose ink differs (other fonts, another build, a moved page
break; measured on 10 documents: 3 of 10) keeps the PDF reading unchanged: a box from another layout says nothing
about this one.

Kept on a merged line: the PDF's text as `text_pdf`, the source lines as `source_lines`, and `drill.merged`.
"""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from pdfdrill import latex_source

#: the share of each page's ink that must lie within 1 px (at 100 dpi) of the other's (the T-0214 experiment's test)
INK_AGREE = 0.95
_ENV = r"equation|align|gather|multline|eqnarray|displaymath|alignat|flalign"
_BEGIN = re.compile(r"\\begin\{(%s)(\*?)\}|\\\[|\$\$" % _ENV)
_ALIGNED = {"align": "aligned", "flalign": "aligned", "alignat": "alignedat", "eqnarray": "aligned",
            "gather": "gathered", "multline": "gathered"}
_DROP = re.compile(r"\\(label|tag)\{[^{}]*\}|\\(nonumber|notag)\b")


#: kept under its old name: the merge's displays and every other reader share latex_source's
_display_aliases = latex_source.expand_display_aliases


def displays(tex: str) -> list[tuple[int, int, str]]:
    """[(first line, last line, LaTeX of the display in reading form)] over the compiled source (1-based lines)."""
    tex = _display_aliases(tex)
    out, lines, i = [], tex.split("\n"), 0
    offs = [0]
    for l in lines:
        offs.append(offs[-1] + len(l) + 1)

    def line_of(pos: int) -> int:
        lo, hi = 0, len(offs) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if offs[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1

    body_start = tex.find("\\begin{document}")
    for m in _BEGIN.finditer(tex, max(body_start, 0)):
        if m.start() < i or re.search(r"(?<!\\)(?:\\\\)*%[^\n]*$", tex[tex.rfind("\n", 0, m.start()) + 1:m.start()]):
            continue
        if m.group(1):
            env, star = m.group(1), m.group(2)
            end = tex.find("\\end{%s%s}" % (env, star), m.end())
            if end < 0:
                continue
            inner, stop = tex[m.end():end], end + len("\\end{%s%s}" % (env, star))
            if env == "alignat":
                inner = re.sub(r"^\s*\{[^{}]*\}", "", inner)
            if env == "eqnarray":
                inner = re.sub(r"&\s*(=|<|>|\\le|\\ge|\\approx|\\sim)\s*&", r"&\1 ", inner)
            inner = latex_source.COMMENT.sub(r"\1", _DROP.sub("", inner)).strip()
            wrap = _ALIGNED.get(env)
            if wrap and "\\\\" in inner:
                if wrap == "alignedat":
                    wrap = "aligned"
                inner = "\\begin{%s}%s\\end{%s}" % (wrap, inner, wrap)
            elif wrap:
                inner = inner.replace("&", "")
        else:
            close = "\\]" if m.group(0) == "\\[" else "$$"
            end = tex.find(close, m.end())
            if end < 0:
                continue
            inner, stop = tex[m.end():end].strip(), end + len(close)
            inner = latex_source.COMMENT.sub(r"\1", _DROP.sub("", inner)).strip()
        i = stop
        out.append((line_of(m.start()), line_of(stop - 1), inner))
    return out


DPI = 400


def _raster(pdf: str, page: int, work: Path) -> np.ndarray:
    """The page's ink at 400 dpi (Ghostscript, the one rasterizer)."""
    from pdfdrill import pdf_reading
    p = pdf_reading.rasterize(Path(pdf), work, pages=[page], dpi=DPI, fmt="pgm")[0]
    b = p.read_bytes()
    m = re.match(rb"P5\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+\d+\s", b)
    w, h = int(m.group(1)), int(m.group(2))
    return np.frombuffer(b[m.end():m.end() + w * h], np.uint8).reshape(h, w) < 128


def _down(a: np.ndarray) -> np.ndarray:
    h4, w4 = a.shape[0] // 4, a.shape[1] // 4             # 400 dpi -> 100 dpi: a cell is ink if any pixel is
    return a[:h4 * 4, :w4 * 4].reshape(h4, 4, w4, 4).any(axis=(1, 3))


def _ink(pdf: str, page: int, work: Path) -> np.ndarray:
    return _down(_raster(pdf, page, work))


def _grow(a: np.ndarray) -> np.ndarray:
    g = a.copy()
    g[1:] |= a[:-1]; g[:-1] |= a[1:]; g[:, 1:] |= a[:, :-1]; g[:, :-1] |= a[:, 1:]
    return g


def _agree(a: np.ndarray, b: np.ndarray) -> float:
    """The share of each image's ink within 1 px (100 dpi) of the other's, the smaller of the two; 0 on a size
    clash."""
    a, b = _down(a), _down(b)
    if a.shape != b.shape:
        return 0.0
    return float(min((a & _grow(b)).sum() / max(a.sum(), 1), (b & _grow(a)).sum() / max(b.sum(), 1)))


def ink_pages(pdf: str, page: int, compiled: str, cpage: int) -> tuple[float, np.ndarray, np.ndarray]:
    """(agreement, the PDF page's raster, the compile page's raster), both at 400 dpi."""
    with tempfile.TemporaryDirectory() as d:
        a = _raster(pdf, page, Path(d) / "a")
        b = _raster(compiled, cpage, Path(d) / "b")
    return _agree(a, b), a, b


def ink_agrees(pdf: str, page: int, compiled: str, cpage: int) -> float:
    """The share of each page's ink within 1 px (100 dpi) of the other's, the smaller of the two; 0 on a size clash."""
    return ink_pages(pdf, page, compiled, cpage)[0]


# ---------------------------------------------------------------------------------------------------------- crops
#: the environments cut from the author's compile as pictures: a table and a drawing are set by TeX exactly once,
#: and the page TeX set is the picture (the normalised .tex carries the text; the crop carries the look)
CROP_ENVS = re.compile(r"\\begin\{(tabular\*?|tabularx|tabulary|tikzpicture|tikzcd)\}")
CROP_AGREE = 0.95
#: rules (\toprule, \hline) sit this far outside the rows' boxes
CROP_MARGIN = 4.0


_SCALERS = re.compile(r"\\(resizebox\*?|scalebox|rotatebox|adjustbox)\s*(?:\[[^\]]*\])?\s*\{|\\begin\{adjustbox\}")


def _scaled(tex: str, s: int, e: int) -> bool:
    """True when the text [s, e) stands inside a box that is scaled when shipped out (`\\resizebox`, `\\scalebox`,
    `adjustbox`): SyncTeX records the boxes in it at their size before scaling (measured: a row 218 pt wide printed
    173 pt)."""
    for m in _SCALERS.finditer(tex, max(0, s - 2000), s):
        if m.group(0).startswith("\\begin"):
            end = _env_end(tex, "adjustbox", m.end())
            if end >= e:
                return True
            continue
        # the box's last brace argument holds the material: the scope runs to the brace that closes the group
        # opened after the command's arguments; enough to ask whether [s, e) lies before the group closing at depth 0
        depth, i = 0, m.start()
        while i < s:
            depth += (tex[i] == "{") - (tex[i] == "}")
            i += 1
        if depth > 0:
            j, d = s, depth
            while j < len(tex) and d > 0:
                d += (tex[j] == "{") - (tex[j] == "}")
                j += 1
            if j >= e:
                return True
    return False


def environments(tex: str, pattern: re.Pattern = CROP_ENVS) -> list[tuple[int, int, str, bool]]:
    """[(first line, last line, name, scaled)] of every outermost environment `pattern` opens; `scaled` when it
    stands in a scaled box (`_scaled`)."""
    import bisect
    starts = [0] + [i + 1 for i, ch in enumerate(tex) if ch == "\n"]
    out, last = [], -1
    for m in pattern.finditer(tex):
        if m.start() < last:
            continue
        end = _env_end(tex, m.group(1), m.end())
        if end < 0:
            continue
        out.append((bisect.bisect_right(starts, m.start()), bisect.bisect_right(starts, end - 1), m.group(1),
                    _scaled(tex, m.start(), end)))
        last = end
    return out


def _open_edges(a: np.ndarray, box: tuple, inward: float = CROP_MARGIN, most: float = 12.0,
                step: float = 0.25) -> tuple:
    """`box` (pt, top-left origin) with each edge moved to a row or column that holds no ink of the page `a` (400 dpi),
    so a crop cuts no glyph and no rule: first back toward the material, at most `inward` pt (the margin; measured,
    a caption 3.5 pt above a table's top rule was swallowed whole when the edge only moved out), then outward, at
    most `most` pt."""
    q = DPI / 72

    def ink_on(kind, v, lo, hi):
        i, lo, hi = int(v * q), max(0, int(lo * q)), int(hi * q)
        if kind == "row":
            return 0 <= i < a.shape[0] and a[i, lo:hi].any()
        return 0 <= i < a.shape[1] and a[lo:hi, i].any()
    x0, y0, x1, y1 = box
    edges = {"y0": ("row", +1), "y1": ("row", -1), "x0": ("col", +1), "x1": ("col", -1)}
    cur = {"x0": x0, "y0": y0, "x1": x1, "y1": y1}
    for e, (kind, toward) in edges.items():
        span = (cur["x0"], cur["x1"]) if kind == "row" else (cur["y0"], cur["y1"])
        v = cur[e]
        if not ink_on(kind, v, *span):
            continue
        for k in range(1, int(inward / step) + 1):          # back toward the material
            if not ink_on(kind, v + toward * k * step, *span):
                cur[e] = v + toward * k * step
                break
        else:
            for k in range(1, int(most / step) + 1):        # out
                if not ink_on(kind, v - toward * k * step, *span):
                    cur[e] = v - toward * k * step
                    break
    return cur["x0"], cur["y0"], cur["x1"], cur["y1"]


def _crop_pdf(src: str, page: int, box: tuple, out: Path) -> tuple:
    """Cut `box` (pt, top-left origin) out of page `page` of `src` as a one-page vector PDF. The box is SNAPPED to the
    400 dpi grid from the page's lower left, where Ghostscript starts its rows: measured, a crop off the grid moved a
    thin rule by a pixel and agreed 0.935 with the page it was cut from; on the grid, 1.000. Returns the box cut, in
    PDF coordinates (lower-left origin)."""
    import math
    import pypdf
    r = pypdf.PdfReader(src)
    pg = r.pages[page - 1]
    H = float(pg.mediabox.top)
    px = 72 / DPI
    x0, y0, x1, y1 = box
    l, b = math.floor(x0 / px) * px, math.floor((H - y1) / px) * px
    rt, t = math.ceil(x1 / px) * px, math.ceil((H - y0) / px) * px
    rect = pypdf.generic.RectangleObject([l, b, rt, t])
    pg.mediabox = rect
    pg.cropbox = rect
    w = pypdf.PdfWriter()
    w.add_page(pg)
    whole = out.with_name(out.name + ".page.part")
    with open(whole, "wb") as fh:
        w.write(fh)
    # A CROP BOX HIDES THE PAGE, IT DOES NOT DROP IT: the file still carried the whole page's content and its 14
    # fonts (268 KB a table). Ghostscript writes again only what the box shows (4 fonts, 28 KB; 136 pixels of
    # 945,000 differ at 400 dpi, anti-aliasing).
    from pdfdrill import pdf_reading
    tmp = out.with_name(out.name + ".part")
    gs = pdf_reading.gs_binary()
    done = False
    if gs:
        r = subprocess.run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dUseCropBox",
                            "-o", str(tmp), str(whole)], capture_output=True, timeout=120)
        done = r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0
    if done:
        whole.unlink()
        _drop_hidden_images(gs, tmp)
    else:
        whole.replace(tmp)
    tmp.replace(out)
    return l, b, rt, t, H


def _drop_hidden_images(gs: str, pdf: Path) -> None:
    """Ghostscript keeps every IMAGE of the page in a crop, drawn or not: measured, a table's crop carried the page's
    figures (713 KB, one image at 1991 ppi) for a box that shows none of them. Where the crop holds an image, it is
    written again without images, and that copy replaces it only when it prints exactly the same ink at 400 dpi --
    an icon in a table cell stays."""
    import pypdf
    try:
        res = pypdf.PdfReader(str(pdf)).pages[0].get("/Resources") or {}
        xo = res.get("/XObject") or {}
        if not any((xo[k].get_object().get("/Subtype") == "/Image") for k in xo):
            return
    except Exception:                                          # noqa: BLE001 - an unreadable crop is kept as it is
        return
    bare = pdf.with_name(pdf.name + ".noimg")
    r = subprocess.run([gs, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pdfwrite", "-dFILTERIMAGE",
                        "-o", str(bare), str(pdf)], capture_output=True, timeout=120)
    try:
        if r.returncode == 0 and bare.exists() and bare.stat().st_size < pdf.stat().st_size:
            with tempfile.TemporaryDirectory() as d:
                a = _raster(str(pdf), 1, Path(d) / "a")
                b = _raster(str(bare), 1, Path(d) / "b")
            if a.shape == b.shape and not (a != b).any():
                bare.replace(pdf)
    finally:
        if bare.exists():
            bare.unlink()


def _image_ratio(line: str, base: str) -> float | None:
    """Height over width of the image `\\includegraphics` names on `line`, read from the file (PNG, JPEG, PDF); None
    when the file or its size cannot be read."""
    m = re.search(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}", line)
    if not m:
        return None
    name = m.group(1).strip()
    for cand in (name, name + ".pdf", name + ".png", name + ".jpg", name + ".jpeg", name + ".PNG", name + ".JPG"):
        f = os.path.join(base, cand)
        if not os.path.isfile(f):
            continue
        try:
            with open(f, "rb") as fh:
                head = fh.read(64 * 1024)
            if head.startswith(b"\x89PNG"):
                import struct
                w, h = struct.unpack(">II", head[16:24])
                return h / w
            if head.startswith(b"\xff\xd8"):
                import struct
                i = 2
                while i + 9 < len(head):
                    if head[i] != 0xFF:
                        return None
                    kind, size = head[i + 1], struct.unpack(">H", head[i + 2:i + 4])[0]
                    if kind in (0xC0, 0xC1, 0xC2):
                        h, w = struct.unpack(">HH", head[i + 5:i + 9])
                        return h / w
                    i += 2 + size
                return None
            if head.startswith(b"%PDF"):
                import pypdf
                pg = pypdf.PdfReader(f).pages[0]
                bx = pg.cropbox
                w, h = float(bx.width), float(bx.height)
                if int(pg.get("/Rotate") or 0) % 180:
                    w, h = h, w
                return h / w
        except Exception:  # noqa: BLE001
            return None
        return None
    return None


_ROTATED = re.compile(r"angle\s*=|\\rotatebox|\\begin\{(?:sideways|rotate)")


def crop_page(page: dict, src_page: dict, compiled_pdf: str, cp: int, pdf_raster: np.ndarray,
              compile_raster: np.ndarray, out_dir: Path, tex: str) -> list[dict]:
    """Every table and drawing the author's compile set on page `cp`, cut from it as a vector PDF into `out_dir`, and
    kept only where its rectangle of the PDF agrees by ink (>= CROP_AGREE). Each kept crop is listed on the page
    (`crops`) and named on the table line it covers (`crop`). Returns the page's crop records, the refused ones
    with their ink and no file."""
    import pypdf
    tall = 0.6 * src_page.get("page_height", 2750)
    mb = pypdf.PdfReader(compiled_pdf).pages[cp - 1].mediabox
    sc = src_page["page_width"] / float(mb.width)          # lines.json px per pt
    rsc = page.get("page_width", src_page["page_width"]) / float(mb.width)
    q = DPI / 72
    out = []
    envs = environments(tex)
    # A FIGURE'S IMAGE: `\includegraphics` is a command, not an environment; its source line's box is the image as
    # printed. One outside a table or drawing already cut is cut too, and named on the picture line it covers.
    on_page = {l.get("source_line", 0) for l in src_page["lines"]}
    src_lines = tex.split("\n")
    turned = []
    for n in sorted(on_page):
        if not (0 < n <= len(src_lines) and "\\includegraphics" in src_lines[n - 1]) or \
                any(a < n <= b for a, b, _, _ in envs):
            continue
        if _ROTATED.search(src_lines[n - 1]):
            # SyncTeX's box of a rotated image is the unrotated one: measured, three plots set with angle=90 had boxes
            # overlapping each other and above the page, and two crops each held halves of two plots
            turned.append({"env": "graphic", "source_line": n, "why": "a rotated image: SyncTeX's box is the "
                           "unrotated one"})
            continue
        envs.append((n - 1, n, "graphic", False))
    out += turned
    for a, b, name, scaled in envs:
        bx = [_box(l) for l in src_page["lines"] if a < l.get("source_line", 0) <= b]
        bx = [x for x in bx if x[3] - x[1] <= tall]
        if not bx:
            continue
        box = (min(x[0] for x in bx) / sc, min(x[1] for x in bx) / sc, max(x[2] for x in bx) / sc,
               max(x[3] for x in bx) / sc)
        if scaled:
            # SyncTeX's boxes are the unscaled ones: the reader's table, measured on the PDF's ink, is where it prints
            near = [_box(tl) for tl in page["lines"] if tl.get("type") == "table"]
            def inside(u0, v0, u1, v1):                     # the share of the table's area in the box
                w = max(0.0, min(box[2], u1) - max(box[0], u0)) * max(0.0, min(box[3], v1) - max(box[1], v0))
                return w / max(1e-9, (u1 - u0) * (v1 - v0))
            near = [(u0 / rsc, v0 / rsc, u1 / rsc, v1 / rsc) for u0, v0, u1, v1 in near]
            near = [n for n in near if inside(*n) >= 0.5]
            if len(near) != 1:
                out.append({"env": name, "source_line": a, "why": "set in a scaled box, and the reader found "
                            + ("no table" if not near else "several tables") + " there"})
                continue
            # A SCALED BOX KEEPS ITS PROPORTIONS: the reader gives where it starts and how wide it prints; its height
            # is SyncTeX's (unscaled) height at that scale. Measured: the reader's region held the upper half of a
            # table, and that half agreed by ink with the same half of the PDF -- an ink check cannot see a cut.
            u0, v0, u1, _ = near[0]
            k = (u1 - u0) / max(1e-9, box[2] - box[0])
            if not 0.2 <= k <= 1.05:
                out.append({"env": name, "source_line": a, "why": f"set in a scaled box; the reader's table is "
                            f"{k:.2f} of its width"})
                continue
            box = (u0, v0, u1, v0 + k * (box[3] - box[1]))
        if name == "graphic":
            # SYNCTEX'S BOX OF AN IMAGE CAN BE A SLIVER of it (measured: 19 pt of a 326 pt plot), and the sliver agrees
            # by ink with the same sliver of the PDF. The image's own proportions say how tall the box must be.
            ratio = _image_ratio(src_lines[b - 1], os.path.dirname(compiled_pdf))
            want = None if ratio is None else (box[2] - box[0]) * ratio
            if want is None or abs((box[3] - box[1]) - want) > 0.05 * want + 2:
                out.append({"env": name, "source_line": b, "why": "the image's own size is not known" if want is None
                            else f"SyncTeX's box is {box[3] - box[1]:.0f} pt tall, the image prints {want:.0f} pt"})
                continue
        how = "the reader's table (SyncTeX's box is unscaled)" if scaled else "SyncTeX"
        box = (box[0] - CROP_MARGIN, box[1] - CROP_MARGIN, box[2] + CROP_MARGIN, box[3] + CROP_MARGIN)
        box = _open_edges(compile_raster, box)
        f = out_dir / f"p{page['page']}-{name.rstrip('*')}-l{a}.pdf"
        out_dir.mkdir(parents=True, exist_ok=True)
        l, bo, rt, t, H = _crop_pdf(compiled_pdf, cp, box, f)
        with tempfile.TemporaryDirectory() as d:
            mine = _raster(str(f), 1, Path(d))
        r0, r1, c0, c1 = round((H - t) * q), round((H - bo) * q), round(l * q), round(rt * q)
        theirs = pdf_raster[max(0, r0):r1, max(0, c0):c1]
        h, w = min(mine.shape[0], theirs.shape[0]), min(mine.shape[1], theirs.shape[1])
        ink = _agree(mine[:h, :w], theirs[:h, :w]) if abs(mine.shape[0] - theirs.shape[0]) <= 2 and \
            abs(mine.shape[1] - theirs.shape[1]) <= 2 else 0.0
        region = {"top_left_x": round(l * rsc), "top_left_y": round((H - t) * rsc),
                  "width": round((rt - l) * rsc), "height": round((t - bo) * rsc)}
        rec = {"env": name, "source_line": a, "region": region, "ink": round(ink, 3), "box": how}
        if ink < CROP_AGREE:
            f.unlink()
            rec["why"] = "the PDF's ink here is not the compile's"
            rec.pop("file", None)
            out.append(rec)
            continue
        rec["file"] = f"{out_dir.name}/{f.name}"
        out.append(rec)
        x0, y0, x1, y1 = l * rsc, (H - t) * rsc, rt * rsc, (H - bo) * rsc
        for tl in page["lines"]:
            if tl.get("type") not in (("table",) if name != "graphic" else _PICTURE):
                continue
            u0, v0, u1, v1 = _box(tl)
            ov = max(0, min(x1, u1) - max(x0, u0)) * max(0, min(y1, v1) - max(y0, v0))
            if ov > 0.5 * max(1, (u1 - u0) * (v1 - v0)):
                tl["crop"] = rec["file"]
    return out


# the author's macros and the link a formula is wrapped in are `latex_source`'s now: injectlatex and the source
# model read them the same way (one display in lib:7d150bd2f751 p84 scored 0.272 with its links, 0.6 without)
_DEFINERS = latex_source._DEFINERS
_unalias = latex_source._unalias
author_macros = latex_source.author_macros


def _box(l: dict) -> tuple[float, float, float, float]:
    r = l.get("region") or {}
    return (r.get("top_left_x", 0), r.get("top_left_y", 0),
            r.get("top_left_x", 0) + r.get("width", 0), r.get("top_left_y", 0) + r.get("height", 0))


def _only_display(src_lines: list, n: int, a: int, b: int) -> bool:
    """Whether source line `n` of the display on lines `a`..`b` holds the display and nothing else: a line after its
    opening, and on its closing line no prose after the closing (a comma or full stop of the display's own kept)."""
    if not 1 <= n <= len(src_lines):
        return False
    t = latex_source.COMMENT.sub(r"\1", src_lines[n - 1]).strip()
    # the opening line is never the display's alone: TeX ends the paragraph above there, so that paragraph's lines carry
    # its number (a display all on one line, `\[ .. \]`, gives a prose line no box at all)
    if n == a:
        return False
    if n == b and not _CLOSES_DISPLAY.search(t):
        return False
    return True


def merge_page(page: dict, src_page: dict, tex: str, macros: dict) -> int:
    """Give each display line of `page` (the PDF reading) the author's display it overlaps on `src_page` (latexin's
    reading of the same page). Returns the number of PDF lines merged. Changes `page` in place."""
    envs = displays(tex)
    # A DISPLAY'S BOX IS ITS INSIDE AND ITS CLOSING LINE: the opening line (`\[`, `\begin{equation}`) is where
    # TeX ends the paragraph above, so that paragraph's lines carry the opening line's number, and its box covered the
    # text above every display. The closing line is where TeX sets the display (measured: the `\]` line's box is the
    # display, 576-635 px against the PDF line's 576-636). A display all on one line keeps that line.
    by_env: dict[int, list] = {}
    inner: dict[int, list] = {}
    pure: dict[int, list] = {}
    src_lines = tex.split("\n")
    for sl in src_page["lines"]:
        n = sl.get("source_line")
        for k, (a, b, _) in enumerate(envs):
            if a <= n <= b:
                by_env.setdefault(k, []).append(_box(sl))
                if a < n <= b:
                    inner.setdefault(k, []).append(_box(sl))
                if _only_display(src_lines, n, a, b):
                    pure.setdefault(k, []).append(_box(sl))
                break
    by_env.update(inner)
    # NO ONE SOURCE LINE IS A QUARTER PAGE TALL: the line where TeX ships a page out also carries the page's header and
    # footer boxes, so its box spans the page (measured twice: 119-2604 px, 348-2500 px), and every display row on the
    # page fell inside it. Each line of a long display has its own box, so leaving such a box out keeps the display.
    tall = 0.25 * src_page.get("page_height", 2750)
    by_env = {k: [b for b in bs if b[3] - b[1] <= tall] for k, bs in by_env.items()}
    by_env = {k: bs for k, bs in by_env.items() if bs}
    boxes = {k: (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))
             for k, bs in by_env.items()}
    # the box a line the reader typed as prose is measured against: built only from source lines that hold the display
    # and nothing else. A display written on the line of its paragraph (`... the space spanned by \[ f(g)=\varphi g(v).
    # \] ...`) has that paragraph's box, and prose lines inside it were taken for the display and folded away.
    # and no box that lies on a source line outside every display: TeX ships a page out while it reads the closing line
    # of a display set on the next page, and that line's box here is the footnotes and the footer (2397-2604 px, over
    # the footnote's own line); a footnote line was taken for the display and the two below it were folded away
    # (a box a quarter page tall is the line TeX shipped the page out on, over every display, and says nothing)
    outside = [bx for sl in src_page["lines"]
               if not any(a <= (sl.get("source_line") or 0) <= b for a, b, _ in envs)
               for bx in [_box(sl)] if bx[3] - bx[1] <= tall]
    # the outside line must lie within the box (most of ITS height): a taller outside box over a display (an
    # `\end{lemma}` line's, 194-645 px over a display at 339-382) is that line's paragraph, not the display's box
    def _on_outside(bx):
        return any(min(bx[3], o[3]) - max(bx[1], o[1]) > 0.5 * max(o[3] - o[1], 1)
                   and min(bx[2], o[2]) - max(bx[0], o[0]) > 0 for o in outside)
    pure = {k: [b for b in bs if b[3] - b[1] <= tall and not _on_outside(b)] for k, bs in pure.items()}
    prose_boxes = {k: (min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs))
                   for k, bs in pure.items() if bs}
    # and only a box about as tall as the display's rows: SyncTeX gives a display's closing line (`$$`) a box of
    # paragraph material too (645 px on a page whose prose lines are 44, the display itself on the next page), and the
    # prose lines inside it were folded away. A row may stand twice a prose line's height (fractions, sums), and a
    # display of one or two rows is allowed three.
    hs = sorted(_box(l)[3] - _box(l)[1] for l in page["lines"] if l.get("type") == "text")
    h_line = hs[len(hs) // 2] if hs else 40.0
    for k in list(prose_boxes):
        rows = envs[k][2].count("\\\\") + 1
        if prose_boxes[k][3] - prose_boxes[k][1] > 2 * h_line * max(3, rows + 1):
            del prose_boxes[k]
    merged, done, drop, first = 0, set(), [], {}
    for i, l in enumerate(page["lines"]):
        prose = l.get("type") == "text"
        if l.get("type") not in ("math", "equation") and not prose:
            continue
        x0, y0, x1, y1 = _box(l)
        best, cover = None, 0.0
        for k, (a0, b0, a1, b1) in boxes.items():
            v = min(y1, b1) - max(y0, b0)
            h = min(x1, a1) - max(x0, a0)
            # overlap against the SMALLER height: a display box inside a tall PDF line (a fraction, a sum) is covered
            c = v / max(min(y1 - y0, b1 - b0), 1)
            if v > 0 and h > 0 and c > cover:
                best, cover = k, c
        if best is None or cover < 0.5:
            continue
        # A DISPLAY THE READER TYPED AS PROSE: the author's source says where a display is, the reader's type does not.
        # pdfreader writes a display it flattened as one `text` line (`Fq=14∑i,j∣Qij∣2qˆλi+2λj˙, (2.4)`), and 79 of the
        # 85 displays the glyph reader's reading merged and pdfreader's did not were such lines (218 outside pages). A
        # prose line takes the display only where it lies on the display's own box, built from source lines that hold
        # nothing but the display, so a line of text beside or above a display is never written over.
        if prose:
            if best not in prose_boxes:
                continue
            a0, b0, a1, b1 = prose_boxes[best]
            v = min(y1, b1) - max(y0, b0)
            h = min(x1, a1) - max(x0, a0)
            # the reader's box of a flattened display is looser than TeX's (761-880 px against 773-882; 1834-1992
            # against 1845-1928, the equation number set below): most of the smaller height, half the line's width
            if v < 0.8 * min(y1 - y0, b1 - b0) or h < 0.5 * (x1 - x0):
                continue
        if best in done:
            # another row of a display already written whole -- dropped only if it lies wholly inside that display's
            # box, so a wrong match can never delete a line
            a0, b0, a1, b1 = boxes[best]
            if y0 >= b0 - 4 and y1 <= b1 + 4:
                drop.append(i)
                # kept for audit on the display it was folded into: the PDF reader may have read one display as
                # several lines (tall limits, an aligned block), or the match may be wrong; either way it is visible
                page["lines"][first[best]].setdefault("folded_rows", []).append(
                    {"text_pdf": l.get("text"), "region": l.get("region")})
            continue
        a, b, inner = envs[best]
        l["text_pdf"] = l.get("text")
        body = _HYPERREF.sub("", latex_source.expand_math(inner, macros))   # a link is no maths
        # the equation's number is the page's, not the source's (a \label there, stripped): the PDF reading wrote it
        tag = re.search(r"\\tag\{[^{}]*\}", l.get("text") or "")
        l["text"] = "\\[\n" + body + (tag.group(0) if tag else "") + "\n\\]"
        l["source_lines"] = [a, b]
        l.setdefault("drill", {})["merged"] = "latexin display"
        done.add(best)
        first[best] = i
        merged += 1
    for i in reversed(drop):
        page["lines"][i]["type"] = "merged_away"
    page["lines"] = [l for l in page["lines"] if l.get("type") != "merged_away"]
    return merged


_COMMENT = latex_source.COMMENT
_INLINE_SRC = re.compile(r"(?<![\\$])\$(?!\$)((?:\\.|[^$\\])+?)(?<!\\)\$|\\\((.+?)\\\)", re.S)
_INLINE_PDF = re.compile(r"(?<!\\)\$((?:\\.|[^$\\])+?)(?<!\\)\$")
_PAREN_PDF = re.compile(r"\\\((.+?)\\\)")


def _dollars(text: str) -> str:
    """A reading in MathPix's delimiters (pdfreader's, MathPix's own) sets inline maths as `\\(..\\)`; the merge reads
    `$..$`. A line that holds no `$` is read with its `\\(..\\)` as `$..$`; a merged line is written so, the reader's
    text kept in `text_pdf`. Measured: every inline formula of a pdfreader reading was invisible to the merge."""
    if not text or "$" in text or "\\(" not in text:
        return text
    return _PAREN_PDF.sub(lambda m: "$" + m.group(1).strip() + "$", text)


_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|\S")
#: tokens that change how maths looks, not what it says; dropped from the matching key
_NEUTRAL = {"{", "}", "\\left", "\\right", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\bigl", "\\bigr", "\\Bigl",
            "\\Bigr", "\\biggl", "\\biggr", "\\Biggl", "\\Biggr", "\\limits", "\\nolimits", "\\displaystyle",
            "\\textstyle", "\\scriptstyle", "\\mathit", "\\mathrm", "\\mathnormal", "\\,", "\\;", "\\:", "\\!", "\\ ", "\\quad", "\\qquad", "~",
            # an operator's name reads as its letters whatever wraps it: the page's `\mathrm{vol}` is the author's
            # `\operatorname{vol}`, `\mathop{\mathrm{ch}}`, `\text{im}` (27 of the census's edge refusals)
            "\\operatorname", "\\mathop", "\\text", "\\textup", "\\textrm"}
_SAME = {"\\mid": "|", "\\rightarrow": "\\to", "\\leq": "\\le", "\\geq": "\\ge", "\\neq": "\\ne", "\\lbrace": "\\{",
         "\\rbrace": "\\}", "\\vert": "|", "\\lvert": "|", "\\rvert": "|", "\\Vert": "\\|", "\\lVert": "\\|",
         "\\rVert": "\\|", "\\dfrac": "\\frac", "\\tfrac": "\\frac", "\\varepsilon": "\\varepsilon",
         "\\leftarrow": "\\gets", "\\colon": ":", "\\varleq": "\\le", "\\vargeq": "\\ge", "*": "\\ast", "\\bm": "\\boldsymbol", "\\cdots": "\\dots", "\\ldots": "\\dots", "\\dotsc": "\\dots",
         # the reader sets a bold or typewriter letter beside a formula as prose: `\textbf{x} $\in \mathbb{R}^n$`
         "\\textbf": "\\mathbf", "\\texttt": "\\mathtt", "\\textsf": "\\mathsf", "#": "\\#"}
#: a source line that opens a display: SyncTeX names the paragraph's lines above it by this line
_CLOSES_DISPLAY = re.compile(r"(\\\]|\$\$|\\end\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign|alignat)\*?\})\s*[.,;]?\s*$")
_OPENS_DISPLAY = re.compile(r"\s*(\\\[|\$\$|\\begin\{(?:equation|align|gather|multline|eqnarray|displaymath|flalign)\*?\})")
_BREAKS_PARAGRAPH = re.compile(r"\s*\\(item\b|begin\{|end\{)")


def _ends_a_paragraph(line: str) -> bool:
    """The source line SyncTeX names a paragraph's lines by: a blank line, a display's opener, `\\item`, `\\begin{..}`,
    `\\end{..}`, or a line whose `}` closes a group opened on a line above (an argument TeX sets when it closes)."""
    if not line.replace("}", "").strip() or _OPENS_DISPLAY.match(line) or _BREAKS_PARAGRAPH.match(line):
        return True
    depth = 0
    for t in _TOKEN.findall(_COMMENT.sub("", line)):
        depth += (t == "{") - (t == "}")
        if depth < 0:
            return True
    return False


#: an inline formula takes the author's only when this much of it matches
INLINE_AGREE = 0.8


#: lines whose inline formulas stand in prose. An abstract, a footnote and a figure's caption line (`figure_label`)
#: are prose too: 54 of the census's formulas were refused only by their line's type. Not here: a table cell (the
#: grid merge's), a maths line (the display merge's), a qed box, a heading the reader set as `$2.$`, a drawing's text.
_PROSE = ("text", "section_header", "caption", "list_item", "abstract", "footnote", "figure_label")
_HYPERREF = latex_source.HYPERREF


def _group(ts: list, i: int) -> int:
    """The end of the argument starting at ts[i]: one token, a braced group, or a command with the braced groups
    it takes (`x^\\mathrm{f}_{i}`: the author's `{\\rm f}` comes out of the macros as `\\mathrm{f}`, unbraced)."""
    if i < len(ts) and ts[i].startswith("\\") and ts[i][1:].isalpha():
        j = i + 1
        while j < len(ts) and ts[j] == "{":
            j = _group(ts, j)
        return j
    if i >= len(ts) or ts[i] != "{":
        return i + 1
    depth = 0
    for j in range(i, len(ts)):
        depth += ts[j] == "{"
        depth -= ts[j] == "}"
        if depth == 0:
            return j + 1
    return len(ts)


def _scripts_in_order(ts: list) -> list:
    """`x^{t}_{i}` and `x_{i}^{t}` are one formula: the subscript is put first (the reader writes `_` first, authors
    write either)."""
    out, i = [], 0
    while i < len(ts):
        if ts[i] == "^":
            a = _group(ts, i + 1)
            if a < len(ts) and ts[a] == "_":
                b = _group(ts, a + 1)
                out += ts[a:b] + ts[i:a]
                i = b
                continue
        out.append(ts[i])
        i += 1
    return out


def _primes(ts: list) -> list:
    """`f''` is `f^{\\prime\\prime}`: the source writes the quote, the reader the superscript (in an ink-agreeing
    merge census, 122 refusals in 8 of 25 documents)."""
    out, i = [], 0
    while i < len(ts):
        if ts[i] == "'":
            j = i
            while j < len(ts) and ts[j] == "'":
                j += 1
            out += ["^", "{"] + ["\\prime"] * (j - i) + ["}"]
            i = j
            continue
        out.append(ts[i])
        i += 1
    return out


#: the operator names TeX prints in upright letters (`\log` is "log" on the page): a reader that sets the word as
#: prose between two pieces of maths (`$x\geq$ log${}_{1/p}n$` for the author's `$x \ge \log_{1/p} n$`) reads the
#: letters, so the command keys as its letters on both sides
_OPERATOR_NAMES = frozenset(
    "arccos arcsin arctan arg cos cosh cot coth csc deg det dim exp gcd hom inf ker lg lim liminf limsup ln log max "
    "min sec sin sinh sup tan tanh Pr".split())


def _key(m: str) -> list[str]:
    out = []
    for t in _scripts_in_order(_primes(_TOKEN.findall(m))):
        t = _SAME.get(t, t)
        if t[:1] == "\\" and t[1:] in _OPERATOR_NAMES:
            out.extend(t[1:])
            continue
        if t not in _NEUTRAL:
            out.append(t)
    while out and out[-1] in (",", ".", ";"):
        out.pop()
    return out


def reads_like(page: dict, cpages: dict):
    """The compile page whose words are the reading page's, when one clearly is: the most words of five letters or
    more in common (half of the page's at least, and twice the next page's), else None. Words, not ink: no raster
    of every compile page for a hint."""
    def words(p):
        return set(re.findall(r"[A-Za-z]{5,}", " ".join(l.get("text") or "" for l in p.get("lines", []))))
    mine = words(page)
    if len(mine) < 10:
        return None
    score = sorted(((len(mine & words(q)), n) for n, q in cpages.items()), reverse=True)
    if not score or score[0][0] < 0.5 * len(mine) or len(score) > 1 and score[0][0] < 2 * score[1][0]:
        return None
    return score[0][1]


def inline_formulas(tex: str) -> list[tuple[int, int, str]]:
    """[(first line, last line, inner LaTeX)] of every `$...$` and `\\(...\\)` in the source, comments left out."""
    body = "\n".join(_COMMENT.sub(lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), ln) for ln in tex.split("\n"))
    starts = [0]
    for i, ch in enumerate(body):
        if ch == "\n":
            starts.append(i + 1)
    import bisect
    out = []
    for m in _INLINE_SRC.finditer(body):
        inner = m.group(1) if m.group(1) is not None else m.group(2)
        out.append((bisect.bisect_right(starts, m.start()), bisect.bisect_right(starts, m.end() - 1), inner))
    return out


def _source_spans(tex: str) -> tuple[str, list[tuple[int, int]]]:
    """The source with its comments blanked, and the (start, end) of each formula `inline_formulas` lists, in its
    order: the author's prose between two formulas is read from here."""
    body = "\n".join(_COMMENT.sub(lambda m: m.group(1) + " " * (len(m.group(0)) - len(m.group(1))), ln) for ln in tex.split("\n"))
    return body, [(m.start(), m.end()) for m in _INLINE_SRC.finditer(body)]


#: the author's prose a split writes back: words, spaces and plain punctuation only, never a command or a brace
_PLAIN = re.compile(r"[^\\{}$%~&#^_]{0,40}")


def _split(text: str, pos: int, m, idxs: list, keyed: dict, body: str, spans: list):
    """ONE PDF FORMULA THAT IS SEVERAL OF THE AUTHOR'S: `$\\mathbb{P}, \\mathbb{E},$` is the author's `$\\mathbb P$,
    $\\mathbb E$`, `$\\text{level}\\text{-}d$` the author's `level-$d$` (73 census refusals). Up to four consecutive
    formulas of the boxed source lines with the author's plain prose between them, and the author's prose beside them
    for the PDF's tokens at either edge, read as the PDF's formula: no token of the author's the PDF lacks, at most two
    misread, the best one alone. (prose kept before it, the text written, the position after it), or None."""
    import difflib
    k = _key(m.group(1))
    if len(k) < 2:
        return None
    have = set(idxs)
    found = []
    for f in idxs:
        for g in range(f, f + 4):
            if g not in have or not keyed[g][1] or g >= len(spans):
                break
            J, parts, ok = [], [], True
            for x in range(f, g + 1):
                if x > f:
                    prose = body[spans[x - 1][1]:spans[x][0]]
                    if "\n\n" in prose or not _PLAIN.fullmatch(prose):
                        ok = False
                        break
                    J += [_SAME.get(t, t) for t in _TOKEN.findall(prose) if t not in _NEUTRAL]   # its comma too
                    parts.append(re.sub(r"\s+", " ", prose))   # a line break of the source is a space here
                J += keyed[x][1]
                parts.append("$" + re.sub(r"\s*\n\s*", " ", re.sub(r"[,.;\s]+$", "", keyed[x][0])) + "$")
            if not ok:
                break
            ops = difflib.SequenceMatcher(None, k, J, autojunk=False).get_opcodes()
            if any(t == "insert" for t, *_ in ops) or sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops
                                                          if t == "replace") > 2 or _swaps_a_letter(ops, k, J):
                continue
            pre = post = ""
            edge = 0
            for t, i1, i2, j1, j2 in ops:
                if t != "delete":
                    continue
                if i1 == 0:                              # the PDF's first tokens: the author's prose before
                    side = body[max(0, spans[f][0] - 60):spans[f][0]]
                    cut = _edge_in_prose(side, k[i1:i2], True)
                    if cut is None or not _PLAIN.fullmatch(side[cut:]):
                        ok = False
                        break
                    pre = re.sub(r"\s+", " ", side[cut:])
                elif i2 == len(k):                       # its last: the author's prose after
                    side = body[spans[g][1]:spans[g][1] + 60]
                    cut = _edge_in_prose(side, k[i1:i2], False)
                    if cut is None or not _PLAIN.fullmatch(side[:cut]):
                        ok = False
                        break
                    post = re.sub(r"\s+", " ", side[:cut])
                else:
                    ok = False                           # a token inside that the author lacks: another formula
                    break
                edge += i2 - i1
            if not ok or (g == f and not pre and not post):
                continue                                 # one formula and nothing beside it: the single rule's case
            same = sum(i2 - i1 for t, i1, i2, *_ in ops if t == "equal")
            score = 2.0 * (same + edge) / (len(k) + len(J) + edge)
            if score >= INLINE_AGREE:
                found.append((score, pre + "".join(parts) + post))
    found.sort(key=lambda t: -t[0])
    if not found or len(found) > 1 and found[1][0] == found[0][0] and found[1][1] != found[0][1]:
        return None
    tail = re.search(r"[,.;]\s*$", m.group(1))
    written = found[0][1] + (tail.group(0).strip() if tail and not found[0][1].endswith(tail.group(0).strip()) else "")
    return text[pos:m.start()], written, m.end()


def merge_inline(page: dict, src_page: dict, tex: str, macros: dict, formulas=None,
                 window: set | None = None) -> int:
    """Give each inline formula of a text line of `page` the author's formula it reads as, among the inline formulas
    of the source lines set in that line's box on `src_page`. A formula is replaced only when one source formula
    matches its key (tokens, spacing and sizing left out) at INLINE_AGREE or better, and better than any other; the
    PDF's trailing comma or full stop stays outside. Returns the number of formulas replaced."""
    import difflib
    formulas = inline_formulas(tex) if formulas is None else formulas
    tall = 0.25 * src_page.get("page_height", 2750)
    sboxes = [(sl.get("source_line"), _box(sl)) for sl in src_page["lines"]]
    # a tall box is a float or a whole paragraph the author wrote on one source line (30 formulas on one outside page
    # had no other): it is taken only for a line no short box covers
    high = [(n, b) for n, b in sboxes if b[3] - b[1] > tall]
    sboxes = [(n, b) for n, b in sboxes if b[3] - b[1] <= tall]
    done, keyed, line_cands = 0, {}, {}
    texlines = tex.split("\n")
    sbody, spans = _source_spans(tex) if window is None else ("", [])   # not `body`: the loop names a formula so
    for l in page["lines"]:
        if l.get("type") not in _PROSE or "$" not in _dollars(l.get("text") or ""):
            continue
        x0, y0, x1, y1 = _box(l)
        lines = set(window or ())
        for boxes in ([] if window is not None else (sboxes, high)):
            for n, (a0, b0, a1, b1) in boxes:
                v = min(y1, b1) - max(y0, b0)
                if v > 0 and min(x1, a1) > max(x0, a0) and v / max(min(y1 - y0, b1 - b0), 1) >= 0.5:
                    lines.add(n)
            if lines:
                break
        # TeX breaks a paragraph into lines at its `\\par`, and SyncTeX names the lines so made by the line of the blank
        # that ended it: a paragraph the author wrote on one long source line has its formulas there, one line up. An
        # argument TeX sets when it closes (`\\caption{..}`, `\\footnote{..}` over lines) is named by the line of its `}`,
        # and the lines a display, an environment or the next `\\item` breaks off a paragraph by the line that does it
        for n in list(lines if window is None else ()):
            if isinstance(n, int) and 1 <= n <= len(texlines) and _ends_a_paragraph(texlines[n - 1]):
                k = n - 1
                while k >= 1 and texlines[k - 1].strip() and n - k <= 40:
                    lines.add(k)
                    k -= 1
        # keyed AFTER the author's macros are expanded: the PDF shows `\|y\|`, the source says `\norm{y}`
        cands, idxs = [], []
        line_cands[id(l)] = cands
        for f, (a, b, inner) in enumerate(formulas):
            if any(a <= n <= b for n in lines):
                idxs.append(f)
                if f not in keyed:
                    # a link the author wraps round a symbol (`\hyperref[eqn-small-const]{\lambda}`) is not maths
                    body = _HYPERREF.sub("", latex_source.expand_math(inner.strip(), macros))
                    # a fragment cut at a `$` inside the author's `\text{..}` is no formula: its braces stay open
                    keyed[f] = (body, _key(body) if _closed(body) else [])
                cands.append(keyed[f])
        if not cands:
            continue
        hits, text, out, pos = 0, _dollars(l["text"]), [], 0
        ms = list(_INLINE_PDF.finditer(text))
        i = 0
        while i < len(ms):
            # ONE FORMULA THE READER BROKE UP: `$\mathbf{F}[C_i] \circ$ \textbf{ID} $\to \mathbf{F}[C$]`, `Re $z \ge 0$`
            # are the author's one formula (125 census refusals). A piece the author's formulas do not take alone is
            # read with up to three pieces after it and the prose between them, under the same rules: a prose word
            # the author's formula lacks is a token the PDF read and the source lacks, and refuses the run.
            for j in range(i, min(i + 4, len(ms)) if window is None else i + 1):
                got = _take(text, pos, ms[i], ms[j], cands, window)
                if got is not None:
                    break
            if got is None and window is None:
                got, j = _split(text, pos, ms[i], idxs, keyed, sbody, spans), i
            if got is None:
                i += 1
                continue
            before, formula, pos = got
            out += [before, formula]
            hits += 1
            i = j + 1
        new = "".join(out) + text[pos:]
        if hits and new != l["text"]:
            l.setdefault("text_pdf", l["text"])
            l["text"] = new
            l.setdefault("drill", {})["merged_inline"] = hits
            done += hits
    if window is None:
        done += _across_lines(page, line_cands)
    return done


def _cuts(body: str):
    """The places `body` may be cut into two formulas that each compile: between tokens, outside every brace group
    and every `\\left..\\right` pair. Yields (first half, second half)."""
    depth = lr = 0
    for m in _TOKEN.finditer(body):
        if depth == 0 and lr == 0 and m.start() > 0:
            yield body[:m.start()].strip(), body[m.start():].strip()
        t = m.group(0)
        depth += (t == "{") - (t == "}")
        lr += (t == "\\left") - (t == "\\right")


def _halves_fit(k: list, ck: list) -> bool:
    import difflib
    ops = difflib.SequenceMatcher(None, k, ck, autojunk=False).get_opcodes()
    return not (any(t in ("delete", "insert") for t, *_ in ops)
                or sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops if t == "replace") > 2
                or _swaps_a_letter(ops, k, ck))


def _across_lines(page: dict, line_cands: dict) -> int:
    """ONE FORMULA OVER TWO LINES: the reader ends a line with `$(K_X + B +$` and begins the next with `$N + M + P)$`,
    the author wrote `(K_X+B+N+M+P)` once (about 30 census refusals, each piece a part of the author's formula). The
    two pieces read together against the formulas of both lines' boxes, under the one-formula rules (no token added
    or lost, two misread at most, no letter for another, one source formula alone), and the author's formula is cut
    where its halves read as the pieces, outside every group, so each line keeps a formula that compiles."""
    lines = page["lines"]
    done = 0
    for a, b in zip(lines, lines[1:]):
        if id(a) not in line_cands or id(b) not in line_cands:
            continue
        ta, tb = _dollars(a["text"]), _dollars(b["text"])
        ma = list(_INLINE_PDF.finditer(ta))
        mb = list(_INLINE_PDF.finditer(tb))
        if not ma or not mb or ta[ma[-1].end():].strip() or tb[:mb[0].start()].strip():
            continue
        pa, pb = ma[-1], mb[0]
        # still the reader's: a piece merge_inline already took is the author's formula
        if pa.group(0) not in _dollars(a.get("text_pdf", ta)) or pb.group(0) not in _dollars(b.get("text_pdf", tb)):
            continue
        tail = re.search(r"[,.;]\s*$", pb.group(1))
        k1, k2 = _key(pa.group(1)), _key(pb.group(1))
        if not k1 or not k2:
            continue
        found = {}
        for body, ck in line_cands[id(a)] + line_cands[id(b)]:
            if not ck or not _halves_fit(k1 + k2, ck):
                continue
            body = re.sub(r"\s+", " ", re.sub(r"[,.;\s]+$", "", body))
            for h1, h2 in _cuts(body):
                if _key(h1) and _key(h2) and _halves_fit(k1, _key(h1)) and _halves_fit(k2, _key(h2)):
                    found.setdefault(tuple(ck), (h1, h2))
                    break
        if len(found) != 1:
            continue                                      # none, or two different formulas read alike
        h1, h2 = next(iter(found.values()))
        a.setdefault("text_pdf", ta)
        b.setdefault("text_pdf", tb)
        a["text"] = ta[:pa.start()] + "$" + h1 + "$" + ta[pa.end():]
        b["text"] = "$" + h2 + (tail.group(0).strip() if tail else "") + "$" + tb[pb.end():]
        for l in (a, b):
            d = l.setdefault("drill", {})
            d["merged_inline"] = d.get("merged_inline", 0) + 1
        done += 1
    return done


def _take(text: str, pos: int, m0, m1, cands, window):
    """The author's formula for the PDF's formula(s) from `m0` to `m1` with the prose between, under merge_inline's
    rules: (prose kept before it, the `$..$` written, the position after it), or None."""
    pdf_inner = m0.group(1) if m0 is m1 else re.sub(r"\$", " ", text[m0.start():m1.end()])
    k = _key(pdf_inner)
    if not k:
        return None
    before0, tail0 = text[pos:m0.start()], re.search(r"[,.;]\s*$", m1.group(1))
    fits = [(f, inner, ck) for inner, ck in cands if ck
            for f in [_fit(k, ck, before0, text[m1.end():], tail0, window)] if f]
    # THE SCORE COUNTS WHAT THE PROSE BESIDE IT HOLDS: `$M \times$ \textbf{R}` is the author's `M \times \mathbf R`
    # though the piece alone reads 0.67 (about 40 census formulas, a short piece with its edge in the prose);
    # among the source formulas every rule admits, the best, and two different ones alike refuse
    # -- at one score, the one that takes less from the prose: `$B_{X}$` after "dividing it by 2," is the author's
    # `B_X`, not a `2B_X` that takes the 2 (measured, an outside page lost its formula to the tie)
    fits.sort(key=lambda t: (-t[0][0], t[0][4]))
    if (not fits or fits[0][0][0] < INLINE_AGREE
            or len(fits) > 1 and fits[1][0][:1] + fits[1][0][4:] == fits[0][0][:1] + fits[0][0][4:]
            and fits[1][2] != fits[0][2]):
        return None                                      # no source formula, or two different ones read alike
    (_, before, after_cut, tail, _), inner, _ = fits[0]
    # the PDF's punctuation, not the source's: the source's comma may sit outside its `$`, or the formula
    # may be another occurrence of the same symbols (`$\Phi^0,\Psi^0,$` against `$\Phi^{0}, \Psi^{0}$ are`)
    body = re.sub(r"\s*\n\s*", " ", re.sub(r"[,.;\s]+$", "", inner))   # a source line break is a space here
    return before, "$" + body + (tail.group(0).strip() if tail else "") + "$", m1.end() + after_cut


_GLYPH = re.compile(r"[A-Za-z0-9]")


def _swaps_a_letter(ops, k: list, ck: list) -> bool:
    """A misread the merge allows is a command read as another (`\\in` for `\\infty`); a letter or digit replaced by
    another is another formula -- the PDF's `\\mathcal{O}_X(m)` took the author's `\\mathcal O_X(1)`, `\\varepsilon_3(H,..)`
    the author's `\\varepsilon_3(n,..)`: the only two such merges of the census, both wrong."""
    return any(t == "replace" and any(_GLYPH.fullmatch(a) and _GLYPH.fullmatch(b) and a != b
                                      for a in k[i1:i2] for b in ck[j1:j2])
               for t, i1, i2, j1, j2 in ops)


#: the commands that set a letter in another alphabet; a reader that loses the alphabet reads the bare letter
_ALPHABETS = frozenset(("\\mathsf", "\\mathfrak", "\\boldsymbol", "\\mathscr", "\\EuScript", "\\mathbf",
                        "\\mathcal", "\\mathbb", "\\mathbbm", "\\mathtt", "\\pmb", "\\mathbfit", "\\mathbfcal"))


def _unstyled(ck: list, k: list) -> list:
    """The author's key without the alphabets the PDF's formula never names: the reader read `\\hat\\lambda` where the
    author set `\\boldsymbol{\\hat\\lambda}`, `S` for `\\mathfrak S` (63 of 74 edge refusals in a census of pdfreader
    readings, each the letter the author wrote). One way only: an alphabet the PDF names stays in both keys, so the
    PDF's `\\mathcal S` is never the author's `\\mathfrak S` -- its `\\mathcal` is a token the source lacks, and refuses."""
    named = {t for t in k if t in _ALPHABETS}
    return [t for t in ck if t not in _ALPHABETS or t in named]


def _fit(k: list, ck: list, before: str, after: str, tail, window):
    """One source formula's key `ck` against the PDF's `k` with the prose `before` and `after` it: (score, prose kept
    before, cut into the prose after, the PDF's tail punctuation still to write, tokens taken from the prose), or None
    when a rule refuses. The author's alphabets the PDF lost are forgiven only when the whole key is refused: an
    alphabet the reader set in the prose beside the formula (`\\textbf{q} $\\in ..$`) is taken from there first."""
    got = _fit_key(k, ck, before, after, tail, window)
    if got is None and window is None:
        bare = _unstyled(ck, k)
        if bare != ck:
            got = _fit_key(k, bare, before, after, tail, window)
    return got


def _fit_key(k: list, ck: list, before: str, after: str, tail, window):
    import difflib
    ops = difflib.SequenceMatcher(None, k, ck, autojunk=False).get_opcodes()
    # WHAT MAY DIFFER, measured on 293 inline formulas of 2 outside documents: a token the PDF read that the
    # source lacks means another formula (`\Psi_m^\star` against `\Psi_m`, a `)` of the prose), so a delete
    # refuses; a misread (`\in` for `\infty`) is at most two tokens; a token the source has at the formula's
    # edge must stand in the prose beside it (the reader set `0` before `$\in [..]$`) and is taken out there,
    # or it is on the next line (`$M = 1, 2,$` / `3, ...`) and the match is refused.
    # WITHOUT BOXES (window: the page-level fallback) no token may differ: `$h_{1}^{A}$` took `$h_1^F$` from the
    # next line of the window (lib:e0c7 p5)
    if any(t == "delete" for t, *_ in ops) or sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops
                                                   if t == "replace") > (0 if window is not None else 2) \
            or _swaps_a_letter(ops, k, ck):
        return None
    after_cut, taken = 0, 0
    for t, i1, i2, j1, j2 in ops:
        if t != "insert" or 0 < i1 < len(k):
            continue
        edge = ck[j1:j2]
        if i1 == len(k) and tail and edge and edge[0] == tail.group(0).strip():
            edge, tail, taken = edge[1:], None, taken + 1  # `[0,$ 1]`: the comma the key left off is the author's
        cut = _edge_in_prose(before if i1 == 0 else after, edge, i1 == 0)
        if cut is None:
            return None
        taken += len(edge)
        if i1 == 0:
            kept = before[:cut].rstrip()                 # the prose before the edge, its own spacing kept
            before = kept + " " if kept else ""
        else:
            after_cut = cut
    same = sum(i2 - i1 for t, i1, i2, *_ in ops if t == "equal")
    return 2.0 * (same + taken) / (len(k) + taken + len(ck)), before, after_cut, tail, taken


def _closed(latex: str) -> bool:
    """Every brace of `latex` closed, none closed before it opens (`\\{` and `\\}` are signs, not braces)."""
    depth = 0
    for b in re.findall(r"\\.|[{}]", latex):
        depth += {"{": 1, "}": -1}.get(b, 0)
        if depth < 0:
            return False
    return depth == 0


def _edge_in_prose(side: str, edge: list, at_end: bool):
    """Where the author's tokens missing at a formula's edge stand in the prose beside it, by KEY: the reader set
    them outside the `$` (`\\textbf{x} $\\in ...$` for the author's `$\\mathbf x \\in ...$`, `Im $f'$`, `# $\\Xi$`).
    `side` is the text before the formula (`at_end`: the tokens end it) or after it (they begin it). The shortest
    stretch at a word boundary whose key is the edge; the index to cut at, or None."""
    if at_end:
        s = side.rstrip()
        for i in range(len(s) - 1, max(-1, len(s) - 48), -1):
            if (i == 0 or not s[i - 1].isalnum()) and not s[i].isspace() and _key(s[i:]) == edge:
                return i
        return None
    lead = len(side) - len(side.lstrip())
    s = side.lstrip()
    for j in range(1, min(len(s), 48) + 1):
        if (j == len(s) or not (s[j - 1].isalnum() and s[j].isalnum())) and _key(s[:j]) == edge:
            while j < len(s) and s[j] == "}":                # the group the last token closes
                j += 1
            return lead + j
    return None


def _alike(k: list, ck: list) -> bool:
    """The fallback's rule for one pair of keys: no token the PDF read that the source lacks, none misread (without
    boxes a one-token difference can be the next formula), nothing the source has at either edge."""
    import difflib
    ops = difflib.SequenceMatcher(None, k, ck, autojunk=False).get_opcodes()
    return not any(t in ("delete", "replace") or t == "insert" and not 0 < i1 < len(k) for t, i1, *_ in ops)


def merge_displays_by_text(page: dict, window: set, tex: str, macros: dict) -> int:
    """THE PAGE-LEVEL FALLBACK for a page whose compile prints other ink (other fonts, another build; 3 of 10
    documents measured): no box can be trusted, so a display line of the PDF reading takes the author's display only
    when exactly one display of the source lines set on the compile's pages around it reads alike by key, under the
    inline merge's rules. A display the reader split into rows matches no whole display, and stays as read."""
    import difflib
    keyed = []
    for a, b, inner in displays(tex):
        if any(a <= n <= b for n in window):
            body = _HYPERREF.sub("", latex_source.expand_math(inner, macros))   # a link is no maths
            keyed.append((a, b, body, _key(body)))
    merged = 0
    for l in page["lines"]:
        if l.get("type") not in ("math", "equation"):
            continue
        t = l.get("text") or ""
        tag = re.search(r"\\tag\{[^{}]*\}", t)
        k = _key(re.sub(r"\\tag\{[^{}]*\}|\\\[|\\\]|\$\$", " ", t))
        if not k:
            continue
        scored = sorted(((difflib.SequenceMatcher(None, k, ck, autojunk=False).ratio(), a, b, body, ck)
                         for a, b, body, ck in keyed if ck), key=lambda x: -x[0])
        if (not scored or scored[0][0] < INLINE_AGREE or not _alike(k, scored[0][4])
                or len(scored) > 1 and scored[1][0] == scored[0][0] and scored[1][4] != scored[0][4]):
            continue
        _, a, b, body, _ = scored[0]
        l["text_pdf"] = t
        l["text"] = "\\[\n" + body + (tag.group(0) if tag else "") + "\n\\]"
        l["source_lines"] = [a, b]
        l.setdefault("drill", {})["merged"] = "latexin display, by text"
        merged += 1
    return merged


_TABULAR = re.compile(r"\\begin\{(tabular\*?|tabularx|tabulary)\}")


def _env_end(tex: str, name: str, i: int) -> int:
    """The index just past the `\\end{name}` that closes the environment opened before `i`, nested ones of the same
    name counted (a `tabular` inside a `\\multirow` cell closed the outer one early: measured, the table's crop held
    its head rows only); -1 if it is never closed."""
    pat = re.compile(r"\\(begin|end)\{%s\}" % re.escape(name))
    depth = 1
    for m in pat.finditer(tex, i):
        depth += 1 if m.group(1) == "begin" else -1
        if depth == 0:
            return m.end()
    return -1


def tabulars(tex: str) -> list[tuple[int, int, str]]:
    """[(first line, last line, the environment's text)] of every outermost tabular of the source."""
    import bisect
    starts = [0] + [i + 1 for i, ch in enumerate(tex) if ch == "\n"]
    out, last = [], -1
    for m in _TABULAR.finditer(tex):
        if m.start() < last:
            continue                                     # nested in the one before
        end = _env_end(tex, m.group(1), m.end())
        if end < 0:
            continue
        out.append((bisect.bisect_right(starts, m.start()), bisect.bisect_right(starts, end - 1), tex[m.start():end]))
        last = end
    return out


def tabular_grid(env: str, macros: dict) -> list[dict]:
    r"""The author's cells: [{row, col, row_span, col_span, text}], the text kept as LaTeX with the author's macros
    expanded; rules dropped; `\multicolumn`/`\multirow` give their span and their content."""
    from docops.projectors.markdown import _RULE_CMDS, _split_depth0, _strip_tabular
    # the compile keeps the author's comments (latexin needs the source's line numbers): a cell does not
    env = "\n".join(_COMMENT.sub(r"\1", ln) for ln in env.split("\n"))
    # expand_macros, not expand_math: a tabular is TEXT with maths in it, and the maths normaliser made a text-mode
    # `{\tt Exponential}` a `\mathtt` (an xelatex error) and a `\ref{...}` its label in brackets
    body = latex_source.expand_macros(_strip_tabular(env), macros, fonts=False)
    cells, r = [], 0
    for raw in _split_depth0(body, "\\\\"):
        raw = re.sub(r"^\s*\[[^\]]*\]", "", raw)          # `\\[2pt]`: the space after a row
        # a rule and its thickness (`\toprule[1.0pt]`)
        raw = re.sub(r"(%s)\s*(\[[^\]]*\])?" % _RULE_CMDS.pattern, " ", raw.replace("\\tabularnewline", ""))
        parts = _split_depth0(raw, "&")
        if not "".join(parts).strip():
            continue
        c = 0
        for part in parts:
            t, cs, rs = part.strip(), 1, 1
            for cmd in ("multicolumn", "multirow"):
                m = re.match(r"\\%s\s*(?:\[[^\]]*\])?\s*\{\s*([^{}]*)\}\s*\{[^{}]*\}\s*\{(.*)\}\s*$" % cmd, t, re.S)
                if m:
                    n = int(m.group(1)) if m.group(1).strip().lstrip("-").isdigit() else 1
                    t = m.group(2).strip()
                    if cmd == "multicolumn":
                        cs = max(1, n)
                    else:
                        rs = max(1, abs(n))
            t = re.sub(r"\s+\}", "}", re.sub(r"(?<!\\)\{\s+", "{", " ".join(t.split())))
            cells.append({"row": r, "col": c, "row_span": rs, "col_span": cs, "text": t})
            c += cs
        r += 1
    return cells


def _letters(t: str) -> str:
    """A cell's text as the letters and digits it prints: commands, braces and spacing left out."""
    t = re.sub(r"\\[A-Za-z]+\*?", " ", t or "")
    return re.sub(r"[^0-9A-Za-z\u00C0-\u024F\u0370-\u03FF]", "", t).lower()


def _regrid(src: list, mine: list) -> list | None:
    """[(author cell, region or None)] when every reader cell with text lies in one author cell's text; else None.

    A text two author cells hold (`sentences` closes two split heads) goes to the one that continues the reader
    cell above it in the same column, else to the first in a row not above the last one taken. An author cell no
    reader cell reaches (a head row the reader read as prose above the table) keeps no region: the grid has its
    text, and nothing is drawn twice."""
    owner: dict[int, list] = {}
    keys = [_letters(c["text"]) for c in src]
    above: dict = {}                                     # reader column -> author cell last given there
    last_row = -1
    for m in sorted(mine, key=lambda m: (m.get("cell_row") or 0, m.get("cell_column") or 0)):
        k = _letters(m.get("text"))
        if not k:
            continue
        hits = [i for i, sk in enumerate(keys) if sk and k in sk]
        if not hits:
            return None
        col = m.get("cell_column")
        if len(hits) > 1:
            if above.get(col) in hits:
                hits = [above[col]]
            else:
                later = [i for i in hits if src[i]["row"] >= last_row]
                hits = later[:1] or hits[:1]
        i = hits[0]
        owner.setdefault(i, []).append(m)
        above[col] = i
        last_row = max(last_row, src[i]["row"])
    out = []
    for i, c in enumerate(src):
        if i not in owner:
            out.append((c, None))
            continue
        bx = [_box(m) for m in owner[i]]
        x0, y0, x1, y1 = min(b[0] for b in bx), min(b[1] for b in bx), max(b[2] for b in bx), max(b[3] for b in bx)
        out.append((c, {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}))
    return out


_OFFS: list = [None, None]


def _line_offsets(tex: str) -> list:
    """The offset of each line's start, and the text's end; computed once per text."""
    if _OFFS[0] is not tex:
        offs, at = [0], 0
        while True:
            at = tex.find("\n", at) + 1
            if not at:
                break
            offs.append(at)
        offs.append(len(tex) + 1)
        _OFFS[:] = [tex, offs]
    return _OFFS[1]


def _caption_around(tex: str, first: int, last: int) -> str:
    r"""The `\caption{...}` of the float that holds source lines first..last, or "" when it stands in none."""
    offs = _line_offsets(tex)
    s = offs[min(first - 1, len(offs) - 1)]
    e = offs[min(last, len(offs) - 1)]
    # the NEAREST float opened before the lines, searched backwards: a forward scan from the top of the text for every
    # tabular was quadratic in the size of a book's source
    at = max(tex.rfind("\\begin{table", 0, s), tex.rfind("\\begin{figure", 0, s))
    opened = re.compile(r"\\begin\{(table|figure)\*?\}").match(tex, at) if at >= 0 else None
    if opened is None:
        return ""
    close = tex.find("\\end{%s" % opened.group(1), opened.end())
    if close < e or "\\begin{%s" % opened.group(1) in tex[opened.end():s]:
        return ""                                       # that float closed before the tabular, or another opened
    # A FLOAT MAY HOLD SEVERAL: two minipages side by side, each a tabular and its own \caption (measured: the
    # first caption of the float went to both tables). The one nearest the tabular in the source is its own.
    caps = list(re.finditer(r"\\caption\s*(?:\[[^\]]*\])?\s*\{", tex[opened.end():close]))
    if not caps:
        return ""
    def between(c):                                     # the source between the caption and the tabular
        at = opened.end() + c.start()
        return tex[at:s] if at < s else tex[e:at]
    same = [c for c in caps if not re.search(r"minipage|\\sub(?:float|table|figure|caption)", between(c))]
    m = min(same or caps, key=lambda c: len(between(c)))
    i, depth = opened.end() + m.end(), 1
    j = i
    while j < close and depth:
        depth += (tex[j] == "{") - (tex[j] == "}")
        j += 1
    return tex[i:j - 1]


def _pick_caption(table: dict, lines: list, caption: str) -> None:
    """Point the table at the caption line of the page whose words are the author's caption (T-0214).

    The reader gave two tables of one page the same caption -- measured on an outside page, the second table's
    `caption_id` named the first one's, and `latex` printed it twice. The author's float says which caption is
    whose: the line whose letters hold the start of that caption's letters is the one."""
    key = _letters(caption)[:40]
    if len(key) < 12:
        return
    hits = [l for l in lines if l.get("type") in ("figure_label", "text", "caption")
            and key in _letters(l.get("text") or "")]
    if len(hits) != 1:
        return
    if table.get("caption_id") != hits[0].get("id"):
        table.setdefault("drill", {})["caption_pdf"] = table.get("caption_id")
        table["caption_id"] = hits[0].get("id")


def merge_tables(page: dict, src_page: dict, tex: str, macros: dict) -> int:
    """A table of the PDF reading takes the author's cells from the tabular set in its box (SyncTeX), when the two
    grids have the same rows and columns: each cell keeps its region (the judge draws a cell where the reader
    measured it; the source has no box per cell) and takes the author's text, the reader's kept as text_pdf; the
    table line keeps the author's tabular, normalised, as `latex_tabular`. A grid of another shape is left as read,
    with the reason on the table line. Returns the number of tables merged."""
    tall = 0.6 * src_page.get("page_height", 2750)
    envs = []
    for a, b, env in tabulars(tex):
        bx = [_box(sl) for sl in src_page["lines"] if a < sl.get("source_line", 0) <= b]
        bx = [x for x in bx if x[3] - x[1] <= tall]
        if bx:
            envs.append(((min(x[0] for x in bx), min(x[1] for x in bx), max(x[2] for x in bx), max(x[3] for x in bx)),
                         env, _caption_around(tex, a, b)))
    if not envs:
        return 0
    lines = page["lines"]
    merged, used = 0, set()
    for t in [l for l in lines if l.get("type") == "table"]:
        x0, y0, x1, y1 = _box(t)
        best, cover = None, 0.0
        for k, ((a0, b0, a1, b1), env, _cap) in enumerate(envs):
            v, h = min(y1, b1) - max(y0, b0), min(x1, a1) - max(x0, a0)
            c = v / max(min(y1 - y0, b1 - b0), 1)
            # EACH COVERS HALF OF THE OTHER'S WIDTH: two tables set side by side (measured: one tabular's box spanned
            # both, and each took its 89 cells) match no single one
            if v > 0 and h > 0 and h / max(x1 - x0, a1 - a0, 1) >= 0.5 and c > cover:
                best, cover = k, c
        if best is None or cover < 0.5 or best in used:
            continue
        used.add(best)
        _pick_caption(t, lines, envs[best][2])
        best = envs[best][1]
        src = tabular_grid(best, macros)
        mine = {(c.get("cell_row"), c.get("cell_column")): c for c in lines
                if c.get("parent_id") == t.get("id") and c.get("type") in ("simple_cell", "complex_cell")}
        if not src or not mine:
            continue
        shape = lambda cs: (1 + max(r + rs - 1 for r, _, rs, _ in cs), 1 + max(c + k - 1 for _, c, _, k in cs))
        s_shape = shape([(c["row"], c["col"], c["row_span"], c["col_span"]) for c in src])
        m_shape = shape([(r, k, int(c.get("cell_row_span") or 1), int(c.get("cell_col_span") or 1))
                         for (r, k), c in mine.items()])
        t["latex_tabular"] = latex_source.expand_macros(latex_source.strip_comments(best), macros, fonts=False)
        if s_shape != m_shape:
            # ANOTHER GRID: the reader split a cell over two rows (a \parbox, a p-column) or joined two. Each of its
            # cells is given to the author's cell whose text holds it; an author cell's region is the union of its
            # reader cells. Only when every reader cell with text finds one, and every author cell with text gets
            # one; else the table stays as read.
            regrid = _regrid(src, list(mine.values()))
            if regrid is None:
                t.setdefault("drill", {})["merge_refused"] = \
                    f"grid {m_shape[0]}x{m_shape[1]}, source {s_shape[0]}x{s_shape[1]}, cells not matched by text"
                continue
            old = {id(c) for c in mine.values()}
            at = min(i for i, l in enumerate(lines) if id(l) in old)
            new = []
            for k, (c, region) in enumerate(regrid):
                if not c["text"]:
                    continue
                new.append({"id": f"{t.get('id')}-s{c['row']}-{c['col']}", "type": "simple_cell",
                            "parent_id": t.get("id"), "cell_row": c["row"], "cell_column": c["col"],
                            "cell_row_span": c["row_span"], "cell_col_span": c["col_span"], "text": c["text"],
                            "drill": {"merged": "latexin table cell"}})
                if region is not None:
                    new[-1]["region"] = region          # else no key: the cell is in the grid, drawn nowhere
            rest = [l for l in lines if id(l) not in old]
            at = sum(1 for l in lines[:at] if id(l) not in old)
            lines[:] = rest[:at] + new + rest[at:]
            t["children_ids"] = [c["id"] for c in new]
            t.setdefault("drill", {})["merged"] = \
                f"latexin table, regridded {m_shape[0]}x{m_shape[1]} -> {s_shape[0]}x{s_shape[1]}"
            t["cells_pdf"] = [{"row": c.get("cell_row"), "col": c.get("cell_column"), "text": c.get("text")}
                              for c in mine.values()]
            merged += 1
            continue
        n = 0
        for c in src:
            cell = mine.get((c["row"], c["col"]))
            if cell is None:
                continue
            if cell.get("text") != c["text"]:
                cell.setdefault("text_pdf", cell.get("text"))
                cell["text"] = c["text"]
                n += 1
            cell["cell_row_span"], cell["cell_col_span"] = c["row_span"], c["col_span"]
        t.setdefault("drill", {})["merged"] = f"latexin table, {n} cells"
        merged += 1
    return merged


_CELL = ("simple_cell", "complex_cell")


def drop_cell_lines(page: dict) -> int:
    """A merged table's cells carry the author's text; the reader's own LINES under a cell (one per printed line of
    it, typed text, parented to the cell but listed by none) are the same words again, and every projection printed
    them as prose after the table -- measured on an outside page: `Params`, `(img/s)`. They leave the reading and are
    counted on the table line. Returns the number dropped."""
    lines = page["lines"]
    ids = {l.get("id"): l for l in lines}
    tables = {l["id"]: l for l in lines if l.get("type") == "table"
              and str((l.get("drill") or {}).get("merged", "")).startswith("latexin table")}
    if not tables:
        return 0

    def owner(l):
        par = l.get("parent_id")
        if not par or l.get("type") in _CELL:
            return None
        cell = ids.get(par)
        if cell is not None and cell.get("type") in _CELL:
            return cell.get("parent_id") if cell.get("parent_id") in tables else None
        # a cell a regridded table no longer has: its id begins with the table's
        return next((tid for tid in tables if cell is None and str(par).startswith(tid + "-")), None)
    gone = {}
    for l in lines:
        tid = owner(l)
        if tid:
            gone[id(l)] = tid
    if not gone:
        return 0
    for l in lines:
        if id(l) in gone:
            d = tables[gone[id(l)]].setdefault("drill", {})
            d["cell_lines_dropped"] = d.get("cell_lines_dropped", 0) + 1
    lines[:] = [l for l in lines if id(l) not in gone]
    return len(gone)


_PICTURE = ("diagram", "figure", "chart", "image")
_WORDS = ("text", "section_header", "diagram_info")


def _captions(tex: str) -> list:
    r"""Every `\caption{...}` body of the source, braces balanced."""
    out = []
    for m in re.finditer(r"\\caption\s*(?:\[[^\]]*\])?\s*\{", tex):
        i, depth = m.end(), 1
        j = i
        while j < len(tex) and depth:
            depth += (tex[j] == "{") - (tex[j] == "}")
            j += 1
        out.append(tex[i:j - 1])
    return out


_LABEL_HEAD = re.compile(r"^\s*(?:Table|Tab\.|Figure|Fig\.?|Abbildung|Abb\.|Tabelle)\s*[0-9A-Z]+[.:]?\s*", re.I)


def join_caption_lines(page: dict, tex: str) -> int:
    r"""A caption the reader broke over several lines keeps them: measured on an outside page, the second line of a
    table's caption ("augmentation methods described in this paper.") and of a figure's ("Using Different
    Methods.") were typed text and printed as prose, away from their caption. The author's `\caption` says how the
    caption goes on: the lines that follow a caption line in its column, while their letters continue that caption's
    letters, are joined to it and leave the reading. Returns the number joined."""
    caps = [_letters(c) for c in _captions(tex)]
    lines = page["lines"]
    gone = set()
    for i, l in enumerate(lines):
        if l.get("type") != "figure_label" or id(l) in gone:
            continue
        key = _letters(_LABEL_HEAD.sub("", l.get("text") or ""))
        if len(key) < 12:
            continue
        hits = [c for c in caps if c.startswith(key)]
        if len(hits) != 1 or len(hits[0]) == len(key):
            continue
        rest = hits[0][len(key):]
        joined = 0
        for m in lines[i + 1:]:
            if m.get("parent_id") != l.get("parent_id"):
                continue                                 # another column's line, a cell, a picture word
            k = _letters(m.get("text") or "")
            if m.get("type") not in ("text", "figure_label") or not k or not rest.startswith(k):
                break
            t = l.get("text") or ""
            l["text"] = (t[:-1] if t.endswith("-") and not t.endswith(" -") and _hyphen_dropped(t, m, tex)
                         else t if t.endswith("-") else t + " ") + (m.get("text") or "")
            rest = rest[len(k):]
            gone.add(id(m))
            joined += 1
            if not rest:
                break
        if joined:
            l.setdefault("drill", {})["caption_lines_joined"] = joined
    lines[:] = [l for l in lines if id(l) not in gone]
    return len(gone)


def _hyphen_dropped(t: str, nxt: dict, tex: str) -> bool:
    """True when the hyphen at the end of `t` is the line break's and not the author's ("ap-" + "proach")."""
    a = re.findall(r"[A-Za-z]+-$", t)
    b = re.findall(r"^[A-Za-z]+", nxt.get("text") or "")
    return bool(a and b) and (a[0] + b[0]) not in tex


def drop_row_copies(page: dict) -> int:
    """A row of a merged table the reader did not see as a row comes back as a text line just above or below the
    table: measured on an outside page, the last row ("UniMERNet-B ... 0.915 0.925 0.626 0.895") printed as prose
    after the table, while the author's cells of that row had no reader cell. A line beside the table whose
    letters are exactly one such row's letters is that row: it leaves the prose, and the table's region takes in
    its box. Returns the number moved."""
    lines = page["lines"]
    moved = set()
    for t in lines:
        if t.get("type") != "table" or not t.get("region") or \
                not str((t.get("drill") or {}).get("merged", "")).startswith("latexin table"):
            continue
        rows = {}
        for c in lines:
            if c.get("parent_id") == t.get("id") and c.get("type") in _CELL and not c.get("region"):
                rows.setdefault(c.get("cell_row"), []).append(c)
        if not rows:
            continue
        want = {"".join(_letters(c.get("text") or "") for c in sorted(cs, key=lambda c: c.get("cell_column") or 0)): r
                for r, cs in rows.items()}
        x0, y0, x1, y1 = _box(t)
        for l in lines:
            if l.get("type") != "text" or not l.get("region") or id(l) in moved:
                continue
            a0, b0, a1, b1 = _box(l)
            h = max(1.0, b1 - b0)
            if min(x1, a1) - max(x0, a0) < 0.5 * (a1 - a0) or not (y1 - h <= b0 <= y1 + 1.5 * h or
                                                                    y0 - 2.5 * h <= b0 <= y0):
                continue
            k = _letters(l.get("text") or "")
            if len(k) < 6 or k not in want:
                continue
            moved.add(id(l))
            x0, y0, x1, y1 = min(x0, a0), min(y0, b0), max(x1, a1), max(y1, b1)
            t["region"] = {**t["region"], "top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}
            d = t.setdefault("drill", {})
            d["row_lines_moved"] = d.get("row_lines_moved", 0) + 1
            del want[k]
    lines[:] = [l for l in lines if id(l) not in moved]
    return len(moved)


def name_picture_captions(page: dict, src_page: dict, tex: str) -> int:
    r"""A picture names its caption line (`caption_id`) from the author's float: the source line that set the picture
    in its box (`\includegraphics`, a drawing environment) stands in a float whose `\caption` is the picture's.
    Measured on an outside page: the figure's caption stood in the other column, its words between, and the model's
    neighbour rule found none -- `latex` wrote the float without a caption. Returns the number named."""
    lines = page["lines"]
    pics = [l for l in lines if l.get("type") in _PICTURE and l.get("region") and not l.get("caption_id")]
    if not pics:
        return 0
    src_lines = tex.split("\n")
    k = page.get("page_width", src_page.get("page_width", 1)) / max(1, src_page.get("page_width", 1))
    named = 0
    for pic in pics:
        x0, y0, x1, y1 = _box(pic)
        area = max(1.0, (x1 - x0) * (y1 - y0))
        for sl in src_page["lines"]:
            n = sl.get("source_line", 0)
            if not 0 < n <= len(src_lines) or not re.search(r"\\includegraphics|\\begin\{(?:tikzpicture|picture)",
                                                            src_lines[n - 1]):
                continue
            a0, b0, a1, b1 = (v * k for v in _box(sl))
            if max(0, min(x1, a1) - max(x0, a0)) * max(0, min(y1, b1) - max(y0, b0)) < 0.5 * area:
                continue
            cap = _caption_around(tex, n, n)
            if cap:
                _pick_caption(pic, lines, cap)
                named += bool(pic.get("caption_id"))
                break
    return named


_GRAPHIC = re.compile(r"\\includegraphics|\\begin\{(?:tikzpicture|picture|pspicture)\}")


def drop_picture_words(page: dict, src_page: dict, tex: str = "") -> int:
    """On a page whose compile prints the PDF's ink, a reading line inside a picture's region whose words NO source
    line set there holds is a word printed in the picture (a figure's labels, an image's text), not prose: measured on
    an outside page, `Sample B`, `TexifyPix2tex`, `Nougat Syntax Error` were read as prose of the column and printed
    after the tables. Such a line leaves the reading and is kept on the picture's line (`words_pdf`).

    By TEXT, not by box alone: the source line of a figure's `\\caption` has a box as large as the whole float, image
    included, so a box test either keeps every word in the image or drops the caption's second line. A line is set
    by TeX when its letters stand in the source lines whose boxes cover it."""
    lines = page["lines"]
    pics = [l for l in lines if l.get("type") in _PICTURE and l.get("region")]
    if not pics or not tex:
        return 0
    src_lines = tex.split("\n")
    k = page.get("page_width", src_page.get("page_width", 1)) / max(1, src_page.get("page_width", 1))
    src = [(tuple(v * k for v in _box(sl)), sl.get("source_line", 0)) for sl in src_page["lines"]]

    def area(b):
        return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])

    def inter(a, b):
        return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    # THE DRAWN REGION, not the reader's picture region: that one takes in a figure's sub-captions -- measured on
    # a board page, "(a) 20NG-NPMI." under a plot was moved out of the prose. Only a box TeX filled with an image
    # (`\includegraphics`, a drawing environment) holds words the source does not say.
    drawn = [sb for sb, n in src if 0 < n <= len(src_lines) and _GRAPHIC.search(src_lines[n - 1])]
    if not drawn:
        return 0
    pic_ids = {p.get("id") for p in pics}
    moved = {}
    for l in lines:
        if l.get("type") not in _WORDS or not l.get("region") or l.get("parent_id") in pic_ids:
            continue
        # a sub-caption's "(a)" is TeX's counter, not the source's words
        key = _letters(re.sub(r"^\s*\(?[a-z0-9]{1,3}\)\s*", "", l.get("text") or ""))
        if len(key) < 3:
            continue
        b = _box(l)
        if not any(inter(b, d) > 0.5 * max(1.0, area(b)) for d in drawn):
            continue
        pic = next((p for p in pics if inter(b, _box(p)) > 0.5 * max(1.0, area(b))), None)
        if pic is None:
            continue
        near = {n for sb, n in src if inter(b, sb) > 0.3 * max(1.0, area(b))}
        # the source line and the one before and after it (a paragraph or caption breaks over source lines)
        said = _letters(" ".join(" ".join(src_lines[max(0, n - 2):n + 1]) for n in near))
        if key in said:
            continue                                     # TeX set these words here: prose or a caption
        moved[id(l)] = pic
    for l in lines:
        if id(l) in moved:
            moved[id(l)].setdefault("words_pdf", []).append(l.get("text") or "")
    lines[:] = [l for l in lines if id(l) not in moved]
    return len(moved)


def _why_nothing(src_page: dict, tex: str) -> str:
    r"""Why a page whose ink agrees can merge nothing, when the reason is the source's: SyncTeX names no line of the
    compiled source on the page. Measured on an outside source whose main file is one `\includepdf` of a ready PDF:
    the pages tried agreed at ink 1.000 and nothing merged, with nothing in the report to say why."""
    if src_page.get("lines"):
        return ""
    if re.search(r"(?<!\\)\\includepdf\b", tex):
        return "the author's source includes a ready PDF (\\includepdf), it does not set this page: no LaTeX to merge"
    return "SyncTeX names no line of the source on this page: no LaTeX to merge"


def merge(reading: dict, latexin_reading: dict, tex: str, base_dir: str, pdf: str, compiled_pdf: str,
          page_map: dict[int, int] | None = None, crops_dir: str | None = None) -> dict:
    """Merge into `reading` (changed in place and returned). `page_map` maps a reading page to the compile's page (by
    default the same number). Each page records `merge` = {ink, merged, why}. With `crops_dir`, each table and
    drawing on a page of agreeing ink is cut from the compile into that folder (`crop_page`)."""
    pre, _ = latex_source.split_preamble(tex)
    # the whole source, not the preamble alone: a macro defined in the body (`\newcommand{\Asup}{..}` before the
    # section that uses it) holds from there on, and unexpanded it refused every formula that used it (outside
    # lib:7d150bd2f751, 51 of the census's 329 low-ratio refusals)
    macros = author_macros(tex, base_dir)
    src = {p["page"]: p for p in latexin_reading["pages"]}
    formulas = inline_formulas(tex)
    for p in reading["pages"]:
        cp = (page_map or {}).get(p["page"], p["page"])
        if cp not in src:
            p["merge"] = {"merged": 0, "why": "no compiled page"}
            continue
        ink, mine, theirs = ink_pages(pdf, p["page"], compiled_pdf, cp)
        if ink < INK_AGREE:
            # no box holds; the source lines set on the compile's page and its neighbours (a page break may move)
            window = {l["source_line"] for q in (cp - 1, cp, cp + 1) if q in src for l in src[q]["lines"]}
            n = merge_displays_by_text(p, window, tex, macros)
            k = merge_inline(p, src[cp], tex, macros, formulas, window=window)
            p["merge"] = {"ink": round(ink, 3), "merged": n, "inline": k,
                          "why": "the compile prints other ink here: matched by text alone"}
            continue
        n = merge_page(p, src[cp], tex, macros)
        k = merge_inline(p, src[cp], tex, macros, formulas)
        t = merge_tables(p, src[cp], tex, macros)
        drop_cell_lines(p)
        drop_row_copies(p)
        join_caption_lines(p, tex)
        name_picture_captions(p, src[cp], tex)
        drop_picture_words(p, src[cp], tex)
        p["merge"] = {"ink": round(ink, 3), "merged": n, "inline": k, "tables": t}
        why = _why_nothing(src[cp], tex)
        if why:
            p["merge"]["why"] = why
        if crops_dir:
            crops = crop_page(p, src[cp], compiled_pdf, cp, mine, theirs, Path(crops_dir), tex)
            if crops:
                p["crops"] = crops
                p["merge"]["crops"] = sum("file" in c for c in crops)
                p["merge"]["crops_refused"] = sum("file" not in c for c in crops)
    return reading
