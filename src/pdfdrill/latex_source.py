"""
LaTeX source ingest — the author's .tex as a competing provenance.

For arXiv papers we usually have BOTH the PDF (→ MathPix lines.json) and the
author's LaTeX source (the e-print .tgz). The .tex is the *gold* form of each
equation, so we lift it in and attach it to each MathPix `Equation` as a
`provenance="tex"` reading (alongside snip/llm) — it becomes another column in
`compare` and a reference for scoring.

Two LaTeX forms are kept per element, exactly as the LATW pipeline does:
  - **original**  — verbatim author LaTeX (may use \\-macros from the preamble),
  - **expanded**  — preamble macros inlined by bounded fixpoint, so the snippet
                    is self-contained (this is what a later latex→dvi→dvisvgm
                    step would compile; TikZ/tables can't render in KaTeX).

This module is pure / network-free / no LaTeX tools — only string processing,
so it is fully unit-testable here. The SVG (dvisvgm) projector is a separate,
later step.
"""
from __future__ import annotations

import gzip
import os
import re
import tarfile
import tempfile
import zipfile

# Display-math environments whose body we lift as one equation each.
_DISPLAY_ENVS = (
    "equation", "align", "gather", "multline", "eqnarray", "displaymath",
    "alignat", "flalign", "math",
)


# ---------------------------------------------------------------------------
# Source acquisition (.tex file, or arXiv .tgz/.tar.gz of many files)
# ---------------------------------------------------------------------------

#: a comment: an unescaped `%` -- after an even run of backslashes (`\\%` is a line break, then a comment), which
#: the sub writes back as group 1. `(?<!\\)%` alone kept `a \\% \def..` as source (found by eqlists)
COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%.*")


def strip_comments(tex: str) -> str:
    """Remove LaTeX line comments (% to EOL) but keep escaped \\%."""
    return COMMENT.sub(r"\1", tex)                     # `\\%`: a line break, then a comment


def _balanced(text: str, open_idx: int) -> str:
    """Return the substring inclusive of the braces starting at text[open_idx]=='{'."""
    depth, out = 0, []
    for i in range(open_idx, len(text)):
        c = text[i]
        out.append(c)
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                break
    return "".join(out)


def _brace_arg_after(text: str, cmd: str) -> str | None:
    """The brace-balanced argument of the first `cmd` (e.g. `\\title`), or None.
    Skips a `\\title*`/optional `[..]` by scanning to the first `{`."""
    i = text.find(cmd)
    while i != -1:
        j = i + len(cmd)
        # a longer command sharing the prefix (\titleformat) is not \title
        if j < len(text) and (text[j].isalpha()):
            i = text.find(cmd, i + 1)
            continue
        # skip a `*` and one optional `[..]` before the mandatory `{`
        while j < len(text) and text[j] in " *\t":
            j += 1
        if j < len(text) and text[j] == "[":
            k = text.find("]", j)
            j = k + 1 if k != -1 else j
        while j < len(text) and text[j] in " \t\n":
            j += 1
        if j < len(text) and text[j] == "{":
            return _balanced(text, j)[1:-1]
        i = text.find(cmd, i + 1)
    return None


# control words dropped from a title/author arg. The `(?![a-zA-Z])` word-boundary
# stops `\affil` swallowing the front of `\affiliations` (→ a stray "iations").
_FRONT_STRIP = re.compile(
    r"\\(?:thanks|footnote|footnotemark|inst|orcid|email|affiliations?|affil"
    r"|IEEEauthorblock[AN]|IEEEauthorrefmark|corref|correfauthor|address"
    r"|institute|institution"
    # T-0156 class C — imsart's own author furniture. `\thanks` above does not
    # reach `\thanksref` (the `(?![a-zA-Z])` guard stops it), and none of these
    # was here, so `meta["authors"]` kept them and the projection emitted
    #     \author{\fnms{Mohsen} \snm{Bayati}\thanksref{t1}\ead[label=e1]{…}}
    # — 4 undefined control sequences on arxiv.0912.2444 at .tex l.26. They
    # carry no field any requirement reads: the owner's six gates ask for
    # addressable paragraphs, BibTeX references, equation numbers,
    # cross-references and an AI review, and the TiddlyWiki projector's only
    # `authors` field is written for a REFERENCE object, never for the
    # document's own front matter.
    r"|thanksref|ead|printead|runauthor|runtitle|kwd|dvtx|tnotetext|fntext"
    r")(?![a-zA-Z])\s*(?:\[[^\]]*\])?(?:\{[^}]*\})?")


# font-SIZE / case wrappers that carry text but must be UNWRAPPED (kept content,
# dropped command): `\large`/`\Large`/… take no braces; `\NoCaseChange{…}`/
# `\textbf{…}`/… wrap a group. `\NoCaseChange` (textcase) is undefined in the
# default preamble, so a surviving `\NoCaseChange{…}` errors.
_FRONT_SIZE = re.compile(
    r"\\(?:tiny|scriptsize|footnotesize|small|normalsize|large|Large|LARGE"
    r"|huge|Huge|bfseries|itshape|rmfamily|sffamily|ttfamily|upshape|mdseries)"
    r"(?![a-zA-Z])")
_FRONT_WRAP = re.compile(
    r"\\(?:NoCaseChange|MakeUppercase|MakeLowercase|textbf|textit|textrm|texttt"
    r"|textsc|textsf|textnormal|emph|mbox|text|uppercase|lowercase"
    # T-0156 class C — imsart splits a name into `\fnms{Mohsen} \snm{Bayati}`.
    # These are UNWRAPPED, not stripped: the name is the one thing in that
    # front matter a requirement does read, through `meta["authors"]` and the
    # `\author{…}` the projection emits from it.
    r"|fnms|snm|suffix)\s*\{")


def _unwrap_group(s: str, open_idx: int) -> tuple[str, int]:
    """Given `s[open_idx]=='{'`, return (inner-text, index-after-close)."""
    depth = 0
    for i in range(open_idx, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return s[open_idx + 1:i], i + 1
    return s[open_idx + 1:], len(s)               # unbalanced → to EOF


def _clean_frontmatter(s: str) -> str:
    """Reduce a `\\title`/`\\author` argument to plain text: drop `\\thanks{…}`,
    `\\\\` line breaks, size commands, UNWRAP case/font wrappers
    (`\\NoCaseChange{X}`→`X`), collapse whitespace, and BALANCE braces (an
    unbalanced arg would break the emitted `\\title{…}`/`\\author{…}`)."""
    s = _FRONT_STRIP.sub("", s)
    s = _FRONT_SIZE.sub("", s)
    # unwrap `\wrap{ … }` repeatedly until none remain (handles nesting)
    for _ in range(6):
        m = _FRONT_WRAP.search(s)
        if not m:
            break
        inner, end = _unwrap_group(s, m.end() - 1)
        s = s[:m.start()] + inner + s[end:]
    s = s.replace("\\\\", " ").replace("~", " ")
    s = re.sub(r"\s+", " ", s).strip()
    # balance braces: drop a stray `}`, append `}` for each unmatched `{`
    depth, out = 0, []
    for c in s:
        if c == "{":
            depth += 1
        elif c == "}":
            if depth == 0:
                continue
            depth -= 1
        out.append(c)
    s = ("".join(out) + "}" * depth).strip()
    # unwrap a single fully-enclosing group (leftover of a `{\large …}` scope)
    while len(s) >= 2 and s[0] == "{" and _unwrap_group(s, 0) == (s[1:-1], len(s)):
        s = s[1:-1].strip()
    return s


def expand_inputs(main_path: str, base_dir: str, _depth: int = 0,
                  _seen: set | None = None, max_depth: int = 12,
                  keep_comments: bool = False, _only: "set | None" = None) -> str:
    """Inline \\input/\\include recursively; strip comments. Returns full text.

    `keep_comments=True` is for text that is COMPILED again (latexin): TeX drops a comment together with its line
    end, so a comment-only line vanishes, where stripping leaves an empty line, which is a paragraph break, and
    `\\affiliation{..%\n..}` stops compiling. Kept, the comments are TeX's to read, and `\\include` keeps the page
    break before and after it."""
    _seen = _seen if _seen is not None else set()
    rp = os.path.realpath(main_path)
    if _depth > max_depth or rp in _seen or not os.path.exists(main_path):
        return ""
    _seen.add(rp)
    text = open(main_path, encoding="utf-8", errors="replace").read()
    # TeX stops reading a file at the end of the line that holds `\endinput`. What follows (old notes, a draft)
    # was never compiled by the author; inlined, it stopped our compile where the author's passes.
    m = re.search(r"(?m)^[ \t]*\\endinput\b[^\n]*\n?", text)
    if m:
        text = text[:m.end()].replace("\\endinput", "", 1) if _depth else text[:m.end()]
    if not keep_comments:
        text = strip_comments(text)
    if _depth == 0:
        # THE AUTHOR'S `\includeonly`: TeX reads only the listed `\include` files and sets a page break for each of
        # the others. Inlining them all compiled what the author never compiles -- a chapter left out, with an
        # error in it ("Missing $ inserted" at `\text{a^b}`), stopped a compile the author's build passes.
        m = re.search(r"\\includeonly\s*\{([^}]*)\}", strip_comments(text))
        if m:
            _only = {re.sub(r"\.tex$", "", n.strip()).lstrip("./") for n in m.group(1).split(",") if n.strip()}

    def repl(m: re.Match) -> str:
        if keep_comments and COMMENT.search(m.string[m.string.rfind("\n", 0, m.start()) + 1:m.start()]):
            return m.group(0)                     # inside a comment: not an input
        name = m.group(2).strip()
        if m.group(1) == "include" and _only is not None and re.sub(r"\.tex$", "", name).lstrip("./") not in _only:
            return "\\clearpage " if keep_comments else ""      # left out by `\includeonly`, as TeX leaves it
        for cand in (name, name + ".tex"):
            p = os.path.join(base_dir, cand)
            if os.path.exists(p):
                body = expand_inputs(p, base_dir, _depth + 1, _seen, max_depth, keep_comments, _only)
                if keep_comments and m.group(1) == "include":
                    return "\\clearpage\n" + body + "\n\\clearpage "
                return body
        return ""  # missing include → drop

    return re.sub(r"\\(input|include)\s*\{([^}]+)\}", repl, text)


def main_tex_from_readme(src_dir: str) -> str | None:
    """arXiv's `00README.json` names the toplevel .tex AUTHORITATIVELY
    (`{"sources":[{"usage":"toplevel","filename":"X.tex"}]}`) — the main file can
    have ANY name, so this is the most robust signal. Returns the ABSOLUTE path to
    that file if the README exists and the file is present, else None (→ the caller
    falls back to `find_main_tex`'s `\\documentclass` heuristic)."""
    import glob
    import json
    for readme in glob.glob(os.path.join(str(src_dir), "**", "00README.json"),
                            recursive=True):
        try:
            data = json.loads(open(readme, encoding="utf-8").read())
        except Exception:
            continue
        for s in data.get("sources", []):
            if s.get("usage") == "toplevel" and s.get("filename"):
                cand = os.path.join(os.path.dirname(readme), s["filename"])
                if os.path.exists(cand):
                    return cand
    return None


# Names a submission conventionally gives its wrapper, best first. Only used to
# break a tie on include count, never to outrank content.
_MAIN_NAMES = ("main.tex", "ms.tex", "paper.tex", "manuscript.tex", "article.tex")

_INCLUDE_RE = re.compile(r"\\(?:input|include)\s*\{\s*([^}]+?)\s*\}")


def _includes_present(text: str, paths: dict[str, str]) -> int:
    """How many OTHER files of this archive the file pulls in.

    That is what a main file does. Counting only includes that RESOLVE keeps a
    stray template — which \\inputs names not in the submission — from
    outvoting the real wrapper.
    """
    have = {n for n in paths}
    have |= {n[:-4] for n in paths if n.endswith(".tex")}
    have |= {n.rsplit("/", 1)[-1] for n in list(have)}
    n = 0
    for m in _INCLUDE_RE.finditer(text or ""):
        ref = m.group(1).strip()
        base = ref.rsplit("/", 1)[-1]
        if ref in have or base in have or f"{ref}.tex" in have or f"{base}.tex" in have:
            n += 1
    return n


def find_main_tex(paths: dict[str, str]) -> str | None:
    """Pick the main .tex: the file that PULLS IN the document.

    Length is the wrong proxy and was the bug. arXiv 2408.11646 ships a
    Foundations & Trends monograph whose `main.tex` is a thin wrapper around
    nine chapters, alongside `FnTarticle.tex` — the class DOCUMENTATION
    example, self-contained and therefore longer. Picking the longest built the
    model from the class documentation: a 12 KB "paper" about how to use the
    LaTeX class, with no error anywhere.
    """
    cls = [n for n, t in paths.items() if "\\documentclass" in t]
    if cls:
        def rank(n: str):
            inc = _includes_present(paths[n], paths)
            base = n.rsplit("/", 1)[-1].lower()
            conventional = (len(_MAIN_NAMES) - _MAIN_NAMES.index(base)
                            if base in _MAIN_NAMES else 0)
            return (inc, conventional, len(paths[n]))
        return max(cls, key=rank)
    doc = [n for n, t in paths.items() if "\\begin{document}" in t]
    if doc:
        return max(doc, key=lambda n: len(paths[n]))
    texs = [n for n in paths if n.endswith(".tex")]
    return max(texs, key=lambda n: len(paths[n])) if texs else None


def read_source(path: str) -> tuple[str, str]:
    """Load LaTeX source from a .tex file or an arXiv .tgz/.tar.gz.

    Returns (full_text_with_inputs_inlined, main_filename), or ("", "") when the
    file is not LaTeX source at all.

    A paper with no submitted source makes `https://arxiv.org/e-print/<id>`
    serve the PDF, which lands as `<id>.tgz`. It is neither a tar nor a gzip, so
    it used to reach the plain-text fallback and the raw PDF bytes were parsed
    as LaTeX -- yielding a fabricated "equation" scraped out of a FlateDecode
    stream. Silent nonsense is worse than no source, so a non-source payload is
    rejected here and callers report the truth: no LaTeX available.
    """
    if not _is_probably_text(path):
        return "", ""
    if path.endswith((".tex",)):
        base = os.path.dirname(os.path.abspath(path))
        return expand_inputs(path, base), os.path.basename(path)

    if tarfile.is_tarfile(path):
        from . import config as _cfg
        with tempfile.TemporaryDirectory(dir=str(_cfg.scratch_dir())) as d:
            with tarfile.open(path) as tf:
                tf.extractall(d, filter="data")
            contents: dict[str, str] = {}
            for root, _dirs, files in os.walk(d):
                for f in files:
                    if f.endswith(".tex"):
                        fp = os.path.join(root, f)
                        rel = os.path.relpath(fp, d)
                        contents[rel] = open(fp, encoding="utf-8", errors="replace").read()
            readme_main = main_tex_from_readme(d)   # arXiv 00README wins (any name)
            if readme_main:
                return (expand_inputs(readme_main, os.path.dirname(readme_main)),
                        os.path.relpath(readme_main, d))
            main = find_main_tex(contents)
            if not main:
                return "", ""
            return expand_inputs(os.path.join(d, main), os.path.dirname(os.path.join(d, main))), main

    # A ZIP — notably MathPix's `<name>.tex.zip` (clean LaTeX, minimal preamble,
    # CDN-derived JPGs). Same shape as the tarball branch: extract, find main .tex.
    if zipfile.is_zipfile(path):
        from . import config as _cfg
        with tempfile.TemporaryDirectory(dir=str(_cfg.scratch_dir())) as d:
            with zipfile.ZipFile(path) as zf:
                zf.extractall(d)
            contents = {}
            for root, _dirs, files in os.walk(d):
                for f in files:
                    if f.endswith(".tex"):
                        fp = os.path.join(root, f)
                        contents[os.path.relpath(fp, d)] = open(
                            fp, encoding="utf-8", errors="replace").read()
            readme_main = main_tex_from_readme(d)   # arXiv 00README wins (any name)
            if readme_main:
                return (expand_inputs(readme_main, os.path.dirname(readme_main)),
                        os.path.relpath(readme_main, d))
            main = find_main_tex(contents)
            if not main:
                return "", ""
            return expand_inputs(os.path.join(d, main),
                                 os.path.dirname(os.path.join(d, main))), main
    # A single-file arXiv submission is served as gzip(paper.tex) -- NOT
    # gzip(tar(...)) -- so `is_tarfile` is False and the plain-text fallback
    # below would read the compressed bytes as if they were LaTeX, silently
    # yielding "0 display equations, 0 preamble macros" from a source that has
    # both. The gzip header usually carries the original filename; use it.
    if _is_gzip(path):
        with gzip.open(path, "rb") as fh:
            text = fh.read().decode("utf-8", errors="replace")
        return strip_comments(text), _gzip_member_name(path) or os.path.basename(path)

    # plain text fallback
    return strip_comments(open(path, encoding="utf-8", errors="replace").read()), os.path.basename(path)


#: magic numbers that are definitively NOT LaTeX source, however the file is
#: named. `%PDF` is the one arXiv actually serves for a source-less paper.
_NOT_SOURCE_MAGIC = (b"%PDF", b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM")


def _is_probably_text(path: str) -> bool:
    """Reject binaries before they are parsed as LaTeX.

    Archives are exempt: a real .tgz/.zip is binary at the front and is handled
    by its own branch. This guard is only about payloads that reach the
    plain-text fallback.
    """
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return False
    if not head:
        return False
    if head.startswith(_NOT_SOURCE_MAGIC):
        return False
    if head[:2] in (b"\x1f\x8b", b"PK"):        # gzip / zip: own branches
        return True
    return b"\x00" not in head                  # NULs never appear in .tex


def _is_gzip(path: str) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(2) == b"\x1f\x8b"
    except OSError:
        return False


def _gzip_member_name(path: str) -> str:
    """Original filename from the gzip header (FNAME flag), or ""."""
    try:
        with open(path, "rb") as fh:
            magic, method, flags = fh.read(2), fh.read(1), fh.read(1)
            if magic != b"\x1f\x8b" or not flags:
                return ""
            if not flags[0] & 0x08:                 # FNAME not present
                return ""
            fh.read(6)                              # mtime(4) + xfl(1) + os(1)
            if flags[0] & 0x04:                     # FEXTRA precedes FNAME
                xlen = int.from_bytes(fh.read(2), "little")
                fh.read(xlen)
            name = bytearray()
            while (b := fh.read(1)) not in (b"", b"\x00"):
                name += b
            return name.decode("latin-1", errors="replace")
    except OSError:
        return ""


# ---------------------------------------------------------------------------
# Preamble + macros
# ---------------------------------------------------------------------------

def split_preamble(tex: str) -> tuple[str, str]:
    """Return (preamble, body) split on \\begin{document}…\\end{document}."""
    m = re.search(r"\\begin\{document\}", tex)
    if not m:
        return "", tex
    preamble = tex[:m.start()]
    end = re.search(r"\\end\{document\}", tex)
    body = tex[m.end():end.start()] if end else tex[m.end():]
    return preamble, body


def extract_macros(preamble: str) -> dict[str, dict]:
    """Parse macro definitions into {name: {nargs, default, body}}.

    Handles \\newcommand / \\renewcommand (with optional [n][default]),
    \\def\\name{...}, and \\DeclareMathOperator (→ \\operatorname{...}).

    137 — definitions are applied in SOURCE ORDER, last one wins, which is what
    TeX does. Each form used to be collected in its own pass, and \\def used
    setdefault (FIRST wins), so order was decided by which regex ran rather than
    by the document. That is not academic: build_source_model INLINES \\input
    before parsing, so every included file lands in this one string, and
    preprints202505.0818.v1 defines \\bS twice —

        _definitions.tex       \\def\\bS{\\begin{slide}}      (inlined first)
        jin_thesis_macros.tex  \\def\\bS{\\mathbb{S}}        (inlined second)

    TeX takes \\mathbb{S}, the state space, and the author's PDF is correct. We
    took \\begin{slide} and expanded all 168 uses into a slide-environment
    fragment.

    Ordering by position also fixes the cross-form case, which a
    setdefault→assignment change would have left broken in the other direction:
    a \\def early in the preamble must NOT beat a \\newcommand that comes after
    it."""
    # a definition the author commented out is no definition: `% \def\mathrm{ex}{..}` turned every `\mathrm{d}`
    # of an outside document into `ex{d}`
    preamble = strip_comments(preamble)
    macros: dict[str, dict] = {}
    #: (position, name, entry) for every definition, applied in order below
    _defs: list[tuple[int, str, dict]] = []

    # \newcommand{\name}[n][default]{body}  (also the *-form)
    nc = re.compile(r"\\(?:re)?newcommand\*?\s*\{?\\([A-Za-z]+)\}?(?:\[(\d+)\])?(?:\[([^\]]*)\])?\s*\{")
    for m in nc.finditer(preamble):
        name = m.group(1)
        nargs = int(m.group(2)) if m.group(2) else 0
        default = m.group(3)
        body = _balanced(preamble, m.end() - 1)[1:-1]
        _defs.append((m.start(), name,
                      {"nargs": nargs, "default": default, "body": body}))

    # \DeclareMathOperator{\name}{text}  → zero-arg \operatorname{text}
    for m in re.finditer(r"\\DeclareMathOperator\*?\s*\{?\\([A-Za-z]+)\}?\s*\{", preamble):
        body = _balanced(preamble, m.end() - 1)[1:-1]
        _defs.append((m.start(), m.group(1),
                      {"nargs": 0, "default": None,
                       "body": f"\\operatorname{{{body}}}"}))

    # \def\name{body}  and  \def\name#1#2{body}
    #
    # The parameter-text form used to be missed: the pattern demanded `{`
    # straight after the name, so `\def\ad#1#2{({\rm ad}\,#1)^{#2}}` never
    # matched. \ad then survived into what the pipeline called EXPANDED LaTeX,
    # reached the tiddler's `latex` field, and the speech engine read it aloud
    # as "backslash ad". hep-th/9411188 defines 155 macros this way.
    #
    # Only undelimited parameters (#1#2#3...) are taken. TeX also allows a
    # delimited parameter text (`\def\foo#1,#2{...}`), which cannot be expanded
    # by simple argument grabbing; those stop matching at the delimiter and are
    # left alone rather than mis-parsed.
    for m in re.finditer(r"\\def\s*\\([A-Za-z]+)((?:\s*#\d)*)\s*\{", preamble):
        nargs = max((int(d) for d in re.findall(r"#(\d)", m.group(2))),
                    default=0)
        body = _balanced(preamble, m.end() - 1)[1:-1]
        _defs.append((m.start(), m.group(1),
                      {"nargs": nargs, "default": None, "body": body}))

    # \newmathalphabet*\got{euf}{m}{n} -- a math ALPHABET, not a macro. It has
    # no body to inline, so expansion can never remove it; `{\got g}` survived
    # every pass and the speech engine read "backslash got g". It is a
    # group-scoped declaration and needs MAPPING, not expansion. Recorded here
    # with body=None so `_apply_once` skips it and the font pass picks it up.
    for m in re.finditer(
            r"\\newmathalphabet\*?\s*\{?\\([A-Za-z]+)\}?\s*\{([A-Za-z]+)\}", preamble):
        _defs.append((m.start(), m.group(1),
                      {"nargs": 0, "default": None, "body": None,
                       "alphabet": _ALPHABET_FOR_FONT.get(
                           m.group(2).lower(), "\\mathrm")}))

    # source order, last wins — TeX semantics
    for _pos, _name, _entry in sorted(_defs, key=lambda t: t[0]):
        macros[_name] = _entry
    return macros


def _resolve_style_file(name: str, base_dir: str) -> Optional[str]:
    """Find a local package/input source file by name, searching common dirs.

    `\\usepackage{mystyle}` → mystyle.sty; `\\input{tex/foo}` → tex/foo.tex.
    Returns the file's text, or None if it's a system package (not local)."""
    name = name.strip()
    cands = []
    for ext in ("", ".sty", ".tex"):
        cands.append(os.path.join(base_dir, name + ext))
        for sub in ("style", "styles", "tex", "include", "preamble"):
            cands.append(os.path.join(base_dir, sub, name + ext))
    for p in cands:
        if os.path.isfile(p):
            try:
                return strip_comments(open(p, encoding="utf-8", errors="replace").read())
            except Exception:
                return None
    return None


def collect_macros(preamble: str, base_dir: str, _depth: int = 0,
                   _seen: Optional[set] = None) -> dict[str, dict]:
    """Macros from the preamble PLUS any local \\usepackage/\\input files it
    pulls in (e.g. a project `mystyle.sty`). System packages (amsmath, …) that
    aren't present as local files are simply skipped. Recurses into nested
    \\usepackage/\\RequirePackage/\\input within those files."""
    preamble = strip_comments(preamble)                 # nor a style file it once loaded
    _seen = _seen if _seen is not None else set()
    macros: dict[str, dict] = {}
    if _depth > 8:
        return macros

    # 1) the local files this text references (parse their macros first, so
    #    preamble redefinitions can override).
    refs = re.findall(
        r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{([^}]+)\}|\\input\{([^}]+)\}",
        preamble)
    for grp in refs:
        for nm in (grp[0] or grp[1] or "").split(","):
            nm = nm.strip()
            key = (base_dir, nm)
            if not nm or key in _seen:
                continue
            _seen.add(key)
            text = _resolve_style_file(nm, base_dir)
            if text:
                macros.update(collect_macros(text, base_dir, _depth + 1, _seen))

    # 2) this text's own definitions (win over included ones).
    macros.update(extract_macros(preamble))
    return macros


def _apply_once(text: str, name: str, mac: dict) -> tuple[str, bool]:
    """Expand all calls of one macro once. Returns (text, changed)."""
    nargs = mac["nargs"]
    body = mac["body"]
    if body is None:            # an alphabet declaration: mapped, not inlined
        return text, False
    pat = re.compile(r"\\" + re.escape(name) + r"(?![A-Za-z])")
    out, changed, i = [], False, 0
    for m in pat.finditer(text):
        if m.start() < i:
            continue
        out.append(text[i:m.start()])
        j = m.end()
        args: list[str] = []
        # optional [default] arg
        opt = mac.get("default")
        if opt is not None:
            mo = re.match(r"\s*\[([^\]]*)\]", text[j:])
            if mo:
                args.append(mo.group(1)); j += mo.end()
            else:
                args.append(opt)
        need = nargs - len(args)
        ok = True
        for _ in range(need):
            mb = re.match(r"\s*\{", text[j:])
            if not mb:
                ok = False
                break
            grp = _balanced(text, j + mb.start())
            args.append(grp[1:-1]); j = (j + mb.start()) + len(grp)
        if not ok:
            out.append(text[m.start():m.end()]); i = m.end(); continue
        expanded = body
        for k, a in enumerate(args, 1):
            expanded = expanded.replace(f"#{k}", a)
        out.append(expanded); i = j; changed = True
    out.append(text[i:])
    return "".join(out), changed


#: Which standard math alphabet a `\newmathalphabet` font family means.
_ALPHABET_FOR_FONT = {
    "euf": "\\mathfrak", "eufm": "\\mathfrak",      # Euler Fraktur
    "eus": "\\mathscr", "eusm": "\\mathscr",        # Euler Script
    "msb": "\\mathbb", "bbm": "\\mathbb", "bbold": "\\mathbb",
    "cmr": "\\mathrm", "cmbx": "\\mathbf", "cmti": "\\mathit",
    "cmss": "\\mathsf", "cmtt": "\\mathtt",
}

#: Plain-TeX / LaTeX 2.09 font switches. These are DECLARATIONS scoped to the
#: enclosing group -- `{\bf x}`, not `\bf{x}` -- so they cannot be expanded like
#: a macro and latex2mathml does not know them. Rewriting the group to the
#: modern command keeps the meaning the author wrote.
_FONT_SWITCHES = {
    "rm": "\\mathrm", "bf": "\\mathbf", "it": "\\mathit",
    "sf": "\\mathsf", "tt": "\\mathtt", "cal": "\\mathcal",
    "sl": "\\mathit", "sc": "\\mathrm", "mit": "\\mathit",
    "frak": "\\mathfrak", "goth": "\\mathfrak",
}

#: Switches that carry no content at all: they change weight, not meaning.
_DROPPED_SWITCHES = ("boldmath", "unboldmath", "displaystyle", "textstyle",
                     "scriptstyle", "scriptscriptstyle")

#: Box commands whose argument is prose, not math.
_BOX_TO_TEXT = ("mbox", "hbox", "fbox")


def normalize_font_switches(text: str, macros: Optional[dict] = None) -> str:
    """Rewrite group-scoped font declarations into their modern commands.

    Expansion cannot touch these: `{\\bf x}` is a declaration scoped to the
    brace group, and `\\got` from `\\newmathalphabet` has no body to inline at
    all. They therefore survived every expansion pass and reached the speech
    engine verbatim, which read them aloud -- "backslash got g times A". On
    hep-th/9411188 that was 23 of 34 equations.

    `{\\bf x}` becomes `\\mathbf{x}`, `\\mbox{y}` becomes `\\text{y}`, and
    `\\boldmath` is dropped because it changes weight, not content.
    """
    table = dict(_FONT_SWITCHES)
    for name, mac in (macros or {}).items():
        if mac.get("alphabet"):
            table[name] = mac["alphabet"]

    for box in _BOX_TO_TEXT:
        text = re.sub(r"\\" + box + r"\s*(?=\{)", "\\\\text", text)
    for sw in _DROPPED_SWITCHES:
        text = re.sub(r"\\" + sw + r"(?![A-Za-z])\s*", "", text)

    # `{\bf body}` -> `\mathbf{body}`, innermost first so nesting resolves.
    pat = re.compile(r"\{\s*\\(" + "|".join(sorted(table, key=len, reverse=True))
                     + r")(?![A-Za-z])\s*")
    for _ in range(8):
        m = pat.search(text)
        if not m:
            break
        group = _balanced(text, m.start())          # includes the outer braces
        if not group.endswith("}"):
            break
        body = group[m.end() - m.start():-1]
        text = text[:m.start()] + table[m.group(1)] + "{" + body + "}" + \
            text[m.start() + len(group):]
    return text


_MACRO_REF = re.compile(r"\\([A-Za-z@]+)")

#: The recursive names of a macro table, by the table's identity: the table is
#: built once per document and handed to every fragment.
_RECURSIVE: dict[int, tuple[dict, frozenset]] = {}


def _recursive_macros(macros: dict[str, dict]) -> frozenset:
    r"""The macros that can reach themselves through their bodies.

    A fixpoint cannot inline one. arxiv.alg-geom_9601011 defines plain TeX's
    `\Bbb` and `\frak` as `\ifmmode\let\next\Bbb@\else\def\next{
    \errmessage{Use \string\Bbb ...}}\fi\next`: the body names `\Bbb` and
    `\next`, whose body names `\Bbb` again. Each round multiplied the text
    about five times, so one `\frak g` was 60 MB after the eight rounds, and
    the paper's model reached 9.3 GB; every command that loaded it took 10-16
    GB (the owner's nightly audit, 2026-12-17). A recursive macro stays as the
    author wrote it.
    """
    hit = _RECURSIVE.get(id(macros))
    if hit is not None and hit[0] is macros:
        return hit[1]
    refs = {n: {r for r in _MACRO_REF.findall(m.get("body") or "") if r in macros}
            for n, m in macros.items()}
    rec = set()
    for start in refs:
        seen, todo = set(), list(refs[start])
        while todo:
            n = todo.pop()
            if n == start:
                rec.add(start)
                break
            if n in seen:
                continue
            seen.add(n)
            todo.extend(refs.get(n, ()))
    out = frozenset(rec)
    _RECURSIVE[id(macros)] = (macros, out)
    return out


def expand_macros(fragment: str, macros: dict[str, dict], max_iter: int = 8, fonts: bool = True) -> str:
    """Inline preamble macros into a fragment by bounded fixpoint, then map the
    font/alphabet declarations expansion cannot reach.

    A recursive macro is not inlined (`_recursive_macros`). And whatever a
    table holds, a round that would take the text past 64 times its input
    (plus 4 KB) is not kept: notation expands by a few times, a runaway by
    orders of magnitude."""
    text = fragment
    skip = _recursive_macros(macros)
    cap = 64 * len(fragment) + 4096
    for _ in range(max_iter):
        changed = False
        before = text
        for name, mac in macros.items():
            if name in skip:
                continue
            text, ch = _apply_once(text, name, mac)
            changed = changed or ch
        if len(text) > cap:
            text = before
            break
        if not changed:
            break
    # `fonts=False` for TEXT (a table's cells): `normalize_font_switches` writes the maths alphabets, and a
    # text-mode `{\tt Exponential}` made `\mathtt` is an xelatex error (T-0214)
    return normalize_font_switches(text, macros) if fonts else text


# Packages that fight `standalone`'s content-cropping (fixed page geometry, page
# furniture) or are document-class STYLES that set up a full page — a cropped
# diagram snippet doesn't need them and they cause "Dimension too large" at
# shipout. Anything matching is dropped from the standalone preamble.
_STANDALONE_DROP_PKGS = (
    "geometry", "hyperref", "fancyhdr", "lastpage", "titlesec", "titling",
    "siamproceedings", "siamart", "siamonline", "IEEEtran", "acmart", "revtex4",
)

# Conference/journal PAGE-STYLE packages (named per venue+year, e.g.
# neurips_2022, icml2023, iclr2024_conference) set full-page geometry that
# breaks `standalone` cropping with "Dimension too large". Drop them — but NOT
# style packages that define macros/colors/pgfplots cycle-lists a snippet needs
# (e.g. a local `palettes.sty`), which is why this matches only known venue
# names, never an arbitrary local style.
_CONFERENCE_STYLE_RE = re.compile(
    r"^(?:neurips|nips|icml|iclr|colm|tmlr|jmlr|cvpr|iccv|eccv|wacv|bmvc|aaai|"
    r"ijcai|aamas|acl|emnlp|naacl|eacl|coling|tacl|colt|aistats|uai|kdd|sigir|"
    r"www|chi|interspeech|icassp|siggraph|neurips_data)"
    r"[-_]?\d{0,4}(?:_conference|_data|_submission)?$"
    r"|^[a-z][a-z0-9]*[-_](?:conference|proceedings|submission)$", re.I)


def _drop_from_standalone(name: str) -> bool:
    return name in _STANDALONE_DROP_PKGS or bool(_CONFERENCE_STYLE_RE.match(name))

# `\newcolumntype` belongs here too: a `tabular` whose column spec uses a
# custom type (`P{3cm}`) fails with "Illegal pream-token (P)" if the
# definition is not carried into the standalone preamble. That single
# omission accounted for 13 of 14 table-SVG failures on one paper.
#: 287 — `\newlength` belongs here: 2512.15098v4 defines `\ImageMaxHeight`
#: that way and every one of its 21 regions used it inside an `\adjustbox`,
#: failing "Undefined control sequence" under any preamble because the
#: collector took `\newcommand`/`\def`/`\DeclareMathOperator`/`\newcolumntype`
#: and nothing else. `\newsavebox` for the same reason.
_DEF_START = re.compile(
    r"\\(?:re|provide)?newcommand\*?|\\DeclareMathOperator\*?"
    r"|\\newcolumntype|\\newlength|\\newsavebox")


def expand_math(fragment: str, macros: dict, max_iter: int = 8) -> str:
    r"""`expand_macros`, then `latex_only.resolve` — the form a MATH RENDERER
    gets, and the only call a new maths site should make.

    The two steps are separate because both are right. `expand_macros`
    substitutes the macro body verbatim, which is what a macro IS; and a body
    like `\ensuremath{\mathbb{D}}` is correct LaTeX that no browser renderer
    has a definition for. Measured over the drill library: 7,438 of 23,608
    expanded display equations were refused by KaTeX 0.16.9, and 1,065 of those
    refusals were six commands that mean nothing inside a formula.

    NOT for a Diagram's or Table's `latex_code`. That body goes to a real
    `xelatex` run (`pdfdrill svg`), where `\vspace` means what it says, so the
    two graphics sites call `expand_macros` directly and
    `tests/test_a_formula_carries_no_latex_only_command.py` holds them to it.
    """
    from . import latex_only
    # an author's link round a symbol (`\\hyperref[eq]{\\mathsf A_8}`, through a macro) is no maths: every reader
    # of an expanded formula drops it here (`strip_links`)
    return strip_links(latex_only.resolve(expand_macros(fragment, macros, max_iter)))


def expand_prose(text: str, macros: dict, max_iter: int = 8) -> str:
    r"""Prose with the author's macros expanded on BOTH sides of its maths.

    `expand_math` is the maths call and it was the only one any prose site made,
    through the inline-span walk in `build_source_model`'s paragraph branch. Two
    consequences, both measured on arxiv.math_9807032 (2026-10-30):

    * A Theorem's, Proof's or Abstract's statement called it nowhere, so
      `\RAgroups` reached every projection 66 times, `\NeumannN` 18, `\Det` 15.
    * `expand_macros` was never applied to prose on ANY route — its only
      callers were this function's maths half and a Diagram's `code` — so a
      TEXT-mode macro was expanded nowhere. `\forget{…}` is the case, 7 times
      on that paper, and the author had written `\newcommand{\forget}[1]{}`:
      expanding it is not a guess about their intent, it IS their instruction.

    The split is the point. A maths span goes through `expand_math`, which also
    resolves the commands no renderer knows (`latex_only.resolve`); the text
    between spans goes through `expand_macros` alone, because `\ensuremath` and
    friends mean something different outside maths. The delimiter the author
    used is preserved — `$x$` stays `$x$`, `\(x\)` stays `\(x\)` — since the
    projector decides the output dialect and a statement is prose, not a
    formula.
    """
    if not text:
        return text
    out: list[str] = []
    last = 0
    for m in _INLINE_MATH.finditer(text):
        paren = m.group("p")
        inner = paren if paren is not None else m.group("d")
        if inner is None:
            continue
        out.append(expand_macros(text[last:m.start()], macros, max_iter))
        body = expand_math(inner, macros, max_iter)
        out.append(f"\\({body}\\)" if paren is not None else f"${body}$")
        last = m.end()
    out.append(expand_macros(text[last:], macros, max_iter))
    return "".join(out)


#: Names a collected "definition" can only have by ACCIDENT. T-0156.
#:
#: `\csname` is the one the corpus shows, and it is how a 69-page document
#: came out as no PDF at all. An author who builds commands by name writes
#:
#:     \newcommand\@newmathsfone[1]{
#:       \expandafter\newcommand\csname #1\endcsname{\mathsf{#1}}
#:     }
#:
#: and a collector scanning for `\newcommand` finds the INNER one, whose
#: "name" is the primitive `\csname`. Emitted through `_robustify_macro_defs`
#: that becomes `\providecommand{\csname}{}\renewcommand\csname ` -- TeX's own
#: `\csname`, redefined to nothing -- and everything after it fails with
#: "Missing control sequence inserted", "Extra \endcsname" and finally
#: "Missing \begin{document}", naming neither the macro nor the line.
#:
#: NESTING ALONE CANNOT CATCH IT, which is why this list exists beside the
#: span test rather than instead of it. Measured over 2,725 library source
#: preambles, comment-stripped as both callers strip them: span membership
#: catches 8 of the 13 documents that produce a `\csname` definition, because
#: the outer construct is sometimes a `\newenvironment` or a `\tikzset{}`
#: body, which are not `\newcommand` spans. A NAME TEST is complete where a
#: structural test is partial, and nothing is lost by it: no author defines
#: `\csname`.
#:
#: Kept to control sequences that are TeX's or the kernel's own and that a
#: `\renewcommand` of would break the document outright. A name that merely
#: belongs to a package is NOT here -- an author may legitimately redefine
#: one, and `_robustify_macro_defs` already makes that safe.
_NEVER_A_MACRO = frozenset({
    "csname", "endcsname", "expandafter", "noexpand", "relax", "string",
    "the", "let", "def", "edef", "gdef", "xdef", "par", "begin", "end",
})


def _collect_macro_defs(preamble: str) -> list[str]:
    """Full `\\newcommand`/`\\renewcommand`/`\\providecommand`/`\\DeclareMathOperator`
    and `\\def` definitions, with their (possibly multi-line, brace-balanced)
    bodies intact — unlike a line-anchored regex, which truncated multi-line
    bodies and left a runaway definition (the arXiv 2510.15795 `\\tailxrightarrow`
    failure)."""
    n = len(preamble)
    out: list[str] = []
    spans: list[tuple[int, int]] = []      # captured definitions, to skip nesting

    def skip_ws(i: int) -> int:
        while i < n and preamble[i] in " \t\r\n":
            i += 1
        return i

    def _depth_at(pos: int) -> int:
        """Brace depth at `pos`, ignoring escaped braces."""
        d = 0
        for k in range(pos):
            c = preamble[k]
            if c in "{}" and (k == 0 or preamble[k - 1] != "\\"):
                d += 1 if c == "{" else -1
        return d

    for m in _DEF_START.finditer(preamble):
        # T-0156 — A NESTED `\newcommand` IS PART OF A BODY, NOT A DEFINITION.
        #
        # The `\def` loop below has had both of these guards since 288. This
        # loop never did, and the two shapes are the same shape. Measured on
        # arxiv.2402.03975, whose preamble builds commands by name:
        #
        #     \newcommand\@newmathsfone[1]{
        #       \expandafter\newcommand\csname #1\endcsname{\mathsf{#1}}
        #     }
        #
        # The inner `\newcommand\csname` was collected as a definition of its
        # own and emitted as `\providecommand{\csname}{}\renewcommand\csname `
        # -- TeX's OWN `\csname` primitive, redefined to nothing. Everything
        # after it fails: "Missing control sequence inserted", "Extra
        # \endcsname", "Missing \begin{document}", and no PDF at all.
        #
        # IT IS ALREADY REACHING `standalone_preamble`, which is where this
        # collector's output has always gone: every figure crop of a document
        # whose preamble uses `\expandafter\newcommand\csname …\endcsname`
        # has had `\csname` destroyed, with the error naming neither the macro
        # nor the line. So this is not a class B fix, it is a defect class B
        # walked into.
        #
        # SPAN MEMBERSHIP ONLY, and the brace-depth test the `\def` loop uses
        # is DELIBERATELY NOT HERE. Measured over 2,725 library source
        # preambles, comment-stripped exactly as both callers do:
        #
        #     span + depth   230 documents lose a collected definition
        #     span only       ...of which only the genuinely nested ones
        #
        # `_depth_at` counts braces linearly from position 0, so ONE body it
        # cannot balance by that count -- a `\def` whose body holds an
        # unmatched `{`, a `\verb`, a listings block -- puts every later
        # definition at depth > 0. It refused `\newcommand{\R}{{\rm I\!R}}`
        # standing in a plain run of top-level definitions, which is a
        # definition this function exists to collect.
        #
        # Span membership is exact: the spans are the extents `_balanced`
        # actually measured, and they are recorded in source order, so an
        # outer definition is always already in the list when its nested one
        # is reached.
        #
        # THE KNOWN GAP, stated rather than hidden: a `\newcommand` inside a
        # `\tikzset{}` or `\pgfextra{}` body is NOT in `spans`, because
        # `standalone_preamble` collects those blocks separately. That is the
        # case 288's depth test was added for, on the `\def` side. No document
        # in the corpus exercises it for `\newcommand`, and a naive depth
        # count costs more than it buys here.
        if any(a <= m.start() < b for a, b in spans):
            continue
        i = skip_ws(m.end())
        # macro name: `{\foo}` or `\foo`
        if i < n and preamble[i] == "{":
            i += len(_balanced(preamble, i))
        elif i < n and preamble[i] == "\\":
            i += 1
            while i < n and (preamble[i].isalpha() or preamble[i] == "@"):
                i += 1
        # optional [..] arg-count / default groups
        while True:
            i = skip_ws(i)
            if i < n and preamble[i] == "[":
                depth = 0
                while i < n:
                    if preamble[i] == "[":
                        depth += 1
                    elif preamble[i] == "]":
                        depth -= 1
                        if depth == 0:
                            i += 1
                            break
                    i += 1
            else:
                break
        # the body {..}
        i = skip_ws(i)
        if i < n and preamble[i] == "{":
            i += len(_balanced(preamble, i))
        # The span is recorded even for a definition that is refused below, so
        # anything nested INSIDE it is still seen as nested.
        spans.append((m.start(), i))
        if _def_name(preamble[m.start():i]) in _NEVER_A_MACRO:
            continue                      # see `_NEVER_A_MACRO`
        out.append(preamble[m.start():i])

    for m in re.finditer(r"\\def\\[A-Za-z@]+", preamble):
        # 288 — nesting is BRACE DEPTH, not "inside a span I already captured".
        # 2602.23211 defines \hgnodea inside a \pgfextra{} block inside a
        # \tikzset{}, and \tikzset blocks are collected separately, so the
        # span test did not cover it. Lifted out, `\def\hgnodea{#1}` is
        # "! Illegal parameter number" and it failed all 25 of that document's
        # regions.
        if _depth_at(m.start()) > 0:
            continue
        # A `\def` INSIDE another definition's body is part of that body, not a
        # definition of its own. Emitting it separately lifts it out of the
        # context that binds its parameters:
        #     \def\lst@OpLiteratekey#1\@nil@{... \def\lst@opliterate{#1}}
        # also yielded `\def\lst@opliterate{#1}`, and `#1` with no parameter
        # text is "! Illegal parameter number" — which failed all 9 graphics of
        # a thesis whose preamble patches the listings package.
        if any(a <= m.start() < b for a, b in spans):
            continue
        i = m.end()
        while i < n and preamble[i] != "{":      # skip delimiter/param text (#1…)
            i += 1
        if i < n and preamble[i] == "{":
            end = i + len(_balanced(preamble, i))
            out.append(preamble[m.start():end])
            spans.append((m.start(), end))
    return out


_NC_NAME = re.compile(r"^(\s*)\\(?:re)?newcommand\*?\s*\{?\\([A-Za-z@]+)\}?")


def _robustify_macro_defs(defs: list[str]) -> list[str]:
    """Make every collected \\newcommand/\\renewcommand definition compile in a
    STANDALONE snippet regardless of what the dropped packages defined.

    A thesis that `\\renewcommand{\\C}{...}` a macro defined only by a package
    we drop fails with "Command \\C undefined"; a `\\newcommand{\\x}{...}` of a
    name a KEPT package already defines fails the other way. Both are cured by:
    pre-declare the name with `\\providecommand{\\name}{}` (no-op if it exists),
    then emit the body as `\\renewcommand` (always succeeds once it exists).
    `\\def`/`\\DeclareMathOperator`/`\\providecommand` defs pass through."""
    out: list[str] = []
    for d in defs:
        m = _NC_NAME.match(d)
        if not m:
            out.append(d)
            continue
        name = m.group(2)
        body = re.sub(r"^\s*\\(?:re)?newcommand", r"\\renewcommand", d, count=1).lstrip()
        out.append(f"\\providecommand{{\\{name}}}{{}}{body}")
    return out



#: T-0156 — A TIKZ STYLE IS A DEFINITION TOO, AND IT WAS NOT CARRIED.
#:
#: `_DEF_START` collects the `\\newcommand` family and `\\DeclareMathOperator`.
#: A picture's styles are defined by `\\tikzstyle` and `\\tikzset`, which it
#: does not match, so carried tikz content referred to styles that no longer
#: existed. Measured on 2102.08145, whose preamble defines `process`,
#: `process_content` and `arrow`: 11 of the eight e-prints' errors are
#: "Package pgfkeys Error: I do not know the key '/tikz/process'".
#:
#: IT RECURS: over 150 source-built library documents, 11 define tikz styles
#: in their preamble and 8 of those also draw a `tikzpicture` — against 1 in
#: 121 for the macro-generator shape that was refused for being one paper's
#: idiom.
#:
#: TWO SYNTAXES, and only one of them is brace-balanced:
#:
#:     \\tikzstyle{process} = [rectangle, minimum width=2.5cm, …]
#:     \\tikzset{name/.style={…}}
#:
#: NOT ROBUSTIFIED. `_robustify_macro_defs` wraps a macro as
#: `\\providecommand{\\name}{}\\renewcommand…`, which is right for a command
#: and wrong for a style: a style is a key in pgf's table, not a control
#: sequence, and the wrapper would define a macro named after it instead.
#: They are carried verbatim, in source order, so an author who redefines a
#: style keeps the later one as they intended.
_TIKZ_STYLE_START = re.compile(r"\\tikzstyle\s*\{|\\tikzset\s*\{")


def _collect_tikz_styles(preamble: str) -> list:
    r"""Every `\tikzstyle{…}=[…]` and `\tikzset{…}` in the preamble, verbatim."""
    out = []
    for m in _TIKZ_STYLE_START.finditer(preamble):
        i = preamble.index("{", m.start())
        depth, j = 0, i
        while j < len(preamble):
            c = preamble[j]
            if c == "{" and preamble[j - 1] != "\\":
                depth += 1
            elif c == "}" and preamble[j - 1] != "\\":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        else:
            continue
        end = j + 1
        if preamble.startswith("\\tikzstyle", m.start()):
            # `= [ … ]`, bracket-balanced, which the brace walk above cannot see
            k = end
            while k < len(preamble) and preamble[k] in " \t\r\n=":
                k += 1
            if k < len(preamble) and preamble[k] == "[":
                b, k2 = 0, k
                while k2 < len(preamble):
                    if preamble[k2] == "[":
                        b += 1
                    elif preamble[k2] == "]":
                        b -= 1
                        if b == 0:
                            break
                    k2 += 1
                else:
                    continue
                end = k2 + 1
        out.append(preamble[m.start():end].strip())
    return out


def document_addon_preamble(preamble: str) -> str:
    r"""The author's MACRO DEFINITIONS, for appending to a document preamble.

    T-0156 class B. The author's macros were thrown away: `build_from_source`
    stored only the `standalone` crop preamble, and the projector correctly
    refuses that as a document preamble (it typesets in LR mode, so `\section`
    errors "Not allowed in LR mode") and fell back to `_DEFAULT_PREAMBLE`. So
    every `\gameval`, `\disc`, `\payoff`, `\edges`, `\PLS` arrived undefined.

    DEFINITIONS ONLY, AND TWO WIDER VERSIONS WERE MEASURED AND REFUTED FIRST.
    Recorded with their numbers, because each is correct in isolation and the
    next reader will otherwise implement one again. Both were measured over the
    audit's eight e-prints with the projection's own `\title` kept and every
    half compiled from a CLEAN directory.

    A, THE AUTHOR'S WHOLE PREAMBLE REPLACING OURS: 241 -> 384 over the seven
    that still produced a PDF, and the eighth produced none.

      * the tarball is not self-contained -- `arximspdf` is found and dies on
        `File 'texsort.sty' not found` -> `Emergency stop`;
      * the class changes what the body assumed -- under `acmart`,
        `width=\linewidth` divides by zero and 20 crops fail to load, against
        zero under ours;
      * the author's preamble lacks what OUR projection needs -- a clean
        compile collapsed into 82 misplaced `&`, 49 `\omit`, 34 `\span`.

    B, OUR CLASS PLUS THE AUTHOR'S PACKAGES AND MACROS: it takes a PDF away.

        1503.00301         0 PDF  ->    0 PDF
        arxiv.0912.2444  142 PDF  ->  142 PDF
        arxiv.2402.03975 187 PDF  ->   93 NO PDF

      `amsaddr` is installed and was loaded, and nothing in the addon mentions
      `\email`: amsaddr assumes an AMS document class, where `\email` IS a
      class command, and we keep `article`. So a package the author loads needs
      the class we refused -- the same family as A's three, and 93 errors with
      no output loses to 187 with a 69-page document.

    EVERY ONE OF THOSE FOUR MECHANISMS IS A PROPERTY OF A CLASS OR A
    `\usepackage`. A `\newcommand` body has neither. So this is
    `standalone_preamble`'s `defs` alone: no class, no packages, no `\input`,
    no tikz libraries, no font primitives, no alphabet declarations.

    `_robustify_macro_defs` is what makes that safe, and it is the same guard
    the `\email` failure needed: each definition is emitted as
    `\providecommand{\name}{}` followed by `\renewcommand`, so a macro whose
    original definition depended on a package we do not load still defines
    rather than erroring "Command \name undefined".

    A definition whose NAME contains `@` is only legal between
    `\makeatletter` and `\makeatother` -- 2208.01506 defines
    `\appendix@section`, and lifted out bare the brace counting goes wrong and
    LaTeX reports "Missing \begin{document}" a hundred lines later. Wrapped
    here for the same reason `standalone_preamble` wraps it there.
    """
    if not preamble.strip():
        return ""
    clean = strip_comments(preamble)
    defs = _robustify_macro_defs(_collect_macro_defs(clean))
    styles = _collect_tikz_styles(clean)
    if not defs and not styles:
        return ""
    if defs and any("@" in _def_name(d) for d in defs):
        defs = ["\\makeatletter", *defs, "\\makeatother"]
    if styles:
        # A STYLE BRINGS ITS OWN PACKAGE, because the addon is placed BEFORE
        # the preamble's own `\\usepackage{tikz}`. Emitted without this, the
        # styles land above the package that defines `\\tikzstyle` and every
        # one of them is an "Undefined control sequence": measured on
        # 2102.08145, 16 errors -> 1583.
        #
        # This is the SAME ordering mistake as putting `\\usepackage[table]
        # {xcolor}` below the author's `\\definecolor` calls, two commits
        # earlier in this task, and the same remedy: whatever needs a package
        # carries it. A second plain `\\usepackage{tikz}` is a no-op, since
        # the preamble's own load is plain too.
        styles = ["\\usepackage{tikz}", *styles]
    return "\n".join([*defs, *styles]).strip()


def standalone_preamble(preamble: str) -> str:
    """A minimal `standalone` math preamble for the latex→dvi→dvisvgm step: the
    author's math/TikZ packages + their macro definitions — but NOT the document
    class style or page-layout packages, which break standalone cropping.

    Keeps every `\\usepackage` except `_STANDALONE_DROP_PKGS`, plus the FULL macro
    definitions (multi-line bodies preserved via `_collect_macro_defs`). Drops
    everything else in the preamble (theorem setup like `\\newsiamremark`, page
    furniture, title metadata) — none of which a cropped diagram needs."""
    pre = strip_comments(preamble)
    pkgs: list[str] = []
    for m in re.finditer(r"\\usepackage\s*(?:\[[^\]]*\])?\s*\{([^}]*)\}", pre):
        names = [x.strip() for x in m.group(1).split(",")]
        if any(_drop_from_standalone(name) for name in names):
            continue
        pkgs.append(m.group(0))
    # TikZ libraries the diagrams/styles depend on (e.g. decorations.markings,
    # which a \tikzset `decorate` style needs).
    libs = re.findall(r"\\usetikzlibrary\s*\{[^}]*\}", pre)
    # 826 — A PACKAGE IS NOT ALWAYS LOADED BY \usepackage. XY-pic is loaded the
    # plain-TeX way, brace-less and unrecognised by the scan above:
    #
    #     \input xy
    #     \xyoption{all} \xyoption{poly} \xyoption{knot}
    #
    # arXiv 1102.1889 ("Ologs") is 83 display equations of which 64 are
    # `\xymatrix`, and its preamble also defines \sq in terms of \xymatrix —
    # so the macro came across and the package that makes it mean anything did
    # not. Every diagram then failed twice over: `\xymatrix` undefined, and its
    # `&` read as a misplaced alignment tab outside any alignment. 1,029 errors
    # in one evidence report, 503 of them a single `&` message, all from one
    # dropped line. Measured against a two-line A/B: 7 errors without, 0 with.
    #
    # Only a BARE WORD is lifted. `\input mymacros.tex` or `\input ../defs`
    # names a file beside the source, which is not on the path when a cropped
    # diagram compiles elsewhere; lifting one turns a missing package into a
    # missing file and the error moves rather than going away.
    inputs = [f"\\input {n}" for n in
              re.findall(r"\\input\s+([A-Za-z][A-Za-z0-9\-]*)\s*(?:%|$)",
                         pre, re.M)]
    # `\xyoption{all}` is how xy's features are switched on; it is meaningless
    # before `\input xy` and required after it, so the two travel together.
    inputs += re.findall(r"\\xyoption\s*\{[^}]*\}", pre)
    defs = _robustify_macro_defs(_collect_macro_defs(pre))
    # Math-alphabet declarations (single-line, self-contained, no \makeatletter
    # needed) that define math letters a diagram may use, e.g.
    # \DeclareMathAlphabet{\mathbbe}{U}{bbold}{m}{n}. (Deliberately NOT \let or
    # font-family/symbol declarations — those often reference \makeatletter `@`
    # internals or span lines, and break a bare standalone preamble.)
    decls = re.findall(
        r"\\(?:DeclareMathAlphabet|SetMathAlphabet)\b[^\n]*", pre)
    # Low-level \font primitives (e.g. \font\maljapanese=dmjhira at 2ex, used to
    # build the Yoneda symbol \yo) — a \def that references the named font fails
    # without the \font load.
    fonts = re.findall(r"\\font\\[A-Za-z@]+\s*=[^\n]*", pre)
    # Custom colors (\definecolor) the diagrams reference (e.g. layerstructural,
    # stagebox) — without them tikz/xcolor errors "Undefined color ...".
    colors = re.findall(r"\\definecolor\b[^\n]*", pre)
    # \tikzset{...}/\tikzcdset{...} blocks define custom arrow/node styles the
    # diagrams use (e.g. utcofarrow); capture the whole brace-balanced block.
    tikzsets: list[str] = []
    for m in re.finditer(r"\\tikz(?:cd)?set\s*\{", pre):
        open_idx = m.end() - 1
        tikzsets.append(pre[m.start():open_idx] + _balanced(pre, open_idx))
    # \pgfplotsset{...} blocks (compat level + custom plot/cycle styles) a
    # pgfplots `axis` diagram needs.
    pgfsets: list[str] = []
    for m in re.finditer(r"\\pgfplotsset\s*\{", pre):
        open_idx = m.end() - 1
        pgfsets.append(pre[m.start():open_idx] + _balanced(pre, open_idx))
    # `class=report` so book/report counters (\thechapter, …) that a project's
    # styles reference exist under standalone; tikz so bare \begin{tikzpicture}
    # compiles even if the project loads it indirectly. (Mirrors LATW.)
    head = "\\documentclass[border=2pt,class=report]{standalone}\n\\usepackage{tikz}"
    # 288 — a definition whose NAME contains `@` is only legal between
    # \makeatletter and \makeatother. 2208.01506's preamble defines
    # \appendix@section; lifted out bare, `@` is not a letter, so
    # `\appendix@section` parses as `\appendix` followed by the text
    # `@section`, the brace counting goes wrong and LaTeX reports "Missing
    # \begin{document}" a hundred lines later. All 25 of that document's
    # regions failed on it, and the error names neither the macro nor the line
    # that caused it.
    #
    # Wrapping only the definitions, not the packages: a \usepackage inside
    # \makeatletter is legal but changes catcodes for the package's own
    # loading, which is not something to do on spec.
    if defs and any("@" in _def_name(d) for d in defs):
        defs = ["\\makeatletter", *defs, "\\makeatother"]
    # `inputs` sits with the packages and BEFORE the macro definitions: a
    # definition written in terms of \xymatrix is only legal once xy is loaded.
    return "\n".join([head, *pkgs, *inputs, *libs, *fonts, *decls, *colors,
                      *defs, *tikzsets, *pgfsets])


def _def_name(definition: str) -> str:
    """The macro name a collected definition defines, or ""."""
    m = re.search(r"\\(?:re|provide)?newcommand\*?\s*\{?\s*\\([A-Za-z@]+)"
                  r"|\\DeclareMathOperator\*?\s*\{?\s*\\([A-Za-z@]+)"
                  r"|\\def\s*\\([A-Za-z@]+)"
                  r"|\\new(?:length|savebox)\s*\{?\s*\\([A-Za-z@]+)",
                  definition or "")
    if not m:
        return ""
    return next((g for g in m.groups() if g), "")


# ---------------------------------------------------------------------------
# Display-equation extraction
# ---------------------------------------------------------------------------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


#: a preamble name whose whole body opens or closes a display: `\def\beq{\begin{equation}}`, `\newcommand{\ee}{\]}`
_DISPLAY_ALIAS = re.compile(
    r"\\(?:def\s*\\([A-Za-z]+)|(?:(?:re)?newcommand|providecommand)\*?\s*\{?\\([A-Za-z]+)\}?)\s*"
    r"\{\s*(\\(?:begin|end)\{(?:equation|align|gather|multline|eqnarray|displaymath|alignat|flalign)\*?\}"
    r"|\\\[|\\\])\s*\}")


def expand_display_aliases(tex: str) -> str:
    r"""`tex` with each use of a display alias in the body written out on the line where it stands (no line moves).

    An author who sets every display as `\beq .. \eeq` had none of them read, on every route that looks for
    `\begin{equation}`: measured on one outside source, mergesource found 0 of a page's 9 display lines and the
    source model read 78 of its 403 displays. Every reader of an author's displays calls this first."""
    at = tex.find("\\begin{document}")
    if at < 0:
        return tex
    alias = {}
    for m in _DISPLAY_ALIAS.finditer(tex, 0, at):
        alias[m.group(1) or m.group(2)] = m.group(3)
    if not alias:
        return tex
    use = re.compile(r"\\(%s)(?![A-Za-z])" % "|".join(sorted(alias, key=len, reverse=True)))
    return tex[:at] + use.sub(lambda m: alias[m.group(1)], tex[at:])


def extract_display_equations(body: str) -> list[dict]:
    """Return display equations in document order.

    Each: {env, latex (original body), numbered (bool), label}. Covers
    \\begin{equation|align|…}, \\[ … \\], and $$ … $$. Starred envs are
    unnumbered. `\\label{…}` (if any) is captured; `\\nonumber`/`\\notag` flip
    numbered off.
    """
    items: list[dict] = []
    env_alt = "|".join(_DISPLAY_ENVS)
    env_re = re.compile(r"\\begin\{(" + env_alt + r")(\*?)\}(.*?)\\end\{\1\2\}", re.S)
    for m in env_re.finditer(body):
        env, star, inner = m.group(1), m.group(2), m.group(3)
        label = (re.search(r"\\label\{([^}]*)\}", inner) or [None, None])[1]
        numbered = (star != "*") and ("\\nonumber" not in inner) and ("\\notag" not in inner)
        items.append({"env": env, "latex": _clean_eq(inner, env), "numbered": numbered,
                      "label": label, "pos": m.start()})
    # \[ ... \] — but NOT \\[4pt] (a row-spacing break inside align/array),
    # so require the brackets not be preceded by a backslash (negative
    # lookbehind), and reject a body that itself starts like a length unit.
    for m in re.finditer(r"(?<!\\)\\\[(.*?)(?<!\\)\\\]", body, re.S):
        inner = m.group(1)
        if re.match(r"^\s*-?\d*\.?\d+\s*(pt|mm|cm|ex|em|in|bp|pc|sp)\s*\]", inner):
            continue  # e.g. "4pt] ..." — a mis-split row break, not display math
        items.append({"env": "displaymath", "latex": _clean_eq(inner),
                      "numbered": False, "label": None, "pos": m.start()})
    for m in re.finditer(r"(?<!\\)\$\$(.+?)\$\$", body, re.S):
        items.append({"env": "displaymath", "latex": _clean_eq(m.group(1)),
                      "numbered": False, "label": None, "pos": m.start()})
    items.sort(key=lambda it: it["pos"])
    return items   # keep `pos` so build_source_model can interleave prose by position


#: What hides inline maths from the harvest below: display maths, which
#: `extract_display_equations` already reads, and the verbatim-like blocks,
#: which are not mathematics at all (`for $i in x` is a shell variable).
#:
#: Deliberately NOT `_STRUCT_RE`, which is `build_source_model`'s PROSE
#: splitter and also blanks `algorithm`, `algorithmic`, `figure`, `table`,
#: `itemize`, `cases`, `array` … Those are not paragraphs, which is why prose
#: skips them — but the `$...$` inside them is the author's mathematics, and
#: MathPix reads every line of a pseudocode block as a Formula. Measured on
#: 1702.06385, against the 160 Formula objects of its MathPix model:
#:
#:     blanking          key                  Formula objects given a reading
#:     _STRUCT_RE        normalize_latex                  109
#:     this rule         normalize_latex                  123
#:     _STRUCT_RE        scoring.author_match_key         113
#:     this rule         scoring.author_match_key         132
#:
#: The difference is that document's algorithm block and its captions. The two
#: choices are independent and both are needed: the widest key over the prose
#: splitter still reads 19 fewer formulas than the narrow blanking does.
_HIDES_INLINE_MATH = re.compile(
    r"\\\[.*?\\\]"
    r"|(?<!\\)\$\$.*?\$\$"
    r"|\\begin\{(" + "|".join(_DISPLAY_ENVS) + r"|verbatim|Verbatim|lstlisting"
    r"|minted|alltt)\*?\}.*?\\end\{\1\*?\}",
    re.S)


def extract_inline_math(body: str) -> list[dict]:
    r"""Every inline `$ … $` / `\( … \)` in `body`, in document order.

    Each: {latex (the author's own source, unexpanded), delim, pos}. The
    counterpart of `extract_display_equations` for the mathematics that lives
    INSIDE a sentence — which was the half of the author's maths nothing read.

    `build_source_model` harvests the same formulas with the same regex, but it
    does it paragraph by paragraph while it rewrites each one into a
    transclusion, so there was no function to call from a model that already
    has its objects (T-0080's follow-up: the author's reading on every route).
    Blanking, not stripping: each hidden block becomes the same number of
    spaces, so `pos` stays an offset into the caller's own `body`.
    """
    blanked = _HIDES_INLINE_MATH.sub(lambda m: " " * len(m.group(0)), body)
    items: list[dict] = []
    for m in _INLINE_MATH.finditer(blanked):
        latex = (m.group("p") or m.group("d") or "").strip()
        if not latex:
            continue
        items.append({"latex": latex, "pos": m.start(),
                      "delim": "\\(" if m.group("p") is not None else "$"})
    return items


# Multi-line math envs whose body uses & / \\ and so needs an `aligned`
# wrapper to render standalone in KaTeX.
_ALIGNED_ENVS = {"align", "gather", "multline", "eqnarray", "alignat", "flalign"}


def _clean_eq(inner: str, env: str = "") -> str:
    """Normalize a display-math body for KaTeX rendering.

    Strips non-math LaTeX (\\label, \\index{…}, \\nonumber), maps old-style
    font switches (\\rm→\\mathrm etc.), and — for align/gather/… bodies, which
    carry bare `&`/`\\` — wraps them in `\\begin{aligned}…\\end{aligned}` so
    KaTeX can render them (bare `&` is otherwise a KaTeX error).
    """
    s = re.sub(r"\\label\{[^}]*\}", "", inner)
    s = re.sub(r"\\index\{(?:[^{}]|\{[^{}]*\})*\}", "", s)  # \index{...}, 1 nest deep
    s = re.sub(r"\\(?:nonumber|notag)\b", "", s)
    s = _norm(s)
    # Strip a dangling trailing line-continuation `\` (e.g. a source line that
    # ended "= 0,\ \ \ \" right before \]) — a lone trailing backslash is a
    # KaTeX error. Remove a run of trailing escaped-spaces / lone backslash,
    # but NOT a real `\\` row break (which align/cases need).
    s = re.sub(r"(?:\\\s|\s)*\\$", "", s).rstrip()
    # Naked super/subscript: a `^`/`_` with no base (LaTeX tolerates the
    # left-transpose idiom "\, ^tD"; KaTeX errors "Expected group after ^").
    # Insert an empty base `{}` when the script follows a spacing macro
    # (\,\;\:\! or \quad/\qquad), an opener, or the start — i.e. there is no
    # real base to its left.
    s = re.sub(r"(^|[({\[]\s*|\\[,;:!]\s*|\\q?quad\s*)([_^])", r"\1{}\2", s)
    # align/gather/… bodies carry bare & and \\ — wrap so KaTeX renders them
    # (KaTeX errors on a bare & outside an environment).
    if env in _ALIGNED_ENVS and ("&" in s or "\\\\" in s):
        s = "\\begin{aligned} " + s + " \\end{aligned}"
    return s


_SECTION_RE = re.compile(
    r"\\(part|chapter|subsubsection|subsection|section)\*?\{")

# `\appendix` (or the appendix-package `\begin{appendices}`) switches every
# following \section into the appendix (lettered A, B, … in real LaTeX output).
_APPENDIX_RE = re.compile(r"\\appendix\b|\\begin\{appendices\}")


def find_appendix_pos(body: str) -> int:
    """Source position where the appendix begins, or -1 if there is none."""
    m = _APPENDIX_RE.search(body)
    return m.start() if m else -1

# Environments that need a real LaTeX→SVG render (KaTeX can't do them).
# NOTE: `array` is intentionally excluded — it is a math-mode matrix/cases
# construct (rendered by KaTeX inside its display equation), not a standalone
# table, and cannot compile on its own.
_GRAPHIC_ENVS = ("tikzpicture", "tabular", "tabularx", "longtable", "tikzcd")


def _env_blocks(body: str, env: str) -> list[dict]:
    """All \\begin{env}…\\end{env} blocks (brace-balanced on the env name),
    returning {env, code (full \\begin..\\end), pos}. Handles options after
    \\begin{env}[...] and nested same-name envs are rare here so a non-greedy
    match per outermost block is sufficient for tabular/tikzpicture."""
    out = []
    begin = re.compile(r"\\begin\{" + re.escape(env) + r"\}")
    end_tok = "\\end{" + env + "}"
    for m in begin.finditer(body):
        depth = 1
        i = m.end()
        bre = re.compile(r"\\(begin|end)\{" + re.escape(env) + r"\}")
        for bm in bre.finditer(body, m.end()):
            depth += 1 if bm.group(1) == "begin" else -1
            if depth == 0:
                i = bm.end()
                break
        out.append({"env": env, "code": body[m.start():i], "pos": m.start()})
    return out


#: 352 — `\tikz` used INLINE, which `_GRAPHIC_ENVS` structurally cannot see:
#: that list drives a `\begin`/`\end` scan, so an inline picture is not
#: failing to parse, it is never looked for, and nothing reports a missing
#: diagram. Two spellings exist and LATW's TikzScanner carries only the first:
#:
#:     \tikz[opts]{ ... }      braced
#:     \tikz ... ;             semicolon-terminated
#:
#: LATW's pattern is /\\tikz\s*{([^}]+)}/ — no optional argument, and
#: `[^}]+` stops at the first `}`, so `\tikz{\node {a};}` truncates. Ported
#: as a brace MATCH with the optional argument allowed, because porting the
#: regex would import its two limits along with its coverage.
_INLINE_TIKZ = re.compile(r"\\tikz(?![A-Za-z])")


def _commented(body: str, pos: int) -> bool:
    r"""Is `pos` after an unescaped `%` on its own line?

    Found by the 348 fixture, whose explanatory comments describe the two
    inline spellings and were then detected AS two inline pictures. Comments
    are stripped nowhere here because `pos` is what callers use to locate the
    code in the original body; skipping the match keeps both.
    """
    start = body.rfind("\n", 0, pos) + 1
    i = start
    while i < pos:
        if body[i] == "\\":
            i += 2
            continue
        if body[i] == "%":
            return True
        i += 1
    return False


def _inline_tikz_blocks(body: str) -> list[dict]:
    r"""Every inline `\tikz`, brace-matched or semicolon-terminated."""
    out: list[dict] = []
    for m in _INLINE_TIKZ.finditer(body):
        if _commented(body, m.start()):
            continue
        i = m.end()
        while i < len(body) and body[i] in " \t\r\n":
            i += 1
        if i < len(body) and body[i] == "[":          # optional [options]
            depth, j = 0, i
            while j < len(body):
                if body[j] == "[":
                    depth += 1
                elif body[j] == "]":
                    depth -= 1
                    if not depth:
                        j += 1
                        break
                j += 1
            i = j
            while i < len(body) and body[i] in " \t\r\n":
                i += 1
        if i >= len(body):
            continue
        if body[i] == "{":
            inner = _balanced(body, i)                # brace MATCH, not [^}]+
            if inner is None:
                continue
            end = i + len(inner)
        else:
            # semicolon-terminated: to the first `;` at brace depth 0
            depth, j = 0, i
            while j < len(body):
                c = body[j]
                if c == "\\":
                    j += 2
                    continue
                if c == "{":
                    depth += 1
                elif c == "}":
                    depth -= 1
                elif c == ";" and depth <= 0:
                    break
                j += 1
            if j >= len(body):
                continue
            end = j + 1
        out.append({"env": "tikz", "code": body[m.start():end],
                    "pos": m.start()})
    return out


#: 355 — margin material, which the source path had no notion of. pdfdrill
#: HAS a `Sidenote` object type, but `docmodel/modules/sidenote.py` builds it
#: from PAGE GEOMETRY — "a line of type='column'" — so it exists only where
#: MathPix ran. A document with source and no MathPix run had no margin notes
#: at all, and a figure the author put in the margin was indistinguishable
#: from one in the body: 29 of the thesis's 140 graphics sit inside a
#: \marginnote and every one of them read as a body figure (353).
_MARGIN_CMDS = ("marginnote", "sidenote", "marginpar")
_MARGIN = re.compile(r"\\(" + "|".join(_MARGIN_CMDS) + r")\s*(?:\[([^\]]*)\])?\s*\{")


#: 357 — an `\includegraphics` that is not inside a tikzpicture, tabular or
#: other graphic block. `extract_graphics` returns BLOCKS, so an inclusion
#: standing on its own is not degraded, it is absent: no object, no SVG, no
#: tiddler, no report row, and nothing saying so. 4,529 of the corpus's 5,105
#: inclusions are in that state, across 380 of 459 documents (356).
def _strip_comments_mapped(body: str) -> "tuple[str, list]":
    r"""(stripped, index_map) where index_map[i] is i's position in `body`.

    `texgraphics.calls` strips comments and reports positions in the STRIPPED
    text; `extract_graphics` reports them in the RAW body. Comparing the two
    directly is comparing different coordinate systems, and it silently
    misclassifies an inclusion whenever a comment precedes it — it read 4,610
    orphans where the true count is 4,529, and it would have placed every
    Picture at the wrong point in the document flow.
    """
    out, idx, i, n = [], [], 0, len(body)
    while i < n:
        c = body[i]
        if c == "\\" and i + 1 < n:
            out.append(c); idx.append(i)
            out.append(body[i + 1]); idx.append(i + 1)
            i += 2
            continue
        if c == "%":
            j = body.find("\n", i)
            i = n if j < 0 else j
            continue
        out.append(c); idx.append(i)
        i += 1
    return "".join(out), idx


def orphan_graphics(body: str) -> list[dict]:
    r"""Every `\includegraphics` that no graphic block already covers.

    Both sides are computed on the SAME comment-stripped text, and the
    positions are mapped back so callers get offsets into `body`.
    """
    from . import texgraphics as _tg
    stripped, idx = _strip_comments_mapped(body)
    spans = [(g["pos"], g["pos"] + len(g["code"]))
             for g in extract_graphics(stripped)]
    out = []
    for c in _tg.calls(stripped):
        if any(a <= c["pos"] < z for a, z in spans):
            continue                      # the block is already the object
        c = dict(c)
        c["pos"] = idx[c["pos"]] if c["pos"] < len(idx) else c["pos"]
        out.append(c)
    return out


def extract_margin_notes(body: str) -> list[dict]:
    r"""Every `\marginnote[offset]{...}` / `\sidenote` / `\marginpar`.

    Brace MATCHED, not regex-captured: a margin note routinely contains
    `{...}` — a whole tikzpicture in the thesis's case — and `[^}]*` would
    truncate at the first inner brace and take the rest of the document as
    body text.

    The optional argument is kept. `\marginnote[-6cm]{...}` places the note
    6cm up; dropping it would record that something is in the margin while
    losing where in the margin, which is most of what the offset is for.
    """
    out: list[dict] = []
    for m in _MARGIN.finditer(body):
        if _commented(body, m.start()):
            continue
        inner = _balanced(body, m.end() - 1)
        # `_balanced` returns the REST OF THE STRING when the braces never
        # close — it does not signal failure, and other callers rely on that,
        # so the check belongs here. Without it an unclosed \marginnote makes
        # one object holding everything after it.
        if not inner or not inner.endswith("}"):
            continue
        end = m.end() - 1 + len(inner)
        out.append({"cmd": m.group(1), "offset": (m.group(2) or "").strip(),
                    "content": inner[1:-1], "pos": m.start(), "end": end,
                    "code": body[m.start():end]})
    return out


def margin_spans(body: str) -> list[tuple]:
    """(start, end) of every margin note, for asking whether a thing is in one."""
    return [(n["pos"], n["end"]) for n in extract_margin_notes(body)]


def in_margin(spans: list, pos: int) -> bool:
    return any(a <= pos < z for a, z in spans)


def extract_graphics(body: str) -> list[dict]:
    """TikZ pictures and tables in document order: {env, code, pos, caption}.

    `code` is the verbatim environment, ready to drop into a standalone
    preamble for latex→dvisvgm. A nearby \\caption{...} is captured if the
    block sits inside a figure/table float (best-effort)."""
    out: list[dict] = []
    for env in _GRAPHIC_ENVS:
        out.extend(_env_blocks(body, env))
    # inline \tikz, which the environment list cannot reach (352)
    taken = [(b["pos"], b["pos"] + len(b["code"])) for b in out]
    for b in _inline_tikz_blocks(body):
        # an inline \tikz INSIDE a tikzpicture is part of that picture, not a
        # second diagram; without this the same ink is reported twice.
        if any(a <= b["pos"] < z for a, z in taken):
            continue
        out.append(b)
    # attach a caption from the enclosing float, if any
    for it in out:
        window = body[it["pos"]: it["pos"] + len(it["code"]) + 400]
        cap = re.search(r"\\caption\{", window)
        it["caption"] = _balanced(window, cap.start() + len("\\caption"))[1:-1] if cap else ""
        it["kind"] = "Diagram" if it["env"].startswith("tikz") else "Table"
    out.sort(key=lambda t: t["pos"])
    return out


_ABSTRACT_ENV = re.compile(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", re.S)
_ABSTRACT_CMD = re.compile(r"\\abstract\s*\{", re.S)


def extract_abstract(body: str) -> "dict | None":
    """The `\\begin{abstract}…\\end{abstract}` (or `\\abstract{…}`) body + its
    source position, or None. First-class so it becomes an Abstract object (→ a
    `## Abstract` heading in markdown and a bibkey Abstract tiddler)."""
    m = _ABSTRACT_ENV.search(body)
    if m:
        return {"text": m.group(1).strip(), "pos": m.start()}
    m = _ABSTRACT_CMD.search(body)
    if m:
        return {"text": _balanced(body, m.end() - 1)[1:-1].strip(), "pos": m.start()}
    return None


def extract_sections(body: str) -> list[dict]:
    """Headings in document order: {level, caption, pos}. Levels 1..4."""
    level = {"part": 1, "chapter": 1, "section": 2, "subsection": 3, "subsubsection": 4}
    appendix_pos = find_appendix_pos(body)
    out = []
    for m in _SECTION_RE.finditer(body):
        kind = m.group(1)
        cap = _balanced(body, m.end() - 1)[1:-1]
        d = {"level": level.get(kind, 2), "caption": _norm(cap),
             "kind": kind, "pos": m.start()}
        if 0 <= appendix_pos <= m.start():
            d["is_appendix"] = True
        out.append(d)
    return out


# --------------------------------------------------------------------------- #
#  Environment census + custom-environment / theorem-like declarations
#  (the LATW EnvironmentWrapperScanner/EnvironmentCleaner analogue, but as a
#  TRACKING layer for higher levels — e.g. a LEAN4 theorem/proof export).
# --------------------------------------------------------------------------- #
_ENV_NAME = r"[A-Za-z@][A-Za-z0-9@*]*"
_BEGIN_ENV_RE = re.compile(r"\\begin\s*\{(" + _ENV_NAME + r")\}")
# \newtheorem{name}{Title}[reset]  OR  \newtheorem{name}[shared]{Title}  (+ *)
#: T-0156 — A DECLARATOR THAT MEANS `\newtheorem` IS ONE.
#:
#: arxiv.0912.2444 declares `remark` on line 26 of its preamble as
#: `\newproclaim{remark}{Remark}`, and the class states what that means:
#: `arximspdf.cls:1408`, `\def\newproclaim{\theoremstyle{proclaim}
#: \old@newtheorem}` — a `\newtheorem` with a style. Matching only
#: `\newtheorem` left `remark` out of `theorem_like`, so `extract_theorems`
#: built no Theorem object for it and its content became PROSE with
#: `\begin{remark}` embedded in a Paragraph: 8 undefined-environment errors,
#: and four blocks that should have been objects.
#:
#: Measured over 2,717 library source documents, counting only a body that
#: OPENS an environment this misses while the declaration text declares it,
#: and excluding standard names a class merely redefines: 23 documents.
#: `\newproclaim` 17 of them, `\newdefinition` 2. `\spnewtheorem` is not
#: here — it added 14 documents before the standard names were excluded and
#: none after, so every one of its payloads was `figure`, `table` or `proof`,
#: which LaTeX already has.
_NEWTHEOREM_RE = re.compile(
    r"\\(?:newtheorem|newproclaim|newdefinition)(?P<star>\*)?"
    r"\s*\{(?P<name>[^}]+)\}"
    r"(?:\s*\[(?P<shared>[^\]]+)\])?"
    r"\s*\{(?P<title>[^}]+)\}"
    r"(?:\s*\[(?P<reset>[^\]]+)\])?")
_NEWENV_RE = re.compile(r"\\(?:re)?newenvironment\s*\*?\s*\{(?P<name>[^}]+)\}")
#: T-0156 — THE PROOF ENVIRONMENTS, not just LaTeX's own name for one.
#:
#: This was `("proof",)`, and `meta["environments"]["proof_blocks"]` therefore
#: reported 0 on arxiv.0912.2444, a document with 14 proof blocks — while its
#: own docstring advertises the field as "how many are actually USED" for "the
#: theorem/proof structure a LEAN4 export needs". A number that reads zero
#: where the truth is 14 is the defect, independently of any compile.
#:
#: `pf` and `pf*` are imsart's: `\newenvironment{pf}` at arximspdf.cls:1436
#: and `\@namedef{pf*}` at :1441 — the starred form through a
#: `\makeatletter` idiom no `\newenvironment` pattern can match, which is
#: why the name is listed here rather than discovered. `pf*` is used in 14 of
#: the 2,717 library source documents.
_PROOF_ENVS = ("proof", "proof*", "pf", "pf*")


def _local_style_text(base_dir: str) -> str:
    """Concatenated text of the local .sty/.cls bundled in the source dir —
    where `\\newtheorem`/`\\newenvironment` often live (publisher styles,
    algorithmicx, …). e-print tarballs bundle exactly the styles they use."""
    import glob as _glob
    out = []
    for ext in ("sty", "cls"):
        for sub in ("", "style", "styles", "tex", "include", "preamble"):
            for p in sorted(_glob.glob(os.path.join(base_dir, sub, f"*.{ext}"))):
                try:
                    out.append(strip_comments(
                        open(p, encoding="utf-8", errors="replace").read()))
                except OSError:
                    pass
    return "\n".join(out)


def scan_environments(decl_text: str, body: str) -> dict:
    """Track LaTeX environments for higher layers:
      - `used`: census of `\\begin{X}` in the body ({name: count});
      - `newtheorem`: theorem-like envs DECLARED (name/title/shared+reset
        counter/starred) — the theorem/proof structure a LEAN4 export needs;
      - `newenvironment`: custom or redefined environment names;
      - `theorem_like`: the declared theorem-env names;
      - `theorem_blocks`/`proof_blocks`: how many are actually USED.
    `decl_text` is where declarations live (preamble + local .sty/.cls);
    `body` is the document body. Pure."""
    from collections import Counter
    used = Counter(m.group(1) for m in _BEGIN_ENV_RE.finditer(body))
    newtheorem = []
    for m in _NEWTHEOREM_RE.finditer(decl_text):
        newtheorem.append({
            "name": m.group("name").strip(),
            "title": _norm(m.group("title")),
            "shared_counter": (m.group("shared") or "").strip(),
            "reset_counter": (m.group("reset") or "").strip(),
            "starred": bool(m.group("star")),
        })
    # de-dup declarations by name (a style + preamble may both declare; keep first)
    seen: set = set()
    newtheorem = [t for t in newtheorem
                  if not (t["name"] in seen or seen.add(t["name"]))]
    # Skip names carrying a `#` — those are `\newenvironment{#1}` templates inside
    # a macro body (e.g. algorithmicx.sty), not real environment names.
    newenvironment = sorted({m.group("name").strip()
                             for m in _NEWENV_RE.finditer(decl_text)
                             if "#" not in m.group("name")})
    theorem_like = [t["name"] for t in newtheorem]
    thm_set = set(theorem_like)
    return {
        "used": dict(used),
        "newtheorem": newtheorem,
        "newenvironment": newenvironment,
        "theorem_like": theorem_like,
        "theorem_blocks": sum(v for k, v in used.items() if k in thm_set),
        "proof_blocks": sum(used.get(p, 0) for p in _PROOF_ENVS),
    }


def _cap_key(cap: str) -> str:
    """Loose caption key for cross-source matching: lowercase alphanumerics of
    the first few words (tolerates MathPix/OCR drift, dropped \\ref{}, etc.)."""
    cap = re.sub(r"\\[A-Za-z]+\*?(\{[^}]*\})?", " ", cap or "")   # drop \cmd / \ref{}
    return re.sub(r"[^a-z0-9]", "", cap.lower())[:16]


def _cap_match(a: str, b: str) -> bool:
    ka, kb = _cap_key(a), _cap_key(b)
    if not ka or not kb:
        return False
    return ka == kb or ka.startswith(kb) or kb.startswith(ka)


def mark_appendix_from_source(doc, src_dir: str) -> int:
    """Overlay the LaTeX-source `\\appendix` onto a model's Section objects.

    A MathPix/OCR model carries Section objects but no `\\appendix` signal; when
    the arXiv e-print source is on hand (the "if LaTeX is available it must be
    used" rule) this flags every model Section at/after the source `\\appendix`
    as `is_appendix`. Sequential caption alignment (both lists are in document
    order) finds the boundary; once crossed it is TAIL-STICKY (every later
    section is appendix), so a large appendix with MathPix caption drift is
    still fully marked. Idempotent; returns the number flagged."""
    main = None
    paths = {}
    try:
        for root, _dirs, files in os.walk(src_dir):
            for fn in files:
                if fn.endswith(".tex"):
                    p = os.path.join(root, fn)
                    try:
                        paths[p] = open(p, encoding="utf-8", errors="replace").read()
                    except OSError:
                        paths[p] = ""
        main = find_main_tex(paths)
    except OSError:
        return 0
    if not main:
        return 0
    full, _ = read_source(main)
    _pre, body = split_preamble(full)
    if find_appendix_pos(body) < 0:
        return 0
    src_secs = extract_sections(body)
    model_secs = sorted((o for o in doc.objects.values() if o.type == "Section"),
                        key=lambda o: o.props.get("flow_index") or 0)
    marked = 0
    j = 0
    in_app = False
    for s in model_secs:
        if in_app:
            s.props["is_appendix"] = True
            marked += 1
            continue
        cap = s.props.get("caption") or ""
        if not cap:
            continue
        k = j
        while k < len(src_secs) and not _cap_match(src_secs[k]["caption"], cap):
            k += 1
        if k < len(src_secs):
            j = k + 1
            if src_secs[k].get("is_appendix"):
                in_app = True
                s.props["is_appendix"] = True
                marked += 1
    return marked


# --------------------------------------------------------------------------- #
#  Algorithm extraction (algorithmicx / algpseudocode / algorithmic)
# --------------------------------------------------------------------------- #
# Structural commands by role (matched case-insensitively, so both the
# CamelCase algorithmicx \If/\EndIf and the uppercase algorithmic \IF/\ENDIF
# are covered). Openers add a level; closers remove one; the mid-keywords
# (\Else/\ElsIf) sit one level out from their block body.
_ALG_OPEN = {"if": "if", "for": "for", "forall": "for all", "while": "while",
             "loop": "loop", "repeat": "repeat", "function": "function",
             "procedure": "procedure"}
_ALG_MID = {"else": "else", "elsif": "else if", "elif": "else if"}
_ALG_CLOSE = {"endif", "endfor", "endforall", "endwhile", "endloop",
              "endfunction", "endprocedure", "until"}
_ALG_STMT = {"state": "", "statex": "", "require": "Require: ",
             "ensure": "Ensure: ", "input": "Input: ", "output": "Output: "}
_ALG_ALL = set(_ALG_OPEN) | set(_ALG_MID) | _ALG_CLOSE | set(_ALG_STMT)
_ALG_CMD = re.compile(r"\\([A-Za-z]+)\*?")
_ALGORITHMIC_RE = re.compile(r"\\begin\{algorithmic\}(?:\[[^\]]*\])?", re.S)
_ALGORITHM_FLOAT_RE = re.compile(r"\\begin\{algorithm\}(\*?)")


def _strip_tex_comments(s: str) -> str:
    return COMMENT.sub(r"\1", s)


# bib-database discovery: the file(s) the LaTeX source actually NAMES, not a
# guessed <stem>.bib. BibTeX: \bibliography{a,b} -> a.bib,b.bib. biblatex:
# \addbibresource{x.bib} / \bibresource{x.bib}.
_BIB_BIBLIOGRAPHY = re.compile(r"\\bibliography\s*\{([^}]*)\}")
_BIB_ADDRESOURCE = re.compile(r"\\(?:addbibresource|bibresource)(?:\[[^\]]*\])?\s*\{([^}]*)\}")


# in-text citations: any \cite-family command (BibTeX \cite/\citep/\citet/…,
# biblatex \parencite/\textcite/\autocite/…), with optional [..] args before {keys}.
_CITE_CMD = re.compile(
    r"\\[a-zA-Z]*cite[a-zA-Z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")


def extract_citation_occurrences(tex: str) -> list[tuple[str, int]]:
    """Every (citekey, source_position) from all \\cite-family commands, in order.
    `\\cite{a,b}` yields two occurrences; a `*` key (\\nocite{*}) is skipped."""
    out: list[tuple[str, int]] = []
    for m in _CITE_CMD.finditer(_strip_tex_comments(tex)):
        for key in m.group(1).split(","):
            key = key.strip()
            if key and key != "*":
                out.append((key, m.start()))
    return out


def extract_citations(tex: str) -> list[str]:
    """Ordered, de-duplicated citekeys the paper cites — used to build THIS
    paper's bibliography (the cited subset) from a possibly-larger shared .bib."""
    seen: dict[str, None] = {}
    for key, _ in extract_citation_occurrences(tex):
        seen.setdefault(key, None)
    return list(seen)


def find_bib_resources(source_dir) -> dict:
    """Discover the bibliography database(s) a LaTeX source NAMES, by reading the
    `.tex` files in `source_dir` for `\\bibliography{}` (BibTeX) and
    `\\addbibresource{}`/`\\bibresource{}` (biblatex), resolving each name to an
    existing `.bib` in the dir. Plus any compiled `.bbl`. Falls back to any
    `.bib` in the dir when no command names one. Returns {"bib": [...], "bbl":
    [...]} of existing paths (deduped, order-stable)."""
    from pathlib import Path
    d = Path(source_dir)
    if not d.is_dir():
        return {"bib": [], "bbl": []}
    blob = ""
    for tex in sorted(d.glob("*.tex")):
        try:
            blob += "\n" + _strip_tex_comments(tex.read_text(errors="replace"))
        except Exception:
            pass
    names: list[str] = []
    for rx in (_BIB_BIBLIOGRAPHY, _BIB_ADDRESOURCE):
        for m in rx.finditer(blob):
            for nm in m.group(1).split(","):
                nm = nm.strip()
                if nm:
                    names.append(nm if nm.lower().endswith(".bib") else nm + ".bib")
    bib = [str(d / nm) for nm in names if (d / nm).exists()]
    if not bib:                                  # no command named one → any .bib
        bib = [str(p) for p in sorted(d.glob("*.bib"))]
    bbl = [str(p) for p in sorted(d.glob("*.bbl"))]
    return {"bib": list(dict.fromkeys(bib)), "bbl": list(dict.fromkeys(bbl))}


def _matching_close(s: str, open_at: int) -> int:
    """Index of the `}` that closes the `{` at `open_at`, or -1."""
    depth = 0
    for j in range(open_at, len(s)):
        if s[j - 1] == "\\" if j else False:
            continue
        if s[j] == "{":
            depth += 1
        elif s[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    return -1


def _unwrap_cmd(s: str, cmd: str, prefix: str) -> str:
    r"""`\cmd{...}` -> `prefix...`, dropping the group's MATCHING close brace.

    T-0156 — `re.sub(r"\\Comment\{", "// ", s)` dropped the OPENING brace and
    left every close, so `\Comment{\textit{x}}` became `// \textit{x}}` with
    one `}` too many. That surplus was then invisible, because the old
    `.strip(" {}")` ate BOTH closes and left `\textit{` open — a runaway
    argument that stops xelatex dead. See `_clean_step_text`.
    """
    pat = re.compile(r"\\" + cmd + r"\s*\{")
    out: list[str] = []
    i = 0
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            return "".join(out)
        close = _matching_close(s, m.end() - 1)
        if close < 0:                      # unbalanced source: leave it alone
            out.append(s[i:])
            return "".join(out)
        out.append(s[i:m.start()])
        out.append(prefix)
        out.append(s[m.end():close])
        i = close + 1


def _strip_wrapping_group(s: str) -> str:
    r"""Drop a group that wraps the WHOLE string, never a brace that closes
    something inside it.

    `.strip(" {}")` is a character-class strip: it removed any run of braces at
    either end whether or not they matched, which is how an unclosed
    `\textit{` reached the projection and cost arxiv.2402.03975 its entire
    bibliography (`! Emergency stop`, 0 `\bibcite` lines in the .aux, 162
    citations undefined).
    """
    s = s.strip()
    while s.startswith("{") and _matching_close(s, 0) == len(s) - 1:
        s = s[1:-1].strip()
    return s


def _clean_step_text(s: str) -> str:
    """Light prettify of a step's content: drop the \\State carrier, lower a few
    very common inline keywords, collapse whitespace. Math is left verbatim."""
    s = re.sub(r"\\Return\b", "return", s)
    s = _unwrap_cmd(s, "Comment", "// ").replace("\\Comment ", "// ")
    s = re.sub(r"\\(?:State|Statex)\b", " ", s)
    s = re.sub(r"\\label\{[^}]*\}", "", s)                       # drop \label anchors
    s = re.sub(r"\\(?:rm|bf|it|tt|sf|em|sl|sc|normalfont)\b", "", s)  # font switches
    s = s.replace("~", " ")
    s = _strip_wrapping_group(re.sub(r"\s+", " ", s))
    return s.strip()


def _parse_algorithmic_steps(body: str) -> list[dict]:
    """Walk an algorithmic body into [{text, depth}], depth from the block
    nesting (\\If/\\For/… open a level, \\EndIf/… close it, \\Else/\\ElsIf dedent
    their own line)."""
    body = _strip_tex_comments(body)
    bounds = [(m.start(), m.end(), m.group(1).lower())
              for m in _ALG_CMD.finditer(body) if m.group(1).lower() in _ALG_ALL]
    steps: list[dict] = []
    depth = 0
    cursor = 0
    for i, (s, e, name) in enumerate(bounds):
        if s < cursor:                       # swallowed inside a previous arg
            continue
        # capture immediately-following {…} groups as the keyword argument
        j = e
        args: list[str] = []
        while j < len(body) and body[j] in " \t":
            j += 1
        while j < len(body) and body[j] == "{":
            grp = _balanced(body, j)
            args.append(grp[1:-1])
            j += len(grp)
        cursor = j
        nxt = next((bs for (bs, _, _) in bounds[i + 1:] if bs >= cursor), len(body))
        tail = body[cursor:nxt]
        arg = " ".join(a.strip() for a in args if a.strip())

        if name in _ALG_CLOSE:
            depth = max(0, depth - 1)
            continue
        if name in _ALG_MID:
            text = (_ALG_MID[name] + " " + arg + " " + tail).strip()
            steps.append({"text": _clean_step_text(text), "depth": max(0, depth - 1)})
            continue
        if name in _ALG_OPEN:
            text = (_ALG_OPEN[name] + " " + arg + " " + tail).strip()
            steps.append({"text": _clean_step_text(text), "depth": depth})
            depth += 1
            continue
        # statement: \State / \Statex content, or \Require/\Ensure/\Input/\Output
        prefix = _ALG_STMT[name]
        text = (prefix + arg + " " + tail).strip()
        cleaned = _clean_step_text(text)
        if cleaned:
            steps.append({"text": cleaned, "depth": depth})
    return steps


def extract_algorithms(body: str) -> list[dict]:
    """Isolate every algorithm in document order: each
    {number, title, label, page, pos, steps:[{text, depth}]}.

    Primary unit = an `algorithmic` body (the part with parseable steps). A
    `\\begin{algorithm}` float around it supplies `\\caption` (title), `\\label`,
    and the auto-`number` (floats number sequentially in document order). A
    standalone `algorithmic` (not in a float) has number=None / no caption.
    """
    # float spans → (start, end, ordinal, caption, label)
    floats: list[dict] = []
    n = 0
    for m in _ALGORITHM_FLOAT_RE.finditer(body):
        endm = re.compile(r"\\end\{algorithm\*?\}").search(body, m.end())
        end = endm.end() if endm else len(body)
        n += 1
        head = body[m.start():end]
        cap = re.search(r"\\caption\{", head)
        title = _norm(_balanced(head, cap.start() + len("\\caption"))[1:-1]) if cap else ""
        lab = re.search(r"\\label\{([^}]*)\}", head)
        floats.append({"start": m.start(), "end": end, "number": n,
                       "title": title, "label": lab.group(1) if lab else ""})

    out: list[dict] = []
    consumed_floats: set[int] = set()
    for m in _ALGORITHMIC_RE.finditer(body):
        endm = re.compile(r"\\end\{algorithmic\}").search(body, m.end())
        inner_end = endm.start() if endm else len(body)
        inner = body[m.end():inner_end]
        owner = next((f for fi, f in enumerate(floats)
                      if f["start"] <= m.start() < f["end"]
                      and not consumed_floats.add(fi)), None)
        out.append({
            "number": owner["number"] if owner else None,
            "title": owner["title"] if owner else "",
            "label": owner["label"] if owner else "",
            "page": None, "pos": m.start(),
            "steps": _parse_algorithmic_steps(inner),
        })

    # algorithm floats with NO inner algorithmic body (algorithm2e / plain):
    # isolate them too, one step per non-empty line.
    for f in floats:
        if f["number"] in {o["number"] for o in out if o["number"]}:
            continue
        head = body[f["start"]:f["end"]]
        inner = re.sub(r"\\(?:begin|end)\{algorithm\*?\}", "", head)
        inner = re.sub(r"\\caption\{.*?\}|\\label\{[^}]*\}", "", inner, flags=re.S)
        lines = [_clean_step_text(x) for x in re.split(r"\\\\|\\;|\n", inner)]
        steps = [{"text": x, "depth": 0} for x in lines if x]
        if not steps:
            continue
        out.append({"number": f["number"], "title": f["title"], "label": f["label"],
                    "page": None, "pos": f["start"], "steps": steps})

    out.sort(key=lambda a: a["pos"])
    return out


def _clean_theorem_body(s: str) -> str:
    """Strip the `\\label{}` from a theorem/proof body and normalise whitespace.
    Cite-transclusion + prose cleaning happen in build_source_model (it has the
    bibkey), exactly as for a Paragraph."""
    s = re.sub(r"\\label\{[^}]*\}", "", s)
    return _norm(s)


def extract_theorems(body: str, theorem_envs, newtheorem_decls: list) -> dict:
    r"""Isolate theorem-like blocks and proofs in document order, for a LEAN4/
    theorem-proof export. `theorem_envs` = the env names declared via
    `\newtheorem` (from `scan_environments`); `newtheorem_decls` supplies each
    env's printed title, shared/own counter and starred-ness.

    Returns {theorems:[…], proofs:[…]}:
      theorem = {env, kind, printed_title, bracket_title, label, number,
                 statement, start, end, pos, starred}
      proof   = {name, of_label, of_pos, statement, start, end, pos}
    Numbering follows the shared-counter chain (`\newtheorem{lemma}[theorem]…`
    → lemma shares theorem's counter); starred envs are unnumbered. Caveat: the
    `[section]` reset/prefix is NOT applied (plain sequential per counter group).
    A proof pairs to the theorem named by a `\ref` in its `[optional]` arg, else
    to the nearest preceding unclaimed theorem (adjacency)."""
    decl_by_name = {d["name"]: d for d in newtheorem_decls}

    def root(name: str) -> str:
        seen: set = set()
        d = decl_by_name.get(name)
        while (d and d.get("shared_counter")
               and d["shared_counter"] in decl_by_name and name not in seen):
            seen.add(name)
            name = d["shared_counter"]
            d = decl_by_name.get(name)
        return name

    blocks = []
    for env in theorem_envs:
        for b in _env_blocks(body, env):
            blocks.append((b["pos"], b["pos"] + len(b["code"]), env, b["code"]))
    blocks.sort()

    counters: dict = {}
    theorems = []
    for start, end, env, code in blocks:
        d = decl_by_name.get(env, {})
        starred = d.get("starred", False)
        inner = re.sub(r"^\\begin\{" + re.escape(env) + r"\}", "", code, count=1)
        inner = re.sub(r"\\end\{" + re.escape(env) + r"\}\s*$", "", inner, count=1)
        mt = _optional_arg(inner)
        bracket = ""
        if mt:
            bracket, _end = mt
            bracket = bracket.strip()
            inner = inner[_end:]
        lm = re.search(r"\\label\{([^}]*)\}", inner)
        label = lm.group(1).strip() if lm else ""
        number = None
        if not starred:
            r = root(env)
            counters[r] = counters.get(r, 0) + 1
            number = counters[r]
        theorems.append({
            "env": env, "kind": env.rstrip("*"),
            "printed_title": d.get("title") or env.rstrip("*").title(),
            "bracket_title": bracket, "label": label, "number": number,
            "statement": _clean_theorem_body(inner),
            "start": start, "end": end, "pos": start, "starred": starred})

    th_by_pos = sorted(theorems, key=lambda t: t["pos"])
    claimed: set = set()
    proofs = []
    # T-0156 — EVERY PROOF ENVIRONMENT, not the one LaTeX happens to name.
    # Hard-coded to "proof", this built no Proof object for imsart's `pf`/`pf*`,
    # so 14 proofs on arxiv.0912.2444 became Paragraph prose with
    # `\begin{pf*}{Proof of Theorem …}` embedded in the text — 22
    # undefined-environment errors, and the objects the owner's second
    # requirement asks for were never created.
    _pblocks = [b for env in _PROOF_ENVS for b in _env_blocks(body, env)]
    for b in sorted(_pblocks, key=lambda b: b["pos"]):
        start, code = b["pos"], b["code"]
        # ITS OWN DELIMITERS, not the word "proof". These two lines were
        # hard-coded, so feeding them a `pf*` block left `\begin{pf*}{Proof of
        # Theorem …}` INSIDE the statement: the projector then wrapped that in
        # `\begin{proof}`, and arxiv.0912.2444 went 103 -> 123 with 18
        # "\begin{proof} … ended by" and the `pf*` still undefined. The
        # theorem branch above already strips `re.escape(env)`; this is the
        # same line it has.
        _env = b.get("env") or "proof"
        inner = re.sub(r"^\\begin\{" + re.escape(_env) + r"\}", "", code,
                       count=1)
        inner = re.sub(r"\\end\{" + re.escape(_env) + r"\}\s*$", "", inner,
                       count=1)
        mt = re.match(r"\s*\[([^\]]*)\]", inner)
        name = ""
        if mt:
            name = mt.group(1).strip()
            inner = inner[mt.end():]
        elif _env.endswith("*"):
            # A STARRED PROOF TAKES ITS TITLE AS A BRACE ARGUMENT. amsthm's
            # `proof` takes `[name]`; imsart's starred form is declared
            # `\@namedef{pf*}#1{…\def\proofname{#1}…}` (arximspdf.cls:1441) —
            # one MANDATORY argument. Restricted to the starred envs because
            # the class says so: an unstarred `proof` whose body opens with a
            # group (`{\bf Proof.}`) must not lose it to a title.
            mb = re.match(r"\s*\{", inner)
            if mb:
                grp, after = _unwrap_group(inner, mb.end() - 1)
                name = grp.strip()
                inner = inner[after:]
        rm = re.search(r"\\ref\{([^}]*)\}", name)
        of_label = rm.group(1).strip() if rm else ""
        of_pos = None
        if of_label:
            c = next((t for t in th_by_pos if t["label"] == of_label), None)
            if c:
                of_pos = c["pos"]
                claimed.add(of_pos)
        if of_pos is None:
            prev = [t for t in th_by_pos if t["pos"] < start and t["pos"] not in claimed]
            if prev:
                of_pos = prev[-1]["pos"]
                claimed.add(of_pos)
        proofs.append({"name": name, "of_label": of_label, "of_pos": of_pos,
                       "statement": _clean_theorem_body(inner),
                       "start": start, "end": start + len(code), "pos": start})
    return {"theorems": theorems, "proofs": proofs}


# Structural blocks excluded from prose (blanked to equal-length whitespace so
# the surrounding prose still splits into paragraphs at the right positions).
_STRUCT_RE = re.compile(
    r"\\\[.*?\\\]"
    r"|\$\$.*?\$\$"
    r"|\\begin\{(equation|align|gather|multline|eqnarray|displaymath|figure|table|"
    r"tikzpicture|algorithm|algorithmic|verbatim|lstlisting|tabular|cases|array|"
    r"itemize|enumerate|description|abstract|thebibliography)\*?\}.*?\\end\{\1\*?\}"
    r"|\\(?:section|subsection|subsubsection|chapter|paragraph|subparagraph)\*?\s*\{[^{}]*\}",
    re.S)

# Inline math: \( … \) or $ … $ (never $$). Named groups p / d.
_INLINE_MATH = re.compile(
    r"(?<!\\)\\\((?P<p>.+?)(?<!\\)\\\)"
    r"|(?<![\\$])\$(?!\$)(?P<d>.+?)(?<!\\)\$",
    re.S)

_PROSE_CLEAN = [
    (re.compile(r"\\(?:textbf|textit|emph|texttt|textsc|textrm|textsf|mathrm)\s*\{([^{}]*)\}"), r"\1"),
    # NB: \cite is NOT bracketed here — it's turned into a {{…||CIT}} transclusion
    # by _transclude_cites BEFORE _clean_prose runs (LATW ReferenceScanner style).
    # KEEP THE LABEL. This used to collapse every `\ref{tab:results}` to the
    # literal "(ref)", discarding which table/figure/equation was meant — 3452
    # of them across the corpus, and unrecoverable afterwards because the label
    # was gone from the text. `(tab:results)` is at least resolvable, and it
    # matches what `caption_to_wikitext` already does for an unknown label.
    # A LATER pass can turn it into "Table 3"; throwing it away made that
    # impossible. (`\ref` is a REFERENCE, so the target is the information.)
    (re.compile(r"\\(?:eqref|ref|autoref|cref|Cref)\s*\{([^}]*)\}"), r"(\1)"),
    (re.compile(r"\\(?:bibliography|bibliographystyle|addbibresource|bibresource"
                r"|printbibliography|input|include)\s*\{[^}]*\}"), ""),
    (re.compile(r"\\label\s*\{[^}]*\}"), ""),
    (re.compile(r"\\%"), "%"), (re.compile(r"~"), " "),
]


def _transclude_cites(text: str, bibkey: str) -> str:
    """Replace every in-text \\cite-family command with a citation TRANSCLUSION
    per key — `\\cite{a,b}` → `{{<bibkey>_REF_<a>||CIT}} {{<bibkey>_REF_<b>||CIT}}`
    (LATW ReferenceScanner behaviour). The target title matches the TiddlyWiki
    projector's Reference titling (`<bibkey>_REF_<alnum citekey>`), so it resolves
    once the bibliography is built (`pdfdrill bibliography`/`bibsource`)."""
    from .citekeys import citation_title

    def repl(m):
        keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
        return " ".join("{{" + citation_title(bibkey, k) + "||CIT}}" for k in keys)
    return _CITE_CMD.sub(repl, text)


# formatting / no-content commands that leak into prose — captured (not deleted)
# as LtxCommand objects so the original LaTeX is preserved + tagged, and rendered
# per-output via the LTX transclusion template (undefined ⇒ shows nothing).
_LTX_LEAK = re.compile(
    r"\\(?:setlength|setcounter|pagestyle|thispagestyle|pagenumbering|"
    r"vspace\*?|hspace\*?|vskip|hskip|vfill|hfill|smallskip|medskip|bigskip|"
    r"noindent|clearpage|cleardoublepage|newpage|pagebreak|nopagebreak|"
    r"linebreak|newline|centering|raggedright|raggedleft)\b"
    r"(?:\s*\{[^{}]*\}|\s*\[[^\]]*\]|\s*[-\d.][\w.]*)*")


def _capture_ltx(text: str, bibkey: str, start_n: int) -> "tuple[str, list, int]":
    """Replace each leaked formatting command with a `{{<bibkey>_LTX<n>||LTX}}`
    transclusion; return (text, [{title, latex_code}], next_n). The command is
    PRESERVED in the returned dict (→ an LtxCommand tiddler), never deleted."""
    from docops.projectors.tiddlywiki import title_for

    objs: list = []
    n = [start_n]

    def repl(m):
        n[0] += 1
        title = title_for(bibkey, "LtxCommand", n[0])
        objs.append({"title": title, "latex_code": m.group(0).strip()})
        return "{{" + title + "||LTX}}"
    out = _LTX_LEAK.sub(repl, text)
    return out, objs, n[0]


#: T-0156 — WHICH `(label)` WAS A REFERENCE.
#:
#: `_PROSE_CLEAN` rewrites `\ref{tab:x}` to `(tab:x)`, keeping the target as
#: text (its own comment records that it used to collapse everything to the
#: literal "(ref)" and that 3452 references lost their target that way). The
#: LaTeX projector can promote those back to `\ref`, but only where the label
#: is actually emitted — a `\ref` against a label nothing defines is
#: "Reference undefined", which the owner's first requirement counts as a
#: failure, and it is what cost cleveref its place in `_AUTHOR_PACKAGES`.
#:
#: THE RENDERED BODY CANNOT TELL ON ITS OWN. Measured over the eight audit
#: documents: 166 parenthesised tokens equal an emitted label, and 60 of them
#: — 36% — were never a reference. The shape is unmistakable:
#:
#:     1503.00301    (1) x6, (3) x19     labels named "1" and "3"
#:     1703.08160    (1), (2)            ... and ordinary parenthesised digits
#:     2102.08145    (2) x2                  in the running prose
#:     2507.21892v1  (1), (2)
#:
#: All four are READING-built, with no LaTeX source and therefore no reference
#: ever flattened; their labels are printed equation numbers. A rewrite driven
#: by the text alone would have emitted `\ref{3}` nineteen times on one page.
#:
#: So the projector is told WHICH labels this prose really referenced, and the
#: decision takes both: the label was a flattened reference here, AND it is
#: emitted there. This function supplies the first half; `_clean_prose` is
#: unchanged, so nothing that reads prose today changes.
_FLATTENED_XREF = re.compile(
    r"\\(?:eqref|ref|autoref|cref|Cref)\s*\{([^}]*)\}")


def _optional_arg(s: str) -> "tuple[str, int] | None":
    r"""LaTeX's own rule for an `[optional]` argument: it ends at the first
    `]` AT BRACE DEPTH ZERO.

    T-0156. This was `re.match(r"\s*\[([^\]]*)\]", inner)`, which stops at the
    first `]` whatever encloses it. arxiv.2402.03975 writes

        \begin{theorem}[{e.g., \cite[Section~2.2]{generic_uniqueness}}]

    — braced, exactly as LaTeX requires — and the old scanner cut the title at
    the `]` of `\cite[Section~2.2]`, storing `{e.g., \cite[Section 2.2` and
    spilling `{generic_uniqueness}}]` into the statement. The projector then
    emitted the theorem's `\label` INTO the middle of that broken title, so
    the label never executed: 5 labels present in the .tex, 0 in the .aux, and
    12 references to them undefined once this task promoted them to `\ref`.

    Returns the argument's content and the index just past its `]`, or None
    when there is no optional argument.
    """
    m = re.match(r"\s*\[", s)
    if not m:
        return None
    depth = 0
    for i in range(m.end(), len(s)):
        c = s[i]
        if c == "\\":                      # skip an escaped character
            continue
        if s[i - 1] == "\\":
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        elif c == "]" and depth <= 0:
            return s[m.end():i], i + 1
    return None


def _flattened_xrefs(chunk: str) -> list[dict]:
    """The references `_clean_prose` will flatten, in order, as records.

    `source` is the exact text the cleaner writes, so a reader can find it by
    literal search without re-deriving the rewrite.
    """
    out: list[dict] = []
    for m in _FLATTENED_XREF.finditer(chunk):
        label = m.group(1)
        if not label.strip():
            continue
        # BOTH EXACT. `_clean_prose` writes the group through untouched, so
        # `\ref{ x }` becomes `( x )`: a stripped `source` of "(x)" would not
        # be found by the literal search that applies it, and a stripped
        # `label` would not match a `\label{ x }` the projector emits. Caught
        # by the probe, not by a test written afterwards.
        out.append({"label": label, "source": "(%s)" % label})
    return out


def _xref_prop(raw: str) -> dict:
    """`{"xrefs": [...]}` when this prose flattened a reference, else `{}`.

    Empty means ABSENT, not an empty list: a document that references nothing
    gets no new prop and so no model churn.
    """
    xr = _flattened_xrefs(raw)
    return {"xrefs": xr} if xr else {}


def _clean_prose(s: str) -> str:
    for rx, rep in _PROSE_CLEAN:
        s = rx.sub(rep, s)
    return re.sub(r"[ \t]+", " ", s).strip()


#: 847 — a blanked structural block is not a blank line. Blanking to SPACES
#: left a display equation on its own line looking exactly like a paragraph
#: separator to `\n[ \t]*\n`, so it broke the prose run. In LaTeX it does not:
#: `text \begin{equation}…\end{equation} text` is ONE paragraph and only a
#: blank line or `\par` ends it. A non-whitespace sentinel of the same length
#: keeps every character offset valid AND stops the blank-line rule firing.
_BLANKED = "\x01"

#: 851/853 — below this much PROSE a body genuinely can be one paragraph.
#:
#: Measured over the 1,310 library documents carrying a LaTeX source, the check
#: fires on exactly ONE: `wzlxjtu-047`, 2,598 characters of continuous running
#: text with no interior blank line — a mid-document fragment that starts
#: "of the respective estimators of …". That is a true single paragraph and a
#: false positive, and the floor is NOT raised to hide it, because the cost is
#: asymmetric: a false positive is an advisory note in the model's meta that a
#: reader can see and dismiss, while a false negative is a silent
#: one-paragraph document — the defect 850 found after it had been shipped.
#: One note per 1,311 documents is the right price for that.
_SPLIT_MIN_BODY = 2000


#: T-0156 class C — the environments and commands a prose chunk may consist
#: ENTIRELY of without being a paragraph.
_FM_ENV = re.compile(
    # The optional argument is part of it: imsart writes
    # `\\begin{keyword}[class=AMS]`, and matching only `\\begin{keyword}` left
    # `[class=AMS]` behind — three letters that made the chunk look like prose,
    # so the whole keyword block survived and its `\\kwd` were still undefined.
    r"\\(?:begin|end)\s*\{(?:frontmatter|aug|keyword|keywords)\}"
    r"\s*(?:\[[^\]]*\])?")
_FM_CMD = re.compile(
    r"\\(?:author|affiliation|affil|address|institute|institution|runauthor"
    r"|runtitle|and|thanksref|thanks|ead|printead|corref|correfauthor|fnms"
    r"|snm|suffix|kwd|dvtx|tnotetext|fntext|title|date|maketitle|orcid"
    r"|email|inst)(?![a-zA-Z])")


def _front_matter_only(chunk: str) -> bool:
    r"""True when `chunk` holds nothing but front-matter markup.

    T-0156 class C. The author's front matter reached the body as PROSE, and
    on arxiv.0912.2444 it arrived as three Paragraph objects:

        '\begin{frontmatter}'
        '\begin{aug}\n\author[A]{\fnms{Mohsen} \snm{Bayati}\thanksref{t1}…'
        '\end{frontmatter}'

    — 35 of that document's 142 errors, every one an undefined control
    sequence, at .tex lines 40 to 62. Nothing in them is content the model
    needs: the names are in `meta["authors"]`, and the abstract is its own
    object (that document has one).

    THE TEST IS SUBTRACTIVE, so it cannot delete prose. Each front-matter
    construct is removed together with its brace-balanced arguments, and the
    chunk is front matter only if NO letter or digit survives. A chunk with a
    sentence in it keeps that sentence and is kept.

    `\begin{abstract}` is deliberately NOT in `_FM_ENV`: an abstract is a
    paragraph by the owner's second requirement, and it is captured as its own
    object precisely because it is content.
    """
    rest = _FM_ENV.sub(" ", chunk)
    out: list[str] = []
    i = 0
    while i < len(rest):
        m = _FM_CMD.match(rest, i)
        if not m:
            out.append(rest[i])
            i += 1
            continue
        i = m.end()
        # the command's own arguments: an optional `[…]` then any `{…}` groups
        while i < len(rest):
            if rest[i] in " \t\n\r":
                i += 1
                continue
            if rest[i] == "[":
                depth = 0
                while i < len(rest):
                    if rest[i] == "[":
                        depth += 1
                    elif rest[i] == "]":
                        depth -= 1
                        if depth == 0:
                            i += 1
                            break
                    i += 1
                continue
            if rest[i] == "{":
                _, i = _unwrap_group(rest, i)
                continue
            break
    return not re.search(r"[A-Za-z0-9]", "".join(out))


def _prose_chunks(body: str):
    r"""Yield (pos, raw_prose) for each blank-line-separated prose block, with
    structural blocks blanked out (length preserved → positions stay valid).

    847 — A DISPLAY DOES NOT END A PARAGRAPH. Blanking replaced the block with
    spaces, newlines included, so a display on its own line became a
    whitespace-only line and `\n[ \t]*\n` read it as a blank-line separator.
    Measured on arXiv 1102.1889: 408 chunks against LaTeX's 382, a 7%
    over-count, and that number was being quoted as the GOLD a reader is scored
    against. inkdrill found the same shape in their own paragraph gold (17% over
    three documents) and said so before I had looked.

    The tell they offered, worth keeping: the median indent at a claimed
    paragraph boundary came out at 0.02 line heights. A gold that says
    paragraphs are not indented is not reporting on LaTeX.

    The yielded text has the sentinel mapped back to spaces, so a caller doing
    `pos + text.index(...)` is unaffected; only the SPLIT sees the difference.
    """
    # `\r` survives blanking alongside `\n`, or a CRLF file's line structure is
    # destroyed INSIDE a blanked block: the `\r` became the sentinel, so two
    # blank lines around a display no longer separated and the block merged with
    # the prose beside it. Measured before the fix: the five CRLF documents held
    # the five highest coverage figures in the corpus (99.0-99.7% against a
    # median of 89.4%) for exactly that reason.
    cleaned = _STRUCT_RE.sub(
        lambda m: re.sub(r"[^\n\r]", _BLANKED, m.group(0)), body)
    # a chunk must START at real prose, never at a blanked block, or `pos`
    # would point into the equation instead of the sentence
    # 850 — `\r` IS IN THE CLASS. A blank line in a CRLF file is `\r\n\r\n`, and
    # `\n[ \t]*\n` does not allow the `\r` between them, so the separator never
    # matched and the WHOLE DOCUMENT came back as one paragraph. Found by the
    # cross-check against inkdrill's independent gold: 5 of 20 sigma26 papers
    # returned exactly 1 chunk where the gold had 170, 168, 314, 32 and 73, and
    # all five files are pure CRLF (1,495 / 1,709 / 2,599 / 1,041 / 966 CRLF and
    # zero bare LF) while all fifteen that agreed are pure LF. Perfect
    # correlation, and the defect predates 847 — only this site used the narrow
    # class; everywhere else uses `\s`, which already contains `\r`.
    for m in re.finditer(r"(?s)[^\s" + _BLANKED + r"].*?(?=\n[ \t\r]*\n|\Z)",
                         cleaned):
        chunk = m.group(0).replace(_BLANKED, " ")
        if not chunk.strip():
            continue
        if _front_matter_only(chunk):
            continue                      # see `_front_matter_only`
        yield m.start(), chunk


def prose_split_failed(body: str, n_chunks: int) -> "str | None":
    r"""A one-line complaint when the paragraph separator plainly did not fire.

    851 — WHAT NEITHER SUITE ASSERTED. inkdrill and I shipped the same class of
    defect one character apart: my separator was `\n[ \t]*\n`, which does not
    allow the `\r` of a CRLF file, so a whole paper came back as ONE paragraph;
    theirs was `\end\{`, which does not allow the legal space in
    `\end {pmatrix}`, so a document was read to 27%. Both failed silently and
    both returned a plausible number — one enormous paragraph, or thirty
    ordinary ones — and neither test suite noticed, because nothing asserted that
    the splitter had consumed the source.

    They made their instrument report coverage, and suggested the same here.
    MEASURED, IT WOULD NOT HAVE CAUGHT MINE: a single chunk spans everything
    including the blanked blocks, so the CRLF defect scores ~100% coverage,
    HIGHER than the 89.4% median of twenty healthy documents. Their failure mode
    loses coverage; mine gains it. One instrument does not see both.

    What does separate mine needs no tuned constant: a body of several kilobytes
    is never one paragraph. So the signature is the chunk COUNT, not the
    coverage, and it is checked against a size floor rather than a threshold
    anyone has to place.

    853 — AND NOT THE LONGEST CHUNK EITHER, which was the first candidate on
    both sides. On twenty documents it looked usable: at most 38.9% healthy
    against 100% for the defect. Over the 1,310 library documents with a LaTeX
    source the healthy maximum is 100.0% and 24 exceed 38.9%, so there is no
    safe cut anywhere. inkdrill reached the same conclusion from 60.8% on one
    appendix-bearing paper; the full corpus says it is not close.
    """
    # 853 — THE DENOMINATOR IS PROSE, NOT BODY. Measured over the 1,310 library
    # documents that carry a LaTeX source, this fired on two that are perfectly
    # correct: `percussion map` is 9.5 KB of one `tabular` (a MIDI percussion
    # map) and `wzlxjtu-093` is 5.1 KB of one `\[ \begin{aligned} \]`. Both
    # genuinely have one prose chunk, because almost all of their body is
    # structural and blanked. Counting raw body characters called each of them a
    # separator failure.
    prose = len(_prose_only(body))
    if n_chunks == 0 and prose > _SPLIT_MIN_BODY:
        return ("the paragraph splitter produced NO chunks from %d characters of "
                "PROSE — the separator did not fire" % prose)
    if n_chunks == 1 and prose > _SPLIT_MIN_BODY:
        return ("the paragraph splitter produced ONE chunk from %d characters of "
                "PROSE — a blank-line separator this much running text must "
                "contain was not matched (CRLF line endings were one such cause, "
                "850)" % prose)
    return None


def _prose_only(body: str) -> str:
    """`body` with every structural block removed outright.

    The same blanking `_prose_chunks` does, then the placeholder dropped — so
    what is left is the running text a paragraph count should be judged against.
    A document that is one big table has almost none of it.
    """
    return _STRUCT_RE.sub("", body)


def _paras(prose_body: str, doc) -> list:
    """`_prose_chunks`, with the 851 health check recorded on the model.

    A note here is not an error — the build continues and produces whatever the
    splitter found — but it is on the Document, so `readme` and the model's own
    meta carry it and the next reader of a one-paragraph paper is told why
    instead of inferring it from a count that looks plausible.
    """
    out = list(_prose_chunks(prose_body))
    note = prose_split_failed(prose_body, len(out))
    if note:
        doc.meta["prose_split_warning"] = note
    return out


def build_source_model(tex_path: str, bibkey: str = "DOC") -> "object":
    """Build a docmodel `Document` from a LaTeX source file (NO OCR/MathPix).

    Inlines \\input/\\include, resolves macros from the preamble AND local
    style files (\\usepackage{mystyle} -> mystyle.sty), then emits Section,
    display-Equation, graphic (TikZ/table) and Algorithm DocObjects in document
    order. Each Equation carries the author's `latex_original` and a macro-`latex`
    (expanded) form; no cdn_url (there is no rendered crop on the source-only
    path). Returns the Document.
    """
    from docops.projectors.tiddlywiki import title_for

    from docmodel.core import Document, DocObject, Realization
    from docmodel.modules.citation import ensure_reference_stub

    full, main = read_source(tex_path)
    pre, body = split_preamble(expand_display_aliases(full))
    base_dir = os.path.dirname(os.path.abspath(tex_path))
    # the whole source's macros: one defined after \begin{document} is the author's too; less the ones that
    # renew a standard command (`author_macros`: `\let\originalleft\left` and a new `\left`)
    macros = author_macros(expand_display_aliases(full), base_dir)

    doc = Document()
    doc.meta["bibkey"] = bibkey
    doc.meta["source_path"] = f"{main} (LaTeX source, no OCR)"
    doc.meta["latex_preamble"] = {
        "main": main, "num_macros": len(macros),
        "standalone": standalone_preamble(pre),
        # T-0156 class B — the author's packages and macros, for APPENDING to
        # the projection's own document preamble. A separate key from
        # `standalone`, which stays what it is: the figure-crop preamble, and
        # the projector is right to refuse it as a document preamble.
        "packages_macros": document_addon_preamble(pre),
    }

    # Capture the document `\title{…}` / `\author{…}` into meta (frontmatter),
    # so the projection emits a real `\title`+`\maketitle` instead of dragging a
    # bare `\maketitle` into the body (fatal: "No \title given"). Search the full
    # source — `\title` may sit in the preamble OR just after `\begin{document}`.
    _title = _brace_arg_after(full, "\\title")
    if _title:
        doc.meta["title"] = _clean_frontmatter(_title)
    _author = _brace_arg_after(full, "\\author")
    if _author:
        # arXiv author blocks inline affiliations/emails after a `\\` line break;
        # the NAMES are the first line — keep it, drop the institution tail.
        head = re.split(r"\\\\", _author, maxsplit=1)[0]
        auth = _clean_frontmatter(head)
        # split on \and (multi-author); keep as a list for the projector
        parts = [a.strip() for a in re.split(r"\\and\b", auth) if a.strip()]
        if parts:
            doc.meta["authors"] = parts

    # Environment census + theorem/proof extraction (theorem-like blocks become
    # Theorem objects with a label \ref can resolve; proofs pair to them). Needs
    # the \newtheorem declarations, so scan the preamble + local styles up front.
    env_scan = scan_environments(pre + "\n" + _local_style_text(base_dir), body)
    thm = extract_theorems(body, env_scan["theorem_like"], env_scan["newtheorem"])

    # Merge sections + equations + graphics + theorems/proofs + PROSE PARAGRAPHS
    # into one flow-ordered (by source position) stream, so the tiddler reading
    # order matches the document. Paragraphs carry inline math as real Formula
    # objects (latex = expanded for KaTeX, latex_original = the author macro src).
    # Blank theorem/proof spans from the prose body so their statements don't
    # ALSO surface as Paragraphs (length-preserved → positions stay valid).
    prose_body = body
    for blk in thm["theorems"] + thm["proofs"]:
        seg = prose_body[blk["start"]:blk["end"]]
        prose_body = (prose_body[:blk["start"]]
                      + re.sub(r"[^\n]", " ", seg) + prose_body[blk["end"]:])
    # 355 — a margin note becomes its own object, so its text must leave the
    # prose or it is counted twice: once as the Sidenote and once inside the
    # Paragraph that surrounds it. Blanked length-preservingly, exactly as the
    # theorems above are, so every later position still refers to `body`.
    for _n in extract_margin_notes(body):
        seg = prose_body[_n["pos"]:_n["end"]]
        prose_body = (prose_body[:_n["pos"]]
                      + re.sub(r"[^\n]", " ", seg) + prose_body[_n["end"]:])

    _ab = extract_abstract(body)
    # 355 — margin material, and the spans that let a graphic say it is in it
    _margins = extract_margin_notes(body)
    _mspans = [(n["pos"], n["end"]) for n in _margins]
    _orphans = orphan_graphics(body)
    items = ([("picture", c["pos"], c) for c in _orphans]
             + [("margin", n["pos"], n) for n in _margins]
             + [("section", s["pos"], s) for s in extract_sections(body)]
             + [("equation", e["pos"], e) for e in extract_display_equations(body)]
             + [("graphic", g["pos"], g) for g in extract_graphics(body)]
             + ([("abstract", _ab["pos"], _ab)] if _ab else [])
             + [("theorem", t["pos"], t) for t in thm["theorems"]]
             + [("proof", p["pos"], p) for p in thm["proofs"]]
             + [("para", pos, raw) for pos, raw in _paras(prose_body, doc)])
    items.sort(key=lambda t: t[1])
    pos_to_theorem_id: dict = {}        # theorem source pos -> Theorem object id
    pending_proofs: list = []           # (proof dict, Proof object) to pair after

    n_sec = n_eq = n_dia = n_tab = n_para = n_formula = n_abs = n_ltx = 0
    n_margin = n_dia_margin = n_pic = 0
    fi = 0
    formula_no = 0
    formula_titles: dict[str, str] = {}    # content key -> FO title (de-dup)
    ltx_no = 0
    current_section = None        # id of the most recent Section (parent linkage)
    for kind, _pos, it in items:
        fi += 1
        if kind == "section":
            s_obj = DocObject(type="Section", props={
                # A heading is the fifth prose site, and the last one measured
                # still carrying an author macro: `## Properties of the class
                # $\RAgroups$`. Macro expansion ONLY — NOT `_clean_prose`,
                # which rewrites `\ref{x}` to `(x)` and would take away the
                # label the TiddlyWiki projector turns into a `<$link>` to the
                # theorem a "Proof of Theorem~\ref{…}" heading names.
                "level": it["level"],
                "caption": expand_prose(it["caption"], macros),
                "flow_index": fi, "bibkey": bibkey,
                **({"is_appendix": True} if it.get("is_appendix") else {})})
            doc.add(s_obj)
            current_section = s_obj.id
            n_sec += 1
        elif kind == "abstract":
            _raw_ab = _transclude_cites(
                expand_prose(it["text"], macros), bibkey)
            doc.add(DocObject(type="Abstract", props={
                "text": _clean_prose(_raw_ab),
                **_xref_prop(_raw_ab),
                "flow_index": fi, "bibkey": bibkey}))
            n_abs += 1
        elif kind == "theorem":
            _raw_tt = _transclude_cites(
                expand_prose(it["bracket_title"], macros), bibkey)
            _raw_ts = _transclude_cites(
                expand_prose(it["statement"], macros), bibkey)
            t_obj = DocObject(type="Theorem", props={
                "kind": it["kind"], "env": it["env"],
                "printed_title": it["printed_title"],
                # The bracket title is PROSE — `\begin{lemma}[\textbf{Scaling}]`
                # — and it was the one string here stored raw, which is why a
                # command in a title reached the reader as a command.
                "title": _clean_prose(_raw_tt),
                "number": it["number"],
                "label": it["label"], "starred": it["starred"],
                "statement": _clean_prose(_raw_ts),
                **_xref_prop(_raw_tt + "\n" + _raw_ts),
                "flow_index": fi, "bibkey": bibkey,
                **({"parent_section": current_section} if current_section else {})})
            doc.add(t_obj)
            pos_to_theorem_id[it["pos"]] = t_obj.id
        elif kind == "proof":
            _raw_pf = _transclude_cites(
                expand_prose(it["statement"], macros), bibkey)
            p_obj = DocObject(type="Proof", props={
                "name": it["name"], "of_label": it["of_label"],
                "statement": _clean_prose(_raw_pf),
                **_xref_prop(_raw_pf),
                "flow_index": fi, "bibkey": bibkey,
                **({"parent_section": current_section} if current_section else {})})
            doc.add(p_obj)
            pending_proofs.append((it, p_obj))
        elif kind == "equation":
            original = it["latex"]
            doc.add(DocObject(type="Equation", props={
                "latex": expand_math(original, macros),
                "latex_original": original,
                "numbered": it.get("numbered"), "label": it.get("label"),
                "env": it.get("env"), "flow_index": fi, "bibkey": bibkey}))
            n_eq += 1
        elif kind == "margin":
            doc.add(DocObject(type="Sidenote", props={
                "content": it["content"].strip(),
                "latex_original": it["code"],
                # the offset is kept: \marginnote[-6cm] says WHERE in the
                # margin, and recording only that something is in the margin
                # throws away most of what the argument carries.
                "margin_offset": it["offset"],
                "margin_cmd": it["cmd"], "in_margin": True,
                "flow_index": fi, "bibkey": bibkey}))
            n_margin += 1
        elif kind == "picture":
            from . import texgraphics as _tg
            roots = [base_dir] + [os.path.join(base_dir, g)
                                  for g in _tg.graphicspath(full)]
            hit = _tg.resolve(it["file"], roots)
            props = {"file": it["file"],
                     "resolved": os.path.relpath(str(hit), base_dir) if hit else "",
                     "options": it.get("options_raw", ""),
                     "caption": it.get("caption", ""),
                     "latex_original": it["code"] if "code" in it else "",
                     "flow_index": fi, "bibkey": bibkey}
            # trim/clip means the file on disk is LARGER than what the page
            # shows, so a consumer must not treat the two as the same picture
            if it.get("has_trim_or_clip"):
                props["trimmed"] = True
            if in_margin(_mspans, it["pos"]):
                props["in_margin"] = True
            doc.add(DocObject(type="Picture", props=props))
            n_pic += 1
        elif kind == "graphic":
            code = expand_macros(it["code"], macros)
            props = {"latex_code": code, "latex_original": it["code"],
                     "caption": it.get("caption", ""), "env": it["env"],
                     "flow_index": fi, "bibkey": bibkey}
            # a graphic the author put in the margin is not a body figure,
            # and until now nothing recorded the difference
            if in_margin(_mspans, it["pos"]):
                props["in_margin"] = True
                for _n in _margins:
                    if _n["pos"] <= it["pos"] < _n["end"]:
                        props["margin_offset"] = _n["offset"]
                        break
                n_dia_margin += 1
            doc.add(DocObject(type=it["kind"], props=props))
            if it["kind"] == "Diagram":
                n_dia += 1
            else:
                n_tab += 1
        else:  # prose paragraph: extract inline math → Formula objects, transclude
            text = it
            out, last = [], 0
            for mm in _INLINE_MATH.finditer(text):
                original = (mm.group("p") or mm.group("d") or "").strip()
                if not original:
                    continue
                expanded = expand_math(original, macros)       # KaTeX renders this
                # CONTENT DE-DUPLICATION (LATW FormulaScanner / MathPix
                # FormulaProcessor parity): identical inline math = ONE Formula
                # tiddler, transcluded everywhere — so the symbol `f` used 20×
                # is one FO tiddler, not 20. Key on the expanded LaTeX (what
                # KaTeX renders), whitespace-collapsed.
                key = re.sub(r"\s+", " ", expanded).strip()
                if key in formula_titles:
                    title = formula_titles[key]
                else:
                    formula_no += 1
                    fi += 1
                    doc.add(DocObject(type="Formula", props={
                        "latex": expanded,
                        "latex_original": original,            # author's macro source
                        "display": False, "flow_index": fi, "bibkey": bibkey}))
                    n_formula += 1
                    title = re.sub(r"[^A-Za-z0-9_\-\.]", "_",
                                   title_for(bibkey, "Formula", formula_no))
                    formula_titles[key] = title
                # The prose BETWEEN the spans is expanded too: a text-mode macro
                # was expanded on no route, and the author's `\forget{…}` is
                # defined to discard its argument. See `expand_prose`, which is
                # this same split for the sites that build no Formula objects.
                out.append(expand_macros(text[last:mm.start()], macros))
                out.append("{{" + title + "||FO}}")            # transclude the FO tiddler
                last = mm.end()
            out.append(expand_macros(text[last:], macros))
            _raw_pr = _transclude_cites("".join(out), bibkey)
            prose = _clean_prose(_raw_pr)
            prose, _ltx_objs, ltx_no = _capture_ltx(prose, bibkey, ltx_no)
            for _lo in _ltx_objs:
                doc.add(DocObject(type="LtxCommand", props={
                    **_lo, "flow_index": fi, "bibkey": bibkey}))
                n_ltx += 1
            if not prose:
                continue
            props = {"text": prose, **_xref_prop(_raw_pr),
                     "flow_index": fi, "bibkey": bibkey}
            if current_section:
                props["parent_section"] = current_section
            doc.add(DocObject(type="Paragraph", props=props))
            n_para += 1

    # Pair each Proof to its Theorem (by \ref label or adjacency, resolved in
    # extract_theorems) so a Theorem tiddler can transclude its proof and back.
    n_thm = sum(1 for o in doc.objects.values() if o.type == "Theorem")
    n_proof = 0
    for pdict, p_obj in pending_proofs:
        n_proof += 1
        tid = pos_to_theorem_id.get(pdict["of_pos"])
        if tid:
            p_obj.props["proof_of"] = tid
            doc.objects[tid].props.setdefault("proof_id", p_obj.id)

    # In-text citations: one Citation per \cite-family key, anchored in a
    # `source_cites` stream so it carries a linkable surface. We pick ALL \cite
    # commands — the paper's citation set — so a larger shared .bib is later
    # restricted to exactly what THIS paper cites (cmd_bibsource).
    n_cit = 0
    occ = extract_citation_occurrences(body)
    if occ:
        cstream = doc.ensure_stream("source_cites")
        for key, pos in occ:
            fi += 1
            anchor = cstream.append(citekey=key, pos=pos)
            cobj = DocObject(type="Citation", props={
                "citekey": key, "style": "latex", "added_by": "latex",
                "flow_index": fi, "bibkey": bibkey})
            cobj.add_realization(Realization(stream="source_cites", start=anchor,
                                             end=anchor, role="surface",
                                             provenance="latex"))
            doc.add(cobj)
            # 010 fix round 4 -- every Citation creator mints the stub
            # Reference for its key; this lane (and markdown_source) were the
            # two the original round missed, so a LaTeX-source model had
            # Citations and no References at all until bibsource ran.
            ensure_reference_stub(doc, cobj, bibkey)
            n_cit += 1

    # Algorithms: each is an Algorithm DocObject with AlgorithmStep children
    # (mirroring the MathPix `pdfdrill algorithms` shape, here from LaTeX source).
    n_alg = n_steps = 0
    for a in extract_algorithms(body):
        fi += 1
        alg = DocObject(type="Algorithm", props={
            "number": a["number"], "title": a["title"], "label": a.get("label", ""),
            "page": a.get("page"), "flow_index": fi, "bibkey": bibkey,
            "added_by": "latex"})
        doc.add(alg)
        n_alg += 1
        for s in a["steps"]:
            st = DocObject(type="AlgorithmStep",
                           props={"text": s["text"], "depth": s["depth"],
                                  "bibkey": bibkey, "added_by": "latex"},
                           parent=alg.id)
            doc.add(st)
            alg.children.append(st.id)
            n_steps += 1

    # Environment tracking (used census + custom/theorem-like declarations) —
    # valuable for higher layers (e.g. a LEAN4 theorem/proof export). Computed
    # up front (env_scan) for theorem extraction; stored here.
    doc.meta["environments"] = env_scan

    doc.meta["source_counts"] = {"sections": n_sec, "equations": n_eq,
                                 "paragraphs": n_para, "formulas": n_formula,
                                 "diagrams": n_dia, "tables": n_tab,
                                 "algorithms": n_alg, "algorithm_steps": n_steps,
                                 "theorems": n_thm, "proofs": n_proof,
                                 "abstract": n_abs, "ltx_commands": n_ltx,
                                 "citations": n_cit, "macros": len(macros)}
    return doc


_DEFINERS = ("newcommand", "renewcommand", "providecommand", "DeclareMathOperator", "DeclareRobustCommand")


def _unalias(preamble: str) -> str:
    r"""The preamble with each SHORT NAME for a defining command written out: an author who writes
    `\let\nc\newcommand` (or `\def\nc{\newcommand}`, `\newcommand{\nc}{\newcommand}`) and then `\nc{\PPAD}{...}`
    defines macros no collector saw -- measured: `\PPAD` reached the written .tex and stopped its compile."""
    alias = {}
    for d in _DEFINERS:
        pats = (r"\\let\s*\\([A-Za-z]+)\s*=?\s*\\%s(?![A-Za-z*])" % d,
                r"\\(?:def\s*\\([A-Za-z]+)|newcommand\s*\{?\\([A-Za-z]+)\}?)\s*\{\s*\\%s\s*\}" % d)
        for pat in pats:
            for m in re.finditer(pat, preamble):
                alias[next(g for g in m.groups() if g)] = d
            preamble = re.sub(pat, "", preamble)        # the alias's own definition goes; its uses are written out
    for a, d in alias.items():
        if a not in _DEFINERS:
            preamble = re.sub(r"\\%s(?![A-Za-z])" % a, lambda _m: "\\" + d, preamble)
    return preamble


def author_macros(preamble: str, base_dir: str) -> dict:
    """The preamble's macros, less the ones that REDEFINE a standard command: a preamble that saves `\\left` with
    `\\let\\originalleft\\left` and renews it (a spacing fix) would otherwise have every `\\left(` written as
    `\\mathopen{}\\mathclose\\bgroup\\originalleft(`."""
    macros = collect_macros(_unalias(preamble), base_dir)
    saved = set(re.findall(r"\\let\s*\\[A-Za-z@]+\s*=?\s*\\([A-Za-z@]+)", preamble))
    return {k: v for k, v in macros.items() if k.lstrip("\\") not in saved}


#: an author's link round a symbol, `\hyperref[label]{...}`: the braces stay, the link is no maths
HYPERREF = re.compile(r"\\hyperref\s*\[[^\]]*\]")


def strip_links(latex: str) -> str:
    return HYPERREF.sub("", latex)
