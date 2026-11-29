"""T-0179: PatentME formula tables -- the patent's own image above the LaTeX of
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
  rows.tsv            page, key, image, status and reason per source
  table.{tex,pdf}     per row: key, the image, the two renderings, at one scale
The TIFFs are read in place; nothing is copied.
"""
import argparse, csv, json, os, re, subprocess, sys, time
from concurrent.futures import ProcessPoolExecutor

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
above the two readings rendered (Times 12\,pt). All at the same scale: a 300 dpi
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
                     % (n, tex_escape(r["img_name"]), r["display_type"], notes))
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
    status = {src: render(rows, os.path.join(d, src), src) for src in SOURCES}
    with open(os.path.join(d, "rows.tsv"), "w") as fh:
        fh.write("page\timg_name\timage_link\tdisplay_type\tmathml_status\tmathml_reason"
                 "\tp2t_status\tp2t_reason\n")
        for n, r in enumerate(rows, 1):
            cols = [str(n), r["img_name"], r["image_link"], r["display_type"]]
            for src in SOURCES:
                st, why = status[src][n - 1]
                cols += [st, why.replace("\t", " ").replace("\n", " ")]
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
