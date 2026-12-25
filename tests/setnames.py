"""Which set documents (board, held-out, closed: ~/drillgroup/scripts/set_pages.py) a tracked file names.

Used by test_no_file_newly_names_a_set_document. A set page is measured only, and a document named in code, a test
or a comment has shaped the reader; the held-out columns are reported clean of such documents. The baseline holds
the names as they stood on 2026-12-25 (168 documents) as salted hashes of (lib id, path), so this public repository
does not list the sets; a new pair fails the test."""
import csv
import hashlib
import os
import re
import subprocess

SCRIPTS = os.path.expanduser("~/drillgroup/scripts")
SALT = "pdfdrill-setnames/1:"


def _set_documents(set_pages):
    docs = set()
    for name in set_pages.SET_FILES:
        with open(os.path.join(set_pages.RESULTS, name), newline="") as f:
            for row in csv.DictReader((l for l in f if not l.startswith("#")), delimiter="\t"):
                if row.get("doc"):
                    docs.add(row["doc"])
    return docs | set(set_pages.T0208_CLOSED)


def _keys(set_pages, docs):
    """{key text: lib id} for every key, and {8 hex: lib id} for the short page ids (`0d07a4c8-12`)."""
    key_of, short_of = {}, {}
    for d in docs:
        ks = set_pages.keys(d)
        lid = sorted(k for k in ks if k.startswith("lib:"))[0]
        for k in ks:
            if k.startswith("lib:"):
                h = k[4:]
                for t in ("lib:" + h, "lib_" + h, h):
                    key_of[t] = lid
                short_of[h[:8]] = lid
            elif len(k) >= 8:
                key_of[k] = lid
    return key_of, short_of


_TOKEN = re.compile(r"[0-9A-Za-z][0-9A-Za-z._:+\-]*")
_RUN = re.compile(r"[0-9A-Za-z]+")
_SHORT = re.compile(r"^([0-9a-f]{8})-p?\d+$")


def _names(t, key_of, short_of, maxlen):
    """lib ids named in text t: every span of a token that starts and ends at a letter/digit run's edge, looked up."""
    found = set()
    for tok in _TOKEN.findall(t):
        if len(tok) < 8:
            continue
        runs = [(m.start(), m.end()) for m in _RUN.finditer(tok)]
        for i, (a, _) in enumerate(runs):
            for _, b in runs[i:]:
                if b - a > maxlen:
                    break
                if b - a >= 8:
                    lid = key_of.get(tok[a:b])
                    if lid:
                        found.add(lid)
                    m = _SHORT.match(tok[a:b])
                    if m and m.group(1) in short_of:
                        found.add(short_of[m.group(1)])
    return found


def pairs(root, set_pages, skip=()):
    """{(lib id, path)} for every tracked text file under root that names a set document."""
    key_of, short_of = _keys(set_pages, _set_documents(set_pages))
    maxlen = max(map(len, key_of)) + 8
    files = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True).stdout.split(b"\0")
    out = set()
    for f in files:
        f = f.decode()
        if not f or f in skip:
            continue
        p = os.path.join(root, f)
        try:
            if os.path.getsize(p) > 20_000_000:
                continue
            t = open(p, "rb").read().decode("utf-8", "replace")
        except OSError:
            continue
        out |= {(lid, f) for lid in _names(t, key_of, short_of, maxlen)}
    return out


def digest(lid, path):
    return hashlib.sha256((SALT + lid + "\0" + path).encode()).hexdigest()[:20]
