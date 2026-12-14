"""The owner's private documents: dropped by FOLDER NAME before anything inside them is opened.

Which folders they are is said in one place, a file on the owner's machine that git ignores (LOCAL_LIST); this repository
names none of them, not by a hash either. Without that file no library is walked: a walk that cannot know what is private
stops and says so. An empty file says that nothing is.

An entry is of the folder's NAME, never of a file in it: a key made from the PDF's bytes can match nothing in the list,
and computing it reads the private file (coordinator, 2026-12-08: work/run-files/near/sample.py hashed every sampled PDF).

Every walk over the library, or over a tree of per-document folders named as the library's (marks, caches), goes
through `library_dirs` or `library_glob`, which never stat, list or open a private folder.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re

#: kept on one machine, outside git: one entry per line, sha256(folder name)[:12] or `~` and a pattern for whole names
LOCAL_LIST = "work/private-ids.txt"
#: names the file where it does not lie above this package (an install from a wheel)
LIST_VARIABLE = "PDFDRILL_PRIVATE_LIST"


class NoPrivateList(RuntimeError):
    """no list of private documents on this machine, so a library may not be walked"""


def name_hash(name: str) -> str:
    """the first 12 hex digits of sha256 of the folder name's own bytes (a name need not be valid UTF-8)"""
    return hashlib.sha256(os.fsencode(name)).hexdigest()[:12]


def list_file(start=__file__) -> pathlib.Path | None:
    """the machine's list: the file the variable names, else the nearest LOCAL_LIST above `start`"""
    named = os.environ.get(LIST_VARIABLE)
    if named:
        return pathlib.Path(named) if pathlib.Path(named).is_file() else None
    return next((up / LOCAL_LIST for up in pathlib.Path(start).resolve().parents if (up / LOCAL_LIST).is_file()), None)


def read_list(f: pathlib.Path) -> tuple[frozenset, tuple]:
    """(hashes, patterns); a line that is neither raises, so a damaged list never passes for an empty one"""
    ids, patterns = set(), []
    for n, line in enumerate(f.read_text(encoding="ascii").split("\n"), 1):
        line = line.strip()
        if line.startswith("~"):
            patterns.append(re.compile(line[1:]))
        elif re.fullmatch(r"(?:lib:)?[0-9a-f]{12}", line):        # `lib:` as reports and inkdrill's list write it
            ids.add(line[-12:])
        elif line:
            raise ValueError(f"{f}: line {n} is neither a 12-digit id nor a pattern")
    return frozenset(ids), tuple(patterns)


LIST_FILE = list_file()
LOCAL_HASHES, LOCAL_PATTERNS = read_list(LIST_FILE) if LIST_FILE else (frozenset(), ())


def need_list() -> None:
    if LIST_FILE is None:
        raise NoPrivateList(
            f"No list of private documents on this machine, so the library is not walked. Expected: {LOCAL_LIST} in the "
            f"pdfdrill checkout, or a file named by {LIST_VARIABLE}. If nothing here is private, create it empty.")


def doc_id(name: str) -> str:
    """the document id drillgroup shares (board_draw.doc_id): the folder name if it is short, plain and has a digit,
    else lib: and the first 12 hex digits of sha256 of the folder NAME"""
    if len(name) <= 20 and re.fullmatch(r"[A-Za-z0-9._-]+", name) and re.search(r"\d", name):
        return name
    return "lib:" + hashlib.sha256(name.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def is_private(name: str) -> bool:
    """a folder (or a set entry such as lib_<sha12>-p0003) of a private document, by its name alone"""
    need_list()
    base = re.sub(r"-p\d+(?:-[a-z]+)?$", "", name)
    hashes = {name_hash(name), name_hash(base)}      # of the name always: doc_id leaves a short name as it is
    m = re.match(r"lib[_:]([0-9a-f]{12})", name)
    if m:
        hashes.add(m[1])
    return bool(hashes & LOCAL_HASHES) or any(p.fullmatch(n) for p in LOCAL_PATTERNS for n in (name, base))


def library_names(root) -> list[str]:
    """the folder names under root that are not private, sorted; only root itself is listed"""
    need_list()
    return sorted(n for n in os.listdir(root) if not is_private(n))


def library_dirs(root) -> list[pathlib.Path]:
    """root's folders that are not private, sorted; a private one is dropped by name before it is stat'ed"""
    root = pathlib.Path(root)
    return [root / n for n in library_names(root) if (root / n).is_dir()]


def library_glob(root, pattern: str) -> list[pathlib.Path]:
    """root.glob("*/" + pattern) without the private folders, sorted"""
    return sorted(p for d in library_dirs(root) for p in d.glob(pattern))
