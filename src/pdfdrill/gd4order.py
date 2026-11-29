"""glyphdrill4-order --columns: a born page's lines in its column order.

T-0155 (coordinator, 2026-11-29; contract ~/drillgroup/contracts/gd4-order.md,
the `--columns` section, glyphdrill4 7f169e5). The reader's own order is kept;
the filter only puts what stands above, left of, right of and below a column
gutter in that order, and reads a ruled table of single-line rows row by row.
On a page without either the output is the input, byte for byte. No record is
added, dropped or changed.

Measured by glyphdrill4-72 for the gate: board 2312.11532 p7, our CER 0.4561 ->
0.1052; lines moved on 8 of 296 library pages, all with a column gutter, none
worse; the cell-order form without --columns made 2-3 of 10 pages worse and is
not used.

THE TOOL IS DECLARED, NOT FOUND -- the rule `gd3.py` states: the environment
variable PDFDRILL_GLYPHDRILL4 (the glyphdrill4 tree), `glyphdrill4-order` on
PATH, or `glyphdrill4_home` in `pdfdrill config`. Nothing declared: the reader's
order stands and the report says why.

Exit 3 is the filter's "keep your order" (a scan, an unreadable PDF or layout):
the lines are left as they are and the reason is reported, never treated as a
failure of the document.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import config

TIMEOUT = 600


def tool() -> "Path | None":
    """The `glyphdrill4-order` program, or None when none is declared."""
    env = os.environ.get("PDFDRILL_GLYPHDRILL4", "")
    if env:
        p = Path(env).expanduser()
        t = p / "glyphdrill4-order" if p.is_dir() else p
        return t if t.is_file() and os.access(t, os.X_OK) else None
    found = shutil.which("glyphdrill4-order")
    if found:
        return Path(found)
    cfg = str(config.get("glyphdrill4_home", "") or "")
    if cfg:
        t = Path(cfg).expanduser() / "glyphdrill4-order"
        return t if t.is_file() and os.access(t, os.X_OK) else None
    return None


def columns(lines_path: Path, pdf: Path) -> tuple[str, "bytes | None", str]:
    """(state, new lines.json bytes or None, message).

    state: `moved` (bytes differ from the input), `same` (the filter returned
    the input), `kept` (exit 3 for a scan), `kept-unexpected` (exit 3 for any
    other reason), `absent` (no tool declared) or `failed` (any other exit,
    or no output)."""
    t = tool()
    if t is None:
        return ("absent", None, "glyphdrill4-order is not declared "
                "(PDFDRILL_GLYPHDRILL4, PATH, or glyphdrill4_home)")
    try:
        res = subprocess.run([str(t), "--columns", str(lines_path), str(pdf)],
                             capture_output=True, timeout=TIMEOUT,
                             cwd=str(lines_path.parent))
    except Exception as e:                                   # noqa: BLE001
        return "failed", None, f"glyphdrill4-order: {e}"
    why = (res.stderr or b"").decode("utf-8", "replace").strip().splitlines()
    why = why[-1] if why else ""
    if res.returncode == 3:
        # a scan's refusal is expected; any other refusal on a page the
        # caller knows is born (a render or layout that failed: board state
        # 141's relative TMPDIR) is a broken call, and is named so
        if "scan" in why.lower():
            return "kept", None, f"glyphdrill4-order kept the reader's order: {why}"
        return ("kept-unexpected", None,
                f"glyphdrill4-order refused a born page, reader's order kept: {why}")
    if res.returncode != 0 or not res.stdout:
        return "failed", None, f"glyphdrill4-order exit {res.returncode}: {why}"
    if res.stdout == lines_path.read_bytes():
        return "same", None, "glyphdrill4-order: no line moved"
    # the filter's own count: lines outside the longest run whose order it
    # kept (group rule, 2026-11-29: never changed indices)
    moved = [l.split(": ", 1)[1] for l in
             (res.stderr or b"").decode("utf-8", "replace").splitlines()
             if " lines moved" in l and ": " in l]
    return "moved", res.stdout, ("glyphdrill4-order --columns put the columns in order ("
                                 + "; ".join(moved) + ")" if moved else
                                 "glyphdrill4-order --columns put the columns in order")
