"""A zbMATH Open OCR volume as a pdfdrill document (T-0189): `pdfdrill zbmath <vol> [--pages TIF..]`.

The zbMATH Open OCR dataset (Zenodo 10.5281/zenodo.14253145, zbMATH terms: never into a repository) holds, per
volume of the Zentralblatt, the GDZ scans (gdz/PPN245319514_0<vol>/<n>.tif, CCITT G4 at 400 dpi) and MathPix's
/v3/text reading of each page (jsons_united/<vol>/<n>.json, made in 2024). A JSON's number is not its TIFF's:
eqlists' map (map/<vol>.tsv: json, tif, offset, how, ...) pairs them, checked by page label and text.

The document is what every pdfdrill command reads: `<stem>/<stem>.pdf`, the TIFFs as pages with their G4 streams
embedded as they are (img2pdf; page size = pixels at the TIFF's 400 dpi), and `<stem>/<stem>.lines.json` in the
PDF route's MathPix shape (T-0188), page n's boxes in the pixel frame of page n's TIFF (snip_frame), which is the
frame the PDF route uses: a page of page_width x page_height pixels over the PDF page. The reading's provenance,
MathPix /v3/text from the zbMATH Open OCR dataset (2024), is written on every page under "snip" and into the
sidecar; it is not a reading pdfdrill bought.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path
from typing import Optional

PROVENANCE = "MathPix /v3/text, zbMATH Open OCR dataset (2024, Zenodo 10.5281/zenodo.14253145)"
_REPO = Path(__file__).resolve().parents[2]


def data_dir(given: Optional[str] = None) -> Path:
    """the dataset's root (jsons_united/, gdz/): --data, else $PDFDRILL_ZBMATH_DATA, else <repo>/work/zbmath/data"""
    return Path(given or os.environ.get("PDFDRILL_ZBMATH_DATA") or _REPO / "work" / "zbmath" / "data").expanduser()


def map_file(vol: str, given: Optional[str] = None) -> Path:
    """eqlists' pairing of the volume (read only): --map DIR, else $PDFDRILL_ZBMATH_MAP, else eqlists' published map,
    else its work copy"""
    roots = [given, os.environ.get("PDFDRILL_ZBMATH_MAP"),
             "~/eqlists/reports/zbmath/map", "~/eqlists/work/run-files/zbmath/map"]
    for r in roots:
        if r and (Path(r).expanduser() / f"{vol}.tsv").is_file():
            return Path(r).expanduser() / f"{vol}.tsv"
    raise FileNotFoundError(f"no map for volume {vol} (looked in "
                            + ", ".join(str(Path(r).expanduser()) for r in roots if r) + ")")


def parse_pages(spec: Optional[str]) -> Optional[list[int]]:
    """TIFF numbers: "12", "5-24", "5,9,13" (a mix is fine); None = every mapped page"""
    if not spec:
        return None
    out: list[int] = []
    for part in str(spec).replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            out += range(int(a), int(b) + 1)
        elif part:
            out.append(int(part))
    return out


def pairs(vol: str, pages: Optional[list[int]], data: Path, mapf: Path) -> tuple[list[tuple[Path, Path, int]], list[str]]:
    """((json, tif, tif number) in TIFF order, problems): the map's pairs, kept to `pages`"""
    rows = list(csv.DictReader(open(mapf, encoding="utf-8"), delimiter="\t"))
    by_tif, unread = {}, []
    for r in rows:
        t, j = (r.get("tif") or "").strip(), (r.get("json") or "").strip()
        if t.isdigit() and j.isdigit():
            by_tif[int(t)] = r
        elif t.isdigit():
            unread.append(int(t))            # a TIFF with no JSON: a cover, a plate; MathPix's dataset never read it
    want = pages if pages is not None else sorted(by_tif)
    out, problems = [], []
    if pages is None and unread:
        problems.append(f"{len(unread)} TIFFs have no JSON in the map and are left out ({unread[0]}..{unread[-1]})")
    jd = data / "jsons_united" / vol
    td = data / "gdz" / f"PPN245319514_0{vol}"
    for t in want:
        r = by_tif.get(t)
        if r is None:
            problems.append(f"TIFF {t}: not in the map with a JSON (no reading of it)")
            continue
        j, tif = jd / f"{int(r['json']):08d}.json", td / f"{t:08d}.tif"
        missing = [str(p) for p in (j, tif) if not p.is_file()]
        if missing:
            problems.append(f"TIFF {t} / JSON {int(r['json'])}: missing " + ", ".join(missing))
            continue
        out.append((j, tif, t))
    return out, problems


def stem_for(vol: str, pages: Optional[list[int]]) -> str:
    if pages is None:
        return f"zbmath-{vol}"
    if len(pages) == 1:
        return f"zbmath-{vol}-p{pages[0]}"
    if pages == list(range(pages[0], pages[-1] + 1)):
        return f"zbmath-{vol}-p{pages[0]}-{pages[-1]}"
    return f"zbmath-{vol}-p" + "_".join(map(str, pages[:4])) + (f"_n{len(pages)}" if len(pages) > 4 else "")


def write_pdf(tifs: list[Path], dst: Path) -> None:
    """the TIFFs as PDF pages, each G4 stream embedded as it is (img2pdf converts nothing it can embed)"""
    import img2pdf
    data = img2pdf.convert([str(t) for t in tifs])
    tmp = dst.with_name(dst.name + ".part")
    tmp.write_bytes(data)
    tmp.replace(dst)


#: pages per inspect page: a whole volume in one inspect.html is 137 MB (volume 006), no use in a browser
CHUNK = 20


def chunks(n_pages: int, size: int = CHUNK) -> list[tuple[int, int]]:
    """(first, last) page ranges of at most `size` pages covering 1..n_pages"""
    return [(a, min(a + size - 1, n_pages)) for a in range(1, n_pages + 1, size)]


def chunk_name(stem: str, first: int, last: int) -> str:
    return f"{stem}.inspect.p{first:03d}-{last:03d}.html"


def index_html(stem: str, lines_json: dict, parts: list[tuple[int, int, str]]) -> str:
    """the volume's index: one row per page, linking the inspect page that holds it, with the page's scan, its
    response and the share of its MathPix boxes that hold their line's ink (T-0186's check)"""
    import html
    where = {p: name for a, b, name in parts for p in range(a, b + 1)}
    rows, low = [], 0
    for pg in lines_json["pages"]:
        sn = pg.get("snip") or {}
        fr = sn.get("frame") or {}
        n, m = fr.get("passed"), fr.get("measured")
        share = (n / m) if m else None
        low += share is not None and share < 0.95
        cls = ' class="low"' if share is not None and share < 0.95 else ""
        rows.append(f'<tr{cls}><td><a href="{html.escape(where.get(pg["page"], ""))}">{pg["page"]}</a></td>'
                    f'<td>{html.escape(str(sn.get("tif") or ""))}</td><td>{html.escape(str(sn.get("response") or ""))}</td>'
                    f'<td class="r">{len(pg["lines"])}</td>'
                    f'<td class="r">{"" if share is None else f"{n}/{m} ({share:.0%})"}</td>'
                    f'<td>{html.escape(str(fr.get("how") or ""))}</td></tr>')
    links = " ".join(f'<a href="{html.escape(name)}">{a}–{b}</a>' for a, b, name in parts)
    prov = html.escape(PROVENANCE)
    return f"""<!doctype html>
<!-- pdfdrill-zbmath-index/1 stem={stem} pages={len(lines_json['pages'])} chunks={len(parts)} below95={low} -->
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(stem)}</title><style>
:root{{--bg:#fff;--fg:#1d232b;--dim:#5d6878;--line:#d9dde3;--accent:#0a7cc2;--low:#fdecea;--lowfg:#a11}}
@media (prefers-color-scheme:dark){{:root{{--bg:#0f1216;--fg:#d7dee8;--dim:#8b97a6;--line:#2b333d;--accent:#5cc8ff;
  --low:#3a1d1d;--lowfg:#ff8a8a;color-scheme:dark}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif}}
main{{max-width:1000px;margin:0 auto;padding:16px max(16px,env(safe-area-inset-left,0px))}}
h1{{font-size:20px;margin:0 0 4px}} p{{color:var(--dim);margin:4px 0}} a{{color:var(--accent)}}
nav{{margin:12px 0;display:flex;flex-wrap:wrap;gap:6px 12px}}
.wrap{{overflow-x:auto}} table{{border-collapse:collapse;width:100%}}
th,td{{padding:4px 8px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}}
th{{color:var(--dim);font-size:12px;text-transform:uppercase;letter-spacing:.04em}} .r{{text-align:right}}
tr.low td{{background:var(--low);color:var(--lowfg)}}
</style></head><body><main>
<h1>{html.escape(stem)}</h1>
<p>{len(lines_json['pages'])} pages · reading: {prov} · {low} pages with fewer than 95 % of boxes on their ink</p>
<nav>inspect pages: {links}</nav>
<div class="wrap"><table><thead><tr><th>page</th><th>scan</th><th>MathPix JSON</th><th class="r">lines</th>
<th class="r">boxes on ink</th><th>frame</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
</main>
<script>
// Served by the drill UI as /artifact?path=<this file>, a relative link would leave the route; point each link at
// the same route with its sibling's path. Opened as a file, or by the bridge's path server, the links stay as written.
(function(){{
  var q = new URLSearchParams(location.search), me = q.get("path");
  if (!me || !/\\/artifact$/.test(location.pathname)) return;
  var dir = me.slice(0, me.lastIndexOf("/") + 1);
  document.querySelectorAll("a[href]").forEach(function(a){{
    var h = a.getAttribute("href");
    if (h && !/^[a-z]+:|^[\\/#?]/i.test(h)) a.setAttribute("href", "?path=" + encodeURIComponent(dir + h));
  }});
}})();
</script>
</body></html>
"""
