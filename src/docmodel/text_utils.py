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


def join_stated(prev: str, text: str, action: str) -> tuple[str, str, bool]:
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
        m = HYPHEN_TAIL.search(head)
        if m is not None:
            head = head[: m.start()] + m.group(1)
            dropped = True
        return head, tail, dropped
    if action == "no_space":
        return head, tail, False
    return head, (" " + tail if tail else ""), False


def join_stated_lines(parts, default=None) -> str:
    """
    Join `(text, subtype)` continuation lines into one string.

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
    for text, subtype in parts:
        if not text:
            continue
        if not started:
            out = text
            started = True
            continue
        action = STATED_JOIN.get(subtype or "")
        if action is None and default is not None:
            action = default(out, text) if callable(default) else default
        if action is None:
            out = out + " " + text
            continue
        head, chunk, _ = join_stated(out, text, action)
        out = head + chunk
    return out
