"""
Config FILE (not CLI flags): `download_dir` controls where URL/arXiv downloads —
and each doc's `.drill` sidecar — land (default ~/Downloads). A stable location
means a doc drilled once is REUSED, never re-drilled.
"""
import sys
import json
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import config as cfg
from pdfdrill import sources as S


def test_download_dir_from_config_file(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cfgfile = d / "config.json"
        cfgfile.write_text(json.dumps({"download_dir": str(d / "dl")}))
        monkeypatch.setenv("PDFDRILL_CONFIG", str(cfgfile))
        cfg.load(refresh=True)
        assert cfg.download_dir() == (d / "dl")
        assert cfg.config_path() == cfgfile
    cfg.load(refresh=True)   # reset cache for other tests


def test_resolve_input_defaults_to_config_download_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        dl = d / "downloads"; dl.mkdir()
        cfgfile = d / "config.json"
        cfgfile.write_text(json.dumps({"download_dir": str(dl)}))
        monkeypatch.setenv("PDFDRILL_CONFIG", str(cfgfile))
        cfg.load(refresh=True)

        calls = {"n": 0}
        def fake_download(url, dest):
            calls["n"] += 1
            Path(dest).write_bytes(b"%PDF-1.4 fake")
            return Path(dest)
        monkeypatch.setattr(S, "download", fake_download)

        # no dest_dir → must use the configured download dir, in a per-doc folder
        info = S.resolve_input("2305.04710")
        assert info["arxiv_id"] == "2305.04710"
        assert Path(info["path"]).parent == dl / "arxiv.2305.04710"   # self-contained folder
        assert Path(info["path"]).parent.parent == dl           # under the config dir
        assert calls["n"] == 1

        # DRILL-ONCE: a second resolve reuses the cached file, no re-download
        info2 = S.resolve_input("2305.04710")
        assert info2["path"] == info["path"] and calls["n"] == 1
    cfg.load(refresh=True)


def test_default_is_downloads_or_cwd(monkeypatch):
    monkeypatch.delenv("PDFDRILL_CONFIG", raising=False)
    cfg.load(refresh=True)
    dd = cfg.download_dir()
    # ~/Downloads when present, else cwd — always a real directory either way
    assert dd == (Path.home() / "Downloads") or dd == Path.cwd()


def test_scratch_dir_is_the_callers_tmpdir(tmp_path, monkeypatch):
    monkeypatch.setenv("TMPDIR", str(tmp_path / "mine"))
    sd = cfg.scratch_dir()
    assert sd == tmp_path / "mine" and sd.is_dir()


def test_scratch_dir_without_tmpdir_is_visible_and_in_pdfdrills_tree(monkeypatch):
    monkeypatch.delenv("TMPDIR", raising=False)
    sd = cfg.scratch_dir()
    root = Path(cfg.__file__).resolve().parents[2]
    assert sd == root / "work" / "run-files" / "pdfdrill-tmp" and sd.is_dir()
    assert not any(part.startswith(".") for part in sd.relative_to(root).parts)


def test_library_root_defaults_to_download_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cfgfile = d / "config.json"
        cfgfile.write_text(json.dumps({"download_dir": str(d / "dl")}))
        monkeypatch.setenv("PDFDRILL_CONFIG", str(cfgfile))
        cfg.load(refresh=True)
        assert cfg.library_root() == (d / "dl")     # falls back to download_dir
    cfg.load(refresh=True)


def test_set_key_honors_env_config_and_persists(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        cfgfile = d / "config.json"                  # does NOT exist yet
        monkeypatch.setenv("PDFDRILL_CONFIG", str(cfgfile))
        cfg.load(refresh=True)
        written = cfg.set_key("library_root", str(d / "lib"))
        assert written == cfgfile                    # wrote to the env path, not ~/.config
        assert cfg.library_root() == (d / "lib")     # cache refreshed, value live
        assert json.loads(cfgfile.read_text())["library_root"] == str(d / "lib")
    cfg.load(refresh=True)


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-q"]))


def test_config_applies_every_setter_flag_not_just_the_first(tmp_path, monkeypatch):
    """Audit Finding A: `config --download-dir X --library-root Y` set only
    library_root, exited 0 and said nothing about the flag it dropped. The
    handler was a chain of `if … return`, so it acted on exactly one. Silently
    doing LESS than asked is worse than refusing."""
    import json as _json
    from pdfdrill import cli
    cfg = tmp_path / "c.json"
    monkeypatch.setenv("PDFDRILL_CONFIG", str(cfg))

    out = cli._do_config(["--download-dir", str(tmp_path / "dl"),
                          "--library-root", str(tmp_path / "lib")])
    got = _json.loads(cfg.read_text())
    assert got.get("download_dir") == str(tmp_path / "dl")
    assert got.get("library_root") == str(tmp_path / "lib")
    # BOTH are reported — a silent set is how the bug hid
    assert "download_dir" in out and "library_root" in out

    # order must not matter
    cfg.unlink()
    cli._do_config(["--library-root", str(tmp_path / "l2"),
                    "--download-dir", str(tmp_path / "d2")])
    got2 = _json.loads(cfg.read_text())
    assert got2.get("download_dir") == str(tmp_path / "d2")
    assert got2.get("library_root") == str(tmp_path / "l2")

    # and a single flag still behaves exactly as before
    cfg.unlink()
    cli._do_config(["--download-dir", str(tmp_path / "solo")])
    assert _json.loads(cfg.read_text()) == {"download_dir": str(tmp_path / "solo")}
