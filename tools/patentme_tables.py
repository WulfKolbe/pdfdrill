r"""T-0179: PatentME formula tables -- the patent's own image above the LaTeX of
each reading, rendered (owner, 2026-11-29; contract: ~/drillgroup/contracts/
patentme-ink.md, confirmed by inkdrill-11).

usage: python3 tools/patentme_tables.py OUTDIR [--keys FILE] [--csv FILE]
                                         [--batch 500] [-j 4]

Reads ~/PatentME-600k/PatentME-600k_data_latex_p2t.csv by column name (read
only). --keys: one img_name per line; the batches follow that order. Without
it, every row in the CSV's order.

Per batch, OUTDIR/batch-NNNN/:
  images.pdf          the TIFFs through img2pdf (lossless: CCITT kept as is),
                      page n = row n, at the image's own size (300 dpi)
  mathml.{tex,pdf}    latex_cleaned rendered, one formula per page
  p2t.{tex,pdf}       p2t_latex rendered, one formula per page
  rows.tsv            page, key, image, status and reason per source, face
  table.{tex,pdf}     per row: key, the image, the two renderings, at one scale
The TIFFs are read in place; nothing is copied.

T-0181: --eqlist FILE takes the rows from an eqlist TSV (tools/eqlist_born.py
writes one) instead of the CSV: any number of sources, named by the columns
<src>_latex/<src>_error, one <src>.pdf each, and a `sources` column in
rows.tsv. --preamble cm sets the readings in Computer Modern.

THE FACE (owner, 2026-11-29: "use Courier for the images set in Courier").
Each image is set in Times or in Courier, decided from the TIFF alone
(`face_of`): Courier is monoline -- its vertical and horizontal strokes are
equally thin -- and monospaced, so the centres of its full-size glyphs fall on
one pitch. A Courier row is rendered with `\patcourier` (a maths version of its
own: letters, digits and \mathrm/\mathbf/\mathit in Courier); every other row
keeps the Times setting, byte for byte.
"""
import argparse, csv, json, math, os, re, shutil, subprocess, sys, time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait


def wait_first(fs):
    return wait(list(fs), return_when=FIRST_COMPLETED)[0]

import numpy as np
from PIL import Image

PATENTME = os.path.expanduser("~/PatentME-600k")

RENDER_PREAMBLE = r"""\documentclass[12pt,border=1pt,multi=patrow]{standalone}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{amsmath}
\usepackage{newtxtext}
\usepackage{newtxmath}
% A letter maths has not is set from the text font. The OT1 maths fonts have
% no accented letters, no \l or \o and no degree sign, and 14 of the 1,000
% test rows used one; a T1 \mathrm would lose the upper-case Greek that
% \mathrm{\Delta} needs, so the characters are mapped, not the alphabets.
\newcommand{\pattext}[1]{\ifmmode\text{#1}\else#1\fi}
\DeclareUnicodeCharacter{00E9}{\pattext{\'e}}
\DeclareUnicodeCharacter{00E8}{\pattext{\`e}}
\DeclareUnicodeCharacter{00E0}{\pattext{\`a}}
\DeclareUnicodeCharacter{00E4}{\pattext{\"a}}
\DeclareUnicodeCharacter{00F6}{\pattext{\"o}}
\DeclareUnicodeCharacter{00FC}{\pattext{\"u}}
\DeclareUnicodeCharacter{00F9}{\pattext{\`u}}
\DeclareUnicodeCharacter{00B0}{\pattext{\textdegree}}
\DeclareUnicodeCharacter{00B7}{\ifmmode\cdot\else\textperiodcentered\fi}
\let\patl\l \DeclareRobustCommand{\l}{\pattext{\patl}}
\let\pato\o \DeclareRobustCommand{\o}{\pattext{\pato}}
\let\patAA\AA \DeclareRobustCommand{\AA}{\pattext{\patAA}}
% newtxmath takes \dot \ddot \dddot \vec from its symbol font (slots A4..AE);
% inside \mathrm or \mathbf amsmath would take the same slot from the text
% font, which has nothing there. These four keep their own font.
\expandafter\def\csname dot \endcsname{\mathaccent"02A4\relax}
\expandafter\def\csname ddot \endcsname{\mathaccent"02A5\relax}
\expandafter\def\csname dddot \endcsname{\mathaccent"02A8\relax}
\expandafter\def\csname vec \endcsname{\mathaccent"02AE\relax}
\newcommand{\patblank}{\phantom{X}}
% A row whose image is set in Courier: a maths version of its own, so the
% Times rows are untouched. Letters, digits and plain punctuation come from
% Courier; upper-case Greek keeps newtxmath's glyph (T1 Courier has none).
\DeclareMathVersion{courier}
\SetSymbolFont{operators}{courier}{T1}{pcr}{m}{n}
\SetMathAlphabet{\mathbf}{courier}{T1}{pcr}{b}{n}
\SetMathAlphabet{\mathit}{courier}{T1}{pcr}{m}{sl}
\makeatletter
\newcommand{\patcourier}{\fontfamily{pcr}\selectfont\mathversion{courier}%
  \@tfor\c:=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789./()[],;:\do
    {\mathcode\expandafter`\c=\numexpr"7000+\expandafter`\c\relax}%
  \@tfor\g:=\Gamma\Delta\Theta\Lambda\Xi\Pi\Sigma\Upsilon\Phi\Psi\Omega\do
    {\count@=\g\relax\ifnum\count@>"6FFF \advance\count@ by -"7000 \fi
     \expandafter\mathchardef\g=\count@}}
\makeatother
\begin{document}
"""
SOURCES = {
    "mathml": lambda r: (r["latex_cleaned"], r.get("latex_cleaned_error") or ""),
    "p2t": lambda r: (r.get("p2t_body", r["p2t_latex"]),
                      "" if r.get("p2t_ok") == "1" else (r.get("p2t_error") or "p2t_ok=0")),
}
LABEL = {"mathml": "MathML", "p2t": "pix2text"}

# THE EQLIST MODE (T-0181, owner 2026-11-30: "a comparable format for our own
# eqlists corpus"). The rows come from an eqlist TSV instead of the PatentME
# CSV: id, image (a crop PNG carrying its dpi), display_type, face, and per
# source <src>_latex and <src>_error, the sources in the header's order. No
# label is searched or cut (an author display has no number in its LaTeX, and
# the crop is the reader's box), so images-clean.pdf is images.pdf. rows.tsv
# gets a `sources` column naming them (inkdrill-11, 2026-11-30).
EQLIST = {"on": False, "preamble": "times"}

CM_PREAMBLE = r"""\documentclass[12pt,border=1pt,multi=patrow]{standalone}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{amsmath,amssymb,bm}
\newcommand{\patblank}{\phantom{X}}
\begin{document}
"""


def set_eqlist(sources, preamble):
    """Switch this process to the eqlist mode with these sources (set in
    every worker too: the pool does not inherit module state)."""
    global SOURCES, LABEL
    EQLIST.update(on=True, preamble=preamble)
    SOURCES = {s: (lambda r, s=s: _eqlist_reading(r, s)) for s in sources}
    LABEL = {s: s for s in sources}


_TAG = re.compile(r"\\tag\*?\{([^{}]*)\}")


def _eqlist_reading(r, s):
    """(body, error) of one eqlist reading. Its equation number, `\\tag{..}`,
    is the label: taken out (it is not allowed inline) and kept in
    <src>_label, as T-0179 keeps the pix2text label."""
    t = r.get(s + "_latex") or ""
    # a reader that writes inline maths as `\\( .. \\)` (pdf2mmd3's C route,
    # T-0181: 140 of its displays "Bad math environment delimiter") is set
    # like one that writes `$ .. $`: the line rule below then sees a line
    t = re.sub(r"\\\(\s?(.*?)\s?\\\)", lambda m: "$" + m.group(1) + "$", t, flags=re.S)
    tags = _TAG.findall(t)
    if tags:
        r[s + "_label"] = " | ".join(tags)
        t = _TAG.sub(" ", t).strip()
    return t, r.get(s + "_error") or ""


# U+FFFD is a reading's mark of a glyph it could not read: shown, not fatal
EQLIST_EXTRA = r"""\usepackage{dsfont}
\DeclareUnicodeCharacter{FFFD}{\mbox{\fbox{\tiny ?}}}
% a free spacing accent is a text accent, in maths too (docmodel_six keeps it)
\DeclareUnicodeCharacter{00A8}{\ifmmode\text{\"{}}\else \"{}\fi}
\DeclareUnicodeCharacter{00AF}{\ifmmode\text{\={}}\else \={}\fi}
\DeclareUnicodeCharacter{00B4}{\ifmmode\text{\'{}}\else \'{}\fi}
\DeclareUnicodeCharacter{02C6}{\ifmmode\text{\^{}}\else \^{}\fi}
\DeclareUnicodeCharacter{02DC}{\ifmmode\text{\~{}}\else \~{}\fi}
\DeclareUnicodeCharacter{02D9}{\ifmmode\text{\.{}}\else \.{}\fi}
\DeclareUnicodeCharacter{02C7}{\ifmmode\text{\v{}}\else \v{}\fi}
\DeclareUnicodeCharacter{02D8}{\ifmmode\text{\u{}}\else \u{}\fi}
\DeclareUnicodeCharacter{02DA}{\ifmmode\text{\r{}}\else \r{}\fi}
"""


def _line_text(b):
    """A line's text outside `$...$` with `#`, `%` and `&` escaped."""
    out, i, maths, depth = [], 0, False, 0
    while i < len(b):
        c = b[i]
        if c == "\\" and i + 1 < len(b):
            out.append(b[i:i + 2]); i += 2; continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == "$" and depth == 0:
            maths = not maths
        elif not maths and c in "#%&":
            c = "\\" + c
        out.append(c); i += 1
    return "".join(out)


def _is_line(b):
    """A reading that is a LINE, text with inline maths, not one formula: a
    `$` at brace depth 0 (`\\text{if $i=1$}` inside a formula is not one)."""
    depth, esc = 0, False
    for c in b:
        if esc:
            esc = False
        elif c == "\\":
            esc = True
        elif c == "{":
            depth += 1
        elif c == "}":
            depth = max(0, depth - 1)
        elif c == "$" and depth == 0:
            return True
    return False


def read_eqlist(path):
    """(rows, sources) of an eqlist TSV."""
    csv.field_size_limit(1 << 30)
    with open(path, newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        sources = [c[:-6] for c in rd.fieldnames if c.endswith("_latex")]
        rows = []
        for r in rd:
            r["img_name"], r["image_link"] = r["id"], os.path.abspath(r["image"])
            r["display_type"] = r.get("display_type") or "block"
            rows.append(r)
    if not sources:
        raise SystemExit("%s: no <source>_latex column" % path)
    return rows, sources


def eqlist_images(rows):
    """Per row px and dpi from the crop itself; nothing is cut."""
    for r in rows:
        r["label_boxes"] = []
        try:
            with Image.open(r["image_link"]) as im:
                r["px"] = im.size
                dpi = (im.info.get("dpi") or (0, 0))[0]
                if not dpi:
                    raise ValueError("the PNG states no dpi")
                r["dpi"] = page_dpi(im.size, float(dpi))
                if not (np.asarray(im.convert("L")) < 128).any():
                    r["image_note"] = "empty image: the crop has no ink"
        except Exception as e:                               # noqa: BLE001
            r["px"], r["dpi"] = (300, 300), 300.0
            r["image_note"] = "image unreadable, white page: %s" % (str(e)[:80] or type(e).__name__)

# ---- the formula label: "[Equation 1]", "Formula (2)", a trailing "(4)" ------
# Owner, 2026-11-29: the formula-number text is removed from the formulas
# wherever the MathML (and so latex_cleaned) lacks it -- from the pix2text
# reading by a search on its visible characters, and from the image by the
# label boxes of a blob OCR (--labels).

# commands that only change the face or the spacing: invisible for the search
_FACE = {"mathrm", "mathsf", "mathtt", "mathbf", "mathit", "boldsymbol", "bm", "text", "textrm",
         "textbf", "textit", "textsf", "texttt", "rm", "bf", "it", "sf", "tt", "tiny", "small",
         "scriptsize", "footnotesize", "large", "Large", "operatorname", "mathnormal", "displaystyle",
         "textstyle", "scriptstyle", "lbrack", "rbrack", "left", "right", "big", "Big", "bigl", "bigr",
         "Bigl", "Bigr"}
_GAP = {"quad", "qquad", "hfill", "space", "enspace", "hspace", "break", "cdots", "ldots", "dots",
        "cdot", "newline"}
_STRUCT = re.compile(r"\\begin\{(?:array|tabular)\}\s*\{[^{}]*\}|\\begin\{[^{}]*\}|\\end\{[^{}]*\}|\\\\|&")
_CHARCMD = {"lbrack": "[", "rbrack": "]"}

_LABEL_WORD = (r"(?:math(?:ematical)?(?:figure|formula|expression)?|relational(?:expression)?|"
              r"general(?:formula)?|chemical(?:formula)?|numerical(?:formula)?|conditional(?:expression)?|"
              r"equation|formula|formule|fomula|expression|relationship|relation|gleichung|formel|eqn|eq)+")
# `+`: a label name may run several words together, "[Relational Formula 1]",
# "[Mathematical Equation 2]" -- the flat text has no spaces between them
_NUMBER = r"(?:[a-z]?-?\d+(?:[.\-]\d+)*[a-z]?|[ivx]+|[a-z])(?![a-z0-9])"
# the label on the flat text (lower case, no spaces): "[mathfigure6]", "formula(1)", "eq.5", "(2)", "[6]"
_LABEL_RE = re.compile(r"[\[(]?" + _LABEL_WORD + r"[.,:\-]?[\[(]?" + _NUMBER + r"[\])]{0,2}[.,:;]?"
                   r"|[\[(](?:" + _LABEL_WORD + r")?[.,\-]?" + _NUMBER + r"[\])][.,:;]?", re.I)


def _flatten(t):
    """[(char, index in t)] of the visible characters, and the set of indices that are gap."""
    out, gaps = [], []
    i = 0
    while i < len(t):
        m = _STRUCT.match(t, i)
        if m:
            gaps.append((i, m.end(), "row"))
            if m.group(0) != "&":
                out.append(("\x01", i))         # a row break: no label runs across it
            i = m.end(); continue
        c = t[i]
        m = re.match(r"\\(?:left|right)(?![A-Za-z])\s*(\\[A-Za-z]+|\\.|.)", t[i:])
        if m:
            d = m.group(1)                       # a sized delimiter: its bracket is ink, `.` is not
            d = _CHARCMD.get(d[1:], d) if d.startswith("\\") else d
            if d in "()[]|":
                out.append((d, i + m.start(1)))
            i += m.end(); continue
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)\*?|\\(.)", t[i:], re.S)
            if m is None:                    # a lone backslash at the end: no character, no command
                i += 1; continue
            name = m.group(1) or m.group(2)
            j = i + m.end()
            if name in _CHARCMD:
                out.append((_CHARCMD[name], i))
            elif name in ("hspace",):
                k = t.find("}", j)
                gaps.append((i, k + 1 if k > 0 else j, "gap")); j = k + 1 if k > 0 else j
            elif name in _GAP or name in (",", ";", ":", "!", " "):
                # a control space `\ ` is a third of an em: narrower than half
                # a character's height (glyphdrill3-66's rule (a)), so one is
                # thin -- `W L \ (P13)` is the formula's own -- and two are a gap
                gaps.append((i, j, "gap" if name not in (",", "!", ";", ":", " ") else "thin"))
            elif name in _FACE:
                pass
            else:
                out.append(("\x00", i))          # any other command is formula content
            i = j; continue
        if c in "{}_^":                 # braces and script marks are structure, not ink
            i += 1; continue
        if c == "~":
            gaps.append((i, i + 1, "thin")); i += 1; continue
        if c.isspace():
            i += 1; continue
        out.append((c, i)); i += 1
    return out, gaps


def _gap_between(gaps, a, b):
    """The kind of space between original positions a and b: 'row', 'gap', or None."""
    kinds = [k for s, e, k in gaps if s >= a and e <= b]
    if "row" in kinds:
        return "row"
    if "gap" in kinds or kinds.count("thin") >= 2:
        return "gap"
    return None


def _cut(t, a, b):
    """t without the characters in [a, b), except braces and \\left/\\right,
    whose delimiter becomes the invisible `.` (the result stays balanced)."""
    keep = []
    seg = t[a:b]
    i = 0
    while i < len(seg):
        m = re.match(r"\\(left|right)(?![A-Za-z])\s*(\\[A-Za-z]+|\\.|.)?", seg[i:])
        if m:
            keep.append("\\" + m.group(1) + "."); i += m.end(); continue
        if seg.startswith("\\\\", i):
            keep.append("\\\\"); i += 2; continue      # a row break is structure: kept
        if seg[i] == "\\":
            m = re.match(r"\\(?:[A-Za-z]+\*?|.)", seg[i:], re.S); i += m.end() if m else 1; continue
        if seg[i] in "{}&":
            keep.append(seg[i])
        i += 1
    return t[:a] + "".join(keep) + t[b:]


_EMPTY_FIRST_ROW = re.compile(
    r"(\\begin\{array\}\s*\{[^{}]*\}|\\begin\{(?:aligned|matrix|gathered)\})"
    r"(?:\s|[{}_^~&]|\\(?:mathrm|mathbf|mathsf|text|bf|rm|boldsymbol)(?![A-Za-z])|\\[,;:! ])*\\\\")

# the space a label leaves behind, as whole commands
# ONE TOKEN AT THE END, removed in a loop: the earlier `(?:...|(?:\.\s*){2,})+$`
# nested two quantifiers, and on row 201,300's `. . . . (60 dots) =0` it
# backtracked for minutes (T-0179 ser7 batch-0403)
_TRAIL_TOKEN = re.compile(r"(?:\s|~|\\[,;:!> ]|\\q?quad\b|\\hfill\b|\\enspace\b|\\space\b|\\break\b|"
                          r"\\hspace\*?\{[^{}]*\}|\\[lc]?dots\b|\\cdot\b)$")
_TRAIL_DOTS = re.compile(r"(?<!\\left)(?<!\\right)\.(?:[ \t]*\.)+[ \t]*$")


class _TrailGap:
    """`_TRAIL_GAP.sub("", t)`, linear: strip whitespace and gap commands
    from the end one at a time, and a run of two or more dots."""

    @staticmethod
    def sub(_repl, t):
        while True:
            m = _TRAIL_TOKEN.search(t[-64:]) or _TRAIL_DOTS.search(t[-4096:])
            if not m or m.end() == m.start():
                return t
            t = t[:len(t) - (m.end() - m.start())]


_TRAIL_GAP = _TrailGap()
_LEAD_GAP = re.compile(r"^(?:\s|~|\\[,;:!> ]|\\q?quad\b|\\hfill\b|\\enspace\b|\\space\b|"
                       r"\\hspace\*?\{[^{}]*\}|[:.,])+")


class LabelTimeout(RuntimeError):
    """A label search ran past its per-row limit."""


def limited(fn, *args, seconds=2.0):
    """fn(*args) with a hard wall-clock limit (SIGALRM; the main thread of a
    process, which each worker of the batch pool is). Raises LabelTimeout.
    Elsewhere -- a thread -- fn runs unlimited."""
    import signal
    import threading
    if threading.current_thread() is not threading.main_thread():
        return fn(*args)

    def _hit(*_):
        raise LabelTimeout("label search timeout %g s" % seconds)
    old = signal.signal(signal.SIGALRM, _hit)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return fn(*args)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def strip_label(latex):
    """(reading without its label, the label text) -- or (latex, None)."""
    body, label, _places = strip_label_where(latex)
    return body, label


def strip_label_where(latex):
    """strip_label, plus where each label stood: "tail", "head" (before the
    formula on its line) or "head_row" (on a row of its own above it)."""
    t = latex or ""
    t = re.sub(r"\\tag\*?\s*\{[^{}]*\}", "", t)
    tagged = t != (latex or "")
    flat, gaps = _flatten(t)
    s = "".join(c for c, _ in flat).lower()
    found = []
    cuts = []
    places = []
    f0 = 0
    while f0 < len(s) and s[f0] == "\x01":
        f0 += 1                              # rows that open the reading
    # at the end (rows that close the reading may follow)
    for m in _LABEL_RE.finditer(s, f0):
        if not re.fullmatch(r"[.,;\x01]*", s[m.end():]):
            continue
        st = m.start()
        j = st
        while j > f0 and s[j - 1] in ".\u2026\u00b7":
            j -= 1
        led = st - j >= 2
        if led:
            st = j                          # a dot leader belongs to the label
        if st <= f0:
            break                           # the label is all there is
        a = flat[st][1]; b = flat[m.end() - 1][1] + 1
        bare = not re.search(_LABEL_WORD, s[m.start():m.end()], re.I)
        own_row = s[st - 1] == "\x01"      # the label stands on a row of its own
        before = flat[st - 1][1] + 1
        if bare and not led and not own_row and not _gap_between(gaps, before, a):
            break
        found.append(t[a:b]); cuts.append((a, b)); places.append("tail"); break
    # at the start
    m = _LABEL_RE.match(s, f0)
    if m and re.search(r"[^\x01.,;]", s[m.end():]):
        a = flat[f0][1]; b = flat[m.end() - 1][1] + 1
        own_row = s[m.end()] == "\x01"
        bare = not re.search(_LABEL_WORD, s[m.start():m.end()], re.I)
        if (not bare) or own_row or _gap_between(gaps, b, flat[m.end()][1]):
            if not cuts or cuts[0][0] >= b:
                found.append(t[a:b]); cuts.append((a, b))
                places.append("head_row" if own_row else "head")
    if not found and not tagged:
        return latex, None, []
    for a, b in sorted(cuts, reverse=True):
        head = a == flat[f0][1]
        m = re.search(r"\\left\s*$", t[:a])
        if m:
            a = m.start()                   # the label's own \left goes with it
        t = _cut(t, a, b)
        if head:
            t = t[:a] + _LEAD_GAP.sub("", t[a:])
        else:
            t = _TRAIL_GAP.sub("", t[:a]) + t[a:]
    t = re.sub(r"\\(?:mathrm|text|textrm|mathbf|mathit|mathsf|mathtt|textbf|boldsymbol|bm)\s*\{[\s~]*\}", "", t)
    # a first row the label leaves empty goes, or it would set a blank line
    t = _EMPTY_FIRST_ROW.sub(lambda m: m.group(1), t)
    t = _TRAIL_GAP.sub("", t).strip()      # an emptied wrapper may have stood after the gap
    while t.endswith("\\") and not t.endswith("\\\\"):
        t = t[:-1].rstrip()                 # never end on a lone backslash
    return t, (" | ".join(found) if found else "\\tag"), places



class CompileTimeout(RuntimeError):
    """pdflatex ran past its wall-clock limit and was killed."""


def pdflatex(tex_path, timeout=60):
    """(rc, log). A run past `timeout` seconds is killed and raises
    CompileTimeout: T-0179's ser7 batch-0410 ran 60 min on one row's
    unbalanced `\\mathrm{... \\}` before it was stopped by hand."""
    d, f = os.path.split(tex_path)
    try:
        subprocess.run(["pdflatex", "-interaction=nonstopmode", f], cwd=d, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CompileTimeout("%s: pdflatex killed after %d s" % (f, timeout))
    rc = 0 if os.path.isfile(tex_path[:-4] + ".pdf") else 1
    try:
        log = open(tex_path[:-4] + ".log", errors="replace").read()
    except FileNotFoundError:
        log = ""
    return rc, log


def balanced(body):
    """Braces balance, `\\{` and `\\}` not counted, and never close below 0.
    An unbalanced body makes TeX read past its row (a runaway argument), and
    the error is then reported at the end of the file, against another row."""
    depth, i = 0, 0
    while i < len(body):
        c = body[i]
        if c == "\\":
            i += 2; continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0


def _marks(log):
    return [(m.start(), int(m.group(1))) for m in re.finditer(r"PATROW (\d+)", log)]


def _row_at(marks, pos):
    row = None
    for p, n in marks:
        if p < pos:
            row = n
        else:
            break
    return row


def errors(log):
    """{row: first TeX error} -- an error belongs to the last row named before it."""
    marks, out = _marks(log), {}
    for e in re.finditer(r"\n! ([^\n]*)", log):
        out.setdefault(_row_at(marks, e.start()), e.group(1).strip())
    return out


def missing(log):
    marks, out = _marks(log), {}
    for e in re.finditer(r"Missing character: There is no .+? in font ([^!\n]+)!", log):
        out.setdefault(_row_at(marks, e.start()), "missing glyph in " + e.group(1).strip())
    return out


def render(rows, stem, src):
    """stem.tex/.pdf, one formula per page; returns [(status, reason)]."""
    status, bodies = [], []
    for r in rows:
        body, err = SOURCES[src](r)
        if err or not (body or "").strip():
            status.append(("no_reading", err or "empty"))
            bodies.append(None)
        elif not balanced(body):
            status.append(("not_compiled", "unbalanced braces"))
            bodies.append(None)
        else:
            status.append(("ok", ""))
            bodies.append(body.replace("\n", " "))
    try:
        log = _render_batch(rows, stem, status, bodies)
    except (CompileTimeout, RuntimeError) as e:
        log = _render_rows(rows, stem, status, bodies, str(e))
    for n, why in missing(log).items():
        if n is not None and status[n - 1][0] == "ok":
            status[n - 1] = ("missing_glyph", why)
    # A RENDERING WITH NO INK IS NOT A RENDERING (coordinator, T-0179: 340
    # rows were ok with an empty page). Batch 1301 row 64's p2t reading,
    # `{}_{N^{slot}_{symb}} \! \! \! ...` (40 negative thin spaces), moves its
    # formula out of the cropped page.
    inks = page_inks(stem + ".pdf")
    if inks is not None and len(inks) == len(rows):
        for n, has in enumerate(inks, 1):
            if not has and status[n - 1][0] in ("ok", "missing_glyph"):
                status[n - 1] = ("empty_rendering", "no ink on its page")
    return status


def page_inks(pdf):
    """[True when the page carries ink] per page, by ghostscript's bbox
    device (an empty page reports 0 0 0 0); None when gs fails."""
    try:
        r = subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=bbox", pdf],
                           capture_output=True, text=True, timeout=300)
    except Exception:                                        # noqa: BLE001
        return None
    bbs = re.findall(r"%%BoundingBox: (-?\d+) (-?\d+) (-?\d+) (-?\d+)", r.stderr + r.stdout)
    return [not (x0 == x1 or y0 == y1) for x0, y0, x1, y1 in ((int(a), int(b), int(c), int(d))
                                                            for a, b, c, d in bbs)]


def _write_tex(rows, stem, bodies):
    with open(stem + ".tex", "w") as fh:
        pre = CM_PREAMBLE if EQLIST["preamble"] == "cm" else RENDER_PREAMBLE
        if EQLIST["on"]:
            pre = pre.replace("\\begin{document}", EQLIST_EXTRA + "\\begin{document}")
        fh.write(pre)
        for n, (r, b) in enumerate(zip(rows, bodies), 1):
            if b is None:
                inner = r"\patblank"
            elif EQLIST["on"] and _is_line(b):
                # set as the line it is: text with its own inline maths, its
                # text's TeX specials escaped as a reader of MMD sets them
                inner = _line_text(b)
            elif r["display_type"] == "block":
                inner = "$\\displaystyle " + b + "$"
            else:
                inner = "$" + b + "$"
            if r.get("face") == "courier":
                inner = "\\patcourier" + inner
            fh.write("%% row %d %s\n\\message{PATROW %d}\\begin{patrow}%s\\end{patrow}\n"
                     % (n, r["img_name"], n, inner))
        fh.write("\\end{document}\n")


def _render_rows(rows, stem, status, bodies, why):
    """The fallback: each `ok` row compiled alone, 10 s each; a row that
    fails, or runs out of time, is not_compiled. Then the batch once more,
    with only the rows that compiled alone."""
    one = stem + "-row"
    for n, b in enumerate(bodies, 1):
        if b is None:
            continue
        keep = [None] * len(bodies); keep[n - 1] = b
        try:
            if os.path.exists(one + ".pdf"):
                os.remove(one + ".pdf")
            _write_tex(rows, one, keep)
            rc, log = pdflatex(one + ".tex", timeout=10)
            err = errors(log)
            if rc != 0 or err or log_pages(log) != len(bodies):
                status[n - 1] = ("not_compiled", (list(err.values()) or
                                 ["%d pages for %d rows" % (log_pages(log), len(bodies))])[0])
                bodies[n - 1] = None
        except CompileTimeout:
            status[n - 1] = ("not_compiled", "timeout 10 s alone")
            bodies[n - 1] = None
    for e in (".tex", ".pdf", ".log", ".aux"):
        try:
            os.remove(one + e)
        except FileNotFoundError:
            pass
    if os.path.exists(stem + ".pdf"):
        os.remove(stem + ".pdf")
    _write_tex(rows, stem, bodies)
    rc, log = pdflatex(stem + ".tex", timeout=120)
    if rc != 0 or log_pages(log) != len(rows):
        raise RuntimeError("%s: the batch fails even with the rows that compile alone, %d pages for %d rows "
                           "(after: %s)" % (stem, log_pages(log), len(rows), why))
    return log


def pdf_pages(path):
    """Pages of a PDF, read from the file (pdfinfo); 0 when unreadable."""
    try:
        out = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=60).stdout
        m = re.search(r"^Pages:\s+(\d+)", out, re.M)
        return int(m.group(1)) if m else 0
    except Exception:                                        # noqa: BLE001
        return 0


def log_pages(log):
    """The page count pdfTeX states in its log (0 when it wrote none)."""
    m = re.search(r"Output written on .*?\((\d+) pages?", log or "", re.S)
    return int(m.group(1)) if m else 0


def swallowed(log, n_rows):
    """{row: reason} for each row that SWALLOWED the rows after it: TeX never
    reached their PATROW mark and wrote no error. T-0179 batch 0140 row 274
    ends in `\\linebreak[ 2 4 )`: the optional argument reads on, looking for
    `]`, through rows 275-310, and 36 pages are gone without an error. The
    row before each missing run is the culprit."""
    seen = {int(x) for x in re.findall(r"PATROW (\d+)", log or "")}
    out = {}
    for n in range(2, n_rows + 1):
        if n not in seen and (n - 1) in seen:
            out[n - 1] = "swallowed the rows after it (no error from TeX)"
    return out


def _render_batch(rows, stem, status, bodies):
    for attempt in range(1, 22):
        if os.path.exists(stem + ".pdf"):
            os.remove(stem + ".pdf")
        _write_tex(rows, stem, bodies)
        rc, log = pdflatex(stem + ".tex", timeout=60)
        errs = errors(log)
        for n, why in swallowed(log, len(rows)).items():
            errs.setdefault(n, why)
        if rc == 0 and not errs:
            if log_pages(log) != len(rows):
                raise RuntimeError("%s: %d pages for %d rows" % (stem, log_pages(log), len(rows)))
            return log
        bad = [n for n in errs if n is not None and bodies[n - 1] is not None]
        if not bad:
            raise RuntimeError("%s: error not attributable to a row: %s" % (stem, errs))
        for n in bad:
            status[n - 1] = ("not_compiled", errs[n])
            bodies[n - 1] = None
    raise RuntimeError("%s: still failing after 21 compiles" % stem)


# ---- the face of an image: Times or Courier --------------------------------
def _runs_1d(v):
    """(start, end) of the True runs of a 1-d bool array."""
    d = np.diff(np.concatenate(([0], v.view(np.int8), [0])))
    s = np.flatnonzero(d == 1); e = np.flatnonzero(d == -1)
    return s, e


def _run_lengths(a):
    """Per ink pixel, the length of the horizontal run it lies in."""
    h, w = a.shape
    p = np.zeros((h, w + 1), dtype=bool); p[:, :w] = a
    f = p.ravel()
    starts = f & ~np.concatenate(([False], f[:-1]))
    rid = np.cumsum(starts)
    cnt = np.bincount(rid[f])
    out = np.zeros(f.size, dtype=np.int64); out[f] = cnt[rid[f]]
    return out.reshape(h, w + 1)[:, :w]


def stroke(a):
    """(stems/bars, stem width, bar thickness): median width of vertical
    strokes and median thickness of horizontal ones."""
    hr = _run_lengths(a); vr = _run_lengths(a.T).T
    ink = a
    stems = hr[ink & (vr >= 2 * hr)]
    bars = vr[ink & (hr >= 2 * vr)]
    if stems.size < 20 or bars.size < 20:
        return None
    sm = int(np.sort(stems)[stems.size // 2]); bm = int(np.sort(bars)[bars.size // 2])
    return round(sm / bm, 2), sm, bm


def components(a):
    """Bounding boxes (x0, x1, y0, y1, pixels) of 8-connected ink components,
    labelled over row runs with a union-find."""
    parent = []
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]; i = parent[i]
        return i
    runs = []                       # (y, s, e, id)
    prev = []
    for y in range(a.shape[0]):
        s, e = _runs_1d(a[y]); cur = []
        k = 0
        for i, j in zip(s.tolist(), e.tolist()):
            rid = len(parent); parent.append(rid)
            while k < len(prev) and prev[k][1] < i - 1 + 1 and prev[k][1] <= i - 1:
                k += 1
            m = k
            while m < len(prev) and prev[m][0] <= j:      # overlap incl. diagonal
                if prev[m][1] >= i:
                    ra, rb = find(rid), find(prev[m][2])
                    if ra != rb: parent[ra] = rb
                m += 1
            cur.append((i, j, rid)); runs.append((y, i, j, rid))
        prev = cur
    box = {}
    for y, i, j, rid in runs:
        r = find(rid); b = box.get(r)
        if b is None: box[r] = [i, j - 1, y, y, j - i]
        else:
            b[0] = min(b[0], i); b[1] = max(b[1], j - 1); b[2] = min(b[2], y); b[3] = max(b[3], y); b[4] += j - i
    return [tuple(b) for b in box.values()]


def pitch(a, lo=0.8):
    comps = [c for c in components(a) if c[4] >= 6]
    if len(comps) < 6:
        return None
    hs = sorted(c[3] - c[2] + 1 for c in comps)
    hmed = hs[len(hs) // 2]
    g = [c for c in comps if lo * hmed <= c[3] - c[2] + 1 <= 1.6 * hmed]
    xs = np.array([0.5 * (c[0] + c[1]) for c in g])
    if xs.size < 5:
        return None
    best = (0.0, 0.0)
    for p in np.arange(20.0, 40.0001, 0.25):
        t = 2 * math.pi * xs / p
        r = math.hypot(np.cos(t).sum(), np.sin(t).sum()) / xs.size
        if r > best[0] + 1e-12:
            best = (r, float(p))
    return round(best[0], 3), best[1], int(xs.size), hmed


def row_pitch(a, lo=0.8):
    """`pitch` per text row: the components grouped into rows by their centre,
    each row with its own phase, one pitch for all. (R, pitch, glyphs, rows).
    A block of centred rows (T-0179 row 153) puts each row on its own phase,
    which the page-wide `pitch` averages away."""
    comps = [c for c in components(a) if c[4] >= 6]
    if len(comps) < 6:
        return None
    hs = sorted(c[3] - c[2] + 1 for c in comps); hmed = hs[len(hs) // 2]
    g = [c for c in comps if lo * hmed <= c[3] - c[2] + 1 <= 1.6 * hmed]
    g.sort(key=lambda c: 0.5 * (c[2] + c[3]))
    rows, cur, last = [], [], None
    for c in g:
        y = 0.5 * (c[2] + c[3])
        if last is not None and y - last > 0.6 * hmed:
            rows.append(cur); cur = []
        cur.append(c); last = y
    if cur: rows.append(cur)
    rows = [r for r in rows if len(r) >= 3]
    n = sum(len(r) for r in rows)
    if n < 5:
        return None
    best = (0.0, 0.0)
    xs = [np.array([0.5 * (c[0] + c[1]) for c in r]) for r in rows]
    for p in np.arange(20.0, 40.0001, 0.25):
        s = 0.0
        for x in xs:
            t = 2 * math.pi * x / p
            s += math.hypot(np.cos(t).sum(), np.sin(t).sum())
        r = s / n
        if r > best[0] + 1e-12:
            best = (r, float(p))
    return round(best[0], 3), best[1], n, len(rows)


def ink(path):
    return np.asarray(Image.open(path).convert("1")) == 0


def face_of(path):
    """`courier` when the image is set in Courier, else `times`.

    Monoline and thin: the median width of vertical strokes equals the median
    thickness of horizontal ones, at most 2 px (Times: stems 3-5 px over
    1-3 px hairlines; Arial and Cambria: 4 px). And monospaced: the centres of
    the full-size glyphs fall on one pitch of 26-33 px (12 pt Courier is 30 px
    at 300 dpi) with a circular concentration R >= 0.6. Measured on the 1,000
    T-0176 images against an eye check of 76: 34 of 42 Courier found, no
    other face taken for Courier; the misses keep Times.
    """
    try:
        a = ink(path)
    except Exception:                                        # noqa: BLE001
        return "times"
    st = stroke(a)
    if _face_thick(a, st):
        return "courier"
    if not (st and st[1] == st[2] and st[1] <= 2):
        return "times"
    pt = pitch(a)
    if pt and 26 <= pt[1] <= 33 and pt[0] >= 0.6 and pt[2] >= 5:
        return "courier"
    return "times"


def _face_thick(a, st):
    """The thick-stroke branch (inkdrill-11, T-0179 row 153): a heavier scan
    of Courier has 3-4 px monoline strokes, which Arial and Cambria share, so
    the pitch must carry it -- per text row, 28-31 px, R >= 0.75 over at least
    20 glyphs. Eye-checked on the 1,000: of 13 thick candidates with any pitch
    of 26-34 px, 2 are Courier (row 153 EP23760138NWA1_imgb0384, and
    EP19207363NWB1_imgb0005), both found, none of the 11 others taken."""
    if not (st and st[1] == st[2] and 3 <= st[1] <= 4):
        return False
    rp = row_pitch(a)
    return bool(rp and 28 <= rp[1] <= 31 and rp[0] >= 0.75 and rp[2] >= 20)


#: img2pdf refuses a page side under 3 PDF units (T-0179: five 12 px wide
#: images at 300 dpi, 2.88 pt, stopped gmktec and ser7)
MIN_PAGE_PT = 3.2


def page_dpi(px, dpi):
    """The dpi a page is set at: the image's own, or lower for an image so
    small that a side would fall under MIN_PAGE_PT. Lower dpi = a larger
    page, the same pixels: still lossless, aspect kept."""
    m = min(px) if px and min(px) > 0 else 1
    return min(dpi, m * 72.0 / MIN_PAGE_PT)


def _layout(imgwidthpx, imgheightpx, ndpi):
    dpi = page_dpi((imgwidthpx, imgheightpx), float(ndpi[0] or 300.0))
    w, h = imgwidthpx * 72.0 / dpi, imgheightpx * 72.0 / dpi
    return w, h, w, h


def _placeholder(px):
    """A white page of the image's size, for an image img2pdf cannot take, so
    images.pdf keeps one page per row."""
    import io
    w, h = (max(1, int(v)) for v in (px or (300, 300)))
    b = io.BytesIO()
    Image.new("1", (w, h), 1).save(b, format="PNG", dpi=(300, 300))
    return b.getvalue()


def images(rows, path):
    """The TIFFs, in row order, through img2pdf: lossless, no copy made.
    One image img2pdf refuses is a row note (image_note), never a stopped
    batch: its page is white, of its size."""
    import img2pdf
    srcs = [os.path.join(PATENTME, r["image_link"]) for r in rows]
    try:
        data = img2pdf.convert(srcs, first_frame_only=True, layout_fun=_layout)
    except Exception:                                        # noqa: BLE001
        parts = []
        for r, src in zip(rows, srcs):
            try:
                img2pdf.convert(src, first_frame_only=True, layout_fun=_layout)
                parts.append(src)
            except Exception as e:                           # noqa: BLE001
                r["image_note"] = "img2pdf failed, white page: %s" % (str(e)[:80] or type(e).__name__)
                parts.append(_placeholder(r.get("px")))
        data = img2pdf.convert(parts, first_frame_only=True, layout_fun=_layout)
    with open(path, "wb") as fh:
        fh.write(data)


def _label_glyphs(text):
    """How many glyphs a label's text prints: letters, digits, brackets."""
    t = re.sub(r"\\[A-Za-z]+\*?", " ", text or "")
    return sum(1 for c in t if c.isalnum() or c in "()[]")


def geometry_label_boxes(path, where, edges=None):
    """The label's box(es) in the image, found by its geometry where the
    reading says a label stood (strip_label_where), as TIFF pixel boxes
    (x0, y0, x1, y1, inclusive). `where`: [(place, label text), ...].

    head_row: the first band of ink rows above a blank gap at least half its
      own height, when ink lies below it.
    tail / head: of the gaps between components on that side that are 1.5 x
      the median component height or wider, the one that leaves about as many
      components beyond it as the label prints glyphs (half to double). A
      Courier line has wide word spaces, so the widest gap is not the label's.
      Dot-sized components go with the label when they lie inside it or form
      a leader of two or more in the gap; a lone comma stays with the formula.
    None of this is a reading of the image: it places what the reading already
    found, until gd3 delivers label boxes (contracts/ocr-blob-json.md)."""
    try:
        a = ink(path)
    except Exception:                                        # noqa: BLE001
        return []
    if not a.any():
        return []
    out = []
    h, w = a.shape
    places = [p for p, _ in where]
    if "head_row" in places:
        rows = a.any(axis=1)
        ys = np.flatnonzero(rows)
        top = int(ys[0]); y = top
        while y < h and rows[y]:
            y += 1
        band_end = y - 1
        gap0 = y
        while y < h and not rows[y]:
            y += 1
        if y < h and (y - gap0) >= 0.5 * (band_end - top + 1):
            xs = np.flatnonzero(a[top:band_end + 1].any(axis=0))
            out.append((int(xs[0]), top, int(xs[-1]), band_end))
    side = [(p, t) for p, t in where if p in ("tail", "head")]
    if not side:
        return out
    comps = [c for c in components(a) if c[4] >= 3]
    if not comps:
        return out
    hs = sorted(c[3] - c[2] + 1 for c in comps)
    # the median height of the glyph-sized components: on a line with a long
    # dot leader the dots are the majority, and their height is no glyph's
    tall = [x for x in hs if x > 0.35 * hs[int(0.9 * (len(hs) - 1))]]
    hmed = tall[len(tall) // 2] if tall else hs[len(hs) // 2]
    dot = lambda c: (c[1] - c[0] + 1) <= 0.35 * hmed and (c[3] - c[2] + 1) <= 0.35 * hmed
    big = sorted((c for c in comps if not dot(c)), key=lambda c: c[0])
    if len(big) < 2:
        return out
    dots = [c for c in comps if dot(c)]
    x_lo = min(c[0] for c in comps); x_hi = max(c[1] for c in comps)
    mid = 0.5 * (x_lo + x_hi)
    gaps = []                                    # (width, left end, right start)
    run = big[0][1]
    for c in big[1:]:
        if c[0] - run > 0:
            gaps.append((c[0] - run, run, c[0]))
        run = max(run, c[1])
    need = 1.5 * hmed
    for place, text in side:
        n = max(1, _label_glyphs(text))
        best = None
        for g in gaps:
            if g[0] < need:
                continue
            if place == "tail" and g[1] < mid or place == "head" and g[2] > mid:
                continue
            part = [c for c in big if (c[0] > g[1] if place == "tail" else c[1] < g[2])]
            k = len(part)
            if not (0.5 * n <= k <= 2 * n):
                continue
            score = abs(k - n)
            if best is None or score < best[0]:
                best = (score, g, part)
        if best is None:
            continue
        _, g, part = best
        lx0 = min(c[0] for c in part); lx1 = max(c[1] for c in part)
        inside = [c for c in dots if lx0 <= c[0] and c[1] <= lx1]
        # a leader: three dots or more on one line in the gap. A dot that
        # touches the formula (within 0.6 x the glyph height) is its own
        # punctuation -- the comma after `Attention(...)` -- and stays.
        if place == "tail":
            in_gap = [c for c in dots if c[0] - g[1] >= 0.6 * hmed and c[1] < g[2]]
        else:
            in_gap = [c for c in dots if c[0] > g[1] and g[2] - c[1] >= 0.6 * hmed]
        ys = sorted(0.5 * (c[2] + c[3]) for c in in_gap)
        if len(in_gap) >= 3 and ys[-1] - ys[0] <= 0.4 * hmed:
            inside += in_gap                     # a leader goes with its number
        allc = part + inside
        out.append((min(c[0] for c in allc), min(c[2] for c in allc),
                    max(c[1] for c in allc), max(c[3] for c in allc)))
        # where the formula's own ink ends (tail) or starts (head), its
        # touching punctuation included: a given box must not cross it
        if edges is not None:
            if place == "tail":
                own = [c[1] for c in comps if c[1] <= g[1] or (dot(c) and c[0] - g[1] < 0.6 * hmed)]
                edges.append(("tail", max(own)))
            else:
                own = [c[0] for c in comps if c[0] >= g[2] or (dot(c) and g[2] - c[1] < 0.6 * hmed)]
                edges.append(("head", min(own)))
    return out


def images_clean(rows, d):
    """images-clean.pdf: page n is images.pdf's page n with the row's label
    boxes covered white. Built over images.pdf; no TIFF is copied."""
    lines = [r"""\documentclass[border=0pt,multi=patimg]{standalone}
\usepackage{graphicx,xcolor}
\begin{document}
"""]
    for n, r in enumerate(rows, 1):
        dpi = r.get("dpi") or 300.0
        u = 72.0 / dpi                      # bp per pixel
        w, h = r.get("px") or (0, 0)
        cx0, cy0, cx1, cy1 = r.get("crop") or (0, 0, w - 1, h - 1)
        trim = ""
        if r.get("crop"):
            trim = ",trim=%.4fbp %.4fbp %.4fbp %.4fbp,clip" % (
                cx0 * u, (h - 1 - cy1) * u, (w - 1 - cx1) * u, cy0 * u)
        cover = "".join(
            "\\put(%d,%d){\\color{white}\\rule{%.4fbp}{%.4fbp}}" %
            (x0 - cx0, cy1 - y1, (x1 - x0 + 1) * u, (y1 - y0 + 1) * u)
            for x0, y0, x1, y1 in r.get("label_boxes", []))
        lines.append("\\begin{patimg}\\setlength{\\unitlength}{%.6fbp}%%\n"
                     "\\begin{picture}(%d,%d)\\put(0,0){\\includegraphics[page=%d%s]{images.pdf}}%s"
                     "\\end{picture}\\end{patimg}\n"
                     % (u, cx1 - cx0 + 1, cy1 - cy0 + 1, n, trim, cover))
    lines.append("\\end{document}\n")
    with open(os.path.join(d, "images-clean.tex"), "w") as fh:
        fh.write("".join(lines))
    rc, log = pdflatex(os.path.join(d, "images-clean.tex"), timeout=600)
    if rc != 0 or errors(log):
        raise RuntimeError("images-clean %s: %s" % (d, errors(log)))


_KNOWN_CMD = re.compile(r"\\(?:" + "|".join(sorted((
    "times cdot cdots ldots dots prime div pm mp leq geq neq le ge ne approx sim equiv infty "
    "partial nabla sum prod int oint sqrt frac left right langle rangle lbrace rbrace "
    "alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu "
    "xi pi rho sigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma "
    "Upsilon Phi Psi Omega to rightarrow leftarrow circ bullet star ast mathrm mathbf mathit "
    "text operatorname int iint").split(), key=len, reverse=True)) + r")")


def _formula_text(box_text, mathml):
    """Does the box's reading, its label words and LaTeX commands taken out,
    hold three letters or digits or more that the MathML also holds?"""
    # an OCR reading writes `\timesB`: a command is taken off by its known
    # name, not by "backslash and every letter after it"
    t = _KNOWN_CMD.sub("", box_text or "").replace("\\", "")
    t = re.sub(_LABEL_WORD, "", t, flags=re.I)
    t = "".join(c for c in t if c.isalnum()).lower()
    if len(t) < 3:
        return False
    m = re.sub(r"\\[A-Za-z]+\*?", "", mathml or "")
    return t in "".join(c for c in m if c.isalnum()).lower()


def gd3_label_boxes(gd3, tif, work):
    """[((x0, y0, x1, y1), read text)] of the TIFF's label and number regions,
    by GLYPHDRILL3's gd3-bands with the k4 rule (T-0179, 46dccfa).

    The page cspdrill's T-0176 runs read: the TIFF through img2pdf, gs at
    400 dpi, gd3-adapter, gd3-bands --equations-jsonl --equation-boxes
    0,0,W,H --despeckle --stack-merge --labels-keep. Of several equation
    records the one with the most symbols is the formula; with
    --labels-keep its label units are still counted (glyphdrill3-66: after
    --labels the count misses them and image 165 picked the wrong record).
    The raster box goes to TIFF pixels as cspdrill's export_regions does,
    x1/y1 inclusive. Checked: on the 1,000 test images the boxes equal
    results/t0176-k4-regions.tsv, all 230 regions."""
    import struct
    import img2pdf
    pdf = os.path.join(work, "gd3-page.pdf")
    with open(pdf, "wb") as fh:
        fh.write(img2pdf.convert(tif, first_frame_only=True, layout_fun=_layout))
    try:
        pgm = subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pgmraw", "-r400",
                              "-dUseCropBox", "-sOutputFile=-", pdf], capture_output=True, check=True,
                             timeout=60).stdout
    finally:
        os.remove(pdf)
    ad = subprocess.run([os.path.join(gd3, "build", "gd3-adapter"), "--pgm", "1"], input=pgm,
                        capture_output=True, check=True, timeout=60).stdout
    W, H = struct.unpack_from("<II", ad, 8)
    js = subprocess.run([os.path.join(gd3, "build", "gd3-bands"), "--equations-jsonl", "--equation-boxes",
                         "0,0,%d,%d" % (W, H), "--despeckle", "--stack-merge", "--labels-keep"],
                        input=ad, capture_output=True, check=True, timeout=60).stdout.decode("utf-8", "replace")
    recs = [json.loads(l) for l in js.splitlines() if l.strip()]
    if not recs:
        return []
    rec = max(recs, key=lambda r: len(r.get("symbols") or []))
    with Image.open(tif) as im:
        iw, ih = im.size
    sx, sy = iw / W, ih / H
    out = []
    for g in rec.get("label_regions") or []:
        x0, y0, x1, y1 = g["bbox"]
        units = sorted((u for u in rec.get("symbols") or []
                        if x0 <= u["bbox"][0] and u["bbox"][2] <= x1
                        and y0 <= u["bbox"][1] and u["bbox"][3] <= y1),
                       key=lambda u: (u["bbox"][0], u["bbox"][1]))
        text = "".join(((u.get("cand") or [[""]])[0][0] or "") for u in units)
        out.append(((int(x0 * sx), int(y0 * sy), min(iw - 1, int((x1 + 1) * sx) - 1),
                     min(ih - 1, int((y1 + 1) * sy) - 1)), text))
    return out


def labels_for(rows, label_boxes, exclude, gd3=None, work=None):
    """Per row: whether the MathML carries the label; if not, the pix2text
    reading without it and the image's label boxes."""
    for r in rows:
        try:
            r["mathml_label"] = limited(strip_label, r["latex_cleaned"])[1]
        except Exception as e:                               # noqa: BLE001
            # a malformed reading gives a status, never a stopped batch
            r["mathml_label"], r["label_source"] = None, "label search failed: %s" % (
                str(e) if isinstance(e, LabelTimeout) else type(e).__name__)
        r["p2t_label"] = None
        r["label_boxes"] = []
        try:
            with Image.open(os.path.join(PATENTME, r["image_link"])) as im:
                r["px"] = im.size
                r["dpi"] = page_dpi(im.size, float((im.info.get("dpi") or (300, 300))[0]) or 300.0)
                # AN IMAGE WITH NO INK (coordinator, T-0179: batch-1197 p143
                # EP21711324NWB1_imgb0010 and batch-0512 p18
                # EP22962382NWA1_imgb0016 are blank TIFFs; a label cover can
                # not take all of an image, G3 refuses that)
                if not (np.asarray(im.convert("1")) == 0).any():
                    r["image_note"] = "empty image: the TIFF has no ink"
        except Exception as e:                               # noqa: BLE001
            # images.pdf holds a white placeholder of 300 x 300 px at 300 dpi for
            # it (images()); the same size here keeps images-clean.pdf one page
            # per row and gives table.tex a cell it can draw
            r["px"], r["dpi"] = (300, 300), 300.0
            r["image_note"] = "image unreadable, white page: %s" % (str(e)[:80] or type(e).__name__)
            continue
        if r["mathml_label"]:
            continue                       # the label is the formula's own text
        where = []
        if r.get("p2t_ok") == "1" and r.get("p2t_latex"):
            try:
                body, lab, places = limited(strip_label_where, r["p2t_latex"])
            except Exception as e:                           # noqa: BLE001
                body, lab, places = r["p2t_latex"], None, []
                r["label_source"] = "p2t label search failed: %s" % (
                    str(e) if isinstance(e, LabelTimeout) else type(e).__name__)
            if lab:
                r["p2t_body"], r["p2t_label"] = body, lab
                texts = lab.split(" | ")
                where = (list(zip(places, texts)) if len(texts) == len(places)
                         else [(pl, lab) for pl in places])
        path = os.path.join(PATENTME, r["image_link"])
        if r["img_name"] in exclude:
            given = []
        elif r["img_name"] in label_boxes or not gd3:
            given = list(label_boxes.get(r["img_name"], []))
        else:
            try:
                given = gd3_label_boxes(gd3, path, work)
            except Exception as e:                           # noqa: BLE001
                given = []
                r["label_source"] = "gd3 failed: %s" % (str(e)[:80] or type(e).__name__)
        # G1 (the owner's rule, applied to a box): a box whose own reading,
        # label words taken out, is text the MathML holds is the formula's,
        # not a label -- `T=m\times B Formula (1)` read as one label box,
        # `(Normalized displacement)` the left-hand side
        given = [b for b, txt in given if not _formula_text(txt, r["latex_cleaned"])]
        edges = []
        geo = geometry_label_boxes(path, where, edges) if where else []
        # G2: a given box stops at the formula's edge that geometry found
        for side, xe in edges:
            given = [((max(b[0], xe + 1), b[1], b[2], b[3]) if side == "tail" and b[0] <= xe < b[2]
                      else (b[0], b[1], min(b[2], xe - 1), b[3]) if side == "head" and b[0] < xe <= b[2]
                      else b) for b in given]
        if given:
            # a geometry box that overlaps a given one widens it: the dot
            # leader or the label word the given box left out
            more = [g for g in geo if any(g[0] <= k[2] and k[0] <= g[2] and g[1] <= k[3] and k[1] <= g[3]
                                          for k in given)]
            r["label_boxes"] = given + more
            r["label_source"] = "given+geometry" if more else "given"
        elif geo:
            r["label_boxes"] = geo
            r["label_source"] = "geometry"
        if r["label_boxes"]:
            # the clip: the page is cut to the ink that is left
            a0 = ink(path)
            a = a0.copy()
            for x0, y0, x1, y1 in r["label_boxes"]:
                a[max(0, y0):y1 + 1, max(0, x0):x1 + 1] = False
            # G3: a cut that takes nearly all of the image takes the formula; a
            # label row over a short formula can be most of the ink and is cut
            if a.sum() < 0.15 * a0.sum():
                r["label_boxes"], r["label_source"] = [], "refused: cut would remove %d%% of the ink" % (
                    round(100 * (1 - a.sum() / max(1, a0.sum()))))
            elif a.any():
                ys = np.flatnonzero(a.any(axis=1)); xs = np.flatnonzero(a.any(axis=0))
                w, h = r["px"]
                r["crop"] = (max(0, int(xs[0]) - 2), max(0, int(ys[0]) - 2),
                             min(w - 1, int(xs[-1]) + 2), min(h - 1, int(ys[-1]) + 2))


TABLE_PREAMBLE = r"""\documentclass[10pt]{article}
\usepackage[a4paper,margin=1cm]{geometry}
\usepackage[T1]{fontenc}
\usepackage{graphicx,longtable,xcolor,adjustbox}
\setlength{\parindent}{0pt}
\renewcommand{\arraystretch}{1.3}
\newlength{\cellmax}\setlength{\cellmax}{16cm}
\newsavebox{\cellbox}
% at print size; a cell wider than the line is scaled to it, and says so
\newcommand{\cell}[2]{\sbox{\cellbox}{\includegraphics[page=#2]{#1}}%
  \ifdim\wd\cellbox>\cellmax
    \raisebox{-.3\height}{\resizebox{\cellmax}{!}{\usebox{\cellbox}}}\,{\color{red}\tiny scaled}%
  \else\raisebox{-.3\height}{\usebox{\cellbox}}\fi}
\newcommand{\none}[1]{{\small\color{red}#1}}
\begin{document}
{\large PatentME formulas, batch @BATCH@: the patent's image (img2pdf, lossless)
above the two readings rendered (Times 12\,pt, or Courier 12\,pt where the image is set in Courier). All at the same scale: a 300 dpi
image is shown at its size in print.}\par\medskip
\begin{longtable}{@{}l@{\quad}l@{}}
"""


def tex_escape(s):
    """Any string as text for a .tex file: TeX's specials escaped, and every
    character outside printable ASCII shown as `?` (T-0179 gmktec: a
    not_compiled reason quoting U+FFFD made table.tex fail)."""
    s = "".join(c if 32 <= ord(c) < 127 else "?" for c in str(s or ""))
    return re.sub(r"([_#%&$^{}~\\])", lambda m: {"\\": r"\textbackslash{}",
                  "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}.get(
                  m.group(1), "\\" + m.group(1)), s)


def table(rows, status, d, batch):
    pre = TABLE_PREAMBLE.replace("@BATCH@", batch)
    if EQLIST["on"]:
        pre = pre.replace("PatentME formulas", "Eqlist formulas").replace(
            "the patent's image", "the page crop").replace("the two readings", "every reading")
        pins = sorted({r.get("pins") for r in rows if r.get("pins")})
        if pins:
            pre = pre.replace("\\begin{longtable}", "{\\small Pins: %s}\\par\\medskip\n\\begin{longtable}"
                              % tex_escape("; ".join(pins)), 1)
        if EQLIST["preamble"] == "cm":
            pre = pre.replace("(Times 12\\,pt, or Courier 12\\,pt where the image is set in Courier)",
                              "(Computer Modern 12\\,pt)")
    lines = [pre]
    for n, r in enumerate(rows, 1):
        notes = "".join("\\quad\\none{%s: %s}" % (LABEL[src], tex_escape(status[src][n - 1][1]))
                        for src in SOURCES if status[src][n - 1][0] == "missing_glyph")
        lines.append("\\multicolumn{2}{@{}p{18.5cm}}{\\small\\texttt{%d\\quad %s}\\quad %s%s}\\\\*\n"
                     % (n, tex_escape(r["img_name"]),
                        tex_escape(r["display_type"]) + ("\\quad Courier" if r.get("face") == "courier" else ""),
                        notes))
        removed = []
        if r.get("label_boxes"):
            removed.append("image: %d box%s" % (len(r["label_boxes"]), "es" if len(r["label_boxes"]) > 1 else ""))
        if r.get("p2t_label"):
            removed.append("pix2text: " + tex_escape(r["p2t_label"]))
        if r.get("mathml_label"):
            removed.append("kept, MathML has " + tex_escape(r["mathml_label"]))
        if removed:
            lines.append("\\multicolumn{2}{@{}p{18.5cm}}{\\scriptsize label: %s}\\\\*\n" % "; ".join(removed))
        lines.append("\\small image & \\cell{images-clean.pdf}{%d}\\\\*\n" % n)
        for src in SOURCES:
            st, why = status[src][n - 1]
            if st in ("ok", "missing_glyph"):
                cell = "\\cell{%s.pdf}{%d}" % (src, n)
            else:
                cell = "\\none{%s: %s}" % (st.replace("_", " "), tex_escape(why))
            lines.append("\\small %s & %s\\\\%s\n" % (LABEL[src], cell,
                         "*" if src != list(SOURCES)[-1] else "[2pt]\\hline"))
    lines.append("\\end{longtable}\n\\end{document}\n")
    with open(os.path.join(d, "table.tex"), "w") as fh:
        fh.write("".join(lines))
    try:
        rc, log = pdflatex(os.path.join(d, "table.tex"), timeout=600)
        bad = rc != 0 or errors(log)
        why = "rc %d, %s" % (rc, errors(log)) if bad else ""
    except CompileTimeout as e:
        bad, why = True, str(e)
    if bad:
        # the table is for reading; its failure is noted, the batch goes on
        with open(os.path.join(d, "table.failed"), "w") as fh:
            fh.write(why + "\n")


class DiskLow(RuntimeError):
    """Less free space than --min-free-gb: no further batch is started."""


def _status_from_rows(d):
    """A finished batch's statuses, read back from its rows.tsv."""
    st = {src: [] for src in SOURCES}
    with open(os.path.join(d, "rows.tsv"), newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            for src in SOURCES:
                st[src].append((r[src + "_status"], r[src + "_reason"]))
    return st


def batch(rows, out, k, label_boxes=None, exclude=(), lean=False, min_free_gb=0.0, gd3=None):
    d = os.path.join(out, "batch-%04d" % k)
    if os.path.exists(os.path.join(d, "batch.done")):
        return _status_from_rows(d)          # finished by an earlier run: resumed
    if min_free_gb and shutil.disk_usage(out).free < min_free_gb * 1e9:
        raise DiskLow("%.1f GB free under %s, below %.1f GB: batch %04d not started"
                      % (shutil.disk_usage(out).free / 1e9, out, min_free_gb, k))
    os.makedirs(d, exist_ok=True)
    if EQLIST["on"]:
        eqlist_images(rows)
    images(rows, os.path.join(d, "images.pdf"))
    if not EQLIST["on"]:
        labels_for(rows, label_boxes or {}, set(exclude), gd3, d)
    images_clean(rows, d)
    for r in rows:
        if EQLIST["on"]:
            r["face"] = r.get("face") or EQLIST["preamble"]
            continue
        try:
            r["face"] = face_of(os.path.join(PATENTME, r["image_link"]))
        except Exception:                                    # noqa: BLE001
            r["face"] = "times"
    status = {src: render(rows, os.path.join(d, src), src) for src in SOURCES}
    if EQLIST["on"]:
        _eqlist_rows_tsv(rows, status, d)
    else:
        _rows_tsv(rows, status, d)
    _check_pages(rows, d, k)
    if not lean or k % 50 == 1:
        table(rows, status, d, "%04d" % k)
    if lean:
        # the full run's layout (coordinator, 2026-11-29): images-clean.pdf
        # is what is compared and equals images.pdf wherever no label is cut;
        # a clean compile's log and aux are noise. A batch whose log carries
        # an error never gets here (render raises), so no evidence is lost.
        for f in ("images.pdf",) + tuple(x + e for x in tuple(SOURCES) + ("images-clean", "table")
                                         for e in (".log", ".aux")):
            try:
                os.remove(os.path.join(d, f))
            except FileNotFoundError:
                pass
    open(os.path.join(d, "batch.done"), "w").close()
    return status


def _clean(s):
    return (s or "").replace("\t", " ").replace("\n", " ")


def _eqlist_rows_tsv(rows, status, d):
    srcs = list(SOURCES)
    with open(os.path.join(d, "rows.tsv"), "w") as fh:
        fh.write("\t".join(["page", "img_name", "image_link", "display_type", "sources", "pins"]
                           + [s + x for s in srcs for x in ("_status", "_reason")]
                           + ["face"] + [s + "_label" for s in srcs]
                           + ["image_label_boxes", "image_label_source", "image_crop", "image_note"]) + "\n")
        for n, r in enumerate(rows, 1):
            cols = [str(n), r["img_name"], r["image_link"], r["display_type"], ",".join(srcs),
                    _clean(r.get("pins"))]
            for src in srcs:
                st, why = status[src][n - 1]
                cols += [st, _clean(why)]
            cols.append(r["face"])
            cols += [_clean(r.get(s + "_label")) for s in srcs] + ["", "", "", _clean(r.get("image_note"))]
            fh.write("\t".join(cols) + "\n")


def _check_pages(rows, d, k):
    # ONE PAGE PER ROW in every PDF a reader pairs by page, or the batch
    # fails loudly and gets no batch.done (T-0179: 11 batches wrote a p2t.pdf
    # short of pages, and inkcmp-formula stopped on them)
    for f in ("images.pdf", "images-clean.pdf") + tuple(src + ".pdf" for src in SOURCES):
        got = pdf_pages(os.path.join(d, f))
        if got != len(rows):
            raise RuntimeError("batch %04d: %s has %d pages for %d rows" % (k, f, got, len(rows)))


def _rows_tsv(rows, status, d):
    with open(os.path.join(d, "rows.tsv"), "w") as fh:
        fh.write("page\timg_name\timage_link\tdisplay_type\tmathml_status\tmathml_reason"
                 "\tp2t_status\tp2t_reason\tface\tmathml_label\tp2t_label\timage_label_boxes"
                 "\timage_label_source\timage_crop\timage_note\n")
        for n, r in enumerate(rows, 1):
            cols = [str(n), r["img_name"], r["image_link"], r["display_type"]]
            for src in SOURCES:
                st, why = status[src][n - 1]
                cols += [st, why.replace("\t", " ").replace("\n", " ")]
            cols.append(r["face"])
            cols.append((r.get("mathml_label") or "").replace("\t", " ").replace("\n", " "))
            cols.append((r.get("p2t_label") or "").replace("\t", " ").replace("\n", " "))
            cols.append(";".join("%d,%d,%d,%d" % tuple(b) for b in r.get("label_boxes", [])))
            cols.append(r.get("label_source", ""))
            cols.append("%d,%d,%d,%d" % tuple(r["crop"]) if r.get("crop") else "")
            cols.append((r.get("image_note") or "").replace("\t", " ").replace("\n", " "))
            fh.write("\t".join(cols) + "\n")


COLUMNS = ("img_name", "image_link", "display_type", "latex_cleaned",
           "latex_cleaned_error", "p2t_latex", "p2t_ok", "p2t_error")


def read_rows(path, keys=None):
    """The CSV's rows by column name; in the key list's order when given."""
    csv.field_size_limit(1 << 30)
    want = set(keys) if keys is not None else None
    got = {} if keys is not None else None
    out = []
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if want is None:
                out.append({c: r[c] for c in COLUMNS})
            elif r["img_name"] in want:
                got[r["img_name"]] = {c: r[c] for c in COLUMNS}
    if keys is None:
        return out
    lost = [k for k in keys if k not in got]
    if lost:
        raise SystemExit("%d keys not in the CSV, first %s" % (len(lost), lost[0]))
    return [got[k] for k in keys]


def _one(args):
    rows, out, k, boxes, exclude, lean, min_free, gd3, eq = args
    if eq:
        set_eqlist(*eq)
    return batch(rows, out, k, boxes, exclude, lean, min_free, gd3)


def read_label_boxes(path):
    """{img_name: [(x0, y0, x1, y1), ...]} from a TSV with img_name and
    tiff_x0..tiff_y1 columns (inclusive pixels of the TIFF)."""
    out = {}
    if not path:
        return out
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            out.setdefault(r["img_name"], []).append(
                (tuple(int(float(r[c])) for c in ("tiff_x0", "tiff_y0", "tiff_x1", "tiff_y1")),
                 r.get("read_text") or ""))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--keys")
    ap.add_argument("--csv", default=os.path.join(PATENTME, "PatentME-600k_data_latex_p2t.csv"))
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("-j", type=int, default=1)
    ap.add_argument("--labels", help="TSV of label boxes: img_name, tiff_x0, tiff_y0, tiff_x1, tiff_y1 "
                    "(inclusive, the TIFF's pixels), e.g. cspdrill results/t0176-kx-regions.tsv")
    ap.add_argument("--labels-exclude", help="img_name per line whose label boxes are not used")
    ap.add_argument("--batches", help="A-B: only batches A to B (1-based, inclusive) of the whole run, "
                    "numbered as the whole run numbers them, so ranges on several hosts partition the rows")
    ap.add_argument("--gd3", help="a built GLYPHDRILL3 tree (build/gd3-adapter, build/gd3-bands): the label "
                    "boxes of every image --labels does not name, by gd3-bands --labels-keep (rule k4)")
    ap.add_argument("--lean", action="store_true",
                    help="the full run's layout: no images.pdf, no clean logs, a table.pdf for every 50th batch")
    ap.add_argument("--min-free-gb", type=float, default=0.0,
                    help="start no batch while less than this much disk is free; stop with exit 3")
    ap.add_argument("--eqlist", help="T-0181: an eqlist TSV (id, image, display_type, face, <src>_latex, "
                    "<src>_error per source) instead of the PatentME CSV")
    ap.add_argument("--preamble", choices=("times", "cm"), default="times",
                    help="eqlist mode: the readings' setting, Times (T-0179's) or Computer Modern")
    a = ap.parse_args(argv)
    keys = None
    if a.keys:
        keys = [l.strip() for l in open(a.keys) if l.strip()]
    t0 = time.time()
    eq = None
    if a.eqlist:
        rows, sources = read_eqlist(a.eqlist)
        if keys is not None:
            by = {r["id"]: r for r in rows}
            rows = [by[k] for k in keys]
        eq = (sources, a.preamble)
        set_eqlist(*eq)
    else:
        rows = read_rows(a.csv, keys)
    os.makedirs(a.out, exist_ok=True)
    boxes = read_label_boxes(a.labels)
    exclude = sorted(l.strip() for l in open(a.labels_exclude) if l.strip()) if a.labels_exclude else []
    gd3 = os.path.abspath(os.path.expanduser(a.gd3)) if a.gd3 else None
    if gd3 and not all(os.access(os.path.join(gd3, "build", b), os.X_OK) for b in ("gd3-adapter", "gd3-bands")):
        raise SystemExit("--gd3 %s: build/gd3-adapter and build/gd3-bands not found; run make there" % gd3)
    jobs = [(rows[k:k + a.batch], a.out, k // a.batch + 1, boxes, exclude, a.lean, a.min_free_gb, gd3, eq)
            for k in range(0, len(rows), a.batch)]
    if a.batches:
        try:
            lo, hi = (int(x) for x in a.batches.split("-"))
        except ValueError:
            raise SystemExit("--batches wants A-B, e.g. 1-335")
        n_all = len(jobs)
        if not 1 <= lo <= hi:
            raise SystemExit("--batches %s: want 1 <= A <= B" % a.batches)
        jobs = [j for j in jobs if lo <= j[2] <= hi]
        print("batches %d-%d of %d (%d rows)" % (lo, min(hi, n_all), n_all, sum(len(j[0]) for j in jobs)))
    tally = {src: {} for src in SOURCES}
    stopped = None
    failed = []
    done = 0
    with ProcessPoolExecutor(max_workers=a.j) as ex:
        pending = {}
        it = iter(jobs)
        def feed():
            for job in it:
                pending[ex.submit(_one, job)] = job[2]
                if len(pending) >= 2 * a.j:
                    break
        feed()
        while pending:
            fut = next(iter(wait_first(pending)))
            k = pending.pop(fut)
            try:
                st = fut.result()
            except DiskLow as e:
                stopped = str(e)
                it = iter(())                 # start nothing more; let the running ones finish
                continue
            except Exception as e:                           # noqa: BLE001
                # A BATCH THAT FAILS IS NAMED AND THE RUN GOES ON: no
                # batch.done is written, so a rerun of the same command
                # repeats exactly the failed ones
                failed.append((k, str(e)[:300]))
                print("BATCH FAILED %04d: %s" % (k, str(e)[:300]), flush=True)
                if stopped is None:
                    feed()
                continue
            done += 1
            for src in SOURCES:
                for s, _ in st[src]:
                    tally[src][s] = tally[src].get(s, 0) + 1
            if stopped is None:
                feed()
    print("%d rows, %d of %d batches done, %.1f s" % (sum(len(j[0]) for j in jobs), done, len(jobs),
                                                      time.time() - t0))
    for src in SOURCES:
        print("  %-7s %s" % (src, "  ".join("%s %d" % kv for kv in sorted(tally[src].items()))))
    if failed:
        print("FAILED BATCHES: %d (%s); rerun the same command to retry them"
              % (len(failed), ", ".join("%04d" % k for k, _ in failed)))
    if stopped:
        print("STOPPED: " + stopped + "; rerun the same command to resume")
        sys.exit(3)
    if failed:
        sys.exit(4)




if __name__ == "__main__":
    main()
