"""
planner — the prerequisite state machine.

pdfdrill commands form a dependency chain (most analysis commands need a built
`model`; `bibfetch`/`citedrill` need a parsed `bibliography`). Historically each
handler chained its own prerequisites ad-hoc. This module makes the chain
DECLARATIVE and introspectable: each command declares `requires:` and a
`done_when:` detector in `commands.yaml`, and `plan()` computes — from the
current sidecar/artifact state — the ordered list of missing steps to run before
a target command.

  pdfdrill steps <cmd> <pdf>     show the chain: what's done, what would run
  pdfdrill <cmd> <pdf> --ensure  auto-run the missing prerequisites, then <cmd>

SAFETY: only OFFLINE, idempotent prerequisites (`model`, `bibliography`) are ever
declared/auto-run. Paid/network steps (mathpix/bibfetch/vision/translate) are
never auto-inserted — `model` self-bootstraps mathpix-or-OCR internally, so the
planner stays free and side-effect-light. The target itself always runs (it is
what the user asked for); only its missing prerequisites are inserted.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional


def load_manifest() -> dict:
    """The canonical command manifest (bundled copy, else the repo's .claude/).

    SPEED (EXACT): parsed once per process and file version, with PyYAML's C
    parser where it is built. The pure-Python `safe_load` of the 174 KB
    manifest took about a second on EVERY invocation, and a single command
    loaded it more than once. `CSafeLoader` is the C parser under the same
    SafeConstructor and resolver, so the data is the same; the test holds
    it to that. A deep copy is returned, because callers may edit theirs.
    """
    import copy
    import yaml
    from . import skill_cmd
    path = skill_cmd._skill_dir() / "commands.yaml"
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    if _MANIFEST.get("key") != key:
        loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
        _MANIFEST["key"] = key
        _MANIFEST["data"] = yaml.load(path.read_text(), Loader=loader)
    return copy.deepcopy(_MANIFEST["data"])


_MANIFEST: dict = {}


def load_graph(manifest: dict) -> tuple[dict[str, list[str]], dict[str, str]]:
    """(requires, done_when) maps from the manifest.

    310 — `reporttex` and `inkconvert` require EACH OTHER, and that is not a
    modelling error: the report is built twice. The first build is the
    `measure` phase, inkdrill measures its PDF, `inkconvert` turns that
    measurement into report.ink.json, and the second build adopts it and
    becomes the `reading` phase. One command name, two phases, so the edge
    genuinely points both ways.

    `plan` drops the back edge, so asking for `reporttex` plans
    `... inkconvert -> reporttex` and asking for `inkconvert` plans
    `... reporttex -> inkconvert` — each the right order for what was asked.
    It did not do that until 310: the guard stopped the RECURSION but still
    appended the dependency, so a fresh document planned reporttex twice.
    """
    requires: dict[str, list[str]] = {}
    done: dict[str, str] = {}
    for c in manifest.get("commands", []):
        if c.get("requires"):
            requires[c["name"]] = list(c["requires"])
        if c.get("done_when"):
            done[c["name"]] = c["done_when"]
    return requires, done


def plan(target: str, requires: dict[str, list[str]], satisfied: set[str]) -> list[str]:
    """Ordered steps to satisfy `target`: each UNSATISFIED transitive prerequisite
    (deepest first), then `target` itself (which always runs). Cycle-safe."""
    out: list[str] = []

    def add(cmd: str, stack: frozenset) -> None:
        if cmd in stack:                      # cycle guard
            return
        for dep in requires.get(cmd, []):
            if dep in satisfied or dep in out:
                continue
            if dep in stack:
                # 310 — the back edge of a cycle. Recursing was already
                # guarded, but the append was not, so `reporttex` requiring
                # `inkconvert` requiring `reporttex` planned reporttex TWICE:
                # once as its own prerequisite, once as the target. It only
                # stayed hidden because every document that had a report
                # already satisfied the edge.
                continue
            add(dep, stack | {cmd})
            if dep not in out:
                out.append(dep)

    add(target, frozenset())
    out.append(target)
    return out


def detect(spec: str, sc, pdf: Path, model_path: Path) -> bool:
    """Is a prerequisite's `done_when` spec satisfied for this document?
      model                    the docmodel artifact exists
      model:geometry           …and its objects actually carry regions
      model:citations_resolved …and it holds the References its Citations need
      artifact:tiddlers        a tiddler array exists and is not older than the
                               model it was projected from
      artifact:report          report.tex AND report.pdf exist, the pdf is not
                               older than the tex, and neither is empty
      artifact:breport         B.tex AND B.pdf, on the same terms
      artifact:evidence        at least one evidence-<kind>.html or
                               evidence-<kind>.pdf, non-empty, and a .pdf not
                               older than its .tex
      artifact:residuals       residuals.html or residuals.pdf, non-empty, and
                               a .pdf not older than its .tex
      lines           a MathPix lines.json sits next to the PDF
      fact:NAME       the sidecar carries that fact
      file:PATTERN    a NON-EMPTY file matching it sits beside the PDF or in
                      its drill folder; {stem} and {bibkey} expand, and a glob
                      is allowed
      lines:glyph     the reading beside the PDF is the glyph reader's own

    `model` is a PRESENCE test and `model:geometry` an ADEQUACY one. The
    distinction matters: a model built by a lane that produces no object regions
    is a perfectly good file that `inspect` can draw nothing from, and a
    presence test calls that state satisfied.
    """
    if spec == "model":
        return model_path.exists()
    if spec == "model:geometry":
        return _model_has_regions(model_path)
    if spec == "model:citations_resolved":
        return _citations_resolved(model_path)
    if spec == "model:translated":
        return _model_has_translation(model_path)
    if spec == "artifact:tiddlers":
        return _tiddlers_current(sc, model_path)
    if spec == "artifact:report":
        return _report_current(sc)
    if spec == "artifact:breport":
        return _breport_current(sc)
    if spec == "artifact:evidence":
        return _evidence_current(sc)
    if spec == "artifact:residuals":
        return _residuals_current(sc)
    if spec == "lines":
        base = pdf.name[:-4] if pdf.name.lower().endswith(".pdf") else pdf.name
        return (pdf.parent / f"{base}.lines.json").exists()
    if spec.startswith("fact:"):
        return sc.has(spec[5:])
    if spec.startswith("file:"):
        # 555 — THE GENERIC ONE. Most commands are done when a file they
        # write is there, and hand-rolling a detector per command is how 131
        # of 144 ended up with none at all. The pattern is relative to the
        # document's folder; `{stem}` is the PDF's stem and `{bibkey}` the
        # sidecar's, so `file:{stem}.md` and `file:tables.json` both work.
        # A glob is allowed.
        #
        # NON-EMPTY IS PART OF THE TEST. The pages repo learned it the hard
        # way — "the guard checked names, so a zero-byte report.pdf passed
        # it" — and a command that wrote nothing has not run.
        #
        # T-0153 — WHERE THE WRITER PUT IT, UNDER THE NAME THE WRITER USED.
        # This looked beside the PDF only and expanded `{bibkey}` to the drill
        # FOLDER's name. Both are right in the one-folder-per-document layout,
        # where the folder is named after the bibkey and holds the PDF. In the
        # `<name>.pdf.drill/` layout both are wrong: `{bibkey}.md` became
        # `<name>.pdf.drill.md` beside the PDF, a file no command writes, so
        # `artifacts` listed `<bibkey>.md` as present and `md` as "not
        # generated yet" in one output (1805.01788-p0003, 2026-11-19).
        stem = pdf.name[:-4] if pdf.name.lower().endswith(".pdf") else pdf.name
        blob = getattr(sc, "blob_dir", None)
        folders = [pdf.parent]
        if blob and Path(blob) != pdf.parent:
            folders.append(Path(blob))
        keys = [str(Path(blob).name)] if blob else []
        try:
            stored = sc.get_evidence("bibkey")
        except AttributeError:
            stored = None
        if stored and stored not in keys:
            keys.insert(0, str(stored))
        if stem not in keys:
            keys.append(stem)
        for key in keys or [stem]:
            pat = spec[5:].replace("{stem}", stem).replace("{bibkey}", key)
            for base in folders:
                try:
                    hits = sorted(base.glob(pat))
                except (ValueError, OSError):
                    continue
                if any(h.is_file() and h.stat().st_size > 0 for h in hits):
                    return True
        return False
    if spec == "lines:glyph":
        # T-0153 — THE GLYPH READER'S OWN READING, NOT ANY FILE OF THAT NAME.
        # `glyphlines` was done when `<stem>.lines.json` existed. `model`
        # leaves a `pdfminer-chars` reading under that name, so `steps` called
        # `glyphlines` done on a document it had never read. The test is the
        # one `cmd_glyphlines` itself uses to decide it has nothing to do.
        return reading_producer(pdf) == "glyphlines"
    if spec == "lines:typed-geometry":
        # 897 — A TYPED, GEOMETRY-BEARING READING, FROM WHICHEVER READER.
        #
        # This asked `_is_mathpix_lines` — "was it bought from MathPix?" — and
        # that is not the question a prerequisite asks. `inspect` requires
        # `mathpix` but never calls it: it reads the reading mathpix populates,
        # and a layer's `requires` names everything it READS. MathPix declares
        # no `source`, so the old test was satisfied by the ABSENCE of a
        # declaration: our own glyph reader passed only through 168 legacy
        # files that omitted a top-level source, and a reading that declared
        # its producer correctly was reported unsatisfiable by a paid step that
        # could not have helped it.
        base = pdf.name[:-4] if pdf.name.lower().endswith(".pdf") else pdf.name
        lp = pdf.parent / f"{base}.lines.json"
        if not lp.exists() or not pdf.exists():
            return False
        if lp.stat().st_mtime < pdf.stat().st_mtime:
            return False
        from .commands import _is_typed_geometry_lines
        return _is_typed_geometry_lines(lp)
    if spec == "artifact:cdncrops":
        return _cdncrops_done(sc, pdf)
    if spec == "artifact:ink":
        return _ink_current(sc)
    return False


def _ink_current(sc) -> bool:
    """310 — report.ink.json exists and is not empty.

    PRESENCE, not freshness, and deliberately: `inkconvert` refuses to
    overwrite an existing report.ink.json without --force, so a freshness test
    would report the document unsatisfied forever while the step that is meant
    to satisfy it declines to act. A detector must agree with the command it
    detects, or the planner asks for the same thing on every run.
    """
    f = sc.blob_dir / "report.ink.json"
    return f.is_file() and f.stat().st_size > 0


def _report_current(sc) -> bool:
    """234 — `reporttex` had no done_when at all, so the planner treated it as
    never satisfied and it could not be named as anyone's prerequisite. It
    produces report.tex and report.pdf; this is the detector it should have
    carried.

    A .tex written beside an OLDER .pdf is the stale pair cmd_reporttex already
    warns about, and a zero-byte pdf passes any name-only check — the pages
    repo's CI learned that one ("the guard checked names, so a zero-byte
    report.pdf passed it"), so size is part of the test here too.
    """
    tex = sc.blob_dir / "report.tex"
    pdf_out = sc.blob_dir / "report.pdf"
    if not (tex.is_file() and pdf_out.is_file()):
        return False
    if tex.stat().st_size == 0 or pdf_out.stat().st_size == 0:
        return False
    return pdf_out.stat().st_mtime >= tex.stat().st_mtime


def _breport_current(sc) -> bool:
    """533 — the same pair test as `artifact:report`, for B.

    B.tex written beside an OLDER B.pdf is the stale pair, and a zero-byte
    B.pdf passes any name-only check.
    """
    tex = sc.blob_dir / "B.tex"
    pdf_out = sc.blob_dir / "B.pdf"
    if not (tex.is_file() and pdf_out.is_file()):
        return False
    if tex.stat().st_size == 0 or pdf_out.stat().st_size == 0:
        return False
    return pdf_out.stat().st_mtime >= tex.stat().st_mtime


def _evidence_current(sc) -> bool:
    """`evidence` writes one file PER KIND and per format
    (evidence-<kind>.html or evidence-<kind>.pdf), not a fixed pair like
    report/breport, so current means at least one of either sits beside the
    PDF, non-empty — and, for a .pdf, not older than its own .tex (the same
    stale-pair guard as artifact:report/artifact:breport)."""
    for f in sorted(sc.blob_dir.glob("evidence-*.html")):
        if f.is_file() and f.stat().st_size > 0:
            return True
    for f in sorted(sc.blob_dir.glob("evidence-*.pdf")):
        if not (f.is_file() and f.stat().st_size > 0):
            continue
        tex = f.with_suffix(".tex")
        if tex.is_file() and tex.stat().st_mtime > f.stat().st_mtime:
            continue
        return True
    return False


def _residuals_current(sc) -> bool:
    """`residuals` writes ONE of residuals.html or residuals.pdf per run
    (--pdf selects the PDF path), not a fixed pair like report/breport — so
    current means either sits beside the PDF, non-empty, and for the .pdf,
    not older than its own .tex (the same stale-pair guard as
    artifact:report/artifact:evidence)."""
    html = sc.blob_dir / "residuals.html"
    if html.is_file() and html.stat().st_size > 0:
        return True
    pdf_out = sc.blob_dir / "residuals.pdf"
    if not (pdf_out.is_file() and pdf_out.stat().st_size > 0):
        return False
    tex = sc.blob_dir / "residuals.tex"
    if tex.is_file() and tex.stat().st_mtime > pdf_out.stat().st_mtime:
        return False
    return True


def _cdncrops_done(sc, pdf: Path) -> bool:
    """Every EQ tiddler with a CDN canonical_uri has its crop on disk. A
    document whose math carries no CDN crops (keyless routes) is trivially
    satisfied — there is nothing to fetch."""
    import json as _json
    rel = None
    try:
        rel = sc.get_evidence("tiddlers_path")
    except Exception:
        pass
    tid = (pdf.parent / rel) if rel else (pdf.parent / f"{pdf.stem}.tiddlers.json")
    if not tid.is_file():
        return False
    try:
        tiddlers = _json.loads(tid.read_text(encoding="utf-8",
                                             errors="replace"))
    except Exception:
        return False
    crops = pdf.parent / "report-crops"
    need = [t["title"] for t in tiddlers
            if "_EQ" in t.get("title", "")
            and str(t.get("canonical_uri", "")).startswith("http")]
    if not need:
        return True
    return all((crops / f"{t}.jpg").is_file()
               and (crops / f"{t}.jpg").stat().st_size > 500 for t in need)


def _slow_note(command: str) -> "str | None":
    """What the manifest says this command costs in TIME, or None.

    Separate from `network` on purpose: `network` means never auto-run (a bill
    nobody signed), `slow` means auto-run but say so (an offline step that
    takes minutes). Conflating them would either bill silently or refuse a
    free step."""
    try:
        for c in load_manifest().get("commands", []):
            if c["name"] == command:
                note = c.get("slow")
                return " ".join(str(note).split()) if note else None
    except Exception:                                        # noqa: BLE001
        return None
    return None


def _slow_rate(command: str) -> "str | None":
    r"""The per-page rate out of a `slow:` note — `"9.5 s/page"` — or None.

    THE PRICE BELONGS WHERE THE CHOICE IS MADE. `_slow_note` is printed by
    `--ensure`, which is the moment the time is already being spent;
    `pdfdrill steps` is the moment an operator decides. Measured 2026-10-29:
    `steps inspect` named `glyphlines` as the free alternative to `mathpix`
    with no indication that it reads every glyph on every page — 25 min on a
    470-page volume — so "free" was the only axis on screen, which is the same
    one-axis blindness that sent 16 documents to the paid lane a day earlier.

    Every `slow:` note states its rate as `N s/page`; the gate for that is in
    `tests/test_a_heavy_command_says_so_before_it_spends.py`, so this reads a
    convention rather than guessing at prose.
    """
    import re as _re
    note = _slow_note(command)
    if not note:
        return None
    m = _re.search(r"([\d.]+)\s*s/page", note)
    if not m:
        return "minutes"
    # A CONDITIONAL COST MUST SAY WHAT IT IS CONDITIONAL ON. `geometry` is
    # 0.12 s/page as the pdftotext fusion and 9.5 s/page with `--layout`, and
    # `steps` showed the bare 9.5 for a chain that runs it WITHOUT the flag —
    # a price quoted for work the chain was not going to do. The note names
    # the flag (the gate for that is `test_drill_runs_nothing_that_declares_a
    # _cost`, which holds drill to not passing it), so the rate carries it.
    flag = _re.search(r"--[a-z][a-z-]*", note)
    return (f"{m.group(1)} s/page with {flag.group(0)}" if flag
            else f"{m.group(1)} s/page")


def network_commands(manifest: dict) -> set:
    """Commands the manifest marks network/paid — DECLARED as dependencies,
    NEVER auto-run: `ensure` names them instead (a dependency that is not in
    the manifest is not a dependency, it is a hope — but a paid step that
    auto-runs is a bill nobody signed)."""
    return {c["name"] for c in manifest.get("commands", [])
            if c.get("network")}


def _model_objects(model_path: Path):
    """The model's `objects`, read raw for the cheap planner checks, or None
    when there is no model, it does not parse, or it is above
    `model_io.MODEL_SIZE_LIMIT` -- a 9.3 GB model parsed here took `artifacts`
    to 10-16 GB (the owner's nightly audit, 2026-12-17)."""
    import json
    from .model_io import MODEL_SIZE_LIMIT
    try:
        if model_path.stat().st_size > MODEL_SIZE_LIMIT:
            return None
        with open(model_path, "r", encoding="utf-8") as f:
            return json.load(f).get("objects") or []
    except (OSError, json.JSONDecodeError):
        return None


def _model_has_regions(model_path: Path) -> bool:
    """True if ANY object in the model carries a region. Reads the objects list
    directly (no Document build) so the check stays cheap enough to run on every
    plan; any read error answers False, so a missing capability is never assumed.
    """
    objs = _model_objects(model_path)
    if objs is None:
        return False
    it = objs.values() if isinstance(objs, dict) else objs
    return any((o.get("props") or {}).get("region") for o in it)


def _model_has_translation(model_path: Path) -> bool:
    """Does the model still carry translated prose (a `<field>_source` twin)?

    `translate` writes into the MODEL; `model --force` rebuilds it from
    lines.json, which never held the translation. The TRANSLATED fact and
    `translated_lang` survive in the sidecar, so the document keeps REPORTING as
    translated while showing a single language. Asked of the model, not the
    fact.
    """
    objs = _model_objects(model_path)
    if objs is None:
        return False
    it = list(objs.values()) if isinstance(objs, dict) else objs
    for o in it:
        pr = o.get("props") or {}
        for k in pr:
            if k.endswith("_source") and k[:-7] in pr:
                return True
    return False


def _citations_resolved(model_path: Path) -> bool:
    """Does the model have the References its Citations point at?

    True when there is nothing to resolve (no Citations) or at least one
    Reference exists. Deliberately reads the MODEL rather than a sidecar fact:
    the fact records that `bibliography` once ran, but the References it
    produced live in the model, and rebuilding the model discards them while the
    fact stays set — so the machine believed the bibliography existed while
    every citation rendered as a placeholder stub.
    """
    objs = _model_objects(model_path)
    if objs is None:
        return False
    it = list(objs.values()) if isinstance(objs, dict) else objs
    has_cit = has_ref = False
    for o in it:
        t = o.get("type")
        if t == "Citation":
            has_cit = True
        elif t == "Reference":
            has_ref = True
            break                       # one is enough to call it resolved
    return has_ref or not has_cit


def _tiddlers_current(sc, model_path: Path) -> bool:
    """Is there a tiddler array, and is it NEWER than the model?

    Delegates to `layer_detect.has_tiddlers`, which is the same rule used by
    the rebuild-time retraction. Two implementations of "is this projection
    current" is how they drift apart, and there were already two staleness
    notions in commands.py before this.
    """
    from .layer_detect import has_tiddlers
    blob = getattr(sc, "blob_dir", None)
    if not blob:
        return False
    return has_tiddlers(Path(blob), Path(model_path))


def satisfied_set(done: dict[str, str], sc, pdf: Path, model_path: Path) -> set[str]:
    return {cmd for cmd, spec in done.items() if detect(spec, sc, pdf, model_path)}


# --------------------------------------------------------------------------- #
#  Command-level glue (used by cli._do_steps and the --ensure pre-step).
# --------------------------------------------------------------------------- #
def resolve_steps(target: str, pdf: Path) -> tuple[list[str], set[str]]:
    """(ordered steps incl. target, satisfied set) for `target` on `pdf`."""
    from .sidecar import Sidecar
    from .commands import _model_path
    man = load_manifest()
    requires, done = load_graph(man)
    sc = Sidecar(pdf)
    sat = satisfied_set(done, sc, pdf, _model_path(sc))
    return plan(target, requires, sat), sat


def equivalent_commands(manifest: dict) -> dict:
    """Commands that satisfy the SAME `done_when` -> the set of them.

    The prerequisite graph names a command (`requires: [mathpix]`) but the
    condition it actually waits on is that command's `done_when` — and more
    than one command can meet it. `mathpix` and `gemmaocr` both end with a
    typed, geometry-bearing reading beside the PDF; either satisfies
    `inspect`. Without this, a message about a missing prerequisite names
    only the command the consumer happened to list.
    """
    by_cond: dict = {}
    for c in manifest.get("commands", []):
        # `done_when` is what the command FINISHES with; `also_satisfies` is a
        # further condition it meets. Grouping on `done_when` alone compared
        # two commands by the SPELLING of their condition, so `glyphlines`
        # (`file:{stem}.lines.json`, free and offline) never joined `mathpix`
        # and `gemmaocr` (`lines:typed-geometry`) although its reading passes
        # that very detector. The consequence had a price: a missing
        # prerequisite named only the two commands that cost money.
        for cond in (c.get("done_when"), c.get("also_satisfies")):
            if cond:
                by_cond.setdefault(cond, set()).add(c["name"])
    out: dict = {}
    for names in by_cond.values():
        for n in names:
            out[n] = set(names)
    return out


def reading_producer(pdf: Path) -> "str | None":
    """The command that wrote the reading beside `pdf`, or None.

    Read from the `source` the lines.json declares. A reading that declares
    nothing and has MathPix's shape is MathPix's.
    """
    from .commands import _lines_json_source, _is_mathpix_lines
    base = pdf.name[:-4] if pdf.name.lower().endswith(".pdf") else pdf.name
    lp = pdf.parent / f"{base}.lines.json"
    if not lp.exists():
        return None
    try:
        src = str(_lines_json_source(lp) or "")
        if src.startswith("pdfminer-docmodel"):
            return "glyphlines"
        if src.startswith("gemma"):
            return "gemmaocr"
        if src.startswith("pdfminer") or src.startswith("pdftotext"):
            return "model"
        if _is_mathpix_lines(lp):
            return "mathpix"
    except (OSError, ValueError):
        return None
    return None


def _met(sat: set, pdf: Path, man: dict) -> str:
    """The satisfied commands, each said as what it is.

    T-0153 — "already done: …, glyphlines, …" on a document `glyphlines` never
    read. The satisfied set holds CONDITIONS that are met, and a condition can
    be met by another command's output: a typed reading satisfies `mathpix`,
    `gemmaocr` and `glyphlines` alike, whichever of them wrote it. So the list
    is headed by what it is (nothing left to run), and a reading command that
    did not write the reading on disk is named as not run, with the one that
    did.
    """
    if not sat:
        return "none"
    readers = {c["name"] for c in man.get("commands", [])
               if "lines:typed-geometry" in (c.get("done_when"),
                                             c.get("also_satisfies"))}
    who = reading_producer(pdf)
    out = []
    for c in sorted(sat):
        if c in readers and who and c != who:
            out.append(f"{c} (not run: the reading on disk is `{who}`'s)")
        else:
            out.append(c)
    return ", ".join(out)


def describe(target: str, pdf: Path) -> str:
    steps, sat = resolve_steps(target, pdf)
    prereqs = steps[:-1]
    if not prereqs:
        return (f"`{target}` for {pdf.name}: prerequisites satisfied "
                f"(condition met for: {_met(sat, pdf, load_manifest())}) "
                f"— runs directly.")
    man = load_manifest()
    paid = network_commands(man)
    alts = equivalent_commands(man)
    def _tag(c):
        if c not in paid:
            rate = _slow_rate(c)
            return f"{c} ({rate})" if rate else c
        # FREE FIRST, AND SAID TO BE FREE. The alternatives were listed in
        # name order with no price on them, so `gemmaocr` (metered) read the
        # same as `glyphlines` (free, offline) and the cheapest lane was the
        # one nobody could see. 16 documents were drilled on the weaker free
        # reader and this message sent the owner to a paid one (2026-10-28).
        _net = {x["name"]: bool(x.get("network")) for x in man["commands"]}
        other = sorted(alts.get(c, set()) - {c},
                       key=lambda o: (bool(_net.get(o, False)), o))
        def _alt(o):
            bits = [] if _net.get(o, False) else ["free, offline"]
            rate = _slow_rate(o)
            if rate:
                bits.append(rate)
            return "`pdfdrill %s`%s" % (o, f" ({', '.join(bits)})" if bits else "")
        other = [_alt(o) for o in other]
        if other:
            # NAME THE ALTERNATIVE. Two commands can satisfy one `done_when`
            # — `mathpix` buys a typed reading and `gemmaocr` reads one with a
            # model at about a fiftieth of the price — and a message that
            # names only the first sends the operator to the dearer lane
            # because it happens to be the one the consumer's `requires`
            # mentions. `requires` names what a layer READS; which command
            # produces it is the operator's choice.
            return (f"{c} (paid — run `pdfdrill {c}` yourself; or "
                    f"{', '.join(other)}, which "
                    f"satisfies the same prerequisite)")
        return f"{c} (paid — run `pdfdrill {c}` yourself)"
    return (f"`{target}` for {pdf.name} would run, in order:\n  "
            + " → ".join(f"{s}" for s in steps)
            + f"\n  (missing prerequisites: {', '.join(_tag(c) for c in prereqs)}; "
            f"--ensure auto-runs the offline ones and NAMES the paid ones; "
            f"condition already met for: {_met(sat, pdf, man)})")


def ensure(target: str, pdf: Path, handlers: dict, pdf_arg: str,
           quiet: bool = True) -> list[str]:
    """Run the missing OFFLINE prerequisites of `target` (not `target` itself)
    via their handlers, in order. Returns the prereq steps that were run. Each
    handler is idempotent, so this is safe even if a step turns out to be done.

    SILENT by default. A prerequisite is machinery, not an answer: printing each
    step's report turns one request into a wall of intermediate commentary and
    buries the result the user actually asked for. Pass `quiet=False` when
    debugging a chain (`pdfdrill steps` shows the plan without running it).
    """
    from .commands import no_paid_steps
    steps, _ = resolve_steps(target, pdf)
    paid = network_commands(load_manifest())
    ran, blocked = [], []
    # 159: refusing the paid STEPS is not enough. `model` is offline in the
    # manifest but calls cmd_mathpix directly when no lines.json exists, so a
    # paid call was reachable through an offline-looking prerequisite — it
    # bought 32 pages for bradley_spring22 during a run meant to spend nothing.
    # The guard wraps the whole prerequisite run, so any depth of auto-chain
    # beneath it refuses too.
    with no_paid_steps():
        for step in steps[:-1]:               # everything except the target
            if step in paid:
                blocked.append(
                    f"{target} requires {step} — run `pdfdrill {step} "
                    f"{pdf.name}` (network/paid; never auto-run)")
                continue
            fn = handlers.get(step)
            if fn is None:
                continue
            # 899 — SILENCE IS FINE FOR A FAST STEP AND A DEFECT FOR A SLOW
            # ONE. `ensure` is quiet on purpose: a prerequisite is machinery,
            # not an answer. But `memberprofile` requires `profile`, which
            # reads every glyph on every page — 17m19s on the 470-page ICDAR
            # part IV — and drillui appends `--ensure` to every command (896),
            # so the only way to reach the new command was a 17-minute freeze
            # with nothing on screen. A step that costs minutes says so BEFORE
            # it spends them, whatever `quiet` says; the manifest carries the
            # cost (`slow:`) so the planner never has to guess it.
            why = _slow_note(step)
            if why:
                print(f"[ensure] {target} requires {step} first — {why}",
                      file=__import__("sys").stderr, flush=True)
            out = fn([pdf_arg])
            if out and not quiet:
                print(out)
            ran.append(step)
    for msg in blocked:
        print(f"[ensure] {msg}", file=__import__("sys").stderr)
    return ran
