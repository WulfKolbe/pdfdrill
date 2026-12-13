"""The owner's private documents: dropped by FOLDER NAME before anything inside them is opened.

drillgroup keeps one list (scripts/board_run.py PRIVATE_DOCS) of document ids made the way board_draw.doc_id makes
them: a short arXiv-like folder name stands for itself, any other is "lib:" + sha256(folder name)[:12]. The id is of
the NAME, never of the file: a key made from a hash of the PDF's bytes can match nothing in the list, and computing it
reads the private file (coordinator, 2026-12-08: work/run-files/near/sample.py hashed every sampled PDF and printed
lib: ids no drillgroup list could match).

Every walk over the library, or over a tree of per-document folders named as the library's (marks, caches), goes
through `library_dirs` or `library_glob`, which never stat, list or open a private folder.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re

#: drillgroup's list, as scripts/board_run.py and scripts/board_scan.py hold it
PRIVATE_DOCS = frozenset({"lib:9027b2a8b957", "scan-20260723-1130", "scan_20260530_213608"})


#: a list kept on one machine, outside git: one entry per line, sha256(folder name)[:12] or `~` and a pattern for whole names
LOCAL_LIST = "work/private-ids.txt"


def name_hash(name: str) -> str:
    """the first 12 hex digits of sha256 of the folder name's own bytes (a name need not be valid UTF-8)"""
    return hashlib.sha256(os.fsencode(name)).hexdigest()[:12]


def local_list(start=__file__) -> tuple[frozenset, tuple]:
    """(ids, patterns) of the machine's own list, from the nearest folder above `start` that has one; no list is no
    entries, a line that is neither raises, so a damaged list never passes for an empty one"""
    for up in pathlib.Path(start).resolve().parents:
        f = up / LOCAL_LIST
        if f.is_file():
            ids, patterns = set(), []
            for n, line in enumerate(f.read_text(encoding="ascii").split("\n"), 1):
                line = line.strip()
                if line.startswith("~"):
                    patterns.append(re.compile(line[1:]))
                elif re.fullmatch(r"[0-9a-f]{12}", line):
                    ids.add(line)
                elif line:
                    raise ValueError(f"{f}: line {n} is neither a 12-digit id nor a pattern")
            return frozenset(ids), tuple(patterns)
    return frozenset(), ()


LOCAL_HASHES, LOCAL_PATTERNS = local_list()


def doc_id(name: str) -> str:
    """the document id drillgroup shares (board_draw.doc_id): the folder name if it is short, plain and has a digit,
    else lib: and the first 12 hex digits of sha256 of the folder NAME"""
    if len(name) <= 20 and re.fullmatch(r"[A-Za-z0-9._-]+", name) and re.search(r"\d", name):
        return name
    return "lib:" + hashlib.sha256(name.encode("utf-8", "surrogateescape")).hexdigest()[:12]


def is_private(name: str) -> bool:
    """a folder (or a set entry such as lib_<sha12>-p0003) of a private document, by its name alone"""
    base = re.sub(r"-p\d+(?:-[a-z]+)?$", "", name)
    ids = {name, base, doc_id(name), doc_id(base)}
    hashes = {name_hash(name), name_hash(base)}  # of the name always: doc_id leaves a short name as it is
    m = re.match(r"lib[_:]([0-9a-f]{12})", name)
    if m:
        ids.add("lib:" + m[1])
        hashes.add(m[1])
    if hashes & LOCAL_HASHES or any(p.fullmatch(n) for p in LOCAL_PATTERNS for n in (name, base)):
        return True
    return bool(ids & PRIVATE_DOCS) or any(p in name for p in PRIVATE_DOCS if not p.startswith("lib:"))


def library_names(root) -> list[str]:
    """the folder names under root that are not private, sorted; only root itself is listed"""
    return sorted(n for n in os.listdir(root) if not is_private(n))


def library_dirs(root) -> list[pathlib.Path]:
    """root's folders that are not private, sorted; a private one is dropped by name before it is stat'ed"""
    root = pathlib.Path(root)
    return [root / n for n in library_names(root) if (root / n).is_dir()]


def library_glob(root, pattern: str) -> list[pathlib.Path]:
    """root.glob("*/" + pattern) without the private folders, sorted"""
    return sorted(p for d in library_dirs(root) for p in d.glob(pattern))
