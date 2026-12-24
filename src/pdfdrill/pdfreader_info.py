"""pdfreader_info -- what a PDF says about itself, from `pdfreader --info` (T-0211, DESIGN D-13).

pdfdrill read a PDF's own declarations with Poppler: `pdfinfo` (metadata, page sizes, named destinations), `pdffonts`
(the font list) and `pdfimages -list` (the image XObjects). D-13 moves that reading into pdfreader: one `--info`
call answers all three, read by its `lib/pdf` (on a 475-page book 1.4 s against 5.5 s for the three tools).

The parsers that read Poppler's text stay as they are. `answer(argv)` takes the command a site used to run and
returns the text Poppler would have printed, written from the one `--info` reading; a flag this module does not
answer returns None. Where pdfreader is missing or cannot read the file, the command runs under Poppler after one
stderr line saying so, and `doctor` names the fallback. Measured against Poppler by pdfbench (pdfreaderV
tests/t1/t0211-fields.py, 28 board documents) and by pdfreader-8b (400 library PDFs: dests and fonts identical, images
on 6,272 of 6,442 pages).

Where the program comes from, in this order (the same order `gd3.home()` uses):
1. `PDFDRILL_PDFREADER`, the path of the binary;
2. `pdfreader` on PATH;
3. `pdfreader_bin` in ~/.config/pdfdrill/config.json;
4. the release copy `~/pdfreader/build/release/pdfreader`, which pdfreader's own `make` never writes: it is replaced
   only by a clean build of a pushed commit (pdfreader-f2, 2026-12-23);
5. a built `~/pdfreader/build/pdfreader`, the development build, which `make` rewrites whenever a source changes
   (it changed under two censuses in one afternoon), so it is the last resort.
`PINNED` is the trunk commit the emulation was measured against.

Differences from Poppler a reader of this text sees: dates are ISO 8601 (`pdfinfo -isodates`) whatever the flags; a
named destination list is in page order, as `pdfinfo -dests` prints it; an image's `size` and `ratio` columns are `-`
(the stream length is not in the reading); a soft mask's row repeats its image's size; inline images follow the page's
XObject images rather than standing in paint order among them.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

#: the pdfreader trunk commit this module was measured against (coordinator, 2026-12-21)
PINNED = "ad4a3a5"
#: the pdfreader commit whose readings the born-digital lane was measured on: the release r-f24b6a4 (static), on the
#: board, judge inkdrill 9831767 (drillgroup dd587f06, results/board.md "State 191", 2026-12-24), against r-eecd17b:
#: formulas exact board 14 -> 15/45, heldout 70 -> 74/250, heldout2 15 -> 16/36, heldout5 16 -> 17/47; residual
#: medians board 0.0170 -> 0.0087, heldout 0.0281 -> 0.0263, heldout2 0.0169 -> 0.0076; 4 heldout rows worse. The
#: census on 305 outside pages (n9): 1134 displays and 10648 inline merged against the glyph reader's 1144 and 9147,
#: at 0.26 s a page. Before: e08e95e (two-reader census, 87 outside pages, 2026-12-23). A reading from any other
#: commit is served, and the model report says it was not measured
MEASURED_READER = "f24b6a4"
#: the release copy next to the user's home: replaced only by a clean build of a pushed commit
RELEASE = Path.home() / "pdfreader" / "build" / "release" / "pdfreader"
#: the development build beside it, rewritten by every `make`; tests point both elsewhere
SIBLING = Path.home() / "pdfreader" / "build" / "pdfreader"

_CACHE: dict = {}
_SAID: set = set()


def say_fallback(why: str) -> None:
    """One stderr line per process and reason: while T-0211 runs, a missing or failing pdfreader falls back to Poppler,
    and says so (coordinator, 2026-12-21)."""
    if why in _SAID:
        return
    _SAID.add(why)
    print(f"pdfdrill: {why}; falling back to Poppler for what the PDF declares", file=sys.stderr)


def _exe(p: Path) -> bool:
    return p.is_file() and os.access(p, os.X_OK)


def binary() -> "Path | None":
    env = os.environ.get("PDFDRILL_PDFREADER", "")
    if env:
        p = Path(env).expanduser()
        return p if _exe(p) else None
    w = shutil.which("pdfreader")
    if w:
        return Path(w)
    cfg = str(config.get("pdfreader_bin", "") or "")
    if cfg:
        p = Path(cfg).expanduser()
        return p if _exe(p) else None
    for p in (RELEASE, SIBLING):
        if _exe(p):
            return p
    return None


def why_unavailable() -> str:
    if binary() is not None:
        return ""
    return ("pdfreader not found: none declared and no ~/pdfreader/build/release/pdfreader or built "
            "~/pdfreader/build/pdfreader. Setup: build the pdfreader "
            "trunk (`make` in ~/pdfreader), or name the binary as `pdfreader_bin` in ~/.config/pdfdrill/config.json "
            "or in PDFDRILL_PDFREADER.")


def info(pdf, timeout: float = 300.0) -> "dict | None":
    """The `info` object of `pdfreader --info <pdf>`, or None when the program is missing or the PDF is not read.
    One call per file and version of it."""
    pdf = Path(pdf)
    b = binary()
    if b is None:
        return None
    try:
        st = pdf.stat()
    except OSError:
        return None
    key = (str(pdf.resolve()), st.st_size, st.st_mtime_ns, str(b))
    if key in _CACHE:
        return _CACHE[key]
    got = None
    try:
        p = subprocess.run([str(b), "--info", str(pdf)], capture_output=True, text=True, errors="replace",
                           timeout=timeout)
        d = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
        if d.get("status") == "read" and isinstance(d.get("info"), dict):
            got = d["info"]
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        got = None
    _CACHE[key] = got
    return got


def _num(v) -> str:
    return f"{float(v):g}" if v is not None else "0"


def _yn(v) -> str:
    return "yes" if v else "no"


def _paper(w, h) -> str:
    """Poppler's paper name after a page size (pdfinfo.cc): letter, else A0-A6, each within 1 pt either way round."""
    try:
        w, h = float(w), float(h)
    except (TypeError, ValueError):
        return ""
    if (abs(w - 612) < 1 and abs(h - 792) < 1) or (abs(w - 792) < 1 and abs(h - 612) < 1):
        return " (letter)"
    h_iso = 2 ** 0.25 * 7200 / 2.54
    w_iso = h_iso / 2 ** 0.5
    for i in range(7):
        if (abs(w - w_iso) < 1 and abs(h - h_iso) < 1) or (abs(w - h_iso) < 1 and abs(h - w_iso) < 1):
            return f" (A{i})"
        h_iso, w_iso = w_iso, w_iso / 2 ** 0.5
    return ""


def _page_lines(pages: list, first: int, last: int) -> list:
    out = []
    for pg in pages:
        if first <= pg["page"] <= last:
            out.append(f"Page {pg['page']:4d} size:  {_num(pg.get('width'))} x {_num(pg.get('height'))} pts"
                       + _paper(pg.get('width'), pg.get('height')))
            out.append(f"Page {pg['page']:4d} rot:   {int(pg.get('rotate') or 0)}")
    return out


def pdfinfo_text(inf: dict, first: "int | None" = None, last: "int | None" = None) -> str:
    """`pdfinfo [-isodates] [-f first -l last]`'s text."""
    md = inf.get("metadata") or {}
    rows = []
    for label, key in (("Title", "title"), ("Subject", "subject"), ("Keywords", "keywords"), ("Author", "author"),
                       ("Creator", "creator"), ("Producer", "producer"), ("CreationDate", "creation_date"),
                       ("ModDate", "mod_date")):
        if md.get(key):
            rows.append((label, str(md[key])))
    rows += [("Tagged", _yn(inf.get("tagged"))), ("Form", str(inf.get("form") or "none")),
             ("Pages", str(inf.get("pages") or 0)), ("Encrypted", _yn(inf.get("encrypted")))]
    pages = inf.get("page_list") or []
    out = [f"{label + ':':<16} {val}" for label, val in rows]
    if first is not None or last is not None:
        out += _page_lines(pages, first or 1, last or (inf.get("pages") or 0))
    elif pages:
        p1 = pages[0]
        out.append(f"{'Page size:':<16} {_num(p1.get('width'))} x {_num(p1.get('height'))} pts"
                   + _paper(p1.get('width'), p1.get('height')))
        out.append(f"{'Page rot:':<16} {int(p1.get('rotate') or 0)}")
    out += [f"{'File size:':<16} {inf.get('file_size') or 0} bytes", f"{'Optimized:':<16} {_yn(inf.get('linearized'))}",
            f"{'PDF version:':<16} {inf.get('version') or ''}"]
    return "\n".join(out) + "\n"


def dests_text(inf: dict) -> str:
    """`pdfinfo -dests`'s text, in page order."""
    out = ["Page  Destination                 Name"]
    for d in sorted(inf.get("dests") or [], key=lambda d: d.get("page") or 0):
        # Poppler prints the point rounded to whole points
        x = f"{round(float(d['x'])):4d}" if d.get("x") is not None else "null"
        y = f"{round(float(d['y'])):4d}" if d.get("y") is not None else "null"
        z = _num(d.get("zoom")) if d.get("zoom") is not None else "null"
        out.append(f"{d.get('page') or 0:4d} [ {d.get('kind') or 'XYZ':<4} {x:>4} {y:>4} {z:<9} ] \"{d.get('name', '')}\"")
    return "\n".join(out) + "\n"


def pdffonts_text(inf: dict) -> str:
    """`pdffonts`'s table."""
    out = ["name                                 type              encoding         emb sub uni object ID",
           "------------------------------------ ----------------- ---------------- --- --- --- ---------"]
    for f in inf.get("fonts") or []:
        obj = f.get("object")
        out.append(f"{f.get('name') or '[none]':<36} {f.get('type') or '':<17} {f.get('encoding') or '':<16} "
                   f"{_yn(f.get('embedded')):<3} {_yn(f.get('subset')):<3} {_yn(f.get('to_unicode')):<3} "
                   f"{obj if obj is not None else 0:>6} {0:>2}")
    return "\n".join(out) + "\n"


_COMPONENTS = {"gray": 1, "rgb": 3, "cmyk": 4, "index": 1, "icc": 3, "sep": 1, "devn": 1, "lab": 3}


def pdfimages_list_text(inf: dict, first: "int | None" = None, last: "int | None" = None) -> str:
    """`pdfimages -list [-f first] [-l last]`'s table."""
    out = ["page   num  type   width height color comp bpc  enc interp  object ID x-ppi y-ppi size ratio",
           "--------------------------------------------------------------------------------------------"]
    num = 0
    lo, hi = first or 1, last or (inf.get("pages") or 0)
    for pg in inf.get("page_list") or []:
        if not lo <= pg["page"] <= hi:
            continue
        for im in pg.get("images") or []:
            color = im.get("color") or "-"
            rows = [(im.get("type") or "image", color, _COMPONENTS.get(color, 1), im.get("bpc") or 1)]
            if im.get("smask"):                         # Poppler lists the soft mask as a row of its own
                rows.append(("smask", "gray", 1, 8))
            for typ, col, comp, bpc in rows:
                out.append(f"{pg['page']:4d} {num:5d} {typ:<7} {im.get('width_px') or 0:5d} "
                           f"{im.get('height_px') or 0:5d}  {col:<5} {comp:3d} "
                           f"{bpc:3d}  {im.get('enc') or 'image':<5}  no  {im.get('object') or 0:7d} {0:2d} "
                           f"{int(round(im.get('x_ppi') or 0)):5d} {int(round(im.get('y_ppi') or 0)):5d}     -    -")
                num += 1
        inline = pg.get("inline")
        if inline is None:                                   # before trunk ad4a3a5: counted, not described
            inline = [{}] * int(pg.get("inline_images") or 0)
        for im in inline:
            comps = int(im.get("comps") or 1)
            color = {1: "gray", 3: "rgb", 4: "cmyk"}.get(comps, "-") if im.get("type") != "stencil" else "-"
            out.append(f"{pg['page']:4d} {num:5d} {im.get('type') or 'image':<7} {im.get('width_px') or 0:5d} "
                       f"{im.get('height_px') or 0:5d}  {color:<5} {comps:3d} {im.get('bpc') or 1:3d}  image  no   "
                       f"[inline]   {int(round(im.get('x_ppi') or 0)):5d} {int(round(im.get('y_ppi') or 0)):5d}     -    -")
            num += 1
    return "\n".join(out) + "\n"


def _range(args: list) -> "tuple[int | None, int | None]":
    first = last = None
    for i, a in enumerate(args[:-1]):
        if a == "-f":
            first = int(args[i + 1])
        elif a == "-l":
            last = int(args[i + 1])
    return first, last


def answer(cmd: list, timeout: float = 300.0) -> "str | None":
    """The text `cmd` (a `pdfinfo`, `pdffonts` or `pdfimages -list` argv) printed under Poppler, written from the
    pdfreader reading. Where pdfreader is missing or cannot read the file, `cmd` runs under Poppler, after one stderr
    line that says so. None for a command this module does not answer, and when neither can."""
    if not cmd:
        return None
    tool, args = Path(str(cmd[0])).name, [str(a) for a in cmd[1:]]
    if not args:
        return None
    flags = [a for a in args[:-1] if a.startswith("-")]
    if tool == "pdfinfo":
        if set(flags) - {"-isodates", "-f", "-l", "-dests"}:
            return None
    elif tool == "pdffonts":
        if flags:
            return None
    elif tool == "pdfimages":
        if "-list" not in flags or set(flags) - {"-list", "-f", "-l"}:
            return None
    else:
        return None
    inf = info(args[-1], timeout=timeout)
    if inf is None:
        say_fallback(why_unavailable().split(":")[0] if binary() is None else "pdfreader could not read a PDF")
        return poppler(cmd, timeout)
    if tool == "pdffonts":
        return pdffonts_text(inf)
    first, last = _range(args)
    if tool == "pdfimages":
        return pdfimages_list_text(inf, first, last)
    if "-dests" in flags:
        return dests_text(inf)
    return pdfinfo_text(inf, first, last)


def words(pdf, timeout: float = 300.0) -> "dict | None":
    """`pdfreader --words FILE`: the text layer's pages, each with its words and their boxes in points; None when
    pdfreader is missing or does not read the file. Nothing is written."""
    b = binary()
    if b is None:
        return None
    try:
        p = subprocess.run([str(b), "--words", str(Path(pdf).resolve())], capture_output=True, text=True,
                           errors="replace", timeout=timeout, cwd=str(Path(pdf).resolve().parent))
        res = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    return res if res.get("status") == "read" and isinstance(res.get("page_list"), list) else None


def poppler(cmd: list, timeout: float = 300.0) -> "str | None":
    """`cmd` run under Poppler, as the sites did before T-0211: stdout, or None when the tool is missing or fails."""
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None
