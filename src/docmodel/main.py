"""
Main CLI entry point.

Usage:
    python -m docmodel.main --lines path/to/lines.json \\
                             [--config path/to/config.json] \\
                             [--bib BIBKEY] \\
                             [--out path/to/output.json] \\
                             [--debug ClassName,ClassName]

The output is a JSON document containing:
    - meta:        document-level metadata (bibkey, pages, ...)
    - streams:     all streams with anchors + per-anchor payload
    - objects:     all DocObjects with realizations + parent/children
    - alignments:  cross-stream typed correspondence edges
"""
from __future__ import annotations

import argparse
import json

from pdfdrill import jsonio as _jsonio
import os
import sys
from typing import Any

from . import ledger as _ledger
from .core import Document
from .loader import load_config, load_modules
from .modules.page import ingest_lines_json


# THE MODULE MANIFEST, and it is PACKAGE DATA. This read used to be
# `<docmodel>/../config.json` — `src/config.json` in a checkout, and
# `site-packages/config.json` in a wheel. `src/config.json` sat at the `src/`
# ROOT, outside every package directory, and `[tool.setuptools.package-data]` is
# keyed per package, so no key could ever ship it: a wheel-installed
# `pdfdrill model` died on a FileNotFoundError naming a path with `/../` in it
# (measured, T-0078). The 24 entries here are what loads the 19 modules, so the
# file is not optional — it is the pipeline.
DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.json")


def declared_source(lines_json: dict) -> str:
    """The reader a lines.json declares — at the top, or on its pages.

    897 — `lines_json.get("source")` reads the TOP LEVEL only, and a reading
    may declare itself per page instead. 168 of the 1,747 readings in this
    library do exactly that: `source: "pdfminer-docmodel"` on every page and
    `pages` as their only top-level key. Each one built a model that declared
    `meta.source = "mathpix"` — our own glyph reader's output, recorded as the
    paid reader's. It is the upstream half of the mislabelling already measured
    on 24 documents / 1,846 rows from the other end.

    A per-page declaration is not a mistake to tolerate, either: it is the only
    place a MERGED reading can say that its pages came from two readers (the
    emitter in `pdfreader/docmodel_six.py` states both and says so). So the
    pages are consulted, and only a UNANIMOUS answer is accepted — a reading
    whose pages disagree has no single producer, and naming one of them would
    be a guess recorded as provenance.
    """
    top = lines_json.get("source")
    if isinstance(top, str) and top:
        return top
    # The Gemma4 project's readings declare a RECORD, `{"gemma4": <model>, "prompt": .., ..}`: the reader is its key.
    if isinstance(top, dict) and "gemma4" in top:
        return "gemma4"
    said = {pg.get("source") for pg in (lines_json.get("pages") or [])
            if isinstance(pg, dict)}
    said.discard(None)
    if len(said) == 1:
        only = said.pop()
        if isinstance(only, str) and only:
            return only
    return ""


def declared_px_per_pt(lines_json: dict) -> "float | None":
    """The page-pixel scale every page of a reading declares (`px_per_pt` beside `page_width`), or None.

    The frame of a reading's regions is the reading's to say, not its reader's name to imply: a page that states
    `px_per_pt` has its regions in pixels at that scale. Only a unanimous, positive declaration counts; a reading
    that says nothing keeps the frame its source name gives (`docmodel.mathpix._is_page_pixel_source`)."""
    said = set()
    for pg in lines_json.get("pages") or []:
        v = pg.get("px_per_pt") if isinstance(pg, dict) else None
        if not isinstance(v, (int, float)) or isinstance(v, bool) or v <= 0:
            return None
        said.add(round(float(v), 6))
    return said.pop() if len(said) == 1 else None


def name_page_images(lines_json: dict, lines_path: str) -> int:
    """Name each page's image `<stem>-<NN>` where the reading names none, as the glyph reader names it; returns how
    many were named. Every crop of the model is asked for by that name: pdfreader's text-stream pages name none, and
    a reading pdfreader wrote beside the PDF (the drillui add) gave every equation an empty crop. A page that names
    its image keeps its own."""
    stem = os.path.basename(lines_path)
    for suffix in (".lines.json", ".json"):
        if stem.endswith(suffix):
            stem = stem[: -len(suffix)]
            break
    named = 0
    for pg in lines_json.get("pages") or []:
        if isinstance(pg, dict) and not pg.get("image_id") and isinstance(pg.get("page"), int):
            pg["image_id"] = f"{stem}-{pg['page']:02d}"
            named += 1
    return named


def run(
    lines_path: str,
    config_path: str,
    bibkey: str,
    out_path: str,
    debug_modules: list[str],
) -> dict[str, Any]:
    # ----- Step 1: load lines.json -----
    with open(lines_path, "r", encoding="utf-8") as f:
        lines_json = json.load(f)
    print(f"[main] loaded {lines_path}", file=sys.stderr)
    name_page_images(lines_json, lines_path)

    # ----- Step 2: prepare Document and ingest the raw stream -----
    doc = Document()
    doc.meta["bibkey"] = bibkey
    doc.meta["source_path"] = lines_path
    # The producer of this lines.json (mathpix / tesseract / pdfminer / …). It
    # selects the IMAGE-CROP coordinate system downstream: MathPix regions are
    # page-image PIXELS served from cdn.mathpix.com; a pdfminer lines.json (our
    # DRILLPDFse route) carries regions in PDF POINTS served from OUR local
    # pyramid. No mixing — each source stays in its own coordinate system.
    # The default stays "mathpix" and is deliberately NOT the content detector
    # in `pdfdrill.commands`: 2d says docmodel is pdfdrill's to write, and
    # docmodel does not import pdfdrill. The consequence is a divergence worth
    # knowing about — for an undeclared reading of our own, the sidecar's
    # `lines_source` evidence now says "mathpix-shaped" where this says
    # "mathpix" — recorded in HANDOVER rather than papered over, because the
    # value here selects a COORDINATE SYSTEM and both names mean pixels.
    doc.meta["source"] = declared_source(lines_json) or "mathpix"
    # T-0217: the reader's own record of the amendment runs applied to this reading (pdfreader --amend)
    if lines_json.get("amendments_applied"):
        doc.meta["amendments_applied"] = lines_json["amendments_applied"]
    _ppt = declared_px_per_pt(lines_json)
    if _ppt:
        doc.meta["px_per_pt"] = _ppt
    # 575 — the code that decided this object graph. Written once, here, and
    # never overwritten by a later save: an enrichment pass changes props, not
    # the structure whose counts a corpus measurement sums.
    from pdfdrill import buildstamp as _buildstamp
    doc.meta["build"] = _buildstamp.stamp()
    # T-0156 — and WHICH BUILDER, beside the commit `build` already records.
    # `meta["source"]` cannot answer it: it names where the READING came from
    # and `_prefer_arxiv_source` overloads it as a rebuild-guard set only when
    # EMPTY, so a model whose structure was merged from the author's LaTeX
    # still reads "mathpix" — measured on 2102.08145, whose errors fell 30 to
    # 3 from exactly that merge while the field stayed put. `written_by` is
    # set by every BUILDER and preserved by an edit; `model_io.save_model`
    # carries it.
    doc.meta["written_by"] = "lines-json"
    ingest_lines_json(doc, lines_json)
    print(
        f"[main] ingested {len(doc.stream('mathpix_lines'))} lines "
        f"across {doc.meta.get('num_pages', 0)} pages",
        file=sys.stderr,
    )

    # 634 — from here on every realization attached to an object records the
    # module that attached it (the claim ledger). Switched on for the rest of
    # the process, NOT just for the module loop: `cmd_model` runs
    # `heading_cleanup` after this function returns and saves the result, and a
    # recording thrown away at the end of the build would be a ledger thrown
    # away before anything could store it.
    _ledger.start_recording()

    # ----- Step 3: load modules from config -----
    raw = load_config(config_path)
    modules = load_modules(raw, bibkey, debug_modules=debug_modules)
    print(f"[main] loaded {len(modules)} modules", file=sys.stderr)

    # ----- Step 4: init -----
    for m in modules:
        m.init(doc)

    # ----- Step 5: process_document in procOrder -----
    for m in modules:
        m.process_document(doc)
        if m.counters:
            print(f"[{m.name()}] {m.counters}", file=sys.stderr)

    # ----- Step 6: process_objects post-pass -----
    for m in modules:
        m.process_objects(doc)

    # ----- Step 7: serialize -----
    # 634 — the claim ledger reaches the file this function writes itself (it
    # does not go through `model_io.save_model`, which carries the same hook).
    _led = _ledger.for_save(doc)
    if _led is not None:
        doc.meta["ledger"] = _led
    out = doc.to_dict()
    with open(out_path, "w", encoding="utf-8") as f:
        _jsonio.dump(out, f, indent=2)   # utf-8-safe (non-UTF-8 filenames)
    print(f"[main] wrote {out_path}", file=sys.stderr)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lines", required=True, help="Path to MathPix lines.json")
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH, help="Path to config.json")
    p.add_argument("--bib", default="DOC", help="Bibkey prefix for object ids")
    p.add_argument(
        "--out",
        default=None,
        help="Output JSON path. Defaults to <bibkey>.docmodel.json in cwd.",
    )
    p.add_argument(
        "--debug",
        default="",
        help="Comma-separated class names of modules to enable debug logging for",
    )
    args = p.parse_args()

    out_path = args.out or f"{args.bib}.docmodel.json"
    debug = [s.strip() for s in args.debug.split(",") if s.strip()]
    run(
        lines_path=args.lines,
        config_path=args.config,
        bibkey=args.bib,
        out_path=out_path,
        debug_modules=debug,
    )


if __name__ == "__main__":
    main()
