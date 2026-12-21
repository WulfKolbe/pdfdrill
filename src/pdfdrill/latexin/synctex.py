r"""Read a SyncTeX file: where on which page the engine put the material of each source line.

SyncTeX (in every TeX engine, `-synctex=1`) records, for every box and every character, kern, glue and maths node it
ships out, the input file and line it came from and its position. This reader keeps, per (input, line, page), the
rectangle that holds all of that line's material: the horizontal extent of its nodes, the vertical extent of the
boxes that carry them.

Units: SyncTeX writes TeX scaled points with the origin at the page's top left. A PDF point (big point) is
sp / 65536 * 72 / 72.27, scaled by the file's `Unit` and `Magnification`. `synctex view` on the same file reports the
same numbers (measured: h = 79.200432 for a box at 5209944 sp).
"""
from __future__ import annotations

import gzip
import re
from dataclasses import dataclass, field

_REC = re.compile(r"^([\[\(xkg$hvr])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+),(-?\d+),(-?\d+))?")


@dataclass
class SyncTeX:
    inputs: dict[int, str] = field(default_factory=dict)
    #: {(input tag, source line, page): [x0, y0, x1, y1]} in PDF points, top-left origin
    boxes: dict[tuple[int, int, int], list[float]] = field(default_factory=dict)


def read(path: str) -> SyncTeX:
    """Parse `<name>.synctex.gz` (or an uncompressed `.synctex`)."""
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    out = SyncTeX()
    unit, mag, xo, yo = 1.0, 1000.0, 0.0, 0.0
    head, _, body = text.partition("\nContent:\n")
    for ln in head.splitlines():
        k, _, v = ln.partition(":")
        if k == "Input":
            tag, _, name = v.partition(":")
            out.inputs[int(tag)] = name
        elif k == "Unit":
            unit = float(v)
        elif k == "Magnification":
            mag = float(v)
        elif k == "X Offset":
            xo = float(v)
        elif k == "Y Offset":
            yo = float(v)
    scale = unit * (mag / 1000.0) / 65536.0 * 72.0 / 72.27

    def pt(sp: int, off: float) -> float:
        return (sp + off) * scale

    page = 0
    stack: list[tuple[float, float]] = []          # vertical extent (top, bottom) of the open horizontal boxes
    for ln in body.splitlines():
        if not ln:
            continue
        c = ln[0]
        if c == "{":
            page = int(ln[1:] or 0)
            stack = []
            continue
        if c == "}":
            continue
        if c in ")]":
            if c == ")" and stack:
                stack.pop()
            continue
        if c == "I" and ln.startswith("Input:"):                  # inputs may also be declared inside the content
            tag, _, name = ln[6:].partition(":")
            out.inputs[int(tag)] = name
            continue
        m = _REC.match(ln)
        if not m:
            continue
        kind, tag, line = m.group(1), int(m.group(2)), int(m.group(3))
        h, v = pt(int(m.group(4)), xo), pt(int(m.group(5)), yo)
        if kind == "(":
            w, ht, dp = (pt(int(m.group(i)), 0) for i in (6, 7, 8))
            stack.append((v - ht, v + dp))
            x0, y0, x1, y1 = h, v - ht, h + w, v + dp
            if w <= 0 or ht + dp <= 0:
                continue                                           # an empty box marks a place, holds no material
        elif kind == "[":
            continue                                               # a vertical box is a whole region, not a line
        else:
            # a character, kern, glue or maths node is a point on its box's baseline: its line's rectangle runs from
            # its first point to its last, as high and deep as the box that carries it
            top, bot = stack[-1] if stack else (v, v)
            x0, y0, x1, y1 = h, top, h, bot
        key = (tag, line, page)
        r = out.boxes.get(key)
        if r is None:
            out.boxes[key] = [x0, y0, x1, y1]
        else:
            r[0], r[1], r[2], r[3] = min(r[0], x0), min(r[1], y0), max(r[2], x1), max(r[3], y1)
    return out
