"""The drill UI opens a zbmath document's inspect index (the owner's red, 2026-12-08).

`inspect` on a zbmath volume prints "open the index /…/zbmath/zbmath-033-p12/zbmath-033-p12.index.html". The UI's
Outputs panel linked "033-p12/zbmath-033-p12.index.html": its path rule could start a match after any "-" inside an
absolute path, and the bridge answered 404. Here the rule is taken from the shipped page, not copied, fed the line
pdfdrill prints, and the link it makes is asked of the real bridge; so is a chunk, through the index's own link."""
import json
import shutil
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import zbmath_doc as zd  # noqa: E402

BUN = shutil.which("bun") or str(Path.home() / ".bun" / "bin" / "bun")
pytestmark = pytest.mark.skipif(not Path(BUN).is_file() and shutil.which("bun") is None,
                                reason="the drill UI is Bun; no bun on this machine")

#: scanArtifacts and the helpers it calls, lifted from the page and run on one line of output
_LINKS = r"""
const src = require("fs").readFileSync(process.argv[2], "utf8");
const grab = (name) => {
  const m = new RegExp("\\n  " + name + "\\(([^)]*)\\)\\{([\\s\\S]*?)\\n  \\},").exec(src);
  if (!m) throw new Error("no " + name + " in the page");
  return name + "(" + m[1] + "){" + m[2] + "\n}";
};
const ui = eval("({" + ["scanArtifacts", "_isInternalArtifact", "_leadInCandidates"].map(grab).join(",") +
                ", renderArtifacts(){}, readInspectList(){}, _addFirstExisting(){} })");
ui.artifacts = new Map();
ui.scanArtifacts(process.argv[3]);
console.log(JSON.stringify([...ui.artifacts.keys()]));
"""


def _links(tmp_path, text: str) -> list[str]:
    (tmp_path / "links.js").write_text(_LINKS, encoding="utf-8")
    r = subprocess.run([BUN, str(tmp_path / "links.js"), str(ROOT / "tools" / "drillui_term.html"), text],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-500:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_an_absolute_path_with_dashes_is_linked_whole(tmp_path):
    p = "/srv/drill-library/zbmath/zbmath-033-p12/zbmath-033-p12.index.html"
    line = f"Docmodel inspector in 1 part of at most 20 pages; open the index {p}"
    assert _links(tmp_path, line) == [p]
    # the folder-qualified relative form pdfdrill prints elsewhere is unchanged
    assert _links(tmp_path, "Open zbmath-006/zbmath-006.index.html in a browser.") == [
        "zbmath-006/zbmath-006.index.html"]
    assert _links(tmp_path, "see https://example.org/a-b/c.html") == []


def test_the_bridge_serves_the_index_and_its_chunks(tmp_path):
    for f in ("drillui_bridge.ts", "drillui_net.ts", "drillui_chat.py", "drillui_term.html"):
        shutil.copy(ROOT / "tools" / f, tmp_path / f)
    doc = tmp_path / "work" / "zbmath" / "zbmath-006"
    doc.mkdir(parents=True)
    parts = [(1, 20, zd.chunk_name("zbmath-006", 1, 20)), (21, 23, zd.chunk_name("zbmath-006", 21, 23))]
    for _a, _b, name in parts:
        (doc / name).write_text(f"<!doctype html><!-- pdfdrill-inspect/1 {name} -->", encoding="utf-8")
    idx = doc / "zbmath-006.index.html"
    idx.write_text(zd.index_html("zbmath-006", {"pages": []}, parts), encoding="utf-8")

    [link] = _links(tmp_path, f"Docmodel inspector in 2 parts of at most 20 pages; open the index {idx}")
    port = 8851
    proc = subprocess.Popen([BUN, "drillui_bridge.ts", "--port", str(port), "--no-open"], cwd=tmp_path,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.1)

        def get(path):
            u = f"http://127.0.0.1:{port}/artifact?path=" + urllib.parse.quote(path, safe="")
            return urllib.request.urlopen(u, timeout=10).read().decode()

        assert "pdfdrill-zbmath-index/1 stem=zbmath-006 pages=0 chunks=2" in get(link)
        # the index's script turns href="<chunk>" into ?path=<the index's folder>/<chunk> under /artifact
        folder = link[:link.rindex("/") + 1]
        for _a, _b, name in parts:
            assert f'href="{name}"' in idx.read_text()
            assert f"pdfdrill-inspect/1 {name}" in get(folder + name)
    finally:
        proc.terminate()
        try:
            proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
