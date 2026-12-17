r"""A macro that names itself is not inlined, and a model too large to hold is
not read.

A 1996 alg-geom paper defines plain TeX's `\Bbb` as
`\ifmmode\let\next\Bbb@\else\def\next{\errmessage{Use \string\Bbb ...}}\fi\next`.
The body names `\Bbb` and `\next`, and `\next`'s body names `\Bbb` again, so
each round of the bounded fixpoint multiplied the text about five times: one
`\frak g` became 60 MB, the model 9.3 GB, and every command that loaded it
took 10-16 GB.
"""
import json
from pathlib import Path

from pdfdrill import latex_source as L
from pdfdrill import model_io, planner

_PREAMBLE = r"""
\def\Bbb{\ifmmode\let\next\Bbb@\else
 \def\next{\errmessage{Use \string\Bbb\space only in math mode}}\fi\next}
\newcommand{\R}{\mathbb{R}}
\newcommand{\norm}[1]{\lVert #1 \rVert}
"""


def _macros():
    return L.extract_macros(_PREAMBLE)


def test_the_recursive_macros_are_found():
    rec = L._recursive_macros(_macros())
    assert "Bbb" in rec
    assert "R" not in rec and "norm" not in rec


def test_a_recursive_macro_stays_as_written():
    out = L.expand_macros(r"x \in \Bbb Z", _macros())
    assert out == r"x \in \Bbb Z"


def test_an_ordinary_macro_still_expands():
    out = L.expand_macros(r"\norm{v} \in \R", _macros())
    assert r"\lVert v \rVert" in out and r"\mathbb{R}" in out


def test_a_runaway_table_is_stopped_by_the_growth_cap():
    # Two macros that each double the other, with no cycle through themselves
    # alone would still be found recursive; a long acyclic chain is what the
    # cap is for.
    macros = {f"a{i}": {"nargs": 0, "default": None,
                        "body": " ".join([f"\\a{i + 1}"] * 4)} for i in range(12)}
    macros["a12"] = {"nargs": 0, "default": None, "body": "x"}
    out = L.expand_macros(r"\a0", macros)
    assert len(out) <= 64 * len(r"\a0") + 4096


def _big_model(tmp_path, monkeypatch):
    model = tmp_path / "model.docmodel.json"
    model.write_text(json.dumps({"meta": {}, "objects": [{"type": "Reference"}]}))
    monkeypatch.setattr(model_io, "MODEL_SIZE_LIMIT", 10)
    return model


def test_a_model_above_the_limit_is_not_read(tmp_path, monkeypatch):
    model = _big_model(tmp_path, monkeypatch)
    for load in (model_io.load_model, model_io.load_docgraph):
        try:
            load(model)
        except model_io.ModelTooLarge as e:
            assert "not read" in str(e)
        else:
            raise AssertionError(f"{load.__name__} read a model above the limit")


def test_the_planner_does_not_parse_it_either(tmp_path, monkeypatch):
    model = _big_model(tmp_path, monkeypatch)
    assert planner._model_objects(model) is None
    monkeypatch.setattr(model_io, "MODEL_SIZE_LIMIT", 10 ** 9)
    assert planner._model_objects(model) == [{"type": "Reference"}]


def test_a_model_above_the_limit_is_not_written(tmp_path, monkeypatch):
    from docmodel.core import Document
    monkeypatch.setattr(model_io, "MODEL_SIZE_LIMIT", 10)
    target = tmp_path / "model.docmodel.json"
    try:
        model_io.save_model(target, Document())
    except model_io.ModelTooLarge:
        pass
    else:
        raise AssertionError("a model above the limit was written")
    assert not target.exists()


def test_a_rebuild_neither_parses_nor_copies_the_old_one(tmp_path, monkeypatch):
    # `model --force` read the old model whole twice -- once for its build
    # stamp, once to name its rollback copy -- and copied it aside: a 2 GB
    # model took the rebuild to 4.25 GB before it began.
    from pdfdrill import buildstamp, commands
    model = _big_model(tmp_path, monkeypatch)
    assert buildstamp.read_stamp(model) is None
    assert commands._keep_model_rollback(model) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["model.docmodel.json"]
