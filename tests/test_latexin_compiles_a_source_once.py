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
    # the cached compile still reads: SyncTeX named the folder it was built in, before it was moved into the cache
    assert any(l["text"].startswith("One line") for p in reading.to_lines_json(c2)["pages"] for l in p["lines"])
    assert c1 == c2 and Path(c2.pdf).exists() and Path(c2.synctex).exists()
    assert str(tmp_path / "cache") in c2.pdf and not list((tmp_path / "cache").glob("*.part-*"))
    (src / "paper.tex").write_text(TEX.replace("One", "Another"))
    c3, hit3 = reading.compile_cached(str(src))
    assert not hit3 and c3.pdf != c1.pdf


def test_a_failed_compile_is_not_rebuilt(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX.replace("\\begin{document}", "\\usepackage{nosuchpackageanywhere}\n\\begin{document}"))
    with pytest.raises(reading.CompileFailed):
        reading.compile_cached(str(src))
    calls = []
    monkeypatch.setattr(reading, "compile_source", lambda *a, **k: calls.append(a))
    with pytest.raises(reading.CompileFailed, match="nosuchpackageanywhere"):
        reading.compile_cached(str(src))
    assert calls == []


def test_the_default_cache_is_beside_the_pdf_and_not_hidden(tmp_path, monkeypatch):
    monkeypatch.delenv("PDFDRILL_LATEXIN_CACHE", raising=False)
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    work = tmp_path / "work"
    work.mkdir()
    c, _ = reading.compile_cached(str(src), near=str(work))
    rel = Path(c.pdf).relative_to(work)
    assert rel.parts[0] == "latexin-cache" and not any(p.startswith(".") for p in rel.parts)


def test_a_source_too_large_to_merge_in_minutes_is_refused_before_anything_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(reading, "MAX_SOURCE_TEX", 100)          # the rule, not the number: a book's data is 375 MB
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    (src / "data.tex").write_text("x" * 200)
    monkeypatch.setattr(reading, "source_key", lambda *a, **k: pytest.fail("hashed a source it refuses"))
    with pytest.raises(reading.CompileFailed, match="MB of .tex"):
        reading.compile_cached(str(src))
    assert not (tmp_path / "cache").exists()


def test_the_compile_has_one_time_budget_and_says_when_it_ran_out(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX)
    with pytest.raises(reading.CompileFailed, match="ran past 0 s"):
        reading.compile_source(str(src), str(tmp_path / "build"), timeout=0)


def test_a_refusal_names_each_engines_own_error_and_line(tmp_path, monkeypatch):
    """xelatex stops a pdflatex source at `\\pdfoutput`; reported alone, that hid pdflatex's own error."""
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text("\\pdfoutput=1\n" + TEX.replace("\\begin{document}",
                                   "\\usepackage{nosuchpackageanywhere}\n\\begin{document}"))
    with pytest.raises(reading.CompileFailed) as e:
        reading.compile_cached(str(src))
    msg = str(e.value)
    assert msg.startswith("pdflatex: ! LaTeX Error: File `nosuchpackageanywhere.sty' not found.")
    assert "(l." in msg.split(";")[0] and "xelatex: " in msg


def test_a_source_with_an_error_tex_sets_past_is_compiled_past_it(tmp_path, monkeypatch):
    """Every engine stops at the error with -halt-on-error; without it TeX sets the pages, and the engine says so.
    The merge keeps a page of such a compile only where its ink agrees with the PDF."""
    monkeypatch.setenv("PDFDRILL_LATEXIN_CACHE", str(tmp_path / "cache"))
    src = tmp_path / "src"
    src.mkdir()
    (src / "paper.tex").write_text(TEX.replace("One line", "One line \\undefinedmacro"))
    c, _ = reading.compile_cached(str(src))
    assert c.engine.startswith("pdflatex past 1 error(s)")
    assert Path(c.pdf).exists() and Path(c.synctex).exists()
