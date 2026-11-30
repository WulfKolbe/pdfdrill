"""A Symbol letter is maths, never typewriter (coordinator). The owner's
lawrence05a.pdf has Symbol not embedded; its advances came out uniform, the
advance measurement called it monospace, and 194 Symbol letters were set
\\texttt{...}. Courier, measured the same way, stays typewriter."""
import pytest

texmap = pytest.importorskip("pdfreader.texmap")
LETTERS = "abcdefghijklmnopqrstuvwxyzABCDEFGH"


def _samples(font, n=200):
    return [(font, 6.0, 10.0, LETTERS[i % len(LETTERS)]) for i in range(n)]


def test_uniform_symbol_advances_are_not_monospace():
    assert texmap.measure_monospace(_samples("Symbol")) == set()
    assert texmap.measure_monospace(_samples("ABCDEF+SymbolMT")) == set()


def test_uniform_courier_advances_still_are():
    assert texmap.measure_monospace(_samples("Courier")) == {"Courier"}


def test_a_maths_family_is_never_monospace():
    assert texmap.measure_monospace(_samples("CMSY10")) == set()


def test_a_proportional_family_is_never_monospace():
    # ArialMT on 020066_1_online p4 measured monospace in the 485-page survey
    assert texmap.measure_monospace(_samples("ABCDEF+ArialMT")) == set()
