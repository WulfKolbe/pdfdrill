#!/usr/bin/env bash
# eqlists_export.sh [eqlists repo]  - export eqlists main's author_defs.py (+ privacy.py) for `pdfdrill texlines`.
# eqlists-37 asked for an export, not a vendored copy, so its fixes reach pdfdrill. Reads the repo's
# origin/main (fetched), writes only into this checkout's work/run-files/eqlists-main/, and records the commit.
set -euo pipefail
REPO="${1:-$HOME/eqlists}"
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$HERE/work/run-files/eqlists-main"
git -C "$REPO" fetch -q origin
mkdir -p "$OUT"
git -C "$REPO" archive origin/main scripts/author_defs.py privacy.py | tar -x -C "$OUT"
git -C "$REPO" log -1 --format='%h %ad %s' --date=short origin/main > "$OUT/EXPORT.txt"
echo "exported to $OUT: $(cat "$OUT/EXPORT.txt")"
