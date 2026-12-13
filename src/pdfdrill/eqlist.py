"""865 — AN EQUATION LIST: rows drawn ACROSS documents, not from one.

Every reporting layer in this package takes a document as its subject. It
holds that document's lock, writes fixed names beside its PDF, and says
"recognised / projected / deferred" about it. That is the right shape for
reading one paper and the wrong shape for two jobs now in front of us:

  * a corpus-wide equation list — `document, equation no, page rectangle or
    crop link, LaTeX` — for the BINARY-GENERATED PDFs here, which no
    per-document artefact can express because the subject spans 20+ folders;
  * InftyDB v1/v2, arriving as certified (image, LaTeX) pairs with NO PDF at
    all. It is not a corpus of documents we hold. It is rows.

So the subject becomes the LIST, and this module is what a list is.

WHAT A ROW IS IDENTIFIED BY, which took two wrong answers to settle.

`equations.json` carries `identifier` ("EQ0001") and `ident`
(`sha(bibkey|page|region|latex)`). I proposed `ident` as the key because I
measured it unique — 34,317 of 34,317 rows across the 20 documents that have
the file, zero collisions. It is unique, and it is still the wrong key, for a
reason uniqueness cannot show: it mixes LATEX INTO THE KEY. Re-read a slot,
get different LaTeX, and `ident` changes — so the row does not read as "same
slot, new content", it reads as a NEW ROW, with the old one vanished and any
measurement against it orphaned against an id that exists nowhere. The
artefact says nothing happened. An identity that changes when the content
changes cannot detect a content change.

inkdrill's split, which is what this module emits, separates the three jobs:

    identity    (bibkey, page, region)   unique BY CONSTRUCTION — two rows
                                         cannot occupy one rectangle. Measured:
                                         34,317 distinct of 34,317.
    label       EQnnnn                   human-facing; renumbers freely
    stability   latex_sha16              same identity + different hash
                                         = the slot was re-read, the mark
                                         is stale. NOT a key: 18,945 of
                                         32,449 rows (58.4%) share their
                                         LaTeX with another row in their OWN
                                         document — `V` occurs 166 times in
                                         sigma26-086. Over half the inline
                                         maths in a maths journal is a single
                                         letter.

`ident` is still carried, as provenance for the file it came from, and never
as the key.

SELECTION IS NOT CALIBRATION SCOPE. The one constraint that changed this
design. inkdrill votes the scale PER DOCUMENT, on up to 400 of that
document's rows, and calibrates its flag thresholds from the confidently
placed ones: sigma26-078 calibrated on n_ref 78; sigma26-080 REFUSED with 7.
A self-contained list of 20 rows per document would hand it ~5 reference rows
and every document would refuse. So each listed document is named here with
its resolvable paths and their hashes, and the measuring side calibrates on
the document's full set OF THE LISTED KIND while marking only the listed rows.
Anyone later "optimising" this file by dropping `documents` breaks the
instrument, not the file size.

THE KIND IS PART OF THAT SCOPE, which the first subset got wrong. "The
document's full row set" is right for an unfiltered list and wrong for a
kind-filtered one: sigma26-080 holds 1,976 inline rows and 74 display, so
calibrating a DISPLAY list on all 2,050 draws its reference rows from the
inline single letters — 409 of 415 sampled rows failed the margin test and the
document refused. The refusal was never about the document; it was about which
rows it was asked to reason from, and on the 74 display rows the margin
problem largely disappears. So `rows_of_kind_in_document` is emitted beside
`rows_in_document`, and a refusal at 74 now means "too few display equations
in this document" — information — rather than "the sample was the wrong kind".

THE FRAME IS DECLARED, NEVER INFERRED. Regions are in `PX_PER_PT = 250/72`,
y DOWN from the page's top-left — written down in `docmodel_six.py` and
`mathpix_merge.py`. It must not be derived from the data: the widest row in
these 20 documents reaches only the text margin (540pt of a 612pt page), so
the largest observed x understates the page width by 12% and a frame inferred
from it puts 2,958 rows (8.6%) "off the bottom of the page" that are in fact
all inside it. That was a real wrong answer, found only by reading the source.
Nor does this file convert the frame for anyone: mapping 250 dpi regions onto
another raster is per page and per axis (MathPix pixels are the CropBox,
`inspect/pages` the MediaBox — 654 found 4 of 21 documents with a CropBox
inset, and one global ratio lands a crop five text lines wrong). The list
states its frame. The consumer maps it.

NO HOST IS BAKED INTO A ROW. `crop_url_template` sits once at the top level
and rows carry only `crop.id` and the query. 862 is why: 2,783
`http://localhost:8000/cropped/...` links went into 20 `.tex` files, each one
unfetchable by LaTeX on any machine without that server, and nothing in the
output said so.

AND THE LIST READS. It never rewrites a `lines.json`. Every inkdrill mark set
hashes one through `measured_against`, so re-emitting a reading invalidates
the measurement even when the new reading means the same thing (863).
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

SCHEMA = "pdfdrill.eqlist/1"

#: The declared frame. `docmodel_six.PX_PER_PT` / `mathpix_merge.PX_PER_PT`.
PX_PER_PT = 250.0 / 72.0

#: Slack when deciding whether a region is on its page, in 250 dpi pixels.
#: One pixel is 0.288 pt -- below the rounding in every reading that writes
#: these integers, and far below anything a crop would notice.
_TOL = 1.0

FRAME = {
    "px_per_pt": PX_PER_PT,
    "dpi": 250,
    "y": "down",
    "origin": "page top-left",
    "note": "Declared, not inferred — the widest row reaches only the text "
            "margin, so the largest observed x understates the page width. "
            "Mapping these regions onto another raster is the consumer's, "
            "per page and per axis (CropBox vs MediaBox); this file does not "
            "convert them.",
}

#: Producers that are a BINARY GENERATING a PDF from a source document, as
#: against a scanner's wrapper. Measured over 3,024 sidecars: pdfTeX ~560
#: across 12 versions, dvips+Ghostscript 108, LuaTeX 31, XeTeX, Distiller
#: ~110, Adobe PDF Library ~80. Deliberately NOT "has a text layer" (2,869
#: documents, which includes re-wrapped scans carrying an OCR layer: pikepdf
#: 103, CVISION 26). A scan with an OCR layer is a scan.
_BINARY_PRODUCERS = re.compile(
    # `pdflatex` and `pdfetex` are spelled out because `pdftex` does not match
    # either of them — 19 documents say "PDFLaTeX" and 7 say "pdfeTeX-1.21a",
    # and all 26 were being classified as "not a generator" by a pattern
    # written for the name they do not use. `skia` is Chrome's print-to-PDF.
    r"pdftex|pdflatex|pdfetex|luatex|xetex|dvips|dvipdfm|tectonic|skia"
    r"|acrobat distiller|adobe pdf library|ghostscript"
    r"|microsoft.*(word|print)|libreoffice|openoffice|quartz|cairo"
    r"|itext|reportlab|pdf-lib|weasyprint|prince|wkhtmltopdf",
    re.I)

#: These produce a PDF too, but from PAGE IMAGES. The text in them, when
#: there is any, is OCR. They are excluded even though they match nothing
#: above, because the distinction the list rests on is glyph-level text.
_SCANNER_PRODUCERS = re.compile(
    r"cvision|abbyy|finereader|scantailor|img2pdf|paperport|epson|canon"
    r"|hp scan|xerox|kofax|readiris|omnipage|tesseract"
    # Found by reading the 606 "not recognised" producers rather than assuming
    # the list was complete: Acrobat's "Image Conversion Plug-in" (22 across
    # four versions) wraps page IMAGES, as do tiff2pdf (11), ImageMagick (8)
    # and calibre (7). They match nothing in the generator pattern either, so
    # without naming them here they would be excluded for the vague reason
    # instead of the true one — and this list is checked FIRST, so a document
    # that says both is a scan.
    r"|image conversion|tiff2pdf|imagemagick|calibre",
    re.I)


def binary_generated(producer: str | None, creator: str | None = None) -> tuple:
    """(is_binary, why) for a producer/creator pair.

    A PRODUCER-STRING test, and it is worth saying plainly that that is all it
    is: the string is self-reported metadata and a PDF can lie or carry none
    (138 of 3,024 sidecars have no producer at all). It is evidence, not
    proof, which is why `why` comes back with the answer and lands in the
    list — a reader who disagrees with a classification can see what it was
    made from instead of re-deriving it.
    """
    blob = " ".join(x for x in (producer or "", creator or "") if x)
    if not blob.strip():
        return False, "no producer recorded"
    if _SCANNER_PRODUCERS.search(blob):
        m = _SCANNER_PRODUCERS.search(blob)
        return False, f"scanner/OCR producer: {m.group(0)}"
    m = _BINARY_PRODUCERS.search(blob)
    if m:
        return True, f"producer: {m.group(0)}"
    return False, f"producer not recognised as a generator: {blob[:60]}"


#: A READING THAT LOST ITS SUBJECT. inkdrill found these in the ink — a
#: cobordism or a surface standing where a symbol would be, which is ordinary
#: in topology — and the reader drops the figure and emits the tokens around
#: it. `Q = .` compiles and asserts that Q equals nothing; `K_{n} = \times I,`
#: does not parse as maths at all. Both pass a structural check that only
#: counts delimiters, and both claim CONFIDENCE 1.0, because confidence is the
#: fraction of SPANS projected and a figure was never a span. A measure defined
#: over spans cannot see something that never became one.
#:
#: A LEADING RELATION IS NOT ONE OF THESE. A continuation line of an aligned
#: display legitimately starts with `=` — sigma26-076 EQ2371/2/3 are three
#: consecutive lines of one block — and a first pass that flagged them counted
#: 29 where the real number is 14.
_LOST_OPERAND = [
    (re.compile(r"(?:^|[^\\=<>])=\s*[.,;]?\s*$"), "nothing after ="),
    (re.compile(r"=\s*\\(?:times|otimes|cdot|circ|oplus)\b"),
     "= then a binary operator"),
    (re.compile(r"=\s*,"), "= then a comma"),
]


def lost_operand(latex: str | None) -> str | None:
    """Why this reading looks like it lost an operand, or None.

    A LOWER BOUND, and the list says so: a figure dropped from between two
    symbols that still leaves a syntactically plausible string is invisible
    here, exactly as it is invisible to an ink gap when the figure sits tight
    against the body. Two instruments, two blind spots, neither complete.
    """
    lx = (latex or "").strip()
    if not lx:
        return None
    for rx, why in _LOST_OPERAND:
        if rx.search(lx):
            return why
    return None


def latex_sha16(latex: str | None) -> str | None:
    """The STABILITY field: 16 hex of sha256 over the LaTeX.

    A change detector, never a key — 58.4% of rows share their LaTeX with
    another row in the same document.
    """
    if not latex:
        return None
    return hashlib.sha256(latex.encode("utf-8")).hexdigest()[:16]


def _sha256(path: Path) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def crop_id(bibkey: str, page: int) -> str:
    """The one crop id, `<bibkey>-<page:02d>` — `project_mmd.crop_id`'s scheme,
    restated here so the list does not import a reader to name a crop."""
    return f"{bibkey}-{page:02d}"


def _crop(bibkey: str, page: int, region: dict) -> dict:
    """The crop LINK, as id + query. No host: see the module docstring."""
    return {
        "id": crop_id(bibkey, page),
        "page": page,
        "query": (f"height={region['height']}&width={region['width']}"
                  f"&top_left_y={region['top_left_y']}"
                  f"&top_left_x={region['top_left_x']}"),
    }


def _row(bibkey: str, eq: dict, no: int) -> dict:
    """One list row, from one `equations.json` entry."""
    region = eq.get("region") or {}
    latex = eq.get("latex")
    return {
        "lane": "pdf",
        "document": bibkey,
        "no": no,
        # IDENTITY — unique by construction, survives a re-read.
        "identity": {"document": bibkey, "page": eq.get("page"),
                     "region": region},
        # LABEL — renumbers freely.
        "label": eq.get("identifier") or "",
        # THE AUTHOR'S equation number, when the document set one — `(1.1)`.
        # This is what "equation no" means to a reader of the paper; `label`
        # is an ordinal this pipeline invented and renumbers at will. It is
        # absent for an unnumbered display and for every inline fragment, and
        # absent is not "0": a row with no number is not row number nothing.
        "number": eq.get("number") or None,
        "number_region": eq.get("number_region"),
        # STABILITY — same identity + different hash == stale mark.
        "latex_sha16": latex_sha16(latex),
        "latex": latex,
        # Not a confidence and not a score: the NAME of the shape that makes
        # this reading suspect, or absent. A consumer can act on "nothing
        # after =" ; it cannot act on 0.97.
        "lost_operand": lost_operand(latex),
        "kind": eq.get("kind"),
        "confidence": eq.get("confidence"),
        "structural_ok": eq.get("structural_ok"),
        "spans": eq.get("spans"),
        "projected": eq.get("projected"),
        "deferred": eq.get("deferred") or [],
        "crop": _crop(bibkey, eq.get("page") or 0, region) if region else None,
        # The InftyDB lane's field, first-class from the start rather than
        # retrofitted: an (image, LaTeX) row has no page and no rectangle, and
        # a schema that forces the two lanes into one field is wrong in
        # whichever direction it chooses.
        "image": None,
        # Provenance only. NOT the key — it mixes latex into the hash.
        "ident": eq.get("ident"),
    }


def _document_entry(folder: Path, bibkey: str, n_rows: int, n_listed: int,
                    producer: str | None, creator: str | None,
                    pages: int | None, why: str, *,
                    kind: str | None = None, n_of_kind: int | None = None) -> dict:
    """What the measuring side needs to CALIBRATE on the full document while
    marking only the listed rows. Paths and their hashes, so a consumer can
    verify what it was handed instead of trusting it."""
    def ref(name: str) -> dict | None:
        p = folder / name
        if not p.exists():
            return None
        return {"path": str(p), "sha256": _sha256(p), "bytes": p.stat().st_size}

    w_pt, h_pt = page_size_pt(_sidecar_meta(folder, bibkey))
    eqj = folder / f"{bibkey}.equations.json"
    origin, rev = "glyph-reader", ""
    page_sizes: dict = {}
    partial: dict | None = None
    try:
        _d = json.load(open(eqj, encoding="utf-8"))
        rev = ((_d.get("produced_by") or {}).get("rev") or "")
        # A PAGE SIZE IS A PROPERTY OF THE PAGE, NOT OF THE DOCUMENT, and
        # `pdfinfo` reports page 1. A book with a differently sized cover —
        # which is ordinary — then has every row measured against the cover:
        # Essler's Hubbard Model declares 326 x 498 pt from its cover while
        # 201 of the next 202 pages are 612 x 792, so 2,760 of its regions
        # "extended past the page" that were entirely inside it. 6.14% of the
        # corpus list, concentrated in 104 documents, all books.
        #
        # The reader has known this all along: `equations.json` and
        # `eqglyphs.json` both carry a full per-page map. The list simply was
        # not reading it.
        # `pages` is a MAP here, but an older artefact can carry an integer
        # page COUNT under the same key. Taking the key on faith raised
        # AttributeError on the first such document; the shape is checked
        # rather than assumed.
        _pg = _d.get("pages")
        if isinstance(_pg, dict):
            page_sizes = {str(k): v for k, v in _pg.items()
                          if isinstance(v, dict)}
        # A DOCUMENT WITH NO ROWS IS NOT THE SAME AS A DOCUMENT WE COULD NOT
        # READ, and until this was carried the list could not tell them apart:
        # 551 entries list zero display rows, and two of them — th-6236-91 (1
        # page of 13, pdfminer IndexError) and 2016-ijca-908567 (1 of 5,
        # pdfminer AssertionError) — are not documents without equations, they
        # are documents we stopped reading on page one. The other 549 really
        # have no display mathematics. One number, two opposite meanings.
        if isinstance(_d.get("partial_read"), dict):
            partial = dict(_d["partial_read"])
        # THE ORACLE RULE. A reference derived from the same features being
        # evaluated measures itself. This reading comes from the glyph reader,
        # so it is NOT an independent reference for anything built on glyphs —
        # MathPix would be (independent of the PDF stream, carrying its own
        # errors), and the author's source is better still where it exists.
        if (folder / f"{bibkey}.lines.mathpix.bak.json").exists():
            origin = "glyph-reader (displaced a mathpix reading)"
    except Exception:                                        # noqa: BLE001
        pass
    return {
        "document": bibkey,
        "folder": str(folder),
        # Kept as the document-level fallback for a reading built before the
        # per-page map existed; `pages` is the answer when it is there.
        "page_width_pt": w_pt,
        "page_height_pt": h_pt,
        # NOT `pages` — that key already holds the page COUNT, and a second
        # `"pages":` in the same dict literal silently kept the integer. The
        # map is the per-page geometry and gets its own name.
        "page_sizes": page_sizes,
        "latex_origin": origin,
        "reader_version": rev,
        "producer": producer,
        "creator": creator,
        "pages": pages,
        "binary_generated_because": why,
        # None when the document was read whole. A dict naming how far the
        # read got, out of how many pages, and on what — so "zero rows" can
        # be read as the fact it is rather than as the fact it resembles.
        "partial_read": partial,
        "rows_in_document": n_rows,
        # THE POPULATION TO CALIBRATE ON, which is not `rows_in_document` for
        # a kind-filtered list. inkdrill measured why: sigma26-080 has 1,976
        # inline rows and 74 display, so calibrating a DISPLAY list on the
        # document's whole set draws its reference rows from the inline
        # fragments — 409 of 415 sampled rows failed the margin test and the
        # document refused. The refusal was never about the document; it was
        # about which rows it was asked to reason from. On the 74 display rows
        # the margin problem largely disappears. So a refusal at 74 means
        # "too few display equations in this document", which is information,
        # instead of "the sample was the wrong kind", which is noise.
        "kind": kind or "any",
        "rows_of_kind_in_document": n_rows if n_of_kind is None else n_of_kind,
        "rows_listed": n_listed,
        # Named for calibration. Dropping these does not shrink the file, it
        # breaks the instrument: ~5 reference rows per document and every
        # document refuses (sigma26-080 refused with 7).
        "inputs": {
            "pdf": ref(f"{bibkey}.pdf"),
            "equations_json": ref(f"{bibkey}.equations.json"),
            "lines_json": ref(f"{bibkey}.lines.json"),
            "evidence_formula_tex": ref("evidence-formula.tex"),
        },
    }


def _sidecar_meta(folder: Path, bibkey: str) -> dict:
    for name in (f"{bibkey}.drill.json", f"{bibkey}.pdf.drill.json"):
        p = folder / name
        if p.exists():
            try:
                return (json.load(open(p, encoding="utf-8"))
                        .get("evidence") or {})
            except Exception:                                # noqa: BLE001
                return {}
    return {}


def candidates(library: Path) -> tuple:
    """(listable, skipped) over a library root.

    Listable = a folder with an `equations.json` whose producer says a binary
    generated the PDF. `skipped` is a {reason: [document]} map, because a
    document absent from a list for a knowable reason is not the same as a
    document that was never considered — the distinction that had `code`
    called "dropped entirely" when 97.5% of it was already recovered.
    """
    listable, skipped = [], {}

    def skip(why: str, name: str) -> None:
        skipped.setdefault(why, []).append(name)

    for folder in sorted(p for p in library.iterdir() if p.is_dir()):
        bibkey = folder.name
        eqs = folder / f"{bibkey}.equations.json"
        if not eqs.exists():
            skip("no equations.json (run `pdfdrill equations`)", bibkey)
            continue
        meta = _sidecar_meta(folder, bibkey)
        ok, why = binary_generated(meta.get("producer"), meta.get("creator"))
        if not ok:
            skip(why.split(":")[0] if ":" in why else why, bibkey)
            continue
        listable.append((folder, bibkey, meta, why))
    return listable, skipped


def build(library: Path, *, name: str = "eqlist", kind: str | None = None,
          per_document: int | None = None, documents: int | None = None,
          only: list | None = None, seed: int = 11) -> dict:
    """Build a list from a library root.

    `kind` filters display/inline; `per_document` and `documents` bound the
    subset. A bounded list says so in `selection`, so nobody reads a 200-row
    subset as a measurement of the corpus — 593's lesson, where a bounded
    build shipped fewer rows than its own manifest named.
    """
    listable, skipped = candidates(library)
    if only:
        want = set(only)
        listable = [t for t in listable if t[1] in want]
    rng = random.Random(seed)
    if documents is not None and len(listable) > documents:
        listable = sorted(rng.sample(listable, documents), key=lambda t: t[1])

    rows, docs = [], []
    counts = {"rows": 0, "display": 0, "inline": 0, "with_latex": 0,
              "structural_ok": 0, "with_region": 0, "lost_operand": 0,
              # T-0088. A row whose region is not on the page it names is
              # REFUSED, not written: a crop of it lands off the page, and
              # 164 of them reached the Gemma4 corpus run as identities.
              "refused_region": 0}
    dropped = {}
    refused: list = []
    refused_by_reason: dict = {}

    for folder, bibkey, meta, why in listable:
        try:
            data = json.load(open(folder / f"{bibkey}.equations.json",
                                  encoding="utf-8"))
        except Exception as e:                               # noqa: BLE001
            skipped.setdefault(f"unreadable equations.json: {e}", []).append(bibkey)
            continue
        eqs = data.get("equations") or []
        pool = [e for e in eqs if kind is None or e.get("kind") == kind]
        if kind is not None:
            n = len(eqs) - len(pool)
            if n:
                dropped[f"kind != {kind}"] = dropped.get(f"kind != {kind}", 0) + n
        chosen = pool
        if per_document is not None and len(pool) > per_document:
            # Evenly spaced through the document rather than the first N: the
            # first N rows of a paper are its abstract and introduction, and a
            # subset drawn from one region of one layout is not a subset.
            step = len(pool) / float(per_document)
            chosen = [pool[int(i * step)] for i in range(per_document)]
            dropped["beyond --per-document"] = (
                dropped.get("beyond --per-document", 0) + len(pool) - len(chosen))
        # The page geometry THIS reading recorded, per page. Read here rather
        # than from the document entry below, because the entry is built after
        # the loop and `rows_listed` has to count what the loop actually wrote.
        _pmap = data.get("pages") if isinstance(data.get("pages"), dict) else {}
        _dw, _dh = page_size_pt(meta)

        written = 0
        for no, eq in enumerate(chosen, 1):
            # T-0088 -- A REGION OUTSIDE ITS PAGE IS NOT AN IDENTITY.
            #
            # The CONTENT IS GENUINELY OFF THE PAGE, and the reading is
            # right about it. Measured 2026-11-01 (T-0118): on page 8 of a beamer deck
            # (362.835 x 272.126 pt) the reading puts EQ0002 at (487, 221) px
            # and EQ0003 at (7043, -6459), and the content stream explains it
            # exactly -- 2,322 matched pairs of `1 0 0 1 2000.02579 2000.02579
            # cm` and its negative, at q-depth 0. That is beamer parking the
            # material an overlay does not reveal 2,000 bp off the page
            # instead of omitting it. The glyphs are where pdfminer says.
            #
            # An earlier version of this comment said poppler disagreed and
            # therefore our reading misplaced the content. THAT WAS WRONG, and
            # wrong by an invalid comparison: poppler DISCARDS off-page glyphs
            # (minimal A4 PDF, one glyph at y=700 and one at y=2700 --
            # pdftotext prints only the first, pdfminer prints both at the
            # right coordinates), so it can confirm that a glyph is outside
            # the page and can never adjudicate where a glyph is. The counts
            # had been saying so all along: poppler's word count matched the
            # INSIDE glyph count on both documents sampled.
            #
            # So this gate is not correcting a misreading. It refuses a region
            # that is faithfully recorded and still cannot be cropped, and it
            # says which edge it crossed.
            _w, _h = page_size_from(_pmap, _dw, _dh, eq.get("page"))
            _why = region_fault(eq.get("region") or {}, _w, _h)
            if _why:
                refused.append({
                    "document": bibkey,
                    "label": eq.get("identifier") or "",
                    "page": eq.get("page"),
                    "region": eq.get("region") or {},
                    "page_width_pt": _w,
                    "page_height_pt": _h,
                    "reason": _why,
                    "overflow_pt": region_overflow_pt(
                        eq.get("region") or {}, _w, _h),
                })
                refused_by_reason[_why] = refused_by_reason.get(_why, 0) + 1
                counts["refused_region"] += 1
                continue
            # `no` IS THE ORDINAL OVER THE CHOSEN ROWS, NOT OVER THE WRITTEN
            # ONES, so a refusal leaves a GAP rather than renumbering every
            # row after it. T-0088's gate is that rows with valid regions come
            # out byte-identical, and renumbering breaks exactly that: on one deck
            # the refusals are interleaved with good rows, so a contiguous
            # count would shift `no` on 838 surviving rows and make every one
            # of them differ from the list built before the gate existed. The
            # gap is also the more honest record — it says a row was refused
            # there, and `refused_regions` says which and why.
            written += 1
            r = _row(bibkey, eq, no)
            rows.append(r)
            counts["rows"] += 1
            counts[r["kind"]] = counts.get(r["kind"], 0) + 1
            if r["latex"]:
                counts["with_latex"] += 1
            if r["structural_ok"]:
                counts["structural_ok"] += 1
            if r["crop"]:
                counts["with_region"] += 1
            if r["lost_operand"]:
                counts["lost_operand"] += 1
        docs.append(_document_entry(folder, bibkey, len(eqs), written,
                                    meta.get("producer"), meta.get("creator"),
                                    meta.get("pages"), why,
                                    kind=kind, n_of_kind=len(pool)))

    try:
        from pdfreader import build_identity as _bi
        built_with = _bi.identity()
    except Exception:                                        # noqa: BLE001
        built_with = None
    return {
        "schema": SCHEMA,
        "name": name,
        # R6 — the git rev says which CODE ran; this says which pdfminer it ran
        # ON, installed outside git. A machine quietly running stock pdfminer
        # produces a complete-looking list with glyph identity absent.
        "built_with": built_with,
        "frame": FRAME,
        "crop_url_template": "{base}/cropped/{id}.jpg?{query}",
        "selection": {
            "library": str(library),
            "kind": kind or "any",
            "per_document": per_document,
            "documents_requested": documents,
            "documents_listed": len(docs),
            "seed": seed,
            "bounded": bool(per_document or documents),
            "note": "SELECTION IS NOT CALIBRATION SCOPE — each document in "
                    "`documents` carries its full row count and its inputs so "
                    "the measuring side calibrates on the whole document and "
                    "marks only the listed rows.",
        },
        "identity": {
            "key": ["document", "page", "region"],
            "label": "label (EQnnnn) — renumbers on a re-read, never a key",
            "stability": "latex_sha16 — same key + different hash = stale",
            "not_a_key": "ident (sha of bibkey|page|region|latex) mixes the "
                         "content into the hash, so a re-read looks like a new "
                         "row rather than a changed one. Carried as provenance.",
        },
        "counts": counts,
        # T-0088 -- LISTED, NEVER SILENT. Every row the region gate refused,
        # with the page size it was judged against and the edge it crossed, so
        # a reader can act on it; and the same grouped by cause, because a
        # per-row field in a 280,000-row list is read only by someone who
        # already suspects something, which is never the person reading the
        # summary.
        "refused_regions": refused,
        "refused_regions_by_reason": dict(sorted(refused_by_reason.items())),
        # THE HEADLINE HAS TO SAY THIS OR NOTHING WILL. A partial read is
        # recorded per document, and a per-document field in a 2,238-entry
        # list is read by whoever already suspects something — which is never
        # the person reading the summary. The corpus pass reported "0
        # failures" and was telling the truth: the reads did not fail, they
        # stopped, and a stopped read produces a file shaped like a finished
        # one.
        "partial_reads": {
            "documents": sum(1 for d in docs if d.get("partial_read")),
            "pages_unread": sum(
                max(0, (d["partial_read"].get("pages_in_pdf") or 0)
                    - (d["partial_read"].get("pages_read") or 0))
                for d in docs if d.get("partial_read")),
            "note": "A document here contributed only the rows its read "
                    "reached. Zero rows from such a document means the read "
                    "stopped, NOT that the document has no equations.",
        },
        "not_listed": {"documents": {k: len(v) for k, v in sorted(skipped.items())},
                       "rows": dropped},
        "skipped_documents": {k: sorted(v) for k, v in sorted(skipped.items())},
        "documents": docs,
        "rows": rows,
    }


def validate(data: dict) -> list:
    """Problems with a list, as prose lines. Empty means it holds.

    This is the half the user asked for FIRST — "to check the correct list
    properties start with a subset". A list nobody can check is a list nobody
    should measure against.
    """
    out = []
    # A DERIVED LIST IS NOT A FOREIGN LIST. 883 — inkdrill builds
    # `corpus-display-mathpix` by swapping MathPix's LaTeX into our rows, and
    # declares both the fact and the parent: `schema:
    # "inkdrill.eqlist.mathpix/1"` plus `derived_from: {list: "…/corpus-
    # display.eqlist.json", rows_in: 283949, tool: "…"}`. Refusing it on the
    # schema string alone would mean every consumer of a derived list must
    # either fork this validator or skip validation, and skipping is what
    # actually happens.
    #
    # So the schema may differ WHEN THE LIST SAYS WHAT IT CAME FROM. Every
    # other check below still runs unchanged, which is the point: the row
    # contract is what a reader depends on, and that is what is verified. A
    # list with a strange schema and no provenance is still refused.
    if data.get("schema") != SCHEMA:
        parent = (data.get("derived_from") or {}).get("list")
        if parent:
            out_note = (f"schema is {data.get('schema')!r}, derived from "
                        f"{parent!r} — row contract checked below")
            data.setdefault("_validate_notes", []).append(out_note)
        else:
            out.append(f"schema is {data.get('schema')!r}, expected "
                       f"{SCHEMA!r} (a list with another schema must declare "
                       f"`derived_from.list`)")
    rows = data.get("rows") or []
    counts = data.get("counts") or {}
    if counts.get("rows") != len(rows):
        out.append(f"counts.rows {counts.get('rows')} != {len(rows)} actual rows")

    seen, dup = {}, 0
    no_region = no_latex = 0
    stale, stale_eg = 0, None
    for r in rows:
        ident = r.get("identity") or {}
        reg = ident.get("region") or {}
        if not reg:
            no_region += 1
        else:
            k = (ident.get("document"), ident.get("page"),
                 reg.get("top_left_x"), reg.get("top_left_y"),
                 reg.get("width"), reg.get("height"))
            if k in seen:
                dup += 1
            seen[k] = 1
            if reg.get("width", 0) <= 0 or reg.get("height", 0) <= 0:
                out.append(f"{ident.get('document')} {r.get('label')}: "
                           f"zero-area region {reg}")
        if not (r.get("latex") or "").strip():
            no_latex += 1
        elif not r.get("latex_sha16"):
            out.append(f"{ident.get('document')} {r.get('label')}: LaTeX but "
                       f"no latex_sha16 — the stability field is the only way "
                       f"a stale mark is detectable")
        elif r["latex_sha16"] != latex_sha16(r["latex"]):
            stale += 1
            if stale_eg is None:
                stale_eg = (ident.get("document"), r.get("label"),
                            r["latex_sha16"], latex_sha16(r["latex"]))
    # 885 — THE HASH MUST HASH THE TEXT THAT IS IN THE ROW.
    #
    # `latex_sha16` is the change detector: same identity + different hash
    # means a mark is stale. A row whose hash describes the LaTeX it USED to
    # carry inverts that — the text changed and the detector says it did not.
    #
    # Two tools have now written a row this way. inkdrill's first MathPix swap
    # carried pdf2mmd's hash on 51,431 of 59,079 rows; the rule "recompute it"
    # was found, fixed in one writer, and did not travel to the second. A
    # 16-hex string carries no evidence of which text it hashed, so nothing
    # raised either time.
    #
    # The rule belongs HERE rather than in each writer, because this function
    # already walks every row with both the LaTeX and the hash in hand, and
    # `eqreport` refuses to build on a list that does not validate. inkdrill
    # made the point exactly: their volumes validate clean against the old
    # version *precisely because* it does not check this — a filter holding a
    # guarantee it never tests.
    if stale:
        out.append(f"{stale} row(s) carry a latex_sha16 that is not the hash "
                   f"of their own `latex` — the change detector describes text "
                   f"the row no longer holds. Set it with "
                   f"`eqlist.latex_sha16(row['latex'])`; keep any previous "
                   f"hash under its own name (e.g. latex_sha16_pdf2mmd). "
                   f"First: {stale_eg[0]} {stale_eg[1]} has {stale_eg[2]}, "
                   f"its LaTeX hashes to {stale_eg[3]}")
    if dup:
        out.append(f"{dup} row(s) share an identity (document, page, region) — "
                   f"the key is not a key on this list")
    if no_region and data.get("rows") and any(
            r.get("lane") == "pdf" for r in rows):
        out.append(f"{no_region} pdf-lane row(s) carry no region, so nothing "
                   f"can be placed or cropped for them")

    # A REGION OUTSIDE ITS OWN PAGE. `validate()` never checked this and the
    # README claimed it: 16,729 rows (6.14%) extended past the page they name,
    # one of them 11.9x the page width. Almost all of it was the page-size
    # fallback described in `page_size_for`, but the check belongs here
    # regardless — the artefact asserts the property, so the artefact tests it.
    docmap = {d.get("document"): d for d in (data.get("documents") or [])}
    outside = 0
    by_reason: dict = {}
    for r in rows:
        ident = r.get("identity") or {}
        reg = ident.get("region") or {}
        if not reg:
            continue
        w, h = page_size_for(docmap.get(ident.get("document")),
                             ident.get("page"))
        if not (w and h):
            continue
        # T-0088 -- through `region_fault`, which is also the builder's gate.
        # The test written here by hand had NO LOWER BOUND: it compared only
        # `top_left + extent` against the page, so a region 1,008 px to the
        # LEFT of the page (a journal article's EQ0041: x -1008,
        # width 861, x1 therefore -147) satisfied it. One predicate, used by
        # the writer and the reader, cannot drift apart that way.
        why = region_fault(reg, w, h)
        if why:
            outside += 1
            by_reason[why] = by_reason.get(why, 0) + 1
    if outside:
        out.append(f"{outside} region(s) are not on the page they name — a "
                   f"crop of one lands partly or wholly off the page: "
                   + "; ".join(f"{n} {k}" for k, n in
                               sorted(by_reason.items(), key=lambda kv: -kv[1])))

    # The documents a row names must be present, or the measuring side cannot
    # calibrate and the lane silently degrades into refusals.
    named = {d.get("document") for d in (data.get("documents") or [])}
    orphan = sorted({r.get("document") for r in rows} - named)
    if orphan:
        out.append(f"{len(orphan)} document(s) have rows but no entry in "
                   f"`documents`, so their full row set is unreachable for "
                   f"calibration: {', '.join(orphan[:5])}")
    for d in (data.get("documents") or []):
        ins = d.get("inputs") or {}
        for want in ("pdf", "equations_json"):
            if not ins.get(want):
                out.append(f"{d.get('document')}: no {want} — a dependency "
                           f"that is not in the file is not a dependency")
        if d.get("rows_listed", 0) > d.get("rows_in_document", 0):
            out.append(f"{d.get('document')}: lists {d['rows_listed']} rows of "
                       f"{d['rows_in_document']} in the document")
        k = d.get("rows_of_kind_in_document")
        if k is not None:
            if k > d.get("rows_in_document", 0):
                out.append(f"{d.get('document')}: calibration population {k} "
                           f"exceeds the document's {d.get('rows_in_document')} "
                           f"rows")
            if d.get("rows_listed", 0) > k:
                out.append(f"{d.get('document')}: lists {d['rows_listed']} rows "
                           f"but names only {k} to calibrate on — the listed "
                           f"rows must be inside the calibration population")
    return out


def verify_inputs(data: dict) -> list:
    """Re-hash every named input and report what moved.

    `proofs.verify`'s rule, applied to a list: a missing or changed input
    fails, rather than being read as agreement. A list whose documents have
    been rebuilt underneath it is not a list of those documents.
    """
    out = []
    for d in data.get("documents") or []:
        for name, ref in (d.get("inputs") or {}).items():
            if not ref:
                continue
            p = Path(ref["path"])
            if not p.exists():
                out.append(f"{d['document']}: {name} is gone — {p}")
                continue
            now = _sha256(p)
            if now != ref.get("sha256"):
                out.append(f"{d['document']}: {name} CHANGED since the list "
                           f"was built ({ref.get('sha256', '')[:12]} -> "
                           f"{(now or '')[:12]})")
    return out


def load(path: Path) -> dict:
    return json.load(open(path, encoding="utf-8"))

_PAGE_SIZE = re.compile(r"([\d.]+)\s*x\s*([\d.]+)\s*pts")


def page_size_pt(meta: dict) -> tuple:
    """(width, height) in points from the sidecar's `page_size`, or (0, 0).

    THE ANCHOR THE WHOLE COORDINATE STORY HANGS ON. Three systems are in play
    — PDF points y UP (pdfminer, psred), 250 dpi pixels y DOWN (MathPix
    lines.json and this file's regions), and a crop's own pixel origin — and
    no rectangle can be mapped from one to another without it. Recorded per
    row rather than assumed, because a corpus is not one page size: measured
    here, `612 x 792` sits beside `1974.86 x 1110.86`.
    """
    m = _PAGE_SIZE.search((meta or {}).get("page_size") or "")
    return (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)


def rect_pt(region: dict, page_h_pt: float) -> tuple:
    """A 250 dpi y-down region as (x0, y0, x1, y1) in PDF points, y UP.

    Exact, not approximate: the frame is declared (250/72 px per pt) and the
    only other quantity is the page height. This is why the pixel regions are
    not a lossy choice — the conversion is reversible and the list carries
    what it needs to reverse it.
    """
    if not region or not page_h_pt:
        return ()
    k = PX_PER_PT
    x0 = region["top_left_x"] / k
    x1 = (region["top_left_x"] + region["width"]) / k
    y1 = page_h_pt - region["top_left_y"] / k
    y0 = page_h_pt - (region["top_left_y"] + region["height"]) / k
    return (round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3))


#: The flat row a benchmark harness ingests. Deliberately NOT the JSON row:
#: a CSV consumer wants one table with every coordinate stated, not a nested
#: identity it has to reassemble.
CSV_FIELDS = [
    "document", "label", "page",
    "page_width_pt", "page_height_pt",
    "x0_pt", "y0_pt", "x1_pt", "y1_pt",
    "px_x", "px_y", "px_w", "px_h",
    "kind", "number", "confidence", "structural_ok", "lost_operand",
    "latex_sha16", "latex_origin", "reader_version", "pdfminer_version",
    "pdf_path", "crop_id",
    "latex",
]


def utf8_safe(text: str) -> str:
    r"""Valid UTF-8, losslessly, for a string that may hold raw filesystem bytes.

    A FILENAME IS BYTES, NOT TEXT. Eight documents in this library are named
    in Latin-1 — `NSA. Die Anatomie des m\xe4chtigsten…` — and Python carries
    those undecodable bytes as surrogates. Writing them out with
    `errors="surrogateescape"` reproduces the exact bytes, which is right for
    a path and WRONG for an exchange format: 3,934 rows of the corpus CSV were
    then not valid UTF-8, and a strict reader fails on the file rather than on
    the row.

    So the undecodable bytes are percent-encoded, which is valid UTF-8, lossless
    and standard. A consumer that needs the real path does

        os.fsdecode(urllib.parse.unquote_to_bytes(value))

    and gets the original bytes back. A consumer that only wants to read the
    file no longer has to know any of this.
    """
    if not text:
        return text or ""
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:
        from urllib.parse import quote
        raw = text.encode("utf-8", "surrogateescape")
        # Keep everything printable-ASCII and the path separators readable;
        # only the bytes that are not valid UTF-8 become %XX.
        return quote(raw, safe="/ ()[]{}.,-_+=@~!$&';:#?*")


def _axis_fault(lo: float, length: float, limit: float,
                before: str, after: str, past: str) -> str | None:
    """One axis of `region_fault`, so neither axis can be forgotten.

    THE ORDER IS THE POINT. `lo` is tested against BOTH ends before the
    extent is tested at all, because the check this replaces tested only
    `lo + length > limit` and so had no lower bound: a region 1,008 px to the
    LEFT of the page has `lo + length` well under the page width and passed.
    """
    if lo < -_TOL:
        return before
    if lo > limit + _TOL:
        return after
    if lo + length > limit + _TOL:
        return past
    return None


def region_fault(region: dict, w_pt: float, h_pt: float) -> str | None:
    """Why `region` cannot be a region of a `w_pt` x `h_pt` page, or None.

    T-0088. The region is in `PX_PER_PT`, y down from the page's top-left;
    the page is in points, because that is how every reading records it.

    It reports AT MOST ONE fault PER AXIS, named for the edge crossed, so the
    reasons group into a small countable set rather than one string per row.
    The 164 rows gemma4-ba found fall into four groups this way, and the
    largest of them -- 107 rows, 74 of them in one beamer deck -- is
    "origin above the page; extends past the right edge", which is one
    displacement, not two independent errors.

    (0, 0) FOR THE PAGE MEANS "NOT RECORDED", AND IS NOT A FAULT. A reading
    built before the per-page map existed has no page size to be judged
    against, and convicting it on a size nobody wrote down is the mistake
    `page_size_for` was created to stop: a document-level size taken from a
    book's cover put 2,760 regions "off the page" that were all inside it.
    """
    if not region or not (w_pt and h_pt):
        return None
    w = region.get("width") or 0
    h = region.get("height") or 0
    if w <= 0 or h <= 0:
        return "zero-area region"
    fx = _axis_fault(region.get("top_left_x") or 0, w, w_pt * PX_PER_PT,
                     "origin left of the page", "origin right of the page",
                     "extends past the right edge")
    fy = _axis_fault(region.get("top_left_y") or 0, h, h_pt * PX_PER_PT,
                     "origin above the page", "origin below the page",
                     "extends past the bottom edge")
    return "; ".join(f for f in (fx, fy) if f) or None


def region_overflow_pt(region: dict, w_pt: float, h_pt: float) -> float:
    """How far outside a `w_pt` x `h_pt` page `region` reaches, in POINTS.

    One number beside the reason, because the refused rows are two different
    populations and a bare cause cannot tell them apart. Measured over the
    library, 2026-11-01: of the 221 rows that merely "extend past the right
    edge", 24 overflow by under 2 pt and 92 by under 10 pt -- which is the
    BOX CONVENTION, not a misplacement (`eqglyphs.json` records it: pdfminer's
    rectangle is the font LINE BOX by height and the ADVANCE width, so a glyph
    at the right margin legitimately reaches past it) -- while 87 overflow by
    more than 50 pt, up to 5,225 pt. The rule here refuses both, because a
    region that is not on its page is not an identity; carrying the amount is
    what lets that line be moved later from data instead of from a new
    measurement.
    """
    if not region or not (w_pt and h_pt):
        return 0.0
    x0 = region.get("top_left_x") or 0
    y0 = region.get("top_left_y") or 0
    x1 = x0 + (region.get("width") or 0)
    y1 = y0 + (region.get("height") or 0)
    over = max(-x0, -y0, x1 - w_pt * PX_PER_PT, y1 - h_pt * PX_PER_PT, 0.0)
    return round(over / PX_PER_PT, 3)


def page_size_from(page_sizes: dict, w_pt: float, h_pt: float, page) -> tuple:
    """(width, height) in points for ONE page, from a per-page map plus the
    document-level fallback. The single implementation, because `build()`
    needs it from a raw `equations.json` and `page_size_for` from a built
    document entry, and two copies of this rule would drift."""
    sizes = page_sizes if isinstance(page_sizes, dict) else {}
    got = sizes.get(str(page)) if page is not None else None
    if isinstance(got, dict) and got:
        return (got.get("width_pt") or 0.0), (got.get("height_pt") or 0.0)
    return (w_pt or 0.0), (h_pt or 0.0)


def page_size_for(doc_entry: dict, page) -> tuple:
    """(width, height) in points for ONE page of a document.

    Falls back to the document-level value only when the per-page map is
    absent, which is a reading built before the map existed — never silently,
    because the fallback is what produced the 6.14% of rows that appeared to
    lie outside their own page.
    """
    d = doc_entry or {}
    return page_size_from(d.get("page_sizes") or {},
                          d.get("page_width_pt") or 0.0,
                          d.get("page_height_pt") or 0.0, page)


def csv_rows(data: dict):
    """Yield CSV_FIELDS-ordered tuples. `latex` is last because it is the only
    unbounded field, so a truncated line still loses only the LaTeX."""
    docs = {d["document"]: d for d in (data.get("documents") or [])}
    # One value for the whole list: the build is a property of the run, not of
    # a row, and repeating it per row would invite someone to vary it.
    pdfminer_version = ((data.get("built_with") or {}).get("version") or "")
    for r in data.get("rows") or []:
        d = docs.get(r.get("document")) or {}
        page = (r.get("identity") or {}).get("page")
        w, h = page_size_for(d, page)
        reg = (r.get("identity") or {}).get("region") or {}
        pts = rect_pt(reg, h)
        # EVERY string field, not a chosen few. The first attempt sanitised
        # `document` and `pdf_path` and still left 3,934 invalid rows, because
        # `crop_id` is built FROM the document name. Picking the fields by hand
        # is how one of them gets missed; the row is the unit.
        yield tuple(utf8_safe(v) if isinstance(v, str) else v for v in (
            r.get("document"), r.get("label"),
            (r.get("identity") or {}).get("page"),
            w or "", h or "",
            pts[0] if pts else "", pts[1] if pts else "",
            pts[2] if pts else "", pts[3] if pts else "",
            reg.get("top_left_x", ""), reg.get("top_left_y", ""),
            reg.get("width", ""), reg.get("height", ""),
            r.get("kind"), r.get("number") or "", r.get("confidence"),
            r.get("structural_ok"), r.get("lost_operand") or "",
            r.get("latex_sha16") or "",
            d.get("latex_origin") or "", d.get("reader_version") or "",
            pdfminer_version,
            (d.get("inputs", {}).get("pdf") or {}).get("path") or "",
            (r.get("crop") or {}).get("id") or "",
            r.get("latex") or "",
        ))
