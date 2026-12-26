# QUICKSTART — pdfdrill in 60 seconds

A complete keyless workflow: install → drill an arXiv paper → inspect the math →
open the results. Everything below is copy-pasteable and needs **no API key**.

## Install

```bash
git clone https://github.com/WulfKolbe/pdfdrill.git && cd pdfdrill
bash bootstrap.sh          # system deps via apt-get (poppler, ghostscript,
                           #   LaTeX+dvisvgm, libvips) — installs only
                           #   what's missing, then runs the requirement check
pip install -e .           # puts the `pdfdrill` command on PATH
pdfdrill doctor            # confirm: present/missing tools + Python deps + keys
```

Not on Debian/Ubuntu? `bootstrap.sh` prints the exact packages; install the
equivalents, then `pip install -e .`.

## The build commands and the preflight gate

`size`, `route` and `doctor` answer immediately. **Every build/extract command —
`model`, `report`, `inspect`, `md`, `drill`, … — is blocked for a script or an
agent**, because pdfdrill output looks authoritative and is silently wrong when it
is used without the usage rules. A person typing at a terminal is not gated.

```bash
pdfdrill preflight                            # prints the rules and where the SKILL is
PDFDRILL_NO_PREFLIGHT=1 pdfdrill model x.pdf  # automation that has read them; it says so in its report
```

`pdfdrill preflight --ack <TOKEN>` unlocks non-interactive callers for 24 hours
with the OWNER's token. The owner sets it once with `pdfdrill preflight
--set-token`, typed at a terminal without echo; only its sha256 is stored. It is
in no file, and an agent never acks (owner, 2026-12-26: the token used to be a
checksum printed at the end of the SKILL, so every reader of the file could ack).

## Running pdfdrill from a CLI session or on another machine

The usual case (owner, 2026-12-26): a CLI session, often on another machine,
runs the commands and nobody sits at its terminal. Then:

```bash
export PDFDRILL_NO_PREFLIGHT=1     # the session has read the rules
pdfdrill acceptance                # or any build command
```

- Name `PDFDRILL_NO_PREFLIGHT=1` in the report of every result it produced
  (`pdfdrill acceptance` prints it in its own header).
- No token is involved: never `--ack`, never `--set-token`, no marker file.
- Without the variable a non-interactive build command exits 2, blocked by the
  gate, and `pdfdrill acceptance` reports those lines as NOT RUN (exit 3).

## Drill a paper (keyless — arXiv gold LaTeX, no OCR, no key)

You pass an **id, URL, or path** — pdfdrill downloads/resolves it (cached). Never
fetch the PDF yourself.

```bash
pdfdrill size    2312.11532     # page count, producer, text-layer vs scan
pdfdrill route   2312.11532     # which extraction lane pdfdrill will use, and why
pdfdrill model   2312.11532     # build the docmodel (auto-acquires the LaTeX source)
pdfdrill report  2312.11532     # → <drill>/formula-report.html  (LaTeX | KaTeX | image)
pdfdrill inspect 2312.11532     # → <bibkey>.inspect.html  (DevTools-style, self-contained)
```

Open the HTML the commands print (they live in `2312.11532.pdf.drill/`), or list
everything openable:

```bash
pdfdrill artifacts 2312.11532
```

## Ask the document (structural, no embeddings)

```bash
# a query → a small Markdown context of typed objects with ids (deterministic RAG):
pdfdrill context  2312.11532 "what is the main contribution?" --max-tokens 800
pdfdrill context  2312.11532 --type formula --max-tokens 400   # just the equations
pdfdrill conclusion 2312.11532                                  # the actual outcome
pdfdrill abstract   2312.11532                                  # goal + method
pdfdrill bibtex     2312.11532                                  # a @misc/@article record
```

## Project it (one model → many outputs)

Build the model once, then project it any way you need — all codegen off the same
docmodel:

```bash
pdfdrill md       2312.11532     # LLM-compact Markdown (<bibkey>.md)
pdfdrill llmtext  2312.11532     # flat one-unit-per-block LLM dump (.llm.txt)
pdfdrill tiddlers 2312.11532     # TiddlyWiki tiddler array (.tiddlers.json)
pdfdrill okf      2312.11532     # Open Knowledge Format bundle (okf/<bibkey>/*.md)
pdfdrill okf      invoice.pdf --semantic   # …or the entity graph (Company/BankAccount/…)
pdfdrill distill  2312.11532     # distill-structured reading view (.distill.html, dark)
pdfdrill report   2312.11532     # formula report — LaTeX | KaTeX | image
pdfdrill compare  2312.11532     # comparison across competing OCR provenances
pdfdrill inspect  2312.11532     # DevTools-style docmodel inspector (.inspect.html)
pdfdrill scikgtex 2312.11532     # SciKGTeX LaTeX → PDF with ORKG metadata
pdfdrill stex     2312.11532     # enriched / sTeX LaTeX (acronyms, symbols, index)
pdfdrill lean     2312.11532     # Lean 4 export of theorems
```

See the full table (outputs + what each is) in [README.md#projections](README.md#projections--one-docmodel-many-outputs).

## Next

- Genre recipes: `examples/` (arxiv, book, slides, invoice, equations).
- The full command surface (~100 commands) + the anti-patterns: `SKILL.md`.
- If you're an AI agent driving pdfdrill: **read `AGENTS.md` first** (DO/NEVER,
  allowed transitions, the escape ladder).
- Stuck? `pdfdrill steps <cmd> 2312.11532` shows the prerequisite chain;
  `pdfdrill status 2312.11532` shows what's already known.

## The one rule

pdfdrill owns the heavy tools and the state machine. **Never** `curl`/`tar` the PDF,
hand-parse a `.tex`, or run your own OCR — hand the id/URL/path to pdfdrill and let
it do the acquisition, extraction, and model build.
