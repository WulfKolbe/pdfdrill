"""texlines: a lines.json for a published PDF whose author's LaTeX is at hand, every character with its
ground truth.

THE TWO SIDES.
- The published PDF gives every glyph's box and the page's line grouping (pdfminer, born-digital,
  exact in points). Nothing is read by OCR.
- The author's LaTeX, recompiled with `\\tracingoutput` and SyncTeX, gives TeX's own record of what it
  set: every line box TeX built, every glyph in it with its font and slot, ligatures as their letters,
  maths switched on and off, the generated text (section and equation numbers, citation labels, the
  running head, the bibliography from the authors' own .bbl) - and from SyncTeX the source file and
  line each box was made from.

A published glyph is matched to a TeX glyph by aligning the two glyph streams in reading order (runs of
>= 3 equal characters, the TeX pages around the published one, so a float moved by a page in the
recompile is still found). Each character then carries one of four statuses:

- verified:  matched to a TeX glyph AND found, in order, in the source text of its TeX line's source
             lines - the character is the author's;
- generated: matched to a TeX glyph and NOT in the source - TeX made it (numbers, labels, citations,
             class text). It is still exact: TeX set this glyph here;
- unverified: no TeX glyph matched. The published text layer's own claim, nothing more.
- figure:    no TeX glyph, and the character is inside an included graphic (a form XObject): text
             TeX never set, so no recompile can confirm it.

The format is `texlines/1`: the lines.json shape (pages[].lines[] with id, type, region, text) plus
per-line `tex_text` (TeX's own line text, maths between $), `source_lines`, `truth` counts and
`chars[]` with each character's box, font, status, TeX font/encoding and source line.

Usage: `pdfdrill texlines <pdf>`; the author's sources are the document's `texsrc/` (or `eprint/`).
"""
from __future__ import annotations

import difflib
import gzip
import json
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path

FORMAT = "texlines/1"
DPI = 400.0
K = DPI / 72.0                      # px per pt in the written regions (MathPix's frame is 250/72)

# --------------------------------------------------------------------------- TeX's box dump

GLYPH = re.compile(r"^(\.*)\\([A-Z0-9]+)/([^ ]+) (.+)$")
BOX = re.compile(r"^(\.*)\\([hv])box\((-?[\d.]+)\+(-?[\d.]+)\)x(-?[\d.]+)")
GLUE = re.compile(r"^(\.*)\\glue(?:\(\\[a-zA-Z]+\))? (-?[\d.]+)")
MATH = re.compile(r"^(\.*)\\math(on|off)")
DISC = re.compile(r"^(\.*)\\discretionary")
LIG = re.compile(r"\(ligature ([^)]*)\)")
EXPAND = re.compile(r"^\([+-]\d+\) ")
NONGLYPH = ("\\glue", "\\kern", "\\penalty", "\\math", "\\discretionary", "\\rule", "\\mark",
            "\\write", "\\pdf", "\\special", "\\insert", "\\vadjust", "\\leaders", "\\cleaders",
            "\\xleaders", "\\localpar")

# The standard maths encodings, slot -> the Unicode character a published text layer carries.
_OML = {i: c for i, c in enumerate("ΓΔΘΛΞΠΣΥΦΨΩαβγδϵζηθικλμνξπρστυϕχψωεϑϖϱςφ")}
_OML.update({0x3A: ".", 0x3B: ",", 0x3C: "<", 0x3D: "/", 0x3E: ">", 0x3F: "⋆", 0x40: "∂", 0x60: "ℓ",
             0x7B: "ı", 0x7C: "ȷ", 0x7D: "℘"})
_OML.update({c: chr(c) for c in list(range(0x30, 0x3A)) + list(range(0x41, 0x5B)) + list(range(0x61, 0x7B))})
_OMS = {i: c for i, c in enumerate("−·×∗÷⋄±∓⊕⊖⊗⊘⊙◯∘•≍≡⊆⊇≤≥⪯⪰∼≈⊂⊃≪≫≺≻←→↑↓↔↗↘≃⇐⇒⇑⇓⇔↖↙∝′∞∈∋△▽̸ ∀∃¬∅ℜℑ⊤⊥ℵ")}
_OMS.update({0x41 + k: "𝒜ℬ𝒞𝒟ℰℱ𝒢ℋℐ𝒥𝒦ℒℳ𝒩𝒪𝒫𝒬ℛ𝒮𝒯𝒰𝒱𝒲𝒳𝒴𝒵"[k] for k in range(26)})
_OMS.update({i + 0x5B: c for i, c in enumerate("∪∩⊎∧∨⊢⊣⌊⌋⌈⌉{}⟨⟩|‖↕⇕\\≀√⨿∇∫⊔⊓⊑⊒§†‡¶♣♢♡♠")})
_OMX: dict = {}
for _c, _codes in (("(", (0x00, 0x10, 0x12, 0x20, 0x30)), (")", (0x01, 0x11, 0x13, 0x21, 0x31)),
                   ("[", (0x02, 0x14, 0x22, 0x68, 0x32)), ("]", (0x03, 0x15, 0x23, 0x69, 0x33)),
                   ("{", (0x08, 0x1A, 0x28, 0x38, 0x3A, 0x3C)), ("}", (0x09, 0x1B, 0x29, 0x39, 0x3B, 0x3D)),
                   ("|", (0x0C, 0x42)), ("∑", (0x50, 0x58)), ("∏", (0x51, 0x59)), ("∫", (0x52, 0x5A)),
                   ("∪", (0x53, 0x5B)), ("∩", (0x54, 0x5C)), ("∧", (0x56, 0x5E)), ("∨", (0x57, 0x5F)),
                   ("√", (0x70, 0x71, 0x72, 0x73, 0x74)), ("⟨", (0x0A, 0x1C, 0x2A)), ("⟩", (0x0B, 0x1D, 0x2B))):
    for _k in _codes:
        _OMX[_k] = _c
CM = {"OML": _OML, "OMS": _OMS, "LMS": _OMS, "OMX": _OMX, "LMX": _OMX}


def decode(enc: str, s: str) -> str:
    """the text of one glyph line's character part: a ligature's letters, a maths slot's Unicode, or
    U+FFFD + encoding:slot when no table holds it"""
    s = EXPAND.sub("", s)
    m = LIG.search(s)
    if m:
        return m.group(1)
    s = s.strip()
    n = None
    if s.startswith("^^") and len(s) == 4 and all(c in "0123456789abcdef" for c in s[2:]):
        n = int(s[2:], 16)
    elif s.startswith("^^") and len(s) == 3:
        n = (ord(s[2]) - 64) % 128
    elif len(s) == 1 and (ord(s) > 127 or enc in CM):
        n = ord(s)
    if n is None:
        return s
    if enc in CM:
        return CM[enc].get(n) or ("\ufffd%s:%02x" % (enc, n))
    return chr(n) if 32 <= n < 127 else "\ufffd%s:%02x" % (enc, n)


def shipped_pages(log_text: str) -> list[list[str]]:
    """each shipped page's box dump: the lines after `Completed box being shipped out [..]` up to the
    first line that is not part of the dump (an Underfull/Overfull report prints a box of its own
    after it, which is not the page)"""
    pages, cur = [], None
    lines = log_text.split("\n")
    k = 0
    while k < len(lines):
        line = lines[k]
        k += 1
        if line.startswith("Completed box being shipped out ["):
            cur = []
            pages.append(cur)
            continue
        if cur is None:
            continue
        if _RAW_NL.match(line) and k < len(lines) and lines[k] == "":
            # slot 10 printed raw: the log shows the glyph line, a line break, an empty line
            # (OMS's ⊗ in math-ph/0212032 ended the page's dump there)
            cur.append(line + "^^0a")
            k += 1
            continue
        if line.startswith("\\") or line.startswith("."):
            cur.append(line)
        else:
            cur = None
    return pages


_RAW_NL = re.compile(r"^\.*\\[A-Z0-9]+/\S+ $")


def parse_page(dump: list[str]) -> tuple[list[dict], list[dict]]:
    """(boxes in dump order, lines). A LINE is an hbox holding glyphs directly and not inside another
    such hbox: a page's or a column's hbox holds none directly, a fraction's hboxes sit inside their
    line. Each line's items are its glyphs (nested boxes flattened), word spaces and maths switches."""
    root = {"kind": "v", "items": [], "kids": [], "d": -1, "dims": None}
    boxes: list[dict] = []
    stack = [root]
    disc_depth = None
    for raw in dump:
        d0 = len(raw) - len(raw.lstrip("."))
        if disc_depth is not None:
            if d0 > disc_depth:
                continue
            disc_depth = None
        if DISC.match(raw):
            disc_depth = d0
            continue
        while len(stack) > 1 and stack[-1]["d"] >= d0:
            stack.pop()
        node = stack[-1]
        m = BOX.match(raw)
        if m:
            b = {"kind": m.group(2), "items": [], "kids": [], "d": d0, "index": len(boxes),
                 "dims": (float(m.group(3)), float(m.group(4)), float(m.group(5)))}
            boxes.append(b)
            node["kids"].append(b)
            node["items"].append(("box", b))
            stack.append(b)
            continue
        body = raw.lstrip(".")
        g = GLYPH.match(raw)
        if g and not body.startswith(NONGLYPH):
            node["items"].append(("g", g.group(2), g.group(3), decode(g.group(2), g.group(4))))
            continue
        m = GLUE.match(raw)
        if m and float(m.group(2)) > 1.0:
            node["items"].append(("s",))
            continue
        m = MATH.match(raw)
        if m:
            node["items"].append(("m", m.group(2)))
    lines: list[dict] = []

    def flat(b):
        out = []
        for it in b["items"]:
            out.extend(flat(it[1]) if it[0] == "box" else [it])
        return out

    def inner(b):
        out = [b["index"]]
        for k in b["kids"]:
            out.extend(inner(k))
        return out

    def walk(b):
        if b["kind"] == "h" and any(it[0] == "g" for it in b["items"]):
            lines.append({"box": b["index"], "boxes": inner(b), "items": flat(b)})
            return
        for k in b["kids"]:
            walk(k)
    walk(root)
    return boxes, lines


def line_text(items) -> str:
    """TeX's line as text: glyphs, one space per word glue, maths between $"""
    t, last = [], None
    for it in items:
        if it[0] == "g":
            t.append(it[3])
            last = "g"
        elif it[0] == "s" and last != "s":
            t.append(" ")
            last = "s"
        elif it[0] == "m":
            t.append("$")
            last = "m"
    return "".join(t).strip()

# --------------------------------------------------------------------------- SyncTeX


def read_synctex(path: Path) -> tuple[dict, dict]:
    """({tag: input file}, {page: [records]}): ("box", kind, tag, line, (H, D, W), opens) for every box
    record ( [ h v - `opens` False for a void box, which has no closing record -, ("close",) for ) ],
    ("rec", c, tag, line, None) for x k g $"""
    inputs: dict = {}
    pages: dict = {}
    cur = None
    opener = gzip.open if str(path).endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.rstrip("\n")
            if line.startswith("Input:"):
                _, tag, f = line.split(":", 2)
                inputs[int(tag)] = f
                continue
            if line.startswith("{"):
                cur = pages.setdefault(int(line[1:]), [])
                continue
            if line.startswith("}"):
                cur = None
                continue
            if cur is None or not line:
                continue
            c = line[0]
            if c in ")]":
                cur.append(("close",))
                continue
            m = re.match(r".(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+),(-?\d+))?", line)
            if not m:
                continue
            if c in "([hv":
                kind = "h" if c in "(h" else "v"
                W, H, D = (int(m[5]), int(m[6]), int(m[7])) if m[5] else (0, 0, 0)
                cur.append(("box", kind, int(m[1]), int(m[2]), (H, D, W), c in "(["))
            elif c in "xkg$":
                cur.append(("rec", c, int(m[1]), int(m[2]), None))
    return inputs, pages


def box_sources(boxes: list[dict], records: list) -> dict:
    """dump box index -> SyncTeX box index, the two box sequences zipped by kind and size. SyncTeX writes
    one record per box the dump prints, in the same order; sizes agree to TeX's printing precision, so
    the zip runs over a difflib alignment of rounded sizes, not over the raw order"""
    def key_d(b):
        h, d, w = b["dims"]
        return (b["kind"], round(h * 8), round(d * 8), round(w * 8))

    def key_s(r):
        H, D, W = r[4]
        return (r[1], round(H / 8192), round(D / 8192), round(W / 8192))
    srec = [r for r in records if r[0] == "box"]
    a = [key_d(b) for b in boxes]
    s = [key_s(r) for r in srec]
    out = {}
    sm = difflib.SequenceMatcher(None, a, s, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                if a[i1 + k][0] == s[j1 + k][0]:
                    out[i1 + k] = j1 + k
    return out


def box_records(records: list) -> tuple[list, dict]:
    """(the box records in order, {box index: [(tag, line) of the x/k/g/$ records directly inside it]})"""
    boxes, own, stack = [], {}, []
    for r in records:
        if r[0] == "box":
            boxes.append(r)
            if r[5]:
                stack.append(len(boxes) - 1)
        elif r[0] == "close":
            if stack:
                stack.pop()
        elif stack:
            own.setdefault(stack[-1], []).append((r[2], r[3]))
    return boxes, own


# --------------------------------------------------------------------------- compile


def main_tex(src: Path) -> Path | None:
    """the root file: the .tex with \\documentclass and \\begin{document}; of several, a conventional
    name (ms, main, paper) first, then the largest"""
    cands = []
    for p in sorted(src.rglob("*.tex")):
        try:
            t = p.read_text(errors="replace")
        except OSError:
            continue
        if re.search(r"^[^%\n]*\\documentclass", t, re.M) and "\\begin{document}" in t:
            cands.append(p)
    if not cands:
        return None
    pref = [p for p in cands if p.stem.lower() in ("ms", "main", "paper", "article")]
    return (pref or sorted(cands, key=lambda p: -p.stat().st_size))[0]


def _engine(root: Path) -> str:
    t = root.read_text(errors="replace")
    return "xelatex" if re.search(r"^[^%\n]*\\usepackage(\[[^\]]*\])?\{(fontspec|unicode-math)\}", t, re.M) else "pdflatex"


def compile_traced(src: Path, work: Path, timeout: int = 300) -> dict:
    """copy the sources into `work`, compile twice to settle the cross-references (bibtex only where
    the .bib files exist and the authors shipped no .bbl - a shipped .bbl IS the bibliography, and
    running bibtex without its .bib overwrites it with an empty one), then a third, traced pass with
    SyncTeX. Returns {log, synctex, pdf, engine, main} or {error}."""
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(src, work)
    root = main_tex(work)
    if root is None:
        return {"error": "no root .tex with \\documentclass and \\begin{document} in the sources"}
    rel = root.relative_to(work)
    cwd = root.parent
    stem = root.stem
    engine = _engine(root)
    env = dict(os.environ, max_print_line="1000000", error_line="254", half_error_line="238")
    env.setdefault("TMPDIR", str(work))

    def run(args):
        return subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True,
                              errors="replace", timeout=timeout)
    base = [engine, "-interaction=nonstopmode", "-file-line-error"]
    run(base + ["-draftmode" if engine == "pdflatex" else "-no-pdf", root.name])
    shipped_bbl = (cwd / f"{stem}.bbl").exists() or (src / rel.parent / f"{stem}.bbl").exists()
    if not shipped_bbl:
        aux = (cwd / f"{stem}.aux").read_text(errors="replace") if (cwd / f"{stem}.aux").exists() else ""
        bibs = [b.strip() for m in re.finditer(r"\\bibdata\{([^}]*)\}", aux) for b in m.group(1).split(",")]
        if bibs and all((cwd / (b if b.endswith(".bib") else b + ".bib")).exists() for b in bibs):
            run(["bibtex", stem])
    run(base + ["-draftmode" if engine == "pdflatex" else "-no-pdf", root.name])
    traced = ("\\showboxdepth=100000 \\showboxbreadth=100000 \\tracingoutput=1 \\tracingonline=0 "
              "\\input{%s}" % root.name)
    run(base + ["-synctex=1", "-jobname=" + stem, traced])
    log, syn, pdf = cwd / f"{stem}.log", cwd / f"{stem}.synctex.gz", cwd / f"{stem}.pdf"
    if not log.exists() or not pdf.exists():
        return {"error": f"{engine} produced no PDF from {rel}", "log": str(log)}
    return {"log": log, "synctex": syn if syn.exists() else None, "pdf": pdf, "engine": engine,
            "main": str(rel)}

# --------------------------------------------------------------------------- the TeX side as one stream


def tex_document(log: Path, syn: Path | None, work: Path) -> list[dict]:
    """every TeX line of the recompile, page by page: {page, id, text, items, source (file, line),
    sources (the candidate source lines inside the box)}"""
    pages = shipped_pages(log.read_text(encoding="latin-1"))
    inputs, srec = read_synctex(syn) if syn else ({}, {})
    out = []
    for pno, dump in enumerate(pages, start=1):
        boxes, lines = parse_page(dump)
        recs = srec.get(pno, [])
        zipped = box_sources(boxes, recs) if recs else {}
        sboxes, own = box_records(recs)

        def name(tag):
            f = inputs.get(tag)
            if not f:
                return None
            r = os.path.relpath(os.path.normpath(f), work)
            return None if r.startswith("..") else r
        for i, L in enumerate(lines):
            src = None
            j = zipped.get(L["box"])
            if j is not None and name(sboxes[j][2]):
                src = {"file": name(sboxes[j][2]), "line": sboxes[j][3]}
            cands = set()
            for b in L["boxes"]:
                jb = zipped.get(b)
                if jb is None:
                    continue
                cands.add((sboxes[jb][2], sboxes[jb][3]))
                cands.update(own.get(jb, []))
            out.append({"page": pno, "id": "t%dl%d" % (pno, i), "text": line_text(L["items"]),
                        "items": L["items"], "source": src,
                        "sources": sorted({(name(t), l) for t, l in cands if name(t)})})
    return out

# --------------------------------------------------------------------------- the published side


def published_pages(pdf: Path) -> list[dict]:
    """pdfminer's lines and characters, page by page"""
    from pdfdrill_pdfminer.high_level import extract_pages
    from pdfdrill_pdfminer.layout import LAParams, LTChar, LTContainer, LTFigure, LTTextLine
    out = []
    for page in extract_pages(str(pdf), laparams=LAParams()):
        lines, chars = [], []

        def walk(o, lid, fig):
            # inside an LTFigure: a form XObject, i.e. an included PDF graphic - text TeX never set
            fig = fig or isinstance(o, LTFigure)
            if isinstance(o, LTTextLine):
                lid = len(lines)
                lines.append(o)
            if isinstance(o, LTChar):
                chars.append((o, lid, fig))
            elif isinstance(o, LTContainer):
                for c in o:
                    walk(c, lid, fig)
        walk(page, None, False)
        out.append({"page": len(out) + 1, "width": page.width, "height": page.height,
                    "lines": lines, "chars": chars})
    return out

# --------------------------------------------------------------------------- alignment


_CID = re.compile(r"\(cid:(\d+)\)")
_SLOT = re.compile(r"\ufffd[A-Z0-9]+:([0-9a-f]{2})")


#: a published maths font -> its encoding's table, so a glyph the text layer gives only as (cid:N) reads
#: as the same character TeX's slot decodes to (CMEX10's (cid:12) is OMX 0x0C, the extensible |)
_FONT_ENC = (("CMEX", "OMX"), ("LMMATHEXTENSION", "LMX"), ("TXEX", "OMX"), ("NTXEX", "OMX"),
             ("PXEX", "OMX"), ("CMSY", "OMS"), ("LMMATHSYMBOLS", "LMS"), ("CMMI", "OML"),
             ("LMMATHITALIC", "OML"))


def cid_text(t: str, font: str) -> str | None:
    """the character a (cid:N) glyph of a Computer/Latin Modern maths font stands for, or None"""
    m = _CID.fullmatch(t)
    if not m:
        return None
    f = font.split("+")[-1].upper().replace("-", "")
    for pre, enc in _FONT_ENC:
        if f.startswith(pre):
            return CM[enc].get(int(m.group(1)))
    return None


def keys_of(t: str, font: str = "") -> list[str]:
    """comparison keys of one glyph's text: NFKC, lowercase, one key per character, whitespace dropped;
    an unmapped glyph is its slot number on both sides ((cid:N) published, U+FFFD ENC:xx in TeX)"""
    m = _CID.fullmatch(t)
    if m:
        c = cid_text(t, font)
        if c:
            return keys_of(c)
        return ["#%d" % int(m.group(1))]
    m = _SLOT.fullmatch(t)
    if m:
        return ["#%d" % int(m.group(1), 16)]
    t = unicodedata.normalize("NFKC", t).lower()
    return [_FOLD.get(c, c) for c in t if not c.isspace()]


#: one letter in two Unicode forms: a text layer writes \\varphi as ϕ where TeX's table says φ
_FOLD = {"ϕ": "φ", "ϵ": "ε", "ϑ": "θ", "ϖ": "π", "ϱ": "ρ", "ς": "σ", "∘": "◦", "ℓ": "l"}


# --------------------------------------------------------------------------- glyph names


_DUP = re.compile(rb"dup (\d+) */([^\s/]+) put")
#: a variant's name: the glyph's name plus a size or style suffix (newtx's summationtext.1)
_VARIANT = re.compile(r"(\.\w+|text|display|big+|Big+|med|small|large|tall|ext)+$")
#: the Adobe Glyph List names two Greek capitals by their symbol twins; a TeX slot means the letter
_GREEK = {"\u2206": "\u0394", "\u2126": "\u03a9"}


def font_glyph_names(pdf: Path) -> dict:
    """{base font name (no subset tag): {code: glyph name}} from every embedded Type 1 program's own
    Encoding. A TeX slot no table of ours names (newtx's LMX 0xcd) is that code in this font
    (`summationtext.1`); the published PDF carries the font TeX set it in."""
    from pdfdrill_pdfminer.pdfdocument import PDFDocument
    from pdfdrill_pdfminer.pdfparser import PDFParser
    from pdfdrill_pdfminer.pdftypes import resolve1
    out: dict = {}
    with open(pdf, "rb") as fh:
        doc = PDFDocument(PDFParser(fh))
        for xref in doc.xrefs:
            for oid in xref.get_objids():
                try:
                    o = resolve1(doc.getobj(oid))
                    if not (isinstance(o, dict) and "FontDescriptor" in o and "BaseFont" in o):
                        continue
                    fd = resolve1(o["FontDescriptor"])
                    ff = resolve1(fd.get("FontFile")) if isinstance(fd, dict) else None
                    if ff is None:
                        continue
                    names = {int(m.group(1)): m.group(2).decode("latin-1")
                             for m in _DUP.finditer(ff.get_data())}
                    if names:
                        base = str(resolve1(o["BaseFont"])).lstrip("/'").rstrip("'").split("+")[-1]
                        out.setdefault(base, {}).update(names)
                except Exception:                            # noqa: BLE001
                    continue
    return out


def glyph_char(name: str) -> str | None:
    """the character a glyph name stands for (Adobe Glyph List), its variant suffixes dropped"""
    from pdfdrill_pdfminer.glyphlist import glyphname2unicode as agl
    for n in (name, name.split(".")[0], _VARIANT.sub("", name)):
        if n in agl:
            c = agl[n]
            return _GREEK.get(c, c)
        m = re.fullmatch(r"uni([0-9A-F]{4})", n)
        if m:
            return chr(int(m.group(1), 16))
    return None


def name_unnamed_slots(P: dict, tex: list[dict], match: dict, names: dict) -> int:
    """give a matched TeX glyph at an unnamed slot the character its glyph name in the published font
    says; returns how many were named. The glyph is TeX's own and the name is the font's, so the
    character is no longer the text layer's claim."""
    n = 0
    for i, (li, gi) in match.items():
        items = tex[li]["items"]
        gix = [k for k, it in enumerate(items) if it[0] == "g"][gi]
        g = items[gix]
        m = _SLOT.fullmatch(g[3])
        if not m:
            continue
        font = P["chars"][i][0].fontname.split("+")[-1]
        name = names.get(font, {}).get(int(m.group(1), 16))
        c = glyph_char(name) if name else None
        if c:
            items[gix] = (g[0], g[1], g[2], c)
            n += 1
    return n


def best_tex_page(pk: list[str], tex: list[dict], default: int) -> int:
    """the recompile's page sharing the most 6-character runs with the published page's keys: a
    published page is not always the same page of the recompile (a different class file, a later
    arXiv version - 1611.03955's page 10 is TeX's 11-12)"""
    def grams(keys):
        s = "".join(k for k in keys if len(k) == 1)
        return {s[i:i + 6] for i in range(0, max(0, len(s) - 5))}
    want = grams(pk)
    if not want:
        return default
    per: dict = {}
    for L in tex:
        per.setdefault(L["page"], []).extend(k for it in L["items"] if it[0] == "g" for k in keys_of(it[3]))
    best = max(per, key=lambda p: (len(want & grams(per[p])), -abs(p - default)), default=default)
    return best if want & grams(per.get(best, [])) else default


def align_page(pub: dict, tex: list[dict], window: int = 1) -> dict:
    """published char index -> (tex line index, glyph index within its line), for one published page,
    against the TeX lines of the recompile's pages page-window .. page+window"""
    pk, pown = [], []
    for i, (c, _, fig) in enumerate(pub["chars"]):
        if fig:
            continue                          # an included graphic's text: TeX never set it
        for k in keys_of(c.get_text(), c.fontname):
            pk.append(k)
            pown.append(i)
    centre = best_tex_page(pk, tex, pub["page"])
    lo, hi = centre - window, centre + window
    tk, town = [], []
    for li, L in enumerate(tex):
        if not (lo <= L["page"] <= hi):
            continue
        gi = 0
        for it in L["items"]:
            if it[0] != "g":
                continue
            for k in keys_of(it[3]):
                tk.append(k)
                town.append((li, gi))
            gi += 1
    match: dict = {}
    sm = difflib.SequenceMatcher(None, pk, tk, autojunk=False)
    ops = sm.get_opcodes()

    def long_equal(o):
        return o is not None and o[0] == "equal" and o[2] - o[1] >= 3
    for n, (op, i1, i2, j1, j2) in enumerate(ops):
        prev = ops[n - 1] if n else None
        nxt = ops[n + 1] if n + 1 < len(ops) else None
        if op == "equal" and (i2 - i1 >= 3 or (long_equal(prev) and long_equal(nxt))):
            pairs = range(i2 - i1)
        elif op == "replace" and i2 - i1 == j2 - j1 <= 3 and long_equal(prev) and long_equal(nxt):
            # a SUBSTITUTION between two runs: the text layer's д for TeX's g, (cid:12) for the
            # extensible |. Paired in order; the character's text becomes TeX's. Only letter for
            # letter, or a glyph the text layer could not name: anything else is maths TeX set in
            # another order, and 0806.1585 p14 had { rewritten as }, and | as 2, as ∈, as 𝒞
            pairs = [k for k in range(i2 - i1)
                     if pk[i1 + k].startswith("#") or tk[j1 + k].startswith("#")      # an unnamed slot
                     or (pk[i1 + k].isalpha() and tk[j1 + k].isalpha())]
        else:
            continue
        for k in pairs:
            match.setdefault(pown[i1 + k], town[j1 + k])
    # MOVED TEXT: what is left on both sides, runs >= 6, the longest first and again until none is left.
    # One order-preserving alignment of the leftovers matched pieces for one order only: on
    # 2105.00377 p3 "Instead, the edges" (the end of a TeX line the text layer splits off) and
    # "mentary relation" stayed unmatched although both are in TeX's lines.
    left_p = [k for k in range(len(pk)) if pown[k] not in match]
    used = set(match.values())
    left_t = [k for k in range(len(tk)) if town[k] not in used]
    while left_p and left_t:
        a_seq, b_seq = [pk[k] for k in left_p], [tk[k] for k in left_t]
        b = difflib.SequenceMatcher(None, a_seq, b_seq, autojunk=False).find_longest_match(
            0, len(a_seq), 0, len(b_seq))
        if b.size < 6:
            break
        for k in range(b.size):
            match.setdefault(pown[left_p[b.a + k]], town[left_t[b.b + k]])
        del left_p[b.a:b.a + b.size]
        del left_t[b.b:b.b + b.size]
    _align_rows(pub, pk, pown, tk, town, match)
    return match


def _align_rows(pub, pk, pown, tk, town, match) -> None:
    """SHORT PIECES ON A ROW. A formula row reaches the text layer in fragments ("where (f (", then
    "·, k))" elsewhere in pdfminer's order), each shorter than the leftover pass's 6. A published
    line's unmatched characters are aligned here only against the TeX lines that matched characters
    on the same visual row belong to, so runs of 2 are safe. 0806.1585 p14: 97 characters left
    after the page-wide passes."""
    chars = pub["chars"]
    used = set(match.values())
    rows: dict = {}
    for k, i in enumerate(pown):
        if i not in match and chars[i][1] is not None:
            rows.setdefault(chars[i][1], []).append(k)
    for lid, ks in rows.items():
        y0 = min(chars[pown[k]][0].y0 for k in ks)
        y1 = max(chars[pown[k]][0].y1 for k in ks)
        mid = (y0 + y1) / 2
        lines = {match[i][0] for i, (c, _, _f) in enumerate(chars)
                 if i in match and c.y0 <= mid <= c.y1}
        if not lines:
            continue
        tks = [j for j in range(len(tk)) if town[j][0] in lines and town[j] not in used]
        a_seq, b_seq = [pk[k] for k in ks], [tk[j] for j in tks]
        for blk in difflib.SequenceMatcher(None, a_seq, b_seq, autojunk=False).get_matching_blocks():
            if blk.size >= 2:
                for n in range(blk.size):
                    t = town[tks[blk.b + n]]
                    if t not in used and pown[ks[blk.a + n]] not in match:
                        match[pown[ks[blk.a + n]]] = t
                        used.add(t)

# --------------------------------------------------------------------------- source verification


def _macros() -> dict:
    """the maths macros whose glyph a text layer carries as one character: the Greek letters by their
    Unicode names, and the common operators and relations"""
    out = {}
    for cp in list(range(0x391, 0x3AA)) + list(range(0x3B1, 0x3CA)):
        n = unicodedata.name(chr(cp), "")
        if not n:
            continue                                  # U+03A2 is unassigned
        w = n.split()[-1].lower()
        out[w.capitalize() if "CAPITAL" in n else w] = chr(cp)
    out.update({"epsilon": "ϵ", "varepsilon": "ε", "phi": "ϕ", "varphi": "φ", "vartheta": "ϑ", "varrho": "ϱ",
                "varpi": "ϖ", "varsigma": "ς", "forall": "∀", "exists": "∃", "in": "∈", "notin": "∉", "ni": "∋",
                "sum": "∑", "prod": "∏", "int": "∫", "oint": "∮", "partial": "∂", "nabla": "∇", "infty": "∞",
                "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠", "approx": "≈", "sim": "∼",
                "simeq": "≃", "equiv": "≡", "propto": "∝", "cdot": "·", "cdots": "⋯", "ldots": "…", "dots": "…",
                "times": "×", "div": "÷", "pm": "±", "mp": "∓", "circ": "∘", "bullet": "•", "ast": "∗",
                "star": "⋆", "cup": "∪", "cap": "∩", "subset": "⊂", "supset": "⊃", "subseteq": "⊆",
                "supseteq": "⊇", "wedge": "∧", "land": "∧", "vee": "∨", "lor": "∨", "neg": "¬", "lnot": "¬",
                "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒", "Leftarrow": "⇐",
                "leftrightarrow": "↔", "Leftrightarrow": "⇔", "mapsto": "↦", "langle": "⟨", "rangle": "⟩",
                "lfloor": "⌊", "rfloor": "⌋", "lceil": "⌈", "rceil": "⌉", "mid": "|", "vert": "|",
                "Vert": "‖", "emptyset": "∅", "ell": "ℓ", "hbar": "ℏ", "prime": "′", "perp": "⊥",
                "oplus": "⊕", "otimes": "⊗", "sqrt": "√", "ll": "≪", "gg": "≫", "aleph": "ℵ", "Re": "ℜ",
                "Im": "ℑ", "wp": "℘", "angle": "∠", "triangle": "△", "setminus": "∖", "backslash": "\\"})
    return out


_MACRO = _macros()


def author_expander(texsrc: Path):
    """(expand(text) -> text, what it is) from eqlists' author_defs (folder_definitions + expand_span),
    imported from an export of eqlists main (tools/eqlists_export.sh, or $PDFDRILL_EQLISTS naming the
    folder that holds scripts/author_defs.py); (None, "off: ...") without one. The author's own
    \\newcommand and \\def are what a display is written in: without them `\\Hilbert` is never found
    as the ℋ TeX set (0806.1585 p14)."""
    import importlib
    import sys as _sys
    here = Path(__file__).resolve().parents[2]
    cands = [os.environ.get("PDFDRILL_EQLISTS", ""), str(here / "work" / "run-files" / "eqlists-main")]
    for c in cands:
        if c and (Path(c) / "scripts" / "author_defs.py").is_file():
            sp = str(Path(c) / "scripts")
            if sp not in _sys.path:
                _sys.path.insert(0, sp)
            try:
                ad = importlib.import_module("author_defs")
                defs = ad.folder_definitions(texsrc)
            except Exception as exc:                       # noqa: BLE001 - optional, never fatal
                return None, f"off: author_defs failed ({type(exc).__name__}: {exc})"
            tag = (Path(c) / "EXPORT.txt").read_text().split(" ")[0] if (Path(c) / "EXPORT.txt").is_file() else "?"
            return (lambda t: ad.expand_span(t, defs, depth=10)), f"eqlists author_defs {tag}, {len(defs)} definitions"
    return None, "off: no export of eqlists main (tools/eqlists_export.sh)"


_CLOSES = re.compile(r"\$\$|\\\]|\\end\{(equation|align|gather|multline|eqnarray|flalign|alignat)\*?\}")
_OPENS = re.compile(r"\$\$|\\\[|\\begin\{(equation|align|gather|multline|eqnarray|flalign|alignat)\*?\}")


def _opens_here(line: str) -> bool:
    """the line opens a display itself: \\[ or \\begin{equation...}, or $$ twice (one $$ alone closes)"""
    return line.count("$$") >= 2 or bool(re.search(
        r"\\\[|\\begin\{(equation|align|gather|multline|eqnarray|flalign|alignat)\*?\}", line))


class _Sources:
    def __init__(self, work: Path, expand=None):
        self.work = work
        self.cache: dict = {}
        self.expand = expand
        self.ecache: dict = {}

    def expanded(self, f: str, n: int) -> str:
        """source line n of f with the author's macros expanded (the line alone: a use cut at its edge
        stays as written); comments dropped first"""
        k = (f, n)
        if k not in self.ecache:
            t = re.sub(r"(?<!\\)((?:\\\\)*)%.*", r"\1", self.lines(f)[n - 1])
            if self.expand:
                try:
                    t = self.expand(t)
                except Exception:                          # noqa: BLE001
                    pass
            self.ecache[k] = t
        return self.ecache[k]

    def lines(self, f: str) -> list[str]:
        if f not in self.cache:
            try:
                self.cache[f] = (self.work / f).read_text(encoding="utf-8", errors="replace").split("\n")
            except OSError:
                self.cache[f] = []
        return self.cache[f]

    def text(self, refs) -> tuple[str, list]:
        """(text, owners): the source lines l-2 .. l+1 of every ref, comments dropped, maths macros as the
        characters they set (\\rho -> ρ), so a typeset ρ is found in the source that wrote it; every
        other macro name, TeX's grouping and script markup and all white space removed, as the typeset
        glyph stream has none of them (`\\frac{a_{i1}}{r_{i1}}` is `ai1ri1`). owners[k] is the
        (file, line) character k came from."""
        want = []
        for f, l in refs:
            L = self.lines(f)
            if L and 0 < l <= len(L):
                lo = max(1, l - 2)
                # SyncTeX names a display by its LAST line: reach back to the line that opens it
                # (0806.1585's display runs 1070-1073 and is named 1073)
                if any(_CLOSES.search(L[n - 1]) for n in range(max(1, l - 1), min(len(L), l + 1) + 1)) \
                        and not _opens_here(L[l - 1]):             # opened on its own line: nothing above
                    for n in range(l - 1, max(0, l - 40), -1):
                        if _OPENS.search(L[n - 1]):
                            lo = min(lo, n)
                            break
                want.extend((f, n) for n in range(lo, l + 2) if n <= len(L))
        text, owners = [], []
        for f, n in dict.fromkeys(want):
            t = self.expanded(f, n)
            # \\mathcal{H} is set from OMS's script slots: the character TeX's glyph decodes to
            t = re.sub(r"\\mathcal\s*\{?\s*([A-Z])\s*\}?", lambda m: _OMS[ord(m.group(1))], t)
            t = re.sub(r"\\([A-Za-z]+)", lambda m: _MACRO.get(m.group(1), ""), t)
            t = re.sub(r"\\(.)", r"\1", t)                 # \{ \% \& \$ \, : the character or nothing
            t = "".join(_FOLD.get(c, c) for c in re.sub(r"[\s{}_^$~&]", "", t).lower())
            text.append(t)
            owners.extend([(f, n)] * len(t))
        return "".join(text), owners

# --------------------------------------------------------------------------- the document


def _verify_line(L: dict, refs, srcs) -> tuple[dict, float]:
    """({glyph index: (file, line)} of the TeX line's glyphs found in the source text of refs, share of
    its letters found)"""
    hay, howner = srcs.text(refs)
    seq, own_ = [], []
    glyphs = [it for it in L["items"] if it[0] == "g"]
    for gi, g in enumerate(glyphs):
        # the source writes TeX's minus and asterisk as - and *
        n = unicodedata.normalize("NFKC", g[3]).lower().replace("−", "-").replace("∗", "*")
        if not n.strip() or n.startswith("\ufffd"):
            continue
        for ch_ in n:
            seq.append(ch_)
            own_.append(gi)
    hit: dict = {}                       # glyph index -> (file, line) it was found in
    if seq and hay:
        for b in difflib.SequenceMatcher(None, seq, hay, autojunk=False).get_matching_blocks():
            if b.size >= 2:
                for k in range(b.size):
                    hit.setdefault(own_[b.a + k], howner[b.b + k])
            elif b.size == 1:
                g = glyphs[own_[b.a]]
                # alone: a maths character (\\rho), or a letter of a maths font - a sum's
                # upper limit is set before the sum, so TeX's order is not the source's
                if not seq[b.a].isascii() or (g[1] in CM and seq[b.a].isalpha()):
                    hit.setdefault(own_[b.a], howner[b.b])
    letters = [gi for gi, g in enumerate(glyphs) if g[3].isalpha()]
    share = (sum(1 for gi in letters if gi in hit) / len(letters)) if letters else 1.0
    if share < 0.5:
        # SCRIPTS IN TEX'S ORDER. TeX sets a superscript before its subscript; the author may write
        # the subscript first (1904.01966: V_{~\mu}^{r}), and a display of such pairs keeps no run
        # of two. When every maths-font glyph of the line is in its source window, as often as it
        # occurs there, they are the author's - in another order. Text glyphs still need a run.
        want = [gi for gi, g in enumerate(glyphs) if gi not in hit and g[1] in CM
                and not g[3].startswith("\ufffd")]
        free: dict = {}
        for k, ch_ in enumerate(hay):
            free.setdefault(ch_, []).append(k)
        trial = {}
        for gi in want:
            n = unicodedata.normalize("NFKC", glyphs[gi][3]).lower()
            spots = free.get(n) if len(n) == 1 else None
            if not spots:
                trial = None
                break
            trial[gi] = howner[spots.pop(0)]
        if trial:
            hit.update(trial)
            share = (sum(1 for gi in letters if gi in hit) / len(letters)) if letters else 1.0
    if share >= 0.5:
        # A maths glyph TeX sets out of the source's order - a limit above its sum, the
        # pieces of an extensible delimiter (five glyphs for one \\left|) - counts when its
        # character is in the line's source at all. Not text glyphs: a generated "3" would
        # find a "3" somewhere.
        for gi, g in enumerate(glyphs):
            n = unicodedata.normalize("NFKC", g[3]).lower().replace("−", "-")
            if gi not in hit and g[1] in CM and not g[3].startswith("\ufffd") and n and n in hay:
                hit[gi] = howner[hay.index(n)]
    return hit, share


def _region(x0, y0, x1, y1, H):
    return {"top_left_x": round(x0 * K), "top_left_y": round((H - y1) * K),
            "width": max(1, round((x1 - x0) * K)), "height": max(1, round((y1 - y0) * K))}


def build(pdf: Path, src: Path, work: Path, doc_id: str, pages: list[int] | None = None) -> dict:
    """the texlines/1 document for `pdf` from the sources in `src`, compiling in `work`"""
    comp = compile_traced(src, work)
    if "error" in comp:
        return {"error": comp["error"]}
    cwd = comp["log"].parent
    tex = tex_document(comp["log"], comp["synctex"], cwd)
    expand, macros = author_expander(cwd)
    srcs = _Sources(cwd, expand)
    pub = published_pages(pdf)
    try:
        names = font_glyph_names(pdf)
    except Exception:                                        # noqa: BLE001
        names = {}
    out_pages = []
    for P in pub:
        if pages and P["page"] not in pages:
            continue
        match = align_page(P, tex)
        name_unnamed_slots(P, tex, match, names)
        H = P["height"]
        by_line: dict = {}
        for i, (c, lid, fig) in enumerate(P["chars"]):
            t = c.get_text()
            ch = {"text": t, "font": c.fontname.split("+")[-1], "region": _region(c.x0, c.y0, c.x1, c.y1, H)}
            if fig:
                ch["in_figure"] = True
            m = _CID.fullmatch(t)
            if m:
                ch["text"] = cid_text(t, c.fontname) or "\ufffd"
                ch["cid"] = int(m.group(1))
            if i in match:
                li, gi = match[i]
                L = tex[li]
                g = [it for it in L["items"] if it[0] == "g"][gi]
                ch["tex"] = {"line": L["id"], "enc": g[1], "font": g[2], "text": g[3]}
                ch["tex_ix"] = (li, gi)
                if not g[3].startswith("\ufffd") and keys_of(g[3]) != keys_of(ch["text"]) \
                        and unicodedata.normalize("NFKC", g[3]) != unicodedata.normalize("NFKC", ch["text"]):
                    ch["published_text"] = ch["text"]   # the text layer said otherwise (д for g, \ufffd)
                    ch["text"] = g[3]
            by_line.setdefault(lid, []).append(ch)
        # VERIFIED MEANS FOUND IN ORDER, per TeX LINE: all the glyphs of a TeX line the page matched,
        # aligned with the source text of the line's source lines (l-2 .. l+1, markup removed); a
        # glyph is found when it lies in a common run of >= 2, or alone for a maths character
        # (\\rho_m is "ρm": a greedy find jumped to a later "6" and lost every word after it; a sum's
        # lone limit "n" is a published line of its own and only its TeX line gives it context). A TeX
        # line with under half its letters found is class output: all its glyphs generated.
        found_tex: dict = {}
        for li in sorted({c["tex_ix"][0] for chs in by_line.values() for c in chs if "tex_ix" in c}):
            L = tex[li]
            # MOST SPECIFIC SOURCE FIRST: the line SyncTeX names for the TeX line's own box (with its
            # display window); all the box's candidate lines only when under half the letters are
            # found there. Two near-identical displays three lines apart (2501.06662, 538 and 541)
            # otherwise both enter the text and the alignment takes the first.
            hit, share = _verify_line(L, L["sources"], srcs)
            if L["source"]:
                own, own_share = _verify_line(L, [(L["source"]["file"], L["source"]["line"])], srcs)
                if own_share >= 0.5:
                    hit = {**hit, **own}                  # the box's own line wins where both found it
                    share = max(share, own_share)
            found_tex[li] = hit if share >= 0.5 else {}
        rec_lines = []
        for lid, chs in by_line.items():
            tex_ids = list(dict.fromkeys(c["tex"]["line"] for c in chs if "tex" in c))
            tlines = [L for L in tex if L["id"] in tex_ids]
            refs = sorted({r for L in tlines for r in L["sources"]})
            for c in chs:
                ix = c.pop("tex_ix", None)
                if ix is not None:
                    c.pop("in_figure", None)
                if ix is None and c.pop("in_figure", False):
                    # text of an included graphic (a PDF figure): TeX never set it, so nothing in a
                    # recompile can confirm it. 2105.00377 p3: 311 such characters in one figure
                    c["status"] = "figure"
                elif ix is None or c["tex"]["text"].startswith("\ufffd"):
                    # no TeX glyph, or one at a slot no table names: the glyph is known, the
                    # character is not
                    c["status"] = "unverified"
                elif ix[1] in found_tex.get(ix[0], {}):
                    c["status"] = "verified"
                    f, n = found_tex[ix[0]][ix[1]]
                    c["source"] = {"file": f, "line": n}
                else:
                    c["status"] = "generated"
                    if tex[ix[0]]["source"]:
                        c["source"] = dict(tex[ix[0]]["source"])     # the box TeX made it in
            ln = P["lines"][lid] if lid is not None else None
            xs = [(c["region"]["top_left_x"], c["region"]["top_left_y"],
                   c["region"]["top_left_x"] + c["region"]["width"],
                   c["region"]["top_left_y"] + c["region"]["height"]) for c in chs]
            x0, y0 = min(r[0] for r in xs), min(r[1] for r in xs)
            x1, y1 = max(r[2] for r in xs), max(r[3] for r in xs)
            st = [c["status"] for c in chs]
            # the line's source lines: those its verified characters were found in; else the boxes'
            primary = sorted({(c["source"]["file"], c["source"]["line"]) for c in chs
                              if c["status"] == "verified"}) \
                or sorted({(L["source"]["file"], L["source"]["line"]) for L in tlines if L["source"]})
            rec_lines.append({
                "type": "text",
                "region": {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0},
                "text": ln.get_text().rstrip("\n") if ln is not None else "".join(c["text"] for c in chs),
                "tex_text": [L["text"] for L in tlines],
                "tex_lines": tex_ids,
                "source_lines": [{"file": f, "line": l} for f, l in (primary or refs)],
                "source_latex": [srcs.lines(f)[l - 1] for f, l in (primary or refs)
                                 if srcs.lines(f) and 0 < l <= len(srcs.lines(f))],
                "truth": {"verified": st.count("verified"), "generated": st.count("generated"),
                          "unverified": st.count("unverified"), "figure": st.count("figure")},
                "chars": chs})
        rec_lines.sort(key=lambda r: (r["region"]["top_left_y"], r["region"]["top_left_x"]))
        for n, r in enumerate(rec_lines):
            r["id"] = "p%dl%d" % (P["page"], n)
            r.update({k: r.pop(k) for k in ("type", "region", "text", "tex_text", "tex_lines", "source_lines",
                                            "source_latex", "truth", "chars")})
        out_pages.append({"page": P["page"], "page_width": round(P["width"] * K),
                          "page_height": round(P["height"] * K), "lines": rec_lines})
    return {"format": FORMAT, "doc": doc_id, "px_per_pt": K, "mathpix_px_per_pt": 250.0 / 72.0,
            "engine": comp["engine"], "main": comp["main"], "author_macros": macros,
            "method": "characters and boxes from the published PDF's text layer (pdfminer); each matched, by "
                      "aligning glyph streams in reading order, to a glyph TeX set in a traced recompile of the "
                      "author's source (\\tracingoutput box dump: lines, fonts, ligatures, maths on/off, "
                      "generated text; SyncTeX: source file and line of each box). status: verified = matched "
                      "and found in order in its TeX lines' source text (+-1 line); generated = matched, not in "
                      "the source (TeX made it: numbers, labels, citations, class text); unverified = no TeX "
                      "glyph matched; figure = in an included graphic, which TeX never set.",
            "pages": out_pages}


def summary(doc: dict) -> dict:
    t = {"lines": 0, "chars": 0, "verified": 0, "generated": 0, "unverified": 0, "figure": 0}
    for p in doc.get("pages", []):
        for ln in p["lines"]:
            t["lines"] += 1
            t["chars"] += len(ln["chars"])
            for k in ("verified", "generated", "unverified", "figure"):
                t[k] += ln["truth"].get(k, 0)
    return t

# --------------------------------------------------------------------------- the command


def cmd_texlines(pdf: Path, pages: str | None = None, keep_build: bool = False) -> str:
    """`pdfdrill texlines <pdf> [--pages N-M] [--keep-build]`: writes <stem>.texlines.json beside the PDF.
    The compile runs in <folder>/texlines-build/, removed afterwards unless --keep-build."""
    from .doclock import hold, ensure_doc_folder
    from .pdf_reading import parse_pages
    from .private import doc_id
    from .sidecar import Sidecar
    pdf = Path(ensure_doc_folder(pdf))
    with hold(pdf, "texlines"):
        sc = Sidecar(pdf)
        from .commands import _author_texsrc_dir
        src = _author_texsrc_dir(sc)
        if src is None:
            return (f"texlines: no author sources for {pdf.name}. `pdfdrill latex {pdf.name}` brings an arXiv "
                    f"e-print in (free); `pdfdrill injectlatex` takes a local one.")
        want = parse_pages(pages) if pages else None
        work = sc.blob_dir / "texlines-build"
        doc = build(pdf, src, work, doc_id(pdf.parent.name if pdf.parent.name == pdf.stem else pdf.stem), want)
        if "error" in doc:
            return f"texlines: {doc['error']} (the build is kept in {work})"
        out = sc.blob_dir / f"{pdf.stem}.texlines.json"
        tmp = out.with_name(out.name + ".part")
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(out)
        if not keep_build:
            shutil.rmtree(work, ignore_errors=True)
        t = summary(doc)
        n = max(1, t["chars"])
        set_by_tex = max(1, t["chars"] - t["figure"])
        return "\n".join([
            f"texlines: {out}",
            f"  pages {len(doc['pages'])}, lines {t['lines']}, characters {t['chars']} "
            f"(engine {doc['engine']}, root {doc['main']})",
            f"  author macros: {doc['author_macros']}",
            f"  matched to a glyph TeX set: {t['verified'] + t['generated']} = "
            f"{100.0 * (t['verified'] + t['generated']) / n:.1f}%",
            f"    verified (in the author's source):  {t['verified']}",
            f"    generated (TeX made it: numbers, labels, citations): {t['generated']}",
            f"  unverified (no TeX glyph, or a slot no table names): {t['unverified']}",
            f"  in an included graphic (TeX never set them): {t['figure']}; of the rest, matched "
            f"{100.0 * (t['verified'] + t['generated']) / set_by_tex:.1f}%"])
