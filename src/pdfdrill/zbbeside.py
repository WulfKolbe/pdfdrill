r"""A zbMATH volume's second reading beside MathPix's: `pdfdrill zbbeside <zbmath folder> <reading dir>`.

The volume folder is what `pdfdrill zbmath` built: `<stem>.lines.json` (MathPix's lines, boxes in each
GDZ TIFF's pixel frame, `snip.tif_number` per page) and the inspector's 400 dpi renders in
`inspect/pages/p<N>.png`. The reading directory holds one MathPix-shaped lines.json per TIFF, named
`<tif number>.json` (glyphdrill3's `read/<arm>/` folders), each in its OWN frame: glyphdrill3 reads the
Internet Archive's scan of the page, not the GDZ TIFF, so its pixels are a different scan of the same
print (volume 77: 2220 x 3527 px against the TIFF's 1980 x 3172).

THE FRAME IS FITTED, NOT ASSUMED. Per page, the reading's lines are paired with MathPix's by their text
(letters and digits, at least 12, similarity 0.8 or more) and a scale and an offset are fitted per axis by
least squares over the paired boxes' edges. Volume 77, seven pages: 41 to 54 pairs, scale 0.887 to 0.901,
median edge residual 4 to 8 px (a text line is about 40). A page with fewer than four pairs takes the
median fit of the pages that had them, and says so. The fit is written into each page as `to_canonical`
(drillgroup contracts/frames.md: reading pixel -> TIFF pixel) with its pairs and residual.

Written, into --out (never into the volume folder, never into the reading's):
  <stem>-<name>.lines.json          the reading in the TIFF frame, one page per volume page, MathPix shape
  <stem>-<name>.beside.index.html   per page: lines of each, lines paired, mean text agreement, the fit
  <stem>-<name>.beside.pAAA-BBB.html  20 pages a part: the scan with both box sets (toggles), and the lines
                                    in MathPix's order, each beside the reading's line that overlaps it most
The scans are LINKED (relative paths into the volume folder's inspect/pages), not copied: a volume's
renders are 120 MB, and a second copy per reading is what this command exists not to make.
"""
from __future__ import annotations

import difflib
import html
import json
import os
import re
import statistics
from pathlib import Path

PART = 20
_PAIR_MIN_LEN = 12
_PAIR_MIN_SIM = 0.8


def _key(text: str) -> str:
    return re.sub(r"\\[a-zA-Z]+|[^A-Za-z0-9]", "", text or "").lower()


def _box(line: dict):
    r = line.get("region")
    if not isinstance(r, dict):
        return None
    return (r["top_left_x"], r["top_left_y"], r["top_left_x"] + r["width"], r["top_left_y"] + r["height"])


def _lsq(us: list, ts: list):
    n = len(us)
    mu, mt = sum(us) / n, sum(ts) / n
    var = sum((u - mu) ** 2 for u in us)
    if var <= 0:
        return None
    a = sum((u - mu) * (t - mt) for u, t in zip(us, ts)) / var
    return a, mt - a * mu


def fit_frame(reading_lines: list, mathpix_lines: list) -> "dict | None":  # noqa: C901
    """The reading's frame in MathPix's (TIFF) frame: {sx, dx, sy, dy, pairs, residual}, or None when
    fewer than four lines pair by text."""
    ref = [(k, b) for l in mathpix_lines
           if len(k := _key(l.get("text"))) >= _PAIR_MIN_LEN and (b := _box(l))]
    pairs = []
    for l in reading_lines:
        k, b = _key(l.get("text")), _box(l)
        if len(k) < _PAIR_MIN_LEN or not b or not ref:
            continue
        sims = [(difflib.SequenceMatcher(None, k, m[0]).ratio(), m[1]) for m in ref]
        s, mb = max(sims, key=lambda t: t[0])
        if s >= _PAIR_MIN_SIM:
            pairs.append((b, mb))
    if len(pairs) < 4:
        return None
    def axis(i0, i1):
        # least squares over the edges, then again without the edges more than twice the median residual off:
        # a pair matched to the wrong line (two lines of one formula, a repeated reference) pulls the scale
        us = [p[0][i] for p in pairs for i in (i0, i1)]
        ts = [p[1][i] for p in pairs for i in (i0, i1)]
        f = _lsq(us, ts)
        if not f:
            return None
        r = [abs(f[0] * u + f[1] - t) for u, t in zip(us, ts)]
        cut = 2 * max(statistics.median(r), 2.0)
        keep = [(u, t) for u, t, e in zip(us, ts, r) if e <= cut]
        return (_lsq([u for u, _ in keep], [t for _, t in keep]) or f) if len(keep) >= 8 else f
    fx, fy = axis(0, 2), axis(1, 3)
    if not fx or not fy:
        return None
    res = ([abs(fx[0] * p[0][i] + fx[1] - p[1][i]) for p in pairs for i in (0, 2)]
           + [abs(fy[0] * p[0][i] + fy[1] - p[1][i]) for p in pairs for i in (1, 3)])
    return {"sx": round(fx[0], 5), "dx": round(fx[1], 2), "sy": round(fy[0], 5), "dy": round(fy[1], 2),
            "pairs": len(pairs), "residual_px": round(statistics.median(res), 2), "how": "text-pairs"}


def page_ink(png: Path, W: int, H: int):
    """the volume's render of the page as ink (True = black) in the TIFF's W x H pixel frame"""
    import numpy as np
    from PIL import Image
    with Image.open(png) as im:
        return np.asarray(im.convert("L").resize((W, H))) < 128


def ink_refine(fit: dict, reading_lines: list, ink) -> dict:
    """THE OFFSET FROM THE INK, the scale from the text. MathPix's boxes are themselves placed by a fit to the
    ink (`zbmath`), and on 22 of volume 77's pages fewer than 95 % of them hold their line: fitted to those
    boxes, the reading inherited their error (page 23: half a line high, residual 20.6 px). So the text pairs
    give the scale and a first offset, and the offset is taken again from the page's ink at that scale
    (`snip_frame`'s row and column cross-correlation on a 2 px grid, a peak within 48 px of the text's), kept
    when its boxes hold more of their lines' ink."""
    from . import snip_frame as sf
    regions = [l["region"] for l in reading_lines if isinstance(l.get("region"), dict)]
    if not regions:
        return fit
    base = {"sx": fit["sx"], "sy": fit["sy"], "dx": fit["dx"], "dy": fit["dy"]}
    m0 = sf.mean_inside(ink, regions, base)
    k = 2
    ink2 = sf._shrink(ink, k)
    best, mb = base, m0
    # ...and the vertical scale within 1.5 %: page 25's lines drift half a line down to its foot at the text's
    # scale. Each scale gets its own offsets; 0.002 more ink is needed to leave the text's scale.
    for d in (0.0, -0.005, 0.005, -0.01, 0.01, -0.015, 0.015):
        sy = round(fit["sy"] * (1 + d), 5)
        for a, b, _ in sf._xcorr(ink2, sf._strips(regions, fit["sx"], sy, ink2.shape, k), peaks=6):
            dy, dx = a * k, b * k
            if abs(dy - fit["dy"]) > 48 + abs(d) * 3600 or abs(dx - fit["dx"]) > 48:
                continue
            fr = {"sx": fit["sx"], "sy": sy, "dx": dx, "dy": dy}
            m = sf.mean_inside(ink, regions, fr)
            if m > mb + (0.002 if d else 0.0):
                best, mb = fr, m
    ok, n = sf.score(ink, regions, best)
    out = {**fit, "sy": best["sy"], "dx": best["dx"], "dy": best["dy"], "ink_inside_text_fit": round(m0, 4),
           "ink_inside": round(mb, 4), "boxes_on_ink": f"{ok}/{n}"}
    if best is not base:
        out["how"] = fit["how"] + ("+ink-offset" if best["sy"] == fit["sy"] else "+ink-scale-offset")
    return out


def _moved(line: dict, f: dict) -> dict:
    out = dict(line)
    b = _box(line)
    if b:
        x0, y0 = f["sx"] * b[0] + f["dx"], f["sy"] * b[1] + f["dy"]
        x1, y1 = f["sx"] * b[2] + f["dx"], f["sy"] * b[3] + f["dy"]
        out["region"] = {"top_left_x": round(x0), "top_left_y": round(y0),
                         "width": round(x1 - x0), "height": round(y1 - y0)}
    if isinstance(line.get("cnt"), list):
        out["cnt"] = [[round(f["sx"] * x + f["dx"]), round(f["sy"] * y + f["dy"])] for x, y in line["cnt"]]
    return out


def _overlap(a, b) -> float:
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0 or iy <= 0:
        return 0.0
    inter = ix * iy
    return inter / min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1])) or 0.0


def _sim(a: str, b: str) -> float:
    ka, kb = _key(a), _key(b)
    if not ka and not kb:
        return 1.0
    return difflib.SequenceMatcher(None, ka, kb).ratio()


def _leaves(page: dict) -> list:
    return [l for l in page.get("lines") or [] if _box(l) and (l.get("text") or "").strip()
            and not l.get("children_ids")]


def pair_lines(mp_lines: list, rd_lines: list) -> list:
    """MathPix's lines in its order, each with the reading's line that overlaps it most (a reading line is
    used once), then the reading's lines no MathPix line took: [(mp|None, rd|None, similarity|None)]."""
    used, rows = set(), []
    for m in mp_lines:
        mb = _box(m)
        best, bo = None, 0.3
        for j, r in enumerate(rd_lines):
            if j in used:
                continue
            o = _overlap(mb, _box(r))
            if o > bo:
                best, bo = j, o
        if best is None:
            rows.append((m, None, None))
        else:
            used.add(best)
            rows.append((m, rd_lines[best], _sim(m.get("text"), rd_lines[best].get("text"))))
    rows += [(None, r, None) for j, r in enumerate(rd_lines) if j not in used]
    return rows


_CSS = """:root{--bg:#fbfaf7;--fg:#1d1c1a;--dim:#6b665e;--line:#e4e0d8;--mp:#1f6fb2;--rd:#c2571a;--low:#fde8e1;--lowfg:#7a2410}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#151412;--fg:#ebe7df;--dim:#a39d92;--line:#2e2b27;--mp:#6fb0ea;--rd:#f0965c;--low:#3a1d14;--lowfg:#f6b9a3;color-scheme:dark}}
:root[data-theme=dark]{--bg:#151412;--fg:#ebe7df;--dim:#a39d92;--line:#2e2b27;--mp:#6fb0ea;--rd:#f0965c;--low:#3a1d14;--lowfg:#f6b9a3;color-scheme:dark}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,sans-serif;margin:0}
main{padding-block:16px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
h1{font-size:20px;margin:0 0 4px} h2{font-size:16px;margin:24px 0 6px} p,.dim{color:var(--dim)} a{color:var(--mp)}
.page{display:grid;grid-template-columns:minmax(0,46%) minmax(0,54%);gap:16px;align-items:start;border-top:1px solid var(--line);padding-top:8px}
@media (max-width:900px){.page{grid-template-columns:minmax(0,1fr)}}
.scan{position:relative;max-width:100%} .scan img{width:100%;display:block} .scan svg{position:absolute;inset:0;width:100%;height:100%}
rect.mp{fill:none;stroke:var(--mp);stroke-width:3} rect.rd{fill:none;stroke:var(--rd);stroke-width:3;stroke-dasharray:10 6}
rect.hl{stroke-width:9}
.tw{overflow-x:auto} table{border-collapse:collapse;width:100%} td,th{padding:3px 6px;border-bottom:1px solid var(--line);vertical-align:top;font-size:12.5px}
th{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.04em;text-align:left}
td.t{font-family:ui-monospace,monospace;white-space:pre-wrap;word-break:break-word;min-width:0}
td.s{text-align:right;white-space:nowrap} tr.low td{background:var(--low);color:var(--lowfg)} tr:hover td{outline:1px solid var(--dim)}
.k{color:var(--mp)} .r{color:var(--rd)} label{margin-right:12px}
nav{display:flex;flex-wrap:wrap;gap:6px 12px;margin:8px 0}"""

_JS = """for(const t of document.querySelectorAll('input[data-set]'))t.addEventListener('change',()=>{for(const r of document.querySelectorAll('rect.'+t.dataset.set))r.style.display=t.checked?'':'none'});
for(const tr of document.querySelectorAll('tr[data-ids]'))for(const ev of ['mouseenter','mouseleave'])tr.addEventListener(ev,()=>{for(const id of tr.dataset.ids.split(' '))if(id){const r=document.getElementById(id);if(r)r.classList.toggle('hl',ev==='mouseenter')}});"""


def _esc(s) -> str:
    return html.escape(s or "")


def _part_html(stem: str, name: str, pages: list, img_rel: str, nav: str) -> str:
    out = [f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>{_esc(stem)} · {_esc(name)} beside MathPix</title><style>{_CSS}</style></head><body><main>",
           f"<h1>{_esc(stem)}: {_esc(name)} beside MathPix</h1>",
           "<p><span class=k>■ MathPix</span> (solid) and <span class=r>■ " + _esc(name) + "</span> (dashed), both in the"
           " GDZ TIFF's frame; the reading's boxes moved there by a fitted scale and offset per page. A table row is a"
           " MathPix line beside the reading's line that overlaps it most; a red row agrees by less than 0.8 in letters"
           " and digits. Hover a row to find its boxes.</p>",
           "<p><label><input type=checkbox data-set=mp checked> MathPix boxes</label>"
           f"<label><input type=checkbox data-set=rd checked> {_esc(name)} boxes</label></p>", nav]
    for pg in pages:
        n, W, H = pg["page"], pg["W"], pg["H"]
        f = pg["fit"]
        fit = ("fit: x %.4f·u%+.1f, y %.4f·v%+.1f px, %d pairs, median residual %.1f px%s"
               % (f["sx"], f["dx"], f["sy"], f["dy"], f["pairs"], f["residual_px"],
                  "" if f.get("how", "").startswith("text-pairs") else " (too few pairs: the volume's median fit)") + (", %s boxes on their line's ink" % f["boxes_on_ink"] if f.get("boxes_on_ink") else "")) if f else "no reading"
        rects, rows = [], []
        for k, (m, r, s) in enumerate(pg["rows"]):
            ids = []
            for cls, ln in (("mp", m), ("rd", r)):
                if ln is None:
                    continue
                b = _box(ln)
                rid = f"p{n}-{cls}{k}"
                ids.append(rid)
                rects.append(f'<rect id="{rid}" class="{cls}" x="{b[0]}" y="{b[1]}" width="{b[2]-b[0]}" height="{b[3]-b[1]}"></rect>')
            low = " class=low" if s is not None and s < 0.8 or (m is None) != (r is None) else ""
            rows.append(f"<tr data-ids='{' '.join(ids)}'{low}><td class=t>{_esc((m or {}).get('text'))}</td>"
                        f"<td class=t>{_esc((r or {}).get('text'))}</td><td class=s>{'' if s is None else '%.2f' % s}</td></tr>")
        out.append(f"<h2 id=p{n}>page {n} · TIFF {pg['tif']}</h2><p class=dim>MathPix {pg['n_mp']} lines, {_esc(name)} {pg['n_rd']},"
                   f" paired {pg['paired']}, mean agreement {pg['agree']:.3f} · {fit}</p>"
                   f"<div class=page><div class=scan><img loading=lazy src='{img_rel}/p{n}.png' alt='scan, page {n}'>"
                   f"<svg viewBox='0 0 {W} {H}' preserveAspectRatio='none'>{''.join(rects)}</svg></div>"
                   f"<div class=tw><table><tr><th>MathPix</th><th>{_esc(name)}</th><th>agree</th></tr>{''.join(rows)}</table></div></div>")
    out.append(nav + f"<script>{_JS}</script></main></body></html>")
    return "\n".join(out)


def build(volume: Path, reading: Path, out: Path, name: str, pages: "set | None" = None) -> dict:
    stem = volume.name
    vol = json.loads((volume / f"{stem}.lines.json").read_text())
    out.mkdir(parents=True, exist_ok=True)
    img_dir = volume / "inspect" / "pages"
    img_rel = os.path.relpath(img_dir, out)
    work, fits = [], []
    for vp in vol["pages"]:
        n = vp["page"]
        if pages and n not in pages:
            continue
        tif = ((vp.get("snip") or {}).get("tif_number"))
        f = reading / f"{tif}.json"
        rp = None
        if tif is not None and f.exists() and f.stat().st_size:
            rp = json.loads(f.read_text())["pages"][0]
        fit = fit_frame(_leaves(rp), _leaves(vp)) if rp else None
        if fit:
            fits.append(fit)
        work.append((vp, tif, rp, fit))
    med = None
    if fits:
        med = {k: round(statistics.median(x[k] for x in fits), 5) for k in ("sx", "dx", "sy", "dy")}
        med.update(pairs=0, residual_px=float("nan"), how="volume-median")
    out_pages, part_pages = [], []
    for vp, tif, rp, fit in work:
        n = vp["page"]
        if rp and not fit:
            fit = med
        W, H = vp["page_width"], vp["page_height"]
        png = img_dir / f"p{n}.png"
        if fit and png.exists():
            fit = ink_refine(fit, (rp or {}).get("lines") or [], page_ink(png, W, H))
        rd = [_moved(l, fit) for l in (rp or {}).get("lines") or []] if fit else []
        if rp:
            out_pages.append({**{k: v for k, v in rp.items() if k != "lines"}, "page": n, "image_id": f"{stem}-{name}-{n}",
                              "page_width": W, "page_height": H,
                              "to_canonical": [fit["sx"], 0, 0, fit["sy"], fit["dx"], fit["dy"]],
                              "frame": {**fit, "to": f"GDZ TIFF {tif} pixels", "reading_page": [rp.get("page_width"), rp.get("page_height")]},
                              "tif_number": tif, "lines": rd})
        rows = pair_lines(_leaves(vp), _leaves({"lines": rd}))
        sims = [s for _, _, s in rows if s is not None]
        part_pages.append({"page": n, "tif": tif, "W": W, "H": H, "fit": fit, "rows": rows,
                           "n_mp": len(_leaves(vp)), "n_rd": len(_leaves({"lines": rd})), "paired": len(sims),
                           "agree": statistics.mean(sims) if sims else 0.0})
    lj = out / f"{stem}-{name}.lines.json"
    lj.write_text(json.dumps({"source": f"{name} beside {stem}", "reading_dir": str(reading), "pages": out_pages},
                             ensure_ascii=False))
    parts = [part_pages[i:i + PART] for i in range(0, len(part_pages), PART)]
    names = [f"{stem}-{name}.beside.p{p[0]['page']:03d}-{p[-1]['page']:03d}.html" for p in parts]
    index = f"{stem}-{name}.beside.index.html"
    nav = "<nav><a href='" + index + "'>index</a> " + " ".join(
        f"<a href='{nm}'>{p[0]['page']}–{p[-1]['page']}</a>" for nm, p in zip(names, parts)) + "</nav>"
    for nm, p in zip(names, parts):
        (out / nm).write_text(_part_html(stem, name, p, img_rel, nav))
    rows = []
    for nm, p in zip(names, parts):
        for pg in p:
            f = pg["fit"]
            low = " class=low" if pg["agree"] < 0.8 or not f or not f.get("how", "").startswith("text-pairs") else ""
            rows.append(f"<tr{low}><td><a href='{nm}#p{pg['page']}'>{pg['page']}</a></td><td class=s>{pg['tif']}</td>"
                        f"<td class=s>{pg['n_mp']}</td><td class=s>{pg['n_rd']}</td><td class=s>{pg['paired']}</td>"
                        f"<td class=s>{pg['agree']:.3f}</td><td class=s>{f['pairs'] if f else ''}</td>"
                        f"<td class=s>{'' if not f or f['residual_px'] != f['residual_px'] else '%.1f' % f['residual_px']}</td>"
                        f"<td>{'' if not f else f.get('how')}</td><td class=s>{'' if not f else f.get('boxes_on_ink', '')}</td></tr>")
    agrees = [pg["agree"] for pg in part_pages if pg["paired"]]
    (out / index).write_text(
        f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{_esc(stem)} · {_esc(name)} beside MathPix</title><style>{_CSS}</style></head><body><main>"
        f"<h1>{_esc(stem)}: {_esc(name)} beside MathPix</h1>"
        f"<p>{len(part_pages)} pages · reading {_esc(str(reading))} · mean line agreement "
        f"{statistics.mean(agrees) if agrees else 0:.3f} · red: agreement below 0.8 or no fit of its own</p>{nav}"
        "<div class=tw><table><tr><th>page</th><th>TIFF</th><th>MathPix lines</th><th>" + _esc(name) +
        " lines</th><th>paired</th><th>agree</th><th>fit pairs</th><th>residual px</th><th>fit</th><th>boxes on ink</th></tr>"
        + "".join(rows) + f"</table></div>{nav}</main></body></html>")
    return {"pages": len(part_pages), "fitted": sum(1 for _, _, _, f in work if f),
            "median_fit": sum(1 for _, _, rp, f in work if rp and not f), "no_reading": sum(1 for w in work if not w[2]),
            "parts": names, "index": index, "lines_json": lj.name,
            "agree": statistics.mean(agrees) if agrees else 0.0}


def cmd_zbbeside(volume: str, reading: str, out: str | None = None, name: str | None = None,
                 pages: str | None = None) -> str:
    vol = Path(volume).expanduser().resolve()
    rd = Path(reading).expanduser().resolve()
    stem = vol.name
    if not (vol / f"{stem}.lines.json").exists():
        return f"zbbeside: {vol} is not a `pdfdrill zbmath` folder (no {stem}.lines.json)"
    if not rd.is_dir():
        return f"zbbeside: {rd} is not a folder of <tif number>.json readings"
    name = name or rd.name
    o = Path(out).expanduser().resolve() if out else vol.parent / f"{stem}-{name}-beside"
    if o == vol or o == rd:
        return "zbbeside: --out must be a folder of its own, not the volume's or the reading's"
    sel = None
    if pages:
        sel = set()
        for part in pages.split(","):
            a, _, b = part.partition("-")
            sel.update(range(int(a), int(b or a) + 1))
    r = build(vol, rd, o, name, sel)
    return (f"zbbeside: {r['pages']} pages of {stem} with {name} beside MathPix — {r['fitted']} fitted by their own "
            f"lines, {r['median_fit']} on the volume's median fit, {r['no_reading']} without a reading; mean line "
            f"agreement {r['agree']:.3f}.\nWrote {o / r['lines_json']} and {len(r['parts'])} parts.\n"
            f"→ Open {o / r['index']}")
