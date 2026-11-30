r"""T-0181: the born maths displays as an eqlist for tools/patentme_tables.py.

usage: python3 tools/eqlist_born.py SET_TSV OUTDIR --maths-strata FILE
                                    [--pdfdrill-src DIR --pdfread BIN]
                                    [--born-csv NAME=CSV ...]

SET_TSV is drillgroup's results/maths-born-set.tsv: id, doc, page, a box in
the CropBox frame at 250 dpi (px250, y down), author_latex. Writes

  OUTDIR/pages/<doc>-pNNNN.png  the library page through gs at 400 dpi, gray
  OUTDIR/crops/<id>.png         the box cut from it, its dpi (400) in pHYs
                                (crops-pad<P>/ with --pad-pt P)
  OUTDIR/eqlist.tsv             (eqlist-pad<P>.tsv) id, image, display_type, face, doc, page, and
                                <src>_latex, <src>_error per source

Sources, in this order:
  author    the set's author_latex (the reference, as a reading)
  mathpix   the library's MathPix lines.json, the lines in the box
  ours      pdfdrill glyphlines on a one-page extract (--pdfdrill-src pin), the
            lines in the box
  <NAME>    each --born-csv NAME=CSV (id,latex), e.g. blob2tex

The line selection and the reading of ours are drillgroup's maths_strata.py
(--maths-strata, loaded read only), so the readings are the board's.
Library files are read only; nothing is written beside them.
"""
import argparse, csv, importlib.util, json, os, re, subprocess, sys

from PIL import Image

DPI = 400
BOX_DPI = 250


_DISPLAY = re.compile(r"^\s*(?:\\\[(.*)\\\]|\$\$(.*)\$\$)\s*$", re.S)


def _has_line_dollar(t):
    """A `$` at brace depth 0: the text is a line with inline maths."""
    depth, esc = 0, False
    for c in t:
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


def _own_rows(lines):
    """Every line on a row of its own: no two lines overlap in y by more
    than half the smaller height."""
    rs = [ln["region"] for ln in lines]
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            a0, a1 = a["top_left_y"], a["top_left_y"] + a["height"]
            b0, b1 = b["top_left_y"], b["top_left_y"] + b["height"]
            if min(a1, b1) - max(a0, b0) > 0.5 * min(a["height"], b["height"]):
                return False
    return True


def lines_text(S, page, box):
    """The reading's text in the box: maths_strata's selection (lines_in_box).
    Its join takes each line's outer delimiters off and joins with a space,
    which is right for lines that are all maths and makes invalid LaTeX when
    one of them is text with inline maths (a bare display followed by a line
    with `$`). Then each line keeps its own form, a display `\\[x\\]` set as
    `$\\displaystyle x$`, and the whole is a line."""
    text, note = S.lines_in_box(page, box)
    if not text:
        return text, note
    took = [ln for ln in page.get("lines") or []
            if not (ln.get("children_ids") or ln.get("type") in S.NOT_TAKEN)
            and isinstance(ln.get("region"), dict) and S.overlap_ok(ln["region"], box)
            and (ln.get("text") or "").strip()]
    # inline maths written `\\( .. \\)` (pdf2mmd3's C route) counts as `$ .. $`
    took = [dict(ln, text=re.sub(r"\\\(\s?(.*?)\s?\\\)", lambda m: "$" + m.group(1) + "$",
                                ln["text"], flags=re.S)) for ln in took]
    if len(took) == 1:
        return S.strip_outer(took[0]["text"]), note
    if len(took) < 2:
        return text, note
    if not any(_has_line_dollar(S.strip_outer(ln["text"])) for ln in took):
        # ALL MATHS, ON ROWS OF THEIR OWN: a display of several lines is
        # stacked as the page stacks it, not set side by side as one long row
        # (born-0009: two rows of an aligned display read 0.96 side by side)
        if _own_rows(took):
            # STACKED AS THE PAGE SETS THEM: left-aligned, each row indented by
            # its measured offset in em (the line's own font size), so the
            # offsets scale with the type; a row that is only a horizontal
            # brace (and its label) tight under the row above. Centred rows
            # with a full gap put born-0247's \\underbrace's a line below and
            # beside their terms, and penalised a right reading (coordinator).
            em = max(float(ln.get("font_size") or 0) for ln in took) or 1.0
            x0 = min(ln["region"]["top_left_x"] for ln in took)
            out = ""
            for n, ln in enumerate(took):
                t = S.strip_outer(ln["text"])
                ind = (ln["region"]["top_left_x"] - x0) / em
                row = "&" + ("\\hspace{%.2fem}" % ind if ind > 0.05 else "") + t
                if n:
                    tight = t.lstrip().startswith(("\\underbrace", "\\overbrace"))
                    out += " \\\\[-1em] " if tight else " \\\\ "
                out += row
            return "\\begin{aligned}" + out + "\\end{aligned}", note + "; stacked"
        return text, note
    parts = []
    for ln in took:
        t = ln["text"].strip()
        m = _DISPLAY.match(t)
        parts.append("$\\displaystyle " + (m.group(1) if m.group(1) is not None else m.group(2)).strip() + "$"
                     if m else t)
    return " ".join(parts), note + "; joined as a line"


def load_strata(path):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("maths_strata", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def page_png(out, doc, pdf, page):
    d = os.path.join(out, "pages")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "%s-p%04d.png" % (doc, page))
    if not os.path.exists(f):
        r = subprocess.run(["gs", "-q", "-dNOPAUSE", "-dBATCH", "-dSAFER", "-sDEVICE=pnggray",
                            "-r%d" % DPI, "-dUseCropBox", "-dFirstPage=%d" % page, "-dLastPage=%d" % page,
                            "-dTextAlphaBits=4", "-dGraphicsAlphaBits=4",
                            "-o", f + ".part", pdf], capture_output=True, text=True, timeout=300)
        if r.returncode != 0 or not os.path.exists(f + ".part"):
            raise RuntimeError("gs exit %d: %s" % (r.returncode, r.stderr.strip()[:120]))
        os.replace(f + ".part", f)
    return f


def crop(out, iid, page_file, box, pad_pt=0.0):
    d = os.path.join(out, "crops" if not pad_pt else "crops-pad%g" % pad_pt)
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, iid + ".png")
    if not os.path.exists(f):
        k = DPI / BOX_DPI
        p = pad_pt * DPI / 72.0
        x0, y0, x1, y1 = box
        with Image.open(page_file) as im:
            c = im.crop((max(0, int(x0 * k - p)), max(0, int(y0 * k - p)),
                         min(im.width, int(x1 * k + p + 0.999)), min(im.height, int(y1 * k + p + 0.999))))
            c.save(f, dpi=(DPI, DPI))
    return f


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("set_file")
    ap.add_argument("out")
    ap.add_argument("--maths-strata", required=True, metavar="FILE", help="drillgroup scripts/maths_strata.py")
    ap.add_argument("--pdfdrill-src", default="", metavar="DIR")
    ap.add_argument("--pdfread", default="", metavar="BIN")
    ap.add_argument("--born-csv", action="append", default=[], metavar="NAME=CSV")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--c-route", default="", metavar="BIN",
                    help="pdf2mmd3 binary for ours (PDFDRILL_C_ROUTE: displays split across fences)")
    ap.add_argument("--blob2tex", default="", metavar="BIN", help="GLYPHDRILL3 build/blob2tex (PDFDRILL_BLOB2TEX)")
    ap.add_argument("--c-reading", default="", metavar="NAME=PDF2MMD3,BLOB2TEX,METRICS",
                    help="add the C route as its own reading NAME: its lines in the box")
    ap.add_argument("--pad-pt", type=float, default=0.0,
                    help="grow the box by this many points on every side (the set's boxes can touch the ink)")
    a = ap.parse_args(argv)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    S = load_strata(a.maths_strata)
    if a.c_route and a.blob2tex:
        # maths_strata.ours_page builds the reader's environment from scratch;
        # the C route's two variables are added to every pdfdrill call it makes
        import types
        real = S.subprocess.run

        def run(argv, *k, **kw):
            if argv and argv[0] == "pdfdrill" and isinstance(kw.get("env"), dict):
                kw["env"] = dict(kw["env"], PDFDRILL_C_ROUTE=os.path.abspath(a.c_route),
                                 PDFDRILL_BLOB2TEX=os.path.abspath(a.blob2tex))
            return real(argv, *k, **kw)
        S.subprocess = types.SimpleNamespace(run=run, PIPE=subprocess.PIPE,
                                             TimeoutExpired=subprocess.TimeoutExpired)
    a.work = a.out                                  # maths_strata.ours_page caches under --work
    extra = {}
    for spec in a.born_csv:
        name, _, path = spec.partition("=")
        with open(path, encoding="utf-8", newline="") as fh:
            extra[name] = {r["id"]: r.get("latex") or "" for r in csv.DictReader(fh)}
    cname = None
    if a.c_reading:
        cname, _, bins = a.c_reading.partition("=")
        c_bin, c_b2t, c_met = bins.split(",")
    sources = ["author", "mathpix", "ours"] + list(extra) + ([cname] if cname else [])
    with open(a.set_file, encoding="utf-8", newline="") as fh:
        items = list(csv.DictReader(fh, delimiter="\t"))
    if a.limit:
        items = items[:a.limit]
    tally = {s: {} for s in sources}
    rows = []
    for it in items:
        iid, doc, page = it["id"], it["doc"], int(it["page"])
        box = tuple(float(it[k]) for k in ("x0", "y0", "x1", "y1"))
        lib = S.library_doc(doc)
        row = {"id": iid, "image": "", "display_type": "block", "face": "", "doc": doc, "page": str(page)}
        read = {}
        if lib is None:
            for s in sources:
                read[s] = ("", "document not in the library")
        else:
            try:
                row["image"] = crop(a.out, iid, page_png(a.out, doc, lib[0], page), box, a.pad_pt)
            except Exception as e:                               # noqa: BLE001
                row["image"] = os.path.join(a.out, "crops", iid + ".png")
                print("%s: no crop: %s" % (iid, e), file=sys.stderr)
            read["author"] = (S.strip_outer(it["author_latex"]), "")
            if not lib[1]:
                read["mathpix"] = ("", "no MathPix lines.json")
            else:
                is_mp, pg = S.mathpix_pages(lib[1], page)
                if not is_mp:
                    read["mathpix"] = ("", "the lines.json is not a MathPix reading")
                elif pg is None:
                    read["mathpix"] = ("", "MathPix reading has no page %d" % page)
                else:
                    t, note = lines_text(S, pg, box)
                    read["mathpix"] = (t or "", "" if t else note)
            if not a.pdfdrill_src:
                read["ours"] = ("", "no --pdfdrill-src pin")
            else:
                pg, _secs, err = S.ours_page(a, doc, lib[0], page)
                if pg is None:
                    read["ours"] = ("", err)
                else:
                    t, note = lines_text(S, pg, box)
                    read["ours"] = (t or "", "" if t else note)
            if cname:
                cache = os.path.join(a.out, "c-" + cname, "%s-p%04d.json" % (doc, page))
                if not os.path.exists(cache):
                    os.makedirs(os.path.dirname(cache), exist_ok=True)
                    r = subprocess.run([c_bin, "lines", lib[0], "--pages", str(page), "--blob2tex", c_b2t,
                                        "--metrics", c_met], capture_output=True, timeout=600)
                    open(cache, "wb").write(r.stdout if r.returncode == 0 else b"{}")
                try:
                    cpg = (json.load(open(cache)).get("pages") or [None])[0]
                except ValueError:
                    cpg = None
                if not cpg:
                    read[cname] = ("", "no C reading of the page")
                else:
                    t, note = lines_text(S, cpg, box)
                    read[cname] = (t or "", "" if t else note)
            for name, by in extra.items():
                t = by.get(iid)
                read[name] = ("", "no row for %s in the %s CSV" % (iid, name)) if t is None else \
                    (S.strip_outer(t), "" if t else "empty")
        for s in sources:
            t, err = read[s]
            row[s + "_latex"], row[s + "_error"] = t.replace("\n", " ").replace("\t", " "), err
            k = "reading" if t else "none"
            tally[s][k] = tally[s].get(k, 0) + 1
        rows.append(row)
    cols = ["id", "image", "display_type", "face", "doc", "page"] + [s + x for s in sources
                                                                      for x in ("_latex", "_error")]
    name = "eqlist.tsv" if not a.pad_pt else "eqlist-pad%g.tsv" % a.pad_pt
    with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t",
                           lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("%d rows -> %s" % (len(rows), os.path.join(a.out, name)))
    for s in sources:
        print("  %-9s %s" % (s, "  ".join("%s %d" % kv for kv in sorted(tally[s].items()))))


if __name__ == "__main__":
    main()
