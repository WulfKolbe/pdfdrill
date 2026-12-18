r"""The build's reads, taken from pdfread's records instead of pdfminer's pass.

T-0174: `pdfread records FILE` (pdf2mmd3, C) writes per page the glyph, path
and image records pdfminer's interpreter and `inkboxes` produce, bit-equal
(contract: ~/drillgroup/contracts/pdfread-records.md). This module turns
them into exactly what `docmodel_six.build` takes from its own pass:

    pairs   (layout, stream order, ink records) per page, as
            `_pages_with_order(..., ink=...)` yields them
    links   `_page_links`
    bands   `_line_bands`
    crop    `_cropboxes`

The records become pdfminer's LTChar / LTLine / LTRect / LTCurve /
LTImage-in-LTFigure objects, added to an LTPage in DRAWING ORDER and not
grouped: `LTPage.analyze` is not run (2026-11-29). The build reads nothing of
its text boxes, and its order only numbered the deferred glyphs; a glyph's id
is now its record's drawing-order counter `n`. Only the interpretation
(content streams, fonts, programs) is replaced, and that is the reader's cost.

THE DEFAULT WHEN IT IS FOUND (coordinator, 2026-12-11): the board read born
pages with pdfread while `pdfdrill drill`, what the owner types, read them with
pdfminer, so the board did not measure what the owner gets. The binary is
$PDFREAD, else `pdfread` on PATH (pdf2mmd3's `make install` puts it in
~/.local/bin), else `pdfread_path` in `pdfdrill config`. PDFDRILL_READER=pdfminer
asks for pdfminer, which stays the fallback and the twin;
PDFDRILL_READER=pdfread asks for pdfread and says so when it is missing.
Tested against pdf2mmd3 bed59ed (TESTED_WITH).
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess

TESTED_WITH = "bed59ed"
_NO_OUTLINE = "the font program states no outline for this name"


class ReaderUnavailable(RuntimeError):
    """pdfread could not deliver records for this document."""


def wanted() -> bool:
    """pdfread when asked for, or when nothing is asked and it is found."""
    v = os.environ.get("PDFDRILL_READER", "").strip().lower()
    if v in ("pdfread", "pdfminer"):
        return v == "pdfread"
    return binary() is not None


def binary() -> str | None:
    b = os.environ.get("PDFREAD", "").strip()
    if b:
        b = os.path.expanduser(b)
        if os.sep in b:
            return b if os.path.isfile(b) and os.access(b, os.X_OK) else None
        return shutil.which(b)
    found = shutil.which("pdfread")
    if found:
        return found
    try:
        from pdfdrill import config
        c = str(config.get("pdfread_path", "") or "").strip()
    except Exception:                                        # noqa: BLE001
        c = ""
    if c:
        c = os.path.expanduser(c)
        return c if os.path.isfile(c) and os.access(c, os.X_OK) else None
    return None


_IDENT: dict = {}


def identity() -> str:
    """`pdfread bin:<sha256, 12>` of the binary that would run.

    pdfread states no version of its own, and a commit cannot be read off a
    binary; its content can. Cached per (path, mtime, size).
    """
    import hashlib
    exe = binary()
    if exe is None:
        return "pdfread missing"
    st = os.stat(exe)
    key = (exe, st.st_mtime_ns, st.st_size)
    if key not in _IDENT:
        h = hashlib.sha256()
        with open(exe, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _IDENT[key] = "pdfread bin:" + h.hexdigest()[:12]
    return _IDENT[key]


def pdfminer_identity() -> str:
    try:
        import pdfdrill_pdfminer
        return "pdfminer " + str(pdfdrill_pdfminer.__version__)
    except Exception:                                        # noqa: BLE001
        return "pdfminer"


def _runs(pages):
    """Contiguous 1-based ranges for 0-based page indices."""
    ps = sorted(set(int(p) + 1 for p in pages))
    out, start, prev = [], None, None
    for p in ps:
        if start is None:
            start = prev = p
        elif p == prev + 1:
            prev = p
        else:
            out.append((start, prev))
            start = prev = p
    if start is not None:
        out.append((start, prev))
    return out


def _records(path: str, pages):
    exe = binary()
    if exe is None:
        raise ReaderUnavailable("pdfread not found ($PDFREAD or PATH)")
    calls = [[exe, "records", path]] if pages is None else [
        [exe, "records", path, "--pages", f"{a}-{b}"] for a, b in _runs(pages)]
    for argv in calls:
        r = subprocess.run(argv, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
        if r.returncode != 0:
            raise ReaderUnavailable(
                f"pdfread exit {r.returncode}: "
                + r.stderr.decode("utf-8", "replace").strip()[:200])
        for line in r.stdout.splitlines():
            if line:
                yield json.loads(line)


class _GState:
    """What the build reads of `LTChar.graphicstate`: the fill colour."""
    __slots__ = ("ncolor",)

    def __init__(self, ncolor):
        self.ncolor = ncolor


# The glyph record's clip box (wip/glyphdrill4-49): the box of the clipping
# region in force where the glyph is drawn (W, W* and the /BBox of the forms
# around it), in the space of its `bbox`; absent where nothing but the
# page clips it. A figure embedded as a form can carry a whole page of text
# its /BBox cuts away (lib:cde4f73f8fe7 p4: 17,266 of 20,870 glyphs). The reader
# hands every glyph on; the build drops one the clip hides COMPLETELY, as a
# renderer shows nothing of it. A glyph the clip cuts through stays: part of
# it is ink on the page.
CLIP_FIELD = "clip"


def _hidden_by_clip(r) -> bool:
    clip = r.get(CLIP_FIELD)
    if not clip:
        return False
    x0, y0, x1, y1 = r["bbox"]
    c0, d0, c1, d1 = clip
    return x1 <= c0 or x0 >= c1 or y1 <= d0 or y0 >= d1


def _bbox(o, b):
    x0, y0, x1, y1 = b
    o.x0, o.y0, o.x1, o.y1 = x0, y0, x1, y1
    o.width, o.height = x1 - x0, y1 - y0
    o.bbox = (x0, y0, x1, y1)


_DVIPS_NAME = re.compile(r"a\d{1,3}")


def _char(r):
    from pdfdrill_pdfminer.layout import LTChar, glyphname_reliable
    c = LTChar.__new__(LTChar)
    c.record_n = r.get("n")             # the drawing-order counter: the glyph's id
    c._text = r["text"]
    c.matrix = tuple(r["matrix"])
    # A FONT WHOSE NAME SAYS NOTHING (`F3`, `CIDFont+F1`, a nameless Type 3) is named by its face where the reader
    # knows it: `font_face` is the embedded name table's "Arial-Bold" or the Computer Modern font whose widths it
    # follows ("cmbx10"). Absent, the record's own name stands. The glyph name's reliability is still the font's own.
    c.fontname = r.get("font_face") or r["font"]
    c.cid = r["cid"]
    c.glyphname = r["glyphname"]
    # ...and dvips names a bitmap Type 3 font's glyphs by their CODE (`a78` is code 78), which no table of the named
    # face knows: there the code decides (msbm10's 78 is `\mathbb{N}`; lib:f5aefb01ab08 p2's N, Q, R)
    if r.get("font_face") and c.glyphname and _DVIPS_NAME.fullmatch(c.glyphname) and int(c.glyphname[1:]) == c.cid:
        c.glyphname = None
    c.glyphname_reliable = glyphname_reliable(c.glyphname, r["font"])
    # the build's interpreter carries Tr into forms (b9596a58): its
    # LTChar.render_mode is the standard's, which pdfread names _pdf
    c.render_mode = r["render_mode_pdf"]
    c.fontsize = r["tf"]
    c.scaling = r["scaling"]
    c.rise = r["rise"]
    c.ncs = None
    c.graphicstate = _GState(r.get("fill_raw"))
    c.adv = r["adv"]
    c.upright = r["upright"]
    _bbox(c, r["bbox"])
    c.size = r["size"]
    return c


def _path(r):
    from pdfdrill_pdfminer.layout import LTCurve, LTLine, LTRect
    cls = {"line": LTLine, "rect": LTRect}.get(r["kind"], LTCurve)
    o = cls.__new__(cls)
    _bbox(o, r["bbox"])
    o.pts = None
    o.linewidth = r["linewidth"]
    o.stroke = r["stroke"]
    o.fill = r["fill"]
    o.evenodd = r["evenodd"]
    o.stroking_color = r.get("stroke_raw")
    o.non_stroking_color = r.get("fill_raw")
    o.original_path = None
    o.dashing_style = None
    return o


def _image(r):
    """pdfminer wraps every image (XObject or inline) in its own LTFigure."""
    from pdfdrill_pdfminer.layout import LTFigure, LTImage
    f = LTFigure.__new__(LTFigure)
    f.name, f.matrix, f.groups, f._objs = None, None, None, []
    _bbox(f, r["bbox"])
    im = LTImage.__new__(LTImage)
    _bbox(im, r["bbox"])
    im.name, im.stream = None, None
    im.srcsize = (r.get("width"), r.get("height"))
    im.imagemask = None
    im.bits = r.get("bpc")
    im.colorspace = [r.get("colorspace")]
    f._objs.append(im)
    return f


def _page_box(rec):
    from pdfdrill_pdfminer.utils import apply_matrix_rect
    x0, y0, x1, y1 = rec["mediabox"]
    rot = rec.get("rotate", 0)
    if rot == 90:
        ctm = (0, -1, 1, 0, -y0, x1)
    elif rot == 180:
        ctm = (-1, 0, 0, -1, x1, y1)
    elif rot == 270:
        ctm = (0, 1, -1, 0, y1, -x0)
    else:
        ctm = (1, 0, 0, 1, -x0, -y0)
    a0, b0, a1, b1 = apply_matrix_rect(ctm, (x0, y0, x1, y1))
    return (0, 0, abs(a0 - a1), abs(b0 - b1))


def read(path: str, pages, ink: bool):
    """{pairs, links, bands, crop} from pdfread, or ReaderUnavailable."""
    from pdfdrill_pdfminer.layout import LTPage
    from pdfreader.docmodel_six import LinkNode

    pairs, links, bands, crop = [], {}, {}, {}
    page = seen = recs = stack = nameless = None
    pageno, gi = 0, 0
    for r in _records(path, pages):
        t = r.get("t")
        if t == "page":
            pageno += 1
            pno = r["page"]
            page = LTPage(pageno, _page_box(r))
            stack = [page]
            seen, recs, gi = {}, ([] if ink else None), 0
            nameless = None
            from pdfreader.docmodel_six import _crop_in_layout_frame
            cb = r.get("cropbox") or r["mediabox"]
            crop[pno] = _crop_in_layout_frame(cb, r["mediabox"],
                                              r.get("rotate", 0))
            found = []
            for lk in r.get("links") or []:
                rect = lk["rect"]
                found.append(LinkNode(
                    rect=(min(rect[0], rect[2]), min(rect[1], rect[3]),
                          max(rect[0], rect[2]), max(rect[1], rect[3])),
                    uri=lk.get("uri"),
                    dest=_dest(lk.get("dest"))))
            if found:
                links[pno] = found
            ys = sorted({round(y, 2) for y in r.get("line_starts") or []},
                        reverse=True)
            bands[pno] = [0.5 * (a + b) for a, b in zip(ys, ys[1:])]
        elif t == "glyph":
            if _hidden_by_clip(r):
                continue
            c = _char(r)
            # A CID TRUETYPE FONT WITH NO UNICODE AND NO NAMES is read by the standard glyph order where its widths
            # allow (`ttf_order`); loaded once per page, and only when such a glyph comes
            if c._text.startswith("(cid:") and not c.glyphname:
                if nameless is None:
                    from pdfreader.ttf_order import page_fonts
                    nameless = page_fonts(path, pno - 1)
                u = nameless.get(r["font"], {}).get(c.cid)
                if u:
                    c._text = u
            stack[-1].add(c)
            key = (round(c.matrix[4], 1), round(c.matrix[5], 1), c._text)
            if key not in seen:
                seen[key] = gi
            gi += 1
            if recs is not None:
                # `ink2` (pdf2mmd3 f2830b9): the box of a glyph whose font
                # kind has no `ink` (CID, TrueType, Type 3, the 14 standard
                # fonts), with `ink2_src` naming the kind; `ink` wins where
                # both could be
                ib = r.get("ink") or r.get("ink2")
                src = None if r.get("ink") else r.get("ink2_src")
                why = None if ib else r.get("ink_why")
                if why == _NO_OUTLINE and r.get("ink_name"):
                    # inkboxes names the glyph in this one reason
                    why = f"the font program states no outline for {r['ink_name']!r}"
                recs.append({
                    "ink_reason": why,
                    "name": r.get("ink_name"),
                    "font": c.fontname.split("+")[-1],
                    "ink": tuple(ib) if ib else None,
                    "ink_src": src,
                    "pdfminer": c.bbox,
                    "size": c.size,
                    "base": c.matrix[5],
                    "cid": c.cid,
                    "render_mode": c.render_mode,
                })
        elif t == "path":
            stack[-1].add(_path(r))
        elif t == "image":
            stack[-1].add(_image(r))
        elif t == "form":
            from pdfdrill_pdfminer.layout import LTFigure
            f = LTFigure.__new__(LTFigure)
            f.name, f.matrix, f.groups, f._objs = (
                r.get("name"), tuple(r.get("matrix") or ()), None, [])
            _bbox(f, r.get("bbox") or (0, 0, 0, 0))
            stack[-1].add(f)
            stack.append(f)
        elif t == "form_end":
            stack.pop()
        elif t == "end":
            # NO analyze (coordinator, 2026-11-29): the build reads nothing of
            # pdfminer's text-box grouping but the walk order it gives the
            # glyphs, and that order only numbered the deferred glyphs' ids.
            # Measured on the 24 extracts: without it every field of every
            # line is identical except deferred_glyphs ids, and a glyph's id
            # is now its record's own `n` (contracts/region.md). Measured on
            # the 24 pages: mean 5.99 -> 5.22 s per page (median 5.08 -> 4.57).
            pairs.append((page, seen, recs) if ink else (page, seen))
    return {"pairs": pairs, "links": links, "bands": bands, "crop": crop}


def _dest(d):
    """`docmodel_six._dest_text`'s form: the name, or [page, x, y] as JSON."""
    if d is None or isinstance(d, str):
        return d

    def num(v):
        if v is None or isinstance(v, bool):
            return v
        return int(v) if float(v).is_integer() else float(v)

    return json.dumps([d[0]] + [num(v) for v in d[1:3]])
