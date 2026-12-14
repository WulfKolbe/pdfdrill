#!/usr/bin/env bash
# One-shot setup for a fresh sandbox: install Python + system deps, confirm ready.
#   git clone … ~/pdfdrill && cd ~/pdfdrill && bash bootstrap.sh
#   (or)  tar -xzf pdfdrill.tgz -C ~/pdfdrill && cd ~/pdfdrill && bash bootstrap.sh
#
# Installs only what's missing. Exit 1 if Ghostscript or poppler is not there at the end.
#   - Python deps (pdfplumber, pydantic) via pip
#   - ghostscript                    -> the ONLY page rasterizer (>=400 DPI:
#     OCR/vision/layout/image-locate all render via gs; required)
#   - poppler-utils                  -> pdftotext/pdfimages/pdfinfo (core)
#   - LaTeX DVI toolchain + dvisvgm  -> TikZ/table SVG route (`pdfdrill svg`,
#     `latexbook`): latex/pdflatex/dvips + dvisvgm + tikz/standalone packages
# System installs use apt-get when present (Debian/Ubuntu, e.g. the Claude.ai
# sandbox); on other distros they're skipped and reported in the final check.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

# ---- System deps (apt-get) ----------------------------------------------
# THE REQUIRED TOOLS FIRST, EACH ALONE. Everything used to go into one apt-get call with several GB of TeX: one
# package that apt could not find, or a chat's time limit, and Ghostscript was missing as well. The error text went
# to /dev/null and the script still ended with "pdfdrill ready" (owner, 2026-12-14).
#   bash bootstrap.sh --required    only Ghostscript, poppler and the Python deps: about a minute
REQUIRED_ONLY=0
OPT=()
[ "${1:-}" = "--required" ] && REQUIRED_ONLY=1

SUDO=""
if [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1; then SUDO="sudo"; [ -t 0 ] || SUDO="sudo -n"; fi

apt_get() {   # sudo drops the environment, so the variables are set behind it
  $SUDO env DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -q -o DPkg::Lock::Timeout=120 \
    -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 "$@" 2>&1 | tail -6
  return "${PIPESTATUS[0]}"
}

if command -v apt-get >/dev/null 2>&1; then
  REQ=()
  command -v gs        >/dev/null 2>&1 || REQ+=(ghostscript)                  # the ONLY page rasterizer
  command -v pdftotext >/dev/null 2>&1 || REQ+=(poppler-utils poppler-data)   # poppler-data: Chinese, Japanese, Korean
  OPT=()
  if [ "$REQUIRED_ONLY" = 0 ]; then
    # libvips (dzsave): the local 600-DPI pyramid (`pdfdrill pyramid`/`imageserve`)
    command -v vips      >/dev/null 2>&1 || OPT+=(libvips-tools)
    # SANE: a scanner's feeder (`pdfdrill scan`)
    command -v scanimage >/dev/null 2>&1 || OPT+=(sane-utils)
    # NO OCR ENGINE. Which reading a document gets is docs/LANES.md's decision.
    # LaTeX DVI toolchain + dvisvgm: the TikZ/table SVG route. A present `latex`
    # alone isn't enough: TikZ needs texlive-pictures, standalone texlive-latex-extra.
    if ! command -v latex >/dev/null 2>&1 || ! command -v dvisvgm >/dev/null 2>&1; then
      OPT+=(dvisvgm texlive-latex-base texlive-latex-recommended texlive-latex-extra texlive-pictures \
            texlive-fonts-recommended texlive-science texlive-plain-generic texlive-binaries texlive-fonts-extra)
    fi
  fi
  if [ $(( ${#REQ[@]} + ${#OPT[@]} )) -gt 0 ]; then
    apt_get update || echo "  (apt-get update failed; trying with the package list that is here)"
  fi
  for p in ${REQ[@]+"${REQ[@]}"}; do
    echo "Installing required: $p"
    apt_get install -y --no-install-recommends "$p" || echo "  !! $p could not be installed (apt's own words above)"
  done
else
  echo "note: apt-get not found — skipping system-package install (non-Debian host)."
fi

# ---- Python deps --------------------------------------------------------
pip install --quiet --break-system-packages -r requirements.txt 2>/dev/null \
  || pip install --quiet --break-system-packages \
       "pdfminer.six>=20221105" "pdfplumber>=0.11" "pydantic>=2.0" "pypdf>=4.0" \
       "numpy>=1.24" "PyYAML>=6.0" \
  || echo "  !! the Python packages could not be installed (pip's own words above)"

# ---- Optional tools: one that fails takes nothing else with it ----------
if [ "${#OPT[@]}" -gt 0 ] 2>/dev/null; then
  echo "The required part is through. Optional tools follow (TeX is large, several minutes); stopping here loses nothing else."
  for p in "${OPT[@]}"; do
    echo "Installing optional: $p"
    apt_get install -y "$p" || echo "  (skipped $p)"
  done
fi

# ---- .env hint ----------------------------------------------------------
if [ ! -f .env ] && [ -f .env.example ]; then
  echo "note: no .env found. For mathpix/snip/bibfetch/vision:  cp .env.example .env  and fill in."
fi

# ---- Requirement check (also available anytime via: pdfdrill doctor) ----
echo
PYTHONPATH=src python3 -m pdfdrill doctor || true

# ---- The gate: "ready" only when the required tools are there -----------
MISSING=()
for t in gs pdftotext; do command -v "$t" >/dev/null 2>&1 || MISSING+=("$t"); done
if [ "${#MISSING[@]}" -gt 0 ]; then
  {
    echo
    echo "FATAL: still missing after bootstrap: ${MISSING[*]}   (gs = ghostscript, pdftotext = poppler-utils)"
    echo "  1. Run once more:  bash $ROOT/bootstrap.sh --required"
    echo "  2. apt's message above says it cannot reach or resolve a server? Then this machine has no access to the"
    echo "     package servers, and no command in here changes that. Tell the user this one sentence: \"Please allow"
    echo "     archive.ubuntu.com and security.ubuntu.com (Debian: deb.debian.org) in the sandbox's network settings.\""
    echo "  3. Only gs is missing? GO ON WITH THE WORK. Text, formulas, tables and the Markdown need no Ghostscript;"
    echo "     only page images do (rasterize, the pages behind inspect.html)."
  } >&2
  exit 1
fi

echo
echo "gs $(gs --version), $(pdftotext -v 2>&1 | head -1)"
echo "pdfdrill ready.  Run:  PYTHONPATH=src python3 -m pdfdrill <cmd> <pdf>"
echo
echo "FIRST, unlock the build commands (per working directory). size/route/doctor"
echo "already answer; model/report/inspect/md/drill are BLOCKED until you ack that"
echo "you read the SKILL, because the output looks authoritative and is silently"
echo "wrong when used without the usage rules:"
echo "    pdfdrill preflight                          # the rules, and where the SKILL is"
echo "    tail -3 .claude/skills/pdfdrill/SKILL.md    # the DRILL-… token is the line"
echo "                                                #   ABOVE the END marker; tail -1"
echo "                                                #   gives you the marker"
echo "    pdfdrill preflight --ack <TOKEN>            # paste the token you just read"
echo "  The token is a checksum of the SKILL body and changes with it; read it from"
echo "  the file. Automation that has read the rules sets PDFDRILL_NO_PREFLIGHT=1."
echo
echo "  THEN, offline math (no key):  PYTHONPATH=src python3 -m pdfdrill report <pdf>"
