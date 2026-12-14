"""`inspect` shrank every page again on every run: 60 s each time on nine large slides (2026-12-14)."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

Image = pytest.importorskip("PIL.Image")
from pdfdrill import docinspect                                    # noqa: E402


def test_the_second_run_uses_the_kept_picture_and_a_new_render_does_not(tmp_path, monkeypatch):
    png = tmp_path / "p1.png"
    Image.new("RGB", (400, 200), "white").save(png)
    first = docinspect._page_jpeg(str(png), 120, 400)
    assert first[1:] == (120, 60)

    resized = []
    real = Image.Image.resize
    monkeypatch.setattr(Image.Image, "resize", lambda self, *a, **k: resized.append(1) or real(self, *a, **k))
    assert docinspect._page_jpeg(str(png), 120, 400) == first and not resized
    docinspect._page_jpeg(str(png), 60, 400)                       # another size is another picture
    assert len(resized) == 1

    Image.new("RGB", (400, 200), "black").save(png)
    st = os.stat(png)
    os.utime(png, ns=(st.st_atime_ns, st.st_mtime_ns - 10**12))    # also a render with an older date
    assert docinspect._page_jpeg(str(png), 120, 400)[0] != first[0] and len(resized) == 2
