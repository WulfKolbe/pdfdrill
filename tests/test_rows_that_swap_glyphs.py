"""Glyphs that change rows in both directions all arrive."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pdfreader import docmodel_six as dm  # noqa: E402


def test_two_rows_that_swap_glyphs_lose_none():
    r"""1412.8390 p7's `n_j^2` was read as `n`: each script was put into the other's row and then taken out of both."""
    class G:
        pass
    a, b, c, d = G(), G(), G(), G()
    rows = [[a, b], [c, d]]
    dm._move_glyphs(rows, [(b, 0, 1), (c, 1, 0)])
    assert rows == [[a, c], [d, b]]
