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

THE FACE (owner, 2026-11-29: "use Courier for the images set in Courier").
Each image is set in Times or in Courier, decided from the TIFF alone
(`face_of`): Courier is monoline -- its vertical and horizontal strokes are
equally thin -- and monospaced, so the centres of its full-size glyphs fall on
one pitch. A Courier row is rendered with `\patcourier` (a maths version of its
own: letters, digits and \mathrm/\mathbf/\mathit in Courier); every other row
keeps the Times setting, byte for byte.
"""
import argparse, csv, json, math, os, re, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor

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
    "p2t": lambda r: (r["p2t_latex"],
                      "" if r.get("p2t_ok") == "1" else (r.get("p2t_error") or "p2t_ok=0")),
}
LABEL = {"mathml": "MathML", "p2t": "pix2text"}


def pdflatex(tex_path):
    d, f = os.path.split(tex_path)
    subprocess.run(["pdflatex", "-interaction=nonstopmode", f], cwd=d,
                   capture_output=True, timeout=1800)
    rc = 0 if os.path.isfile(tex_path[:-4] + ".pdf") else 1
    return rc, open(tex_path[:-4] + ".log", errors="replace").read()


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
        else:
            status.append(("ok", ""))
            bodies.append(body.replace("\n", " "))
    for attempt in range(1, 22):
        if os.path.exists(stem + ".pdf"):
            os.remove(stem + ".pdf")
        with open(stem + ".tex", "w") as fh:
            fh.write(RENDER_PREAMBLE)
            for n, (r, b) in enumerate(zip(rows, bodies), 1):
                if b is None:
                    inner = r"\patblank"
                elif r["display_type"] == "block":
                    inner = "$\\displaystyle " + b + "$"
                else:
                    inner = "$" + b + "$"
                if r.get("face") == "courier":
                    inner = "\\patcourier" + inner
                fh.write("%% row %d %s\n\\message{PATROW %d}\\begin{patrow}%s\\end{patrow}\n"
                         % (n, r["img_name"], n, inner))
            fh.write("\\end{document}\n")
        rc, log = pdflatex(stem + ".tex")
        errs = errors(log)
        if rc == 0 and not errs:
            break
        bad = [n for n in errs if n is not None and bodies[n - 1] is not None]
        if not bad:
            raise RuntimeError("%s: error not attributable to a row: %s" % (stem, errs))
        for n in bad:
            status[n - 1] = ("not_compiled", errs[n])
            bodies[n - 1] = None
    else:
        raise RuntimeError("%s: still failing after 21 compiles" % stem)
    for n, why in missing(log).items():
        if n is not None and status[n - 1][0] == "ok":
            status[n - 1] = ("missing_glyph", why)
    return status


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
    if not (st and st[1] == st[2] and st[1] <= 2):
        return "times"
    pt = pitch(a)
    if pt and 26 <= pt[1] <= 33 and pt[0] >= 0.6 and pt[2] >= 5:
        return "courier"
    return "times"


def images(rows, path):
    """The TIFFs, in row order, through img2pdf: lossless, no copy made."""
    srcs = [os.path.join(PATENTME, r["image_link"]) for r in rows]
    subprocess.run(["img2pdf", "--first-frame-only", "-o", path] + srcs, check=True)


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
    return re.sub(r"([_#%&$^{}~\\])", lambda m: {"\\": r"\textbackslash{}",
                  "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}.get(
                  m.group(1), "\\" + m.group(1)), s)


def table(rows, status, d, batch):
    lines = [TABLE_PREAMBLE.replace("@BATCH@", batch)]
    for n, r in enumerate(rows, 1):
        notes = "".join("\\quad\\none{%s: %s}" % (LABEL[src], tex_escape(status[src][n - 1][1]))
                        for src in SOURCES if status[src][n - 1][0] == "missing_glyph")
        lines.append("\\multicolumn{2}{@{}p{18.5cm}}{\\small\\texttt{%d\\quad %s}\\quad %s%s}\\\\*\n"
                     % (n, tex_escape(r["img_name"]),
                        r["display_type"] + ("\\quad Courier" if r.get("face") == "courier" else ""),
                        notes))
        lines.append("\\small image & \\cell{images.pdf}{%d}\\\\*\n" % n)
        for src in SOURCES:
            st, why = status[src][n - 1]
            if st in ("ok", "missing_glyph"):
                cell = "\\cell{%s.pdf}{%d}" % (src, n)
            else:
                cell = "\\none{%s: %s}" % (st.replace("_", " "), tex_escape(why))
            lines.append("\\small %s & %s\\\\%s\n" % (LABEL[src], cell,
                         "*" if src != "p2t" else "[2pt]\\hline"))
    lines.append("\\end{longtable}\n\\end{document}\n")
    with open(os.path.join(d, "table.tex"), "w") as fh:
        fh.write("".join(lines))
    rc, log = pdflatex(os.path.join(d, "table.tex"))
    if rc != 0 or errors(log):
        raise RuntimeError("table %s: %s" % (d, errors(log)))


def batch(rows, out, k):
    d = os.path.join(out, "batch-%04d" % k)
    os.makedirs(d, exist_ok=True)
    images(rows, os.path.join(d, "images.pdf"))
    for r in rows:
        r["face"] = face_of(os.path.join(PATENTME, r["image_link"]))
    status = {src: render(rows, os.path.join(d, src), src) for src in SOURCES}
    with open(os.path.join(d, "rows.tsv"), "w") as fh:
        fh.write("page\timg_name\timage_link\tdisplay_type\tmathml_status\tmathml_reason"
                 "\tp2t_status\tp2t_reason\tface\n")
        for n, r in enumerate(rows, 1):
            cols = [str(n), r["img_name"], r["image_link"], r["display_type"]]
            for src in SOURCES:
                st, why = status[src][n - 1]
                cols += [st, why.replace("\t", " ").replace("\n", " ")]
            cols.append(r["face"])
            fh.write("\t".join(cols) + "\n")
    table(rows, status, d, "%04d" % k)
    return status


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
    rows, out, k = args
    return batch(rows, out, k)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--keys")
    ap.add_argument("--csv", default=os.path.join(PATENTME, "PatentME-600k_data_latex_p2t.csv"))
    ap.add_argument("--batch", type=int, default=500)
    ap.add_argument("-j", type=int, default=1)
    a = ap.parse_args(argv)
    keys = None
    if a.keys:
        keys = [l.strip() for l in open(a.keys) if l.strip()]
    t0 = time.time()
    rows = read_rows(a.csv, keys)
    jobs = [(rows[k:k + a.batch], a.out, k // a.batch + 1)
            for k in range(0, len(rows), a.batch)]
    tally = {src: {} for src in SOURCES}
    with ProcessPoolExecutor(max_workers=a.j) as ex:
        for st in ex.map(_one, jobs):
            for src in SOURCES:
                for s, _ in st[src]:
                    tally[src][s] = tally[src].get(s, 0) + 1
    print("%d rows in %d batches, %.1f s" % (len(rows), len(jobs), time.time() - t0))
    for src in SOURCES:
        print("  %-7s %s" % (src, "  ".join("%s %d" % kv for kv in sorted(tally[src].items()))))




if __name__ == "__main__":
    main()
