"""
TiddlyWikiProjector — emit a JSON array of TiddlyWiki tiddlers.

Goal: produce TiddlyWiki output where every non-textual element is replaced
by a templated transclusion. Even a single `$E$` becomes `{{<bibkey>_FO0817||FO}}`.

For inline elements we substitute by per-line offset+length stored on each
DocObject's surface Realization. For elements without explicit offsets
(footnote markers, inline picture URLs) we use regex passes on the rebuilt
paragraph text. Paragraph text is reconstructed from the immutable
mathpix_lines stream so the substitution offsets remain valid even if a
mutator (Dehyphenate, translation, etc.) has rewritten `Paragraph.text`.

THE TITLE SCHEME IS `TITLE_SHAPES` BELOW — one row per object type, and the
only place a shape is written down (644). `title_for` builds a title,
`parse_title` reads one, and `TITLE_RE` is derived from the same table. The
prose list that used to live here drifted from the code within a release
(`DOC_H<n>` had been four digits since 566); the table is generated from
nothing and read by everything, so it cannot.
"""
from __future__ import annotations
from docmodel.line_content import line_content

import json
from pathlib import Path
import re
from collections import defaultdict
from datetime import datetime, timezone
from typing import NamedTuple, Optional

from docmodel.core import Document, DocObject
from docmodel import line_types
from .. import mathdelims
from ..base import BaseProjector
from .. import citation_spans as _cspans
from .common import embed_image, is_derived, printed_with_its_float


def _tw_now() -> str:
    n = datetime.now(timezone.utc)
    return n.strftime("%Y%m%d%H%M%S") + f"{n.microsecond // 1000:03d}"


def _sanitize_title(t: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-\.]", "_", t)


_TRANSCLUDE_RE = re.compile(r"\{\{([^{}]+?)\}\}")

#: 645/642 — what may sit BETWEEN two citations of one group, and the bracket
#: pairs a group may be wrapped in, both now live in `docops.citation_spans`
#: (`SEP_ONLY` / `BRACKETS`) because the LaTeX projector reads the same groups.


def code_listing_tiddlers(listings, bibkey: str) -> list[dict]:
    """082 — one tiddler per CodeListing, body verbatim.

    Deliberately NOT built through TiddlyWikiProjector._t: that factory runs
    `_to_markdown` over the text and stamps `text/markdown`. Source code put
    through a markdown converter is silently rewritten — indentation becomes
    block quoting, underscores become emphasis, backticks nest — so a listing
    projected that way is no longer the listing. The body is copied byte for
    byte and the type is text/plain.

    Title is <bibkey>_LST<nnnn>, matching the _EQ/_FO/_TAB family so the
    existing report and index tooling can find them by the same pattern.
    """
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S000")
    out = []
    for i, l in enumerate(listings, 1):
        props = l.props(bibkey) if hasattr(l, "props") else dict(l)
        t = {
            "title": title_for(bibkey, "CodeListing", i),
            "text": props.get("body", ""),      # VERBATIM, never converted
            "type": "text/plain",
            "tags": f"listing [[{bibkey}]]",
            "created": now,
            "modified": now,
            "bibkey": bibkey,
            "kind": "CodeListing",
        }
        for k in ("language", "caption", "label", "source_file", "source_line",
                  "lines", "external_path"):
            v = props.get(k)
            if v not in (None, "", 0):
                t[k] = str(v)
        # caption is what a reader sees in a listing index; fall back to the
        # label, then to the file:line that every object has (out/079: only
        # 13% of real listings carry a caption at all)
        t["caption"] = mathdelims.to_tiddlywiki(
            props.get("caption") or props.get("label")
            or f'{props.get("source_file","")}:{props.get("source_line","")}')
        out.append(t)
    return out


def _refined_fields(t: dict, obj) -> None:
    """233 — carry a VERIFIED refinement onto the tiddler as evidence.

    `latex` is not touched. The tiddler array stays a faithful projection of
    what MathPix said, and gains the fields a consumer needs to decide for
    itself. The report is the projector that chooses; this is what it chooses
    FROM. Emitting the choice here instead would have made every consumer of
    the array inherit a decision it never asked for.
    """
    from pdfdrill.refine import chosen_latex
    value, ev = chosen_latex(obj)
    if not ev:
        return
    t["latex_refined"] = value
    t["refined_basis"] = ev.get("basis", "")
    t["refined_verified_by"] = ev.get("verified_by", "")
    t["refined_author"] = ev.get("author", "")


class TitleShape(NamedTuple):
    """One row of the title scheme: `<bibkey>_<prefix><sep><tail>`.

    `digits` is the zero-pad width of a numeric tail; 0 means "as many digits
    as the number has". `keyed` means the tail is a sanitised KEY (a citekey, a
    content hash), not a number.
    """
    prefix: str
    sep: str
    digits: int
    keyed: bool = False


#: THE title scheme. 644 — one row per emitted object type, and the ONLY place
#: a prefix, a separator or a digit width is written down.
#:
#: The shapes are FROZEN as they are. Regularising them (PREFIX + four digits,
#: no separator, everywhere) would rename every crop file in `report-crops/`,
#: every identifier printed in the evidence PDFs, and the `REF_<citekey>`
#: contract the LaTeX injector and `crossref` resolve against — for no gain,
#: because one shape per object type is what the titles ALREADY satisfy. What
#: had drifted was the consumers: every CLI carried its own copy (rule 17).
#:
#: Add a type here and `title_for`, `parse_title`, `TITLE_RE` and every
#: consumer pick it up at once. `tests/test_title_scheme.py::FROZEN` pins each
#: live shape as a literal, so a table edit that renames one fails loudly.
TITLE_SHAPES: dict[str, TitleShape] = {
    "Paragraph":        TitleShape("PARA",  "_", 4),
    "Section":          TitleShape("H",     "",  4),   # 566: four digits, so _H10 sorts after _H2
    "Equation":         TitleShape("EQ",    "",  4),   # page is a FIELD, not the title
    "Formula":          TitleShape("FO",    "",  4),
    "Picture":          TitleShape("PIC",   "_", 4),
    "Diagram":          TitleShape("DIA",   "_", 4),
    "Table":            TitleShape("TAB",   "_", 3),   # page is a FIELD, not the title
    "Footnote":         TitleShape("FN",    "",  4),
    "Sidenote":         TitleShape("SN",    "",  4),
    "ListItem":         TitleShape("LI",    "",  4),
    "Abstract":         TitleShape("ABS",   "",  2),
    "Toc":              TitleShape("TOC",   "",  2),
    "Page":             TitleShape("PAGE",  "_", 3),
    "Theorem":          TitleShape("THM",   "",  4),
    "Proof":            TitleShape("PROOF", "",  4),
    "CodeListing":      TitleShape("LST",   "",  4),
    "LtxCommand":       TitleShape("LTX",   "",  0),   # unpadded: _LTX1, _LTX12
    "Reference":        TitleShape("REF",   "_", 0, keyed=True),   # tail is the citekey
    "SyntheticFormula": TitleShape("FOX",   "_", 0, keyed=True),   # tail is a sha1 prefix
}

#: prefix -> kind. Prefixes are unique; a duplicate would make `parse_title`
#: ambiguous, which `_check_prefixes_are_unique` refuses at import time.
_KIND_BY_PREFIX = {s.prefix: k for k, s in TITLE_SHAPES.items()}
if len(_KIND_BY_PREFIX) != len(TITLE_SHAPES):          # pragma: no cover - import guard
    raise RuntimeError("TITLE_SHAPES: two kinds share one prefix")

#: An equation title may carry a legacy `_p<NNN>` page suffix (`formula_report`
#: names an equation `<bibkey>_EQ0264_p003`). It disambiguates a repeated
#: number; it is not part of the object's identity, so the parser strips it.
_PAGE_SUFFIX_RE = re.compile(r"_p\d+$")

#: Built FROM the table: longest prefix first so `FOX` is preferred over `FO`,
#: and the bibkey is NON-greedy so `X_REF_FO0001` reads as reference `FO0001`
#: rather than as bibkey `X_REF` plus formula 1.
TITLE_RE = re.compile(
    r"^(?P<bibkey>.+?)_(?P<prefix>"
    + "|".join(re.escape(p) for p in sorted(_KIND_BY_PREFIX, key=len,
                                            reverse=True))
    + r")(?P<sep>_?)(?P<tail>.+)$")


class ParsedTitle(NamedTuple):
    """What `parse_title` returns: a 4-tuple `(bibkey, kind, number, key)`.

    Exactly one of `number` / `key` is set — a numbered shape has no key and a
    keyed shape (Reference, synthetic FOX) has no number.
    """
    bibkey: str
    kind: str
    number: Optional[int]
    key: Optional[str]


def title_for(bibkey: str, kind: str, n_or_key) -> str:
    """The tiddler title for the `n_or_key`-th object of `kind` in `bibkey`.

    THE one place a title is built. `n_or_key` is a 1-based number for a
    numbered shape and a key string for a keyed one (Reference, FOX).
    """
    try:
        shape = TITLE_SHAPES[kind]
    except KeyError:                                   # rule 5: never guess
        raise KeyError(
            f"{kind!r} has no row in TITLE_SHAPES — add one rather than "
            f"formatting a title by hand") from None
    if shape.keyed:
        tail = str(n_or_key)
    else:
        tail = f"{int(n_or_key):0{shape.digits}d}" if shape.digits \
            else str(int(n_or_key))
    return f"{bibkey}_{shape.prefix}{shape.sep}{tail}"


def parse_title(title: str) -> Optional[ParsedTitle]:
    """`"penev_A_EQ0264"` -> `("penev_A", "Equation", 264, None)`; None if the
    title is not one the scheme owns.

    THE one place a title is read. A consumer that only needs "is this an
    EQ/FO/TAB title" asks this rather than carrying its own regex — three
    identifier regexes broke in two days by carrying their own (rule 17).
    Returns None (never a plausible default, rule 5) for the root document
    tiddler, a template tiddler, the rebuilt `<bibkey>_TOC` index, or any
    string that is not a title at all.
    """
    m = TITLE_RE.match(_PAGE_SUFFIX_RE.sub("", title or ""))
    if not m:
        return None
    kind = _KIND_BY_PREFIX[m.group("prefix")]
    shape = TITLE_SHAPES[kind]
    if m.group("sep") != shape.sep:
        return None
    tail = m.group("tail")
    if shape.keyed:
        return ParsedTitle(m.group("bibkey"), kind, None, tail)
    if not tail.isdigit():
        return None
    if shape.digits and len(tail) != shape.digits:
        return None
    return ParsedTitle(m.group("bibkey"), kind, int(tail), None)


def titles_by_id(doc, bibkey: str) -> dict:
    """`{object id: tiddler title}` for EVERY object this projector titles.

    THE one place another projector can invert a `{{<title>||TPL}}` marker back
    to the object it names. It delegates to `_assign_titles`, so the numbering
    is not merely "the same rule" as the emitted tiddlers — it is the SAME
    CODE. A second implementation of "the i-th Footnote in flow order" is how
    644's six-bodies-one-title collision happened; there is not going to be a
    third numbering.

    Cheap: `_assign_titles` sorts, it does not render.

    AND IT REFUSES A BIBKEY THE DOCUMENT DOES NOT CARRY (516). A row id IS a
    tiddler title, so every consumer joins on these strings — and a wrong
    bibkey is not a wrong-looking argument, it is a well-formed one. Asked for
    titles under a folder name, this returned a COMPLETE map under the wrong
    prefix: same ids, same count, same shape, not one title matching a row id.
    The caller got zero rows and exited 0. `report_tex.resolve_bibkey` is the
    answer and already carried the history (404 inferred the key from
    `blob_dir.name`, 463 from the tiddlers FILENAME, 462 renamed nine bibkeys
    without renaming their folders) — written down, and re-derived as a bug by
    the next caller anyway. So the refusal lives where the mistake is made.

    A Document that names no bibkey cannot contradict one and is unaffected:
    `resolve_transclusions` is called module-level with no Document at all.
    """
    own = str(doc.meta.get("bibkey") or "") if getattr(doc, "meta", None) else ""
    if own and bibkey != own:
        raise ValueError(
            "titles_by_id: asked for titles under %r, but this document is "
            "%r (516 — THE BIBKEY IS RESOLVED, NOT THE FOLDER NAME). A row id "
            "is the tiddler title, so joining on the wrong prefix matches "
            "nothing and raises nothing. Take the key from "
            "report_tex.resolve_bibkey, or from doc.meta['bibkey']."
            % (bibkey, own))
    from docops.base import OperatorConfig
    proj = TiddlyWikiProjector(
        OperatorConfig(op="projector", classname="TiddlyWikiProjector"))
    return proj._assign_titles(doc, bibkey)[0]


def prefix_alternation(kinds, extra=()) -> str:
    """A regex alternation of the PREFIXES of `kinds`, longest first.

    For the consumers that match a title FRAGMENT rather than a whole title —
    `\\ident{...}` inside a generated .tex, where the identifier carries a
    ` (was)` suffix and `\\allowbreak{}` inside it, so `parse_title` cannot be
    used without changing what they match (rule 17: match to a stable anchor).
    The SUBSET stays explicit at the call site; the prefixes come from here.

    `extra` carries literal prefixes that are NOT in the table — a pattern that
    historically accepted a token no projector emits and must keep accepting
    it byte for byte. Every use of `extra` is a claim that the prefix is DEAD,
    and has to say so at the call site.
    """
    ps = [TITLE_SHAPES[k].prefix for k in kinds] + [str(e) for e in extra]
    return "|".join(re.escape(p) for p in sorted(ps, key=len, reverse=True))


#: THE MACRO LAYER. Every `{{title||TPL}}` the projector emits names one of
#: these; a used name that is NOT defined here renders nothing and is counted
#: by `tiddler_integrity` as a dangling transclusion. The tiddler output
#: defines its macros ahead of its data, which is why a rename can be absorbed
#: here without touching a single title (644).
#:
#: Each renders like ordinary publication typography: a footnote as a
#: superscript link, a sidenote as a margin note, a list item as a bullet.
TEMPLATES: dict[str, str] = {
    # FO — inline formula, wrapped in a link to the formula tiddler so the
    # rendered math is clickable (navigates to its own tiddler).
    "FO": "<$link><$latex text={{!!latex}} displayMode={{!!displayMode}}/></$link>",

    # CIT — inline citation: link to the citation placeholder showing the citekey.
    "CIT": "[<$link to={{!!title}}>{{!!citekey}}</$link>]",

    # FN — footnote reference: superscript link. The number shown is the
    # PRINTED `refnum` field, which is why the title need not carry it (644).
    "FN": "<sup><$link to={{!!title}}>{{!!refnum}}</$link></sup>",

    # PIC — inline picture (small).
    "PIC": "<$image source={{!!canonical_uri}} width=\"320\"/>",

    # PARA — paragraph body, wrapped in <p>.
    "PARA": "<p>{{!!text}}</p>",

    # EQ — display equation: numbered, centered. Renamed from EQBLOCK (649):
    # EQBLOCK was the one template name that did not fit this table's shape
    # (every other key is a bare kind-ish abbreviation). The title prefix for
    # an Equation OBJECT is also `EQ` (644's TITLE_SHAPES), but the two
    # namespaces never collide — a title always sits before `||` and a
    # template name always after it (`{{<bibkey>_EQ0001||EQ}}`).
    #
    # The dead inline-link template that used to occupy this key ("see
    # Equation 1.1") is dropped outright: its own comment said it was "not
    # currently emitted by any substitution", and FREF does the
    # equation-reference job (188 uses on penev_A, 647b).
    "EQ": ("<div class=\"equation\"><$latex text={{!!latex}} displayMode=true/>"
           " <span class=\"refnum\">{{!!refnum}}</span></div>"),

    # FREF — equation reference: the displayed number, linked to the eq.
    "FREF": "<$link to={{!!title}}>{{!!equation_number}}</$link>",

    # TAB — table block.
    "TAB": "<div class=\"table\">{{!!text}}</div>",

    # DIA — diagram (medium size).
    "DIA": "<$image source={{!!canonical_uri}} width=\"480\"/>",

    # LI — list item.
    "LI": "<li>{{!!text}}</li>",

    # ABS — abstract block.
    "ABS": "<div class=\"abstract\">{{!!text}}</div>",

    # PROOF — a proof block transcluded under its theorem.
    "PROOF": "<div class=\"proof\">{{!!text}}</div>",

    # TOC — table of contents.
    "TOC": "<div class=\"toc\">{{!!text}}</div>",

    # SN — sidenote, in the margin.
    "SN": "<aside>{{!!text}}</aside>",

    # LTX — a leaked LaTeX command: render NOTHING (the command is kept in the
    # target tiddler's `latex_code` field for recovery, but shows nothing in
    # the document). An EMPTY template, not a missing one, so the transclusion
    # is referentially valid (no dangling warning).
    "LTX": "",
}

#: Object type -> the template a SECTION BODY transcludes it under. Every value
#: must be a key of `TEMPLATES` and every member of `_BLOCK_TYPES_IN_SECTION`
#: must appear here, or a child block renders as nothing; both are pinned by
#: tests/test_title_scheme.py.
BLOCK_TEMPLATE: dict[str, str] = {
    "Paragraph": "PARA",
    "Equation":  "EQ",
    "Table":     "TAB",
    "Picture":   "PIC",
    "Diagram":   "DIA",
    "ListItem":  "LI",
    "Abstract":  "ABS",
    "Toc":       "TOC",
    "Sidenote":  "SN",
}


def math_titles(doc, bibkey: str) -> dict:
    """`{object_id: "<bibkey>_FO0007" | "<bibkey>_EQ0003"}` for every math object.

    THE authoritative numbering for the `{{…||FO}}` transclusion placeholders:
    flow order, counted per TYPE, 1-based, zero-padded to 4. The TiddlyWiki
    projector uses this, and so must anything that hands those placeholders to
    an external consumer — a second implementation would silently drift and
    emit references that resolve to the wrong formula.
    """
    def _flow(objs):
        # 10**9 (not 0) for a missing flow_index — MUST match the projector's
        # `_sort_by_flow`, i.e. un-flowed objects sort LAST. Defaulting to 0
        # would put them first and shift every subsequent number.
        return sorted(objs, key=lambda o: o.props.get("flow_index", 10**9))
    out: dict = {}
    for i, e in enumerate(_flow(doc.objects_of_type("Equation"))):
        out[e.id] = title_for(bibkey, "Equation", i + 1)
    for i, f in enumerate(_flow(doc.objects_of_type("Formula"))):
        out[f.id] = title_for(bibkey, "Formula", i + 1)
    return out


def listing_titles(doc, bibkey: str) -> dict:
    """`{object_id: "<bibkey>_LST0001"}` for every CodeListing in the model.

    695b -- the peer of `math_titles` and `region_titles` for the listing
    kind, and for the same reason: `code_listing_tiddlers` already names
    these `<bibkey>_LST<nnnn>` in flow order, so a report that names them
    any other way would hand a reader two names for one object.

    A CodeListing is NOT region-bearing, which is why it is not in
    `region_titles` -- that function's contract is the kinds that carry a
    crop rectangle.
    """
    def _flow(objs):
        return sorted(objs, key=lambda o: o.props.get("flow_index", 10**9))
    return {o.id: title_for(bibkey, "CodeListing", i)
            for i, o in enumerate(_flow(doc.objects_of_type("CodeListing")), 1)}


def region_titles(doc, bibkey: str) -> dict:
    """`{object_id: "<bibkey>_PIC_0001" | "_DIA_0001" | "_TAB_001"}`.

    THE authoritative numbering for picture, diagram and table tiddlers, the
    peer of `math_titles` for the region-bearing kinds: flow order, counted
    per TYPE, 1-based. The projector uses this, and so must anything that
    names those regions to an external consumer (a report, a crop file) — a
    second implementation would silently drift.
    """
    def _flow(objs):
        return sorted(objs, key=lambda o: o.props.get("flow_index", 10**9))
    out: dict = {}
    for i, p in enumerate(_flow(doc.objects_of_type("Picture"))):
        out[p.id] = title_for(bibkey, "Picture", i + 1)
    for i, d in enumerate(_flow(doc.objects_of_type("Diagram"))):
        out[d.id] = title_for(bibkey, "Diagram", i + 1)
    for i, t in enumerate(_flow(doc.objects_of_type("Table"))):
        out[t.id] = title_for(bibkey, "Table", i + 1)
    return out


#: 645 — the kinds `tiddler_integrity` reports as UNREFERENCED. These reach a
#: reader ONLY through a transclusion: a Formula, an Equation, a Footnote, a
#: Sidenote, a Table, a Diagram, a Picture or a Reference that no text names is
#: content in the array and invisible in the wiki. Paragraph/Section/Abstract/
#: ListItem/Page/Toc are TEXT — a reader navigates to them — and the templates
#: and the root document tiddler are scaffolding (`parse_title` returns None).
UNREFERENCED_KINDS: tuple[str, ...] = (
    "Formula", "Equation", "Footnote", "Sidenote",
    "Table", "Diagram", "Picture", "Reference",
)


def tiddler_integrity(tiddlers: list[dict]) -> dict:
    """Referential-integrity audit of a tiddler array — guards the FOX class of
    bug (a synthetic formula created but never referenced, or a transclusion
    target/template that doesn't exist, so the formula silently doesn't render).

    Returns {transclusions, dangling, orphan_synthetic, orphan_ref,
    unreferenced, unreferenced_by_prefix}:
      - dangling: `{{target}}` / `{{target||tpl}}` whose target OR template tiddler
        is missing (the transclusion would render nothing);
      - orphan_synthetic: `synthetic` (FOX) tiddlers that no text references;
      - orphan_ref (645): REF tiddlers no transclusion names. A REF tiddler
        that EXISTS but that no paragraph points at is not dangling and is not
        synthetic, so before 645 the report on penev_A read "0 dangling, 0
        orphan" while 12 of 52 bibliography entries were reachable from
        nothing. It is a subset of `unreferenced`, named separately because
        the citation path is the one this check was blind to;
      - unreferenced (645): every `UNREFERENCED_KINDS` tiddler nobody points
        at, with `unreferenced_by_prefix` counting them by title prefix.
    `{{!!field}}` (current-tiddler field) is correctly ignored.
    """
    titles = {t.get("title") for t in tiddlers}
    targets_seen: set[str] = set()
    dangling: set[str] = set()
    n = 0
    for t in tiddlers:
        for m in _TRANSCLUDE_RE.finditer(t.get("text") or ""):
            inner = m.group(1).strip()
            if inner.startswith("!!"):                # {{!!field}} → no title
                continue
            target = inner.split("||")[0].split("!!")[0].strip()
            tpl = None
            if "||" in inner:
                rest = inner.split("||", 1)[1]
                tpl = (rest.split("}")[0].split()[0] or None) if rest else None
            n += 1
            if target:
                targets_seen.add(target)
                if target not in titles:
                    dangling.add(target)
            if tpl and tpl not in titles:
                dangling.add(tpl)
    orphan_synthetic = sorted(
        t.get("title") for t in tiddlers
        if "synthetic" in (t.get("tags") or "") and t.get("title") not in targets_seen)

    # 645 — a tiddler nothing points at. `parse_title` is the ONE reader of the
    # title scheme (644); a prefix regex here would be the fourteenth copy.
    unreferenced: list[str] = []
    orphan_ref: list[str] = []
    by_prefix: dict[str, int] = {}
    for t in tiddlers:
        tt = t.get("title")
        if not tt or tt in targets_seen:
            continue
        parsed = parse_title(tt)
        if parsed is None or parsed.kind not in UNREFERENCED_KINDS:
            continue
        unreferenced.append(tt)
        prefix = TITLE_SHAPES[parsed.kind].prefix
        by_prefix[prefix] = by_prefix.get(prefix, 0) + 1
        if parsed.kind == "Reference":
            orphan_ref.append(tt)
    return {"transclusions": n, "dangling": sorted(dangling),
            "orphan_synthetic": orphan_synthetic,
            "orphan_ref": sorted(orphan_ref),
            "unreferenced": sorted(unreferenced),
            "unreferenced_by_prefix": dict(sorted(by_prefix.items()))}


# ---------------------------------------------------------------------------
# 651 -- `pdfdrill tiddlers --update <old.tiddlers.json>`
# ---------------------------------------------------------------------------
#
# 650 proved the precondition this leans on: a title survives a rebuild from
# lines.json unchanged (three consecutive full drills, identical title sets,
# every kind, on both corpus documents). That is what makes MATCH BY TITLE
# safe -- a title in an OLDER array still names the same logical object in a
# freshly-projected one, so a field carried on it is being restored onto the
# right thing, not merely a coincidence of naming.
#
# The rule, plain: a field present in OLD and absent from the matching NEW
# tiddler is restored -- the model has nothing to say about it at all, most
# commonly because a paid/manual enrichment step (translate/refine/speak/
# trailingpunct) was never re-run after the model was rebuilt. A field
# present in BOTH is the model's, UNLESS it is on KEEP_LIST below, in which
# case OLD wins -- because for exactly these fields "present in both, but
# different" does not mean "the model has a better answer now"; it means a
# human, or a paid and separately-verified pipeline, already decided, and an
# ordinary `model` + `tiddlers` rebuild has no path that reproduces that
# decision, right or wrong.


class KeepEntry(NamedTuple):
    reason: str
    # None = unconditional: mere presence of the field in OLD is the
    # decision. A predicate = the SAME field name is ALSO what an ordinary,
    # CORRECT rebuild legitimately overwrites (a retranslation reverting to
    # the source language, an un-re-run trailing-punct split), so presence
    # alone cannot be trusted -- only OLD's own shape (never NEW's) decides
    # whether this is hand-work or just yesterday's ordinary projection.
    predicate: Optional[object] = None


#: The EXACT translation-backup fields `pdfdrill translate`'s tiddler-level
#: pass (`_translate_tiddler_file_inplace`, commands.py) writes -- and ONLY
#: those. NOT a `k.endswith("_source")` suffix test: the projector itself
#: writes a DIFFERENT `*_source` field, `ref_source`, on every stub
#: Reference tiddler (`ref_source = ref.props.get("ref_source") or
#: "citation"`, below) -- a plain provenance tag ("this stub came from a
#: bare citation, not a filled bibliography entry"), not a translation
#: backup. A suffix test caught it too: a resolved bibliography entry's
#: OLD stub (`ref_source` present) read as "hand-edited" and its `text`
#: KEEP_LIST entry fired, silently reverting the model's genuine,
#: newer resolution back to "Reference not yet resolved: ..." -- verified
#: live and fixed here (651 review, finding 1); see
#: `test_resolved_reference_is_not_reverted_by_ref_source`.
#:
#: HAND-SYNCED with `commands._TRANSLATE_FIELD` (the tiddler-tag -> field
#: map `_translate_tiddler_file_inplace` actually writes a `<field>_source`
#: backup for -- today `text`/`caption`, giving `text_source`/
#: `caption_source`) and, one level further back, `commands.
#: _TRANSLATE_MODEL_FIELD` (the MODEL-level prose fields `translate_model_
#: prose` backs up the same way, `content_source` included for a type this
#: constant does not yet cover at the tiddler level). Nothing imports these
#: three lists FROM each other. Checked directly (652/651 fix-round-2
#: review): importing `pdfdrill.commands` from here would NOT actually
#: cycle -- every `commands.py` import of this module is function-local,
#: and none of `commands.py`'s own top-level imports reach back into
#: `docops`. The real reason is layering, not import mechanics: this is a
#: low-level projector, and a low-level projector should not reach up into
#: a 23,000-line CLI-orchestration module to save one hand-synced tuple. A
#: third, genuinely lower-level module that both sides import (e.g. a small
#: `translate_fields.py`) would give real derivation without violating
#: that layering either direction -- not done here because the current
#: enumeration is verified complete for every field the codebase can
#: currently produce, and extracting a module for a 4-tuple was judged not
#: worth the indirection yet. So: hand-synced deliberately, not because a
#: cycle forces it -- add a translated field to either `_TRANSLATE_FIELD`
#: map without a matching entry here and it reopens a NARROWER version of
#: the exact bug finding 1 fixed: a real `<field>_source` backup on the
#: tiddler that `_is_hand_edited` fails to recognise as hand-work. If you
#: add a translated field, add it here too.
_TRANSLATION_MARKERS = ("text_source", "caption_source", "content_source",
                        "translated_lang")


def _is_hand_edited(old_tiddler: dict) -> bool:
    """True if OLD's own prose carries a translation marker
    (`_TRANSLATION_MARKERS` -- written ONLY by `pdfdrill translate`'s
    tiddler-level pass, `_translate_tiddler_file_inplace` in commands.py;
    `tiddlers` alone never writes any of them) or was opened and saved
    inside TiddlyWiki after being written (`modified` strictly newer than
    `created`). `_t()` above stamps both identically on every
    freshly-projected tiddler, so any daylight between them on the OLD file
    is edit history no rebuild can have -- the model does not remember it.

    Deliberately NOT `any(k.endswith("_source") ...)`: that shape matches
    `ref_source`, a field the projector itself writes on every stub
    Reference tiddler (unrelated to translation), and did -- see the
    constant's own comment above."""
    if any(k in old_tiddler for k in _TRANSLATION_MARKERS):
        return True
    created, modified = old_tiddler.get("created"), old_tiddler.get("modified")
    return bool(created and modified and modified > created)


def _is_bare_wiki_edit(old_tiddler: dict) -> bool:
    """True if `_is_hand_edited` is true SOLELY because `modified` >
    `created` -- no translation marker at all (651 re-review, finding 2).

    This is the one hand-edit shape `_stale_base_conflict` can never guard:
    a translation carries its own pre-edit baseline in `<field>_source`, so
    a moved base is detectable; a bare edit made straight in the wiki
    overwrote the field with nothing kept beside it, so there is no
    fingerprint recorded ANYWHERE to compare the model's current rendering
    against. That is a missing FACT, not a missing feature -- the guard
    genuinely cannot be built for this shape without the projector itself
    changing what it stamps onto a tiddler (out/651.txt CONCERN 5). What
    CAN be done cheaply, and is (`merge_updated_tiddlers`'s `unguarded`
    return key): count every restore this fires for, the same
    `footnote_not_narrowed` pattern 650 closed with -- an unmeasurable case
    gets an instrument, not just a sentence in a doc."""
    if any(k in old_tiddler for k in _TRANSLATION_MARKERS):
        return False
    created, modified = old_tiddler.get("created"), old_tiddler.get("modified")
    return bool(created and modified and modified > created)


#: ONE constant, one comment per entry: the field, and why an ordinary
#: `model` + `tiddlers` rebuild cannot regenerate it. Argued against this
#: file's own field vocabulary, `docs/layers/PROPS.md`'s translate/refine
#: props, and `commands.ENRICHMENT_MARKERS` (431's own list of what a model
#: rebuild destroys) -- not merely plausible, checked against all three.
#:
#: What is DELIBERATELY NOT here, and why:
#:   `text_source` / `caption_source` / `content_source` / `translated_lang`
#:     -- the projector never emits any of these itself (grep of this file's
#:     own `["..."] =` / `"...":` vocabulary: zero hits); only
#:     `_translate_tiddler_file_inplace` (commands.py, a POST-process on the
#:     written array) does. They are therefore always "present in OLD,
#:     absent from NEW", restored by the baseline rule above with no
#:     keep-list entry needed. Listing them here would be vacuous -- it
#:     would matter only if the projector itself started writing a
#:     same-named field, which `user_`/`note*` below cover for the reserved
#:     wiki-author namespace, not for these.
#:     NOT the same family as `ref_source`, below KEEP_LIST is checked, and
#:     `_TRANSLATION_MARKERS`/`_is_hand_edited` are careful to name -- a
#:     `*_source`-shaped name is NOT a reliable signature by itself; the
#:     projector writes its OWN `ref_source` on every stub Reference
#:     tiddler (a provenance tag, "citation" vs a filled bibliography
#:     entry), completely unrelated to translation (651 review, finding 1).
#:   `latex_pretail` / `latex_prepunct` / `edit_source` -- real enrichment
#:     markers (`commands.ENRICHMENT_MARKERS`) a `model --force` destroys,
#:     but the projector never puts any of the three onto a TIDDLER at all
#:     (grep of this file: zero hits) -- a tiddler-ARRAY merge cannot keep a
#:     field that was never a tiddler field. `trailing_punct`, the fourth
#:     marker in that same list, IS a tiddler field, and is kept, below.
#:   `tags` -- deliberately excluded, and named rather than left silent (see
#:     out/651.txt): the model recomputes tags freshly every run (kind /
#:     bibkey / tikz / stub tags all describe the CURRENT object), and a
#:     hand-added tag (e.g. the `translated` marker
#:     `_translate_tiddler_file_inplace` adds) is lost on an `--update` merge
#:     even when the SAME title also keeps `text`/`caption` -- that restores
#:     the CONTENT, not the filter tag naming it.
KEEP_LIST: dict[str, KeepEntry] = {
    "text": KeepEntry(
        "the projector rebuilds a Paragraph/Footnote/Sidenote/Abstract "
        "tiddler's `text` deterministically from the model's OWN "
        "realization on every run (650's whole subject) -- restoring it "
        "unconditionally would freeze every future OCR/transclusion fix "
        "onto every such tiddler forever, which is the opposite of what "
        "650 bought. Kept only when OLD's own value is hand-work: "
        "translated in the wiki, or edited after being written.",
        _is_hand_edited),
    "caption": KeepEntry(
        "the same rebuild-from-model path as `text`, for a Section's "
        "heading and for Picture/Diagram/Table's caption. The latter three "
        "are translated at the MODEL layer (`_TRANSLATE_MODEL_FIELD`, "
        "commands.py) with no tiddler-level `caption_source` twin at all, "
        "so `modified` > `created` is the ONLY signal available for them -- "
        "named as a concern in out/651.txt, not papered over: a translate "
        "that never touches `modified` leaves this blind for exactly that "
        "case.",
        _is_hand_edited),
    "trailing_punct": KeepEntry(
        "moved out of `latex` by the SEPARATE `pdfdrill trailingpunct` "
        "command (025), never by `model`/`tiddlers`, and named in "
        "`commands.ENRICHMENT_MARKERS` as an enrichment a model rebuild "
        "destroys. The projector emits it UNCONDITIONALLY, as `\"\"` when "
        "the model has nothing (`e.props.get('trailing_punct', '')`) -- so "
        "a rebuilt model that has not re-run `trailingpunct` yet is "
        "'present in both' with an EMPTY new value, which would blank out "
        "a correct split rather than leave it alone if this were not kept."),
    "latex_refined": KeepEntry(
        "a VERIFIED refinement (`pdfdrill refine`; ink-gate- or "
        "LLM-proposed, human- or automated-verified) held on a TWIN prop "
        "precisely so `latex` itself is never overwritten (PROPS.md, "
        "232/233) -- regenerating it means re-running the paid "
        "verification pipeline, not a `model`/`tiddlers` rebuild, and once "
        "a value is verified a later, unverified pass does not get to "
        "silently replace it."),
    "refined_basis": KeepEntry(
        "evidence FOR `latex_refined` (`_refined_fields`) -- meaningless "
        "detached from it; kept for the same reason, with it."),
    "refined_verified_by": KeepEntry(
        "who/what verified `latex_refined` -- same reasoning as "
        "refined_basis."),
    "refined_author": KeepEntry(
        "provenance of `latex_refined`'s source -- same reasoning."),
    "spoken": KeepEntry(
        "a TTS phonetic spelling (`pdfdrill speak`) a human can correct "
        "for a pronunciation the engine gets wrong; the engine has no way "
        "to reproduce a person's correction, and the field is emitted only "
        "when non-empty (`if f.props.get('spoken')`), so this only ever "
        "fires on a genuine disagreement between two non-empty readings, "
        "never on a document that has simply never run `speak`."),
}

#: Reserved for the wiki author; the projector has never written a field
#: under either prefix (grep of this file's own key vocabulary) and this
#: comment is the promise not to start without updating this list -- a
#: future field that happens to share the name must still lose to the
#: human's, by convention, not by omission.
_KEEP_PREFIXES = ("user_", "note")

#: Fields that can carry a `{{target}}` / `{{target||tpl}}` transclusion.
#: Restoring OLD's value here can dangle if the model's object tree moved
#: (a different footnote count, a renumbered section) between the two
#: builds -- exactly the class of bug 650 fixed one shape of (a stale
#: Realization rendered through the ordinary path). Guarded below, not
#: assumed safe.
_TRANSCLUDE_FIELDS = ("text", "caption")

#: Fields whose ABSENCE from the fresh tiddler IS the model's current
#: answer, not "the model has nothing to say" -- the opposite failure from
#: everything else here, found chasing 651 review finding 1 to its actual
#: end. A Reference tiddler carries `stub`/`ref_source` ONLY while
#: unresolved (`if is_stub: t["stub"] = "true"; t["ref_source"] = ...`,
#: below); their absence means `bibliography`/`bibfetch` resolved it since
#: the OLD build. Once `_is_hand_edited` no longer false-positives on
#: `ref_source` (finding 1's own fix), the merge's baseline "absent from
#: fresh -> restore" rule would STILL reattach `stub`/`ref_source` from a
#: stale OLD stub onto an otherwise-correctly-resolved fresh tiddler --
#: `text` right, `stub` wrong, self-contradictory. These two are therefore
#: never restored merely because they are absent; the fresh (possibly
#: absent) state stands. If both sides carry them, the ordinary rule
#: (fresh wins unless on KEEP_LIST) is untouched -- this only overrides the
#: absent-restore direction.
_ABSENCE_IS_AUTHORITATIVE = ("stub", "ref_source")


def _dangling_targets(value: str, titles: set) -> list:
    """Every `{{target...}}` in `value` whose target is not in `titles`."""
    out = []
    for m in _TRANSCLUDE_RE.finditer(value or ""):
        inner = m.group(1).strip()
        if inner.startswith("!!"):                # {{!!field}} -> no title
            continue
        target = inner.split("||")[0].split("!!")[0].strip()
        if target and target not in titles:
            out.append(target)
    return out


def _stale_base_conflict(field: str, old_tiddler: dict, fresh_value) -> Optional[str]:
    """None if OLD's hand-work still applies cleanly to the CURRENT model;
    else the reason it might not (651 review, finding 2).

    Checking that a restored value's OWN transclusion targets still resolve
    (`_dangling_targets`) is not the same question as whether the CONTENT it
    is a hand-edit OF has since moved -- a paragraph's underlying prose can
    legitimately change between the OLD build and the FRESH one (an OCR fix,
    a re-split, more lines merged in -- 650's own class of correction) with
    every `{{...}}` target it carries still resolving fine. Blindly
    restoring a hand-edit onto content that has moved discards the
    correction silently, with none of the visibility `refused_dangling`/
    `newly_orphaned` give the other two failure classes.

    This CAN be caught, but only for the translation path: OLD's
    `<field>_source` (`_TRANSLATION_MARKERS`) is the pre-translation
    baseline the OLD build itself captured -- the exact value the model's
    OWN untranslated projection produced for this title at THAT time. If
    the model's CURRENT untranslated value (`fresh_value`, i.e. `t[field]`
    before this restore) no longer matches that baseline, the underlying
    content moved and the hand-edit is now translating/correcting
    something the model has since superseded.

    There is NO equivalent baseline for a bare wiki hand-edit with no
    `_source` backup (only `modified` > `created`) -- nothing recorded what
    the text looked like before the edit, so there is no fingerprint to
    compare against and this returns None for that case. Named as a
    remaining, unguardable risk in out/651.txt, not silently assumed safe."""
    backup = old_tiddler.get(f"{field}_source")
    if backup is None or backup == fresh_value:
        return None
    return (f"the model's CURRENT rendering of `{field}` no longer matches "
            f"OLD's own pre-translation baseline (`{field}_source`) -- the "
            f"underlying content moved between the two builds, so OLD's "
            f"hand-edit may be translating/correcting text the model has "
            f"since superseded.")


def _keep_old(field: str, old_tiddler: dict) -> Optional[str]:
    """None if the model's NEW value should win; else the reason OLD wins."""
    entry = KEEP_LIST.get(field)
    if entry is not None:
        if entry.predicate is None or entry.predicate(old_tiddler):
            return entry.reason
        return None
    if any(field.startswith(p) for p in _KEEP_PREFIXES):
        return ("reserved wiki-author namespace (user_/note*); never "
                "written by the projector.")
    return None


def merge_updated_tiddlers(fresh: list, old: list) -> dict:
    """The `--update` merge (651). Match BY TITLE, exact (650: a title names
    the same object across a rebuild). For each match: a field in OLD and
    absent from the matching NEW tiddler is restored; a field in both is the
    model's unless `_keep_old` says otherwise. An OLD title with no match in
    `fresh` is NOT inserted (650: titles survive a rebuild, so an unmatched
    one is stale, not merely renamed) -- it is counted and returned, never
    silently dropped. A kept/restored `text`/`caption` that would dangle a
    transclusion (the model's object tree moved between the two builds) is
    refused and counted instead of applied; one whose OLD `<field>_source`
    baseline no longer matches the model's CURRENT untranslated rendering
    (the underlying content itself moved, not just a target -- 651 review,
    finding 2) is refused and counted separately, for the SAME reason --
    the `footnote_not_narrowed` pattern (650): anything this merge refuses
    to do is counted, not silent. There is NO equivalent guard for a bare
    wiki hand-edit with no `_source` backup (`modified` > `created` alone,
    `_is_bare_wiki_edit`) -- nothing was ever recorded to compare the
    model's current rendering against, so `_stale_base_conflict` cannot see
    a moved base for it. That case genuinely cannot be guarded (out/651.txt
    CONCERN 5) -- but per the SAME "counted, not silent" rule, it is not
    left as a sentence in a doc either: every restore this shape fires for
    is counted under `unguarded` (651 re-review, finding 2).

    Mutates and returns the tiddlers in `fresh` in place; does not touch
    `old`. Returns {merged, restored, unmatched, unmatched_by_kind,
    refused_dangling, refused_stale_base, newly_orphaned, unguarded}:
      merged            `fresh`, with matched tiddlers patched in place
      restored          {title: {field: reason}} -- every field this run changed
      unmatched         OLD titles with no match in `fresh`, sorted
      unmatched_by_kind {kind: count} via `parse_title` ("unparsed" for the rest)
      refused_dangling  {title: {field: reason}} -- restores refused: the OLD
                        value's OWN transclusion target doesn't exist any more
      refused_stale_base {title: {field: reason}} -- restores refused: OLD's
                        pre-translation baseline no longer matches the
                        model's current rendering, i.e. the CONTENT moved
      newly_orphaned    titles reachable in `fresh` before the merge that a
                        restored `text`/`caption` made unreferenced -- the
                        OTHER direction from `refused_dangling` (a restored
                        value pointing at nothing, vs. a restored value that
                        drops a citation/footnote marker the fresh prose still
                        carried). Not refused -- the field itself is still
                        hand-work and still wins -- but counted, not silent,
                        the same `footnote_not_narrowed` pattern: measured
                        live on penev_A (out/651.txt) when a hand-typed
                        replacement paragraph did not carry the two `{{...
                        ||CIT}}` markers its own fresh text did.
      unguarded         {title: {field: reason}} -- a restore that DID
                        proceed (it is also in `restored`) but on a bare
                        `modified` > `created` signal with no baseline at
                        all to check the content against -- unlike
                        `refused_stale_base`, this is not refused (there is
                        nothing to compare, so nothing to refuse over); it
                        is the one shape `_stale_base_conflict` can never
                        see, counted rather than merely described.
    """
    all_titles = {t.get("title") for t in fresh}
    by_title = {t.get("title"): t for t in old if t.get("title")}
    restored: dict = {}
    refused: dict = {}
    refused_stale: dict = {}
    unguarded: dict = {}
    matched_titles: set = set()
    unreferenced_before = set(tiddler_integrity(fresh)["unreferenced"])
    for t in fresh:
        title = t.get("title")
        o = by_title.get(title)
        if o is None:
            continue
        matched_titles.add(title)
        changes: dict = {}
        skipped: dict = {}
        skipped_stale: dict = {}
        unguarded_here: dict = {}
        for field, ovalue in o.items():
            if field == "title":
                continue
            present_in_new = field in t
            if not present_in_new and field in _ABSENCE_IS_AUTHORITATIVE:
                continue    # the model's absence IS the answer; never restore
            if present_in_new:
                fresh_value = t[field]
                if fresh_value == ovalue:
                    continue
                why = _keep_old(field, o)
                if not why:
                    continue
            else:
                fresh_value = None
                why = "restored (absent from the fresh projection)"
            if field in _TRANSCLUDE_FIELDS:
                if present_in_new:
                    stale = _stale_base_conflict(field, o, fresh_value)
                    if stale:
                        skipped_stale[field] = stale
                        continue
                bad = _dangling_targets(ovalue, all_titles)
                if bad:
                    skipped[field] = (
                        "kept the FRESH value instead -- the OLD value would "
                        f"dangle on {bad[:3]} (the model's object tree moved "
                        "between the two builds).")
                    continue
            t[field] = ovalue
            changes[field] = why
            if (present_in_new and field in _TRANSCLUDE_FIELDS
                    and _is_bare_wiki_edit(o)):
                unguarded_here[field] = (
                    "restored on `modified` > `created` alone -- no "
                    "translation marker, so no pre-edit baseline exists to "
                    "check the underlying content against; a moved base "
                    "cannot be detected for this shape (out/651.txt "
                    "CONCERN 5).")
        if changes:
            restored[title] = changes
        if skipped:
            refused[title] = skipped
        if skipped_stale:
            refused_stale[title] = skipped_stale
        if unguarded_here:
            unguarded[title] = unguarded_here
    unmatched = sorted(set(by_title) - matched_titles)
    unmatched_by_kind: dict = {}
    for title in unmatched:
        parsed = parse_title(title)
        key = parsed.kind if parsed else "unparsed"
        unmatched_by_kind[key] = unmatched_by_kind.get(key, 0) + 1
    unreferenced_after = set(tiddler_integrity(fresh)["unreferenced"])
    newly_orphaned = sorted(unreferenced_after - unreferenced_before)
    return {"merged": fresh, "restored": restored, "unmatched": unmatched,
            "unmatched_by_kind": dict(sorted(unmatched_by_kind.items())),
            "refused_dangling": refused, "refused_stale_base": refused_stale,
            "newly_orphaned": newly_orphaned, "unguarded": unguarded}


def keep_list_report() -> list:
    """KEEP_LIST as printable lines: field, whether it is conditional, and
    the reason -- what `--update` prints and what out/651.txt records."""
    lines = []
    for field, entry in KEEP_LIST.items():
        cond = " [conditional: OLD must itself show hand-work]" if entry.predicate else ""
        lines.append(f"{field}{cond}: {entry.reason}")
    lines.append(f"(field prefixes) {'/'.join(_KEEP_PREFIXES)}*: reserved wiki-author "
                "namespace; never written by the projector.")
    return lines


def _bibtag(bibkey: str) -> str:
    """The bibkey as a single TiddlyWiki tag ([[...]]-wrapped if it has spaces)."""
    bibkey = bibkey or "DOC"
    return f"[[{bibkey}]]" if (" " in bibkey) else bibkey


_TIKZ = re.compile(r"\\begin\{(?:tikzpicture|tikzcd|circuitikz)\}|\\tikz\b"
                   r"|\\(?:draw|node|tikzset|usetikzlibrary)\b")



def reference_title(bibkey: str, citekey: str, index: int) -> str:
    """Title of a Reference (bibliography entry) tiddler."""
    from pdfdrill.citekeys import citation_title
    return citation_title(bibkey, citekey, index + 1)


def citation_placeholder_title(bibkey: str, citekey: str) -> str:
    """Title of the stand-in tiddler for a citekey with no Reference behind it.

    Deliberately the SAME name the Reference would get: the marker baked into
    the prose points there, so the placeholder is what makes the link resolve
    until `bibsource`/`bibliography` supplies the real entry, which then simply
    takes the same title.
    """
    from pdfdrill.citekeys import citation_title
    return citation_title(bibkey, citekey)


_REF_CMD = re.compile(
    r"\\(?:eqref|autoref|cref|Cref|cpageref|pageref|nameref|ref)\s*\{([^}]+)\}")
_CAPTION_FONT = re.compile(
    r"\\(?:texttt|textbf|textit|textsf|textrm|textsc|emph|mathrm|mathbf)"
    r"\s*\{([^{}]*)\}")


def caption_to_wikitext(caption: str, label_to_title: dict) -> str:
    r"""Render a LaTeX section/float caption as TiddlyWiki: resolve the
    `\ref`-family to a `<$link>` when the label is known (an equation/algorithm/
    section we have a tiddler for), else show the bare `(label)`; unwrap
    `\texttt`/`\textbf`/… font commands; turn `~` ties into spaces. The raw
    LaTeX is kept separately on the tiddler's `caption_latex` field, and the
    text transcludes this via `{{!!caption}}`.

    A `\ref` to a theorem/lemma label (e.g. `thm:scaling`) stays `(thm:scaling)`
    until theorem/proof objects are extracted — then it resolves to the link."""
    if not caption:
        return caption or ""
    s = caption.replace("~", " ")
    s = _CAPTION_FONT.sub(r"\1", s)

    def _ref(m):
        lab = m.group(1).strip()
        tgt = label_to_title.get(lab)
        return f'<$link to="{tgt}">{lab}</$link>' if tgt else f"({lab})"

    s = _REF_CMD.sub(_ref, s)
    return re.sub(r"[ \t]+", " ", s).strip()


# Content tiddlers are emitted as Markdown (the templates stay vnd.tiddlywiki —
# pure widget machinery). Only WikiText HEADINGS need converting globally
# (`! ` → `# `): they are line-anchored so there is no clash with math (`f''`,
# `a!`, `//`); the few bold/italic spans we emit are written as Markdown at
# their source (theorem/proof/placeholder), avoiding the `''`-vs-double-prime
# hazard. Transclusions `{{…||TPL}}` and widgets `<$latex>`/`<$link>` are kept
# verbatim (the TiddlyWiki Markdown plugin renders them).
_WT_HEADING = re.compile(r"^(!{1,6})[ \t]+", re.M)


def _to_markdown(text: str) -> str:
    if not text:
        return text
    return _WT_HEADING.sub(lambda m: "#" * len(m.group(1)) + " ", text)


def _alpha_label(n: int) -> str:
    """1->A, 2->B, … 26->Z, 27->AA (spreadsheet-column style) — LaTeX's
    appendix top-level numbering."""
    s = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(ord("A") + r) + s
    return s


def fractal_index(doc) -> dict[str, str]:
    """Hierarchical section number (1, 1.1, 2, 2.3, 2.3.1) per Section id,
    from the flow-ordered sections + their `level`. This is the chapter.
    section.subsection index the TOC/xref needs — distinct from the model's
    `section_number`, which is only a flat sequential counter.

    Two refinements: the index is anchored to the MINIMUM section level present
    (so a `\\section`-only paper numbers 1, 2, 3 — not 1.1, 1.2), and sections
    flagged `is_appendix` (set from the LaTeX `\\appendix`) get LETTERED
    top-level numbers (A, B, …; subsections A.1) — connecting `\\appendix` to
    the TOC analysis."""
    secs = sorted((o for o in doc.objects_of_type("Section")),
                  key=lambda o: o.props.get("flow_index") or 0)
    if not secs:
        return {}
    base = min(max(1, int(s.props.get("level") or 1)) for s in secs)
    counters: list[int] = []
    out: dict[str, str] = {}
    in_appendix = False
    for s in secs:
        lvl = max(1, int(s.props.get("level") or 1))
        rel = lvl - base + 1                       # 1-based level relative to top
        if s.props.get("is_appendix") and not in_appendix:
            in_appendix = True
            counters = []                          # restart top counter for A, B, …
        if rel <= len(counters):
            counters = counters[:rel]
            counters[rel - 1] += 1
        else:
            counters += [1] * (rel - len(counters))
        if in_appendix:
            out[s.id] = ".".join(_alpha_label(c) if i == 0 else str(c)
                                 for i, c in enumerate(counters))
        else:
            out[s.id] = ".".join(str(c) for c in counters)
    return out


# LaTeX sectioning commands that MathPix sometimes leaves inside a paragraph
# body (`\section*{...}`) instead of tagging the line as a section header. The
# PARA template is `<p>{{!!text}}</p>` and KaTeX only renders math, so these
# render as the literal string. Convert to the native WikiText heading the
# document uses (`!`/`!!`/`!!!`). Longest command first so `subsubsection`
# isn't shadowed by `section`. Title taken as the first brace group (titles
# don't nest braces in practice).
# Match the command + opening brace; the title (which may itself contain
# balanced braces, e.g. a `{{...||FO}}` transclusion) is walked brace-balanced.
# Longest command first so `subsubsection` isn't shadowed by `section`.
_SECTIONING_HEAD = re.compile(
    r"\\(chapter|subsubsection|subsection|section)\*?\s*\{")
_HEADING_LEVEL = {"chapter": "!", "section": "!", "subsection": "!!",
                  "subsubsection": "!!!"}


#: A private, never-rendered marker inserted between the backslash and the
#: bracket of a math delimiter, so `_substitute_residual_inline_math` cannot
#: match it. U+0000 cannot occur in MathPix output (it is not valid in JSON
#: text) and `_unmask_math` removes every one before the text is returned, so
#: it never reaches a tiddler. Masking rather than offset-tracking is what
#: makes the refusal survive the footnote and picture passes that rewrite the
#: string in between (676, review B2).
_MASK = "\x00"
_MASK_DELIMS = re.compile(r"\\([()\[\]])")


def _mask_math(text: str) -> str:
    return _MASK_DELIMS.sub(lambda m: "\\" + _MASK + m.group(1), text or "")


def _unmask_math(text: str) -> str:
    return (text or "").replace(_MASK, "")


def latex_sectioning_to_wikitext(text: str) -> str:
    """Convert leaked LaTeX sectioning commands in prose to WikiText headings.

    `\\section*{X}` -> `! X`, `\\subsection{X}` -> `!! X`, etc. The title is
    extracted with a balanced-brace walk so a `{{...||FO}}` transclusion inside
    it survives. The heading is put on its own line (WikiText headings must
    start a line); runs of blank lines are collapsed. No-op without a `\\`.
    """
    if not text or "\\" not in text:
        return text
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        m = _SECTIONING_HEAD.search(text, i)
        if not m:
            out.append(text[i:])
            break
        out.append(text[i:m.start()])
        depth, j = 1, m.end()
        while j < n and depth > 0:
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
            j += 1
        if depth != 0:                       # unbalanced — leave the rest as-is
            out.append(text[m.start():])
            break
        title = text[m.end():j - 1].strip()
        out.append(f"\n\n{_HEADING_LEVEL[m.group(1)]} {title}\n\n")
        i = j
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()


# Footnote anchor patterns (MathPix produces variations like \({ }^{1}\) or { }^{1}).
_FN_REF_RE = re.compile(r"\\\(\s*\{\s*\}\s*\^\s*\{\s*(\d+)\s*\}\s*\\\)|\{\s*\}\s*\^\s*\{\s*(\d+)\s*\}")

#: 640 fix round 1 — a mathpix line type NO Paragraph is ever built from
#: (`ParagraphProcessor._BREAK_TYPES` stops a paragraph at every one), so a
#: Citation anchored here is never a Paragraph's OWN line. See
#: `_build_inline_subs` for why a substitution recorded on one is refused
#: rather than merely unused. Kept in sync by hand with
#: `pdfdrill.bibliography._CAPTION_CELL_TYPES`, the set 640 taught
#: `detect_numeric_citations` to scan — this is the other side of that fix.
_NON_PROSE_LINE_TYPES = ("simple_cell", "complex_cell", "table_spanning_cell",
                         "table_split_cell", "diagram")
_INCLUDEGRAPHICS_RE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}")
_MD_IMG_RE = re.compile(r"!\[[^\]]*\]\((https?://[^\s)]+)\)")
_CDN_URL_RE = re.compile(r"https?://cdn\.mathpix\.com/cropped/[^\s)\]\}\"<>]+")

# Block-level content types listed inside a Section tiddler's body.
# Formulas/Citations/Footnotes do NOT appear at block level — they're inline.
# 262 — "Toc" removed: a derived object is not transcluded into the section it
# happens to sit in. This projection rebuilds the table from the section
# headers by filter, so embedding a frozen copy of it inside one of those very
# sections was a duplicate pointing at its own source.
_BLOCK_TYPES_IN_SECTION = {
    "Paragraph", "Equation", "Table", "Picture", "Diagram",
    "ListItem", "Abstract", "Sidenote",
}


def _svg_token(obj) -> str:
    """A per-object id prefix, so each figure's dvisvgm ids are its own."""
    from pdfdrill.svg_ids import safe_token
    return safe_token(getattr(obj, "id", "") or "")


class TiddlyWikiProjector(BaseProjector):

    def output_extension(self) -> str:
        return ".tiddlers.json"

    def project(self, doc: Document) -> str:
        bibkey = doc.meta.get("bibkey", "DOC")

        title, inv = self._assign_titles(doc, bibkey)

        # Footnote lookup-by-refnum for inline substitution.
        fn_by_refnum: dict[str, str] = {}
        for fn in inv["footnotes"]:
            rn = fn.props.get("refnum")
            if rn is not None and str(rn) not in fn_by_refnum:
                fn_by_refnum[str(rn)] = title[fn.id]

        # Reference tiddler titles by citekey, so in-text citations can link
        # straight to the bibliographic entry instead of a placeholder.
        ref_title_by_key: dict[str, str] = {}
        ref_title_by_number: dict[str, str] = {}
        for r in inv["references"]:
            rk = (r.props.get("citekey") or "").lower()
            if rk:
                ref_title_by_key[rk] = title[r.id]
            num = r.props.get("number")
            if num is not None:
                ref_title_by_number[str(num)] = title[r.id]

        # Citation tiddler titles, deduplicated by citekey. Prefer a matching
        # Reference (exact or surname-prefix); fall back to a placeholder.
        cit_title_by_key: dict[str, str] = {}
        cit_placeholders: dict[str, str] = {}
        for c in inv["citations"]:
            ck = (c.props.get("citekey") or "").strip()
            if not ck or ck in cit_title_by_key:
                continue
            cl = ck.lower()
            ref_t = (ref_title_by_number.get(ck) if ck.isdigit() else None) \
                or ref_title_by_key.get(cl) or next(
                (t for k, t in ref_title_by_key.items()
                 if len(cl) >= 3 and k.startswith(cl)), None)
            if ref_t:
                cit_title_by_key[ck] = ref_t
            else:
                # SAME title the baked `{{…||CIT}}` marker points at — a
                # placeholder under a different name can never satisfy it.
                cit_title_by_key[ck] = cit_placeholders[ck] = \
                    citation_placeholder_title(bibkey, ck)
        self._cit_placeholders = cit_placeholders
        # 639 -- the model (010) now creates a stub Reference for every
        # cited key at first Citation, so this placeholder path should be
        # reached for NONE of them; it survives only as a fallback for a
        # citekey with no Reference object at all. Count every time it
        # still fires, so a document where it fires unexpectedly is visible
        # in the command's own report rather than silently degrading.
        self.bump("citation_placeholders_fired", len(cit_placeholders))

        # Inline-picture URL → title (only for pictures that originated
        # within text lines, NOT for figure-line Pictures which are block-level).
        inline_url_to_title: dict[str, str] = {}
        for pic in inv["pictures"]:
            if pic.props.get("from_line_type") == "figure":
                continue
            url = pic.props.get("url")
            if url and url not in inline_url_to_title:
                inline_url_to_title[url] = title[pic.id]

        # Equation-number -> tiddler title, for in-text reference substitution
        # ("(1)" in body text -> {{<eq>||FREF}}). Longest first so "(10)" wins
        # over "(1)".
        self._eqref_map = sorted(
            ((e.props.get("equation_number"), title[e.id]) for e in inv["equations"]
             if e.props.get("equation_number")),
            key=lambda kv: -len(kv[0]),
        )

        subs_by_line = self._build_inline_subs(doc, inv, title, cit_title_by_key)

        out = self._emit_tiddlers(
            doc, bibkey, inv, title,
            fn_by_refnum, cit_title_by_key, inline_url_to_title, subs_by_line,
        )
        self.bump("tiddlers_emitted", len(out))
        from pdfdrill import jsonio as _jsonio
        return _jsonio.dumps(out, indent=2)

    # ----- phase 1: inventory + stable titles -----

    def _assign_titles(
        self, doc: Document, bibkey: str,
    ) -> tuple[dict[str, str], dict[str, list[DocObject]]]:
        """
        Collect every object type in its stable emission order and assign each
        a tiddler title. Returns (title-by-id, inventory) so the emission phase
        can reuse the same ordered lists without re-sorting.
        """
        inv: dict[str, list[DocObject]] = {
            # a float's caption paragraph is printed with its float (held_lines)
            "paragraphs": self._sort_by_flow(
                [p for p in doc.objects_of_type("Paragraph")
                 if not printed_with_its_float(p, doc)]),
            "sections":   self._sort_by_flow(doc.objects_of_type("Section")),
            "equations":  self._sort_by_flow(doc.objects_of_type("Equation")),
            "formulas":   self._sort_by_flow(doc.objects_of_type("Formula")),
            "citations":  self._sort_by_flow(doc.objects_of_type("Citation")),
            "pictures":   self._sort_by_flow(doc.objects_of_type("Picture")),
            "diagrams":   self._sort_by_flow(doc.objects_of_type("Diagram")),
            "tables":     self._sort_by_flow(doc.objects_of_type("Table")),
            "footnotes":  self._sort_by_flow(doc.objects_of_type("Footnote")),
            "sidenotes":  self._sort_by_flow(doc.objects_of_type("Sidenote")),
            "list_items": self._sort_by_flow(doc.objects_of_type("ListItem")),
            "abstracts":  self._sort_by_flow(doc.objects_of_type("Abstract")),
            "tocs":       self._sort_by_flow(doc.objects_of_type("Toc")),
            "references": self._sort_by_flow(doc.objects_of_type("Reference")),
            "ltx":        self._sort_by_flow(doc.objects_of_type("LtxCommand")),
            "theorems":   self._sort_by_flow(doc.objects_of_type("Theorem")),
            "proofs":     self._sort_by_flow(doc.objects_of_type("Proof")),
            "pages":      sorted(doc.objects_of_type("Page"),
                                 key=lambda o: o.props.get("page_number", 0)),
        }

        title: dict[str, str] = {}
        for i, p in enumerate(inv["paragraphs"]):
            title[p.id] = title_for(bibkey, "Paragraph", i + 1)
        for i, s in enumerate(inv["sections"]):
            title[s.id] = title_for(bibkey, "Section", i + 1)
        # EQ/FO titles come from the shared helper, so any other consumer
        # (e.g. `pdfdrill formulas`, which emits the `{{id||FO}}` placeholders
        # for an external SRE/de-macro pipeline) numbers them IDENTICALLY.
        title.update(math_titles(doc, bibkey))
        title.update(region_titles(doc, bibkey))
        # 644 — the footnote number is the object's POSITION in the flow, not
        # its printed `refnum`. Refnums restart on every page, so `FN<refnum>`
        # gave ONE title to up to six Footnote objects (646 measured 17 such
        # collisions on penev_A, 13 on penev_B): five bodies vanished into the
        # sixth on import, and no count in the audit could see it. A title
        # names exactly one object. The printed number is unchanged — it stays
        # in the `refnum` FIELD, which is what the `FN` template renders.
        for i, fn in enumerate(inv["footnotes"]):
            title[fn.id] = title_for(bibkey, "Footnote", i + 1)
        for i, s in enumerate(inv["sidenotes"]):
            title[s.id] = title_for(bibkey, "Sidenote", i + 1)
        for i, li in enumerate(inv["list_items"]):
            title[li.id] = title_for(bibkey, "ListItem", i + 1)
        for i, a in enumerate(inv["abstracts"]):
            title[a.id] = title_for(bibkey, "Abstract", i + 1)
        for i, t in enumerate(inv["tocs"]):
            title[t.id] = title_for(bibkey, "Toc", i + 1)
        for pg in inv["pages"]:
            title[pg.id] = title_for(bibkey, "Page",
                                     int(pg.props.get("page_number") or 0))
        for i, ref in enumerate(inv["references"]):
            title[ref.id] = reference_title(bibkey, ref.props.get("citekey") or "",
                                            i)
        for i, o in enumerate(inv["ltx"]):           # use the title baked at build
            title[o.id] = o.props.get("title") or title_for(bibkey, "LtxCommand", i + 1)
        for i, o in enumerate(inv["theorems"]):
            title[o.id] = title_for(bibkey, "Theorem", i + 1)
        for i, o in enumerate(inv["proofs"]):
            title[o.id] = title_for(bibkey, "Proof", i + 1)
        return title, inv

    # ----- phase 2: per-line inline substitution index -----

    def _build_inline_subs(
        self, doc: Document, inv: dict[str, list[DocObject]],
        title: dict[str, str], cit_title_by_key: dict[str, str],
    ) -> dict:
        """
        Build {line_anchor -> [(offset, length, replacement), ...]} for the
        inline elements that carry explicit sub-line offsets: formulas and
        citations.
        """
        subs_by_line: dict = defaultdict(list)

        # A Formula occurring on a table cell, a section heading, a title, a
        # TOC entry or a figure label is NOT a transclusion site --- see
        # docmodel/line_types.py. `FormulaProcessor` stopped creating those
        # objects, but a model built before that change still carries them,
        # and this projection is what a reader sees; refusing the
        # SUBSTITUTION here keeps an old model's prose correct without a
        # corpus-wide rebuild. Per OCCURRENCE, not per object: the same
        # LaTeX de-duplicates to one Formula, so a reading that appears in
        # both a cell and a sentence keeps its sentence.
        for f in inv["formulas"]:
            replacement = "{{" + title[f.id] + "||FO}}"
            for r in f.realizations:
                if (r.stream != "mathpix_lines" or r.role != "surface"
                        or r.start is None):
                    continue
                forbidden = line_types.family(
                    line_types.line_type_at(doc, r.start))
                if forbidden:
                    self.bump("formula_subs_refused_%s" % forbidden)
                    continue
                off = r.props.get("offset")
                ln = r.props.get("length")
                if isinstance(off, int) and isinstance(ln, int):
                    subs_by_line[r.start].append((off, ln, replacement))
                    self.bump("formula_inline_subs")

        # 645 — CITATIONS ARE SUBSTITUTED BY GROUP, not one at a time.
        # A citation group (`[a, b]`, `(Smith 1999; Jones 2001)`) is several
        # Citation objects over ONE stretch of prose. Substituting each on its
        # own left the source brackets standing around every key, and the
        # `CIT` template renders its own, so the reader got `[[a], [b]]`.
        # (Before 645 the three `bibliography.py` detectors also gave EVERY
        # key in a group the span of the WHOLE group; `_apply_line_substitu-
        # tions` then accepted one and dropped the rest as overlaps — 14 of
        # penev_A's 81 citations lost, 12 of 52 REF tiddlers linked from
        # nothing, 646-c. They record a per-key span now, so the overlap rule
        # no longer fires on a group at all.) One group, one substitution,
        # one `{{REF||CIT}}` per distinct key in source order, and everything
        # between them kept verbatim — see `_citation_groups`.
        cit_spans: dict = defaultdict(list)
        mp_stream = doc.streams.get("mathpix_lines")
        for c in inv["citations"]:
            ck = (c.props.get("citekey") or "").strip()
            ct = cit_title_by_key.get(ck)
            if not ct:
                continue
            placed = False
            blocked = False
            for r in c.realizations:
                if (r.stream == "mathpix_lines" and r.role == "surface"
                        and r.start is not None):
                    off = r.props.get("offset")
                    ln = r.props.get("length")
                    if isinstance(off, int) and isinstance(ln, int):
                        # 640 fix round 1 — a citation anchored on a line
                        # whose OWN type is a table cell or a figure caption
                        # (`bibliography.detect_numeric_citations` scans
                        # these too, 640) is never placed here. TW has no
                        # mechanism that consumes a substitution recorded on
                        # one — a Table's `raw_text` and a Picture/Diagram's
                        # `caption` are copied RAW, unlike LaTeX's `_cite` —
                        # so the only way it could ever be APPLIED is by
                        # riding along inside `_transclude_paragraph`'s
                        # `slice_anchors(start, end)` sweep of an unrelated,
                        # wider Paragraph span (the 646 doubly-claimed-anchor
                        # shape): a citation on a `simple_cell` line spliced
                        # into a Paragraph whose realization happens to
                        # include that anchor. Recording it here is pure risk
                        # with no payoff.
                        payload = (mp_stream.payload.get(r.start, {})
                                  if mp_stream else {})
                        if payload.get("type") in _NON_PROSE_LINE_TYPES:
                            blocked = True
                            continue
                        cit_spans[r.start].append((off, ln, ct))
                        placed = True
            if not placed:
                if blocked:
                    # Counted exactly like the LaTeX projector's
                    # `citations_outside_running_text`: a real span exists,
                    # but on a line no emitted block legitimately owns.
                    self.bump("citations_outside_running_text")
                else:
                    # Rule 5 — a Citation with no sub-anchor span cannot be put
                    # back into the prose and a position is never invented for it.
                    # It is COUNTED so a document where this happens says so.
                    self.bump("citations_without_a_span")

        for anchor, spans in cit_spans.items():
            for off, length, repl, n_keys in self._citation_groups(
                    doc, anchor, spans):
                subs_by_line[anchor].append((off, length, repl))
                self.bump("citation_inline_subs", n_keys)

        return subs_by_line

    def _citation_groups(self, doc: Document, line_anchor, spans):
        """Merge one line's citation spans into GROUPS and build a LOSSLESS
        replacement for each.

        Yields `(offset, length, replacement, distinct keys)`. The grouping, the
        bracket-flank test and the lossless interleave live in
        `docops.citation_spans` — 642 moved them there so the LaTeX projector
        reads the SAME groups off the same line instead of deriving them a
        second time. What stays here is what is written OVER a group: one
        `{{<REF title>||CIT}}` per distinct key, with every character between
        the recognised spans emitted verbatim (`group_text_kept`), and the
        flanking `[...]`/`(...)` pair swallowed because the `CIT` template
        renders the brackets itself.
        """
        text = _cspans.line_text(doc, line_anchor)
        for g in _cspans.groups(
                text, spans,
                on_out_of_bounds=lambda: self.bump("citation_span_out_of_bounds")):
            repl = _cspans.interleave(
                text, g, lambda ct: "{{" + ct + "||CIT}}",
                on_text_kept=lambda n: self.bump("group_text_kept", n))
            yield g.start, g.length, repl, len(g.payloads)

    # ----- phase 3: tiddler emission -----

    def _emit_tiddlers(
        self, doc: Document, bibkey: str, inv: dict[str, list[DocObject]],
        title: dict[str, str], fn_by_refnum: dict[str, str],
        cit_title_by_key: dict[str, str], inline_url_to_title: dict[str, str],
        subs_by_line: dict,
    ) -> list[dict]:
        out: list[dict] = []
        out.extend(self._templates(bibkey))

        # Synthetic Formula tiddlers for inline math that wraps across line
        # boundaries (FormulaProcessor scans per-line and misses these).
        # key: title -> {"latex": str, "display": bool}
        synthetic_formulas: dict[str, dict] = {}

        # Pages
        for pg in inv["pages"]:
            t = self._t(
                title[pg.id],
                f"Page {pg.props.get('page_number')} of *{bibkey}*.",
                f"page {_bibtag(bibkey)}",
            )
            t["page"] = self._p3(pg.props.get("page_number"))
            if pg.props.get("image_id"):
                t["image_id"] = pg.props["image_id"]
            if pg.props.get("is_blank"):
                t["is_blank"] = "true"
            out.append(t)

        # Paragraphs (with inline transclusions baked into text).
        for p in inv["paragraphs"]:
            transcluded = self._transclude_paragraph(
                p, doc, subs_by_line, fn_by_refnum, inline_url_to_title,
                synthetic_formulas, bibkey,
            )
            t = self._t(
                title[p.id], transcluded,
                f"paragraph {_bibtag(bibkey)}",
            )
            t["page"] = self._p3(p.props.get("page"))
            if p.props.get("first_line_index") is not None:
                t["line"] = str(p.props["first_line_index"])
            ps_id = p.props.get("parent_section")
            if ps_id and ps_id in title:
                t["parent_section"] = title[ps_id]
            # Preserve the raw text if a mutator (e.g. Dehyphenate) saved it.
            if "text_raw" in p.props:
                t["text_raw"] = p.props["text_raw"]
            # A heading-residual-cleaned paragraph carries its sectioning kind +
            # number as fields (the LaTeX command was stripped from the text).
            if p.props.get("heading_residual_cleaned"):
                t["kind"] = p.props.get("kind", "")
                t["refnum"] = p.props.get("refnum", "")
                t["heading_residual_cleaned"] = "true"
            self.bump("para_tiddlers")
            out.append(t)

        # label -> tiddler title, for resolving \ref in captions (equations,
        # algorithms, …; theorem/proof labels resolve once those objects exist).
        label_to_title = {
            lab: title[o.id] for o in doc.objects.values()
            if (lab := (o.props.get("label") or "").strip()) and o.id in title}

        # Sections: the text leads with `! {{!!caption}}` (the heading renders
        # the caption field), the caption field is \ref-resolved wikitext, and
        # the verbatim LaTeX caption is preserved on `caption_latex`.
        for s in inv["sections"]:
            raw_cap = s.props.get("caption") or ""
            cap = caption_to_wikitext(raw_cap, label_to_title)
            body = "! {{!!caption}}\n\n" + self._section_body(s, doc, title)
            t = self._t(
                title[s.id], body,
                f"section {_bibtag(bibkey)}",
            )
            t["level"] = str(s.props.get("level", 1))
            t["section_number"] = s.props.get("section_number") or ""
            t["caption"] = mathdelims.to_tiddlywiki(cap)
            if raw_cap != cap:                       # caption carried LaTeX (\ref/font)
                t["caption_latex"] = raw_cap
            t["page"] = self._p3(s.props.get("page"))
            t["kind"] = s.props.get("cmd") or "section"
            if s.parent and s.parent in title:
                t["parent_section"] = title[s.parent]
            elif s.parent:
                t["parent_section"] = bibkey
            out.append(t)

        # 550 — THE FO ROW STOPS BEING THE POOREST ROW IN THE PROJECTION.
        #
        # An inline formula had no page, no confidence, no region and so no
        # crop. 527 measured what that costs: 91.6% of the corpus's maths
        # items are inline, so the richest signal in a document described the
        # smallest part of it. The model carries the page; the confidence and
        # the region belong to the LINE the formula was printed in, and
        # `meta.source_path` is that lines.json.
        #
        # The join is 535's: EXACT VALUE on the FIRST occurrence in document
        # order. Not containment — `P` matched a line about "the past" — and
        # not a positional walk, because the model holds one Formula per
        # DISTINCT VALUE and the two sequences are not parallel.
        #
        # THIS IS ONE BOUNDARY ON PURPOSE. Doing it here means report.pdf, B,
        # formula-report.html and every other consumer of the projection get
        # it at once, instead of each re-deriving it from lines.json.
        _host = {}
        try:
            from pdfdrill import inlinectx as _ictx
            _lines_path = doc.meta.get("source_path") or ""
            if _lines_path and str(_lines_path).endswith(".lines.json") \
                    and Path(_lines_path).is_file():
                _host = _ictx.first_occurrences(_ictx.load_spans(_lines_path))
        except Exception:
            _host = {}

        # Formulas
        for f in inv["formulas"]:
            t = self._t(
                title[f.id],
                "<$latex text={{!!latex}} displayMode={{!!displayMode}} />{{!!trailing_punct}}",
                f"formula {_bibtag(bibkey)}",
            )
            t["latex"] = f.props.get("latex", "")
            # 025: the character lives in the TEXT FIELD beside the
            # widget — the widget holds only mathematics
            t["trailing_punct"] = f.props.get("trailing_punct", "")
            t["displayMode"] = "true" if f.props.get("display") else "false"
            # caption = the LaTeX, so the (otherwise opaque) tiddler is
            # self-describing in any listing / for an LLM resolving transclusions.
            t["caption"] = t["latex"]
            # Keep the verbatim author source (may use private macros) alongside
            # the expanded `latex` that <$latex>/KaTeX actually renders.
            if f.props.get("latex_original"):
                t["latex_original"] = f.props["latex_original"]
            # The SPEECH rendering belongs in the wiki next to the formula it
            # describes — a consumer reading tiddlers (an audit, a screen
            # reader) should not have to open the model to find it.
            if f.props.get("spoken"):
                t["spoken"] = f.props["spoken"]
            # 550 — the page is the OBJECT's; the confidence and the region are
            # the HOST LINE's, and `confidence_of` says so on the tiddler
            # rather than leaving a reader to assume a formula was scored.
            # 147: two instruments in adjacent cells must each be named.
            if f.props.get("page") not in (None, ""):
                t["page"] = str(f.props["page"])
            _ctx = _host.get((f.props.get("latex") or "").strip())
            if _ctx is not None:
                from pdfdrill.inlinectx import context_of as _ctx_of
                _c = _ctx_of(_ctx)
                if _c.get("page") and not t.get("page"):
                    t["page"] = str(_c["page"])
                if _c.get("confidence") is not None:
                    t["confidence"] = str(_c["confidence"])
                    t["confidence_of"] = "host_line"
                    t["line_type"] = str(_c.get("line_type") or "")
                if _c.get("confidence_rate") is not None:
                    t["confidence_rate"] = str(_c["confidence_rate"])
                for _k in ("top_left_x", "top_left_y", "width", "height"):
                    if _c.get(_k) is not None:
                        t[_k] = str(_c[_k])
            _refined_fields(t, f)
            out.append(t)

        # Equations
        for e in inv["equations"]:
            t = self._t(
                title[e.id],
                "<$latex text={{!!latex}} displayMode=true />{{!!trailing_punct}}",
                f"equation {_bibtag(bibkey)}",
            )
            t["kind"] = "Equation"
            t["latex"] = e.props.get("latex", "")
            # 025: the character lives in the TEXT FIELD beside the
            # widget — the widget holds only mathematics
            t["trailing_punct"] = e.props.get("trailing_punct", "")
            if e.props.get("latex_original"):
                t["latex_original"] = e.props["latex_original"]   # verbatim macro source
            if e.props.get("spoken"):
                t["spoken"] = e.props["spoken"]
            t["displayMode"] = "true"   # display equations render in display mode
            t["refnum"] = e.props.get("refnum") or ""
            # Displayed reference "(N)" for the ||FREF transclusion.
            eqn = e.props.get("equation_number")
            if not eqn and e.props.get("refnum"):
                eqn = f"({e.props['refnum']})"
            t["equation_number"] = eqn or ""
            t["page"] = self._p3(e.props.get("page"))
            # 064: MathPix's own doubt travels with the equation so any
            # projection can consult it. Only `confidence` is usable as a
            # flag — `confidence_rate` is a per-token mean that never drops
            # below ~0.93 even on a badly misread line (out/064).
            if e.props.get("confidence") is not None:
                t["confidence"] = "%.6f" % float(e.props["confidence"])
            if e.props.get("confidence_rate") is not None:
                t["confidence_rate"] = "%.6f" % float(e.props["confidence_rate"])
            if e.props.get("cdn_url"):
                t["canonical_uri"] = self._uri(e.props["cdn_url"],
                                               t.get("title", ""))
            self._copy_region(t, e.props)
            # Competing LaTeX readings (snip/llm/...) as parallel fields so a
            # TiddlyWiki table macro can show them side by side, like compare.html.
            for r in e.realizations:
                if r.role == "latex_candidate" and r.provenance:
                    t[f"latex_{r.provenance}"] = r.props.get("latex", "")
                    if r.score is not None:
                        t[f"score_{r.provenance}"] = str(r.score)
            _refined_fields(t, e)
            out.append(t)

        # Pictures
        for pic in inv["pictures"]:
            t = self._t(
                title[pic.id],
                "<$image source={{!!canonical_uri}} width={{!!width}} height={{!!height}}/>",
                f"picture {_bibtag(bibkey)}",
            )
            t["canonical_uri"] = self._uri(pic.props.get("url") or "",
                                           t.get("title", ""))
            t["page"] = self._p3(pic.props.get("page"))
            for k in ("caption", "kind", "refnum"):
                if pic.props.get(k):
                    t[k] = pic.props[k]
            self._copy_region(t, pic.props)
            out.append(t)

        # Diagrams (a `subtype=code` diagram is a source-code listing, not an
        # image — emit it as a fenced code block, which TiddlyWiki renders as
        # <pre><code>; never an <$image>).
        for d in inv["diagrams"]:
            if d.props.get("subtype") == "code":
                lang = d.props.get("language") or ""
                code = d.props.get("code") or d.props.get("latex_code") or ""
                t = self._t(
                    title[d.id],
                    f"```{lang}\n{code}\n```",
                    f"code {_bibtag(bibkey)}",
                )
                t["page"] = self._p3(d.props.get("page"))
                if lang:
                    t["language"] = lang
                out.append(t)
                continue
            # ONE route (same for DIA and TAB): the rendered SVG lives in the
            # `svg_tiddler` FIELD and the text is the field transclusion
            # {{!!svg_tiddler}}. MathPix (a cdn_url) instead gets a `canonical_uri`
            # field + the <$image> widget. The LaTeX source stays in the
            # `latex_code` FIELD — NEVER in the text; and the <$image> widget is
            # emitted ONLY when canonical_uri is actually set (no dead reference).
            svg_field = self._svg_inline(d.props.get("svg"), _svg_token(d))
            if svg_field:
                body = "{{!!svg_tiddler}}"
            elif d.props.get("cdn_url"):
                body = ("<$image source={{!!canonical_uri}} "
                        "width={{!!width}} height={{!!height}}/>")
            else:
                body = ""        # not rendered yet — `pdfdrill svg`; source is in latex_code
            # TikZ diagrams also carry a `tikz` structural tag (for filters).
            extra_tag = " tikz" if _TIKZ.search(d.props.get("latex_code") or "") else ""
            t = self._t(title[d.id], body, f"diagram{extra_tag} {_bibtag(bibkey)}")
            t["page"] = self._p3(d.props.get("page"))
            t["latex_code"] = d.props.get("latex_code") or ""
            if d.props.get("latex_original"):
                t["latex_original"] = d.props["latex_original"]   # verbatim macro source
            if svg_field:
                t["svg_tiddler"] = svg_field
            if d.props.get("cdn_url"):
                t["canonical_uri"] = self._uri(d.props["cdn_url"])
            for k in ("caption", "kind", "refnum"):
                if d.props.get(k):
                    t[k] = d.props[k]
            self._copy_region(t, d.props)
            out.append(t)

        # Tables — same route as diagrams (svg_tiddler field / MathPix image
        # widget / a MathPix table's raw_text as a last resort; never latex in text).
        for tab in inv["tables"]:
            svg_field = self._svg_inline(tab.props.get("svg"), _svg_token(tab))
            if svg_field:
                body = "{{!!svg_tiddler}}"
            elif tab.props.get("cdn_url"):
                body = ("<$image source={{!!canonical_uri}} "
                        "width={{!!width}} height={{!!height}}/>")
            elif tab.props.get("raw_text"):
                body = tab.props["raw_text"]
            else:
                body = ""
            t = self._t(title[tab.id], body, f"table {_bibtag(bibkey)}")
            t["page"] = self._p3(tab.props.get("page"))
            if tab.props.get("cdn_url"):
                t["canonical_uri"] = self._uri(tab.props["cdn_url"])
            if tab.props.get("latex_code"):
                t["latex_code"] = tab.props["latex_code"]
            if tab.props.get("latex_original"):
                t["latex_original"] = tab.props["latex_original"]
            # 425/423 — CARRY THE TABULAR. MathPix emits a complete
            # \begin{tabular} for a table region and the model keeps it in
            # `mathpix_text`: 5,101 of 5,937 Table objects corpus-wide (85.9%),
            # 348 of 351 across the published set. This projection dropped it,
            # so the TAB tiddler reached report_tex with no LaTeX under any
            # name and the report printed "(no LaTeX source; N x M px region)"
            # for 10,928 rows whose content was sitting in the model.
            #
            # Carried under its OWN name, not as `latex`: PROPS.md records
            # `latex` as an Equation/Formula prop, and writing it onto a Table
            # would make the inventory wrong in order to make one consumer
            # right.
            if tab.props.get("mathpix_text"):
                t["mathpix_text"] = tab.props["mathpix_text"]
            # 429 — the min over the table's cells; see docmodel/modules/table.py
            if tab.props.get("confidence") is not None:
                t["confidence"] = tab.props["confidence"]
            if svg_field:
                t["svg_tiddler"] = svg_field
            for k in ("caption", "kind", "refnum"):
                if tab.props.get(k):
                    t[k] = tab.props[k]
            # Carry the region geometry (top_left_x/y/width/height) onto the TAB
            # tiddler, like Equation tiddlers — so downstream tools match a table
            # to its lines.json region by COORDS, not by content.
            self._copy_region(t, tab.props)
            out.append(t)

        # LtxCommand — a leaked LaTeX formatting command, PRESERVED + tagged but
        # invisible: there is intentionally NO `LTX` template, so a
        # {{<title>||LTX}} transclusion renders nothing in TiddlyWiki, while the
        # raw command stays recoverable in the `latex_code` field.
        for o in inv["ltx"]:
            t = self._t(title[o.id], "", f"latex ltx {_bibtag(bibkey)}")
            t["latex_code"] = o.props.get("latex_code", "")
            out.append(t)

        # Footnotes
        for fn in inv["footnotes"]:
            t = self._t(
                title[fn.id],
                fn.props.get("content", ""),
                f"footnote {_bibtag(bibkey)}",
            )
            t["refnum"] = str(fn.props.get("refnum") or "")
            t["anchor"] = fn.props.get("anchor_marker") or ""
            t["page"] = self._p3(fn.props.get("page"))
            out.append(t)

        # Sidenotes
        for sn in inv["sidenotes"]:
            t = self._t(
                title[sn.id],
                sn.props.get("content", ""),
                f"sidenote {_bibtag(bibkey)}",
            )
            t["page"] = self._p3(sn.props.get("page"))
            out.append(t)

        # ListItems
        for li in inv["list_items"]:
            t = self._t(
                title[li.id],
                li.props.get("content", ""),
                f"listitem {_bibtag(bibkey)}",
            )
            t["marker"] = li.props.get("marker") or ""
            t["page"] = self._p3(li.props.get("page"))
            out.append(t)

        # Abstracts
        for a in inv["abstracts"]:
            t = self._t(
                title[a.id],
                a.props.get("text", ""),
                f"abstract {_bibtag(bibkey)}",
            )
            t["page"] = self._p3(a.props.get("page"))
            out.append(t)

        # TOC — rebuilt as a STRUCTURED xref index: each section's fractal
        # index (1 / 2.3 / 2.3.1) + page + a link to its tiddler. This is the
        # "convert page-number links to chapter name + fractal index + page"
        # form; the raw OCR entry-strings are dropped.
        fidx = fractal_index(doc)
        toc_rows = []
        for s in inv["sections"]:
            cap = (s.props.get("caption") or "").strip()
            if not cap:
                continue
            fi = fidx.get(s.id, "")
            pg = s.props.get("page")
            pg_s = f" — p. {int(pg)}" if pg is not None else ""
            # Markdown nested list: 2-space indent per level (NOT `*`*depth, which
            # is bold in Markdown), `-` bullet, a <$link> widget the Markdown
            # plugin renders (NOT a `[[cap|title]]` wikilink).
            indent = "  " * fi.count(".")
            toc_rows.append(
                f'{indent}- {fi} <$link to="{title[s.id]}">{cap}</$link>{pg_s}'.rstrip())
        toc_body = "\n".join(toc_rows)
        # 262 — the Toc OBJECTS are omitted from this projection entirely. They
        # are marked derived: every entry duplicates a section_header that is
        # already a tiddler here, and a frozen copy cannot follow the sections
        # it points at when they are retitled or renumbered. What is emitted
        # instead is ONE table built by filter from those same sections — the
        # thing the OCR entries were a lossy photograph of.
        #
        # Before 262 the Toc objects were not rendered either, but only
        # incidentally: each one got a tiddler whose body was already this
        # rebuilt table, so N Toc objects produced N identical copies of it and
        # the omission was never a decision anyone had taken.
        self._omitted_derived = sum(1 for t in inv["tocs"] if is_derived(t))
        if toc_rows:
            # 644 — `<bibkey>_TOC` is SCAFFOLDING, not an object title: it is
            # the rebuilt index, one per document, and `parse_title` correctly
            # returns None for it (a `Toc` OBJECT would be `_TOC01`). The root
            # tiddler and the 15 template tiddlers are outside the scheme the
            # same way.
            t = self._t(f"{bibkey}_TOC", toc_body, f"toc {_bibtag(bibkey)}")
            t["format"] = "fractal_xref"
            t["derived_omitted"] = str(self._omitted_derived)
            out.append(t)

        # References (bibliographic entries). The text leads with a {{||CIT}}
        # self-reference so the citekey link shows in front of the entry.
        # 639 -- this now includes STUB References (010: created for every
        # cited key at first Citation, before bibsource/bibliography fills
        # them) — the model is the single source of the stub, and this loop
        # is the only place a REF tiddler is emitted for a Reference object,
        # stub or filled; the `stub` field is what lets a consumer show it
        # differently.
        for ref in inv["references"]:
            citekey = ref.props.get("citekey") or ""
            is_stub = bool(ref.props.get("stub"))
            if is_stub:
                # 639 (coordinator review of 010) -- a stub with an empty
                # `{{||CIT}} ` body and `bibentry bibtex` tags is INDISTIN-
                # GUISHABLE from a real, filled entry with blank fields; the
                # old projector-side placeholder at least said "Citation
                # placeholder for `key`". Tag it `reference stub` (never
                # `bibentry`/`bibtex` -- those promise a TS/BibTeX-consumable
                # entry a stub does not have) and give it a body that says,
                # visibly, that it is unresolved.
                body = f"{{{{||CIT}}}} Reference not yet resolved: `{citekey}`"
                tags = f"reference stub {_bibtag(bibkey)}"
            else:
                body = "{{||CIT}} " + (ref.props.get("raw_text") or "")
                # tagged both `reference` and `bibentry` so existing bibentry
                # macros / updateBibentries.ts work on this output unchanged.
                tags = f"reference bibentry bibtex {_bibtag(bibkey)}"
            t = self._t(title[ref.id], body, tags)
            t["kind"] = "reference"
            t["citekey"] = citekey
            t["year"] = ref.props.get("year") or ""
            t["authors"] = ref.props.get("author") or ""   # plural, matches TS
            t["entry_type"] = ref.props.get("entry_type") or "misc"
            if is_stub:
                t["stub"] = "true"
                t["ref_source"] = ref.props.get("ref_source") or "citation"
            if ref.props.get("title"):
                t["titlefield"] = ref.props["title"]
            if ref.props.get("bibtex"):          # full entry from Perplexity
                t["bibtex"] = ref.props["bibtex"]
            if ref.props.get("citations"):
                t["citations"] = ref.props["citations"]
            out.append(t)

        # Citation placeholders — only for citekeys that did NOT resolve to a
        # Reference (resolved ones link straight to the bibliographic tiddler).
        for ck, ct in getattr(self, "_cit_placeholders", {}).items():
            t = self._t(
                ct, f"*Citation placeholder for* `{ck}`",
                f"citation {_bibtag(bibkey)}",
            )
            t["citekey"] = ck
            t["text_display"] = ck
            out.append(t)

        # Theorems (theorem/lemma/proposition/… blocks). The caption is the
        # printed title + number (+ bracket title); the text shows the statement
        # and transcludes the paired Proof. `label` lets a \ref resolve here.
        for th in inv["theorems"]:
            num = th.props.get("number")
            head = th.props.get("printed_title") or th.props.get("kind", "Theorem").title()
            if num is not None:
                head = f"{head} {num}"
            if th.props.get("title"):
                head = f"{head} ({th.props['title']})"
            text = f"**{head}.** " + (th.props.get("statement") or "")
            pid = th.props.get("proof_id")
            if pid and pid in title:
                text += "\n\n{{" + title[pid] + "||PROOF}}"
            t = self._t(title[th.id], text,
                        f"theorem {th.props.get('kind', 'theorem')} {_bibtag(bibkey)}")
            t["caption"] = mathdelims.to_tiddlywiki(head)
            t["kind"] = th.props.get("kind", "theorem")
            if th.props.get("number") is not None:
                t["refnum"] = str(th.props["number"])
            if th.props.get("label"):
                t["label"] = th.props["label"]
            if th.props.get("lean4"):           # stored LaTeX→Lean4 (pdfdrill lean)
                t["lean4"] = th.props["lean4"]
            if th.props.get("parent_section") and th.props["parent_section"] in title:
                t["parent_section"] = title[th.props["parent_section"]]
            out.append(t)

        # Proofs — paired to a Theorem via `proof_of` (back-link field).
        for pf in inv["proofs"]:
            text = "**Proof.** " + (pf.props.get("statement") or "") + " $\\square$"
            t = self._t(title[pf.id], text, f"proof {_bibtag(bibkey)}")
            t["kind"] = "proof"
            of = pf.props.get("proof_of")
            if of and of in title:
                t["proof_of"] = title[of]
            if pf.props.get("lean4"):
                t["lean4"] = pf.props["lean4"]
            if pf.props.get("parent_section") and pf.props["parent_section"] in title:
                t["parent_section"] = title[pf.props["parent_section"]]
            out.append(t)

        # Synthetic Formula tiddlers (cross-line inline math residuals). These
        # are content-addressed (FOX_<sha1>) and deduped by LaTeX body — the
        # caption (= the LaTeX) makes the hash title self-describing.
        for title_, info in synthetic_formulas.items():
            t = self._t(
                title_,
                "<$latex text={{!!latex}} displayMode={{!!displayMode}} />",
                f"formula synthetic {_bibtag(bibkey)}",
            )
            t["latex"] = info["latex"]
            t["displayMode"] = "true" if info["display"] else "false"
            t["caption"] = info["latex"]
            out.append(t)

        # Root / document tiddler: TITLE is the bibkey (the stable namespace /
        # filename for a node save), the human document title lives in `caption`
        # (TiddlyWiki shows the caption in tabs/links; the title stays a clean id).
        doc_caption = (doc.meta.get("title") or "").strip() or bibkey
        root = self._t(
            bibkey,
            self._root_body(bibkey, doc_caption, inv["pages"], inv["sections"],
                            inv["paragraphs"], inv["equations"], inv["formulas"],
                            title,
                            pdf_pages=int(doc.meta.get("pdf_page_count") or 0)),
            f"document bibtex {_bibtag(bibkey)}",
        )
        root["caption"] = doc_caption
        out.append(root)
        return out

    # ----- substitution -----

    def _transclude_paragraph(
        self,
        para: DocObject,
        doc: Document,
        subs_by_line: dict,
        fn_by_refnum: dict[str, str],
        inline_url_to_title: dict[str, str],
        synthetic_formulas: dict[str, dict],
        bibkey: str,
    ) -> str:
        """Rebuild paragraph text from raw lines, applying transclusions."""
        # 650 fix round 1 — a Paragraph `heading_cleanup.
        # extract_footnote_paragraphs` shortened still carries its ORIGINAL
        # `surface` Realization (nothing narrows it to match the shorter
        # text), so reading it here renders the already-extracted footnote
        # body straight into this Paragraph's own tiddler — the real,
        # production output a reader sees, permanently, not just the
        # `materialize_transclusions` copy-back helper this flag already
        # gated. Confirmed live on penev_A: all 3 `footnote_extracted`
        # paragraphs emitted their stale wide span here before this guard.
        # `props["text"]` is the correct, current text; render THAT.
        if para.props.get("footnote_extracted"):
            return latex_sectioning_to_wikitext(para.props.get("text", ""))
        surface = next(
            (r for r in para.realizations
             if r.stream == "mathpix_lines" and r.role == "surface"
             and r.start is not None),
            None,
        )
        if surface is None:
            return latex_sectioning_to_wikitext(para.props.get("text", ""))

        stream = doc.stream("mathpix_lines")
        anchors = stream.slice_anchors(surface.start, surface.end)

        # 676 (review B1) — A CAPTION IS A FIGURE LABEL WHATEVER MATHPIX
        # TYPED ITS LINES. `ParagraphProcessor` stamps `kind: "caption"` and
        # that stamp IS the caption's span (see
        # `line_types.caption_anchors`): 11,758 caption-start lines carrying
        # 2,810 inline-math occurrences, more than the 2,382 on
        # `figure_label` that the type-based rule catches. So the whole
        # paragraph refuses formula substitution — both the offset pass and
        # the catch-all below.
        caption = para.props.get("kind") == "caption"

        # 676 (review B2) — PER LINE, NOT PER PARAGRAPH. The catch-all below
        # runs on the JOINED text, and the previous gate refused it only when
        # EVERY anchor was forbidden. `ParagraphProcessor` welds consecutive
        # {text, title, quote} lines sharing a (block_num, par_num) group
        # into one Paragraph, so a title welded to a text line kept the pass
        # and the title's raw `\(...\)` came back as a synthetic FOX. A
        # title's math was therefore transcluded or not depending on line
        # grouping — nondeterminism worse than either outcome. Each line's
        # own span in the joined string is recorded here and the catch-all
        # skips any match inside a forbidden one.
        # The line's math is hidden from the catch-all by MASKING its
        # delimiters, not by recording offsets: `_substitute_footnotes` and
        # `_substitute_inline_pictures` run in between and change the
        # string's length, so any range recorded here would be applied at
        # stale offsets. A literal mask survives every rewrite, and
        # `_unmask` at the end restores the source text exactly.
        line_texts: list[str] = []
        for anchor in anchors:
            payload = stream.payload[anchor]
            raw = line_content(payload)
            subs = () if caption else subs_by_line.get(anchor, [])
            if caption and subs_by_line.get(anchor):
                self.bump("formula_subs_refused_caption")
            substituted = self._apply_line_substitutions(raw, subs)
            if caption or not line_types.hosts_transclusion(
                    payload.get("type")):
                masked = _mask_math(substituted)
                if masked != substituted:
                    self.bump("residual_math_refused_caption" if caption
                              else "residual_math_refused_non_prose")
                substituted = masked
            line_texts.append(substituted)

        joined = " ".join(t for t in line_texts if t)
        joined = self._substitute_footnotes(joined, fn_by_refnum)
        joined = self._substitute_inline_pictures(joined, inline_url_to_title)
        # Final catch-all: cross-line inline math that escaped the per-line
        # offset substitution above. These become synthetic FOX tiddlers.
        # Masked lines are invisible to it, so cross-line math is still
        # caught between two hosting lines and never across a masked one.
        joined = self._substitute_residual_inline_math(
            joined, synthetic_formulas, bibkey)
        joined = _unmask_math(joined)
        joined = self._substitute_eq_refs(joined)
        # Convert any leaked LaTeX sectioning command (\section*{...}) to a
        # native WikiText heading — done last so it doesn't disturb the
        # offset-based inline substitutions above.
        return latex_sectioning_to_wikitext(joined)

    def _substitute_eq_refs(self, text: str) -> str:
        """Replace in-text equation references "(N)" with {{<eq>||FREF}}.

        Only numbers that are actual equation numbers are replaced; the literal
        parenthesized form is matched, longest-first, so "(10)" isn't clobbered
        by "(1)".
        """
        for eqnum, eq_title in getattr(self, "_eqref_map", []):
            if eqnum and eqnum in text:
                text = text.replace(eqnum, "{{" + eq_title + "||FREF}}")
                self.bump("eq_ref_subs")
        return text

    @staticmethod
    def _apply_line_substitutions(
        text: str, subs: list[tuple[int, int, str]],
    ) -> str:
        """
        Apply substitutions in descending offset order so earlier offsets
        remain valid. Drop substitutions that overlap with an already-accepted
        one (defensive against pathological data).
        """
        if not subs:
            return text
        sorted_subs = sorted(subs, key=lambda s: s[0], reverse=True)
        accepted: list[tuple[int, int, str]] = []
        for off, length, repl in sorted_subs:
            end = off + length
            overlap = any(
                not (end <= o2 or off >= o2 + l2)
                for o2, l2, _ in accepted
            )
            if not overlap:
                accepted.append((off, length, repl))
        # Apply descending so earlier offsets stay valid.
        for off, length, repl in sorted(accepted, key=lambda s: s[0], reverse=True):
            text = text[:off] + repl + text[off + length:]
        return text

    @staticmethod
    def _substitute_footnotes(text: str, fn_by_refnum: dict[str, str]) -> str:
        def repl(m):
            n = m.group(1) or m.group(2)
            title = (fn_by_refnum or {}).get(n)
            if title:
                return "{{" + title + "||FN}}"
            # No Footnote object for this number (common: the body refers to a
            # footnote MathPix didn't capture as a `footnote` line). Still don't
            # leak the empty-base LaTeX `\({ }^{N}\)` — render a plain
            # superscript reference so it reads as the footnote marker it is.
            return f"<sup>{n}</sup>"
        return _FN_REF_RE.sub(repl, text)

    @staticmethod
    def _substitute_inline_pictures(
        text: str, inline_url_to_title: dict[str, str],
    ) -> str:
        if not inline_url_to_title:
            return text

        def repl_with_url(url: str, original: str) -> str:
            t = inline_url_to_title.get(url)
            return ("{{" + t + "||PIC}}") if t else original

        text = _INCLUDEGRAPHICS_RE.sub(
            lambda m: repl_with_url(m.group(1).strip(), m.group(0)),
            text)
        text = _MD_IMG_RE.sub(
            lambda m: repl_with_url(m.group(1).strip(), m.group(0)),
            text)
        text = _CDN_URL_RE.sub(
            lambda m: repl_with_url(m.group(0).strip(), m.group(0)),
            text)
        return text

    def _substitute_residual_inline_math(
        self, text: str, synthetic: dict[str, dict], bibkey: str,
    ) -> str:
        """
        Catch inline math that escaped offset-based substitution (typically
        \\(...\\) that wraps across an OCR line boundary). For every distinct
        LaTeX body we create one synthetic FOX_<hash> tiddler and reuse it
        wherever the same body appears.
        """
        import hashlib

        from docmodel.modules.formula import _is_footnote_marker

        def make_repl(latex_body: str, display: bool, fallback: str) -> str:
            latex = re.sub(r"\s+", " ", latex_body).strip()
            if not latex:
                return fallback
            # A footnote-reference superscript ({ }^{N}) is NOT a formula —
            # don't synthesize a FOX tiddler for it. Leave the literal match so
            # the footnote substitution / FREF handling owns it.
            if _is_footnote_marker(latex):
                return fallback
            h = hashlib.sha1(latex.encode("utf-8")).hexdigest()[:10]
            title = title_for(bibkey, "SyntheticFormula", h)
            if title not in synthetic:
                synthetic[title] = {"latex": latex, "display": display}
                self.bump("synthetic_formulas")
            self.bump("synthetic_formula_subs")
            return "{{" + title + "||FO}}"

        # Order matters: try the more specific (display, multi-char) delimiters
        # before the less specific ones to avoid eager $ matches eating $$.
        patterns: list[tuple[str, bool]] = [
            (r"\\\[([\s\S]+?)\\\]", True),
            (r"\$\$([\s\S]+?)\$\$", True),
            (r"\\\(([\s\S]+?)\\\)", False),
            (r"\$([^$\n][^$\n]*?)\$", False),  # single-line $...$
        ]
        for pat, disp in patterns:
            text = re.sub(
                pat,
                lambda m, _d=disp: make_repl(m.group(1), _d, m.group(0)),
                text,
            )
        return text

    # ----- section body -----

    @staticmethod
    def _section_body(section: DocObject, doc: Document,
                      title: dict[str, str]) -> str:
        """
        Section body lists direct child blocks (paragraphs + non-paragraph
        blocks like equations, tables, pictures, ...) in flow order, each as
        an appropriate transclusion. Sub-sections are listed at the end as
        links so they're navigable but don't expand inline (they have their
        own tiddler).
        """
        child_blocks: list[DocObject] = []
        subsection_titles: list[str] = []
        for child_id in section.children:
            child = doc.objects.get(child_id)
            if child is None:
                continue
            if child.type == "Section":
                if child.id in title:
                    subsection_titles.append(title[child.id])
            elif child.type in _BLOCK_TYPES_IN_SECTION:
                child_blocks.append(child)
        child_blocks.sort(key=lambda o: o.props.get("flow_index", 0))

        lines: list[str] = []
        for b in child_blocks:
            if b.id not in title:
                continue
            t = title[b.id]
            # A code-listing Diagram is a fenced code block, NOT an image:
            # transclude it plainly so its own text renders, never via the
            # image-only DIA template (mirrors the standalone-emit branch).
            if b.type == "Diagram" and b.props.get("subtype") == "code":
                lines.append("{{" + t + "}}")
                continue
            tpl = BLOCK_TEMPLATE.get(b.type)
            if tpl:
                lines.append("{{" + t + "||" + tpl + "}}")
            else:
                lines.append("{{" + t + "}}")
        if subsection_titles:
            lines.append("")
            lines.append("## Subsections")              # markdown heading
            for st in subsection_titles:
                lines.append("- <$link to=\"" + st + "\">{{" + st + "!!caption}}</$link>")
        return "\n\n".join(lines)

    @staticmethod
    def _root_body(bibkey, caption, pages, sections, paragraphs, equations,
                   formulas, title, pdf_pages: int = 0) -> str:
        """Markdown document tiddler: `#`/`##` headings, `-` stat list, and a
        STATIC list of `<$link>` widgets to the top-level sections (the Markdown
        plugin renders widgets; a `<$list>` filter + `<<sec>>` macro would not).

        `pdf_pages` is the PDF's own page count, so a PARTIAL reading says so.
        A reading can cover part of a document -- one 11,232-page volume in the
        library has a reading of its first 5,000 pages, because the provider
        stopped there; nothing in this projection said so, and a wiki built
        from it looked complete at 44%. The count comes from the FILE at
        projection time, not from the model's meta, so it is also there for the
        models already on disk, which were built before this line existed.
        """
        heading = caption if caption and caption != bibkey else bibkey
        lines = [f"# {heading}", ""]
        if heading != bibkey:
            lines += [f"*{bibkey}*", ""]
        read, total = len(pages), int(pdf_pages or 0)
        lines += [
            f"- Pages: {read} of {total} in the PDF"
            f" ({100.0 * read / total:.0f}% read)" if total > read
            else f"- Pages: {read}",
            f"- Sections: {len(sections)}",
            f"- Paragraphs: {len(paragraphs)}",
            f"- Equations: {len(equations)}",
            f"- Formulas: {len(formulas)}",
            "",
            "## Top-level Sections",
            "",
        ]
        for s in sections:
            if s.props.get("parent_section"):
                continue                                # top-level only
            ttl = title.get(s.id)
            if not ttl:
                continue
            cap = (s.props.get("caption") or ttl).strip()
            lines.append(f'- <$link to="{ttl}">{cap}</$link>')
        return "\n".join(lines) + "\n"

    # ----- helpers -----

    @staticmethod
    def _sort_by_flow(objs: list[DocObject]) -> list[DocObject]:
        return sorted(objs, key=lambda o: o.props.get("flow_index", 10**9))

    def _uri(self, url: str, title: str = "") -> str:
        """The image reference a tiddler should carry.

        LOCAL CROP FIRST, because a `cdn_url` is PERISHABLE. Measured
        2026-09-27: BH1org_OCR, converted months ago, answers HTTP 500 — which is
        where this note was first written, and it said "MathPix retired the crop
        CDN and every `cdn_url` in every model now answers 500". That is too
        strong: 1-s2.0-S2590118425000565-main (16 Sep) and arxiv.2609.12039
        (today) both answer 200. Crops expire; the CDN is alive. A tiddler
        pointing at an EXPIRED one renders as its equation number and nothing
        else, and a local file never expires — which is the whole reason for the
        order.

        The bytes are not lost: the crop layer fetched them long ago into
        `report-crops/<title>.jpg` — 5,226 of them for BH1org_OCR, one per EQ and
        FO tiddler, named after the tiddler itself. So the reference is rewritten
        to that file.

        A FILE REFERENCE, never base64. A data: URI for 5,226 crops would add
        hundreds of megabytes to a JSON array that is already 5 MB, and
        TiddlyWiki does not need it: `_canonical_uri`/`canonical_uri` is the
        external-image mechanism, and the crops can sit beside the wiki or be
        imported as ordinary PNG/JPEG tiddlers. `--embed` still embeds, for the
        single-file case where that is the whole point.

        `crops_base` sets the prefix (default `report-crops`, the folder name
        the crop layer writes and the evidence HTML already uses), so a wiki
        served from somewhere else can point at a URL instead.
        """
        local = self._local_crop(title)
        if local:
            return embed_image(local) if self.params.get("embed") else \
                f"{self.params.get('crops_base', 'report-crops')}/{title}.jpg"
        return embed_image(url) if self.params.get("embed") else url

    def _local_crop(self, title: str) -> str:
        """The crop file for a tiddler, or "" — checked on disk, never assumed.

        A reference to a file that is not there is the failure this replaces,
        so the existence test is the point: with no `crops_dir` configured, or
        no file, the caller keeps whatever it had.
        """
        base = self.params.get("crops_dir")
        if not (base and title):
            return ""
        try:
            from pathlib import Path as _P
            f = _P(str(base)) / f"{title}.jpg"
            return str(f) if f.is_file() else ""
        except OSError:
            return ""

    @staticmethod
    def _p3(value) -> str:
        """Zero-padded 3-digit page field, e.g. 7 -> '007'."""
        return f"{int(value or 0):03d}"

    @staticmethod
    def _copy_region(t: dict, props: dict) -> None:
        """Copy a region's geometry fields onto a tiddler as string values."""
        region = props.get("region") or {}
        for k in ("height", "width", "top_left_x", "top_left_y"):
            if region.get(k):
                t[k] = str(region[k])

    @staticmethod
    def _t(title: str, text: str, tags: str) -> dict:
        now = _tw_now()
        return {
            "title": _sanitize_title(title),
            # 676 — `mathdelims.to_tiddlywiki` LAST, so the math widget is the
            # final word on the text. Every tiddler body passes through here,
            # which is why the conversion belongs here and not at 15 call
            # sites: math that stays in a body (a sidenote, a list item, a
            # footnote, a heading, a caption) never became a Formula object,
            # so it never took the `<$latex .../>` route the whole projection
            # is built on, and reached the wiki as MathPix's own `\(...\)` —
            # which TiddlyWiki's KaTeX does not render. 24,419 such spans
            # across the 20 published documents. A body carrying a
            # `\begin{...}` is LaTeX SOURCE (a Table's tabular) and
            # `mathdelims` returns it untouched. See out/675.txt.
            "text": mathdelims.to_tiddlywiki(_to_markdown(text)),
            "type": "text/markdown",
            "tags": tags,
            "created": now,
            "modified": now,
        }

    @staticmethod
    def _svg_inline(svg: str | None, token: str | None = None) -> str | None:
        """The rendered SVG ready for a TiddlyWiki field, displayed by simple
        transclusion `{{!!svg_tiddler}}`. The `<?xml…?>`/`<!DOCTYPE…>` prolog is
        stripped so the bare `<svg>…</svg>` renders inline as wikitext HTML.
        (`<$image source=…>` does NOT render an svg tiddler — hence the field.)"""
        if not svg or not svg.strip():
            return None
        # cut everything before the root <svg> (XML decl, DOCTYPE, dvisvgm
        # comment) so the field is pure, inline-renderable SVG, and namespace
        # the ids: dvisvgm restarts its glyph names at g0-1 per file, so two
        # figures rendered on one wiki page steal each other's glyphs.
        from pdfdrill.svg_ids import inline_body
        return inline_body(svg, token).strip() or None

    @staticmethod
    def _templates(bibkey: str) -> list[dict]:
        """The macro layer: one tiddler per entry in `TEMPLATES`.

        644 — the texts live in the module-level `TEMPLATES` map, so
        `report_tex.KNOWN_TEMPLATES` and the block map below read the SAME
        list instead of each keeping a copy that drifts.
        """
        now = _tw_now()
        templates = list(TEMPLATES.items())
        return [
            {
                "title": name,
                "text": text,
                "type": "text/vnd.tiddlywiki",
                "tags": "template",
                "created": now,
                "modified": now,
            }
            for name, text in templates
        ]
