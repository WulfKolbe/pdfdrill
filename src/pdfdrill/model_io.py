"""
model_io — one chokepoint for loading/saving the docmodel, with a packed cache.

The `model.docmodel.json` is large (tens of MB; ~75% is per-character anchor +
`{"codepoint":…}` dicts that most commands never read). `docpack` stores the
same model losslessly in ~30% of the bytes (≈9% gz). This module is the single
place the toolchain reads/writes the model, so the packed sidecar
`model.docpack.json` is always available:

  * `save_model(path, doc)`   — writes the canonical `.docmodel.json` (so any
    direct reader / older code still works) AND the packed `.docpack.json`.
  * `load_model(path)`        — returns a full `Document` (prefers the packed
    sidecar when fresh; identical result either way — `unpack(pack(m)) == m`).

The packed sidecar is also what the lazy `DocGraph` read-path consumes (the
real per-call speed win for the LLM-facing read-only commands — a full
`Document.from_dict` stays ~1.9s regardless of file size because it expands the
char dicts, while `DocGraph` over the packed model loads in ~0.2s and never
expands them). `packed_path(path)` exposes the sidecar location for that path.

Lossless and back-compatible: an existing `.docmodel.json` with no sidecar
loads exactly as before; the sidecar is (re)written on the next save.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import docpack, jsonio


#: THE LARGEST MODEL ANY COMMAND READS OR WRITES, in bytes of JSON. Models are
#: tens of MB (the library's next-largest was 149 MB). A 20-page paper's model
#: once reached 9.3 GB through a recursive author macro, and `status`,
#: `abstract` and `artifacts` each grew to 10-16 GB loading it (the owner's
#: nightly audit, 2026-12-17) on a loop whose budget is 8 GB. Above this a
#: model is refused, by name, never parsed. Same bound as `corpusstatus`'s.
MODEL_SIZE_LIMIT = 500_000_000


class ModelTooLarge(ValueError):
    """A model file above `MODEL_SIZE_LIMIT`: not read, not written. A
    ValueError, so every reader that already answers "no model" to a file
    that does not parse answers the same to one too large to parse."""


def _check_size(path: Path) -> None:
    try:
        n = path.stat().st_size
    except OSError:
        return
    if n > MODEL_SIZE_LIMIT:
        raise ModelTooLarge(
            f"{path.name} is {n / 1e9:.1f} GB, above the {MODEL_SIZE_LIMIT / 1e6:.0f} MB "
            f"a model may be; it is not read. Rebuild it with `pdfdrill model`.")


def packed_path(model_path) -> Path:
    """The `.docpack.json` sidecar next to a `model.docmodel.json`."""
    p = Path(model_path)
    return p.with_name(p.name.replace(".docmodel.json", ".docpack.json"))


def _fresh(packed: Path, plain: Path) -> bool:
    """True if the packed sidecar exists and is at least as new as the plain
    model (so an out-of-band write to `.docmodel.json` is never read stale)."""
    if not packed.exists():
        return False
    if not plain.exists():
        return True
    return packed.stat().st_mtime >= plain.stat().st_mtime - 1e-6


def load_model(model_path):
    """Load the model as a `Document` (packed sidecar preferred when fresh)."""
    from docmodel.core import Document
    plain = Path(model_path)
    packed = packed_path(plain)
    if _fresh(packed, plain):
        _check_size(packed)
        try:
            data = docpack.unpack(json.loads(packed.read_text(encoding="utf-8")))
            return Document.from_dict(data)
        except Exception:
            pass                                   # corrupt sidecar -> fall back
    _check_size(plain)
    return Document.from_dict(json.loads(plain.read_text(encoding="utf-8")))


def _atomic_write(path: Path, text: str) -> None:
    """Write `text` to `path` atomically: to a temp file in the same directory,
    then os.replace (atomic on POSIX). A process killed mid-write (e.g. a huge
    model hitting a timeout) then leaves EITHER the old file or nothing — never a
    truncated JSON that poisons every later read. The temp is cleaned on failure."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)                      # atomic rename
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def save_model(model_path, doc, *, packed: bool = True,
               writer: "str | None" = None) -> None:
    """Write the canonical model + (by default) the packed sidecar in sync.
    Both writes are ATOMIC so a killed process never leaves a truncated JSON."""
    plain = Path(model_path)
    plain.parent.mkdir(parents=True, exist_ok=True)
    data = doc.to_dict()
    # 575 — who last wrote this FILE. Applied to the serialised dict, not to
    # `doc`, so saving never mutates the caller's document. `meta["build"]`
    # (set once by docmodel.main.run) is left exactly as it was.
    # `to_dict()` hands back the SAME meta dict the Document holds, so it is
    # copied before stamping — otherwise a save silently adds `written` to the
    # caller's live document, and a later save of the same object would carry
    # a stamp that was never true of anything.
    from . import buildstamp
    data["meta"] = dict(data.get("meta") or {})
    data["meta"]["written"] = buildstamp.stamp()
    # T-0156 — WHICH BUILDER WROTE THIS FILE, beside the commit that `written`
    # already carries. `meta["source"]` cannot answer it: it names where the
    # READING came from, and `_prefer_arxiv_source` overloads it as a
    # rebuild-guard it sets only when EMPTY. So a model whose structure was
    # merged from the author's LaTeX still reads "mathpix" — measured on
    # 2102.08145, whose errors fell 30 -> 3 from exactly that merge while the
    # field stayed put. A caller that knows what it is writing says so here;
    # one that does not leaves the previous answer alone rather than
    # overwriting it with a guess.
    # IT NAMES THE BUILDER THAT PRODUCED THIS STRUCTURE, not the last process
    # to touch the file, so an EDIT preserves it and a BUILDER always sets it.
    # 49 of the 50 save sites are edits — marking appendix sections, filling a
    # bibliography, retracting a layer — and clearing the field at each would
    # leave it unknown almost immediately, which is the useless half of honest.
    #
    # The disease in `meta["source"]` was the opposite and is not repeated
    # here: it is set only when EMPTY, so a rebuild could never correct it. A
    # builder here overwrites whatever stood before, which is why the merge
    # path declares `latex-source-merge` rather than letting "mathpix" stand.
    if writer:
        data["meta"]["written_by"] = str(writer)
    # 634 — the claim ledger, recomputed from THIS document and merged with the
    # attribution the previous process recorded. Applied to the serialised dict
    # for the same reason `written` is: saving must not mutate the caller's
    # Document. Best-effort by contract — a measurement never fails a save.
    from docmodel import ledger as _ledger
    _led = _ledger.for_save(doc)
    if _led is not None:                       # None = no stream, or a failure:
        data["meta"]["ledger"] = _led          # keep what was there, never drop it
    # `jsonio.dumps`, NOT `json.dumps(ensure_ascii=False)`. A FILENAME IS
    # BYTES: 18 of this library's PDFs have a path that is not valid UTF-8, it
    # reaches the model through `meta.source_path`, the bibkey, stream names
    # and props as a lone surrogate, and `ensure_ascii=False` passes that
    # surrogate through RAW — measured, not assumed — so `_atomic_write`'s
    # strict UTF-8 encode raised and the model was not written at all.
    #
    # `jsonio` already exists for exactly this and says so in its first line;
    # `docmodel.main` has used it since 18 such folders each failed their whole
    # rebuild. `save_model` was the remaining writer that did not. It falls
    # back to `ensure_ascii=True` only when the strict encode fails, so every
    # ordinary model stays byte-for-byte what it was, umlauts unescaped.
    #
    # `default=None` IS LOAD-BEARING, and looks like a no-op. `jsonio.dumps`
    # does `kw.setdefault("default", str)`, which silently turns a value it
    # cannot serialise into its repr — the `refnum_anchor` defect, where an
    # Anchor object in props reached the file as `"Anchor(a_abfd…)"` and
    # matched nothing on reload. This writer was deliberately made to RAISE
    # instead, and `test_a_prop_holding_a_live_object_is_REFUSED_not_silently_
    # stringified` is the guard; passing None explicitly keeps the refusal
    # while still taking jsonio's UTF-8 fallback. Measured: without it that
    # test fails, which is how this line came to exist.
    _text = jsonio.dumps(data, indent=2, default=None)
    if len(_text) > MODEL_SIZE_LIMIT:
        raise ModelTooLarge(
            f"the model for {plain.parent.name} would be {len(_text) / 1e9:.1f} GB, above "
            f"the {MODEL_SIZE_LIMIT / 1e6:.0f} MB a model may be; it is not written.")
    _atomic_write(plain, _text)
    sidecar = packed_path(plain)
    if packed:
        try:
            _atomic_write(sidecar, jsonio.dumps(docpack.pack(data),
                                                default=None))
        except Exception:
            if sidecar.exists():                   # never leave a stale sidecar
                sidecar.unlink()
    elif sidecar.exists():
        sidecar.unlink()


def load_docgraph(model_path):
    """The lazy read-path view (DocGraph) over the packed sidecar — the fast
    per-call loader for read-only commands. Falls back to packing the plain
    model on the fly if no sidecar exists yet."""
    from .docgraph import DocGraph
    packed = packed_path(model_path)
    if _fresh(packed, Path(model_path)):           # mtime-guarded, like load_model
        _check_size(packed)
        return DocGraph.load(str(packed))
    _check_size(Path(model_path))
    return DocGraph.load(str(model_path))          # sidecar absent OR stale (e.g.
    #                          a command saved the .docmodel.json via json.dump)
