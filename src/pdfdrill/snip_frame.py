"""Put a /v3/text lines.json (mathpix_snip.response_to_lines) into the pixel frame of a scan TIFF (T-0186).

MathPix gives line boxes in the frame of the image it was sent. The page's scan, as another archive keeps it, may be
that same image (then the frame is the identity) or the same page cropped or rescaled. The frame is a scale and an
offset per axis, x' = sx * x + dx, y' = sy * y + dy:

- the sizes give the candidates: the identity when they are equal; otherwise the size ratio (a rescale), and the unit
  scale (a crop or a pad);
- each candidate's offset comes from the ink: the rows (and columns) the boxes cover, cross-correlated with the rows
  (and columns) of the TIFF that carry ink;
- the ink decides between the candidates and checks the winner: a box is right when it holds at least 90 % of its
  line's ink. A line's ink is the band of rows, in the box's columns, whose ink is at least 15 % of the window's
  densest row: the x-height core of that printed line, not the ascenders and descenders that touch its neighbours.
  The same rows one box height beyond either end count as outside, so a box that stops short of its line fails.
  On 20 pages of zbMATH volume 006 in the identity frame, 1017 of 1017 boxes pass; shifted 30 px down, 36 %.

Every frame is logged: how it was found, the scale and offset, and the share of boxes that pass.
"""
from __future__ import annotations

import copy
from typing import Optional

#: a box passes when this share of its line's ink lies inside it
INSIDE = 0.90
#: a row belongs to a line's core when its ink is at least this share of the densest row in the window
CORE = 0.15


def tif_ink(path):
    """the TIFF as a boolean ink array (True = black), rows by columns"""
    import numpy as np
    from PIL import Image
    with Image.open(path) as im:
        return np.asarray(im.convert("L")) < 128


def _box(region: dict, frame: dict) -> tuple[int, int, int, int]:
    x0 = region["top_left_x"] * frame["sx"] + frame["dx"]
    y0 = region["top_left_y"] * frame["sy"] + frame["dy"]
    x1 = (region["top_left_x"] + region["width"]) * frame["sx"] + frame["dx"]
    y1 = (region["top_left_y"] + region["height"]) * frame["sy"] + frame["dy"]
    return round(x0), round(y0), round(x1), round(y1)


def ink_inside(ink, region: dict, frame: dict) -> Optional[float]:
    """the share of the line's ink (its core band of rows, in the box's columns) that lies inside the box; None
    when the box is off the image or its window holds no ink"""
    H, W = ink.shape
    bx0, y0, bx1, y1 = _box(region, frame)
    h = max(1, y1 - y0)
    x0, x1 = max(0, bx0), min(W, bx1)
    w0, w1 = max(0, y0 - h), min(H, y1 + h)
    if x1 <= x0 or w1 <= w0:
        return None
    rows = ink[w0:w1, x0:x1].sum(1)
    if rows.max() == 0:
        return None
    on = rows > max(2, CORE * rows.max())
    best, best_in = None, -1
    i = 0
    while i < len(on):
        if not on[i]:
            i += 1
            continue
        j = i
        while j < len(on) and on[j]:
            j += 1
        a, b = w0 + i, w0 + j                    # one band of core rows
        lo, hi = max(a, y0), min(b, y1)
        inside = int(rows[lo - w0:hi - w0].sum()) if hi > lo else 0
        if inside > best_in:
            best, best_in = (a, b), inside
        i = j
    if best is None:                             # only specks in the window: no line to measure
        return None
    total = int(rows[best[0] - w0:best[1] - w0].sum())
    if not total:
        return None
    # the same core rows, one box height wider on each side: a line that runs past the box's ends puts ink there
    a, b = best
    lo, hi = max(a, y0), min(b, y1)
    ex0, ex1 = max(0, bx0 - h), min(W, bx1 + h)
    beyond = int(ink[a:b, ex0:x0].sum()) + int(ink[a:b, x1:ex1].sum())
    return best_in / (total + beyond)


def _shrink(a, k: int):
    """block sums of a 2-D array over k x k cells (the ragged edge dropped)"""
    H, W = (a.shape[0] // k) * k, (a.shape[1] // k) * k
    return a[:H, :W].reshape(H // k, k, W // k, k).sum((1, 3)).astype(float)


def _strips(regions, sx: float, sy: float, shape, k: int):
    """the middle half of every box (in rows), at scale (sx, sy) and offset 0, on a grid of k x k cells"""
    import numpy as np
    m = np.zeros(shape)
    for r in regions:
        x0, y0, x1, y1 = _box(r, {"sx": sx, "sy": sy, "dx": 0, "dy": 0})
        q = (y1 - y0) / 4
        a, b = int((y0 + q) // k), int((y1 - q) // k) + 1
        m[max(0, a):max(0, min(shape[0], b)), max(0, x0 // k):max(0, min(shape[1], x1 // k + 1))] = 1
    return m


def _xcorr(ink_k, mask, peaks: int = 3):
    """the best `peaks` offsets (dy, dx) in cells that lay the mask on the ink, each with the ink caught there per
    mask cell; a peak's neighbourhood (+-3 cells) is cleared before the next is taken, so a whole-line-pitch shift
    of the same page comes out as its own candidate"""
    import numpy as np
    H = ink_k.shape[0] + mask.shape[0]
    W = ink_k.shape[1] + mask.shape[1]
    c = np.fft.irfft2(np.fft.rfft2(ink_k, (H, W)) * np.conj(np.fft.rfft2(mask, (H, W))), (H, W))
    norm = max(1.0, float(mask.sum()))
    out = []
    for _ in range(peaks):
        i, j = np.unravel_index(int(np.argmax(c)), c.shape)
        v = float(c[i, j])
        dy = i if i < ink_k.shape[0] else i - H
        dx = j if j < ink_k.shape[1] else j - W
        out.append((int(dy), int(dx), v / norm))
        c[max(0, i - 3):i + 4, max(0, j - 3):j + 4] = -np.inf
    return out


def mean_inside(ink, regions, frame) -> float:
    """the mean share of their line's ink that the boxes hold (a box off the image counts 0)"""
    vals = [ink_inside(ink, r, frame) for r in regions]
    return sum(v or 0.0 for v in vals) / max(1, len(vals))


def score(ink, regions, frame) -> tuple[int, int]:
    """(boxes that hold >= INSIDE of their line's ink, boxes measured)"""
    vals = [ink_inside(ink, r, frame) for r in regions]
    vals = [v for v in vals if v is not None]
    return sum(v >= INSIDE for v in vals), len(vals)


#: scales tried besides the size ratio and 1: a rescan or a resampled image, within +-20 %
SWEEP = tuple(round(0.80 + 0.01 * i, 2) for i in range(41))


def fit_frame(lines_json: dict, ink) -> dict:
    """the frame that lays the lines.json's boxes on the TIFF's ink, with how it was found and how well it fits"""
    page = lines_json["pages"][0]
    regions = [l["region"] for l in page["lines"] if l.get("region")]
    H, W = ink.shape
    wj, hj = page.get("page_width"), page.get("page_height")
    tried = []

    def measure(how, sx, sy, dx, dy):
        frame = {"how": how, "sx": sx, "sy": sy, "dx": dx, "dy": dy}
        ok, n = score(ink, regions, frame)
        frame.update(passed=ok, measured=n, share=round(ok / n, 4) if n else 0.0)
        tried.append(frame)
        return frame

    best = None
    if (wj, hj) == (W, H):
        best = measure("identity", 1.0, 1.0, 0, 0)
    if best is None or best["share"] < 0.95:
        # search: coarse over scales on an 8 px grid, then the offset again on a 2 px grid at the best scale
        k = 8
        ink8 = _shrink(ink, k)
        # the size ratio is a rescale only when both axes agree; otherwise the sizes differ by a crop
        cands = ([("size-scale", W / wj, H / hj)] if wj and hj and abs(W / wj - H / hj) <= 0.01 else [])
        cands += [("scale-sweep", s, s) for s in SWEEP]
        found = []
        for how, sx, sy in cands:
            for dy, dx, peak in _xcorr(ink8, _strips(regions, sx, sy, ink8.shape, k)):
                found.append((peak, how, sx, sy, dx * k, dy * k))
        # the ink decides among the strongest correlations: a shift by one line pitch correlates almost as well on
        # dense text, and only the short lines (page number, paragraph ends, signatures) tell it from the right one
        found.sort(reverse=True)
        # each strong correlation is refined on a 2 px grid before the ink judges it: on the 8 px grid the right
        # scale can sit 4 px off and lose to a neighbouring one whose larger boxes happen to land on the ink
        k2 = 2
        ink2 = _shrink(ink, k2)
        # ...and the unit scale (a crop or a pad, the commonest case) and the sizes' own ratio are always judged, even
        # when smaller scales out-correlate them: a smaller scale lays more box on more ink, so its peak is higher
        # whether or not it is right (volume 033: json 136 fitted at 0.81 holding 0.913 of the ink, where the unit
        # scale holds 0.976)
        judged = found[:12]
        for simple in (lambda f: f[2] == 1.0, lambda f: f[1] == "size-scale"):
            judged += [f for f in found if simple(f) and f not in judged][:3]
        top = []
        for peak, how, sx, sy, dx, dy in judged:
            m = _strips(regions, sx, sy, ink2.shape, k2)
            near = [(a * k2, b * k2) for a, b, _ in _xcorr(ink2, m, peaks=6)
                    if abs(a * k2 - dy) <= 16 and abs(b * k2 - dx) <= 16]
            ry, rx = near[0] if near else (dy, dx)
            fr = {"sx": sx, "sy": sy, "dx": rx, "dy": ry}
            top.append((mean_inside(ink, regions, fr), peak, how + ("+refined" if near else ""), sx, sy, rx, ry))
        # the ink share separates frames a line apart; within 0.005 of the best it cannot tell 1 % of scale, so
        # there the simplest frame wins (no rescale, or the sizes' own ratio), then the correlation
        m_best = max(t[0] for t in top)
        _m, _p, how, sx, sy, dx, dy = max((t for t in top if t[0] >= m_best - 0.005),
                                          key=lambda t: (t[3] == 1.0 or t[2].startswith("size-scale"), t[1]))
        best = max([*([best] if best else []), measure(how, sx, sy, dx, dy)], key=lambda f: f["share"])
        candidates = [{"how": t[2], "sx": t[3], "sy": t[4], "dx": t[5], "dy": t[6], "mean_ink_inside": round(t[0], 4),
                       "peak": round(t[1], 3)} for t in sorted(top, reverse=True)]
    else:
        candidates = []
    out = dict(best)
    out["tiff"] = [W, H]
    out["response"] = [wj, hj]
    out["tried"] = [{k: f[k] for k in ("how", "sx", "sy", "dx", "dy", "share")} for f in tried]
    out["candidates"] = candidates               # the correlations the ink judged, best first
    return out


def to_tiff_frame(lines_json: dict, ink, frame: Optional[dict] = None) -> tuple[dict, dict]:
    """a copy of the lines.json with every box and contour in the TIFF's pixel frame, and the frame used; the frame
    goes under the page's "snip" key, each box's ink share under its line's (T-0188: the PDF route's shape)"""
    frame = frame or fit_frame(lines_json, ink)
    out = copy.deepcopy(lines_json)
    H, W = ink.shape
    page = out["pages"][0]
    page["page_width"], page["page_height"] = W, H
    f = frame
    for l in page["lines"]:
        if l.get("cnt"):
            l["cnt"] = [[round(x * f["sx"] + f["dx"]), round(y * f["sy"] + f["dy"])] for x, y in l["cnt"]]
        if l.get("region"):
            x0, y0, x1, y1 = _box(l["region"], f)
            l["region"] = {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}
            v = ink_inside(ink, l["region"], {"sx": 1, "sy": 1, "dx": 0, "dy": 0})
            l.setdefault("snip", {})["ink_inside"] = None if v is None else round(v, 3)
    page.setdefault("snip", {})["frame"] = {k: v for k, v in frame.items()}
    return out, frame
