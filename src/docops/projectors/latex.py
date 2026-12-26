"""
LaTeXProjector — project a drilled Document to a compilable `.tex` document.

The LaTeX analog of the Markdown projector: sections → `\\section`/`\\subsection`,
prose paragraphs (their materialized text, inline math kept as `$…$`), display
equations → an `equation` environment carrying the object's `\\label`, tables →
their gold `latex_code` when present (else the raw grid), figures/diagrams noted.

This is the OUTPUT direction. `injectlatex` is the INPUT one (pull the author's
`.tex` source in as gold provenance). `pdfdrill latex` drives this projector.

Deliberately format-faithful, not semantic: it renders what the model holds. For
enriched LaTeX (acronyms/glossary/index, ORKG metadata) see `stex` / `scikgtex`.
"""
from __future__ import annotations

import re
from pathlib import Path

from docmodel.core import Document
from ..base import BaseProjector
from ..conserve import CONTAINER_TYPES as _CONTAINER_TYPES_TUPLE
from .common import flow_ordered_content, equation_label, caption_carries_number
from . import latex_pipeline as _pipe
from . import footnotes as _fn
from . import citations as _cit
from .tiddlywiki import titles_by_id as _titles_by_id
from .tiddlywiki import parse_title as _parse_title

#: 635 — reuse 634/646's container exclusion (`Page` spans its page BY
#: CONSTRUCTION, never by claim) rather than reinventing it: a Page is never
#: a flow content type either (see `common.CONTENT_TYPES`), so it could never
#: have rendered standalone, and counting it as "suppressed" would report an
#: action that never happens.
_CONTAINER_TYPES = frozenset(_CONTAINER_TYPES_TUPLE)

#: The types this projector renders beyond `common.CONTENT_TYPES`, named here
#: because `_render` has a branch for each. See `CONTENT_TYPES` for why the
#: shared set is not widened instead.
_EXTRA_FLOW_TYPES = ("Theorem", "Proof", "Algorithm", "CodeListing")

#: A `\newtheorem{name}` already declared by a preamble, starred or not.
_NEWTHEOREM = re.compile(r"\\newtheorem\*?\s*\{\s*([^}]+?)\s*\}")


def _declared_theorem_envs(preamble: str) -> set:
    r"""The environments a preamble already declares.

    An author's own preamble carries its `\newtheorem` lines, and a second
    declaration of one is not a warning but a compile error ("Command
    \theorem already defined"). The projector therefore declares only what the
    preamble it is actually emitting does not.
    """
    return {m.group(1) for m in _NEWTHEOREM.finditer(preamble or "")}


def _theorem_title(props: dict, env: str) -> str:
    r"""The printed title for a `\newtheorem` this projector has to declare.

    The author's own (`printed_title`) when the reader captured it; otherwise
    the environment name set as a word, which is what `\newtheorem{lemma}`
    would print anyway.
    """
    return (str((props or {}).get("printed_title") or "").strip()
            or env.replace("_", " ").title())


#: 640-a — templates whose target ALSO renders as a standalone block, so a
#: materialised transclusion of it means "printed here, not there". Keyed by
#: template, valued by the object type the title must name.
_TRANSCLUDED_STANDALONE = {
    "FN": "Footnote", "SN": "Sidenote", "PIC": "Picture", "DIA": "Diagram",
    "TAB": "Table", "LI": "ListItem", "PARA": "Paragraph", "ABS": "Abstract",
    "PROOF": "Proof", "TOC": "Toc",
}

#: 635 — the manual TOC headings a `\tableofcontents` supersedes. Dropped by
#: NAME, per the brief: a document with a Toc object does not also print a
#: hand-written "Contents" section holding nothing (or the orphan maths
#: MathPix cut out of a contents line). Measure/List of Figures/List of
#: Tables are NOT separately represented in the model (one flat Toc
#: `entries`/`rows` list, no sub-region boundary — out/635.txt) so there is
#: no evidence to emit `\listoffigures`/`\listoftables` from; their entries
#: stay dropped-and-counted under `toc_region_suppressed` like every other
#: TOC-line fragment.
#:
#: NAME ALONE IS NOT ENOUGH (635 fix round 1 — review finding #2). A caption
#: match with no positional bound would drop a REAL "Contents" section
#: anywhere in the document, not just the wreckage beside this Toc. A
#: wreckage Section must ALSO sit where the wreckage measurably is: on one
#: of the Toc's own pages, or immediately before the Toc's own span start.
#: "Immediately" is a MEASURED bound, not a guess: on penev_A, "List of
#: Figures" precedes the Toc's first TOC-typed anchor by 1 line and
#: "Contents" by 2 — both of which are ALSO on the Toc's own first page (its
#: span is pages 2-3), so the page check alone already catches penev_A's
#: real case; the line-gap check is the stated fallback for a document where
#: the preceding heading's page is missing/None. A Section with this caption
#: that fails BOTH checks is kept and counted (`toc_wreckage_title_kept`).
_TOC_WRECKAGE_TITLES = {"Contents", "List of Figures", "List of Tables"}
_TOC_HEADER_PRECEDE_BOUND = 2

# level → sectioning command (1-indexed; clamped)
_SECTION_CMDS = ["section", "section", "subsection", "subsubsection",
                 "paragraph", "subparagraph"]

_DEFAULT_PREAMBLE = (
    "\\documentclass[11pt]{article}\n"
    # Compiled with XELATEX (see cmd_latex): it is natively UTF-8, so NO
    # inputenc/fontenc — `\\usepackage[utf8]{inputenc}` actively CLASHES with
    # xelatex and the model can carry raw Unicode inputenc/pdflatex would reject.
    # amsmath/symb/fonts + bm (\bm), mathtools, xcolor/url (leaked commands),
    # booktabs/multirow (tables) — the packages a projected paper commonly needs.
    "\\usepackage{amsmath,amssymb,amsfonts,mathtools,bm}\n"
    "\\usepackage{graphicx,booktabs,multirow,longtable,xcolor,url,hyperref}\n"
    # 822 — THE CROP PATH RESOLVES FROM EITHER DIRECTORY. The .tex is
    # written to `<doc>/latex/` and names `report-crops/…`, which is
    # relative to `<doc>/`: pdfdrill's own compile works only because it
    # sets cwd there, and a reader opening the file in its own folder gets
    # a missing graphic. `./` covers the first, `../` the second, so the
    # same file compiles from both and neither path is wrong.
    "\\graphicspath{{./}{../}}\n"
    # 781m — `listings`, for the CodeListing branch. Declared here rather
    # than conditionally: a listing that reaches the .tex without its
    # package does not render badly, it FAILS TO COMPILE, and the preamble
    # is already unconditional for every other type.
    "\\usepackage{listings}\n"
    # MEASURED on BH2's German projection, 2026-11-12: of the 21 xelatex errors
    # left once the cascade was cut, 16 were `Undefined control sequence` for
    # symbols THIS PROJECTOR EMITS and this preamble did not define --
    # \\llbracket/\\rrbracket 14 times (stmaryrd) and \\xlongequal twice
    # (extarrows). They arrive from the reading; a symbol the projection can
    # write and the preamble cannot resolve is not a rendering problem, it is a
    # compile failure. Same reason `listings` above is unconditional.
    #
    # AFTER amssymb on purpose: stmaryrd redefines a few of its glyphs, and the
    # later load is the one that wins.
    "\\usepackage{stmaryrd}\n"
    "\\usepackage{extarrows}\n"
    # T-0156 — A JOURNAL CLASS'S FRONT MATTER, PROVIDED AND NEVER IMPOSED.
    #
    # A paper written for a journal calls its class's own commands, and we
    # typeset in `article`: arxiv.0912.2444 (imsart) writes `\\thankstext`
    # three times, `\\revised` and `\\received` once each, and opens four
    # proofs with `\\begin{pf}`. That is 13 of the eight e-prints' errors —
    # 5 undefined commands, and 8 from the environments, since an undefined
    # `pf` also leaves its `\\end{pf}` to mismatch whatever is open.
    #
    # TYPESETTING IN THE AUTHOR'S CLASS INSTEAD WAS MEASURED AND LOST, and
    # the measurement is in `latex_source.document_addon_preamble`: the
    # author's preamble replacing ours went 241 -> 384, and under `acmart`
    # `width=\\linewidth` divides by zero and 20 crops fail to load. That
    # failure is a property of changing the class at all.
    #
    # `\\providecommand` NEVER OVERRIDES, so a document whose class does
    # define these is untouched — this adds a floor, not a policy. The
    # environments are guarded the same way with `\\@ifundefined`.
    #
    # NOTHING IS DROPPED. An earlier version of this floor swallowed the
    # arguments, losing a funding note and two dates — author content that
    # the content row cannot see. `\\footnotetext` puts the note where a
    # journal puts it, on the title page, and the dates accumulate into
    # `\\date`.
    # AND NOTHING OF THE AUTHOR'S IS DROPPED. These first swallowed their
    # arguments, which lost a funding note and two dates — author content,
    # invisible to the content row, and a loss under rule 4. `article` has
    # its own places for both: a title-page footnote, and the date line.
    # Verified by compiling the construct on its own — 0 errors, and all
    # three strings present in the PDF.
    "\\makeatletter\n"
    "\\providecommand{\\pd@dates}{}\n"
    "\\providecommand{\\pd@adddate}[1]{%\n"
    "  \\ifx\\pd@dates\\@empty \\gdef\\pd@dates{#1}\\else\n"
    "  \\expandafter\\gdef\\expandafter\\pd@dates\\expandafter{\\pd@dates; #1}\\fi\n"
    "  \\date{\\pd@dates}}\n"
    "\\providecommand{\\thankstext}[2]{\\footnotetext{#2}}\n"
    "\\providecommand{\\received}[1]{\\pd@adddate{Received #1}}\n"
    "\\providecommand{\\revised}[1]{\\pd@adddate{revised #1}}\n"
    "\\providecommand{\\corref}[1]{}\n"
    # A DATE IS NOT PLAIN TEXT EITHER. imsart writes
    # `\\received{\\smonth{10} \\syear{2011}}`, so providing `\\received`
    # alone left `\\smonth` and `\\syear` undefined INSIDE it — 6 errors,
    # found only by running the real document. The isolated compile that
    # verified this floor used plain dates and could not see it.
    "\\providecommand{\\smonth}[1]{#1}\n"
    "\\providecommand{\\syear}[1]{#1}\n"
    "\\providecommand{\\sday}[1]{#1}\n"
    "\\makeatother\n"
    "\\makeatletter\n"
    "\\@ifundefined{pf}{\\newenvironment{pf}{\\begin{proof}}{\\end{proof}}}{}\n"
    "\\@ifundefined{pf*}{\\newenvironment{pf*}{\\begin{proof}}{\\end{proof}}}{}\n"
    "\\makeatother\n"
    # T-0156 — A COMMAND THE AUTHOR'S CLASS PROVIDES AND WE DO NOT.
    #
    # `\dvtx` is imsart's spaced colon for "a function from … to …", and
    # arxiv.0912.2444 writes `$H_i\dvtx [q^-]\rightarrow\mathbb{R}$` in its
    # body maths. We keep our own `article`, so it arrived undefined: 16 of
    # that document's errors, every one "Undefined control sequence".
    #
    # THE DEFINITION IS THE CLASS'S OWN, not a guess — arximspdf.cls:1110,
    # copied including the `\mathchoice`, which is what gives the script sizes
    # a wider gap than the text ones:
    #
    #     \def\dvtx{%
    #       \mathchoice{\nobreak\,\colon\relax}%
    #                  {\nobreak\,\colon\relax}%
    #                  {\nobreak\,\colon\;\relax}%
    #                  {\nobreak\,\colon\;\relax}}
    #
    # UNCONDITIONAL AND `\providecommand`, for the reason this preamble gives
    # two entries up: "a symbol the projection can write and the preamble
    # cannot resolve is not a rendering problem, it is a compile failure".
    # `\providecommand` is a no-op where the real class is loaded, so this
    # cannot override an author who has it.
    #
    # NOT A GENERAL RULE, and that was measured before it was written. Taking
    # the bundled class's definition for every command the body uses and the
    # preamble does not define reaches `\begin` 129 times and `\end` 129 on
    # this same document — `\def\begin#1{\@ifundefined{pseudo@#1}...}`,
    # which depends on `\org@begin` the class sets up elsewhere — plus
    # `\section`, `\author` and `\address`. A class REDEFINES the kernel,
    # and lifting that wholesale would replace LaTeX's own commands with
    # fragments of someone else's class. So this is a named entry with a cited
    # line, and it grows one measured entry at a time.
    "\\providecommand{\\dvtx}{\\mathchoice{\\nobreak\\,\\colon\\relax}"
    "{\\nobreak\\,\\colon\\relax}{\\nobreak\\,\\colon\\;\\relax}"
    "{\\nobreak\\,\\colon\\;\\relax}}\n"
)


def _author_list(authors) -> list[str]:
    """The authors as a LIST OF NAMES, whatever the model holds.

    MEASURED on BH2, 2026-11-12: `meta["authors"]` there is the STRING
    "Burkhard Heim", and this projector did `for a in authors`. Iterating a
    string yields CHARACTERS, so every projection of that document carried

        \author{B \and u \and r \and k \and h \and a \and r \and d \and
                \and H \and e \and i \and m}

    — thirteen authors of one letter each on the title page. A string is one
    author; a list is a list; anything else is read as one name if it has a
    useful str() and dropped if it is blank.
    """
    if authors is None:
        return []
    if isinstance(authors, str):
        one = authors.strip()
        return [one] if one else []
    if isinstance(authors, (list, tuple, set)):
        return [str(a).strip() for a in authors if str(a).strip()]
    one = str(authors).strip()
    return [one] if one else []


def _with_addon(base: str, addon: str) -> str:
    """`base` with the author's packages and macros after it, if there are any.

    AFTER, not before: a `\\usepackage` that redefines one of the default's
    symbols must be the later load to win, which is the same reason
    `_DEFAULT_PREAMBLE` puts `stmaryrd` after `amssymb`.
    """
    return base if not addon else base.rstrip() + "\n" + addon + "\n"


#: T-0156 — THE PREAMBLE LOADS WHAT THE BODY ACTUALLY USES.
#:
#: Each entry is a command this projector can emit and the package that
#: defines it. The table is read against the .tex JUST WRITTEN, so a command
#: first emitted next month brings its package with it instead of waiting for
#: someone to notice an "Undefined control sequence" and lengthen a list.
#:
#: Measured on the eight T-0156 e-prints: of 146 xelatex errors, 74 were
#: `Undefined control sequence`, and 33 of those were commands in the body
#: that the fixed preamble did not provide — `\rowcolor` 19, `\unitfrac` 12,
#: `\unit` 2. `xcolor` WAS loaded; `\rowcolor` comes from `colortbl`, which
#: arrives with `\usepackage[table]{xcolor}`, so the package was right and
#: the OPTION was missing.
#:
#: An unknown command stays an error. This resolves what it knows and hides
#: nothing: a command with no entry reaches xelatex exactly as before.
_BODY_PACKAGES: "tuple" = (
    # command(s)                     what to add              replaces
    ((r"\rowcolor", r"\cellcolor", r"\columncolor"),
     "\\usepackage[table]{xcolor}", "xcolor"),
    ((r"\unitfrac", r"\unitone", r"\unit"),
     "\\usepackage{units}", None),
    # the packages an author's tabular uses (T-0214, `mergesource`); measured on 19 merged pages, each
    # missing one was an xelatex error
    ((r"\begin{tabular}",), "\\usepackage{array}", None),          # m{} and p{} columns, >{} specs
    ((r"\makecell", r"\Xhline", r"\Xcline", r"\thead"), "\\usepackage{makecell}", None),
    ((r"\begin{tabularx}",), "\\usepackage{tabularx}", None),
    ((r"\begin{tabulary}",), "\\usepackage{tabulary}", None),
    ((r"\diagbox",), "\\usepackage{diagbox}", None),
    ((r"\hdashline", r"\cdashline"), "\\usepackage{arydshln}", None),
    ((r"\arrayrulecolor",), "\\usepackage[table]{xcolor}", "xcolor"),
    ((r"\CheckmarkBold", r"\Checkmark", r"\XSolidBrush", r"\XSolidBold", r"\XSolid"),
     "\\usepackage{bbding}", None),
    ((r"\mathscr",), "\\usepackage{mathrsfs}", None),
    # MathPix's own figure and table LaTeX assumes these (its document template loads them): a reading's
    # `\captionsetup{labelformat=empty}` and `\includegraphics[max width=\textwidth]` reached xelatex as
    # "Undefined control sequence" and "keyval Error: max width undefined" (3 of the 16 MathPix readings
    # refused over docmodel-d3's 250 library files)
    ((r"\captionsetup",), "\\usepackage{caption}", None),
    # MathPix writes conditional independence as `\Perp` (txfonts' name), which no loaded package defines
    ((r"\Perp",), "\\providecommand{\\Perp}{\\mathrel{\\perp\\mkern-10mu\\perp}}", None),
    ((r"max width", r"max height", r"max totalheight"), "\\usepackage[export]{adjustbox}", None),
    ((r"\EuScript",), "\\usepackage{euscript}", None),
    ((r"\xspace",), "\\usepackage{xspace}", None),
    # upright Greek as the page sets it (`\upeta`, texmap.upright_greek; the coordinator's ruling 323dfc80)
    (tuple("\\up" + n for n in ("alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota",
                                 "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi",
                                 "chi", "psi", "omega", "varepsilon", "vartheta", "varpi", "varrho", "varsigma",
                                 "varphi")),
     "\\usepackage{upgreek}", None),
    # mathabx's own symbols. The glyph reader names a mathabx glyph by the package's table (texmap.MATHABX), and
    # 255 of its 553 names are defined by nothing above: `\varleq` in a reading reached xelatex as "Undefined control
    # sequence". The list is those 255, measured by `\ifdefined` against _DEFAULT_PREAMBLE; mathabx loads after
    # that preamble with no error.
    (tuple("\\" + n for n in """
        Aries Asterisk Bumpedeq Cancer Capricornus DashV Dashv Earth Gemini Jupiter Leo Libra Mars Mercury
        Neptune Pluto Sagittarius Saturn Scorpio Sun Taurus Uranus VDash Venus Virgo barin barleftharpoon
        barrightharpoon bigboldZ bigboxasterisk bigboxbackslash bigboxbot bigboxcirc bigboxcoasterisk
        bigboxdiv bigboxdot bigboxleft bigboxminus bigboxplus bigboxright bigboxslash bigboxtimes bigboxtop
        bigboxtriangleup bigboxvoid bigcomplementop bigcurt bigoasterisk bigobackslash bigobot bigocirc
        bigocoasterisk bigodiv bigoleft bigominus bigoright bigoslash bigotop bigotriangleup bigovoid
        bigplus bigsquplus bigtruc bigvarstar blackdiamond blacktriangleup boldZ boldcap boldcomplement
        boldcup botdoteq boxasterisk boxbackslash boxbot boxcirc boxcoasterisk boxdiv boxleft boxright
        boxtop boxtriangleup boxvoid bracemd bracemu bracexd bracexu bumpedeq circplus coAsterisk coasterisk
        convolution corresponds curvearrowbotleft curvearrowbotleftright curvearrowbotright
        curvearrowleftright dashV dashVv degree diameter divdot divides dlsh dotdiv dotseq dottimes
        downdownharpoons downtouparrow downuparrows downupharpoons drsh eqbumped fourth fullmoon ggcurly
        hash iiintop iintop lcorners ldbrack leftbarharpoon leftleftharpoons leftmoon leftrightharpoon
        leftsquigarrow lefttorightarrow lfilet llcurly looparrowdownleft looparrowdownright nDashV nDashv
        nSubset nSupset nVvash napprox ncurlyeqprec ncurlyeqsucc ndashV ndashVv ndashv neqslantgtr
        neqslantless newmoon ngtrapprox ngtrsim nlessapprox nlesssim notasymp notbot notdivides notequiv
        notowner notpreceqq notsign notsucceqq nottop nprecapprox npreccurlyeq nprecsim nsimeq nsqSubset
        nsqSupset nsqsubset nsqsubseteq nsqsubseteqq nsqsupset nsqsupseteq nsqsupseteqq nsubset nsuccapprox
        nsucccurlyeq nsuccsim nsupset nvargeq nvarleq oasterisk obackslash obot ocirc ocoasterisk odiv
        oiintop oleft oright otop otriangleup ovoid ownsbar partialslash pluscirc preceqq precneq
        precvertneqq rcorners rdbrack rfilet rightbarharpoon rightleftharpoon rightmoon rightrightharpoons
        righttoleftarrow ring rip second smallcoprod smallprod smallsum smalltriangledown smalltriangleleft
        smalltriangleright smalltriangleup sprod sqSubset sqSupset sqbullet sqdoublecap sqdoublecup
        sqsubseteqq sqsubsetneq sqsubsetneqq sqsupseteqq sqsupsetneq sqsupsetneqq squplus ssum succeqq
        succneq succvertneqq thickvert third topdoteq udot updownarrows updownharpoons uptodownarrow
        upupharpoons varEarth vargeq varhash varleq varnotin varnotowner varnotsign varsqsubsetneq
        varsqsubsetneqq varsqsupsetneq varsqsupsetneqq varstar veedoublebar vvvert widearrow widebar
        widecheck wideparen
        """.split()),
     "\\usepackage{mathabx}", None),
)


def _packages_the_body_needs(tex: str) -> str:
    r"""Add the packages the emitted body's own commands require.

    `replaces` names a package already in the preamble that this line
    supersedes — `\usepackage[table]{xcolor}` must REPLACE a plain
    `xcolor`, because loading it twice with different options is an
    "Option clash" rather than a no-op, and that is a worse error than
    the one being fixed.
    """
    import re as _re
    at = tex.find("\\begin{document}")
    if at < 0:
        return tex
    head, body = tex[:at], tex[at:]
    for cmds, line, replaces in _BODY_PACKAGES:
        # a command the head already names is the author's own (`\newcommand{\ring}`), not the package's
        if not any(_re.search(_re.escape(c) + r"(?![A-Za-z])", body)
                   and not _re.search(_re.escape(c) + r"(?![A-Za-z])", head) for c in cmds):
            continue
        if line in head:
            continue
        if replaces:
            # IN PLACE, NOT AT THE END. The head is not only a package block:
            # it carries the author's own `\definecolor`, `\newcommand` and
            # the rest, and a package appended after them loads too late.
            # Measured on 2507.21892v1, which defines eight colours in its
            # preamble: appending `\usepackage[table]{xcolor}` at the end of
            # the head moved xcolor BELOW `\definecolor{R1-Searcher}{HTML}
            # {4DA5D9}` and took that document from 19 errors to 133.
            pat = _re.compile(r"(\\usepackage(?:\[[^\]]*\])?\{)([^}]*)(\})")
            placed = False

            def _swap(m):
                nonlocal placed
                if placed:
                    return m.group(0)
                names = [n.strip() for n in m.group(2).split(",")]
                if replaces not in names:
                    return m.group(0)
                placed = True
                keep = [n for n in names if n != replaces]
                rest = (m.group(1) + ",".join(keep) + m.group(3) + "\n") if keep else ""
                return rest + line           # the option-bearing load, in place

            head = pat.sub(_swap, head, count=0)
            if placed:
                continue                      # already inserted where it belongs
        head = head.rstrip("\n") + "\n" + line + "\n"
    return head + body


def _escape_text(s: str) -> str:
    """Escape the LaTeX specials in a caption/title/author. IDEMPOTENT (`(?<!\\\\)`):
    an already-escaped `C\\#` from the source is NOT doubled into `C\\\\#` (which is
    a line break + a bare `#` → error). `$`, `\\`, `{`, `}`, `^` are left alone so
    inline math / already-LaTeX spans the model carries survive."""
    s = re.sub(r"(?<!\\)&", r"\\&", s)
    s = re.sub(r"(?<!\\)%", r"\\%", s)
    s = re.sub(r"(?<!\\)#", r"\\#", s)
    s = re.sub(r"(?<!\\)_", r"\\_", s)
    s = re.sub(r"(?<!\\)~", r"\\textasciitilde{}", s)
    return s


#: A LaTeX environment inside a table cell. Measured: 2,107 of 555,053 corpus
#: cells (0.38%) carry one — usually `lstlisting`, which cannot appear in a
#: tabular cell at all without an `lrbox` (MathPix wraps them exactly so).
#: An environment inside a table cell, WITH its optional argument and any
#: column spec. 822 — matching only `\begin{env}` left those behind: a cell
#: holding `\begin{tabular}[t]{l}…\end{tabular}` unwrapped to `[t]{l} …`, and
#: `[t]{l}` in a cell is four characters of literal noise at best.
_CELL_ENV = re.compile(
    r"\\begin\{([A-Za-z*]+)\}\s*(?:\[[^\]]*\])?\s*(?:\{[^{}]*\})?"
    r"(.*?)\\end\{\1\}", re.S)


#: A `\begin{env}` or `\end{env}` left over after the balanced pairs are
#: unwrapped — one whose partner is in another cell, or absent.
_UNPAIRED_ENV = re.compile(
    r"\\(?:begin|end)\{[A-Za-z*]+\}\s*(?:\[[^\]]*\])?\s*(?:\{[^{}]*\})?")


_CELL_DISPLAY = re.compile(r"\\\[(.*?)\\\]|\$\$(.*?)\$\$", re.S)
_CELL_MATH = re.compile(r"(\\\(.*?\\\)|(?<!\\)\$[^$]+?(?<!\\)\$)", re.S)


def _outside_math(t: str, f) -> str:
    """`f` applied to the parts of `t` that are not inline mathematics."""
    parts = _CELL_MATH.split(t)
    return "".join(f(p) if i % 2 == 0 else p for i, p in enumerate(parts))


def _cell_tex(text: str) -> str:
    r"""One table cell's LaTeX.

    Three things a cell must survive, each measured over 555,053 corpus cells:

    * MATHEMATICS — 24.5% of cells contain `\(…\)` or `$…$`. `_escape_text`
      leaves `$ \ { } ^` alone for exactly this reason, so the maths passes
      through and the specials that would break a tabular (`& % # _ ~`) do not.
    * A BARE `&` — 0.32% of cells. Unescaped it is a column separator, so the
      row silently gains a column and the table stops compiling. `_escape_text`
      escapes it.
    * A `\\` — 0.37% of cells. Inside a cell it is a ROW break, so one cell
      would split the row in two. It becomes a space: a line break inside a cell
      needs a `p{}` column and `\newline`, and guessing which cell wanted one is
      how a table gains rows the document does not have.

    An ENVIRONMENT (0.38%) is unwrapped to its contents. `lstlisting` in a
    tabular cell requires an `lrbox` saved before the table begins — real, and
    not this change: unwrapping keeps the words, which beats losing the cell or
    failing the compile.
    """
    t = (text or "").strip()
    if not t:
        return ""
    # A DISPLAY IN A CELL is set inline, and its mathematics is left alone.
    # MathPix puts a whole `\[ \begin{aligned} & ... \\ & ... \end{aligned} \]`
    # in one cell; unwrapping the `aligned` below and turning its `\\` into a
    # space left its `&` loose in the tabular ("Missing $ inserted", a MathPix
    # reading over docmodel-d3's 250 files). Inside `\(...\)` the `aligned`
    # keeps its own `&` and `\\`, which a tabular cell accepts.
    t = _CELL_DISPLAY.sub(lambda m: "\\(\\displaystyle " + (m.group(1) or m.group(2)).strip() + "\\)", t)
    t = _outside_math(t, lambda s: _CELL_ENV.sub(lambda m: m.group(2).strip(), s))
    # AN ENVIRONMENT THE CELL CANNOT CLOSE MUST NOT BE EMITTED. The pair above
    # unwraps a balanced one; what is left is a `\begin` whose `\end` is in
    # another cell or nowhere. Inside a tabular that is catastrophic rather than
    # untidy: an unterminated `\begin{lstlisting}` swallows every following `&`
    # and `\\`, so the table stops being a table. Measured on 2605.23109 — one
    # such cell produced 51 `Missing }` and 49 `Missing \cr`, 100 of the file's
    # 119 remaining errors, and the damage surfaced 500 lines later.
    #
    # A `lstlisting` in a tabular cell needs an `lrbox` saved before the table
    # begins (which is what MathPix emits); that is real work and not this
    # change. Keeping the words and dropping the wrapper loses the monospacing
    # and keeps the document.
    t = _outside_math(t, lambda s: _UNPAIRED_ENV.sub(" ", s))
    # `\item` outside a list environment is an error, and unwrapping an
    # `itemize`/`description` above leaves its items behind. Measured on
    # 2605.23109: `\item[] \(…\) \item[] \(…\)` inside a longtable cell.
    t = re.sub(r"\\item\s*(?:\[[^\]]*\])?\s*", " ", t)
    # A MARKDOWN IMAGE is not LaTeX. MathPix writes `![](https://cdn.mathpix
    # .com/…)` inside a cell's text, and `\includegraphics` cannot take a URL at
    # all — xelatex needs a local file, so emitting it fails the whole compile
    # whether or not the URL resolves (and a `cdn_url` expires: 2026-09-27, 500
    # for a months-old conversion and 200 for two recent ones). Leaving it
    # verbatim prints the URL as prose. The words around it are kept; the link is
    # dropped, and the image is still in the document as the Table's own crop.
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", t)
    # 822 — OUTSIDE MATH ONLY, and through the ONE prose escaper. This called
    # `_escape_text`, which escapes `_` wherever it stands — and 24.5% of
    # corpus cells contain mathematics, so `\(\mathbb{I}_{R Y W}^{*}\)` came
    # out with `\_`: a literal underscore where a subscript belonged, wrong
    # silently rather than broken loudly. A second escaper was written here
    # first and deleted: `escape_prose_specials` already splits on math spans
    # and is where the rule belongs.
    t = _pipe.escape_prose_specials(t)
    t = _outside_math(t, lambda s: re.sub(r"\\\\", " ", s))   # a row break inside a cell
    t = re.sub(r"\s*\n\s*", " ", t)
    return _balance_braces(t.strip())


#: list markup MathPix wraps a footnote or a margin note in, and the `\\` it starts one with
_NOTE_LIST = re.compile(r"\\(?:begin|end)\{(?:itemize|enumerate)\}|\\item\s*\[\s*\]")
_NOTE_LEAD_BREAK = re.compile(r"^(?:\s*\\\\(?:\[[^\]]*\])?)+\s*")


def _note_body(body: str) -> str:
    """A footnote's or margin note's body without the list it came in.

    `\\footnotetext{ \\begin{itemize} \\item[] \\({ }^{7}\\) For ...}` -- the
    list was closed outside the note, or never: "Extra }, or forgotten
    \\endgroup"; `\\marginpar{\\footnotesize \\\\ ...}`: "There's no line here
    to end" (two MathPix readings over docmodel-d3's 250 files). A note is one
    paragraph, so neither the list nor a leading line break has a place in it."""
    body = _NOTE_LIST.sub(" ", body)
    return re.sub(r"[ \t]{2,}", " ", _NOTE_LEAD_BREAK.sub("", body)).strip()


def _balance_braces(s: str) -> str:
    """Contain a runaway brace to THIS block — the brace analogue of
    `latex_pipeline.balance_math`, and needed for the same reason.

    MEASURED, not defensive: 1 penev_A and 4 penev_B Paragraphs carry a
    `\\footnotetext{` that MathPix left in the prose of a line the paragraph
    ALSO claims (646's Footnote+Paragraph doubly-claimed class), and one of
    penev_B's is never closed. Emitted verbatim it swallows the rest of the
    file: 'File ended while scanning use of \\@footnotetext', Emergency stop,
    and every page after it is simply absent from the PDF. 0 Footnote BODIES
    are unbalanced on either document — the runaway is in prose."""
    # a brace is escaped after an ODD run of backslashes: in `\\\\{}` the
    # `\\\\` is a row break and the `{` is real (a pdfreader reading: dropping
    # the `}` the miscount called unmatched left that `{` open)
    opens = len(re.findall(r"(?<!\\)(?:\\\\)*\{", s))
    closes = len(re.findall(r"(?<!\\)(?:\\\\)*\}", s))
    if opens > closes:
        return s + "}" * (opens - closes)
    if closes > opens:
        # DROP the close that matches nothing, rather than open a group before
        # the block: a footnote MathPix opened with `\\footnotetext{` three
        # Paragraphs earlier ends here as `it. \\end{itemize} }`, and a `{`
        # in front opened a group across `\\end{itemize}` ("Missing }
        # inserted", a MathPix reading over docmodel-d3's 250 files)
        out, depth, run = [], 0, 0
        for c in s:
            if c in "{}" and run % 2:
                out.append(c); run = 0; continue
            run = run + 1 if c == "\\" else 0
            if c == "{":
                depth += 1
            elif c == "}":
                if depth == 0:
                    continue
                depth -= 1
            out.append(c)
        return "".join(out)
    return s



#: A Diagram's `latex_code` that draws: an environment, or a TikZ / pgfplots command written without one.
_DRAWING = re.compile(r"\\begin\{|\\(?:draw|node|path|fill|filldraw|shade|coordinate|addplot|foreach|matrix)\b")

class LaTeXProjector(BaseProjector):

    def output_extension(self) -> str:
        return ".tex"

    def project(self, doc: Document) -> str:
        meta = doc.meta
        self._prepare(doc)

        # Render the BODY first: it decides which graphics packages the preamble
        # must load (a Diagram's `tikzpicture` / `\addplot` in a table).
        items = [o for o in flow_ordered_content(doc, types=_EXTRA_FLOW_TYPES)
                 if o.id not in self._skip_ids]
        body_blocks = self._render_flow(items)
        body_text = "\n".join(body_blocks)
        # T-0156 — a reference is a command when its target exists in THIS
        # projection and text otherwise. Decided here because the emitted
        # label set does not exist until the body is rendered (seven `\label`
        # sites, no central set). See `_pipe.resolve_xrefs`.
        # ONE BODY FROM HERE ON. `body_text` was a derived copy, read only to
        # decide the preamble; the body WRITTEN was `body_blocks`. Resolving
        # the copy promoted 93 references on arxiv.0912.2444 and the .tex
        # still carried 9 — the counts said it worked and the output said it
        # had not. Appending `body_text` below is byte-identical while
        # `resolve_xrefs` changes nothing, because `out` is joined with the
        # same "\n" that built it.
        body_text, self._xref_counts = _pipe.resolve_xrefs(doc, body_text)
        # a bracket the bibliography never filled is the page's bracket, not a
        # citation (author initials "[BC]"); see `_pipe.not_cited_keys`
        body_text = _pipe.uncite(body_text, _pipe.not_cited_keys(doc))
        body_text = _pipe.guard_rule_brackets(body_text)
        body_text = _pipe.guard_floats(body_text)
        body_text = _pipe.guard_aligned_lead(body_text)

        preamble = self._doc_preamble(meta)
        # mathtools only for a body that uses it. Loaded always, it turned
        # every `equation` holding an `aligned` with a leading `&` and a
        # `\label` into "Missing control sequence inserted" at the next
        # `\cdots`/`\exp`/`\log` (TeX Live 2026, mathtools v1.31): 10 of the
        # 40 pdfreader readings xelatex refused over docmodel-d3's 250.
        # (the formulas themselves may sit in the transclusion array)
        # bm likewise, only for a body that writes `\bm`: loaded always, its
        # `\boldsymbol` broke amsmath's on `\boldsymbol{\operatorname{Re}}`
        # ("Improper alphabetic constant", 2 of the 16 MathPix readings
        # refused over docmodel-d3's 250 files; amsmath's own compiles it)
        _math_text = body_text + "\n" + (self._formula_preamble or "")
        _pk = ["amsmath", "amssymb", "amsfonts"]
        if _pipe.uses_mathtools(_math_text):
            _pk.append("mathtools")
        if re.search(r"\\bm(?![A-Za-z])", _math_text):
            _pk.append("bm")
        preamble = preamble.replace(
            "\\usepackage{amsmath,amssymb,amsfonts,mathtools,bm}",
            "\\usepackage{" + ",".join(_pk) + "}", 1)
        # T-0156 — the author's figures live with the author's source, and a
        # missing image is FATAL under xelatex (xdvipdfmx aborts and xetex
        # dies of the broken pipe). See `_pipe.add_source_graphicspath`.
        # the folder the .tex is written beside: `crops_dir`'s parent is
        # `sc.blob_dir`, which is exactly that folder.
        _crops = self.params.get("crops_dir")
        _doc_dir = Path(str(_crops)).parent if _crops else None
        preamble = _pipe.add_source_graphicspath(preamble, meta, _doc_dir)
        out: list[str] = [preamble.rstrip()]
        # 893b — the theorem environments the body used. Same standard the
        # preamble already holds `listings` to: a block that reaches the .tex
        # without its declaration does not render badly, it FAILS TO COMPILE.
        thm = self._theorem_preamble(doc)
        if thm:
            out += ["% theorem environments carried from the source:", thm]
        # graphics setup (tikz/pgfplots/definecolor/…) the body needs but the
        # default preamble lacks — pulled from the source's captured preamble.
        gfx = _pipe.graphics_preamble(doc, body_text)
        if gfx:
            out += ["% graphics setup (tikz/pgfplots) carried from the source:", gfx]
        # T-0156 — and a package the AUTHOR loaded whose commands the body
        # still emits. Same body-first order and the same standard: a command
        # the projection writes and the preamble cannot resolve is a compile
        # failure. See `_AUTHOR_PACKAGES` for what is in it and why `cleveref`
        # is not.
        apkg = _pipe.author_package_preamble(doc, body_text)
        if apkg:
            out += ["% packages the author loaded that the body still uses:",
                    apkg]
        # T-0156 — the review's comments, if the body carries any. Same
        # body-first order and the same reason: only the body knows.
        todo = _pipe.todo_preamble(body_text)
        if todo:
            out += ["% the review's comments:", todo]
        out.append("")
        if self._formula_preamble:                # the formula ARRAY (readarray)
            out += ["% formula transclusion array (filecontents + readarray):",
                    self._formula_preamble, ""]

        title = meta.get("title") or self._leaked_title(doc)
        authors = _author_list(meta.get("authors"))
        if title:
            out.append(f"\\title{{{_escape_text(str(title))}}}")
        if authors:
            names = " \\and ".join(_escape_text(a) for a in authors)
            out.append(f"\\author{{{names}}}")
        out.append("\\begin{document}")
        if title:
            out.append("\\maketitle")
        out.append("")

        # STAGE 3: the Acronyms list (front matter)
        gloss = _pipe.glossary_block(self._acronyms)
        if gloss:
            out += [gloss, ""]

        out.append(body_text)

        # STAGE 2: bibliography — printed `\bibitem`s from the model's References.
        bib = _pipe.bibliography_block(doc)
        if bib:
            out.append(bib)
            out.append("")

        out.append("\\end{document}")
        return _packages_the_body_needs("\n".join(out).rstrip() + "\n")

    # ── shared setup + rendering (reused by the beamer projector) ────────────

    def _prepare(self, doc: Document) -> None:
        """Set up the pipeline state used by the content renderers: the
        transclusion ARRAY (`{{id||FO}}`→`\\Expr{i}`), the citation reference map
        (`[N]`→`\\cite`), and the References-section skip set."""
        key = str(doc.meta.get("bibkey") or "DOC")
        # Anchor the SHALLOWEST section to `\section` (level 1), exactly like the
        # fractal-index TOC. A paper whose top sections are level 2 (no `\section`
        # in the model) would otherwise render `\subsection{Introduction}` →
        # numbered 0.1; the shift makes it `\section{Introduction}` → 1.
        levels = [int(o.props.get("level", 1) or 1)
                  for o in doc.objects.values() if o.type == "Section"]
        self._level_shift = (min(levels) - 1) if levels else 0
        # the title the preamble prints: its leaked `\title{…}` in the body is
        # the one frontmatter argument `clean_prose` drops rather than keeps
        self._doc_title = doc.meta.get("title") or self._leaked_title(doc)
        # the object list the figure numbering and label-uniqueness check read
        self._all_objects = list(doc.objects.values())
        self._by_object_id = {o.id: o for o in self._all_objects}
        # Which theorem environments the BODY turns out to use, and whether it
        # needs amsthm. Filled while rendering and read by `_theorem_preamble`
        # afterwards — the same body-first order the graphics packages use (see
        # `project`), because only the body knows what it emitted.
        self._theorem_envs: dict[str, str] = {}
        self._needs_amsthm = False
        self._fig_ords = None
        self._refnum_counts = None
        self._order, self._title_index = _pipe.formula_array(doc)
        if not self.params.get("transclude", True):
            # No references, so no array: a `filecontents` block naming formulas
            # nothing cites is 5,000 lines of preamble for nothing.
            self._title_index, self._formula_preamble = {}, ""
        else:
            self._formula_preamble = _pipe.formula_preamble(
                self._order, f"{key}.formulas.dat")
        self._ref_map = _pipe.reference_map(doc)
        self._skip_ids = _pipe.reference_section_ids(doc) if self._ref_map else set()
        # 638 — pair every running-text footnote MARKER with its Footnote body.
        # A body that a marker takes is printed by that marker's paragraph
        # (`\footnotetext[n]{…}`), so it must not ALSO be emitted standalone.
        self._footnotes = _fn.resolve(doc)
        # 642 — every in-text Citation back into the running text as `\cite`,
        # by GROUP, through the same `docops.citation_spans` the TiddlyWiki
        # projector reads. Resolved once here so `_cite` is a lookup.
        self._citations = _cit.resolve(doc)
        self._doc_objects = doc.objects
        self._skip_ids = set(self._skip_ids) | set(self._footnotes.used)
        # 637 — the maths a footnote body already prints. MathPix extracts the
        # maths INSIDE a footnote body as its own Formula on the body's line, so
        # the projection printed it inside the `\footnotetext{…}` AND again as a
        # standalone `$…$` block. Only a Formula whose latex the body actually
        # carries is folded; see `footnotes.body_math_ids` for why 'inside a
        # body' alone would be loss.
        self._skip_ids |= set(self._footnotes.body_math)
        # and the inline maths a paragraph already prints in its sentence (`footnotes.prose_math_ids`)
        self._skip_ids |= _fn.prose_math_ids(doc)
        # 640-a — the MATERIALISED lane. After `clean`, a paragraph's prose is
        # the TiddlyWiki projection, so its footnote markers and citations are
        # `{{<title>||FN}}` / `{{<title>||CIT}}` rather than raw LaTeX. Build
        # the title→object index ONCE (from the tiddler projector's own
        # numbering, not a second copy of it) and a handler per template.
        self._by_title = {}
        try:
            for oid, t in _titles_by_id(doc, key).items():
                obj = doc.objects.get(oid)
                if obj is not None:
                    self._by_title[t] = obj
        except Exception:                                 # noqa: BLE001
            self._by_title = {}
        self._template_counts: dict[str, int] = {}
        self._notes_emitted: set = set()
        self._tpl_handlers = self._template_handlers()
        self._pending_notes: list[str] = []
        self._in_footnote_body = False
        self._tpl_depth = 0
        # An object a materialised marker TRANSCLUDES is printed by the block
        # that carries the marker, so it must not ALSO be emitted standalone.
        # Pre-computed here and not while rendering: `_skip_ids` is read ONCE,
        # before the first block, so an in-render `add` would come too late for
        # anything earlier in the flow and would silently double-print it.
        # Only the templates whose handler is guaranteed to render (the object
        # exists, of the right type) are pre-skipped — skipping an object whose
        # handler then returns None would DROP it.
        for obj in doc.objects.values():
            if obj.type not in _fn.RUNNING_TEXT_TYPES:
                continue
            text = _fn.object_text(obj)
            for tpl, want in _TRANSCLUDED_STANDALONE.items():
                for t in _pipe.marker_titles(text, tpl):
                    o = self._by_title.get(t)
                    if o is not None and o.type == want and o.id != obj.id:
                        self._skip_ids.add(o.id)
        # 635 — the table of contents as a COMMAND, not as its wreckage. A Toc
        # object (`docmodel.modules.toc.TocProcessor`) is `derived: True`
        # (262: every entry duplicates a `section_header` elsewhere in the
        # document); `_render`'s "Toc" branch emits `\tableofcontents` from it
        # once, at its own flow position. What has to leave the projection is
        # (a) the wreckage Section objects titled Contents / List of Figures /
        # List of Tables, BOUNDED to where the wreckage measurably is (see
        # `_TOC_WRECKAGE_TITLES`'s docstring — NAME ALONE is not a bound; a
        # real "Contents" section on some other page is KEPT and counted
        # under `toc_wreckage_title_kept`) — and (b) every OTHER object whose
        # FLOW realization (the one `document_flow.DocumentFlowProcessor`
        # places it by: `[r for r in obj.realizations if r.stream ==
        # LINES_STREAM and r.start is not None][0]`) lies on a line the Toc's
        # own realization spans.
        #
        # (b) is NOT 634/646's block/inline "claim" rule — that rule exists
        # to stop a Formula NESTED inside a paragraph's line from looking
        # like a second consumption of that line, which is a question about
        # the INPUT side. Here the question is the OUTPUT side: does this
        # object print standalone in the flow at all? And it measurably
        # does — penev_A's 23 orphan `$T=15$`-shaped Formulas carry ONLY
        # inline (sub-anchor) realizations on their TOC lines (no Paragraph
        # claims a TOC line to transclude them FROM), so under the
        # block-only rule they were never caught and kept printing (out/635
        # first run).
        #
        # (b) is bound to the FLOW realization specifically, not "any
        # realization touches" — 635 fix round 1, review finding #3:
        # `FormulaProcessor` dedupes identical LaTeX into ONE object carrying
        # SEVERAL realizations (penev_A's "T=87" is one object realized six
        # times across the document), so an object whose flow position is a
        # real body occurrence but which ALSO happens to repeat inside the
        # TOC text must be suppressed, and one whose flow position IS the TOC
        # occurrence but which also recurs in real prose elsewhere must not
        # be kept-and-silent either — its only STANDALONE rendering slot
        # (flow_index is one property, one slot) is the TOC one, so keeping
        # it there would still print the wreckage. Checked on penev_A: every
        # object touching the Toc's span at all has its FLOW realization
        # inside the span too (0 counterexamples) — this task's real corpus
        # exercises the "suppress" arm; a fixture below exercises the "keep,
        # a secondary realization only" arm, counted under
        # `toc_fragment_shared` rather than silently ignored.
        #
        # CONTAINER_TYPES (`Page`, 634/646's own exclusion) are skipped: a
        # Page's realization spans its whole page BY CONSTRUCTION, not by
        # claim, and it is not a flow content type in the first place — never
        # rendered standalone regardless, so counting it as "suppressed"
        # would report an action that never happens (rule 11).
        #
        # Gated on a Toc actually existing: with none, nothing here fires, and
        # a Section that happens to be titled "Contents" is left exactly as
        # the model states it (there is no `\tableofcontents` to justify
        # dropping it).
        self._toc_region_suppressed: dict[str, int] = {}
        self._toc_wreckage_title_kept: dict[str, int] = {}
        self._toc_fragment_shared: dict[str, int] = {}
        self._toc_emitted = False
        tocs = doc.objects_of_type("Toc")
        if tocs:
            lines_stream = doc.streams.get("mathpix_lines")
            toc_span: set = set()
            toc_pages: set = set()
            toc_start_idx = None
            if lines_stream is not None:
                for toc in tocs:
                    for r in toc.realizations:
                        if r.stream != "mathpix_lines" or r.role != "surface" \
                                or r.start is None:
                            continue
                        end = r.end if r.end is not None else r.start
                        try:
                            span = lines_stream.slice_anchors(r.start, end)
                        except KeyError:
                            continue
                        toc_span.update(a.id for a in span)
                        toc_pages.update(lines_stream.payload[a].get("_page")
                                         for a in span
                                         if lines_stream.payload[a].get("_page")
                                         is not None)
                        i0 = lines_stream.index_of(r.start)
                        i1 = lines_stream.index_of(end)
                        lo = min(i0, i1)
                        toc_start_idx = lo if toc_start_idx is None \
                            else min(toc_start_idx, lo)

            def _touches(r) -> bool:
                if r.stream != "mathpix_lines" or r.role != "surface" \
                        or r.start is None:
                    return False
                end = r.end if r.end is not None else r.start
                try:
                    return any(a.id in toc_span
                              for a in lines_stream.slice_anchors(r.start, end))
                except KeyError:
                    return False

            for obj in doc.objects.values():
                if obj.id in self._skip_ids or obj.type == "Toc" \
                        or obj.type in _CONTAINER_TYPES:
                    continue
                cap = str(obj.props.get("caption") or "").strip()
                if obj.type == "Section" and cap in _TOC_WRECKAGE_TITLES:
                    sec_r = next((r for r in obj.realizations
                                 if r.stream == "mathpix_lines"
                                 and r.role == "surface" and r.start is not None),
                                None)
                    on_toc_pages = False
                    precedes = False
                    if sec_r is not None and lines_stream is not None:
                        pg = lines_stream.payload[sec_r.start].get("_page")
                        on_toc_pages = pg is not None and pg in toc_pages
                        if toc_start_idx is not None:
                            idx = lines_stream.index_of(sec_r.start)
                            gap = toc_start_idx - idx
                            precedes = 0 <= gap <= _TOC_HEADER_PRECEDE_BOUND
                    if on_toc_pages or precedes:
                        self._skip_ids.add(obj.id)
                        self._toc_region_suppressed[obj.type] = \
                            self._toc_region_suppressed.get(obj.type, 0) + 1
                    else:
                        self._toc_wreckage_title_kept[obj.type] = \
                            self._toc_wreckage_title_kept.get(obj.type, 0) + 1
                    continue
                if not toc_span:
                    continue
                flow_r = next((r for r in obj.realizations
                              if r.stream == "mathpix_lines" and r.start is not None),
                             None)
                if flow_r is not None and _touches(flow_r):
                    self._skip_ids.add(obj.id)
                    self._toc_region_suppressed[obj.type] = \
                        self._toc_region_suppressed.get(obj.type, 0) + 1
                elif any(_touches(r) for r in obj.realizations if r is not flow_r):
                    self._toc_fragment_shared[obj.type] = \
                        self._toc_fragment_shared.get(obj.type, 0) + 1
        # 676 (review B5) — THE SAME SUPPRESSION, GENERALISED BEYOND THE TOC.
        # The block above is bespoke to a Toc, and its own docstring names
        # the defect it fixes: penev_A's 23 orphan `$T=15$`-shaped Formulas
        # carry only inline realizations on TOC lines, no Paragraph
        # transcludes them, and they kept printing standalone. 674 built the
        # general statement of that — a line whose type may not host a
        # formula (`docmodel/line_types.py`), plus a caption's span — and
        # gated the TiddlyWiki and report lanes with it. This lane was
        # missed: measured on kohlhase-omdoc, all 17 of the formulas the
        # report drops still printed here as standalone `$...$` blocks.
        #
        # Bound to the FLOW realization for the reason 635 fix round 1
        # established (its review finding #3): `FormulaProcessor` dedupes
        # identical LaTeX into ONE object with several realizations, and
        # flow_index is one property naming one standalone slot. An object
        # whose flow position is a real body occurrence keeps printing even
        # if it also appears in a cell; one whose flow position is the cell
        # has no other slot to print in.
        #
        # Runs whether or not a Toc exists --- the TOC block is gated on
        # `tocs` and this is not the TOC's rule.
        self._non_prose_suppressed: dict[str, int] = {}
        _lines_stream = doc.streams.get("mathpix_lines")
        if _lines_stream is not None:
            from docmodel import line_types as _lt
            _captions = _lt.caption_anchors(doc)
            for obj in doc.objects.values():
                if obj.id in self._skip_ids or obj.type in _CONTAINER_TYPES:
                    continue
                if obj.type not in ("Formula", "Equation"):
                    continue
                flow_r = next((r for r in obj.realizations
                              if r.stream == "mathpix_lines"
                              and r.start is not None), None)
                if flow_r is None:
                    continue
                forbidden = not _lt.hosts_transclusion(
                    _lt.line_type_at(doc, flow_r.start))
                if forbidden or flow_r.start in _captions:
                    self._skip_ids.add(obj.id)
                    self._non_prose_suppressed[obj.type] = \
                        self._non_prose_suppressed.get(obj.type, 0) + 1

        # STAGE 3: acronyms / glossary from the named-concept layer (lazy — the
        # `semantic` package; degrade to none if unavailable).
        self._acronyms: list = []
        try:
            from semantic import concepts as _concepts
            self._acronyms = [(r.get("name"), r.get("expansion"))
                              for r in _concepts.concept_records(doc)
                              if r.get("name") and r.get("expansion")]
        except Exception:                                 # noqa: BLE001
            self._acronyms = []

    def _leaked_title(self, doc) -> str | None:
        """When the model carries no `meta['title']` (common on a LaTeX-source
        build), recover a `\\title{…}` the builder left in body prose, so the
        projection gets a real `\\title` instead of a `\\maketitle` with none."""
        for obj in doc.objects.values():
            if obj.type in ("Paragraph", "Abstract"):
                t = _pipe.leaked_title(str(obj.props.get("text") or ""))
                if t:
                    return t
        return None

    def _theorem(self, obj) -> str:
        r"""A Theorem or Proof in the author's OWN environment.

        The prose goes through the same three calls a Paragraph's does — cites,
        then footnote marks, then the materialised-marker pass — rather than a
        second copy of that path: the statement is running text and every
        caller that emits prose goes through `_cite` (fix round 2 of 642).

        `env` is what the author wrote (`\newtheorem{satz}{Satz}` → `satz`), so
        the projection still matches the source. The `\label` sits inside the
        environment, which is where it has the theorem's number to record.
        """
        p = obj.props
        raw = str(p.get("statement") or "").strip()
        if not raw:
            return ""
        marked, notes = self._mark_footnotes(obj, self._cite(obj, raw))
        text, owed = self._prose_notes(marked.strip())
        notes = notes + owed
        if not text.strip():
            return ""
        if obj.type == "Proof":
            env = "proof"
            name = str(p.get("name") or "").strip().rstrip(".")
            opt = (f"[{_escape_text(name)}]"
                   if name and name.lower() != "proof" else "")
            self._needs_amsthm = True
        else:
            env = (str(p.get("env") or "").strip()
                   or str(p.get("kind") or "").strip().lower() or "theorem")
            bracket = str(p.get("title") or "").strip()
            opt = f"[{_escape_text(bracket)}]" if bracket else ""
            self._theorem_envs.setdefault(env, _theorem_title(p, env))
        label = str(p.get("label") or "").strip()
        head = f"\\begin{{{env}}}{opt}"
        body = "\n".join([text] + notes) if notes else text
        if label:
            head = f"{head}\n\\label{{{label}}}"
        return f"{head}\n{body}\n\\end{{{env}}}"

    def _algorithm(self, obj) -> str:
        """An Algorithm as a captioned `enumerate`, nested by step depth.

        NOT `algorithm`/`algorithmic`: those need packages the author's
        preamble may not load, and this projection's rule for a package is the
        one `listings` is held to — declare it or do not emit what needs it.
        An `enumerate` is in every class, and the nesting is the loop body.
        """
        p = obj.props
        num = str(p.get("number") or "").strip()
        title = _escape_text(str(p.get("title") or p.get("caption")
                                 or "").strip())
        caption = f"Algorithm {num}" if num else "Algorithm"
        head = f"\\textbf{{{caption}}}" + (f" {title}" if title else "")
        steps = [self._by_object_id[i] for i in (obj.children or [])
                 if i in getattr(self, "_by_object_id", {})
                 and self._by_object_id[i].type == "AlgorithmStep"]
        if not steps:
            steps = [o for o in getattr(self, "_all_objects", [])
                     if o.type == "AlgorithmStep"
                     and getattr(o, "parent", None) == obj.id]
        rows, depths = [], []
        for st in steps:
            body = str(st.props.get("text") or st.props.get("content")
                       or "").strip()
            if not body:
                continue
            try:
                depth = max(0, int(st.props.get("depth") or 0))
            except (TypeError, ValueError):
                depth = 0
            rows.append((depth, self._cite(st, body)))
            depths.append(depth)
        if not rows:
            return head
        out, level = [head, "\\begin{enumerate}"], 0
        for depth, body in rows:
            while depth > level:
                out.append("\\begin{enumerate}")
                level += 1
            while depth < level:
                out.append("\\end{enumerate}")
                level -= 1
            out.append(f"\\item {body}")
        out += ["\\end{enumerate}"] * (level + 1)
        return "\n".join(out)

    def _theorem_preamble(self, doc) -> str:
        r"""`amsthm` plus a `\newtheorem` for every environment the body used
        and the preamble does not already declare.

        The author's own declarations are preferred over anything this
        projector could guess: `latex_source.scan_environments` records each
        `\newtheorem`'s printed title and starred-ness in
        `meta['environments']['newtheorem']`, which is where "Lemme" rather
        than "Lemma" comes from.
        """
        envs = dict(getattr(self, "_theorem_envs", {}) or {})
        if not envs and not getattr(self, "_needs_amsthm", False):
            return ""
        for row in ((doc.meta.get("environments") or {}).get("newtheorem")
                    or []):
            if not isinstance(row, dict):
                continue
            name = str(row.get("name") or "").strip()
            if name in envs:
                envs[name] = str(row.get("title") or "").strip() or envs[name]
        declared = _declared_theorem_envs(self._doc_preamble(doc.meta))
        lines = []
        if not re.search(r"\\usepackage(\[[^\]]*\])?\{[^}]*\bamsthm\b[^}]*\}",
                         self._doc_preamble(doc.meta)):
            lines.append("\\usepackage{amsthm}")
        for env, title in envs.items():
            if env in declared:
                continue
            lines.append(f"\\newtheorem{{{env}}}{{{title}}}")
        return "\n".join(lines)

    def _doc_preamble(self, meta) -> str:
        """A document-specific preamble captured by `injectlatex` (macros the
        equations need) wins; else a sane default. May be a plain string OR a dict
        ({"expanded"/"standalone": …}); coerce to a usable string.

        A `standalone` preamble is REJECTED: it typesets the body in a box (LR
        mode) for CROPPING figures in the SVG step, so `\\section` errors 'Not
        allowed in LR mode' in a full document. Fall back to the article default."""
        pre = meta.get("latex_preamble")
        addon = ""
        if isinstance(pre, dict):
            # T-0156 class B — THE AUTHOR'S PACKAGES AND MACROS, APPENDED.
            #
            # `latex_source.document_addon_preamble` holds the measurement:
            # emitting the author's whole preamble LOSES (241 -> 384 over the
            # seven that still compile, and the eighth produces no PDF at all,
            # for three reasons that are all properties of the class and the
            # page geometry), while keeping this preamble and appending the
            # author's packages and macro bodies takes the eight e-prints
            # 383 -> 297 with eight PDFs of eight.
            #
            # A MODEL WITHOUT THE KEY FALLS BACK EXPLICITLY. Every source model
            # built before this stores no `packages_macros`, so `addon` stays
            # "" and the preamble is exactly what it was. That is the
            # difference between an older model and a model whose author
            # loaded nothing -- `document_addon_preamble` returns "" for an
            # absent preamble on purpose rather than its own `tikz` line.
            addon = str(pre.get("packages_macros") or "").strip()
            if not addon and str(pre.get("original") or "").strip():
                # AND THE OTHER WRITER'S KEY. `cmd_injectlatex` stores the
                # author's raw preamble as `original` (commands.py, beside
                # `standalone`); `latex_source.build_from_source` stores
                # `packages_macros`. Deriving from `original` here reaches
                # every model that already carries the preamble WITHOUT a
                # rebuild -- measured on the eight T-0156 e-prints, two of the
                # six reading-built models hold `original` and one of them,
                # 2102.08145, is where 20 of the experiment's 86 errors went.
                # Only one of the eight is source-built AND improves, so a
                # rule that read `packages_macros` alone would have reached a
                # quarter of the measurement it was written from.
                from pdfdrill.latex_source import document_addon_preamble
                addon = document_addon_preamble(str(pre["original"])).strip()
            pre = pre.get("expanded") or pre.get("standalone") or pre.get("preamble")
        if not (isinstance(pre, str) and pre.strip()):
            return _with_addon(_DEFAULT_PREAMBLE, addon)
        if re.search(r"\\documentclass\s*(\[[^\]]*\])?\s*\{\s*standalone\s*\}", pre):
            # figure-crop preamble → not a document; its packages and macros
            # are still the author's, and they come back through `addon`.
            return _with_addon(_DEFAULT_PREAMBLE, addon)
        # A preamble `injectlatex` captured is a DOCUMENT preamble already and
        # carries the author's packages itself; appending them again would load
        # several of them twice, and a second load with different options is an
        # "Option clash" rather than a no-op.
        return pre

    def _render_flow(self, items) -> list[str]:
        """Render a flat list of objects to LaTeX blocks, grouping consecutive
        ListItems into one `itemize` (bare `\\item` is invalid). Returns blocks
        (each followed by a blank line)."""
        out: list[str] = []
        i = 0
        while i < len(items):
            obj = items[i]
            if obj.type == "ListItem":
                run = []
                while i < len(items) and items[i].type == "ListItem":
                    run.append(items[i]); i += 1
                out.append(self._render_list(run))
                out.append("")
                continue
            block = self._render(obj)
            if block:
                out.append(block)
                out.append("")
            i += 1
        return out

    def _render_list(self, run) -> str:
        """A run of ListItems → one `itemize`; each item keeps its source marker
        as the `[label]` (braced so a bracket in the marker is safe), and its
        content passes through `_prose` (transclusions / citations resolve)."""
        lines = ["\\begin{itemize}"]
        for it in run:
            self._sup_page = it.props.get("page")
            marked, notes = self._mark_footnotes(it, self._cite(it))
            content, owed = self._prose_notes(marked.strip())
            notes = notes + owed                  # 640-a: materialised {{…||FN}}
            if notes:
                content = " ".join([content] + notes)
            marker = str(it.props.get("marker") or "").strip()
            label = f"[{{{marker}}}]" if marker else ""
            lines.append(f"  \\item{label} {content}".rstrip())
        lines.append("\\end{itemize}")
        return "\n".join(lines)

    # ── 642: citations ───────────────────────────────────────────────────────

    def _cite(self, obj, text: str | None = None) -> str:
        """`text` (default: the object's own) with each citation GROUP replaced
        by one `\\cite{a,b}`.

        Runs BEFORE `_mark_footnotes`, and must: a numeric citation group is the
        literal `[2]`, and once a footnote marker has become `\\footnotemark[2]`
        a literal search for `[2]` would find the mark's own optional argument.
        The reverse order is safe — `\\cite{…}` carries no inline-math span, so
        the marker sequence `_mark_footnotes` re-derives is untouched by it.

        EVERY caller that emits prose goes through here (fix round 2). A block
        this cannot resolve — no object to resolve against — gets NO citation
        rewriting at all rather than the number map's, because the number map
        does not know which Citation owns a bracket."""
        if text is None:
            text = _fn.object_text(obj)
        res = getattr(self, "_citations", None)
        if res is None:
            return text
        subs = res.subs_for(obj.id)
        if not subs:
            return text
        return _cit.apply_subs(
            text, subs,
            on_missing=lambda s: res.counts.__setitem__(
                "cite_source_not_in_text",
                res.counts["cite_source_not_in_text"] + 1))

    # ── 638: footnote markers ────────────────────────────────────────────────

    def _mark_footnotes(self, obj, text: str | None = None) -> tuple[str, list[str]]:
        """`(running text with each resolved marker replaced, the
        `\\footnotetext[n]{…}` blocks those marks owe)`.

        One walk, three outcomes, decided by `footnotes.resolve` and only read
        here: a marker with a Footnote body on its page becomes
        `\\footnotemark[n]` (638); a marker with none whose number names a
        NUMBERED bibitem becomes `\\cite{<citekey>}` (641 — a superscript
        citation is the same maths as a footnote marker, and the document, not
        the maths, tells them apart); anything else stands.

        An UNRESOLVED marker is left byte-for-byte as it was — the resolution
        counts it (`markers_unresolved`) rather than guessing a body. When the
        object's text no longer holds the markers the resolution was built from,
        nothing is substituted at all: a positional edit against a text that
        moved would replace the wrong characters.

        `text` defaults to the object's own text; 642 passes the text its
        citation groups have already been substituted into."""
        if text is None:
            text = _fn.object_text(obj)
        res = getattr(self, "_footnotes", None)
        if res is None:
            return text, []
        marks = res.marks_for(obj.id)
        if not marks:
            return text, []
        found = _fn.find_markers(text)
        if [rn for _s, _e, rn in found] != [m.refnum for m in marks]:
            return text, []
        out: list[str] = []
        notes: list[str] = []
        last = 0
        for (start, end, refnum), mark in zip(found, marks):
            out.append(text[last:start])
            if mark.footnote_id:
                out.append(f"\\footnotemark[{refnum}]")
                fn = self._doc_objects.get(mark.footnote_id)
                if fn is not None:
                    notes.append(self._footnotetext(fn))
            elif mark.citekey:
                # 641 — the key comes from the numbered Reference, so the
                # `\bibitem` 639 emits for that Reference exists by
                # construction and the key cannot dangle.
                out.append("\\cite{" + mark.citekey + "}")
            else:
                out.append(text[start:end])
            last = end
        out.append(text[last:])
        return "".join(out), notes

    def _sup_marker(self, n: str) -> str | None:
        """`<sup>n</sup>` — the MATERIALISED spelling of the bare `{ }^{n}`
        `_mark_footnotes` walks, and it goes through the SAME rule
        (`footnotes.decide`) so the two spellings cannot disagree.

        641 fix round 1, ruled from 641-a: 640 turned every `<sup>n</sup>` into
        `\\footnotemark[n]` unconditionally, which is right for a mark whose body
        is merely missing and WRONG for a numeric citation superscript on a
        cleaned document — rule (b) never got a look. It gets one here, second,
        after the page lookup, exactly as it does in the bare walk.

        `\\footnotemark[n]` is this spelling's "stands": the tiddler projector
        already decided it is a mark, and reverting to the literal `<sup>` tag is
        640-a. The three outcomes are counted on the resolution the projector
        printed, so the lane is visible rather than inferred."""
        res = getattr(self, "_footnotes", None)
        if res is None:
            return None
        # `used` — the bodies the BARE walk already consumed. This lane asks
        # `decide` to run rule (a) itself, so it must not be handed a body an
        # earlier marker took (638-e; fix round 2).
        d = _fn.decide(n, getattr(self, "_sup_page", None), res.lookups,
                       rule_a=_fn.BY_LOOKUP, used=res.used)
        res.counts["sup_markers"] += 1
        if d.outcome == "cite":
            res.counts["sup_marker_cited"] += 1
            res.counts["markers_cited"] += 1
            return "\\cite{" + d.citekey + "}"
        if d.outcome == "footnote":
            res.counts["sup_marker_footnote"] += 1
            if d.both:
                res.counts["sup_marker_both"] += 1
                res.counts["marker_both"] += 1
            return None                        # the default IS \footnotemark[n]
        res.counts["sup_marker_default"] += 1
        return None

    def _footnotetext(self, fn) -> str:
        """A Footnote body as `\\footnotetext[n]{…}` — the PRINTED number, so the
        projection reads like the publication. Without a `refnum` the optional
        argument is omitted rather than emitted empty (`\\footnotetext[]{}` is a
        LaTeX error). The body goes through `_prose`, not `_escape_text`: the
        latter escapes `_` inside maths too and turned `\\(F_{r}\\)` into
        `\\(F\\_{r}\\)` — both of penev_A's 'Missing $ inserted' errors.

        637 — the body is `footnotes.body_text(fn)`: the CLEANED realization
        when the object has one, else the `content` prop. ONE of them, never
        both."""
        # fix round 2 — the body's citations go through the RESOLVER, like every
        # other block of prose. It was the last caller on the old number map,
        # and Citations do sit on footnote lines (8 penev_A / 5 penev_B), so the
        # mis-wire was live here AND a footnote-body citation reached the page
        # as nothing at all (645-a, closed for this lane).
        was = getattr(self, "_in_footnote_body", False)
        was_page = getattr(self, "_sup_page", None)
        self._in_footnote_body = True                     # no \footnotetext nesting
        # the page this BODY is on — otherwise a `<sup>n</sup>` inside it would
        # be decided against whatever block was rendered last (fix round 2).
        self._sup_page = fn.props.get("page")
        try:
            body = self._prose(
                self._cite(fn, _fn.body_text(fn)).strip())
        finally:
            self._in_footnote_body = was
            self._sup_page = was_page
        body = re.sub(r"\n\s*\n+", " ", body).strip()     # no \par inside a footnote
        body = _note_body(body)
        refnum = str(fn.props.get("refnum") or "").strip()
        opt = f"[{refnum}]" if refnum.isdigit() else ""
        return f"\\footnotetext{opt}{{{body}}}"

    # ── 640-a: one branch per TiddlyWiki template ────────────────────────────

    def _template_handlers(self) -> dict:
        """`{TPL: f(title) -> str | None}` — the object-aware half of
        `latex_pipeline.TEMPLATE_ACTIONS`. This module has the Document; the
        pipeline module does not, which is the whole reason the table is split.

        Returning None means "not renderable from that title", and the pipeline
        then COUNTS the marker instead of printing it. Nothing here may return a
        literal `(?…)` — that placeholder is what 640-a is.
        """
        block = lambda title: self._transcluded_block(title)      # noqa: E731
        return {
            "FO": self._math_token, "FREF": self._math_token,
            "EQ": self._math_token,  # 649: EQBLOCK -> EQ (display equation)
            "CIT": self._cite_token,
            "FN": self._footnote_token,
            "SN": self._sidenote_token,
            "PIC": block, "DIA": block, "TAB": block, "LI": block,
            "PARA": block, "ABS": block, "PROOF": block, "TOC": block,
        }

    # ---------------------------------------------------------------- tables
    #: Above this many rows a `tabular` cannot be set: it does not break across
    #: pages, so the rows past the bottom margin are simply lost. Measured over
    #: 300 corpus models: 1,442 of 6,844 gridded tables (21%) exceed it, the
    #: largest having 211 rows. Those become `longtable`, which breaks and can
    #: repeat its header.
    _LONG_ROWS = 30

    #: Above this many columns, equal `p{}` shares beat `l`: `l` columns are as
    #: wide as their widest cell and 27 of them (the corpus maximum) run off the
    #: page with nothing to wrap. 1,326 of 6,844 tables (19%) exceed it.
    _WIDE_COLS = 6

    #: A column whose longest cell exceeds this is set as `p{}` so its text
    #: wraps. Cell text is median 8 characters and p90 48, so this affects the
    #: long tail rather than the common case.
    _WRAP_CHARS = 60

    def _authors_table(self, obj) -> str:
        r"""The AUTHOR'S tabular (T-0214, `mergesource`), macros expanded, in a
        `table` float with the caption and label the reader found.

        Set at its natural width unless that is wider than the line: an
        author's table was often printed in a `\resizebox`, and its tabular
        alone runs into the margin. A box measures it first, so a table that
        fits is never scaled.
        """
        p = obj.props or {}
        tab = _pipe.normalize_cite_commands(p["latex_tabular"].strip())
        out = ["\\begin{table}[htbp]", "  \\centering",
               "  %% the author's tabular (mergesource), page " + str(p.get("page")),
               "  \\sbox0{%", tab + "}%",
               "  \\ifdim\\wd0>\\linewidth\\resizebox{\\linewidth}{!}{\\usebox0}"
               "\\else\\usebox0\\fi"]
        # THE PAGE'S OWN NUMBER, ONCE: the reader's caption carries the printed `Table 3:`, and `\caption` numbers
        # again -- measured on an outside page, "Table 1: Table 3: Comparison ...". The body goes to `\caption`,
        # and the counter is set so LaTeX prints the number the page prints.
        from docmodel.modules._captions import parse_caption
        _kind, num, body = parse_caption((p.get("caption") or "").strip())
        cap = _escape_text(body)
        if cap:
            if num and num.isdigit():
                out.append(f"  \\setcounter{{table}}{{{int(num) - 1}}}")
            out.append(f"  \\caption{{{cap}}}")
        out += [f"  \\label{{{self._figure_label(obj)}}}", "\\end{table}"]
        return "\n".join(out)

    def _captioned_float(self, obj) -> str:
        r"""A `table` float carrying only its caption and `\label`.

        For a Table with no cell grid and no raw text: there is no body to set,
        but the caption is content and the label is a reference target. Emitting
        nothing loses both.
        """
        p = obj.props or {}
        cap = _escape_text((p.get("caption") or "").strip())
        if not cap:
            return ""
        return "\n".join([
            "\\begin{table}[htbp]",
            "  \\centering",
            f"  %% no cell grid measured for this table (page {p.get('page')})",
            f"  \\caption{{{cap}}}",
            f"  \\label{{{self._figure_label(obj)}}}",
            "\\end{table}",
        ])

    def _tabular(self, obj) -> str:
        r"""A real table from the object's `cells` GRID, or "" when it has none.

        819 — the gap this closes: 94% of Table objects carry no `latex_code`,
        and those became `\begin{verbatim}`. A verbatim block cannot be
        `\ref`ed, its columns are whitespace, and its 24.5%-of-cells worth of
        mathematics is printed as literal source.

        Better LaTeX than the input, deliberately, and these are the three ways:
        `booktabs` rules rather than `|l|l|` (vertical rules are what MathPix
        emits and what booktabs exists to discourage); a `\caption` AND a
        `\label`, so the table can be referenced — MathPix's own .tex has zero
        `\label` in it; and `longtable` for a table taller than a page, which
        `tabular` silently truncates.
        """
        p = obj.props or {}
        cells = p.get("cells")
        if not isinstance(cells, list) or not cells:
            return ""
        grid, spans = self._grid(cells, p)
        if not grid:
            return ""
        n_cols = len(grid[0])
        rows = self._rows_tex(grid, spans, n_cols)
        if not rows:
            return ""
        # 819 — THE COLUMN COUNT COMES FROM THE ROWS, not from `n_cols`. A row
        # whose spans sum to MORE than the declared width is fatal: xelatex
        # answers "Extra alignment tab has been changed to \cr" and the whole
        # document stops, not just the table. Measured over 6,326 gridded
        # corpus tables, 74 (1.2%) had a row disagreeing with `n_cols` —
        # `1511.08771` has one summing to 9 where the props say 1. Widening the
        # spec to the widest row makes an over-full row impossible by
        # construction; an UNDER-full row is legal LaTeX (the trailing cells are
        # simply empty), so nothing has to be invented to pad it.
        widest = max((self._row_width(r) for r in rows), default=n_cols)
        if widest > n_cols:
            # The grid's own rows are only `len(grid[0])` wide, so widening the
            # count without widening the ROWS made `_colspec` index past the end
            # — IndexError on 1511.08771, found by projecting all 6,326 gridded
            # corpus tables rather than by reading.
            for row in grid:
                row.extend([None] * (widest - len(row)))
            n_cols = widest
        spec = self._colspec(grid, n_cols)
        # Last line of defence: a table that would not compile must not be
        # emitted at all. The `raw_text` verbatim dump is worse output and a
        # document that builds, and the caller falls back to it.
        if not self._sound(rows, n_cols):
            return ""
        cap = _escape_text((p.get("caption") or "").strip())
        lab = self._figure_label(obj)
        long = len(grid) > self._LONG_ROWS
        head, body = rows[0], rows[1:]

        if long:
            # A longtable IS the float — it must not be wrapped in `table`, and
            # its caption goes inside. `\endhead` repeats the header on every
            # page after the first, which is the reason to prefer it.
            out = [f"\\begin{{longtable}}{{{spec}}}"]
            if cap:
                out.append(f"  \\caption{{{cap}}}\\label{{{lab}}}\\\\")
            out += ["  \\toprule", f"  {head} \\\\", "  \\midrule",
                    "  \\endfirsthead", "  \\toprule", f"  {head} \\\\",
                    "  \\midrule", "  \\endhead", "  \\bottomrule",
                    "  \\endfoot"]
            out += [f"  {r} \\\\" for r in body]
            out.append("\\end{longtable}")
            return "\n".join(out)

        out = ["\\begin{table}[htbp]", "  \\centering"]
        if cap:
            out.append(f"  \\caption{{{cap}}}")
        # A `\label` with no `\caption` refers to whatever counter last stepped
        # (the same rule `_figure_env` follows), so it only goes where one is.
        if cap:
            out.append(f"  \\label{{{lab}}}")
        out += [f"  \\begin{{tabular}}{{{spec}}}", "    \\toprule",
                f"    {head} \\\\", "    \\midrule"]
        out += [f"    {r} \\\\" for r in body]
        out += ["    \\bottomrule", "  \\end{tabular}", "\\end{table}"]
        return "\n".join(out)

    @staticmethod
    def _row_width(row_tex: str) -> int:
        r"""Columns a rendered row accounts for; a `\multicolumn{k}` counts k."""
        w = 0
        for entry in re.split(r"(?<!\\)&", row_tex):
            m = re.search(r"\\multicolumn\{(\d+)\}", entry)
            w += int(m.group(1)) if m else 1
        return w

    def _sound(self, rows: list, n_cols: int) -> bool:
        r"""Would this compile? Over-full rows and stray braces say no.

        Checked rather than assumed, because the cost of being wrong is not a
        bad table — it is `Emergency stop` and a document with no PDF at all.
        """
        for r in rows:
            if self._row_width(r) > n_cols:
                return False
        blob = "".join(rows)
        return blob.count("{") == blob.count("}")

    @staticmethod
    def _grid(cells: list, props: dict):
        """(grid of cell text, {(row, col): (row_span, col_span)}).

        A position covered by a span holds None, so `_rows_tex` can tell "empty
        cell" from "not a cell at all" — writing the spanned text again would
        state a value the table does not have.
        """
        n_rows = int(props.get("n_rows") or 0)
        n_cols = int(props.get("n_cols") or 0)
        for c in cells:
            if isinstance(c, dict):
                n_rows = max(n_rows, int(c.get("row") or 0) + 1)
                n_cols = max(n_cols, int(c.get("col") or 0) + 1)
        if not (n_rows and n_cols):
            return [], {}
        grid = [[None] * n_cols for _ in range(n_rows)]
        spans: dict = {}
        for c in cells:
            if not isinstance(c, dict):
                continue
            r, k = int(c.get("row") or 0), int(c.get("col") or 0)
            if not (0 <= r < n_rows and 0 <= k < n_cols):
                continue
            rs = max(1, int(c.get("row_span") or 1))
            ks = max(1, int(c.get("col_span") or 1))
            grid[r][k] = _cell_tex(str(c.get("text") or ""))
            if rs > 1 or ks > 1:
                spans[(r, k)] = (rs, ks)
        return grid, spans

    def _colspec(self, grid: list, n_cols: int) -> str:
        r"""The column specification: `l` for a short column, `p{}` for a long
        one, equal `p{}` shares once there are more columns than fit.

        No vertical rules: `booktabs` is loaded and they are what it exists to
        discourage — and they are what MathPix emits (`|l|l|`).
        """
        if n_cols > self._WIDE_COLS:
            share = (r"\dimexpr(\linewidth-%d\tabcolsep)/%d\relax"
                     % (2 * n_cols, n_cols))
            return "".join(f"p{{{share}}}" for _ in range(n_cols))
        out = []
        for k in range(n_cols):
            widest = max((len(row[k] or "") for row in grid), default=0)
            out.append("p{0.35\\linewidth}" if widest > self._WRAP_CHARS else "l")
        return "".join(out)

    def _rows_tex(self, grid: list, spans: dict, n_cols: int) -> list:
        r"""One `&`-joined string per row, with `\multicolumn` / `\multirow`."""
        covered: set = set()
        for (r, k), (rs, ks) in spans.items():
            for dr in range(rs):
                for dk in range(ks):
                    if (dr or dk):
                        covered.add((r + dr, k + dk))
        out = []
        for r, row in enumerate(grid):
            parts = []
            k = 0
            while k < n_cols:
                if (r, k) in covered:
                    # A column covered by a `\multicolumn` to its left is not
                    # written at all; one covered by a `\multirow` above still
                    # needs its `&`, so an empty cell is emitted.
                    if any((r, k) in covered and (rr, k) in spans
                           and spans[(rr, k)][0] > 1 for rr in range(r)):
                        parts.append("")
                        k += 1
                        continue
                    k += 1
                    continue
                txt = row[k] or ""
                rs, ks = spans.get((r, k), (1, 1))
                if ks > 1:
                    txt = f"\\multicolumn{{{ks}}}{{l}}{{{txt}}}"
                if rs > 1:
                    txt = f"\\multirow{{{rs}}}{{*}}{{{txt}}}"
                parts.append(txt)
                k += 1
            out.append(" & ".join(parts))
        return out

    def _figure_env(self, obj, cap: str) -> str:
        """A real `figure` environment — graphic, caption, label.

        THIS USED TO BE A COMMENT. `% figure p12: Delta life span over time…`
        is legible and useless: the caption is not in a float, so it cannot be
        `\\ref`ed, hyperref has nothing to link to, and a reader following an
        internal link gets no hover text. The user's requirement is exactly
        that — the caption belongs INSIDE the environment, not beside it as a
        paragraph — because a link that carries a caption can show it.

        The graphic is the crop the crop layer already fetched
        (`report-crops/<title>.jpg`), referenced RELATIVELY: the compile runs
        with the document folder as cwd, so a relative path resolves.
        `\\includegraphics` is emitted ONLY when the file is there — naming a
        missing file fails the whole compile, and a captioned float with no
        graphic still labels and still references.
        """
        p = obj.props or {}
        parts = ["\\begin{figure}[htbp]", "  \\centering"]
        img = self._crop_path(obj)
        own = "" if img else self._author_crop(obj)
        if not (img or own or cap):
            # NO GRAPHIC AND NO CAPTION IS NO FLOAT: an empty `figure` still
            # queues, and 726 of them on one pdfreader reading (over docmodel-d3's
            # 250 files) ran out of float slots, "Too many unprocessed floats"
            return "%% figure with no local crop and no caption (page %s)" % p.get("page")
        if img:
            parts.append("  \\includegraphics[width=\\linewidth]{%s}" % img)
        elif own:
            # the author's own image, cut from the compile at the size it printed; narrowed only to fit the line
            parts += ["  \\sbox0{\\includegraphics{%s}}%%" % own,
                      "  \\ifdim\\wd0>\\linewidth\\resizebox{\\linewidth}{!}{\\usebox0}\\else\\usebox0\\fi"]
        else:
            parts.append("  %% no local crop for this figure (page %s)"
                         % p.get("page"))
        # A `\\label` INSIDE A FLOAT WITH NO `\\caption` IS WRONG: the caption is
        # what steps the figure counter, so a label without one silently refers
        # to whatever counter moved last — usually the enclosing section. It
        # compiles, and every `\\ref` to it points somewhere else. So the label
        # goes with the caption or not at all.
        if cap:
            # the page's own number, as for a table: the counter is set so LaTeX prints "Figure 5", not "Figure 1"
            num = str(p.get("refnum") or "")
            if num.isdigit() and obj.type in ("Picture", "Diagram"):
                parts.append("  \\setcounter{figure}{%d}" % (int(num) - 1))
            parts.append("  \\caption{%s}" % cap)
            lab = self._figure_label(obj)
            if lab:
                parts.append("  \\label{%s}" % lab)
        parts.append("\\end{figure}")
        return "\n".join(parts)

    def _author_crop(self, obj) -> str:
        """The crop `mergesource` cut from the author's compile (`crop`, a path beside the PDF), relative to the folder
        the .tex is compiled in; "" when the file is not there -- naming a missing file fails the whole compile."""
        crop = str((obj.props or {}).get("crop") or "")
        pdf_dir, tex_dir = self.params.get("pdf_dir"), self.params.get("tex_dir")
        if not (crop and pdf_dir and tex_dir):
            return ""
        import os
        f = os.path.join(str(pdf_dir), crop)
        return os.path.relpath(f, str(tex_dir)) if os.path.isfile(f) else ""

    def _crop_path(self, obj) -> str:
        """`report-crops/<tiddler title>.jpg` when that file exists, else "".

        The name comes from `tiddlywiki.title_for`, which is THE place a title
        is built — the crop layer wrote the file under that name, and computing
        it a second way here is how two spellings drift apart.
        """
        base = self.params.get("crops_dir")
        if not base:
            return ""
        try:
            from pathlib import Path as _P
            from .tiddlywiki import title_for
            n = self._figure_number(obj)
            if n is None:
                return ""
            title = title_for(str((obj.props or {}).get("bibkey") or ""),
                              obj.type, n)
            rel = "%s/%s.jpg" % (self.params.get("crops_base", "report-crops"),
                                 title)
            return rel if (_P(str(base)) / f"{title}.jpg").is_file() else ""
        except Exception:                                # noqa: BLE001
            return ""

    def _figure_number(self, obj) -> "int | None":
        """This object's 1-based ordinal among its own type, in flow order —
        the numbering the crop filenames were written with."""
        key = ("_fig_ord", obj.type)
        cache = getattr(self, "_fig_ords", None)
        if cache is None:
            cache = self._fig_ords = {}
        if key not in cache:
            same = [o for o in self._figure_scope() if o.type == obj.type]
            same.sort(key=lambda o: ((o.props or {}).get("flow_index", 0), o.id))
            cache[key] = {o.id: i + 1 for i, o in enumerate(same)}
        return cache[key].get(obj.id)

    def _figure_scope(self) -> list:
        """Every object in the document — the scope the figure numbering and the
        label-uniqueness check are computed over.

        NOT named `_doc_objects`: the projector already carries a dict by that
        name, and shadowing it with a method turned every figure into
        `TypeError: 'dict' object is not callable`.
        """
        return list(getattr(self, "_all_objects", []) or [])

    def _figure_label(self, obj) -> str:
        """`fig:8` when the document's own numbering gives one and it is
        unique, else `fig:<object id>`.

        A readable label is the point — an LLM writing `\\ref{fig:8}` needs to
        be able to guess it — but a duplicate label makes every reference to it
        resolve to whichever came last, silently. So readability is preferred
        and uniqueness is checked.
        """
        p = obj.props or {}
        ref = str(p.get("refnum") or "").strip()
        pre = "tab" if obj.type == "Table" else "fig"
        if ref:
            seen = getattr(self, "_refnum_counts", None)
            if seen is None:
                seen = self._refnum_counts = {}
                for o in self._figure_scope():
                    r = str((o.props or {}).get("refnum") or "").strip()
                    if r and o.type in ("Picture", "Diagram", "Table"):
                        seen[(o.type, r)] = seen.get((o.type, r), 0) + 1
            if seen.get((obj.type, ref), 0) == 1:
                return f"{pre}:{ref}"
        return f"{pre}:{obj.id}"

    def _equation_label(self, obj) -> str:
        r"""A stable, addressable name for an equation.

        T-0156, the owner's SECOND requirement. This used to be

            label = p.get("label") or equation_label(obj)

        and `common.equation_label` returns the `refnum` — so an equation's
        PRINTED NUMBER was its IDENTIFIER. On 1503.00301 that put 31 labels in
        the .tex, every one purely numeric and exactly the set of refnums. A
        number used as a name is the error class that compiles and renders and
        is wrong: `\eqref{1}` resolves only while LaTeX's own counter happens
        to agree with the page's, and goes silently wrong when a section
        renumbers. It is also where class F's false positives came from — the
        parenthesised `(1)` and `(3)` in prose matched those "labels".

        The scheme is `_figure_label`'s, which already says why: readable so
        that a reader writing `\ref{eq:8}` can guess it, but checked for
        uniqueness, because a duplicate label makes every reference resolve to
        whichever came last, silently.

        The order is measured. Over the eight audit e-prints' 254 equations:
        29 carry the author's own `label` (all on the two source-built
        documents, and it is what the author's own `\ref` points at), 12 carry
        `eq_label` (the same thing promoted onto a reading-built object), and
        78 carry a `refnum` — ALL 78 UNIQUE within their document. The rest
        fall back to the object id, so every equation ends up addressable.
        """
        p = obj.props or {}
        for key in ("label", "eq_label"):
            v = str(p.get(key) or "").strip()
            if v:
                return v
        ref = str(p.get("refnum") or "").strip()
        if ref and _pipe.looks_like_a_printed_number(ref):
            seen = getattr(self, "_eq_refnum_counts", None)
            if seen is None:
                seen = self._eq_refnum_counts = {}
                for o in getattr(self, "_all_objects", []):
                    if o.type != "Equation":
                        continue
                    r = str((o.props or {}).get("refnum") or "").strip()
                    if r:
                        seen[r] = seen.get(r, 0) + 1
            if seen.get(ref, 0) == 1:
                return "eq:%s" % ref
        return "eq:%s" % obj.id

    def _math_token(self, title: str) -> str | None:
        """The array lookup first (`\\Expr{i}` — one slot per distinct body);
        failing that the object's own LaTeX inline, so an unindexed formula is
        still typeset rather than dropped.

        TRANSCLUSION IS A POLICY, AND IT DIFFERS BY PROJECTION. In TiddlyWiki it
        is mandatory — the wiki IS a graph of transclusions and a formula that
        is not one cannot be addressed. In Markdown it is never applied: the
        point of a Markdown export is a file that reads as itself. LaTeX is the
        one that goes both ways, so it is an option, and `--no-transclude`
        writes every formula out where it stands.
        """
        if not self.params.get("transclude", True):
            obj = self._by_title.get(title)
            if obj is None:
                return None
            latex = _pipe.sanitize_math(str(obj.props.get("latex") or "").strip())
            return f"${latex}$" if latex else None
        idx = getattr(self, "_title_index", {}).get(title)
        if idx is not None:
            return f"\\Expr{{{idx}}}"
        obj = self._by_title.get(title)
        if obj is None:
            return None
        latex = _pipe.sanitize_math(str(obj.props.get("latex") or "").strip())
        return f"${latex}$" if latex else None

    def _cite_token(self, title: str) -> str | None:
        """`{{<bibkey>_REF_<citekey>||CIT}}` → `\\cite{<citekey>}`.

        The citekey comes from `parse_title` (the ONE title reader) when the
        title parses, and from the object's own `citekey` prop otherwise — a
        materialised CIT names its REF tiddler, so this is exact and needs none
        of 642's span arithmetic."""
        obj = self._by_title.get(title)
        if obj is not None and obj.type == "Reference":
            key = str(obj.props.get("citekey") or "").strip()
            if key:
                return f"\\cite{{{key}}}"
        parsed = _parse_title(title)
        if parsed is not None and parsed.key:
            return f"\\cite{{{parsed.key}}}"
        return None

    def _footnote_token(self, title: str) -> str | None:
        """`{{<bibkey>_FN0003||FN}}` → `\\footnotemark[n]`, and the body is owed
        as `\\footnotetext[n]{…}` at the end of the block that carries the mark.

        A MATERIALISED marker names its Footnote by TITLE, so there is no
        disambiguation to do: 638's page/refnum rule exists for a BARE
        `{ }^{n}` marker, which carries no identity at all. The two lanes live
        side by side — `_mark_footnotes` still owns the bare ones.

        Inside a footnote body a nested mark emits the SUPERSCRIPT only:
        `\\footnotetext` inside `\\footnotetext` is a LaTeX error, and 638
        measured that a marker inside a body is usually the next body's printed
        label rather than a reference."""
        fn = self._by_title.get(title)
        if fn is None or fn.type != "Footnote":
            return None
        refnum = str(fn.props.get("refnum") or "").strip()
        mark = f"\\footnotemark[{refnum}]" if refnum.isdigit() else "\\footnotemark"
        if self._in_footnote_body:
            return mark
        if fn.id not in self._notes_emitted:
            self._notes_emitted.add(fn.id)
            self._pending_notes.append(self._footnotetext(fn))
        return mark

    def _sidenote_token(self, title: str) -> str | None:
        """`{{…||SN}}` → `\\marginpar{\\footnotesize …}`.

        STATED CHOICE: a margin note, not a footnote. The TiddlyWiki template is
        `<aside>` — margin typography — and the model keeps Sidenote and
        Footnote apart on purpose; collapsing a sidenote into the footnote
        stream would renumber the footnotes the publication printed, which is
        the one thing 638 exists to preserve. `\\marginpar` is the article
        class's own margin note, so the result reads like the publication.
        """
        sn = self._by_title.get(title)
        if sn is None:
            return None
        return self._marginpar(sn)

    def _marginpar(self, sn) -> str | None:
        """A Sidenote's body as `\\marginpar{\\footnotesize …}`, or None when
        it has no text. Shared by `{{…||SN}}` and the flow's Sidenote branch."""
        # the page of the SIDENOTE, not of whatever block was rendered last —
        # a `<sup>n</sup>` inside this body is decided against it (fix round 2).
        was_page = getattr(self, "_sup_page", None)
        self._sup_page = sn.props.get("page")
        try:
            body = self._prose(str(sn.props.get("text")
                                   or sn.props.get("content") or "").strip())
        finally:
            self._sup_page = was_page
        body = _note_body(re.sub(r"\n\s*\n+", " ", body).strip())
        if not body:
            return None
        return f"\\marginpar{{\\footnotesize {body}}}"

    def _transcluded_block(self, title: str) -> str | None:
        """A BLOCK template (PIC/DIA/TAB/LI/PARA/ABS/PROOF/TOC) transcluded into
        prose: render the object exactly as it would render standalone, so
        there is one renderer per type and not two. Depth-guarded — a paragraph
        that transcludes itself would otherwise recurse forever."""
        obj = self._by_title.get(title)
        if obj is None or self._tpl_depth >= 3:
            return None
        self._tpl_depth += 1
        try:
            out = self._render(obj)
        finally:
            self._tpl_depth -= 1
        if not out.strip():
            return None
        return out

    def _prose_notes(self, text: str) -> tuple[str, list[str]]:
        """`_prose`, plus the `\\footnotetext[n]{…}` blocks that the materialised
        `{{…||FN}}` markers inside `text` owe to the block carrying them."""
        before = len(self._pending_notes) if hasattr(self, "_pending_notes") else 0
        out = self._prose(text)
        owed = self._pending_notes[before:]
        del self._pending_notes[before:]
        return out, owed

    def _prose(self, text: str) -> str:
        """Resolve a prose block to LaTeX: transclusion markers → `\\Expr{<index>}`
        (readarray lookup), leaked Markdown headings → `\\section`. Line-wise so a
        heading mid-paragraph still converts.

        IT DOES NOT TOUCH CITATIONS. `_pipe.resolve_citations` used to run here,
        rewriting any `[N]` bracket through `{Reference.number: citekey}` with no
        idea which Citation owns it — so after `_cite` had decided, it UNDID the
        decision: a Citation `NoSuchKey` over `[5]`, left verbatim and counted,
        became `\\cite{Realname2001}` because an unrelated Reference was numbered
        5. It compiles, and it cites the wrong paper. Every caller now runs
        `_cite` first (Paragraph/Abstract, ListItem, Footnote body, the beamer
        Abstract), and the numeric fallback lives in `projectors.citations`
        behind the claim, so this method has no citation branch left to
        disagree with."""
        ti = getattr(self, "_title_index", {})
        text = _pipe.clean_prose(                     # ligatures + leaked \bibliography
            text, doc_title=getattr(self, "_doc_title", None))
        text = _pipe.resolve_transclusions(
            text, ti, handlers=getattr(self, "_tpl_handlers", None),
            counts=getattr(self, "_template_counts", None))
        # `<sup>N</sup>` — what the tiddler projector emits for a marker whose
        # refnum names no Footnote. A mark with no body IS `\footnotemark[N]`.
        text = _pipe.resolve_sup_markers(
            text, getattr(self, "_template_counts", None),
            handler=self._sup_marker)
        # contain any runaway inline math (a dropped `\)`/`$`) to THIS block, so
        # it can't swallow the next \section ("Not allowed in LR mode").
        text = _pipe.balance_math(text)
        # `^`/`_` inside a `\text{…}` in an INLINE SPAN. Measured on BH2: one
        # such span at line 133 held xelatex to 4 pages out of 455.
        text = _pipe.fix_text_mode_in_math_spans(text)
        # T-0156 — AND THE OLD-FORM MATRICES, which `sanitize_math` only
        # reaches on `props['latex']`. The same split `fix_text_mode_in_math
        # _spans` above exists for: of arxiv.0912.2444's three `\pmatrix` and
        # three `\cases`, one of each is a Formula's own latex and TWO of each
        # are inside a `\[…\]` in PROSE — one in a Paragraph, one in a
        # `\begin{lemma}` statement. Converting only the first left 4 of the 6
        # "Old form" errors and 6 of the 9 `\cr` standing.
        #
        # Applied to the whole block rather than span by span: the rule
        # rewrites `\pmatrix{`/`\cases{` and nothing else, and it is
        # idempotent, so there is no second pass to double. A `\pmatrix` that
        # somehow stood OUTSIDE maths was an error either way.
        text = _pipe._plain_tex_matrices(text)
        text = _balance_braces(text)                  # and a runaway brace
        # headings FIRST (so a leaked `## X` still matches — escaping `#` would
        # break it), THEN escape prose specials (`#`/`%`/`&` outside math).
        lines = (_pipe.resolve_headings(ln) for ln in text.split("\n"))
        return "\n".join(_pipe.escape_prose_specials(ln) for ln in lines)

    def _render(self, obj) -> str:
        # T-0156 — a review comment is attached to the OBJECT it is about, so
        # it is emitted with that object wherever the object lands, whatever
        # its type. `\todo`, not `\marginpar`: the latter is the DOCUMENT'S
        # own margin note (a Sidenote), and a reviewer's comment set the same
        # way would read as the author's.
        #
        # Wrapped at the ENTRY rather than beside one branch: `_render`
        # returns from a dozen type branches and a hook placed among them
        # reaches only the types below it — which is how the first version
        # emitted nothing for a Paragraph.
        body = self._render_inner(obj)
        todo = _pipe.todo_markup(obj)
        return (body + todo) if (body and todo) else (body or todo)

    def _render_inner(self, obj) -> str:
        t, p = obj.type, obj.props
        # the page the `<sup>n</sup>` handler resolves against — the block being
        # emitted, which is where that marker is printed.
        self._sup_page = p.get("page")
        if t == "Section":
            lvl = int(p.get("level", 1) or 1) - getattr(self, "_level_shift", 0)
            cmd = _SECTION_CMDS[max(1, min(len(_SECTION_CMDS) - 1, lvl))]
            cap = _escape_text(str(p.get("caption") or "").strip())
            if not cap:
                return ""
            # the caption carries the page's own number ("1 Introduction", `section_number` 1): a numbered
            # `\section` printed "1 1 Introduction". The starred form prints the number once, as the page does.
            star = "*" if caption_carries_number(p.get("section_number"), cap) else ""
            s = f"\\{cmd}{star}{{{cap}}}"
            label = p.get("label")
            return s + (f"\n\\label{{{label}}}" if label else "")
        if t in ("Paragraph", "Abstract"):
            marked, notes = self._mark_footnotes(obj, self._cite(obj))
            text, owed = self._prose_notes(marked.strip())
            notes = notes + owed                  # 640-a: materialised {{…||FN}}
            if not text.strip():
                return ""
            if t == "Abstract":
                text = f"\\begin{{abstract}}\n{text}\n\\end{{abstract}}"
            # the bodies this paragraph's marks own, at the END of the paragraph
            # that carries the mark (so `\footnotetext` executes on the page the
            # mark was set on).
            return "\n".join([text] + notes) if notes else text
        if t in ("Theorem", "Proof"):
            return self._theorem(obj)
        if t == "Algorithm":
            return self._algorithm(obj)
        if t == "Equation":
            latex = _pipe.sanitize_math((p.get("latex") or "").strip())
            if not latex:                                 # CDN-crop-only — nothing to typeset
                return ""
            label = self._equation_label(obj)
            lab = f"\n\\label{{{label}}}" if label else ""
            # T-0156 — THE PAGE'S OWN PRINTED NUMBER, as the owner's fourth
            # requirement asks. `refnum` already holds it: `number_bands` and
            # `absorbed_equation_number` in `docmodel/modules/equation.py` put
            # it there, and 78 of the 82 reading-built equations of the audit's
            # eight e-prints carry one (0 of the 172 source-built ones, where
            # LaTeX generates the number itself).
            #
            # `\tag{7}` PRINTS "(7)" — amsmath parenthesises it, verified by
            # compiling rather than read off the manual, together with
            # `\tag{3.2}` -> "(3.2)" and `\tag*{9}` -> "9". So the value goes
            # in bare, through `equation_label`, which strips the `\1.1\`
            # spelling MathPix sometimes yields (see its own comment).
            #
            # A BODY THAT ALREADY CARRIES ONE IS LEFT ALONE: the author's own
            # `\tag*{(\ref{th:shapley})}` survives into the projection, and a
            # second tag in one display is "Multiple \tag" — an error where
            # there was none.
            # AND THE VALUE IS ESCAPED, because a printed number is not
            # always a number. Measured over 8,854 equation refnums in the
            # library: 53% plain digits, 19% `n.m`, 10% `A.1`, and 19%
            # something else — `4a`, `3.8b`, `3.18/16`, `*`. A refnum holding
            # `_`, `%` or `&` would end the compile, so it goes through the
            # same escaper as any other emitted text (`2_3` -> `2\_3`), while
            # `3.18/16` and `4a` pass through untouched.
            _raw_num = equation_label(obj)
            _num = (_pipe.escape_prose_specials(_raw_num)
                    if _pipe.looks_like_a_printed_number(_raw_num) else "")
            _tag = ("\n\\tag{%s}" % _num
                    if _num and "\\tag" not in latex else "")
            # TRANSCLUDE from the readarray array (`\EqExpr{i}`) — consistent with
            # inline `\Expr{i}` formulas; the array entry keeps display structure.
            # Fall back to the inline latex if this object isn't indexed.
            idx = getattr(self, "_title_index", {}).get(obj.id)
            body = f"\\EqExpr{{{idx}}}" if idx else latex
            return (f"\\begin{{equation}}\n{body}{_tag}{lab}"
                    f"\n\\end{{equation}}")
        if t == "Formula":
            latex = _pipe.sanitize_math((p.get("latex") or "").strip())
            return f"${latex}$" if latex else ""
        if t == "Table":
            if (p.get("latex_tabular") or "").strip():
                return self._authors_table(obj)
            code = (p.get("latex_code") or "").strip()
            if code:
                # a tabular can carry `\citep{…}` (undefined here) — normalise to
                # `\cite`; keep the table's own `&`/`\\` untouched.
                return _pipe.normalize_cite_commands(code)
            # 819 — BUILD THE TABLE FROM ITS GRID. Only 438 of 7,323 Table
            # objects carry `latex_code`; the other 6,848 (94%) fell to the
            # `verbatim` dump below, which is why MathPix's own .tex emits 3
            # `tabular` on 1-s2.0-S2590118425000565-main and ours emitted 0.
            # A verbatim block is not a table: it cannot be referenced, its
            # columns are whitespace, and its mathematics is literal source.
            built = self._tabular(obj)
            if built:
                return built
            raw = (p.get("raw_text") or "").strip()
            if raw:
                return (f"% table p{p.get('page')}\n\\begin{{verbatim}}\n{raw}\n"
                        f"\\end{{verbatim}}")
            # 819c — A CAPTIONED FLOAT WITH NO GRID STILL LABELS. The same rule
            # `_figure_env` follows for a figure whose crop is missing: the
            # caption is content and the `\label` is the internal link, and
            # neither depends on the body being there. Measured on the pdf2mmd
            # lane: its Table objects carry a caption (named outright by
            # `caption_id`) and NO `cells`, because pdf2mmd's table container
            # holds rows rather than cells — so all 24 tables of one paper
            # emitted nothing at all, caption and label included.
            return self._captioned_float(obj)
        if t == "CodeListing":
            # 781m — NOT IMPLEMENTED, AND THIS IS THE SPEC FOR WHEN IT IS.
            #
            # `CodeListing` has existed since 695b and carries `code`,
            # `language`, `line_count`, `page`, `parent_id`. The TiddlyWiki
            # projector emits one tiddler per listing; THIS projector has
            # never had a branch, so a listing reaches the .tex through the
            # prose path and renders as one justified paragraph — the same
            # defect pdf2mmd had until 781, where the line breaks and the
            # indentation die before LaTeX sees the file.
            #
            # How it must be projected, worked out and measured in pdf2mmd
            # (`project_mmd._listing_tex`, gold set of 291 listings):
            #
            #   THE BODY IS THE PROGRAM. A listing is the opposite of an
            #   equation: an equation wants markup, code wants a body a
            #   compiler could be handed unchanged. Nothing goes in it —
            #   no \textcolor, no escape markers, no delimiters.
            #
            #   THE STYLE IS A HEADER PROPERTY, said the way `listings`
            #   says it: `morekeywords` with a `keywordstyle`,
            #   `commentstyle`, `stringstyle`. Carrying colour INSIDE the
            #   body was tried first and is backwards.
            #
            #   BRACE ANY OPTION VALUE CARRYING A BRACKET.
            #   `\begin{lstlisting}[...]` ends its optional argument at the
            #   first unbraced `]`, so `morekeywords=[1]{for}` silently
            #   drops every option after it: the file compiles, the listing
            #   sets, and NOTHING IS COLOURED. Cost two rounds to find.
            #
            #   columns=fullflexible + keepspaces=true, or LaTeX re-spaces
            #   the line and the measured indentation is lost.
            #
            #   firstnumber is NOT always 1. `\lstinputlisting` with
            #   `firstline=10` starts the gutter at 10; a projection that
            #   assumes 1 renumbers every line.
            #
            # The worked example, including the provenance case (a caption
            # that is an \href to the commit containing the file, with a
            # #L10-L25 anchor) is
            # `~/pdfdrill-library/lstgold/probe/gh/` — read back 16 of 16
            # on text, indentation and numbering. Its README records that
            # `\href[opts]{url}{text}` inside `listings`' caption= does NOT
            # work: `#` is TeX's parameter character and listings re-reads
            # the caption, so the URL is typeset instead of linked.
            code = (p.get("code") or p.get("body") or "").strip("\n")
            if not code.strip():
                return ""
            lang = (p.get("language") or "").strip()
            opt = ["basicstyle=\\ttfamily\\small", "columns=fullflexible",
                   "keepspaces=true"]
            if lang:
                opt.append("language=%s" % lang)
            return ("\\begin{lstlisting}[" + ",".join(opt) + "]\n"
                    + code + "\n\\end{lstlisting}")
        if t in ("Picture", "Diagram"):
            code = (p.get("latex_code") or "").strip()
            # DRAWING CODE ONLY. `latex_code` is the diagram's child lines joined, and on a page whose picture is an
            # image those are the words printed IN it (measured on an outside page: "UniMER Nougat Net Syntax Error
            # Texify UniMERNet" printed as a paragraph where the figure stands). Words are not a figure: they take
            # the float below, with its caption and the crop where one exists.
            if code and _DRAWING.search(code):
                return code
            # 640 — a figure caption can carry a numeric citation exactly as a
            # paragraph does (`Adelson's checkerboard illusion [29]`), and
            # Picture/Diagram is in `CITED_TEXT_TYPES` for that reason. `_cite`
            # runs on the RAW caption, same order as every other caller
            # (before `_escape_text`, so a citekey is never re-escaped).
            cap = _escape_text(self._cite(obj, str(p.get("caption") or "").strip()))
            return self._figure_env(obj, cap)
        if t == "ListItem":
            # a lone ListItem (not part of a run) — still needs an environment
            return self._render_list([obj])
        if t == "Footnote":
            # A body no marker took — emitted where it stands, but WITH its
            # printed number: a bare `\footnotetext{…}` never steps the counter,
            # so every one of penev_A's 54 of them printed as footnote "0".
            return self._footnotetext(obj)
        if t == "Sidenote":
            # A margin note no text points to. One that IS pointed to is in
            # `_skip_ids` and printed by its `{{…||SN}}`. Before held_lines
            # (2ff251a0) its lines were also a Paragraph, which printed them;
            # now the Sidenote is their only holder, and `""` here lost them
            # (docmodel-d3: 53 lines in 7 of 250 files).
            return self._marginpar(obj) or ""
        if t == "Toc":
            # 635 — read the Toc, don't skip it. `\tableofcontents` needs two
            # xelatex passes (642 already made the compile two-pass) and a
            # real `\section` per entry, which `_render`'s Section branch
            # already emits — no separate rebuild of the table is needed.
            # Emitted ONCE, at THIS object's flow position (`flow_ordered_
            # content` already put it there); a second Toc object (should one
            # ever exist) renders nothing rather than a second command.
            if self._toc_emitted:
                return ""
            self._toc_emitted = True
            return "\\tableofcontents"
        return ""
