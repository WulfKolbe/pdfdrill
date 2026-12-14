"""The patched pdfminer is part of pdfdrill, so no `pip install` can take it away.

It used to be a build of pdfminer.six in the environment. pdfplumber pins `pdfminer.six==<release>`, pip put the
stock release over it, everything still imported, and no formula was read (P1, 2026-10-20; again with the wheel of
2026-12-13). Now it is `src/pdfdrill_pdfminer`, written by `vendor/make-pdfminer-copy.sh`, and the reader imports
only that.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
COPY = ROOT / "src" / "pdfdrill_pdfminer"
#: what a skip names, for a copy that is behind the patch
INSTALLER = "bash vendor/make-pdfminer-copy.sh"


def fork_missing(*features) -> list:
    """Which of `features` the loaded pdfminer lacks — asked of the module.

    Thin wrapper over `pdfreader.build_identity.missing`, which is the ONE
    place that answers this; a second copy of the rule here is how the two
    drift apart (the repo already carries
    `test_the_package_helper_does_not_duplicate_the_rule` for the same
    reason). Default `glyph_identity`: `LTChar.glyphname`, the feature whose
    absence P1 was about.
    """
    from pdfreader import build_identity
    return build_identity.missing(*(features or ("glyph_identity",)))


def requires_fork(*features):
    """A skipif for a test that reads an attribute only the fork adds.

    Used by `test_r2_glyphname_reliable.py` (`LTChar.glyphname`),
    `test_docmodel_six.py` and `test_runin_heading.py` (`LTChar.invisible`,
    read by `docmodel_six.py:2936`). On a base install those seven tests
    raised `AttributeError` and read exactly like broken code; the fix is not
    to install the fork everywhere, it is to say which tool is missing.
    """
    absent = fork_missing(*features)
    return pytest.mark.skipif(
        bool(absent),
        reason="this pdfminer has no %s — %s" % (", ".join(absent) or "?",
                                                 INSTALLER))


def test_the_copy_names_the_glyphs_and_is_not_behind_the_patch():
    from pdfreader import build_identity
    assert not fork_missing(*build_identity.features())
    assert build_identity.stale_build() == []
    assert Path(build_identity.identity()["path"]).resolve() == COPY


def test_the_readers_code_imports_only_the_copy():
    """An object of pip's pdfminer.six handed to the reader is of no class the reader knows."""
    stock = re.compile(r"^\s*(?:from|import) pdfminer\b", re.M)
    found = [str(p.relative_to(ROOT)) for d in ("pdfreader", "pdfdrill", "pdfdrill_pdfminer")
             for p in (ROOT / "src" / d).rglob("*.py") if stock.search(p.read_text(encoding="utf-8"))]
    assert found == []


def test_the_copy_names_its_source_and_carries_the_licence():
    import pdfdrill_pdfminer
    pin = re.search(r'^PIN="(\w+)"', (ROOT / "vendor" / "make-pdfminer-copy.sh").read_text(), re.M).group(1)
    assert pin in pdfdrill_pdfminer.__version__ and pin in (ROOT / "vendor" / "install-pdfminer-fork.sh").read_text()
    text = (COPY / "LICENSE").read_text(encoding="utf-8")
    assert "Yusuke Shinyama" in text and "Permission is hereby granted, free of charge" in text


def test_every_line_the_patch_adds_is_in_the_copy():
    """Offline half of `make-pdfminer-copy.sh --check`, which writes the copy anew and compares every file."""
    name, missing = None, []
    for line in (ROOT / "vendor" / "pdfminer-glyph-identity.patch").read_text(encoding="utf-8").splitlines():
        if line.startswith("+++ b/"):
            name = line[6:]
        elif line.startswith("+") and name and name.startswith("pdfminer/"):
            want = re.sub(r"^(\s*)(from|import) pdfminer\b", r"\1\2 pdfdrill_pdfminer", line[1:])
            if want not in (COPY / name[len("pdfminer/"):]).read_text(encoding="utf-8").splitlines():
                missing.append((name, want))
    assert name and missing == []


def test_the_second_reader_runs_on_the_copy_and_gives_pdfminer_back():
    """`streamreader` is byte-identical to its source and says `from pdfminer`; its front door says which one."""
    code = ("import pdfminer.layout as stock, sys\n"
            "from streamreader_entry import own_pdfminer\n"
            "from streamreader import glyphs\n"
            "import pdfdrill_pdfminer.layout as copy\n"
            "with own_pdfminer():\n"
            "    import pdfminer.layout\n"
            "    assert sys.modules['pdfminer.layout'] is copy and glyphs.missing_features() == []\n"
            "assert sys.modules['pdfminer.layout'] is stock\n"
            "import pdfminer.utils, pdfdrill_pdfminer.utils\n"
            "assert sys.modules['pdfminer.utils'] is not pdfdrill_pdfminer.utils\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    assert r.returncode == 0, r.stderr


def _features():
    from streamreader import glyphs
    return glyphs.missing_features()


def test_the_second_readers_workers_run_on_the_copy_too():
    """Python 3.14 starts a fresh worker, which imported pip's pdfminer: no attribute `cid` (wheel, 2026-12-14)."""
    from concurrent.futures import ProcessPoolExecutor
    from streamreader_entry import own_pdfminer
    with own_pdfminer(), ProcessPoolExecutor(max_workers=1) as pool:
        assert pool.submit(_features).result() == []


def test_the_install_scripts_build_no_pdfminer():
    for name in ("bootstrap.sh", "tools/imageserver/install.sh"):
        assert "pdfminer-fork" not in (ROOT / name).read_text(encoding="utf-8"), name
