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
