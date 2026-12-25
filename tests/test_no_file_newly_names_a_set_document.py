"""No tracked file names a set document (board, held-out, closed) it did not name on 2026-12-25 (coordinator,
2026-12-25: a session developed a fix on a closed document's pages and named it in a comment; the names already in
the repo stay, none are added). Skips where the group's set list is not on the machine (a fresh clone elsewhere).

A file that is moved or renamed changes its pairs. Then the baseline may be regenerated without asking, provided the
set of documents in it does not grow; the commit message gives the document count before and after (coordinator,
2026-12-25). Any other regeneration only on the coordinator's word."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import setnames  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join(ROOT, "tests", "data", "set_names_baseline.txt")
SELF = ("tests/data/set_names_baseline.txt", "tests/setnames.py", "tests/test_no_file_newly_names_a_set_document.py")


def _set_pages():
    if not os.path.isfile(os.path.join(setnames.SCRIPTS, "set_pages.py")):
        pytest.skip("no ~/drillgroup/scripts/set_pages.py on this machine")
    sys.path.insert(0, setnames.SCRIPTS)
    import set_pages
    return set_pages


def test_no_file_newly_names_a_set_document():
    set_pages = _set_pages()
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        pytest.skip("not a git checkout")
    base = {l.strip() for l in open(BASELINE) if l.strip() and not l.startswith("#")}
    now = setnames.pairs(ROOT, set_pages, skip=SELF)
    new = sorted(path for lid, path in now if setnames.digest(lid, path) not in base)
    assert not new, ("these tracked files name a board, held-out or closed document they did not name on "
                     f"2026-12-25 (ids not shown; resolve with tests/setnames.py): {sorted(set(new))}")


def test_the_names_are_found_in_every_form(tmp_path):
    """Invented set list: a plain name, its lib id in three spellings and a short page id are each found, a longer
    word holding a key is not."""
    import types
    import hashlib
    sp = types.SimpleNamespace(keys=lambda d: {d, "lib:" + hashlib.sha256(d.encode()).hexdigest()[:12]})
    key_of, short_of = setnames._keys(sp, {"zz-invented-doc", "lib:0123456789ab"})
    lid = "lib:" + hashlib.sha256(b"zz-invented-doc").hexdigest()[:12]
    find = lambda t: setnames._names(t, key_of, short_of, 40)
    assert find("see zz-invented-doc p3") == {lid}
    assert find("(lib:0123456789ab, p4)") == find("lib_0123456789ab-p0004") == {"lib:0123456789ab"}
    assert find("page 01234567-12 again") == {"lib:0123456789ab"}
    assert find("xzz-invented-docs and 0123456789abc") == set()
