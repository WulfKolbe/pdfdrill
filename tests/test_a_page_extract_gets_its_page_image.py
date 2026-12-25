"""A page extract gets its page image, and a missing image is not blamed on
a missing Ghostscript.

A reading of page 207 of a book, beside a one-page PDF cut out of it, says
`page: 207`. The render of that PDF is p1.png; the inspector looked for
p207.png, found nothing, drew every box on a blank page, and told the owner
"Ghostscript (gs) is not installed" with gs on PATH. All data here is invented.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import commands as C                      # noqa: E402
from pdfdrill.docinspect import page_files              # noqa: E402


def _renders(tmp_path, *nums):
    d = tmp_path / "pages"
    d.mkdir()
    for n in nums:
        (d / f"p{n}.png").write_bytes(b"")
    return str(d)


def test_the_kth_reading_page_is_the_kth_render(tmp_path):
    assert page_files([{"page": 207}], _renders(tmp_path, 1)) == {207: 1}


def test_a_reading_that_numbers_its_pages_as_rendered_is_left_alone(tmp_path):
    assert page_files([{"page": 1}, {"page": 2}], _renders(tmp_path, 1, 2)) == {}


def test_a_partial_render_shifts_nothing(tmp_path):
    assert page_files([{"page": 7}, {"page": 8}], _renders(tmp_path, 1)) == {}


def test_the_reason_names_the_numbers_not_ghostscript(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda name: "/usr/bin/" + name)
    model = tmp_path / "m.json"
    model.write_text('{"meta": {"pages": [{"page": 207}, {"page": 208}]}}', encoding="utf-8")
    why = C._no_image_reason(_renders(tmp_path, 1), model)
    assert "207..208" in why and "not installed" not in why
