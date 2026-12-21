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

import re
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


def displays(tex: str) -> list[tuple[int, int, str]]:
    """[(first line, last line, LaTeX of the display in reading form)] over the compiled source (1-based lines)."""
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
        if m.start() < i or re.search(r"(?<!\\)%[^\n]*$", tex[tex.rfind("\n", 0, m.start()) + 1:m.start()]):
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
            inner = re.sub(r"(?<!\\)%[^\n]*", "", _DROP.sub("", inner)).strip()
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
            inner = re.sub(r"(?<!\\)%[^\n]*", "", _DROP.sub("", inner)).strip()
        i = stop
        out.append((line_of(m.start()), line_of(stop - 1), inner))
    return out


def _ink(pdf: str, page: int, work: Path) -> np.ndarray:
    from pdfdrill import pdf_reading
    p = pdf_reading.rasterize(Path(pdf), work, pages=[page], dpi=400, fmt="pgm")[0]
    b = p.read_bytes()
    m = re.match(rb"P5\s+(?:#[^\n]*\n\s*)*(\d+)\s+(\d+)\s+\d+\s", b)
    w, h = int(m.group(1)), int(m.group(2))
    a = np.frombuffer(b[m.end():m.end() + w * h], np.uint8).reshape(h, w) < 128
    h4, w4 = h // 4, w // 4                              # 400 dpi -> 100 dpi: a cell is ink if any pixel is
    return a[:h4 * 4, :w4 * 4].reshape(h4, 4, w4, 4).any(axis=(1, 3))


def _grow(a: np.ndarray) -> np.ndarray:
    g = a.copy()
    g[1:] |= a[:-1]; g[:-1] |= a[1:]; g[:, 1:] |= a[:, :-1]; g[:, :-1] |= a[:, 1:]
    return g


def ink_agrees(pdf: str, page: int, compiled: str, cpage: int) -> float:
    """The share of each page's ink within 1 px (100 dpi) of the other's, the smaller of the two; 0 on a size clash."""
    with tempfile.TemporaryDirectory() as d:
        a = _ink(pdf, page, Path(d) / "a")
        b = _ink(compiled, cpage, Path(d) / "b")
    if a.shape != b.shape:
        return 0.0
    return float(min((a & _grow(b)).sum() / max(a.sum(), 1), (b & _grow(a)).sum() / max(b.sum(), 1)))


def author_macros(preamble: str, base_dir: str) -> dict:
    """The preamble's macros, less the ones that REDEFINE a standard command: a preamble that saves `\\left` with
    `\\let\\originalleft\\left` and renews it (a spacing fix) would otherwise have every `\\left(` written as
    `\\mathopen{}\\mathclose\\bgroup\\originalleft(`."""
    macros = latex_source.collect_macros(preamble, base_dir)
    saved = set(re.findall(r"\\let\s*\\[A-Za-z@]+\s*=?\s*\\([A-Za-z@]+)", preamble))
    return {k: v for k, v in macros.items() if k.lstrip("\\") not in saved}


def _box(l: dict) -> tuple[float, float, float, float]:
    r = l.get("region") or {}
    return (r.get("top_left_x", 0), r.get("top_left_y", 0),
            r.get("top_left_x", 0) + r.get("width", 0), r.get("top_left_y", 0) + r.get("height", 0))


def merge_page(page: dict, src_page: dict, tex: str, macros: dict) -> int:
    """Give each display line of `page` (the PDF reading) the author's display it overlaps on `src_page` (latexin's
    reading of the same page). Returns the number of PDF lines merged. Changes `page` in place."""
    envs = displays(tex)
    # A DISPLAY'S BOX IS ITS INSIDE AND ITS CLOSING LINE: the opening line (`\\[`, `\\begin{equation}`) is where
    # TeX ends the paragraph above, so that paragraph's lines carry the opening line's number, and its box covered the
    # text above every display. The closing line is where TeX sets the display (measured: the `\\]` line's box is the
    # display, 576-635 px against the PDF line's 576-636). A display all on one line keeps that line.
    by_env: dict[int, list] = {}
    inner: dict[int, list] = {}
    for sl in src_page["lines"]:
        n = sl.get("source_line")
        for k, (a, b, _) in enumerate(envs):
            if a <= n <= b:
                by_env.setdefault(k, []).append(_box(sl))
                if a < n <= b:
                    inner.setdefault(k, []).append(_box(sl))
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
    merged, done, drop, first = 0, set(), [], {}
    for i, l in enumerate(page["lines"]):
        if l.get("type") not in ("math", "equation"):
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
        body = latex_source.expand_math(inner, macros)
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


_COMMENT = re.compile(r"(?<!\\)%.*")
_INLINE_SRC = re.compile(r"(?<![\\$])\$(?!\$)((?:\\.|[^$\\])+?)(?<!\\)\$|\\\((.+?)\\\)", re.S)
_INLINE_PDF = re.compile(r"(?<!\\)\$((?:\\.|[^$\\])+?)(?<!\\)\$")
_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|\S")
#: tokens that change how maths looks, not what it says; dropped from the matching key
_NEUTRAL = {"{", "}", "\\left", "\\right", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\bigl", "\\bigr", "\\Bigl",
            "\\Bigr", "\\biggl", "\\biggr", "\\Biggl", "\\Biggr", "\\limits", "\\nolimits", "\\displaystyle",
            "\\textstyle", "\\scriptstyle", "\\mathit", "\\mathrm", "\\mathnormal", "\\,", "\\;", "\\:", "\\!", "\\ ", "\\quad", "\\qquad", "~"}
_SAME = {"\\mid": "|", "\\rightarrow": "\\to", "\\leq": "\\le", "\\geq": "\\ge", "\\neq": "\\ne", "\\lbrace": "\\{",
         "\\rbrace": "\\}", "\\vert": "|", "\\lvert": "|", "\\rvert": "|", "\\Vert": "\\|", "\\lVert": "\\|",
         "\\rVert": "\\|", "\\dfrac": "\\frac", "\\tfrac": "\\frac", "\\varepsilon": "\\varepsilon",
         "\\leftarrow": "\\gets", "\\colon": ":", "\\cdots": "\\dots", "\\ldots": "\\dots", "\\dotsc": "\\dots"}
#: an inline formula takes the author's only when this much of it matches
INLINE_AGREE = 0.8


def _group(ts: list, i: int) -> int:
    """The end of the argument starting at ts[i]: one token, or a braced group."""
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


def _key(m: str) -> list[str]:
    out = []
    for t in _scripts_in_order(_TOKEN.findall(m)):
        t = _SAME.get(t, t)
        if t not in _NEUTRAL:
            out.append(t)
    while out and out[-1] in (",", ".", ";"):
        out.pop()
    return out


def inline_formulas(tex: str) -> list[tuple[int, int, str]]:
    """[(first line, last line, inner LaTeX)] of every `$...$` and `\\(...\\)` in the source, comments left out."""
    body = "\n".join(_COMMENT.sub(lambda m: " " * len(m.group(0)), ln) for ln in tex.split("\n"))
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
    sboxes = [(n, b) for n, b in sboxes if b[3] - b[1] <= tall]
    done, keyed = 0, {}
    for l in page["lines"]:
        if l.get("type") not in ("text", "section_header", "caption", "list_item") or "$" not in (l.get("text") or ""):
            continue
        x0, y0, x1, y1 = _box(l)
        lines = set(window or ())
        for n, (a0, b0, a1, b1) in ([] if window is not None else sboxes):
            v = min(y1, b1) - max(y0, b0)
            if v > 0 and min(x1, a1) > max(x0, a0) and v / max(min(y1 - y0, b1 - b0), 1) >= 0.5:
                lines.add(n)
        # keyed AFTER the author's macros are expanded: the PDF shows `\\|y\\|`, the source says `\\norm{y}`
        cands = []
        for f, (a, b, inner) in enumerate(formulas):
            if any(a <= n <= b for n in lines):
                if f not in keyed:
                    body = latex_source.expand_math(inner.strip(), macros)
                    keyed[f] = (body, _key(body))
                cands.append(keyed[f])
        if not cands:
            continue
        hits, text, out, pos = 0, l["text"], [], 0
        for m in _INLINE_PDF.finditer(text):
            pdf_inner = m.group(1)
            k = _key(pdf_inner)
            scored = sorted(((difflib.SequenceMatcher(None, k, ck, autojunk=False).ratio(), inner, ck)
                             for inner, ck in cands if ck), key=lambda t: -t[0]) if k else []
            if (not scored or scored[0][0] < INLINE_AGREE
                    or len(scored) > 1 and scored[1][0] == scored[0][0] and scored[1][2] != scored[0][2]):
                continue                                 # no source formula, or two different ones read alike
            ck = scored[0][2]
            before = text[pos:m.start()]
            ops = difflib.SequenceMatcher(None, k, ck, autojunk=False).get_opcodes()
            # WHAT MAY DIFFER, measured on 293 inline formulas of 2 outside documents: a token the PDF read that the
            # source lacks means another formula (`\Psi_m^\star` against `\Psi_m`, a `)` of the prose), so a delete
            # refuses; a misread (`\in` for `\infty`) is at most two tokens; a token the source has at the formula's
            # edge must stand in the prose beside it (the reader set `0` before `$\in [..]$`) and is taken out there,
            # or it is on the next line (`$M = 1, 2,$` / `3, ...`) and the match is refused.
            # WITHOUT BOXES (window: the page-level fallback) no token may differ: `$h_{1}^{A}$` took `$h_1^F$` from the
            # next line of the window (lib:e0c7 p5)
            if any(t == "delete" for t, *_ in ops) or sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops
                                                           if t == "replace") > (0 if window is not None else 2):
                continue
            ok, after_cut = True, 0
            for t, i1, i2, j1, j2 in ops:
                if t != "insert" or 0 < i1 < len(k):
                    continue
                edge = "".join(ck[j1:j2]).replace("\\", "\\")
                if i1 == 0 and before.rstrip().endswith(edge):
                    before = before.rstrip()[:-len(edge)].rstrip() + " "
                elif i1 == len(k) and text[m.end():].lstrip().startswith(edge):
                    after_cut = len(text[m.end():]) - len(text[m.end():].lstrip()) + len(edge)
                else:
                    ok = False
            if not ok:
                continue
            tail = re.search(r"[,.;]\s*$", pdf_inner)
            # the PDF's punctuation, not the source's: the source's comma may sit outside its `$`, or the formula
            # may be another occurrence of the same symbols (`$\Phi^0,\Psi^0,$` against `$\Phi^{0}, \Psi^{0}$ are`)
            body = re.sub(r"[,.;\s]+$", "", scored[0][1])
            out += [before, "$" + body + (tail.group(0).strip() if tail else "") + "$"]
            pos = m.end() + after_cut
            hits += 1
        new = "".join(out) + text[pos:]
        if hits and new != l["text"]:
            l.setdefault("text_pdf", l["text"])
            l["text"] = new
            l.setdefault("drill", {})["merged_inline"] = hits
            done += hits
    return done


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
            body = latex_source.expand_math(inner, macros)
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


def merge(reading: dict, latexin_reading: dict, tex: str, base_dir: str, pdf: str, compiled_pdf: str,
          page_map: dict[int, int] | None = None) -> dict:
    """Merge into `reading` (changed in place and returned). `page_map` maps a reading page to the compile's page (by
    default the same number). Each page records `merge` = {ink, merged, why}."""
    pre, _ = latex_source.split_preamble(tex)
    macros = author_macros(pre, base_dir)
    src = {p["page"]: p for p in latexin_reading["pages"]}
    formulas = inline_formulas(tex)
    for p in reading["pages"]:
        cp = (page_map or {}).get(p["page"], p["page"])
        if cp not in src:
            p["merge"] = {"merged": 0, "why": "no compiled page"}
            continue
        ink = ink_agrees(pdf, p["page"], compiled_pdf, cp)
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
        p["merge"] = {"ink": round(ink, 3), "merged": n, "inline": k}
    return reading
