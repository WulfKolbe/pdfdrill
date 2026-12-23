"""pdfreader --info answers the pdfinfo, pdffonts and `pdfimages -list` calls pdfdrill made (T-0211, DESIGN D-13).

pdfdrill's parsers of Poppler's text stay; `pdfreader_info.answer(argv)` writes that text from one `pdfreader --info`
reading. What the parsers read from it must be what they read from Poppler: metadata, page size, page count, the
font list, the named destinations. A flag the reading does not answer (`-url`, `-custom`, an image extraction) is not
answered at all, so its site stays visibly on Poppler.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfdrill import font_image_layers as FI  # noqa: E402
from pdfdrill import pdfinfo_layers as PL  # noqa: E402
from pdfdrill import pdfreader_info as R  # noqa: E402
from pdfdrill import probes  # noqa: E402

DOC = r"""\documentclass{article}\usepackage{amsmath}\usepackage[pdftitle={A sample},pdfauthor={N. Body}]{hyperref}
\pagestyle{empty}\begin{document}
\section{One}\label{sec:one} Text with $\int_0^1 x\,dx$ and \(\sqrt{2}\). \begin{equation}a^2+b^2=c^2\label{eq:p}\end{equation}
\newpage
\section{Two} See Section~\ref{sec:one} and \eqref{eq:p}.
\end{document}
"""


def _pdf(tmp_path) -> Path:
    if shutil.which("pdflatex") is None:
        pytest.skip("no pdflatex")
    (tmp_path / "a.tex").write_text(DOC)
    for _ in range(2):
        subprocess.run(["pdflatex", "-interaction=batchmode", "a.tex"], cwd=tmp_path, capture_output=True, check=True)
    return tmp_path / "a.pdf"


def _need_pdfreader():
    if R.binary() is None:
        pytest.skip("pdfreader not built: " + R.why_unavailable())


def _poppler(cmd):
    if shutil.which(cmd[0]) is None:
        pytest.skip(f"no {cmd[0]} to compare with")
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace").stdout


def test_the_parsers_read_the_same_metadata_fonts_and_destinations(tmp_path):
    _need_pdfreader()
    pdf = str(_pdf(tmp_path))

    def info(text):
        d = probes.parse_pdfinfo(text)
        # the whole value, the paper name after it included: `size` prints "letter" from it
        return {k: d.get(k) for k in ("Title", "Author", "Pages", "Encrypted", "Tagged", "Page rot", "PDF version",
                                      "Page size")}
    assert info(R.answer(["pdfinfo", pdf])) == info(_poppler(["pdfinfo", pdf]))
    assert info(R.answer(["pdfinfo", pdf]))["Title"] == "A sample"

    def fonts(text):
        return sorted((f["name"], f.get("type"), f.get("encoding"), f.get("embedded"), f.get("subset"))
                      for f in FI._parse_pdffonts(text))
    assert fonts(R.answer(["pdffonts", pdf])) == fonts(_poppler(["pdffonts", pdf]))
    assert len(fonts(R.answer(["pdffonts", pdf]))) >= 3

    def dests(text):
        return sorted(m.groups() for m in map(PL._DEST_LINE_RE.match, text.splitlines()) if m)
    got = dests(R.answer(["pdfinfo", "-dests", pdf]))
    assert got == dests(_poppler(["pdfinfo", "-dests", pdf]))
    assert any(name == "section.1" for *_, name in got), got


@pytest.mark.parametrize("w,h,name", [(612, 792, " (letter)"), (612.84, 792.72, " (letter)"), (792, 612, " (letter)"),
                                      (595.276, 841.89, " (A4)"), (841.89, 595.276, " (A4)"), (421.4, 595.3, " (A5)"), (419.528, 595.276, ""),
                                      (504.48, 720, "")])
def test_a_page_size_carries_poppler_s_paper_name(w, h, name):
    # the expected names are pdfinfo 26.05's own: its A-series steps from A0 by /sqrt(2), so a true A5 (419.528) is 1.9 pt off
    # its A5 and gets no name
    assert R._paper(w, h) == name


def test_a_page_range_gives_each_page_its_size(tmp_path):
    _need_pdfreader()
    pdf = str(_pdf(tmp_path))
    text = R.answer(["pdfinfo", "-f", "1", "-l", "2", pdf])
    assert [l.split()[1] for l in text.splitlines() if l.startswith("Page ") and " size:" in l] == ["1", "2"]


def test_what_the_reading_does_not_hold_is_not_answered(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "info", lambda *a, **k: pytest.fail("no reading for a flag it does not answer"))
    for cmd in (["pdfinfo", "-url", "x.pdf"], ["pdfinfo", "-custom", "-isodates", "x.pdf"],
                ["pdfimages", "-png", "x.pdf", "out"], ["pdftotext", "x.pdf", "-"], ["pdffonts", "-subst", "x.pdf"]):
        assert R.answer(cmd) is None, cmd


def test_the_program_is_found_declared_then_on_path_then_built_beside_home(tmp_path, monkeypatch):
    exe = tmp_path / "pdfreader"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    monkeypatch.delenv("PDFDRILL_PDFREADER", raising=False)
    monkeypatch.setattr(R.shutil, "which", lambda name: None)
    monkeypatch.setattr(R.config, "get", lambda key, default=None: default)
    monkeypatch.setattr(R, "SIBLING", tmp_path / "none" / "pdfreader")
    monkeypatch.setattr(R, "RELEASE", tmp_path / "none" / "release" / "pdfreader")
    assert R.binary() is None and "pdfreader not found" in R.why_unavailable()
    monkeypatch.setattr(R, "SIBLING", exe)
    assert R.binary() == exe
    # the release copy, which `make` never writes, comes before the development build
    rel = tmp_path / "release" / "pdfreader"
    rel.parent.mkdir()
    rel.write_text("#!/bin/sh\n")
    rel.chmod(0o755)
    monkeypatch.setattr(R, "RELEASE", rel)
    assert R.binary() == rel
    monkeypatch.setattr(R, "RELEASE", tmp_path / "none" / "release" / "pdfreader")
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(tmp_path / "missing"))
    assert R.binary() is None          # a declared path is the only answer, even when it is wrong
    monkeypatch.setenv("PDFDRILL_PDFREADER", str(exe))
    assert R.binary() == exe


def test_a_missing_program_falls_back_to_poppler_and_says_so_once(tmp_path, monkeypatch, capsys):
    pdf = str(_pdf(tmp_path))
    monkeypatch.setattr(R, "binary", lambda: None)
    monkeypatch.setattr(R, "_SAID", set())
    assert R.answer(["pdffonts", pdf]) == _poppler(["pdffonts", pdf])
    assert R.answer(["pdfinfo", "-dests", pdf]) == _poppler(["pdfinfo", "-dests", pdf])
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1 and "pdfreader not found" in err[0] and "falling back to Poppler" in err[0], err


def test_a_fresh_clone_without_pdfreader_still_answers_and_says_why(tmp_path):
    """As a fresh clone meets it: a separate process, a HOME with no ~/pdfreader and no config, no pdfreader on
    PATH. `pdfdrill fonts` still lists the fonts, from Poppler, and stderr carries the one fallback line."""
    if shutil.which("pdffonts") is None:
        pytest.skip("no pdffonts to fall back to")
    pdf = _pdf(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                           if d and not (Path(d) / "pdfreader").exists())
    src = Path(__file__).resolve().parents[1] / "src"
    env = {"HOME": str(home), "PATH": path, "PYTHONPATH": str(src), "PYTHONDONTWRITEBYTECODE": "1",
           "PDFDRILL_NO_PREFLIGHT": "1", "PDFDRILL_SANDBOX": "1", "TMPDIR": str(tmp_path)}
    p = subprocess.run([sys.executable, "-m", "pdfdrill", "fonts", str(pdf)], capture_output=True, text=True,
                       env=env, cwd=tmp_path, timeout=300)
    assert p.returncode == 0, p.stderr[-2000:]
    assert "6 font families" in p.stdout and "CMMI10" in p.stdout, p.stdout[-2000:]
    said = [l for l in p.stderr.splitlines() if "falling back to Poppler" in l]
    assert len(said) == 1 and "pdfreader not found" in said[0], p.stderr[-2000:]
    d = subprocess.run([sys.executable, "-m", "pdfdrill", "doctor"], capture_output=True, text=True, env=env,
                       cwd=tmp_path, timeout=300)
    line = [l for l in d.stdout.splitlines() if "pdfreader --info" in l]
    assert line and "MISSING" in line[0] and "FALLING BACK to Poppler" in line[0], d.stdout[-3000:]


def test_a_flag_the_reading_does_not_hold_is_not_reported_as_no(tmp_path, monkeypatch):
    """pdfinfo's Metadata Stream, JavaScript and the like are not in `pdfreader --info` yet: the layer says None for
    them, and still the value Poppler printed when Poppler answered."""
    pdf = _pdf(tmp_path)
    text = "Title:           A sample\nPages:           2\nEncrypted:       no\n"
    monkeypatch.setattr(PL, "_declared", lambda cmd: text)
    monkeypatch.setattr(PL, "_run", lambda cmd, timeout=30: "")
    info = PL.fetch_pdfinfo_struct(pdf)
    assert info["title"] == "A sample" and info["pages"] == 2
    assert all(info[k] is None for k in ("custom_metadata", "metadata_stream", "user_properties", "suspects",
                                         "javascript")), info
    monkeypatch.setattr(PL, "_declared", lambda cmd: text + "Metadata Stream: yes\nJavaScript:      no\n")
    info = PL.fetch_pdfinfo_struct(pdf)
    assert info["metadata_stream"] is True and info["javascript"] is False
