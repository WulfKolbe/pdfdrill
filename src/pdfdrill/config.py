"""
pdfdrill user configuration — a FILE, not command-line flags.

Search order (first existing wins):
  1. $PDFDRILL_CONFIG                       (explicit path)
  2. ~/.config/pdfdrill/config.json         (the canonical location)
  3. ~/.pdfdrill.json                        (home-dir fallback)

Recognised keys (all optional):
  download_dir : where URL / arXiv downloads land — and, since a doc's `.drill`
                 sidecar sits NEXT TO the doc, where the drill folders end up too.
                 Default: ~/Downloads if it exists, else the current directory.

Pure stdlib. Defaults work with no file at all; `pdfdrill config --init` writes a
starter file and `pdfdrill config` shows the resolved locations.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

DEFAULT_PATH = Path.home() / ".config" / "pdfdrill" / "config.json"
_cache: dict | None = None


def config_path() -> "Path | None":
    """The active config file (first that exists), or None if using pure defaults."""
    env = os.environ.get("PDFDRILL_CONFIG")
    cands = ([Path(env).expanduser()] if env else []) + [
        DEFAULT_PATH, Path.home() / ".pdfdrill.json"]
    for p in cands:
        try:
            if p.is_file():
                return p
        except OSError:
            continue
    return None


def load(refresh: bool = False) -> dict:
    global _cache
    if _cache is not None and not refresh:
        return _cache
    data: dict = {}
    p = config_path()
    if p:
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
                data["_path"] = str(p)
        except (OSError, json.JSONDecodeError):
            data = {}
    _cache = data
    return data


def get(key: str, default=None):
    return load().get(key, default)


def download_dir() -> Path:
    """Where downloads + their `.drill` sidecars go. Config `download_dir`, else
    ~/Downloads when present, else the cwd (so it always resolves to a real dir)."""
    d = get("download_dir")
    if d:
        p = Path(str(d)).expanduser()
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    dl = Path.home() / "Downloads"
    return dl if dl.is_dir() else Path.cwd()


def library_root_is_declared() -> bool:
    """Is the library root CONFIGURED, or merely inferred?

    It matters because `sources.adopt_into_doc_folder` MOVES a loose PDF that
    sits in the library root, and `library_root()` falls back to
    `download_dir()`, which falls back to `Path.cwd()`. On a machine with no
    `~/Downloads` and no config — a fresh container — the user's WORKING
    DIRECTORY silently became the library root, so a PDF they passed by name was
    filed into `<stem>/` as if they had asked for it. The adoption docstring
    promises the opposite in as many words: "Anywhere else — someone's Downloads
    folder, a working directory — nothing is ever moved."

    An inferred root is not a statement that pdfdrill may reorganise it.
    """
    try:
        return bool(get("library_root") or get("download_dir"))
    except Exception:                                        # noqa: BLE001
        return False


def library_root() -> Path:
    """The git repo that holds one self-contained folder per drilled doc (the
    LIBRARY). `add`/downloads place a doc at `<library_root>/<stem>/<stem>.pdf`.
    Config `library_root`, else the `download_dir` (so the existing location just
    BECOMES the root)."""
    d = get("library_root")
    if d:
        p = Path(str(d)).expanduser()
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    return download_dir()


def scratch_dir() -> Path:
    """Scratch parent for transient work (latex→dvisvgm compiles, .tgz
    extraction, ghostscript children).

    The caller's `TMPDIR` when it is set: the owner's sessions point it into
    their project's `work/run-files`, and pdfdrill must not overrule that.
    Otherwise a visible `work/run-files/pdfdrill-tmp` in pdfdrill's own tree.
    It used to be a hidden `.pdfdrill-tmp/` under the download dir, which broke
    the house rule (owner, 2026-10-30): no hidden folders, nothing outside the
    project folder. That old folder is left where it is, for the owner."""
    env = os.environ.get("TMPDIR", "").strip()
    cands = [Path(env).expanduser()] if env else []
    cands.append(Path(__file__).resolve().parents[2] / "work" / "run-files"
                 / "pdfdrill-tmp")
    for d in cands:
        try:
            d.mkdir(parents=True, exist_ok=True)
            return d
        except OSError:
            continue
    import tempfile
    return Path(tempfile.gettempdir())


def set_key(key: str, value: str) -> Path:
    """Persist a single key into the active config file (creating the canonical
    ~/.config/pdfdrill/config.json when none exists), then refresh the cache.
    Returns the file path written."""
    env = os.environ.get("PDFDRILL_CONFIG")
    p = Path(env).expanduser() if env else (config_path() or DEFAULT_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {}
    if p.is_file():
        try:
            loaded = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            data = {}
    data.pop("_path", None)
    data[key] = str(Path(value).expanduser())
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    load(refresh=True)
    return p


def write_default(path: "Path | None" = None) -> Path:
    """Write a starter config (does not overwrite an existing one). Returns the path."""
    p = Path(path).expanduser() if path else DEFAULT_PATH
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        p.write_text(json.dumps(
            {"download_dir": str(Path.home() / "Downloads")}, indent=2) + "\n",
            encoding="utf-8")
    return p
