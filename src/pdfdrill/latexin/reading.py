r"""The author's LaTeX source as a lines.json reading: each source line with the page and box the engine put it on.

T-0214 (DESIGN D-14). The source is copied into a private build folder (never written where it lies), its \input and
\include files are inlined into one file (so one numbering of lines serves the source layer), and that file is
compiled twice with `-synctex=1`: pdflatex, else xelatex. SyncTeX then says, for each source line, on which page and in
which rectangle its material was set. A source line whose material falls on two pages gives one line per page.

The reading is in the drill's lines.json shape and space (pixels at PX_PER_PT, top-left origin) so the docmodel can
merge it with the PDF reading by box. Whether a page of the compile matches the library PDF's page is NOT decided
here: the merge checks that by ink (measured on 10 documents: 7 compile to the same ink, 3 differ by fonts or build
path; TEN-LINES in the task).
"""
from __future__ import annotations

import functools
import os
import re
import shutil
import subprocess
from dataclasses import dataclass

from pdfdrill import latex_source
from pdfdrill.latexin import synctex

#: the drill's lines.json scale (250 dpi)
PX_PER_PT = 250 / 72
ENGINES = ("pdflatex", "xelatex")
_DISPLAY = re.compile(r"\\begin\{(equation|align|gather|multline|eqnarray|displaymath|alignat|flalign)\*?\}"
                      r"|\\\[|^\s*\$\$")
_DISPLAY_END = re.compile(r"\\end\{(equation|align|gather|multline|eqnarray|displaymath|alignat|flalign)\*?\}"
                          r"|\\\]|\$\$\s*$")
_HEAD = re.compile(r"^\s*\\(part|chapter|section|subsection|subsubsection|paragraph)\*?[\[{]")
_CAPTION = re.compile(r"^\s*\\caption[\[{]")


@dataclass
class Compiled:
    tex: str                 #: the expanded source, as compiled
    pdf: str                 #: the compile's PDF
    engine: str
    synctex: str


class CompileFailed(RuntimeError):
    pass


#: The most `.tex` a source may hold, in bytes. Measured on a 320 MB source (40 generated drawing files): the merge's
#: whole-text passes took 97 s (inline formulas), 33 s and 32 s (environments, tabulars) each, and a book's merge
#: on a 375 MB source ran 3 h without an answer. A book's own text is a few MB; 32 MB keeps each pass near 10 s.
MAX_SOURCE_TEX = 32 * 1024 * 1024


def source_tex_bytes(src_dir: str) -> int:
    return sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(src_dir) for f in fs if f.endswith(".tex"))


def compile_source(src_dir: str, build_dir: str, main: str | None = None, timeout: int = 600) -> Compiled:
    """Copy `src_dir` to `build_dir`, inline its inputs and compile with SyncTeX. Raises CompileFailed with the
    engine's first error line."""
    build_dir = os.path.abspath(build_dir)
    if os.path.exists(build_dir):
        shutil.rmtree(build_dir)
    shutil.copytree(src_dir, build_dir)
    if main is None:
        texs = {}
        for dp, _, fs in os.walk(build_dir):
            for f in fs:
                if f.endswith(".tex"):
                    p = os.path.join(dp, f)
                    texs[os.path.relpath(p, build_dir)] = open(p, encoding="utf-8", errors="replace").read()
        main = latex_source.main_tex_from_readme(build_dir) or latex_source.find_main_tex(texs)
        if main is None:
            raise CompileFailed("no main .tex")
    main_path = main if os.path.isabs(main) or os.path.exists(main) else os.path.join(build_dir, main)
    main_path = os.path.abspath(main_path)
    base = os.path.dirname(main_path)
    text = latex_source.expand_inputs(main_path, base, keep_comments=True)
    out = os.path.join(base, "latexin-main.tex")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(text)
    # the author's bibliography is named after the author's main file; the compile is named latexin-main
    bbl = os.path.splitext(main_path)[0] + ".bbl"
    if os.path.exists(bbl):
        shutil.copyfile(bbl, os.path.join(base, "latexin-main.bbl"))
    err = ""
    import time
    end = time.monotonic() + timeout                         # ONE budget for every engine and pass, not one per run
    swapped: list[str] = []
    for eng in ENGINES:
        while True:
            ok = True
            for _ in range(2):                               # twice: references and page breaks settle
                left = end - time.monotonic()
                try:
                    if left <= 0:
                        raise subprocess.TimeoutExpired(eng, timeout)
                    r = subprocess.run([eng, "-synctex=1", "-interaction=nonstopmode", "-halt-on-error",
                                        "latexin-main.tex"], cwd=base, capture_output=True, timeout=left)
                except subprocess.TimeoutExpired:
                    raise CompileFailed(f"the compile ran past {timeout} s ({eng}); not compiled") from None
                ok = r.returncode == 0
                if not ok:
                    break
            # A FONT THIS MACHINE DOES NOT HAVE: a source set with xeCJK names the author's system fonts (SimSun),
            # and fontspec stops at the first one missing. The name is replaced in OUR expanded copy, never in the
            # author's files, by an installed font of its kind, and the engine names each swap.
            if not ok and eng == "xelatex" and len(swapped) < 6:
                sub = _swap_missing_font(out, os.path.join(base, "latexin-main.log"))
                if sub:
                    swapped.append(sub)
                    continue
            break
        if ok:
            how = eng + (f" with fonts not installed replaced ({', '.join(swapped)})" if swapped else "")
            return Compiled(out, os.path.join(base, "latexin-main.pdf"), how,
                            os.path.join(base, "latexin-main.synctex.gz"))
        # EACH ENGINE'S OWN ERROR, with the source line TeX stopped at: xelatex runs on the log pdflatex left, and a
        # source made for pdflatex stops it at `\pdfoutput` ("Undefined control sequence", l.1) -- reported alone,
        # that hid what pdflatex had said (measured in the compile census of outside sources).
        e = _first_error(os.path.join(base, "latexin-main.log"))
        if e:
            err = (err + "; " if err else "") + f"{eng}: {e}"
    # PAST THE ERRORS, AS A LAST RESORT. Every engine stopped at an error, yet TeX in nonstopmode goes on and most often
    # still sets the pages: in the compile census of 150 outside sources, 15 failed -- each failing alike for the
    # author's own main file on this TeX (old packages, load orders newer LaTeX refuses, the source's own slips) -- and
    # without `-halt-on-error` 8 of the 10 not missing a file gave a PDF, 4 of them agreeing with the library PDF at
    # ink >= 0.998 on both pages tried. A page is merged only where the ink agrees (merge.INK_AGREE), so a page TeX
    # set wrong is refused there, as one built differently always was; the engine names the errors it was let past.
    # each engine in turn: a source only xelatex can set (xeCJK refuses pdflatex) gets its pages from xelatex
    for eng in ENGINES:
        for x in (".pdf", ".synctex.gz"):                    # never a stopped engine's leftovers
            if os.path.exists(os.path.join(base, "latexin-main" + x)):
                os.remove(os.path.join(base, "latexin-main" + x))
        try:
            for _ in range(2):
                left = end - time.monotonic()
                if left <= 0:
                    raise subprocess.TimeoutExpired(eng, timeout)
                subprocess.run([eng, "-synctex=1", "-interaction=nonstopmode", "latexin-main.tex"], cwd=base,
                               capture_output=True, timeout=left)
        except subprocess.TimeoutExpired:
            raise CompileFailed(err + f"; past the errors the compile ran past {timeout} s; not compiled") from None
        pdf, sync, log = (os.path.join(base, "latexin-main" + x) for x in (".pdf", ".synctex.gz", ".log"))
        bangs = [l for l in open(log, errors="replace") if l.startswith("!")] if os.path.exists(log) else []
        # TeX that stopped ("Emergency stop", a fatal error) may still leave the pages set before it: not the document
        stopped = any(l.startswith(("! Emergency stop", "!  ==> Fatal error")) for l in bangs)
        if os.path.exists(pdf) and os.path.exists(sync) and not stopped:
            n = len(bangs)
            how = eng + (f" with fonts not installed replaced ({', '.join(swapped)})" if swapped else "")
            return Compiled(out, pdf, f"{how} past {n} error(s), pages kept only where the ink agrees", sync)
    raise CompileFailed(err or "compile failed")


def _first_error(log: str) -> str:
    """The log's first `!` message and the `l.NNN` line after it (where TeX stopped), or "". A package's message
    goes on in `(fontspec)  ...` lines below a `! Package fontspec Error:` that holds nothing else; those are read
    with it, or the message would be empty."""
    if not os.path.exists(log):
        return ""
    lines = open(log, errors="replace").read().split("\n")
    for i, l in enumerate(lines):
        if l.startswith("!"):
            msg = [l.strip()]
            for j in range(i + 1, min(i + 12, len(lines))):
                m = re.match(r"\(([A-Za-z0-9@_-]+)\)\s+(.*)", lines[j])
                if not m:
                    break
                msg.append(m.group(2).strip())
            at = next((lines[j].strip() for j in range(i + 1, min(i + 30, len(lines))) if re.match(r"l\.\d+", lines[j])), "")
            text = re.sub(r"\s+", " ", " ".join(msg))[:240]
            return text + (f" ({at[:80]})" if at else "")
    return ""


#: what a missing font becomes: an installed font of its kind (Liberation keeps Times', Arial's and Courier's widths)
_FONT_FOR = {("cjk", "serif"): "Noto Serif CJK SC", ("cjk", "sans"): "Noto Sans CJK SC",
             ("cjk", "mono"): "Noto Sans Mono CJK SC", ("latin", "serif"): "Liberation Serif",
             ("latin", "sans"): "Liberation Sans", ("latin", "mono"): "Liberation Mono"}
_CJK_NAME = re.compile(r"[\u3000-\u9fff\uac00-\ud7af]|sim(sun|hei|kai|fang)|song|kai|hei|fangsong|ming|gothic|mincho|"
                       r"batang|gulim|yahei|pingfang|hiragino|noto\S* cjk|source han|fandol", re.I)


def _swap_missing_font(tex_path: str, log: str) -> str:
    """Replace the font the log says cannot be found, in the expanded source at `tex_path`; "" when there is none or
    the name does not stand in the source as a font argument. Returns "<missing> -> <installed>"."""
    if not os.path.exists(log):
        return ""
    m = re.search(r'The font "([^"]+)" cannot\s*(?:\(fontspec\)\s*)?be found', open(log, errors="replace").read())
    if not m:
        return ""
    name = m.group(1)
    tex = open(tex_path, encoding="utf-8").read()
    use = re.search(r"\\([A-Za-z]+)\s*(?:\\[A-Za-z]+\s*)?(?:\[[^\]]*\]\s*)?\{\s*" + re.escape(name) + r"\s*\}", tex)
    if not use:
        return ""
    cmd = use.group(1).lower()
    kind = "cjk" if "cjk" in cmd or _CJK_NAME.search(name) else "latin"
    style = ("mono" if "mono" in cmd or re.search(r"mono|courier|consol|typewriter", name, re.I) else
             "sans" if "sans" in cmd or re.search(r"sans|hei|gothic|arial|helvetica|yahei|gulim", name, re.I) else
             "serif")
    new = _FONT_FOR[(kind, style)]
    tex = re.sub(r"\{\s*" + re.escape(name) + r"\s*\}", lambda _m: "{" + new + "}", tex)
    with open(tex_path, "w", encoding="utf-8") as fh:
        fh.write(tex)
    return f"{name} -> {new}"


def _types(lines: list[str]) -> list[str]:
    """A type per source line: math inside a display, section_header, caption, else text."""
    out, inside = [], False
    for ln in lines:
        opens, closes = bool(_DISPLAY.search(ln)), bool(_DISPLAY_END.search(ln))
        if inside or opens:
            out.append("math")
        elif _HEAD.match(ln):
            out.append("section_header")
        elif _CAPTION.match(ln):
            out.append("caption")
        else:
            out.append("text")
        if opens and not (closes and _DISPLAY_END.search(ln).start() > _DISPLAY.search(ln).start()):
            inside = True
        elif closes:
            inside = False
    return out


def _page_sizes(pdf: str) -> list[tuple[float, float]]:
    from pypdf import PdfReader
    return [(float(p.mediabox.width), float(p.mediabox.height)) for p in PdfReader(pdf).pages]


def to_lines_json(c: Compiled, stem: str = "latexin") -> dict:
    """The compile as a lines.json reading: one line per (source line, page) that set any material."""
    src = open(c.tex, encoding="utf-8").read().splitlines()
    types = _types(latex_source.expand_display_aliases("\n".join(src)).split("\n"))   # `\beq` is a display too
    st = synctex.read(c.synctex)
    tag = next((t for t, n in st.inputs.items() if os.path.realpath(n) == os.path.realpath(c.tex)), None)
    if tag is None:
        # A COMPILE THAT WAS MOVED: compile_cached builds in a .part folder and renames it into place, and SyncTeX
        # keeps the path the engine saw. Every \input is inlined, so the one input named like the compiled file is it
        # (measured: matched by path alone, a cached compile read as 0 lines and merged 0 of 11 displays).
        tag = next((t for t, n in st.inputs.items()
                    if os.path.basename(n) == os.path.basename(c.tex)), None)
    sizes = _page_sizes(c.pdf)
    pages = []
    for pno, (w, h) in enumerate(sizes, 1):
        lines = []
        for (t, line, pg), (x0, y0, x1, y1) in sorted(st.boxes.items(), key=lambda kv: (kv[1][1], kv[1][0])):
            if t != tag or pg != pno or not (1 <= line <= len(src)):
                continue
            box = [round(x0 * PX_PER_PT), round(y0 * PX_PER_PT), round(x1 * PX_PER_PT), round(y1 * PX_PER_PT)]
            lines.append({
                "id": f"p{pno}s{line}", "type": types[line - 1], "line": len(lines) + 1,
                "cnt": [[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]],
                "region": {"top_left_x": box[0], "top_left_y": box[1],
                           "width": box[2] - box[0], "height": box[3] - box[1]},
                "text": src[line - 1], "source_line": line,
                "drill": {"source": f"latexin {c.engine} synctex"},
            })
        pages.append({"image_id": f"{stem}-{pno:02d}", "page": pno, "page_width": round(w * PX_PER_PT),
                      "page_height": round(h * PX_PER_PT), "px_per_pt": round(PX_PER_PT, 6),
                      "source": "latexin", "lines": lines})
    return {"source": "latexin", "engine": c.engine, "pages": pages}


#: bump when compile_source changes what it builds, so an old cache entry is not served
CACHE_VERSION = 1


@functools.lru_cache(maxsize=1)
def _compile_code() -> str:
    """sha256 of the code that decides what a compile builds or why it fails: the compile, its error and font readers,
    and the input expansion and main-file pick it runs. It is part of every cache key. A bump by hand was forgotten
    once: the compile learned to go past TeX's errors (fd5e44bb) under the same version, and a failure cached by the
    older code was served on as the reason a page was not merged (board state 188's two compile errors). Read once,
    from the code as imported."""
    import hashlib
    import inspect
    h = hashlib.sha256()
    for f in (compile_source, _first_error, _swap_missing_font, latex_source.expand_inputs,
              latex_source.main_tex_from_readme, latex_source.find_main_tex):
        h.update(inspect.getsource(f).encode())
    return h.hexdigest()[:16]


def cache_root(near: str | None = None) -> str:
    """Where compiles are kept: $PDFDRILL_LATEXIN_CACHE, else a `latexin-cache` folder beside `near` (the input PDF's
    folder), else under TMPDIR. Never a hidden folder and never outside the work: the owner's house rule (no hidden
    files, nothing outside the project folder) ruled out ~/.cache."""
    import tempfile
    if os.environ.get("PDFDRILL_LATEXIN_CACHE"):
        return os.environ["PDFDRILL_LATEXIN_CACHE"]
    return os.path.join(near if near else tempfile.gettempdir(), "latexin-cache")


def source_key(src_dir: str, main: str | None = None) -> str:
    """sha256 over every file of the source (relative path and bytes), the main file named, the engines, the cache
    version and the compile's own code: the same source compiles to the same key on any machine running the same
    compile, and a changed compile builds again."""
    import hashlib
    h = hashlib.sha256(f"latexin/{CACHE_VERSION}/{_compile_code()}/{','.join(ENGINES)}/{main or ''}\n".encode())
    for dp, dns, fs in os.walk(src_dir):
        dns.sort()
        for f in sorted(fs):
            p = os.path.join(dp, f)
            h.update(os.path.relpath(p, src_dir).encode("utf-8", "surrogateescape") + b"\0")
            with open(p, "rb") as fh:
                h.update(hashlib.sha256(fh.read()).digest())
    return h.hexdigest()


def compile_cached(src_dir: str, main: str | None = None, timeout: int = 600,
                   near: str | None = None) -> tuple[Compiled, bool]:
    """compile_source, once per source: (Compiled, True) when the compile was already in the cache.

    A board run merges several pages of one document from several folders; each compile is minutes for a book (148 s
    measured on a board page, nearly all of it compiling), so the time per page counted the compile again for every
    page. A failed compile is cached too (its first error line), so a source that does not build is not rebuilt."""
    size = source_tex_bytes(src_dir)
    if size > MAX_SOURCE_TEX:                # before anything is copied, hashed or compiled; not cached, it costs a walk
        raise CompileFailed(f"the source holds {size / 2**20:.0f} MB of .tex, above the {MAX_SOURCE_TEX // 2**20} MB "
                            f"a merge reads in minutes (generated data, most likely); not compiled")
    key = source_key(src_dir, main)
    root = cache_root(near)
    final = os.path.join(root, key[:32])
    failed = final + ".failed"
    if os.path.exists(failed):
        raise CompileFailed(open(failed, encoding="utf-8").read().strip() or "compile failed (cached)")
    done = os.path.join(final, "latexin.done")
    if os.path.exists(done):
        engine, rel = open(done, encoding="utf-8").read().split("\n")[:2]
        tex = os.path.join(final, rel)
        stem = os.path.splitext(tex)[0]
        return Compiled(tex, stem + ".pdf", engine, stem + ".synctex.gz"), True
    os.makedirs(root, exist_ok=True)
    part = f"{final}.part-{os.getpid()}"
    try:
        c = compile_source(src_dir, part, main, timeout)
    except CompileFailed as e:
        shutil.rmtree(part, ignore_errors=True)
        tmp = f"{failed}.part-{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(str(e))
        os.replace(tmp, failed)
        raise
    with open(os.path.join(part, "latexin.done"), "w", encoding="utf-8") as fh:
        fh.write(f"{c.engine}\n{os.path.relpath(c.tex, part)}\n")
    try:
        os.rename(part, final)               # atomic; a second process that got there first wins, ours is dropped
    except OSError:
        shutil.rmtree(part, ignore_errors=True)
        if not os.path.exists(done):
            raise
    return compile_cached(src_dir, main, timeout, near)[0], False


_compile_code()                               # now, from the code as imported, before anything can replace it
