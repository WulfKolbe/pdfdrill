# Using pdfdrill on Claude.ai (private, install-free)

The repo is **private**, and Claude.ai's GitHub file-source list currently does
not show it (other repos show fine — cause unknown, likely indexing lag). Until
that resolves you do **not** need the GitHub connector. Two install-free ways
to run pdfdrill in a Claude.ai chat:

## Option 1 — upload a bundle (recommended)

On your machine:

```bash
cd ~/MX/PDFDRILL
git archive --format=tar.gz -o /tmp/pdfdrill.tgz HEAD     # tracked files only
#  -> includes the bundled keys (private use); excludes data/, .codegraph, pyc
```

Attach `/tmp/pdfdrill.tgz` to the Claude.ai chat, then paste the prompt in
`docs/PROMPT_FOR_CLAUDE_AI.md`. Claude extracts it and runs everything with
`PYTHONPATH=src` — **no pip install, no key setup** (keys ship in the bundle).

## Option 2 — clone with a token (if the connector still hides it)

```bash
git clone https://github.com/WulfKolbe/pdfdrill.git
```

In a sandbox without your credential helper this needs a tokenized URL:
`https://<TOKEN>@github.com/WulfKolbe/pdfdrill.git` (use a fine-grained PAT with
read-only contents on this one repo; revoke after).

## Running (both options)

No install required — the package root is `src/`:

```bash
cd pdfdrill
PYTHONPATH=src python3 -m pdfdrill <command> <pdf> [args]
# e.g.
PYTHONPATH=src python3 -m pdfdrill size  paper.pdf
# ONCE per machine (24 h): build/extract commands are GATED until you ack
# the SKILL token. size/route/links/doctor stay open so you can always get here.
PYTHONPATH=src python3 -m pdfdrill preflight             # the rules
tail -3 src/pdfdrill/skill/SKILL.md                      # the DRILL-… token is the
                                                         #   line ABOVE the END marker
PYTHONPATH=src python3 -m pdfdrill preflight --ack DRILL-xxxxxxxx

PYTHONPATH=src python3 -m pdfdrill model paper.pdf      # offline if lines.json exists
PYTHONPATH=src python3 -m pdfdrill report paper.pdf     # formula-report.html
```

Optional convenience: `pip install -e .` puts a `pdfdrill` command on PATH, but
it is **not** required for testing the lower function layer.

## Keys

MathPix/Perplexity keys are bundled in `src/pdfdrill/mathpix_creds.py` and
`src/pdfdrill/perplexity_creds.py`, so `mathpix`/`snip`/`bibfetch` work with no
setup. The whole structural path needs no key at all. **Before any public
release: delete those two files and rotate the keys** (env vars still work).

## System prerequisites

- **poppler-utils** (`pdfinfo`/`pdftotext`/`pdffonts`/`pdfimages`/`pdftoppm`) —
  core; the Claude.ai sandbox already has it (`pdfplumber`/`pydantic` too).
- **NO OCR ENGINE.** pdfdrill installs and calls none, and `bootstrap.sh` does not
  pull one in — a reading comes from a LANE (`docs/LANES.md`), never from a local
  binary. A sandbox image that already ships `tesseract` next to texlive and
  LibreOffice did not get it from pdfdrill and nothing here invokes it. The keyless
  measurement of a scan is `pdfdrill gemmaocr <pdf> --geometry-only` (free, offline:
  a box per line, no words); the words cost `gemmaocr` (metered) or `mathpix` (paid).
- **LaTeX DVI toolchain + dvisvgm** (`latex`/`pdflatex`/`dvips` + `dvisvgm`,
  with `texlive-pictures`/`texlive-latex-extra` for TikZ/standalone) — the
  TikZ/table SVG route (`pdfdrill svg`, `latexbook`).

- **ghostscript** (`gs`) — the only page rasterizer; usually NOT in a fresh
  Claude.ai sandbox. `bash bootstrap.sh --required` installs it and poppler alone,
  in about a minute. Without it only page images are missing; text, formulas and
  tables are complete.

`bash bootstrap.sh` installs all of these via `apt-get` (only what's missing, the
required ones first, each alone), prints a requirement check, and ends with exit 1
if `gs` or `pdftotext` is still not there. Run that check anytime with **`pdfdrill
doctor`** — it lists which system tools / Python deps / API keys are present,
which routes they enable, and the exact `apt-get install …` line to fill
any gap (e.g. the full `dvisvgm texlive-latex-base … texlive-pictures` set for
the SVG route).
