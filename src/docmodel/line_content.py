"""What a parser reads from a line of a lines.json (contracts/reading.md §7).

`text` is the line's content; `text_display` is a PRESENTATION string, written and never parsed. It is a fragment of the
page's LaTeX document (separator, an environment's opening or closing, the line's text), and pdfdrill writes it from the
line's fields. A parser that read `text_display or text` took the presentation for the content: a reading that carried
another `text_display` gave another model.

Two exceptions, both MathPix's, because MathPix states these things in no other field:

- `line_content`: four line types where MathPix writes `text: ""` and puts the content only in `text_display`
  (on 273 library documents: table_spanning_cell 295 lines, qed_symbol 781, form_field 28, table_split_cell 1).
  For those the content is read from `text_display`, stripped.
- `line_stated`: three facts of structure MathPix states only in `text_display` -- a block starts here (a leading
  blank line), a heading's level (`\\section*` / `\\subsection*`), a figure's caption (`\\caption{..}`). Read only from a
  MathPix reading; our own readers state them as fields, and their `text_display` is built from those fields.
"""
import re

#: line types whose content MathPix puts only in text_display
TD_ONLY = frozenset({"table_spanning_cell", "table_split_cell", "qed_symbol", "form_field"})

_HEADING = re.compile(r"\\((?:sub)*section|chapter|part|paragraph)\*?\{")
_CAPTION = re.compile(r"\\caption\{")


def _balanced(s: str) -> bool:
    return s.count("\\(") == s.count("\\)")


def _display_or_text(line: dict) -> str:
    """A MathPix-format line as it was always read, `text_display or text` -- except where the display's inline maths
    delimiters do not balance and `text`'s do: MathPix's display can drop the opening `\\(` of a span that starts a
    line (inkdrill d084739: 119,529 host readings in 109 documents), and a span taken from it would run on into the
    prose. Then the line is read from `text`. (On 12 MathPix outside documents, 0 of 1,446 lines with spans.)"""
    display, text = line.get("text_display") or "", line.get("text") or ""
    if display and not _balanced(display) and _balanced(text):
        return text
    return display or text


def _content(line: dict) -> str:
    """`text`, or for a type MathPix leaves `text` empty on, its `text_display` stripped."""
    text = line.get("text") or ""
    if text or line.get("type") not in TD_ONLY:
        return text
    return (line.get("text_display") or "").strip()


def line_content(line: dict) -> str:
    """The line's content.

    A line of one of OUR readers (stamped `_own_reader` at ingest, docmodel.modules.page) is read from its fields:
    `text`, never its `text_display`. Every other line is read as before, `text_display or text`: a MathPix line,
    because MathPix states in `text_display` alone what later stages read (the `\\footnotetext{` wrapper a footnote
    block spells across its children, `\\section*{Abstract}`, `\\title{`, a hyphen its `subtype` says the break ate --
    reading `text` for MathPix changed 1,317 objects on 12 MathPix documents, T-0216 model diff); and a line of a model
    built before the stamp, which is served without a rebuild and must read as it was built."""
    if line.get("_own_reader"):
        return _content(line)
    return _display_or_text(line)


def is_mathpix(source) -> bool:
    """Whether a reading declared (or defaulted, docmodel.main) as `source` is in MATHPIX'S FORMAT: MathPix's own, or
    Gemma4's (`gemma4-ink-yolo`, the metered lane that stands in for MathPix and writes MathPix's `text_display`,
    statements included). Gemma4 states a block start only as a leading blank line in `text_display`, on 9 of 10 such
    lines against a `subtype` that claims a continuation: read as one of our field-stating readers, 2312.11532 p6 went
    merged 0 -> 3, matched 7 -> 5 (tests/test_the_board_counts_only_improve.py). The fields-only rule is for the
    readers that state structure in fields: pdfreader, the glyph reader, pdfminer."""
    s = str(source or "mathpix").lower()
    return s.startswith("mathpix") or s.startswith("gemma")


def _braced(s: str, start: int) -> str:
    """The text of the brace group opening at s[start - 1] == '{'."""
    depth, i = 1, start
    while i < len(s) and depth:
        depth += {"{": 1, "}": -1}.get(s[i], 0)
        i += 1
    return s[start:i - 1] if depth == 0 else s[start:]


def line_stated(line: dict, source) -> dict:
    """The structure a MathPix reading states in `text_display` alone: `block_start` (a leading blank line),
    `heading_cmd` (section, subsection, ...), `caption`. Empty for any other reader's line."""
    if not is_mathpix(source):
        return {}
    td = line.get("text_display") or ""
    out = {"block_start": td.startswith("\n\n")}
    m = _HEADING.search(td)
    if m:
        out["heading_cmd"] = m.group(1)
    m = _CAPTION.search(td)
    if m:
        out["caption"] = _braced(td, m.end())
    return out


def scan_text(line: dict, source) -> str:
    """The text a formula scan reads on a line: its content, and on a MathPix figure or chart (whose `text` is "")
    the caption MathPix states in `text_display` -- the formulas of a caption are found there (676: 27 published rows
    lost their host line when a scan skipped them). The model's FormulaProcessor and inlinectx read this one string."""
    if is_mathpix(source):                      # as the model reads a MathPix line (line_content)
        return _display_or_text(line)
    text = _content(line)
    if text or line.get("type") not in ("diagram", "chart"):
        return text
    return line_stated(line, source).get("caption", "")


_IMAGE = re.compile(r"!\[[^\]]*\]\(|\\includegraphics|\\caption\{")


def figure_display(line: dict, source) -> str:
    """The figure a MathPix line states in `text_display` alone: an image (`![](url)`, or a `figure` environment with
    `\\includegraphics` and its `\\caption{}`) on a line whose `text` is "". MathPix does this on 2,170 of 288,880 lines
    of 340 library documents (1,896 diagram, 256 chart, 7 code, 10 text). Read by the Picture and Diagram modules only;
    "" for any other reader's line and for a line with text, whose content is `text`."""
    if (line.get("text") or "").strip() or not is_mathpix(source):
        return ""
    td = line.get("text_display") or ""
    return td.strip() if _IMAGE.search(td) else ""
