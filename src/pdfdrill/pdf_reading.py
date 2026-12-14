"""
PDF-reading primitives — parity with the Claude.ai `pdf-reading` skill, but
**file-based**: every result lands in the sidecar (page images, extracted
attachments/images, form-field + table JSON), not in an LLM context window.

The skill's tools, each wrapped here so a `pdfdrill` command can drive it and
return prose pointing at the written files:

  * rasterize a page → PNG          (`gs`, the only rasterizer) — visual inspection
  * list / extract attachments      (`pdfdetach` + pypdf)   — embedded files
  * read interactive form fields    (pypdf)                 — AcroForm values
  * extract embedded raster images  (`pdfimages`)           — image bytes to disk
  * extract tables                  (pdfplumber)            — keyless, offline

All wrappers degrade gracefully (a clear message, no raise) when their tool/lib
is missing. Pure helpers (page-spec parsing, pdfdetach/pdfimages output parsing)
are unit-tested without touching a real PDF.
"""
from __future__ import annotations

import concurrent.futures as cf
import tempfile

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

class NotAPDF(Exception):
    """The file is not a PDF. Carries a one-line, human-readable diagnosis."""


#: poppler tolerates junk before the header, so we look for `%PDF` within the
#: first KB rather than demanding it at byte 0 — one real book in this library
#: starts `\n\n%PDF-1.4` and reads perfectly.
_PDF_SNIFF_BYTES = 1024


def pdf_header_problem(path) -> "str | None":
    r"""None when the file looks like a PDF, else one line saying what it is.

    842 — CHECK THE HEADER BEFORE SHELLING OUT. A failed download keeps the
    name it was saved under, so a `.pdf` is not a PDF just because of its
    extension, and every tool downstream reports the consequence instead of the
    cause: `pdfinfo` says "Couldn't open file", the abstract search says "no
    abstract block detected", and the document is recorded as a paper that
    happens to have no abstract. Measured in this library: 30 doc folders whose
    main `.pdf` had no header — 24 HTML error pages (`410 Gone`, a Cloudflare
    challenge, an XHTML landing page), a 9-byte file containing `not found`, a
    92-byte `Bad token #1: …`, and a 0-byte stub beside a half-downloaded
    `.pdf.part`. One of them nearly cost a MathPix conversion of an error page.

    The diagnosis names what the file ACTUALLY is, because "not a PDF" sends a
    reader looking for a parser bug while "an HTML error page (410 Gone)" sends
    them to re-download.
    """
    from pathlib import Path as _P
    f = _P(path)
    try:
        size = f.stat().st_size
    except OSError as e:
        return f"cannot be read ({e.strerror})"
    if size == 0:
        part = next(iter(sorted(f.parent.glob(f"{_glob_escape(f.stem)}*.pdf.part"))), None)
        extra = (f" — an interrupted download is beside it ({part.name})"
                 if part is not None else "")
        return f"is EMPTY (0 bytes){extra}"
    try:
        with open(f, "rb") as fh:
            head = fh.read(_PDF_SNIFF_BYTES)
    except OSError as e:
        return f"cannot be read ({e.strerror})"
    if b"%PDF" in head:
        return None
    low = head.lower()
    if b"<html" in low or b"<!doctype html" in low:
        import re as _re
        m = _re.search(rb"<title>([^<]{1,80})</title>", head, _re.I)
        what = m.group(1).decode("utf-8", "replace").strip() if m else "no title"
        return (f"is an HTML page, not a PDF ({what}) — the download returned a "
                f"web page and it was saved under a .pdf name")
    text = head[:120].decode("utf-8", "replace").replace("\n", " ").strip()
    if size < 4096:
        return (f"is {size} bytes and has no %PDF header — it begins {text!r}, "
                f"so the download failed and the error was saved as the file")
    return (f"has no %PDF header in its first {_PDF_SNIFF_BYTES} bytes — "
            f"it begins {text[:60]!r}")


def _glob_escape(s: str) -> str:
    import glob as _g
    return _g.escape(s)


def parse_pages(spec: Optional[str], total: Optional[int] = None) -> Optional[list[int]]:
    """Parse a page spec into a sorted unique page list (1-based). `None`/"all"
    → None (meaning *all pages*). Accepts "N", "N-M", and comma lists
    ("1,3,5-8"). Clamps to `total` when given."""
    if spec is None or spec.strip().lower() in ("", "all"):
        return None
    out: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.update(range(min(a, b), max(a, b) + 1))
        elif part.isdigit():
            out.add(int(part))
    pages = sorted(p for p in out if p >= 1 and (total is None or p <= total))
    return pages or None


def parse_pdfdetach_list(text: str) -> list[dict[str, Any]]:
    """Parse `pdfdetach -list` output → [{index, name}]. The first line is
    "N embedded files"; each subsequent line is "<i>: <filename>"."""
    out = []
    for row in text.splitlines():
        m = re.match(r"\s*(\d+):\s*(.+?)\s*$", row)
        if m:
            out.append({"index": int(m.group(1)), "name": m.group(2)})
    return out


def filter_real_images(files: list[Path], min_bytes: int = 1024) -> tuple[list[Path], int]:
    """Drop tiny/empty extracted images (the skill's gotcha: masks / transparency
    / decorative layers). Returns (kept, n_dropped)."""
    kept = [f for f in files if f.stat().st_size >= min_bytes]
    return kept, len(files) - len(kept)


# ---------------------------------------------------------------------------
# 1. Rasterize pages (Ghostscript) → PNG files for visual inspection
# ---------------------------------------------------------------------------

# Ghostscript is the ONLY rasterizer (no pdftoppm/fitz fallback): the downstream
# layers (OCR, vision, GNN layout, image-locate, …) all need consistent high-res
# input, and measured OCR/vision fidelity is far higher at gs-400 (94.9%, best
# 98.3%) than poppler/fitz (fitz-300 82.0%, fitz-180 73.8%) — only gs reads
# umlauts ("Geschäftsführer") correctly. Every raster task renders at >= 400 DPI.
RASTER_MIN_DPI = 400

#: `rasterize` writes the page number into the filename so a caller can read it
#: back. ONE rule for parsing it, because three callers had their own and the
#: one that did not parse at all cropped from whatever page sorted first.
_PAGE_IN_NAME = re.compile(r"page-(\d+)\.")


def page_of(path) -> "int | None":
    """The page number `rasterize` wrote into this filename, or None."""
    m = _PAGE_IN_NAME.search(Path(path).name)
    return int(m.group(1)) if m else None


def gs_binary() -> Optional[str]:
    """The Ghostscript executable, or None."""
    return (shutil.which("gs") or shutil.which("gswin64c")
            or shutil.which("gswin32c"))


def apt_install_command(*packages: str) -> str:
    """The apt line that runs HERE: a sandbox is often root without `sudo`, and its package list is empty until
    `apt-get update` (a Claude.ai chat was given `sudo apt-get install ghostscript` and gave up, 2026-12-14)."""
    root = hasattr(os, "geteuid") and os.geteuid() == 0
    sudo = "" if root or not shutil.which("sudo") else "sudo "
    return f"{sudo}apt-get update; {sudo}apt-get install -y {' '.join(packages)}"


def gs_missing_message() -> str:
    """What to do about a missing Ghostscript: the one command, and that the work goes on without it."""
    script = Path(__file__).resolve().parents[2] / "bootstrap.sh"
    command = f"bash {script} --required" if script.is_file() else apt_install_command("ghostscript")
    return ("Ghostscript (gs) is not installed; pdfdrill makes every page image with it.\n"
            f"  DO THIS NOW (about a minute):  {command}\n"
            "  If that cannot reach the package servers, DO NOT STOP: text, formulas, tables and the Markdown are "
            "complete without Ghostscript, only the page images are missing. Tell the user to allow "
            "archive.ubuntu.com and security.ubuntu.com in the sandbox's network settings.")


def _require_gs() -> str:
    gs = gs_binary()
    if not gs:
        raise RuntimeError(gs_missing_message())
    return gs


# Ghostscript rendering parallelism. `-dNumRenderingThreads` only takes effect
# when gs renders the page in BANDS — by default the whole page fits one band and
# the threads have nothing to divide. Measured, 6 pages at 400 DPI:
#
#   default (one band, no threads)        3.44s
#   -dNumRenderingThreads=8 alone         3.17s   (~8%, near noise)
#   banded (-dMaxBitmap=8M) + threads=8   2.76s   (20%)
#   banded alone                          3.45s   (nothing)
#
# So they are a PAIR; either alone is close to pointless. gs sits on the critical
# path of every raster route (inspect, OCR, vision, eqblobs), and the invocation
# used to be duplicated across three call sites with none of them threaded.
#: Never more than this many gs processes however big the machine is: above 16
#: the sharding measurement below flattens and the memory per process stops
#: paying for itself.
_WORKER_CAP = 16


def render_cores() -> int:
    """The cores THIS PROCESS may use -- not the machine's.

    `os.cpu_count()` reports the box. A run pinned with `taskset -c 8-15` still
    read 16 here, so pinning pdfdrill did not make pdfdrill smaller and the
    drillgroup core split could not be enforced from outside it.
    """
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):            # not Linux
        return max(1, os.cpu_count() or 1)


def _env_cap(name: str, value: int) -> int:
    """An override may only LOWER the budget -- a cap that can be raised is not
    a cap. Junk is ignored rather than taken: gs is on the critical path of
    every raster route, so a typo in a shell export must not stop the render.
    """
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return value
    try:
        want = int(raw)
    except ValueError:
        return value
    return max(1, min(value, want)) if want > 0 else value


def render_plan(pages: int) -> "tuple[int, int]":
    """(gs processes, rendering threads each), product <= `render_cores()`.

    ONE decision for both halves. They used to be two module constants,
    `RENDER_WORKERS` and `RENDER_THREADS`, each defensible alone and never
    multiplied by anybody: 16 x 16 = 256 rendering threads on 16 cores for a
    single `rasterize` call. The owner saw it as "more than 16 gs at once"; one
    `pdfdrill evidence` crop pass was measured at 241 gs processes and load 137.

    The budget goes to WORKERS first, because the measurement below says
    sharding is the 6.3x lever and `-dNumRenderingThreads` pays about 20% on
    text pages. When there are fewer pages than cores the remainder goes to
    threads instead of being wasted -- a one-page render is still one process
    with every core, which is the case the old constants got right by accident.
    """
    cores = render_cores()
    workers = _env_cap("PDFDRILL_GS_WORKERS",
                       max(1, min(cores, max(1, int(pages or 1)), _WORKER_CAP)))
    threads = _env_cap("PDFDRILL_GS_THREADS", max(1, cores // workers))
    return workers, threads
_BAND_BITMAP = 8_000_000          # force banding so the threads have work


def gs_render_args(threads: "int | None" = None) -> list[str]:
    """The shared gs RENDERING flags — threads + banding, nothing else.

    Deliberately carries no device, resolution, page range or output path: those
    belong to the call site, and a helper that set them would silently override
    a caller's choice.

    `threads=None` means "this process is the only gs", so it takes the whole
    affinity budget -- `eqblobs` calls it that way for its single render. A
    sharded caller passes the count from `render_plan`, so that the product of
    processes and threads is decided in exactly one place.
    """
    if threads is None:
        threads = render_plan(1)[1]
    return [f"-dMaxBitmap={_BAND_BITMAP}",
            f"-dNumRenderingThreads={max(1, int(threads))}"]



# What the page is FOR decides the device. Measured, 8 pages at 400 DPI of the
# 110-page handbook — render, then read into numpy:
#
#     device     render     read    total   MB/8pp
#     png16m      2362m     875m    3236m      2.9
#     pnggray     1060m     260m    1319m      1.7
#     pgmraw       323m      89m     413m    118.0
#
# 7.8x from png16m to pgmraw, and half of it is not the encoder: dropping RGB
# for grayscale is 2.5x on its own, and analysis never wanted colour. The other
# half is the PNG round trip, which only earns its keep if someone looks at the
# file. The price is the last column — 14.75 MB/page — so raw output must be
# streamed (see `stream_pages`), never written a document at a time.
_DEVICE = {"jpg": "jpeg", "png": "png16m", "pgm": "pgmraw"}


def _gs_base(gs: str, dpi: int, ext: str, *, gray: bool = False,
             use_cropbox: bool = False,
             threads: "int | None" = None) -> list[str]:
    device = _DEVICE.get(ext, "png16m")
    if gray and device == "png16m":
        device = "pnggray"
    base = [gs, "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER",
            *gs_render_args(threads),
            f"-sDEVICE={device}", f"-r{max(int(dpi), RASTER_MIN_DPI)}"]
    # 654 — `use_cropbox=True` renders the page's CropBox, not its MediaBox.
    # A page with no declared CropBox has CropBox == MediaBox, so this is a
    # byte-identical no-op there (measured: gilmore page 1 and pdfdrill's own
    # report.pdf, both equal-box, `cmp` clean with and without the flag).
    # Opt-in, not the default, because every OTHER raster consumer (OCR,
    # vision, inspect, image extraction, eqblobs' own ink-blob pass) has never
    # assumed anything about CropBox and a blanket flip is more surface than
    # this defect needs; see report_tex.render_crops / refine.scan_crop for
    # the two callers that DO need it (they map MathPix's own page-image
    # pixels, which are drawn from the CropBox, onto this raster).
    if use_cropbox:
        base.append("-dUseCropBox")
    return base + (["-dJPEGQ=95"] if ext == "jpg" else [])


# Ghostscript is single-threaded PER RENDER JOB, so extra cores only help by
# running several gs processes over DISJOINT page ranges. Measured on a 282-page
# scanned book, 32 pages at 400 DPI:
#
#     1 process, no threads      8.7s
#     1 process, threads=16      8.4s   (3% — intra-process threading does
#                                        essentially nothing on a scan)
#      4 processes               2.5s   3.5x
#      8 processes               1.6s   5.3x
#     16 processes               1.4s   6.3x
#
# So sharding is the real lever and `-dNumRenderingThreads` is the small one
# (it pays ~20% on TEXT pages, where banding gives the threads something to do).
#: Workers and threads are now ONE decision -- see `render_plan`, which is
#: given the page count because a shard that does not exist cannot use a core.


def _page_count(pdf: Path) -> int:
    """Page count via pdfinfo; 0 when it cannot be determined (caller returns [])."""
    try:
        out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True,
                             text=True, timeout=60).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    for line in (out or "").splitlines():
        if line.startswith("Pages:"):
            try:
                return int(line.split(":", 1)[1].strip())
            except ValueError:
                return 0
    return 0


def plan_shards(pages: "list[int]", workers: int) -> "list[list[int]]":
    """Split `pages` into at most `workers` CONTIGUOUS, balanced ranges.

    Contiguous because one gs call per shard means one PDF parse per shard;
    scattered pages would force a parse per page. Balanced so the slowest shard
    (which sets the wall time) is as small as possible. Never more shards than
    pages.
    """
    pages = sorted(set(pages))
    if not pages:
        return []
    # Maximal CONTIGUOUS runs first. A shard becomes one -dFirstPage..-dLastPage
    # range, so a shard spanning a gap renders the pages in between: [3, 7]
    # rendered 3,4,5,6,7 — three nobody asked for. The page numbers stayed
    # correct, which is exactly what made it easy to miss.
    runs: list[list[int]] = []
    for p in pages:
        if runs and p == runs[-1][-1] + 1:
            runs[-1].append(p)
        else:
            runs.append([p])
    w = max(1, min(workers, len(pages)))
    # Split the LONGEST run while there is a spare worker, so the slowest shard
    # (which sets the wall time) shrinks.
    while len(runs) < w:
        i = max(range(len(runs)), key=lambda k: len(runs[k]))
        if len(runs[i]) < 2:
            break
        half = len(runs[i]) // 2
        runs[i:i + 1] = [runs[i][:half], runs[i][half:]]
    return runs


def _render_shard(gs_base: "list[str]", pdf: Path, shard: "list[int]",
                  out_dir: Path, ext: str, pad: int) -> None:
    """Render one contiguous page range, then name the files by TRUE page number.

    gs restarts its `%d` output counter at 1 for EVERY invocation, so parallel
    shards sharing one output template silently overwrite each other — verified:
    two jobs of four pages left four files on disk instead of eight. Each shard
    therefore renders into its own directory and the results are moved into
    place afterwards.

    The output template is RELATIVE and gs runs with `cwd` set to that directory,
    so the only `%` gs ever parses is our own `%0Nd`. An absolute template put the
    caller's path through gs's format scanner, and a document downloaded by URL
    keeps its percent-escapes in the folder name (`%E2%80%8B…`): gs consumed them
    as specifiers, wrote no file, reported "Page drawing error" on stdout and
    exited **0** — a clean exit with an empty directory, which every caller read
    as "this document has no pages".
    """
    first, last = shard[0], shard[-1]
    out_dir.mkdir(parents=True, exist_ok=True)
    # ABSOLUTE input: gs runs with cwd set to the temp dir (see above), so a
    # relative pdf path — which is what a caller working inside the drill folder
    # passes — would no longer resolve.
    src_pdf = str(Path(pdf).resolve())
    with tempfile.TemporaryDirectory(dir=str(out_dir)) as td:
        proc = subprocess.run(
            gs_base + [f"-dFirstPage={first}", f"-dLastPage={last}",
                       f"-sOutputFile=s-%0{pad}d.{ext}", src_pdf],
            check=True, capture_output=True, timeout=1800, cwd=td)
        made = sorted(Path(td).glob(f"s-*.{ext}"))
        if not made:
            # Exit 0 is not evidence of output. gs explains itself on stdout.
            detail = (proc.stdout or b"").decode("utf-8", "replace").strip()[:400]
            raise RuntimeError(
                f"Ghostscript produced no image for pages {first}-{last} of "
                f"{pdf.name} (exit {proc.returncode})"
                + (f": {detail}" if detail else ""))
        for i, src in enumerate(made):
            src.replace(out_dir / f"page-{first + i:0{pad}d}.{ext}")



def rasterize(pdf: Path, out_dir: Path, *, pages: Optional[list[int]] = None,
              dpi: int = RASTER_MIN_DPI, fmt: str = "png",
              gray: bool = False, use_cropbox: bool = False) -> list[Path]:
    """Render pages to images via Ghostscript at >= 400 DPI (gs is the only
    rasterizer — see RASTER_MIN_DPI). `pages=None` → all pages. Files are named
    page-<N>.<ext> (N = actual page number) so callers can parse the page.
    Returns the written image paths (sorted). `dpi` is floored to 400; raises if
    gs is absent.

    `fmt="pgm"` renders raw grayscale (no encoder) for a consumer that only
    turns the page into numbers — 7.8x faster to produce and read, but 14.75
    MB/page, so prefer `stream_pages` over rasterizing a whole document raw.
    `gray=True` keeps PNG but drops colour (2.5x, half the bytes).

    `use_cropbox=True` (654) renders the CropBox rather than the MediaBox —
    what a PDF viewer shows, and what MathPix's own page image is. A page
    with no declared CropBox is unaffected (CropBox == MediaBox there); see
    `_gs_base`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    gs = _require_gs()
    ext = {"jpg": "jpg", "jpeg": "jpg", "pgm": "pgm"}.get(fmt, "png")
    pad = 4                                              # page-0001.png (sorts + parses)
    if pages is None:                                   # all pages
        pages = list(range(1, _page_count(pdf) + 1))
    if not pages:
        return []
    # The page count has to be known BEFORE the budget is split, so this is
    # deliberately after the resolution above: `render_plan` gives a one-page
    # render its cores as threads instead of starting one gs per core.
    workers, threads = render_plan(len(pages))
    base = _gs_base(gs, dpi, ext, gray=gray, use_cropbox=use_cropbox,
                    threads=threads)
    shards = plan_shards(pages, workers)
    if len(shards) == 1:
        _render_shard(base, pdf, shards[0], out_dir, ext, pad)
    else:
        with cf.ThreadPoolExecutor(max_workers=len(shards)) as ex:
            list(ex.map(lambda sh: _render_shard(base, pdf, sh, out_dir, ext, pad),
                        shards))
    # ONLY THE PAGES ASKED FOR, in page order. This used to return every
    # page-*.{ext} in `out_dir`, which is a different list whenever the
    # directory is shared between calls — and refine's `_pages` is shared by
    # every row of a run, and persists between runs. A caller that then took
    # `imgs[0]` cropped the LOWEST page number present at its own region's
    # coordinates: plausible-looking and wrong, and a measured 131 of 138 rows
    # of one document came from the wrong page that way (T-0024). `pages=None`
    # asked for all of them, so that caller sees no change except that a page
    # left behind by another document's run is no longer served as this one's.
    want = {int(n) for n in pages}
    made = [(page_of(f), f) for f in out_dir.glob(f"page-*.{ext}")]
    return [f for _n, f in sorted((n, f) for n, f in made if n in want)]


# One block of raw pages at 400 DPI: 16 x 14.75 MB = 236 MB peak. Small enough
# for any machine that runs gs, large enough that gs parses the PDF once per 16
# pages rather than once per page.
STREAM_BLOCK = 16


def stream_pages(pdf: Path, pages: "list[int]", *, dpi: int = RASTER_MIN_DPI,
                 fmt: str = "pgm", block: int = STREAM_BLOCK):
    """Yield `(page_number, path)` for each page, deleting each after the
    consumer moves on. Peak disk is one block, not the document.

    This is the shape raw output requires: a pgmraw page is 14.75 MB at 400
    DPI, so rasterizing the corpus's largest document (11232 pages) whole would
    be 165 GB. Rendering in blocks keeps gs's per-call PDF parse amortised
    while bounding what is on disk at any moment.

    The scratch directory is removed when the generator finishes OR is closed,
    so a caller that breaks out early — found its QR code on page 2 of 900 —
    leaves nothing behind.
    """
    pages = [int(p) for p in pages]
    if not pages:
        return
    td = tempfile.mkdtemp(prefix="pdfdrill-stream-")
    try:
        for i in range(0, len(pages), max(1, int(block))):
            chunk = pages[i:i + max(1, int(block))]
            made = rasterize(Path(pdf), Path(td), pages=chunk, dpi=dpi, fmt=fmt)
            by_page = {}
            for f in made:
                m = re.search(r"page-(\d+)\.", Path(f).name)
                if m:
                    by_page[int(m.group(1))] = Path(f)
            for n in chunk:
                f = by_page.get(n)
                if f is None:
                    continue                   # gs skipped it; the caller sees a gap
                try:
                    yield n, f
                finally:
                    try:
                        f.unlink()
                    except OSError:
                        pass
    finally:
        shutil.rmtree(td, ignore_errors=True)


def render_page(pdf: Path, page: int, out_png: Path, *,
                dpi: int = RASTER_MIN_DPI, use_cropbox: bool = False) -> Path:
    """Render ONE page to an exact PNG path via Ghostscript (>= 400 DPI). For
    callers that need a specific filename (image-locate, snip/vision crops).

    Goes through a relative template in a temp dir for the same reason as
    `_render_shard`: a caller path containing `%` is parsed by gs as a format
    specifier and silently yields no file (see that docstring).

    `use_cropbox` — see `rasterize`."""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    gs = _require_gs()
    with tempfile.TemporaryDirectory(dir=str(out_png.parent)) as td:
        proc = subprocess.run(
            _gs_base(gs, dpi, "png", use_cropbox=use_cropbox) + [f"-dFirstPage={page}",
            f"-dLastPage={page}", "-sOutputFile=s.png", str(Path(pdf).resolve())],
            check=True, capture_output=True, timeout=300, cwd=td)
        src = Path(td) / "s.png"
        if not src.exists():
            detail = (proc.stdout or b"").decode("utf-8", "replace").strip()[:400]
            raise RuntimeError(
                f"Ghostscript produced no image for page {page} of {pdf.name} "
                f"(exit {proc.returncode})" + (f": {detail}" if detail else ""))
        src.replace(out_png)
    return out_png


# ---------------------------------------------------------------------------
# 1b. MathPix pixel -> raster pixel (654)
# ---------------------------------------------------------------------------

def mathpix_to_raster(x: float, y: float, w: float, h: float, *,
                      raster_size: "tuple[int, int]",
                      mathpix_size: "tuple[float, float]"
                      ) -> "tuple[int, int, int, int] | None":
    """A MathPix pixel region `(x, y, w, h)` -> `(x0, y0, x1, y1)` on a raster
    of `raster_size`, GIVEN THAT the raster was rendered from the page's
    CropBox (`rasterize(..., use_cropbox=True)` / `render_page(...,
    use_cropbox=True)`) — which is what MathPix's own page image already is
    (measured 2026-09-09, gilmore-lie-groups p15: MathPix h/w 1.5089, CropBox
    h/w 1.5092, MediaBox h/w 1.4199 — MathPix matches the CropBox, not the
    MediaBox pdfdrill used to rasterize).

    Because the raster's origin now coincides with MathPix's own origin (both
    are the CropBox's top-left corner), the mapping needs no offset — only a
    per-axis scale, `raster_size[i] / mathpix_size[i]`. That is deliberately
    NOT one shared factor read off the width: `render_crops` did that
    (`s = raster_width / mathpix_width`, applied to both x and y) and it is
    only correct when the two images' aspect ratios agree. They are close
    here (1.5089 vs 1.5092 above) but not identical, and on a page whose
    CropBox is NOT proportional to MathPix's rounding a shared factor drifts
    further down the page — which is exactly how a five-line, 274px error
    grew from a page that "looked" only one line off nearer the top (654).

    Returns None when either MathPix dimension is falsy (nothing to scale
    against — refusing beats guessing) or when the resulting box is empty
    after clamping to the raster.
    """
    mw, mh = mathpix_size
    if not mw or not mh:
        return None
    rw, rh = raster_size
    sx, sy = rw / float(mw), rh / float(mh)
    x0, y0 = max(0, int(x * sx)), max(0, int(y * sy))
    x1, y1 = min(rw, int((x + w) * sx)), min(rh, int((y + h) * sy))
    if x1 <= x0 or y1 <= y0:
        return None
    return x0, y0, x1, y1


# ---------------------------------------------------------------------------
# 2. Attachments (pdfdetach + pypdf)
# ---------------------------------------------------------------------------

def render_regions(pdf: Path, dest: Path, want: dict, dims: dict, *,
                   dpi: int = 400, post=None, native: bool = False) -> tuple[int, int]:
    r"""Cut rectangles out of rasterized pages. Returns (rendered, skipped).

    836 — extracted from `report_tex.render_crops`, which was the only thing
    that knew how to turn a region into a picture. Seam 2 of the pdf2mmd
    integration spec needs the same operation for the glyph reader's LaTeX
    projection, which emits `http://localhost:8000/cropped/...` URLs where a
    compiled document needs files on disk. Two callers, one implementation:
    the alternative is a second rasterize-and-crop that gets the CropBox, the
    per-page scale or the resize wrong in its own way.

    `want` is {page: [(outfile, (x, y, w, h), tag), ...]} with the rectangle in
    the SAME pixel space as `dims[page]` — MathPix's page pixels for a MathPix
    model, `PX_PER_PT` points-scaled pixels for the glyph reader. `dims` is
    {page: (width, height)} in that space; a page missing from it never
    reaches here, because cropping it wrongly is worse than not cropping it.

    `native=True` keeps the crop at the raster's own resolution (dpi x
    page-size) instead of resizing it to the declared region pixels — the
    region may be declared in points while the raster is 400 dpi, and
    resizing to the declared size then throws away most of the ink (audit
    2026-12-04, EQLISTS finding 3). Default False: byte-identical to the old
    behaviour for every existing caller.

    `post(outfile, tag)` runs after each successful save — left-trimming and
    provenance bookkeeping belong to the caller, not to the cut.
    """
    from PIL import Image
    import shutil as _sh
    import re as _re
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    rendered = skipped = 0
    # ONE rasterize call for the pages actually needed. kohlhase-omdoc has 103
    # table rows; a Ghostscript run per row is 103 runs over ~40 pages.
    pages_dir = dest / "_pages"
    _sh.rmtree(pages_dir, ignore_errors=True)
    imgs = rasterize(pdf, pages_dir, pages=sorted(want), dpi=dpi,
                     use_cropbox=True)
    # PARSE the page out of the filename rather than zipping against the
    # request. rasterize globs its output directory, so a stale page left by a
    # crashed run would shift every pairing by one and crop each region from
    # its neighbour's page — plausible-looking and wrong.
    by_page = {}
    for f in (imgs or []):
        n = page_of(f)
        if n is not None:
            by_page[n] = f
    for page, jobs in want.items():
        src = by_page.get(page)
        if src is None:
            skipped += len(jobs)
            continue
        im = Image.open(src).convert("RGB")
        for out, (x, y, w, h), tag in jobs:
            box = mathpix_to_raster(x, y, w, h, raster_size=im.size,
                                    mathpix_size=dims[page])
            if box is None:
                skipped += 1
                continue
            cut = im.crop(box)
            if not native:
                cut = cut.resize((w, h), Image.LANCZOS)
            cut.save(out, quality=92)
            if post is not None:
                post(out, tag)
            rendered += 1
    # the rasterized pages are the largest thing this writes and nothing reads
    # them afterwards
    _sh.rmtree(pages_dir, ignore_errors=True)
    return rendered, skipped


def list_attachments(pdf: Path) -> tuple[list[dict[str, Any]], str]:
    """List embedded files. Prefer `pdfdetach -list`; fall back to pypdf's
    document-level attachments. Returns (items, source_used)."""
    if shutil.which("pdfdetach"):
        res = subprocess.run(["pdfdetach", "-list", str(pdf)],
                             capture_output=True, text=True, timeout=60)
        items = parse_pdfdetach_list(res.stdout)
        if items or "0 embedded files" in res.stdout:
            return items, "pdfdetach"
    # pypdf fallback (document-level EmbeddedFiles name tree)
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(pdf))
        names = list(getattr(reader, "attachments", {}) or {})
        return [{"index": i + 1, "name": n} for i, n in enumerate(names)], "pypdf"
    except Exception:
        return [], "none"


def extract_attachments(pdf: Path, out_dir: Path) -> list[Path]:
    """Save all embedded files to `out_dir` via `pdfdetach -saveall`."""
    if shutil.which("pdfdetach") is None:
        raise RuntimeError("pdfdetach (poppler-utils) not on PATH.")
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["pdfdetach", "-saveall", "-o", str(out_dir), str(pdf)],
                   check=True, capture_output=True, timeout=120)
    return sorted(p for p in out_dir.iterdir() if p.is_file())


# ---------------------------------------------------------------------------
# 3. Form fields (pypdf)
# ---------------------------------------------------------------------------

_FT_LABEL = {"/Tx": "text", "/Btn": "button/checkbox", "/Ch": "choice/dropdown",
             "/Sig": "signature"}


class FormFieldMismatch(RuntimeError):
    """A compiled PDF carries fewer AcroForm fields than the source declared."""


def assert_form_fields(pdf: Path, expected: int, *, context: str = "") -> int:
    """Build gate: the compiled `pdf` must carry exactly `expected` AcroForm
    fields. Returns the count; raises FormFieldMismatch otherwise.

    124 — hyperref's \\TextField / \\CheckBox produce NOTHING outside a
    \\begin{Form}...\\end{Form} environment, and say nothing about it. Measured
    here on a three-field fixture: dropping the two Form lines leaves pdflatex
    exiting 0, with 0 errors, writing a 13.8 KB PDF, and `read_form_fields`
    returning 0 fields and NO error. Both mentions of "form" in the log are
    incidental (`format=pdflatex`, "Key value format"). Every signal a caller
    would normally trust reports success.

    So a silent zero is the expected shape of this failure, and it cannot be
    caught downstream: an empty form is indistinguishable from a document that
    never had one. The count has to be asserted at BUILD time, against what the
    source declared, or not at all.

    `expected` is the number of field-producing commands in the source — count
    them there rather than deriving them from the PDF, which is the artefact
    under test.
    """
    fields, err = read_form_fields(pdf)
    got = len(fields)
    if err:
        raise FormFieldMismatch(
            f"{context or pdf.name}: cannot read AcroForm fields ({err}); "
            f"expected {expected}")
    if got != expected:
        names = ", ".join(str(f.get("name")) for f in fields) or "none"
        hint = ("  The usual cause is \\TextField/\\CheckBox outside a "
                "\\begin{Form}...\\end{Form} environment: hyperref emits "
                "nothing and does not warn." if got == 0 else "")
        raise FormFieldMismatch(
            f"{context or pdf.name}: expected {expected} AcroForm field(s), "
            f"found {got} ({names}).{hint}")
    return got


def read_form_fields(pdf: Path) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Read interactive AcroForm fields via pypdf. Returns (fields, error). Each
    field: {name, value, type, options}. Empty list + None error = no form."""
    try:
        from pypdf import PdfReader
    except Exception:
        return [], "pypdf not installed (`pip install pypdf`)."
    try:
        reader = PdfReader(str(pdf))
        raw = reader.get_fields()
    except Exception as e:
        return [], f"could not read form: {e}"
    if not raw:
        return [], None
    out = []
    for name, fld in raw.items():
        ft = fld.get("/FT") if hasattr(fld, "get") else None
        val = fld.get("/V") if hasattr(fld, "get") else None
        states = fld.get("/_States_") if hasattr(fld, "get") else None
        out.append({"name": str(name),
                    "value": "" if val is None else str(val),
                    "type": _FT_LABEL.get(str(ft), str(ft) if ft else "unknown"),
                    "options": [str(s) for s in states] if states else []})
    return out, None


# ---------------------------------------------------------------------------
# 4. Extract embedded raster images (pdfimages)
# ---------------------------------------------------------------------------

def extract_images(pdf: Path, out_dir: Path, *, pages: Optional[list[int]] = None,
                   original_format: bool = False) -> list[Path]:
    """Extract embedded raster image bytes to files with pdfimages. `pages` may
    bound a contiguous range (min..max). NOTE: vector charts are page operators,
    not image objects — they won't appear (rasterize the page instead)."""
    if shutil.which("pdfimages") is None:
        raise RuntimeError("pdfimages (poppler-utils) not on PATH.")
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir / "img"
    cmd = ["pdfimages", "-all" if original_format else "-png"]
    if pages:
        cmd += ["-f", str(min(pages)), "-l", str(max(pages))]
    cmd += [str(pdf), str(prefix)]
    subprocess.run(cmd, check=True, capture_output=True, timeout=300)
    return sorted(p for p in out_dir.iterdir() if p.is_file() and p.name.startswith("img"))


# ---------------------------------------------------------------------------
# 5. Tables (pdfplumber)  — keyless, offline
# ---------------------------------------------------------------------------

def table_has_text(entry: dict[str, Any]) -> bool:
    """A grid with fewer than two filled cells is a FIGURE FRAME the lattice
    strategy mistook for a table (nested boxes in architecture diagrams,
    possibly carrying one stray label), not a table."""
    filled = sum(1 for c in entry.get("cells", [])
                 if (c.get("text") or "").strip())
    return filled >= 2


def plausible_text_table(entry: dict[str, Any]) -> bool:
    """Gate for the text-strategy fallback: it must LOOK like a table — at
    least 3x3 and mostly filled — so a prose page never becomes a 70x1
    'table' (the text strategy happily segments running text)."""
    n_rows, n_cols = entry.get("n_rows", 0), entry.get("n_cols", 0)
    if n_rows < 3 or n_cols < 3:
        return False
    cells = entry.get("cells", [])
    filled = sum(1 for c in cells if (c.get("text") or "").strip())
    return filled >= 0.4 * n_rows * n_cols


# pdfplumber may collapse spaces ("Table2. Detailed…"), so \s* not \s+;
# Tabelle covers German documents.
_TABLE_CAPTION = re.compile(r"(?i)\btab(?:le|elle)\s*\d+\s*[.:]")
_TEXT_STRATEGY = {"vertical_strategy": "text", "horizontal_strategy": "text"}


def extract_tables(pdf: Path, *, pages: Optional[list[int]] = None
                   ) -> tuple[list[dict[str, Any]], Optional[str]]:
    """Extract tables with pdfplumber (`find_tables`, span-aware). Each table:
    {page, index, rows (naive matrix, compat), n_rows, n_cols, strategy,
     cells:[{row,col,row_span,col_span,text,region},…],   # value ONCE at its
     columns:[…], header_rows}                            # anchor + its range
    A merged header keeps its covered range instead of '' placeholders;
    `columns` are the flattened, linefeed-free header names per column.

    Two-strategy: the default LINES (lattice) pass first, dropping all-empty
    grids (figure-frame artifacts); on a page with a "Table N." caption but no
    usable lattice table (booktabs tables have no vertical rules), the TEXT
    strategy is tried, accepted only via `plausible_text_table`. Skips are
    reported in the second tuple element (informational, not an error)."""
    try:
        import pdfplumber
    except Exception:
        return [], "pdfplumber not installed (`pip install pdfplumber`)."
    from .table_structure import cells_from_plumber, column_headers, grid

    def _entry(tbl, pageno: int, strategy: str) -> dict[str, Any]:
        cells, n_rows, n_cols = cells_from_plumber(tbl)
        entry: dict[str, Any] = {
            "page": pageno, "index": 0,
            "rows": grid(cells, n_rows, n_cols),
            "n_rows": n_rows, "n_cols": n_cols, "strategy": strategy,
        }
        if cells:
            columns, header_rows = column_headers(cells, n_cols)
            entry.update(cells=cells, columns=columns, header_rows=header_rows)
        return entry

    out: list[dict[str, Any]] = []
    skipped_empty = 0
    try:
        with pdfplumber.open(str(pdf)) as doc:
            for pageno, page in enumerate(doc.pages, start=1):
                if pages and pageno not in pages:
                    continue
                page_tables = []
                for tbl in page.find_tables() or []:
                    e = _entry(tbl, pageno, "lines")
                    if table_has_text(e):
                        page_tables.append(e)
                    else:
                        skipped_empty += 1
                if not page_tables:
                    # booktabs-style tables have no vertical rules; only try
                    # the (noisy) text strategy where a caption says a table
                    # is actually on this page.
                    txt = page.extract_text() or ""
                    if _TABLE_CAPTION.search(txt):
                        for tbl in page.find_tables(_TEXT_STRATEGY) or []:
                            e = _entry(tbl, pageno, "text")
                            if plausible_text_table(e):
                                page_tables.append(e)
                for ti, e in enumerate(page_tables):
                    e["index"] = ti
                out.extend(page_tables)
    except Exception as e:
        return out, f"pdfplumber error: {e}"
    note = (f"skipped {skipped_empty} empty lattice grid(s) (figure-frame "
            f"artifacts)" if skipped_empty else None)
    return out, note


def tables_to_markdown(tables: list[dict[str, Any]]) -> str:
    """Render extracted tables as GitHub-flavoured markdown (one per table)."""
    blocks = []
    for t in tables:
        rows = t["rows"]
        if not rows:
            continue
        head = rows[0]
        md = ["| " + " | ".join(head) + " |",
              "| " + " | ".join("---" for _ in head) + " |"]
        for r in rows[1:]:
            r = r + [""] * (len(head) - len(r))
            md.append("| " + " | ".join(r[:len(head)]) + " |")
        blocks.append(f"**Table p{t['page']}.{t['index']}** "
                      f"({t['n_rows']}×{t['n_cols']}):\n" + "\n".join(md))
    return "\n\n".join(blocks)


_TABLES_HTML_CSS = """
body{font-family:sans-serif;margin:1.5em}
table{border-collapse:collapse;margin:1.5em 0}
caption{text-align:left;font-weight:bold;padding:.3em 0;white-space:pre-line}
td,th{border:1px solid #999;padding:.25em .5em;vertical-align:top}
th{background:#eef} .warn{color:#b00}
"""


def tables_to_html(tables: list[dict[str, Any]]) -> str:
    """The QA projection: one real <table> per extracted table, spans rendered
    natively via rowspan/colspan. Caption = page, dims, spanning-cell count +
    any structure warnings. Tables without `cells` (old shape) degrade to the
    naive grid."""
    import html as _h
    from .table_structure import to_html, check
    parts = ["<!doctype html><html><head><meta charset='utf-8'>"
             f"<style>{_TABLES_HTML_CSS}</style></head><body>",
             f"<h1>Tables ({len(tables)})</h1>"]
    for t in tables:
        cells = t.get("cells")
        if not cells:                                  # degrade: naive grid
            cells = [{"row": r, "col": c, "row_span": 1, "col_span": 1,
                      "text": v}
                     for r, row in enumerate(t.get("rows") or [])
                     for c, v in enumerate(row)]
        n_rows, n_cols = t.get("n_rows", 0), t.get("n_cols", 0)
        spanning = sum(1 for c in cells
                       if c["row_span"] > 1 or c["col_span"] > 1)
        warnings = check(cells, n_rows, n_cols)
        caption = (f"Table p. {t.get('page')}.{t.get('index')} — "
                   f"{n_rows}×{n_cols}, {spanning} spanning cell(s)")
        if warnings:
            caption += "\n⚠ " + "; ".join(warnings[:5])
        parts.append(to_html(cells, n_rows, n_cols, caption=caption,
                             columns=t.get("columns"),
                             header_rows=t.get("header_rows", 1)))
        if t.get("columns"):
            parts.append("<p><i>columns:</i> " + " | ".join(
                _h.escape(c) for c in t["columns"]) + "</p>")
    parts.append("</body></html>")
    return "\n".join(parts)
