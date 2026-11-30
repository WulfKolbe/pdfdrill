"""The owner's Redlich92.pdf (glyphdrill4-72, 2026-11-30): gd3-overlay
replaced 587 of 600 OCR-layer lines and read "We begin by assumng that the
sensoy input sipal", where the layer had "assuming ... sensory ... signal".
glyphscan keeps the layer when the overlay's dictionary-word share is more
than OVERLAY_WORD_GAP points below the layer's."""
import subprocess
from pathlib import Path

import pytest

C = pytest.importorskip("pdfdrill.commands")
S = pytest.importorskip("pdfdrill.spellqc")

GOOD = ("We begin by assuming that the sensory input signal representing the "
        "visual scene is processed by a network whose weights develop slowly. ") * 8
BAD = ("We begin by assumng that the sensoy input sipal mpresenting the "
       "vsual scune is procesed by a netwrk whose wights develp slowy. ") * 8


def _layer(monkeypatch, text):
    class R:
        stdout = text
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R())


def _doc(text):
    return {"pages": [{"lines": [{"text": text}]}]}


@pytest.fixture(autouse=True)
def _needs_english():
    if not S.get_speller("en").available:
        pytest.skip("no English dictionary on this install")


def test_a_far_worse_overlay_gives_the_layer_back(monkeypatch):
    _layer(monkeypatch, GOOD)
    why = C._overlay_reads_worse(Path("x.pdf"), _doc(BAD))
    assert "dictionary words" in why and "OCR layer" in why


def test_a_close_overlay_is_kept(monkeypatch):
    _layer(monkeypatch, GOOD)
    assert C._overlay_reads_worse(Path("x.pdf"), _doc(GOOD)) == ""


def test_no_layer_text_keeps_the_overlay(monkeypatch):
    _layer(monkeypatch, "")
    assert C._overlay_reads_worse(Path("x.pdf"), _doc(BAD)) == ""
