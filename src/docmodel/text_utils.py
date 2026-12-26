"""
Shared text primitives for OCR cleanup.

The soft-hyphen decision (does a line-final `word-` join with the next line?)
is needed by more than one operator. Centralizing the regex and the heuristic
here keeps the "good" decision in one place; callers supply their own
surrounding mechanics (which lines to look at, how to splice them).
"""
from __future__ import annotations

import re

# A line whose visible text ends with `word-` (Latin or German umlaut letters).
# group(1) is the word before the hyphen.
HYPHEN_TAIL = re.compile(r"([A-Za-zäöüÄÖÜß]+)-\s*$")

# First whitespace-delimited token of the following line.
NEXT_WORD = re.compile(r"^([A-Za-zäöüÄÖÜß0-9][^\s]*)")

# Prefixes that conventionally retain the hyphen even at end-of-line.
PRESERVE_PREFIXES = {
    # English
    "well", "self", "non", "pre", "anti", "co", "sub", "super",
    "inter", "cross", "re", "un", "over", "under", "multi", "semi",
    "ex", "post", "pro", "neo",
    # German
    "nicht", "halb", "fast", "all", "aussen", "ausser", "innen", "ober",
}


#: T-0156 — THE FACE WRAPPERS A READING MAY CARRY.
#:
#: `pdfdrill glyphlines` writes the face the page set a run in into the
#: reading's own `text`, as it already writes maths as `$...$`, because the
#: ink judge sets each line from that field and takes only the font family
#: from the page (`inkdrill judge.py:1269`) — so a wrapper that reached only
#: the `.tex` projection could not move `style_rate`.
#:
#: THE MODEL IS A DIFFERENT CONSUMER and for it they are noise. Measured on
#: 0864 p4, building the model from a reading that carries them:
#:
#:     ListProcessor    list_items_created      77 -> 1
#:     HeaderProcessor  levels_from_section_number 5 -> 0
#:     ParagraphProcessor  paragraphs_created    27 -> 45
#:
#: because `\textbf{3} RANKINGS ...` does not start with a digit, a bullet or
#: a capital any more. Three modules, and more would follow: every rule that
#: pattern-matches the start of a line. So they come off ONCE, here, where
#: the reading enters the model — not in each reader, and not by weakening
#: any of those patterns.
#:
#: Nothing is lost: the model's own emphasis comes from `fontspans`, which
#: reads the glyph layer directly, and the reading on disk keeps the
#: wrappers for the judge and for the LaTeX projection.
_FACE_WRAPPERS = ("\\textbf{", "\\textit{", "\\textsl{", "\\texttt{",
                  "\\textsc{", "\\textsf{")


_CTRL_WORD_END = re.compile(r"(?<!\\)\\[A-Za-z]+$")


def strip_face_wrappers(text: str) -> str:
    r"""`text` with `\textbf{…}` and its siblings unwrapped, braces and all.

    Brace-matched rather than regex-replaced, because the wrappers nest
    (`\textbf{\textit{x}}`) and because a brace of the text's own must
    survive: `a{b}c` is returned unchanged.
    """
    if not text or "\\text" not in text:
        return text
    out: list = []
    opened: list = []          # the depths at which a wrapper's group opened
    depth = 0
    i = 0
    n = len(text)
    def glue_guard(nxt):
        # a control word must not run into the letter the unwrapping brings
        # next to it: `\setminus\textit{ev}` became `\setminusev`, an
        # undefined command that stopped xelatex (pdfreader readings,
        # docmodel-d3's 250 files)
        if nxt.isalpha() and _CTRL_WORD_END.search("".join(out[-40:])):
            out.append(" ")

    while i < n:
        for cmd in _FACE_WRAPPERS:
            if text.startswith(cmd, i):
                opened.append(depth)
                depth += 1
                i += len(cmd)
                glue_guard(text[i:i + 1])
                break
        else:
            ch = text[i]
            if ch == "{":
                depth += 1
                out.append(ch)
            elif ch == "}":
                depth -= 1
                if opened and opened[-1] == depth:
                    opened.pop()          # the wrapper's own closing brace
                    glue_guard(text[i + 1:i + 2])
                else:
                    out.append(ch)
            else:
                out.append(ch)
            i += 1
    return "".join(out)


def is_soft_break(tail_word: str, next_token: str) -> bool:
    """
    Decide whether `tail_word-` at end-of-line is a soft hyphen (should join)
    rather than a real compound hyphen (should stay).

    Returns False (keep the hyphen) when the next token is empty, itself
    contains a hyphen (continuing a compound like "to-one"), starts uppercase
    (its own word), or `tail_word` is a conventional hyphen-retaining prefix.
    """
    if not next_token:
        return False
    if "-" in next_token:
        return False
    if next_token[0].isupper():
        return False
    if tail_word.lower() in PRESERVE_PREFIXES:
        return False
    return True


#: 256 — MathPix states the join. A line's own `subtype` says how it attaches
#: to the line BEFORE it; this maps that subtype to what to do at the break.
#: `newline` is a source line break inside running prose, so it joins with a
#: space exactly as `space` does. A subtype that is absent or unknown is not in
#: here, and the caller's own heuristic owns the break (59% of corpus text
#: lines). Three readers now share this dict: the paragraph composer, the
#: DehyphenationProcessor's derived stream, and the Dehyphenate mutator.
STATED_JOIN = {
    "continues_line_no_hyphen": "drop_hyphen",
    "continues_line_no_space": "no_space",
    "continues_line_space": "space",
    "continues_line_newline": "space",
}


#: A hyphenated token inside one line: its adjacent parts are compounds the
#: document spells with a hyphen.
_HYPHENATED = re.compile(r"[^\W_][\w]*(?:-[^\W_][\w]*)+")
_EDGE_PUNCT = "([{\"'`*_<"


_WORD = re.compile(r"[^\W_]+")
_MARK_TAIL = re.compile(r"[\d()\[\]]+$")


def hyphen_compounds(texts) -> frozenset:
    """Every `left-right` pair the document writes with a hyphen INSIDE a line,
    lowercased, and every word it writes (no hyphen in it). A line's end is not
    inside a line, so a break there is not counted as a pair."""
    out = set()
    for t in texts:
        for m in _HYPHENATED.finditer(t or ""):
            parts = m.group(0).lower().split("-")
            out.update(f"{a}-{b}" for a, b in zip(parts, parts[1:]))
        out.update(w.lower() for w in _WORD.findall(t or ""))
    return frozenset(out)


def doc_hyphen_compounds(doc, stream_name: str = "mathpix_lines") -> frozenset:
    """`hyphen_compounds` of a document's line stream, computed once per build.
    Kept as a plain attribute: it is no dataclass field, so the model file never
    carries it."""
    got = getattr(doc, "_hyphen_compounds", None)
    if got is None:
        from .line_content import line_content
        st = doc.streams.get(stream_name)
        got = hyphen_compounds(line_content(st.payload[a]) for a in st.anchors) if st else frozenset()
        doc._hyphen_compounds = got
    return got


def real_hyphen(head: str, tail: str, compounds=frozenset()) -> bool:
    r"""Is the hyphen ending `head` part of the word, though the line breaks there?

    MathPix states `continues_line_no_hyphen` for every hyphen at a line's end,
    real compounds included: on lib:5d5336d78d87 all 88 of them, so
    state-of-the-art, low-resource and Cat2Type-node2vec lost their hyphen
    (docmodel-d3). Two pieces of evidence, neither of them a dictionary:

      * TeX does not hyphenate a word that already holds a hyphen or a digit;
        it breaks such a word only at its own hyphen. `state-of-the-` + `art`,
        `bert-` + `base-uncased`, `Cat2Type-` + `node2vec` are breaks at a
        real hyphen.
      * the document writes the pair with a hyphen inside a line elsewhere
        (`coarse-grained`, `category-category`).

    The TeX rule is evidence only for a TeX-set page: Word and InDesign do break
    such words (stain-less-steel, two-dimen-sional, Ro-bust04 were 15 wrong keeps
    of 329 on 898 library files, docmodel-d3). So it does not hold where the two
    pieces joined are a word the document writes, and a digit closing the right
    piece after letters (a footnote mark, `tion1`, `tion(3)`) is not part of it.
    """
    words = head.rstrip().split()
    nxt = tail.lstrip().split()
    if not words or not nxt or not words[-1].endswith("-"):
        return False
    left = words[-1][:-1].lstrip(_EDGE_PUNCT)
    right = nxt[0].rstrip(".,;:!?)]}\"'`*_>")
    if not left or not right:
        return False
    a = left.split("-")[-1].lower()
    b = right.split("-")[0].lower()
    if f"{a}-{b}" in compounds:
        return True
    if _WORD.sub("", a + b) == "" and (a + b) in compounds:
        return False
    core = _MARK_TAIL.sub("", right)
    if core.isalpha():
        right = core
    return "-" in left or "-" in right or any(c.isdigit() for c in left + right)


def join_stated(prev: str, text: str, action: str,
                compounds=frozenset(), prev_raw: str = "") -> tuple[str, str, bool]:
    """
    Splice `text` onto `prev` as `action` (a STATED_JOIN value) states.

    Returns `(prev, chunk, hyphen_dropped)`: the possibly-rewritten preceding
    text, the piece to append to it, and whether a soft hyphen was removed.
    `prev + chunk` is the joined result.

    `drop_hyphen` is only a hyphen instruction when there IS one to drop. On a
    line MathPix already stripped (139,660 corpus lines) it just means "no
    extra character", so never amputate a real last letter.

    `as_is` appends the text untouched, for a caller whose line already
    carries its own joiner.

    ONLY A STATED JOIN IS NORMALIZED HERE. `text_display` carries MathPix's
    own layout, and a leading "\n\n" is it saying the line begins a block:
    all 34 numbered rules of texbook Appendix G start one that way. Stripping
    that from every line cost 8 of them their line in the projection, so a
    line that states no join is joined verbatim by the caller and never
    reaches this function.
    """
    if action == "as_is":
        return prev, text, False
    head = prev.rstrip()
    tail = text.lstrip()
    dropped = False
    if action == "drop_hyphen":
        # MathPix's `text_display` has already eaten the hyphen its subtype
        # says the break ate; the line's raw `text` (`prev_raw`) still has it.
        raw = (prev_raw or head).rstrip()
        if raw.endswith("-") and real_hyphen(raw, tail, compounds):
            left = raw.split()[-1][:-1]
            if not head.endswith("-") and head.endswith(left):
                head += "-"
            if head.endswith("-"):
                return head, tail, False
        m = HYPHEN_TAIL.search(head)
        if m is not None:
            head = head[: m.start()] + m.group(1)
            dropped = True
        return head, tail, dropped
    if action == "no_space":
        return head, tail, False
    return head, (" " + tail if tail else ""), False


def join_stated_lines(parts, default=None, compounds=frozenset()) -> str:
    """
    Join `(text, subtype)` continuation lines into one string. A part may carry
    a third element, the line's raw `text`, for `real_hyphen`.

    `subtype` decides via STATED_JOIN. Where it is absent `default` decides —
    a STATED_JOIN action, or a callable `(joined_so_far, next_text) -> action`
    for a caller with its own heuristic — and `None`, from either, means join
    with one space and touch nothing else, which is what all four callers did
    before. Empty texts are skipped, as they all did too.

    That default is not laziness: a line stating no join keeps whatever
    `text_display` gave it, including the leading "\n\n" MathPix uses to say
    the line begins a block. Normalizing those away is a layout decision this
    function has no business making, and it silently merged 8 of texbook
    Appendix G's 34 numbered rules into the rule above them.

    This exists because four composers each concatenated the lines of one
    object — paragraph, list item, abstract, sidenote — and each one joined
    with a space, so MathPix's stated join was ignored four times over in the
    very field it is stated in.
    """
    out = ""
    started = False
    prev_raw = ""
    for part in parts:
        text, subtype = part[0], part[1]
        raw = part[2] if len(part) > 2 else ""     # the line's raw `text`, when it differs
        if not text:
            continue
        if not started:
            out = text
            started = True
            prev_raw = raw
            continue
        before, prev_raw = prev_raw, raw
        action = STATED_JOIN.get(subtype or "")
        if action is None and default is not None:
            action = default(out, text) if callable(default) else default
        if action is None:
            out = out + " " + text
            continue
        head, chunk, _ = join_stated(out, text, action, compounds, before)
        out = head + chunk
    return out
