"""Cut each page's share out of a provider's text for a whole volume, then place it by its letters.

A provider that read a volume as one text (MathPix's Markdown of a scanned volume has no page marks) and a reading
that has the volume's pages (pdfreader's lines.json) meet here: each page's first and last text lines are found in
the provider's letters, the provider's units between them are that page's share, and `byletters.place` sets them
into the page's lines.

    python3 -m pdfdrill.latexin.cutpages provider.tex reading.lines.json out.lines.json
"""
from __future__ import annotations

import difflib
import json
import re
import sys

from pdfdrill.latexin import byletters as B

NUMW = re.compile(r"[(\[]?\d+[.,)\]]*")
NUM = re.compile(r"^\s*\(?\s*[\d.\s]+\)?\s*$")


def render(us: list[tuple[str, str]]) -> str:
    """Units back to a LaTeX text byletters reads the same way"""
    out = []
    for k, t in us:
        if k == "word": out.append(t)
        elif k == "header": out.append("\\section*{" + t + "}")
        elif k == "inline": out.append("$" + t + "$")
        else: out.append("\n" + t + "\n")      # a display unit is already \\[..\\] or its environment
    return " ".join(out)


def _letters_of_words(U):
    ml, mo = [], []
    for u, (k, t) in enumerate(U):
        if k in ("word", "header"):             # words only: on a maths page the reading's inline is noise
            for c in B.letters(t):
                ml.append(c); mo.append(u)
    return "".join(ml), mo


def cut(U: list[tuple[str, str]], mls: str, mo: list[int], pg: dict) -> tuple[int, int] | None:
    """The first and last unit of U that page pg holds, or None where no line of the page is found"""
    lines = [l for l in pg["lines"] if l.get("type") != "page_info"]
    pl = "".join(B.letters(l.get("text") or "") for l in lines)
    # coarse place: 16-letter probes of each line, found exactly in the whole text
    hits = []
    for l in lines:
        s = B.letters(l.get("text") or "")
        for i in range(0, max(1, len(s) - 16), 8):
            j = mls.find(s[i:i + 16]) if len(s) >= 16 else -1
            if j >= 0: hits.append(j)
    if not hits:
        return None
    hits.sort(); mid = hits[len(hits) // 2]
    lo, hi = max(0, mid - 2 * len(pl)), min(len(mls), mid + 2 * len(pl))
    sm = difflib.SequenceMatcher(None, mls[lo:hi], pl, autojunk=False)
    # the page's edges are its own first and last text lines: where their letters match (blocks of 6 or more)
    # a running head the reading typed `text` (pdfreader R-APP-42 types it page_info, not yet released) is no edge:
    # it repeats a title, and its words match where the title stood
    band = 0.08 * (pg.get("page_height") or 1e9)      # heads start at 6-6.6% of the height, body lines at 8.6% or below
    body = [l for l in lines if l.get("type") == "text" and (l.get("region") or {}).get("top_left_y", 0) > band]
    texty = [B.letters(l.get("text") or "") for l in body if len(B.letters(l.get("text") or "")) >= 6]
    skip = sum(len(B.letters(l.get("text") or "")) for l in lines[:lines.index(body[0])]) if body else 0
    head, tail = sum(map(len, texty[:2])), sum(map(len, texty[-2:]))
    blocks = [b for b in sm.get_matching_blocks() if b.size >= 6]
    starts = [lo + b.a for b in blocks if skip <= b.b < skip + head and b.size >= 10]
    ends = [lo + b.a + b.size - 1 for b in blocks if b.b + b.size > len(pl) - tail and b.size >= 10]
    pos = sorted(lo + b.a + i for b in blocks for i in range(b.size))
    a0 = min(starts) if starts else pos[int(0.03 * (len(pos) - 1))]
    a1 = max(ends) if ends else pos[int(0.97 * (len(pos) - 1))]
    # THE EDGE IS THE FIRST LINE'S FIRST WORDS: a block of 3 or more letters in the first body line, not far before
    # the 10-letter anchor ("(1. 8. 2) Lemma. If $Q'$" matched in pieces shorter than 10 and was cut off)
    if body:
        L1 = len(B.letters(body[0].get("text") or "")); Ln = len(B.letters(body[-1].get("text") or ""))
        endb = sum(len(B.letters(l.get("text") or "")) for l in lines[:lines.index(body[-1])])
        near0 = [lo + b.a for b in sm.get_matching_blocks() if b.size >= 3 and skip <= b.b < skip + L1 and a0 - 2 * L1 <= lo + b.a <= a0]
        near1 = [lo + b.a + b.size - 1 for b in sm.get_matching_blocks() if b.size >= 3 and endb <= b.b + b.size - 1 < endb + Ln and a1 <= lo + b.a + b.size - 1 <= a1 + 2 * Ln]
        a0 = min(near0 + [a0]); a1 = max(near1 + [a1])
    u0, u1 = mo[a0], mo[a1]
    # THE FIRST AND LAST LINE'S OWN WORDS, by walking: the reading's letters of the first body line before the
    # anchor are compared with the provider's units before it, one more unit at a time (inline maths included);
    # the best match at a ratio of 0.6 or more wins. difflib inside a page window matched "since" to an earlier one.
    if body:
        at = {lo + b.a + i: b.b + i for b in sm.get_matching_blocks() for i in range(b.size)}
        f0 = skip; fl = B.letters(body[0].get("text") or "")
        pre = pl[f0:at[a0]][-200:] if a0 in at and at[a0] > f0 else ""      # the reading's letters before the anchor
        lt = lambda us: "".join(B.letters(re.sub(r"\\[a-zA-Z]+", "", t)) for k, t in us if k in ("word", "inline"))
        cover = lambda a, b: sum(x.size for x in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
        if pre:
            best = (0.0, 0)
            for k in range(1, 12):
                if u0 - k < 0 or U[u0 - k][0] not in ("word", "inline"): break
                r = cover(lt(U[u0 - k:u0]), pre) / len(pre)
                if r > best[0] + 1e-9: best = (r, k)
            if best[0] >= 0.6: u0 -= best[1]
        if not B.letters((body[0].get("text") or "")[:1] or "a"):
            k = 0                          # "(1. 8. 2) Lemma.": the number before the first word has no letters
            while k < 4 and u0 > 0 and U[u0 - 1][0] == "word" and NUMW.fullmatch(U[u0 - 1][1]): u0 -= 1; k += 1
        ll = B.letters(body[-1].get("text") or ""); e0 = endb
        post = pl[at[a1] + 1:e0 + len(ll)][:200] if a1 in at and at[a1] + 1 < e0 + len(ll) else ""
        if post:
            best = (0.0, 0)
            for k in range(1, 12):
                if u1 + k >= len(U) or U[u1 + k][0] not in ("word", "inline"): break
                r = cover(lt(U[u1 + 1:u1 + k + 1]), post) / len(post)
                if r > best[0] + 1e-9: best = (r, k)
            if best[0] >= 0.6: u1 += best[1]
        last = (body[-1].get("text") or "").rstrip()
        if last and not B.letters(last[-1]):
            k = 0                          # "Theorem 5. 3, 5. 4.": numbers after the last word
            while k < 6 and u1 + 1 < len(U) and U[u1 + 1][0] == "word" and NUMW.fullmatch(U[u1 + 1][1]): u1 += 1; k += 1
    # displays at the page's top or bottom: as many as the page has maths lines before / after its matched lines
    first_m = next(i for i, l in enumerate(lines) if B.letters(l.get("text") or "")[:8] and l.get("type") != "math")
    top_math = sum(1 for l in lines[:first_m] if l.get("type") == "math")  # number-only lines are not text
    k = 0
    while top_math and u0 > 0 and U[u0 - 1][0] in ("display", "inline") and k < top_math:
        u0 -= 1; k += U[u0][0] == "display"
    end_math = 0
    for l in reversed(lines):
        if l.get("type") == "math": end_math += 1
        elif NUM.match(l.get("text") or ""): continue
        else: break
    k = 0
    if end_math:          # the words that end the last text line may stand between it and the page's last display
        w = u1 + 1
        while w < len(U) and U[w][0] in ("word", "inline") and w - u1 <= 15:
            w += 1
        if w < len(U) and U[w][0] == "display":
            u1 = w - 1
    while end_math and u1 + 1 < len(U) and U[u1 + 1][0] in ("display", "inline") and k < end_math:
        u1 += 1; k += U[u1][0] == "display"
    return u0, u1


def place_pages(tex: str, d: dict) -> tuple[dict, list[tuple]]:
    """Every page of reading d with its share of tex placed in; a page with no anchor keeps its own lines"""
    U = B.units(tex)
    mls, mo = _letters_of_words(U)
    res, stats = {"pages": []}, []
    for pg in d["pages"]:
        c = cut(U, mls, mo, pg)
        if c is None:
            stats.append((pg.get("page"), "no anchor")); res["pages"].append(pg); continue
        out, n = B.place(render(U[c[0]:c[1] + 1]), {"pages": [pg]})
        res["pages"].append(out["pages"][0])
        stats.append((pg.get("page"), n["letters_matched"], n["letters"], n["lines_in"], n["lines_out"],
                      n["lines_latex"], n["displays"], n["tags_from_reading"]))
    return res, stats


def main(argv: list[str]) -> int:
    tex_path, lj, out_path = argv[:3]
    res, stats = place_pages(open(tex_path, encoding="utf-8").read(), json.load(open(lj, encoding="utf-8")))
    json.dump(res, open(out_path, "w", encoding="utf-8"), ensure_ascii=False)
    print("page letters_matched letters lines_in lines_out lines_with_latex displays tags")
    for s in stats:
        print(*s)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
