"""The footnote repair: a `\\footnotetext{...}` MathPix left inside a
Paragraph becomes (or fills) a Footnote.

It was a clean-up step of `pdfdrill model` (`pdfdrill.heading_cleanup`), run
after the 21 modules, so `docmodel` alone printed 206 of 268 footnotes twice
and a port that follows the modules had no such step (docmodel-d3 on
2ff251a0). It now runs inside the pipeline as `FootnoteAdoptionProcessor`
(procOrder 15, `docmodel.modules.footnote_adoption`). `pdfdrill.heading_cleanup`
re-exports the names, and `pdfdrill clean` still calls it on a model built
before the move; it is idempotent.
"""
from __future__ import annotations

import re

from docmodel.line_content import line_content

def _balanced(text: str, open_pos: int) -> int:
    """Index just past the matching '}' for the '{' at open_pos (or -1)."""
    depth = 0
    for i in range(open_pos, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i + 1
    return -1


_FOOTNOTETEXT = re.compile(r"\\footnotetext\s*\{")
#: `\(` and `\)` are taken as PAIRS: a bare `\\?\)?` took the backslash of the
#: next `\(` when the number stood outside maths -- `{ }^{5} \(z\) lose.` became
#: `(z\) lose.` (docmodel-d3)
_FN_ANCHOR = re.compile(r"^\s*(?:\\\()?\s*\{\s*\}\s*\^\s*\{?(\d+)\}?\s*(?:\\\))?\s*")
#: the anchor's own maths opener and closer, when the regex took them
_OPENED = re.compile(r"^\s*\\\(")
_CLOSED = re.compile(r"\\\)\s*$")


def _strip_anchor(body: str):
    """(refnum, the body without its `\\({ }^{N}\\)` anchor), or None.

    When the anchor opened maths that goes on after the number --
    `\\({ }^{11} x^{2}\\) Elf.` -- the `\\(` stays, so the rest is
    `\\(x^{2}\\) Elf.` and not `x^{2}\\) Elf.` (docmodel-d3)."""
    am = _FN_ANCHOR.match(body)
    if not am:
        return None
    took = body[:am.end()]
    rest = body[am.end():].strip()
    if _OPENED.match(took) and not _CLOSED.search(took):
        rest = "\\(" + rest
    return am.group(1), rest


def _para_lines(doc, para):
    """[(anchor, text)] for the mathpix lines the paragraph's surface covers."""
    st = doc.streams.get("mathpix_lines")
    if st is None:
        return []
    out = []
    for r in para.realizations:
        if r.stream != "mathpix_lines" or r.role != "surface" or r.start is None:
            continue
        try:
            span = st.slice_anchors(r.start, r.end if r.end is not None else r.start)
        except KeyError:
            continue
        for a in span:
            p = st.payload[a]
            out.append((a, line_content(p)))
    return out


def _norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _narrow_surface_to_remaining(doc, para, remaining: str) -> bool:
    r"""650 review round 2 — after extraction leaves `remaining` as the
    paragraph's new `text`, narrow its own `surface` Realization on
    `mathpix_lines` to just the anchors whose text COMPOSES `remaining`,
    instead of routing around the stale wide span with a flag.

    WHY: routing around it (the round-1 `footnote_extracted` fallback) stops
    a footnote body leaking back in, but the fallback
    (`latex_sectioning_to_wikitext(props["text"])`) skips the WHOLE
    substitution pipeline — `_apply_line_substitutions`/`_substitute_
    footnotes`/`_substitute_inline_pictures`/`_substitute_residual_inline_
    math`/`_substitute_eq_refs` — so the surviving prose's OWN legitimate
    transclusions (inline Formula/Citation/Picture objects anchored on
    those very lines) are lost too. Confirmed live on penev_A: 2 of 3
    `footnote_extracted` paragraphs lost `{{<formula>||FO}}` tokens for
    their own surviving `\(...\)` math this way. Narrowing the realization
    instead means `_transclude_paragraph`/`materialize_transclusions` walk
    ONLY the surviving anchors through their ORDINARY path — transclusions
    intact, footnote body gone, because it is no longer IN the span.

    Tries the SUFFIX shape first (footnotetext consumes a leading run of
    lines, prose survives at the end — every case measured on penev_A: a
    `footnote`-typed line breaks paragraph grouping, but its `text`-typed
    CHILD lines do not, so the group's own footnote content always leads),
    then the PREFIX shape for symmetry. Returns False, touching nothing,
    when neither matches the ORIGINAL line texts exactly — a case with
    prose on both sides of the removed span cannot be represented by one
    contiguous Realization, and guessing which side to keep would
    misattribute anchors to the wrong owner, which is worse than the
    caller's disclosed fallback.
    """
    lines = _para_lines(doc, para)
    if not lines:
        return False
    target = _norm_ws(remaining)
    if not target:
        return False
    start = end = None
    for k in range(len(lines)):                        # suffix: lines[k:]
        if _norm_ws(" ".join(t for _, t in lines[k:])) == target:
            start, end = lines[k][0], lines[-1][0]
            break
    if start is None:
        for k in range(len(lines), 0, -1):              # prefix: lines[:k]
            if _norm_ws(" ".join(t for _, t in lines[:k])) == target:
                start, end = lines[0][0], lines[k - 1][0]
                break
    if start is None:
        return False
    narrowed = False
    for r in para.realizations:
        if r.stream == "mathpix_lines" and r.role == "surface":
            r.start, r.end = start, end
            narrowed = True
    return narrowed


def _footnote_extents(doc, para, refnums: list[str], heads=(0,)):
    """Where each footnote of one group actually sits, line by line.

    Returns one entry per refnum, in reading order, or None for a refnum whose
    label is not on any line of the paragraph (nothing is then guessed):

        {"line": i, "offset": o, "own": (first, last) | None}

    636: the cleanup used to copy the PARAGRAPH's realizations onto every
    Footnote it made, so one line was claimed by a Paragraph and by up to four
    Footnotes at once — all 35 `Footnote+Paragraph` doubly-claimed anchors on
    penev_A. Claiming only the label's own line instead traded that for 193
    lines claimed by NOTHING: two thirds of these paragraphs are pure footnote
    text and the Footnote was the only claimant they had. So the claim is the
    footnote's real extent: the lines it owns WHOLE (covering), and an inline
    sub-anchor for a line it SHARES — with prose before it, or with the next
    footnote's number after it. `\\footnotetext{` and whitespace are markup,
    not another object's content, so a line carrying only those before the
    label is still owned whole.
    """
    from docmodel.footnote_split import LABEL
    lines = _para_lines(doc, para)
    if not lines:
        return [None] * len(refnums)
    found: list = []
    li, ci = 0, 0                                  # scan cursor: line, column
    for refnum in refnums:
        hit = None
        for j in range(li, len(lines)):
            for m in LABEL.finditer(lines[j][1]):
                if m.group(1) == refnum and (j > li or m.start() >= ci):
                    hit = (j, m.start())
                    break
            if hit:
                break
        if hit is None:
            found.append(None)
            continue
        li, ci = hit[0], hit[1] + 1
        found.append(hit)
    # A group's FIRST body starts where the GROUP starts, not at its number:
    # whatever precedes the first label is a footnote spilling in from the
    # previous page, and split_bodies keeps it on this body (it invents no owner
    # for it). Two penev_A blocks are that shape — 11 lines that would otherwise
    # be claimed by nothing while their text sits in a Footnote.
    #
    # THE BACK-OFF MAY NOT REACH INTO A PREVIOUS GROUP. A paragraph can carry
    # two `\footnotetext{…}` groups; searching from the previous group's HEAD
    # found that group's own opener again, so group 2 claimed group 1's lines
    # whole and the two overlapped (a Footnote+Footnote pair in `conserve`).
    # The floor is just past the previous group's LAST located label.
    ordered = [h for h in sorted(heads) if h < len(found)]
    for gi, h in enumerate(ordered):
        if found[h] is None:
            continue
        lo_line, lo_col = 0, 0
        if gi:
            prior = [f for f in found[ordered[gi - 1]:h] if f is not None]
            if prior:
                lo_line, lo_col = max(prior)[0], max(prior)[1] + 1
        for j in range(lo_line, found[h][0] + 1):
            m = _FOOTNOTETEXT.search(lines[j][1], lo_col if j == lo_line else 0)
            if m and (j, m.start()) <= found[h]:
                found[h] = (j, m.start())
                break
    out = []
    for k, hit in enumerate(found):
        if hit is None:
            out.append(None)
            continue
        i, off = hit
        prefix = _FOOTNOTETEXT.sub("", lines[i][1][:off]).strip()
        nxt = next((h for h in found[k + 1:] if h is not None), None)
        last = (nxt[0] - 1) if nxt else len(lines) - 1
        first = i if not prefix else i + 1
        own = (first, last) if first <= last else None
        out.append({"line": i, "offset": off, "own": own,
                    "shared": bool(prefix), "lines": lines})
    return out


def _extent_realizations(ext):
    """The footnote's OWN surface realizations for a located extent — the lines
    it owns whole, plus an inline sub-anchor for a line it shares (636)."""
    from docmodel.core import Realization
    if ext is None:
        return []
    out = []
    lines = ext["lines"]
    li, off = ext["line"], ext["offset"]
    if ext["shared"]:                          # prose before it on that line
        out.append(Realization(
            stream="mathpix_lines", start=lines[li][0], end=lines[li][0],
            role="surface",
            props={"offset": off, "length": len(lines[li][1]) - off}))
    if ext["own"]:                             # the lines it owns whole
        a, b = ext["own"]
        out.append(Realization(
            stream="mathpix_lines", start=lines[a][0], end=lines[b][0],
            role="surface"))
    elif not ext["shared"]:                    # shares its line with the NEXT number
        out.append(Realization(
            stream="mathpix_lines", start=lines[li][0], end=lines[li][0],
            role="surface",
            props={"offset": off, "length": len(lines[li][1]) - off}))
    return out


def _extent_anchors(ext) -> set:
    """Every line the extent sits on — what `footnote_extent.adopt_target`
    compares. Empty when the body was not located, which is what makes an
    adoption on (page, refnum) alone impossible."""
    if ext is None:
        return set()
    lines = ext["lines"]
    out = {lines[ext["line"]][0]}
    if ext["own"]:
        a, b = ext["own"]
        out |= {lines[j][0] for j in range(a, b + 1)}
    return out


def _fill_footnote(host, body: str, ext_rs, *, tail_unassigned: bool = False,
                    split_index=None) -> None:
    r"""637 — the LATER creator ADOPTS an existing Footnote instead of building
    a second one for the same body.

    Three things happen and no more: the CLEANED body replaces the host's
    content AND its `cleaned` realization (a fresh prop beside a stale
    realization is the same "both reach the output" defect in another
    spelling); the extent this pass located is added, so the lines the cleanup
    claimed stay claimed by the same module (634's ledger reads the CALL, so
    the attribution follows the fill); and `filled_by` records who did it.

    637 fix round 1 — A REFUSAL FLAG IS NEVER LOST ON ADOPTION. The adopting
    segment may carry `tail_unassigned` (636's refusal marker) or a
    `split_index`; before this fix both were dropped on the floor when the
    segment filled an existing host instead of building its own object. The
    rule: `tail_unassigned` on the HOST becomes the OR of the host's own flag
    and the segment's (never cleared by a fill that happens to lack it); the
    segment's `split_index` is recorded on the host only when the host does
    not already have one.
    """
    from docmodel.core import Realization
    host.props["content"] = body
    host.props["filled_by"] = "footnote_cleanup"
    if tail_unassigned:
        host.props["tail_unassigned"] = True
    if split_index is not None and host.props.get("split_index") is None:
        host.props["split_index"] = split_index
    seen = {(r.start, r.end, r.props.get("offset"), r.props.get("length"))
            for r in host.realizations
            if r.stream == "mathpix_lines" and r.role == "surface"}
    for r in ext_rs:
        key = (r.start, r.end, r.props.get("offset"), r.props.get("length"))
        if key in seen:
            continue
        host.add_realization(r)
        seen.add(key)
    for r in host.realizations:
        if r.role == "cleaned":
            r.props["text"] = body
            return
    host.add_realization(Realization(stream="derived", role="cleaned",
                                     props={"text": body}))


def extract_footnote_paragraphs(doc) -> int:
    """Lift `\\footnotetext{...}` that MathPix left inside a Paragraph (a plain
    `text` line, so the FootnoteProcessor never saw it) into proper Footnote
    objects — so they transclude (`{{<fn>||FN}}`) like any other footnote.

    Parses the `\\({ }^{N}\\)` anchor for `refnum`, strips it from the content,
    and removes the `\\footnotetext{...}` span from the paragraph (the paragraph
    is dropped if nothing else remains). Idempotent. Returns the count.

    636: MathPix puts every footnote of a page into ONE group, so one object
    used to take the lot — 15 of the 25 penev_A bodies this made ended with the
    NEXT footnote's printed number and its first words. Each label now closes
    the body before it (`docmodel.footnote_split`), and each body claims its
    line inline instead of the paragraph's whole span."""
    from docmodel.core import DocObject
    from docmodel import footnote_split as fsplit
    from docmodel import footnote_extent as _fx
    n = 0
    orphan = 0
    unlocated = 0
    adopted = 0
    not_narrowed = 0
    taken: set[str] = set()
    drop: list[str] = []
    add: list[DocObject] = []
    for o in doc.objects.values():
        if o.type != "Paragraph":
            continue
        text = o.props.get("text") or ""
        if "\\footnotetext" not in text:
            continue
        new_parts: list[str] = []
        pos = 0
        groups: list[list] = []
        for m in _FOOTNOTETEXT.finditer(text):
            new_parts.append(text[pos:m.start()])
            brace = m.end() - 1
            end = _balanced(text, brace)
            if end < 0:
                new_parts.append(text[m.start():])
                pos = len(text)
                break
            group = text[brace + 1:end - 1]
            pos = end
            segs = fsplit.split_bodies(group)
            if not segs:                       # no label — one body, as before
                segs = [fsplit.Segment(refnum="", start=0, end=len(group),
                                       body=group.strip())]
            groups.append(segs)
        # One ordered scan of the paragraph's lines for ALL its groups, so a
        # second group's numbers cannot match the first group's lines.
        flat = [s.refnum for segs in groups for s in segs]
        heads = {0}
        k = 0
        for segs in groups[:-1]:
            k += len(segs)
            heads.add(k)
        extents_flat = _footnote_extents(doc, o, flat, heads)
        base = 0
        for segs in groups:
            extents = extents_flat[base:base + len(segs)]
            base += len(segs)
            for i, seg in enumerate(segs):
                body = seg.body
                refnum = seg.refnum
                if i == 0:                     # the loose leading spellings, as before
                    am = _strip_anchor(body)
                    if am:
                        refnum = refnum or am[0]
                        body = am[1]
                orphan += 1 if seg.tail_unassigned else 0
                props = {
                    "refnum": refnum,
                    "anchor_marker": f"{{ }}^{{{refnum}}}" if refnum else "",
                    "content": body, "page": o.props.get("page"),
                    "bibkey": o.props.get("bibkey"), "added_by": "footnote_cleanup"}
                # Only when the paragraph HAS one: `_sort_by_flow` defaults an
                # ABSENT flow_index to 10**9, but a key present and None makes
                # two footnotes incomparable and the projection raises.
                if o.props.get("flow_index") is not None:
                    props["flow_index"] = o.props["flow_index"]
                if i:
                    props["split_index"] = i
                if seg.tail_unassigned:
                    props["tail_unassigned"] = True
                ext = extents[i] if i < len(extents) else None
                if ext is None:
                    unlocated += 1
                ext_rs = _extent_realizations(ext)
                # 650 — a group with NO label at all (`refnum` empty here,
                # `ext` unlocated) falls back below to the PARAGRAPH's OWN
                # realization, copied onto the new Footnote whole. That
                # extent is exactly what makes this non-idempotent: `clean`
                # rewrites `props["text"]` from the paragraph's live
                # realization every run (`materialize_transclusions`, which
                # reads the SOURCE stream, not this pass's edit — 636-b), so
                # a paragraph this pass already emptied still carries its
                # OWN `\footnotetext{}` text again next time the projector
                # rebuilds it, and the SAME body — refnum-less, so
                # `adopt_target`'s ordinary (page, refnum, extent) probe
                # never fires — mints a fresh duplicate every drill. Probe
                # with the SAME extent the fallback below will use, so a
                # second pass finds the Footnote it already made instead of
                # building another one for the identical body.
                probe_want = (_extent_anchors(ext) if ext is not None
                             else (_fx.covered_anchors(doc, o) if not refnum
                                   else set()))
                # 637 — the SAME footnote may already be an object, built by
                # `FootnoteProcessor` off MathPix's `footnote` PARENT line while
                # this pass reads the Paragraph over its CHILD lines. Adopt it.
                host = _fx.adopt_target(doc, o.props.get("page"), refnum,
                                        probe_want, taken)
                if host is not None:
                    _fill_footnote(host, body, ext_rs,
                                   tail_unassigned=seg.tail_unassigned,
                                   split_index=i if i else None)
                    taken.add(host.id)
                    adopted += 1
                    n += 1
                    continue
                fn = DocObject(type="Footnote", props=props)
                for r in o.realizations:       # share provenance to the source
                    if r.stream == "mathpix_lines" and r.role == "surface" \
                            and ext is not None:
                        continue               # replaced by the footnote's own extent
                    if r.role == "cleaned":
                        # The paragraph's cleaned realization spans the WHOLE
                        # paragraph and carries no text of its own; copied onto
                        # a Footnote it names another object's extent. The
                        # footnote gets its OWN, the shape FootnoteProcessor
                        # already writes, so `footnotes.body_text` has one
                        # answer for every Footnote in the document.
                        continue
                    fn.add_realization(r)
                for r in ext_rs:
                    fn.add_realization(r)
                from docmodel.core import Realization as _R
                fn.add_realization(_R(stream="derived", role="cleaned",
                                      props={"text": body}))
                add.append(fn)
                n += 1
        new_parts.append(text[pos:])
        remaining = re.sub(r"\s+", " ", "".join(new_parts)).strip()
        if remaining:
            # A malformed footnotetext span (an unbalanced brace deep in
            # MathPix's LaTeX — `_balanced` returning -1 above) can leave
            # `remaining` IDENTICAL to the original `text`: nothing was
            # actually extracted, so there is nothing stale to guard
            # against. Flagging/narrowing here anyway would misfire on an
            # UNCHANGED paragraph whose (still fully accurate) realization
            # needs no help.
            if _norm_ws(remaining) != _norm_ws(text):
                # 650 — the SURFACE realization on `mathpix_lines` still
                # spans the ORIGINAL range (footnotetext lines included): it
                # was built once, by ParagraphProcessor, over the whole
                # group, and nothing here shrinks it to match the
                # now-shorter `text`. Left un-narrowed, the next
                # `materialize_transclusions`/`_transclude_paragraph` reads
                # THAT stale, wide realization (both render from a
                # Paragraph's `surface` Realization, never from
                # `props["text"]`) and puts the very `\footnotetext{...}`
                # content just removed right back — now wrapped in
                # `{{<fn>||FN}}` tokens instead of a `\({ }^{N}\)` label, so
                # the NEXT `extract_footnote_paragraphs` can no longer
                # recognise it as the footnote it already made and mints a
                # fresh, refnum-less duplicate.
                #
                # 650 review round 2 — the FIRST fix routed both readers
                # around the stale span with a flag, which also silently
                # dropped the surviving prose's OWN transclusions (its
                # inline Formula/Citation/Picture objects), because the
                # fallback both readers used skips the whole substitution
                # pipeline. Narrowing the realization to just the
                # surviving anchors is the actual fix: both readers keep
                # using their ORDINARY path, which is now scoped
                # correctly and renders transclusions intact.
                if not _narrow_surface_to_remaining(doc, o, remaining):
                    # Narrowing failed — not necessarily "prose on both
                    # sides" (the shape this comment originally assumed):
                    # 650 review round 3 traced the one real penev_A case
                    # and found a SUB-LINE fragment instead — the footnote
                    # body's own tail-consumption (the LAST segment, with no
                    # "next" label to bound it, per `_footnote_extents`)
                    # absorbs the rest of the last line, leaving `remaining`
                    # a stray fragment of that line (e.g. a lone "}") that
                    # is not a whole-line suffix `_narrow_surface_to_
                    # remaining`'s exact, whole-line match can find. Either
                    # shape — sub-line fragment or genuinely disjoint
                    # prose — refuses the same way and falls back to the
                    # flag, the same "this field was edited, don't re-derive
                    # it" signal `text_source`/`is_translated` already give
                    # a translated paragraph. Kept as its own flag (not
                    # `text_source`) so a footnote-shortened paragraph is
                    # never mistaken for a translated one by
                    # `classify.has_translation`/`docinspect.
                    # element_translations`, which key on that exact twin.
                    # `materialize_transclusions`/`_transclude_paragraph`
                    # still check it, for exactly this fallback case.
                    #
                    # 650 review round 3, finding 6 — counted the same way
                    # its siblings below (`orphan`/`unlocated`/`adopted`)
                    # are, so a rise in how often this fallback engages
                    # (re-losing surviving transclusions at smaller scale,
                    # the way round 1 did at full scale) moves a real
                    # metric instead of requiring per-object inspection to
                    # notice.
                    o.props["footnote_extracted"] = True
                    not_narrowed += 1
            o.props["text"] = remaining
        else:
            drop.append(o.id)
    for fn in add:
        doc.add(fn)
    for pid in drop:
        # `remove`, not `pop`: an emptied Paragraph is
        # still listed by its Section and still in the flow chain. 155 of
        # lib:d68e0271bd4d's dangling child ids came from this line.
        doc.remove(pid)
    if orphan:
        doc.meta["footnote_orphan_tail"] = \
            int(doc.meta.get("footnote_orphan_tail") or 0) + orphan
    if unlocated:
        doc.meta["footnote_span_not_located"] = \
            int(doc.meta.get("footnote_span_not_located") or 0) + unlocated
    if adopted:
        doc.meta["footnote_adopted"] = \
            int(doc.meta.get("footnote_adopted") or 0) + adopted
    if not_narrowed:
        doc.meta["footnote_not_narrowed"] = \
            int(doc.meta.get("footnote_not_narrowed") or 0) + not_narrowed
    return n
