r"""A display our line pass splits across its fences is read by the C route.

T-0181 (coordinator's go, 2026-11-30; rule 6's ten lines). Our glyph reader
cuts a display at its baselines before it builds structure, so a matrix, a
`cases` block or a set builder taller than one line leaves the reading as
several lines, each with a fence its neighbour closes: born-0107
(1808.07302 p17) came out `$(0$ 1 0 0 $1) \left(1\right)$` /
`0 1 0 0 1 $= 1 \bigl(0$ ...` / `0 0 0 0 0 0`. wkolbe-97's C route
(pdf2mmd3 `lines --blob2tex`) asks the records of such a display as one
region and reads it `\begin{pmatrix}..\end{pmatrix}=..`.

Measured before building (born 282, Times, +3 pt crops): 36 displays (13 %)
have a fence pair split across our lines; on them ours 0.5715, the C route
0.1883, the author's own LaTeX 0.1624 (median ink residual); the C route
better on 27 of 36. On the 24 + 95 board pages: 6 such groups.

So: each maths line of the C route whose fences balance takes the lines of
ours inside its box when one of them has unbalanced fences (see `splice`).
Otherwise ours stands.

Found like pdfread, and used by default when found: PDFDRILL_C_ROUTE, else
the pdfread binary; PDFDRILL_BLOB2TEX, else `blob2tex` on PATH, else
`blob2tex_path` in `pdfdrill config` (its metrics-cm-v2.tsv from
PDFDRILL_BLOB2TEX_METRICS, ../src/blob2tex/, beside it, or ../share/blob2tex/).
Absent either, nothing changes, and `doctor` says so. pdf2mmd3 is an
external binary, as pdfread is: not an import, so the reader boundary
(ENGINEERING 2d) is not touched (coordinator, 2026-11-30). Every line it
supplies says so in `drill.source` with both binaries' content hashes.
"""
from __future__ import annotations

import hashlib
import json
import os
import collections
import re
import subprocess
from pathlib import Path

from pdfreader.texmap import math_space_between

TIMEOUT = 600

#: `\left.` and `\right.` are fences too, the null one: state 153's C route
#: reads held-out lib:8ca48a6a4709 p130's `\left.\begin{pmatrix}..\end{pmatrix}
#: \right|`, which counted -1, and the splice dropped both displays
#: (0.0622 -> 0.1078).
_OPEN = re.compile(r"\\left(?:\(|\[|\\\{|\\langle|\\lbrace|\\lvert|\\vert|\||\\\||\.)"
                   r"|\\[bB]igg?l(?:\(|\[|\\\{|\\langle)|(?<!\\)\(|(?<!\\)\[|\\\{")
_CLOSE = re.compile(r"\\right(?:\)|\]|\\\}|\\rangle|\\rbrace|\\rvert|\\vert|\||\\\||\.)"
                    r"|\\[bB]igg?r(?:\)|\]|\\\}|\\rangle)|(?<!\\)\)|(?<!\\)\]|\\\}")


#: A C reading must carry at least this share of the symbols of the lines it
#: replaces (see `splice`).
_SYMBOLS_KEPT = 0.5
#: The relation signs a reading of a display must not lose (`_relations`).
#: `\neq`, `\ne` and `\notin` too, one each: ours may spell not-equal `\not=` (counted by its `=`) where the C route
#: writes `\neq`, and uncounted the C reading seemed to have lost a relation (outside page 9602e9fc p58: display C.16,
#: ours flat and scrambled, the C reading whole, refused 4 to 3).
_RELATION = re.compile(r"=|<|>|\\(?:leqslant|geqslant|varleq|vargeq|leq?|geq?|in|neq?|notin)(?![a-zA-Z])|[\u2264\u2265\u2208\u2260\u2209]")
_COMMAND = re.compile(r"\\[A-Za-z]+|\\.|[{}\s$&^_]")
#: a space command, with its width: it sets no symbol. `\hspace{1.37em}` counted
#: six (c6b9d2e8 writes the measured width), and heldout2 lib:31f55b2d27c8 p4's
#: matrices lost the C reading to the symbols-kept guard (2/2 -> 1/2).
_SPACE_CMD = re.compile(r"\\[hv]space\*?\s*\{[^{}]*\}|\\q?quad(?![A-Za-z])|\\[,:;! ]")


def _unspaced(text) -> str:
    return _SPACE_CMD.sub(" ", text or "")


def _symbols(text) -> int:
    """How many symbols a reading sets: its text without commands, braces,
    spaces, script marks and maths delimiters."""
    return len(_COMMAND.sub("", _unspaced(text)))


def _relations(text) -> int:
    """How many relation signs (=, <, >, \\leq, \\geq, \\in) a reading sets."""
    return len(_RELATION.findall(text or ""))


#: A script group holding this share of a C line's symbols, and a relation, holds a display, not a script.
_HUNG_SHARE = 0.4
#: ...and a group hung from no base or an empty one, with a relation, holding this many symbols, whatever its share.
_HUNG_MIN = 6


def _base(text: str, i: int) -> str:
    """What the script mark at `text[i]` hangs from: a command, one character, a group's contents, or "" for none.
    A script after a script hangs from the first one's base (`|_{..}^{..}`)."""
    j = i - 1
    while j >= 0 and text[j] == " ":
        j -= 1
    if j < 0:
        return ""
    if text[j] == "}":
        d, k = 0, j
        while k >= 0:
            if text[k] == "}" and (k == 0 or text[k - 1] != "\\"):
                d += 1
            elif text[k] == "{" and (k == 0 or text[k - 1] != "\\"):
                d -= 1
                if d == 0:
                    break
            k -= 1
        if k > 0 and text[k - 1] in "_^":
            return _base(text, k - 1)
        return text[k + 1:j].strip()
    m = re.search(r"\\[A-Za-z]+$", text[:j + 1])
    return m.group() if m else text[j]


#: what a hung display hangs from: nothing, an empty group, a bar
_HUNG_BASES = {"", "|", "\\vert", "\\|", "["}


def _top_scripts(text: str, bases: bool = False) -> list:
    """The top-level `_{..}` and `^{..}` groups of a reading hung from no base, an empty group or a bar, as their
    contents. A limit of `\\sum` or `\\sup` may hold a relation and much of a line; a display hung as a script
    hangs from nothing the page prints, or from a bar the C route took for its base."""
    out, depth, i = [], 0, 0
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch in "_^" and depth == 0:
            j = i + 1
            while j < len(text) and text[j] == " ":
                j += 1
            if j < len(text) and text[j] == "{":
                d, k = 0, j
                while k < len(text):
                    if text[k] == "\\":
                        k += 2
                        continue
                    d += {"{": 1, "}": -1}.get(text[k], 0)
                    if d == 0:
                        break
                    k += 1
                b = _base(text, i)
                if b in _HUNG_BASES:
                    out.append((b, text[j + 1:k]) if bases else text[j + 1:k])
                i = k + 1
                continue
        depth += {"{": 1, "}": -1}.get(ch, 0)
        i += 1
    return out


def hung_display(text) -> bool:
    r"""The C reading hung a whole display as a script: one top-level script group holds a relation and
    `_HUNG_SHARE` of the line's symbols and a relation outside its own brackets (2507.11259 p30: `|_{\iota_{-}^{\pm}=\alpha_{-}^{\pm}\mp\int..}^{..}`,
    two displays set as the sub- and superscript of a lone bar). A limit or an evaluation bar holds a few symbols."""
    t = text or ""
    total = _symbols(t)
    rel = lambda g: _relations(_outer(g)) or _HUNG_RELATION.search(_outer(g))
    # ...OR A RELATION HUNG FROM NOTHING: a script on no base or an empty group holds a display's relation and
    # _HUNG_MIN symbols, whatever its share. Outside page 7d7f3fcb p25: `{}_{\|Q_{q}(..)-|\Omega'\rangle..\|\leq2e}
    # -_{2q}\sqrt{\frac{..}{..}}`, the left side and \leq hung on `{}`, the exponent's root outside it (share 0.3);
    # spliced, 51 glyph findings on that display. A bar is a base the page prints: there the share still decides.
    return bool(total) and any(rel(g) and (_symbols(g) >= _HUNG_SHARE * total or (b == "" and _symbols(g) >= _HUNG_MIN))
                               for b, g in _top_scripts(t, bases=True))


#: what relates the two sides of a display besides `_RELATION`, for `hung_display` only: the arrows of an exact sequence
#: or a map, and the other relation signs. On the outside pages (judge inkdrill 2ee9aa0, whole page) the C route hung
#: 271e2ad4 p23's sequence `0 \rightarrow F^j B \rightarrow ..` on an empty group (glyph findings 13 -> 69) and
#: 7edf6ada p6's `|Cl(F)[l]| \ll D` twice (2 -> 80 for the page); over the 99 judged pages this marks those 3 splices
#: and no other. It did not fire on 200 fresh outside pages: kept on its in-sample evidence alone.
_HUNG_RELATION = re.compile(
    r"\\(?:long)?(?:right|left|leftright|Right|Left|Leftright)arrow(?![A-Za-z])|\\(?:to|mapsto|longmapsto|hookrightarrow|"
    r"hookleftarrow|twoheadrightarrow|ll|gg|lll|ggg|sim|simeq|approx|cong|equiv|subset|subseteq|supset|supseteq|ni|notin|"
    r"neq|ne|prec|succ|preceq|succeq|propto|asymp|mid|parallel|perp|vdash|models|coloneqq|le|ge)(?![A-Za-z])|:=|"
    r"[\u2190-\u21ff\u2260-\u22ff]")
_NESTED = re.compile(r"\{[^{}]*\}|\([^()]*\)|\[[^\[\]]*\]")


def _outer(text: str) -> str:
    r"""`text` without what its braces and brackets hold: a relation inside a set or an argument
    (`L^{2}(\{|x|\geq b\})`) is not the relation of a display."""
    t = re.sub(r"\\[{}()\[\]]", " ", text)
    while True:
        u = _NESTED.sub(" ", t)
        if u == t:
            return t
        t = u


def fence_balance(text: str) -> int:
    """Fences opened minus fences closed, by their spellings in a reading."""
    t = text or ""
    return len(_OPEN.findall(t)) - len(_CLOSE.findall(t))


def _exe(var: str) -> "Path | None":
    v = os.environ.get(var, "").strip()
    if not v:
        return None
    p = Path(v).expanduser()
    return p if p.is_file() and os.access(p, os.X_OK) else None


def _found(var: str, name: str, key: str) -> "Path | None":
    """$var, else `name` on PATH, else `key` in `pdfdrill config` -- used by
    default when found (coordinator, 2026-12-11: the board ran these and the
    owner's `drill` did not, so the board did not measure what he gets)."""
    if os.environ.get(var, "").strip():
        return _exe(var)
    import shutil
    w = shutil.which(name)
    if w:
        return Path(w)
    try:
        from . import config
        c = str(config.get(key, "") or "").strip()
    except Exception:                                        # noqa: BLE001
        c = ""
    p = Path(c).expanduser() if c else None
    return p if p and p.is_file() and os.access(p, os.X_OK) else None


def c_route() -> "Path | None":
    """pdf2mmd3's reader: $PDFDRILL_C_ROUTE, else the pdfread the reader uses
    (the board passes the same binary to both)."""
    if os.environ.get("PDFDRILL_C_ROUTE", "").strip():
        return _exe("PDFDRILL_C_ROUTE")
    from pdfreader import pdfread_source
    b = pdfread_source.binary()
    return Path(b) if b else None


def blob2tex() -> "Path | None":
    return _found("PDFDRILL_BLOB2TEX", "blob2tex", "blob2tex_path")


def metrics(b: Path) -> "Path | None":
    m = os.environ.get("PDFDRILL_BLOB2TEX_METRICS", "").strip()
    if m:
        p = Path(m).expanduser()
        return p if p.is_file() else None
    real = b.resolve()
    for p in (real.parent.parent / "src" / "blob2tex" / "metrics-cm-v2.tsv",
              real.parent / "metrics-cm-v2.tsv",
              real.parent.parent / "share" / "blob2tex" / "metrics-cm-v2.tsv"):
        if p.is_file():
            return p
    return None


def configured() -> "tuple | None":
    """(pdf2mmd3, blob2tex, metrics) or None."""
    c, b = c_route(), blob2tex()
    if c is None or b is None:
        return None
    m = metrics(b)
    return (c, b, m) if m is not None else None


_IDENT: dict = {}


def identity(paths) -> str:
    out = []
    for p in paths:
        st = os.stat(p)
        k = (str(p), st.st_mtime_ns, st.st_size)
        if k not in _IDENT:
            h = hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
            _IDENT[k] = h.hexdigest()[:12]
        out.append("%s bin:%s" % (Path(p).name, _IDENT[k]))
    return " + ".join(out)


def _box(r):
    return (r["top_left_x"], r["top_left_y"],
            r["top_left_x"] + r["width"], r["top_left_y"] + r["height"])


def _is_maths(ln) -> bool:
    t = (ln.get("text") or "").lstrip()
    return ln.get("type") in ("math", "equation") or t.startswith("\\[")


_INLINE = re.compile(r"\$[^$]*\$")


def _mostly_inline_maths(ln) -> bool:
    """A text line holding inline maths with at most two words outside its
    `$..$` (`\\textit{Overlap}`, `oder`): a display ours typed as text, not
    prose with a formula in it."""
    if ln.get("type") != "text":
        return False
    t = ln.get("text") or ""
    if "$" not in t:
        return False
    out = re.sub(r"\\[A-Za-z]+", " ", _INLINE.sub(" ", t))
    return len(re.findall(r"[^\W\d_]{2,}", out)) <= 2


def split_groups(lines: list) -> list:
    """Indices of neighbouring maths lines whose fence imbalances cancel."""
    cand = sorted((i for i, ln in enumerate(lines)
                   if isinstance(ln.get("region"), dict) and not ln.get("children_ids")
                   and _is_maths(ln)),
                  key=lambda i: lines[i]["region"]["top_left_y"])
    out, used = [], set()
    for k, i in enumerate(cand):
        if i in used or fence_balance(lines[i].get("text")) <= 0:
            continue
        g, bal, u = [i], fence_balance(lines[i].get("text")), _box(lines[i]["region"])
        h = max(1.0, u[3] - u[1])
        for j in cand[k + 1:]:
            bb = _box(lines[j]["region"])
            if bb[1] - u[3] > 1.5 * h:
                break
            # under the group, or beside it (a `cases` block's rows stand to
            # the right of its brace): never across a column gutter
            if max(bb[0] - u[2], u[0] - bb[2]) > 2.0 * h:
                continue
            g.append(j)
            bal += fence_balance(lines[j].get("text"))
            u = (min(u[0], bb[0]), min(u[1], bb[1]), max(u[2], bb[2]), max(u[3], bb[3]))
            if bal <= 0:
                break
        # a `cases` block opens `\\Biggl\\{` and never closes it: the stack ends
        # where its neighbours do (born-0058); a group closes or runs out
        if len(g) > 1:
            used.update(g)
            out.append(g)
    return out


def _c_page(cfg, pdf: Path, page: int) -> list:
    c, b, m = cfg
    try:
        r = subprocess.run([str(c), "lines", str(pdf), "--pages", str(page),
                            "--blob2tex", str(b), "--metrics", str(m)],
                           capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return []
    if r.returncode != 0:
        return []
    try:
        pages = json.loads(r.stdout.decode("utf-8")).get("pages") or []
    except ValueError:
        return []
    return (pages[0].get("lines") or []) if pages else []


def pdfreader_bin() -> "Path | None":
    """The pdfreader release that rule (a) takes displays from: $PDFDRILL_PDFREADER, else `pdfreader` on PATH, else
    `pdfreader_path` in `pdfdrill config`."""
    return _found("PDFDRILL_PDFREADER", "pdfreader", "pdfreader_path")


_PR_PAGES: dict = {}


def _pr_page(pdf: Path, page: int) -> list:
    """pdfreader's lines of one page of `pdf`, its whole reading made once per file in a folder of its own"""
    b = pdfreader_bin()
    if b is None:
        return []
    st = os.stat(pdf)
    key = (str(Path(pdf).resolve()), st.st_mtime_ns, str(b))
    if key not in _PR_PAGES:
        import tempfile
        pages: dict = {}
        with tempfile.TemporaryDirectory(prefix="pdfreader-") as d:
            try:
                r = subprocess.run([str(b), str(Path(pdf).resolve())], cwd=d, capture_output=True, timeout=TIMEOUT)
                out = Path(d) / (Path(pdf).stem + ".lines.json")
                if r.returncode == 0 and out.is_file():
                    for pg in json.loads(out.read_text(encoding="utf-8")).get("pages") or []:
                        pages[int(pg.get("page") or 0)] = pg.get("lines") or []
            except (OSError, subprocess.SubprocessError, ValueError):
                pages = {}
        _PR_PAGES[key] = pages
    return _PR_PAGES[key].get(int(page), [])


#: RULE (a), coordinator 2026-12-24: a C-route display whose LaTeX holds \text{X}, X a non-ASCII letter, read a maths
#: glyph it has no name for as a letter (outside page 0d07a4c8 p18: `\text{ż}`, `\text{ś}` for mathabx's sized
#: fences). Where pdfreader reads a display over the same box, its display is taken; otherwise the C line is kept.
_UNMAPPED = re.compile(r"\\text\{\s*([^\x00-\x7f])\s*\}")


def _unmapped(text) -> bool:
    return any(m.group(1).isalpha() for m in _UNMAPPED.finditer(text or ""))


def _pr_display(pdf: Path, page: int, cb) -> "dict | None":
    """pdfreader's display over the box cb: a maths line that holds half of cb and half of which cb holds"""
    best, area = None, 0.0
    for ln in _pr_page(pdf, page):
        if not isinstance(ln.get("region"), dict) or ln.get("type") != "math":
            continue
        if not (ln.get("text") or "").lstrip().startswith("\\["):
            continue
        pb = _box(ln["region"])
        if _inside_frac(cb, pb) >= _COVER and _inside_frac(pb, cb) >= _COVER:
            a = _inside_frac(cb, pb) + _inside_frac(pb, cb)
            if a > area:
                best, area = ln, a
    return best


def _covers(a, b) -> bool:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    sa, sb = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return sa > 0 and sb > 0 and ix * iy >= 0.5 * min(sa, sb)


def _inside(a, b) -> bool:
    """Is box a (nearly) inside box b, and b the larger?"""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    sa, sb = (a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])
    return sb > sa > 0 and ix * iy >= 0.9 * sa


#: line types the C route never takes over: they are not part of a display
_KEEP = {"page_info", "column", "footnote", "section_header", "title", "table",
         "table_row", "table_column", "figure_label", "caption"}


#: line types that hold other lines or a table: never dropped as stale
_CONTAINERS = {"page_info", "column", "table", "table_row", "table_column", "footnote"}


def _alnum(text) -> "collections.Counter":
    """Letters and digits of a line's text, commands removed, as a multiset."""
    t = re.sub(r"\\[A-Za-z]+", " ", _unspaced(text))
    return collections.Counter(ch for ch in t if ch.isalnum())


_ARRAY = re.compile(r"\\begin\{(?:[pbvVB]?matrix|cases|array)\}")
#: A line of ours lying this much inside a C box is that display's.
_COVER = 0.5
#: ...unless ANOTHER C display covers this much of it too: then our line
#: holds two of the C route's displays side by side, and taking it for one lost the
#: other (held-out lib:5ff8fa17ee85 p6, sdisoth2013 p6; T-0181 arm b). A
#: flat 0.8 coverage instead cost arm (a) real gains (8fb4 p4, 58b0 p263).
_SHARED = 0.2
#: `\nolimits` too: the C route writes `\prod\nolimits_{r=1}^{n}` inside a fraction, and those are limits it read
_OPLIM = re.compile(r"\\(?:sum|prod|coprod|int|iint|oint|bigcup|bigcap|bigoplus|bigotimes|bigvee|bigwedge|lim|max|min|sup|inf)(?:\\(?:no)?limits)?\s*[_^]")
_TEXT_GROUP = re.compile(r"\\(?:text|mathrm|textrm|mbox)\{([^{}]*)\}")
_TEXT_WORD = re.compile(r"(?<![A-Za-z\\])([A-Za-z]{2,})\\ ")


def _text_words(text) -> "collections.Counter":
    """The words a reading sets as TEXT inside maths: in `\\text{..}` (`\\mathrm`, `\\mbox`) or followed by `\\ `."""
    t = text or ""
    return collections.Counter([w for g in _TEXT_GROUP.findall(t) for w in re.findall(r"[A-Za-z]{2,}", g)]
                               + _TEXT_WORD.findall(t))


#: the operator names LaTeX and amsmath set upright: `\\tan` and `\\mathrm{tan}` print the same word
_OPERATOR_NAMES = frozenset("""arccos arcsin arctan arg cos cosh cot coth csc deg det dim exp gcd hom inf injlim ker lg
    lim liminf limsup ln log max min Pr projlim sec sin sinh sup tan tanh""".split())


def _words_lost(ours, c) -> bool:
    """Whether the C reading `c` lost a word our lines set as text. An operator name it sets as its control word is
    kept, upright as ours set it: ours `\\mathrm{tan}`, the C route `\\tan` (two held-out pages, board 191)."""
    lost = ours - _text_words(c)
    return any(w not in _OPERATOR_NAMES or not re.search(r"\\" + w + r"(?![A-Za-z])", c or "") for w in lost)
#: a fraction or a binomial: held-out lib:2e7715ad935a p202 read
#: `\bigl(q2\bigr)` where the C route has `\tbinom{q}{2}` (glyphdrill3-66)
_FRAC = re.compile(r"\\[dt]?(?:frac|binom)(?![A-Za-z])")
#: a big operator stacked over its limit, read as a binomial: 1511.08771 p73's `A\binom{\bigoplus R_{i}}{i}` for
#: `A\Bigl(\bigoplus_i R_i\Bigr)`. No binomial coefficient has an operator in its upper row.
_OP_BINOM = re.compile(r"\\[dt]?binom\s*\{\s*\\(?:sum|prod|coprod|bigcup|bigcap|bigoplus|bigotimes|bigodot|biguplus|bigsqcup|bigvee|bigwedge)(?![A-Za-z])")


def _fractions(text: "str | None") -> int:
    """the fractions and binomials a reading sets, less a stacked operator read as a binomial (`_OP_BINOM`)"""
    t = text or ""
    return len(_FRAC.findall(t)) - len(_OP_BINOM.findall(t))


_SIZED = re.compile(r"\\left|\\[bB]igg?[lr]\b")
#: STRUCTURE: what a flat reading loses -- scripts, fractions, roots, and
#: what is stacked over, under or in rows: an array environment, an over- or
#: underline, a wide accent (heldout2 0210081 p11: ours `\biggl( -2i\pi P
#: 0i \biggr)\cdot-\rightarrow H(x)`, the C route `\begin{pmatrix}-2\pi
#: P&i\\i&0\end{pmatrix}\cdot\overrightarrow{H}(x)`; neither had a script,
#: so "flat" never fired)
_STRUCT = re.compile(r"\^|_|\\[dt]?frac\b|\\sqrt|\\begin\{|\\(?:over|under)(?:line|brace|rightarrow|leftarrow|leftrightarrow)\b|\\wide(?:hat|tilde)\b")
#: a script on an empty group, as our script hanger writes one that found no base: `{}_{U}`, `{}^{t}`, `{}\\!_{k}`
_EMPTY_BASE = re.compile(r"\{\}\s*(?:\\[,:;!]\s*)?[_^]")


def _rows(lines, idx) -> int:
    """How many rows (baselines that do not overlap in y) lines idx stand on."""
    spans = sorted((_box(lines[i]["region"])[1], _box(lines[i]["region"])[3]) for i in idx)
    rows, last = 0, None
    for y0, y1 in spans:
        if last is None or y0 >= last - 0.25 * (y1 - y0):
            rows += 1
            last = y1
        else:
            last = max(last, y1)
    return rows


#: an equation tag at a line's end: `(3.13)`, `(12a)`, `(A.4)`
_EQ_TAG = re.compile(r"\(\s*[A-Z]?\.?\d+(?:\.\d+)*[a-z]?\s*\)\s*$")


def _no_formula(text) -> bool:
    """A line holding no formula: blank, or an equation tag alone. Held-out
    lib:2ffb2566c9f4 p78: a line of ours across the whole row of `J_x = ..`
    held only `(3.13)` at its right end, and the same-row guard refused
    the C reading of the display."""
    t = _EQ_TAG.sub("", (text or "").replace("\\(", "").replace("\\)", "")).strip()
    return not t


def _same_row_overlap(a, b) -> bool:
    """Do boxes a and b overlap in x and share at least half of the shorter
    one's height (one row)?"""
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    h = min(a[3] - a[1], b[3] - b[1])
    return ix > 0 and h > 0 and iy >= 0.5 * h


#: the C reading took the script of one sign for another's: a script on an opening bracket (2507.21892 p6's
#: `\mathbb{P}}(^{q})_{1\text{ld}}`, 1709.07941 p3)
_BROKEN_C = re.compile(r"(?<!\\)[(\[]\s*[_^]\{")
#: a root with its radicand, and a root's sign without one
_ROOT = re.compile(r"\\sqrt(?![a-zA-Z])(?!\s*\{\s*\})")
_BARE_ROOT = re.compile(r"\\surd(?![a-zA-Z])|\\sqrt\s*\{\s*\}")
#: ..the second at the end of a text line
_LONE_SURD = re.compile(r"\s*\$\\surd\$\s*$")


def _beside(a, b) -> bool:
    """Do the maths lines a and b stand side by side on one row, less than an em apart, each with a formula?"""
    if not all(_is_maths(x) and not _no_formula(re.sub(r"\\[\[\]]|\$", "", x.get("text") or "")) for x in (a, b)):
        return False
    p, q = sorted((_box(a["region"]), _box(b["region"])))
    iy = min(p[3], q[3]) - max(p[1], q[1])
    return (0 <= q[0] - p[2] < max(a.get("font_size") or 0, b.get("font_size") or 0)
            and iy >= 0.5 * max(p[3] - p[1], q[3] - q[1]) > 0)


def _inside_frac(a, b) -> float:
    """The share of box a that lies inside box b."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    sa = (a[2] - a[0]) * (a[3] - a[1])
    return ix * iy / sa if sa > 0 else 0.0


#: CONSTRUCTS OUR READER NEVER WRITES, each for its reason:
_UNSETTABLE = (
    # `\nolimits`: ours never sets a big operator's scripts beside it in a
    # display; it writes `\sum^{\ast}`, which TeX sets as a limit above
    re.compile(r"\\nolimits"),
    # staggered indices `\mathbf{u}_{A}{}^{A'}`: ours attaches one sub and one
    # sup to a base and never closes a script to open the next after it
    re.compile(r"\}\s*\{\}\s*[\^_]"),
)

#: a display that ends as an item of a list: `,` `;` or `:` before `\]`
_LIST_END = re.compile(r"[,;:]\s*(?:\\\]|\$)?\s*$")


#: `(\mod 8)`: amsmath's \mod opens with an 18mu gap, here INSIDE the bracket
#: (held-out lib:5fd87021b5be p166). The bracketed form is \pmod, which sets the
#: gap before the bracket, so a \quad standing there is that gap and goes.
_PAREN_MOD = re.compile(r"(?:\\quad\s*)?\(\s*\\mod(?![A-Za-z])\s*([^(){}]+?)\s*\)")


def _pmod(text: str) -> str:
    return _PAREN_MOD.sub(lambda m: "\\pmod{" + m.group(1) + "}", text)


#: the C reading's Feynman slash has no space: arxiv.1510.06699 p47's `\\notJ` is an undefined command
_BARE_NOT = re.compile(r"\\not(?=[A-Z]|[a-z](?![A-Za-z]))")


def _one_row(row: list, em: float) -> dict:
    r"""The C lines of one row, left to right, as one display with the page's gaps between them. The author
    sets `A=.., \qquad B=..` as one display and MathPix keeps it as one record; handed over line by line, the
    T1 displays of arxiv.0806.1585 p13, p27, p28, p31 had no record of ours that covered them. `em` is the
    type size in the page's pixels; TeX's own thin space after the comma is taken off the gap."""
    boxes = [_box(c["region"]) for c in row]
    out = []
    for k, c in enumerate(row):
        if k:
            gap = (boxes[k][0] - boxes[k - 1][2]) / em if em else 2.0
            out.append(math_space_between(gap, "Punct", "Ord") or " ")
        out.append(re.sub(r"^\s*\\\[\s*|\s*\\\]\s*$", "", c.get("text") or ""))
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
    return {"text": "\\[\n" + " ".join(p.strip() for p in out) + "\n\\]",
            "region": {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}}


#: an upright or typewriter word of ours, and of the C reading
_OUR_WORD = re.compile(r"\\(text|texttt|mathrm|mathtt)\{([A-Za-z -]{2,})\}")
_C_WORD = re.compile(r"\\(mathrm|mathtt)\{([A-Za-z]{2,})\}")


def _word_faces(text: str, ours: list) -> str:
    r"""The C reading's words in the face our own lines have for them. It writes `\mathrm` and `\mathtt`, Computer
    Modern's, where the page has the text font: arxiv.2507.21892 p6's `R_{\text{format}}`, 16 letters of another
    shape. Only a word our replaced lines have in one face alone; a word outside their maths is in the text's."""
    faces: dict = {}
    for t in ours:
        found = [(m.group(1), m.group(2)) for m in _OUR_WORD.finditer(t or "")]
        if t and "\\[" not in t:
            found.append(("text", re.sub(r"\$[^$]*\$|\\[A-Za-z]+\{[^{}]*\}", " ", t)))
        for face, words in found:
            for w in re.findall(r"[A-Za-z]{2,}", words):
                faces.setdefault(w, set()).add(face)
    return _C_WORD.sub(lambda m: "\\%s{%s}" % (next(iter(faces[m.group(2)])), m.group(2))
                       if len(faces.get(m.group(2), ())) == 1 else m.group(0), text)


#: a wide gap of ours: what the page puts after a comma between two formulas of one display
_WIDE = re.compile(r"\s*(\\hspace\{(?:0\.[5-9]\d*|[1-9]\d*(?:\.\d*)?)em\}|\\q?quad(?![A-Za-z]))")


def _top_commas(text: str) -> list:
    """the places just after each comma of `text` outside every brace and environment, in order"""
    out, depth, env, i = [], 0, 0, 0
    while i < len(text):
        ch = text[i]
        if text.startswith("\\begin{", i):
            env += 1
        elif text.startswith("\\end{", i):
            env -= 1
        if ch == "\\":                           # a command: its letters, or the one sign after it (`\,`)
            i += 1
            if i < len(text) and text[i].isalpha():
                while i < len(text) and text[i].isalpha():
                    i += 1
            else:
                i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "," and depth == 0 and env == 0:
            out.append(i + 1)
        i += 1
    return out


def _comma_gaps(text: str, ours: list) -> str:
    r"""The C reading's commas between formulas with the gap our lines measured after them. Held-out Uebung_02 p1
    sets `A:=(..), \quad B:=(..), ..`: the C reading has the matrices right and no gap (`),B:=`), ours the gaps
    (`\,,\hspace{0.67em}B`) and a matrix wrong; the judge put each of B, C, E 0.67 em to the left. Only where both
    readings have as many such commas, matched in order, and only a wide gap (half an em or more)."""
    mine = " ".join(re.sub(r"^\s*(?:\\\[|\$)|(?:\\\]|\$)\s*$", "", t or "") for t in ours)
    at, cs = _top_commas(mine), _top_commas(text)
    if not at or len(at) != len(cs):
        return text
    for p, q in reversed(list(zip(at, cs))):
        g = _WIDE.match(mine, p)
        if g and not _WIDE.match(text, q) and not re.match(r"\s*(?:\\[,;:! ]|\\[\]\)]|$)", text[q:]):
            text = text[:q] + g.group(1) + text[q:]
    return text


def _c_line(first: dict, c: dict, who: str, ours: list) -> dict:
    """A C maths line in place of `first`, keeping `first`'s other fields; `ours` are the lines it replaces."""
    x0, y0, x1, y1 = _box(c["region"])
    text = _BARE_NOT.sub(lambda m: "\\not ", _pmod(c.get("text") or ""))
    text = _word_faces(text, [ln.get("text") for ln in ours])
    text = _comma_gaps(text, [ln.get("text") for ln in ours])
    nl = dict(first)
    nl.update(text=text, text_display=text,
              type="math", region=dict(c["region"]),
              cnt=[[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
              deferred_glyphs=[], complete=True,
              # the C route states no confidence; ours' (copied with `first`) is ours' verdict on ours' text, and a 0.0
              # there (a line ours left incomplete) said "certainly wrong" of the C reading (71 of 195 spliced lines on
              # 305 outside pages). Unknown is null (coordinator's ruling, 2026-12-23).
              confidence=None, confidence_rate=None,
              drill=dict(first.get("drill") or {}, source=(who if who.startswith("pdfreader ") else "c-route " + who), replaced=[ln.get("id") for ln in ours]))
    return nl


_TEXT_OP = re.compile(r"\{\\textstyle(\\[a-zA-Z]+)\}")


def _text_size_ops(new: dict, ours: list) -> None:
    r"""A big operator ours read at TEXT size keeps that size in the C line that replaces ours.

    Ours writes `{\textstyle\sum}` where every glyph of the sign is the text cut (`summationtext`); the C route writes
    `\sum\nolimits`, which in a display prints `summationdisplay`, the larger sign (2507.11259 p30: five such sums,
    all read by the C route). Only an operator ours wrote ONLY at text size, and only outside a fraction, `cases` or a
    matrix, where TeX sets text style anyway and the two print the same sign."""
    from pdfreader import docmodel_six as dm
    cmds = set()
    for ln in ours:
        t = ln.get("text") or ""
        cmds.update(_TEXT_OP.findall(t))
    if not cmds:
        return
    for ln in ours:                       # a plain display-size use of the same sign in ours: no single size to keep
        t = _TEXT_OP.sub("", ln.get("text") or "")
        spans = dm._text_style_spans(t)
        cmds = {c for c in cmds if not any(
            not any(a <= m.start() < b for a, b in spans)
            for m in re.finditer(re.escape(c) + r"(?![a-zA-Z])", t))}
    for key in ("text", "text_display"):
        t = new.get(key)
        if not t:
            continue
        for c in sorted(cmds):
            pat = re.compile(re.escape(c) + r"(?![a-zA-Z])(?:\s*\\nolimits(?![a-zA-Z]))?(?!\s*\\limits)")
            t = "".join(dm._sub_outside(pat, t, dm._text_style_spans(t), "{\\textstyle" + c + "}"))
        new[key] = t


def splice(pdf: Path, data: dict) -> tuple:
    """(data, number of displays replaced, note). `data` is glyphlines'
    lines.json dict; each page's `page` is the PDF's own page number.

    THE C ROUTE NAMES THE DISPLAY. A first version grouped our own lines by
    their fences and found 3 of the born set's 36 split displays: the split
    as often opens on the second line (`\\[ \\Bigr) . \\]` first), and a cases
    block's rows are typed text. So each C maths line whose fences balance
    takes the lines of ours that lie in its box (half their area or more),
    whatever their type, when ours visibly failed that display: one of our
    lines has unbalanced fences, or ours read it as two or more rows, or ours
    read it flat (no script, no fraction) where the C route's reading has
    structure. Measured on state 149's sets (T-0181, arm a): board unchanged,
    held-out mean 0.0422 -> 0.0414, 8 pages better, 1 worse (a C parser
    fault, P1). A display ours read with structure stays ours."""
    cfg = configured()
    if cfg is None:
        return data, 0, ""
    who = None
    done = 0
    for pg in data.get("pages") or []:
        lines = pg.get("lines") or []
        if not any(_is_maths(ln) or _mostly_inline_maths(ln)
                   for ln in lines if isinstance(ln.get("region"), dict)):
            continue
        page_c = _c_page(cfg, Path(pdf), int(pg.get("page") or 1))
        cl = [ln for ln in page_c
              if ln.get("type") == "math" and isinstance(ln.get("region"), dict)
              and fence_balance(ln.get("text")) == 0]
        cl = [ln for ln in cl if not any(
            o is not ln and _inside(_box(ln["region"]), _box(o["region"])) for o in cl)]
        taken: set = set()
        used: set = set()                # the C lines already spliced in
        add: dict = {}
        for c in cl:
            cb = _box(c["region"])
            mine = [i for i, ln in enumerate(lines)
                    if i not in taken and isinstance(ln.get("region"), dict)
                    and not ln.get("children_ids") and ln.get("type") not in _KEEP
                    and _inside_frac(_box(ln["region"]), cb) >= _COVER
                    and not any(o is not c and _inside_frac(_box(ln["region"]), _box(o["region"]))
                                >= _SHARED for o in cl)]
            # G1 (glyphdrill3-66's census of held-out regions the C route reads
            # exactly and the splice did not take): ours typed the display as
            # TEXT lines holding inline maths (ldow2014_paper_03 p6 `f_6(..) :=
            # Overlap(..)`, ws2526ueb00 p2 `X \cup Y := {..} oder ..`). Every
            # line of ours in the box is such a line, and each is mostly maths.
            inline = bool(mine) and all(_mostly_inline_maths(lines[i]) for i in mine)
            if not mine or not (any(_is_maths(lines[i]) for i in mine) or inline):
                continue
            # A C LINE NEVER STANDS BESIDE A KEPT LINE OF OURS THAT OVERLAPS IT
            # ON ITS OWN ROW (coordinator's guard, every trigger): held-out lib:a30b60dd1ebb p16's
            # `u_{A'}^{A}u_{A}^{B'}=|x|^{2}I_{A'}^{B'}` replaced only a stray
            # fragment `B'`, kept our line over the whole row of two
            # formulas, and the formula was set twice (unpaired_B 7 -> 26).
            if any(i not in mine and i not in taken and isinstance(ln.get("region"), dict)
                   and not ln.get("children_ids") and ln.get("type") not in _KEEP
                   and _same_row_overlap(cb, _box(ln["region"]))
                   and not _no_formula(ln.get("text"))
                   for i, ln in enumerate(lines)):
                continue
            split = any(_is_maths(lines[i]) and fence_balance(lines[i].get("text")) != 0 for i in mine)
            # ...OR ROWS OF ONE ARRAY: ours read a matrix or a cases block row
            # by row, each row balancing its own fences (born-0107's tall
            # parentheses came out `(` and `)` on every row), and the C route
            # reads one array over two or more rows of ours. Only an array
            # environment: the C route's `aligned` was its own stacking in the
            # all-displays arm's losses (born-0034, born-0113).
            # ...OR A DISPLAY OURS SPLIT INTO ROWS, fences or not (held-out
            # lib:8fb4c29480b2 p4: `\frac{\Delta t}{2}\partial_{tt}\theta = ..`
            # came out as one line of numerators and one of `2 2 2`) ...
            rows_split = _rows(lines, mine) >= 2
            # ...OR A DISPLAY OURS READ FLAT: no script, no fraction, where the
            # C route's reading of the same box has them (8fb4's
            # `\theta\ast n+12` for `\theta^{\ast n+\frac{1}{2}}`).
            flat = (any(_is_maths(lines[i]) for i in mine)
                    and all(not _STRUCT.search(lines[i].get("text") or "") for i in mine
                            if _is_maths(lines[i]))
                    and bool(_STRUCT.search(c.get("text") or "")))
            # ...OR BRACKETS OURS LEFT UNSIZED around a fraction, where the
            # C reading sizes them (held-out Chats-5 p6: ours
            # `\ln (1 + \frac{1}{n} )`, the page and the C route
            # `\ln\left(1+\frac{1}{n}\right)`; LatinModernMath's size
            # variants come with the plain `(` as their ToUnicode).
            unsized = (any(_is_maths(lines[i]) and "\\frac" in (lines[i].get("text") or "")
                           and not _SIZED.search(lines[i].get("text") or "") for i in mine)
                       and bool(_SIZED.search(c.get("text") or "")))
            # ...OR A FRACTION OURS READ FLAT: the C reading of the box sets
            # more \frac than ours (held-out sigma26-090 p28: ours
            # `-\pi4 \sqrt2\tau ip`, the C route `-\frac{4}{\pi}\sqrt{\frac{2ip}
            # {\tau}}`). Traced over arm (b)'s pages (state 152): every
            # display with this condition was a gain, none a loss.
            more_fracs = (_fractions(c.get("text"))
                          > sum(_fractions(lines[i].get("text")) for i in mine))
            # ...OR LIMITS OURS LOST ON A BIG OPERATOR: the C reading puts
            # more scripts on \sum, \prod, \int, \lim, ... than ours
            # (heldout2 lib:7d0e122ab412 p391: ours `Q(v) =^{n} \sigma_k ..`,
            # the C route `Q(v)=\sum_{k=1}^{n}\sigma_{k}..`; sigma26-090 p28's
            # `v\in\prod V` for `\prod_{v\in V(\Gamma)}`)
            more_limits = (len(_OPLIM.findall(c.get("text") or ""))
                           > sum(len(_OPLIM.findall(lines[i].get("text") or "")) for i in mine))
            # G1 MAKES A TEXT LINE ELIGIBLE, IT DOES NOT TRIGGER: as its own
            # trigger it replaced board lib:b21e554b9232 p201's inline line,
            # which ours read exactly, with a C display (0 -> 0.0037). The
            # evidence below still has to say the C reading is better.
            # ...OR A CONSTRUCT OURS CANNOT SET AT ALL, which the C reading
            # sets and ours lacks (`_UNSETTABLE`): there ours is wrong by
            # construction, whatever its structure otherwise.
            unsettable = any(rx.search(c.get("text") or "")
                             and not any(rx.search(lines[i].get("text") or "") for i in mine)
                             for rx in _UNSETTABLE)
            # ...OR A DISPLAY OURS LEFT IN PIECES: typed as a display, but set
            # as two or more `$..$` runs with words between, which no display
            # is (held-out lib:8ca48a6a4709 p130: `$T0 = \biggl\{..\biggr\}$ and
            # \textbf{W} $= \langle s\rangle$ where $\dot{s} = ..$`, its
            # matrices beside it as `$\xi$ 0 0 1`).
            pieces = any(_is_maths(lines[i]) and (lines[i].get("text") or "").count("$") >= 4
                         for i in mine)
            # ...OR A DISPLAY IN PIECES THAT LIE OVER EACH OTHER on one row: the rows of a matrix and the line with its
            # empty brackets (the same page's `T0[s] = \biggl\{\biggl( \biggr) \mid ..`, lib:daabfbd3281b p33's
            # `D([| ; e_{1} ; |])`), a pair of tall brackets and what they hold (2507.21892 p6). The line covers its
            # pieces, so `_rows` counts one; and "flat" took it only as long as ours read none of its scripts.
            # Not for a C line left as plain text, nor for one that is broken itself (`_BROKEN_C`).
            set_c = (c.get("text") or "").lstrip().startswith("\\[") and not _BROKEN_C.search(c.get("text"))
            beside = set_c and any(
                i < j and _is_maths(lines[i]) and _is_maths(lines[j])
                and _same_row_overlap(_box(lines[i]["region"]), _box(lines[j]["region"])) for i in mine for j in mine)
            # ...OR A ROOT OURS LOST: heldout2 lib:f0f0b38843de p2, ours `\frac{\overline{\pi}}{2}`, the C route
            # `\frac{\sqrt{\pi}}{2}`. `more_fracs` took it as long as ours had read no fraction of it. Only where the page
            # has the sign: ours left a `\surd` without its radicand in a line that reaches into the box, here at the
            # end of the text above, for the sign hangs from its top edge.
            surds = [i for i, ln in enumerate(lines)
                     if i not in taken and isinstance(ln.get("region"), dict) and not ln.get("children_ids")
                     and _BARE_ROOT.search(ln.get("text") or "") and _inside_frac(_box(ln["region"]), cb) > 0]
            more_roots = set_c and bool(surds) and (len(_ROOT.findall(c.get("text") or ""))
                                          > sum(len(_ROOT.findall(lines[i].get("text") or "")) for i in mine))
            # ...OR ONE DISPLAY IN PIECES SIDE BY SIDE: two formulas of ours less than an em apart on one row, and the C
            # reading has one. Displays that are set beside each other stand further apart, as does a number.
            apart = set_c and any(_beside(lines[i], lines[j]) for i in mine for j in mine if i < j)
            # ...OR A SCRIPT OURS HUNG ON NOTHING: our script hanger found no base to the left of a script and wrote an
            # empty group (`{}_{U}\!\int_{i}^{\varepsilon}`: a limit wider than its integral, `{}_{1}L_{3/2}`), where the C
            # reading sets the box with scripts and no empty base. On the 99 judged outside pages (judge 9831767, whole
            # page, HEAD) such lines carry 8x the misplaced rate of other maths lines; no other trigger took them.
            empty_base = (set_c and any(_is_maths(lines[i]) and _EMPTY_BASE.search(lines[i].get("text") or "") for i in mine)
                          and not _EMPTY_BASE.search(c.get("text") or "") and bool(_STRUCT.search(c.get("text") or "")))
            if (not split and not rows_split and not flat and not unsized and not more_fracs
                    and not more_limits and not unsettable and not pieces and not beside
                    and not more_roots and not apart and not empty_base):
                continue
            # ...AND ONLY A READING THAT CARRIES THE DISPLAY. held-out Chats-5
            # p6: ours split `\sum_{n=1}^{\infty}(-1)^{n}\ln(1+\frac{1}{n})`
            # into its `\infty` row and the rest, and the C route read the
            # box as `-`: the splice took it and the whole formula was lost.
            if _symbols(c.get("text")) < _SYMBOLS_KEPT * sum(_symbols(lines[i].get("text")) for i in mine):
                continue
            # ...AND NOT A READING THAT LEFT A CHARACTER UNREAD where ours read them all: held-out lib:a5bfafbb1e44 p8
            # sets its minus in a Word-made cmsy whose code 0 has no ToUnicode; ours knows it, the C route wrote U+FFFD
            # (`(1 \ufffd (1 \ufffd \rho)`) and the splice took it, 6 unread characters in the drill.
            if "\ufffd" in (c.get("text") or "") and not any("\ufffd" in (lines[i].get("text") or "") for i in mine):
                continue
            # ...AND NOT A READING THAT HUNG A WHOLE DISPLAY AS A SCRIPT (`hung_display`): a parser fault of the C
            # route, and ours, broken as it may be, sets the display's own baseline.
            if hung_display(c.get("text")):
                continue
            # ...AND NOT A READING THAT IS NO DISPLAY: the C route wrote 85a5d03c p5's diagram and 7543e099 p6's as
            # running text (`Im(H') xPm(H') B..`), and the splice set it where ours had maths. Whole page, 99 judged
            # pages: 2 splices, both on pages the splice made worse; on 200 fresh outside pages it refused 2 more, on one
            # page, and the page went 39 -> 19 findings.
            if not (c.get("text") or "").lstrip().startswith("\\["):
                continue
            # ...AND NOT A READING THAT LOST LIMITS OURS READ on a big operator: 73753d3e p8 (outside) set
            # `\Bigl( .. + \sum\limits_{\ell(\tau')<\ell(\tau)} .. \Bigr)`, the C route a `\binom` with a bare
            # `\sum\quad`, its limits made the binomial's lower row. The judge (inkdrill 2ee9aa0, 305 outside pages):
            # page 0 -> 2 findings; the guard refuses 5 of 195 splices, the 2 there and 3 the judge called equal.
            if (len(_OPLIM.findall(c.get("text") or ""))
                    < sum(len(_OPLIM.findall(lines[i].get("text") or "")) for i in mine)):
                continue
            # ...AND NOT A READING THAT TOOK A WORD OURS SET AS TEXT for maths: e1ccf949 p26 (outside), three cases
            # blocks whose `if\ d_{\alpha}(..)` the C route wrote `ifd_{\alpha}(..)`, the word in maths italics.
            # Judge: page 0 -> 2 findings; the guard refuses 7 of 195 splices, the 3 there and 4 the judge called equal.
            if _words_lost(sum((_text_words(lines[i].get("text")) for i in mine), collections.Counter()), c.get("text")):
                continue
            # ...AND NOT A READING THAT LOST A RELATION ours read: a display's
            # `=`, `<`, `\leq`, `\in` carry what it says, and a C reading with
            # fewer of them than our lines has dropped or merged one, however
            # much structure it gained elsewhere.
            # A SIGN THE C ROUTE LEFT UNREAD IN PLACE (`\text{ ĺ }`, `_UNMAPPED`) is not a relation it dropped: it is
            # one it could not name. Open page 0d07a4c8 p12: the C route has no name for mathabx's barred \leq, ours
            # reads it, and once ours wrote it `\leq` rather than `\varleq` (ruling B) this guard counted it and kept
            # ours' flat `|A1| \leq KK-4\delta||aa|..` over the C reading's fraction and integral (judge 61 -> 89).
            if (_relations(c.get("text")) + len(_UNMAPPED.findall(c.get("text") or ""))
                    < sum(_relations(lines[i].get("text")) for i in mine)):
                continue
            # ...AND IT TAKES WITH IT A STALE LINE OF OURS LYING INSIDE ITS BOX
            # whose glyphs it now holds, of any type but a container (heldout2
            # lib:7d0e122ab412 p391: the limits ours split off `\sum` stayed
            # behind as a section_header `k∑=1 p+1 p+q` inside the display's
            # region; the judge paired the page's glyphs with that copy and
            # charged the C line's own: unpaired_B 27 -> 37; inkdrill-11).
            ct = _alnum(c.get("text"))
            mine = mine + [i for i, ln in enumerate(lines)
                           if i not in mine and i not in taken
                           and isinstance(ln.get("region"), dict)
                           and not ln.get("children_ids") and ln.get("type") not in _CONTAINERS
                           and _inside_frac(_box(ln["region"]), cb) >= 0.9
                           and _alnum(ln.get("text")) <= ct]
            if who is None:
                who = identity(cfg[:2])
            taken.update(mine)
            used.add(id(c))
            src = who
            if _unmapped(c.get("text")):
                alt = _pr_display(Path(pdf), int(pg.get("page") or 1), cb)
                if alt is not None:
                    c, src = alt, "pdfreader " + identity([pdfreader_bin()])
            add[mine[0]] = [_c_line(lines[mine[0]], c, src, [lines[i] for i in mine])]
            _text_size_ops(add[mine[0]][0], [lines[i] for i in mine])
            if more_roots:
                # the display holds the sign now
                for i in surds:
                    if i not in mine:
                        for key in ("text", "text_display"):
                            lines[i][key] = _LONE_SURD.sub("", lines[i].get(key) or "")
            done += 1
        # A ROW OF C DISPLAYS IN ONE LINE OF OURS: ours set two or more
        # displays that stand side by side as one maths line (held-out
        # lib:2e7715ad935a p202 `Fs \mapstochar\rightarrow F\alpha s-1, vsk ..`
        # over the C route's `F_{s}\mapsto F_{\alpha s-1},` and
        # `v_{s}^{k}\mapsto ..`; lib:a30b60dd1ebb p16's three formulas of one
        # row). No single C box covers half of our line, so the test above
        # never sees it. The line takes the C lines of its row, as ONE record
        # (`_one_row`).
        sizes = collections.Counter()
        for ln in lines:
            sizes[ln.get("font_size") or 0] += len(ln.get("text") or "")
        body = sizes.most_common(1)[0][0] if sizes else 0
        for i, ln in enumerate(lines):
            if (i in taken or not isinstance(ln.get("region"), dict) or ln.get("children_ids")
                    or ln.get("type") in _KEEP or not _is_maths(ln)):
                continue
            ob = _box(ln["region"])
            row = [c for c in cl if id(c) not in used
                   and _inside_frac(_box(c["region"]), ob) >= _COVER
                   and _same_row_overlap(_box(c["region"]), ob)]
            if len(row) < 2:
                continue
            row.sort(key=lambda c: _box(c["region"])[0])
            # ...SIDE BY SIDE: no two overlap in x. Stacked C lines are one
            # display's pieces (lib:1184a1a2e3b8 p290: `\prod` and its limit
            # `i,j:i\in\mathrm{supp}(\mathbf{p})`), not a row of displays.
            if any(_box(row[j]["region"])[0] < _box(row[j - 1]["region"])[2]
                   for j in range(1, len(row))):
                continue
            # ...AS A LIST: every display but the last ends in `,` `;` or `:`.
            # A row of formulas is punctuated as one; the nodes of a diagram
            # are not (lib:45f88c7592a6 p159: `\mathbb{C}^{\times}`,
            # `\varepsilon_{\ast}\tilde{T}`, `T.` with their arrows lost).
            if not all(_LIST_END.search(c.get("text") or "") for c in row[:-1]):
                continue
            # ...each a FORMULA, not punctuation: heldout2 sigma26-082 p22's
            # `\[ = , = , = , \]` became three C lines `\[ , \]`, the `=` lost
            if not all(_alnum(c.get("text")) for c in row):
                continue
            # ...and only when the C lines carry the line (as above)
            if sum(_symbols(c.get("text")) for c in row) < _SYMBOLS_KEPT * _symbols(ln.get("text")):
                continue
            # ...and keep every relation ours read (as above)
            if sum(_relations(c.get("text")) for c in row) < _relations(ln.get("text")):
                continue
            if who is None:
                who = identity(cfg[:2])
            # ...TAKING WITH THEM a stale line of ours inside one of their
            # boxes whose glyphs they now hold, as above (held-out
            # lib:a30b60dd1ebb p16 kept a fragment `\[ B^{\prime} \]` beside
            # the row that replaced its line: the formula's `B'` set twice)
            stale = [j for j, o in enumerate(lines)
                     if j != i and j not in taken and isinstance(o.get("region"), dict)
                     and not o.get("children_ids") and o.get("type") not in _CONTAINERS
                     and any(_inside_frac(_box(o["region"]), _box(c["region"])) >= 0.9
                             and _alnum(o.get("text")) <= _alnum(c.get("text")) for c in row)]
            taken.add(i)
            taken.update(stale)
            used.update(id(c) for c in row)
            add[i] = [_c_line(ln, _one_row(row, max(ln.get("font_size") or 0, body)), who,
                              [ln] + [lines[j] for j in stale])]
            done += 1
        if taken:
            pg["lines"] = [x for i, ln in enumerate(lines)
                           for x in (add[i] if i in add else [ln] if i not in taken else [])]
    note = ("%d display(s) split across fences read by the C route (%s)" % (done, who)) if done else ""
    return data, done, note
