r"""The built wheel holds every module under `src/` that an installed command can import, and the files they read.

`pdfreader`, `mathgold`, `mathlayer` and `passes` were in no wheel. Nobody saw it on a machine with the checkout: the
editable install puts the whole of `src/` on the path. Elsewhere every born-digital page failed with a
ModuleNotFoundError. The wheel is built here and its modules are imported from it, with the checkout off the path.
"""
import ast
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
#: run from a checkout only (`exclude` in pyproject.toml)
NOT_SHIPPED = ("pdfreader/out/",)
#: files read beside their module by a name held in a variable, which the source scan in
#: test_an_install_outside_the_owners_tree.py does not see
READ_BY_NAME = ("pdfreader/data/texmap.json", "pdfreader/data/texmap.json.sha256", "pdfreader/lstlangs.json",
                "streamreader/ported/texroles.lua")


def _modules() -> list:
    out = []
    for p in sorted(SRC.rglob("*.py")):
        rel = p.relative_to(SRC).as_posix()
        if "__pycache__" not in rel and not rel.startswith(NOT_SHIPPED):
            out.append(rel)
    return out


def _tops() -> set:
    return {m.split("/")[0].removesuffix(".py") for m in _modules()}


@pytest.fixture(scope="module")
def wheel(tmp_path_factory):
    pytest.importorskip("setuptools", minversion="77")
    tree = tmp_path_factory.mktemp("tree")          # a build writes into its tree
    for name in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(ROOT / name, tree / name)
    shutil.copytree(SRC, tree / "src", ignore=shutil.ignore_patterns("__pycache__", "*.egg-info"))
    out = tmp_path_factory.mktemp("wheel")
    r = subprocess.run([sys.executable, "-c", "import sys; from setuptools.build_meta import build_wheel;"
                        "build_wheel(sys.argv[1])", str(out)], cwd=tree, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    (whl,) = out.glob("*.whl")
    with zipfile.ZipFile(whl) as z:
        z.extractall(out / "site")
    return out / "site"


def test_every_module_under_src_is_in_the_wheel(wheel):
    missing = [m for m in _modules() if not (wheel / m).is_file()]
    assert not missing, "not in the wheel: " + ", ".join(missing[:10]) + f" ({len(missing)})"


def test_nothing_shipped_imports_a_module_that_is_not(wheel):
    """`import x` for a directory of `src/` that the wheel lacks, in any function of any shipped module."""
    ours = {p.name.removesuffix(".py") for p in SRC.iterdir() if p.is_dir() or p.suffix == ".py"}
    wanted = {}
    for p in wheel.rglob("*.py"):
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            names = ([a.name for a in n.names] if isinstance(n, ast.Import) else
                     [n.module] if isinstance(n, ast.ImportFrom) and n.module and not n.level else [])
            for top in {x.split(".")[0] for x in names} & ours:
                wanted.setdefault(top, p.relative_to(wheel).as_posix())
    assert "pdfreader" in wanted
    absent = {t: f for t, f in wanted.items() if not (wheel / t).is_dir() and not (wheel / f"{t}.py").is_file()}
    assert not absent, f"imported but not in the wheel: {absent}"


def test_the_files_read_by_name_are_in_the_wheel(wheel):
    assert [f for f in READ_BY_NAME if not (wheel / f).is_file()] == []
    assert (wheel / "pdfreader/data/texmap.json").read_bytes() == (SRC / "pdfreader/data/texmap.json").read_bytes()


def test_the_measuring_scripts_are_not(wheel):
    assert not (wheel / "pdfreader" / "out").exists()


def test_the_packages_load_from_the_wheel_with_the_checkout_off_the_path(wheel):
    code = ("import sys, os, json, importlib\n"
            "site, tops = sys.argv[1], sys.argv[2].split(',')\n"
            "sys.path[:] = [site] + [p for p in sys.path if not os.path.isdir(os.path.join(p, 'pdfdrill'))]\n"
            "sys.meta_path[:] = [f for f in sys.meta_path if 'ditable' not in type(f).__name__ + str(f)]\n"
            "print(json.dumps({t: importlib.import_module(t).__file__ for t in tops + ['pdfreader.docmodel_six']}))\n")
    r = subprocess.run([sys.executable, "-c", code, str(wheel), ",".join(sorted(_tops()))], cwd=wheel.parent,
                       env={k: v for k, v in os.environ.items() if k != "PYTHONPATH"}, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]
    files = json.loads(r.stdout.strip().splitlines()[-1])
    assert len(files) == len(_tops()) + 1
    assert {t: f for t, f in files.items() if f and not f.startswith(str(wheel))} == {}


def test_doctor_names_a_pdfminer_that_reads_no_formulas(monkeypatch):
    """pip installs the stock pdfminer beside the wheel: the page was read without one formula and doctor said OK."""
    from pdfdrill import commands
    from pdfreader import build_identity
    monkeypatch.setattr(build_identity, "missing", lambda *names: list(names))
    assert "FORMULAS ARE NOT READ" in commands.cmd_doctor()
    monkeypatch.setattr(build_identity, "missing", lambda *names: [])
    assert "FORMULAS ARE NOT READ" not in commands.cmd_doctor()
