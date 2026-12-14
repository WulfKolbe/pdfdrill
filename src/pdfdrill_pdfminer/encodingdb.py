import logging
import re
from collections.abc import Iterable
from typing import ClassVar, cast

from pdfdrill_pdfminer.glyphlist import glyphname2unicode
from pdfdrill_pdfminer.latin_enc import ENCODING
from pdfdrill_pdfminer.pdfexceptions import PDFKeyError
from pdfdrill_pdfminer.psparser import PSLiteral

HEXADECIMAL = re.compile(r"[0-9a-fA-F]+")

log = logging.getLogger(__name__)


def name2unicode(name: str) -> str:
    """Converts Adobe glyph names to Unicode numbers.

    In contrast to the specification, this raises a KeyError instead of return
    an empty string when the key is unknown.
    This way the caller must explicitly define what to do
    when there is not a match.

    Reference:
    https://github.com/adobe-type-tools/agl-specification#2-the-mapping

    :returns unicode character if name resembles something,
    otherwise a KeyError
    """
    if not isinstance(name, str):
        raise PDFKeyError(
            f'Could not convert unicode name "{name}" to character because '
            f"it should be of type str but is of type {type(name)}",
        )

    name = name.split(".")[0]
    components = name.split("_")

    if len(components) > 1:
        return "".join(map(name2unicode, components))

    elif name in glyphname2unicode:
        return glyphname2unicode[name]

    elif name.startswith("uni"):
        name_without_uni = name.strip("uni")

        if HEXADECIMAL.match(name_without_uni) and len(name_without_uni) % 4 == 0:
            unicode_digits = [
                int(name_without_uni[i : i + 4], base=16)
                for i in range(0, len(name_without_uni), 4)
            ]
            for digit in unicode_digits:
                raise_key_error_for_invalid_unicode(digit)
            characters = map(chr, unicode_digits)
            return "".join(characters)

    elif name.startswith("u"):
        name_without_u = name.strip("u")

        if HEXADECIMAL.match(name_without_u) and 4 <= len(name_without_u) <= 6:
            unicode_digit = int(name_without_u, base=16)
            raise_key_error_for_invalid_unicode(unicode_digit)
            return chr(unicode_digit)

    raise PDFKeyError(
        f'Could not convert unicode name "{name}" to character because '
        "it does not match specification",
    )


def raise_key_error_for_invalid_unicode(unicode_digit: int) -> None:
    """Unicode values should not be in the range D800 through DFFF because
    that is used for surrogate pairs in UTF-16

    :raises KeyError if unicode digit is invalid
    """
    if 55295 < unicode_digit < 57344:
        raise PDFKeyError(
            f"Unicode digit {unicode_digit} is invalid because "
            "it is in the range D800 through DFFF",
        )


class EncodingDB:
    std2unicode: ClassVar[dict[int, str]] = {}
    mac2unicode: ClassVar[dict[int, str]] = {}
    win2unicode: ClassVar[dict[int, str]] = {}
    pdf2unicode: ClassVar[dict[int, str]] = {}
    std2name: ClassVar[dict[int, str]] = {}
    mac2name: ClassVar[dict[int, str]] = {}
    win2name: ClassVar[dict[int, str]] = {}
    pdf2name: ClassVar[dict[int, str]] = {}
    for name, std, mac, win, pdf in ENCODING:
        c = name2unicode(name)
        if std:
            std2unicode[std] = c
            std2name[std] = name
        if mac:
            mac2unicode[mac] = c
            mac2name[mac] = name
        if win:
            win2unicode[win] = c
            win2name[win] = name
        if pdf:
            pdf2unicode[pdf] = c
            pdf2name[pdf] = name
    # The PDF Reference (D.1, note) puts the hyphen at WinAnsi 0255; the
    # ENCODING row ("space", None, 202, 173, None) names it "space".
    win2name[173] = "hyphen"

    encodings: ClassVar[dict[str, dict[int, str]]] = {
        "StandardEncoding": std2unicode,
        "MacRomanEncoding": mac2unicode,
        "WinAnsiEncoding": win2unicode,
        "PDFDocEncoding": pdf2unicode,
    }

    name_encodings: ClassVar[dict[str, dict[int, str]]] = {
        "StandardEncoding": std2name,
        "MacRomanEncoding": mac2name,
        "WinAnsiEncoding": win2name,
        "PDFDocEncoding": pdf2name,
    }

    @classmethod
    def get_encoding(
        cls,
        name: str,
        diff: Iterable[object] | None = None,
    ) -> dict[int, str]:
        cid2unicode = cls.encodings.get(name, cls.std2unicode)
        if diff:
            cid2unicode = cid2unicode.copy()
            cid = 0
            for x in diff:
                if isinstance(x, int):
                    cid = x
                elif isinstance(x, PSLiteral):
                    try:
                        cid2unicode[cid] = name2unicode(cast(str, x.name))
                    except (KeyError, ValueError) as e:
                        log.debug(str(e))
                    cid += 1
        return cid2unicode

    @classmethod
    def get_encoding_names(
        cls,
        name: str,
        diff: Iterable[object] | None = None,
        base: bool = True,
    ) -> dict[int, str]:
        """cid -> POSTSCRIPT GLYPH NAME, the twin of `get_encoding`.

        `get_encoding` answers "what Unicode character is this?" and drops the
        entry when there is no answer — which is why a `/star` or `/lscript`
        from a TeX maths font arrives downstream as `(cid:7)`. The glyph NAME
        is what the PDF actually states, it is always available where a
        `/Differences` array or a base encoding is, and it is a strictly
        stronger identifier than Unicode: `parenleftbigg` and `parenleftbig`
        are one Unicode character but two different glyphs.

        No name is ever dropped: unlike `get_encoding` this never calls
        `name2unicode`, so an unmappable name is still reported.

        Pass `base=False` for a SYMBOLIC font that states no base encoding.
        Such a font carries its own built-in encoding, so only the
        `/Differences` entries are stated by the PDF and the Latin tables say
        nothing about the rest — returning their names would be an invention
        rather than a reading.
        """
        cid2name = cls.name_encodings.get(name, cls.std2name) if base else {}
        if diff:
            cid2name = cid2name.copy()
            cid = 0
            for x in diff:
                if isinstance(x, int):
                    cid = x
                elif isinstance(x, PSLiteral):
                    cid2name[cid] = cast(str, x.name)
                    cid += 1
        return cid2name
