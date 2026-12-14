#!/usr/bin/env bash
# make-pdfminer-copy.sh -- write src/pdfdrill_pdfminer: pdfminer.six at the pinned commit with our one patch,
# under a package name of its own.
#
# The reader needs what stock pdfminer.six parses and throws away: the glyph's PostScript name, its code, the text
# rendering mode. The copy travels in the wheel, so `pip install` alone gives a reader that reads formulas, and the
# pdfminer.six that pdfplumber pins stays as pip installed it. Only the imports are renamed.
#
#   bash vendor/make-pdfminer-copy.sh            # write the copy (needs git and a network)
#   bash vendor/make-pdfminer-copy.sh --check    # write it beside, compare, change nothing
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH="$HERE/pdfminer-glyph-identity.patch"
UPSTREAM="https://github.com/pdfminer/pdfminer.six.git"
PIN="a18de2a"
RELEASE="20260107"
NAME="pdfdrill_pdfminer"
OUT="$HERE/../src/$NAME"
BUILD="$HERE/.pdfminer-copy-build"
rm -rf "$BUILD"; mkdir -p "$BUILD"; trap 'rm -rf "$BUILD"' EXIT

git clone -q "$UPSTREAM" "$BUILD/src"
cd "$BUILD/src"
git checkout -q "$PIN"
git apply "$PATCH"
NEW="$BUILD/$NAME"
cp -r pdfminer "$NEW"
cp LICENSE "$NEW/LICENSE"
find "$NEW" -name "*.py" -exec sed -i -E \
  "s/^(\s*)from pdfminer\b/\1from $NAME/; s/^(\s*)import pdfminer\b/\1import $NAME/" {} +
printf '%s\n' "\"\"\"pdfminer.six $RELEASE (commit $(git rev-parse --short=10 HEAD)) with pdfdrill's glyph-identity patch, under a name of its own." \
  "" "Written by vendor/make-pdfminer-copy.sh; do not edit. MIT licence: LICENSE beside this file. Not pip's pdfminer.six:" \
  "no object of the one may be handed to the other." "\"\"\"" \
  "__version__ = \"$RELEASE+glyphid.g$(git rev-parse --short=10 HEAD)\"" > "$NEW/__init__.py"
if [ "${1:-}" = "--check" ]; then
  diff -r -x __pycache__ "$NEW" "$OUT" && echo "the copy is the pinned source with the patch"
  exit $?
fi
rm -rf "$OUT"
cp -r "$NEW" "$OUT"
echo "wrote $OUT: $(find "$OUT" -type f | wc -l) files"
