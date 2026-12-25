"""texmap — project a (font family, glyph name) onto a LaTeX token.

Built from the measured inventory of four born-digital maths documents:
280 distinct (family, glyphname) pairs over 64,094 maths glyph instances.
Nothing here is invented from TeX folklore that the corpus did not contain.

WHY THE FAMILY IS PART OF THE KEY
    The glyph name alone is not the identity. `C` is `C` in CMMI, `\\mathbb{C}`
    in MSBM, `\\mathcal{C}` in RSFS and `\\mathfrak{C}` in EUFM — same name,
    four different LaTeX tokens. The embedded font's family is what selects
    the alphabet, which is why the name channel had to carry the font too.

WHAT A TOKEN IS NOT
    Three kinds of maths cannot be projected from a glyph at all, and the
    table says so rather than guessing:

    FRAGMENT   an extensible delimiter is drawn as several glyphs stacked
               (`bracketlefttp` / `bracketleftex` / `bracketleftbt`). No one
               of them is a LaTeX token; the group is one `\\left[`. These
               must be merged by geometry before projection.
    RULE       `\\frac`, `\\sqrt`, `\\overline` have NO glyph for the bar.
               It is a filled rule, which pdfminer reports as an LTLine of
               zero height. `radicalbig` is only the radical SIGN; its
               vinculum is a separate rule. Recovering these needs the rule
               rectangles, not the glyph stream.
    UNKNOWN    not in the table. The caller must keep the blob/outline and
               defer, never emit a plausible-looking guess.

CONFIDENCE
    "corpus"    the mapping is standard and the glyph occurs in the corpus
    "unverified" plausible but NOT checked against a font's own encoding
                 table; treated as unknown by `project` unless explicitly
                 allowed, so it can never silently enter output.
"""
from __future__ import annotations

import functools
import re
import unicodedata

_CM_SUBSET = re.compile(r"^[A-Z]{6}\+")
_CM_BASE = re.compile(r"\d+$")
from typing import NamedTuple

from .texsymbols import SYMBOLS


# TeX/Type1 maths font families. The family says which ALPHABET a glyph name
# is to be read in: `a` in CMMI is a maths variable, `a` in CMR is a letter.
FAMILY_RULES = [
    # OPENTYPE UNICODE MATHS FONTS (unicode-math, LuaLaTeX/XeLaTeX): one font
    # for every maths glyph, embedded as CID with no glyph names, each glyph's
    # identity its ToUnicode character. held-out Chats-5 p6 set its maths in
    # LatinModernMath-Regular, `family_of` called it text, and no maths was
    # built (0.2690 against MathPix 0.1004).
    (re.compile(r"(?:LatinModern|LMRoman|STIXTwo|STIX|XITS|Cambria|TeXGyre\w*|DejaVu|Asana|Fira|"
                r"Libertinus|Garamond|NewCM|NewComputerModern|Lucida\w*|Erewhon|KpMath|"
                r"Concrete|Euler)-?Math", re.I), "unicode-math"),
    # newtxmath's upright letters for Libertine: 2505.21946 p8's `\\Delta` and bold `\\Psi` were text inside formulas
    (re.compile(r"LibertineMathB?RM"), "unicode-math"),
    # CM BRIGHT's maths fonts have CMMI's and CMSY's layouts (hfbright's
    # HFBRMI / HFBRSY, cmbright's CMBRMI / CMBRSY): held-out lib:4fe66a01e509
    # p335's HFBRMI letters read as TEXT, upright (inkdrill's ranking, style)
    (re.compile(r"(?:HF|CM)BRMI\d*", re.I), "math-italic"),
    (re.compile(r"(?:HF|CM)BRSY\d*", re.I), "math-symbol"),
    (re.compile(r"CM(MI|MIB)\d*", re.I), "math-italic"),      # Computer Modern math italic
    (re.compile(r"CM(SY|BSY)\d*", re.I), "math-symbol"),      # CM symbols
    (re.compile(r"CMEX\d*", re.I), "math-extension"),         # CM extension (big ops/delims)
    # BaKoMa's TrueType CM: math italic is TRMI10W / Tbmi10Bold (CMSY10, CMEX10 keep CM's names), declared WinAnsi
    # with no names, its slots 0-32 moved up (`BAKOMA_SHIFT`); glyphdrill3-db, 2026-12-16
    (re.compile(r"(?:T[RB]MI|tbmi)\d+", re.I), "math-italic"),
    # A WORD-MADE CM: `TeX_CM_Maths_Symbols` / `TeX_CM_Maths_Extension` set a formula of held-out
    # lib:a5bfafbb1e44 p8 in an encoding of their own (ToUnicode `(` at 133, `=` at 136), so only their
    # family is CM's, and their codes under 128 are CM's (`WORD_CM`).
    (re.compile(r"TeX_CM_Maths_Symbols$"), "math-symbol"),
    (re.compile(r"TeX_CM_Maths_Extension$"), "math-extension"),
    # MATHTIME PROFESSIONAL 2 (PCTeX) replaces Computer Modern's maths fonts in
    # TeX's own layouts, so it uses TeX's encodings: mt2mi = OML (as cmmi),
    # mt2sy = OMS (cmsy), mt2ex = OMX (cmex), mt2mb/mt2bmi = bold OML. The
    # trailing t/s/f is the optical size (text / script / scriptscript), which
    # is why lib:9cc5db32f3f3 also ships MT2MIS, MT2MIF, MT2SYS and MT2SYF.
    # Sources: pctex.com/mtpro2.html and mtp2otf on CTAN (coordinator,
    # 2026-11-25). `family_of` answered "text" for all of them, so
    # lib:3c16fac66fdd p370 typed 0 maths lines where MathPix types 2.
    (re.compile(r"MT2B?MI[TSF]?\d*", re.I), "math-italic"),
    (re.compile(r"MT2B?SY[TSF]?\d*", re.I), "math-symbol"),
    (re.compile(r"MT2EXA?\d*", re.I), "math-extension"),
    (re.compile(r"MSAM\d*|MSBM\d*", re.I), "ams-symbol"),     # AMS symbols A/B
    (re.compile(r"EUFM\d*|EUFB\d*", re.I), "fraktur"),
    (re.compile(r"EUSM\d*|EUSB\d*", re.I), "script"),
    (re.compile(r"MTMIB|MTMI", re.I), "math-italic"),         # MathTime italic
    (re.compile(r"MTSY|MTSYN|MTSYB", re.I), "math-symbol"),   # MathTime symbols
    (re.compile(r"BLEX|BLSY|MTEX", re.I), "math-extension"),  # Belleek/MathTime ext
    # T-0156 — `esint` is a LARGE-SYMBOL maths font and was falling through
    # to `text`, so its glyphs landed in prose spans and were written as the
    # raw characters a fallback encoding gave them (`´`, `ˆ`). See
    # `_ESINT_FONT`: the font holds integral signs and nothing else.
    (re.compile(r"esint\d*", re.I), "math-extension"),
    (re.compile(r"RSFS\d*", re.I), "script"),
    # mathptmx sets `\mathcal` in Zapf Chancery (URW's clone is
    # URWChanceryL-MediItal): held-out lib:81173ff3c8a2 p219's
    # `\chi(\mathcal{H})` read a plain text `H` (MathPix: \mathcal{H}, 106
    # times on the page)
    # ...under any of its names: TeX Gyre's clone is Chorus (`qzc`), and a
    # font named by its TeX stem is `pzcmi` / `uzcmi`. Every one is the one
    # Chancery design, and in maths it is `\mathcal`.
    (re.compile(r"Chancery|TeXGyreChorus|\b[puq]zcm", re.I), "script"),
    # ...and Harman Script, a book's script capitals: held-out lib:45f88c7592a6 p159's `\mathscr{D}`, `\mathscr{O}`
    # read a plain `D` (MathPix: \mathscr; inkdrill-33, 2026-12-15)
    (re.compile(r"Harman-?Script", re.I), "script"),
    # LATIN MODERN: Computer Modern's successor, and what every
    # lualatex/xelatex document ships. Its maths fonts were falling through
    # to "text", so none of their glyph names were projected -- measured, 81
    # of the small crops in one corpus pass were LM `prime`, `element`,
    # `lscript` and `asteriskmath`, every one of which the table already
    # knows under its Computer Modern name.
    # MnSymbol: a complete maths family (MnSymbol5..7 are its optical
    # sizes). Unknown here, it fell through to "text" and nothing projected
    # -- measured, 3721 failures on one 476-page paper, 3239 of them the
    # single glyph `minute`, which RENDERS as a prime (`f'`).
    # `TeX-matha`/`TeX-mathx` are the AMS symbol and extension fonts under a
    # distiller's own naming. Classified as TEXT they emitted their
    # StandardEncoding fallback characters literally -- `\pi^{*}p\omega q`
    # for `\pi^{*}(\omega_{0})`.
    (re.compile(r"TeX-math[ab]\d*", re.I), "math-symbol"),
    (re.compile(r"TeX-mathx\d*", re.I), "math-extension"),
    (re.compile(r"TeX-mathit\d*", re.I), "math-italic"),
    (re.compile(r"MnSymbol\w*\d*", re.I), "math-symbol"),
    (re.compile(r"LMMathItalic\d*", re.I), "math-italic"),
    (re.compile(r"LMMathSymbols\d*", re.I), "math-symbol"),
    (re.compile(r"LMMathExtension\d*", re.I), "math-extension"),
    (re.compile(r"LMSans(Quotation|Demi)?\d*|LMRoman\w*\d*", re.I),
     "text-cm"),
    # TXFONTS / PXFONTS: the Times- and Palatino-based maths families, and
    # what a `\usepackage{txfonts}` document emits. Unknown here they fell
    # through to "text", so glyphs that the table already knows by name --
    # `prime`, `multiply`, `element`, `latticetop` -- were never looked up:
    # measured on 2601.07372, 16 deferrals from `txsys` and `txsym` alone,
    # every one of them a name the maths tables carry.
    #
    # The suffix letter varies by role and by optical size (`txsy`, `txsys`,
    # `txsym`, `txsyc`), so the match is on the STEM plus anything.
    # ...except `txsyb`/`pxsyb`, which are no maths symbols but txfonts' and
    # pxfonts' AMSb, the BLACKBOARD font: `\DeclareSymbolFont{AMSb}{U}{txsyb}`
    # then `\DeclareSymbolFontAlphabet{\mathbb}{AMSb}` (txfonts.sty l.102).
    # As math-symbol its capitals came out `\mathcal`: held-out
    # lib:840d3e7b6fef p242's 21 B and 4 N (wkolbe-97, pdf2mmd3 fe42dfa).
    # It has msbm's layout, so it reads as msbm does. txsya is AMSa (msam).
    (re.compile(r"(tx|px)syb\d*$", re.I), "ams-symbol"),
    (re.compile(r"(tx|px)(b)?mi\w*", re.I), "math-italic"),
    (re.compile(r"(tx|px)(b)?sy\w*", re.I), "math-symbol"),
    (re.compile(r"(tx|px)(b)?ex\w*", re.I), "math-extension"),
    # The `<Family>Math<Role>` naming that modern OpenType-era maths packages
    # use -- `XCharterMathMI` is XCharter's maths italic and was read as text.
    # Kept AFTER the explicit rules above so a known family still wins.
    # 828 — `\w` DOES NOT MATCH A HYPHEN, and a TeX font family is as likely
    # to write `Fourier-Math-Extension` as `XCharterMathEX`. Cahiers GUTenberg
    # 51 (Fourier-GUTenberg, Utopia + Fourier) ships three of them —
    # Fourier-Math-Symbols, Fourier-Math-Letters, Fourier-Math-Extension — and
    # every one fell through to "text", so the document's whole maths font
    # layer was read with the text tables: `integraldisplay` (a display
    # integral) projects to `\int` under math-extension and to nothing under
    # text, and came out as `(cid:110)`.
    #
    # The separator is optional and may be `-`, `_` or a space; `Letters` is
    # Fourier's name for what other families call `Italic`.
    (re.compile(r"[\w-]*Math[-_ ]?(Italic|B?MI|Letters?)[\w-]*", re.I), "math-italic"),
    (re.compile(r"[\w-]*Math[-_ ]?(Symbols?|SY)[\w-]*", re.I), "math-symbol"),
    (re.compile(r"[\w-]*Math[-_ ]?(Extension|EX)[\w-]*", re.I), "math-extension"),
    # MATHPAZO's own fonts beside its italic: the blackboard capitals, and the upright Greek capitals (with the infinity).
    # As `text`, 2002.06055's `\\Gamma` and 2004.05631's `\\mathbb{N}` sat in prose spans and broke their formulas there.
    (re.compile(r"PazoMathBlackboardBold", re.I), "ams-symbol"),
    (re.compile(r"PazoMath", re.I), "math-italic"),
    # DOUBLESTROKE (`dsfont`): a whole font whose every glyph is
    # blackboard-bold, digits included. Unknown here it fell through to
    # "text", so `dsrom12`'s `one` -- which is the IDENTITY MATRIX, the
    # double-struck 1 -- projected as an ordinary `1` and the symbol stopped
    # being itself. Eight of them in wzlxjtu-026 alone, against a gold that
    # writes `\mathds{1}` eight times.
    #
    # It is NOT `\mathbb`: amssymb's blackboard alphabet is msbm's, which
    # carries A-Z and no digits, so `\mathbb{1}` -- which is what MathPix
    # emits here -- has nothing to set. The font names its own package.
    (re.compile(r"dsrom\d*|doublestroke\w*", re.I), "doublestroke"),
    # BBOLD: the `bbold` package's blackboard face, lowercase included. As
    # `text` its glyphs sat in prose spans and its name, containing BOLD, set
    # them `\textbf{k}` -- 2103.01507 p118's `\mathbb{k}`, the ground field
    # (P6). The judge already loads `bbold` for it.
    (re.compile(r"bbold\d*", re.I), "bbold"),
    # BBM: the `bbm` package's blackboard face, `\mathbbm{1}` the indicator. Metafont only, so a dvips Type 3 font
    # whose glyphs are named by their codes; amssymb has no glyph that draws it (msbm10's 49 is a negated relation).
    (re.compile(r"bbm(?:ss|sl|bx|tt|fib|fssl)?\d*", re.I), "bbm"),
    # B13 -- A NAMED TEXT FACE IS NOT COMPUTER MODERN because its subset tag
    # spells `cmr`. Some producers glue the six-letter tag on with no `+`:
    # lib:c57ac038ae5f's body font is `HffcmrYvygwvTimes-Roman`, which the
    # unanchored CM rule below took for CM, so every prose glyph was
    # `text-cm` and a line of prose went whole into maths ("$\mathrm{By}
    # (13.5) \mathrm{we} \mathrm{have} ...$"). Six stems in the library.
    (re.compile(r"times|nimbus(?:rom|san)|helvetica|arial|palatino", re.I), "text"),
    (re.compile(r"CMR\d*|CMBX\d*|CMTI\d*|CMSL\d*|CMTT\d*", re.I), "text-cm"),
]


# Italic in TeX font names is `TI` (text italic), `MI` (math italic) or `SL`
# (slanted) -- never the substring "it". Testing `endswith("it")` matched
# nothing: `CMTI10` ends in "ti". The error made every Computer Modern italic
# look upright, so variables were treated as operator names.
#: 776 -- THE SUBSTITUTE FONTS SPELL IT SHORT.
#:
#: `is_italic` decides whether a text-font letter on a display line is a
#: VARIABLE (775), so a name it does not recognise costs every variable in
#: that document. Surveyed over 7,376 distinct font names in the library, it
#: refused 29 genuinely italic ones -- and the top two are not rare:
#:
#:     NimbusRomNo9L-ReguItal     483 documents
#:     NimbusRomNo9L-MediItal     121
#:     NimbusRomNo9L-Regu-Slant_167 35   StandardSymL-Slant_167  33
#:     NimbusSanL-ReguItal / NimbusMonL-ReguObli   16 each
#:
#: URW's Nimbus faces are what Ghostscript and pdftex substitute with, so
#: they turn up in anything not shipping its own fonts. `ReguItal` carries
#: neither the word "italic" nor a hyphen before "Ital", which is what the
#: old pattern needed. `Slant_167` is a slanted instance and is italic for
#: every purpose here.
#:
#: Checked for the opposite error: no upright name in those 7,376 matches.
#: `LMMathItalic10-Regular` does, and should -- `-Regular` is its WEIGHT.
_ITALIC_NAME = re.compile(
    r"italic|oblique|"
    r"\bcm(ti|mi|sl|bxti|bxsl|mib|itt)\d*|"
    # CM Bright's oblique and slanted faces: SFBMO, SFBMBO (cm-super),
    # HFBRSL / CMBRSL, HFBRMI (4fe6 p335's oblique prose read upright)
    r"\bsfbm(o|bo)\d*|\b(?:hf|cm)br(sl|mi)\d*|"
    r"-(it|ital|italic|oblique)\b|"
    # a weight code or word, then `It`, at the name's end: FormataOTFMdIt
    # (held-out lib:a9db7ec66ffd p2's labels, 63 style findings),
    # MinionPro-BoldIt, HelveticaNeueLTStd-MdIt
    r"(?:md|bd|lt|bk|hv|blk|th|cn|bold|semibold|medium|light|book|black|heavy|demi)it$|"
    r"ital\w*$|obli\w*$|slant",
    re.I,
)


# Fonts whose glyphs are DRAWING, not text. Xy-pic builds a commutative
# diagram by stamping a dash glyph repeatedly along a line and capping it with
# an arrow-tip glyph; LaTeX's picture environment does the same with line10 and
# lasy. There are no path operators in the PDF at all -- the "strokes" are
# glyphs -- so a text pipeline scatters them through the prose as `****\ */`.
_DRAWING_NAME = re.compile(
    r"^xy(dash|atip|btip|mark|circ|dash|line|bsql|rown)|^xy[a-z]*-|"
    r"^(line|linew|lcircle|lcirclew)\d*$|"
    r"^lasy[b]?\d*$|"
    r"^(msam|msbm)$",          # bare, without a size: rare drawing variants
    re.I,
)


# TeX sets UPPERCASE Greek in the roman text font, not the maths font: in OT1
# `\Gamma` is cmr slot 0x00. So a `Gamma` glyph arrives from CMR12 with family
# "text-cm", and a classifier that goes by font alone calls it prose. It is
# mathematics -- the font is an encoding accident of OT1.
_UPPER_GREEK = {
    "Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma", "Upsilon",
    "Phi", "Psi", "Omega",
}


def greek_latex(glyphname: str | None) -> str | None:
    """The LaTeX command for a Greek letter glyph name, whatever font it
    was set in. Returns None for anything else."""
    if not glyphname:
        return None
    if glyphname in _VARIANTS:
        return _VARIANTS[glyphname]
    if glyphname in _UPPER_GREEK:
        return "\\" + glyphname
    if glyphname in _GREEK:
        return "\\" + glyphname
    return None


def is_drawing(fontname: str) -> bool:
    """True if this font draws diagram parts rather than setting text."""
    return bool(_DRAWING_NAME.search(fontname.split("+")[-1]))


# Typewriter faces. A line set in one is VERBATIM: its `<` and `>` come from
# the maths font because OT1 has no angle brackets, and projecting them as
# mathematics turns `<omtext xml:id="foo">` into `$<$ omtext xml:id="foo" $>$`.
_MONO_NAME = re.compile(
    # txfonts' and newtx's typewriter faces carry no size digit: txtt,
    # txbtt, t1xtt, t1xbtt (held-out lib:840d3e7b6fef p242's code read
    # `\mathrm`; agreed with inkdrill-11, whose style() takes the same names)
    r"^t1?xb?tt$|"
    r"\bcm(tt|sltt|itt|tex|vtt)\d*|"
    # 781 -- SFTT is TeX's OWN typewriter in T1 (cm-super), and the measured
    # route cannot see it on a short document: `measure_monospace` needs 100
    # advances and 10 distinct letters before it will call a font monospace,
    # and a four-line listing has forty glyphs. Three of the first twelve
    # gold listings read back as prose for exactly this reason. The name is
    # admissible here because the measurement CONFIRMS it wherever there is
    # enough of it: lst-278, 21,928 advances in SFTT0800, 51 letters,
    # advance/size 0.531 on 100.0% of them.
    r"\bsftt\d*|"
    r"courier|consol|monaco|menlo|inconsolata|nimbusmon|"
    # 781n -- MEASURED OVER 18,685 REAL /BaseFont NAMES, from the 6,101
    # PDFs of the IUST object corpus (arXiv 1812.09961). The old rule
    # anchored `mono` at the END of the name, which caught
    # `LiberationMono` and `DejaVuSansMono` and missed
    # `Monospace821BT-Roman` -- 98 occurrences, the single commonest
    # typewriter name in that sample -- along with `DroidSansMono-Slant`
    # and every `LMTypewriter*`, which is what `lmodern` makes \ttfamily.
    #
    # Two exclusions, and the corpus sized both: `monotype` is a FOUNDRY
    # (MonotypeCorsiva, a script face; 4 names, 5 occurrences) and
    # `monoprop` is Latin Modern Mono PROPORTIONAL, which is not fixed
    # pitch despite the name. Everything else matching `mono` in that
    # sample -- 50 distinct names, ~790 occurrences -- is genuinely
    # monospace: Bera, DejaVu, Droid, Fira, Free, Liberation, Luxi,
    # Monospac821, PrimaSansMono, TheSansMono and every LMMono.
    r"mono(?!type|prop)|typewriter|-tt\b",
    re.I,
)


# Fonts MEASURED to be monospace in the document being read. Names carry no
# reliable signal: `lmt-regular` is Latin Modern Typewriter and `t1-uni-regular`
# is proportional, and nothing in either name says so.
_MEASURED_MONO: set[str] = set()


#: Symbol and dingbat fonts, and the common PROPORTIONAL families, by name:
#: their advances can come out uniform when the font is not embedded, but no
#: glyph of theirs is typewriter text. Surveyed over the 461 list and the 24
#: board extracts: every font measured monospace was a typewriter face
#: (CMTT, Inconsolata, Courier, DejaVuSansMono, LMMono, SFTT, ...) except
#: ArialMT (020066_1_online p4) -- and the owner's Symbol.
_NEVER_MONO = re.compile(r"^(?:Symbol(?:MT)?|ZapfDingbats|Dingbats|Wingdings[\w-]*|Webdings"
                         r"|Arial|Helvetica|Times|TimesNewRoman|Calibri|Cambria|Georgia"
                         r"|Verdana|Tahoma|Segoe)", re.I)


def measure_monospace(samples) -> set[str]:
    """Which fonts are monospace, from their ADVANCE WIDTHS.

    A monospace face advances by the same amount for every glyph. Measured on
    one journal page:

        lmt-regular         91% of glyphs share one advance ratio -> monospace
        t1-uni-regular      25% -- proportional, despite setting the listings
        CharisSIL           12% -- ordinary body text
        LMRoman10-Regular  100% -- but all 517 glyphs are SPACES

    That last row is why diversity is required as well -- and it has to be
    LETTERS, not characters. Measured across two documents:

        lmt-regular   21 distinct, 20 letters, 0.920 uniform -> monospace
        CMR8          17 distinct,  4 letters, 0.930 uniform -> digits and
                      symbols, uniform by accident

    Uniformity alone cannot tell those apart; the alphabet can.

    `samples` yields (fontname, advance, size, text).
    """
    ratios: dict[str, list[float]] = {}
    chars: dict[str, set[str]] = {}
    for name, adv, size, text in samples:
        if size <= 0 or not text.strip():
            continue
        key = name.split("+")[-1]
        ratios.setdefault(key, []).append(round(adv / size, 3))
        chars.setdefault(key, set()).add(text)
    out: set[str] = set()
    for key, vals in ratios.items():
        # A SYMBOL OR MATHS FONT IS NEVER A TYPEWRITER FACE, however even its
        # advances (coordinator): the owner's lawrence05a.pdf has Symbol not
        # embedded, its advances came out uniform, it measured monospace, and
        # 194 Symbol letters were set \texttt{...} -- a Symbol letter is maths.
        if _NEVER_MONO.match(key) or family_of(key) != "text":
            continue
        # CASED letters only: a CJK ideograph is `isalpha()` and every one
        # advances by the same em by design, so arxiv.2209.02970's CJK
        # subfonts (gbsnu4e ...) measured "monospace" and their runs came
        # out in \texttt (user report, 2026-11-28). Ideographs are Lo.
        letters = {c for c in chars.get(key, ())
                   if c.isalpha()
                   and all(unicodedata.category(ch) in ("Lu", "Ll", "Lt")
                           for ch in c)}
        if len(vals) < 100 or len(letters) < 10:
            continue
        top = max(set(vals), key=vals.count)
        if vals.count(top) >= 0.9 * len(vals):
            out.add(key)
    return out


def set_measured_monospace(names) -> None:
    """Install the measured set for the document being read."""
    _MEASURED_MONO.clear()
    _MEASURED_MONO.update(names)
    _MONO_ANSWERS.clear()          # the two answers that read the set


#: SPEED (EXACT) -- `is_monospace` and `is_sans_serif` per font name, valid
#: for the measured set installed last; `set_measured_monospace` clears it.
#: 754 k regex searches for 72 board pages, 3.5 of 92 profiled seconds.
_MONO_ANSWERS: dict = {}


def is_monospace(fontname: str) -> bool:
    """True if this font is a typewriter face.

    Measurement first, name second: the name is a hint that happens to be
    right for TeX's own families and wrong for anything subset by a
    publisher's toolchain.
    """
    key = ("mono", fontname)
    got = _MONO_ANSWERS.get(key)
    if got is None:
        base = fontname.split("+")[-1]
        got = base in _MEASURED_MONO or bool(_MONO_NAME.search(base))
        _MONO_ANSWERS[key] = got
    return got


#: T-0156 — SMALL CAPS, AND A NOTE ON THE FACES THIS DOES *NOT* ADD.
#:
#: Measured on the board-18 judge outputs once the projection began carrying
#: emphasis: 4,067 of the 4,804 glyphs the ink sets emphasised were already
#: recognised by `is_bold`/`is_italic`/`is_monospace`. The other 737 are
#: three naming conventions none of them covers:
#:
#:     LinLibertineTI 393, LinLibertineTB 138, LinLibertineI 58
#:     SFBX1440/1200/1000/0900 103, SFTI1000 8
#:     Times-RomanSmallCaps 45
#:
#: WIDENING `is_bold`/`is_italic` FOR THE FIRST TWO WAS TRIED HERE AND
#: REVERTED, because those two functions are not the projection's alone — the
#: reader's own classification asks them which lines are headings. Measured
#: with the widening in: 1805.01788 p3 gained 9 CORRECT section headers
#: (`2.1 Notation`, `3 RANKINGS WITH EQUITY OF ATTENTION`, …) and
#: lib:5a5c76391c9c p4 gained 3 — and 1805 p3 ALSO typed four lines of body
#: prose as `authors` and lost 936 characters of text. A gain and a
#: regression in one change, so it belongs in its own commit with its own
#: measurement, not inside a projection change.
#:
#: SMALL CAPS IS DIFFERENT and is added: `is_small_caps` is NEW, so nothing
#: in the reader reads it and it cannot move a line's type. `\textsc` is the
#: only wrapper here that is neither bold nor italic, so without it those 45
#: glyphs stay plain however many faces the other tests learn.
_SMALLCAPS_NAME = re.compile(r"smallcap|small-cap|\bsc\d*$|-sc\b|csc\d*\b",
                             re.I)

#: T-0156 — Linux Libertine and the Computer Modern SANS members.
#: The `libertine` package ships `LinLibertineT` (upright text),
#: `LinLibertineTI`, `LinLibertineTB`, `LinLibertineTBI`, plus the bare
#: `LinLibertineI`/`B`; the SUFFIX carries the face, so the family name alone
#: must not match. `sfbx`/`sfti` are the sans members of the family whose
#: `cmbx`/`cmti` members `_BOLD_NAME`/`_ITALIC_NAME` already knew.
#: `TZ`/`TZI` is the semibold: newtxmath sets `\mathbf` with it, and so every ACM paper (1705.09391 p4, 1901.06950 p4)
#: Linux Biolinum, Libertine's sans, names its faces the same way
#: (LinBiolinumTB, LinBiolinumTI): 22 style findings on one held-out page.
_LIBERTINE_ITALIC = re.compile(r"lin(?:libertine|biolinum)t?[bz]?i\d*$", re.I)
_LIBERTINE_BOLD = re.compile(r"lin(?:libertine|biolinum)t?[bz]i?\d*$", re.I)
#: A CAMELCASE `It` CLOSING THE NAME, which the case-blind test above cannot
#: read without catching ordinary words: AdvCaeciliaIt (630 glyphs on the
#: judged pages, every one read plain), AdvCaeciliaBdIt.
#: THE ADVENT TeX FONTS' SUFFIX: Elsevier's hashed `AdvTT<hash>` carries
#: its face after a dot -- `.I` italic, `.B` bold, `.BI` both -- and the
#: hash says nothing. pomp_2024 p13 sets its emphasis in AdvTT74b11a14.I
#: and its headings in AdvTT7ba55b3c.B, and we read every one plain.
_CASE_ITALIC = re.compile(r"[a-z](?:Bd)?It\d*$|^AdvTT[0-9a-f]+\.B?I$")
#: txfonts' bold stems: `txbtt` is the bold typewriter (1,785 judged glyphs
#: the ink sets bold and we set in the regular weight), `txb`, `txbss`, ...
_CASE_BOLD = re.compile(r"^txb(?:tt|ss|sl|i)?\d*$|^AdvTT[0-9a-f]+\.BI?$")
_CM_SANS_ITALIC = re.compile(r"sf(ti|sl)\d*", re.I)
#: cm-super's bold: SFBX, SFBI/SFBO (bold italic/slanted), SFRB, SFSX (sans);
#: the stem ends there, so CM Bright's regular SFBMR/SFBMO is not bold;
#: CM Bright's own bold extended is SFBBX (library list, wkolbe-97's port)
_CM_SANS_BOLD = re.compile(r"sf(bx|b|b[io]|bbx|sx|rb)(?=\d|\b)", re.I)

#: B12 -- A SANS-SERIF FACE. lib:6d90e8d27b8b p174 sets its running head in
#: cm-super sans (SFSS0900, the page number SFSX0900); read as plain text it
#: was set in the body's serif and every glyph of it was flagged on ink.
_SANS_NAME = re.compile(
    r"sfs[sxio]\d|\bcmss|lmsans|helvetica|nimbussan|arial|heros|"
    r"dejavusans(?!mono)|sourcesans|opensans|firasans|verdana|biolinum", re.I)

#: A SUBSET TAG WITH NO `+`. Producers are supposed to write `ABCDEF+Name`,
#: and `split("+")[-1]` handles that. Some write the six letters with no
#: separator: the board's own judge output carries `WrcvyxSFBX0900` and
#: `NyjrspTimes-Italic`, where a pattern anchored on a word boundary before
#: `SFBX` cannot match.
#:
#: Stripping six letters is NOT safe on its own — `NimbusRomNo9L-Medi` would
#: become `RomNo9L-Medi` and lose the one entry written for it (814). So both
#: forms are offered and a match on either counts.
_SUBSET_TAG = re.compile(r"^[A-Za-z]{6}(?=[A-Z])")


def _faces(fontname: str) -> tuple:
    """The name to test, and the same name without an unseparated subset tag."""
    base = (fontname or "").split("+")[-1]
    stripped = _SUBSET_TAG.sub("", base)
    return (base,) if stripped == base else (base, stripped)


@functools.lru_cache(maxsize=None)
def is_italic(fontname: str) -> bool:
    """True if this font is an italic or slanted face."""
    return any(rx.search(b) for b in _faces(fontname)
               for rx in (_ITALIC_NAME, _LIBERTINE_ITALIC, _CM_SANS_ITALIC, _CASE_ITALIC))


#: Computer Modern's and the EC fonts' slanted ROMAN faces: `\textsl`.
#: (`cmssi`, the sans "italic", is slanted already and stays `\textit`.)
_SLANTED_NAME = re.compile(r"\bcm(sl|bxsl|sltt)\d|\bsf(sl|bl|st)\d", re.I)


@functools.lru_cache(maxsize=None)
def is_slanted(fontname: str) -> bool:
    """True if this font is a slanted roman (CM `cmsl`, EC `sfsl`), not an italic."""
    return any(_SLANTED_NAME.search(b) for b in _faces(fontname))


@functools.lru_cache(maxsize=None)
def is_small_caps(fontname: str) -> bool:
    """True if this font is a small-caps face. See `_SMALLCAPS_NAME`."""
    return any(_SMALLCAPS_NAME.search(b) for b in _faces(fontname))


#: 781e -- moved here from `project_mmd`, where `structure` and `listings`
#: both had to reach into a projector to ask a question about a FONT. The
#: family tests belong together; the regex is unchanged.
_BOLD_NAME = re.compile(
    r"bold|"                          # Times-Bold, Arial,Bold, ...
    # the bold marker ends the stem (a digit or the name's end follows): CM
    # BRIGHT's regular `CMBR10` begins `cmb` and is not bold -- held-out
    # lib:4fe66a01e509 p335's body was read `\textbf` throughout
    r"\bcm(bx|b|ssbx|bxti|bxsl|bsy)(?=\d|\b)|"  # Computer Modern bold family
    r"\b(?:cm|hf)brbx\d*|"            # CM Bright's own bold (cmbrbx, hfbrbx)
    r"\bcmssdc\d*|"                   # CM sans demi condensed
    r"-(bd|bold|semibold|black|heavy)\b|"
    # ...AND WITH ITS WIDTH OR SLANT AFTER IT: Linotype names a bold
    # condensed `-BdCn` and its oblique `-BdCnO` (lib:44e3840fd17e p378's
    # running head, HelveticaNeueLTStd-BdCn, read plain), where `\b` after
    # `Bd` never holds. A medium (`-MdCn`) is not bold.
    r"-(bd|bold|black|heavy)(cn|cond|condensed|ex|ext|o|obl|it)+\d*$|"
    # 814 — URW NAMED TIMES' BOLD "MEDIUM". `\textbf` under `times`/`mathptmx`
    # resolves to `ptmb`, which embeds as `NimbusRomNo9L-Medi` — and that is
    # pdfLaTeX's default Times substitute, so it is the commonest bold face in
    # the corpus: 480 readings in 380 documents, every one of them invisible to
    # this test. Measured over 393 documents using the family, 376 carry BOTH
    # `-Regu` and `-Medi`, which settles which weight `Medi` is; only 4 have
    # `Medi` alone. Scoped to NimbusRomNo9L on purpose — `NimbusSanL` and
    # `NimbusMonL` spell their bold `-Bold`, so a blanket `medium` rule would
    # also catch `NunitoExtraLight-Medium` and `Flama-Ultralight`, which are
    # not bold at all. Same failure class as the CMBX note above.
    r"\bnimbusromno9l-medi|"
    # A truncated `-Bold`, as some producers write it (`NimbusSan-Bol`).
    r"-bol\b|"
    # DEMI IS A BOLD WEIGHT. URW Gothic L, Avant Garde, Bookman, Lucida,
    # Franklin Gothic, Optima, Neutra ... name it `Demi` or `DemiBold`; all
    # 37 such stems in texmap.json are the family's bold. lib:24ebb7777b90
    # p263 (held-out draw, inkdrill-11): URWGothicL-Demi headings read plain,
    # 67 style findings. Anchored on the suffix, so `academica` is not.
    # Subset names carry digits after the weight (`URWGothicL-Demi3`).
    r"demi(bold|italic|ita|obli|sc|cd|cond)*\d*(\b|$)|"
    r"(^|[^a-z])(bd|blk)\d*$",
    re.I,
)


def is_sans_serif(fontname: str) -> bool:
    """True if this font is a sans-serif face (not a typewriter)."""
    key = ("sans", fontname)
    got = _MONO_ANSWERS.get(key)
    if got is None:
        got = (not is_monospace(fontname)
               and any(_SANS_NAME.search(b) for b in _faces(fontname)))
        _MONO_ANSWERS[key] = got
    return got


@functools.lru_cache(maxsize=None)
def is_bold(fontname: str) -> bool:
    """True if this font is a bold face."""
    return any(rx.search(b) for b in _faces(fontname)
               for rx in (_BOLD_NAME, _LIBERTINE_BOLD, _CM_SANS_BOLD, _CASE_BOLD))


def emphasis_for(fontnames, glyphnames=(), has_lowercase: bool = True) -> list:
    r"""The LaTeX wrappers these faces call for, outermost first.

    T-0156. Every face in `fontnames` must agree, or nothing is returned: one
    letter from another subset must not set a whole word bold. See
    `project_mmd._emphasis` for the measurement this comes from — 4,804 glyphs
    on the board set that the ink sets emphasised and our output set plain.

    Typewriter outermost, because it changes the family and bold or italic
    then selects within it; small caps, bold, italic after it.

    HERE rather than in either caller, because there are two: the LaTeX
    projection and the READING's own `text`. The judge sets each line from the
    reading (`judge.py:1269`), so a wrapper that reaches only the `.tex` is
    invisible to it.
    """
    faces = {f for f in fontnames if f}
    if not faces:
        return []
    out = []
    for test, cmd in ((is_monospace, r"\texttt"),
                      (is_sans_serif, r"\textsf"),
                      (is_bold, r"\textbf"),
                      (is_italic, r"\textit")):
        if all(test(f) for f in faces):
            # SLANTED ROMAN IS NOT ITALIC. CMSL8 on lib:d68e0271bd4d p334
            # (`CMel`, `OMel`) was written `\textit`, which sets CMTI's
            # cursive shapes; the page has upright roman letters sheared.
            if cmd == r"\textit" and all(is_slanted(f) for f in faces):
                cmd = r"\textsl"
            out.append(cmd)
    #: SMALL CAPS, which a font may carry in its NAME or in its glyph names.
    #:
    #: `libertine` has no separate small-caps font: `LinLibertineT` keeps them
    #: as glyphs named `e.sc`, `i.sc`, `n.sc`. MEASURED on the board set, 54
    #: such glyphs, all on 1805.01788 p3, in the heads of its two definitions.
    #:
    #: NOT "every glyph is `.sc`", which fails on the real shape. Those spans
    #: read 'Definition 1 (Equity of Attention).' with names `D, e.sc, f.sc,
    #: i.sc, n.sc, one, parenleft, E, q.sc_u.sc, …` — a small-cap word is set
    #: with its first letter a FULL capital, which is exactly what `\textsc`
    #: renders, leaving capitals, digits and punctuation alone.
    #:
    #: The test is: at least one `.sc` glyph and NO PLAIN LOWERCASE glyph,
    #: since a lowercase letter cannot occur inside `\textsc` and one of them
    #: contradicts the claim. Measured on those two spans: 23 and 31 `.sc`
    #: glyphs and zero plain lowercase in either.
    sc_by_name = any(".sc" in (n or "") for n in glyphnames)
    if all(is_small_caps(f) for f in faces) or (sc_by_name
                                                and not has_lowercase):
        out.insert(1 if out and out[0] in (r"\texttt", r"\textsf") else 0,
                   r"\textsc")
    return out


def _braces_balance(text: str) -> bool:
    """Does every `}` in `text` close a `{` of its own?

    MEASURED on lib:025faeafae2f p153, one line of 189: the page prints a
    literal `}` and the reading's text is `equate 2}!Jz by`. Wrapped, that
    becomes `\textit{equate 2}!Jz by}` — the group closes at the page's own
    brace and a stray `}` is left at the end, which is malformed LaTeX and
    does not survive a round trip either.
    """
    # ...and an ESCAPED brace is the page's character, no group: lib:768c5289d419 p8's `titelbildcaption=\{` in
    # LMMono12 counted one open group and lost its `\texttt`
    depth = 0
    esc = False
    for ch in text:
        if esc:
            esc = False
            continue
        if ch == "\\":
            esc = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def wrap_emphasis(text: str, fontnames, glyphnames=(),
                  has_lowercase: bool = True) -> str:
    r"""`text` wrapped in the commands `emphasis_for` returns, or unchanged.

    A text whose braces do not balance is NOT wrapped: see `_braces_balance`.
    Abstaining costs one line's emphasis on the board set; wrapping it anyway
    writes LaTeX that closes a group in the middle of the line.
    """
    if not text.strip() or not _braces_balance(text):
        return text
    for cmd in reversed(emphasis_for(fontnames, glyphnames, has_lowercase)):
        text = "%s{%s}" % (cmd, text)
    return text


def unwrap_emphasis(text: str) -> str:
    r"""`text` with the face wrappers taken off again, braces and all.

    The reading's `text` carries them for the judge, and the reader's OWN
    classifiers read the start of that string — `\textbf{1.` is not a counter
    shape, and 76 of 0864 p4's `list_item` lines came back as `text` until
    this was applied. Brace-matched, because the wrappers nest and a brace of
    the text's own must survive.

    `docmodel.text_utils.strip_face_wrappers` is the same function on the
    model's side of the seam; the two are deliberately independent, because
    pdfreader does not import docmodel.
    """
    if not text or "\\text" not in text:
        return text
    out: list = []
    opened: list = []
    depth = 0
    i = 0
    n = len(text)
    while i < n:
        for cmd in (r"\textbf{", r"\textit{", r"\textsl{", r"\texttt{",
                    r"\textsc{", r"\textsf{"):
            if text.startswith(cmd, i):
                opened.append(depth)
                depth += 1
                i += len(cmd)
                break
        else:
            ch = text[i]
            if ch == "{":
                depth += 1
                out.append(ch)
            elif ch == "}":
                depth -= 1
                if opened and opened[-1] == depth:
                    opened.pop()
                else:
                    out.append(ch)
            else:
                out.append(ch)
            i += 1
    return "".join(out)


#: Adobe's Symbol encoding on its Latin codes: the Greek letter each one is (`q` is theta, `V` final sigma)
_SYMBOL_LETTERS = {
    "A": ("Alpha", "\u0391"), "B": ("Beta", "\u0392"), "C": ("Chi", "\u03a7"), "D": ("Delta", "\u0394"),
    "E": ("Epsilon", "\u0395"), "F": ("Phi", "\u03a6"), "G": ("Gamma", "\u0393"), "H": ("Eta", "\u0397"),
    "I": ("Iota", "\u0399"), "J": ("theta1", "\u03d1"), "K": ("Kappa", "\u039a"), "L": ("Lambda", "\u039b"),
    "M": ("Mu", "\u039c"), "N": ("Nu", "\u039d"), "O": ("Omicron", "\u039f"), "P": ("Pi", "\u03a0"),
    "Q": ("Theta", "\u0398"), "R": ("Rho", "\u03a1"), "S": ("Sigma", "\u03a3"), "T": ("Tau", "\u03a4"),
    "U": ("Upsilon", "\u03a5"), "V": ("sigma1", "\u03c2"), "W": ("Omega", "\u03a9"), "X": ("Xi", "\u039e"),
    "Y": ("Psi", "\u03a8"), "Z": ("Zeta", "\u0396"),
    "a": ("alpha", "\u03b1"), "b": ("beta", "\u03b2"), "c": ("chi", "\u03c7"), "d": ("delta", "\u03b4"),
    "e": ("epsilon", "\u03b5"), "f": ("phi", "\u03c6"), "g": ("gamma", "\u03b3"), "h": ("eta", "\u03b7"),
    "i": ("iota", "\u03b9"), "j": ("phi1", "\u03d5"), "k": ("kappa", "\u03ba"), "l": ("lambda", "\u03bb"),
    "m": ("mu", "\u03bc"), "n": ("nu", "\u03bd"), "o": ("omicron", "\u03bf"), "p": ("pi", "\u03c0"),
    "q": ("theta", "\u03b8"), "r": ("rho", "\u03c1"), "s": ("sigma", "\u03c3"), "t": ("tau", "\u03c4"),
    "u": ("upsilon", "\u03c5"), "v": ("omega1", "\u03d6"), "w": ("omega", "\u03c9"), "x": ("xi", "\u03be"),
    "y": ("psi", "\u03c8"), "z": ("zeta", "\u03b6"),
}


def symbol_letter(fontname: str | None, glyphname: str | None) -> "tuple[str, str] | None":
    """(glyph name, character) of a Symbol face's glyph that the font names by its Latin CODE: Word's SymbolItalic
    (lib:2ffb2566c9f4 p78) names its theta `q` and its final sigma `V`, which the page means as Symbol's Greek,
    and the reading said `q` and `V`. None for any other font or name."""
    base = (fontname or "").split("+")[-1]
    if not glyphname or not re.match(r"Symbol(?:MT)?(?:[,-]?(?:Italic|Oblique|Bold|BoldItalic))?$", base):
        return None
    return _SYMBOL_LETTERS.get(glyphname)


@functools.lru_cache(maxsize=None)
def family_of(fontname: str) -> str:
    base = fontname.split("+")[-1]
    for rx, label in FAMILY_RULES:
        if rx.search(base):
            return label
    return "text"

class TexToken(NamedTuple):
    latex: str | None   # None when nothing can be emitted for this glyph alone
    kind: str           # atom | delimiter | bigop | accent | fragment | unknown
    package: str | None  # LaTeX package required, if any
    confidence: str     # corpus | unverified | none


UNKNOWN = TexToken(None, "unknown", None, "none")

# --- Greek and named letters shared by the maths alphabets -----------------
_GREEK = {
    "alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta",
    "iota", "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau",
    "upsilon", "phi", "chi", "psi", "omega",
}
# TeX's "variant" glyph names, where the name carries the \var prefix --
# EXCEPT EPSILON, which runs the other way: cmmi's `epsilon1` (code 15) is the
# lunate \epsilon and its `epsilon` (code 34) is \varepsilon (Adobe: epsilon is
# U+03B5 ε, epsilon1 U+03F5 ϵ). Held-out lib:6f8e6028000c p2 sets code 15 and
# read \varepsilon, 7 formula regions not exact for that alone; lib:45f88c7592a6
# p159 sets code 34 and read \epsilon (wkolbe-97, glyphdrill3-66's census).
_VARIANTS = {
    "epsilon": r"\varepsilon",
    "epsilon1": r"\epsilon",
    "theta1": r"\vartheta",
    "rho1": r"\varrho",
    "phi1": r"\varphi",
    "sigma1": r"\varsigma",
}

# --- math-italic (CMMI / MTMI): variables, Greek, a few named symbols ------
_MATH_ITALIC = {
    "lscript": r"\ell", "star": r"\star", "partialdiff": r"\partial",
    # cmmi10 carries the musical symbols at 0x5B-0x5D
    "flat": r"\flat", "natural": r"\natural", "sharp": r"\sharp",
    "weierstrass": r"\wp", "arrowrightleft": r"\rightleftharpoons",
    "vector": r"\vec", "period": ".", "comma": ",", "slash": "/",
    "less": "<", "greater": ">", "parenleft": "(", "parenright": ")",
}

# --- math-symbol (CMSY / MTSYN) -------------------------------------------
_MATH_SYMBOL = {
    "minus": "-", "plus": "+", "equal": "=", "colon": ":", "semicolon": ";",
    "exclam": "!", "bar": r"\mid", "bardbl": r"\|",
    "asteriskmath": r"\ast", "periodcentered": r"\cdot", "multiply": r"\times",
    "plusminus": r"\pm", "minusplus": r"\mp", "prime": r"\prime",
    "logicaland": r"\wedge", "logicalor": r"\vee",
    "intersection": r"\cap", "union": r"\cup",
    "element": r"\in", "owner": r"\ni", "emptyset": r"\emptyset",
    "propersubset": r"\subset", "propersuperset": r"\supset",
    "reflexsubset": r"\subseteq",
    "lessequal": r"\leq", "greaterequal": r"\geq",
    "lessmuch": r"\ll", "greatermuch": r"\gg",
    "similar": r"\sim", "similarequal": r"\simeq", "approxequal": r"\approx",
    # MnSymbol's name for `\cong` (lib:104845e1e023, lib:4333fb33b38b p51; glyphdrill4-49's census)
    "congruent": r"\cong",
    # ...and for the half-em ring: as wide as its `blackcircle` (`\bullet`), 0.48 em at 9.96 pt (lib:104845e1e023 p73)
    "circle": r"\circ",
    # txfonts' own spellings (txsyc): held-out lib:8ca48a6a4709 p130's
    # `TsF \simeq T0[s]` and `\varepsilon \neq 1` came out U+FFFD
    "simequal": r"\simeq", "nequal": r"\neq",
    "equivalence": r"\equiv", "proportional": r"\propto",
    "precedes": r"\prec", "perpendicular": r"\perp",
    "infinity": r"\infty", "nabla": r"\nabla", "radical": r"\surd",
    # cmsy10 slot 0x3E. In a linear-algebra text this is the TRANSPOSE,
    # `A^{\top}`: 3738 occurrences in one 1962-page book.
    "latticetop": r"\top",
    # cmsy10 slot 0x0E: function composition, `f \circ g`. Confirmed against a
    # rendered page showing `f o i` where the source has a composition.
    "openbullet": r"\circ",
    "follows": r"\succ", "followsequal": r"\succeq",
    "precedesequal": r"\preceq",
    "heart": r"\heartsuit", "spade": r"\spadesuit", "club": r"\clubsuit",
    "diamondsuit": r"\diamondsuit",
    "existential": r"\exists", "universal": r"\forall",
    "flat": r"\flat", "sharp": r"\sharp", "natural": r"\natural",
    "triangleleft": r"\triangleleft", "triangleright": r"\triangleright",
    "backslash": r"\backslash", "aleph": r"\aleph", "wreathproduct": r"\wr",
    "triangle": r"\triangle", "diamond": r"\diamond",
    "diamondmath": r"\diamond", "bullet": r"\bullet",
    "circlemultiply": r"\otimes", "circleplus": r"\oplus",
    "circledot": r"\odot", "dagger": r"\dagger",
    "arrowright": r"\rightarrow", "arrowleft": r"\leftarrow",
    "arrowup": r"\uparrow", "arrowdown": r"\downarrow",
    "arrowboth": r"\leftrightarrow", "arrowbothv": r"\updownarrow",
    "arrowdblright": r"\Rightarrow", "arrowdblleft": r"\Leftarrow",
    "arrowdblboth": r"\Leftrightarrow",
    "arrownortheast": r"\nearrow", "arrownorthwest": r"\nwarrow",
    "arrowsoutheast": r"\searrow", "arrowsouthwest": r"\swarrow",
    "turnstileleft": r"\vdash", "turnstileright": r"\dashv",      # cmsy10 codes 0x60, 0x61
    "Ifractur": r"\Im", "Rfractur": r"\Re",
    "angbracketleft": r"\langle", "angbracketright": r"\rangle",
    # 828 — the SAME GLYPH under Adobe's name. Computer Modern calls it
    # `angbracketleft`; Fourier, Utopia and every Type 1 that follows the
    # Adobe glyph list call it `angleleft`. Cahiers GUTenberg 51 is a paper
    # about XML and MathML, so ⟨tag⟩ notation is on nearly every page: 77 of
    # its 93 deferrals were these two names, and each one defers the whole
    # maths span it sits in.
    "angleleft": r"\langle", "angleright": r"\rangle",
    "braceleft": r"\{", "braceright": r"\}",
    "bracketleft": "[", "bracketright": "]",
    "floorright": r"\rfloor", "floorleft": r"\lfloor",
    "ceilingright": r"\rceil", "ceilingleft": r"\lceil",
    "mapsto": r"\mapsto", "arrowhookright": r"\hookrightarrow",
    "arrowhookleft": r"\hookleftarrow",
    "reflexsuperset": r"\supseteq", "section": r"\S",
    "dagger": r"\dagger", "daggerdbl": r"\ddagger",
    # accents, which apply to a following/covered argument
    "circumflex": r"\hat", "tilde": r"\tilde", "bar_accent": r"\bar",
    "caron": r"\check", "macron": r"\bar", "dieresis": r"\ddot",
    # Measured on the PDF2LaTeX dataset: `ring` alone was 30 of 448 crops,
    # mapped for a TEXT family and not for a maths one, though a maths font
    # supplies it just as readily.
    "ring": r"\mathring", "breve": r"\breve", "acute": r"\acute",
    "grave": r"\grave", "dotaccent": r"\dot", "dotacc": r"\dot",   # txsys
}
_SYMBOL_ACCENTS = {"circumflex", "tilde", "caron", "macron", "dieresis",
                   "ring", "breve", "acute", "grave", "dotaccent", "dotacc"}

# 777 -- THE UNICODE SPELLING OF THE SAME ACCENT.
#
# A font that names its glyphs after Unicode calls a combining accent
# `<name>cmb` -- U+0302 COMBINING CIRCUMFLEX ACCENT is `circumflexcmb`.
# MnSymbol does, and page 31 of 2002.06055 sets the author's
# `\newcommand{\cotimes}{\widehat{\otimes}}` as `circlemultiply` with a
# `circumflexcmb` over it. Unmapped, the accent could not compose, the span
# carried an unaccounted glyph, and the whole line -- a numbered item in a
# list of monoidal categories -- came out as an IMAGE CROP:
#
#     $\bullet (\mathrm{Hilb},$ ![unmapped-glyph:circumflexcmb](…jpg)
#
# Every accent in the table above has this twin and none of them was
# listed, so the aliases are DERIVED rather than retyped: a tenth entry
# added above would otherwise need remembering here.
_MATH_SYMBOL.update({name + "cmb": _MATH_SYMBOL[name]
                     for name in _SYMBOL_ACCENTS if name in _MATH_SYMBOL})
_SYMBOL_ACCENTS |= {name + "cmb" for name in tuple(_SYMBOL_ACCENTS)}
# Occurs in the corpus but NOT verified against a font encoding table.
# `circlecopyrt` was refused as unverified. RENDERED at 600dpi from a journal
# front page it is unmistakable: the ring of a copyright sign, with a
# separate `c` from the TEXT font drawn INSIDE it --
#
#     circlecopyrt  CMSY7  x=[177.6, 185.6]
#     c             CMR7   x=[179.8, 183.4]
#
# so `\copyright` in Computer Modern is a composition of two glyphs, not one,
# and refusing the ring dropped the symbol entirely: `2025. (cid:2)c The
# Author(s)`.
_SYMBOL_UNVERIFIED: set = set()

# --- ams-symbol (MSAM / MSBM) ---------------------------------------------
# Ordinary punctuation and operators as a font names them. Needed because a
# fraktur or script font emits its own brackets: measured, `parenleft`,
# `parenright` and `equal` from EUFM10 were 984 of one paper's failures.
# Text-font glyphs a maths formula uses. `dotlessi` is not a typographic
# curiosity: `\hat{\imath}` is set as a CIRCUMFLEX over a DOTLESS I, two
# glyphs, and both were unmapped -- 64 and 27 of one paper's failures. The
# `ff` ligature is one glyph for two letters.
_TEXT_MATHS = {
    "dotlessi": r"\imath", "dotlessj": r"\jmath",
    # newpx's equals (`equalx`, font zplx, family text): held-out
    # lib:840d3e7b6fef p242 printed U+FFFD for `X = {...}`
    "equalx": "=",
    "ff": "ff", "fi": "fi", "fl": "fl", "ffi": "ffi", "ffl": "ffl",
    "quoteright": "'", "quoteleft": "`",
    #: A DASH INSIDE MATHS is the text's dash: `--` there is two binary minus signs (glyphdrill3's cross-check of
    #: this table, 4 places on the 112 board pages, lib:5d4ea20994d0 p139). `\text{--}` prints the page's own
    #: dash in either mode, as `\text{-}` does for the hyphen below.
    "emdash": r"\text{---}", "endash": r"\text{--}",
    #: A HYPHEN IS NOT A MINUS. Both the maths-italic and the text-face paths
    #: read this entry, and a bare `-` inside `$...$` is LaTeX's binary minus:
    #: a wider glyph with its own spacing. lib:c9daf79960c3 p68 reads "p-group",
    #: our reading typed the span as maths and emitted `$p-\mathrm{group}$`, and
    #: 4 of that page's 10 invented rules were this one glyph. `\text{-}` is a
    #: hyphen in either mode, so one entry still serves both paths.
    "hyphen": r"\text{-}", "germandbls": "ss",
}

_TEXT_PUNCT = {
    "parenleft": "(", "parenright": ")",
    "bracketleft": "[", "bracketright": "]",
    "braceleft": r"\{", "braceright": r"\}",
    "equal": "=", "plus": "+", "minus": "-", "slash": "/",
    "backslash": r"\backslash", "bar": r"\mid", "colon": ":",
    "semicolon": ";", "comma": ",", "period": ".", "exclam": "!",
    "question": "?", "at": "@", "percent": r"\%", "numbersign": r"\#",
    "dollar": r"\$", "ampersand": r"\&", "underscore": r"\_",
    "asterisk": "*", "less": "<", "greater": ">",
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}

_AMS = {
    # MnSymbol's name for the prime, verified by rendering `f'` at 500dpi
    # from a 476-page paper where it failed 3239 times.
    "minute": r"\prime", "second": r"\prime\prime",
    "blackcircle": r"\bullet", "ratio": ":", "whitecircle": r"\circ",
    "notequal": r"\neq", "notelement": r"\notin", "nelement": r"\notin",      # txfonts.sty: symbolsC 60
    "harpoonupright": r"\upharpoonright", "harpoonupleft": r"\upharpoonleft",
    "harpoondownright": r"\downharpoonright",
    "harpoondownleft": r"\downharpoonleft",
    # 771 -- THE HORIZONTAL PAIR, and the font names it by its BARBS while
    # LaTeX names it by its arrowheads, so the two read backwards from each
    # other. Settled by rendering, not by the name: 1609.05293 page 11 sets
    # `Cost(Q^{left} <op> Q^{right})` from GDXIPD+MSAM10 cid 10, glyph
    # `harpoonleftright`, and at 12x the top bar carries a RIGHT arrowhead
    # over a bottom bar carrying a LEFT one. Right over left is
    # `\rightleftharpoons`. MathPix reads that document correctly; we
    # emitted `(cid:10)` and deferred the span.
    "harpoonleftright": r"\rightleftharpoons",
    "harpoonrightleft": r"\leftrightharpoons",
    "arrowparrrightleft": r"\rightleftarrows",
    "arrowparrleftright": r"\leftrightarrows",
    "whitediamond": r"\diamond", "blackdiamond": r"\blacklozenge",
    "whitesquare": r"\square", "blacktriangle": r"\blacktriangle",
    "whitetriangle": r"\triangle", "whitestar": r"\star",
    "third": r"\prime\prime\prime",
    # Found by a corpus pass over small crops: the commonest AMS glyph names
    # the table did not carry. `defines` was identified by RENDERING it at
    # 500dpi out of a real page -- it is a triangle over an equals sign,
    # `\triangleq` -- rather than inferred from the name.
    "defines": r"\triangleq",
    "lessorsimilar": r"\lesssim", "greaterorsimilar": r"\gtrsim",
    "lessorequalslant": r"\leqslant", "greaterorequalslant": r"\geqslant",
    "squaresolid": r"\blacksquare", "squareimage": r"\sqsubset",
    "squareoriginal": r"\sqsupset",
    "subsetsqequal": r"\sqsubseteq", "supersetsqequal": r"\sqsupseteq",
    "trianglesolid": r"\blacktriangle", "circlesolid": r"\bullet",
    # msam10's other solid triangles: `trianglerightsld` set as a list bullet
    # (held-out lib:2d00cd5eafc2 p194) read as (cid:3), the drill DEGRADED
    "trianglerightsld": r"\blacktriangleright", "triangleleftsld": r"\blacktriangleleft",
    "triangledownsld": r"\blacktriangledown",
    "lessmuch": r"\lll", "greatermuch": r"\ggg",
    # newtx/newpx symbol fonts (txsya, txsyc, pxsys, zplx), unread on
    # held-out lib:840d3e7b6fef p242 (one of the three worst pages of ours in
    # state 145): the corner quotes of `\ulcorner(true, true)\urcorner`, the
    # `:=` of `x \wedge y := \wedge(x, y)`, a slashed empty set, an equals
    "rightanglenw": r"\ulcorner", "rightanglene": r"\urcorner",
    "check": r"\checkmark",                                      # amsfonts.sty: AMSa "58
    "rightanglesw": r"\llcorner", "rightanglese": r"\lrcorner",
    "colonequal": ":=", "emptysetAlt2": r"\varnothing", "equalx": "=",
    # ...and txsya 26, the tailed arrow of a monomorphism `m : X \rightarrowtail Y`
    # (lib:840d3e7b6fef p241, twice): read as U+FFFD, the drill was DEGRADED
    "arrowtailright": r"\rightarrowtail", "arrowtailleft": r"\leftarrowtail",
    "curlyless": r"\prec", "curlygreater": r"\succ",
    # MSBM "7D `planckover2pi` is the SLASHED h, `\hslash` (amssymb.sty:
    # \DeclareMathSymbol{\hslash}{\mathord}{AMSb}{"7D}); "7E `planckover2pi1`
    # is the barred `\hbar`. Read as `\hbar`, lib:3fe71b4ef018 p328's six
    # slashed h (rendered from the page: a stroke through the ascender) were
    # each a glyph finding inside its formula regions (B11).
    "planckover2pi": r"\hslash", "planckover2pi1": r"\hbar",
    "square": r"\square", "angle": r"\angle",
    "emptyset": r"\varnothing", "approxequal": r"\approx",
    "circleasterisk": r"\circledast",
    # MSAM slanted order relations
    "lessorequalslant": r"\leqslant", "greaterorequalslant": r"\geqslant", "triangleleft": r"\vartriangleleft",
    "triangleright": r"\vartriangleright",
    # txsyb's `notbar`: `(q + 1) \nmid n` on held-out lib:8ca48a6a4709 p130,
    # where MathPix reads the same sign `\nmid` twice; it was unread.
    "notbar": r"\nmid",
}
# `notbar` is NOT an overlay: measured with real width and a gap on both sides,
# so it is a standalone binary relation (very likely "does not divide"). Which
# relation exactly is not verified against the font's encoding, so it abstains.
_AMS_UNVERIFIED = {"anticlockwise", "epsiloninv", "triangleinv",
                   "upslope", "downslope"}
# (MSAM's corners are amsfonts.sty's \ulcorner "70, \urcorner "71, \llcorner "78, \lrcorner "79: arxiv.1102.1889 p37)

# --- math-extension (CMEX / BLEX) -----------------------------------------
# The large operators of cmex10 ("largesymbols"). Each exists in two sizes and
# the glyph name carries which: `circleplusdisplay` and `circleplustext` are
# both `\bigoplus`, set larger in display style. Keying on the BASE name and
# stripping the size suffix covers the whole family at once -- enumerating
# them one at a time is how `circleplusdisplay` came to be missing while
# `circlemultiplydisplay` was present.
#
# Cross-checked against fontmath.ltx, which declares them by slot:
#   \bigodot "4A   \bigoplus "4C   \bigotimes "4E
#   \sum "50  \prod "51  \intop "52  \bigcup "53  \bigcap "54
#   \biguplus "55  \bigwedge "56  \bigvee "57  \coprod "60
#: The big operators a Unicode maths font names by codepoint (see
#: `_project_name`).
_UNICODE_BIGOPS = frozenset({r"\sum", r"\prod", r"\coprod", r"\int", r"\oint", r"\iint",
                             r"\iiint", r"\bigcup", r"\bigcap", r"\bigoplus", r"\bigotimes",
                             r"\bigodot", r"\bigvee", r"\bigwedge", r"\biguplus", r"\bigsqcup"})


_BIGOP_BASE = {
    "summation": r"\sum",
    "product": r"\prod",
    "coproduct": r"\coprod",
    "integral": r"\int",
    "contintegral": r"\oint",
    "union": r"\bigcup",
    "intersection": r"\bigcap",
    "unionmulti": r"\biguplus",
    "unionsq": r"\bigsqcup",
    "logicaland": r"\bigwedge",
    "logicalor": r"\bigvee",
    "circleplus": r"\bigoplus",
    "circlemultiply": r"\bigotimes",
    "circledot": r"\bigodot",
}


#: MnSymbol's big operators: LaTeX, kind, and the largesymbols name that states
#: the same size (`_operator_basename`). Unnamed, they were ordinary glyphs a
#: fifth of an em below their row: 2002.06055 p321's `(\int\xi)(A, X)` left
#: its integral in a line of its own.
_MNSYMBOL_FONT = re.compile(r"(?:^|\+)MnSymbol", re.I)
#: MnSymbol's accents are its WIDE ones: MnSymbol.sty declares `\\widehat`, `\\widetilde`, `\\wideparen` from its
#: largesymbols ('302, '307, '314) and leaves `\\hat`, `\\tilde` to the text font, so every size of these is the wide
#: accent, the smallest included. Outside lib:15f4f02ba4d2 p38 sets the author's `\\widetilde \\calH_n` with
#: `tildecomb`, which went unnamed (a full-size glyph over the `H`); `circumflexcmb` was read as `\\hat`.
_MNSYMBOL_ACCENTS = {"tildecomb": r"\widetilde", "circumflexcmb": r"\widehat", "wideparen": r"\wideparen"}
_MNSYMBOL_ACCENT = re.compile(r"^(tildecomb|circumflexcmb)(?:\.alt[1-4])?$|^(wideparen)[1-5]$")
_MNSYMBOL_OPS = {
    "integral": (r"\int", "bigop", "integraltext"),
    "integral.disp": (r"\int", "bigop", "integraldisplay"),
    "summation": (r"\sum", "bigop", "summationtext"),
    "summation.disp": (r"\sum", "bigop", "summationdisplay"),
    "product": (r"\prod", "bigop", "producttext"),
    "product.disp": (r"\prod", "bigop", "productdisplay"),
    "uni2210": (r"\coprod", "bigop", "coproducttext"),
    "uni2210.disp": (r"\coprod", "bigop", "coproductdisplay"),
    "uni2210.small": (r"\amalg", "atom", None),
    "uni2295.big": (r"\bigoplus", "bigop", "circleplustext"),
    "uni2295.big.disp": (r"\bigoplus", "bigop", "circleplusdisplay"),
}


#: ...and its fences in five sizes, `.alt1` to `.alt4` above the plain one: not
#: a design but `\big` to `\Bigg`. Measured on 2002.06055: `parenleft` 56 px tall,
#: `.alt1` 70, `.alt2` 92 at 600 dpi.
_MNSYMBOL_SIZED = re.compile(r"((?:paren|bracket|brace)(?:left|right)|slash)(?:\.left)?\.alt([1-4])$")


def text_cut_integral(glyphname: str | None, fontname: str | None = None) -> bool:
    """Is this the integral sign cut for TEXT style?"""
    name = glyphname or ""
    return name.split(".")[0] == "integraltext" or (
        name == "integral" and bool(fontname and _MNSYMBOL_FONT.search(fontname)))


def _bigop(name: str) -> tuple[str, str] | None:
    """(latex, style) for a large-operator glyph name, or None."""
    for suffix, style in (("display", "display"), ("text", "text")):
        if name.endswith(suffix):
            base = _BIGOP_BASE.get(name[: -len(suffix)])
            if base:
                return base, style
    return None
_DELIM_SHAPE = {
    "paren": ("(", ")"), "bracket": ("[", "]"),
    "floor": (r"\lfloor", r"\rfloor"), "ceiling": (r"\lceil", r"\rceil"),
    "brace": (r"\{", r"\}"), "angbracket": (r"\langle", r"\rangle"),
    "slash": ("/", "/"),
}
_SIZE_CMD = {"big": r"\big", "Big": r"\Big", "bigg": r"\bigg", "Bigg": r"\Bigg"}
# Pieces of a built-up delimiter: never a token on their own.
_FRAGMENT_SUFFIX = ("tp", "bt", "ex", "mid")
# cmex10 carries each wide accent in three sizes. Only the base `hatwide` was
# listed, so `hatwider` and `hatwidest` -- 10 occurrences in one book -- fell
# through as unknown and deferred whole spans.
_WIDE_ACCENT = {
    "tildewide": r"\widetilde", "tildewider": r"\widetilde",
    "tildewidest": r"\widetilde",
    "hatwide": r"\widehat", "hatwider": r"\widehat",
    "hatwidest": r"\widehat",
}


#: the capital Greek letters set as the Latin letter of the same shape: LaTeX has no `\Alpha` .. `\Zeta`
GREEK_CAPITAL_LATIN = {"Alpha": "A", "Beta": "B", "Epsilon": "E", "Zeta": "Z", "Eta": "H", "Iota": "I", "Kappa": "K",
                       "Mu": "M", "Nu": "N", "Omicron": "O", "Rho": "P", "Tau": "T", "Chi": "X"}


def _math_italic(name: str) -> TexToken:
    # The dotless letters live in the MATHS italic font, not the text one:
    # `\hat{\imath}` is a circumflex over CMMI's `dotlessi`. 85 failures on
    # one paper were these two glyphs.
    if name in _TEXT_MATHS:
        return TexToken(_TEXT_MATHS[name], "atom", None, "corpus")
    if len(name) == 1 and name.isalpha():
        return TexToken(name, "atom", None, "corpus")
    if name in _VARIANTS:
        return TexToken(_VARIANTS[name], "atom", None, "corpus")
    if name in _GREEK:
        cmd = "\\" + name
        return TexToken(cmd, "atom", None, "corpus")
    # A CAPITAL THAT LOOKS LATIN HAS NO COMMAND: `\Tau`, `\Alpha` .. are undefined in LaTeX (glyphdrill4-49's
    # pdflatex check of the table's control words), and a page reading one does not compile. TeX sets the Latin letter.
    if name in GREEK_CAPITAL_LATIN:
        return TexToken(GREEK_CAPITAL_LATIN[name], "atom", None, "corpus")
    if name.lower() in _GREEK and name[0].isupper():
        return TexToken("\\" + name, "atom", None, "corpus")
    if name in _MATH_ITALIC:
        latex = _MATH_ITALIC[name]
        kind = "accent" if name == "vector" else "atom"
        return TexToken(latex, kind, None, "corpus")
    return UNKNOWN


# `negationslash` has ZERO ADVANCE WIDTH: its ink extends outside its box and
# lies over a neighbour, so the box says nothing about which symbol it negates.
# Measured on a Computer Modern number-theory book, it appears immediately
# after an `equal` in some places and immediately before one in others, so the
# attachment side is not decidable from geometry alone here. `\not` PRECEDES
# its symbol in LaTeX, so guessing wrong turns `\neq` into `=\not` -- valid
# LaTeX, different mathematics. It is therefore a kind of its own with NO
# latex: a span containing one defers until composition is implemented.
_OVERLAY = {"negationslash": None, "circlecopyrt": None}

# An overlay composed with what it ENCLOSES or CROSSES. The key is the
# overlay's glyph name and the inner glyph's text.
OVERLAY_PAIRS = {
    ("circlecopyrt", "c"): "©",
    ("circlecopyrt", "R"): "®",
    ("circlecopyrt", "a"): "@",
}


_VARIANT_SUFFIX = re.compile(r"\.(alt\d*|var\d*|sc|ss\d*|oldstyle|fitted)$")


def _math_symbol(name: str) -> TexToken:
    # A font names a second design of the same character with a suffix:
    # `parenright.alt1` beside `parenright`, `uni2032.var` beside `uni2032`.
    # The suffix is a DESIGN choice, not a different character, and 1464
    # brackets on one paper were refused for carrying one.
    name = _VARIANT_SUFFIX.sub("", name)
    if name in _SYMBOL_UNVERIFIED:
        return TexToken(None, "unknown", None, "unverified")
    if name in _OVERLAY:
        return TexToken(None, "overlay", None, "corpus")
    if len(name) == 1 and name.isalpha() and name.isupper():
        # In CMSY the Latin capitals ARE the calligraphic alphabet.
        return TexToken(rf"\mathcal{{{name}}}", "atom", None, "corpus")
    if name in _SYMBOL_ACCENTS:
        return TexToken(_MATH_SYMBOL[name], "accent", None, "corpus")
    if name in _MATH_SYMBOL:
        return TexToken(_MATH_SYMBOL[name], "atom", None, "corpus")
    # A vendor's symbol font carries AMS names too: MathTime's MTSYN holds
    # `subsetsqequal` and `macron` alongside the CMSY set, and refusing them
    # here sent a symbol the table already knows to a crop.
    if name in _AMS:
        return TexToken(_AMS[name], "atom", None, "corpus")
    # A maths font supplies its own BRACKETS and operators: measured, 12333
    # parentheses from MnSymbol10 on one paper, refused by a reader that had
    # them in the plain table.
    if name in _TEXT_PUNCT:
        return TexToken(_TEXT_PUNCT[name], "atom", None, "corpus")
    return UNKNOWN


_TEXT_ACCENT = {
    "circumflex": r"\hat", "caron": r"\check", "tilde": r"\tilde",
    "acute": r"\acute", "grave": r"\grave", "breve": r"\breve",
    "dieresis": r"\ddot", "dotaccent": r"\dot", "ring": r"\mathring",
    "macron": r"\bar",
}


#: Every glyph of a doublestroke font is the double-struck form of one
#: ordinary character, so the projection is the character plus `\mathds`.
#: The digits are named, the letters are not.
_DOUBLESTROKE_CHAR = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
}


#: Computer Modern BOLD EXTENDED, the font `\bf` selects. `CMB10` is the
#: unextended bold roman; both are used the same way.
_BOLD_CM = re.compile(r"CM(BX|B)\d*$", re.I)
#: Latin Modern's upright bold, and the bold italics of CM and Latin Modern
_BOLD_LM = re.compile(r"LMRoman\d*-(?:Bold|Demi)$", re.I)
_BOLD_ITALIC_CM = re.compile(r"CMBXTI\d*$|LMRoman\d*-(?:BoldItalic|BoldOblique|DemiOblique)$", re.I)


#: Glyph names of the digits.
_DIGIT_NAMES = {"zero": "0", "one": "1", "two": "2", "three": "3",
                "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9"}


def _bold_math_glyph(name: str, fontname: str | None) -> "TexToken | None":
    r"""A letter of the BOLD TEXT FONT, used as a maths symbol.

    747 -- a document that writes its vectors and matrices `\bf{t}`, `\bf{F}`,
    `\bf{\Sigma}` sets them from CMBX, which classifies as `text-cm`; and a
    plain letter from a text font has no maths projection, so it came back
    UNKNOWN and took its whole span with it. Measured over the corpus: 582
    such glyphs inside MATH spans, in 12 documents -- `F` 116 times, `n` 79,
    `t` 54, `Sigma` 43.

    wzlxjtu-074 is the clear case. Four of its six equations were lost to
    `\hat{\bf{F}}_n`, and the reason reported was `unmapped-glyph`, not the
    accent: the accent composes, the bold `F` under it does not exist.

    Safe to decide here without knowing the span: prose is emitted from the
    glyph's TEXT (`_run_text`), never from this token, which only a maths
    span reads.

    `\mathbf` and not `\boldsymbol`: it is what the author wrote (`\bf`), it
    needs no package, and it sets uppercase Greek correctly -- checked by
    compiling `$\mathbf{\Sigma}$`, which is clean.
    """
    if not name or not fontname:
        return None
    base = _CM_SUBSET.sub("", fontname)
    # ...AND LATIN MODERN'S BOLD FACES, and a bold ITALIC is `\boldsymbol`
    # (the letter stays italic, as the page sets it): held-out
    # lib:477e5c4130b0 p407 sets `\boldsymbol{b}_{0}` in LMRoman10-BoldItalic
    # and read a plain `b` four times (glyphdrill3-66's census).
    bold_italic = bool(_BOLD_ITALIC_CM.match(base))
    if not (bold_italic or _BOLD_CM.match(base) or _BOLD_LM.match(base)):
        return None
    # J10 -- a digit arrives by its glyph NAME (`one`), and was refused
    # here: 1511 p2709's bold table numbers came out plain inside maths.
    name = _DIGIT_NAMES.get(name, name)
    if bold_italic and len(name) == 1 and name.isalpha():
        return TexToken(rf"\boldsymbol{{{name}}}", "atom", "amsmath", "corpus")
    if len(name) == 1 and (name.isalpha() or name.isdigit()):
        return TexToken(rf"\mathbf{{{name}}}", "atom", None, "corpus")
    if name in _UPPER_GREEK:
        up = "\\" + name
        # only the CAPITALS: those are the Greek a roman font carries, and
        # `\mathbf` over a lowercase Greek would be asking the operators
        # font for a letter it does not have.
        return TexToken(rf"\mathbf{{{up}}}", "atom", None, "corpus")
    return None


#: B13 -- a BOLD maths italic: TeX's `cmmib`, MathTime's `MTMIB`/`MTMBI`.
#: The same marks in any maths italic (the caller asks only for those): tx, newtx, newpx and Libertine's `bmi`
#: (1901.05797 p8's `rntxbmi`), MathTime Pro's `MT2BMIT`. A name that says bold in full, as Latin Modern's
#: `LMMathItalic10-Bold` does (1906.02691 p13, 1602.06844 p5), is `is_bold`'s.
_BOLD_MATH_ITALIC = re.compile(r"cmmib|mtmib|mtmbi|bmi", re.I)
_BOLDABLE = re.compile(r"[A-Za-z]|\\(?:alpha|beta|gamma|delta|epsilon|varepsilon|"
                       r"zeta|eta|theta|vartheta|iota|kappa|lambda|mu|nu|xi|pi|"
                       r"varpi|rho|varrho|sigma|varsigma|tau|upsilon|phi|varphi|"
                       r"chi|psi|omega)")


def _bold_math_italic(tok: "TexToken", fontname: str | None) -> "TexToken | None":
    r"""A letter from a bold maths italic is `\boldsymbol{...}`.

    lib:c57ac038ae5f p293 sets its vectors `r_k`, `p_k`, `x_k` in MathTime's
    MTMIB; read as plain `r` they were 90 style findings, and the narrower
    `r` moved each `r_k^T`'s subscript a point to the left, where the judge
    no longer paired it (B13). `\boldsymbol` (amsmath's bm-free form), not
    `\mathbf`: the letter stays italic, as the page has it.
    """
    if tok.latex is None or not fontname:
        return None
    if not (is_bold(fontname) or any(_BOLD_MATH_ITALIC.search(b) for b in _faces(fontname))):
        return None
    if not _BOLDABLE.fullmatch(tok.latex):
        return None
    return TexToken(rf"\boldsymbol{{{tok.latex}}}", tok.kind, "amsmath",
                    tok.confidence)


def _text_glyph(name: str) -> TexToken:
    """A text font's contribution to a formula.

    A text face supplies the ACCENT and the dotless letter that a composed
    maths accent is built from, and its ligatures stand for two letters.
    """
    if name in _TEXT_ACCENT:
        return TexToken(_TEXT_ACCENT[name], "accent", None, "corpus")
    if name in _TEXT_MATHS:
        return TexToken(_TEXT_MATHS[name], "atom", None, "corpus")
    if name in _TEXT_PUNCT:
        return TexToken(_TEXT_PUNCT[name], "atom", None, "corpus")
    return UNKNOWN


def _math_extension(name: str) -> TexToken:
    big = _bigop(name)
    if big:
        return TexToken(big[0], "bigop", None, "corpus")
    if name in _WIDE_ACCENT:
        return TexToken(_WIDE_ACCENT[name], "accent", None, "corpus")
    if name.startswith("radical"):
        # The radical SIGN only. Its vinculum is a rule, so the extent of the
        # argument is not knowable from this glyph.
        return TexToken(r"\sqrt", "rule", None, "corpus")
    # `barex` is txfonts' (`txexs`) name for `vextendsingle`: the extension
    # piece of a tall `|`. 1805.01788 p3 stacks six of them per side.
    if name in ("vextendsingle", "vextenddouble", "arrowvertex",
                "arrowbt", "arrowtp", "barex"):
        # pieces of a built-up extensible arrow or bar: one LaTeX token is
        # spread over several glyphs, so none of them projects alone
        return TexToken(None, "fragment", None, "corpus")
    if name.startswith("bracehtip"):
        return TexToken(None, "fragment", None, "corpus")
    for shape, (opener, closer) in _DELIM_SHAPE.items():
        if not name.startswith(shape):
            continue
        rest = name[len(shape):]
        for side, glyph in (("left", opener), ("right", closer)):
            if not rest.startswith(side):
                # `braceex` and `slashbig` carry no side
                continue
            suffix = rest[len(side):]
            if suffix in _FRAGMENT_SUFFIX:
                return TexToken(None, "fragment", None, "corpus")
            if suffix in _SIZE_CMD:
                cmd = _SIZE_CMD[suffix] + ("l" if side == "left" else "r")
                return TexToken(cmd + glyph, "delimiter", None, "corpus")
        # A sided-less delimiter such as `slashbig`: `/` is an ordinary
        # symbol, not a fence, so it takes the plain size command with no
        # l/r variant. `\bigl/` would be a syntax error.
        if rest in _SIZE_CMD:
            return TexToken(_SIZE_CMD[rest] + opener, "delimiter", None, "corpus")
        if rest in _FRAGMENT_SUFFIX or rest == "ex":
            return TexToken(None, "fragment", None, "corpus")
    return UNKNOWN


# --- mathabx (matha / mathb / mathx), by CID ---------------------------------
#
# `\\usepackage{mathabx}` REPLACES many standard maths symbols with its own
# fonts, and those fonts reach the reader with no usable glyph names -- the
# name pdfminer reports is a Latin fallback (`matha` slot 0xA5 comes back as
# `ecaron`, the glyph is `\\geq`). Two documents in the corpus load it, and
# they are the two whose mathematics was unreadable: wzlxjtu-001 and -002,
# identical AAAI templates.
#
# TAKEN FROM THE PACKAGE, not inferred. `mathabx.dcl` declares every symbol
# with its font and slot -- `\\DeclareMathSymbol`, `\\DeclareMathDelimiter`,
# `\\DeclareMathAccent`, `\\DeclareMathRadical` -- and this is that file read
# out: 573 (font, slot) -> name pairs. Checked against the corpus: slot 0xA4
# is `leq` and 0xA5 is `geq`, which is what the surrounding formula
# (`\\ell(\\theta_i^*) - l(\\theta^*) \\ge c(1)`) says those glyphs are.
#
# It does NOT cover the slots declared as characters (`+ - = ( ) [ ] / < >`,
# 112 and 113 are `(` and `)`): those are `MATHABX_CHAR`, below.
MATHABX = {
    "matha": {2: 'times', 3: 'div', 4: 'cdotp', 5: 'circ', 6: 'ast', 7: 'coasterisk', 8: 'pm', 9: 'mp', 10: 'ltimes', 11: 'rtimes', 12: 'diamond', 13: 'bullet', 14: 'star', 15: 'varstar', 17: 'equiv', 18: 'sim', 19: 'approx', 20: 'simeq', 21: 'cong', 22: 'asymp', 23: 'divides', 24: 'neq', 25: 'notequiv', 26: 'nsim', 27: 'napprox', 28: 'nsimeq', 29: 'ncong', 30: 'notasymp', 31: 'notdivides', 32: 'neg', 33: 'll', 34: 'gg', 35: 'hash', 36: 'vdash', 37: 'dashv', 38: 'nvdash', 39: 'ndashv', 40: 'vDash', 41: 'Dashv', 42: 'nvDash', 43: 'nDashv', 44: 'Vdash', 45: 'dashV', 46: 'nVdash', 47: 'ndashV', 48: 'degree', 49: 'prime', 50: 'second', 51: 'third', 52: 'fourth', 53: 'flat', 54: 'natural', 55: 'sharp', 56: 'infty', 57: 'propto', 58: 'dagger', 59: 'ddagger', 60: 'ssum', 61: 'sprod', 62: 'amalg', 63: 'sqrt', 64: 'forall', 65: 'complement', 66: 'partial', 67: 'partialslash', 68: 'exists', 69: 'nexists', 70: 'Finv', 71: 'Game', 72: 'emptyset', 73: 'diameter', 74: 'top', 75: 'bot', 76: 'nottop', 77: 'notbot', 78: 'curlywedge', 79: 'curlyvee', 80: 'in', 81: 'owns', 82: 'notin', 83: 'notowner', 84: 'varnotin', 85: 'varnotowner', 86: 'barin', 87: 'ownsbar', 88: 'cap', 89: 'cup', 90: 'uplus', 91: 'sqcap', 92: 'sqcup', 93: 'squplus', 94: 'wedge', 95: 'vee', 96: 'oplus', 97: 'ominus', 98: 'otimes', 99: 'odiv', 100: 'odot', 101: 'ocirc', 102: 'oasterisk', 103: 'ocoasterisk', 104: 'oleft', 105: 'oright', 106: 'otop', 107: 'obot', 108: 'ovoid', 109: 'oslash', 110: 'obackslash', 111: 'otriangleup', 116: 'lbrace', 117: 'rbrace', 118: 'ldbrack', 119: 'rdbrack', 120: 'langle', 121: 'rangle', 122: 'backslash', 124: 'mid', 125: 'Vert', 126: 'vvvert', 127: 'notsign', 128: 'subset', 129: 'supset', 130: 'nsubset', 131: 'nsupset', 132: 'subseteq', 133: 'supseteq', 134: 'nsubseteq', 135: 'nsupseteq', 136: 'subsetneq', 137: 'supsetneq', 138: 'varsubsetneq', 139: 'varsupsetneq', 140: 'subseteqq', 141: 'supseteqq', 142: 'nsubseteqq', 143: 'nsupseteqq', 144: 'subsetneqq', 145: 'supsetneqq', 146: 'varsubsetneqq', 147: 'varsupsetneqq', 148: 'Subset', 149: 'Supset', 150: 'nSubset', 151: 'nSupset', 152: 'triangleleft', 153: 'triangleright', 154: 'ntriangleleft', 155: 'ntriangleright', 156: 'trianglelefteq', 157: 'trianglerighteq', 158: 'ntrianglelefteq', 159: 'ntrianglerighteq', 162: 'nless', 163: 'ngtr', 164: 'leq', 165: 'geq', 166: 'nleq', 167: 'ngeq', 168: 'varleq', 169: 'vargeq', 170: 'nvarleq', 171: 'nvargeq', 172: 'lneq', 173: 'gneq', 174: 'leqq', 175: 'geqq', 176: 'nleqq', 177: 'ngeqq', 178: 'lneqq', 179: 'gneqq', 180: 'lvertneqq', 181: 'gvertneqq', 182: 'eqslantless', 183: 'eqslantgtr', 184: 'neqslantless', 185: 'neqslantgtr', 186: 'lessgtr', 187: 'gtrless', 188: 'lesseqgtr', 189: 'gtreqless', 190: 'lesseqqgtr', 191: 'gtreqqless', 192: 'lesssim', 193: 'gtrsim', 194: 'nlesssim', 195: 'ngtrsim', 196: 'lnsim', 197: 'gnsim', 198: 'lessapprox', 199: 'gtrapprox', 200: 'nlessapprox', 201: 'ngtrapprox', 202: 'lnapprox', 203: 'gnapprox', 204: 'lessdot', 205: 'gtrdot', 206: 'lll', 207: 'ggg', 208: 'leftarrow', 209: 'rightarrow', 210: 'uparrow', 211: 'downarrow', 212: 'nwarrow', 213: 'nearrow', 214: 'swarrow', 215: 'searrow', 216: 'leftrightarrow', 217: 'updownarrow', 218: 'nleftarrow', 219: 'nrightarrow', 220: 'nleftrightarrow', 221: 'relbar', 222: 'mapstochar', 223: 'mapsfromchar', 224: 'leftharpoonup', 225: 'rightharpoonup', 226: 'leftharpoondown', 227: 'rightharpoondown', 228: 'upharpoonleft', 229: 'downharpoonleft', 230: 'upharpoonright', 231: 'downharpoonright', 232: 'leftrightharpoons', 233: 'rightleftharpoons', 234: 'updownharpoons', 235: 'downupharpoons', 240: 'Leftarrow', 241: 'Rightarrow', 242: 'Uparrow', 243: 'Downarrow', 244: 'Leftrightarrow', 245: 'Updownarrow', 246: 'nLeftarrow', 247: 'nRightarrow', 248: 'nLeftrightarrow', 249: 'Relbar', 250: 'Mapstochar', 251: 'Mapsfromchar'},
    "mathb": {0: 'dotplus', 1: 'dotdiv', 2: 'dottimes', 3: 'divdot', 4: 'udot', 5: 'square', 6: 'Asterisk', 7: 'coAsterisk', 8: 'circplus', 9: 'pluscirc', 10: 'convolution', 11: 'divideontimes', 12: 'blackdiamond', 13: 'sqbullet', 14: 'bigstar', 15: 'bigvarstar', 16: 'topdoteq', 17: 'botdoteq', 18: 'dotseq', 19: 'risingdotseq', 20: 'fallingdotseq', 21: 'coloneq', 22: 'eqcolon', 23: 'bumpedeq', 24: 'eqbumped', 25: 'Bumpedeq', 26: 'circeq', 27: 'eqcirc', 28: 'triangleq', 29: 'corresponds', 32: 'between', 33: 'smile', 34: 'frown', 35: 'varhash', 36: 'leftthreetimes', 37: 'rightthreetimes', 38: 'pitchfork', 39: 'bowtie', 40: 'VDash', 41: 'DashV', 42: 'nVDash', 43: 'nDashV', 44: 'Vvdash', 45: 'dashVv', 46: 'nVvash', 47: 'ndashVv', 54: 'therefore', 55: 'because', 56: 'ring', 57: 'dot', 58: 'ddot', 59: 'dddot', 60: 'ddddot', 61: 'angle', 62: 'measuredangle', 63: 'sphericalangle', 64: 'Sun', 65: 'Mercury', 66: 'Venus', 67: 'Earth', 68: 'Mars', 69: 'Jupiter', 70: 'Saturn', 71: 'Uranus', 72: 'Neptune', 73: 'Pluto', 74: 'varEarth', 75: 'leftmoon', 76: 'rightmoon', 77: 'fullmoon', 78: 'newmoon', 79: 'rip', 80: 'Aries', 81: 'Taurus', 82: 'Gemini', 83: 'Cancer', 84: 'Leo', 85: 'Virgo', 86: 'Libra', 87: 'Scorpio', 88: 'Sagittarius', 89: 'Capricornus', 90: 'doublebarwedge', 91: 'veedoublebar', 92: 'doublecap', 93: 'doublecup', 94: 'sqdoublecap', 95: 'sqdoublecup', 96: 'boxplus', 97: 'boxminus', 98: 'boxtimes', 99: 'boxdiv', 100: 'boxdot', 101: 'boxcirc', 102: 'boxasterisk', 103: 'boxcoasterisk', 104: 'boxleft', 105: 'boxright', 106: 'boxtop', 107: 'boxbot', 108: 'boxvoid', 109: 'boxslash', 110: 'boxbackslash', 111: 'boxtriangleup', 112: 'lgroup', 113: 'rgroup', 114: 'lceil', 115: 'rceil', 116: 'lfloor', 117: 'rfloor', 118: 'lcorners', 119: 'rcorners', 120: 'ulcorner', 121: 'urcorner', 122: 'llcorner', 123: 'lrcorner', 126: 'thickvert', 127: 'varnotsign', 128: 'sqsubset', 129: 'sqsupset', 130: 'nsqsubset', 131: 'nsqsupset', 132: 'sqsubseteq', 133: 'sqsupseteq', 134: 'nsqsubseteq', 135: 'nsqsupseteq', 136: 'sqsubsetneq', 137: 'sqsupsetneq', 138: 'varsqsubsetneq', 139: 'varsqsupsetneq', 140: 'sqsubseteqq', 141: 'sqsupseteqq', 142: 'nsqsubseteqq', 143: 'nsqsupseteqq', 144: 'sqsubsetneqq', 145: 'sqsupsetneqq', 146: 'varsqsubsetneqq', 147: 'varsqsupsetneqq', 148: 'sqSubset', 149: 'sqSupset', 150: 'nsqSubset', 151: 'nsqSupset', 152: 'smalltriangleup', 153: 'smalltriangledown', 154: 'smalltriangleleft', 155: 'smalltriangleright', 156: 'blacktriangleup', 157: 'blacktriangledown', 158: 'blacktriangleleft', 159: 'blacktriangleright', 160: 'prec', 161: 'succ', 162: 'nprec', 163: 'nsucc', 164: 'preccurlyeq', 165: 'succcurlyeq', 166: 'npreccurlyeq', 167: 'nsucccurlyeq', 168: 'preceq', 169: 'succeq', 170: 'npreceq', 171: 'nsucceq', 172: 'precneq', 173: 'succneq', 174: 'preceqq', 175: 'succeqq', 176: 'notpreceqq', 177: 'notsucceqq', 178: 'precneqq', 179: 'succneqq', 180: 'precvertneqq', 181: 'succvertneqq', 182: 'curlyeqprec', 183: 'curlyeqsucc', 184: 'ncurlyeqprec', 185: 'ncurlyeqsucc', 192: 'precsim', 193: 'succsim', 194: 'nprecsim', 195: 'nsuccsim', 196: 'precnsim', 197: 'succnsim', 198: 'precapprox', 199: 'succapprox', 200: 'nprecapprox', 201: 'nsuccapprox', 202: 'precnapprox', 203: 'succnapprox', 206: 'llcurly', 207: 'ggcurly', 208: 'leftleftarrows', 209: 'rightrightarrows', 210: 'upuparrows', 211: 'downdownarrows', 212: 'leftrightarrows', 213: 'rightleftarrows', 214: 'updownarrows', 215: 'downuparrows', 216: 'leftleftharpoons', 217: 'rightrightharpoons', 218: 'upupharpoons', 219: 'downdownharpoons', 220: 'leftbarharpoon', 221: 'rightbarharpoon', 222: 'barleftharpoon', 223: 'barrightharpoon', 224: 'leftrightharpoon', 225: 'rightleftharpoon', 226: 'rhook', 227: 'lhook', 228: 'diagup', 229: 'diagdown', 232: 'Lsh', 233: 'Rsh', 234: 'dlsh', 235: 'drsh', 236: 'looparrowleft', 237: 'looparrowright', 238: 'looparrowdownleft', 239: 'looparrowdownright', 240: 'curvearrowleft', 241: 'curvearrowright', 242: 'curvearrowleftright', 243: 'curvearrowbotleft', 244: 'curvearrowbotright', 245: 'curvearrowbotleftright', 246: 'circlearrowleft', 247: 'circlearrowright', 248: 'leftsquigarrow', 249: 'rightsquigarrow', 250: 'leftrightsquigarrow', 252: 'lefttorightarrow', 253: 'righttoleftarrow', 254: 'uptodownarrow', 255: 'downtouparrow'},
    "mathx": {5: 'lmoustache', 7: 'vert', 13: 'rmoustache', 15: 'Vert', 23: 'vvvert', 31: 'thickvert', 32: 'lbrace', 40: 'rbrace', 48: 'ldbrack', 55: 'lfilet', 56: 'rdbrack', 63: 'rfilet', 64: 'smallsum', 65: 'smallprod', 66: 'smallcoprod', 67: 'complement', 68: 'boldcomplement', 69: 'boldcup', 70: 'boldcap', 71: 'boldZ', 72: 'backslash', 74: 'bigboldZ', 80: 'lceil', 84: 'rceil', 88: 'lfloor', 92: 'rfloor', 96: 'sqrt', 97: 'sqrt', 104: 'braceld', 105: 'bracemd', 106: 'bracerd', 107: 'bracexd', 108: 'bracelu', 109: 'bracemu', 110: 'braceru', 111: 'bracexu', 112: 'widehat', 113: 'widecheck', 114: 'widetilde', 115: 'widebar', 116: 'widearrow', 117: 'wideparen', 118: 'lgroup', 119: 'rgroup', 144: 'bigplus', 145: 'bigtimes', 146: 'bigcomplementop', 147: 'bigtruc', 148: 'bigcurt', 149: 'biguplus', 150: 'bigsqcap', 151: 'bigsqcup', 152: 'bigsquplus', 153: 'bigwedge', 154: 'bigvee', 155: 'bigcurlywedge', 156: 'bigcurlyvee', 157: 'uparrow', 158: 'downarrow', 159: 'updownarrow', 173: 'Uparrow', 174: 'Downarrow', 175: 'Updownarrow', 176: 'sum', 177: 'prod', 178: 'coprod', 179: 'intop', 180: 'iintop', 181: 'iiintop', 182: 'ointop', 183: 'oiintop', 192: 'bigoplus', 193: 'bigominus', 194: 'bigotimes', 195: 'bigodiv', 196: 'bigodot', 197: 'bigocirc', 198: 'bigoasterisk', 199: 'bigocoasterisk', 200: 'bigoleft', 201: 'bigoright', 202: 'bigotop', 203: 'bigobot', 204: 'bigovoid', 205: 'bigoslash', 206: 'bigobackslash', 207: 'bigotriangleup', 208: 'bigboxplus', 209: 'bigboxminus', 210: 'bigboxtimes', 211: 'bigboxdiv', 212: 'bigboxdot', 213: 'bigboxcirc', 214: 'bigboxasterisk', 215: 'bigboxcoasterisk', 216: 'bigboxleft', 217: 'bigboxright', 218: 'bigboxtop', 219: 'bigboxbot', 220: 'bigboxvoid', 221: 'bigboxslash', 222: 'bigboxbackslash', 223: 'bigboxtriangleup'},
}

_MATHABX_FONT = re.compile(r"^(?:[A-Z]{6}\+)?TeX-(math[abx])\d+$")


def names_untrusted(fontname: str | None) -> bool:
    r"""True for a font whose glyph NAMES are a Latin fallback, not its glyphs.

    `TeX-matha12` hands pdfminer StandardEncoding names while drawing
    something else entirely, and the fallback is not always ASCII: on
    lib:c9daf79960c3 p68 it reports `“` for `=`, `Ñ` for
    `\rightarrow`, `´` for `\acute`. These are exactly the fonts
    `tex_slot` and `mathabx_name` exist to correct, so for them the corrected
    identity always outranks `g.text`.
    """
    if not fontname:
        return False
    if _MATHABX_FONT.match(fontname):
        return True
    base = fontname.split("+")[-1].lower()
    return any(base.startswith(fam.lower()) for fam, _slot in _TEX_SLOTS)


#: The slots `mathabx.dcl` declares as a CHARACTER, not a command (`\\DeclareMathSymbol{+}{2}{matha}{"00}`). The
#: read-out above kept only the `\\name` declarations, so mathabx's own `+ - = ( ) [ ] / < >` had no identity and
#: arrived as the font's StandardEncoding fallback: `\\acute` for minus, `ą` for `>` (outside lib:0d07a4c85fb2 p12,
#: where 468 of 3,440 inline formulas of an ink-agreeing merge census matched their source below 0.8).
#: `*` (0x06) and `|` (0x7C) stay `\\ast` and `\\mid`, which the same file declares at those slots.
MATHABX_CHAR = {
    "matha": {0x00: "+", 0x01: "-", 0x10: "=", 0x70: "(", 0x71: ")", 0x72: "[", 0x73: "]", 0x7B: "/",
              0xA0: "<", 0xA1: ">"},
}


def mathabx_name(fontname: str | None, cid: int) -> str | None:
    """The mathabx symbol name for a CID, from the package's own tables."""
    if not fontname or cid < 0:
        return None
    m = _MATHABX_FONT.match(fontname)
    return MATHABX.get(m.group(1), {}).get(cid) if m else None


#: ...and by cmex's names WITH THEIR SIZE, so the reader hangs them as it hangs cmex's: `mathx10.tfm` gives the
#: display \\sum height 0.05 and depth 1.45, the display \\int depth 2.222, the text \\sum depth 1.0, and centred on the
#: maths axis (0.25 em) that is 0.95, 1.36 and 0.75 em above the row -- the raises `_bigop_raise` measured for cmex.
#: Named only `summation`, a display's \\sum kept the box of a letter on its own baseline and went to the prose line
#: above it (outside page 0d07a4c8 p12: "We have the estimate $\\sum\\limits_{|j|>K+K^{\\delta}}$").
_MATHX_SIZED_OP = {0xB0: "summationtext", 0xB1: "producttext", 0xB2: "coproducttext", 0xB3: "integraltext",
                   0xB8: "summationdisplay", 0xB9: "productdisplay", 0xBA: "coproductdisplay", 0xBB: "integraldisplay"}

#: mathx's large operators in text size, as the commands that set them (`\\int` is `\\intop\\nolimits`)
_MATHX_BIGOP = {0xB0: r"\sum", 0xB1: r"\prod", 0xB2: r"\coprod", 0xB3: r"\int", 0xB4: r"\iint",
                0xB5: r"\iiint", 0xB6: r"\oint"}


#: mathx's ( ) [ ] in four sizes and as extensible pieces (`mathx10.tfm`: ( is "00-"03 with NEXTLARGER, then
#: "04/"05/"06 its top, bottom and repeat), under Computer Modern's names for the same pieces, so a mathabx fence is
#: read as a cmex one. The declaration file names none of these as symbols, and two it does name are pieces here:
#: its \\lmoustache at "05 is the bottom of a big (. As fallback names they were `dieresis` and `ogonek`, and a
#: display set as U+0308 and U+0328 did not compile.
_MATHX_FENCE = {base + i: side + suffix
                for base, side in ((0x00, "parenleft"), (0x08, "parenright"), (0x10, "bracketleft"), (0x18, "bracketright"))
                for i, suffix in enumerate(("big", "Big", "bigg", "Bigg"))}
#: The extensible pieces: ( is "04 top, "05 bottom, "06 repeat, ) "0C/"0D/"0E, [ "14/"15/"16, ] "1C/"1D/"1E
#: (mathx10.tfm's recipes). Named as cmex's pieces, `_fold_fence_stacks` folds them into the display they enclose.
#: Unnamed they were unread glyphs; named before that fold knew how mathabx's pieces hang, a display kept them as an
#: empty `\\left( \\right)` row of its own (outside page 0d07a4c8 p18, 119 -> 258 findings).
_MATHX_FENCE.update({base + i: side + piece
                     for base, side in ((0x04, "parenleft"), (0x0C, "parenright"), (0x14, "bracketleft"), (0x1C, "bracketright"))
                     for i, piece in enumerate(("tp", "bt", "ex"))})
#: ...and its root sign: \\sqrt is `\\DeclareMathRadical{\\sqrt}{mathx}{"60}{mathx}{"61}`, "61 grows by NEXTLARGER to "62,
#: "63, "64 and then extends from "65 (bottom), "66 (repeat), "67 (top). As cmex's radical names these project as a
#: radical the radicand is hung on; as the declared symbol `\\sqrt` they were an atom, and a display read
#: `\\sqrt\\hspace{..}\\sum`, a root with no argument that did not compile (outside page 0d07a4c8 p12).
_MATHX_FENCE.update({0x60: "radicalbig", 0x61: "radicalbig", 0x62: "radicalBig", 0x63: "radicalbigg",
                     0x64: "radicalBigg", 0x65: "radicalbt", 0x66: "radicalvertex", 0x67: "radicaltp"})


def mathabx_token(fontname: str | None, cid: int) -> "TexToken | None":
    """The token for a mathabx slot: its character (`MATHABX_CHAR`) or its command (`MATHABX`), else None."""
    if not fontname or cid < 0:
        return None
    m = _MATHABX_FONT.match(fontname)
    ch = MATHABX_CHAR.get(m.group(1), {}).get(cid) if m else None
    if ch:
        return TexToken(ch, "atom", None, "corpus")
    if m and (m.group(1) == "mathx" and cid in _MATHX_FENCE or m.group(1) == "matha" and cid == 0x3F):
        return None                     # named by `mathabx_glyph`, projected as cmex's piece of that name
    if m and m.group(1) == "mathx":
        # A LARGE OPERATOR IN DISPLAY SIZE is its text size's NEXTLARGER, eight slots up (`mathx10.tfm`: "B0 -> "B8
        # for \sum through "B7 -> "BF). The declaration file names only the text size, so a display's ∑ and ∫
        # answered UNKNOWN and came out as the fallback names' ÿ and ż (outside page 0d07a4c8 p12).
        big = _MATHX_BIGOP.get(cid - 8 if 0xB8 <= cid <= 0xBF else cid)
        if big:
            return TexToken(big, "bigop", None, "corpus")
    name = mathabx_name(fontname, cid)
    if name and m and m.group(1) == "matha":
        name = _MATHABX_AMS.get(name, name)
    if name in _MATHABX_PLAIN:
        return TexToken(_MATHABX_PLAIN[name], "atom", None, "corpus")
    return TexToken("\\" + name, "atom", "mathabx", "corpus") if name else None


#: THE READING IS AMSSYMB LATEX (coordinator's ruling B, 2026-12-24): where mathabx's name sets another glyph than the
#: same name does under amssymb, the reading writes amssymb's name. mathabx draws \leq \geq \nleq \ngeq slanted (matha
#: "A4-"A7: amssymb's \leqslant ...) and its \varleq \vargeq \nvarleq \nvargeq with a bar ("A8-"AB: amssymb's \leq ...).
#: The judge restores amssymb's meanings after the page's package, so the package's own names drew the other glyph.
#: The same four pairs pdfreader writes since 3e248fd (R-STREAM-68).
#: mathabx names that amsmath + amssymb do not define, written as what they do define (ruling B: a reading is amssymb
#: LaTeX). Only exact equivalents: mathabx's \coloneq is mathtools' \coloneqq, its \ldbrack stmaryrd's \llbracket,
#: and neither package is loaded. A name with no exact equivalent (\widecheck, \vvvert, the corners) stays.
_MATHABX_PLAIN = {"coloneq": ":=", "eqcolon": "=:", "divides": r"\mid", "notdivides": r"\nmid",
                  "dotseq": r"\doteqdot", "ldbrack": r"[\![", "rdbrack": r"]\!]"}

_MATHABX_AMS = {"leq": "leqslant", "geq": "geqslant", "nleq": "nleqslant", "ngeq": "ngeqslant",
                "varleq": "leq", "vargeq": "geq", "nvarleq": "nleq", "nvargeq": "ngeq"}


# --- Computer Modern encodings, by CID ------------------------------------
#
# A subsetted CM font sometimes reaches the reader with NO glyph names at all.
# The identity is still there -- the CID -- because the CM encodings (OT1,
# OML, OMS, OMX) are fixed: CMSY slot 48 is `prime` in every CMSY ever cut.
#
# WHY THIS IS NEEDED, and it is not hypothetical. pdf2mmd's own output
# re-rendered through MathPix and read back gives, for a page it reads
# perfectly in the original:
#
#     CMSY10 cid=0  name=None text='-'   CMMI10 cid=64  name=None text='d'
#     CMSY10 cid=48 name=None text="'"   CMEX10 cid=113 name=None text='q'
#
# -- 24 of 36 maths spans deferred as `unmapped-glyph`, on `\partial`,
# `\prime`, `-` and `\radicalBig`. The FONT is classified correctly; only the
# name is missing.
#
# BUILT FROM THE CORPUS, not from memory. Every (family, cid) pair the 102
# documents resolve by name was collected -- 391 pairs across 8 families --
# and checked for disagreement: ZERO pairs carry two names. The encodings are
# what they are said to be, and this is that evidence written down.
CM_ENCODING = {
    "CMBX": {1: 'Delta', 6: 'Sigma', 8: 'Phi', 11: 'ff', 12: 'fi', 40: 'parenleft', 41: 'parenright', 44: 'comma', 45: 'hyphen', 46: 'period', 48: 'zero', 49: 'one', 50: 'two', 51: 'three', 52: 'four', 53: 'five', 55: 'seven', 56: 'eight', 58: 'colon', 63: 'question', 65: 'A', 66: 'B', 67: 'C', 68: 'D', 69: 'E', 70: 'F', 71: 'G', 72: 'H', 73: 'I', 75: 'K', 76: 'L', 77: 'M', 78: 'N', 79: 'O', 80: 'P', 81: 'Q', 82: 'R', 83: 'S', 84: 'T', 85: 'U', 86: 'V', 88: 'X', 89: 'Y', 90: 'Z', 94: 'circumflex', 97: 'a', 98: 'b', 99: 'c', 100: 'd', 101: 'e', 102: 'f', 103: 'g', 104: 'h', 105: 'i', 106: 'j', 107: 'k', 108: 'l', 109: 'm', 110: 'n', 111: 'o', 112: 'p', 113: 'q', 114: 'r', 115: 's', 116: 't', 117: 'u', 118: 'v', 119: 'w', 120: 'x', 121: 'y', 122: 'z'},
    "CMEX": {0: 'parenleftbig', 1: 'parenrightbig', 2: 'bracketleftbig', 3: 'bracketrightbig', 8: 'braceleftbig', 9: 'bracerightbig', 12: 'vextendsingle', 16: 'parenleftBig', 17: 'parenrightBig', 18: 'parenleftbigg', 19: 'parenrightbigg', 20: 'bracketleftbigg', 21: 'bracketrightbigg', 26: 'braceleftbigg', 32: 'parenleftBigg', 33: 'parenrightBigg', 34: 'bracketleftBigg', 35: 'bracketrightBigg', 48: 'parenlefttp', 49: 'parenrighttp', 50: 'bracketlefttp', 51: 'bracketrighttp', 52: 'bracketleftbt', 53: 'bracketrightbt', 54: 'bracketleftex', 55: 'bracketrightex', 64: 'parenleftbt', 65: 'parenrightbt', 73: 'contintegraldisplay', 80: 'summationtext', 81: 'producttext', 88: 'summationdisplay', 89: 'productdisplay', 90: 'integraldisplay', 101: 'tildewide', 104: 'bracketleftBig', 105: 'bracketrightBig', 112: 'radicalbig', 113: 'radicalBig', 114: 'radicalbigg', 115: 'radicalBigg', 122: 'bracehtipdownleft', 123: 'bracehtipdownright', 124: 'bracehtipupleft', 125: 'bracehtipupright'},
    "CMMI": {11: 'alpha', 12: 'beta', 13: 'gamma', 14: 'delta', 15: 'epsilon1', 16: 'zeta', 17: 'eta', 18: 'theta', 21: 'lambda', 22: 'mu', 23: 'nu', 24: 'xi', 25: 'pi', 26: 'rho', 27: 'sigma', 28: 'tau', 30: 'phi', 31: 'chi', 32: 'psi', 33: 'omega', 34: 'epsilon', 39: 'phi1', 58: 'period', 59: 'comma', 60: 'less', 61: 'slash', 62: 'greater', 63: 'star', 64: 'partialdiff', 65: 'A', 66: 'B', 67: 'C', 68: 'D', 69: 'E', 70: 'F', 71: 'G', 72: 'H', 73: 'I', 74: 'J', 75: 'K', 76: 'L', 77: 'M', 78: 'N', 79: 'O', 80: 'P', 81: 'Q', 82: 'R', 83: 'S', 84: 'T', 85: 'U', 86: 'V', 87: 'W', 88: 'X', 89: 'Y', 90: 'Z', 96: 'lscript', 97: 'a', 98: 'b', 99: 'c', 100: 'd', 101: 'e', 102: 'f', 103: 'g', 104: 'h', 105: 'i', 106: 'j', 107: 'k', 108: 'l', 109: 'm', 110: 'n', 111: 'o', 112: 'p', 113: 'q', 114: 'r', 115: 's', 116: 't', 117: 'u', 118: 'v', 119: 'w', 120: 'x', 121: 'y', 122: 'z'},
    "CMR": {0: 'Gamma', 1: 'Delta', 2: 'Theta', 3: 'Lambda', 5: 'Pi', 6: 'Sigma', 8: 'Phi', 10: 'Omega', 11: 'ff', 12: 'fi', 13: 'fl', 14: 'ffi', 19: 'acute', 22: 'macron', 33: 'exclam', 34: 'quotedblright', 35: 'numbersign', 39: 'quoteright', 40: 'parenleft', 41: 'parenright', 43: 'plus', 44: 'comma', 45: 'hyphen', 46: 'period', 47: 'slash', 48: 'zero', 49: 'one', 50: 'two', 51: 'three', 52: 'four', 53: 'five', 54: 'six', 55: 'seven', 56: 'eight', 57: 'nine', 58: 'colon', 59: 'semicolon', 61: 'equal', 65: 'A', 66: 'B', 67: 'C', 68: 'D', 69: 'E', 70: 'F', 71: 'G', 72: 'H', 73: 'I', 74: 'J', 75: 'K', 76: 'L', 77: 'M', 78: 'N', 79: 'O', 80: 'P', 81: 'Q', 82: 'R', 83: 'S', 84: 'T', 85: 'U', 86: 'V', 87: 'W', 89: 'Y', 90: 'Z', 91: 'bracketleft', 92: 'quotedblleft', 93: 'bracketright', 94: 'circumflex', 96: 'quoteleft', 97: 'a', 98: 'b', 99: 'c', 100: 'd', 101: 'e', 102: 'f', 103: 'g', 104: 'h', 105: 'i', 106: 'j', 107: 'k', 108: 'l', 109: 'm', 110: 'n', 111: 'o', 112: 'p', 113: 'q', 114: 'r', 115: 's', 116: 't', 117: 'u', 118: 'v', 119: 'w', 120: 'x', 121: 'y', 122: 'z', 123: 'endash', 126: 'tilde'},
    "CMSY": {0: 'minus', 1: 'periodcentered', 2: 'multiply', 3: 'asteriskmath', 6: 'plusminus', 7: 'minusplus', 8: 'circleplus', 10: 'circlemultiply', 12: 'circledot', 14: 'openbullet', 15: 'bullet', 17: 'equivalence', 18: 'reflexsubset', 20: 'lessequal', 21: 'greaterequal', 24: 'similar', 25: 'approxequal', 28: 'lessmuch', 33: 'arrowright', 36: 'arrowboth', 39: 'similarequal', 41: 'arrowdblright', 47: 'proportional', 48: 'prime', 49: 'infinity', 50: 'element', 54: 'negationslash', 56: 'universal', 62: 'latticetop', 67: 'C', 68: 'D', 69: 'E', 70: 'F', 72: 'H', 75: 'K', 76: 'L', 77: 'M', 78: 'N', 79: 'O', 80: 'P', 83: 'S', 87: 'W', 88: 'X', 90: 'Z', 91: 'union', 94: 'logicaland', 98: 'floorleft', 99: 'floorright', 102: 'braceleft', 103: 'braceright', 104: 'angbracketleft', 105: 'angbracketright', 106: 'bar', 107: 'bardbl', 110: 'backslash', 112: 'radical', 114: 'nabla', 121: 'dagger'},
    "CMTI": {12: 'fi', 44: 'comma', 45: 'hyphen', 46: 'period', 48: 'zero', 49: 'one', 65: 'A', 66: 'B', 69: 'E', 76: 'L', 80: 'P', 83: 'S', 84: 'T', 97: 'a', 98: 'b', 99: 'c', 100: 'd', 101: 'e', 102: 'f', 103: 'g', 104: 'h', 105: 'i', 106: 'j', 108: 'l', 109: 'm', 110: 'n', 111: 'o', 112: 'p', 114: 'r', 115: 's', 116: 't', 117: 'u', 119: 'w', 120: 'x', 121: 'y'},
    "CMTT": {101: 'e', 113: 'q', 116: 't'},
    "MSAM": {3: 'square'},
}


# --- manfnt, from The TeXbook's own macros --------------------------------
#
# DIFFERENT PROVENANCE FROM CM_ENCODING ABOVE, and kept in its own table for
# that reason. CM_ENCODING is 391 (family, cid) pairs measured across 102
# corpus documents; not one of them uses manfnt, so the corpus could never
# supply these. These come from the one place that is authoritative about
# them: the book that uses the font, whose TeX source sits beside its PDF in
# the library (`texbook.tex`, Twenty-third Printing, February 2021).
#
#   127  '177  \def\dbend{{\manual\char127}}            line 23727
#              "the dangerous bend sign used in this manual appears as
#               character number 127 of font manfnt"        line 2691
#   120  '170  \llap{\manual\char'170...}% triangle in margin   line 23908
#              also 828, 23380, 23911 — the exercise/subheading triangle
#    91  '133  \def\pennyedge{\hbox{\manual\char'133}}   line 15676
#    88  '130  \def\pennytop{...\manual\char'130...}     line 15675
#   the seven logo letters: \def\MF{{\manual META}\-{\manual FONT}}
#                                                            line 23782
#
# The logo letters are their own confirmation: META+FONT needs M,E,T,A,F,O,N
# with T twice, and the measured counts across the book are exactly 2 for
# each of A E F M N O and 4 for T. A table that was guessed would not land
# on that.
#
# WHAT IS DELIBERATELY ABSENT. manfnt also ships codes 97-100 ('141-'144,
# 53 occurrences) and a tail of 104-117 (2 each) that the book's source never
# names. They stay out. Resolving them would mean guessing, and manfnt's
# codes COLLIDE with CMSY's — 104/105 are angle brackets in CMSY and
# something else here — so a guess here prints a wrong glyph in a formula
# instead of leaving a `(cid:N)` a reader can see and count.
MANFNT = {
    88: 'pennytop', 91: 'pennyedge', 120: 'mantriangle', 127: 'dbend',
    65: 'A', 69: 'E', 70: 'F', 77: 'M', 78: 'N', 79: 'O', 84: 'T',
}


# CMSY slot 22, `precedesequal` (`\preceq`). The 102 documents never named
# it, so the table above could not hold it; 0864 p4's first page sets
# `\mathcal{X} \preceq \mathcal{X}'` in a CMSY10 subset with no names, and it
# was the one glyph `drill` reported unread there (verdict DEGRADED, exit 4).
# VERIFIED by rendering that glyph's box at 500 dpi out of the page, not from
# the OMS table -- which agrees, as do the slots the corpus did name around
# it (17 equivalence, 20 lessequal, 21 greaterequal, 24 similar, 28 lessmuch).
CM_ENCODING["CMSY"][22] = "precedesequal"

# SLOTS 0-32 OF OML AND OMS, which the corpus named only in part: CMMI's Greek capitals 0-10 (BaKoMa pages set
# `\Delta` at 1 and `\Phi` at 8), `iota`, `kappa`, `upsilon`; CMSY's binary operators and relations. Taken from the
# built-in encoding of AMS's Type 1 cmmi10.pfb / cmsy10.pfb (TeX Live), which agrees with every one of the corpus's
# own 63 pairs in that range and above it.
CM_ENCODING["CMMI"].update({
    0: 'Gamma', 1: 'Delta', 2: 'Theta', 3: 'Lambda', 4: 'Xi', 5: 'Pi', 6: 'Sigma', 7: 'Upsilon', 8: 'Phi',
    9: 'Psi', 10: 'Omega', 19: 'iota', 20: 'kappa', 29: 'upsilon'})
CM_ENCODING["CMSY"].update({
    4: 'divide', 5: 'diamondmath', 9: 'circleminus', 11: 'circledivide', 13: 'circlecopyrt', 16: 'equivasymptotic',
    19: 'reflexsuperset', 23: 'followsequal', 26: 'propersubset', 27: 'propersuperset', 29: 'greatermuch',
    30: 'precedes', 31: 'follows', 32: 'arrowleft'})

# EVERY SLOT BELOW 128 OF THE CM FONTS, from the built-in encodings of AMS's Type 1 cmr10, cmmi10, cmsy10, cmex10,
# cmbx10, cmti10, cmtt10 and msam10 (TeX Live), where the corpus had named only the slots it met: CMTI's `ff` (11) was
# unnamed, and p1810-miliaraki p10's "Tuffy" read `Tu\ufffdy`; CMR's Xi, Upsilon, Psi (4, 7, 9) were glyphdrill3-db's
# finding (2026-12-16). Every pair the corpus had agrees with these fonts; only slots it had not named are added.
_CM_PFB_SLOTS = {
    "CMBX": {0: 'Gamma', 2: 'Theta', 3: 'Lambda', 4: 'Xi', 5: 'Pi', 7: 'Upsilon', 9: 'Psi', 10: 'Omega', 13: 'fl', 14: 'ffi', 15: 'ffl', 16: 'dotlessi', 17: 'dotlessj', 18: 'grave', 19: 'acute', 20: 'caron', 21: 'breve', 22: 'macron', 23: 'ring', 24: 'cedilla', 25: 'germandbls', 26: 'ae', 27: 'oe', 28: 'oslash', 29: 'AE', 30: 'OE', 31: 'Oslash', 32: 'suppress', 33: 'exclam', 34: 'quotedblright', 35: 'numbersign', 36: 'dollar', 37: 'percent', 38: 'ampersand', 39: 'quoteright', 42: 'asterisk', 43: 'plus', 47: 'slash', 54: 'six', 57: 'nine', 59: 'semicolon', 60: 'exclamdown', 61: 'equal', 62: 'questiondown', 64: 'at', 74: 'J', 87: 'W', 91: 'bracketleft', 92: 'quotedblleft', 93: 'bracketright', 95: 'dotaccent', 96: 'quoteleft', 123: 'endash', 124: 'emdash', 125: 'hungarumlaut', 126: 'tilde', 127: 'dieresis'},
    "CMEX": {4: 'floorleftbig', 5: 'floorrightbig', 6: 'ceilingleftbig', 7: 'ceilingrightbig', 10: 'angbracketleftbig', 11: 'angbracketrightbig', 13: 'vextenddouble', 14: 'slashbig', 15: 'backslashbig', 22: 'floorleftbigg', 23: 'floorrightbigg', 24: 'ceilingleftbigg', 25: 'ceilingrightbigg', 27: 'bracerightbigg', 28: 'angbracketleftbigg', 29: 'angbracketrightbigg', 30: 'slashbigg', 31: 'backslashbigg', 36: 'floorleftBigg', 37: 'floorrightBigg', 38: 'ceilingleftBigg', 39: 'ceilingrightBigg', 40: 'braceleftBigg', 41: 'bracerightBigg', 42: 'angbracketleftBigg', 43: 'angbracketrightBigg', 44: 'slashBigg', 45: 'backslashBigg', 46: 'slashBig', 47: 'backslashBig', 56: 'bracelefttp', 57: 'bracerighttp', 58: 'braceleftbt', 59: 'bracerightbt', 60: 'braceleftmid', 61: 'bracerightmid', 62: 'braceex', 63: 'arrowvertex', 66: 'parenleftex', 67: 'parenrightex', 68: 'angbracketleftBig', 69: 'angbracketrightBig', 70: 'unionsqtext', 71: 'unionsqdisplay', 72: 'contintegraltext', 74: 'circledottext', 75: 'circledotdisplay', 76: 'circleplustext', 77: 'circleplusdisplay', 78: 'circlemultiplytext', 79: 'circlemultiplydisplay', 82: 'integraltext', 83: 'uniontext', 84: 'intersectiontext', 85: 'unionmultitext', 86: 'logicalandtext', 87: 'logicalortext', 91: 'uniondisplay', 92: 'intersectiondisplay', 93: 'unionmultidisplay', 94: 'logicalanddisplay', 95: 'logicalordisplay', 96: 'coproducttext', 97: 'coproductdisplay', 98: 'hatwide', 99: 'hatwider', 100: 'hatwidest', 102: 'tildewider', 103: 'tildewidest', 106: 'floorleftBig', 107: 'floorrightBig', 108: 'ceilingleftBig', 109: 'ceilingrightBig', 110: 'braceleftBig', 111: 'bracerightBig', 116: 'radicalbt', 117: 'radicalvertex', 118: 'radicaltp', 119: 'arrowvertexdbl', 120: 'arrowtp', 121: 'arrowbt', 126: 'arrowdbltp', 127: 'arrowdblbt'},
    "CMMI": {35: 'theta1', 36: 'pi1', 37: 'rho1', 38: 'sigma1', 40: 'arrowlefttophalf', 41: 'arrowleftbothalf', 42: 'arrowrighttophalf', 43: 'arrowrightbothalf', 44: 'arrowhookleft', 45: 'arrowhookright', 46: 'triangleright', 47: 'triangleleft', 48: 'zerooldstyle', 49: 'oneoldstyle', 50: 'twooldstyle', 51: 'threeoldstyle', 52: 'fouroldstyle', 53: 'fiveoldstyle', 54: 'sixoldstyle', 55: 'sevenoldstyle', 56: 'eightoldstyle', 57: 'nineoldstyle', 91: 'flat', 92: 'natural', 93: 'sharp', 94: 'slurbelow', 95: 'slurabove', 123: 'dotlessi', 124: 'dotlessj', 125: 'weierstrass', 126: 'vector', 127: 'tie'},
    "CMR": {4: 'Xi', 7: 'Upsilon', 9: 'Psi', 15: 'ffl', 16: 'dotlessi', 17: 'dotlessj', 18: 'grave', 20: 'caron', 21: 'breve', 23: 'ring', 24: 'cedilla', 25: 'germandbls', 26: 'ae', 27: 'oe', 28: 'oslash', 29: 'AE', 30: 'OE', 31: 'Oslash', 32: 'suppress', 36: 'dollar', 37: 'percent', 38: 'ampersand', 42: 'asterisk', 60: 'exclamdown', 62: 'questiondown', 63: 'question', 64: 'at', 88: 'X', 95: 'dotaccent', 124: 'emdash', 125: 'hungarumlaut', 127: 'dieresis'},
    "CMSY": {34: 'arrowup', 35: 'arrowdown', 37: 'arrownortheast', 38: 'arrowsoutheast', 40: 'arrowdblleft', 42: 'arrowdblup', 43: 'arrowdbldown', 44: 'arrowdblboth', 45: 'arrownorthwest', 46: 'arrowsouthwest', 51: 'owner', 52: 'triangle', 53: 'triangleinv', 55: 'mapsto', 57: 'existential', 58: 'logicalnot', 59: 'emptyset', 60: 'Rfractur', 61: 'Ifractur', 63: 'perpendicular', 64: 'aleph', 65: 'A', 66: 'B', 71: 'G', 73: 'I', 74: 'J', 81: 'Q', 82: 'R', 84: 'T', 85: 'U', 86: 'V', 89: 'Y', 92: 'intersection', 93: 'unionmulti', 95: 'logicalor', 96: 'turnstileleft', 97: 'turnstileright', 100: 'ceilingleft', 101: 'ceilingright', 108: 'arrowbothv', 109: 'arrowdblbothv', 111: 'wreathproduct', 113: 'coproduct', 115: 'integral', 116: 'unionsq', 117: 'intersectionsq', 118: 'subsetsqequal', 119: 'supersetsqequal', 120: 'section', 122: 'daggerdbl', 123: 'paragraph', 124: 'club', 125: 'diamond', 126: 'heart', 127: 'spade'},
    "CMTI": {0: 'Gamma', 1: 'Delta', 2: 'Theta', 3: 'Lambda', 4: 'Xi', 5: 'Pi', 6: 'Sigma', 7: 'Upsilon', 8: 'Phi', 9: 'Psi', 10: 'Omega', 11: 'ff', 13: 'fl', 14: 'ffi', 15: 'ffl', 16: 'dotlessi', 17: 'dotlessj', 18: 'grave', 19: 'acute', 20: 'caron', 21: 'breve', 22: 'macron', 23: 'ring', 24: 'cedilla', 25: 'germandbls', 26: 'ae', 27: 'oe', 28: 'oslash', 29: 'AE', 30: 'OE', 31: 'Oslash', 32: 'suppress', 33: 'exclam', 34: 'quotedblright', 35: 'numbersign', 36: 'sterling', 37: 'percent', 38: 'ampersand', 39: 'quoteright', 40: 'parenleft', 41: 'parenright', 42: 'asterisk', 43: 'plus', 47: 'slash', 50: 'two', 51: 'three', 52: 'four', 53: 'five', 54: 'six', 55: 'seven', 56: 'eight', 57: 'nine', 58: 'colon', 59: 'semicolon', 60: 'exclamdown', 61: 'equal', 62: 'questiondown', 63: 'question', 64: 'at', 67: 'C', 68: 'D', 70: 'F', 71: 'G', 72: 'H', 73: 'I', 74: 'J', 75: 'K', 77: 'M', 78: 'N', 79: 'O', 81: 'Q', 82: 'R', 85: 'U', 86: 'V', 87: 'W', 88: 'X', 89: 'Y', 90: 'Z', 91: 'bracketleft', 92: 'quotedblleft', 93: 'bracketright', 94: 'circumflex', 95: 'dotaccent', 96: 'quoteleft', 107: 'k', 113: 'q', 118: 'v', 122: 'z', 123: 'endash', 124: 'emdash', 125: 'hungarumlaut', 126: 'tilde', 127: 'dieresis'},
    "CMTT": {0: 'Gamma', 1: 'Delta', 2: 'Theta', 3: 'Lambda', 4: 'Xi', 5: 'Pi', 6: 'Sigma', 7: 'Upsilon', 8: 'Phi', 9: 'Psi', 10: 'Omega', 11: 'arrowup', 12: 'arrowdown', 13: 'quotesingle', 14: 'exclamdown', 15: 'questiondown', 16: 'dotlessi', 17: 'dotlessj', 18: 'grave', 19: 'acute', 20: 'caron', 21: 'breve', 22: 'macron', 23: 'ring', 24: 'cedilla', 25: 'germandbls', 26: 'ae', 27: 'oe', 28: 'oslash', 29: 'AE', 30: 'OE', 31: 'Oslash', 32: 'visiblespace', 33: 'exclam', 34: 'quotedbl', 35: 'numbersign', 36: 'dollar', 37: 'percent', 38: 'ampersand', 39: 'quoteright', 40: 'parenleft', 41: 'parenright', 42: 'asterisk', 43: 'plus', 44: 'comma', 45: 'hyphen', 46: 'period', 47: 'slash', 48: 'zero', 49: 'one', 50: 'two', 51: 'three', 52: 'four', 53: 'five', 54: 'six', 55: 'seven', 56: 'eight', 57: 'nine', 58: 'colon', 59: 'semicolon', 60: 'less', 61: 'equal', 62: 'greater', 63: 'question', 64: 'at', 65: 'A', 66: 'B', 67: 'C', 68: 'D', 69: 'E', 70: 'F', 71: 'G', 72: 'H', 73: 'I', 74: 'J', 75: 'K', 76: 'L', 77: 'M', 78: 'N', 79: 'O', 80: 'P', 81: 'Q', 82: 'R', 83: 'S', 84: 'T', 85: 'U', 86: 'V', 87: 'W', 88: 'X', 89: 'Y', 90: 'Z', 91: 'bracketleft', 92: 'backslash', 93: 'bracketright', 94: 'asciicircum', 95: 'underscore', 96: 'quoteleft', 97: 'a', 98: 'b', 99: 'c', 100: 'd', 102: 'f', 103: 'g', 104: 'h', 105: 'i', 106: 'j', 107: 'k', 108: 'l', 109: 'm', 110: 'n', 111: 'o', 112: 'p', 114: 'r', 115: 's', 117: 'u', 118: 'v', 119: 'w', 120: 'x', 121: 'y', 122: 'z', 123: 'braceleft', 124: 'bar', 125: 'braceright', 126: 'asciitilde', 127: 'dieresis'},
    "MSAM": {0: 'squaredot', 1: 'squareplus', 2: 'squaremultiply', 4: 'squaresolid', 5: 'squaresmallsolid', 6: 'diamond', 7: 'diamondsolid', 8: 'clockwise', 9: 'anticlockwise', 10: 'harpoonleftright', 11: 'harpoonrightleft', 12: 'squareminus', 13: 'forces', 14: 'forcesbar', 15: 'satisfies', 16: 'dblarrowheadright', 17: 'dblarrowheadleft', 18: 'dblarrowleft', 19: 'dblarrowright', 20: 'dblarrowup', 21: 'dblarrowdwn', 22: 'harpoonupright', 23: 'harpoondownright', 24: 'harpoonupleft', 25: 'harpoondownleft', 26: 'arrowtailright', 27: 'arrowtailleft', 28: 'arrowparrleftright', 29: 'arrowparrrightleft', 30: 'shiftleft', 31: 'shiftright', 32: 'squiggleright', 33: 'squiggleleftright', 34: 'curlyleft', 35: 'curlyright', 36: 'circleequal', 37: 'followsorequal', 38: 'greaterorsimilar', 39: 'greaterorapproxeql', 40: 'multimap', 41: 'therefore', 42: 'because', 43: 'equalsdots', 44: 'defines', 45: 'precedesorequal', 46: 'lessorsimilar', 47: 'lessorapproxeql', 48: 'equalorless', 49: 'equalorgreater', 50: 'equalorprecedes', 51: 'equalorfollows', 52: 'precedesorcurly', 53: 'lessdblequal', 54: 'lessorequalslant', 55: 'lessorgreater', 56: 'primereverse', 57: 'axisshort', 58: 'equaldotrightleft', 59: 'equaldotleftright', 60: 'followsorcurly', 61: 'greaterdblequal', 62: 'greaterorequalslant', 63: 'greaterorless', 64: 'squareimage', 65: 'squareoriginal', 66: 'triangleright', 67: 'triangleleft', 68: 'trianglerightequal', 69: 'triangleleftequal', 70: 'star', 71: 'between', 72: 'triangledownsld', 73: 'trianglerightsld', 74: 'triangleleftsld', 75: 'arrowaxisright', 76: 'arrowaxisleft', 77: 'triangle', 78: 'trianglesolid', 79: 'triangleinv', 80: 'ringinequal', 81: 'lessequalgreater', 82: 'greaterlessequal', 83: 'lessdbleqlgreater', 84: 'greaterdbleqlless', 85: 'Yen', 86: 'arrowtripleright', 87: 'arrowtripleleft', 88: 'check', 89: 'orunderscore', 90: 'nand', 91: 'perpcorrespond', 92: 'angle', 93: 'measuredangle', 94: 'sphericalangle', 95: 'proportional', 96: 'smile', 97: 'frown', 98: 'subsetdbl', 99: 'supersetdbl', 100: 'uniondbl', 101: 'intersectiondbl', 102: 'uprise', 103: 'downfall', 104: 'multiopenleft', 105: 'multiopenright', 106: 'subsetdblequal', 107: 'supersetdblequal', 108: 'difference', 109: 'geomequivalent', 110: 'muchless', 111: 'muchgreater', 112: 'rightanglenw', 113: 'rightanglene', 114: 'circleR', 115: 'circleS', 116: 'fork', 117: 'dotplus', 118: 'revsimilar', 119: 'revasymptequal', 120: 'rightanglesw', 121: 'rightanglese', 122: 'maltesecross', 123: 'complement', 124: 'intercal', 125: 'circlering', 126: 'circleasterisk', 127: 'circleminus'},
}
for _w, _slots in _CM_PFB_SLOTS.items():
    for _c, _n in _slots.items():
        CM_ENCODING[_w].setdefault(_c, _n)

#: TEX'S CORK ENCODING (T1), slot -> glyph name: the 256 names of `ec.enc` (dvips base, "24feb10"), copied, not
#: collected. dvips names the glyphs of a bitmap (Type 3) font after their codes, `a0` .. `a255`, and states no
#: ToUnicode; a reader then takes StandardEncoding as the base, which answers ASCII below 128 and nothing for ü (252),
#: ä (228), ö (246), ß (255) or the fi ligature (28). A TeX font with a code from 128 is a 256-slot font, and for Latin
#: text that is T1: Latin-1 would read 255 as ÿ. lib:6f8e6028000c p2 read `Bewertungsschl\ufffdssel`.
CORK_ENCODING = (
    'grave', 'acute', 'circumflex', 'tilde', 'dieresis', 'hungarumlaut', 'ring', 'caron',
    'breve', 'macron', 'dotaccent', 'cedilla', 'ogonek', 'quotesinglbase', 'guilsinglleft', 'guilsinglright',
    'quotedblleft', 'quotedblright', 'quotedblbase', 'guillemotleft', 'guillemotright', 'endash', 'emdash', 'cwm',
    'perthousandzero', 'dotlessi', 'dotlessj', 'ff', 'fi', 'fl', 'ffi', 'ffl',
    'visiblespace', 'exclam', 'quotedbl', 'numbersign', 'dollar', 'percent', 'ampersand', 'quoteright',
    'parenleft', 'parenright', 'asterisk', 'plus', 'comma', 'hyphen', 'period', 'slash',
    'zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven',
    'eight', 'nine', 'colon', 'semicolon', 'less', 'equal', 'greater', 'question',
    'at', 'A', 'B', 'C', 'D', 'E', 'F', 'G',
    'H', 'I', 'J', 'K', 'L', 'M', 'N', 'O',
    'P', 'Q', 'R', 'S', 'T', 'U', 'V', 'W',
    'X', 'Y', 'Z', 'bracketleft', 'backslash', 'bracketright', 'asciicircum', 'underscore',
    'quoteleft', 'a', 'b', 'c', 'd', 'e', 'f', 'g',
    'h', 'i', 'j', 'k', 'l', 'm', 'n', 'o',
    'p', 'q', 'r', 's', 't', 'u', 'v', 'w',
    'x', 'y', 'z', 'braceleft', 'bar', 'braceright', 'asciitilde', 'hyphen',
    'Abreve', 'Aogonek', 'Cacute', 'Ccaron', 'Dcaron', 'Ecaron', 'Eogonek', 'Gbreve',
    'Lacute', 'Lcaron', 'Lslash', 'Nacute', 'Ncaron', 'Eng', 'Ohungarumlaut', 'Racute',
    'Rcaron', 'Sacute', 'Scaron', 'Scedilla', 'Tcaron', 'Tcedilla', 'Uhungarumlaut', 'Uring',
    'Ydieresis', 'Zacute', 'Zcaron', 'Zdotaccent', 'IJ', 'Idotaccent', 'dcroat', 'section',
    'abreve', 'aogonek', 'cacute', 'ccaron', 'dcaron', 'ecaron', 'eogonek', 'gbreve',
    'lacute', 'lcaron', 'lslash', 'nacute', 'ncaron', 'eng', 'ohungarumlaut', 'racute',
    'rcaron', 'sacute', 'scaron', 'scedilla', 'tcaron', 'tcedilla', 'uhungarumlaut', 'uring',
    'ydieresis', 'zacute', 'zcaron', 'zdotaccent', 'ij', 'exclamdown', 'questiondown', 'sterling',
    'Agrave', 'Aacute', 'Acircumflex', 'Atilde', 'Adieresis', 'Aring', 'AE', 'Ccedilla',
    'Egrave', 'Eacute', 'Ecircumflex', 'Edieresis', 'Igrave', 'Iacute', 'Icircumflex', 'Idieresis',
    'Eth', 'Ntilde', 'Ograve', 'Oacute', 'Ocircumflex', 'Otilde', 'Odieresis', 'OE',
    'Oslash', 'Ugrave', 'Uacute', 'Ucircumflex', 'Udieresis', 'Yacute', 'Thorn', 'Germandbls',
    'agrave', 'aacute', 'acircumflex', 'atilde', 'adieresis', 'aring', 'ae', 'ccedilla',
    'egrave', 'eacute', 'ecircumflex', 'edieresis', 'igrave', 'iacute', 'icircumflex', 'idieresis',
    'eth', 'ntilde', 'ograve', 'oacute', 'ocircumflex', 'otilde', 'odieresis', 'oe',
    'oslash', 'ugrave', 'uacute', 'ucircumflex', 'udieresis', 'yacute', 'thorn', 'germandbls',
)
_CODE_NAME = re.compile(r"a(\d{1,3})")


def latin_capital(t: str) -> bool:
    r"""One Latin capital letter, accented or not: `Ö` as well as `O`, never a Greek capital.

    A small-capital word's letters were tested `isascii() and isupper()`, so an umlaut ended it: lib:8dc6142e3c71 p10
    set `\textsc{Schröder}` and read `SCHRÖDER`. ASCII stood for "Latin": a Greek capital beside smaller ones is a
    variable with its index, not a word."""
    import unicodedata
    return len(t) == 1 and unicodedata.name(t, "").startswith("LATIN CAPITAL LETTER")


def cork_glyphname(glyphname: str | None, cid: int) -> str | None:
    """The T1 name of a glyph a font named only after its code (`a252`), or None."""
    m = _CODE_NAME.fullmatch(glyphname or "")
    if not m or int(m.group(1)) != cid or not 0 <= cid < 256:
        return None
    return CORK_ENCODING[cid]

#: BAKOMA'S TRUETYPE CM moves TeX's slots 0-32 out of the control range: 0-9 to 0xA1-0xAA, 10-32 to 0xAD-0xC3
#: (0xAB, 0xAC skipped). A WinAnsi reading of them is `\xa2` for `\Delta`, `\xa9` for `\Phi`, `\xa1` for CMSY's minus
#: (lib:7ab38efe8335). A Type 1 CM font has no code from 128, so the shift touches no other CM font.
BAKOMA_SHIFT = {**{0xA1 + k: k for k in range(10)}, **{0xAD + k: 10 + k for k in range(23)}}
_BAKOMA_MI = re.compile(r"^(?:T[RB]MI|tbmi)\d+", re.I)


def cm_glyphname(fontname: str | None, cid: int, shifted: bool = True) -> str | None:
    """The CM glyph name for a CID, when the font declared none. `shifted=False` for a font that is no BaKoMa
    TrueType (`outline_names.is_type1`): its code from 128 is no moved slot, and the answer is none."""
    if not fontname or cid < 0:
        return None
    w = WORD_CM.get(_CM_SUBSET.sub("", fontname))
    if w:
        return CM_ENCODING[w].get(cid) if cid < 128 else None
    base = _CM_BASE.sub("", _CM_SUBSET.sub("", fontname))
    if _BAKOMA_MI.match(base):
        base = "CMMI"
    if cid >= 128:
        cid = BAKOMA_SHIFT.get(cid, -1) if shifted else -1
    return CM_ENCODING.get(_CM_BOLD_LAYOUT.get(base, base), {}).get(cid)


#: WinAnsi's names for its maths signs: in a maths face they are what they say. lib:a1fc36f4ab01 p19 names its
#: CMMI10 `\mu` at 0xB5 `mu`, lib:7d0e122ab412 p391 its CMSY10 `\cdot` at 0xB7 `periodcentered` (both Type 1 with
#: a WinAnsi `/Differences`), where BaKoMa's shift would read `\theta` and `\leq`.
_WINANSI_MATHS_NAMES = frozenset({"mu", "periodcentered", "multiply", "divide", "plusminus", "logicalnot", "degree"})


def bakoma_maths_shift(fontname: str | None, cid: int, glyphname: str | None = None) -> bool:
    r"""Is this code a BaKoMa maths font's moved TeX slot, whatever name the PDF gives it?

    lib:f7bb72fbcb78 p4/p6 and lib:7ab38efe8335 p4/p7 set BaKoMa's CMSY10, tbmi10-Bold and TRMI10W under
    WinAnsi: the PDF names 0xA1 `exclamdown`, 0xA2 `cent`, 0xA9 `copyright`, and pdfdrill printed `¡ ¢ ©` where the
    page has a minus, a `\Delta`, a `\Phi`. A maths font has no Latin-1 letters, so in a CM maths face (CMSY,
    CMMI, CMEX, BaKoMa's own TRMI/tbmi) a code in the shifted range is the slot, never the name. The text faces
    (CMR, CMTI, ..) keep a Latin-1 name: their `£` may be a real pound sign (glyphdrill3-db, 2026-12-16)."""
    if not fontname or cid not in BAKOMA_SHIFT or glyphname in _WINANSI_MATHS_NAMES:
        return False
    base = _CM_BASE.sub("", _CM_SUBSET.sub("", fontname.split("+")[-1]))
    return bool(_BAKOMA_MI.match(base)) or _CM_BOLD_LAYOUT.get(base, base) in ("CMSY", "CMMI", "CMEX")


#: The Word-made CM fonts (`FAMILY_RULES`) keep CM's layout below 128 and their names nowhere: on held-out
#: lib:a5bfafbb1e44 p8 every code under 128 that carries a ToUnicode carries cmsy's or cmex's character there
#: (Symbols 6 `±`, 112 `√`; Extension 1 `)`, 2 `[`, 3 `]`, 16-21, 90 `∫`, 104 `[`, 105 `]`), and the codes the
#: print shows are CM's too: Symbols 0 the minus (`(\theta + 90^{o}) - 1`, 17 on the page), Extension 0 the big `(`
#: (3). Without the names the big delimiters, which hang below their baseline, were not known as big and joined
#: the row above; and the root sign, built only from a sign named `radical`, had no bar. Their own codes from 128
#: (`(` 133, `=` 136) keep their ToUnicode.
WORD_CM = {"TeX_CM_Maths_Symbols": "CMSY", "TeX_CM_Maths_Extension": "CMEX"}


#: ...and code 0 has no width there: both width tables begin at code 1 (`/FirstChar 1`), so code 0 is given
#: `/MissingWidth` 250, a quarter em, and the minus' box was a third of its ink (`- \hspace{0.52em}4ac` for
#: `- 4ac`). The tables are CM's own (Extension 1 = 458, cmex's `parenrightbig`), so code 0 advances as in CM.
WORD_CM_WIDTH = {"TeX_CM_Maths_Symbols": {0: 0.778}, "TeX_CM_Maths_Extension": {0: 0.458}}


def word_cm_width(fontname: "str | None", cid: int) -> "float | None":
    """The advance, in em, of a Word-made CM code the font's width table leaves out (`WORD_CM_WIDTH`)."""
    return WORD_CM_WIDTH.get(_CM_SUBSET.sub("", fontname or ""), {}).get(cid)


def word_cm_bar(fontname: "str | None", cid: int) -> bool:
    """Extension code 129: a piece of a root's bar, not a character (ToUnicode U+0305, a combining overline).
    The pieces abut and their ink lies from the baseline to 0.04 em above it, the top of the root sign: all 46 on
    lib:a5bfafbb1e44 p8, as TeX's vinculum does."""
    return cid == 129 and bool(fontname) and _CM_SUBSET.sub("", fontname) == "TeX_CM_Maths_Extension"


#: The bold CM maths fonts share their regular face's layout (OMS / OML):
#: held-out lib:265db6b0a169 p110 sets its minus in a nameless CMBSY10 subset
#: (`xy'' + (c - x)y' - ay = 0` read `(c(cid:0)x)y'(cid:0)ay`).
_CM_BOLD_LAYOUT = {"CMBSY": "CMSY", "CMMIB": "CMMI"}


#: T-0156 — THE `esint` FONT HOLDS INTEGRAL SIGNS AND NOTHING ELSE.
#:
#: `esint10` is the `esint` package's `largesymbolsA`: every glyph in it is
#: an integral variant. A subset of it carries no ToUnicode, so pdfminer
#: falls back to a standard encoding and names the glyphs after whatever sits
#: at those codes — on lib:6d90e8d27b8b p174, `TUJKXG+Gdvdkgesint10` gives
#: cid 30 the name `acute` (x8) and cid 31 the name `circumflex` (x7). The
#: reader believed them and wrote accents: that page's L2 reads `'$´ ´$'`.
#:
#: THE OUTLINE DECIDES. Rendered at 600 dpi with the project's own cutter and
#: read: cid 31 is `∫ x dx = ∫ −t dt` and `∫ sin t dt`, cid 30 is
#: `∫ dx/x = ∫ 2dt/t`. Both are a plain `\int` — the width difference, 5.33
#: against 4.53 at 9.6 pt, is the display/text pair a `largesymbols` font
#: keeps for ONE symbol, and in LaTeX one writes `\int` and lets TeX choose.
#:
#: ONLY TWO CIDS, because only two have been rendered and read. The names are
#: the subsetter's and are wrong; the cids are codes in THIS document's
#: encoding, so another producer's esint subset may number its glyphs
#: differently. An esint cid that is not in this table keeps today's answer.
#:
#: THE REFUSAL IS GENERAL and does not depend on the table: a font that holds
#: no accents is not evidence of an accent, whatever name a fallback encoding
#: put on the glyph. That removes the `´`/`ˆ` from the reading even where the
#: symbol cannot yet be named.
_ESINT_FONT = re.compile(r"esint\d*$", re.I)

#: cid -> LaTeX, for `esint` subsets, verified by rendering (see above).
_ESINT_CID = {30: r"\int", 31: r"\int"}

#: T-0156 — WHICH `esint` CUT IS THE DISPLAY ONE, DECIDED BY WIDTH.
#:
#: Both of p174's cids are `\int`: they are the DISPLAY/TEXT pair a
#: `largesymbols` font keeps for one symbol, and TeX sets the display cut on
#: the maths axis and the text cut on the line, so the raise differs. The
#: glyph NAME cannot say which — a subsetter called them `acute` and
#: `circumflex` — and the cid cannot either, because the comment above warns
#: that another producer's subset numbers its glyphs differently.
#:
#: THE FONT SAYS, AND IT IS EMBEDDED. `TUJKXG+Gdvdkgesint10` is Type 1C with
#: a FontFile3, and its own widths are 472 and 556 per 1000 em for the two
#: cuts; the drawn glyphs reproduce that exactly, 4.53 and 5.33 at 9.6 pt.
#: The WIDER cut is the display one — a property of how a largesymbols font
#: is cut, not of this book. So nothing here is keyed to a cid: the caller
#: passes the em-widths of the `\int` glyphs it is grouping and a glyph at
#: the widest of them is the display cut.
#:
#: ONE CUT ALONE IS NOT EVIDENCE of which it is, so it keeps today's answer
#: and is not raised.
#:
#: A per-glyph OUTLINE would settle it with no comparison at all — a display
#: integral's depth below its origin is in the charstring — but pdfminer
#: exposes only the FONT-level bbox (here -29,-2230,1674,25) and the widths,
#: never per-glyph outlines; reading those means interpreting CFF
#: charstrings, which is its own item.
#:
#: The 1.36 em is NOT from this book: it is `_BIGOP_RAISE`'s
#: `integraldisplay`, measured by 750 across 60 documents (n=14).
_ESINT_DISPLAY_RAISE = 1.36


def esint_raise(fontname: "str | None", em_width: float,
                cuts: "tuple" = ()) -> "float | None":
    r"""Ems this `esint` cut is raised, or None when it is not an esint glyph.

    `cuts` are the em-widths of the `\int` glyphs being grouped together. A
    glyph at the widest of several is the display cut; with only one width
    present there is nothing to compare, and the answer is 0.0 — today's
    behaviour, not a guess at the cut that is absent.
    """
    if not _is_esint(fontname):
        return None
    widths = {round(c, 3) for c in cuts}
    if len(widths) < 2:
        return 0.0
    return (_ESINT_DISPLAY_RAISE
            if round(em_width, 3) >= max(widths) else 0.0)


def _is_esint(fontname: "str | None") -> bool:
    """True for the `esint` package's own font, by the name TeX gives it."""
    if not fontname:
        return False
    return bool(_ESINT_FONT.search(fontname.split("+")[-1]))


#: CM's and Latin Modern's maths italic: its capital Greek letters are the
#: ITALIC ones, amsmath's `\varGamma` .. `\varOmega` (TeX's `\Gamma` is
#: CMR's upright letter)
_CM_MATH_ITALIC = re.compile(r"^(?:[A-Z]{6}\+)?(?:CMMI\d*|LMMathItalic\d*-Regular)$", re.I)
_VAR_UPPER = frozenset(r"\%s" % n for n in ("Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi",
                                               "Sigma", "Upsilon", "Phi", "Psi", "Omega"))


def oml_loopy_phi(glyphname: str | None, cid: int) -> bool:
    r"""OML'S CODE 39 IS THE LOOPY PHI, whatever the font calls it: cmmi names it `phi1`, newtxmath's LinLibertineI
    `phi` in Unicode's sense (U+03C6). Read by its name it was \phi, the stroked form (lib:422cdaad4c14 p8, 34
    glyphs; glyphdrill4-49's trace). Code 30, OML's \phi, keeps its name; in T1/OT1 code 39 is the quote, no phi."""
    return glyphname == "phi" and cid == 39


def project(family: str, glyphname: str | None,
            cid: int = -1, fontname: str | None = None) -> TexToken:
    r"""`_project`, with a CM maths italic's capital Greek as `\varGamma`:
    board lib:1a36bfe66b9c p154 sets an italic `Γ` from CMMI10 and our
    `\Gamma` set it upright, its page's last two glyph findings."""
    if family == "math-italic" and oml_loopy_phi(glyphname, cid):
        return TexToken(r"\varphi", "atom", None, "corpus")
    if family == "math-italic" and glyphname and glyphname[-1] == "1" and "\\" + glyphname[:-1] in _VAR_UPPER:
        # MathTime's upright capitals: lib:d01eda628d3e p110's `Gamma1` is printed `\Gamma_{ij}`, not slanted
        return _project(family, glyphname[:-1], cid, fontname)
    tok = _project(family, glyphname, cid, fontname)
    if (tok.latex in _VAR_UPPER and fontname and family == "math-italic"
            and _CM_MATH_ITALIC.match(fontname)):
        return tok._replace(latex="\\var" + tok.latex[1:], package="amsmath")
    return tok


def _project(family: str, glyphname: str | None,
             cid: int = -1, fontname: str | None = None) -> TexToken:
    r"""Map one glyph identity to a LaTeX token.

    Returns UNKNOWN rather than a guess whenever the identity is not stated,
    not in the table, or not verified. A caller must treat `latex is None` as
    "keep the blob" — never as "emit nothing and move on".

    A NAME WITH A VARIANT SUFFIX IS THE SAME GLYPH. PostScript names a font's
    alternates `<name>.<variant>` — `summationtext.1`, `radical.alt` — and the
    tables here are keyed by the base name, so every variant abstained.
    Measured on 1805.01788 p3 (txfonts) WHEN THIS WAS WRITTEN: 21 glyphs named
    `summationtext.1` and `summationdisplay.1` in `ERHUAP+txexs`, every one of
    them a `\sum`, each answered UNKNOWN and then written into the reading as
    pdfminer's literal placeholder text `(cid:205)`. 9 of the board's 24
    born-digital pages carried such placeholders, 61 in all; MathPix had none.

    THAT IS THE DEFECT THIS RULE FIXED, NOT THE STATE OF THE PAGE. Re-measured
    on 2026-11-21: the `.1` alternates map, and the only glyph on 1805.01788 p3
    our reader still cannot name is `barex` in `txexs`, 12 of them — the
    extension piece of a tall `|...|`. Two columns at x 482.8 and 536.5, six
    pieces each, one per line: a single six-piece-high delimiter pair that the
    line splitter cut across six lines. So `barex` must NOT be mapped to a bar
    on its own — that would set six where the page draws one. The pieces at one
    x, consecutive in y, are ONE delimiter, and the six lines are one row.

    The base name is tried only AFTER the full name abstains, so a table that
    does know a variant keeps its own answer.
    """
    if _is_esint(fontname):
        # The font holds integral signs only; see `_ESINT_FONT`. A name from
        # its fallback encoding is not evidence, so the cid decides or
        # nothing does.
        cmd = _ESINT_CID.get(cid)
        return (TexToken(cmd, "bigop", "esint", "corpus") if cmd else UNKNOWN)
    if glyphname in _MNSYMBOL_OPS and fontname and _MNSYMBOL_FONT.search(fontname):
        tex, kind, _ = _MNSYMBOL_OPS[glyphname]
        return TexToken(tex, kind, "MnSymbol", "corpus")
    _acc = _MNSYMBOL_ACCENT.match(glyphname or "")
    if _acc and fontname and _MNSYMBOL_FONT.search(fontname):
        return TexToken(_MNSYMBOL_ACCENTS[_acc.group(1) or _acc.group(2)], "accent", "MnSymbol", "corpus")
    m = _MNSYMBOL_SIZED.match(glyphname or "")
    if m and fontname and _MNSYMBOL_FONT.search(fontname):
        size = ("big", "Big", "bigg", "Bigg")[int(m.group(2)) - 1]
        tok = _math_extension(m.group(1) + size)
        if tok.latex is not None:
            return tok
    # THE ADOBE SYMBOL FONT NAMES ITS GLYPHS BY THE STANDARD LIST. URW's
    # clone `StandardSymL` (and its `-Slant_167`) is what mathptmx and
    # Ghostscript set Greek and `\infty` in; `family_of` calls it text, and
    # `infinity` answered UNKNOWN, so held-out lib:5ff8fa17ee85 p6's every
    # `e_\infty` stopped its display's structure and the line read flat
    # (`I\infty a`; state 146, 0.2495). The name is a character; the
    # character is a token.
    if glyphname and fontname and _ADOBE_SYMBOL.search(fontname):
        ch = agl_char(glyphname)
        lt = greek_latex(glyphname) or (unicode_latex("uni%04X" % ord(ch)) if ch else None)
        if lt:
            return TexToken(lt, "atom", None, "symbol-font")
    # LATEXSYM'S TRIANGLES. lasy slots 1-4 are `\lhd \unlhd \rhd \unrhd`
    # (latexsym.sty), named `a1`..`a4` in the Type 1 font: the `I^\rhd` of
    # lib:5ff8fa17ee85 p6 read `I\ufffd`.
    if glyphname in _LASY_SLOT and fontname and _LASY_FONT.search(fontname):
        return TexToken(_LASY_SLOT[glyphname], "atom", "latexsym", "corpus")
    # A MATHABX GLYPH IS ITS CODE, NOT ITS NAME. `TeX-matha12` reports
    # StandardEncoding names for what it draws (`names_untrusted`), and
    # `mathabx_name` was asked only when there was NO name, so on
    # lib:c9daf79960c3 p68 slot 20 arrived as `guillemotright` and slot 221 as
    # `Yacute`, both answered UNKNOWN, and their displays were refused (6 of
    # the board's 41 early refusals, B2c). The package's own table outranks
    # the fallback name whenever it knows the code.
    abx = mathabx_token(fontname, cid)
    if abx:
        return abx
    # MATHTIME PRO 2'S OWN LAYOUT. Its symbol and italic fonts hold the
    # brackets, the comma, `+` and `=` at letters' and punctuation's codes,
    # which no TeX encoding has there: held-out lib:2e7715ad935a p202 read
    # `q \mathcal{D} 5` for `q = 5`, `f .S/` for `f(S)` and an ogonek for
    # alpha (0.0639 under inkdrill 9584d6e's MT2 wildcard), board
    # lib:3c16fac66fdd p370 the same on its page 1. The table is the C
    # route's (pdf2mmd3 d821609 src/symbols.c), read there against the ink of
    # that page; only the codes it lists, and the low control names first.
    if fontname and glyphname is not None:
        mt = mtpro2_layout(fontname, glyphname, cid)
        if mt is not None:
            return mt
    # AN MTPRO2 FONT NAMES ITS SLOTS BY THE STANDARD ENCODING, so a
    # punctuation name is a POSITION in the TeX encoding, not that
    # character: MT2SYT's `exclam` is slot 33, cmsy's `\rightarrow`, and
    # board lib:3c16fac66fdd p370's list arrows read `$!$` (MathPix `→`).
    if glyphname and fontname and _MTPRO2_FONT.search(fontname):
        ch = agl_char(glyphname)
        # ...when the code agrees, so the name is the slot's and not a guess
        if ch and ord(ch) < 0x80 and not ch.isalnum() and cid in (-1, ord(ch)):
            cm = mtpro2_glyph_name(fontname, "c%d" % ord(ch))
            if cm:
                alt = _project_name(family, cm, cid, fontname)
                if alt.latex is not None:
                    return alt
    tok = _project_name(family, glyphname, cid, fontname)
    if tok.latex is None and glyphname and "." in glyphname:
        base = glyphname.split(".", 1)[0]
        if base and base != glyphname:
            alt = _project_name(family, base, cid, fontname)
            if alt.latex is not None:
                return alt
    # A MATHTIME SLOT NAME IS A CODE POSITION, here as in the spelling.
    # `docmodel_six._spell_glyph` reads MTPro2's control-character slot names
    # (`SI` = 15, `NUL` = 0, `c141` = 141) through `mtpro2_glyph_name` since
    # T-0163, so the TEXT of lib:3c16fac66fdd p370's list bullets became `•` —
    # while their TeX token was still asked of the slot name, answered
    # UNKNOWN, and every bullet line was offered to `to_tex` as a one-glyph
    # maths span and refused (12 of the board's 41 early refusals, B2c). One
    # rule for both layers: the slot's Computer Modern name, then its token.
    if tok.latex is None and glyphname and fontname:
        cm = mtpro2_glyph_name(fontname, glyphname, cid)
        if cm and cm != glyphname:
            alt = _project_name(family, cm, cid, fontname)
            if alt.latex is not None:
                return alt
    # A TEX EXTENSION GLYPH IN A FONT OF AN UNKNOWN NAME. The owner's
    # lawrence05a.pdf embeds Computer Modern's extension font as `WJAAAA+Fs`;
    # `family_of` calls that text, and its `parenleftBig`/`parenrightBig`
    # answered UNKNOWN, so the big parentheses of p7's `N(h_n | 0, \beta I)`
    # vanished (glyphdrill4-72, coordinator). Those names exist in no text
    # font: a delimiter or big operator the extension table knows is that
    # glyph, whatever the font is called.
    # its sum and product stand in the letters' font too (2004.05631 p44)
    if tok.latex is None and glyphname in ("summation", "product") and "PazoMath" in (fontname or ""):
        return TexToken({"summation": r"\sum", "product": r"\prod"}[glyphname], "bigop", None, "corpus")
    if tok.latex is None and glyphname in ("infinity", "proportional", "emptyset") and "PazoMath" in (fontname or ""):
        return _project_name("math-symbol", glyphname, cid, fontname)
    # MnSymbol keeps its bracket pieces beside its signs, in a font that is no extension font (2002.06055 p62's cases)
    if tok.latex is None and tok.kind == "unknown" and family == "math-symbol" and glyphname and re.fullmatch(
            r"(?:paren|bracket|brace)(?:left|right)(?:tp|ex|mid|bt)|braceex", glyphname):
        return _project_name("math-extension", glyphname, cid, fontname)
    # ...also by their Unicode names, U+23A7..U+23AD (MnSymbol, lib:104845e1e023; glyphdrill4-49's census)
    if tok.latex is None and tok.kind == "unknown" and glyphname in BRACE_PIECES_UNI:
        return _project_name("math-extension", BRACE_PIECES_UNI[glyphname], cid, fontname)
    sign = _declared_sign(glyphname, fontname)
    if sign is not None and (tok.latex is None and tok.kind == "unknown" or glyphname == "diamond"):
        return sign
    if tok.latex is None and family == "text" and glyphname:
        ext = _project_name("math-extension", glyphname, cid, fontname)
        if ext.latex is not None and ext.kind in ("delimiter", "bigop"):
            return ext
    return tok


#: the brace's pieces by their Unicode names: left top, middle, bottom, the extension, right top, middle, bottom
BRACE_PIECES_UNI = {"uni23A7": "bracelefttp", "uni23A8": "braceleftmid", "uni23A9": "braceleftbt", "uni23AA": "braceex",
                     "uni23AB": "bracerighttp", "uni23AC": "bracerightmid", "uni23AD": "bracerightbt"}


#: the fonts with the layout of msam, msbm, cmsy and cmmi (newtx' and newpx' own names: `txsya`, `txsys`, `txsyc`)
_SIGN_FONTS = (("AMSa", re.compile(r"^(?:MSAM\d*|[tp]xsya\w*)$")), ("AMSb", re.compile(r"^(?:MSBM\d*|[tp]xsyb\w*)$")),
               ("symbolsC", re.compile(r"^[tp]xb?syc\w*$")),
               ("symbols", re.compile(r"^(?:CMB?SY\d*|LMMathSymbols\d*-\w+|[tp]xb?sy(?:s|m|n|b?X)?\d*)$")),
               ("letters", re.compile(r"^(?:CMMIB?\d*|LMMathItalic\d*-\w+)$")))
#: newtx' letters font `txmiaX` holds these beside its letters, its symbols font `txsys` accents under their own names
_NEWTX_LETTERS = re.compile(r"^(?:[tp]x|ntx|npx|zpl)\w*mia\w*$")
_NEWTX_SIGNS = {"equal": "=", "plus": "+", "colon": ":", "semicolon": ";", "question": "?",
                "braceleft": r"\{", "braceright": r"\}"}
_NEWTX_ACCENTS = {"vec": r"\vec", "ddotacc": r"\ddot", "dddotacc": r"\dddot", "caron": r"\check", "breve": r"\breve",
                  "tilde": r"\tilde", "dotaccent": r"\dot", "macron": r"\bar", "ring": r"\mathring",
                  "circumflex": r"\hat", "grave": r"\grave", "acute": r"\acute"}


def _declared_sign(glyphname: str | None, fontname: str | None) -> TexToken | None:
    r"""The command LaTeX's own packages declare for this glyph of a symbol font (`texsymbols`, written from the
    fonts' AFM files and `\DeclareMathSymbol`). One sign without an answer costs the whole formula its layout: the
    `=` of newtx' `txmiaX` did in 15 of 125 papers, `\rtimes`, `\boxtimes`, `\neg` in others."""
    if not glyphname or not fontname:
        return None
    if glyphname == "midhorizellipsis":       # MathType's MT-Extra: the dots of lib:2ffb2566c9f4 p78's three series
        return TexToken(r"\cdots", "atom", None, "corpus")
    font = fontname.split("+")[-1]
    if _NEWTX_LETTERS.match(font):
        if glyphname in _NEWTX_SIGNS:
            return TexToken(_NEWTX_SIGNS[glyphname], "atom", None, "corpus")
        if glyphname in _NEWTX_ACCENTS:
            return TexToken(_NEWTX_ACCENTS[glyphname], "accent", None, "corpus")
    for cls, pat in _SIGN_FONTS:
        if pat.match(font):
            if cls == "symbols" and "xs" in font and glyphname in _NEWTX_ACCENTS:
                return TexToken(_NEWTX_ACCENTS[glyphname], "accent", None, "corpus")
            cmd = SYMBOLS[cls].get(glyphname)
            if cmd is None and font.startswith("txsys"):        # newtx puts signs of its own behind the 128 of cmsy
                cmd = SYMBOLS["newtx"].get(glyphname)
            return TexToken(cmd, "atom", "amssymb" if cls[:3] == "AMS" else None, "corpus") if cmd else None
    return None


_CM_BOLD_SYMBOLS = re.compile(r"(?:^|\+)(?:CMBSY\d*|LMMathSymbols\d*-Bold)")


#: upgreek's upright lowercase Greek (owner's ruling through the coordinator, 323dfc80: upright Greek is read as it is set)
_UPGREEK = frozenset({"alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda",
                      "mu", "nu", "xi", "pi", "rho", "sigma", "tau", "upsilon", "phi", "chi", "psi", "omega",
                      "varepsilon", "vartheta", "varpi", "varrho", "varsigma", "varphi"})


#: WRITE `\upeta` ONLY ONCE THE JUDGE LOADS upgreek (coordinator, 2026-12-18): a judge without the package
#: renders an unknown command, and every upright letter costs the formula. Switched on with the judge's commit:
#: inkdrill 57715b2 defines all of `_UPGREEK` (`\upvarrho`, `\upvarsigma` as `\uprho`, `\upsigma`).
UPGREEK_ON = True


def upright_greek(latex: str | None, family: str, fontname: str | None, cp: int | None) -> str | None:
    r"""`\upeta` for a lowercase Greek letter the page sets UPRIGHT, else None.

    The page says upright two ways. A text face that is neither italic nor oblique: lib:a5bfafbb1e44 p9 sets its
    upright Greek in STIX-Regular beside STIX-Italic for its italic Greek, and both read `\eta`. Or, in a Unicode
    maths font, the plain Greek block (U+03B1 ..), whose italic letters sit at U+1D6FC .. -- as `\symup` Latin
    letters (the `\mathrm` rule in docmodel_six)."""
    if not UPGREEK_ON:
        return None
    if not latex or not latex.startswith("\\") or latex[1:] not in _UPGREEK or cp is None or not 0x3B1 <= cp <= 0x3F6:
        return None
    if family == "unicode-math" or (family in ("text", "text-cm") and not is_italic(fontname or "")):
        return "\\up" + latex[1:]
    return None


def _project_name(family: str, glyphname: str | None,
                  cid: int = -1, fontname: str | None = None) -> TexToken:
    """`project` for one spelling of the glyph's name."""
    _sym = symbol_pua_latex(glyphname, fontname)
    if _sym is not None:
        return TexToken(_sym, "atom", None, "symbol-font")
    if glyphname and codepoint_of(glyphname) is not None:
        # 786 — THE FONT STATED THE CODEPOINT. `uni1D6FC` / `u1D719` is an
        # identity, not a guess, so it is answered before the per-family
        # tables (which are keyed by PostScript names and never hold these).
        # Checked first because a family table that happens to contain the
        # literal string would be answering a different question.
        _u = unicode_latex(glyphname)
        if _u is not None:
            # A UNICODE MATHS FONT'S BIG OPERATOR IS A BIG OPERATOR: held-out
            # Chats-5 p6's LatinModernMath sums came as atoms, and their
            # limits never stacked (`\sum n\infty=1`)
            # ...and newtx' integral, `uni222B.dsp` of txexs: an atom, it was a line of its own over 1901.06950's displays
            if family in ("unicode-math", "math-extension") and _u in _UNICODE_BIGOPS:
                return TexToken(_u, "bigop", None, "unicode")
            _up = upright_greek(_u, family, fontname, codepoint_of(glyphname))
            if _up is not None:
                return TexToken(_up, "atom", "upgreek", "unicode")
            return TexToken(_u, "atom", None, "unicode")
    if not glyphname:
        # One identity survives a missing glyph name: MSBM10's blackboard
        # capitals, which are keyed by CID. Everything else abstains, as
        # before -- a nameless glyph is not an identity.
        abx = mathabx_token(fontname, cid)
        if abx:
            return abx
        if family == "ams-symbol" and 65 <= cid <= 90:
            return TexToken(rf"\mathbb{{{chr(cid)}}}", "atom", "amssymb",
                            "corpus")
        if family == "bbm" and 0 < cid < 128 and chr(cid).isalnum():
            return TexToken(rf"\mathbbm{{{chr(cid)}}}", "atom", "bbm", "corpus")
        return UNKNOWN
    if family == "math-italic":
        tok = _math_italic(glyphname)
        return _bold_math_italic(tok, fontname) or tok
    if family == "math-symbol":
        tok = _math_symbol(glyphname)
        # the bold cut's script letters: 1310.4843 p4's tensor `\bm{\mathcal{X}}`, 1503.00301 p12's `\bm{\mathcal{T}}`
        if tok.latex and tok.latex.startswith(r"\mathcal{") and _CM_BOLD_SYMBOLS.search(fontname or ""):
            return tok._replace(latex=rf"\boldsymbol{{{tok.latex}}}")
        return tok
    if family == "math-extension":
        return _math_extension(glyphname)
    if family == "bbm":
        if len(glyphname) == 1 and glyphname.isalnum():
            return TexToken(rf"\mathbbm{{{glyphname}}}", "atom", "bbm", "corpus")
        if glyphname in _DIGIT_NAMES:
            return TexToken(rf"\mathbbm{{{_DIGIT_NAMES[glyphname]}}}", "atom", "bbm", "corpus")
        return UNKNOWN
    if family == "bbold":
        if len(glyphname) == 1 and glyphname.isalnum():
            return TexToken(rf"\mathbb{{{glyphname}}}", "atom", "bbold", "corpus")
        ch = _DOUBLESTROKE_CHAR.get(glyphname)
        if ch:
            return TexToken(rf"\mathbb{{{ch}}}", "atom", "bbold", "corpus")
        return UNKNOWN
    if family == "doublestroke":
        ch = _DOUBLESTROKE_CHAR.get(glyphname)
        if ch is None and len(glyphname) == 1 and glyphname.isalnum():
            ch = glyphname
        if ch:
            return TexToken(rf"\mathds{{{ch}}}", "atom", "dsfont", "corpus")
        return UNKNOWN
    if family in ("text", "text-cm"):
        bold = _bold_math_glyph(glyphname, fontname)
        if bold is not None:
            return bold
        # ...AND A FIGURE OF ANY BOLD TEXT FACE: held-out lib:14fad4621f70 p178's heading sets
        # `$\boldsymbol{Z}_{2}$ .. $\boldsymbol{d} = 2$` with both 2s in Times-Bold, read plain (judge: style, 23 and 51)
        if glyphname in _DIGIT_NAMES and fontname and is_bold(fontname):
            return TexToken(rf"\mathbf{{{_DIGIT_NAMES[glyphname]}}}", "atom", None, "corpus")
        return _text_glyph(glyphname)
    if family == "ams-symbol" and glyphname:
        # A wide accent is an accent whatever font it was found in: some
        # documents ship `hatwide` in a family this classifier reads as AMS.
        if glyphname in _WIDE_ACCENT:
            return TexToken(_WIDE_ACCENT[glyphname], "accent", None, "corpus")
        if glyphname in _AMS_UNVERIFIED:
            return TexToken(None, "unknown", None, "unverified")
        if glyphname in _AMS:
            return TexToken(_AMS[glyphname], "atom", "amssymb", "corpus")
        if len(glyphname) == 1 and glyphname.isupper():
            return TexToken(rf"\mathbb{{{glyphname}}}", "atom", "amssymb", "corpus")
        return UNKNOWN
    if family == "ams-symbol" and 65 <= cid <= 90:
        # MSBM10 CARRIES NO GLYPH NAMES AT ALL. Its `Encoding` is absent and
        # the fork resolves nothing from the font program, so every glyph
        # arrives with `glyphname=None` and the branch above cannot fire --
        # `\mathbb{H}` deferred as an unmapped glyph, taking its whole span
        # with it, five times in wzlxjtu-008 alone.
        #
        # The CID still says which letter it is: msbm10 sets the blackboard
        # capitals at the ASCII uppercase slots. Checked over the corpus
        # before relying on it -- 100 MSBM glyphs, every one with a cid in
        # 65..90 and text exactly chr(cid), and not one with a glyph name.
        return TexToken(rf"\mathbb{{{chr(cid)}}}", "atom", "amssymb", "corpus")
    # A fraktur or script font carries ORDINARY PUNCTUATION too: a formula
    # set in Euler emits its parentheses, its `=` and its `-` from EUFM10,
    # not from the maths font beside it. Refusing those deferred the whole
    # formula -- measured, 1200 failures on one paper, every one a bracket
    # or an operator the plain table already knows.
    if family in ("script", "fraktur"):
        if len(glyphname) == 1 and glyphname.isalpha():
            wrap = r"\mathcal" if family == "script" else r"\mathfrak"
            pkg = None if family == "script" else "amsfonts"
            # rsfs IS `\mathscr` (mathrsfs), and Euler Script is the `\mathscr`
            # of eucal[mathscr]: held-out lib:f0f0b38843de p2's rsfs `A` and
            # 1001850 p219's EUSM `X` were written `\mathcal`, a right letter
            # in a wrong face (glyphtpg-e9's count). Zapf Chancery stays
            # mathptmx's `\mathcal`.
            if family == "script" and re.search(r"rsfs|eus[mb]|stixmathscript|harman-?script", (fontname or "").lower()):
                wrap, pkg = r"\mathscr", "mathrsfs"
            return TexToken(rf"{wrap}{{{glyphname}}}", "atom", pkg, "corpus")
        if glyphname in _MATH_SYMBOL:
            return TexToken(_MATH_SYMBOL[glyphname], "atom", None, "corpus")
        if glyphname in _TEXT_PUNCT:
            return TexToken(_TEXT_PUNCT[glyphname], "atom", None, "corpus")
        return UNKNOWN
    return UNKNOWN

# --- Unicode-named glyphs -------------------------------------------------
#
# A publisher's maths font names its glyphs by CODEPOINT, not by the
# PostScript names TeX uses: STIXMath emits `u1D460`, `u1D6FF`, `uni2032`
# where Computer Modern emits `s`, `delta`, `prime`. Measured on three
# journal papers, those names were the single largest cause of deferral --
# 48 glyphs of one document's mathematics with nothing wrong with them
# except that the table did not speak their dialect.
#
# The Mathematical Alphanumeric Symbols block (U+1D400..U+1D7FF) encodes a
# LETTER together with a STYLE, so it decomposes: U+1D460 is an italic `s`,
# which is what a maths italic already means, and U+1D6FF is an italic
# `delta` -- i.e. `\delta`.

_UNI_NAME = re.compile(r"^u(?:ni)?([0-9A-Fa-f]{4,6})(?:\.\w+)?$")

# base codepoint -> (style, offset) for the alphanumeric block
_MATH_ALPHA = [
    (0x1D400, "bold", "A"), (0x1D434, "italic", "A"),
    (0x1D468, "bolditalic", "A"), (0x1D49C, "script", "A"),
    (0x1D504, "fraktur", "A"), (0x1D538, "double", "A"),
    (0x1D5A0, "sans", "A"), (0x1D670, "mono", "A"),
]

_GREEK_ITALIC = (0x1D6FC, 0x1D6FD, 0x1D6FE, 0x1D6FF)   # alpha..delta run


#: 787 — the published Adobe Symbol encoding, byte -> LaTeX. A PDF that uses
#: the Symbol font maps each glyph into the Private Use Area at 0xF000 + byte,
#: so U+F065 is byte 0x65 is `epsilon`.
#:
#: The ASSEMBLY PIECES ARE ABSENT ON PURPOSE. 0xE6..0xEF and 0xF3..0xFE are the
#: top/middle/bottom/extension fragments of tall parentheses, brackets, braces
#: and integrals; 0xBD/0xBE are arrow extensions and 0x60 is the radical
#: extension. None is a character. They belong to the assembly pass, and
#: emitting one puts a bracket shard in the middle of an equation — the same
#: judgement that keeps U+239C unmapped.
_SYMBOL_PUA = {
    0x20: " ", 0x21: "!", 0x22: r"\forall", 0x23: "#", 0x24: r"\exists",
    0x25: r"\%", 0x26: r"\&", 0x27: r"\ni", 0x28: "(", 0x29: ")",
    0x2A: r"\ast", 0x2B: "+", 0x2C: ",", 0x2D: "-", 0x2E: ".", 0x2F: "/",
    0x30: "0", 0x31: "1", 0x32: "2", 0x33: "3", 0x34: "4", 0x35: "5",
    0x36: "6", 0x37: "7", 0x38: "8", 0x39: "9",
    0x3A: ":", 0x3B: ";", 0x3C: "<", 0x3D: "=", 0x3E: ">", 0x3F: "?",
    0x40: r"\cong",
    0x41: r"\mathrm{A}", 0x42: r"\mathrm{B}", 0x43: r"\mathrm{X}",
    0x44: r"\Delta", 0x45: r"\mathrm{E}", 0x46: r"\Phi", 0x47: r"\Gamma",
    0x48: r"\mathrm{H}", 0x49: r"\mathrm{I}", 0x4A: r"\vartheta",
    0x4B: r"\mathrm{K}", 0x4C: r"\Lambda", 0x4D: r"\mathrm{M}",
    0x4E: r"\mathrm{N}", 0x4F: r"\mathrm{O}", 0x50: r"\Pi", 0x51: r"\Theta",
    0x52: r"\mathrm{P}", 0x53: r"\Sigma", 0x54: r"\mathrm{T}",
    0x55: r"\Upsilon", 0x56: r"\varsigma", 0x57: r"\Omega", 0x58: r"\Xi",
    0x59: r"\Psi", 0x5A: r"\mathrm{Z}",
    0x5B: "[", 0x5C: r"\therefore", 0x5D: "]", 0x5E: r"\perp", 0x5F: r"\_",
    0x61: r"\alpha", 0x62: r"\beta", 0x63: r"\chi", 0x64: r"\delta",
    0x65: r"\epsilon", 0x66: r"\phi", 0x67: r"\gamma", 0x68: r"\eta",
    0x69: r"\iota", 0x6A: r"\varphi", 0x6B: r"\kappa", 0x6C: r"\lambda",
    0x6D: r"\mu", 0x6E: r"\nu", 0x6F: "o", 0x70: r"\pi", 0x71: r"\theta",
    0x72: r"\rho", 0x73: r"\sigma", 0x74: r"\tau", 0x75: r"\upsilon",
    0x76: r"\varpi", 0x77: r"\omega", 0x78: r"\xi", 0x79: r"\psi",
    0x7A: r"\zeta",
    0x7B: r"\{", 0x7C: r"\mid", 0x7D: r"\}", 0x7E: r"\sim",
    0xA2: r"\prime", 0xA3: r"\leq", 0xA4: "/", 0xA5: r"\infty",
    0xAB: r"\leftrightarrow", 0xAC: r"\leftarrow", 0xAD: r"\uparrow",
    0xAE: r"\rightarrow", 0xAF: r"\downarrow",
    0xB0: r"^{\circ}", 0xB1: r"\pm", 0xB2: r"\prime\prime",
    0xB3: r"\geq", 0xB4: r"\times", 0xB5: r"\propto", 0xB6: r"\partial",
    0xB7: r"\cdot", 0xB8: r"\div", 0xB9: r"\neq", 0xBA: r"\equiv",
    0xBB: r"\approx", 0xBC: r"\ldots",
    0xC0: r"\aleph", 0xC1: r"\Im", 0xC2: r"\Re", 0xC3: r"\wp",
    0xC4: r"\otimes", 0xC5: r"\oplus", 0xC6: r"\emptyset",
    0xC7: r"\cap", 0xC8: r"\cup", 0xC9: r"\supset", 0xCA: r"\supseteq",
    0xCB: r"\not\subset", 0xCC: r"\subset", 0xCD: r"\subseteq",
    0xCE: r"\in", 0xCF: r"\notin",
    0xD0: r"\angle", 0xD1: r"\nabla", 0xD5: r"\prod", 0xD6: r"\surd",
    0xD7: r"\cdot", 0xD8: r"\neg", 0xD9: r"\wedge", 0xDA: r"\vee",
    0xDB: r"\Leftrightarrow", 0xDC: r"\Leftarrow", 0xDD: r"\Uparrow",
    0xDE: r"\Rightarrow", 0xDF: r"\Downarrow",
    0xE0: r"\lozenge", 0xE1: r"\langle", 0xE5: r"\sum",
    0xF1: r"\rangle", 0xF2: r"\int",
}

#: The font whose private slots mean the table above. Matched on the NAME,
#: because that is the only thing distinguishing these slots from any other
#: font's internal numbering. A subset prefix (`ABCDEE+Symbol`) is still Symbol.
_SYMBOL_FONT = re.compile(r"(?:^|\+)Symbol(?:MT|PS)?\b", re.I)
#: ...and Word's SymbolItalic, whose Greek `symbol_letter` names (lib:2ffb2566c9f4 p78)
_ADOBE_SYMBOL = re.compile(r"(?:^|\+)(?:Symbol(?:MT|PS)?(?:,?Italic)?|StandardSymL)\b", re.I)
_LASY_FONT = re.compile(r"(?:^|\+)lasy[b]?\d*$", re.I)
_LASY_SLOT = {"a1": r"\lhd", "a2": r"\unlhd", "a3": r"\rhd", "a4": r"\unrhd",
              # ...and the rest of latexsym.sty's `\DeclareMathSymbol`s (lasy.mf's `beginchar` codes, decimal):
              # held-out lib:14fad4621f70 p178's `\sum_{\Box}` and its `the \Box in the summation` read `\ufffd`
              "a48": r"\mho", "a49": r"\Join", "a50": r"\Box", "a51": r"\Diamond",
              "a59": r"\leadsto", "a60": r"\sqsubset", "a61": r"\sqsupset"}


def symbol_pua_latex(glyphname: str, fontname: "str | None") -> "str | None":
    """LaTeX for a Symbol-font glyph the PDF hid in the Private Use Area."""
    if not fontname or not _SYMBOL_FONT.search(fontname):
        return None
    if not glyphname or len(glyphname) != 1:
        return None
    cp = ord(glyphname)
    if not (0xF000 <= cp <= 0xF0FF):
        return None
    return _SYMBOL_PUA.get(cp - 0xF000)


def codepoint_of(glyphname: str) -> int | None:
    """The Unicode codepoint a glyph name encodes, or None.

    Accepts `uXXXX`, `uniXXXX` and a variant suffix (`uni2032.var`), which is
    how a font distinguishes two designs of the same character.
    """
    m = _UNI_NAME.match(glyphname or "")
    return int(m.group(1), 16) if m else None


def _alphanumeric(cp: int) -> str | None:
    """LaTeX for a Mathematical Alphanumeric Symbols codepoint."""
    # Greek italic run: U+1D6FC is alpha, and the Greek names follow in order
    if 0x1D6FC <= cp <= 0x1D71B:
        # U+1D700 is ε and U+1D711 φ: \varepsilon and \varphi (the symbol
        # forms ϵ U+1D716 and ϕ U+1D719 are \epsilon and \phi, in `tail`)
        greek = ["alpha", "beta", "gamma", "delta", "varepsilon", "zeta", "eta",
                 "theta", "iota", "kappa", "lambda", "mu", "nu", "xi",
                 "omicron", "pi", "rho", "varsigma", "sigma", "tau",
                 "upsilon", "varphi", "chi", "psi", "omega"]
        idx = cp - 0x1D6FC
        if idx < len(greek):
            name = greek[idx]
            return " " if name == "omicron" else "\\" + name
        # 786 — the run does NOT end at omega. Seven variant letters close it,
        # and returning None for them deferred whole spans on a single glyph:
        # U+1D719 (phi symbol) alone accounted for 2 of 2405.08011v1's 9
        # deferrals. They are variants, so they take the \var... names where
        # LaTeX has one.
        tail = {0x1D715: "\\partial", 0x1D716: "\\epsilon",
                0x1D717: "\\vartheta", 0x1D718: "\\varkappa",
                0x1D719: "\\phi", 0x1D71A: "\\varrho",
                0x1D71B: "\\varpi"}
        return tail.get(cp)
    if 0x1D6A8 <= cp <= 0x1D6C0:                     # bold capital Greek
        caps = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta",
                "Theta", "Iota", "Kappa", "Lambda", "Mu", "Nu", "Xi",
                "Omicron", "Pi", "Rho", "vartheta", "Sigma", "Tau",
                "Upsilon", "Phi", "Chi", "Psi", "Omega"]
        idx = cp - 0x1D6A8
        if idx < len(caps):
            # bold, as the block says; TeX has no command for a capital that looks like a Latin one
            latin = {"Alpha": "A", "Beta": "B", "Epsilon": "E", "Zeta": "Z", "Eta": "H", "Iota": "I", "Kappa": "K", "Mu": "M",
                     "Nu": "N", "Omicron": "O", "Rho": "P", "Tau": "T", "Chi": "X", "vartheta": "\\Theta"}
            return r"\mathbf{%s}" % latin.get(caps[idx], "\\" + caps[idx])
        return None
    for base, style, first in _MATH_ALPHA:
        if base <= cp < base + 52:
            off = cp - base
            ch = chr(ord("A") + off) if off < 26 else chr(ord("a") + off - 26)
            if style == "italic":
                return ch                     # maths italic is the default
            if style == "bold":
                return rf"\mathbf{{{ch}}}"
            if style == "bolditalic":
                return rf"\boldsymbol{{{ch}}}"
            if style == "script":
                return rf"\mathcal{{{ch}}}"
            if style == "fraktur":
                return rf"\mathfrak{{{ch}}}"
            if style == "double":
                return rf"\mathbb{{{ch}}}"
            if style == "sans":
                return rf"\mathsf{{{ch}}}"
            if style == "mono":
                return rf"\mathtt{{{ch}}}"
    return None


# Codepoints outside the alphanumeric block that a maths font emits by name.
_UNI_LATEX = {
    0x2032: "\\prime", 0x2033: "\\prime\\prime", 0x2034: "\\prime\\prime\\prime",
    0x2192: "\\rightarrow", 0x2190: "\\leftarrow", 0x2194: "\\leftrightarrow",
    0x21D2: "\\Rightarrow", 0x21D0: "\\Leftarrow", 0x21D4: "\\Leftrightarrow",
    0x2208: "\\in", 0x2209: "\\notin", 0x2211: "\\sum", 0x220F: "\\prod",
    0x221A: "\\sqrt", 0x221E: "\\infty", 0x2229: "\\cap", 0x222A: "\\cup",
    0x222B: "\\int", 0x2248: "\\approx", 0x2260: "\\neq", 0x2261: "\\equiv",
    0x2264: "\\leq", 0x2265: "\\geq", 0x2282: "\\subset", 0x2286: "\\subseteq",
    0x2287: "\\supseteq", 0x2283: "\\supset", 0x22A2: "\\vdash",
    0x22A8: "\\models", 0x2205: "\\emptyset", 0x2200: "\\forall",
    0x2203: "\\exists", 0x00D7: "\\times", 0x00B1: "\\pm", 0x2217: "*",
    0x2218: "\\circ", 0x2219: "\\cdot", 0x22C5: "\\cdot", 0x2026: "\\ldots",
    0x22EF: "\\cdots", 0x2113: "\\ell", 0x2202: "\\partial", 0x2207: "\\nabla",
    0x00AC: "\\neg", 0x2227: "\\wedge", 0x2228: "\\vee", 0x2295: "\\oplus",
    0x2297: "\\otimes", 0x2212: "-", 0x2032: "\\prime",
    0x2013: "\\text{--}", 0x2014: "\\text{---}", 0x00A0: " ", 0x2009: "\\,",
    # the Adobe Symbol font's relations (`congruent`, `similar`,
    # `proportional`): lib:4333fb33b38b p51 sets its `V \cong ...` in Symbol
    0x2245: "\\cong", 0x223C: "\\sim", 0x221D: "\\propto",
}


# ZapfDingbats names its glyphs `a1`..`a191`, and no table shipped with
# pdfminer or fontTools covers them. Only entries VERIFIED by rendering the
# glyph out of a real document belong here -- an unresolved marker is a
# visible crop, a wrong one is a silent corruption.
_DINGBAT = {
    # Rendered at 400 dpi from a journal title page: a five-pointed outlined
    # star with stress lines, used as the article's footnote marker.
    "a36": "\u2729",
}


#: 786 — letterlike symbols that sit OUTSIDE the Mathematical Alphanumeric
#: blocks, so `_alphanumeric` cannot reach them and `chr(cp).isalnum()` is
#: false. ℎ is an italic h and nothing more; ℏ and ℘ have their own LaTeX.
_LETTERLIKE = {0x210E: "h", 0x210F: "\\hbar", 0x2118: "\\wp",
               # 786 — double-struck letters. A font that names its glyphs by
               # codepoint writes ℂ as `uni2102`; 482 occurrences of it and 214
               # of ℝ deferred their whole span in a 10-document sample.
               0x2102: "\\mathbb{C}", 0x210D: "\\mathbb{H}",
               0x2115: "\\mathbb{N}", 0x2119: "\\mathbb{P}",
               0x211A: "\\mathbb{Q}", 0x211D: "\\mathbb{R}",
               0x2124: "\\mathbb{Z}", 0x2113: "\\ell",
               0x2215: "/", 0x223C: "\\sim", 0x2212: "-"}

#: 786 — ASCII PUNCTUATION IS NOT ALPHANUMERIC, and that one word cost more
#: than every exotic symbol combined: `unicode_latex` ended with
#: `ch.isalnum() and cp < 0x2000`, so a font naming its comma `uni002C`
#: produced no LaTeX and deferred the entire maths span around it. In a
#: 10-document random sample that was 3,028 commas and 847 full stops — 57%
#: of all unmapped-glyph occurrences, against 338 for the whole Greek run.
#:
#: Only characters that are safe BARE in math mode are passed through; the
#: ones LaTeX reserves get their escaped form. `^`, `~` and `\` are absent
#: deliberately: as a literal glyph each needs a text-mode command, and
#: guessing which is how a superscript becomes a stray accent.
_MATH_SAFE = set(",.;:!?()[]/|*+-=<>@")
_ESCAPED = {"{": "\\{", "}": "\\}", "%": "\\%", "&": "\\&",
            "#": "\\#", "$": "\\$", "_": "\\_"}


def unicode_latex(glyphname: str) -> str | None:
    """LaTeX for a glyph named by its codepoint, or None."""
    if glyphname in _DINGBAT:
        return _DINGBAT[glyphname]
    cp = codepoint_of(glyphname)
    if cp is None:
        return None
    if cp in _UNI_LATEX:
        return _UNI_LATEX[cp]
    if cp in _LETTERLIKE:
        return _LETTERLIKE[cp]
    if cp < 0x80:
        ch_ = chr(cp)
        if ch_ in _ESCAPED:
            return _ESCAPED[ch_]
        if ch_ in _MATH_SAFE:
            return ch_
    got = _alphanumeric(cp)
    if got is not None:
        return got
    ch = chr(cp)
    if ch in _GREEK_CAPITALS:
        return _GREEK_CAPITALS[ch]
    if ch in _GREEK_SMALL:
        return _GREEK_SMALL[ch]
    if ch.isalnum() and cp < 0x2000:
        return ch
    return None


#: the capitals TeX has a command for
_GREEK_CAPITALS = {chr(c): "\\" + n for c, n in (
    (0x393, "Gamma"), (0x394, "Delta"), (0x398, "Theta"), (0x39B, "Lambda"), (0x39E, "Xi"), (0x3A0, "Pi"),
    (0x3A3, "Sigma"), (0x3A5, "Upsilon"), (0x3A6, "Phi"), (0x3A8, "Psi"), (0x3A9, "Omega"))}
#: ...and the small letters, which came back as the character: a STIX page names its Greek `uni03C8` and read
#: `ψ_{so}(θ)` (lib:a5bfafbb1e44 p8). By Unicode's sense of each form: U+03D5 ϕ is `\\phi`, U+03C6 φ is
#: `\\varphi`; U+03B5 ε is `\\varepsilon`, U+03F5 ϵ is `\\epsilon`. Omicron is an `o`.
_GREEK_SMALL = {chr(c): n for c, n in (
    (0x3B1, r"\alpha"), (0x3B2, r"\beta"), (0x3B3, r"\gamma"), (0x3B4, r"\delta"), (0x3B5, r"\varepsilon"),
    (0x3B6, r"\zeta"), (0x3B7, r"\eta"), (0x3B8, r"\theta"), (0x3B9, r"\iota"), (0x3BA, r"\kappa"),
    (0x3BB, r"\lambda"), (0x3BC, r"\mu"), (0x3BD, r"\nu"), (0x3BE, r"\xi"), (0x3BF, "o"), (0x3C0, r"\pi"),
    (0x3C1, r"\rho"), (0x3C2, r"\varsigma"), (0x3C3, r"\sigma"), (0x3C4, r"\tau"), (0x3C5, r"\upsilon"),
    (0x3C6, r"\varphi"), (0x3C7, r"\chi"), (0x3C8, r"\psi"), (0x3C9, r"\omega"), (0x3D1, r"\vartheta"),
    (0x3D5, r"\phi"), (0x3D6, r"\varpi"), (0x3F1, r"\varrho"), (0x3F5, r"\epsilon"))}


# --- maths spacing --------------------------------------------------------
#
# A LaTeX space emits NO GLYPH. Measured on a table of all thirteen forms
# compiled with pdflatex: every one is a pure advance of the current point,
# and the advances are QUANTISED in em, so the command that produced them is
# recoverable from geometry alone:
#
#     \!        -0.167      \enspace   +0.500
#     (none)     0.000       \quad      +1.000
#     \,        +0.167      \qquad     +2.000
#     \:        +0.222      \          +0.333
#     \;        +0.278      ~          +0.333
#
# 3mu is 1/6 em, 4mu is 2/9, 5mu is 5/18 -- the table is TeX's own, not a
# fitted one. Emitting a single generic space for all of them, which is what
# this projector did, loses `\!` (a NEGATIVE space, deliberate kerning) and
# cannot distinguish `$ab$` from `$a\quad b$`.
#
# `\ `, `~` and an ordinary text space all measure +0.333 and are not
# distinguishable here; the ordinary space is emitted for that band.

# ONLY the gaps TeX's own rules cannot produce.
#
# The first version mapped every band, and measured 48.8 spacing commands
# per 1000 tokens on a real paper -- far more explicit spacing than any
# author writes. The reason is that TeX inserts spacing AUTOMATICALLY by
# atom class: a binary operator takes a medium space either side, a relation
# a thick one. Those gaps measure 0.222 and 0.278 em and are
# indistinguishable from `\:` and `\;` by width alone. Emitting them as
# explicit commands would make a recompile add TeX's spacing again ON TOP.
#
# What survives is what automatic spacing never produces between ordinary
# atoms: a NEGATIVE gap (the author wrote `\!`), and a gap of an em or more
# (`\quad`, `\qquad`). Distinguishing `\,` from a binary operator's own
# medium space needs the atom classes, which this projector does not model.
# Narrowed AGAIN, by a second measurement. `\quad` and `\qquad` fired on
# the gaps an ALIGN environment leaves before its relation --
# `\vartheta^{\alpha}\quad= E_{i}^{\alpha}` -- which the author never
# wrote. Alignment, automatic atom spacing and explicit commands all produce
# the same widths, and width alone cannot separate them.
#
# What is left is what geometry CAN settle: whether the glyphs abut at all,
# and a negative gap, which nothing automatic produces.
_SPACE_BANDS = [
    (-0.08, r"\!"),
    (0.08, ""),           # the glyphs abut: `$ab$`, not `$a b$`
    # TeX's own atom spacing tops out at 5/18 em (a relation's), kerning aside: a blank lets it put
    # that back. Wider than ~0.7 em is the author's: `\quad` is 1 em, and TeX adds its own atom
    # space on top (a comma's 1/6 em before the next item: 1.11-1.17 em measured, held-out
    # lib:5ff8fa17ee85 p6). Judge 4ae59b6 measures display spacing; a blank cost a step of 1 em.
    (0.7, " "),
    (1.6, r"\quad"),
    (2.6, r"\qquad"),
]


def math_space(gap_em: float) -> str:
    """The LaTeX spacing command a measured gap encodes.

    `gap_em` is the gap between two glyphs divided by the type size. Returns
    the empty string when the glyphs abut, so `$ab$` stays `$ab$`.
    """
    for edge, latex in _SPACE_BANDS:
        if gap_em < edge:
            return latex
    # wider still: the measured advance, less TeX's own space around it
    return r"\hspace{%.1fem}" % (gap_em - 0.2)


# --- TeX's spacing table, read backwards ----------------------------------
#
# TeX inserts space between two atoms as a function of their CLASSES, from a
# fixed 8x8 table (Knuth; LaTeX Companion p.525; reproduced as Table 1 in
# Baker, Sexton & Sorge, DAS 2010). Four values only:
#
#     0  no space        1  thin   3mu = 1/6 em
#     2  medium 4mu      3  thick  5mu = 5/18 em
#
# Read FORWARDS that is a nuisance: 694 measured that an author's `\:` and a
# binary operator's automatic 4mu are the same width, and concluded the atom
# classes were unrecoverable and the spacing therefore not projectable.
#
# Read BACKWARDS it is a signal. The space that TeX inserted IS the evidence
# for the class pair that produced it. Measured on one paper, 1887 gaps:
#
#     class 0  0.000 em   973 gaps   51.6%
#     class 1  0.167 em   158          8.4%
#     class 2  0.222 em    61          3.2%
#     class 3  0.278 em   341         18.1%
#                                     ----
#                                     81.3% of all gaps land on the table
#
# That is what lets a calligraphic `R` in `x R y` be identified as a RELATION
# rather than an ordinary letter: the author's own spacing says so.

_MU = 1.0 / 18.0                      # 18mu to the em

SPACE_CLASS = {0: 0.0, 1: 3 * _MU, 2: 4 * _MU, 3: 5 * _MU}

# Table 1: allowed spacing class for (left, right) atom classes. None means
# the pair cannot occur -- TeX converts one of the atoms to another type
# first. A value in parentheses in the printed table applies only outside
# scripts; that distinction is not modelled here.
ATOM_CLASSES = ("Ord", "Op", "Bin", "Rel", "Open", "Close", "Punct", "Inner")

_SPACING_TABLE = {
    "Ord":   {"Ord": 0, "Op": 1, "Bin": 2, "Rel": 3, "Open": 0, "Close": 0,
              "Punct": 0, "Inner": 1},
    "Op":    {"Ord": 1, "Op": 1, "Bin": None, "Rel": 3, "Open": 0,
              "Close": 0, "Punct": 0, "Inner": 1},
    "Bin":   {"Ord": 2, "Op": 2, "Bin": None, "Rel": None, "Open": 2,
              "Close": None, "Punct": None, "Inner": 2},
    "Rel":   {"Ord": 3, "Op": 3, "Bin": None, "Rel": 0, "Open": 3,
              "Close": 0, "Punct": 0, "Inner": 3},
    "Open":  {"Ord": 0, "Op": 0, "Bin": None, "Rel": 0, "Open": 0,
              "Close": 0, "Punct": 0, "Inner": 0},
    "Close": {"Ord": 0, "Op": 1, "Bin": 2, "Rel": 3, "Open": 0, "Close": 0,
              "Punct": 0, "Inner": 1},
    "Punct": {"Ord": 1, "Op": 1, "Bin": None, "Rel": 1, "Open": 1,
              "Close": 1, "Punct": 1, "Inner": 1},
    "Inner": {"Ord": 1, "Op": 1, "Bin": 2, "Rel": 3, "Open": 1, "Close": 0,
              "Punct": 1, "Inner": 1},
}


#: TeX's atom class of a maths command (plain.tex's \mathchardef and \mathcode classes). What a part of a
#: row EMITS is the evidence: the token kinds say atom for `=`, `+` and `,` alike.
_REL = frozenset(r"""= < > : \leq \le \geq \ge \neq \ne \equiv \sim \simeq \approx \cong \propto \in \ni
\notin \subset \supset \subseteq \supseteq \sqsubseteq \sqsupseteq \to \rightarrow \leftarrow \gets
\Rightarrow \Leftarrow \Leftrightarrow \leftrightarrow \Longrightarrow \Longleftarrow \Longleftrightarrow
\longrightarrow \longleftarrow \longleftrightarrow \mapsto \longmapsto \iff \implies \impliedby \mid
\parallel \perp \models \vdash \dashv \prec \succ \preceq \succeq \ll \gg \asymp \doteq \smile
\frown \bowtie \uparrow \downarrow \updownarrow \Uparrow \Downarrow \hookrightarrow \hookleftarrow
\rightharpoonup \leftharpoonup \nearrow \searrow \swarrow \nwarrow \leqslant \geqslant \lesssim
\gtrsim \coloneqq \triangleq \nleq \ngeq \nsubseteq \twoheadrightarrow \rightleftharpoons
\leftharpoondown \rightharpoondown \Updownarrow \nmid \nparallel \subsetneq \supsetneq \ncong \nsim
\twoheadleftarrow \rightarrowtail \leftarrowtail \rightsquigarrow \leftrightharpoons \vartriangleleft
\vartriangleright \trianglelefteq \trianglerighteq \vDash \Vdash \nsupseteq \xrightarrow \xleftarrow""".split())
_BIN = frozenset(r"""+ - * \pm \mp \times \div \cdot \ast \star \circ \bullet \cap \cup \uplus \sqcap \sqcup
\vee \wedge \lor \land \setminus \wr \diamond \oplus \ominus \otimes \oslash \odot \bigcirc \dagger
\ddagger \amalg \triangleleft \triangleright \bigtriangleup \bigtriangledown \rhd \lhd \unlhd \unrhd
\boxtimes \boxplus \boxminus \boxdot \ltimes \rtimes \leftthreetimes \rightthreetimes \smallsetminus
\divideontimes \dotplus \Cap \Cup \barwedge \veebar \doublebarwedge \curlywedge \curlyvee \circledast
\circledcirc \circleddash \centerdot \intercal""".split())
_PUNCT = frozenset((",", ";", r"\colon", r"\ldotp"))
_OPEN = frozenset(("(", "[", r"\{", r"\lbrace", r"\langle", r"\lfloor", r"\lceil", r"\lvert", r"\lVert"))
_CLOSE = frozenset((")", "]", r"\}", r"\rbrace", r"\rangle", r"\rfloor", r"\rceil", r"\rvert", r"\rVert", "!", "?"))
_OP = frozenset(r"""\sum \prod \coprod \int \iint \iiint \oint \bigcup \bigcap \bigvee \bigwedge \bigoplus
\bigotimes \bigodot \biguplus \bigsqcup \lim \liminf \limsup \max \min \sup \inf \det \gcd \Pr \log
\ln \exp \sin \cos \tan \cot \sec \csc \arcsin \arccos \arctan \sinh \cosh \tanh \coth \arg \deg
\dim \hom \ker \lg \operatorname""".split())
_SIZE = re.compile(r"^\\(?:left|right|middle|[bB]ig+[lrm]?)(?![a-zA-Z])\s*")


def atom_class(latex: "str | None", kind: "str | None" = None) -> str:
    """TeX's atom class of what a part of a row emits (its base's command, scripts aside): Ord, Op, Bin,
    Rel, Open, Close or Punct. A sized delimiter is its delimiter's; a fraction is Ord (LaTeX's \\frac
    sets its \\over inside a group); anything not named here is Ord."""
    if not latex:
        return "Ord"
    t = latex.strip()
    if kind == "bigop":
        return "Op"
    m = _SIZE.match(t)
    if m:
        t = t[m.end():].strip()
        if latex.lstrip().startswith(("\\left", "\\bigl", "\\Bigl", "\\biggl", "\\Biggl")):
            return "Open"
        if latex.lstrip().startswith(("\\right", "\\bigr", "\\Bigr", "\\biggr", "\\Biggr")):
            return "Close"
    head = re.match(r"\\[a-zA-Z]+|.", t)
    h = head.group(0) if head else t
    for cls, names in (("Rel", _REL), ("Bin", _BIN), ("Punct", _PUNCT), ("Open", _OPEN),
                       ("Close", _CLOSE), ("Op", _OP)):
        if h in names:
            return cls
    return "Ord"


def auto_space(left: str, right: str, script: bool = False) -> float:
    """the space, in em, TeX puts between two atoms of these classes. A Bin with no entry is an Ord (TeX's
    rules 5 and 6: a unary minus); in scripts only the thin spaces next to an Op remain (the TeXbook's
    parenthesised entries are dropped)."""
    cls = _SPACING_TABLE[left][right]
    if cls is None:
        left = "Ord" if left == "Bin" else left
        right = "Ord" if right == "Bin" else right
        cls = _SPACING_TABLE[left][right] or 0
    if script and not (cls == 1 and "Op" in (left, right)):
        return 0.0
    return SPACE_CLASS[cls]


#: cmmi10's italic corrections in em (`tftopl cmmi10.tfm`, CHARIC / design size): TeX adds one after an
#: italic letter in maths unless a script follows, so the gap is the font's, not the author's.
_ITALIC_CORRECTION = {
    "B": 0.05, "C": 0.072, "D": 0.028, "E": 0.058, "F": 0.139, "H": 0.081, "I": 0.078, "J": 0.096,
    "K": 0.072, "M": 0.109, "N": 0.109, "O": 0.028, "P": 0.139, "R": 0.008, "S": 0.058, "T": 0.139,
    "U": 0.109, "V": 0.222, "W": 0.139, "X": 0.078, "Y": 0.222, "Z": 0.072, "f": 0.108, "g": 0.036,
    "j": 0.057, "k": 0.031, "l": 0.02, "q": 0.036, "r": 0.028, "v": 0.036, "w": 0.027, "y": 0.036,
    "z": 0.044, r"\varGamma": 0.139, r"\varTheta": 0.028, r"\varXi": 0.076, r"\varPi": 0.081,
    r"\varSigma": 0.058, r"\varUpsilon": 0.139, r"\varPsi": 0.11, r"\varOmega": 0.05, r"\alpha": 0.004,
    r"\beta": 0.053, r"\gamma": 0.056, r"\delta": 0.038, r"\zeta": 0.074, r"\eta": 0.036,
    r"\theta": 0.028, r"\nu": 0.064, r"\xi": 0.046, r"\pi": 0.036, r"\sigma": 0.036, r"\tau": 0.113,
    r"\upsilon": 0.036, r"\psi": 0.036, r"\omega": 0.036, r"\varpi": 0.028, r"\varsigma": 0.08,
    r"\partial": 0.056,
}


#: cmsy10's script capitals (`tftopl cmsy10.tfm`): `s(\mathcal{T})` read `s(\mathcal{T}\;)` (1503.00301 p12)
_SCRIPT_CORRECTION = {
    "B": 0.03, "C": 0.058, "D": 0.028, "E": 0.089, "F": 0.099, "G": 0.059, "H": 0.01, "I": 0.074, "J": 0.185,
    "K": 0.014, "N": 0.147, "O": 0.028, "P": 0.082, "S": 0.075, "T": 0.254, "U": 0.099, "V": 0.082, "W": 0.082,
    "X": 0.146, "Y": 0.082, "Z": 0.079,
}


_ACCENTED = re.compile(r"\\(?:(?:wide)?(?:hat|tilde)|bar|overline|vec|d?dot|check|breve|acute|grave|mathring)\{"
                       r"(\\?[A-Za-z]+|\\[a-z]+\{.+\})\}")


def italic_correction(latex: "str | None") -> float:
    """the italic correction, in em, TeX adds after this maths-italic letter (cmmi10's), 0 if none"""
    name = (latex or "").strip()
    while m := _ACCENTED.fullmatch(name):          # the accent's box holds its letter's correction: `\hat{Y} = 1` (1907.01439 p6)
        name = m.group(1)
    if name.startswith(r"\boldsymbol{") and name.endswith("}"):        # cmmib10's and cmbsy10's are within 0.015
        name = name[len(r"\boldsymbol{"):-1]
    if name.startswith(r"\mathcal{") and len(name) == 11:
        return _SCRIPT_CORRECTION.get(name[9], 0.0)
    return _ITALIC_CORRECTION.get(name, 0.0)


def integral_italic_correction(latex: "str | None", width_em: float) -> float:
    """cmex10's italic correction of an integral sign, in em: 0.444 for the displayed sign (0.555 em
    wide), 0.194 for the text one (0.472 em; `tftopl cmex10.tfm`, characters "5A/"49 and "52/"48).
    esint10 copies cmex's metrics."""
    if (latex or "").strip() not in (r"\int", r"\oint", r"\intop", r"\ointop"):
        return 0.0
    return 0.444 if width_em > 0.51 else 0.194


#: an author's space command and its width in em (`\\ ` is cmr10's interword space, 3.33 pt)
_SPACES = ((r"\,", 3 * _MU), (r"\:", 4 * _MU), (r"\;", 5 * _MU), (r"\ ", 1 / 3))


def math_space_between(gap_em: float, left: str, right: str, script: bool = False) -> str:
    """The LaTeX for a measured gap between two parts of a row whose atom classes are known: TeX's own
    space is subtracted and only the EXCESS is written, as the author's command. Within 0.12 em of
    TeX's own space nothing is added (a blank where the glyphs do not touch, so the source stays
    readable); a negative gap is a `\\!`."""
    if gap_em < -0.08:
        return r"\!"
    excess = gap_em - auto_space(left, right, script)
    # 0.12: a glyph's box is its advance, so neighbours with no space between them abut within about
    # 0.05 em; TeX's smallest space, `\\,`, is 0.167 em
    if excess < 0.12:
        return "" if gap_em < 0.08 else " "
    if excess < 0.42:
        return min(_SPACES, key=lambda s: abs(s[1] - excess))[0]
    if abs(excess - 1.0) <= 0.2:
        return r"\quad"
    if abs(excess - 2.0) <= 0.3:
        return r"\qquad"
    return r"\hspace{%.2fem}" % excess


def space_class(gap_em: float, tol: float = 0.03) -> int | None:
    r"""Which of TeX's four spacing classes a measured gap is, or None.

    None means the gap is not one TeX's table produces -- an author's
    explicit `\quad`, an alignment, or a word space in text.
    """
    for cls, width in SPACE_CLASS.items():
        if abs(gap_em - width) <= tol:
            return cls
    return None


def class_pairs(space: int) -> list:
    """The (left, right) atom classes that produce this spacing class.

    The inverse is NOT unique -- a thick space is any of seven pairs -- but
    it is a strong constraint, and combined with the glyph identity, which a
    born-digital PDF gives exactly, it often determines the class.
    """
    return [(a, b) for a in ATOM_CLASSES for b in ATOM_CLASSES
            if _SPACING_TABLE[a][b] == space]


# --- fonts with no /Encoding ----------------------------------------------
#
# Most TeX maths fonts in a dvips/Distiller PDF carry NO /Encoding at all.
# pdfminer then falls back to StandardEncoding, and the fork's `glyphname`
# reports that fallback as if it were the font's own name:
#
#     TeX-matha10  cid 112 -> "p"             RENDERED: `(`
#     TeX-matha10  cid 113 -> "q"             RENDERED: `)`
#     TeX-matha10  cid 16  -> "quotedblleft"
#     TeX-matha10  cid 18  -> "quotedblbase"
#     TeX-matha10  cid 24  -> "perthousand"
#     TeX-matha10  cid  6  -> "ring"
#
# The CID is correct; only the NAME is wrong. Before the fork there was no
# name and the span deferred, which was the right outcome. The fork turned an
# abstention into a confident wrong answer -- `\pi^{*}(\omega_{0})` read as
# `\pi^{*}p\omega_{0}q` -- and a confident wrong answer is the one failure
# this project is built to avoid.
#
# These families are SYMBOL fonts: they contain no Latin alphabet and no text
# punctuation, so a StandardEncoding name in one of them is certainly the
# fallback and not the truth.
_NO_LATIN = re.compile(r"TeX-math[a-z]\d*|CMEX\d*|LMMathExtension\d*"
                       r"|MSAM\d*|MSBM\d*", re.I)

#: 852 — CMEX IS A FAMILY, NOT A SUBSTRING, and the name arrives in six shapes.
#:
#: `_NO_LATIN` matched `CMEX\d*` ANCHORED, which was safe but incomplete: it
#: missed the dvips spelling `TeX-cmex9` (26 instances here, 19 documents by
#: inkdrill's count) and the double subset tag `GGHPMO+VpqhhbCMEX10`, whose base
#: after stripping one tag is still `VpqhhbCMEX10` (4 instances here).
#:
#: THE OBVIOUS FIX WOULD HAVE BEEN WRONG. Switching to `.search()` catches both
#: and also catches `Yhcmex` (yhmath) and `lcmex8` (lxfonts) — extension fonts by
#: NAME and ordinary alphabets by CONTENT. inkdrill measured the Type 1 programs:
#:
#:     cmex10/9/8/7   141 glyphs each,   1 StandardEncoding name:  space
#:     cmexb10        128 glyphs,        0
#:     yhcmex         262 glyphs,      149   A AE B C D ...
#:     lcmex8         128 glyphs,      122   A B C D E F ...
#:     cmr10          132 glyphs,      113   (why the rule must not spread)
#:
#: so a substring test would mark every `A`, `B`, `C` in a yhmath document
#: untrusted. Five documents here embed it — 1712.05204 and annals-v174-n3-p05-s
#: carry `YINZZB+Yhcmex` and `BSQKFK+Yhcmex`.
#:
#: Measured shapes, all from this corpus's own `probe-pdffonts.txt`:
#:
#:     CMEX10 CMEX9 CMEX8 CMEX7     1,496    cmex9 Cmex10   case varies
#:     TeX-cmex9/8/7                   26    dvips
#:     VpqhhbCMEX10 + three more        4    a tag glued on, after one is stripped
#:     CMEX102 … CMEX1048                   an INSTANCE COUNTER, not a point size
#:     CMEX10~154                           tilde and a number
#:     Yhcmex                           5    MUST NOT MATCH
#:
#: Trailing digits are REQUIRED, which is the second line of defence against
#: `Yhcmex` and `lcmex8`: a real TeX extension font always carries its size.
_CMEX_FAMILY = re.compile(
    r"^(?:[A-Za-z]{6})?(?:tex-)?cmexb?\d+(?:~\d+)?$", re.I)

#: The one StandardEncoding name a CMEX font legitimately has (all four sizes).
#: Distrusting it would throw away every space in every large-operator run.
_CMEX_REAL_NAMES = frozenset({"space"})


def is_cmex_family(fontname: str) -> bool:
    """True for a Computer Modern maths-extension font, by FAMILY not substring."""
    base = (fontname or "").split("+")[-1]
    return bool(_CMEX_FAMILY.match(base))


# StandardEncoding names that such a font can never legitimately carry.
_STANDARD_TEXT_NAMES = {
    "quoteleft", "quoteright", "quotedblleft", "quotedblright",
    "quotedblbase", "quotesinglbase", "perthousand", "ring", "grave",
    "acute", "dieresis", "cedilla", "germandbls", "ampersand", "at",
    "exclam", "question", "percent", "dollar", "numbersign",
}

# Slots VERIFIED by rendering the glyph out of a real document. Nothing goes
# in here on the strength of a table or a guess.
_TEX_SLOTS = {
    # Each rendered at 500dpi from its EXACT glyph box out of 1.pdf, side by
    # side, so there is no neighbouring glyph to misread:
    #     16 `=`   18 `~`   24 `!=`   80 `in`   82 `notin`
    ("TeX-matha", 16): "equal",
    ("TeX-matha", 18): "similar",
    ("TeX-matha", 24): "notequal",
    ("TeX-matha", 80): "element",
    ("TeX-matha", 82): "notelement",
    # Rendered out of lib:c9daf79960c3 p68 at 600 dpi and looked at, as this
    # table requires. The strip reads  ) [ 1 / p ] ~=  which places
    #     114 `[`   123 `/`   115 `]`
    # SLOT 187 IS NOT HERE. mathabx.dcl lists it as `gtrless`, and the same
    # render shows this font drawing a similar-equals there. The .dcl is a
    # table, and a table is not evidence for what a font draws.
    ("TeX-matha", 114): "bracketleft",
    ("TeX-matha", 115): "bracketright",
    ("TeX-matha", 123): "slash",
    ("TeX-matha", 112): "parenleft",     # rendered: `\pi^{*}(\omega_{0})`
    ("TeX-matha", 113): "parenright",
}


#: R2 — A NAME THAT IS A NUMBER IS NOT A NAME.
#:
#: THE RULE LIVES IN THE FORK, not here. `pdfminer.layout.glyphname_reliable`
#: is the single implementation and `LTChar.glyphname_reliable` is computed
#: from it at read time, which is the point of the change request: one patched
#: pdfminer, one copy of each shared glyph-level tool, used by pdfdrill,
#: pdf2mmd and psred alike. A second copy here would be a second copy that
#: does not get fixed when the first one is.
#:
#: The local definition below is a FALLBACK for an environment whose pdfminer
#: predates the flag — this package must keep working while a corpus pass is
#: using the old build — and `tests/test_r2_glyphname_reliable.py` asserts the
#: two agree wherever both exist, so the fallback cannot quietly drift.
#:
#: The measured class is pdfTeX's Type 3 / PK bitmap fonts, whose
#: `/Differences` names are `a44`, `a97`, `a111`. `\d+` and not `\d*`,
#: because CMR10 has real glyphs called `a` and `g`.
_PSEUDO_NAME = re.compile(
    r"^(?:[a-zA-Z]\d+"
    r"|cid\d+|CID\d+"
    r"|index\d+|glyph\d+"
    r"|uni[0-9A-Fa-f]{4,6}"
    r"|u[0-9A-Fa-f]{4,6}"
    r")$")

_DINGBATS = re.compile(r"dingbat", re.I)

try:                                                         # pragma: no cover
    from pdfdrill_pdfminer.layout import glyphname_reliable as _fork_reliable
except Exception:                                            # noqa: BLE001
    _fork_reliable = None


def _local_reliable(glyphname: str | None, fontname: str | None = None) -> bool:
    if not glyphname:
        return False
    if fontname and _DINGBATS.search(fontname):
        return True                     # a1…a191 are ZapfDingbats' own names
    return not _PSEUDO_NAME.match(glyphname)


def glyphname_reliable(glyphname: str | None,
                       fontname: str | None = None) -> bool:
    """R2 — can this name be read as the font's own name for the glyph?

    Delegates to the fork when it is installed, so there is ONE rule. A
    reliability FLAG, not a gate: the name stays raw and nothing is
    suppressed. `untrusted_name` is the separate function that abstains.
    """
    if _fork_reliable is not None:
        return _fork_reliable(glyphname, fontname)
    return _local_reliable(glyphname, fontname)


def synthesised_name(glyphname: str | None,
                     fontname: str | None = None) -> bool:
    """The inverse, kept because the glyph table reads in that direction."""
    return bool(glyphname) and not glyphname_reliable(glyphname, fontname)


def untrusted_name(fontname: str, glyphname: str | None) -> bool:
    """Is this glyph name the StandardEncoding fallback rather than the font's?

    True means ABSTAIN: the name cannot be relied on, so no LaTeX should be
    emitted for it and the span should defer with the region kept.
    """
    if not glyphname:
        return False
    base = fontname.split("+")[-1]
    cmex = is_cmex_family(base)
    if not (cmex or _NO_LATIN.match(base)):
        return False
    # 852 — `space` is a REAL glyph in cmex10/9/8/7, the only StandardEncoding
    # name they carry. Distrusting it would discard every space in every
    # large-operator run.
    if cmex and glyphname in _CMEX_REAL_NAMES:
        return False
    if len(glyphname) == 1 and glyphname.isalpha():
        return True
    return glyphname in _STANDARD_TEXT_NAMES


#: 779 -- WHAT `mathabx.dcl` CALLS A SLOT, AND WHAT LaTeX CALLS IT.
#:
#: `MATHABX` is `mathabx.dcl` read out -- 573 (font, slot) -> name pairs --
#: and until now it was consulted only by `texpackages`, to decide which
#: packages a preamble needs. Nothing asked it what a CID means, so the two
#: documents it was built from still lost their mathematics to
#: `unmapped-glyph`: 31 of the corpus's 228 crops, all in wzlxjtu-001 and
#: -002, the two AAAI templates that load the package.
#:
#: Its names are mathabx's MACRO names, not this table's glyph names, so a
#: second step is needed -- and it is a LOOKUP, not `"\\" + name`. Guessing
#: the macro would emit `\coasterisk` for slots nobody has verified; the
#: rule here is to abstain instead, so a name absent from this dict leaves
#: the glyph unmapped and the span defers exactly as it does today.
#:
#: These six are the ones those documents actually use. Each maps to THIS
#: table's own canonical glyph name rather than to LaTeX directly, so the
#: kind, the package registration and the dialect comparison all keep working
#: from one place. `leq`/`geq` are the pair the comment above already checked
#: against their surrounding formula.
_MATHABX_TEX = {
    "leq": "lessequal", "geq": "greaterequal",
    "vert": "bar", "Vert": "bardbl",
    "lbrace": "braceleft", "rbrace": "braceright",
    # Three more the same documents use, each abstaining until now.
    "in": "element", "rightarrow": "arrowright", "mapstochar": "mapsto",
    # The large operators and the slanted inequalities: mathx's ∑ came through as `ydieresis`, its ∫ as `zdotaccent`,
    # matha's \varleq as `lacute` (outside page 0d07a4c8 p12, where every integral of a display was lost).
    "sum": "summation", "prod": "product", "intop": "integral",
    "varleq": "lessequal", "vargeq": "greaterequal",
}

#: mathabx's own characters (`MATHABX_CHAR`) by this table's glyph name
_MATHABX_CHAR_NAME = {"+": "plus", "-": "minus", "=": "equal", "(": "parenleft", ")": "parenright",
                      "[": "bracketleft", "]": "bracketright", "/": "slash", "<": "less", ">": "greater"}


def mathabx_slot(fontname: str, cid: int) -> str | None:
    """The `mathabx.dcl` name for a slot of one of its fonts, or None."""
    base = fontname.split("+")[-1].lower()
    for fam in ("matha", "mathb", "mathx"):
        if fam in base:
            return MATHABX.get(fam, {}).get(cid)
    return None


def mathabx_tex(name: str | None) -> str | None:
    """This table's glyph name for a `mathabx.dcl` name, or None to abstain."""
    return _MATHABX_TEX.get(name or "")


def mathabx_glyph(fontname: str | None, cid: int) -> str | None:
    """This table's glyph name for a slot of a mathabx font, or None to abstain.

    Asks, in order: the characters the package declares (`MATHABX_CHAR`: its `+` is slot 0, which pdfminer names
    `grave`), then the declared symbols. A display-size large operator is the text size's NEXTLARGER, eight slots
    up in `mathx` (`mathx10.tfm`: "B0 -> "B8 for \\sum through "B7 -> "BF), and the declaration file names only the
    text size, so the display size is read as the slot eight below it.
    """
    if not fontname or cid is None or cid < 0:
        return None
    m = _MATHABX_FONT.match(fontname)
    if not m:
        return None
    ch = MATHABX_CHAR.get(m.group(1), {}).get(cid)
    if ch:
        return _MATHABX_CHAR_NAME.get(ch)
    if m.group(1) == "mathx" and cid in _MATHX_FENCE:
        return _MATHX_FENCE[cid]
    if m.group(1) == "matha" and cid == 0x3F:        # the text-size root, `\\DeclareMathRadical{\\sqrt}{matha}{"3F}..`
        return "radicalbig"
    if m.group(1) == "mathx" and cid in _MATHX_SIZED_OP:
        return _MATHX_SIZED_OP[cid]
    if m.group(1) == "mathx" and 0xB8 <= cid <= 0xBF:
        cid -= 8
    return mathabx_tex(mathabx_slot(fontname, cid))


def tex_slot(fontname: str, cid: int) -> str | None:
    """The VERIFIED glyph name for a slot, or None."""
    base = fontname.split("+")[-1]
    for (fam, slot), name in _TEX_SLOTS.items():
        if slot == cid and base.lower().startswith(fam.lower()):
            return name
    return None


# --- log-like operator names ----------------------------------------------
#
# TeX sets `\sup`, `\min`, `\lim` and their kin in UPRIGHT ROMAN, so they
# reach the page as ordinary roman letters with no mark of being one token.
# Read letter by letter they become `\mathrm{m}\mathrm{in}`, and worse: a
# neighbouring glyph then attaches to one of the letters as a script, which
# is how `\sup` became `\mathrm{s}_{<}\mathrm{u}_{i}\mathrm{p}_{-}`.
#
# The list is TeX's own set of log-like functions (Knuth, Appendix B).
# Longest match first, so `limsup` is not read as `lim` followed by `sup`.
OPERATOR_NAMES = (
    "arccos", "arcsin", "arctan", "liminf", "limsup", "injlim", "projlim",
    "varliminf", "varlimsup", "varinjlim", "varprojlim",
    "cosh", "coth", "sinh", "tanh", "det", "dim", "exp", "gcd", "hom",
    "inf", "ker", "lim", "log", "max", "min", "sec", "sup", "arg", "cos",
    "cot", "csc", "deg", "sin", "tan", "ln", "lg", "Pr",
)

# --- LIMIT PLACEMENT, AS A TABLE -------------------------------------------
#
# Whether an operator sets its scripts BELOW/ABOVE or BESIDE is not visible on
# the page: `\\max_{x\\in A}` and `\\log_2` are both upright roman letter runs,
# and only the first centres its condition underneath. No geometry separates
# them, so the reader has to be told. This is that table, and it is taken
# from LaTeX rather than remembered.
#
# PROVENANCE. `amsopn.sty` declares each name as `\\qopname\\relax m{...}` or
# `\\qopname\\relax o{...}` -- m for MOVABLE LIMITS, o for ordinary. Extracted
# from the installed TeX tree (texmf-dist/tex/latex/amsmath/amsopn.sty):
#
#     m (12)  Pr det gcd inf injlim lim liminf limsup max min projlim sup
#     o (22)  arccos arcsin arctan arg cos cosh cot coth csc deg dim exp hom
#             ker lg ln log sec sin sinh tan tanh
#
# `\\varlimsup`, `\\varliminf`, `\\varinjlim`, `\\varprojlim` and `\\varlim` are
# built separately in the same file (from an overlined `lim`) and take limits
# like the family they belong to.
#
# NOTE, because it is the obvious mistake and it was made: `\\dim`, `\\hom`,
# `\\ker`, `\\deg` and `\\arg` LOOK like they belong with `\\max` and `\\min`
# -- they are short, upright, and take a subscript -- and amsopn declares all
# five `o`. Their scripts sit beside them. Treating them as limit operators
# makes the reader claim a neighbouring term's scripts.
LIMIT_OPERATORS = frozenset((
    "Pr", "det", "gcd", "inf", "injlim", "lim", "liminf", "limsup",
    "max", "min", "projlim", "sup",
    "varinjlim", "varliminf", "varlimsup", "varprojlim",
))
# `varlim` is NOT in that set: `\\varlim@` is amsopn's internal helper
# (`\\protected\\def\\varlim@#1#2`), not a command an author can write. There
# are exactly four `\\var*lim` operators. Scraping the file for
# `\\protected\\def\\(var[a-z]+)` picks the helper up because `\\b` matches at
# the `@`.
#
# KERNEL-ONLY CAVEAT, recorded because nothing here can detect it. Without
# `amsmath`, `latex.ltx` leaves `\\dim` and `\\ker` WITHOUT `\\nolimits`, so
# they take under-limits in display style; `amsopn` redefines both to `o`.
# A reader working from the PDF cannot see which was loaded. All 102 gold
# documents in this corpus load `amsmath`, and none of them writes `\\dim_`
# or `\\ker_`, so the question is not live here -- but a document that skips
# `amsmath` and subscripts a `\\dim` will be read with its script beside the
# operator when the page shows it underneath.

#: Sum-class operators, which take limits in display style AND change size.
#: These arrive as glyphs from the extensible font, so they are named by
#: GLYPH, not by control sequence. The `display`/`text` suffix is the size
#: TeX chose, which is itself the statement of which style the row is in:
#: `summationdisplay` carries its limits above and below, `summationtext`
#: beside it. Measured over the corpus, the extensible font yields exactly
#: `integraldisplay`, `summationdisplay`, `summationtext` and
#: `productdisplay`; the rest of the class is listed because it is the same
#: class, not because this corpus exercises it.
# INTEGRALS ARE NOT IN THIS LIST, and the corpus is why. Measured over the
# 102 documents, counting where each operator's scripts actually sit:
#
#     summationdisplay   140 under   59 beside
#     productdisplay      59 under   11 beside
#     integraldisplay      2 under   21 beside     <-- the odd one out
#
# which is right and the table was wrong: `\\int` is `\\nolimits` by default
# even in display style -- TeX sets its limits at the upper right, not above
# and below -- while `\\sum` and `\\prod` are `\\displaylimits`. Listing
# integrals here would have made the reader hunt for a condition underneath
# an operator that never has one.
_LARGE_OP_STEMS = (
    "summation", "product", "coproduct",
    "union", "intersection", "unionmulti", "squareunion",
    "logicaland", "logicalor", "circleplus", "circlemultiply", "circledot",
)
LARGE_OPERATORS_DISPLAY = frozenset(s + "display" for s in _LARGE_OP_STEMS)
LARGE_OPERATORS_TEXT = frozenset(s + "text" for s in _LARGE_OP_STEMS)


def _operator_basename(glyphname: "str | None", latex: "str | None" = None) -> "str | None":
    r"""A glyph name with its PostScript variant suffix removed.

    T-0199. `project` states the rule and acts on it -- "A NAME WITH A VARIANT
    SUFFIX IS THE SAME GLYPH", `<name>.<variant>` -- and the two limit tables
    below did not, because they are keyed by the base name and were handed the
    raw name. So `summationdisplay.1`, which is what `txexs` names every `\sum`
    in a txfonts document, answered False to both questions and the limit
    machinery in `structure.py` was simply OFF there: no limit claimed back
    from the operator's left (741), no owner decided by the stream (760), no
    `\limits` emitted where the page sets the condition underneath.

    MEASURED, by asking pdfminer's font objects for the names the font itself
    states -- not the PDF's /Encoding /Differences, which a txfonts subset does
    not carry at all (the names are in the embedded CFF charset, and a census
    that read the dictionary reported zero on the very page whose reading holds
    nine `summationdisplay.1`):

        board52      30 documents,    9 carry a large operator,   1 suffixed
        library   5,445 documents, 4,245 carry a large operator,  98 suffixed

    Every one of the 98 is `txexs`, the txfonts extension font, and 41 of them
    are arXiv e-prints against 57 library books. So the class is real but
    named: one font, 2.3% of the documents that have a large operator at all.
    The suffixes it uses are `summationdisplay.1` (83 documents),
    `summationtext.1` (77), `uniontext.1` (28), `productdisplay.1` (24) and
    nine more -- `txexs` holds every sum-class operator twice.

    The library population is every folder whose cached `pdffonts` probe names
    a TeX maths extension font, plus the 544 with no probe: 5,310 documents, 20
    unreadable. The 135 excluded documents that load an OpenType maths font
    instead were scanned separately and none is suffixed -- those fonts name
    glyphs by codepoint (`uni2211`), which `project` handles by another path.

    A name with no suffix is returned unchanged, so nothing that worked before
    takes a different path.
    """
    if not glyphname:
        return None
    # `product` and `summation` are MnSymbol's and mathpazo's, and an operator only where the font made them `\prod`, `\sum`
    if glyphname.endswith((".disp", ".big")) or glyphname == "uni2210" or (glyphname, latex) in (("product", r"\prod"), ("summation", r"\sum")):
        mn = _MNSYMBOL_OPS.get(glyphname)      # names no other font uses
        if mn is not None:
            return mn[2]
    return glyphname.split(".")[0] or None


def may_take_limits(latex: str | None = None,
                    glyphname: str | None = None) -> bool:
    r"""COULD a script centred under this operator be one of its limits?

    Not the same question as `takes_limits`, which answers what LaTeX does by
    DEFAULT. Two things put limits under an operator that the default would
    have set beside it: `\limits` after any Op atom, and a display sub-formula
    set in text style. Measured on the corpus, `producttext` -- the text-size
    product -- carries limits above and below 31 times against 9 beside, e.g.
    `\prod` with `i=1` under it and `8` over it in wzlxjtu-078 and -084.

    So for the SUM CLASS the size variant is not evidence either way, and the
    geometry decides: a script that overhangs the operator horizontally is a
    limit, a script sitting to its right is not. A named operator is still
    judged by the table, because `\log_2` and `\max_{x}` are identical runs of
    upright letters and geometry cannot separate them.
    """
    if latex and (latex.lstrip("\\") in LIMIT_OPERATORS
                  or latex.startswith("\\operatorname*{")):
        return True
    name = _operator_basename(glyphname, latex)
    return bool(name) and (name in LARGE_OPERATORS_DISPLAY
                           or name in LARGE_OPERATORS_TEXT)


def takes_limits(latex: str | None = None, glyphname: str | None = None) -> bool:
    """Does this operator set its scripts BELOW and ABOVE, not beside?

    Answers for both classes: a named operator by its control sequence, a
    sum-class operator by its glyph. A `...text` glyph is the SAME operator
    set in text style, where TeX puts the limits beside it -- so it is
    deliberately not in the display set.
    """
    if latex and (latex.lstrip("\\") in LIMIT_OPERATORS
                  or latex.startswith("\\operatorname*{")):
        return True
    name = _operator_basename(glyphname, latex)
    return bool(name) and name in LARGE_OPERATORS_DISPLAY


_BY_LENGTH = tuple(sorted(OPERATOR_NAMES, key=len, reverse=True))


def operator_name(text: str) -> str | None:
    r"""The LaTeX command for a run of roman letters, if it is one.

    Exact match only. A run spelling `sup` is `\sup`; a run spelling `supp`
    is not, and guessing would turn a variable name into an operator.
    """
    for name in _BY_LENGTH:
        if text == name:
            return "\\" + name
    return None


def operator_prefix(text: str) -> str | None:
    """The longest operator name this run STARTS with, or None."""
    for name in _BY_LENGTH:
        if text.startswith(name):
            return name
    return None


#: THE ADOBE GLYPH LIST, in ONE place for every reader.
#:
#: pdfminer ships it (4281 entries). It lives here because `pdfreader`'s glyph
#: reader (`docmodel_six._spell_glyph`) and `pdfdrill`'s chars extractor
#: (`cid_glyphs.glyph_name_to_char`) both need it, and a second copy of a
#: name-to-character table is how B6 happened: the chars path resolved
#: `CMR10 cid 22` to the name `macron` and then to NOTHING, because its own
#: hand-written table lacked it, while 145 `(cid:N)` tokens reached users'
#: markdown.
try:
    from pdfdrill_pdfminer.glyphlist import glyphname2unicode as _AGL
except Exception:                                            # noqa: BLE001
    _AGL = {}


def agl_char(name: str) -> str:
    """The character a STANDARD glyph name stands for, or "".

    `alpha` -> α, `macron` -> ¯, `reflexsubset` -> ⊆. A subset names variants
    `alpha.1`, so the base before the first dot is tried too.

    ONLY SINGLE CHARACTERS. A name expanding to several is a ligature, which
    `_spell_ligature` owns.

    IT ANSWERS "" FOR A NAME THAT IS NOT A CHARACTER, and that is the point:
    `barex`, `summationdisplay`, `radicalbig`, `bracketleftbig` are TeX's
    extensible PIECES of a big symbol, and MathType's `SI` is a slot number
    with no meaning. Inventing a character for one is worse than the gap.
    """
    if not name:
        return ""
    n = name.lstrip("/")
    for cand in (n, n.split(".")[0]):
        ch = _AGL.get(cand)
        if ch and len(ch) == 1:
            return ch
    return ""


# ===========================================================================
# THE TeX GLYPH-NAME TABLE — ONE copy, for both readers.
#
# B6 items 2+3 (merged). It was in `pdfdrill/cid_glyphs.py`, where only the
# CHARS reader could see it, and the GLYPH reader — which feeds the board — had
# nothing: `texmap.project` returns `latex=None` for all 75 of the board's
# characterless glyphs while this table resolves `[ ] √ ∑ / ̸` correctly. The
# mirror image of ea51847a, where the md path lacked what the glyph path had.
# Two readers, two tables, each missing the other's. So: one table here.
#
# Moved VERBATIM, then extended. The entries below the move are new and each
# is a TeX name the corpus actually contained; nothing is invented from
# folklore, which is this module's rule.
# ===========================================================================
# TeX size/style suffixes: parenleftBig, parenleftbigg, parenleftBigg, …
_TEX_SIZE_SUFFIX = re.compile(
    r"(?:big|Big|bigg|Bigg|BIG)(?:g)?$|(?:small)$")

_GLYPH_BASE = {
    "equalx": "=",                       # newpx's equals (zplx), lib:840d3e7b6fef p242
    "parenleft": "(", "parenright": ")",
    "bracketleft": "[", "bracketright": "]",
    "braceleft": "{", "braceright": "}",
    "angbracketleft": "⟨", "angbracketright": "⟩",
    "floorleft": "⌊", "floorright": "⌋",
    "ceilingleft": "⌈", "ceilingright": "⌉",
    "slash": "/", "backslash": "\\",
    "bar": "|", "vextendsingle": "|", "vextenddouble": "‖",
    "arrowvert": "|", "Arrowvert": "‖",
    "radical": "√", "summationdisplay": "∑", "summationtext": "∑",
    "productdisplay": "∏", "producttext": "∏",
    "integraldisplay": "∫", "integraltext": "∫",
    "uniondisplay": "∪", "intersectiondisplay": "∩",
    "minus": "−", "periodcentered": "·", "multiply": "×", "divide": "÷",
    "lessequal": "≤", "greaterequal": "≥", "notequal": "≠",
    "element": "∈", "arrowright": "→", "arrowleft": "←",
    # 901 — THE TEXBOOK'S TWO MISSING SYMBOLS, both from CMSY.
    # `prime` is the ′ of the styles D′ T′ S′ SS′ that every rule in
    # Appendix G is stated in terms of (127 of them book-wide, each one
    # printed as `(cid:48)`). `negationslash` is the \not of ≠ — TeX sets
    # `\ne` as TWO glyphs at the SAME x, so this is the overstrike half and
    # `_compose_overstrikes` is what joins it to the character it crosses.
    "prime": "′", "negationslash": "\u0338",
    # 902 — manfnt's two signs, which account for 1,527 of the 1,667
    # unresolved manfnt glyphs in The TeXbook. NEITHER HAS A UNICODE
    # CODEPOINT: Knuth's dangerous bend is a drawn road sign and the margin
    # mark is his own triangle, so these are chosen STAND-INS, not decodings
    # — the only entries in this table that are. They are here because the
    # alternative a reader actually got was `(cid:127)(cid:127)(cid:120)`
    # glued to the front of the word EXERCISE, and because both signs are
    # pure signposting: a wrong stand-in misleads nobody about a formula.
    # `pennytop`/`pennyedge` are deliberately NOT mapped — they are two
    # pieces of a drawn penny from a Dirty Tricks example, and no character
    # stands in for a fragment of a picture.
    "dbend": "⚠", "mantriangle": "▶",
}

#: MEASURED ADDITIONS, from every name NEITHER table resolved across all pages
#: of the 10 affected board extracts (107 instances, 21 distinct names):
_GLYPH_BASE.update({
    # AMS symbol fonts
    "greaterorequalslant": "⩾",      # MSAM10, 8 — \geqslant
    "planckover2pi": "ℏ",            # MSBM10, 7 — \hslash
    # a second name for a bar already in the table as `vextenddouble`
    "bardbl": "‖",                   # 8 — \Vert
    # the `text` companions of `display` entries already present
    "intersectiontext": "∩",         # CMEX10, 1
    "uniontext": "∪",                # the pair of `uniondisplay`, for symmetry
    # CMSY relations the corpus carried
    "similarequal": "≃",             # 1 — \simeq
    "mapsto": "↦",                   # 1 — \mapsto
    "intersectionsq": "⊓",           # 1 — \sqcap
    "unionsq": "⊔",                  # 1 — \sqcup
    # T-0163: CMMI/OML position 15. The Adobe list has `epsilon` -> ε but not
    # `epsilon1`, whose `1` marks the variant. WHICH variant is settled by the
    # glyph's own outline, rendered from MT2MIT: a solid back on the LEFT with
    # both arms opening RIGHT and a straight mid-bar — the LUNATE form. ε
    # (U+03B5) is two stacked bowls and is not what the page draws.
    "epsilon1": "ϵ",                 # U+03F5 GREEK LUNATE EPSILON SYMBOL
})

#: DELIBERATELY NOT MAPPED, and the reason is the table's own (902): "no
#: character stands in for a fragment of a picture."
#:
#:   hatwide (3), tildewide (1)  — a WIDE accent spans an expression. `^` is
#:       not what the page shows and the span is the information; that is
#:       structure, not a character.
#:   multicloseleft (1)          — MSBM10, and I could not establish what it
#:       draws. A guess here is a silently wrong formula.
#:   MathType's slot names       — SI 23, NUL 11, STX 6, DC2 4, DC3 4, SOH 3,
#:       ESC 1, c141 3, i.e. 55 instances whose "names" are ASCII control
#:       mnemonics standing for slot numbers. T-0163 owns them, by SHAPE.


def tex_name_char(name: str) -> str:
    """Unicode for a PostScript/TeX glyph name, or "" when unknown.

    Empty for anything unrecognised — the caller keeps the visible `(cid:N)`,
    because a wrong glyph corrupts a formula silently while a visible code is a
    defect someone can see and count.

    Order: the name itself, then a single ASCII letter/digit (`A` is the glyph
    name of A), then the `.N` SUBSET SUFFIX (`summationdisplay.1`, 19 instances
    on the board — the base is in the table and nothing tried it), then the TeX
    SIZE suffix (`parenrightBig` -> `parenright`).
    """
    if not name:
        return ""
    n = name.lstrip("/")
    if n in _GLYPH_BASE:
        return _GLYPH_BASE[n]
    if len(n) == 1 and n.isascii() and n.isalnum():
        return n
    dot = n.split(".")[0]
    if dot != n and dot in _GLYPH_BASE:
        return _GLYPH_BASE[dot]
    stripped = _TEX_SIZE_SUFFIX.sub("", dot)
    return _GLYPH_BASE.get(stripped, "")


# ===========================================================================
# MATHTIME PROFESSIONAL 2: A SLOT NAME IS A CODE POSITION.
#
# T-0163. MTPro2's fonts name their slots with ASCII CONTROL NAMES — `NUL`,
# `SOH`, `STX`, `SI`, `DC2`, `DC3`, `ESC` — and a control name IS its position:
# NUL=0, SOH=1, STX=2, SI=15, DC2=18, DC3=19, ESC=27. `c141` is position 141
# written out. So the name is not meaningless, as this task believed for two
# days; it is an integer in disguise, and the integer indexes TeX's own
# encoding, which this module already carries for CM.
#
# MEASURED on lib:3c16fac66fdd p370: all four fonts DO carry a ToUnicode CMap
# (51, 23, 29 and 12 codes), and these 9 slots are absent from every one — 136
# of MT2MIT's 142 glyphs on that page read fine. So the defect is per SLOT.
#
# EVERY ENTRY IS SHAPE-VERIFIED against the glyph's own outline, read from the
# embedded CFF under the PDF's /Encoding /Differences name and rendered
# (work/run-files/t0163/shapetest.py):
#
#   MT2SYT SI  -> CMSY 15 bullet          a filled disc
#   MT2SYT NUL -> CMSY  0 minus           a solid bar, aspect 0.08
#   MT2SYT STX -> CMSY  2 multiply        two crossing diagonals
#   MT2SYT SOH -> CMSY  1 periodcentered  a disc IDENTICAL to the bullet's
#                                         outline — bullet and periodcentered
#                                         differ only in SIZE, which is why
#                                         shape alone could never separate
#                                         them and the POSITION must.
#   MT2EXA DC2 -> CMEX 18 parenleftbigg   a tall paren bulging left
#   MT2EXA DC3 -> CMEX 19 parenrightbigg  its exact mirror (equal ink area,
#                                         which is why both measured 430 cells)
#   MT2BMIT ESC-> CMMI 27 sigma           a top tail over a bowl
#   MT2MIT SI  -> CMMI 15 epsilon1        a lunate epsilon
#
# A POSITION OUTSIDE THE ENCODING STAYS UNREAD: MT2MIT `c141` is 141, past
# CMMI's table, and MTPro2's extension range is not something this table
# claims to know. It keeps its `(cid:N)`, which is a defect someone can see
# rather than a wrong symbol in a formula.
# ===========================================================================

#: ASCII control names, which are what MTPro2 calls its low slots.
_ASCII_CONTROL = {
    "NUL": 0, "SOH": 1, "STX": 2, "ETX": 3, "EOT": 4, "ENQ": 5, "ACK": 6,
    "BEL": 7, "BS": 8, "TAB": 9, "HT": 9, "LF": 10, "VT": 11, "FF": 12,
    "CR": 13, "SO": 14, "SI": 15, "DLE": 16, "DC1": 17, "DC2": 18, "DC3": 19,
    "DC4": 20, "NAK": 21, "SYN": 22, "ETB": 23, "CAN": 24, "EM": 25,
    "SUB": 26, "ESC": 27, "FS": 28, "GS": 29, "RS": 30, "US": 31, "DEL": 127,
}

#: MTPro2 font stem -> the TeX encoding whose table names its positions.
#: MathTime Pro 2's own slots (see `project`): by name for the low control
#: names, by code for the rest -- the C route's table, pdf2mmd3 d821609.
_MT2_BY_NAME = {
    ("MT2SY", "NUL"): "-", ("MT2SY", "SOH"): r"\cdot", ("MT2SY", "ETX"): r"\ast",
    ("MT2SY", "SI"): r"\bullet",
    ("MT2EX", "NUL"): r"\bigl(", ("MT2EX", "SOH"): r"\bigr)",
}
_MT2_BY_CODE = {
    ("MT2SY", 67): "+", ("MT2SY", 68): "=", ("MT2SY", 55): r"\mapstochar",
    ("MT2SY", 33): r"\rightarrow", ("MT2SY", 151): r"\cong",
    ("MT2MI", 46): "(", ("MT2MI", 47): ")", ("MT2MI", 58): ".", ("MT2MI", 59): ",",
    ("MT2MI", 61): "/", ("MT2MI", 29): r"\alpha",
    ("MT2EX", 101): r"\widetilde",
}
_MT2_KIND = {r"\bigl(": "delimiter", r"\bigr)": "delimiter", r"\widetilde": "accent"}
#: ...and the character each one IS, for the glyph's text (an accent or a
#: piece with no character of its own is not listed)
_MT2_CHAR = {"-": "\u2212", r"\cdot": "\u00b7", r"\ast": "\u2217", r"\bullet": "\u2022",
             r"\bigl(": "(", r"\bigr)": ")", "+": "+", "=": "=", r"\rightarrow": "\u2192",
             r"\cong": "\u2245", "(": "(", ")": ")", ".": ".", ",": ",", "/": "/",
             r"\alpha": "\u03b1"}


def mtpro2_layout_char(fontname: str, glyphname: str, cid: int = -1) -> str:
    """The character a MathTime Pro 2 slot of `mtpro2_layout` is, or ""."""
    tok = mtpro2_layout(fontname or "", glyphname or "", cid)
    return _MT2_CHAR.get(tok.latex, "") if tok is not None else ""


def mtpro2_layout(fontname: str, glyphname: str, cid: int = -1) -> "TexToken | None":
    """MathTime Pro 2's token for this slot, or None (not an MT2 font, or a
    slot the table does not list)."""
    base = fontname.split("+")[-1].upper()
    fam = next((f for f in ("MT2SY", "MT2MI", "MT2EX") if f in base), None)
    if fam is None:
        return None
    tex = _MT2_BY_NAME.get((fam, glyphname))
    if tex is None and glyphname not in ("NUL", "SOH", "ETX"):
        tex = _MT2_BY_CODE.get((fam, cid))
    if tex is None:
        return None
    return TexToken(tex, _MT2_KIND.get(tex, "atom"), None, "corpus")


_MTPRO2_FONT = re.compile(r"(?:^|\+)MT2(?:B?MI|B?SY|EX)", re.I)

_MTPRO2_ENCODING = (
    ("MT2BMI", "CMMI"), ("MT2MI", "CMMI"),      # OML, upright order matters:
    ("MT2BSY", "CMSY"), ("MT2SY", "CMSY"),      # the bold stems are prefixes
    ("MT2EX", "CMEX"),                          # OMX
)


def mtpro2_glyph_name(fontname: str, slotname: str, cid: int = -1) -> str:
    """The TeX glyph name for an MTPro2 slot, or "".

    `fontname` selects the encoding, the slot NAME gives the position (it is an
    ASCII control name, or `cNNN`), and `cid` is the fallback when the name is
    something else. "" for a font this does not cover or a position the
    encoding does not define — the caller then leaves the glyph unread.
    """
    base = (fontname or "").split("+")[-1].upper()
    enc = ""
    for stem, e in _MTPRO2_ENCODING:
        if base.startswith(stem):
            enc = e
            break
    if not enc:
        return ""
    n = (slotname or "").strip().lstrip("/")
    pos = _ASCII_CONTROL.get(n.upper())
    if pos is None and len(n) > 1 and n[0] in "cC" and n[1:].isdigit():
        pos = int(n[1:])
    if pos is None and cid >= 0:
        pos = cid
    if pos is None:
        return ""
    return CM_ENCODING.get(enc, {}).get(pos, "") or ""

