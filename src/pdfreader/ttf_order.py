r"""Text for a CID TrueType font that states no Unicode and no glyph names: by the Macintosh standard order.

eiii_2011 p39-p40 (outside pages) set their tables in subset Arial and ArialNarrow, CID-keyed, Identity-H, with no
ToUnicode, and the embedded programs keep neither `cmap` nor `post`. Every glyph read `(cid:N)`, written U+FFFD: a
page of tables with no text at all. The subsets keep the original glyph ids (663 and 3417 glyphs, the faces' full
counts), and a TrueType face's first 258 glyphs follow Apple's standard order (TrueType reference, `post` format 1):
36 is `A`, 68 is `a`, 19-28 the digits. pdftotext writes the glyph id as the code and reads `*UXQG` for `Grund`.

Taken only where the font's own widths say the order holds: the ten digits share one advance and the space is
narrower than a digit. A face that is not in this order fails that (its digits sit elsewhere) and stays unread.
Base install only: pypdf and struct."""
import struct

#: Apple's 258 standard glyph names, in order (TrueType `post` format 1)
MAC_STANDARD_ORDER = tuple("""
    .notdef .null nonmarkingreturn space exclam quotedbl numbersign dollar percent ampersand quotesingle
    parenleft parenright asterisk plus comma hyphen period slash zero one two three four five six seven eight
    nine colon semicolon less equal greater question at A B C D E F G H I J K L M N O P Q R S T U V W X Y Z
    bracketleft backslash bracketright asciicircum underscore grave a b c d e f g h i j k l m n o p q r s t u v
    w x y z braceleft bar braceright asciitilde Adieresis Aring Ccedilla Eacute Ntilde Odieresis Udieresis
    aacute agrave acircumflex adieresis atilde aring ccedilla eacute egrave ecircumflex edieresis iacute igrave
    icircumflex idieresis ntilde oacute ograve ocircumflex odieresis otilde uacute ugrave ucircumflex udieresis
    dagger degree cent sterling section bullet paragraph germandbls registered copyright trademark acute
    dieresis notequal AE Oslash infinity plusminus lessequal greaterequal yen mu partialdiff summation product
    pi integral ordfeminine ordmasculine Omega ae oslash questiondown exclamdown logicalnot radical florin
    approxequal Delta guillemotleft guillemotright ellipsis nonbreakingspace Agrave Atilde Otilde OE oe endash
    emdash quotedblleft quotedblright quoteleft quoteright divide lozenge ydieresis Ydieresis fraction currency
    guilsinglleft guilsinglright fi fl daggerdbl periodcentered quotesinglbase quotedblbase perthousand
    Acircumflex Ecircumflex Aacute Edieresis Egrave Iacute Icircumflex Idieresis Igrave Oacute Ocircumflex apple
    Ograve Uacute Ucircumflex Ugrave dotlessi circumflex tilde macron breve dotaccent ring cedilla hungarumlaut
    ogonek caron Lslash lslash Scaron scaron Zcaron zcaron brokenbar Eth eth Yacute yacute Thorn thorn minus
    multiply onesuperior twosuperior threesuperior onehalf onequarter threequarters franc Gbreve gbreve
    Idotaccent Scedilla scedilla Cacute cacute Ccaron ccaron dcroat
""".split())


def _tables(data: bytes) -> dict:
    """the sfnt table directory: {tag: (offset, length)}"""
    if len(data) < 12:
        return {}
    n = struct.unpack(">H", data[4:6])[0]
    out = {}
    for k in range(n):
        rec = data[12 + 16 * k:28 + 16 * k]
        if len(rec) < 16:
            break
        tag, _, off, ln = struct.unpack(">4sIII", rec)
        out[tag.decode("latin-1")] = (off, ln)
    return out


def standard_order_names(data: bytes) -> "dict[int, str] | None":
    """{glyph id: name} for a TrueType program with no `cmap` and no `post` whose widths fit the standard order,
    else None."""
    t = _tables(data)
    if "cmap" in t or "post" in t or not all(k in t for k in ("maxp", "hhea", "hmtx")):
        return None
    off, _ = t["maxp"]
    n_glyphs = struct.unpack(">H", data[off + 4:off + 6])[0]
    off, _ = t["hhea"]
    n_metrics = struct.unpack(">H", data[off + 34:off + 36])[0]
    if n_glyphs < len(MAC_STANDARD_ORDER) or n_metrics < 1:
        return None
    off, ln = t["hmtx"]

    def adv(g: int) -> int:
        g = min(g, n_metrics - 1)
        return struct.unpack(">H", data[off + 4 * g:off + 4 * g + 2])[0] if 4 * g + 2 <= ln else -1
    digits = {adv(g) for g in range(19, 29)}
    if len(digits) != 1 or not 0 < adv(3) < digits.pop():
        return None
    return dict(enumerate(MAC_STANDARD_ORDER))


def page_fonts(path: str, page_index: int) -> dict:
    """{BaseFont without its slash: {cid: Unicode text}} for the page's CID TrueType fonts this applies to"""
    try:
        from pypdf import PdfReader
        from pdfdrill_pdfminer.glyphlist import glyphname2unicode
        page = PdfReader(path).pages[page_index]
        fonts = page["/Resources"]["/Font"]
    except Exception:                                    # noqa: BLE001
        return {}
    out = {}
    for _, f in fonts.items():
        try:
            f = f.get_object()
            if f.get("/Subtype") != "/Type0" or "/ToUnicode" in f or f.get("/Encoding") not in ("/Identity-H", "/Identity-V"):
                continue
            d = f["/DescendantFonts"][0].get_object()
            if d.get("/CIDToGIDMap", "/Identity") != "/Identity":
                continue
            ff = d["/FontDescriptor"].get_object().get("/FontFile2")
            names = standard_order_names(ff.get_object().get_data()) if ff is not None else None
        except Exception:                                # noqa: BLE001
            continue
        if names:
            out[str(f["/BaseFont"]).lstrip("/")] = {g: glyphname2unicode[n] for g, n in names.items()
                                                    if n in glyphname2unicode}
    return out
