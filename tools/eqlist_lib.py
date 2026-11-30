r"""T-0181: a library eqlist (pdfdrill.eqlist/1) as an eqlist TSV for
tools/patentme_tables.py --eqlist.

usage: python3 tools/eqlist_lib.py EQLIST_JSON OUTDIR --maths-strata FILE
                                   [--pdfdrill-src DIR --pdfread BIN]
                                   [--kind display|inline] [--all-kinds]
                                   [--pad-pt 3] [-j 6] [--limit N]

EQLIST_JSON names its documents with their folders and inputs. Without
--all-kinds the rows are the file's own; with it, every equation of every
listed document, from its equations.json (the 34k of the 20 binary-generated
documents of display-all.eqlist.json). Rows are in document, page, y order
and keyed `<doc#>-<page>-<label>`: no library title is written anywhere
(the document is its index in the list; OUTDIR/documents.tsv maps index to
the list's bibkey hash, never to a name).

Per row: the region (px250, y down, the CropBox's top-left, as the list
declares) cut from a gs 400 dpi render of the page, grown by --pad-pt, and
three readings:
  eqlist    the list's own LaTeX (pdfdrill at the list's reader_version)
  mathpix   the library's MathPix lines.json, the lines in the region
  ours      pdfdrill glyphlines at --pdfdrill-src, the lines in the region
display_type is the row's kind (inline rows are set in text style). For
--kind inline, ours is `pdfdrill equations` at the pin (its equations whose
region overlaps the row's by half the smaller area), and MathPix is NOT RUN:
its lines.json states no span geometry inside a line.
"""
import argparse, csv, hashlib, json, os, sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import eqlist_born as E                                      # noqa: E402

PX = 250 / 72.0


def ours_equations(a, tag, pdf, page):
    """`pdfdrill equations` at the pin on a one-page extract: [(region, latex)]
    with regions in the extract's page frame (px250, y down), or (None, why).
    Cached under OUTDIR like maths_strata's glyphlines reading."""
    import subprocess
    pins = hashlib.sha256(("%s\0%s" % (os.path.abspath(a.pdfdrill_src), a.pdfread or "")).encode()).hexdigest()[:10]
    d = os.path.join(a.out, "eq-ours-" + pins, "%s-p%04d" % (tag, page))
    os.makedirs(d, exist_ok=True)
    ext, out = os.path.join(d, "p.pdf"), os.path.join(d, "p.equations.json")
    if not os.path.exists(out):
        if not os.path.exists(ext):
            subprocess.run(["qpdf", "--deterministic-id", "--empty", "--pages", pdf, str(page), "--", ext],
                           capture_output=True, text=True)
        env = dict(HOME=os.environ.get("HOME", ""), PATH=os.environ.get("PATH", ""), TMPDIR=d,
                   PDFDRILL_SANDBOX="1", PDFDRILL_NO_PREFLIGHT="1", PYTHONPATH=a.pdfdrill_src,
                   PYTHONPYCACHEPREFIX=os.path.abspath(a.pdfdrill_src).rstrip("/") + "-pycache")
        if a.pdfread:
            env.update(PDFDRILL_READER="pdfread", PDFREAD=a.pdfread)
        p = subprocess.run(["pdfdrill", "equations", "p.pdf"], cwd=d, env=env, capture_output=True, text=True)
        if not os.path.exists(out):
            return None, "equations failed: " + ((p.stdout + p.stderr).strip().splitlines() or ["?"])[-1][:120]
    with open(out, encoding="utf-8") as fh:
        eqs = json.load(fh).get("equations") or []
    return [(e.get("region"), e.get("latex") or "", e.get("kind")) for e in eqs if e.get("region")], ""


def overlap(g, box):
    x0, y0 = g["top_left_x"], g["top_left_y"]
    x1, y1 = x0 + g["width"], y0 + g["height"]
    ix = max(0.0, min(x1, box[2]) - max(x0, box[0]))
    iy = max(0.0, min(y1, box[3]) - max(y0, box[1]))
    a1, a2 = (x1 - x0) * (y1 - y0), (box[2] - box[0]) * (box[3] - box[1])
    return a1 > 0 and a2 > 0 and ix * iy >= 0.5 * min(a1, a2)


def c_route_page(a, tag, pdf, page):
    """wkolbe-97's C route, `pdf2mmd3 lines --blob2tex`, on one page of the
    document: its page dict (lines; text lines carry drill.spans with boxes,
    same frame as ours), or (None, why). Cached under OUTDIR."""
    import subprocess
    d = os.path.join(a.out, "c-" + a.c_name)
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "%s-p%04d.json" % (tag, page))
    if not os.path.exists(f):
        r = subprocess.run([a.c_route, "lines", pdf, "--pages", str(page), "--blob2tex", a.blob2tex,
                            "--metrics", a.metrics], capture_output=True, timeout=600)
        if r.returncode != 0:
            return None, "pdf2mmd3 exit %d: %s" % (r.returncode, r.stderr.decode("utf-8", "replace").strip()[:100])
        with open(f + ".part", "wb") as fh:
            fh.write(r.stdout)
        os.replace(f + ".part", f)
    with open(f, encoding="utf-8") as fh:
        pages = json.load(fh).get("pages") or []
    return (pages[0] if pages else None), ("" if pages else "no page in the output")


def rows_of(d, all_kinds, kind):
    docs = d["documents"]
    out = []
    if all_kinds:
        for di, doc in enumerate(docs):
            p = doc["inputs"]["equations_json"]
            p = p["path"] if isinstance(p, dict) else p
            with open(p, encoding="utf-8") as fh:
                eq = json.load(fh)
            for r in (eq if isinstance(eq, list) else eq.get("equations") or eq.get("rows") or []):
                out.append((di, r))
    else:
        index = {doc["document"]: di for di, doc in enumerate(docs)}
        for r in d["rows"]:
            out.append((index[r["document"]], r))
    if kind:
        out = [(di, r) for di, r in out if r.get("kind") == kind]
    def key(t):
        di, r = t
        g = r.get("identity", {}).get("region") or r.get("region") or {}
        return (di, int(r.get("identity", {}).get("page") or r.get("page") or 0),
                g.get("top_left_y", 0), g.get("top_left_x", 0))
    return sorted(out, key=key)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("eqlist")
    ap.add_argument("out")
    ap.add_argument("--maths-strata", required=True, metavar="FILE")
    ap.add_argument("--pdfdrill-src", default="", metavar="DIR")
    ap.add_argument("--pdfread", default="", metavar="BIN")
    ap.add_argument("--kind", choices=("display", "inline"))
    ap.add_argument("--all-kinds", action="store_true",
                    help="every equation of the listed documents, not only the listed rows")
    ap.add_argument("--pad-pt", type=float, default=3.0)
    ap.add_argument("-j", type=int, default=6, help="pages read and rendered at a time")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--c-route", default="", metavar="BIN", help="pdf2mmd3 build/pdf2mmd3 (wkolbe-97's C route)")
    ap.add_argument("--blob2tex", default="", metavar="BIN", help="GLYPHDRILL3 build/blob2tex for --c-route")
    ap.add_argument("--metrics", default="", metavar="TSV", help="GLYPHDRILL3 src/blob2tex/metrics-cm-v2.tsv")
    ap.add_argument("--c-name", default="c", help="the C reading's source name, e.g. c4db2b20")
    ap.add_argument("--pins", default="", help="the readings' pins, written in every row (e.g. "
                    "'ours pdfdrill 62e1a3b4; c4db2b20 pdf2mmd3 4db2b20 + blob2tex db8e91a')")
    a = ap.parse_args(argv)
    a.out = os.path.abspath(a.out)
    os.makedirs(a.out, exist_ok=True)
    a.work = a.out
    S = E.load_strata(a.maths_strata)
    with open(a.eqlist, encoding="utf-8") as fh:
        d = json.load(fh)
    docs = d["documents"]
    rows = rows_of(d, a.all_kinds, a.kind)
    if a.limit:
        rows = rows[:a.limit]
    with open(os.path.join(a.out, "documents.tsv"), "w") as fh:
        fh.write("doc\tbibkey_sha256_12\tpages\n")
        for di, doc in enumerate(docs):
            fh.write("d%02d\t%s\t%s\n" % (di, hashlib.sha256(doc["document"].encode()).hexdigest()[:12],
                                         doc.get("pages", "")))

    def pdf_of(di):
        p = docs[di]["inputs"]["pdf"]
        return p["path"] if isinstance(p, dict) else p

    def mp_of(di):
        f = docs[di]["folder"]
        lj = os.path.join(f, os.path.basename(f) + ".lines.json")
        return lj if os.path.isfile(lj) else ""

    pages = sorted({(di, int(r.get("identity", {}).get("page") or r.get("page"))) for di, r in rows})
    tag = {di: "d%02d" % di for di in range(len(docs))}

    def prepare(dp):
        di, page = dp
        out = {}
        try:
            out["png"] = E.page_png(a.out, tag[di], pdf_of(di), page)
        except Exception as e:                               # noqa: BLE001
            out["png_err"] = str(e)[:120]
        if a.c_route:
            out["c"] = c_route_page(a, tag[di], pdf_of(di), page)
        if a.pdfdrill_src:
            if a.kind == "inline":
                out["ours_eq"] = ours_equations(a, tag[di], pdf_of(di), page)
            else:
                out["ours"] = S.ours_page(a, tag[di], pdf_of(di), page)
        return dp, out

    with ThreadPoolExecutor(max_workers=max(1, a.j)) as ex:
        ready = dict(ex.map(prepare, pages))

    sources = ["eqlist", "mathpix", "ours"] + ([a.c_name] if a.c_route else [])
    tally = {s: {} for s in sources}
    out_rows = []
    for di, r in rows:
        ident = r.get("identity") or {}
        page = int(ident.get("page") or r.get("page"))
        g = ident.get("region") or r.get("region")
        box = (g["top_left_x"], g["top_left_y"], g["top_left_x"] + g["width"], g["top_left_y"] + g["height"])
        iid = "%s-p%04d-%s" % (tag[di], page, r.get("label") or r.get("identifier") or r.get("no"))
        prep = ready[(di, page)]
        row = {"id": iid, "image": os.path.join(a.out, "crops-pad%g" % a.pad_pt, iid + ".png"),
               "display_type": "block" if r.get("kind") == "display" else "inline", "face": "",
               "doc": tag[di], "page": str(page)}
        if "png" in prep:
            try:
                row["image"] = E.crop(a.out, iid, prep["png"], box, a.pad_pt)
            except Exception as e:                           # noqa: BLE001
                print("%s: no crop: %s" % (iid, e), file=sys.stderr)
        read = {"eqlist": (S.strip_outer(r.get("latex") or ""), "" if r.get("latex") else "empty")}
        lj = mp_of(di)
        if r.get("kind") == "inline":
            # a line-level reading cannot be cut to an inline formula: MathPix's
            # lines.json states no span geometry (coordinator, 2026-11-30, (a))
            read["mathpix"] = ("", "NOT RUN: MathPix gives lines, no span geometry for an inline formula")
        elif not lj:
            read["mathpix"] = ("", "no MathPix lines.json")
        else:
            is_mp, pg = S.mathpix_pages(lj, page)
            if not is_mp:
                read["mathpix"] = ("", "the lines.json is not a MathPix reading")
            elif pg is None:
                read["mathpix"] = ("", "MathPix reading has no page %d" % page)
            else:
                t, note = E.lines_text(S, pg, box)
                read["mathpix"] = (t or "", "" if t else note)
        if not a.pdfdrill_src:
            read["ours"] = ("", "no --pdfdrill-src pin")
        elif "ours_eq" in prep:
            eqs, err = prep["ours_eq"]
            if eqs is None:
                read["ours"] = ("", err)
            else:
                hit = [t for g2, t, _k in eqs if overlap(g2, box) and t]
                read["ours"] = (" ".join(S.strip_outer(t) for t in hit),
                                "" if hit else "no equation of ours in the region")
        else:
            pg, _secs, err = prep["ours"]
            if pg is None:
                read["ours"] = ("", err)
            else:
                t, note = E.lines_text(S, pg, box)
                read["ours"] = (t or "", "" if t else note)
        if a.c_route:
            cp, cerr = prep["c"]
            if cp is None:
                read[a.c_name] = ("", cerr)
            elif r.get("kind") == "inline":
                hit = [sp["latex"] for ln in cp.get("lines") or []
                       for sp in ((ln.get("drill") or {}).get("spans") or [])
                       if sp.get("region") and overlap(sp["region"], box) and sp.get("latex")]
                read[a.c_name] = (" ".join(hit), "" if hit else "no span of the C route in the region")
            else:
                t, note = E.lines_text(S, cp, box)
                read[a.c_name] = (t or "", "" if t else note)
        row["pins"] = a.pins
        for s in sources:
            t, err = read[s]
            row[s + "_latex"], row[s + "_error"] = t.replace("\n", " ").replace("\t", " "), err
            k = "reading" if t else "none"
            tally[s][k] = tally[s].get(k, 0) + 1
        out_rows.append(row)
    cols = ["id", "image", "display_type", "face", "doc", "page", "pins"] + [s + x for s in sources
                                                                      for x in ("_latex", "_error")]
    name = "eqlist-pad%g.tsv" % a.pad_pt
    with open(os.path.join(a.out, name), "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)
    print("%d rows on %d pages -> %s" % (len(out_rows), len(pages), os.path.join(a.out, name)))
    for s in sources:
        print("  %-8s %s" % (s, "  ".join("%s %d" % kv for kv in sorted(tally[s].items()))))


if __name__ == "__main__":
    main()
