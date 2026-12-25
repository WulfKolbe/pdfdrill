"""How many readings give a .tex that xelatex refuses -- per reading source.

    python3 tools/xelatex_refusals.py LIST.tsv OUTDIR

LIST.tsv: one reading per line, `name<TAB>path/to/x.lines.json`. Each reading
is built into a docmodel, projected to LaTeX as `pdfdrill latex` does it
(no transclusion), and compiled once with `xelatex -halt-on-error`. A .tex
that does not compile is a whole document lost, so the count is the figure
quoted for a change that touches the LaTeX projection or a reader
(coordinator, 2026-12-25). Printed per `source` of the reading (pdfreader-*,
pdfminer-chars, none = MathPix), with the first error of each refusal.

One worker, `nice`d; OUTDIR/<name>/ keeps the .tex and .log of a refusal.
"""
from __future__ import annotations

import collections
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def one(lines_json: Path, out: Path) -> tuple[str, str]:
    from docmodel import main as M
    from docmodel.main import DEFAULT_CONFIG_PATH
    from docops.base import OperatorConfig
    from docops.projectors.latex import LaTeXProjector
    from pdfdrill.model_io import load_model
    out.mkdir(parents=True, exist_ok=True)
    try:
        with contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            M.run(str(lines_json), DEFAULT_CONFIG_PATH, "DOC", str(out / "m.json"), [])
            tex = LaTeXProjector(OperatorConfig(
                op="projector", classname="LaTeXProjector",
                params={"transclude": False, "tex_dir": str(out)})).project(load_model(out / "m.json"))
    except Exception as e:                                   # noqa: BLE001
        return "BUILD_FAIL", type(e).__name__
    (out / "d.tex").write_text(tex)
    try:
        r = subprocess.run(["xelatex", "-interaction=nonstopmode", "-halt-on-error", "d.tex"],
                           cwd=out, capture_output=True, timeout=300)
    except subprocess.TimeoutExpired:
        return "TIMEOUT", ""
    log = (out / "d.log").read_text(errors="replace") if (out / "d.log").exists() else ""
    if r.returncode == 0:
        shutil.rmtree(out, ignore_errors=True)
        return "OK", ""
    return "REFUSED", next((l for l in log.splitlines() if l.startswith("!")), "")[:70]


def main(argv: list[str]) -> int:
    if len(argv) != 2 or shutil.which("xelatex") is None:
        print(__doc__ if len(argv) != 2 else "xelatex is not installed")
        return 2
    rows = [l.rstrip("\n").split("\t") for l in open(argv[0], errors="surrogateescape") if "\t" in l]
    outdir = Path(argv[1])
    by_src: dict = collections.defaultdict(collections.Counter)
    errs: dict = collections.defaultdict(collections.Counter)
    for name, path in rows:
        p = Path(path)
        try:
            src = json.loads(p.read_text()).get("source") or "none (MathPix)"
        except Exception:                                    # noqa: BLE001
            src = "unreadable"
        src = re.sub(r"-[0-9a-f]{7}.*$", "", str(src))     # pdfreader-7e67271-static -> pdfreader
        status, err = one(p, outdir / re.sub(r"[^\w.-]", "_", name))
        by_src[src][status] += 1
        if err:
            errs[src][err] += 1
        print(f"{name}\t{src}\t{status}\t{err}", flush=True)
    print()
    for src, c in sorted(by_src.items()):
        n = sum(c.values())
        print(f"{src}: {c['REFUSED']} of {n} refused" + "".join(
            f", {k} {v}" for k, v in c.items() if k not in ("OK", "REFUSED")))
        for e, k in errs[src].most_common(6):
            print(f"    {k:3d}  {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
