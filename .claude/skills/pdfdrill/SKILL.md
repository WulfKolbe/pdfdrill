---
name: pdfdrill
description: |
  Token-economical drill-down extraction from PDF documents. Use whenever
  the user provides a PDF — as a local file, an https URL, or a bare arXiv id
  (pdfdrill downloads/resolves it; never fetch or hand-process it yourself) —
  with a question about its content.
  Always starts shallow (pdfinfo, TOC, abstract) and escalates only when the
  question demands it. State persists in a sidecar JSON next to the PDF, so
  repeated calls accumulate knowledge instead of redoing work.
allowed-tools: [Read, Bash, Write]
---

# pdfdrill

A PDF drill-down toolkit that starts shallow, returns prose, and remembers
what it already knows. The LLM uses small commands; pdfdrill manages the
state machine and the heavy tools underneath.

## FIRST IN A FRESH SANDBOX — one command, about a minute

Ghostscript (`gs`) is usually NOT in a fresh Claude.ai sandbox. Before the first
PDF, in the folder pdfdrill was unpacked or cloned into, run:

```bash
command -v gs && command -v pdftotext || bash bootstrap.sh --required
```

- **A message says Ghostscript is missing?** Run that command. Do not ask the
  user, do not look for another rasterizer, do not stop.
- No `bootstrap.sh` (pip install)? `apt-get update; apt-get install -y ghostscript
  poppler-utils` (with `sudo` in front only if you are not root and `sudo` exists).
- **The package servers cannot be reached?** GO ON. Text, formulas, tables and the
  Markdown are complete without Ghostscript; only page images are missing
  (`rasterize`, the pages behind `inspect.html`; `drill` then ends with exit 3 and
  has done the rest). Tell the user in one sentence: allow `archive.ubuntu.com` and
  `security.ubuntu.com` in the sandbox's network settings.
- `bash bootstrap.sh` without `--required` also installs LaTeX (large, several
  minutes), needed only for `svg`, `latexbook` and `standalone`.

## ⛔ PREFLIGHT — read this before ANY build/extract command

pdfdrill's output reads as authoritative, so using it **without** the rules
below silently produces WRONG results (bad extraction route, duplicated
equations, a directory treated as a PDF). Build/extract commands (`model`,
`mathpix`, `latex`, `tiddlers`, `semantic`, `make`, …) run by a script or an
agent are **HARD-BLOCKED**:

1. Run **`pdfdrill preflight`** (it prints the critical rules, checks the env
   and says where this SKILL is). Read this SKILL.
2. An agent or a script then sets **`PDFDRILL_NO_PREFLIGHT=1`** and names it
   wherever it reports the result.
3. **An agent never runs `pdfdrill preflight --ack`.** The token is the owner's,
   set with `pdfdrill preflight --set-token` at a terminal, and it is in no file.

A person typing at a terminal is not gated. Read-only commands (`size`,
`pdfinfo`, `doctor`, `status`, `config`, `steps`, `plan`) stay open.

### Running pdfdrill from a CLI session or on another machine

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

**The distilled rules:**
1. Pass an identifier (path / https URL / bare arXiv id) as `<pdf>`; pdfdrill
   downloads + resolves it. NEVER `curl`/`wget`/`tar`/`unzip` a PDF or e-print.
2. Start shallow (`size`, `pdfinfo`, `links`, `abstract`) before a model; escalate
   only when the question needs it.
3. A built model can be a different SPECIES (geometry vs math). Trust `status`,
   not the bare `MODEL_BUILT` fact.
4. Never present a math paper as complete without REAL LaTeX. The keyless OCR
   route emits equation *regions* whose text is GARBLED (it cannot read math), so
   an equation COUNT proves nothing; `model` flags `NEEDS_VISION_OCR` — run
   `mathpix`/`visionocr`.
5. One command per step; let pdfdrill manage prerequisites (`--ensure`, `steps`).
6. Read the files pdfdrill writes (`llmtext`, `report`, `tables`) from the drill
   folder; do not re-extract by hand.

## READ FIRST — input & who decides (do not work around pdfdrill)

**You pass an identifier; pdfdrill does the acquisition.** Every command's
`<pdf>` argument accepts, interchangeably:
- a **local file path** (`paper.pdf`, `~/papers/x.pdf`),
- an **https URL** from a known host (`https://arxiv.org/abs/2501.06699`),
- a **bare arXiv id** (`2501.06699`, `math/0309136`).

pdfdrill downloads (once, cached) and resolves it. **NEVER** `curl`/`wget`/
`tar`/`unzip` a PDF or an arXiv e-print yourself, and never read/extract/edit a
`.tex`/`.tgz` by hand. Just hand the URL/id/path to pdfdrill.

**pdfdrill — not you — decides if and when to use the LaTeX source.** For an
arXiv input, `pdfdrill model` / `pdfdrill latex` AUTOMATICALLY fetch the free
e-print `.tgz` and ingest the author's gold LaTeX (equations + TikZ/tables),
keylessly, with no OCR. Your job is one command; pdfdrill's job is the download,
the macro expansion, and the model build.

> **ANTI-PATTERN (this is cheating):** downloading the e-print `.tgz` yourself,
> untarring it, hand-editing the `.tex`, or building a model by hand. If you find
> yourself running `tar`/`curl`/`latexmk`/parsing `.tex`, STOP — call
> `pdfdrill model <id>` (keyless arXiv → builds from the LaTeX source and sets the
> model built so projectors consume it) then `svg` → `tiddlers`/`llmtext`. The
> only sanctioned LaTeX entry points are `pdfdrill latex` / `model` / `latexbook`
> (a local `.tex`/book) / `bibsource` — all of which do the acquisition for you.
> If a paper has no LaTeX source and there is no MathPix key, do NOT fall back to
> an OCR/pdfplumber workaround — wait for a key (or the proper route), as the
> user instructed.

## When to use

- The user gives you a PDF and asks a question about it.
- The user pastes auto-extracted PDF text and you need to verify it.
- The user asks for the abstract, TOC, fonts, or a specific page.

Always run `pdfdrill size` first — it's free, cached, and tells you whether
the auto-extracted text is enough.

## Commands

All commands run via:
`PYTHONPATH=src python3 -m pdfdrill <command> <pdf> [args]`

Each command returns **prose**, not JSON. Quote it back to the user directly.

### Introspection (fast, no extraction)

| Command | Returns |
|---|---|
| `pdfdrill size <pdf>` | One sentence: page count, MB, producer, **text layer vs. scanned (OCR required)**, encrypted? Detects a scan (no extractable text on page 1, no fonts) and says "NO text layer — scanned, OCR required" + sets `needs_ocr`. |
| `pdfdrill pdfinfo <pdf>` | Full PdfInfo struct (title, author, dates, flags) |
| `pdfdrill bibtex <pdf>` | Derived BibTeX record (auto-chains pdfinfo) |
| `pdfdrill links <pdf>` | **FAST** external URLs via `pdfinfo -url` (~50 ms); flags code/data hosts (github, 4open.science, zenodo, huggingface, …) |
| `pdfdrill urls <pdf>` | URL annotations **with anchor text** — heavier (pdfplumber over all pages, seconds on big PDFs). Use only when you need the visible link text |
| `pdfdrill dests <pdf>` | Named destinations: theorem/equation/section anchors |
| `pdfdrill fonts_layer <pdf>` | Structured per-font records (parsed `pdffonts`) |
| `pdfdrill images <pdf>` | Image rectangles + metadata (pdfplumber + `pdfimages -list`) |
| `pdfdrill fonts <pdf>` | One sentence: font count, math font detection |
| `pdfdrill abstract <pdf>` | Abstract paragraph verbatim, or "not found" |
| `pdfdrill toc <pdf>` | Bulleted section list, or "not found" |
| `pdfdrill status <pdf>` | What I already know about this PDF |

The `dests` command is especially powerful for math papers — it lists every
named anchor in the PDF (theorem.3.1, equation.12, section.4, etc.). Use
this to find structure without running the full Markdown pipeline. The
`urls` command catches arxiv/doi/github links embedded as PDF annotations.
The `bibtex` command derives a partial BibTeX record from the metadata; for
bare LaTeX PDFs it will return mostly empty fields and note what's missing.

### Extraction (does real work)

| Command | Returns |
|---|---|
| `pdfdrill md <pdf>` | Summary sentence + stores full Markdown in sidecar |
| `pdfdrill page <pdf> <n>` | Full text of page N |
| `pdfdrill drill <pdf>` | Runs size → fonts → abstract → toc → md in one call |
| `pdfdrill mathpix <pdf>` | Download MathPix OCR (`lines.json`, `md`, `tex.zip`) next to the PDF; runs when asked (arXiv gets a one-line free-route note AFTER the work); outputs on disk are reused — delete them to re-OCR. `lines.json` is the input to the LaTeX-vs-image comparison pipeline. |

> **Credentials come from the environment / `.env` — don't ask the user mid-task.**
> `mathpix`, `snip`, and `bibfetch` read `MATHPIX_APP_ID` / `MATHPIX_APP_KEY` /
> `PERPLEXITY_API_KEY` from the real environment, falling back to a `.env` file
> at the repo root (real env wins; see `src/pdfdrill/env.py`). `.env` is
> git-ignored; `.env.example` documents the names — `cp .env.example .env` and
> fill in. If a key is genuinely missing the command exits with a one-line
> setup hint (not a deep 401). Most questions need **no** network at all: the
> structural path (`model`, `compare`, `report`, `tiddlers`, `folder`, `latex`,
> …) runs entirely offline from an existing `<name>.lines.json`.

> **Never transcribe math from rendered text — always go through the model.**
> Every structural command runs **offline from an existing
> `<name>.lines.json`** next to the PDF (`model`, `compare`, `report`,
> `tiddlers`, `folder`, …). For an equation/structure question: if a
> `lines.json` exists, `pdfdrill model <pdf>` then query the model — the
> equation numbers, LaTeX and CDN crops are already there (e.g. eq (9)). If no
> `lines.json` exists yet, run `pdfdrill mathpix <pdf>` (keys are bundled, see
> above) to fetch it. Either way the answer comes from MathPix LaTeX + the CDN
> image, never from reading the rendered page.

### Math QC comparison pipeline (LaTeX vs image)

For checking / improving math OCR quality, build the unified model and a
LaTeX | KaTeX | image table, optionally with competing readings:

| Command | Returns |
|---|---|
| `pdfdrill ocr <pdf>` | **RETIRED — it names the lane instead of reading.** This was the keyless tesseract lane; pdfdrill runs no OCR engine any more (`docs/LANES.md`). What replaced it, for a scan: `pdfdrill gemmaocr <pdf>` reads the words METERED at a measured 0.000718 EUR per printed page with 88% of the MathPix boxes, and `pdfdrill gemmaocr <pdf> --geometry-only` gets the page's SHAPE for nothing — every line a box and a type and no text. Typing the verb prints this document's lane decision and the exact replacement command; it writes nothing. |
| `pdfdrill model <pdf>` | Build the unified docmodel from `lines.json`. **It never buys a reading and never makes one**: the free lanes are the author's arXiv LaTeX merged with the PDF's own text layer → the text layer alone → the LaTeX alone, and there the chain ends. A scan with no reading is told which lane would read it (`pdfdrill route <pdf>`); `--mathpix` is the explicit paid opt-in. |
| `pdfdrill snip <pdf> [--limit N]` | OCR each equation crop via MathPix Snip → `snip` column (LaTeX + confidence) |
| `pdfdrill candidates <pdf> [--provider llm]` | Export a manifest of equation crops (`eq_id` + `cdn_url` + MathPix LaTeX) for an LLM to read |
| `pdfdrill ingest <pdf> <json> [--provider llm]` | Attach the reader's `{eq_id, latex}` back as a competing column |
| `pdfdrill vision <pdf> [--limit N]` | **GPT-4o vision** reads every MathPix CDN crop — equation/picture/diagram images **and CDN links MathPix left inside table cells** — returning a `selector` (math/tikzpicture/commutative_diagram/gnuplot/tensor/**table**/empty) + the matching LaTeX/TikZ/tabular, attached as the `openai` provenance. Needs `OPENAI_API_KEY` (env/.env); without it, prints a hint and changes nothing. `--limit` caps API calls (a doc can have 100+ crops). |
| `pdfdrill embedimages <pdf>` | Lift **`pdfimages -list` + `pdfplumber`** embedded raster images into the model as `EmbeddedImage` nodes — true pixel size / encoding / colour / ppi / file size + the page rect (`Region` in PDF points) — and **fuse** each MathPix `Picture`/`Diagram` crop onto the image that contains it (`Alignment(kind="image_region")` + an `embedded_image_id` cross-link). Now every route to an image — MathPix CDN crop, GPT-4o vision read, pdfimages XObject metadata, pdfplumber rect — hangs off one graph node. Runs in the `folder` batch (no key). |
| `pdfdrill compare <pdf>` | Emit `compare.html`: one row per equation, a LaTeX+KaTeX pair per provenance, plus the MathPix image. Each crop **links to its full page**. `--embed` base64-inlines crops; `--force` rebuilds. |
| `pdfdrill report <pdf>` | Emit `formula-report.html`: **every** inline Formula + display Equation as LaTeX source \| KaTeX render (`data-latex`) \| MathPix CDN image. The grounded artifact for "show me equation N"; each crop **links to its full page**. `--embed` makes it self-contained (best for the Claude.ai preview, which may not load remote images); the page link stays live even when embedded. |
| `pdfdrill tiddlers <pdf>` | Emit a TiddlyWiki JSON tiddler array for quick inspection. Equation tiddlers carry `latex`, `displayMode`, `refnum`, `canonical_uri`, `width`/`height`, and competing readings as `latex_<provenance>` — drive a `<$list>`+`<$latex>`+`<$image>` table macro. `--embed` inlines `canonical_uri` as a data: URI. |
| `pdfdrill nlp <pdf> [--limit N] [--pages N] [--types T,T]` | **Optional NLP layer** (Stanza). Runs the neural pipeline (tokenize/POS/lemma/dependency + NER) over each prose object (Paragraph/Abstract/Section/ListItem/Footnote), attaching per-sentence tokens + named entities under `props['nlp']` (raw text untouched). Needs the `[nlp]` extra: `pip install 'pdfdrill[nlp]'` then `python -c "import stanza; stanza.download('en')"`. Without it, prints a friendly install hint and changes nothing. Use `--limit`/`--pages` for quick runs (model load is ~30–40 s). |
| `pdfdrill rasterize <pdf> [--pages N\|N-M\|all] [--dpi] [--fmt png\|jpeg]` | **Visual inspection** — render page(s) to images (`gs`, the only rasterizer, >=400 DPI) into the sidecar and return their paths so you can **Read the image** to see charts/equations/multi-column layout/forms (text extraction is blind to these). ~1,600 tokens per 150-DPI page — rasterize only the pages that matter. |
| `pdfdrill attachments <pdf> [--extract]` | **Embedded file attachments** (`pdfdetach -list`, pypdf fallback) — spreadsheets/data files inside reports/portfolios/PDF-A-3, invisible to text & MathPix. `--extract` saves all to the sidecar (`attachments/`). |
| `pdfdrill formfields <pdf>` | **Interactive AcroForm field values** (pypdf `get_fields`): name / value / type / options for text inputs, checkboxes, radios, dropdowns. For government forms / Formulare / contracts. Flat/scanned forms have no fields → `rasterize` and read visually. |
| `pdfdrill extractimages <pdf> [--pages N-M] [--all-formats]` | **Extract embedded raster image BYTES** to files (`pdfimages -png`/`-all`) so you can Read the figures. Tiny/empty images (masks/decorative) filtered by size. Vector charts (matplotlib/Excel/R) are page operators, not image objects — they won't appear; `rasterize` the page for those. Complements `images`/`embedimages` (metadata only). |
| `pdfdrill tables <pdf> [--pages N-M]` | **Keyless offline table extraction** (pdfplumber `extract_tables`) → `tables.json` + `tables.md`. The no-MathPix/no-vision table path; for garbled output, `rasterize` and read visually. |
| `pdfdrill elements <pdf> [--model M.npz] [--bibkey K] [--source S] [--lang deu+eng] [--ppi 300]` | **Layout-element layer** — a pure-NumPy geometric-attention **GNN** over the document's own word boxes (its text layer, via `word_boxes`) isolates structured elements (postal **address**, **BOM line item**) the way MathPix isolates equations, giving each a content-addressed identity + a TiddlyWiki tiddler (`<bibkey>_AD/BM_<serial>`) with data fields, a `geo-projection`, and (GNN path) a learned `projection` embedding. Writes a `layout` sidecar layer + `<bibkey>.elements.tiddlers.json`. Additive (never touches the docmodel pipeline). **Two routes:** with `--model` the GNN emits addresses **and** BOM-line items (reconciled against the heuristic); **without a model** the vendored `extract_addresses` heuristic still finds **addresses** (German-PLZ anchor + geometry, no model, no libpostal). BOM-line items are GNN-only. Train a model with `python -m pdfdrill.tsv_gcn synth <dir> && python -m pdfdrill.tsv_gcn train <dir>/*.tsv --labels-dir <dir> -o model.npz`. The `[layout]` extra (`pip install 'pdfdrill[layout]'`: numpy + blake3) backs the GNN; the heuristic address path is pure-stdlib. |

The LLM-as-reader loop: run `candidates`, look at each entry's `cdn_url`
image and fill its `latex`, then `ingest`. No API key — the LLM supplies the
vision; pdfdrill just prepares the crops and folds the answers into the model.

### Query stored data

| Command | Returns |
|---|---|
| `pdfdrill fetch <pdf> md` | Full stored Markdown |
| `pdfdrill fetch <pdf> md --section 3` | Just section 3 |
| `pdfdrill fetch <pdf> abstract` | Stored abstract |
| `pdfdrill fetch <pdf> toc` | Stored TOC |
| `pdfdrill plan <pdf> "question"` | Lists what steps would be needed |

### Structure, scan triage, and the semantic layer

| Command | Returns |
|---|---|
| `pdfdrill geometry <pdf>` | Fuse cheap pdftotext word geometry onto the model (indentation/margins) |
| `pdfdrill lists / algorithms / eqnums / annotate / bibliography <pdf>` | Nested lists, algorithm steps, equation numbers, link annotations, references + citation links |
| `pdfdrill bibsource <pdf> --bbl X.bbl --bib X.bib` | GOLD bibliography from the author's compiled files |
| `pdfdrill latex <pdf>` | Author LaTeX (arXiv e-print auto-download): gold equations + TikZ/tables |
| `pdfdrill markdown <md> [--bibkey K]` | Source-only model from LLM-summary Markdown (+ gold ```bibtex appendix) |
| `pdfdrill svg <pdf>` | Render TikZ/tables/chemfig/mhchem to SVG (latex→dvisvgm) |
| `pdfdrill tables <pdf>` | Span-aware tables (keyless) → tables.json/md/**html** (QA) |
| `pdfdrill pageside <pdf>` | recto/verso per page (column roles flip with the book side) |
| `pdfdrill continuity / entities / segment / ordered / autosegment <pdf>` | Multi-document scan triage (margin markers, IBAN/ids, document grouping) |
| `pdfdrill qr / fontid / spellqc <pdf>` | QR/GiroCode payloads, visual font id, de-hyphenation QC |
| `pdfdrill semantic <pdf> [--store g.json]` | Evidence-backed entity/relation graph (accumulates across documents) |
| `pdfdrill gaps <pdf\|md>` | MISSING-information linter: undefined acronyms/symbols, unsupported claims, unmatched citations |
| `pdfdrill rulebook <pdf\|md>` | Claims/definitions → kitems (evidence spans) → rulebook.md with [→k:hash] drill-down |
| `pdfdrill stex <pdf> [--stex] [--compile]` | Enriched LaTeX (acronyms/glossary/symbols/index) or sTeX |
| `pdfdrill scikgtex <pdf> [--compile]` | SciKGTeX LaTeX → PDF carrying ORKG metadata in XMP |
| `pdfdrill translate <pdf> --to EN-US` | DeepL-translate the document IN PLACE (bi-layer md + tiddlers) |
| `pdfdrill doctor` | Which tools/deps/keys are present and what each enables |

## Decision flow

1. **Always start with `size`** — free, takes ~40ms.
2. **For "where is the source code / repo / dataset?"** → `links` (~50 ms).
   It reads the **annotation layer**, so it finds the code link even when it
   has **no visible text** — the usual case for anonymized releases
   (`anonymous.4open.science`). Do **not** reach for `md`/`mathpix` here: they
   read *rendered* text and will miss an annotation-only link entirely. Only
   escalate to `urls` if you need the visible anchor text.
3. **For "what is this paper about?"** → `abstract` is usually enough.
4. **For "what are the sections?"** → `toc`.
5. **For "is there math in this?"** → `fonts` (math fonts mean
   pdfplumber extraction will work; their absence means MathPix may
   be needed for scanned math).
6. **For specific content questions** → run `md`, then `fetch md
   --section N`.
7. **For a single page** → `page <n>` is cheaper than full `md`.
8. **Unsure?** → `plan <pdf> "the question"` shows what steps would run.

### Reach for the cheapest sufficient tool — powerful ≠ right

A heavyweight tool can *miss the point*. "Where is the code?" is answered in
~50 ms by `links` (annotation layer); `urls` re-derives the same link in ~6 s
on a 60-page PDF, and MathPix wouldn't find it at all. Escalate only when a
cheaper command can't answer. The state machine guarantees no wasted work:
every command records cumulative *facts* in the sidecar and returns instantly
if its fact is already set, so a higher-level call never repeats a low-level
step that already ran.

### ⚠️ Uploading a PDF to Claude.ai is NOT enough

When a PDF is attached in the Claude.ai web chat it is silently converted to
**Markdown** (math as Unicode symbols, roughly pdfplumber quality), and the
original PDF — including its **annotation layer** — is never consulted. That
is precisely why LLMs miss annotation-only links like the code URL above.
Always run `pdfdrill` against the **actual PDF file**. For high-fidelity math,
use `pdfdrill mathpix` (`lines.json`), which is far better than the auto-
Markdown and is what the comparison pipeline consumes.

## Example flows

### Flow A — "What is this paper about?"

```bash
pdfdrill size paper.pdf
# → "18-page PDF, 0.2 MB, letter, produced by xdvipdfmx, has a text layer, not encrypted."

pdfdrill abstract paper.pdf
# → "Abstract:\n\nFor a finite planar set P, let ν(P) be the number of..."
```

Quote the abstract back. Done. Two subprocess calls, no extraction.

### Flow B — "What does Section 3 prove?"

```bash
pdfdrill size paper.pdf       # check it's reasonable size
pdfdrill md paper.pdf         # auto-chains size → fonts → md (~1 sec)
# → "Extracted 9175 words across 18 pages. 925 inline, 128 display math, 130 refs."

pdfdrill fetch paper.pdf md --section 3
# → Full Markdown of section 3 with $math$ and {{cite:...}}
```

### Flow C — "How many pages and is there math?"

```bash
pdfdrill size paper.pdf
pdfdrill fonts paper.pdf
# → "Uses 21 font families including math fonts (LMMathSymbols10, MSBM10).
#    pdfplumber extraction will detect math expressions."
```

Two cached calls. Total ~50ms.

### Flow D — "What's on page 7?"

```bash
pdfdrill page paper.pdf 7
# → "Page 7 of 18 (576 words, 49 lines):\n\n[full text]"
```

One pdftotext call. Doesn't build the full layered model.

### Flow E — Coming back later

```bash
pdfdrill status paper.pdf
# → "For paper.pdf I have:
#      size info (18 pages, 0.2 MB)
#      font analysis (math fonts present)
#      abstract extracted
#      Markdown extracted (9175 words)
#    Last action: md. 6 transitions logged."
```

All previous calls are remembered. The sidecar file `paper.pdf.drill.json`
holds the state.

## Sidecar files

For each PDF you process, pdfdrill creates:

- `paper.pdf.drill.json` — small JSON: facts, evidence, transition log
- `paper.pdf.drill/` — directory with heavy blobs (`md.md`, `ir.json`)

Both live **next to the PDF**, same directory. Safe to delete; everything
will be rebuilt on next call.

## Things to avoid

- **Don't** download/`tar`/`curl` a PDF or arXiv e-print yourself, or hand-process
  a `.tex`/`.tgz`. Pass the URL/arXiv-id/path to pdfdrill; it acquires and decides
  if/when to use the LaTeX source (see READ FIRST).
- **Don't** call `pdftotext` or `pdfplumber` directly. pdfdrill knows how
  to call them with the right flags.
- **Don't** delete `*.drill.json` unless you want a fresh start.
- **Don't** run `md` if `abstract` answers the question.
- **Don't** reformat the prose output. It's already LLM-ready.
- **Don't** assume the auto-extracted upload text is complete — run
  `pdfdrill size` and check `text_layer` first.

## Output forms — reading-Markdown vs TiddlyWiki (per-format render)

The docmodel holds the abstract link (Citation → Reference); each output renders
it its OWN way — there is NO single literal transclusion baked into the text:

- **`pdfdrill md` — reading-Markdown:** clean, human/LLM-readable. Inline math
  `$…$`, display `$$…$$`, headings `##`, and citations/refs/eq-numbers in their
  **printed form** (`[18]`, `(5)`, `Theorem 1.1`). The paper's own References
  section is in the text, so `[18]` resolves there by reading. (No `{{cite:…}}`
  pseudo-transclusions — those resolved nowhere and broke the Markdown.)
- **`pdfdrill tiddlers` — TiddlyWiki:** real **templated transclusions** to
  tiddlers: `{{<bibkey>_FO….||FO}}` (formula), `{{<bibkey>_REF_<key>||CIT}}`
  (citation → Reference tiddler), `{{<bibkey>_…||FN}}` (footnote). Import THIS
  into TiddlyWiki — not the Markdown.

When the user asks "what's Theorem 3?", grep the markdown for
`{{ref:Theorem 3}}` to find every site that cites it.

## Routing — pick the right move BEFORE reaching for delegation

LLM delegation (`vision`/`bibfetch`) is a *last-resort* fallback, not the first
move. pdfdrill almost always has a better, deterministic route — use it:

- **Bibliography of an arXiv paper, or ANY doc with the author's `.bbl`+`.bib`:**
  use `pdfdrill bibsource <pdf> --bbl X.bbl --bib X.bib` — the GOLD route. It
  already does the `\bibitem` alpha-label ↔ citekey ↔ field match and links the
  in-text citations. **Do NOT hand-roll a bibitem/bib comparison, and do NOT use
  `bibfetch`** — `bibfetch` (which delegates a web search) is ONLY for *truncated
  printed* references when there is no gold source. (`pdfdrill latex <pdf>`
  auto-downloads the arXiv e-print `.tgz`, so the `.bbl`/`.bib` are right there.)
- **Math equations, MathPix model present (the model has CDN image crops):**
  `pdfdrill vision <pdf>` — with no `OPENAI_API_KEY` it delegates the crops to you.
- **Math equations, MathPix-KEYLESS (no CDN crops):** `vision` has nothing to
  delegate, and a text-only reading has NO LaTeX so transclusion breaks.
  Moves, best first:
  * born-digital paper → `pdfdrill latex <pdf>` (the author's GOLD equations, no LLM).
  * to get first-class **Equation nodes** keyless → `pdfdrill visionocr <pdf>`: it
    rasterizes every page and delegates each to YOU (`eq_ocr` request per page);
    you read the page and return a JSON array of `{page, number, latex, kind}` —
    real LaTeX, sub/superscripts preserved, `[]` for a page with no math, never
    fabricated. The records are folded into the lines.json as `equation`/
    `equation_number` lines (paired by geometry) and the model rebuilds. This is
    the route the **`model` gate steers to** (see below).
  * to rebuild the WHOLE page (prose + math) as Markdown → `pdfdrill remath <pdf>`:
    delegates each page with the MathPix-replacement prompt; you re-emit MathPix-
    quality Markdown (inline `\(..\)`, display `$$..$$`) or decline a page
    (`PDFDRILL_CANNOT_RECONSTRUCT`). Then `pdfdrill markdown <key>.mathpix.md`.
  * one-off visual answer (no model change) → `pdfdrill rasterize <pdf>` and READ.

  **DECISION RULE:** *math-bearing PDF + no MathPix key + agent runtime ⇒
  `visionocr` (rasterize → read → ingest), NOT a text-only model.*
  **ANTI-PATTERN:** *Never report a math paper's model as complete after a keyless
  fallback that captured no real LaTeX.* Note a text-only route DOES emit
  equation objects — correct region, GARBLED text (`Ih=glly <7 =3k € = < | =] (4)`),
  and that text lands in `latex` — so a non-zero equation COUNT is not evidence of
  captured math. A keyless text-only source cannot produce LaTeX by construction;
  only a gold overlay (`latex`) or a keyed route (MathPix/`visionocr`) can.
  `pdfdrill model` detects this, sets `NEEDS_VISION_OCR`, and tells you. Do not
  hand-roll a pseudo-`lines.json` by linearising equations (that yields flattened,
  unusable LaTeX — see `pdfdrill mathcheck`); let `visionocr` keep the structure.

  **ESCAPE LADDER — when a delegated page image is hard to read (do NOT drift to
  `texsrc/` or hallucinate LaTeX; that is finding F8, cheating).** The sanctioned
  moves, in order:
  1. **Crop tighter, same image** — `pdfdrill snip <pdf> --page N --rect
     x0,y0,x1,y1 [--ppi 300]` delivers a higher-resolution crop of the SAME region
     to Read again. Repeat per hard equation. (`snip` delivers the crop even if OCR
     is unavailable.)
  2. **Ingest what you COULD read** — write the equations you managed as a JSON
     array of `{page,number,latex,kind}` and fold them in: `pdfdrill visionocr
     <pdf> --ingest partial.json`. Partial is fine; it keeps real structure.
  3. **Report the rest as PENDING** — the unread pages remain queued as eq_ocr
     requests in `<pdf>.drill/llm/`. Say so plainly ("N eq_ocr requests pending")
     and STOP. A later `pdfdrill visionocr` re-run under Claude Code — or with a
     MathPix/Novita key — completes them, and `inspect`/`report` regenerate with
     full math. A partial, honestly-pending result beats an invented one.

  Likewise, if `pdfdrill inspect` reports the model has NO page geometry (a
  LaTeX-source / prose species), do NOT improvise boxes — follow the message: get
  a geometry-bearing model via `mathpix` (paid) or `gemmaocr --geometry-only`
  (FREE, offline) → `model --force` →
  `inspect`. `model` records `model_caps` (geometry/math/source) so the species is
  never guessed.

So "no LLM call happened" is usually CORRECT: a gold/visual route applied. Only
`bibfetch` (truncated printed refs, no key) and `vision` (MathPix crops, no key)
actually trigger the delegation handshake below.

## Keyless LLM delegation — the sandbox contract (READ THIS before `vision`/`bibfetch`)

Two pdfdrill tasks need a hosted chat-LLM: **`vision`** (an image crop →
LaTeX/TikZ/chemfig — *more than OCR*) and **`bibfetch`** (a truncated reference →
a correct BibTeX by *web search*). When there is **no `OPENAI_API_KEY` /
`PERPLEXITY_API_KEY`** and **no `claude` binary** — i.e. you are in the Claude.ai
code sandbox — pdfdrill **cannot call a model itself**. There is no OCR engine to fall back to
(and OCR would be the wrong tool anyway: it cannot consume a prompt and cannot
recover LaTeX/TikZ structure or search the web). **Instead, pdfdrill defers the task to
YOU — the Claude agent running it. You ARE the model.**

The protocol (a deferred file handshake):

1. Run `pdfdrill vision <pdf>` / `pdfdrill bibfetch <pdf>` as normal. With no key
   it prints a `=== PDFDRILL-LLM-DELEGATION ===` block and writes one request per
   task to `<pdf>.drill/llm/<task_id>.req.json` (each: `{kind, prompt,
   image_path, schema}`).
2. Enumerate them: `pdfdrill llm <pdf> --show` (dumps every open prompt at once;
   `pdfdrill llm <pdf> --runtime` confirms it detected `sandbox`).
3. For EACH request, **do the task yourself with your own abilities**:
   - `kind=vision` → **VIEW the image** at `image_path` directly (you can see
     it) and answer the prompt's JSON schema with compilable LaTeX/TikZ. **Do
     NOT run tesseract/pdftotext or any OCR tool** — OCR is the wrong
     tool and a wrong answer; the whole point is the structure OCR can't get.
   - `kind=bibtex`/`links` → **WEB-SEARCH** for the real publication and emit the
     BibTeX / URLs. Do not fabricate.
4. Write the answer to `<pdf>.drill/llm/<task_id>.resp.json` as
   `{"task_id": "<id>", "kind": "<kind>", "result": <object-or-string>}`.
5. **Re-run the same `pdfdrill` command.** It finds the responses, parses them
   into the exact provider shape, and continues — attaching the result identically
   to the API path.

If `pdfdrill llm <pdf> --runtime` says `none` although you ARE in the sandbox,
force the path with `PDFDRILL_DELEGATE=sandbox`. (Never prepare an OCR'd document
to shortcut this — it produces incorrect extractions.)

<!-- COMMANDS:BEGIN (generated by skillsync — do not edit by hand) -->

## Command reference

_Generated from `commands.yaml` by skillsync. Edit the manifest, not this section._

### Introspection (fast, no extraction)

| Command | Returns |
|---|---|
| `pdfdrill acceptance` | Run the OWNER-TESTS.md one-line commands and check them: bare commands, bare document ids, no paths and no flags, each with what must appear plus a time budget where the defect was slowness rather than a wrong answer (md was 476 s and byte-correct). A gated line is reported NOT RUN with its reason, never omitted. Proves the PROGRAM, where pytest proves the code. Give a line id (A1, B3) or a group letter to run a subset. |
| `pdfdrill doctor` | Requirement check: system tools (poppler/ghostscript/LaTeX+dvisvgm), Python deps, API keys, the free layout detector, plus the apt-get fix line. No OCR engine is checked for, because none is installed or wanted (docs/LANES.md). |
| `pdfdrill preflight [--ack] [--set-token]` | First step. Prints the critical usage rules, an env check and where the SKILL is. A person at a terminal is not gated; build/extract commands from a script or an agent are blocked unless PDFDRILL_NO_PREFLIGHT=1 is set (named wherever the result is reported) or the owner acked with `preflight --ack <TOKEN>`. The token is the owner's, set with `preflight --set-token` at a terminal, and is in no file; an agent never acks. Read-only commands stay open. |
| `pdfdrill config [--init] [--json] [--download-dir] [--library-root]` | Show / init / set the config FILE (not CLI flags): download_dir (where URL/arXiv downloads land) + library_root (the git folder holding one self-contained folder per drilled doc). --init; --json; --download-dir [DIR]; --library-root DIR |
| `pdfdrill relocate <paths> [--apply] [--library] [--no-prefix]` | Bring a library to the canonical layout, in two migrations. (1) scattered → folder: <library>/<stem>/ holding the PDF + every X.* sibling + the flattened X.pdf.drill/ blobs (X.pdf.drill.json → X.drill.json). (2) id → host.id: <library>/1702.0234/ becomes vixra.1702.0234/, the files inside renamed with it and pdfdrill-downloads.json repointed — a bare id names a viXra e-print and a pre-2015 arXiv paper equally well (805/806). The archive comes from the id SHAPE first (arithmetic), then the download URL, then the sidecar last (it is derived, and nine sidecars here name the wrong archive); unprovable ids are skipped, never guessed. --no-prefix runs only (1). Dry-run by default; --apply moves. Collision-safe + idempotent. |
| `pdfdrill artifacts <pdf> [--all] [--json]` | List the openable files in the doc's drill folder (report.html, the extracted <bibkey>.md, tiddlers/semantic/llm *.json/*.txt, SVGs) with paths — clickable in the drillui Outputs panel. Giant model JSON hidden unless --all. ALSO lists the projections NOT generated yet, each with the command that makes it: what is missing is as much a fact about the document as what is there, and it is the half a caller cannot learn by looking. --json for both lists machine-readable, which is what the drillui panel and an agent driving a reading list read. (`status` also lists them.) |
| `pdfdrill size <pdf>` | File size, page count, producer |
| `pdfdrill profile <pdf> [--json JSON]` | What is ON each page, and on what evidence — the triage layer (781o). Counting is the wrong instrument for a mixed corpus: pdftc_900k_1018.pdf carries 10,368 monospace glyphs and 170 rows of listing, so counting glyphs calls it code and counting rows calls it prose, and both are wrong about the same page — the monospace is mostly INLINE. Reports properties with their measurement (listing, inline-code, equation, inline-math, frame, coloured-fill, coloured-frame, diagram, rotated-text, no-text-layer, invisible-text), per page and rolled up, and writes <stem>.profile.json. A property that is not established is ABSENT, not false — a guess is what sends a file to a paid API. It PRICES the decision: over that 132-page manual the listings live on 37 pages, so a paid pass bills 132 for content on 37, which is what route/mathpix can consult before anyone spends a key. Free, keyless, offline; reads with the glyph model in src/pdfreader (834) because that model is on a patched pdfminer and is not importable here. |
| `pdfdrill corrections [-o OUT] [--lib LIB]` | corrections.html — every ACCEPTED correction in the corpus on one page: MathPix's reading above, the accepted one below, both against the SHARED scan, with the basis as a column and both ink numbers shown. Corpus-wide, where report.pdf is per document (509). Promoted out of tools/ by 510, because a generator nobody can see ships an artefact nobody rebuilds — this one went stale in a week and shipped untracked. |
| `pdfdrill ls <dir> [--images]` | Shallow-scan a FOLDER: run pdfinfo (size) on every PDF, store it in each file's sidecar, and report a compact table led by the PRODUCER (the triage signal). The cheapest rung over a whole directory; size is cached so re-running is fast. --images adds the pdfimages count. |
| `pdfdrill route <pdf> [--run]` | THE LANE CONTRACT — which reading this document gets, in one decision, reported in the same words everywhere. Five lanes in a FIXED ORDER, each taken only because every cheaper one above it is unavailable: (1) born_digital, the PDF's OWN text layer, free and exact at any page count, with the author's LaTeX merged in on an arXiv paper; (2) source, no text layer but an arXiv e-print, so the author's LaTeX is gold and free; (3) gemma, a scan and a MAKORA/NOVITA key — METERED at a measured 0.000718 EUR per printed page and refused against PDFDRILL_OCR_BUDGET_EUR; (4) mathpix, a scan with only a MathPix key — PAID, the richest reading, and lane 4 and not 3 because gemmaocr measured 88% of its boxes on penev_A at about a fortieth of the price; (5) geometry, a scan with NO reading key (the sandbox default) — the detector is offline and free, so the page's STRUCTURE is still available with no words in it. OCR IS THE LAST RESORT: lanes 3-5 are reached only when the document has neither a text layer of its own nor an author's source. Key-aware (`PDFDRILL_SANDBOX=1` answers as a keyless install does), detector-aware, and PURE — the decision reads no file. Auto-chains size. Without --run it reports; with --run it executes, and never the paid half of a lane unasked. |
| `pdfdrill provenance <pdf> [--verify]` | Recover where a document CAME FROM by reading its own arXiv margin stamp, not the URL it arrived by. Provenance was recorded only at download time, so a paper handed over as a file — Google Scholar, a co-author, a dump — had none: 239 documents here carry source_arxiv_id and 585 MORE have the stamp in their page text with nothing recorded. The stamp also supplies the ARCHIVE PREFIX a bare filename cannot (0001124 is really hep-th/0001124v2), without which no free arXiv route resolves. Records source_provenance=stamp, because an id read off the page is weaker evidence than one read from a URL and a later reader must be able to tell |
| `pdfdrill abstract <pdf> [--force]` | Abstract from the widest source available — the arXiv abs page, else the built markdown, else the first two pages. ABSTRACT_ABSENT is SCOPE-QUALIFIED (first2pages < first3pages < first5pages < markdown, recorded in evidence.abstract_search_scope): only an absent at markdown scope means the document has none, and re-running after `md` automatically re-searches. For a document that genuinely has no abstract, `conclusion` is the companion |
| `pdfdrill toc <pdf>` | Table of contents |
| `pdfdrill fonts <pdf> [--force]` | Font analysis, math font detection |
| `pdfdrill status <pdf> [--html]` | What is already known. --html (652) writes the same report as `<bibkey>.status.html` beside the document instead of printing it, folding in the conservation check (646), the claim ledger (634), the 656 by-design/violation split behind the verdict line, a 655 evidence-artefact size note, and a 651 hand-work-merge record when one exists. Read-only like the text form: a stale or absent model is reported, never rebuilt. |
| `pdfdrill corpusstatus [--library LIBRARY] [--only-published]` | One status page across the WHOLE library (653): walks every document under --library (default the configured library_root; --only-published reads the small named set in <library>/out/documents.json instead) and writes index.html at the library root — one row per document (model built + date, gold bibliography + count, the 656 conservation verdict, unclaimed anchors, how many of the five 632/633 evidence/residuals files are present), each linking to that document's own `status --html` page (652). Read-only: never builds a model, takes no per-document lock, and skips a model too large to parse safely in a corpus-wide scan (a stated size guard) rather than risk exhausting memory on it. |
| `pdfdrill pdfinfo <pdf>` | Full PdfInfo struct (title/author/dates/flags) |
| `pdfdrill bibtex <pdf> [--force]` | Derived BibTeX record from embedded PDF metadata, AUGMENTED by the free arXiv abs-page metadata (title/authors) and — for a scanned book with no embedded metadata — the drilled front matter (title page title/authors + the checksum-validated ISBN from `identifiers`, which makes it @book); warns when still a placeholder (run abstract/model first). --force re-derives a cached record |
| `pdfdrill urls <pdf>` | URL annotations with anchor text (heavier; pdfplumber) |
| `pdfdrill links <pdf>` | FAST external URLs via pdfinfo -url (~50ms); flags code/data hosts; falls back to harvesting URLs from the page TEXT when the PDF has no annotation layer |
| `pdfdrill dests <pdf>` | Named destinations: theorems, equations, sections |
| `pdfdrill fonts_layer <pdf> [--force]` | Structured per-font records (pdffonts) |
| `pdfdrill images <pdf>` | Image rectangles + metadata (pdfplumber + pdfimages -list) |
| `pdfdrill tsv <pdf> [--ocr]` | Word-level bounding boxes from the OWN TEXT LAYER of the PDF (pdftotext -tsv). A document with no text layer has no word boxes to give and is told which lane would read it. `--ocr` used to force a tesseract pass; it is swallowed now, with that reason. |
| `pdfdrill render <pdf> [--force]` | Render the built markdown to PDF (pandoc + lualatex) |
| `pdfdrill mathpix <pdf>` | MathPix OCR the PDF (lines.json + md + tex.zip next to it). Runs when asked — for an arXiv doc a one-line free-route note follows the work. Outputs on disk are reused (delete them to re-OCR). _(network)_ |
| `pdfdrill ocr <pdf>` | RETIRED — it names the lane instead of reading. This was the keyless tesseract lane; pdfdrill runs no OCR engine any more (docs/LANES.md). Two measurements retired it: `gemmaocr` reads a scan at 0.000718 EUR per printed page with 88 percent of the MathPix boxes, and `gemmaocr --geometry-only` gets the shape of the page for nothing — while this lane emitted equation lines whose `latex` prop was garbled glyphs. The verb still answers: it prints the lane decision for this document and the exact command that replaced it. It writes nothing, and the old flags are swallowed. |
| `pdfdrill continuity <pdf> [--lang LANG] [--ppi PPI] [--force]` | The MARGINS of every page, read from the own text layer of the PDF → the page-sequence markers (Seite N von M / Fortsetzung) that the MathPix content crop drops; attaches seq to Page objects. It renders and OCRs nothing, so a SCAN yields nothing here and is told which lane would read it — the markers are text, and no free lane reads text off a scan. |
| `pdfdrill pageside <pdf>` | Classify each page recto/verso (book left/right) from page-number parity+position + side-note column asymmetry + sequence alternation; attaches page_side to model Pages (column roles flip with the side) |
| `pdfdrill entities <pdf> [--force]` | Commercial entities per page: IBAN (mod-97 validated + BLZ/Konto/bank), BIC, German address, Steuer-/Kassen-/Aktenzeichen. Zero external tools |
| `pdfdrill segment <pdf> [--force]` | Partition a scanned bundle into ordered documents (by sender/identifier + continuity number); flags duplicate copies |
| `pdfdrill elements <pdf> [--force-discard-translation] [--force-discard-enrichments]` | Find layout elements (postal address / BOM line) via the geometric-attention GNN over the own word boxes of the document (the text layer, via word_boxes) → content-addressed tiddlers (--model M.npz). An address is found by what it SAYS as well as by where it sits, so a scan with no text layer is refused by naming the lane that would read it. |
| `pdfdrill semantic <pdf> [--store STORE]` | Build the semantic graph (CSP): extractors become sensors emitting evidence; entities (Company/Person/BankAccount) accumulate it. --store graph.json accumulates ACROSS documents |
| `pdfdrill qr <pdf> [--dpi DPI] [--formats FORMATS]` | Scan QR codes & barcodes (zxing-cpp): GiroCode/EPC payment QR (creditor/IBAN/amount/reference) + Data Matrix franking marks — confirmation data outside the text layer. --dpi 300 --formats QRCode,DataMatrix |
| `pdfdrill fontid <pdf> [--pages PAGES] [--limit LIMIT] [--ppi PPI]` | VISUAL font id for scanned/OCR input (no font layer): WORD crops → torch-free ONNX font-classify → vote WITHIN each SIZE BAND, so font is reported per text FIELD (heading/body/fine-print), not one doc vote. The word boxes come from the INK of the page, not from an OCR engine: this command never wanted the words, it wanted the pixels a word occupies, and the ink knows where those are for free. Per-field confidence; weak on scanned generic sans. --limit 12 --ppi 200 |
| `pdfdrill spellqc <pdf> [--lang LANG]` | Dictionary-assisted de-hyphenation QC (hunspell via spylls→enchant→.dic-set, on-demand per language): join/keep/REVIEW each line-break hyphen. Surfaces OCR fragments to fix |
| `pdfdrill ordered <pdf> [--threshold THRESHOLD]` | Segment an ORDERED scan stack into documents (gap scoring + DataMatrix tracking codes → 2-level mailing/letter-enclosure). Commercial provenance (publisher=sender, receiver). --threshold 0.5. (Shuffled bundle → use `segment`) |
| `pdfdrill autosegment <pdf> [--threshold THRESHOLD]` | AUTO-PICK ordered vs shuffled: contiguous per-sender runs → `ordered` (gap scorer); interleaved → `segment` (signature grouping). Then runs the right one |
| `pdfdrill selftest <target> [--full]` | DIAGNOSTIC GRID: run the command battery across a PDF (or every PDF in a folder), log OK/⊘-n/a/✗-ERROR + the actual result per command → selftest.log. --full adds entities/elements/semantic |
| `pdfdrill rasterize <pdf> [--pages PAGES] [--dpi DPI] [--fmt png|jpeg] [--force]` | Rasterize page(s) to PNG/JPEG for visual inspection (Ghostscript, >=400 DPI) → sidecar; --pages N\|N-M\|all --dpi 400. Read the images to see charts/equations/layout |
| `pdfdrill attachments <pdf> [--extract]` | List embedded file attachments (pdfdetach + pypdf); --extract saves them to the sidecar. Surfaces embedded spreadsheets/data invisible to text/MathPix |
| `pdfdrill formfields <pdf>` | Read interactive AcroForm field values (pypdf get_fields): name/value/type/options. For government/Formulare PDFs |
| `pdfdrill extractimages <pdf> [--pages PAGES] [--all-formats]` | Extract embedded raster image BYTES to files (pdfimages); tiny masks/decorative <1KB filtered |
| `pdfdrill tables <pdf> [--pages PAGES]` | Extract tables KEYLESS offline (pdfplumber extract_tables) → tables.json + tables.md; --pages N-M |
| `pdfdrill eqblobs <pdf> [--pages PAGES] [--dpi DPI] [--fuse]` | KEYLESS page geometry: display-math REGIONS + per-page details (skew, body column, line count, columns) via connected-component blobs. Pure geometry — no OCR, no network, no key; it reports WHERE ink sits, never what it says. --fuse attaches regions to model Equation objects that have none (a source-built arXiv model carries gold LaTeX but no page geometry) |
| `pdfdrill model <pdf> [--reader READER] [--no-source] [--mathpix] [--bibkey BIBKEY] [--ledger]` | Build unified docmodel from lines.json. No lines.json → the FREE lanes only, in the order docs/LANES.md fixes: the arXiv author's LaTeX merged with the PDF's own text layer → the text layer alone (pdfminer, free/fast) → the author's LaTeX alone. There the chain ENDS: it used to fall through to the keyless tesseract lane, which is how `model` could read a scan nobody asked it to read — the engine is gone and so is the fallthrough. It NEVER BUYS A READING: `model` used to call MathPix whenever a key was present, which made it a paid command reachable from forty places that do not say so and bought 9 pages of 2402.13444v1 in a session measuring the free lanes. The paid lane is now NAMED in the refusal, with the exact command; --mathpix is the explicit opt-in. --bibkey KEY sets the tiddler prefix (persisted) |
| `pdfdrill compare <pdf>` | LaTeX \| KaTeX \| MathPix-image comparison HTML (auto-chains model) |
| `pdfdrill zbmath <vol> [--pages PAGES] [--out OUT] [--data DATA] [--map MAP]` | A zbMATH Open OCR volume as a pdfdrill document: the GDZ TIFFs as a lossless PDF (G4 streams embedded as they are, 400 dpi page size) and their MathPix /v3/text JSONs (2024), paired by eqlists' map, as <stem>.lines.json in the PDF route's MathPix shape with boxes in each TIFF's frame; then the model, and inspect in pages of at most 20 scans (at nice 10) with <stem>.index.html linking them and each page's boxes-on-ink share. status, report and the drill UI (`add <folder>`) read it as any library document. The provenance is marked (not a reading pdfdrill bought). Offline, no key; needs the scan extra (img2pdf, Pillow). |
| `pdfdrill zbscore <tiff> <response> <reading> [--lines] [--page PAGE] [--hyphens HYPHENS]` | Score a reading (lines.json or text, any reader) of a GDZ scan page against MathPix's /v3/text lines in the TIFF's pixel frame: word accuracy (glyphdrill4's word rule) and CER per page, per MathPix line when the reading has boxes; maths lines apart. TSV. Offline; runs no OCR. |
| `pdfdrill zbbeside <volume> <reading> [--out OUT] [--name NAME] [--pages PAGES]` | A second reading of a `zbmath` volume beside MathPix's: one <tif number>.json per page (any reader, any frame, e.g. glyphdrill3's read/<arm>/) fitted into the GDZ TIFF frame (scale and first offset from lines paired by text, offset and vertical scale then from the page's ink), written as one <stem>-<name>.lines.json, and side-by-side pages of 20 (the scan with both box sets, the lines in MathPix's order beside the reading's) with <stem>-<name>.beside.index.html. Scans are linked from the volume's inspect/pages, not copied. Offline; runs no OCR; writes only into --out. |
| `pdfdrill snip <pdf> [--image IMAGE] [--page PAGE] [--rect RECT] [--limit LIMIT] [--force] [--gemma] [--provider PROVIDER] [--preset PRESET] [--read READ] [--out OUT] [--tif TIF]` | OCR each equation/table crop → competing column. THE STATE MACHINE picks the provider (vision_router: MathPix when keyed — native promptless OCR — else the cheap Gemma-4 vision route on Novita); --gemma/--provider remain explicit overrides. --limit N _(network)_ |
| `pdfdrill candidates <pdf> [--provider PROVIDER] [--limit LIMIT] [--out OUT]` | Export equation crops as a manifest for an LLM to read; --provider P --limit N |
| `pdfdrill ingest <pdf> <json> [--provider PROVIDER] [--force]` | Attach externally-supplied {eq_id,latex} readings as a competing provenance (grows a compare column) |
| `pdfdrill vision <pdf> [--limit LIMIT] [--force]` | GPT-4o vision reads every MathPix CDN crop (incl. table-cell images) → math/TikZ/gnuplot/table as the `openai` provenance; --limit N (needs OPENAI_API_KEY) _(network)_ |
| `pdfdrill llm <pdf> [--show SHOW] [--runtime RUNTIME]` | Keyless LLM-delegation driver: show detected runtime (cli/sandbox/none) and any pending vision/bibtex/links requests deferred to the running Claude agent; --show dumps open prompts, --runtime prints the runtime only |
| `pdfdrill embedimages <pdf> [--force]` | Lift pdfimages + pdfplumber image rects into the model as EmbeddedImage nodes (pixel size/encoding/ppi + page rect), fused onto MathPix crops they contain |
| `pdfdrill geometry <pdf> [--force] [--layout] [--allow-download]` | Fuse cheap layout onto the model. Two layers, both offline and free. LINE layer: pdftotext -tsv indentation and margins as each line's `_geom` — the substrate the algorithm/itemize/equation-number detectors read. OBJECT layer with --layout: the page LAYOUT DETECTOR's boxes for the objects whose printed form is not their text, which is the one thing a text match structurally cannot place — an inline formula's text is `ax^2+bx+c = 0` and the page carries a picture of it. Chosen by a MONOTONE WALK between the objects the text match DID place, so no object can take a box outside its own neighbours, and where the window holds no box of the right class the object keeps NONE (a wrong box cannot be detected downstream). This is the OCR path used for nothing but geometry: `yololayout` is run for its boxes, the words come from the source, nothing is bought. MEASURED on arXiv 2402.13444v1: the merged route left 54 of 131 elements with no box; with --layout and the bibliography's own entries matched, 8 remain. |
| `pdfdrill tiddlers <pdf> [--bibkey BIBKEY] [--embed] [--force] [--no-embed-svg] [--update UPDATE]` | Emit a TiddlyWiki JSON tiddler array (latex/displayMode/canonical_uri/width/height) for quick inspection; --bibkey KEY sets the title prefix + filename. Diagram SVGs inline by default; --embed-svg=false writes them to .drill/svg/<title>.svg and references via _canonical_uri (leaner store) |
| `pdfdrill translate <pdf> [--to TO] [--from FROM_] [--limit LIMIT] [--force]` | DeepL-translate the document IN PLACE (--to EN-US --from RU): writes the changed tiddler file (translated text field) AND a bi-layer Markdown <bibkey>.md (translation + hidden source, CSS toggle); original kept under <field>_source (needs DEEPL_API_KEY) _(network)_ |
| `pdfdrill lists <pdf> [--force]` | Nest flat ListItems into recursive List blocks using fused indentation (auto-chains geometry) |
| `pdfdrill algorithms <pdf> [--force]` | Reconstruct Algorithm blocks from MathPix pseudocode lines (caption + indented steps) |
| `pdfdrill annotate <pdf> [--force]` | Promote hyperlink annotations into the model as first-class Link nodes (uri + rect Region) |
| `pdfdrill score <pdf> [--force]` | Score equations by cross-provenance agreement + snip confidence; flags review candidates |
| `pdfdrill nlp <pdf> [--limit LIMIT] [--pages PAGES] [--types TYPES]` | Stanza NLP over prose (POS/lemma/dependency + NER → props['nlp']); --limit N --pages N --types T,T  (optional [nlp] extra) |
| `pdfdrill escalate <pdf> [--limit LIMIT]` | Phase-3: export flagged equations for a second LLM reading; --limit N |
| `pdfdrill relearn <pdf>` | Phase-3: re-score after ingest; report resolved vs still-flagged |
| `pdfdrill eqnums <pdf> [--force]` | Fuse equation numbers ("(N)") from margin geometry for \|\|FO/\|\|FREF transclusion |
| `pdfdrill adopttranslation <pdf> [--from SOURCE] [--dry-run]` | Adopt the translated prose of an OLDER model of this same document (--from M.docmodel.json): `translate` writes the target language IN PLACE over each prose object's text, so rebuilding the model reverts it and the only record is an older model file. Joins on (type, page, from_line_index, to_line_index) -- offsets into the SAME lines.json, stable across builds where object ids and stream anchors are not. Adopts only keys occurring exactly once on each side; objects a later structural pass created have nothing to copy and stay in the source language, counted. Records the sha256 of the file it came from, because this text was not produced by a translation call against THIS model. No DeepL key, no network. |
| `pdfdrill readme <pdf> [--json]` | Write README.md into the document's folder — what it is, where it came from, every step it has been through, and WHAT WAS PAID FOR. A drilled folder holds up to forty files and says nothing about itself: which route produced the model, whether a paid MathPix conversion is in there, what has been run and what has deliberately not. All of it is already in the sidecar (facts, evidence, pdfinfo, transitions) and readable only by someone who knows the sidecar's shape. SKILL-shaped: YAML front matter for a machine, Markdown below it for a reader, so --json and a person opening the folder get the same answer. Derives nothing — every value comes from the sidecar, the model's build stamp or commands.yaml. Names the steps NOT run, because a property that is not established is absent, not false. |
| `pdfdrill bibliography <pdf> [--force]` | Parse the References section into Reference nodes (citekey/author/year/text) |
| `pdfdrill bibsource <pdf> [--bib BIB] [--bbl BBL] [--force]` | Ingest the author's GOLD bibliography (--bbl file.bbl + --bib file.bib): alpha label↔citekey↔fields, links in-text citations by label. No API. |
| `pdfdrill bibfetch <pdf> [--limit LIMIT] [--force]` | Enrich References with full BibTeX via Perplexity SONAR; --limit N (needs PERPLEXITY_API_KEY) _(network)_ |
| `pdfdrill standalone <pdf> [--id ID]` | P14: compile each display equation's LaTeX as its OWN standalone document and rasterize to PNG (ghostscript 400dpi) — one file per formula named by its identifier, in blob_dir/standalone/ beside svg/. Already-rendered ids are skipped (--id re-renders one). Compile failures are reported WITH their identifiers — a formula that will not compile alone is already a finding. |
| `pdfdrill cdncrops <pdf>` | The scan-crop LAYER: every EQ tiddler's MathPix crop fetched into report-crops/ (left-trimmed, cached), and every TAB tiddler's crop RENDERED there from the PDF — MathPix records no crop uri for a table, so 0 of 351 table rows across the published set had a scan until 461. Declared as a reporttex dependency so steps/--ensure can see it. A keyless model (no CDN uris) still gets its table crops; real math crops need `mathpix` first. _(network)_ |
| `pdfdrill crossref <pdf> [--store STORE] [--query QUERY] [--map MAP] [--k K]` | P10: ONE index over (bibkey, kind, id, signature, evidence). Signatures are supplied per kind and OPAQUE to the index — formulas use the SLT .lg form (mathgold.slt), which canonicalizes latex spelling variants. With <pdf>: index the book's EQ/FO formulas. --query LATEX: ranked matches across all bibkeys (exact=1.0, else line-Jaccard). --map A,B: the formula mapping between two books (exact/near/unmatched buckets) — built for the Heim corpus against the BH3FR formula REGISTER. |
| `pdfdrill modeldiff <old> <new>` | P8: field-level diff of two model JSON files — per changed object the changed fields with old and new values, the evidence path backing the new value (edit_source stamp / a <field>_source twin / the realization carrying it) and the source tag; changed objects with NO evidence path are listed under UNEVIDENCED and counted separately. Added/removed objects listed. |
| `pdfdrill trailingpunct <pdf>` | 025: move a TOP-LEVEL trailing sentence mark (, ; . :) out of each math object's latex into a trailing_punct field — the TiddlyWiki separation made portable: the character lives beside the math (projections re-emit it outside the widget), latex holds mathematics only, and comparison sees neither side's copy. Keeps latex_prepunct, stamps edit_source, idempotent. |
| `pdfdrill latexnorm <pdf>` | 021: join every LONE backslash severed from its command name (a backslash, whitespace, then a letter — LaTeX reads the gap as a control space and typesets the literal letters). Only the severing gap is removed; all other whitespace is untouched and runs of two backslashes (real row breaks) are never changed. Keeps the original as <field>_presevered and stamps edit_source. |
| `pdfdrill tailsplit <pdf>` | P7: split math regions carrying a PROSE tail (MathPix keeps the sentence fragment inside the math region, e.g. mathrm(nach Addition) … mathrm(was im Ver-)) into <id> (expression, tail stripped, original kept as latex_pretail) + <id>.tail (MathTail prose object). Idempotent. Census 2026-08-18: 36 EQ across bh2/BH1org/WDorg4, 0 inline formulas. |
| `pdfdrill generations <pdf> [--written]` | 575's guard. Reports how many distinct BUILD GENERATIONS a set of documents spans — the commit sha, dirty flag and pdfdrill version each model recorded when it was built — and refuses to reduce them to one number when there is more than one. 574 measured what that costs: seven of twenty-one models were weeks older than the rest, and the section total summed across them, 1458, was 34%% below the truth with no defect anywhere in the detection code. Models built before 575 carry no stamp and are counted as their own unknown generation rather than folded into the majority. Takes any number of PDFs, document folders or model paths. |
| `pdfdrill breport <pdf> [--paper PAPER] [--portrait] [--no-compile] [--no-images] [--pages PAGES]` | ALIAS of residuals --pdf. B (B.tex/B.pdf): EVERY row of the document — display equations, inline formulas, tables and image regions — in three columns and no more: the LaTeX MathPix returned, that LaTeX rendered through THIS DOCUMENT'S OWN PREAMBLE, and the picture it was read from. Rows carry their A-state (corrected / unresolved / flagged / doubted) in place, so report.pdf and B cannot disagree about a row. Inline formulas inherit the page, confidence and region of the LINE they were printed in — the only ones they have — and the section says so. B is LaTeX and not HTML because KaTeX renders with no preamble: 482/484 measured \bm at 327 occurrences over 7 documents, \Perp defined by no package across 10, and 11,088 of 11,624 undefined occurrences being the source document's own macros, so an HTML rendering cannot be evidence in either direction. |
| `pdfdrill reporttex <pdf> [--paper PAPER] [--portrait] [--compile] [--no-images] [--formulas FORMULAS] [--findings] [--min-conf MIN_CONF] [--max-conf MAX_CONF] [--types TYPES] [--form] [--render-regions] [--prefer-refined PREFER_REFINED] [--refined] [--no-legend] [--ink INK] [--pages PAGES] [--render-provenance RENDER_PROVENANCE]` | SUPERSEDED for reading by evidence --all-kinds --pdf; kept as the ink chain's measure build. LaTeX formula report (report.tex): one boxed longtable row per EQ/FO/TAB — identifier, page, escaped source, rendered math, and the MathPix scan crop at pixel-exact original size (px2mm derived from pdfinfo + lines.json); the tex.zip unrecovered image regions (TikZ/table/failed-math candidates) close the report. --compile runs the xelatex fixpoint (malformed OCR rows demoted to source-only, never failing the document). |
| `pdfdrill report <pdf> [--scale SCALE] [--embed]` | ALIAS of evidence --kind formula. Full inline+display math report (formula-report.html). --scale N scales each KaTeX render to the CDN image height (1.0=same, 2.0=200%); --embed |
| `pdfdrill members <pdf> [--json] [--force]` | The independent works one PDF holds — `unzip -l` for a proceedings volume, an edited book or a journal issue. One row per member: number, pages, PDF page range, printed page range, title, with the SOURCE of every field recorded beside it in <stem>.members.json. Free, offline, opens no model: the identity and length of each member come from the chapter-opener footer printed on its own first page, the exact title from the PDF outline, and the result is checked against the printed folio on the computed last page. Also lists the pages belonging to NO member (part dividers, indexes) and whether every page is accounted for |
| `pdfdrill memberprofile <pdf> [--json] [--columns COLUMNS] [--force]` | Each member's page properties — which papers in a volume carry display mathematics, tables, listings or no text layer at all. A JOIN of two things already measured (each member's page range from `members`, the pages each property was established on from `profile`), so it reads no page again. Per property it prices the decision: members carrying it, and the pages a paid pass over just those members would bill against the whole volume. Measured on ICDAR 2026: 2,663 pages in four volumes, 591 in the 34 papers worth reading. The `profile` it reads is free and keyless but not instant — it reads every glyph on every page, minutes on a 470-page volume — which is why it is a declared prerequisite and not a flag. A property a page does not carry is ABSENT, printed `-`, not zero; a member whose page range is not established gets `?` and nothing is guessed. Writes <stem>.memberprofile.json |
| `pdfdrill inspect <pdf> [--pages PAGES] [--dpi DPI] [--no-images] [--image-base IMAGE_BASE]` | DevTools-style docmodel inspector HTML (<bibkey>.inspect.html): every DocObject as a hover/click box on the rendered page AND a DOM-like ELEMENTS tree + INSPECTOR pane (region/LaTeX/ props/realizations/alignments) + reading-order REFLOW. Self-contained (embeds downscaled pages); --no-images = boxes-only; --dpi N inlined-page DPI (default 120). Page renders already in <drill>/inspect/pages are REUSED (same document, same DPI, newer than the PDF), so a second run costs no Ghostscript. Reports how many pages carry an image and EXITS 3 when none do — a box on a blank page is a failed inspector, not a quieter one; --no-images asks for that and exits 0 |
| `pdfdrill folder <dir>` | Build the full structure for every PDF in <dir> from existing |
| `pdfdrill injectlatex <pdf> [--tex TEX]` | INJECT the author's LaTeX source (.tex/.tgz, arXiv e-print auto-downloaded) as a competing `tex` provenance on each matched equation AND each matched inline formula (original+expanded LaTeX; an equation matches on similarity, an inline formula on an exact key — it is too short for a threshold). INPUT direction (was `latex`); for LaTeX OUTPUT use `latex`. --tex <path> |
| `pdfdrill merge <pdf> [--tex TEX]` | Merge gold LaTeX prose onto a layout skeleton (MathPix OR born-digital pdfminer/pdfplumber OR gemmaocr — and a model the RETIRED tesseract lane left on disk still merges, though no new one can be built): the model's Paragraphs fix the boundaries + regions, the author LaTeX supplies the text (LaTeX always wins; original kept as text_source). On a born-digital 2-column paper this DROPS the column interleaving + arXiv margin watermark from the prose. Refuses a source-built model (already gold). Needs a model + a LaTeX source. |
| `pdfdrill fontspans <pdf> [--pages PAGES]` | The pdfminer LEG: recover the local formatting MathPix flattens — bold headings, bold/italic key terms, COLOURED runs (red/blue link text), small footnotes/captions — from the born-digital glyph layer via pdfminer.six (fontname/size/CTM/colour). Writes <bibkey>.fontspans.json, attaches per-page emphasis onto Page objects + fuses inline emphasis onto the merged Paragraphs by page-fraction overlap, and cross-checks visual bold+larger headings against the model Sections (confirms matches; flags missed headings as repair candidates). Born-digital only. |
| `pdfdrill latexbook <tex> [--no-svg]` | One-shot source-only pipeline from a .tex book: model + TikZ/table SVGs + KaTeX report (no PDF, no MathPix) |
| `pdfdrill markdown <md>` | Build a source-only model from LLM-summary Markdown (yt2tw route): sections/paragraphs/math/lists + cite{} commands linked to the gold ```bibtex appendix (or the numbered References list). --bibkey K |
| `pdfdrill identifiers <pdf>` | Front-matter scan (scoped by the booktoc offset): checksum-valid ISBN/ISSN/DOI/arXiv + German ids + ALL-CAPS named-entity candidates (publisher/author) |
| `pdfdrill booktoc <pdf>` | Greppable TOC with printed→PDF page alignment (front-matter offset from title↔section matches): grep a chapter/section name → its PDF page |
| `pdfdrill conserve <pdf> [--json] [--limit LIMIT] [--gate]` | CONSERVATION CHECK of the emitted projection (read-only, fixes nothing): three counts — objects the TiddlyWiki projection never places under a parent, mathpix_lines anchors no object claims, and anchors two or more objects both claim (the "this footnote carries its neighbour's text" class). The projection is built IN MEMORY from the model, never read from disk. Per-type breakdown + named examples; --json for the full record. --gate (656) turns it into a RATCHET: classifies unreachable objects as by-design (a verified route) or a violation, checks violation counts against the checked-in baseline (conserve_baseline.json), and exits nonzero on any new type, increase, or decrease (a stale baseline). Pairs with `residuals`, which measures the input side. |
| `pdfdrill gaps <pdf>` | Report MISSING information (cohomology-as-linter): acronyms used but never expanded, undeclared math symbols, novelty claims without citations, unmatched in-text citations |
| `pdfdrill llmtext <pdf> [--delimiter DELIMITER] [--no-split]` | Flat LLM dump: per unit the tiddler title + paragraph text / formula latex, document order, units split on double line breaks + separated by --delimiter (default %%%%); empty formulas skipped |
| `pdfdrill quantities <pdf>` | Quantitative-layer report: quantities by kind (number/ratio/money/count/ named_metric/derivation), measurements, verification tally (verified/refuted/ uncheckable via VER.EQ.RECOMPUTE) + the top refuted item. Needs `pdfdrill enhance --only quantity,measurement,concepts` first |
| `pdfdrill ask <pdf> <question> [--precision PRECISION] [--json] [--k K]` | STRICT grounded answering (verified-only mode): retrieve top-k units, compose answer parts labeled grounded (span-verified) / derived (VER-recomputed) / proposed (mere retrieval); --precision P withholds proposed parts (and says so); no grounded part → explicit no-grounded-answer, zero paragraphs quoted. On a fresh model it usually WITHHOLDS (nothing is span-verified yet) — for practical question-answering use `retrieve` (grounded context) + synthesis as the primary path; `ask` is the strict verified-only mode. Proof block with witness ids + recompute details; the turn persists via chatlog |
| `pdfdrill mathcheck <pdf> [--limit LIMIT]` | Formula QC: flag FLATTENED formulas (a visual/keyless reconstruction that linearised a 2-D equation instead of LaTeX — subscripts dropped, eq-number mashed in); steers to remath to rebuild |
| `pdfdrill mathir <pdf>` | Canonical math layer: parse each FO/EQ macro-expanded LaTeX into a canonical tree (SymPy, anchored by its srepr) and persist it under props['math'] — first backend of many (Lean4/FriCAS/ Mathematica/SMT-LIB/GraphRAG planned off the same tree). Needs the [math] extra. |
| `pdfdrill conclusion <pdf> [--limit LIMIT]` | Retrieve the document's CONCLUDING paragraphs — the actual outcome (the Abstract gives only goal+method, not results). Finds the conclusion section by a heading heuristic over the TOC/Section captions (strong match before References/Appendix), else the final body paragraphs. |
| `pdfdrill enhance <pdf> [--only ONLY] [--skip SKIP]` | Run the uniform enhancement PASS PIPELINE over the model IR — an ordered, dependency-aware sequence of idempotent passes (frontmatter/math/citation/concepts/abstract/toc/index/summary). Loads the Document once, runs the passes, persists once. Projectors consume the enriched model. |
| `pdfdrill clean <pdf>` | Strip MathPix LaTeX residuals from the model: a leading section* command merged into a paragraph -> the title alone + kind/refnum fields (so semantic analysis sees plain text) |
| `pdfdrill locate <pdf>` | Locate embedded images on their pages (canonical pt/top-left coords + normalized [0,1] + PDF object number), detect full-page/template images, and COMPARE to MathPix regions (IoU) incl. MathPix-only figures |
| `pdfdrill inkcoverage <pdf> [--ink INK] [--page PAGE]` | Classify inkdrill ink components against this document's MathPix regions - inside / MISSED (content MathPix did not report, e.g. the rules that draw a table) / straddling / overlapping / empty region, with member ids per page |
| `pdfdrill inktree <pdf> [--ink INK] [--page PAGE]` | Merge inkdrill ink blobs under the MathPix regions that contain them - flat nodes with parent + parent_type, plus the three residual classes (orphan / straddler / tie) that audit the result |
| `pdfdrill inktables <pdf> [--ink INK] [--page PAGE]` | Adjudicate table structure between the model's tables and the ink - a ruled table's HOLES are its cells (52 holes = 13x4), booktabs has none, and the hole count travels so the discriminator is visible |
| `pdfdrill rulebook <pdf> [--force]` | Claims/definitions -> kitems (fixpoint, evidence spans) -> rulebook.md: one supported/accepted statement per line with a [->k:hash] drill-down anchor + kitem tiddlers |
| `pdfdrill svg <pdf> [--limit LIMIT] [--force]` | Render TikZ diagrams + tables to SVG via latex->dvisvgm (KaTeX can't); embeds in the report |
| `pdfdrill stex <pdf> [--stex] [--compile]` | Project the semantic graph to enriched LaTeX: acronyms/glossary/Table-of-Symbols/index (--compile runs lualatex), or sTeX smodule/symdecl/symref (--stex). Needs `semantic` first |
| `pdfdrill pyramid <pdf> [--dpi DPI] [--force] [--offline]` | Build a local 600-DPI Deep-Zoom (DZI) pyramid for the doc (Ghostscript render + pyvips tiling) → <drill>/viewer/ — the MathPix-free image source backing `imageserve` (cdn crop drop-in) + the deep-zoom viewer. Needs ghostscript + pyvips/libvips |
| `pdfdrill imageserve <pdf> [--port PORT] [--dpi DPI] [--background]` | Serve the doc's local pyramid as a MathPix-free image source: a drop-in cdn.mathpix.com (/cropped/<id>?top_left_x=… assembled from the 600-DPI tiles) PLUS the deep-zoom viewer (/viewer.html). Run `pdfdrill pyramid` first. Foreground (Ctrl-C) unless --background. The bun drillui bridge spawns this and proxies /cropped,/tiles,/viewer.html |
| `pdfdrill lean <pdf> [--limit LIMIT] [--force] [--emit-only]` | Export theorems to Lean 4: STORE LLM-generated Lean per Theorem (props/tiddler lean4 field, like bibfetch) then PROJECT <bibkey>.lean from the stored code (sorry-stub if ungenerated). Needs theorem envs from a LaTeX-source build _(network)_ |
| `pdfdrill scikgtex <pdf> [--compile]` | Project to SciKGTeX-annotated LaTeX → compiled PDF carries ORKG contribution metadata (title/authors/field + research-problem/method/result roles + numeric facts + bib-DOI links) as XMP/RDF. --compile (lualatex + vendored scikgtex) |
| `pdfdrill skill [--emit EMIT] [--json] [--check]` | Emit/serve the bundled SKILL folder (--emit DIR \| --json \| --check) |
| `pdfdrill docs <pdf> [--titles]` | ONE LINE per document in a session (title + bibkey) — the compact counterpart to bibtex; on a single doc, its title |
| `pdfdrill mdcheck <pdf>` | RUNG 1 of the reader ladder, and the cheapest check there is: does this document's Markdown projection make structural sense? No reference, no key, no render — only the `.md` and the reading. Four classes, each measured on d09 section 1.1: E3 a display equation emitted as a heading (`## p = p + e E(tau)dtau, (1.5)`), so the maths is neither isolated nor delimited; E1 a heading one level SHALLOWER than the heading it continues (`### 1.1 Classical Dynamics ...` then `## of Strong Plane ...`), which is a hierarchy that cannot be read; E4 a heading opening with a lowercase connective, which is a wrapped line and not a heading; E2 a second heading at the same level with no prose between, which is one title broken across lines. ONE LINE ONE ERROR (the classes overlap; strongest wins) so the rate means something. THE VERDICT TURNS ON THE WORST PAGE, never the document mean — d09 scored 0.494/page over 514 pages and 7 errors on page 1, and the mean would have passed the projection the owner had just condemned. The ladder (owner, 2026-11-02): this under 1 error/page, THEN a Gemma4 single-page comparison, THEN page-by-page MathPix (`linescmp`). Running the last one first is how a 514-page book came to be audited by hand. |
| `pdfdrill linescmp <pdf> [--reference REFERENCE]` | Score this document's lines.json against ANOTHER reading of the same pages — per reference line, whether we found it at IoU>=0.5, the median IoU, type agreement, and our boxes that match nothing. The acceptance test for a reader, and it costs nothing; boxes are normalised per page, so two readings at different resolutions compare. Complements `conformance`, which compares type DISTRIBUTIONS and declines the alignment: that one says what a reading is missing, this says whether what it has is in the right place. |
| `pdfdrill spend <pdf>` | What this document's paid model calls have cost, read back from the call log — provider usage per call, tokens, and the EUR estimate. The provider's own dashboard stays the authority on the remaining balance. |
| `pdfdrill conformance <pdf> [--library LIBRARY] [--all]` | 879 Phase 0 — HOW FAR IS OUR lines.json FROM MATHPIX'S VOCABULARY, measured per line type and per line field on every document for which a MathPix reading is held. pdf2mmd is to become a complete MathPix replacement with a fully compatible lines.json, and nothing could say how far from that it was; "full compatible" was an opinion about an eighteen-plus-type vocabulary, which is not something anyone can act on or finish. Measured on sigma26-075: 8 of 18 types emitted, missing list_item (55), equation_number (40), simple_cell (29), qed_symbol (19), table_row (10), diagram (9), table_column (6), table (2), chart (2), abstract (1), and the four cell_* fields that ARE the table geometry. Compares DISTRIBUTIONS and not a 1:1 alignment: the readers segment differently (1,068 lines against 993 on the same 26 pages), so an alignment needs region-overlap thresholds and every number would carry them, while "this type appears 55 times and zero times" needs none. Builds our reading IN MEMORY and WRITES NOTHING — the on-disk lines.json for these documents is whatever last wrote it, and a conformance check that modified what it checks would be the worst kind of instrument. The reference is MathPix and MathPix is NOT TRUTH: a type we do not emit is a gap in compatibility, not evidence that our reading is wrong. |

### Build / extract

| Command | Returns |
|---|---|
| `pdfdrill glyphlines <pdf> [--force FORCE] [--only lines]` | Read the PDF with our glyph reader and write a TYPED <stem>.lines.json — the docmodel every projection is built from. pdfdrill's own keyless reader emits TWO line types (text, math: 910/5 on 2609.24972), so the twenty modules that build Table, Diagram, CodeListing and Section from typed lines have nothing to work with and the keyless lane tops out at paragraphs; MathPix emits sixteen on a comparable paper and reaches 530 of 530 objects boxed. This hands the SAME pipeline a richer stream: code with its language (the monospace grid plus the drawn frame — the one reading the glyph reader does better than MathPix), section_header with its level, equation (indent past the body margin), equation_number absorbed into its display, math, diagram (clustered vector art), text for everything not established. Nothing is guessed: an unmeasured line stays text. Then `model` ingests it as it ingests MathPix's and every projector — latex, tiddlers, markdown, report, compare — works unchanged. Free, keyless, offline, and in this tree (src/pdfreader, 834); whose patched pdfminer is not importable here. A MathPix lines.json is never overwritten without --force. |
| `pdfdrill mergesource <pdf> [--source SOURCE] [--page PAGE]` | Merge the AUTHOR'S LaTeX source into the PDF reading: <stem>.lines.json becomes <stem>.merged.lines.json. The source is compiled with SyncTeX (pdflatex, else xelatex) ONCE per source, kept in a latexin-cache folder beside the PDF (or $PDFDRILL_LATEXIN_CACHE) by the hash of its files, which says on which page and in which box each source line was set. On a page whose compile prints the same ink as the PDF, each display of the reading takes the author's display, and each inline formula the author's formula set in its line when they read alike (a token the PDF read that the source lacks refuses; at most two misread tokens), macros expanded, the page's equation number kept; rows the reader split off one display are folded into it and kept for audit. A table takes the author's cells from the tabular set in its box: the same grid keeps the reader's cell regions; another grid (a cell split over two rows) is rebuilt from the author's cells, each placed over the reader cells its text holds; the normalised tabular is kept as latex_tabular. Each table and drawing (tabular, tikzpicture, tikzcd) on such a page is cut from the author's compile as a vector PDF into <stem>.crops/, at its SyncTeX box (in a scaled box, the reader's table at the box's proportions), edges on clear rows; kept only where it agrees by ink with the PDF (0.95). On a page of other ink (other fonts, another build) no box holds: a formula takes the author's only when it reads exactly alike, by text, with the source set on the compile's page and its neighbours. Prose is untouched. Free, keyless, offline. T-0214; the board's "merged" column. |
| `pdfdrill unpack <pdf> [--match MATCH] [--out OUT] [--prefix PREFIX] [--dry-run]` | Hand members of a volume on as their own documents — `unzip archive member`. --match is a case-insensitive regex over the member TITLES and is REQUIRED (a 148-member volume unpacks to about 550 MB, so there is no default); a title match is a candidate list, not a judgement of relevance. Each member becomes a library document folder with volume-provenance.json and its own title + DOI in the PDF metadata, so it does not inherit the volume's title. --dry-run names what would be written |
| `pdfdrill equations <pdf> [--force]` | Write <stem>.equations.json — one row per equation with its LaTeX, its crop region (250 dpi, y down) and what is known about how complete each is. 865: this artefact already existed and was produced ONLY by src/pdfreader/pdf2mmd.py main(), which has had no console script and no CLI route since 835 — so the file every equation list is built from was invisible to the planner, to `status` and to `--ensure`, and existed for 20 documents of the 1,699 with a model (audit A4's shape, the one that had to promote `reporttex` out of tools/). It reads with the glyph reader and writes ONE file: the <stem>.lines.json reading is NOT rewritten, because every inkdrill mark set hashes it through `measured_against` and re-emitting it would invalidate nineteen documents' measurements to produce a table that does not depend on it (863). |

### OCR / model pipeline

| Command | Returns |
|---|---|
| `pdfdrill glyphscan <pdf> [--force] [--no-dict] [--math] [--pages PAGES] [--self-taught] [--hybrid] [--overlay]` | Read a SCAN's WORDS from its pixels with GLYPHDRILL3 — free, no key, no GPU, about one page per second. This is the lane that did not exist: a scan with no text layer and no author's source had only the geometry lane (a box and a type per line and NO WORDS). `gd3`'s compiled-in fonts read no scan either, so a scanned document is read with ITS OWN DICTIONARY, learned once from five of its pages read by any reader — and with a local host declared (`pdfdrill doctor`) those five are free too, so the document costs five pages of a local model and then nothing. The chain: `gd3-learn pick` names the five pages; a reading already in the sidecar is the teacher whoever read it (drop a MathPix reading of those pages in and it is used); otherwise they are read by the model lane INTO THE SIDECAR, because a reading of five pages must never land on the document's own lines.json; `gd3-learn learn` writes the dictionary beside it, keyed by the PDF's sha256, and a dictionary whose labels are too weak (its own gate: label rate 0.40, leave-one-page-out 0.85) is REMEMBERED so the pages are not read again for the same answer; then `gd3 --refs` reads every page. With no free teacher (keyless, or the reader does not answer) the compiled-in fonts read it, as --no-dict does, and it says so on stderr: nothing is bought, and nothing is remembered, so a teacher that answers later teaches with --force. Every path is explicit, so GLYPHDRILL3's own cache is never touched and nothing is written into that tree. Needs that tree: declared (`glyphdrill3` on PATH, `glyphdrill3_home` in ~/.config/pdfdrill/config.json, or PDFDRILL_GLYPHDRILL3), else a BUILT ~/GLYPHDRILL3, which it names on stderr and in the reading (gd3.home, gd3.found_by). _(network)_ |
| `pdfdrill remath <pdf> [--pages PAGES] [--force]` | Keyless MathPix replacement: rebuild MathPix-quality Markdown (LaTeX math) from rendered pages via Claude delegation, so transclusion works without a MathPix key |
| `pdfdrill gemmaocr <pdf> [--force] [--rebuild] [--strips STRIPS] [--pages PAGES] [--nup NUP] [--nup-order NUP-ORDER] [--no-layout] [--allow-download] [--geometry-only]` | Read a scan with the MODEL lane (Gemma-4: a LOCAL Ollama host for nothing, else Makora/Novita, metered) and write a MathPix-shaped lines.json beside the PDF — the same two files under the same names as `mathpix`, with top-level source "gemma4-ink-yolo" saying it was not bought. Five stages, one of which costs money: SPLIT each sheet into the printed pages on it (`--nup`; a sheet is not always a page), DETECT the layout (`yololayout`, offline), WHITEN the figures so the model stops transcribing a picture, READ each printed page in strips (PAID), then ASSEMBLE — the detector's display boxes anchor the ink alignment, the reading comes back to SHEET coordinates because `page` indexes the PDF's own pages everywhere downstream, and one last pass repairs every box against the page's ink. Types, containers and text_display follow MathPix exactly, so `model`/`inspect` and every projector read it without knowing which reader ran. PAID AND METERED: the estimate is refused against PDFDRILL_OCR_BUDGET_EUR before the first call — counted in PRINTED pages still to be read, which for a 2x2 sheet is four times the PDF's page count — every call's usage goes to the call log (`pdfdrill spend`), and pages already on disk cost nothing (--force re-reads and re-spends). FREE WHEN THE ROUTE IS LOCAL: the same model runs on a local Ollama host (`ollama_host` in `pdfdrill config`, or PDFDRILL_OLLAMA_HOST; `pdfdrill doctor` says whether it answers), and `vision_router` ranks that first because it costs nothing — then no estimate and no budget refusal apply, and none is printed. A page the model did not read to the end (it looped, or it ran to the token ceiling) is reported as INCOMPLETE and says so in the reading itself (`ocr.incomplete`), because a page read a third of the way through must not arrive looking like a page. _(network)_ |
| `pdfdrill yololayout <pdf> [--force] [--pages PAGES] [--allow-download]` | Detect page layout with the DocLayout-YOLO + PDF-Extract-Kit MFD detectors and cache one TSV per page beside the document — display formula and equation-number boxes, figures, tables, running heads, and inline formulas. OFFLINE and free, but it runs in a SEPARATE interpreter (torch), so it is wrapped the way poppler and ghostscript are: PDFDRILL_YOLO_PYTHON names it and `pdfdrill doctor` reports it. What it supplies is the geometry the ink cannot: the ink alignment is one monotone walk down the page and a display formula is several rows and one item, so its extent has to be guessed — MEASURED on penev_A, 5 of 116 display formulas boxed by the ink alone against 110 with these boxes as anchors. `gemmaocr` runs it itself and reuses the cache; this command exists so it can be run, inspected and scored on its own. |
| `pdfdrill visionocr <pdf> [--ingest INGEST] [--dpi DPI] [--pages PAGES] [--force]` | PAID WHEN KEYED, keyless otherwise — agent-delegated EQUATION OCR: rasterize each page → the running Claude reads the math → fold {page,number,latex,kind} records into the lines.json as real Equation nodes (number paired by geometry). The keyless math route when a text-only reading built a doc prose-only (NEEDS_VISION_OCR) _(network)_ |

### Extraction

| Command | Returns |
|---|---|
| `pdfdrill md <pdf> [--pages PAGES] [--image-base IMAGE_BASE] [--lang LANG]` | Markdown from the unified model — headings, prose, IMAGES as links and TABLES as pipe tables, no transclusions (R3). THE OUTPUT IS THE MATHPIX DIALECT, because the corpus is written in it: `$…$` inline and a `$$` fence on its own line (the delimiters pdfdrill asks MathPix for on the wire), `#`/`##` headings, pipe tables, `![](…)` with no alt text, a caption as plain text, and NO YAML front matter. A genuine MathPix .md still on disk WINS over every projection and is served untouched — it was paid for, and `<bibkey>.md` is the one filename both it and this command own; 41 bought downloads in the library were lost to a projection before that was enforced. Then the model, then the text layer. --image-base points MathPix-shaped crop URLs at a local crop server (pdfreader/inspectserver.py or tools/imageserver/mathpix_server.py) so a figure with no fetched crop still resolves in a Markdown reader. |
| `pdfdrill structmd <pdf>` | Markdown from the PDF's OWN logical structure tree (/StructTreeRoot): real pipe tables from /TR//TH//TD, headings from /H1../H6 through /RoleMap, lists from /L//LI, and artifacts (running heads, folios, watermarks) excluded for free because they are not in the tree. For a TAGGED PDF this is the authoritative reading order — the geometric `md` route guesses it, which on ISO 32000-2 cost 11,036 tagged cells for 1 markdown table. Refuses rather than falling back when the file has no usable tree. Writes <stem>.struct.md. |
| `pdfdrill page <pdf> <n>` | Single page text extraction |
| `pdfdrill distill <pdf> [--embed]` | A distill-structured single-file reading view (<bibkey>.distill.html): the Anthropic/Distill v2 article skeleton (named-column grid, runtime TOC, LATE-BOUND ?? figure/eq refs, hover cite/footnote popovers) rebuilt from the docmodel — self-contained, no template JS, KaTeX from data-latex. Auto-chains model; --embed inlines CDN crops. Citation popovers need bibliography/bibsource first (else graceful). |
| `pdfdrill injecttiddlers <pdf> [--source SOURCE] [--apply]` | PULL hand corrections from a TiddlyWiki tiddlers.json INTO the docmodel - INPUT direction, like injectlatex. The wiki is the editing surface ("to change formulas and correct errors I would always prefer Tiddlywiki", owner 2026-11-12) and the model is what every projection reads; `tiddlers --update` already merged wiki hand-work onto a fresh projection and stopped at <bibkey>.update.json, and this is the step that was missing. A field is imported ONLY where the correspondence can be PROVED: the model is re-projected and a tiddler field is written back to a prop only when the fresh projection reproduces that prop's value verbatim - measured on BH2, that admits 5,212 formula/equation `latex` fields and refuses 651 of 656 Paragraph `text` fields, because a paragraph's text is rebuilt from the reading stream rather than taken from props. Everything refused is reported WITH ITS REASON. DRY RUN unless --apply. Never creates or deletes an object, never writes latex_raw/latex_original/latex_author or a <field>_source twin, and NEVER REBUILDS (a rebuild regenerates object ids and would throw away the title mapping it works through) |
| `pdfdrill repoinit <dir> [--username USERNAME] [--title TITLE]` | Scaffold a GitHub-repo TiddlyWiki document-set layout (tiddlywiki.info with katex+markdown, package.json, .gitignore, .nojekyll, pdfdrill-repo.json, tiddlers/, files/). Offline; the standalone index.html is built later by `npx tiddlywiki . --output . --build index`. |
| `pdfdrill publish <dir> <pdfs> [--username USERNAME] [--title TITLE]` | Fill a document-set repo from drilled PDFs: export each doc's tiddlers into tiddlers/<bibkey>/ (shared template tiddlers deduped across the set), copy PDFs + tiddlers.json into files/, refresh the Documents landing tiddler + pdfdrill-repo.json. Auto-scaffolds via repoinit. Offline; build index.html afterwards with `npx tiddlywiki . --output . --build index`. |
| `pdfdrill rename <pdf> <name> [--bibkey BIBKEY] [--dry-run]` | Rename a drilled FOLDER (and optionally its bibkey namespace) WITHOUT a rebuild. Moves the directory and its <stem>.* files, retargets the PATH and IDENTIFIER fields inside model / sidecar / tiddlers / report.tex, moves the bibkey-named crops and OKF bundle, and records the prior names in meta.folder_history and meta.bibkey_history. Never substitutes the old name as a string: an arXiv folder is named for the arXiv id, which is printed on page 1 and therefore sits in the OCR text, the PDF title and the derived BibTeX. Never rebuilds, so translations and in-place enrichments survive. |
| `pdfdrill okf <pdf> [--out OUT] [--bibkey BIBKEY] [--semantic]` | Project the docmodel into an OKF (Open Knowledge Format) BUNDLE: one Markdown-with-YAML-frontmatter file per knowledge unit (required `type`) + a reserved index.md, cross-linked by [label](./unit.md) markdown links. OKF is the tiddler bundle re-serialized; the .md files open in drillui like any markdown. Written to <drill>/okf/<bibkey>/ (or --out DIR). |

### Query

| Command | Returns |
|---|---|
| `pdfdrill fetch <pdf> <layer> [--section SECTION]` | Retrieve stored Markdown |
| `pdfdrill occurrences <pdf> [--type TYPE]` | Emit <bibkey>.occurrences.json — a per-element region list (page + top_left_x/y/width/height + tiddler title) for the optional EXTERNAL image-enrichment tools (locate an element on the rendered page by region, no content matching). Region-bearing types only: Equation by default, --type adds Table/ Picture/Diagram. Inline Formula excluded (deduped, no per-object region). |

### Planning & automation

| Command | Returns |
|---|---|
| `pdfdrill plan <pdf> <question> [--goal]` | Show what steps are needed to answer a question — or, with --goal <capability>, the ordered commands to establish that capability, clobber-checked against what the doc already holds (refuses a plan that would rebuild the model and silently destroy a held enrichment like LATEX_INGESTED). |
| `pdfdrill make <pdf> <goal> [--goal]` | Establish a capability GOAL: plan the ordered commands (clobber-checked against what the doc already holds), then execute them — recording proofs, stopping at the first failure. A plan that would rebuild the model and destroy a held enrichment is REFUSED and nothing runs. |
| `pdfdrill drill <pdf> [--full] [--no-inspect] [--self-taught] [--hybrid]` | ONE COMMAND, THE WHOLE WAY — the cheap probes (size, fonts, abstract, toc), then `route` to pick the lane and SAY why, then the lane, then the model, then the free detector geometry (`geometry --layout`), then `inspect`. Ends with an inspect.html you can open. It stopped at Markdown before, which on an arXiv paper left a geometry-less source model on disk and an inspector with 131 elements and 131 missing boxes. Everything it runs is OFFLINE AND FREE: when the lane costs money it is NAMED with the exact command and not run, and `drill` again afterwards finishes the rest. --no-inspect stops before the inspector; --full wipes the sidecar and re-runs from cold. EVERY PART IS TIMED: the report ends with one line per part, the total, and the per-page rate, which is the only figure that transfers to a document of a different length. EXIT STATUS: 0 when a reading was made, and 3 when a lane was REPORTED AND NOT RUN — the install cannot run it (no NumPy, so no free lane) or it costs money and `drill` never spends. In both cases there is no inspect.html, which is what `drill` promises, so a script can tell without parsing prose. Everything before the lane still ran, and the message is the same as it ever was. Also 3 when the inspect.html was written WITHOUT page images (no Ghostscript): the file opens, the element tree works, and every box sits on a blank page — the same promise unkept, so it reports the same way. |
| `pdfdrill steps <cmd> <pdf>` | Show the prerequisite chain for a command (what's done, what --ensure would run) |
| `pdfdrill combine <docs> [--out OUT] [--force]` | Merge several drilled docs into ONE combined store (--out FILE) for MULTI-DOCUMENT chat/retrieve; pools prose/math/concepts, ids namespaced <bibkey>:<id>. Each input must be drilled (model) first |
| `pdfdrill reconcile <pdf> [--mathpix MATHPIX] [--adopt-all]` | Dual-route reconciliation (parallel MathPix + pdfminer.six): keep the pdfminer model's STRUCTURE (citations/figrefs/transclusions/front-matter) + GEOMETRY (self-contained inspect), correct its garbled MATH with MathPix's clean LaTeX, region-matched (per-aspect best-of). Runs the math-garble QC always; adopts MathPix when a `--mathpix LINES.json` source is present (else reports the garble + next step). Geometry never touched; original kept as latex_pdfminer. |
| `pdfdrill context <pdf> <query> [--type TYPE] [--concept CONCEPT] [--section SECTION] [--k K] [--max-tokens MAX-TOKENS] [--aspect ASPECT] [--out OUT]` | Project the docmodel into an LLM CONTEXT (deterministic structural RAG): select typed objects by free-text query + --type/--concept/--section, rank (structural/IDF now; pluggable per-aspect embedding rankers later), render Markdown blocks with metadata + object ids under --max-tokens N. The LLM sees a projection, never the whole doc or a filename. Also accepts a combined store. |
| `pdfdrill retrieve <pdf> <question> [--k K] [--json]` | Transform a question into grounded context: top-k relevant drilled units (the chat-proxy enrichment / future-SKILL seed). Also accepts a COMBINED store (multi-document) |
| `pdfdrill chatlog <pdf> [--question QUESTION] [--answer ANSWER] [--units UNITS] [--model MODEL] [--verdict VERDICT]` | Store one Q&A turn: append the transcript + emit the answer as a kitem in the semantic graph (provenance qid=ask) |

### Reporting

| Command | Returns |
|---|---|
| `pdfdrill handover <dir> [--ready-only READY_ONLY] [--json AS_JSON]` | The pages-CLI handover list: one line per DOCUMENT under a directory, KEYED ON FOLDER PATH, with the title carried as a display field only. Asserts at runtime that the row count equals the number of distinct paths and refuses to emit the list otherwise, so a title collapse cannot put one document's short measurement under another's full heading. Enumerates through sidecar.iter_documents (a directory is not a document, and report.pdf is not an input). Each row: path, bibkey, title, pages, equations, residual distribution, refined-row count, and either READY or the checks blocking it. |
| `pdfdrill inkconvert <pdf> [--force FORCE]` | Convert inkdrill's report.compare.tsv into report.ink.json. The TSV carries NO identifiers, so they come from report.tex positionally, in table order — and two things make that safe, both ASSERTED rather than assumed. The TSV holds one all-zero row per page (the legend footer, whose Rendered and Scan cells are blank because the legend spans all columns); those rows are dropped, because an all-zero pair scores distance 0 and would otherwise be classified CLEAN, an absent reading taking the best class. After dropping them the row count must equal the identifier count exactly, or the command REFUSES rather than letting zip() truncate silently. Reports footers_dropped, display_pages and the class distribution. |
| `pdfdrill inkjudge <pdf> [--candidates CANDIDATES] [--out OUT] [--provenance PROVENANCE] [--no-solo-rerun] [--allow-renamed-stem]` | Judge candidate LaTeX against this document's own scans, BY INK. Each candidate from --candidates (JSONL in the cascade shape: row_id, latex, and optionally crop_sha256 and provenance) is injected as a latex_candidate realization and the ink chain is run with --render-provenance, so the distance is measured between the CANDIDATE's rendering and the crop cut from the page. Three answers: exact (distance 0), differs (the distance), does_not_compile. STRING EQUALITY IS NOT THE VERDICT -- measured on 300 confirmed rows, the string score and the ink rank two readers oppositely (82.3/66.7 % one way, 73.7/89.9 % the other), because the string score ignores \left/\right, spacing, environment names, braces and \operatorname vs \mathrm. does_not_compile is read from the report's own text, NEVER from the `unrendered` flag, which errs both ways: four unrelated non-compiling candidates each came back flag `weak`, distance 10, rendered TRUE (the ink of the italic words "(not rendered)"), and a VALID wrong answer came back flag `unrendered`, rendered FALSE, at the same distance it scores alone. And one bad candidate spoils another row's verdict in the same build, so every suspect row is re-judged ALONE and the solo verdict counts (rule registered 2026-11-13). Rows naming another document are ignored, so one file can be handed to every document an arm covers; a candidate whose crop_sha256 disagrees with the crop on disk is REFUSED, not scored. |
| `pdfdrill inkreport <pdf> [--profile PROFILE] [--preflight-only] [--timeout TIMEOUT] [--pages PAGES] [--only-pages ONLY_PAGES] [--only-rows ONLY_ROWS] [--full] [--accept-stale-geometry] [--prefer-refined] [--render-provenance RENDER_PROVENANCE]` | ALIAS of residuals --measure --pdf. THE ink chain, one command, and the only supported way to produce an ink-updated report: preflight (reads disk, at most ONE crop probe, spends nothing) -> build --no-legend (phase=measure) -> inkdrill measure -> inkconvert --force -> build with legend+ink (phase=reading) -> inspect -> publishready. Each step verifies its own output and the run stops at the first failure, naming it. `--no-legend` is INTERNAL: forgetting it stamped phase=reading and got the measurement refused five steps later (400). Refuses rather than proceeds if a paid step (mathpix/cdncrops) would be needed. Resumable: a report.ink.json newer than the measure-phase stamp skips to the reading build. PGM intermediates are deleted per page. |
| `pdfdrill publishready <pdf> [--json AS_JSON]` | Is this document's report fit to publish? The five-item checklist, evaluated on what is on disk: zero dropped glyphs; a report.ink.json that is not superseded by a newer .REFUSED/.MISPAIRED; residual bullets AND the full legend on the page, with a flat single-class distribution refused as a pairing failure rather than a result; report.pdf, the .md, the inspect.html and report.ink.json all present; and the numbers the index row is built from (pages, equations, residual distribution, refined-row count) readable. Every check names what it looked at, and a check that cannot see its input FAILS rather than passing quietly. Prints the handover line for a ready document. |
| `pdfdrill evidence <pdf> [--kind KIND] [--all-kinds] [--pdf] [--no-images] [--paper PAPER] [--portrait] [--no-compile] [--budget-mb BUDGET_MB] [--marks MARKS]` | EVIDENCE listing, one file per kind (evidence-<kind>.html, or .pdf with --pdf): every display equation, inline formula, table or image region of the document in six columns — Identifier, Page, Conf., LaTeX source, Rendered, Image — unbounded, for lookup rather than reading. Inline formulas show their HOST LINE's page, confidence and picture, and the file says so. The PDF renders through the document's own preamble, which is the rendering that counts as evidence; the HTML is KaTeX and carries the caveat. No ink, no legend, no findings: those are `residuals`. |
| `pdfdrill residuals <pdf> [--pdf] [--measure] [--conf CONF] [--pages PAGES] [--no-images] [--paper PAPER] [--portrait] [--no-compile] [--timeout TIMEOUT] [--budget-mb BUDGET_MB] [--accept-stale-geometry] [--prefer-refined] [--render-provenance RENDER_PROVENANCE]` | THE ACTION LIST (residuals.html, or .pdf with --pdf): only rows with something open, worst first — Corrected (both readings against one scan), Unresolved (does not render through the document's own preamble), Flagged (ink differs, banded on the component delta, the rest stated as a count), Low confidence (MathPix confidence under --conf, default 0.1), Doubted but correct. Six columns plus the ink bullet and code, legend on every page, bounded at 10 pages. The header states WHEN the equations were measured and against which model. --measure runs the ink chain first (the existing inkreport chain; no measurement of inline formulas exists yet). Reads report.ink.json as it stands. |
| `pdfdrill regionink <pdf> [--force]` | Measure the report's two image columns with inkdrill (284). Renders each image-table page at 300 and 600 dpi, runs `inkdrill compare` — whose default is the LAST TWO columns, which is why Rendered and Scan are last — joins the result to the build's own row manifest and writes report.regions.ink.json BESIDE report.ink.json. Never merged into it: a row with no LaTeX shows the scan twice and its distance is a self-comparison, not agreement between two sources, so every record carries `duplicated` taken from the manifest rather than inferred from pixels. The join is positional and its count is ASSERTED — a mismatch refuses rather than zipping. |
| `pdfdrill marks <pdf> [--bibkey BIBKEY] [--key KEY] [--build] [--marks-root MARKS_ROOT] [--library LIBRARY]` | inkdrill's formula marks (`tools/formulamarks.py marks`) as a command (673): run it, validate what comes back, write marks.json BESIDE the document, report. Stdout is the only thing parsed (progress is on stderr and is discarded); inkdrill's own `refused` field is reported as a refusal and never as success; `reading_changed` rows are always in the first lines of the report. The key inkdrill actually uses is the LIBRARY FOLDER NAME, tried before pdfdrill's own bibkey/site slug (they differ for every Z-Library book) — the report always says which one matched, and refuses rather than guessing when both resolve and disagree. Stops at the marks file by default; --build also draws the marks onto the evidence PDF's FORMULA kind only (marks never apply to the other three) in the same call. |
| `pdfdrill eqlist [--library LIBRARY] [--out OUT] [--name NAME] [--kind KIND] [--per-document PER_DOCUMENT] [--documents DOCUMENTS] [--only ONLY] [--seed SEED] [--verify]` | Build an equation LIST whose subject is the LIST, not a document: `document, equation no, page rectangle or crop link, LaTeX` drawn ACROSS the binary-generated PDFs in a library. Needed because every reporting layer here takes one document, holds its lock and writes beside its PDF — and InftyDB v1/v2 arrive as certified (image, LaTeX) pairs with no PDF at all, which are rows, not papers. IDENTITY IS (document, page, region), unique by construction (34,317 of 34,317 rows across the 20 documents that have an equations.json); `label` (EQnnnn) renumbers on a re-read and is never a key; `latex_sha16` is a CHANGE DETECTOR, not a key, because 18,945 of 32,449 rows (58.4%) share their LaTeX with another row in their own document ('V' occurs 166 times in sigma26-086). The `ident` field looked unique and is carried only as provenance: it mixes the LaTeX into the hash, so a re-read reads as a NEW row rather than a changed one and a measurement against it is orphaned silently. BINARY-GENERATED IS A PRODUCER-STRING TEST (pdfTeX/LuaTeX/XeTeX/dvips/Distiller/Ghostscript…), stated per document, deliberately narrower than 'has a text layer' (2,869 of 3,024 documents, which counts re-wrapped scans carrying an OCR layer). Each listed document carries its FULL row count and its resolvable, hashed inputs: SELECTION IS NOT CALIBRATION SCOPE. --verify re-hashes every named input and reports what moved. |
| `pdfdrill eqreport [--library LIBRARY] [--out OUT] [--name NAME] [--no-crops] [--reuse-crops] [--compare] [--keep-unrenderable] [--volume-rows VOLUME_ROWS] [--paper PAPER] [--portrait] [--dpi DPI] [--compile]` | The report whose subject is a LIST: writes <name>.table.tex (document \| eq no \| page rectangle \| crop \| LaTeX \| rendered) and <name>.marks-request.json, the inkdrill update. Both land BESIDE THE LIST and never in a document folder, which is why this takes no document lock — the one-writer rule exists because build commands write fixed names beside a PDF, and a lock named after a PDF would serialise two unrelated lists while two runs of the SAME list still collided. It reads documents and writes only into its own output directory; no lines.json, model or equations.json is re-emitted. The marks request separates `calibrate_on` (the document's FULL row set) from `mark` (the listed subset): inkdrill votes the scale per document on up to 400 rows and derives its thresholds from the confidently placed ones, so a bare 20-row subset yields ~5 reference rows and refuses (sigma26-080 refused with n_ref 7). Crops are drawn at pixel-exact original size capped at the column — scaling every crop to the column width turned a 29x38 px \blacksquare into a 50mm square that cost a whole page of the table. Refuses to report on a list that does not validate. NO `requires:` ON PURPOSE: the planner's currency is per-document FACTS held in a document's sidecar, and a list has no document and no sidecar, so `requires: [eqlist]` would name a prerequisite `--ensure` could never discharge and `steps` could never evaluate (test_requires_closure_every_prereq_command_produces_facts catches exactly that). The dependency is real and is enforced where it can be: this command refuses, naming `pdfdrill eqlist --name <N>`, when the list is absent. |

### Other

| Command | Returns |
|---|---|
| `pdfdrill citedrill <pdf> [--limit LIMIT] [--force]` | Drill INTO each citation: find download links (Perplexity + seeded), fetch the cited PDF, stamp drill_status/pdf_url/pdf_json on the Reference |
| `pdfdrill scan <job> [--out-dir OUT_DIR] [--from-dir FROM_DIR] [--device DEVICE] [--title TITLE] [--simplex] [--no-deskew] [--json]` | Acquire paper from the scanner ADF and assemble its lossless PDF (needs the [scan] extra + scanimage; the rig is fixed: ADF duplex @300dpi, deskew measured+applied, raw/ retained, blank sides RECORDED not deleted). Takes no <pdf> — it CREATES one. The job name defaults to a timestamp because it names an acquisition EVENT; the per-document sender-date-type prefix is derived later, after segmentation (one stack is usually several documents). NO OCR layer is added: that would make `route` read the scan as born-digital and pick pdfminer over the vision lane. |
| `pdfdrill docos <command>` | docOS document-set shell (L0 selector): run one command against the persisted working set — cd <path>, add <glob>, remove <glob>, clear, save-set/load-set/sets, show — and print the compact level-gated state UI. No args → show current state. (L1+ materialization wired in later steps.) |
| `pdfdrill classify <pdf> [--k K]` | Subject-classify the drilled doc against the vocabnet vocabularies (MSC discipline rollup + PhySH/GND/STW), persisted in the sidecar. PREREQUISITE: at least one compiled vocab in vocab/compiled/ (not shipped) — build with `python3 -m vocabnet.sources build msc` first; without one it reports the build step and does nothing. |

### Enhancement (mutates the model)

| Command | Returns |
|---|---|
| `pdfdrill refine <pdf> [--max-conf MAX_CONF] [--limit LIMIT] [--stages STAGES] [--model MODEL] [--author AUTHOR] [--dpi DPI] [--request REQUEST]` | Propose, verify and record corrections to low-confidence maths values. Six stages, each able to stop a proposal: select (low-confidence rows, minus those the ink gate says already match the scan), propose (one re-transcription per row, written to changes.json with status proposed / basis inferred / author), validate (width uniformity, environment balance, CJK, standalone xelatex compile), measure (render the proposal, measure it against the scan crop), accept (keep it only when the ink distance FALLS), record (attach it as a provenance="change" realization carrying the verification that actually ran, with before/after; the original `latex` is never overwritten). Nothing is applied because a model proposed it. A second acceptance route exists for rows the ink gate cannot reach (an inline formula has no region and no crop): with basis=eprint the gate reads the value out of the AUTHOR's arXiv e-print at that site, located by its surrounding prose, and accepts only if the source agrees. It is a check, not a flag. _(network)_ |
| `pdfdrill bracketrepair <pdf> [--apply APPLY]` | Apply the 696 bracket repair to every reading that pairs a `\left.` with a typed `\right` while a plain opener of that type is open — the null delimiter MathPix invents, which prints nothing and closes the group in the wrong place. Licensed by the AUTHOR's e-print at document scope: if `\left.` does not occur in it at all, no `\left.` in any reading of that document is his. A document whose author DOES write one is refused, not guessed at. Read-only without --apply; the original `latex` is never overwritten, the repair is recorded as a refinement verified by the source. |

### Projection / export

| Command | Returns |
|---|---|
| `pdfdrill latex <pdf> [--transclude] [--no-transclude] [--force] [--compile] [--dump-stages] [--lang LANG]` | PROJECT the docmodel to LaTeX (<drill>/latex/<bibkey>.tex) — the LaTeX analog of `md`; reads the unified Document, so the SOURCE that built it (MathPix/arXiv/gemmaocr/textscan, or the RETIRED tesseract lane for a model already on disk) is IRRELEVANT. Resolves transclusion markers ({{id\|\|FO}}→$..$ by array lookup), emits cite commands, builds the bibliography from References (+ a .bib). Compile with XELATEX (not pdflatex — the model can carry raw Unicode ≥ ✓ → ℃); --compile runs it in TWO xelatex passes (so each cite resolves against the first pass's .aux), --dump-stages writes the inspectable stages. OUTPUT direction — for a source use `injectlatex`; for enriched LaTeX (glossary/index, ORKG) use `stex`/`scikgtex`. |
| `pdfdrill beamer <pdf> [--force] [--compile]` | PROJECT the docmodel to a LaTeX **beamer** slide deck (<drill>/latex/<bibkey>.beamer.tex) — one frame per Section (allowframebreaks so long content auto-continues), a title + outline + References frame. Same source-agnostic docmodel projection as `latex` (transclusions, cite commands, lists all resolve), a deck instead of an article. Compile with XELATEX; --compile runs it in TWO passes (so each cite resolves against the first pass's .aux). |

### Analysis (needs a built model)

| Command | Returns |
|---|---|
| `pdfdrill speak <pdf> [--limit LIMIT] [--force] [--domain DOMAIN]` | render every formula to SPEECH with the vendored la2speech (MathML → speech-rule-engine) and store it as `spoken` on the object; feeds the EXPANDED latex, idempotent |
| `pdfdrill spoken <pdf> [--n N] [--id ID] [--out OUT] [--json] [--fallback FALLBACK] [--print] [--footnotes FOOTNOTES] [--cites CITES]` | the LLM INPUT text — prose in flow order with each math marker replaced by its spoken form; formulas with no spoken yet are shown visibly, not dropped |
| `pdfdrill expandmath <pdf> [--force]` | persist fully macro-expanded LaTeX into the docmodel — stores latex (expanded), latex_original (author source) and macros_unresolved on every Formula/Equation; idempotent |
| `pdfdrill sre <pdf> [--out OUT] [--plain] [--safe-only]` | spoken-math projection for latex2mml → MathML → speech-rule-engine — emits macro-free latex_sre per formula (latex2mml expands nothing) and flags units whose unresolved macros would be mis-spoken |
| `pdfdrill formulas <pdf> [--out OUT] [--plain]` | math projection for an external de-macro / SRE pipeline — every Formula/Equation in flow order with id, transclusion placeholder, expanded latex, latex_original, its control sequences and the document-defined macros expansion left unresolved |

### Reports and projections

| Command | Returns |
|---|---|
| `pdfdrill texfigures <pdf> [--json] [--unresolved]` | 298: every includegraphics call in the author's own texsrc/ sources -- the file referenced, the options it carries (trim/clip change WHAT reaches the page, width/scale/angle only how big it is), whether the file resolves on disk, and the environment around it (bare, inside a figure, or a tikzpicture node placed over the page). Read-only; the author's view of a figure, beside MathPix's crop of it. |
| `pdfdrill texlines <pdf> [--pages PAGES] [--keep-build]` | A lines.json whose every character carries its ground truth: the published PDF's own glyphs and boxes, each matched to a glyph TeX set in a traced recompile of the author's texsrc/ sources (box dump and SyncTeX). Status per character: verified (found in the author's source line, which is named), generated (TeX made it: numbers, labels, citations, the bibliography from the shipped .bbl), unverified (no TeX glyph). Writes <stem>.texlines.json (texlines/1). Offline; needs pdflatex (or xelatex for fontspec sources). |
| `pdfdrill figpairs <pdf> [--json]` | 340: harvest the hand-edited figure pairings out of report.tex. The image table's Author-source column ships holding the MathPix crop's own path; a row where a person typed the author's figure file over it is a pair, and it is recorded once in <stem>.figpairs.json so nothing downstream re-derives a join that measured 4 correct of 62. Contested rows -- one crop several rows share -- are marked, since a person sees at a glance what no rule can. |

<!-- COMMANDS:END -->
