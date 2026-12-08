"""One scorer for readings of GDZ scan pages against MathPix's reading of the same page (T-0187).

A reading is a lines.json (with line boxes) or plain text, from any reader (gd3, Tesseract, ...). The truth is the
MathPix /v3/text response with line_data (mathpix_snip.response_to_lines), its boxes put into the TIFF's pixel frame
(snip_frame). pdfdrill runs no OCR engine: the reading is made elsewhere and only read here.

Words, as glyphdrill4's T-0183 gate counts them (g1lib.py words/acc):
- from the TRUTH remove \\( .. \\), \\[ .. \\], $ .. $ (non-greedy, across lines), then every \\command;
- never from the READING, which is taken as it is: a reader's "$" is a misread "§", "8" or "S" (57 of
  glyphdrill4's 483 Tesseract files have one), and stripping "$ .. $" from it deleted everything between two of
  them (006/00000200 read 0.3830 where the reading scores 0.94). A reading's own LaTeX adds words such as "frac":
  inserted words, which cost CER and not word accuracy (truth words found);
- a word is a run of 2 or more letters ([^\\W\\d_]{2,}), lowercased;
- word accuracy = matched words / truth words, matched = the sizes of difflib's matching blocks (autojunk off).
CER: the edit distance between the two texts reduced to their words joined by one space, over the truth's length.

Maths is not text: a MathPix line of type math (a display) is left out of the truth's words, and so are inline
formulas (removed with their delimiters). A reading with boxes also leaves out its lines that fall in a MathPix maths
line; a plain-text reading cannot, so its rendering of a display counts as inserted words (no effect on word accuracy,
which counts truth words found, but on CER).

Per line, only when the reading has boxes: a reading line belongs to the MathPix line whose box holds the centre of
its box; a MathPix text line that gets none is unmatched.
"""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path
from typing import Optional

_MATHS = re.compile(r"\\\(.*?\\\)|\\\[.*?\\\]|\$[^$]*\$", re.S)
_CMD = re.compile(r"\\[a-zA-Z]+")
_WORD = re.compile(r"[^\W\d_]{2,}")


def words(text: str, maths: bool = True) -> list[str]:
    """glyphdrill4's g1lib.words: maths and commands out (`maths=False`: nothing removed), runs of >= 2 letters,
    lowercased"""
    t = text or ""
    if maths:
        t = _MATHS.sub(" ", t)
        t = _CMD.sub(" ", t)
    return [w.lower() for w in _WORD.findall(t)]


def reading_words(texts: list[str]) -> list[str]:
    """a reading's words, the text taken as it is: nothing is stripped from a reading"""
    return words("\n".join(texts), maths=False)


def matched(truth: list[str], got: list[str]) -> int:
    m = difflib.SequenceMatcher(None, truth, got, autojunk=False)
    return sum(b.size for b in m.get_matching_blocks())


def accuracy(truth: list[str], got: list[str]) -> float:
    """glyphdrill4's g1lib.acc"""
    return matched(truth, got) / max(1, len(truth))


def edit_distance(a: str, b: str) -> int:
    """Levenshtein distance (Myers/Hyyrö bit-parallel: one pass over b, the pattern a held in one integer)"""
    if len(a) < len(b):
        a, b = b, a
    m = len(b)
    if m == 0:
        return len(a)
    peq: dict[str, int] = {}
    for i, c in enumerate(b):
        peq[c] = peq.get(c, 0) | (1 << i)
    mask = (1 << m) - 1
    hi = 1 << (m - 1)
    pv, mv, score = mask, 0, m
    for c in a:
        eq = peq.get(c, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = mv | (~(xh | pv) & mask)
        mh = pv & xh
        if ph & hi:
            score += 1
        elif mh & hi:
            score -= 1
        ph = ((ph << 1) | 1) & mask
        mh = (mh << 1) & mask
        pv = mh | (~(xv | ph) & mask)
        mv = ph & xv
    return score


def cer(truth: list[str], got: list[str]) -> float:
    t, g = " ".join(truth), " ".join(got)
    return edit_distance(t, g) / max(1, len(t))


def _is_maths(line: dict) -> bool:
    return line.get("type") == "math"


def read_reading(path, page: Optional[int] = None) -> dict:
    """{"text": str, "lines": [{"text", "box": (x0, y0, x1, y1) in its own frame}] or None, "size": (w, h) or None}

    `page`: in a multi-page lines.json, the page whose "page" is that number (else its first page)."""
    p = Path(path)
    raw = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".json":
        d = json.loads(raw)
        if isinstance(d, dict) and d.get("pages"):
            if page is None:
                pg = d["pages"][0]
            else:
                found = [q for q in d["pages"] if q.get("page") == page]
                if not found:
                    raise ValueError(f"{p.name} has no page {page} (pages: "
                                     f"{', '.join(str(q.get('page')) for q in d['pages'])})")
                pg = found[0]
            page = pg
            out = []
            for l in page.get("lines") or []:
                r = l.get("region")
                box = None
                if r:
                    box = (r["top_left_x"], r["top_left_y"], r["top_left_x"] + r["width"],
                           r["top_left_y"] + r["height"])
                elif l.get("cnt"):
                    xs, ys = [q[0] for q in l["cnt"]], [q[1] for q in l["cnt"]]
                    box = (min(xs), min(ys), max(xs), max(ys))
                out.append({"text": l.get("text") or "", "box": box})
            size = (page.get("page_width"), page.get("page_height"))
            return {"text": "\n".join(l["text"] for l in out), "lines": out,
                    "size": size if all(size) else None}
    return {"text": raw, "lines": None, "size": None}


def printed_text(lines: list[dict], hyphens: str = "printed") -> str:
    """the text lines in reading order; `hyphens="joined"` rejoins a word MathPix marks as carried over a line end
    (a line ending in "-" followed by one with after_hyphen), which is how its whole-page `text` spells it"""
    s = ""
    for l in lines:
        t = (l.get("text") or "").strip("\n")
        if hyphens == "joined" and (l.get("snip") or {}).get("after_hyphen") and s.endswith("-"):
            s = s[:-1] + t.lstrip()
        else:
            s += "\n" + t
    return s


def score(tiff, response: dict, reading_path, page: Optional[str] = None,
          hyphens: str = "printed", reading_page: Optional[int] = None) -> tuple[dict, list[dict]]:
    """(the page row, the per-line rows) of a reading against MathPix's lines in the TIFF's frame.

    hyphens: "printed" (default) scores against the words as the scan prints them, a word split at a line end as
    its two halves, which is what a reading of the scan can find; "joined" rejoins them as MathPix's whole-page
    `text` does, which reproduces glyphdrill4's g1lib numbers exactly (on 10 volume-006 pages the two truths
    differ by 3 to 10 words a page, all of them hyphenated words)."""
    if hyphens not in ("printed", "joined"):
        raise ValueError(f"hyphens is printed or joined, not {hyphens!r}")
    from .mathpix_snip import response_to_lines
    from . import snip_frame
    lj, _acct = response_to_lines(response)
    ink = snip_frame.tif_ink(tiff)
    lj, frame = snip_frame.to_tiff_frame(lj, ink)
    H, W = ink.shape
    mp = lj["pages"][0]["lines"]
    rd = read_reading(reading_path, reading_page)

    text_lines = [l for l in mp if not _is_maths(l) and l["text"]]   # unread lines carry ""
    maths_lines = sum(1 for l in mp if _is_maths(l) or (l.get("snip") or {}).get("latex"))
    truth = words(printed_text(text_lines, hyphens))

    per_line, unmatched = [], None
    if rd["lines"] is not None and any(l["box"] for l in rd["lines"]):
        sx = W / rd["size"][0] if rd["size"] else 1.0
        sy = H / rd["size"][1] if rd["size"] else 1.0
        owner: dict[int, list[str]] = {}
        kept = []
        for rl in rd["lines"]:
            if not rl["box"]:
                kept.append(rl["text"])
                continue
            x0, y0, x1, y1 = rl["box"]
            cx, cy = (x0 + x1) / 2 * sx, (y0 + y1) / 2 * sy
            home = None
            for i, l in enumerate(mp):
                r = l.get("region")
                if r and r["top_left_x"] <= cx <= r["top_left_x"] + r["width"] \
                        and r["top_left_y"] <= cy <= r["top_left_y"] + r["height"]:
                    # the smallest box holding the centre: boxes overlap their neighbours a little
                    if home is None or r["width"] * r["height"] < mp[home]["region"]["width"] * mp[home]["region"]["height"]:
                        home = i
            if home is not None:
                owner.setdefault(home, []).append(rl["text"])
            if home is None or not _is_maths(mp[home]):
                kept.append(rl["text"])
        got = reading_words(kept)
        unmatched = 0
        for i, l in enumerate(mp):
            if _is_maths(l) or not l["text"]:
                continue
            tw = words(l["text"])
            gw = reading_words(owner.get(i, []))
            if i not in owner:
                unmatched += 1
            per_line.append({"page": page, "line": l["id"], "words": len(tw),
                             "acc": accuracy(tw, gw) if tw else None, "cer": cer(tw, gw) if tw else None,
                             "matched": i in owner})
    else:
        got = reading_words([rd["text"]])
    row = {"page": page, "hyphens": hyphens, "words": len(truth), "acc": accuracy(truth, got), "cer": cer(truth, got),
           "maths_lines": maths_lines, "unmatched_lines": unmatched, "frame": frame}
    return row, per_line


def tsv(row: dict, per_line: list[dict], with_lines: bool = False) -> str:
    out = ["page\twords\tacc\tcer\tmaths_lines\tunmatched_lines",
           "%s\t%d\t%.4f\t%.4f\t%d\t%s" % (row["page"], row["words"], row["acc"], row["cer"], row["maths_lines"],
                                          "-" if row["unmatched_lines"] is None else row["unmatched_lines"])]
    if with_lines and per_line:
        out += ["", "page\tline\twords\tacc\tcer\tmatched"]
        for r in per_line:
            out.append("%s\t%s\t%d\t%s\t%s\t%s" % (r["page"], r["line"], r["words"],
                                                    "-" if r["acc"] is None else "%.4f" % r["acc"],
                                                    "-" if r["cer"] is None else "%.4f" % r["cer"],
                                                    "yes" if r["matched"] else "no"))
    return "\n".join(out)
