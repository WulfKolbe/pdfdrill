r"""A CID TrueType font with no ToUnicode, no `cmap` and no `post` is read by the Macintosh standard glyph order --
where its own widths say the order holds.

A table page set in subset Arial, Identity-H, kept the faces' original glyph ids (3417 glyphs) and dropped every
table that names a glyph: each glyph read `(cid:N)`, written U+FFFD. A face's first 258 glyphs follow Apple's
standard order (36 `A`, 68 `a`, 19-28 the digits). A subset renumbered from 0 does not, and its widths show it."""
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import pytest

T = pytest.importorskip("pdfreader.ttf_order")


def _sfnt(advances: list, extra_tables: tuple = ()) -> bytes:
    """a TrueType program of maxp, hhea, hmtx (and empty extra tables), enough for the directory and the widths"""
    n = len(advances)
    maxp = struct.pack(">IH", 0x00010000, n) + b"\0" * 26
    hhea = b"\0" * 34 + struct.pack(">H", n)
    hmtx = b"".join(struct.pack(">Hh", a, 0) for a in advances)
    tables = [("hhea", hhea), ("hmtx", hmtx), ("maxp", maxp)] + [(t, b"\0" * 8) for t in extra_tables]
    tables.sort()
    head = struct.pack(">IHHHH", 0x00010000, len(tables), 0, 0, 0)
    off = 12 + 16 * len(tables)
    dir_, body = b"", b""
    for tag, data in tables:
        dir_ += struct.pack(">4sIII", tag.encode(), 0, off + len(body), len(data))
        body += data + b"\0" * (-len(data) % 4)
    return head + dir_ + body


def _arial_like(n: int = 3417) -> list:
    adv = [1536] * n
    adv[3] = 569                      # space
    for g in range(19, 29):
        adv[g] = 1139                 # tabular digits
    return adv


def test_the_original_ids_read_by_the_standard_order():
    names = T.standard_order_names(_sfnt(_arial_like()))
    assert names is not None
    assert "".join({"G": "G", "r": "r", "u": "u", "n": "n", "d": "d"}[names[g]] for g in (42, 85, 88, 81, 71)) == "Grund"
    assert names[36] == "A" and names[68] == "a" and names[19] == "zero"


def test_a_renumbered_subset_stays_unread():
    adv = [1593] * 52                 # 52 glyphs: fewer than the order has
    assert T.standard_order_names(_sfnt(adv)) is None
    adv = [1536] * 300
    adv[3] = 569
    adv[25] = 1706                    # digits of unequal width: not the order
    assert T.standard_order_names(_sfnt(adv)) is None


def test_a_font_that_names_its_glyphs_is_left_to_them():
    assert T.standard_order_names(_sfnt(_arial_like(), ("cmap",))) is None
    assert T.standard_order_names(_sfnt(_arial_like(), ("post",))) is None
