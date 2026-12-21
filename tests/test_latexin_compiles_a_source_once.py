r"""A source compiles once: the second call takes the compile from the cache, keyed by the source's bytes (T-0214).

The board merges several pages of one document from several folders; the compile is minutes for a book, so without the
cache every page paid for it again. A changed byte is another key; a source that fails is not rebuilt.
"""
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill.latexin import reading  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("pdflatex"), reason="no pdflatex")

TEX = "\\documentclass{article}\n\\begin{document}\nOne line of text.\n\\end{document}\n"


def test_the_second_call_is_the_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    c1, hit1 = reading.compile_cached(str(src))
    c2, hit2 = reading.compile_cached(str(src))
    assert (hit1, hit2) == (False, True)
    assert c1 == c2 and Path(c2.pdf).exists() and Path(c2.synctex).exists()
    assert str(tmp_path / "cache") in c2.pdf and not list((tmp_path / "cache").glob("*.part-*"))
    (src / "paper.tex").write_text(TEX.replace("One", "Another"))
    c3, hit3 = reading.compile_cached(str(src))
    assert not hit3 and c3.pdf != c1.pdf


def test_a_failed_compile_is_not_rebuilt(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX.replace("One line", "\\undefinedmacro"))
    with pytest.raises(reading.CompileFailed):
        reading.compile_cached(str(src))
    calls = []
    monkeypatch.setattr(reading, "compile_source", lambda *a, **k: calls.append(a))
    with pytest.raises(reading.CompileFailed, match="Undefined control sequence"):
        reading.compile_cached(str(src))
    assert calls == []
