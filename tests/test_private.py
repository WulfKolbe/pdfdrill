"""pdfdrill.private: the owner's private documents are dropped by folder name before anything inside them is
opened (drillgroup fe33ddee; inkdrill's private.py and tests/test_private.py are the model)."""
import ast
import builtins
import hashlib
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pdfdrill import private  # noqa: E402

#: a private document whose folder name is known only by its id: the tests name a stand-in folder and give it that role
INVOICE = "Rechnung 2026-07 Kunde (privat) – Scan"


class PrivateIds(unittest.TestCase):
    def test_the_repository_holds_no_list(self):
        src = (ROOT / "src/pdfdrill/private.py").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"\b[0-9a-f]{12}\b", src), [])
        self.assertFalse(hasattr(private, "PRIVATE_DOCS"))
        listed = subprocess.run(["git", "ls-files", private.LOCAL_LIST], cwd=ROOT, capture_output=True, text=True).stdout
        self.assertEqual(listed, "")

    def test_without_the_list_no_library_is_walked(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as lib, mock.patch.object(private, "LIST_FILE", None):
            for walk in (private.library_names, private.library_dirs, lambda r: private.library_glob(r, "*.pdf"),
                         lambda r: private.is_private("2004.05631v1")):
                with self.assertRaises(private.NoPrivateList) as said:
                    walk(lib)
                self.assertIn(private.LOCAL_LIST, str(said.exception))

    def test_the_variable_names_the_file(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as top:
            f = pathlib.Path(top, "mine.txt")
            with mock.patch.dict(os.environ, {private.LIST_VARIABLE: str(f)}):
                self.assertIsNone(private.list_file())       # named and not there: no list, not the next one
                f.write_text("")
                self.assertEqual(private.list_file(), f)
                self.assertEqual(private.read_list(f), (frozenset(), ()))

    def test_doc_id_is_of_the_name(self):
        self.assertEqual(private.doc_id("2004.05631v1"), "2004.05631v1")
        self.assertEqual(private.doc_id("arxiv.2002.06055"), "arxiv.2002.06055")
        long = "Infineon-motorcontrol_handbook-v01"
        self.assertEqual(private.doc_id(long), "lib:" + hashlib.sha256(long.encode()).hexdigest()[:12])


class TheLocalList(unittest.TestCase):
    """ids kept on one machine, outside git, compared with the hash of the name"""

    def listed(self, *names):
        return mock.patch.object(private, "LOCAL_HASHES", frozenset(private.name_hash(n) for n in names))

    def test_a_short_name_is_found_by_its_hash(self):
        # doc_id leaves "Stand-in-7" as it is, so a comparison of ids alone would let it through
        self.assertEqual(private.doc_id("Stand-in-7"), "Stand-in-7")
        with self.listed("Stand-in-7"):
            for n in ("Stand-in-7", "Stand-in-7-p0012", "lib_%s-p0003" % private.name_hash("Stand-in-7")):
                self.assertTrue(private.is_private(n), n)
            self.assertFalse(private.is_private("Stand-in-8"))
        self.assertFalse(private.is_private("Stand-in-7"))

    def test_a_name_that_is_not_utf8(self):
        raw = b"Stand-in \xfc 7"
        name = os.fsdecode(raw)
        self.assertEqual(private.name_hash(name), hashlib.sha256(raw).hexdigest()[:12])
        with self.listed(name):
            self.assertTrue(private.is_private(name))

    def test_the_list_is_read_from_a_folder_above(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as top:
            here = pathlib.Path(top, "a", "src", "x.py")
            f = pathlib.Path(top, "a", private.LOCAL_LIST)
            f.parent.mkdir(parents=True)
            f.write_text("0123456789ab\nba9876543210\n~note-\\d+\n")
            with mock.patch.dict(os.environ):
                os.environ.pop(private.LIST_VARIABLE, None)
                self.assertEqual(private.list_file(here).resolve(), f.resolve())
            ids, patterns = private.read_list(f)
            self.assertEqual(ids, {"0123456789ab", "ba9876543210"})
            f.write_text("lib:0123456789ab\n")                # as a report writes it: the same entry
            self.assertEqual(private.read_list(f)[0], {"0123456789ab"})
            f.write_text("0123456789ab\nnot an id\n")
            with self.assertRaises(ValueError):
                private.read_list(f)
        with mock.patch.object(private, "LOCAL_PATTERNS", patterns):
            self.assertTrue(private.is_private("note-12") and private.is_private("note-12-p0004"))
            self.assertFalse(private.is_private("note-12b") or private.is_private("my-note-12"))


class NeverOpened(unittest.TestCase):
    """a library with a private folder in it: the walk lists the library and never lists, stats or opens the
    private folder or anything under it"""

    def test_the_private_folder_is_never_opened(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as lib:
            for n in (INVOICE, "arxiv.2002.06055", "2004.05631v1"):
                os.makedirs(os.path.join(lib, n))
                with open(os.path.join(lib, n, n + ".lines.json"), "w") as fh:
                    fh.write("{}")
            bad = os.path.join(lib, INVOICE)
            touched = []

            def guard(real):
                def f(p, *a, **k):
                    if os.fspath(p).startswith(bad):
                        touched.append((real.__name__, os.fspath(p)))
                    return real(p, *a, **k)
                return f
            with mock.patch.object(private, "LOCAL_HASHES", frozenset({private.name_hash(INVOICE)})), \
                    mock.patch.object(builtins, "open", guard(builtins.open)), \
                    mock.patch.object(os, "stat", guard(os.stat)), \
                    mock.patch.object(os, "scandir", guard(os.scandir)), \
                    mock.patch.object(os, "listdir", guard(os.listdir)):
                names = private.library_names(lib)
                dirs = private.library_dirs(lib)
                files = private.library_glob(lib, "*.lines.json")
            self.assertEqual(names, ["2004.05631v1", "arxiv.2002.06055"])
            self.assertEqual([d.name for d in dirs], names)
            self.assertEqual([f.parent.name for f in files], names)
            self.assertEqual(touched, [])
            # the other side: without the stand-in on the list, the same walk does reach it
            self.assertIn(INVOICE, [d.name for d in private.library_dirs(lib)])


class EveryLibraryWalkIsFiltered(unittest.TestCase):
    """a module, tool or test that names the library and walks a root does it through `private`"""

    WALK = re.compile(r"\.iterdir\(\)|os\.listdir\(|\.glob\(\s*[\"']\*/|os\.walk\(|os\.scandir\(|\.rglob\(")
    LIBRARY = re.compile(r"pdfdrill-library|library_root\(|LIB_DEFAULT|--library|PDFDRILL_LIBRARY")
    #: walks inside ONE document's folder, the run's own output, a work tree, a dataset or a temporary directory:
    #: never over the library (each read by hand, 2026-12-08)
    INSIDE = {"src/pdfdrill/sources.py", "src/pdfreader/inspectserver.py", "src/pdfreader/out/corpusrun.py",
              "src/streamreader/twinbench.py", "tests/test_a_move_the_user_did_not_ask_for.py",
              "tests/test_an_install_outside_the_owners_tree.py", "tests/test_report_tex.py",
              "tools/annot337.py", "tools/annot337b.py", "tools/annot337c.py", "tools/cellroute407.py",
              "tools/datikz_report369.py", "tools/goldcd.py"}

    def test_walkers_import_private(self):
        missing = []
        files = (list((ROOT / "src").rglob("*.py")) + list((ROOT / "tools").rglob("*.py"))
                 + list((ROOT / "tests").glob("*.py")))
        for p in sorted(files):
            rel = p.relative_to(ROOT).as_posix()
            if rel in self.INSIDE or rel in ("tests/test_private.py", "src/pdfdrill/private.py"):
                continue
            src = p.read_text(errors="replace")
            if self.LIBRARY.search(src) and self.WALK.search(src):
                tree = ast.parse(src)
                imported = any(
                    (isinstance(n, ast.ImportFrom) and any(a.name == "private" for a in n.names)
                     and (n.module in ("pdfdrill", None) or n.level == 1))
                    for n in ast.walk(tree))
                if not imported:
                    missing.append(rel)
        self.assertEqual(missing, [])

    def test_the_guard_can_fail(self):
        src = 'L = "~/pdfdrill-library"\nfor d in L.iterdir(): pass\n'
        self.assertTrue(self.LIBRARY.search(src) and self.WALK.search(src))


if __name__ == "__main__":
    unittest.main()
