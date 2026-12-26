"""pdfdrill CLI — flat commands, prose output, sidecar persistence.

Each command does one thing, returns prose the LLM can quote directly.
State persists in paper.pdf.drill.json next to the PDF.

Usage:
    pdfdrill size paper.pdf
    pdfdrill abstract paper.pdf
    pdfdrill toc paper.pdf
    pdfdrill fonts paper.pdf
    pdfdrill status paper.pdf
    pdfdrill md paper.pdf [--pages 3-7]
    pdfdrill page paper.pdf 5
    pdfdrill fetch paper.pdf md [--section 3]
    pdfdrill plan paper.pdf "What theorem is proved?"
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from . import private


def _reassemble_spaced_path(rest: list) -> list:
    """The shell splits an UNQUOTED filename with spaces into several args. If a
    leading run of non-flag args joins (with spaces) into an existing local file,
    collapse that run into ONE arg so the handler sees the whole path. The LONGEST
    existing prefix wins, so a trailing positional (e.g. a page number) survives.
    No-op when args[0] is a flag/URL or already resolves (a correctly-quoted path)."""
    if not rest or rest[0].startswith("-"):
        return rest
    from . import sources
    if sources.is_url(rest[0]) or Path(rest[0]).expanduser().exists():
        return rest
    run = 0
    for a in rest:
        if a.startswith("-"):
            break
        run += 1
    for k in range(run, 1, -1):                     # longest join first (needs ≥2)
        joined = " ".join(rest[:k])
        if Path(joined).expanduser().exists():
            return [joined] + rest[k:]
    return rest


#: `drill` reported a lane and did not run it. The owner's decision (2026-10-21):
#: non-zero for BOTH cases — no free lane on this install, and a paid lane named
#: and deliberately not run. The reasoning is the same for both: the command
#: promises "ends with an inspect.html you can open", and in neither case is
#: there one. A planner that reports an unrunnable route and exits 0 cannot be
#: tested by a script, and every caller has to parse prose to find out whether
#: it got a reading. The MESSAGE is unchanged; only the status is new.
EXIT_LANE_NOT_RUN = 3


class Report(str):
    """A handler's output that also carries the process exit code.

    A `str` subclass on purpose: every handler returns prose, `main` prints it
    and returns 0, and nothing in that path should have to change for one
    command to carry a status. `_emit(result)` prints this exactly as before;
    only `main`'s return value reads the extra attribute.
    """
    exit_code = 0

    def __new__(cls, text: str, exit_code: int = 0):
        obj = super().__new__(cls, text)
        obj.exit_code = int(exit_code)
        return obj


def main():
    args = sys.argv[1:]

    # WHICH CODE IS THIS? — printed first, by every command, before anything it
    # says can be trusted. `pdfdrill` is an editable install resolving to a
    # working checkout, so the program is whatever is checked out; on
    # 2026-11-10 the owner's terminal ran a branch another session had made
    # forty minutes earlier and nothing said so. `doctor` already reported it
    # and the owner does not run `doctor` before every command, which is why
    # this is in the dispatch path instead.
    #
    # ON STDERR, NOT STDOUT, and that is not a detail. MEASURED: 8 test files in
    # this suite call `json.loads` on a pdfdrill command's stdout and 23
    # commands take `--json`, so a line printed there would break every one of
    # them. Both streams reach a person at a terminal, so they see it; a parser
    # reading stdout still gets a document. A banner that corrupted machine
    # output would be a new silent defect in a change made to end one.
    try:
        from . import codeidentity
        print(codeidentity.banner(), file=sys.stderr, flush=True)
    except Exception:                       # noqa: BLE001
        pass                                # never let the banner break the CLI

    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0

    cmd = args[0]
    rest = args[1:]

    # Recover an unquoted filename the shell split on its spaces (e.g.
    # `distill My Great Paper.pdf` → the handler sees one path arg).
    rest = _reassemble_spaced_path(rest)

    if cmd not in HANDLERS:
        # Backward compat: if first arg is a file/dir, treat as "run"
        if Path(cmd).exists():
            rest = [cmd] + rest
            cmd = "drill"
        else:
            print(f"Unknown command: {cmd}. Run `pdfdrill help` for usage.", file=sys.stderr)
            return 1

    # PREFLIGHT HARD STOP: a build/extract command from a non-interactive caller
    # is refused unless the owner acked (`pdfdrill preflight --ack <TOKEN>`), so it can't
    # silently produce trusted-but-wrong output from a half-read SKILL. Read-only
    # bootstrap commands stay open. Bypass with PDFDRILL_NO_PREFLIGHT=1.
    try:
        from . import preflight
        if preflight.blocks(cmd, rest):
            print(preflight.gate_message(cmd), file=sys.stderr)
            return 2
    except Exception:
        pass                                # a broken gate must never brick the CLI

    # --ensure: auto-insert the missing OFFLINE prerequisite steps (model /
    # bibliography) before running the target — the state machine reacting to a
    # skipped step. The target's own handler still runs normally afterwards.
    if "--ensure" in rest:
        rest = [a for a in rest if a != "--ensure"]
        try:
            from . import planner
            pdf_arg = next((a for a in rest if not a.startswith("-")), None)
            if pdf_arg is not None:
                # 896 — PLAN AGAINST THE DOCUMENT, NOT THE ARGUMENT. Every
                # `done_when` resolves against `pdf.parent` and the PDF's stem,
                # so the planner needs the PDF, and this passed the raw token.
                # A folder (`<name>/`) or a bare library name — the two forms
                # drillui uses, and drillui appends `--ensure` to EVERY command
                # — made it look beside the folder instead of inside it. A
                # fully drilled document then planned
                # `[model, geometry, mathpix, inspect]` where the truth was
                # `[inspect]`: two offline steps re-run on every command, and a
                # paid-step note for a MathPix reading already on disk. Only the
                # LOCAL lookups are done here, never the download branch —
                # planning must not acquire anything.
                # Silent: the prerequisites are how the target gets built, not
                # something the caller asked to read about.
                _target = plan_target(pdf_arg)
                fold_page_lines(_target)     # 897 — plan against the real disk
                planner.ensure(cmd, _target, HANDLERS, pdf_arg)
        except Exception as e:
            _emit(f"[ensure] skipped ({e})", sys.stderr)        # stderr only

    # 634 — the claim ledger. Every command that adds objects to a model does
    # it in its OWN process (a drill is 22 of them), so recording has to be on
    # for the command, not only for the build: `bibliography`, `lists`,
    # `annotate` and `clean` all attach realizations to a model `model` built,
    # and their claims belong in the same ledger. `save_model` merges what this
    # process recorded with the attribution the previous one persisted.
    try:
        from docmodel import ledger as _ledger
        _ledger.start_recording()
    except Exception as _e:                 # a measurement never bricks the CLI
        # ...but it does not fail SILENTLY either: without the recorder every
        # claim this command makes reads `unattributed` in the model's ledger,
        # and a reader would have no way to tell that from a document whose
        # modules genuinely claimed nothing.
        _emit(f"[ledger] claim recording is OFF for this command "
              f"({type(_e).__name__}: {_e}); claims will be unattributed",
              sys.stderr)

    global _CURRENT_CMD
    _CURRENT_CMD = cmd
    try:
        result = HANDLERS[cmd](rest)
        # A MOVE THE USER DID NOT ASK FOR, REPORTED WHERE THEY WILL SEE IT.
        # Adoption happens inside argument resolution, several frames below any
        # handler, so it had no voice: a document passed by name came back from
        # a different path in silence, and the next command typed with the old
        # path found nothing. Printed BEFORE the result, because it changed the
        # meaning of the argument the result is about.
        try:
            from . import sources as _src
            # THE SAME NOTE FOR THE OTHER MOVER. `doclock.ensure_doc_folder`
            # relocates a document into `<stem>/` when a second document
            # shares its folder (854), and said nothing — so the user's file
            # moved and the next command they typed with the old path found
            # nothing. Adoption learned this in the 2026-10-22 audit; this
            # path had the same duty and not the same code.
            try:
                from . import doclock as _dl
                _mv = _dl.last_move()
                if _mv:
                    _frm, _to = _mv
                    _emit(f"note: {_frm.name} stays where it is; pdfdrill "
                          f"works on a copy of it in {_to.parent.name}{os.sep}"
                          f" — a second document shares that folder, and both "
                          f"would write `evidence-*.pdf` and `residuals.pdf` "
                          f"under the same names. Its outputs are there.")
            except Exception:                   # noqa: BLE001
                pass
            moved = _src.last_adoption()
            if moved:
                frm, to = moved
                _emit(f"note: {frm.name} stays where it is; pdfdrill works "
                      f"on a copy of it in {to.parent}{os.sep} (the "
                      f"one-folder-per-document layout of the declared library "
                      f"root). PDFDRILL_NO_AUTOFOLDER=1 or unset `library_root` "
                      f"to work beside the file itself.")
        except Exception:                   # noqa: BLE001
            pass
        if result:
            _emit(result)
        # A handler that has something to say about the exit status says it with
        # a `Report`; everything else is a plain str and still exits 0.
        return getattr(result, "exit_code", 0)
    except Exception as e:
        # Name the exception TYPE (a bare "No such file …" hides that it's a
        # FileNotFoundError from deep in a handler); PDFDRILL_DEBUG=1 prints the
        # full traceback so the exact failing file/line is visible.
        _emit(f"Error [{type(e).__name__}]: {e}", sys.stderr)
        if os.environ.get("PDFDRILL_DEBUG"):
            import traceback
            traceback.print_exc()
        return 1


def _emit(text: str, stream=None) -> None:
    """Print `text` even when it carries a non-UTF-8 filename.

    A path whose bytes are not valid UTF-8 (latin-1 accents in a downloaded
    filename: `Dihedral homologi p\xe5 skjemaer og \xe9tale descent`) reaches
    Python as surrogate escapes, and printing one to a UTF-8 stdout raises
    UnicodeEncodeError. That raise happened INSIDE the try around the handler,
    so the CLI reported `Error [UnicodeEncodeError]` and exited 1 for a command
    that had already written report.tex and compiled report.pdf — a failure
    reported after a success, which is worse than either.

    surrogateescape first, so a consumer piping the output back into the shell
    gets the REAL bytes of the name; `replace` only if the stream refuses.
    """
    stream = stream or sys.stdout
    try:
        print(text, file=stream)
        return
    except UnicodeEncodeError:
        pass
    buf = getattr(stream, "buffer", None)
    enc = getattr(stream, "encoding", None) or "utf-8"
    for errors in ("surrogateescape", "replace"):
        try:
            data = (text + "\n").encode(enc, errors)
        except UnicodeEncodeError:
            continue
        if buf is not None:
            buf.write(data)
            buf.flush()
        else:
            stream.write(data.decode(enc, "replace"))
        return


def _not_found_message(arg: str, resolved: Path) -> str:
    """Say WHERE we looked, and name the near miss.

    "Not found: 1001850.pdf" is true and useless: the file was in the library
    the whole time, one directory down, and the user had just listed it. A
    lookup that searched three places must say so, because the reader's next
    move depends entirely on which of them was wrong — a typo, the wrong
    working directory, or a document that really is not there.
    """
    from . import sources
    lines = [f"Not found: {arg}"]
    cwd = Path.cwd()
    lines.append(f"  as a path, relative to {cwd}")
    try:
        from . import config as cfg
        root = cfg.library_root()
        lines.append(f"  in the library {root} — by folder, by stem, "
                     f"and as a loose file")
        # A near miss is worth more than the whole listing. Substring matching
        # is not enough — the case that sends people here is a TYPO, and
        # "Zwiebln" contains nothing of "Zwiebeln". difflib answers both.
        import difflib
        stem = Path(arg).stem
        names = [d.name for d in private.library_dirs(root)]
        near = difflib.get_close_matches(stem, names, n=3, cutoff=0.7)
        low = stem.lower()
        near += [n for n in names
                 if low and low in n.lower() and n not in near][:3 - len(near)]
        if near:
            lines.append("  did you mean: " + ", ".join(near[:3]) + "?")
    except Exception:                       # noqa: BLE001
        pass
    lines.append("  (a bare arXiv id or an https URL is downloaded; "
                 "`pdfdrill config show` for the library root)")
    return "\n".join(lines)


def fold_page_lines(p: Path) -> None:
    """Fold a `<stem>.lines/page-NNNN.json` folder into `<stem>.lines.json`.

    Called from BOTH doors a command passes through, and that is the point:
    `_probe_on_acquire` runs inside the handler, but `--ensure` plans before
    the handler is reached. Folded in only once (the second call is two stat
    calls), so the planner sees the same disk the handler will.

    897 — the first version was in `_probe_on_acquire` alone, and so the FIRST
    command on a fresh page folder planned against a lines.json that did not
    exist yet: `inspect --ensure` named the paid MathPix step, then built the
    inspector from the reading it had just assembled. A prerequisite reported
    missing and a command that worked anyway is the worst of the two answers.
    """
    if p.suffix.lower() != ".pdf" or not p.is_file():
        return
    from . import pagelines
    try:
        rep = pagelines.assemble(p)
        if rep is not None and rep.get("wrote"):
            # Said once per pdf2mmd2 run, not per command: a no-op returns
            # early inside `assemble`. stderr, because the command's own prose
            # is the answer to what the user asked for and this is provenance.
            _emit(pagelines.report_text(rep), stream=sys.stderr)
    except pagelines.PageLinesError as e:
        # The ONE case that must stop the command. A page folder that cannot be
        # ordered would otherwise be read as a document with its pages in an
        # arbitrary order, which looks complete.
        raise FileNotFoundError(f"{p.name}: {e}") from e
    except Exception:                       # noqa: BLE001
        pass                                # never let provenance fail a command


def plan_target(pdf_arg: str) -> Path:
    """The PDF a prerequisite plan must be computed against.

    Every `done_when` resolves against `pdf.parent` and the PDF's stem, so the
    planner needs the DOCUMENT; `--ensure` handed it the raw command-line
    token. For a folder (`<name>/`) or a bare library name — the two forms
    drillui uses, and drillui appends `--ensure` to every command — that made
    it look beside the folder instead of inside it. Measured on a fully
    drilled `1306.1660`: the token planned `[model, geometry, mathpix,
    inspect]` where the document's truth was `[inspect]`, so two offline steps
    re-ran on every command and a paid-step note named a MathPix reading
    already on disk.

    LOCAL lookups only — `pdf_in_folder`, then the library. Never the download
    branch `_pdf` goes on to use: planning must not acquire anything, and a
    URL or a bare arXiv id has no plan to compute until it has been fetched.
    Falls back to the token itself, so an unresolvable one plans as before.

    896 LEFT ONE SPELLING, and it was the one drillui stores. `add <url>` keeps
    the URL as the document's identity, so every later command in that session
    carried it — and `Path("https://arxiv.org/pdf/2209.02970")` collapses to
    `https:/arxiv.org/pdf/2209.02970`, which exists nowhere. Measured
    2026-11-10: the URL planned `[model, md]` while the same document's file
    planned `[md]`, so `--ensure` re-ran `model` on a model sixty seconds old,
    and `pdfdrill steps md <url>` said "prerequisites satisfied" about that
    same document in that same minute. Two planners, one document, two answers.

    An ALREADY-FETCHED archive document is a local lookup like any other: the
    URL names an id, the id names the folder the document is already in
    (`archive_stem`), and the library answers. A URL for a document not yet
    fetched still returns the token — there is no plan to compute until it is
    there, and finding out would mean acquiring it, which this must not do.
    """
    tok = Path(pdf_arg).expanduser()
    try:
        from . import sources as _s, config as _c
        hit = _s.pdf_in_folder(tok)
        if hit is None and not tok.exists():
            hit = _s.library_pdf_for(pdf_arg, _c.library_root())
        if hit is None and not tok.exists():
            # A URL / `arXiv:` token / bare id, mapped to the name the document
            # carries ON DISK. `parse_arxiv_id` already refuses a non-arXiv
            # host (806), so another provider's URL cannot land here.
            aid = _s.parse_arxiv_id(pdf_arg)
            if aid:
                hit = _s.library_pdf_for(_s.archive_stem("arxiv", aid),
                                         _c.library_root())
        if hit is not None:
            return hit
    except Exception:                       # noqa: BLE001
        pass
    return Path(pdf_arg)


def _probe_on_acquire(p: Path) -> Path:
    """Run the three cheap probes the first time we resolve a PDF.

    Measured at 420 ms for the whole document (pdfinfo 11, `pdfimages -list`
    198, pdftotext 212), which is less than the cost of deciding whether to run
    them — and every later consumer then reads the sidecar instead of shelling
    out again. Once per document: `probes.ensure` is a sidecar read afterwards.

    Only PDFs. `markdown`/`latexbook` resolve .md/.tex through here too, and
    probing those would store a failed pdfinfo AND mark them probed, so nothing
    would ever look again.
    """
    # 842 — IS IT A PDF AT ALL? Before any probe, before pdfinfo, before the
    # folder tidying below. A failed download keeps the name it was saved
    # under, so the extension proves nothing, and every tool downstream reports
    # the CONSEQUENCE instead of the cause — pdfinfo "Couldn't open file", the
    # abstract search "no abstract block detected", and the document ends up
    # recorded as a paper that merely happens to have no abstract. 30 folders
    # in this library were HTML error pages, a 9-byte "not found", a 92-byte
    # "Bad token", or a 0-byte stub beside a half-finished `.pdf.part`.
    #
    # Only files we are treating AS PDFs: `markdown`/`latexbook` resolve .md
    # and .tex through here too, and those are not PDFs by design.
    if p.suffix.lower() == ".pdf" and p.is_file():
        from . import pdf_reading as _pr
        why = _pr.pdf_header_problem(p)
        if why:
            raise _pr.NotAPDF(f"{p.name} {why}")

    # ONE FOLDER PER DOCUMENT, everything under it — the layout a download
    # already gets. A PDF copied into the library by hand stayed at the root,
    # and `blob_dir_for` then chose the legacy layout, so a single document
    # became four entries side by side (`x.pdf`, `x.pdf.drill/`,
    # `x.pdf.drill.json`, `x.profile.json`). Done here because every local
    # path in the CLI funnels through this call, and only for an undrilled
    # PDF sitting in the library root, where the move is a rename with no
    # reference to break. Nothing outside the library is ever moved.
    try:
        from . import config as _cfg, sources as _src
        p = _src.adopt_into_doc_folder(p, _cfg.library_root())
    except Exception:                       # noqa: BLE001
        pass                                # never let tidiness fail a command
    # 896 — A READING DELIVERED AS ONE FILE PER PAGE. `~/pdf2mmd2` writes
    # `<stem>.lines/page-NNNN.json`, each file exactly one `pages[]` element.
    # Folded into `<stem>.lines.json` here, because this call is the one door
    # every locally resolved document already passes through, so no command
    # changes: `model`, `inspect`, `md` and `eqreport` go on reading an
    # ordinary lines.json. A reading we did not write is never replaced.
    fold_page_lines(p)
    # `glyphlines --only lines` (board 122): the three probes feed the
    # sidecar and the probe-* files, and nothing in lines.json reads them.
    if _SKIP_PROBES:
        return p
    try:
        if p.suffix.lower() == ".pdf" and p.is_file():
            from . import probes
            from .sidecar import Sidecar
            probes.ensure(p, Sidecar(p))
    except Exception:                       # noqa: BLE001
        pass                                # a probe never blocks a command
    return p


#: T-0159 — THE FLAGS A COMMAND DECLARES, FROM THE ONE SOURCE.
#:
#: MEASURED 2026-11-22: sixteen commands refused their own documented flags.
#: `pdfdrill profile x.pdf --json`, `fonts … --force`, `formulas … --plain`
#: all answered "`pdfdrill <cmd>` does not know <flag>". `_pdf` validates
#: `args[1:]` on the principle that anything a handler did not strip was
#: understood by nobody, and these handlers read their flag with
#: `"--force" in args` and never removed it:
#:
#:     return cmd_glyphlines(_pdf(args), force="--force" in args)
#:
#: so it survived into the validator. Put the flag BEFORE the pdf and `_pdf`
#: read it as the filename instead — both orders failed, by two routes.
#: `commands.yaml` declared the flag and `skillsync` advertised it in the
#: help: three sources of truth, and the one the user met said no.
#:
#: SO THE CALLER NO LONGER HAS TO REMEMBER. `_pdf` strips the flags the
#: manifest declares for the command being run, and the validator still
#: refuses everything else — the same remedy as putting the band inside the
#: barrier contract rather than in each caller's memory. A handler that
#: wants a flag's VALUE still reads it from `args` exactly as before.
_DECLARED_FLAGS: "dict[str, frozenset] | None" = None
#: Set by `glyphlines --only lines`: resolve the PDF without the probes.
_SKIP_PROBES = False


def _declared_flags(cmd: str) -> frozenset:
    """Every flag `commands.yaml` declares for `cmd`. Empty when unknown,
    so a command absent from the manifest behaves exactly as before."""
    global _DECLARED_FLAGS
    if _DECLARED_FLAGS is None:
        table: "dict[str, set]" = {}
        try:
            from .planner import load_manifest
            raw = load_manifest() or {}
            entries = raw.get("commands") if isinstance(raw, dict) else raw
            for c in (entries or []):
                name = c.get("name")
                if not name:
                    continue
                flags = {f.get("flag") for f in (c.get("flags") or [])
                         if (f.get("flag") or "").startswith("--")}
                if flags:
                    table[name] = flags
        except Exception:
            # The manifest is not required to be readable for the CLI to run
            # — `doctor` must work on a broken install. Then nothing is
            # stripped and the behaviour is today's.
            table = {}
        _DECLARED_FLAGS = {k: frozenset(v) for k, v in table.items()}
    return _DECLARED_FLAGS.get(cmd, frozenset())


#: The command being dispatched, so `_pdf` can ask what it declares without
#: every handler having to pass it. Set by `main`; empty otherwise.
_CURRENT_CMD = ""


def _reject_unknown_flags(args: list[str], cmd: str = "") -> None:
    """Raise on a flag no handler recognised. One place, 169 commands.

    MEASURED 2026-11-03: nothing in pdfdrill rejected an unknown flag.
    `pdfdrill size f.pdf --nonsense-flag` exited 0 and printed the normal
    answer, because every handler strips the flags it knows and `_pdf` reads
    only `args[0]` — so a typo, or a flag that was never implemented, was
    silently discarded.

    That is not a usability wart. `pdfdrill inkreport --render-provenance`
    accepted the flag, ignored it, exited 0 and measured the model's OWN LaTeX
    instead of the competing provenance, across 929 documents and 85,688
    readings on four machines: a plausible number for the wrong question. A
    command that cannot say "I do not know that flag" cannot be trusted to have
    done what its command line says.

    A handler that deliberately accepts a RETIRED flag strips it before calling
    `_pdf` (`_do_tsv` with `--ocr`, `_do_ocr` with its old flags), so anything
    still present starting with `-` was understood by nobody. `-` and `--` pass:
    conventional separators, not flags.
    """
    bad = [a for a in args if a.startswith("-") and a not in ("-", "--")]
    if not bad:
        return
    where = f"`pdfdrill {cmd}`" if cmd else "this command"
    raise ValueError(
        f"{where} does not know {', '.join(bad)}.\n"
        f"  Nothing was run, on purpose: a flag accepted and ignored gives a "
        f"confident answer to a different question.\n"
        f"  `pdfdrill help` lists the flags each command takes.")


def _pdf(args: list[str], cmd: "str | None" = None) -> Path:
    # T-0159: strip what this command DECLARES, then refuse the rest. `cmd`
    # is explicit for tests; `main` records the command it is dispatching.
    _cmd = _CURRENT_CMD if cmd is None else cmd
    _known = _declared_flags(_cmd)
    if _known:
        args = [a for a in args if a not in _known]
    if not args:
        raise ValueError("No PDF file specified.")
    # Anything the handler did not strip and did not want is unknown.
    _reject_unknown_flags(args[1:], _cmd)
    arg = args[0]
    from . import sources
    # a file:// URI (from a browser / file manager) is a local file — decode it
    # to a plain path first, so the local-path handling below just works.
    _file = sources.file_uri_to_path(arg)
    if _file is not None:
        arg = _file
    # expand `~` / `~user` for local paths ($HOME shorthand) — so `~/x.pdf`
    # resolves exactly like `/home/me/x.pdf`. A no-op on URLs / bare arXiv ids.
    if not sources.is_url(arg):
        arg = str(Path(arg).expanduser())
        # A READING, HANDED IN DIRECTLY. 896 taught the resolver about a
        # FOLDER that holds a reading and no PDF; it never learned about the
        # reading FILE itself. So `pdfdrill md <path>/d09.lines.json` — which
        # is what drillui's `add` passes when you give it a pdf2mmd2 output —
        # fell through every branch below, became the "document", got a
        # `d09.lines.json.drill/` sidecar of its own, and `md` then reported
        # "d09.lines.json is a SCANNED PDF (no text layer)". That sentence is
        # wrong three times over: it is not a PDF, it is not scanned, and the
        # file is a READING — the one thing in the tree that already holds the
        # text. Measured on the owner's case: 514 pages, `title` and
        # `section_header` types on page 1, and `d09.pdf` sitting one directory
        # up the whole time.
        #
        # A reading is not a document, so the answer is to find the document it
        # is a reading OF and carry on with that: the projectors then pick the
        # reading up by name exactly as they do for a MathPix lines.json.
        _r = Path(arg)
        if _r.is_file() and _r.name.endswith(".lines.json"):
            # RESOLVE FIRST. `Path("d09.lines.json").parent` is `.` and its
            # `.parent` is `.` again — a relative argument collapses instead of
            # walking up, so the one-level-up candidate silently became the cwd
            # and the document one directory away was reported as missing. It
            # cost one acceptance run to see; the unit test had passed because
            # it built absolute paths in a tmpdir.
            _r = _r.resolve()
            _stem = _r.name[: -len(".lines.json")]
            # beside it; one level up (pdf2mmd2 writes `<run>/<name>/<name>.lines.json`
            # with the document at `<run>/<name>.pdf`); inside a doc folder; the library.
            _cands = [_r.parent / f"{_stem}.pdf",
                      _r.parent.parent / f"{_stem}.pdf",
                      _r.parent / _stem / f"{_stem}.pdf"]
            for _c in _cands:
                if _c.is_file():
                    return _probe_on_acquire(_c)
            try:
                from . import config as cfg
                _lib = sources.library_pdf_for(_stem, cfg.library_root())
            except Exception:                                      # noqa: BLE001
                _lib = None
            if _lib is not None:
                return _probe_on_acquire(_lib)
            raise FileNotFoundError(
                f"{_r.name} is a READING, not a document — it is the text, and "
                f"pdfdrill needs the PDF it was read from.\n"
                f"  Looked for {_stem}.pdf beside it, one directory up, in "
                f"{_stem}/, and in the library.\n"
                f"  Put the PDF next to the reading (or pass the PDF instead) "
                f"and every projection finds this lines.json by name.")

        # REOPEN by FOLDER: a self-contained doc folder (`<stem>/`) → the PDF
        # inside it, so `pdfdrill <cmd> <stem>/` works like the full path.
        folder_pdf = sources.pdf_in_folder(Path(arg))
        if folder_pdf is None and not Path(arg).exists():
            # a BARE name (arxiv-shaped OR not, e.g. `Zwiebeln`) → the library doc
            # folder `<library>/<name>/<name>.pdf`. This is how a non-arXiv doc is
            # reopened by name (the arxiv-id branch below only fires for id-shapes).
            try:
                from . import config as cfg
                # By folder, by STEM, or as a loose file at the root. The stem
                # is the one that matters: the layout names the folder
                # `1001850/` and the user types `1001850.pdf`, the file they can
                # actually see in it.
                folder_pdf = sources.library_pdf_for(arg, cfg.library_root())
            except Exception:                       # noqa: BLE001
                folder_pdf = None
        if folder_pdf is None and not Path(arg).exists():
            # 830 — THE PATH THE CALLER STILL REMEMBERS. The first build gives
            # a loose document its own folder, so `<dir>/x.pdf` becomes
            # `<dir>/x/x.pdf` and every command line, script and shell history
            # that names the old path stops resolving. The move is ours; the
            # cost of finding it again is ours too. Checked AFTER the library
            # lookup so a real library document still wins.
            _p = Path(arg)
            _moved = _p.parent / _p.stem / _p.name
            if _moved.is_file():
                folder_pdf = _moved
        if folder_pdf is not None:
            return _probe_on_acquire(folder_pdf)
        # 896 — A FOLDER THAT HOLDS A READING BUT NO PDF. `~/pdf2mmd2/out/<name>/`
        # is exactly that: `<name>.lines.json` and `<name>.lines/` with a file
        # per page, and no document. Without this the directory itself travels
        # on as the "PDF" and every later step reports the consequence —
        # pdfinfo cannot open it, the reading is never found — instead of the
        # one fact that explains it. Say what IS there, and where the PDF for
        # it normally lives.
        _d = Path(arg)
        if _d.is_dir():
            from . import pagelines
            _n = len(pagelines.page_files(_d / f"{_d.name}.lines"))
            if _n or (_d / f"{_d.name}.lines.json").is_file():
                _what = (f"{_n} page file(s) in {_d.name}.lines/" if _n
                         else f"{_d.name}.lines.json")
                raise FileNotFoundError(
                    f"{_d}: holds a reading ({_what}) but no PDF.\n"
                    f"  A document folder is <name>/<name>.pdf plus its "
                    f"reading; pdfdrill needs the PDF to measure geometry "
                    f"against.\n"
                    f"  Copy {_d.name}.pdf in beside the reading, or point at "
                    f"the folder that already has both.")
    # work directly on an https URL from a known host, OR a bare arXiv id — but
    # never shadow a real local file (checked first inside resolve_input).
    if (sources.is_url(arg) or sources.bare_arxiv_id(arg)) and not Path(arg).exists():
        # download once (cached) to a local PDF so every command runs on it. For
        # arXiv the stem is the id, recorded so abstract/latex take the FREE routes.
        info = sources.resolve_input(arg)
        p = info["path"]
        if not (p.exists() and p.stat().st_size > 0):
            raise FileNotFoundError(f"Download failed: {arg}")
        if info.get("vixra_id"):
            # Same shape as the arXiv branch below: the id and the kind, so
            # `status`/`route` can say where a document came from instead of
            # it arriving as an anonymous generic URL — which is how fourteen
            # viXra e-prints were in the library unlabelled (805).
            try:
                from .sidecar import Sidecar
                sc = Sidecar(p)
                sc.set_evidence("source_vixra_id", info["vixra_id"])
                sc.set_evidence("source_kind", "vixra")
                sc.save()
            except Exception:                   # noqa: BLE001
                pass
        if info.get("arxiv_id"):
            try:
                from .sidecar import Sidecar
                sc = Sidecar(p)
                sc.set_evidence("source_arxiv_id", info["arxiv_id"])
                sc.set_evidence("source_kind", info.get("source"))
                sc.save()
            except Exception:
                pass
        return _probe_on_acquire(p)
    p = Path(arg)
    if not p.exists():
        # a path pasted from a rendered page / chat widget may carry a trailing
        # NBSP/zero-width char, an NFD-decomposed accent, or percent-encoding —
        # resolve those battle-proven variants before giving up ("first not
        # found, then found" on a clean retype).
        fixed = sources.existing_local_path(arg)
        if fixed is not None:
            return _probe_on_acquire(fixed)
        # A MALFORMED arXiv ID must say so. `bare_arxiv_id` refuses it, which
        # stops the wrong paper being fetched, and without this the refusal
        # arrives as "Not found" — true, and silent about the one-character
        # typo that caused it.
        shape = sources.arxiv_id_shape_error(arg)
        if shape:
            raise FileNotFoundError(shape)
        # An EMPTY doc folder is what a download that failed leaves behind.
        # "Not found" about a name the user can see a directory for is the
        # least useful true answer available — name the folder instead.
        try:
            from . import config as cfg
            stale = cfg.library_root() / arg
            if stale.is_dir() and not any(stale.iterdir()):
                raise FileNotFoundError(
                    f"{arg}: the doc folder {stale} is EMPTY — a download that "
                    f"never finished. Re-add it by URL, or remove the folder "
                    f"and try the id again.")
        except FileNotFoundError:
            raise
        except Exception:                   # noqa: BLE001
            pass
        raise FileNotFoundError(_not_found_message(arg, p))
    return _probe_on_acquire(p)


def _drilled(args: list[str]) -> Path:
    """Resolve the target for a MODEL-ONLY command (translate/classify). These
    read only the persisted model, so accept a drilled doc whose source file was
    removed after drilling (e.g. a consumed .md): if `<arg>.drill` exists, use
    the literal path; otherwise fall back to the normal `_pdf` resolution
    (local file / known-host URL / bare arXiv id)."""
    if not args:
        raise ValueError("No file specified.")
    from . import sources
    a0 = args[0] if sources.is_url(args[0]) else str(Path(args[0]).expanduser())
    cand = Path(a0)
    if (cand.parent / (cand.name + ".drill")).exists():
        return cand
    return _pdf([a0, *args[1:]])


def _do_artifacts(args):
    """pdfdrill artifacts <pdf|md> [--all] — list the drill-folder files
    (md/json/html/svg/…) with paths, clickable in the drillui Outputs panel.
    --all includes the giant model JSON (hidden by default)."""
    from .commands import cmd_artifacts
    all_files = "--all" in args
    json_only = "--json" in args
    rest = [a for a in args if a not in ("--all", "--json")]
    return cmd_artifacts(_drilled(rest), all_files=all_files,
                         json_only=json_only)


def _do_preflight(args):
    """pdfdrill preflight [--ack <TOKEN>] [--set-token] — the first step. No arg:
    print the critical rules and where the SKILL is. `--ack <TOKEN>`: the OWNER's
    token unlocks build/extract commands for a non-interactive caller for 24 h.
    `--set-token`: the owner sets that token, typed at a terminal without echo.

    The token used to be a checksum printed at the end of the SKILL, so every
    agent that read the file could ack, and one did; it is the owner's now
    (owner, 2026-12-26). An agent uses PDFDRILL_NO_PREFLIGHT=1 and names it."""
    from . import preflight as pf
    if "--set-token" in args:
        if not pf.interactive():
            return ("✗ --set-token reads the token from a person at a terminal; "
                    "this caller is not one. Nothing changed.")
        import getpass
        t1 = getpass.getpass("owner preflight token (8+ characters, not shown): ")
        t2 = getpass.getpass("again: ")
        if t1 != t2:
            return "✗ the two entries differ. Nothing changed."
        if not pf.set_owner_token(t1):
            return "✗ token too short (8+ characters) or not writable. Nothing changed."
        return "✓ owner token set (its sha256 is stored, not the token)."
    # accept `--ack TOKEN` or `--ack=TOKEN`
    token = None
    for i, a in enumerate(args):
        if a == "--ack" and i + 1 < len(args):
            token = args[i + 1]
        elif a.startswith("--ack="):
            token = a.split("=", 1)[1]
    if token:
        if pf.attest(token):
            return ("✓ preflight attested — build/extract commands unlocked for "
                    "non-interactive callers for 24 h.")
        if not pf.owner_hash():
            return ("✗ preflight NOT attested: no owner token is set. The owner "
                    "sets one with `pdfdrill preflight --set-token` at a terminal. "
                    "Automation sets PDFDRILL_NO_PREFLIGHT=1 and names it.")
        return "✗ preflight NOT attested: that is not the owner's token."
    lines = [pf.rules_card(), ""]
    # a quick env sanity line (full check: `pdfdrill doctor`)
    import importlib.util as _u
    miss = [m for m in ("pdfminer", "pdfplumber", "pydantic")
            if _u.find_spec(m) is None]
    lines.append("env: " + ("all core Python deps present"
                            if not miss else f"MISSING core deps: {', '.join(miss)} "
                            f"— run `pdfdrill doctor` / `bash bootstrap.sh`"))
    # WHERE the SKILL is, not just that there is one (an auditing session,
    # finding H): pdfdrill prefers its bundled copy over the repo's.
    _sk = pf.skill_path()
    lines += [
        "",
        "TO PROCEED: read the SKILL —",
        f"  {_sk}" if _sk else "  (no SKILL.md found beside this install — "
                               "`pdfdrill skill --check`)",
        "",
        "A person typing at a terminal is not gated. Build/extract commands",
        "(model, mathpix, latex, tiddlers, …) from a script or an agent are",
        "BLOCKED unless PDFDRILL_NO_PREFLIGHT=1 is set (name it wherever you",
        "report the result) or the owner has acked with the owner's token.",
        "Read-only commands (size, pdfinfo, doctor, status) are open.",
    ]
    return "\n".join(lines)


def _do_config(args):
    """pdfdrill config [--init|--json|--download-dir [DIR]|--library-root DIR]
    — show/init/set the config file (downloads land in download_dir; each drilled
    doc gets a self-contained folder under library_root)."""
    from .commands import cmd_config

    def _val_after(flag):
        if flag in args:
            i = args.index(flag)
            if i + 1 < len(args) and not args[i + 1].startswith("-"):
                return args[i + 1]
        return None

    if "--init" in args:
        return cmd_config("init")
    if "--json" in args:
        return cmd_config("json")

    # APPLY EVERY setter given, not just the first. This used to be a chain of
    # `if … return`, so `config --download-dir X --library-root Y` set only
    # library_root, exited 0 and printed nothing about the flag it dropped —
    # silently doing less than asked, which is worse than refusing.
    out: list[str] = []
    for flag, setter, query in (
            ("--download-dir", "set-download-dir", "download-dir"),
            ("--library-root", "set-library-root", "library-dir")):
        if flag not in args:
            continue
        v = _val_after(flag)
        out.append(cmd_config(setter, v) if v else cmd_config(query))
    if out:
        return "\n".join(out)
    return cmd_config("show")


def _do_make(args):
    """pdfdrill make <pdf> --goal <capability> — PLAN the ordered commands to
    establish the goal (clobber-checked), then EXECUTE them, recording proofs and
    stopping at the first failure. A refused plan runs nothing."""
    goal = None
    rest = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--goal" and i + 1 < len(args):
            goal = args[i + 1]; i += 2; continue
        if a.startswith("--goal="):
            goal = a.split("=", 1)[1]; i += 1; continue
        rest.append(a); i += 1
    if not goal and len(rest) >= 2:
        goal = rest.pop()                       # `make <pdf> <goal>` form
    if not goal:
        return "usage: pdfdrill make <pdf> --goal <capability>   (e.g. SEMANTIC_BUILT)"
    _reject_unknown_flags(rest[1:])
    pdf = _pdf(rest[:1])
    from .sidecar import Sidecar
    from . import capability_planner as cp
    sc = Sidecar(pdf)
    held = frozenset(sc.facts)
    invalid = frozenset(f for f in held if not sc.capability_valid(f))

    def run(cmd):
        handler = HANDLERS.get(cmd)
        if handler is None:
            return False, f"no handler for '{cmd}'"
        try:
            out = handler([str(pdf)])
            first = (out or "").strip().splitlines()[0] if out else "ok"
            return True, first
        except Exception as e:                  # noqa: BLE001
            return False, f"{type(e).__name__}: {e}"

    result = cp.make(goal, run, held=held, invalid=invalid)
    if isinstance(result, cp.ClobberRefused):
        return str(result)
    plan = result.get("plan", [])
    if not plan:
        return f"{goal}: already satisfied — nothing to do."
    lines = [f"make {goal} → plan: {' → '.join(plan)}", ""]
    for cmd in plan:
        if cmd in result["executed"]:
            lines.append(f"  ✓ {cmd}: {result['results'].get(cmd, 'ok')}")
        elif cmd == result["failed"]:
            lines.append(f"  ✗ {cmd}: {result['results'].get(cmd, 'failed')}")
        else:
            lines.append(f"  · {cmd}: (skipped — prior step failed)")
    if result["failed"]:
        lines.append(f"\nStopped at `{result['failed']}`. Fix and re-run "
                     f"`pdfdrill make {pdf.name} --goal {goal}`.")
    else:
        lines.append(f"\nDone: {goal} established.")
    return "\n".join(lines)


def _do_relocate(args):
    """pdfdrill relocate [<pdf|dir> …] [--apply] [--library DIR] [--no-prefix] —
    bring a library to the canonical layout: scattered drills into
    `<library>/<stem>/`, then the host into the folder name. Dry-run by default."""
    from .commands import cmd_relocate

    apply = "--apply" in args
    no_prefix = "--no-prefix" in args
    library = None
    rest = []
    i = 0
    args = [a for a in args if a not in ("--apply", "--no-prefix")]
    while i < len(args):
        if args[i] == "--library" and i + 1 < len(args):
            library = args[i + 1]
            i += 2
            continue
        rest.append(args[i])
        i += 1
    # NO DEFAULT PATH. This used to fall back to the library root, and a
    # recursive scan of an already-migrated library offers up 8,460 PDFs that
    # are not documents — 7,353 of them artifacts inside other docs' folders,
    # every `report.pdf` among them "relocating" into a single
    # `<library>/report/` on top of the last; of the rest, 598 sit in
    # `lstgold/`, which is provenance-recorded and not to be moved at all.
    # Migration 1 runs where the user points it; with no paths, only
    # migration 2 (the host prefix), which works on doc folders by name.
    return cmd_relocate(rest, library=library, apply=apply, no_prefix=no_prefix)


def _do_acceptance(args):
    """T-0136: run the owner's own one-line commands (OWNER-TESTS.md).

    Named `acceptance`, not `selftest`: that verb already ships a diagnostic
    grid over a given PDF, and redefining it would break it.
    """
    from .acceptance import run
    return run(args)


def _do_doctor(args):
    """pdfdrill doctor — check system tools / Python deps / API keys."""
    from .commands import cmd_doctor
    return cmd_doctor()


def _do_size(args):
    from .commands import cmd_size
    return cmd_size(_pdf(args))


def _do_route(args):
    from .commands import cmd_route
    pdf_args = [a for a in args if a != "--run"]
    return cmd_route(_pdf(pdf_args), run="--run" in args)


def _do_corrections(args):
    """pdfdrill corrections [-o OUT] [--lib DIR]"""
    from .commands import cmd_corrections
    out, args = _opt(args, "-o")
    lib, args = _opt(args, "--lib")
    return cmd_corrections(out=out, lib=lib)


def _do_ls(args):
    """pdfdrill ls <dir> [--images] — shallow-scan a folder (pdfinfo → sidecar)."""
    from .commands import cmd_ls
    from pathlib import Path
    rest = [a for a in args if a != "--images"]
    directory = Path(rest[0]).expanduser() if rest else Path.cwd()
    return cmd_ls(directory, images="--images" in args)


def _do_abstract(args):
    """pdfdrill abstract <pdf> [--force]

    841 — `--force` re-evaluates an ABSTRACT_ABSENT at the SAME search scope.
    Without it the scope guard holds the old verdict, which is right for data
    and wrong after the extractor learns a new abstract shape.
    """
    from .commands import cmd_abstract
    pdf_args = [a for a in args if a != "--force"]
    return cmd_abstract(_pdf(pdf_args), force="--force" in args)


def _do_toc(args):
    from .commands import cmd_toc
    return cmd_toc(_pdf(args))


def _do_fonts(args):
    from .commands import cmd_fonts
    return cmd_fonts(_pdf(args), force="--force" in args)


def _do_glyphlines(args):
    """`glyphlines` — a TYPED lines.json read with pdf2mmd's glyph model."""
    from .commands import cmd_glyphlines
    only, args = _opt(args, "--only")
    if only not in (None, "lines"):
        raise ValueError(f"`pdfdrill glyphlines --only {only}`: the only "
                         "choice is `lines` (lines.json alone, without the "
                         ".glyphs.md and .glyphs.tex projections).")
    global _SKIP_PROBES
    _SKIP_PROBES = only == "lines"
    return cmd_glyphlines(_pdf(args), force="--force" in args,
                          only_lines=only == "lines")


def _do_mergesource(args):
    """`mergesource` — the author's LaTeX merged into the PDF reading (T-0214)."""
    from .commands import cmd_mergesource
    source, args = _opt(args, "--source")
    page, args = _opt(args, "--page")
    if not source:
        raise ValueError("`pdfdrill mergesource <pdf> --source <folder>`: name the folder with the author's source.")
    return cmd_mergesource(_pdf(args), source, int(page) if page else None)


def _do_glyphscan(args):
    """`glyphscan` — a SCAN's words from its pixels, with the document's own
    dictionary (T-0157/B8). Free: no key, no GPU."""
    from .commands import cmd_glyphscan
    pages, args = _opt(args, "--pages")
    if "--self-taught" in args and "--hybrid" in args:
        raise ValueError("`pdfdrill glyphscan`: --self-taught and --hybrid are "
                         "exclusive. --self-taught uses only a dictionary the "
                         "document taught itself; --hybrid also lets a "
                         "teacher reading on disk teach.")
    return cmd_glyphscan(_pdf(args), force="--force" in args,
                         no_dict="--no-dict" in args, math="--math" in args,
                         pages=pages or "",
                         self_taught="--self-taught" in args,
                         hybrid="--hybrid" in args, overlay="--overlay" in args)


def _do_profile(args):
    """`profile` — what is on each page, and on what evidence (781o)."""
    from .commands import cmd_profile
    return cmd_profile(_pdf(args), json_only="--json" in args)


def _do_members(args):
    """`members` — the independent works a volume holds (898, `unzip -l`)."""
    from .commands import cmd_members
    return cmd_members(_pdf(args), json_only="--json" in args,
                       force="--force" in args)


def _do_memberprofile(args):
    """`memberprofile` — each member's page properties, joined, not re-read (899)."""
    from .commands import cmd_memberprofile
    top, args = _opt(args, "--columns")
    return cmd_memberprofile(_pdf(args), json_only="--json" in args,
                             force="--force" in args,
                             top=int(top) if top else 6)


def _do_unpack(args):
    """`unpack` — hand members of a volume on as their own documents (898)."""
    from .commands import cmd_unpack
    mt, args = _opt(args, "--match")
    od, args = _opt(args, "--out")
    px, args = _opt(args, "--prefix")
    return cmd_unpack(_pdf(args), match=mt, out_dir=od, prefix=px,
                      dry_run="--dry-run" in args)


def _do_speak(args):
    """`speak` — render math to speech via la2speech and store it as `spoken`."""
    from .commands import cmd_speak
    lim, args = _opt(args, "--limit")
    dom, args = _opt(args, "--domain")
    return cmd_speak(_pdf(args), limit=int(lim) if lim else None,
                     force="--force" in args, domain=(dom or "clearspeak"))


def _do_spoken(args):
    """`spoken` — prose with math replaced by its spoken form (the LLM input)."""
    from .commands import cmd_spoken
    out, args = _opt(args, "--out")
    fb, args = _opt(args, "--fallback")
    fn, args = _opt(args, "--footnotes")
    ct, args = _opt(args, "--cites")
    pick, args = _opt(args, "--n")
    if pick is None:
        pick, args = _opt(args, "--id")
    return cmd_spoken(_pdf(args), out=out, as_json="--json" in args,
                      fallback=(fb or "latex"),
                      to_stdout="--print" in args,
                      footnotes=(fn or "hint"), cites=(ct or "number"),
                      pick=pick)


def _do_expandmath(args):
    """`expandmath` — persist fully macro-expanded LaTeX into the docmodel."""
    from .commands import cmd_expandmath
    return cmd_expandmath(_pdf(args), force="--force" in args)


def _do_sre(args):
    """`sre` — latex2mml-ready spoken-math projection (macro-free latex_sre)."""
    from .commands import cmd_sre
    out, args = _opt(args, "--out")
    return cmd_sre(_pdf(args), out=out, plain="--plain" in args,
                   safe_only="--safe-only" in args)


def _do_formulas(args):
    """`formulas` — math projection (latex + latex_original + placeholders) for
    an external de-macro / SRE pipeline."""
    from .commands import cmd_formulas
    out, args = _opt(args, "--out")          # _opt returns (value, remaining)
    return cmd_formulas(_pdf(args), out=out, plain="--plain" in args)


def _do_docs(args):
    """`docs` — one line per document in a session (title + bibkey)."""
    from .commands import cmd_docs
    return cmd_docs(_pdf(args), titles_only="--titles" in args)


def _do_status(args):
    """pdfdrill status <pdf> [--html]  — `--html` (652) writes the report as
    `<bibkey>.status.html` beside the document instead of printing it."""
    from .commands import cmd_status
    html = "--html" in args
    rest = [a for a in args if a != "--html"]
    return cmd_status(_pdf(rest), html=html)


def _do_corpusstatus(args):
    """pdfdrill corpusstatus [--library DIR] [--only-published]  — 653: one
    row per document across the whole library, written as `index.html` at
    the library root. Read-only; never builds a model."""
    from .commands import cmd_corpusstatus
    only_published = "--only-published" in args
    args = [a for a in args if a != "--only-published"]
    library, _rest = _opt(args, "--library")
    return cmd_corpusstatus(library=library, only_published=only_published)


def _do_pdfinfo(args):
    from .commands import cmd_pdfinfo
    return cmd_pdfinfo(_pdf(args))


def _do_bibtex(args):
    from .commands import cmd_bibtex
    return cmd_bibtex(_pdf(args), force="--force" in args)


def _do_urls(args):
    from .commands import cmd_urls
    return cmd_urls(_pdf(args))


def _do_links(args):
    from .commands import cmd_links
    return cmd_links(_pdf(args))


def _do_dests(args):
    from .commands import cmd_dests
    return cmd_dests(_pdf(args))


def _do_fonts_layer(args):
    from .commands import cmd_fonts_layer
    return cmd_fonts_layer(_pdf(args), force="--force" in args)


def _do_images(args):
    from .commands import cmd_images
    return cmd_images(_pdf(args))


def _do_tsv(args):
    from .commands import cmd_tsv
    # `--ocr` is accepted and IGNORED rather than rejected: it used to force the
    # tesseract route, and a chat session that still passes it should get the
    # text layer plus the reason, not an argument error.
    pdf_args = [a for a in args if a != "--ocr"]
    note = ("\nNote: `--ocr` no longer does anything — pdfdrill runs no OCR "
            "engine. `pdfdrill route <pdf>` names the lane that reads a scan."
            if "--ocr" in args else "")
    return cmd_tsv(_pdf(pdf_args)) + note


def _do_render(args):
    from .commands import cmd_render
    pdf_args: list[str] = []
    force = False
    for a in args:
        if a == "--force":
            force = True
        else:
            pdf_args.append(a)
    return cmd_render(_pdf(pdf_args), force=force)


def _do_gemmaocr(args):
    """pdfdrill gemmaocr <pdf> [--force] [--rebuild] [--strips N]
    [--pages N-M] [--nup auto|1|CxB] [--nup-order column|row] [--no-layout]
    [--allow-download] [--geometry-only]"""
    from .commands import cmd_gemmaocr
    strips, args = _opt(args, "--strips")
    pages, args = _opt(args, "--pages")
    nup, args = _opt(args, "--nup")
    order, args = _opt(args, "--nup-order")
    flags = {"--force", "--no-layout", "--allow-download", "--rebuild",
             "--geometry-only"}
    rest = [a for a in args if a not in flags]
    return cmd_gemmaocr(_pdf(rest), force="--force" in args,
                        strips=int(strips) if strips else 6,
                        pages=pages or "", nup=nup or "auto",
                        nup_order=order or "column",
                        no_layout="--no-layout" in args,
                        allow_download="--allow-download" in args,
                        rebuild="--rebuild" in args,
                        geometry_only="--geometry-only" in args)


def _do_yololayout(args):
    """pdfdrill yololayout <pdf> [--force] [--pages N-M] [--allow-download]"""
    from .commands import cmd_yololayout
    pages, args = _opt(args, "--pages")
    flags = {"--force", "--allow-download"}
    rest = [a for a in args if a not in flags]
    return cmd_yololayout(_pdf(rest), force="--force" in args,
                          pages=pages or "",
                          allow_download="--allow-download" in args)


def _do_linescmp(args):
    """pdfdrill linescmp <pdf> [--reference other.lines.json]"""
    from .commands import cmd_linescmp
    ref, args = _opt(args, "--reference")
    return cmd_linescmp(_pdf(args), reference=ref or "")


def _do_mdcheck(args):
    """pdfdrill mdcheck <pdf> — the free structure gate on the md projection."""
    from .commands import cmd_mdcheck
    return cmd_mdcheck(_pdf(args))


def _do_spend(args):
    """pdfdrill spend <pdf>"""
    from .commands import cmd_spend
    return cmd_spend(_pdf(args))


def _do_mathpix(args):
    """pdfdrill mathpix <pdf>  (runs when asked; --force retired — delete the
    downloaded outputs to re-OCR; a stray --force is accepted and ignored)"""
    from .commands import cmd_mathpix
    pdf_args = [a for a in args if a != "--force"]
    return cmd_mathpix(_pdf(pdf_args))


def _do_embedimages(args):
    """pdfdrill embedimages <pdf> [--force]"""
    from .commands import cmd_embedimages
    pdf_args = [a for a in args if a != "--force"]
    return cmd_embedimages(_pdf(pdf_args), force="--force" in args)


def _do_vision(args):
    """pdfdrill vision <pdf> [--limit N] [--force]"""
    from .commands import cmd_vision
    pdf_args: list[str] = []
    limit = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_vision(_pdf(pdf_args), limit=limit, force=force)


def _do_llm(args):
    """pdfdrill llm <pdf> [--show | --runtime]"""
    from .commands import cmd_llm
    from .llm_delegate import detect_runtime
    if "--runtime" in args:
        return f"llm-delegation runtime: {detect_runtime().value}"
    action = "show" if "--show" in args else "status"
    pdf_args = [a for a in args if a not in ("--show", "--status")]
    return cmd_llm(_pdf(pdf_args), action=action)


def _do_entities(args):
    """pdfdrill entities <pdf>"""
    from .commands import cmd_entities
    pdf_args = [a for a in args if a != "--force"]
    return cmd_entities(_pdf(pdf_args), force="--force" in args)


def _do_segment(args):
    """pdfdrill segment <pdf> [--force]"""
    from .commands import cmd_segment
    pdf_args = [a for a in args if a != "--force"]
    return cmd_segment(_pdf(pdf_args), force="--force" in args)


def _do_elements(args):
    """pdfdrill elements <pdf> [--model M.npz] [--bibkey KEY] [--source S]
    [--lang deu+eng] [--ppi 300] [--force]"""
    from .commands import cmd_elements
    model, args = _opt(args, "--model")
    bibkey, args = _opt(args, "--bibkey")
    source, args = _opt(args, "--source")
    lang, args = _opt(args, "--lang")
    ppi, args = _opt(args, "--ppi")
    pdf_args = [a for a in args if a != "--force"]
    return cmd_elements(_pdf(pdf_args), force="--force" in args, model=model,
                        bibkey=bibkey, source=source,
                        ppi=int(ppi) if ppi else 300, lang=lang or "deu+eng")


def _do_semantic(args):
    """pdfdrill semantic <pdf> [--store graph.json] [--force]"""
    from .commands import cmd_semantic
    store, args = _opt(args, "--store")
    pdf_args = [a for a in args if a != "--force"]
    return cmd_semantic(_pdf(pdf_args), store=store, force="--force" in args)


def _do_ordered(args):
    """pdfdrill ordered <pdf> [--threshold 0.5]"""
    from .commands import cmd_ordered
    thr, args = _opt(args, "--threshold")
    return cmd_ordered(_pdf(args), threshold=float(thr) if thr else 0.5)


def _do_autosegment(args):
    """pdfdrill autosegment <pdf> [--threshold 0.5]"""
    from .commands import cmd_autosegment
    thr, args = _opt(args, "--threshold")
    return cmd_autosegment(_pdf(args), threshold=float(thr) if thr else 0.5)


def _do_fontid(args):
    """pdfdrill fontid <pdf> [--pages N|N-M] [--limit 12] [--ppi 200]"""
    from .commands import cmd_fontid
    pages, args = _opt(args, "--pages")
    limit, args = _opt(args, "--limit")
    ppi, args = _opt(args, "--ppi")
    return cmd_fontid(_pdf(args), pages=pages, limit=int(limit) if limit else 12,
                      ppi=int(ppi) if ppi else 200)


def _do_spellqc(args):
    """pdfdrill spellqc <pdf> [--lang de|en]"""
    from .commands import cmd_spellqc
    lang, args = _opt(args, "--lang")
    return cmd_spellqc(_pdf(args), lang=lang)


def _do_qr(args):
    """pdfdrill qr <pdf> [--pages N|N-M] [--dpi 300] [--formats QRCode,DataMatrix]"""
    from .commands import cmd_qr
    dpi, args = _opt(args, "--dpi")
    pages, args = _opt(args, "--pages")
    formats, args = _opt(args, "--formats")
    return cmd_qr(_pdf(args), dpi=int(dpi) if dpi else 300, pages=pages, formats=formats)


def _do_selftest(args):
    """pdfdrill selftest <pdf|dir> [--full]"""
    from .commands import cmd_selftest
    full = "--full" in args
    rest = [a for a in args if a != "--full"]
    from pathlib import Path
    return cmd_selftest(Path(rest[0]) if rest else Path("."), full=full)


def _do_rasterize(args):
    """pdfdrill rasterize <pdf> [--pages N|N-M|all] [--dpi 400] [--fmt png|jpeg] [--force]"""
    from .commands import cmd_rasterize
    pages, args = _opt(args, "--pages")
    dpi, args = _opt(args, "--dpi")
    fmt, args = _opt(args, "--fmt")
    pdf_args = [a for a in args if a != "--force"]
    return cmd_rasterize(_pdf(pdf_args), pages=pages, dpi=int(dpi) if dpi else 400,
                         fmt=fmt or "png", force="--force" in args)


def _do_inspect(args):
    """pdfdrill inspect <pdf> [--pages N|N-M|all] [--dpi 120] [--no-images]
    [--force] [--image-base URL]"""
    from .commands import cmd_inspect
    pages, args = _opt(args, "--pages")
    dpi, args = _opt(args, "--dpi")
    image_base, args = _opt(args, "--image-base")
    flags = ("--no-images", "--force")
    pdf_args = [a for a in args if a not in flags]
    return cmd_inspect(_pdf(pdf_args), pages=pages, dpi=int(dpi) if dpi else 120,
                       images="--no-images" not in args, force="--force" in args,
                       image_base=image_base)


def _do_attachments(args):
    """pdfdrill attachments <pdf> [--extract]"""
    from .commands import cmd_attachments
    pdf_args = [a for a in args if a != "--extract"]
    return cmd_attachments(_pdf(pdf_args), extract="--extract" in args)


def _do_formfields(args):
    """pdfdrill formfields <pdf>"""
    from .commands import cmd_formfields
    return cmd_formfields(_pdf(args))


def _do_extractimages(args):
    """pdfdrill extractimages <pdf> [--pages N|N-M] [--all-formats] [--force]"""
    from .commands import cmd_extractimages
    pages, args = _opt(args, "--pages")
    pdf_args = [a for a in args if a not in ("--force", "--all-formats")]
    return cmd_extractimages(_pdf(pdf_args), pages=pages,
                             original_format="--all-formats" in args,
                             force="--force" in args)


def _do_eqblobs(args):
    """pdfdrill eqblobs <pdf> [--pages N|N-M] [--dpi N] [--fuse]"""
    from .commands import cmd_eqblobs
    pages, args = _opt(args, "--pages")
    dpi, args = _opt(args, "--dpi")
    fuse = "--fuse" in args
    args = [a for a in args if a != "--fuse"]
    return cmd_eqblobs(_pdf(args), pages=pages, dpi=int(dpi or 300), fuse=fuse)


def _do_tables(args):
    """pdfdrill tables <pdf> [--pages N|N-M]"""
    from .commands import cmd_tables
    pages, args = _opt(args, "--pages")
    return cmd_tables(_pdf(args), pages=pages)


def _do_pageside(args):
    """pdfdrill pageside <pdf>"""
    from .commands import cmd_pageside
    return cmd_pageside(_pdf(args))


def _do_continuity(args):
    """pdfdrill continuity <pdf> [--lang deu+eng] [--ppi 250] [--force]"""
    from .commands import cmd_continuity
    lang, args = _opt(args, "--lang")
    ppi, args = _opt(args, "--ppi")
    pdf_args = [a for a in args if a != "--force"]
    return cmd_continuity(_pdf(pdf_args), force="--force" in args,
                          ppi=int(ppi) if ppi else 250, lang=lang or "deu+eng")


def _do_ocr(args):
    """pdfdrill ocr <pdf> — RETIRED. Names the lane that reads this document.

    The verb is kept, and kept answering, because three CLI sessions and three
    chat sessions know the name: a session that types it should be told which
    lane reads this document, not `Unknown command`. Its old flags
    (`--lang/--ppi/--min-conf/--no-typing/--force`) are swallowed.
    """
    from .commands import cmd_ocr
    skip_value = {"--lang", "--ppi", "--min-conf"}
    pdf_args: list[str] = []
    i = 0
    while i < len(args):
        if args[i] in skip_value and i + 1 < len(args):
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_ocr(_pdf(pdf_args))


def _opt(args, name):
    """Pop `--name VALUE`; return (value_or_None, remaining_args)."""
    out, val, i = [], None, 0
    while i < len(args):
        if args[i] == name and i + 1 < len(args):
            val = args[i + 1]; i += 2
        else:
            out.append(args[i]); i += 1
    return val, out


def _do_model(args):
    """pdfdrill model <pdf> [--bibkey KEY] [--force] [--ledger]
    [--force-discard-translation] [--force-discard-enrichments] [--no-source]
    [--reader glyphs|mathpix|merged]

    431 — BOTH overrides are wired here. `force_discard_translation` was a
    parameter of cmd_model that no CLI path could set, so the refusal it
    guards had no documented way past it — the same shape as 400's
    `--no-legend`. A flag that exists only in a signature is not an override,
    it is a dead end.
    """
    from .commands import cmd_model, model_ledger
    bibkey, args = _opt(args, "--bibkey")
    # 836 — phase 4: two readers, one command.
    reader, args = _opt(args, "--reader")
    flags = ("--force", "--force-discard-translation",
             "--force-discard-enrichments", "--ledger", "--no-source",
             "--mathpix")
    pdf_args = [a for a in args if a not in flags]
    # 634 fix round 1 — `--ledger` is READ-ONLY and is routed BEFORE
    # `cmd_model`, so the `@_writes` document lock is never taken (a read must
    # not lock out a build) and no code path exists from here to a rebuild.
    # The first version reached the ledger THROUGH cmd_model and an accidental
    # run on a model-less PDF bought an 8-page MathPix extraction.
    if "--ledger" in args:
        return model_ledger(_pdf(pdf_args))
    return cmd_model(
        _pdf(pdf_args), force="--force" in args, bibkey=bibkey,
        force_discard_translation="--force-discard-translation" in args,
        force_discard_enrichments="--force-discard-enrichments" in args,
        no_source="--no-source" in args, reader=reader,
        mathpix="--mathpix" in args)


def _do_provenance(args):
    """pdfdrill provenance <pdf> [--verify]

    860 — recover the document's origin from the DOCUMENT. `--verify` confirms
    the recovered id against the arXiv API (free, keyless, but network).
    """
    from .commands import cmd_provenance
    pdf_args = [a for a in args if a != "--verify"]
    return cmd_provenance(_pdf(pdf_args), verify="--verify" in args)


def _do_compare(args):
    """pdfdrill compare <pdf> [--force] [--embed]"""
    from .commands import cmd_compare
    pdf_args = [a for a in args if a not in ("--force", "--embed")]
    return cmd_compare(_pdf(pdf_args), force="--force" in args, embed="--embed" in args)


def _do_zbmath(args):
    """pdfdrill zbmath <vol> [--pages TIF..] [--out DIR] [--data DIR] [--map DIR]
    A zbMATH Open OCR volume (GDZ TIFFs + MathPix /v3/text JSONs, paired by eqlists' map) as a pdfdrill
    document: <stem>.pdf + <stem>.lines.json + the model; then inspect/status/report/drill UI as usual."""
    from .commands import cmd_zbmath
    pages, args = _opt(args, "--pages")
    out, args = _opt(args, "--out")
    data, args = _opt(args, "--data")
    mapd, args = _opt(args, "--map")
    pos = [a for a in args if not a.startswith("-")]
    if not pos:
        return Report("Usage: pdfdrill zbmath <vol> [--pages TIF..] [--out DIR] [--data DIR] [--map DIR]", 2)
    try:
        return cmd_zbmath(pos[0], pages=pages, out=out, data=data, map_dir=mapd)
    except ValueError as e:                      # SnipReadFailed: what is missing, and exit 1
        return Report(f"zbmath: {e}", 1)


def _do_zbscore(args):
    """pdfdrill zbscore <tiff> <mathpix.json> <reading> [--page N] [--lines] [--hyphens printed|joined]
    A reading (lines.json or text, from any reader) of a GDZ scan page against MathPix's lines in the TIFF's
    pixel frame: word accuracy and CER per page, per MathPix line where the reading has boxes; maths apart. TSV."""
    from .commands import cmd_zbscore
    hyphens, args = _opt(args, "--hyphens")
    page, args = _opt(args, "--page")
    lines = "--lines" in args
    pos = [a for a in args if a != "--lines"]
    if len(pos) != 3:
        return "usage: pdfdrill zbscore <tiff> <mathpix.json> <reading> [--lines] [--hyphens printed|joined]"
    return cmd_zbscore(pos[0], pos[1], pos[2], lines=lines, hyphens=hyphens or "printed",
                       page=int(page) if page else None)


def _do_zbbeside(args):
    """pdfdrill zbbeside <zbmath folder> <reading dir> [--out DIR] [--name NAME] [--pages N-M]
    A second reading of a zbMATH volume (one <tif number>.json per page, any frame) beside MathPix's: its boxes
    fitted into the TIFF frame (scale from text pairs, offset and vertical scale from the ink), one lines.json,
    and side-by-side pages of 20 with an index."""
    from .zbbeside import cmd_zbbeside
    out, args = _opt(args, "--out")
    name, args = _opt(args, "--name")
    pages, args = _opt(args, "--pages")
    if len(args) != 2:
        return "usage: pdfdrill zbbeside <zbmath folder> <reading dir> [--out DIR] [--name NAME] [--pages N-M]"
    return cmd_zbbeside(args[0], args[1], out=out, name=name, pages=pages)


def _do_snip(args):
    """pdfdrill snip <pdf> [--limit N] [--force] [--gemma|--provider mathpix|gemma]
    pdfdrill snip <pdf> --image <path|url>            (OCR any special image)
    pdfdrill snip <pdf> --page N --rect x0,y0,x1,y1   (deliver+OCR a region crop)

    --gemma routes the OCR through the Gemma-4 vision model (Novita.ai) instead of
    MathPix — the cheap image→LaTeX table route (needs NOVITA_API_KEY).

    pdfdrill snip --read J1 [--tif T1] [--read J2 [--tif T2] ...] [--out <lines.json>]
        offline: saved /v3/text responses (with line_data), a document's pages in order → ONE lines.json in
        the PDF route's MathPix shape (T-0188); --tif puts each page's boxes into that scan's pixel frame
        (fitted, checked by ink)
    --preset zbmath sends the zbMATH Open dataset's exact request (T-0184)."""
    from .commands import cmd_snip, cmd_snip_read
    if "--for" in args:
        return Report("snip --for is retired (T-0188): `snip --read J1 [--tif T1] --read J2 [--tif T2] ...` writes "
                      "the PDF route's MathPix lines.json, which gd3-learn and every other reader take as it is", 2)
    if "--read" in args:
        out, args = _opt(args, "--out")
        reads, tifs = [], []
        i = 0
        while i < len(args):                      # --read/--tif repeat: one page each, in the document's order
            if args[i] in ("--read", "--tif") and i + 1 < len(args):
                (reads if args[i] == "--read" else tifs).append(args[i + 1]); i += 2
            else:
                i += 1
        try:
            return cmd_snip_read(reads, out=out, tifs=tifs)
        except ValueError as e:                  # SnipReadFailed: what could not be read, and exit 1
            return Report(f"snip --read: {e}", 1)
    preset, args = _opt(args, "--preset")
    image, args = _opt(args, "--image")
    page, args = _opt(args, "--page")
    rect_s, args = _opt(args, "--rect")
    ppi, args = _opt(args, "--ppi")
    limit, args = _opt(args, "--limit")
    provider, args = _opt(args, "--provider")
    if "--gemma" in args:
        provider = "gemma"
    rect = tuple(float(x) for x in rect_s.split(",")) if rect_s else None
    pdf_args = [a for a in args if a not in ("--force", "--gemma")]
    return cmd_snip(_pdf(pdf_args), limit=int(limit) if limit else None,
                    force="--force" in args, image=image,
                    page=int(page) if page else None, rect=rect,
                    ppi=int(ppi) if ppi else 200,
                    provider=provider,      # None → vision_router decides
                    preset=preset)


def _do_nlp(args):
    """pdfdrill nlp <pdf> [--limit N] [--pages N] [--types T,T] [--force]"""
    from .commands import cmd_nlp
    pdf_args: list[str] = []
    limit = pages = None
    types = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        elif args[i] == "--pages" and i + 1 < len(args):
            pages = int(args[i + 1]); i += 2
        elif args[i] == "--types" and i + 1 < len(args):
            types = [t.strip() for t in args[i + 1].split(",") if t.strip()]; i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_nlp(_pdf(pdf_args), limit=limit, pages=pages, types=types, force=force)


def _do_geometry(args):
    """pdfdrill geometry <pdf> [--force] [--layout] [--allow-download]"""
    from .commands import cmd_geometry
    flags = {"--force", "--layout", "--allow-download"}
    pdf_args = [a for a in args if a not in flags]
    return cmd_geometry(_pdf(pdf_args), force="--force" in args,
                        layout="--layout" in args,
                        allow_download="--allow-download" in args)


def _do_translate(args):
    """pdfdrill translate <pdf> [--to LANG] [--from LANG] [--limit N] [--force]"""
    from .commands import cmd_translate
    to, args = _opt(args, "--to")
    src, args = _opt(args, "--from")
    limit, args = _opt(args, "--limit")
    pdf_args = [a for a in args if a != "--force"]
    return cmd_translate(_drilled(pdf_args), target_lang=(to or "EN-US"),
                         source_lang=src, limit=int(limit) if limit else None,
                         force="--force" in args)


def _do_tiddlers(args):
    """pdfdrill tiddlers <pdf> [--bibkey KEY] [--force] [--embed]
    [--embed-svg=false] [--update OLD.tiddlers.json]"""
    from .commands import cmd_tiddlers
    bibkey, args = _opt(args, "--bibkey")
    update, args = _opt(args, "--update")
    # diagram SVGs: inline in the svg_tiddler field (default) or external files
    # referenced by _canonical_uri (--embed-svg=false / --no-embed-svg).
    embed_svg = not any(a in ("--embed-svg=false", "--no-embed-svg") for a in args)
    flags = ("--force", "--embed", "--embed-svg=false", "--embed-svg=true", "--no-embed-svg")
    pdf_args = [a for a in args if a not in flags]
    return cmd_tiddlers(_pdf(pdf_args), force="--force" in args,
                        embed="--embed" in args, bibkey=bibkey, embed_svg=embed_svg,
                        update=update)


def _do_lists(args):
    """pdfdrill lists <pdf> [--force]"""
    from .commands import cmd_lists
    pdf_args = [a for a in args if a != "--force"]
    return cmd_lists(_pdf(pdf_args), force="--force" in args)


def _do_algorithms(args):
    """pdfdrill algorithms <pdf> [--force]"""
    from .commands import cmd_algorithms
    pdf_args = [a for a in args if a != "--force"]
    return cmd_algorithms(_pdf(pdf_args), force="--force" in args)


def _do_annotate(args):
    """pdfdrill annotate <pdf> [--force]"""
    from .commands import cmd_annotate
    pdf_args = [a for a in args if a != "--force"]
    return cmd_annotate(_pdf(pdf_args), force="--force" in args)


def _do_score(args):
    """pdfdrill score <pdf> [--force]"""
    from .commands import cmd_score
    pdf_args = [a for a in args if a != "--force"]
    return cmd_score(_pdf(pdf_args), force="--force" in args)


def _do_escalate(args):
    """pdfdrill escalate <pdf> [--limit N]"""
    from .commands import cmd_escalate
    pdf_args: list[str] = []
    limit = None
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_escalate(_pdf(pdf_args), limit=limit)


def _do_relearn(args):
    """pdfdrill relearn <pdf>"""
    from .commands import cmd_relearn
    return cmd_relearn(_pdf(args))


def _do_adopttranslation(args):
    """pdfdrill adopttranslation <pdf> --from MODEL [--dry-run]"""
    from .commands import cmd_adopttranslation
    source, args = _opt(args, "--from")
    pdf_args = [a for a in args if a != "--dry-run"]
    return cmd_adopttranslation(_pdf(pdf_args), source=source,
                                dry_run="--dry-run" in args)


def _do_readme(args):
    """pdfdrill readme <pdf> [--json]"""
    from .commands import cmd_readme
    pdf_args = [x for x in args if x != "--json"]
    return cmd_readme(_pdf(pdf_args), as_json="--json" in args)


def _do_eqnums(args):
    """pdfdrill eqnums <pdf> [--force]"""
    from .commands import cmd_eqnums
    pdf_args = [a for a in args if a != "--force"]
    return cmd_eqnums(_pdf(pdf_args), force="--force" in args)


def _do_bibliography(args):
    """pdfdrill bibliography <pdf> [--force]"""
    from .commands import cmd_bibliography
    pdf_args = [a for a in args if a != "--force"]
    return cmd_bibliography(_pdf(pdf_args), force="--force" in args)


def _do_bibsource(args):
    """pdfdrill bibsource <pdf> [--bbl f.bbl] [--bib f.bib] [--force]"""
    from .commands import cmd_bibsource
    pdf_args: list[str] = []
    bib = bbl = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--bib" and i + 1 < len(args):
            bib = args[i + 1]; i += 2
        elif args[i] == "--bbl" and i + 1 < len(args):
            bbl = args[i + 1]; i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_bibsource(_pdf(pdf_args), bib_path=bib, bbl_path=bbl, force=force)


def _do_standalone(args):
    """pdfdrill standalone <pdf> [--id ID]"""
    from .commands import cmd_standalone
    only_id, args = _opt(args, "--id")
    return cmd_standalone(_pdf(args), only_id=only_id)


def _do_cdncrops(args):
    """pdfdrill cdncrops <pdf>"""
    from .commands import cmd_cdncrops
    return cmd_cdncrops(_pdf(args))


def _do_crossref(args):
    """pdfdrill crossref [<pdf>] [--store F] [--query LATEX] [--map A,B] [--k N]"""
    from .commands import cmd_crossref
    store, args = _opt(args, "--store")
    query, args = _opt(args, "--query")
    map_pair, args = _opt(args, "--map")
    kk, args = _opt(args, "--k")
    pdf_args = [a for a in args if not a.startswith("--")]
    pdf = _pdf(pdf_args) if pdf_args else None
    return cmd_crossref(pdf, store=store, query=query, map_pair=map_pair,
                        k=int(kk) if kk else 10)


def _do_refine(args):
    """pdfdrill refine <pdf> [--max-conf F] [--limit N] [--stages a,b] [--model M] [--request F]"""
    from .commands import cmd_refine
    mx, args = _opt(args, "--max-conf")
    lim, args = _opt(args, "--limit")
    stages, args = _opt(args, "--stages")
    mdl, args = _opt(args, "--model")
    dpi, args = _opt(args, "--dpi")
    author, args = _opt(args, "--author")
    req, args = _opt(args, "--request")
    return cmd_refine(_pdf(args),
                      max_conf=float(mx) if mx is not None else 0.5,
                      limit=int(lim) if lim is not None else None,
                      stages=stages, model=mdl, author=author,
                      request=req,
                      dpi=int(dpi) if dpi is not None else None)


def _do_handover(args):
    """pdfdrill handover <dir> [--ready-only] [--json]"""
    from .commands import cmd_handover
    from pathlib import Path as _P
    rest = [a for a in args if not a.startswith("--")]
    if not rest:
        return "usage: pdfdrill handover <dir> [--ready-only] [--json]"
    return cmd_handover(_P(rest[0]), ready_only="--ready-only" in args,
                        as_json="--json" in args)


def _do_inkconvert(args):
    """pdfdrill inkconvert <pdf> [--force]"""
    from .commands import cmd_inkconvert
    return cmd_inkconvert(_pdf([a for a in args if a != "--force"]),
                          force="--force" in args)


def _do_inkjudge(args):
    """pdfdrill inkjudge <pdf> --candidates FILE [--out FILE]
    [--provenance NAME] [--no-solo-rerun]

    Judge candidate LaTeX against this document's own scans by ink.
    `--no-solo-rerun` keeps the batch verdicts as they stand, which is only
    for measuring the batch behaviour itself: a build with a demotion can
    mismeasure a row whose own candidate was fine, so the solo rerun is on by
    default.
    """
    from .commands import cmd_inkjudge
    cands, args = _opt(args, "--candidates")
    out, args = _opt(args, "--out")
    prov, args = _opt(args, "--provenance")
    # A switch this handler understands but does not STRIP falls through into
    # the path list, where `_pdf()` ignores it — the flag then does nothing and
    # says nothing (T-0116).
    pdf_args = [a for a in args if a not in ("--no-solo-rerun",
                                             "--allow-renamed-stem")]
    return cmd_inkjudge(_pdf(pdf_args), candidates=cands, out=out,
                        provenance=prov or "inkjudge",
                        solo_rerun="--no-solo-rerun" not in args,
                        allow_renamed_stem="--allow-renamed-stem" in args)


def _do_inkreport(args):
    """pdfdrill inkreport <pdf> [--preflight-only] [--timeout N]
    [--profile internal|published] [--full] [--pages N]
    [--only-pages 3,17,42] [--only-rows <id,id>]
    [--accept-stale-geometry] [--prefer-refined]

    T-0144 — `--only-pages` / `--only-rows` narrow the MEASUREMENT, not the
    builds: both builds stay full, so every row renders at the geometry a
    whole-document run gives it and the verdicts are identical. `--pages N`
    is the other thing and is still refused (593).

    561 — the PROFILE decides the shape: published builds the findings
    shape, internal the full listing, and BOTH phases build the same one.
    `--full` forces the full listing whatever the profile says. 670:
    `--accept-stale-geometry` resumes even though the stamp does not prove
    which code measured the report's geometry — off by default."""
    from .commands import cmd_inkreport, INKREPORT_PROFILE_DEFAULT
    to, args = _opt(args, "--timeout")
    profile, args = _opt(args, "--profile")
    npages, args = _opt(args, "--pages")
    # T-0144 — VALUE options, so they come off with _opt too.
    only_pages, args = _opt(args, "--only-pages")
    only_rows, args = _opt(args, "--only-rows")
    # T-0116 — a VALUE option, so it comes off with _opt. An unstripped
    # switch falls into the path list and is silently ignored; that is how
    # --prefer-refined did nothing until the gate run cost 108 s to find out.
    rprov, args = _opt(args, "--render-provenance")
    # T-0116 — `--prefer-refined` must be STRIPPED as well as passed. A switch
    # this handler understands but does not strip falls through into the path
    # list and `_pdf()` ignores it, so the flag does nothing and says nothing.
    pdf_args = [a for a in args if a not in ("--preflight-only", "--full",
                                             "--accept-stale-geometry",
                                             "--prefer-refined")]
    return cmd_inkreport(_pdf(pdf_args),
                         render_provenance=rprov,
                         prefer_refined="--prefer-refined" in args,
                         preflight_only="--preflight-only" in args,
                         findings=(False if "--full" in args else None),
                         profile=profile or INKREPORT_PROFILE_DEFAULT,
                         timeout=int(to) if to else 900,
                         # T-0144 — RAW, not int(). `--pages 3,17,42` is the
                         # shape a caller reaches for first, and int() here
                         # raised a ValueError traceback instead of the 593
                         # refusal that names the flag which does that job.
                         pages=npages,
                         only_pages=only_pages, only_rows=only_rows,
                         accept_stale_geometry="--accept-stale-geometry" in args)


def _do_publishready(args):
    """pdfdrill publishready <pdf> [--json]"""
    from .commands import cmd_publishready
    pdf_args = [a for a in args if a != "--json"]
    return cmd_publishready(_pdf(pdf_args), as_json="--json" in args)


def _do_modeldiff(args):
    """pdfdrill modeldiff <old.docmodel.json> <new.docmodel.json>"""
    from .commands import cmd_modeldiff
    from pathlib import Path as _P
    paths = [a for a in args if not a.startswith("--")]
    if len(paths) != 2:
        return "usage: pdfdrill modeldiff <old.docmodel.json> <new.docmodel.json>"
    return cmd_modeldiff(_P(paths[0]), _P(paths[1]))


def _do_trailingpunct(args):
    """pdfdrill trailingpunct <pdf>"""
    from .commands import cmd_trailingpunct
    return cmd_trailingpunct(_pdf(args))


def _do_latexnorm(args):
    """pdfdrill latexnorm <pdf>"""
    from .commands import cmd_latexnorm
    return cmd_latexnorm(_pdf(args))


def _do_tailsplit(args):
    """pdfdrill tailsplit <pdf>"""
    from .commands import cmd_tailsplit
    return cmd_tailsplit(_pdf(args))


def _do_reporttex(args):
    """pdfdrill reporttex <pdf> [--paper a4|a3] [--portrait] [--compile]
    [--no-images] [--min-conf F] [--max-conf F] [--types equation,formula,...]
    [--formulas all|unresolved|none] [--findings]"""
    from .commands import cmd_reporttex
    paper, args = _opt(args, "--paper")
    lo, args = _opt(args, "--min-conf")
    hi, args = _opt(args, "--max-conf")
    types, args = _opt(args, "--types")
    ink, args = _opt(args, "--ink")
    formulas, args = _opt(args, "--formulas")
    npages, args = _opt(args, "--pages")
    # T-0116 — a VALUE option, so it comes off with _opt. An unstripped
    # switch falls into the path list and is silently ignored; that is how
    # --prefer-refined did nothing until the gate run cost 108 s to find out.
    rprov, args = _opt(args, "--render-provenance")
    pdf_args = [a for a in args if a not in ("--compile", "--no-images",
                                             "--portrait", "--form",
                                             "--no-legend", "--refined", "--render-regions",
                                             "--prefer-refined", "--findings")]
    return cmd_reporttex(_pdf(pdf_args), render_provenance=rprov,
                         paper=paper or "a3",
                         landscape="--portrait" not in args,
                         compile_pdf="--compile" in args,
                         images="--no-images" not in args,
                         min_conf=float(lo) if lo is not None else None,
                         max_conf=float(hi) if hi is not None else None,
                         types=types, form="--form" in args, ink=ink,
                         legend="--no-legend" not in args,
                         formulas=formulas or "unresolved",
                         findings="--findings" in args,
                         pages=(int(npages) if npages is not None else None),
                         render_regions="--render-regions" in args,
                         refined="--refined" in args,
                         prefer_refined="--prefer-refined" in args)


def _do_generations(args):
    """pdfdrill generations <pdf|dir> [...] [--written]  — 575's guard: how
    many build generations these documents span"""
    from .commands import cmd_generations
    which = "written" if "--written" in args else "build"
    targets = [a for a in args if not a.startswith("--")]
    if not targets:
        raise SystemExit("generations: name at least one document")
    return cmd_generations(targets, which=which)


def _do_breport(args):
    """pdfdrill breport <pdf> [--paper a4|a3] [--portrait] [--no-compile]
    [--no-images]  — B: every row, three columns"""
    from .commands import cmd_breport
    paper, args = _opt(args, "--paper")
    npages, args = _opt(args, "--pages")
    pdf_args = [a for a in args if a not in ("--portrait", "--no-compile",
                                             "--no-images")]
    return cmd_breport(_pdf(pdf_args), paper=paper or "a3",
                       landscape="--portrait" not in args,
                       compile_pdf="--no-compile" not in args,
                       images="--no-images" not in args,
                       pages=(int(npages) if npages is not None else None))


def _do_evidence(args):
    """pdfdrill evidence <pdf> --kind equation|formula|table|image [--pdf]
    [--all-kinds] [--no-images] [--paper a4|a3] [--portrait] [--no-compile]
    [--budget-mb F] [--marks PATH]  — 655: crop size budget per built PDF,
    default 20; 672: draw inkdrill's formula marks (~/inkdrill-marks/
    <bibkey>/marks.json) onto a copy of each marked crop"""
    from .commands import cmd_evidence
    kind, args = _opt(args, "--kind")
    paper, args = _opt(args, "--paper")
    budget, args = _opt(args, "--budget-mb")
    marks, args = _opt(args, "--marks")
    pdf_args = [a for a in args if a not in ("--pdf", "--all-kinds",
                                             "--no-images", "--portrait",
                                             "--no-compile")]
    return cmd_evidence(_pdf(pdf_args), kind=kind, pdf_out="--pdf" in args,
                        all_kinds="--all-kinds" in args,
                        images="--no-images" not in args,
                        paper=paper or "a3",
                        landscape="--portrait" not in args,
                        compile_pdf="--no-compile" not in args,
                        budget_mb=float(budget) if budget is not None else None,
                        marks_path=marks)


def _do_residuals(args):
    """pdfdrill residuals <pdf> [--pdf] [--measure] [--conf F] [--pages N]
    [--no-images] [--paper a4|a3] [--portrait] [--no-compile] [--timeout S]
    [--budget-mb F] [--accept-stale-geometry] [--prefer-refined]
    — 655: crop size budget per built PDF, default 20; 670: with --measure,
    resume even though the stamp does not prove which code measured the
    report's geometry"""
    from .commands import cmd_residuals
    conf, args = _opt(args, "--conf")
    npages, args = _opt(args, "--pages")
    paper, args = _opt(args, "--paper")
    timeout, args = _opt(args, "--timeout")
    budget, args = _opt(args, "--budget-mb")
    # T-0116 — a VALUE option, so it comes off with _opt. An unstripped
    # switch falls into the path list and is silently ignored; that is how
    # --prefer-refined did nothing until the gate run cost 108 s to find out.
    rprov, args = _opt(args, "--render-provenance")
    pdf_args = [a for a in args if a not in ("--pdf", "--measure", "--no-images",
                                             "--portrait", "--no-compile",
                                             "--accept-stale-geometry",
                                             "--prefer-refined")]
    return cmd_residuals(_pdf(pdf_args), render_provenance=rprov,
                         pdf_out="--pdf" in args,
                         measure="--measure" in args,
                         prefer_refined="--prefer-refined" in args,
                         conf=float(conf) if conf is not None else None,
                         pages=int(npages) if npages is not None else None,
                         images="--no-images" not in args,
                         paper=paper or "a3",
                         landscape="--portrait" not in args,
                         compile_pdf="--no-compile" not in args,
                         timeout=int(timeout) if timeout is not None else 900,
                         budget_mb=float(budget) if budget is not None else None,
                         accept_stale_geometry="--accept-stale-geometry" in args)


def _do_report(args):
    """pdfdrill report <pdf> [--force] [--embed] [--scale 1.0]"""
    from .commands import cmd_report
    scale, args = _opt(args, "--scale")
    pdf_args = [a for a in args if a not in ("--force", "--embed")]
    return cmd_report(_pdf(pdf_args), force="--force" in args, embed="--embed" in args,
                      scale=float(scale) if scale else 1.0)


def _do_distill(args):
    """pdfdrill distill <pdf> [--embed] — a distill-structured single-file reading view."""
    from .commands import cmd_distill
    pdf_args = [a for a in args if a != "--embed"]
    return cmd_distill(_drilled(pdf_args[:1]), embed="--embed" in args)


def _do_scikgtex(args):
    """pdfdrill scikgtex <pdf> [--compile]"""
    from .commands import cmd_scikgtex
    pdf_args = [a for a in args if a != "--compile"]
    return cmd_scikgtex(_pdf(pdf_args), compile="--compile" in args)


def _do_stex(args):
    """pdfdrill stex <pdf> [--stex] [--compile]"""
    from .commands import cmd_stex
    flavor = "stex" if "--stex" in args else "latex"
    pdf_args = [a for a in args if a not in ("--stex", "--compile")]
    return cmd_stex(_pdf(pdf_args), flavor=flavor, compile="--compile" in args)


def _do_pyramid(args):
    """pdfdrill pyramid <pdf> [--dpi 600] [--force] [--offline]"""
    from .commands import cmd_pyramid
    dpi, args = _opt(args, "--dpi")
    force = "--force" in args
    offline = "--offline" in args
    pdf_args = [a for a in args if a not in ("--force", "--offline")]
    return cmd_pyramid(_pdf(pdf_args), dpi=int(dpi) if dpi else 600, force=force,
                       offline=offline)


def _do_imageserve(args):
    """pdfdrill imageserve <pdf> [--port 8000] [--dpi N] [--background]"""
    from .commands import cmd_imageserve
    port, args = _opt(args, "--port")
    dpi, args = _opt(args, "--dpi")
    background = "--background" in args
    pdf_args = [a for a in args if a != "--background"]
    return cmd_imageserve(_pdf(pdf_args), port=int(port) if port else 8000,
                          dpi=int(dpi) if dpi else None, background=background)


def _do_lean(args):
    """pdfdrill lean <pdf> [--limit N] [--force] [--emit-only]"""
    from .commands import cmd_lean
    limit, args = _opt(args, "--limit")
    force = "--force" in args
    emit_only = "--emit-only" in args
    pdf_args = [a for a in args if a not in ("--force", "--emit-only")]
    return cmd_lean(_pdf(pdf_args), limit=int(limit) if limit else None,
                    force=force, emit_only=emit_only)


def _do_svg(args):
    """pdfdrill svg <pdf|tex> [--limit N] [--force]"""
    from .commands import cmd_svg
    pos: list[str] = []
    limit = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pos.append(args[i]); i += 1
    if not pos:
        raise ValueError("Usage: pdfdrill svg <pdf|tex> [--limit N] [--force]")
    # Resolve via _pdf so a URL / bare arXiv id → the cached PDF (same one `model`/
    # `latex` used), and a local .pdf/.tex passes through. NEVER Path()-wrap a URL
    # directly — that collapses https:// → https:/ and 'Not found's it.
    t = _pdf([pos[0]])
    return cmd_svg(t, limit=limit, force=force)


def _do_rulebook(args):
    """pdfdrill rulebook <pdf|md> [--force]"""
    from .commands import cmd_rulebook
    rest = [a for a in args if a != "--force"]
    return cmd_rulebook(_drilled(rest), force="--force" in args)


def _do_locate(args):
    """pdfdrill locate <pdf>"""
    from .commands import cmd_locate
    return cmd_locate(_pdf(args))


def _do_inkcoverage(args):
    """pdfdrill inkcoverage <pdf> --ink <inkdrill.lines.json> [--page N]"""
    from .commands import cmd_inkcoverage
    ink, rest = _opt(list(args), "--ink")
    page, rest = _opt(rest, "--page")
    if not ink:
        return ("pdfdrill inkcoverage: --ink <inkdrill lines.json> is required. "
                "Produce one with: python3 -m inkdrill <page.png> --glyphs "
                "--page-number N -o page.ink.lines.json")
    from pathlib import Path as _P
    return cmd_inkcoverage(_pdf(rest), _P(ink), int(page) if page else None)


def _do_inktree(args):
    """pdfdrill inktree <pdf> --ink <inkdrill.lines.json> [--page N]"""
    from .commands import cmd_inktree
    ink, rest = _opt(list(args), "--ink")
    page, rest = _opt(rest, "--page")
    if not ink:
        return ("pdfdrill inktree: --ink <inkdrill lines.json> is required. "
                "Produce one with: python3 -m inkdrill <page.png> --glyphs "
                "--page-number N -o page.ink.lines.json")
    from pathlib import Path as _P
    return cmd_inktree(_pdf(rest), _P(ink), int(page) if page else None)


def _do_inktables(args):
    """pdfdrill inktables <pdf> --ink <inkdrill.lines.json> [--page N]"""
    from .commands import cmd_inktables
    ink, rest = _opt(list(args), "--ink")
    page, rest = _opt(rest, "--page")
    if not ink:
        return ("pdfdrill inktables: --ink <inkdrill lines.json> is required. "
                "Produce one with: python3 -m inkdrill <page.png> "
                "--page-number N -o page.ink.lines.json")
    from pathlib import Path as _P
    return cmd_inktables(_pdf(rest), _P(ink), int(page) if page else None)


def _do_clean(args):
    """pdfdrill clean <pdf|md>"""
    from .commands import cmd_clean
    if not args:
        raise ValueError("No file specified.")
    return cmd_clean(Path(args[0]))


def _with_verdict(result, pdf, md=False, llm=False):
    """Append the run's verdict (REACHED / DEGRADED / NOT REACHED) to a
    command's output, write it into the projections named, and carry its exit
    code (T-0153). The verdict repeats what the run recorded; see `verdict`."""
    from . import verdict as _v
    from .sidecar import Sidecar
    try:
        # WHERE THE DOCUMENT IS NOW, not where the argument pointed. A writing
        # handler relocates a document into `<stem>/` when a second document
        # shares its folder (`doclock.ensure_doc_folder`, 854), and that runs
        # INSIDE the handler — so `pdf` here can name a path that no longer
        # exists, whose legacy sidecar is empty, and the verdict then reported
        # "text: no reading" on a run that had just read 2963 words.
        from . import doclock as _dl
        pdf = _dl.current_path(pdf)
        sc = Sidecar(pdf)
        files = []
        if md:
            blob = ((sc.layers or {}).get("md") or {}).get("blob")
            if blob:
                files.append(sc.blob_dir / blob)
        if llm:
            files.extend(sorted(sc.blob_dir.glob("*.llm.txt")))
        v = _v.assess(pdf, sc, files)
        # The Markdown that was paid for stays as MathPix delivered it, to the byte: the verdict is in the output.
        from .commands import _bought_mathpix_md
        bought = _bought_mathpix_md(pdf, sc)
        files = [f for f in files if bought is None or Path(f).resolve() != bought.resolve()]
    except Exception:                                          # noqa: BLE001
        return result
    return _v.finish(result, v, files)


def _do_llmtext(args):
    """pdfdrill llmtext <pdf|md> [--delimiter %%%%] [--no-split]"""
    from .commands import cmd_llmtext
    delim, args = _opt(args, "--delimiter")
    rest = [a for a in args if a != "--no-split"]
    target = _drilled(rest)
    return _with_verdict(cmd_llmtext(target, delimiter=delim or "%%%%",
                                     split="--no-split" not in args),
                         target, llm=True)


def _do_visionocr(args):
    """pdfdrill visionocr <pdf> [--ingest J] [--dpi N] [--pages N|N-M|all] [--force]"""
    from .commands import cmd_visionocr
    ingest, args = _opt(args, "--ingest")
    dpi, args = _opt(args, "--dpi")
    pages_s, args = _opt(args, "--pages")
    force = "--force" in args
    rest = [a for a in args if a != "--force"]
    if not rest:
        raise ValueError("No file specified.")
    pages = None
    if pages_s and pages_s != "all":
        pages = []
        for part in pages_s.split(","):
            if "-" in part:
                a, b = part.split("-", 1)
                pages.extend(range(int(a), int(b) + 1))
            else:
                pages.append(int(part))
    return cmd_visionocr(_pdf(rest), ingest=ingest, dpi=int(dpi) if dpi else 200,
                         pages=pages, force=force)


def _do_mathcheck(args):
    """pdfdrill mathcheck <pdf|md> [--limit N]  — flag flattened (non-LaTeX) formulas"""
    from .commands import cmd_mathcheck
    lim, rest = _opt(args, "--limit")
    if not rest:
        raise ValueError("No file specified.")
    return cmd_mathcheck(_drilled(rest), limit=int(lim) if lim else 8)


def _do_quantities(args):
    """pdfdrill quantities <pdf|md>  — quantitative-layer report (kinds, measurements, verification tally)"""
    from .commands import cmd_quantities
    if not args:
        raise ValueError("No file specified.")
    return cmd_quantities(_drilled(args))


def _do_ask(args):
    """pdfdrill ask <pdf|md> "<question>" [--precision P] [--json] [--k N]"""
    from .commands import cmd_ask
    precision, args = _opt(args, "--precision")
    kk, args = _opt(args, "--k")
    json_out = "--json" in args
    rest = [a for a in args if a != "--json"]
    if len(rest) < 2:
        raise ValueError('usage: pdfdrill ask <pdf|md> "<question>"')
    return cmd_ask(_drilled(rest[:-1]), rest[-1],
                   precision=float(precision) if precision else None,
                   json_out=json_out, k=int(kk) if kk else 8)


def _do_mathir(args):
    """pdfdrill mathir <pdf|md>  — canonical math (SymPy) into FO/EQ props['math']"""
    from .commands import cmd_mathir
    if not args:
        raise ValueError("No file specified.")
    return cmd_mathir(_drilled(args))


def _do_scan(args):
    """pdfdrill scan [job] [--simplex] [--from-dir D] [--no-deskew] [--out-dir D]
       [--device D] [--title T] [--json]  — acquire paper from the scanner ADF"""
    from .commands import cmd_scan
    # Strip every `--flag VALUE` FIRST: otherwise `scan --out-dir /tmp` would read
    # the value `/tmp` as the positional job name (it has no leading dash).
    out_dir, args = _opt(args, "--out-dir")
    from_dir, args = _opt(args, "--from-dir")
    device, args = _opt(args, "--device")
    title, args = _opt(args, "--title")
    job = next((a for a in args if not a.startswith("-")), None)
    return cmd_scan(job, out_dir=out_dir, simplex="--simplex" in args,
                    from_dir=from_dir, device=device, title=title,
                    deskew="--no-deskew" not in args, as_json="--json" in args)


def _do_docos(args):
    """pdfdrill docos [<command line>]  — the document-set shell (L0 selector)"""
    from .commands import cmd_docos
    return cmd_docos(" ".join(args))


def _do_conclusion(args):
    """pdfdrill conclusion <pdf|md> [--limit N]  — the document's concluding paragraphs"""
    from .commands import cmd_conclusion
    lim, rest = _opt(args, "--limit")
    if not rest:
        raise ValueError("No file specified.")
    return cmd_conclusion(_drilled(rest), limit=int(lim) if lim else 8)


def _do_enhance(args):
    """pdfdrill enhance <pdf|md> [--only a,b] [--skip a,b]  — run the pass pipeline"""
    from .commands import cmd_enhance
    only, rest = _opt(args, "--only")
    skip, rest = _opt(rest, "--skip")
    if not rest:
        raise ValueError("No file specified.")
    return cmd_enhance(_drilled(rest), only=only, skip=skip)


def _do_classify(args):
    """pdfdrill classify <pdf|md> [--k N]  — MSC/subject classification via vocabnet"""
    from .commands import cmd_classify
    k, rest = _opt(args, "--k")
    if not rest:
        raise ValueError("No file specified.")
    return cmd_classify(_drilled(rest), k=int(k) if k else 8)


def _do_identifiers(args):
    """pdfdrill identifiers <pdf>"""
    from .commands import cmd_identifiers
    return cmd_identifiers(_pdf(args))


def _do_booktoc(args):
    """pdfdrill booktoc <pdf>"""
    from .commands import cmd_booktoc
    return cmd_booktoc(_pdf(args))


def _do_conserve(args):
    """pdfdrill conserve <pdf> [--json] [--limit N] [--gate]  — conservation
    audit of the projection; --gate checks the violation counts against the
    checked-in baseline and exits nonzero on any mismatch (656)."""
    from .commands import cmd_conserve
    lim, rest = _opt(args, "--limit")
    gate_on = "--gate" in rest
    rest = [a for a in rest if a not in ("--json", "--gate")]
    if not rest:
        raise ValueError("No file specified.")
    return cmd_conserve(_drilled(rest), json_out="--json" in args,
                        limit=int(lim) if lim else 10, gate=gate_on)


def _do_gaps(args):
    """pdfdrill gaps <pdf|md>"""
    from .commands import cmd_gaps
    return cmd_gaps(_drilled(args))


def _do_markdown(args):
    """pdfdrill markdown <file.md> [--bibkey K] [--force]"""
    from .commands import cmd_markdown
    bibkey, args = _opt(args, "--bibkey")
    rest = [a for a in args if a != "--force"]
    if not rest:
        raise ValueError("No Markdown file specified.")
    return cmd_markdown(Path(rest[0]), bibkey=bibkey, force="--force" in args)


def _do_latexbook(args):
    """pdfdrill latexbook <book.tex> [--bibkey K] [--force] [--no-svg]"""
    from .commands import cmd_latexbook
    pos: list[str] = []
    bibkey = None
    force = False
    no_svg = False
    i = 0
    while i < len(args):
        if args[i] == "--bibkey" and i + 1 < len(args):
            bibkey = args[i + 1]; i += 2
        elif args[i] == "--force":
            force = True; i += 1
        elif args[i] == "--no-svg":
            no_svg = True; i += 1
        else:
            pos.append(args[i]); i += 1
    if not pos:
        raise ValueError("Usage: pdfdrill latexbook <book.tex> [--bibkey K] [--force] [--no-svg]")
    t = Path(pos[0])
    if not t.exists():
        raise FileNotFoundError(f"Not found: {t}")
    return cmd_latexbook(t, bibkey=bibkey, force=force, no_svg=no_svg)


def _do_latex(args):
    """pdfdrill latex <pdf> [--force] [--compile] [--dump-stages]
    [--transclude] [--no-transclude] [--lang original|translated]

    Formulas are written WHERE THEY STAND by default (owner, 2026-11-12: "there
    is no need to have transclusions in the LaTeX code"); `--transclude` builds
    the `\\Expr` array instead. `--no-transclude` names the default explicitly
    and is kept so existing scripts keep working -- it is not a silent no-op,
    it states the behaviour it gets.
    """
    from .commands import cmd_latex
    lang, args = _opt(args, "--lang")
    flags = ("--force", "--compile", "--dump-stages", "--transclude",
             "--no-transclude")
    pdf_args = [a for a in args if a not in flags]
    return cmd_latex(_pdf(pdf_args), force="--force" in args,
                     compile="--compile" in args,
                     dump_stages="--dump-stages" in args,
                     transclude=("--transclude" in args
                                 and "--no-transclude" not in args),
                     lang=lang)


def _do_beamer(args):
    """pdfdrill beamer <pdf> [--force] [--compile]  — project to a beamer deck"""
    from .commands import cmd_beamer
    pdf_args = [a for a in args if a not in ("--force", "--compile")]
    return cmd_beamer(_pdf(pdf_args), force="--force" in args,
                      compile="--compile" in args)


def _do_bracketrepair(args):
    """pdfdrill bracketrepair <pdf> [--apply]  — 773, the 696 repair."""
    from .commands import cmd_bracketrepair
    pos = [a for a in args if a != "--apply"]
    return cmd_bracketrepair(_pdf(pos), apply="--apply" in args)


def _do_injecttiddlers(args):
    """pdfdrill injecttiddlers <pdf> [--source <tiddlers.json>] [--apply]

    Pull hand corrections from TiddlyWiki INTO the docmodel. Dry run unless
    `--apply` is given."""
    from .commands import cmd_injecttiddlers
    source, args = _opt(args, "--source")
    pdf_args = [a for a in args if a != "--apply"]
    return cmd_injecttiddlers(_pdf(pdf_args), source=source,
                              apply="--apply" in args)


def _do_injectlatex(args):
    """pdfdrill injectlatex <pdf> [--tex <path>] [--force]  — pull the author's
    LaTeX source IN as gold `tex` provenance (the old `latex` behavior)."""
    from .commands import cmd_injectlatex
    pdf_args: list[str] = []
    tex = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--tex" and i + 1 < len(args):
            tex = args[i + 1]; i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_injectlatex(_pdf(pdf_args), tex=tex, force=force)


def _do_folder(args):
    """pdfdrill folder <dir> [--force]"""
    from .commands import cmd_folder
    pos = [a for a in args if a != "--force"]
    if not pos:
        raise ValueError("Usage: pdfdrill folder <dir> [--force]")
    d = Path(pos[0])
    if not d.is_dir():
        raise NotADirectoryError(f"Not a folder: {d}")
    return cmd_folder(d, force="--force" in args)


def _do_bibfetch(args):
    """pdfdrill bibfetch <pdf> [--limit N] [--force]"""
    from .commands import cmd_bibfetch
    pdf_args: list[str] = []
    limit = None
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_bibfetch(_pdf(pdf_args), limit=limit, force=force)


def _do_citedrill(args):
    """pdfdrill citedrill <pdf|md> [--limit N] [--force]  — drill into citations:
    find download links + fetch the cited PDFs, stamp drill status on each Reference."""
    from .commands import cmd_citedrill
    limit, rest = _opt(args, "--limit")
    rest = [a for a in rest if a != "--force"]
    return cmd_citedrill(_drilled(rest), limit=int(limit) if limit else None,
                         force="--force" in args)


def _do_candidates(args):
    """pdfdrill candidates <pdf> [--provider P] [--limit N] [--out F]"""
    from .commands import cmd_candidates
    pdf_args: list[str] = []
    provider = "llm"
    limit = None
    out = None
    i = 0
    while i < len(args):
        if args[i] == "--provider" and i + 1 < len(args):
            provider = args[i + 1]; i += 2
        elif args[i] == "--limit" and i + 1 < len(args):
            limit = int(args[i + 1]); i += 2
        elif args[i] == "--out" and i + 1 < len(args):
            out = args[i + 1]; i += 2
        else:
            pdf_args.append(args[i]); i += 1
    return cmd_candidates(_pdf(pdf_args), provider=provider, limit=limit, out=out)


def _do_ingest(args):
    """pdfdrill ingest <pdf> <candidates.json> [--provider P] [--force]"""
    from .commands import cmd_ingest
    pos: list[str] = []
    provider = "llm"
    force = False
    i = 0
    while i < len(args):
        if args[i] == "--provider" and i + 1 < len(args):
            provider = args[i + 1]; i += 2
        elif args[i] == "--force":
            force = True; i += 1
        else:
            pos.append(args[i]); i += 1
    if len(pos) < 2:
        raise ValueError("Usage: pdfdrill ingest <pdf> <candidates.json> [--provider P] [--force]")
    _reject_unknown_flags(pos[2:])
    return cmd_ingest(_pdf(pos[:1]), pos[1], provider=provider, force=force)


def _do_structmd(args):
    """pdfdrill structmd <pdf>

    Markdown from the PDF's own `/StructTreeRoot`. No flags yet: the tag tree
    describes the whole document and a page range would cut tables in half.
    """
    from .commands import cmd_structmd
    return cmd_structmd(_pdf(args))


def _do_md(args):
    """pdfdrill md <pdf> [--pages N|N-M|all] [--image-base URL]
    [--lang original|translated]

    819d — `--image-base` was added to the manifest and to `cmd_md` and this
    handler still parsed only `--pages`, so the flag fell into `pdf_args` and was
    silently ignored: the run reported success and the links were unchanged. An
    unparsed flag is the same class of silent no-op as `--from CN` (815).
    """
    from .commands import cmd_md
    pages, args = _opt(args, "--pages")
    image_base, args = _opt(args, "--image-base")
    lang, args = _opt(args, "--lang")
    pdf = _pdf(args)
    return _with_verdict(cmd_md(pdf, pages, image_base=image_base, lang=lang),
                         pdf, md=True)


def _do_page(args):
    from .commands import cmd_page
    if len(args) < 2:
        raise ValueError("Usage: pdfdrill page <pdf> <page_number>")
    return cmd_page(Path(args[0]), int(args[1]))


def _do_fetch(args):
    from .commands import cmd_fetch
    if len(args) < 2:
        raise ValueError("Usage: pdfdrill fetch <pdf> <layer> [--section N]")
    pdf = Path(args[0])
    what = args[1]
    kwargs = {}
    i = 2
    while i < len(args):
        if args[i] == "--section" and i + 1 < len(args):
            kwargs["section"] = args[i + 1]
            i += 2
        else:
            i += 1
    return cmd_fetch(pdf, what, **kwargs)


def _do_plan(args):
    """Show what pdfdrill would do to answer a question — or, with `--goal
    <capability>`, the CAPABILITY-planner path: the ordered commands to establish
    that goal, clobber-checked against what the doc already holds (refuses a plan
    that would rebuild the model and silently destroy a held enrichment)."""
    # Capability-goal mode (Phase C): `pdfdrill plan <pdf> --goal SEMANTIC_BUILT`.
    goal = None
    rest = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--goal" and i + 1 < len(args):
            goal = args[i + 1]; i += 2; continue
        if a.startswith("--goal="):
            goal = a.split("=", 1)[1]; i += 1; continue
        rest.append(a); i += 1
    if goal:
        _reject_unknown_flags(rest[1:])
        pdf = _pdf(rest[:1])
        from .sidecar import Sidecar
        from . import capability_planner as cp
        sc = Sidecar(pdf)
        held = frozenset(sc.facts)
        invalid = frozenset(f for f in held if not sc.capability_valid(f))
        # T-0153: a projection older than the reading it was made from is not
        # satisfied, proof or no proof.
        from .commands import stale_projection_facts
        invalid |= stale_projection_facts(pdf, sc.blob_dir, sc.layers) & held
        return cp.describe(goal, held=held, invalid=invalid)

    _reject_unknown_flags(args[1:])
    pdf = _pdf(args[:1])
    question = " ".join(args[1:]) if len(args) > 1 else ""

    from .sidecar import Sidecar
    sc = Sidecar(pdf)
    facts = sc.facts

    steps = []
    if "SIZE_KNOWN" not in facts:
        steps.append(("size", "pdfinfo — page count, file size, producer"))
    if "FONTS_KNOWN" not in facts:
        steps.append(("fonts", "pdffonts — font list, math font detection"))
    if "ABSTRACT_KNOWN" not in facts and "ABSTRACT_ABSENT" not in facts:
        steps.append(("abstract", "pdftotext first 2 pages — extract abstract"))
    if "TOC_KNOWN" not in facts and "TOC_ABSENT" not in facts:
        steps.append(("toc", "pdftotext first 3 pages — extract table of contents"))

    needs_md = True  # default: full extraction
    if question:
        q_lower = question.lower()
        if any(w in q_lower for w in ["abstract", "summary", "about", "topic"]):
            needs_md = False
            steps.append(("→ answer from abstract", ""))
        elif any(w in q_lower for w in ["how many pages", "size", "author"]):
            needs_md = False
            steps.append(("→ answer from metadata", ""))

    if needs_md and "MD_BUILT" not in facts:
        steps.append(("md", "pdfplumber + layer pipeline — full Markdown extraction"))

    lines = [f"Plan for {pdf.name}:"]
    if question:
        lines.append(f"  Question: \"{question}\"")
    lines.append(f"  Already known: {', '.join(facts) if facts else 'nothing'}")
    lines.append(f"  Steps needed:")
    for name, desc in steps:
        if desc:
            lines.append(f"    {name}: {desc}")
        else:
            lines.append(f"    {name}")

    return "\n".join(lines)


def _layout_candidates(pdf) -> "tuple[int, str]":
    """(objects the layout detector pass would box, why that number).

    Asked by `drill` before deciding whether to spend the pass. A model that
    cannot be read answers 0 with its reason: `inspect` is the next step and
    will say the same thing more precisely, and guessing "run it" here spends
    minutes on a document that has no model to place anything on.
    """
    from . import layoutgeom
    from .commands import Sidecar, _model_path
    from . import model_io
    try:
        sc = Sidecar(pdf)
        path = _model_path(sc)
        if not path.exists():
            return 0, "there is no model yet, so nothing could be placed on it."
        doc = model_io.load_model(str(path))
        n = layoutgeom.candidate_count(doc)
    except Exception as exc:                                 # noqa: BLE001
        return 0, f"the model could not be read ({type(exc).__name__})."
    if n:
        return n, ""
    return 0, ("every object the detector could box already carries its own "
               "region from the text match, so the pass would change nothing.")


def _born_tools_line(pdf) -> str:
    """Which reader and which of the board's tools this reading ran with:
    the board runs all four, and a missing one is a different reading."""
    import json as _json
    try:
        lj = Path(pdf).with_suffix(".lines.json")
        reader = _json.loads(lj.read_text(encoding="utf-8")).get("reader") or "?"
    except Exception:                                    # noqa: BLE001
        reader = "?"
    try:
        from . import cdisplay, gd4order
        disp = "C route + blob2tex" if cdisplay.configured() else "NOT INSTALLED"
        cols = "glyphdrill4" if gd4order.tool() else "NOT INSTALLED"
    except Exception:                                    # noqa: BLE001
        disp = cols = "?"
    return (f"Reader: {reader}; split displays: {disp}; columns: {cols}"
            + ("" if "NOT" not in disp + cols and reader.startswith("pdfread")
               else " — `pdfdrill doctor` names what is missing"))


def _do_drill(args):
    """Drill a document the whole way, by the LANE CONTRACT, and end with an
    inspector.

    `drill` used to stop at Markdown: size, fonts, abstract, toc, md. On an
    arXiv paper that left a geometry-less source model on disk and no
    inspect.html at all, and the next command to ask for one got a box-less
    page — 131 elements, 131 without a box — because `model` saw MODEL_BUILT
    and returned the cached one. "If I drill an arXiv document I want to see a
    correct inspect.html" is the whole of this function's job.

    So the chain is: the cheap probes, then `route` to pick the lane, then the
    lane, then the model, then the free detector geometry, then `inspect`.
    Every step is OFFLINE AND FREE or it is named and not run — the paid lanes
    are reported with the exact command that satisfies them and `drill` never
    reaches one. `--full` wipes the sidecar and re-runs from cold.
    """
    pdf_args: list[str] = []
    unknown: list[str] = []
    full = False
    no_inspect = False
    self_taught = False
    hybrid = False
    for a in args:
        if a == "--full":
            full = True
        elif a == "--no-inspect":
            no_inspect = True
        elif a == "--self-taught":
            self_taught = True
        elif a == "--hybrid":
            hybrid = True
        elif not a.startswith("--"):
            pdf_args.append(a)
        else:
            # NOT dropped on the floor. `--render-provenance` reached here,
            # was discarded by this branch, and `drill` ran as if the flag had
            # never been typed.
            unknown.append(a)
    _reject_unknown_flags(unknown + pdf_args[1:])
    if self_taught and hybrid:
        raise ValueError("`pdfdrill drill`: --self-taught and --hybrid are "
                         "exclusive. --self-taught reads a scan with no "
                         "teacher and no model lane; --hybrid allows a teacher "
                         "reading on disk and falls back to the routed lane.")
    pdf = _pdf(pdf_args[:1])

    # T-0153 — THE DOCUMENT IS FILED ONCE, HERE, AND `drill` FOLLOWS IT. Every
    # writing step files a PDF into `<stem>/` when a second document shares its
    # directory (doclock.ensure_doc_folder). The step got the new path and
    # `drill` kept the old one, so in a folder of two PDFs the reading went to
    # `<stem>/` and the model, the Markdown and the inspector were built
    # beside a PDF that was no longer there: exit 0, two half-results, and not
    # a word about the move (1805.01788-p0003 beside alex1-p0021, 2026-11-19).
    filed_note = ""
    try:
        from .doclock import ensure_doc_folder
        _was = Path(pdf)
        pdf = Path(ensure_doc_folder(pdf))
        if pdf.resolve() != _was.resolve():
            filed_note = (f"note: filed {_was.name} into its own folder — "
                          f"{pdf.parent}{os.sep} — because another PDF shares "
                          f"its directory. Use that path from now on.")
            # P11 — EVERY MOVE, and what was left where it was.
            _moves, _left = ensure_doc_folder.__globals__["last_filing"]()
            if _moves:
                filed_note += "\n  moved: " + ", ".join(m[0].name for m in _moves)
            from .relocate import LAST_COPIES as _copies
            if _copies:
                filed_note += ("\n  copied (your inputs, originals left in place): "
                               + ", ".join(c[0].name for c in _copies))
            if _left:
                filed_note += ("\n  left in place (not written by pdfdrill): "
                               + ", ".join(x.name for x in _left))
            _emit(filed_note)
    except Exception:                                        # noqa: BLE001
        pass

    from .commands import (
        cmd_size, cmd_fonts, cmd_abstract, cmd_toc, cmd_md, cmd_status,
        cmd_model, cmd_geometry, cmd_inspect, cmd_gemmaocr,
        SIZE_KNOWN, FONTS_KNOWN, ABSTRACT_KNOWN, ABSTRACT_ABSENT,
        TOC_KNOWN, TOC_ABSENT, MD_BUILT, MODEL_BUILT,
        _lines_json_path,
    )
    from . import ocr_router as _r
    from .sidecar import Sidecar

    if full:
        sc = Sidecar(pdf)
        if sc.json_path.exists():
            sc.json_path.unlink()
        if sc.blob_dir.exists():
            _wipe_derived(sc.blob_dir, pdf)

    sc = Sidecar(pdf)
    facts = sc.facts

    # EVERY PART IS TIMED. A reading that finishes is only half the question in
    # a sandbox: the other half is how long each part took, on which document,
    # at how many pages. So each step is wrapped here and the totals are printed
    # as their own section — one number per part, the total, and the per-page
    # rate, which is the only figure that transfers to a different document.
    import time as _time
    timings: list[tuple[str, float]] = []

    def _timed(name, fn):
        t0 = _time.monotonic()
        try:
            return fn()
        finally:
            timings.append((name, _time.monotonic() - t0))

    # Phase 1 — the cheap probes. Each contributes a line only if it ran.
    plan: list[tuple[str, callable, set[str]]] = [
        ("size", lambda: cmd_size(pdf), {SIZE_KNOWN}),
        ("fonts", lambda: cmd_fonts(pdf), {FONTS_KNOWN}),
        ("abstract", lambda: cmd_abstract(pdf), {ABSTRACT_KNOWN, ABSTRACT_ABSENT}),
        ("toc", lambda: cmd_toc(pdf), {TOC_KNOWN, TOC_ABSENT}),
    ]
    ran: list[tuple[str, str]] = []
    skipped: list[str] = []
    for name, fn, settled in plan:
        if settled & facts:
            skipped.append(name)
            continue
        ran.append((name, _timed(name, fn)))
        facts = Sidecar(pdf).facts

    # Phase 2 — THE LANE. Reported before anything runs, so the reason a
    # document took the lane it took is in the output next to the result.
    sc = Sidecar(pdf)
    dec = _timed("route", lambda: _r.route_for_sidecar(sc))
    lane_note = _r.format_decision(dec, pdf.name)

    # Phase 3 — the reading, and only a FREE one. `model` takes the
    # born-digital and source lanes itself; the paid lanes it names.
    lane_not_run = False
    # T-0171 -- `--self-taught`: a SCAN read by gd3 with the dictionary the
    # document teaches itself, and no model at read time. Tried first on the
    # scan lanes; when it writes no text (no gd3, or the dictionary refused
    # and the compiled-in fonts read nothing) the lane below runs as before.
    self_read = False
    if (self_taught or hybrid) and dec.lane in ("gemma", "mathpix", "geometry"):
        from . import gd3 as _gd3
        from .commands import cmd_glyphscan
        if not _gd3.available():
            lane_note += (f"\n  --self-taught: not run, {_gd3.why_unavailable()}")
        else:
            _sc = Sidecar(pdf)
            _sc.set_evidence("glyphscan_lines", None)
            _sc.save()
            # The reading itself, so it cannot be left out; its cost is said
            # before it starts, as for glyphlines.
            from . import planner as _plg
            _why = _plg._slow_note("glyphscan")
            if _why:
                _emit(f"[drill] reading with glyphscan --self-taught — {_why}",
                      sys.stderr)
            _flag = "--self-taught" if self_taught else "--hybrid"
            g = _timed(f"glyphscan {_flag}",
                       lambda: cmd_glyphscan(pdf, self_taught=self_taught,
                                             hybrid=hybrid))
            ran.append((f"glyphscan {_flag}", g))
            if (Sidecar(pdf).get_evidence("glyphscan_lines") or 0) > 0:
                self_read = True
                lane_note = (f"{pdf.name}: scan → read by gd3 with the "
                             f"document's own dictionary [free] — "
                             f"`glyphscan --self-taught`, no model called at "
                             f"read time.")
                ran.append(("model", _timed(
                    "model", lambda: cmd_model(pdf, no_source=True))))
                ran.append(("md", _timed("md", lambda: cmd_md(pdf))))
            elif self_taught:
                # Audit A07 -- FAIL CLOSED: no other lane runs, because on a
                # free lane that could be a model.
                from .commands import _bought_reading_kept
                lane_note = (_bought_reading_kept(pdf, "glyphscan --self-taught")
                             or f"{pdf.name}: scan → --self-taught: NO READING "
                             f"(no self-taught dictionary, and the compiled-in "
                             f"fonts read no text). No other lane was run; "
                             f"`--hybrid` allows one.")
                lane_not_run = True
                self_read = True          # nothing further on the lane
            else:
                lane_note += ("\n  --hybrid gave no reading with text; "
                              "the lane above runs as before.")
    if self_read:
        pass
    elif dec.lane == "geometry" and dec.cost == "none":
        # `cost="none"` ON THE GEOMETRY LANE MEANS THERE IS NO LANE. The lane
        # is named because it is the one that WOULD read this document, not
        # because this install can run it (the ink half, NumPy, is missing).
        # Dispatching on the lane alone ran it anyway: measured on hilbert10 in
        # a numpy-free venv, `drill` rendered 10 PNGs (8.58 MB) into
        # gemmaocr/pages/, died in the ink, and still exited 0. Rendering for a
        # reading that cannot happen is the same defect as buying one that was
        # not asked for — work the user did not get anything for. So it is
        # NAMED, exactly as a paid lane is, and not run.
        lane_note += ("\n  NOT RUN by `drill`: this install cannot run the "
                      "lane. Nothing was rendered and nothing was read — do "
                      "what the line above says, then `pdfdrill drill` again.")
        lane_not_run = True
    elif dec.lane == "geometry" and not dec.underlay:
        # T-0153 — ...AND ONLY WHEN THERE IS GENUINELY NOTHING TO READ.
        # `and not dec.underlay`: a scan carrying somebody's OCR text layer
        # falls through to the reading branch below, because its characters
        # are in the file and cost nothing. Measured by the coordinator over
        # the 30 board73 extracts: on BH1 p113, BH3 p91 and lib:025faeafae2f
        # p153 the board's `ours` (`glyphlines`) read 5,652-7,538 characters a
        # page at a scan score of 0.48-0.59, and `drill` wrote geometry only
        # and ended `NOT REACHED - text: no reading`.
        #
        # It is an EITHER/OR and not both, because there is one lines.json per
        # document and the lane that runs last owns it
        # (`gemma_reader.expected_outputs`). The structure the geometry pass
        # would have given is not lost: phase 4 runs `geometry` on every
        # reading and escalates to `geometry --layout` exactly where the text
        # match cannot place the objects, which is this document's case.
        #
        # The keyless scan lane. It reads no words, so `model` is not its
        # consumer — a model keeps what has prose, and a 273-line page map
        # comes out as ten empty Paragraphs. The report says what the
        # lines.json IS for.
        ran.append(("gemmaocr --geometry-only",
                    _timed("gemmaocr --geometry-only",
                           lambda: cmd_gemmaocr(pdf, geometry_only=True))))
    elif dec.cost in ("free", "none") or _r.free_reading_for(dec):
        # T-0153 — ...OR THE LANE COSTS MONEY AND THERE IS STILL SOMETHING
        # FREE TO READ. `or _r.free_reading_for(dec)` is what makes a keyed
        # machine behave like the sandbox on a scan with an OCR underlay.
        # Without it this branch was reached only for `cost in (free, none)`,
        # so the three board pages passed their acceptance run under
        # PDFDRILL_SANDBOX=1 and would have gone on failing on the owner's own
        # machine, where a MAKORA_API_KEY routes them to `gemma` (metered).
        #
        # T-0153 — ONE ROUTE: A BORN-DIGITAL PAGE IS READ BY THE GLYPH READER.
        # The board's "ours" column is `pdfdrill glyphlines`, and `drill` never
        # called it: it built the model from the text-layer reader, or from the
        # author's whole LaTeX for a one-page extract, so no gain measured on
        # the board reached the user who typed `drill`. Now the glyph reading
        # is the reading; the model and every projection are built from it.
        # The other reader is used only when this one yields no reading, and a
        # reading that was bought (MathPix, Gemma) is never replaced.
        glyph_read = False
        # T-0153 — WHICH FREE READER RUNS IS THE ROUTER'S ANSWER, NOT THIS
        # BRANCH'S. This read `dec.lane == "born_digital"`, which is the lane
        # for the author's OWN glyphs; an OCR underlay on a scan is also
        # glyphs in the file and also free, and the test here could not say so
        # because the fact lived in a sentence inside the reason string.
        # `free_reading_for` is pure, so what `drill` does with a lane can be
        # asserted without a PDF.
        if _r.free_reading_for(dec) == "glyphlines":
            from .commands import cmd_glyphlines
            from . import planner as _pl
            if _pl.reading_producer(pdf) not in ("mathpix", "gemmaocr"):
                # IT SAYS WHAT IT COSTS BEFORE IT SPENDS IT. The glyph reader
                # is the one step here the manifest marks `slow` without a
                # flag: it is the reading itself, so it cannot be left out,
                # and 3.2 s/page is 25 minutes on a 470-page volume.
                if _pl.reading_producer(pdf) != "glyphlines":
                    _why = _pl._slow_note("glyphlines")
                    if _why:
                        _emit(f"[drill] reading with glyphlines — {_why}",
                              sys.stderr)
                g = _timed("glyphlines", lambda: cmd_glyphlines(pdf))
                glyph_read = (getattr(g, "exit_code", 0) == 0
                              and _pl.reading_producer(pdf) == "glyphlines")
                if "already read" not in g:
                    ran.append(("glyphlines", g))
                if not glyph_read:
                    lane_note += ("\n  The glyph reader gave no reading; the "
                                  "text-layer reader was used instead.")
        if glyph_read:
            ran.append(("model", _timed(
                "model", lambda: cmd_model(pdf, no_source=True))))
            # The decision's own sentence describes the route `model` takes
            # alone (text layer, plus the author's LaTeX for an e-print). It
            # is not the route that ran here, so the report says which did.
            if dec.underlay:
                # T-0153 — AND IT STILL MAY NOT CALL THIS DOCUMENT
                # BORN-DIGITAL. That is the 2026-11-02 incident pointed the
                # other way: `route` denying a layer `size` reported cost two
                # sessions a morning, and a reading that claims the author's
                # own glyphs when it read somebody's OCR would cost the next
                # one more. It is a scan, the layer is not ours, and there is
                # no maths in it.
                lane_note = (
                    f"{pdf.name}: a scan → read from its OCR UNDERLAY [free] — "
                    f"`glyphlines` read the characters already in the file, and "
                    f"the model, the Markdown and the inspector are built from "
                    f"that reading. It is somebody else's reading and it "
                    f"carries no mathematics; nothing was bought.")
                # ...AND THE LANE IS NAMED ONCE, BY WHOEVER OWNS THAT
                # SENTENCE. This used to append `For a reading of our own:
                # {dec.command}`, which the keyed acceptance run showed to be
                # wrong twice over: on a metered lane the clause below names
                # the same command again, and on the keyless lane
                # `dec.command` is `gemmaocr --geometry-only`, which is not a
                # reading of our own at all — it draws boxes and reads no
                # word.
                if dec.cost in ("free", "none"):
                    lane_note += (
                        f"\n  The lane's own pass was not run beside it: there "
                        f"is one lines.json per document and it is this "
                        f"reading. For its typed boxes instead, on a document "
                        f"you have not read: `{dec.command}`.")
            else:
                lane_note = (
                    f"{pdf.name}: born-digital → read by the glyph reader "
                    f"[free] — `glyphlines` read the page's own glyphs, "
                    f"and the model, the Markdown and the inspector are "
                    f"built from that reading. No OCR, nothing to pay."
                    f"\n  {_born_tools_line(pdf)}")
        else:
            ran.append(("model", _timed("model", lambda: cmd_model(pdf))))
        ran.append(("md", _timed("md", lambda: cmd_md(pdf))))
        if dec.cost not in ("free", "none"):
            # THE LANE WAS STILL NOT RUN, AND THE DOCUMENT STILL HAS A
            # READING. Both halves have to be said: `drill` never spends, so
            # the metered/paid lane is named with its exact command, but the
            # exit code may NOT be EXIT_LANE_NOT_RUN, whose own sentence is
            # "this document has no reading and no inspect.html". It has
            # both. The verdict sets the code, exactly as it does for the
            # same document on a keyless install — which is the invariant
            # worth having: the two machines agree.
            lane_note += (
                f"\n  The {dec.cost} lane was NOT RUN by `drill`, which never "
                f"spends — run `{dec.command}` when you want it. What you "
                f"have without it is the reading above, free.")
    else:
        lane_note += (f"\n  NOT RUN by `drill`: this lane costs money. Run the "
                      f"command above when you want it, then `pdfdrill drill` "
                      f"again — everything after it is free.")
        lane_not_run = True

    # Phase 4 — the geometry the reading could not give, and the inspector.
    # `--layout` is offline; without the detector it is a one-line note.
    tail: list[tuple[str, str]] = []
    # THE GATE WAS TESTED TOO EARLY. `drill`'s own summary promises "Ends with an
    # inspect.html you can open", unconditionally. On the GEOMETRY lane phase 3
    # runs `gemmaocr --geometry-only`, which writes a lines.json and NO model, so
    # `MODEL_BUILT` was absent here and the whole tail was skipped: exit 0, no
    # inspect.html, and a timing table with no `inspect` line at all. Measured on
    # a fresh 10-page scan (hilbert1902, keyless, no detector): 40.70 s spent and
    # nothing to open.
    #
    # The gate was also unnecessary, because `inspect` ENSURES the model itself.
    # Run standalone on exactly that state it built one (79 equations, 50
    # paragraphs) and wrote a 1.6 MB inspect.html with 133 elements over 10
    # pages. So the condition is not "a model exists" but "a READING exists" —
    # which is what distinguishes the geometry lane (lines.json on disk, no model
    # yet) from a paid lane that was named and deliberately not run (nothing on
    # disk, and an inspector of nothing is worse than the note that names the
    # command).
    _facts = Sidecar(pdf).facts
    _has_reading = MODEL_BUILT in _facts or _lines_json_path(pdf).is_file()
    if _has_reading:
        # THE CHEAP FUSION RUNS; THE 400 dpi DETECTOR PASS IS NAMED AND NOT RUN.
        # `drill` is the shallow entry point the SKILL promises — "always starts
        # shallow … and escalates only when the question demands it" — and it
        # was calling this with `layout=True`. Measured 2026-10-29 on 2016icpr
        # (6 pages, cold, installed entry point): `geometry --layout` 263.93 s,
        # 44 s/page, against 21.98 s for `profile`, the ONLY command the
        # manifest calls `slow`. In the same drill it was 116.88 s of 120.73 s —
        # 97% of the run — and on that document it placed nothing.
        #
        # What `drill` still needs is the pdftotext word-geometry fusion, which
        # is what stops the inspector showing a box-less page (the defect this
        # function was written for). The detector pass boxes only the objects
        # the text match could not place, so it is an escalation, and it is
        # reported the way a paid lane is: with the exact command.
        tail.append(("geometry", _timed("geometry",
                                        lambda: cmd_geometry(pdf))))
        # ... AND THE EXPENSIVE HALF ONLY WHERE IT WOULD CHANGE THE ANSWER.
        # "Escalates only when the question demands it" is not "never
        # escalates": a scan whose text match cannot place its objects needs
        # this pass, and that is the case `test_the_geometry_pass_is_asked_for
        # _the_detector` was written for. What it does not need is the pass run
        # over a born-digital paper whose every object is already boxed —
        # measured on 2016icpr, 0 candidates and "boxed 0 of 0" for 56.84 s.
        # `layoutgeom.candidate_count` is that question, asked for the price of
        # a walk over the model instead of a 400 dpi render per page.
        want, why = _layout_candidates(pdf)
        # A BORN-DIGITAL PAGE HAS ALREADY STATED ITS GEOMETRY. The candidate
        # count asks whether the text match placed every object, and on a
        # maths paper it never can: a display formula's printed form is not
        # its text, so every formula of a model built from the author's LaTeX
        # is a "candidate" — 85 of them (56 formulas) on 1404.4714v1. The pass
        # then re-finds from 400 dpi pixels, with a torch detector on the CPU,
        # what the glyph reader read from the PDF's own text layer a minute
        # earlier. Measured through `drill`, cold, on the owner's two 8-page
        # arXiv papers of 2026-11-26: 61 s of 120 s and 57 s of 83 s — 51 % and
        # 69 % of the run, on the papers whose source was available.
        #
        # So on that lane the pass is NAMED, not run, the way a paid lane is.
        # Where pixels are the only geometry — `source` (no text layer of its
        # own; LANES.md: "`geometry --layout` supplies the boxes"), an OCR
        # underlay, every scan lane — the rule above is unchanged.
        if (want and getattr(dec, "lane", "") == "born_digital"
                and not getattr(dec, "underlay", False)):
            want, why = 0, (
                f"this PDF carries its own text layer, and the glyph reader "
                f"has already placed every printed glyph; the detector would "
                f"re-find {want} object(s) from pixels that the page states.")
        if want:
            tail.append(("geometry --layout",
                         _timed("geometry --layout",
                                lambda: cmd_geometry(pdf, layout=True))))
        else:
            tail.append(("geometry --layout",
                         f"Not run: {why} The pass rasterizes every page at "
                         f"400 dpi and runs the layout detector over it — "
                         f"9.5 s/page measured, 12x the per-page cost of "
                         f"`profile`, the one command this manifest calls "
                         f"slow. To run it anyway: `pdfdrill geometry "
                         f"--layout {pdf.name}`."))
        if not no_inspect:
            tail.append(("inspect", _timed("inspect", lambda: cmd_inspect(pdf))))

    lines: list[str] = []
    if ran:
        lines.append("Drilled: " + ", ".join(n for n, _ in ran))
        for n, out in ran:
            lines.append(f"\n--- {n} ---\n{out}")
    if skipped:
        lines.append(f"\nSkipped (already done): {', '.join(skipped)}")
    lines.append(f"\n--- lane ---\n{lane_note}")
    for n, out in tail:
        lines.append(f"\n--- {n} ---\n{out}")
    lines.append("")
    lines.append(_timed("status", lambda: cmd_status(pdf)))
    lines.append(_format_timings(timings, pdf))
    if lane_not_run:
        lines.append(f"\n(exit {EXIT_LANE_NOT_RUN}: a lane was reported and not "
                     f"run, so this document has no reading and no "
                     f"inspect.html. Everything above it did run.)")
        return _with_verdict(Report("\n".join(lines), EXIT_LANE_NOT_RUN), pdf, md=True)
    # THE SAME PROMISE UNKEPT ONE LEVEL DOWN (rule 41). `drill` ends with an
    # inspect.html; `inspect` carries EXIT_LANE_NOT_RUN when that file has no
    # page images, which makes every box sit on a blank page. A caller should
    # not have to read the inspect section to find that out, any more than it
    # should have to read the lane note.
    insp = 0
    for _n, _o in tail:
        if _n == "inspect":
            insp = getattr(_o, "exit_code", 0)
    if insp:
        lines.append(f"\n(exit {insp}: the inspect.html was written without page "
                     f"images \u2014 see the inspect section above for the one fix. "
                     f"Everything else did run.)")
        return _with_verdict(Report("\n".join(lines), insp), pdf, md=True)
    return _with_verdict("\n".join(lines), pdf, md=True)


# `--full` wipes the SIDECAR. In the LEGACY layout that is a folder of its own
# (`<name>.pdf.drill/`) and `rmtree` was right. In the SELF-CONTAINED layout —
# `<stem>/<stem>.pdf`, which is EVERY document in the library and every document
# the autofolder has touched — `blob_dir` IS the folder holding the document, so
# `rmtree(blob_dir)` deleted the document itself. Measured: `drill --full
# victim/victim.pdf` left one file, `victim.drill.json`, exit 0, the only sign a
# mid-output "Model-lane read failed: File not found". A command whose job is to
# forget DERIVED state must never be able to destroy the input that cannot be
# re-derived — a licensed or personalised copy has no second download.
#
# Keeping is the safe error, so the keep-list errs that way: the document, and
# the author-source extensions a user may have PLACED in the folder (in the
# legacy layout these live beside the `.drill/` dir and `--full` never touched
# them; keeping them here is what makes the two layouts behave the same).
_FULL_KEEP_SUFFIXES = frozenset({
    ".tex", ".tgz", ".gz", ".bib", ".zip", ".sty", ".cls", ".bbl",
})


def _wipe_derived(blob_dir, pdf) -> None:
    """Remove pdfdrill's derived state from `blob_dir`, never the document."""
    import shutil
    from pathlib import Path as _P
    blob_dir = _P(blob_dir).resolve()
    doc = _P(pdf).resolve()
    # LEGACY: a dir of its own, the document is not inside it — wipe it whole.
    if doc.parent != blob_dir:
        shutil.rmtree(blob_dir)
        return
    # SELF-CONTAINED: the document lives here. Remove the derived entries only.
    for entry in list(blob_dir.iterdir()):
        if entry.resolve() == doc:
            continue
        if entry.is_file() and entry.suffix.lower() in _FULL_KEEP_SUFFIXES:
            continue
        try:
            shutil.rmtree(entry) if entry.is_dir() else entry.unlink()
        except OSError:
            pass                      # a wipe never fails the drill
    # The invariant, checked rather than assumed: the input survived.
    if not doc.is_file():
        raise RuntimeError(
            f"--full was about to lose the document ({doc}). Nothing further "
            f"was run. This is a bug — report it; the document is what cannot "
            f"be rebuilt.")


def _format_timings(timings, pdf) -> str:
    """One line per part, the total, and the per-page rate.

    The per-page rate is the only number that transfers: a 9-page paper and a
    576-page volume take wildly different totals through the same lane, and the
    question a sandbox run answers is which PART grows with the page count.
    Pages come from the sidecar probe, so this costs nothing.
    """
    if not timings:
        return ""
    total = sum(s for _n, s in timings)
    pages = 0
    try:
        from .sidecar import Sidecar as _S
        from . import probes as _p
        pages = int(_p.page_count(_S(pdf)) or 0)
    except Exception:                                        # noqa: BLE001
        pages = 0
    width = max(len(n) for n, _s in timings)
    out = ["", "--- timing ---"]
    for name, secs in timings:
        share = (secs / total * 100) if total > 0 else 0.0
        out.append(f"  {name.ljust(width)}  {secs:8.2f} s  {share:4.0f}%")
    out.append(f"  {'TOTAL'.ljust(width)}  {total:8.2f} s")
    if pages:
        out.append(f"  {'per page'.ljust(width)}  {total / pages:8.2f} s  "
                   f"({pages} page(s))")
    return "\n".join(out)


def _print_help():
    # Primary: the help body GENERATED from the canonical commands.yaml manifest
    # (`tools/skillsync.py render-help`), so --help can never drift from the
    # command surface again. Falls back to the hand-written text below when the
    # generated file isn't present (e.g. a partial checkout).
    _gen = Path(__file__).with_name("_help_generated.txt")
    if _gen.exists():
        print(_gen.read_text().rstrip())
        return
    print("""pdfdrill — portable PDF drill-down toolkit

Input: <pdf> may be a local path OR an https URL from a known host. arXiv URLs/ids
(https://arxiv.org/abs/<id>, /pdf/<id>, or a bare 2510.11170v2) download the PDF
once (cached) and unlock the FREE routes — `abstract` reads the abs page and
`latex` downloads the e-print .tgz (gold equations), so MathPix is skipped by
default (use `mathpix --force` to override).

Introspection (fast, no extraction):
  pdfdrill size <pdf>          File size, page count, producer
  pdfdrill pdfinfo <pdf>       Full PdfInfo struct (title/author/dates/flags)
  pdfdrill bibtex <pdf>        Derived BibTeX record
  pdfdrill links <pdf>         FAST external URLs via pdfinfo -url (~50ms); flags code/data hosts
  pdfdrill urls <pdf>          URL annotations with anchor text (heavier; pdfplumber)
  pdfdrill dests <pdf>         Named destinations: theorems, equations, sections
  pdfdrill fonts_layer <pdf>   Structured per-font records (pdffonts)
  pdfdrill images <pdf>        Image rectangles + metadata (pdfplumber + pdfimages -list)
  pdfdrill tsv <pdf>           Word-level bounding boxes (pdftotext -tsv; --ocr forces tesseract)
  pdfdrill render <pdf>        Render the built markdown to PDF (pandoc + lualatex)
  pdfdrill rasterize <pdf>     Rasterize page(s) to PNG/JPEG for visual inspection (Ghostscript, the only rasterizer) → sidecar; --pages N|N-M|all --dpi. Read the images to see charts/equations/layout
  pdfdrill attachments <pdf>   List embedded file attachments (pdfdetach + pypdf); --extract saves them to the sidecar. Surfaces embedded spreadsheets/data invisible to text/MathPix
  pdfdrill formfields <pdf>    Read interactive AcroForm field values (pypdf get_fields): name/value/type/options. For government/Formulare PDFs
  pdfdrill extractimages <pdf> Extract embedded raster image BYTES to files (pdfimages -png); --pages N-M --all-formats. Vector charts excluded (use rasterize)
  pdfdrill tables <pdf>        Extract tables KEYLESS offline (pdfplumber extract_tables) → tables.json + tables.md; --pages N-M
  pdfdrill mathpix <pdf>       Download MathPix OCR (lines.json, md, tex.zip); --force re-uploads
  pdfdrill ocr <pdf>           MathPix-free OCR: tesseract → MathPix-compatible lines.json (--lang eng+equ, --ppi N). Plain text only (no LaTeX/CDN)
  pdfdrill continuity <pdf>    Full-page OCR of the MARGINS → page-sequence markers (Seite N von M / Fortsetzung) MathPix's content crop drops; attaches seq to Page objects
  pdfdrill pageside <pdf>     Classify each page recto/verso (book left/right) from page-number parity+position + side-note column asymmetry + sequence alternation; attaches page_side to model Pages (column roles flip with the side)
  pdfdrill entities <pdf>      Commercial entities per page: IBAN (mod-97 validated + BLZ/Konto/bank), BIC, German address, Steuer-/Kassen-/Aktenzeichen. Zero external tools
  pdfdrill segment <pdf>       Partition a scanned bundle into ordered documents (by sender/identifier + continuity number); flags duplicate copies
  pdfdrill elements <pdf>      Find layout elements (postal address / BOM line) via the geometric-attention GNN over tesseract word boxes → content-addressed tiddlers (--model M.npz)
  pdfdrill semantic <pdf>      Build the semantic graph (CSP): extractors become sensors emitting evidence; entities (Company/Person/BankAccount) accumulate it. --store graph.json accumulates ACROSS documents
  pdfdrill fontid <pdf>        VISUAL font id for scanned/OCR input (no font layer): WORD crops → torch-free ONNX font-classify → vote WITHIN each OCR block, so font is reported per text FIELD (heading/body/fine-print), not one doc vote. Per-field confidence; weak on scanned generic sans. --limit 12 --ppi 200
  pdfdrill spellqc <pdf>       Dictionary-assisted de-hyphenation QC (hunspell via spylls→enchant→.dic-set, on-demand per language): join/keep/REVIEW each line-break hyphen. Surfaces OCR fragments to fix
  pdfdrill stex <pdf>          Project the semantic graph to enriched LaTeX: acronyms/glossary/Table-of-Symbols/index (--compile runs lualatex), or sTeX smodule/symdecl/symref (--stex). Needs `semantic` first
  pdfdrill scikgtex <pdf>      Project to SciKGTeX-annotated LaTeX → compiled PDF carries ORKG contribution metadata (title/authors/field + research-problem/method/result roles + numeric facts + bib-DOI links) as XMP/RDF. --compile (lualatex + vendored scikgtex)
  pdfdrill qr <pdf>            Scan QR codes & barcodes (zxing-cpp): GiroCode/EPC payment QR (creditor/IBAN/amount/reference) + Data Matrix franking marks — confirmation data outside the text layer. --dpi 300 --formats QRCode,DataMatrix
  pdfdrill ordered <pdf>       Segment an ORDERED scan stack into documents (gap scoring + DataMatrix tracking codes → 2-level mailing/letter-enclosure). Commercial provenance (publisher=sender, receiver). --threshold 0.5. (Shuffled bundle → use `segment`)
  pdfdrill autosegment <pdf>   AUTO-PICK ordered vs shuffled: contiguous per-sender runs → `ordered` (gap scorer); interleaved → `segment` (signature grouping). Then runs the right one
  pdfdrill selftest <pdf|dir>  DIAGNOSTIC GRID: run the command battery across a PDF (or every PDF in a folder), log OK/⊘-n/a/✗-ERROR + the actual result per command → selftest.log. --full adds entities/elements/semantic
  pdfdrill model <pdf>         Build unified docmodel from lines.json (auto-chains mathpix, falls back to tesseract ocr if no MathPix); --bibkey KEY sets the tiddler prefix (persisted)
  pdfdrill compare <pdf>       LaTeX | KaTeX | MathPix-image comparison HTML (auto-chains model)
  pdfdrill report <pdf>        Full inline+display math report (formula-report.html). --scale N scales each KaTeX render to the CDN image height (1.0=same, 2.0=200%); --embed
  pdfdrill latex <pdf>         Ingest author .tex/.tgz as a `tex` provenance (original+expanded LaTeX); --tex <path>
  pdfdrill latexbook <book.tex> Source-only model + TikZ/table SVGs + KaTeX formula report from LaTeX (no PDF/MathPix); --no-svg to skip rendering
  pdfdrill markdown <md>      Build a source-only model from LLM-summary Markdown (yt2tw route): sections/paragraphs/math/lists + cite{} commands linked to the gold ```bibtex appendix (or the numbered References list). --bibkey K
  pdfdrill identifiers <pdf>  Front-matter scan (scoped by the booktoc offset): checksum-valid ISBN/ISSN/DOI/arXiv + German ids + ALL-CAPS named-entity candidates (publisher/author)
  pdfdrill booktoc <pdf>      Greppable TOC with printed→PDF page alignment (front-matter offset from title↔section matches): grep a chapter/section name → its PDF page
  pdfdrill gaps <pdf|md>      Report MISSING information (cohomology-as-linter): acronyms used but never expanded, undeclared math symbols, novelty claims without citations, unmatched in-text citations
  pdfdrill llmtext <pdf|md>   Flat LLM dump: per unit the tiddler title + paragraph text / formula latex, document order, units split on double line breaks + separated by --delimiter (default %%%%); empty formulas skipped
  pdfdrill clean <pdf|md>     Strip MathPix LaTeX residuals from the model: a leading section* command merged into a paragraph -> the title alone + kind/refnum fields (so semantic analysis sees plain text)
  pdfdrill locate <pdf>       Locate embedded images on their pages (canonical pt/top-left coords + normalized [0,1] + PDF object number), detect full-page/template images, and COMPARE to MathPix regions (IoU) incl. MathPix-only figures
  pdfdrill rulebook <pdf|md>  Claims/definitions -> kitems (fixpoint, evidence spans) -> rulebook.md: one supported/accepted statement per line with a [->k:hash] drill-down anchor + kitem tiddlers
  pdfdrill svg <pdf|tex>       Render TikZ diagrams + tables to SVG via latex->dvisvgm (KaTeX can't); embeds in the report
  pdfdrill folder <dir>        Build the full structure for every PDF in <dir> from existing
                               .lines.json/.bib/.md — runs all levels, NO MathPix/Perplexity calls
  pdfdrill snip <pdf>          OCR each equation crop via MathPix Snip (/v3/text) → competing column; --limit N
  pdfdrill snip <pdf> --image <path|url>            Deliver+OCR ANY special image (not just equations)
  pdfdrill snip <pdf> --page N --rect x0,y0,x1,y1   Rasterize+deliver a region crop (PNG to Read) + OCR it; the crop is delivered even if OCR is unavailable
  pdfdrill candidates <pdf>    Export equation crops as a manifest for an LLM to read; --provider P --limit N
  pdfdrill ingest <pdf> <json> Attach externally-produced {eq_id,latex} candidates as a provenance column; --provider P
  pdfdrill vision <pdf>        GPT-4o vision reads every MathPix CDN crop (incl. table-cell images) → math/TikZ/gnuplot/table as the `openai` provenance; --limit N (needs OPENAI_API_KEY)
  pdfdrill embedimages <pdf>   Lift pdfimages + pdfplumber image rects into the model as EmbeddedImage nodes (pixel size/encoding/ppi + page rect), fused onto MathPix crops they contain
  pdfdrill geometry <pdf>      Fuse pdftotext -tsv layout (indent/margins) onto the model — substrate for block detection
  pdfdrill tiddlers <pdf>      Emit a TiddlyWiki JSON tiddler array (latex/displayMode/canonical_uri/width/height) for quick inspection; --bibkey KEY sets the title prefix + filename. Diagram SVGs inline by default; --embed-svg=false writes them to .drill/svg/<title>.svg and references via _canonical_uri (leaner store)
  pdfdrill translate <pdf>     DeepL-translate the document IN PLACE (--to EN-US --from RU): writes the changed tiddler file (translated text field) AND a bi-layer Markdown <bibkey>.md (translation + hidden source, CSS toggle); original kept under <field>_source (needs DEEPL_API_KEY)
  pdfdrill lists <pdf>         Nest flat ListItems into recursive List blocks using fused indentation (auto-chains geometry)
  pdfdrill algorithms <pdf>    Reconstruct Algorithm blocks from MathPix pseudocode lines (caption + indented steps)
  pdfdrill annotate <pdf>      Promote hyperlink annotations into the model as first-class Link nodes (uri + rect Region)
  pdfdrill score <pdf>         Score equations by cross-provenance agreement + snip confidence; flags review candidates
  pdfdrill nlp <pdf>           Stanza NLP over prose (POS/lemma/dependency + NER → props['nlp']); --limit N --pages N --types T,T  (optional [nlp] extra)
  pdfdrill escalate <pdf>      Phase-3: export flagged equations for a second LLM reading; --limit N
  pdfdrill relearn <pdf>       Phase-3: re-score after ingest; report resolved vs still-flagged
  pdfdrill eqnums <pdf>        Fuse equation numbers ("(N)") from margin geometry for ||FO/||FREF transclusion
  pdfdrill bibliography <pdf>  Parse the References section into Reference nodes (citekey/author/year/text)
  pdfdrill bibsource <pdf>     Ingest the author's GOLD bibliography (--bbl file.bbl + --bib file.bib): alpha label↔citekey↔fields, links in-text citations by label. No API.
  pdfdrill bibfetch <pdf>      Enrich References with full BibTeX via Perplexity SONAR; --limit N (needs PERPLEXITY_API_KEY)
  pdfdrill toc <pdf>           Table of contents
  pdfdrill abstract <pdf>      Abstract from first pages
  pdfdrill fonts <pdf>         Font analysis, math font detection
  pdfdrill status <pdf>        What is already known
  pdfdrill doctor              Requirement check: system tools (poppler/tesseract/LaTeX+dvisvgm), Python deps, API keys + the apt-get fix line

Extraction:
  pdfdrill md <pdf>            Full Markdown with math transclusions
  pdfdrill page <pdf> <n>      Single page text extraction

Query:
  pdfdrill fetch <pdf> md      Retrieve stored Markdown
  pdfdrill fetch <pdf> md --section 3   Specific section
  pdfdrill fetch <pdf> abstract

Planning & automation:
  pdfdrill plan <pdf> "question"   Show what steps are needed
  pdfdrill drill <pdf>             Full auto-drill

State persists in <pdf>.drill.json next to the PDF file.
Each command returns prose ready for LLM consumption.""")


def _do_skill(args):
    """pdfdrill skill --emit DIR | --json | --check  (read-only; bundled SKILL folder)"""
    from .skill_cmd import run
    return run(args)


def _do_steps(args):
    """pdfdrill steps <cmd> <pdf|md> — show the prerequisite chain for a command
    (what's already done, what `--ensure` would auto-run first)."""
    from . import planner
    if len(args) < 2:
        raise ValueError("usage: pdfdrill steps <cmd> <pdf>")
    return planner.describe(args[0], _drilled(args[1:]))


def _do_remath(args):
    """pdfdrill remath <pdf> [--pages N|N-M|all] [--force] — rebuild MathPix-quality
    Markdown (LaTeX math) from rendered pages via Claude delegation (keyless)."""
    from .commands import cmd_remath
    pages_s, rest = _opt(args, "--pages")
    rest = [a for a in rest if a != "--force"]
    pages = None
    if pages_s and pages_s.lower() != "all":
        if "-" in pages_s:
            a, b = pages_s.split("-", 1); pages = list(range(int(a), int(b) + 1))
        else:
            pages = [int(pages_s)]
    return cmd_remath(_pdf(rest), pages=pages, force="--force" in args)


def _do_retrieve(args):
    """pdfdrill retrieve <pdf|md> "<question>" [--k N] [--json] — top-k relevant
    units as grounded context (the chat-proxy question transformation)."""
    from .commands import cmd_retrieve
    k, rest = _opt(args, "--k")
    as_json = "--json" in rest
    rest = [a for a in rest if a != "--json"]
    if len(rest) < 2:
        raise ValueError('usage: pdfdrill retrieve <pdf> "<question>" [--k N] [--json]')
    return cmd_retrieve(_drilled(rest[:1]), rest[1], k=int(k) if k else 8,
                        as_json=as_json)


def _do_reconcile(args):
    """pdfdrill reconcile <pdf> [--mathpix LINES.json] [--adopt-all] — dual-route:
    keep pdfminer structure+geometry, correct math with MathPix (region-matched)."""
    from .commands import cmd_reconcile
    mathpix, args = _opt(args, "--mathpix")
    adopt_all = "--adopt-all" in args
    args = [a for a in args if a != "--adopt-all"]
    return cmd_reconcile(_pdf(args), mathpix=mathpix, adopt_all=adopt_all)


def _do_occurrences(args):
    """pdfdrill occurrences <pdf> [--type Equation,Table,…] — per-element region
    list (page+bbox+title) for external image-enrichment tools."""
    from .commands import cmd_occurrences
    types, args = _opt(args, "--type")
    return cmd_occurrences(_drilled(args[:1]), types=types)


def _do_texlines(args):
    """pdfdrill texlines <pdf> [--pages N-M] [--keep-build] - a lines.json whose every character is
    checked against the author's LaTeX, recompiled with TeX's box dump and SyncTeX."""
    from .texlines import cmd_texlines
    pages, args = _opt(args, "--pages")
    keep = "--keep-build" in args
    args = [a for a in args if a != "--keep-build"]
    return cmd_texlines(_drilled(args[:1]), pages=pages, keep_build=keep)


def _do_texfigures(args):
    """pdfdrill texfigures <pdf> [--json] [--unresolved] — every
    \\includegraphics in the author's own sources (298)."""
    from .commands import cmd_texfigures
    js = "--json" in args
    un = "--unresolved" in args
    args = [a for a in args if a not in ("--json", "--unresolved")]
    return cmd_texfigures(_drilled(args[:1]), json_out=js, unresolved=un)


def _do_figpairs(args):
    """pdfdrill figpairs <pdf> [--json] — harvest the hand-edited figure
    pairings out of report.tex into <stem>.figpairs.json (340)."""
    from .commands import cmd_figpairs
    js = "--json" in args
    args = [a for a in args if a != "--json"]
    return cmd_figpairs(_drilled(args[:1]), json_out=js)


def _do_regionink(args):
    """pdfdrill regionink <pdf> [--force] — measure the report's Rendered and
    Scan image columns with inkdrill into report.regions.ink.json."""
    from .commands import cmd_regionink
    force = "--force" in args
    args = [a for a in args if a != "--force"]
    return cmd_regionink(_drilled(args[:1]), force=force)


def _do_marks(args):
    """pdfdrill marks <pdf> [--bibkey K] [--key K] [--build]
    [--marks-root DIR] [--library DIR] — 673: run inkdrill's
    tools/formulamarks.py marks for this document, validate what comes
    back (refused / reading_changed surfaced, never buried), write
    marks.json beside the document. --key bypasses the folder-name/
    bibkey resolution (use it when both match and disagree — this
    refuses rather than guess); --build also draws the marks onto the
    evidence PDF's formula kind only (`pdfdrill evidence --kind formula
    --marks`) in the same call."""
    from .commands import cmd_marks
    bibkey, args = _opt(args, "--bibkey")
    key, args = _opt(args, "--key")
    mroot, args = _opt(args, "--marks-root")
    library, args = _opt(args, "--library")
    build = "--build" in args
    args = [a for a in args if a != "--build"]
    return cmd_marks(_drilled(args[:1]), bibkey=bibkey, key=key, build=build,
                     marks_root=mroot, library=library)


def _do_equations(args):
    """pdfdrill equations <pdf> [--force] — write <stem>.equations.json: one
    row per equation with its LaTeX, crop region and completeness. 865: this
    file existed and was written only by `pdf2mmd.py main()`, which has had no
    CLI route since 835 — so the artefact every equation list is built from was
    invisible to the planner and present for 20 documents of 1,699 with a
    model. It does NOT rewrite the reading."""
    from .commands import cmd_equations
    force = "--force" in args
    glyphs = "--glyphs" in args
    args = [a for a in args if a not in ("--force", "--glyphs")]
    return cmd_equations(_drilled(args[:1]), force=force, glyphs=glyphs)


def _do_eqlist(args):
    """pdfdrill eqlist [--library DIR] [--out DIR] [--name N] [--kind K]
    [--per-document N] [--documents N] [--only A,B] [--seed N] [--verify] —
    865: build an equation LIST across documents (document, equation no, page
    rectangle/crop link, LaTeX) for the binary-generated PDFs in a library.
    The subject is the list, not a document. --verify re-hashes every input the
    list names and reports what moved."""
    from .commands import cmd_eqlist
    library, args = _opt(args, "--library")
    out, args = _opt(args, "--out")
    name, args = _opt(args, "--name")
    kind, args = _opt(args, "--kind")
    per, args = _opt(args, "--per-document")
    docs, args = _opt(args, "--documents")
    only, args = _opt(args, "--only")
    seed, args = _opt(args, "--seed")
    verify = "--verify" in args
    return cmd_eqlist(Path(library) if library else None,
                      out=Path(out) if out else None,
                      name=name or "eqlist", kind=kind,
                      per_document=int(per) if per else None,
                      documents=int(docs) if docs else None,
                      only=only, seed=int(seed) if seed else 11,
                      verify=verify)


def _do_eqreport(args):
    """pdfdrill eqreport [--library DIR] [--out DIR] [--name N] [--no-crops]
    [--reuse-crops] [--volume-rows N] [--paper a3|a4] [--portrait] [--dpi N]
    [--compile] — 865:
    the report whose
    subject is a LIST. Writes <name>.table.tex and <name>.marks-request.json
    beside the list; takes no document lock because it writes into no document
    folder."""
    from .commands import cmd_eqreport
    library, args = _opt(args, "--library")
    out, args = _opt(args, "--out")
    name, args = _opt(args, "--name")
    paper, args = _opt(args, "--paper")
    dpi, args = _opt(args, "--dpi")
    sample, args = _opt(args, "--sample")
    volrows, args = _opt(args, "--volume-rows")
    no_crops = "--no-crops" in args
    reuse_crops = "--reuse-crops" in args
    compare = "--compare" in args
    keep_unrend = "--keep-unrenderable" in args
    portrait = "--portrait" in args
    comp = "--compile" in args
    csvout = "--csv" in args
    return cmd_eqreport(Path(library) if library else None,
                        name=name or "eqlist",
                        out=Path(out) if out else None,
                        no_crops=no_crops, paper=paper or "a3",
                        portrait=portrait, dpi=int(dpi) if dpi else 400,
                        compile=comp, csv=csvout,
                        reuse_crops=reuse_crops,
                        volume_rows=int(volrows) if volrows else 0,
                        compare=compare, keep_unrenderable=keep_unrend,
                        sample=int(sample) if sample else 0)


def _do_conformance(args):
    """pdfdrill conformance [<pdf>] [--library DIR] [--all] — 879 Phase 0: how
    far our lines.json is from MathPix's vocabulary, per line type and per
    line field, on every document for which we hold a MathPix reading. Builds
    our reading IN MEMORY; writes nothing."""
    from .commands import cmd_conformance
    library, args = _opt(args, "--library")
    all_docs = "--all" in args
    args = [a for a in args if a != "--all"]
    pdf = _drilled(args[:1]) if args[:1] else None
    return cmd_conformance(pdf, library=Path(library) if library else None,
                           all_docs=all_docs)


def _do_rename(args):
    """pdfdrill rename <pdf> <newname> [--bibkey K] [--dry-run] — rename a
    drilled FOLDER (and optionally its bibkey namespace) without a rebuild."""
    from .commands import cmd_rename
    bibkey, args = _opt(args, "--bibkey")
    dry = "--dry-run" in args
    args = [a for a in args if a != "--dry-run"]
    pdf = _drilled(args[:1])
    name = args[1] if len(args) > 1 else ""
    return cmd_rename(pdf, name=name, bibkey=bibkey, dry_run=dry)


def _do_okf(args):
    """pdfdrill okf <pdf> [--out DIR] [--bibkey K] — project the docmodel into an
    OKF (Open Knowledge Format) bundle (Markdown-with-frontmatter, one file/unit)."""
    from .commands import cmd_okf
    out, args = _opt(args, "--out")
    bibkey, args = _opt(args, "--bibkey")
    semantic = "--semantic" in args
    args = [a for a in args if a != "--semantic"]
    return cmd_okf(_drilled(args[:1]), out=out, bibkey=bibkey, semantic=semantic)


def _do_fontspans(args):
    """pdfdrill fontspans <pdf> [--pages P] — the pdfminer leg: recover the local
    formatting MathPix flattens (bold headings, bold/italic key terms, small
    footnotes) from the born-digital glyph layer; writes <bibkey>.fontspans.json
    and attaches per-page emphasis onto Page objects."""
    from .commands import cmd_fontspans
    pages, args = _opt(args, "--pages")
    return cmd_fontspans(_pdf(args), pages=pages)


def _do_repoinit(args):
    """pdfdrill repoinit <dir> [--username U] [--title T] — scaffold a GitHub-repo
    TiddlyWiki document-set layout (tiddlywiki.info, package.json, .gitignore,
    .nojekyll, pdfdrill-repo.json, tiddlers/, files/)."""
    from .repo_publish import cmd_repoinit
    username, args = _opt(args, "--username")
    title, args = _opt(args, "--title")
    return cmd_repoinit(args[0], username=username, title=title)


def _do_publish(args):
    """pdfdrill publish <dir> <pdf>… [--username U] [--title T] — export each
    drilled doc's tiddlers into <dir>/tiddlers/<bibkey>/, copy PDFs into
    <dir>/files/, refresh the Documents landing + pdfdrill-repo.json. Auto-scaffolds."""
    from .repo_publish import cmd_publish
    username, args = _opt(args, "--username")
    title, args = _opt(args, "--title")
    return cmd_publish(args[0], args[1:], username=username, title=title)


def _do_merge(args):
    """pdfdrill merge <pdf> [--tex PATH] — merge gold LaTeX prose onto the MathPix
    layout: MathPix fixes paragraph boundaries+regions, LaTeX supplies the text
    (LaTeX always wins; OCR kept as text_source)."""
    from .commands import cmd_merge
    tex, args = _opt(args, "--tex")
    return cmd_merge(_pdf(args), tex=tex)


def _do_context(args):
    """pdfdrill context <pdf> ["query"] [--type T,T] [--concept X] [--section S]
    [--k N] [--max-tokens N] [--aspect A] [--out FILE] — project the docmodel into
    an LLM context (structural RAG)."""
    from .commands import cmd_context
    types, args = _opt(args, "--type")
    concept, args = _opt(args, "--concept")
    section, args = _opt(args, "--section")
    k, args = _opt(args, "--k")
    max_tokens, args = _opt(args, "--max-tokens")
    aspect, args = _opt(args, "--aspect")
    out, args = _opt(args, "--out")
    if not args:
        raise ValueError('usage: pdfdrill context <pdf> ["query"] [--type …] '
                         '[--concept …] [--section …] [--max-tokens N] [--out F]')
    query = args[1] if len(args) > 1 else ""
    return cmd_context(_drilled(args[:1]), query, types=types, concept=concept,
                       section=section, k=int(k) if k else None,
                       max_tokens=int(max_tokens) if max_tokens else None,
                       aspect=aspect or "structural", out=out)


def _do_combine(args):
    """pdfdrill combine <doc> <doc> [...] --out FILE [--force] — merge several
    drilled docs into one combined store for multi-document chat/retrieve."""
    from .commands import cmd_combine
    out, rest = _opt(args, "--out")
    force = "--force" in rest
    rest = [a for a in rest if a != "--force"]
    if not out:
        raise ValueError('usage: pdfdrill combine <doc> <doc> … --out FILE [--force]')
    if not rest:
        raise ValueError("combine needs at least one input document.")
    pdfs = [_drilled([a]) for a in rest]
    return cmd_combine(Path(out), pdfs, force=force)


def _do_chatlog(args):
    """pdfdrill chatlog <pdf|md> --question Q --answer A [--units id,id] [--model M]
    [--verdict correct|wrong] — store one Q&A turn (transcript + answer kitem in
    the semantic graph); --verdict feeds the ask-precision calibration tally."""
    from .commands import cmd_chatlog
    q, rest = _opt(args, "--question")
    a, rest = _opt(rest, "--answer")
    units, rest = _opt(rest, "--units")
    model, rest = _opt(rest, "--model")
    verdict, rest = _opt(rest, "--verdict")
    if not rest or q is None or a is None:
        raise ValueError('usage: pdfdrill chatlog <pdf> --question Q --answer A '
                         '[--units id,id] [--model M] [--verdict correct|wrong]')
    return cmd_chatlog(_drilled(rest), q, a, units=units or "", model=model or "",
                       verdict=verdict)


# Module-level command table — the single dispatch surface, also read by
# `pdfdrill skill --check` and the skill-sync drift gate (manifest <-> HANDLERS).
HANDLERS = {
        "doctor": _do_doctor,
        "acceptance": _do_acceptance,
        "config": _do_config,
        "preflight": _do_preflight,
        "make": _do_make,
        "relocate": _do_relocate,
        "artifacts": _do_artifacts,
        "size": _do_size,
        "route": _do_route,
        "ls": _do_ls,
        "corrections": _do_corrections,
        "abstract": _do_abstract,
        "toc": _do_toc,
        "fonts": _do_fonts,
        "glyphlines": _do_glyphlines,
        "mergesource": _do_mergesource,
        "glyphscan": _do_glyphscan,
        "profile": _do_profile,
        "members": _do_members,
        "memberprofile": _do_memberprofile,
        "unpack": _do_unpack,
        "docs": _do_docs,
        "breport": _do_breport,
        "evidence": _do_evidence,
        "residuals": _do_residuals,
        "generations": _do_generations,
        "formulas": _do_formulas,
        "expandmath": _do_expandmath,
        "speak": _do_speak,
        "spoken": _do_spoken,
        "sre": _do_sre,
        "status": _do_status,
        "corpusstatus": _do_corpusstatus,
        "provenance": _do_provenance,
        "md": _do_md,
        "structmd": _do_structmd,
        "page": _do_page,
        "fetch": _do_fetch,
        "plan": _do_plan,
        "drill": _do_drill,
        "pdfinfo": _do_pdfinfo,
        "bibtex": _do_bibtex,
        "urls": _do_urls,
        "links": _do_links,
        "dests": _do_dests,
        "fonts_layer": _do_fonts_layer,
        "images": _do_images,
        "tsv": _do_tsv,
        "render": _do_render,
        "mathpix": _do_mathpix,
        "gemmaocr": _do_gemmaocr,
        "yololayout": _do_yololayout,
        "linescmp": _do_linescmp,
        "mdcheck": _do_mdcheck,
        "spend": _do_spend,
        "ocr": _do_ocr,
        "continuity": _do_continuity,
        "pageside": _do_pageside,
        "entities": _do_entities,
        "segment": _do_segment,
        "elements": _do_elements,
        "semantic": _do_semantic,
        "qr": _do_qr,
        "fontid": _do_fontid,
        "spellqc": _do_spellqc,
        "ordered": _do_ordered,
        "autosegment": _do_autosegment,
        "selftest": _do_selftest,
        "rasterize": _do_rasterize,
        "attachments": _do_attachments,
        "formfields": _do_formfields,
        "extractimages": _do_extractimages,
        "tables": _do_tables,
        "eqblobs": _do_eqblobs,
        "model": _do_model,
        "compare": _do_compare,
        "snip": _do_snip,
        "zbmath": _do_zbmath,
        "zbscore": _do_zbscore,
        "zbbeside": _do_zbbeside,
        "candidates": _do_candidates,
        "ingest": _do_ingest,
        "vision": _do_vision,
        "llm": _do_llm,
        "embedimages": _do_embedimages,
        "geometry": _do_geometry,
        "tiddlers": _do_tiddlers,
        "translate": _do_translate,
        "lists": _do_lists,
        "algorithms": _do_algorithms,
        "annotate": _do_annotate,
        "score": _do_score,
        "nlp": _do_nlp,
        "escalate": _do_escalate,
        "relearn": _do_relearn,
        "eqnums": _do_eqnums,
        "readme": _do_readme,
        "adopttranslation": _do_adopttranslation,
        "bibliography": _do_bibliography,
        "bibsource": _do_bibsource,
        "bibfetch": _do_bibfetch,
        "citedrill": _do_citedrill,
        "report": _do_report,
        "reporttex": _do_reporttex,
        "tailsplit": _do_tailsplit,
        "latexnorm": _do_latexnorm,
        "trailingpunct": _do_trailingpunct,
        "modeldiff": _do_modeldiff,
        "refine": _do_refine,
        "inkjudge": _do_inkjudge,
        "inkreport": _do_inkreport,
        "publishready": _do_publishready,
        "inkconvert": _do_inkconvert,
        "handover": _do_handover,
        "crossref": _do_crossref,
        "cdncrops": _do_cdncrops,
        "standalone": _do_standalone,
        "distill": _do_distill,
        "inspect": _do_inspect,
        "folder": _do_folder,
        "latex": _do_latex,
        "beamer": _do_beamer,
        "bracketrepair": _do_bracketrepair,
        "injectlatex": _do_injectlatex,
        "injecttiddlers": _do_injecttiddlers,
        "latexbook": _do_latexbook,
        "markdown": _do_markdown,
        "identifiers": _do_identifiers,
        "booktoc": _do_booktoc,
        "gaps": _do_gaps,
        "conserve": _do_conserve,
        "llmtext": _do_llmtext,
        "mathcheck": _do_mathcheck,
        "quantities": _do_quantities,
        "ask": _do_ask,
        "mathir": _do_mathir,
        "enhance": _do_enhance,
        "conclusion": _do_conclusion,
        "docos": _do_docos,
        "scan": _do_scan,
        "visionocr": _do_visionocr,
        "classify": _do_classify,
        "clean": _do_clean,
        "inkcoverage": _do_inkcoverage,
        "inktree": _do_inktree,
        "inktables": _do_inktables,
        "locate": _do_locate,
        "rulebook": _do_rulebook,
        "svg": _do_svg,
        "stex": _do_stex,
        "lean": _do_lean,
        "pyramid": _do_pyramid,
        "imageserve": _do_imageserve,
        "scikgtex": _do_scikgtex,
        "skill": _do_skill,
        "steps": _do_steps,
        "retrieve": _do_retrieve,
        "okf": _do_okf,
        "rename": _do_rename,
        "regionink": _do_regionink,
        "marks": _do_marks,
        "conformance": _do_conformance,
        "equations": _do_equations,
        "eqlist": _do_eqlist,
        "eqreport": _do_eqreport,
        "figpairs": _do_figpairs,
        "texfigures": _do_texfigures,
        "texlines": _do_texlines,
        "occurrences": _do_occurrences,
        "context": _do_context,
        "merge": _do_merge,
        "fontspans": _do_fontspans,
        "repoinit": _do_repoinit,
        "publish": _do_publish,
        "reconcile": _do_reconcile,
        "combine": _do_combine,
        "chatlog": _do_chatlog,
        "remath": _do_remath,
    }
