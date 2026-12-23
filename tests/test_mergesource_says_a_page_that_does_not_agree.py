r"""A page merged against a compile page whose ink is not its own is said, with the page that reads like it.

A page copied out of a document and merged without --page was paired with compile page 1 (ink 0.212, an outside
document) and went on by text alone without a word. `reads_like` finds the compile page by its words.
"""
from pdfdrill.latexin import merge

_P33 = ("the front projection of Lambda is precisely the subset where generating functions have critical values "
        "along tangencies moderate singularities parametrized Morse theory constraint")


def _page(text):
    return {"lines": [{"text": w} for w in text.split(" . ")]}


def test_the_page_that_reads_like_it_is_named():
    cpages = {1: _page("Introduction we study higher torsion invariants of Legendrian submanifolds and their "
                       "Lagrangian fillings within cotangent bundles"),
              33: _page(_P33 + " and some more words"),
              34: _page("another page entirely about Waldhausen spaces and tubes inside spheres")}
    assert merge.reads_like(_page(_P33), cpages) == 33


def test_no_page_is_named_when_none_clearly_reads_like_it():
    cpages = {1: _page(_P33), 2: _page(_P33)}
    assert merge.reads_like(_page(_P33), cpages) is None             # two alike: not clearly one
    assert merge.reads_like(_page("short text only"), {1: _page(_P33)}) is None
