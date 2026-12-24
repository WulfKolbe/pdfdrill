r"""A LaTeX text without boxes, placed into a reading's regions by its letters (T-0214, the scan route).

A provider's LaTeX export (MathPix's .tex, when the plan gives no lines.json) has the content and no geometry;
a reading of the page (pdfreader on a scan) has the geometry and garbled content. This keeps the reading's lines and
regions and replaces each line's text with the LaTeX that lies there:

* the prose letters of both are aligned (difflib, no junk heuristic), and each word of the LaTeX goes to the line most
  of its letters fall on; a word of one or two letters that agrees with neither neighbour follows the next word, and
  the line order never goes back;
* inline maths travels with the word before it;
* each run of consecutive displays takes the free lines between its prose neighbours on ONE page, in order, and a
  display spanning several lines carries the union of their regions (`merged_ids` names the lines it absorbed);
* a numbered display the provider wrote as inline maths (`\item[1.] $..$`, `5. $..$`) moves down to the free lines
  right below the line it landed on.

The LaTeX is kept verbatim; only the maths delimiters change ($..$ -> \(..\), $$..$$ -> \[..\]). A line nothing lands
on keeps the reading's own text (`source` says which). Measured on an outside scan, 7 pages, against a corrected
reference: multi-token formulas exact 1/89 (the reading) -> 34/89, as many as the provider's text has whole-article
(37/89); prose CER per page 0.10-0.35 -> 0.000-0.092, every line with its region.
"""
from __future__ import annotations

import difflib
import re
import unicodedata

#: `\[` opens a display only when it is not the end of a row break: `\\[0pt]` inside an array is spacing, and taking
#: it for a display swallowed 160,462 characters of a volume, its section headers with them
#: a display environment at the top level is a display as well, kept verbatim with its \tag (MathPix writes a
#: numbered display as `\begin{gather*} .. \tag{1.9.2} \end{gather*}`)
_ENVS = "equation|align|gather|multline|eqnarray|flalign|alignat"
_DISPLAY = re.compile(r"\$\$(.+?)\$\$|(?<!\\)\\\[(.+?)(?<!\\)\\\]|(\\begin\{(" + _ENVS + r")(\*?)\}.+?\\end\{\4\5\})", re.S)
_ONE_ENV = re.compile(r"\\begin\{(" + _ENVS + r")(\*?)\}.+\\end\{\1\2\}", re.S)
_INLINE = re.compile(r"\$(.+?)\$|(?<!\\)\\\((.+?)(?<!\\)\\\)", re.S)
_SECTION = re.compile(r"(\\section\*?\{(?:[^{}]|\{[^{}]*\})*\})")
#: an equation number as a reading of the page writes it at the start of a line: "9.", "14 ."
_NUMBER = re.compile(r"^\s*(\d{1,3})\s*\.")
#: a display that carries its number already: \tag, or a leading "N." the provider set as text
_NUMBERED = re.compile(r"\\tag\b|^\s*\\\[\s*(?:\\text\s*\{\s*)?\d{1,3}\s*\.")


def letters(s: str) -> str:
    """the Latin letters of a text, lower case, accents off: what both readings can be compared on"""
    s = unicodedata.normalize("NFKD", s)
    return "".join(c.lower() for c in s if c.isalpha() and ord(c) < 0x250)


def _maths_letters(s: str) -> str:
    """letters with LaTeX command names left out: `\\boldsymbol{A}_{p}` is `ap`, as a reading of the page has it"""
    return letters(re.sub(r"\\[a-zA-Z]+", " ", s))


def units(tex: str) -> list[tuple[str, str]]:
    """[(kind, text)]: kind is word, header (a word of a section title), inline or display (its LaTeX)"""
    out: list[tuple[str, str]] = []
    # MathPix's Markdown keeps an article's title and byline, which its LaTeX export drops: `\title{..}` is a
    # heading, `\author{..}` the byline's words
    tex = re.sub(r"\\title\{\s*(.*?)\s*\}(?=\s*(?:\n|$))", lambda m: "\\section*{" + m.group(1) + "}", tex, flags=re.S)
    tex = re.sub(r"\\author\{\s*(.*?)\s*\}(?=\s*(?:\n|$))", lambda m: m.group(1), tex, flags=re.S)

    def prose(t: str) -> None:
        t = re.sub(r"\\(?:begin|end)\{(?:itemize|enumerate)\}", " ", t)
        t = re.sub(r"\\item\[([^\]]*)\]", r" \1 ", t)
        # a line break \\\\ in the text is a space; inside an inline formula it is an array's row break and stays
        # (an inline 2x2 array `A & B \\\\ 0 & D` lost its row break)
        pos = 0
        for m in _INLINE.finditer(t):
            out.extend(("word", w) for w in t[pos:m.start()].replace("\\\\", " ").split())
            out.append(("inline", (m.group(1) or m.group(2)).strip()))
            pos = m.end()
        out.extend(("word", w) for w in t[pos:].replace("\\\\", " ").split())

    def between(t: str) -> None:          # the text between displays: its section titles, and prose
        for part in _SECTION.split(t):
            h = re.fullmatch(r"\\section\*?\{(.*)\}", part, re.S)
            if h:
                out.extend(("header", w) for w in h.group(1).replace("\\\\", " ").split())
            else:
                prose(part)

    pos = 0
    for m in _DISPLAY.finditer(tex):
        between(tex[pos:m.start()])
        out.append(("display", m.group(3).strip() if m.group(3) else "\\[" + (m.group(1) or m.group(2)).strip() + "\\]"))
        pos = m.end()
    between(tex[pos:])                    # ...after the last display as well: a title there was read as words
    return out


def _prose_words(text) -> list[str]:
    """The words of a line outside its maths, numbers and punctuation"""
    t = re.sub(r"\\\(.*?\\\)|\\\[.*?\\\]", " ", text or "", flags=re.S)
    return [w for w in t.split() if any(c.isalpha() for c in w)]


def _union(regions: list[dict]) -> dict:
    x0 = min(r["top_left_x"] for r in regions); y0 = min(r["top_left_y"] for r in regions)
    x1 = max(r["top_left_x"] + r["width"] for r in regions); y1 = max(r["top_left_y"] + r["height"] for r in regions)
    return {"top_left_x": x0, "top_left_y": y0, "width": x1 - x0, "height": y1 - y0}


def place(tex: str, reading: dict) -> tuple[dict, dict]:
    """(the reading with the LaTeX in its lines, counts). `reading` is a lines.json dict; it is not changed."""
    us = units(tex)
    plines = [(pi, li, ln) for pi, pg in enumerate(reading["pages"]) for li, ln in enumerate(pg["lines"])]

    pstream: list[str] = []; powner: list[int] = []
    for k, (_, _, ln) in enumerate(plines):
        if ln.get("type") == "page_info":
            continue
        for c in _maths_letters(ln.get("text") or ""):
            pstream.append(c); powner.append(k)
    mstream: list[str] = []; mowner: list[int] = []
    for u, (kind, t) in enumerate(us):
        # INLINE MATHS IS ALIGNED TOO: the reading writes its own inline maths as LaTeX, so its letter stream holds
        # `aprimerightarrowa` where the provider has `$\lambda: A^{\prime} \rightarrow A$`. Left out, the provider's
        # formula rode with the word before it, and one that opens a line ended the line above.
        if kind in ("word", "header", "inline"):
            for c in (_maths_letters(t) if kind == "inline" else letters(t)):
                mstream.append(c); mowner.append(u)
    sm = difflib.SequenceMatcher(None, "".join(mstream), "".join(pstream), autojunk=False)
    votes: dict[int, list[int]] = {}
    matched = 0
    for a, b, n in sm.get_matching_blocks():
        for i in range(n):
            votes.setdefault(mowner[a + i], []).append(powner[b + i])
        matched += n
    # an inline formula votes only when enough of it matched: 3 letters and half its own; else it rides along
    line_of = {u: max(set(v), key=v.count) for u, v in votes.items()
               if us[u][0] != "inline" or (len(v) >= 3 and 2 * len(v) >= len(_maths_letters(us[u][1])))}
    # the reading's letters no provider letter matched, at the head and at the tail of each line
    hit: set[int] = set()
    for a, b, n in sm.get_matching_blocks():
        hit.update(range(b, b + n))
    head_free: dict[int, int] = {}
    tail_free: dict[int, int] = {}
    seen: set[int] = set()
    for i, k in enumerate(powner):
        if i in hit:
            seen.add(k)
        elif k not in seen:
            head_free[k] = head_free.get(k, 0) + 1
    seen = set()
    for i in range(len(powner) - 1, -1, -1):
        k = powner[i]
        if i in hit:
            seen.add(k)
        elif k not in seen:
            tail_free[k] = tail_free.get(k, 0) + 1
    # A WORD THE PRINT HYPHENATED is split where the page breaks it: its letters fall on two lines and the reading's
    # first one ends in "-". Whole, "definition," stood on the first line and the next lost its "tion,".
    split: dict[int, tuple[str, str]] = {}
    for u, v in votes.items():
        if us[u][0] != "word" or len(set(v)) != 2:
            continue
        k1, k2 = sorted(set(v))
        if k2 != k1 + 1 or not (plines[k1][2].get("text") or "").rstrip().endswith("-"):
            continue
        n, cut = v.count(k1), 0
        for i, ch in enumerate(us[u][1]):
            if letters(ch):
                n -= 1
                if n == 0:
                    cut = i + 1
                    break
        if 0 < cut < len(us[u][1]):
            split[u] = (us[u][1][:cut] + "-", us[u][1][cut:])
            line_of[u] = k1

    texty = [u for u, (kind, _) in enumerate(us) if kind in ("word", "header", "inline")]
    # A NUMBER THAT OPENS A LINE: "(1.8.4)" and "(1.9)" have no letters, take no part in the alignment, and the fill
    # below gave them the line before. Where the reading's next line begins with the same digits, it is theirs.
    def digits(t):
        return "".join(c for c in t if c.isdigit())
    def head(k):
        return digits(re.sub(r"\\[a-zA-Z]+", " ", plines[k][2].get("text") or "")[:40])
    for j, u in enumerate(texty):
        if u in line_of or not digits(us[u][1]) or letters(us[u][1]):
            continue
        p = next((line_of[w] for w in reversed(texty[:j]) if w in line_of), None)
        n = next((line_of[w] for w in texty[j + 1:] if w in line_of), None)
        if n is not None and n != p and head(n).startswith(digits(us[u][1])):
            line_of[u] = n
    # AN INLINE FORMULA TOO SHORT TO VOTE ("$(A,[\\phi]) / \\sim$" has one letter) rode with the word before. Where
    # it stands between two lines, the reading's next line opening with letters nothing matched and the line before
    # ending on matched ones, it opens the next line; the punctuation after it follows it there.
    for j, u in enumerate(texty):
        if us[u][0] != "inline" or u in line_of:
            continue
        p = next((line_of[w] for w in reversed(texty[:j]) if w in line_of), None)
        n = next((line_of[w] for w in texty[j + 1:] if w in line_of), None)
        if p is not None and n == p + 1 and head_free.get(n, 0) and not tail_free.get(p, 0):
            line_of[u] = n
    prev = None
    for u in texty:                       # a word with no matched letter takes its neighbour's line
        if u in line_of:
            prev = line_of[u]
        elif prev is not None:
            line_of[u] = prev
    nxt = None
    for u in reversed(texty):
        if u in line_of:
            nxt = line_of[u]
        elif nxt is not None:
            line_of[u] = nxt
    seq = [u for u in range(len(us)) if u in line_of]
    for i in range(1, len(seq) - 1):
        u = seq[i]
        if len(letters(us[u][1])) <= 2 and line_of[u] not in (line_of[seq[i - 1]], line_of[seq[i + 1]]):
            line_of[u] = line_of[seq[i + 1]]
    # A SHORT WORD BETWEEN TWO DISPLAYS ("A et B") has no line of its own. Taken for the line of the prose after
    # it, it gave the first display every free line and set the second on that prose line. It continues the line
    # before (so the displays share the free lines as one run) and is set where it is read: before the second.
    joins: set[int] = set()
    for u in list(line_of):
        if (0 < u < len(us) - 1 and us[u][0] == "word" and len(letters(us[u][1])) <= 2
                and us[u - 1][0] == "display" and us[u + 1][0] == "display"):
            prev = next((line_of[v] for v in range(u - 1, -1, -1) if v in line_of), None)
            if prev is not None:
                line_of[u] = prev
                joins.add(u)
    last = -1
    for u in sorted(line_of):             # the order of lines never goes back
        line_of[u] = max(line_of[u], last)
        last = line_of[u]
    inline_at = {u: line_of.pop(u) for u in list(line_of) if us[u][0] == "inline"}

    content: dict[int, list[str]] = {}
    into: dict[int, int] = {}

    def before(u: int) -> int:
        return next((line_of[v] for v in range(u - 1, -1, -1) if v in line_of), -1)

    def after(u: int) -> int:
        return next((line_of[v] for v in range(u + 1, len(us)) if v in line_of), len(plines))

    for u, (kind, t) in enumerate(us):
        if kind == "word" and u in split:
            content.setdefault(line_of[u], []).append(split[u][0])
            content.setdefault(line_of[u] + 1, []).append(split[u][1])
        elif kind in ("word", "header") and u not in joins:
            content.setdefault(line_of[u], []).append(t)
        elif kind == "inline" and u in inline_at and before(u) <= inline_at[u] <= after(u):
            k, b = inline_at[u], before(u)
            if (k > b >= 0 and k not in content and content.get(b) and re.fullmatch(r"\d{1,3}\.", content[b][-1])
                    and us[u - 1] == ("word", content[b][-1])):
                content.setdefault(k, []).append(content[b].pop())     # its number "1." opens the line with it
            content.setdefault(k, []).append("\\(" + t + "\\)")
        elif kind == "inline":
            k = before(u)
            content.setdefault(k if k >= 0 else after(u), []).append("\\(" + t + "\\)")

    heights: dict[int, list] = {}
    for pi, _, ln in plines:
        if ln.get("type") == "text" and isinstance(ln.get("region"), dict):
            heights.setdefault(pi, []).append(ln["region"]["height"])
    med = {pi: sorted(h)[len(h) // 2] for pi, h in heights.items()}

    def tall(k: int) -> bool:
        r, m = plines[k][2].get("region"), med.get(plines[k][0])
        return isinstance(r, dict) and bool(m) and r["height"] >= 2 * m

    parts: dict[int, tuple] = {}
    alone: dict[int, tuple[list[str], list[int]]] = {}

    def maths_rows(a: int) -> list[int]:
        """the lines after `a` on its page the reading holds no prose in, and the provider at most two words"""
        rows = []
        for k in range(a + 1, len(plines)):
            ln = plines[k][2]
            if (plines[k][0] != plines[a][0] or ln.get("type") not in ("text", "math")
                    or len(_prose_words(ln.get("text"))) >= 3 or len(content.get(k, [])) > 2):
                break
            rows.append(k)
        return rows

    def closer(run: list[int], rows: list[int], a: int) -> bool:
        """the display's letters match the reading's rows better than its prose line `a` (where the reading may have
        read a short display at the end of that line: "II. Pour \\lambda=2 on a A_p=\\frac{1}{2}")"""
        d = "".join(_maths_letters(us[r][1]) for r in run)
        def hits(t: str) -> int:
            return sum(n for _, _, n in difflib.SequenceMatcher(None, d, _maths_letters(t), autojunk=False).get_matching_blocks())
        rt = " ".join(plines[k][2].get("text") or "" for k in rows)
        # ...and they are its rows: it accounts for half their letters (a reading line holding this display, "or"
        # and the next display is not its own box)
        return hits(rt) > hits(plines[a][2].get("text") or "") and 2 * hits(rt) >= len(_maths_letters(rt))

    u = 0
    while u < len(us):                    # displays: a run shares the free lines between its prose neighbours
        if us[u][0] != "display":
            u += 1
            continue
        run, v = [u], u + 1
        while v < len(us) and us[v][0] in ("display", "inline"):
            if us[v][0] == "display":
                run.append(v)
            v += 1
        a, b = before(u), after(run[-1])
        gap = [k for k in range(a + 1, b) if k not in content and plines[k][2].get("type") != "page_info"]
        gap = [k for k in gap if plines[k][0] == plines[gap[0]][0]] if gap else gap
        def text_of(r: int) -> str:
            return (us[r - 1][1] + " " if r - 1 in joins else "") + us[r][1]
        # ...NO FREE LINE, BUT A PROSE NEIGHBOUR TWICE AS TALL AS THE PAGE'S TEXT LINES: the reading set the display and
        # that prose as one line (outside volume p11: a display and "Soit pour abréger" under it in one 308 px box, 4.5
        # times the page's text lines). The display takes that line's part on its side, the prose keeps one line height.
        side = (b if b < len(plines) and b in content and tall(b) else a if a >= 0 and a in content and tall(a) else None)
        if not gap and side is not None:
            parts.setdefault(side, ("top" if side == b else "bottom", []))[1].extend(text_of(r) for r in run)
        elif not gap and a >= 0 and (rows := maths_rows(a)) and closer(run, rows, a):
            # ...NO FREE LINE, BUT THE READING HAS MATHS-ONLY LINES AFTER THE PROSE: the word after the display
            # ("etc.") matched letters in the reading's garbled rows of it and took them. The display is a line of its
            # own over those rows, not text on the prose line before it (outside volume p11).
            alone.setdefault(a, ([], rows))[0].extend(text_of(r) for r in run)
        elif not gap:
            for r in run:
                content.setdefault(a if a >= 0 else b, []).append(text_of(r))
        else:
            n, m = len(run), len(gap)
            for i, r in enumerate(run):
                grp = gap[i * m // n:(i + 1) * m // n] or [gap[min(i, m - 1)]]
                if grp[0] in into:        # its line went to the display before it: it joins that line
                    content.setdefault(into[grp[0]], []).append(text_of(r))
                    continue
                content.setdefault(grp[0], []).append(text_of(r))
                for k in grp[1:]:
                    into[k] = grp[0]
        u = run[-1] + 1

    k = 0
    while k < len(plines):                # a numbered display written inline moves to the free lines below
        if k in content or k in into or plines[k][2].get("type") == "page_info":
            k += 1
            continue
        run = [k]
        j = k + 1
        while (j < len(plines) and j not in content and j not in into and plines[j][0] == plines[k][0]
               and plines[j][2].get("type") != "page_info"):
            run.append(j); j += 1
        prev = next((p for p in range(k - 1, -1, -1) if p in content and plines[p][0] == plines[k][0]), None)
        tail: list[str] = []
        if (prev is not None and len(content[prev]) >= 2 and re.fullmatch(r"[,.:;]", content[prev][-1])
                and content[prev][-2].startswith("\\(")):
            tail = [content[prev].pop()]
        # ...only off a line that keeps prose: a formula its letters already put on a line of its own stays there
        # (the number "7." and a full stop beside it are not prose)
        own = (prev is not None and content[prev] and content[prev][-1].startswith("\\(")
               and all(re.fullmatch(r"\d{1,3}\.|[,.:;]", w) or w.startswith("\\(") for w in content[prev]))
        if own:
            if tail:
                content[prev].extend(tail)
        elif prev is not None and content[prev] and content[prev][-1].startswith("\\("):
            moved = [content[prev].pop()] + tail
            if content[prev] and re.fullmatch(r"\d+\.", content[prev][-1]):
                moved.insert(0, content[prev].pop())
            if not content[prev]:
                del content[prev]
            content[run[0]] = moved
            for r in run[1:]:
                into[r] = run[0]
        elif tail:
            content[prev].extend(tail)
        k = j

    out = {key: val for key, val in reading.items() if key != "pages"}
    out["pages"] = [dict({key: val for key, val in pg.items() if key != "lines"}, lines=[]) for pg in reading["pages"]]
    # a display line of its own takes over those of its rows nothing else was placed on (the reading's garbled copy)
    taken = {k for _, rows in alone.values() for k in rows if k not in content}
    for k, (pi, _, ln) in enumerate(plines):
        if k in into or k in taken:
            continue
        nl = dict(ln)
        if k in content:
            # the provider sets a space between a formula and its punctuation, "\\(E\\) ." -- the print does not
            text = re.sub(r"\\\)\s+([.,;:!?)])", r"\\)\1", " ".join(content[k]))
            nl["text"] = nl["text_display"] = text
            nl["source"] = "latex"
            if (text.startswith("\\[") and text.endswith("\\]") and text.count("\\[") == 1) or _ONE_ENV.fullmatch(text):
                nl["type"] = "math"
            elif ln.get("type") in ("math", "diagram"):
                nl["type"] = "text"
        else:
            nl["source"] = "reading"
        kids = [j for j, h in into.items() if h == k]
        if kids:
            regions = [r for r in [ln.get("region")] + [plines[j][2].get("region") for j in kids] if r]
            if regions:
                nl["region"] = _union(regions)
            nl["merged_ids"] = [plines[j][2].get("id") for j in kids]
        # A NUMBER THE PROVIDER DROPPED is kept: a display whose LaTeX has none, over lines of which the reading
        # read one as "N." at a line start, gets it back as \tag{N.}.
        text = nl.get("text") or ""
        if nl.get("source") == "latex" and nl.get("type") == "math" and not _NUMBERED.search(text):
            nums = [m.group(1) for j in [k] + kids for m in [_NUMBER.match(plines[j][2].get("text") or "")] if m]
            if len(nums) == 1:
                tag = " \\tag{" + nums[0] + ".}"
                if text.endswith("\\]"):
                    nl["text"] = nl["text_display"] = text[:-2].rstrip() + tag + "\\]"
                else:
                    i = text.rindex("\\end{")
                    nl["text"] = nl["text_display"] = text[:i].rstrip() + tag + "\n" + text[i:]
                nl["tag_from_reading"] = nums[0]
        if k in parts and isinstance(nl.get("region"), dict):
            where, texts = parts[k]
            r, hp = nl["region"], min(nl["region"]["height"], med[pi])
            dl = dict(nl, id=str(nl.get("id")) + "d", type="math", source="latex")
            dl["text"] = dl["text_display"] = " ".join(texts)
            dl.pop("merged_ids", None)
            pre = {"top_left_x": r["top_left_x"], "width": r["width"]}
            if where == "top":            # the display above, the prose on the box's last line
                dl["region"] = dict(pre, top_left_y=r["top_left_y"], height=r["height"] - hp)
                nl["region"] = dict(pre, top_left_y=r["top_left_y"] + r["height"] - hp, height=hp)
                out["pages"][pi]["lines"] += [dl, nl]
            else:                         # the prose on the box's first line, the display below
                dl["region"] = dict(pre, top_left_y=r["top_left_y"] + hp, height=r["height"] - hp)
                nl["region"] = dict(pre, top_left_y=r["top_left_y"], height=hp)
                out["pages"][pi]["lines"] += [nl, dl]
            continue
        out["pages"][pi]["lines"].append(nl)
        if k in alone:
            texts, rows = alone[k]
            dl = dict(nl, id=str(nl.get("id")) + "d", type="math", source="latex")
            dl["text"] = dl["text_display"] = " ".join(texts)
            dl["merged_ids"] = [plines[j][2].get("id") for j in rows if j in taken]
            dl["region"] = _union([plines[j][2]["region"] for j in rows if isinstance(plines[j][2].get("region"), dict)])
            out["pages"][pi]["lines"].append(dl)
    # A TALL PROSE LINE BESIDE A DISPLAY: the reading set a display's last row (or its "etc.") and the prose after it
    # as one box, or the prose and a display's first row (outside volume p1: "ou bien celle-ci:" in a 149 px box with
    # the row above it, 2.2 times the page's lines). The prose keeps one line height on its side, the display's box
    # grows over the rest. A line that is a formula with its number ("1. \\(..\\)") is one printed line, tall by its
    # fractions, and stays.
    for pi, pg in enumerate(out["pages"]):
        L, m = pg["lines"], med.get(pi)
        for i, nl in enumerate(L):
            r = nl.get("region")
            if (not m or nl.get("type") != "text" or nl.get("source") != "latex" or not isinstance(r, dict)
                    or r["height"] < 2 * m or len(_prose_words(nl.get("text"))) < 3):
                continue
            up = L[i - 1] if i > 0 else None
            dn = L[i + 1] if i + 1 < len(L) else None
            def near(o, below):
                q = o.get("region") if o else None
                if not (o and o.get("type") == "math" and isinstance(q, dict)):
                    return False
                gap = r["top_left_y"] - (q["top_left_y"] + q["height"]) if not below else q["top_left_y"] - (r["top_left_y"] + r["height"])
                return gap <= m
            if near(up, False):
                cut = r["top_left_y"] + r["height"] - m
                up["region"] = _union([up["region"], dict(r, height=cut - r["top_left_y"])])
                nl["region"] = dict(r, top_left_y=cut, height=m)
            elif near(dn, True):
                cut = r["top_left_y"] + m
                dn["region"] = _union([dn["region"], dict(r, top_left_y=cut, height=r["top_left_y"] + r["height"] - cut)])
                nl["region"] = dict(r, height=m)
    counts = {"units": len(us), "displays": sum(k == "display" for k, _ in us), "letters": len(mstream),
              "letters_matched": matched, "lines_in": len(plines),
              "lines_out": sum(len(p["lines"]) for p in out["pages"]),
              "lines_latex": sum(1 for p in out["pages"] for ln in p["lines"] if ln.get("source") == "latex"),
              "tags_from_reading": sum(1 for p in out["pages"] for ln in p["lines"] if ln.get("tag_from_reading"))}
    return out, counts
