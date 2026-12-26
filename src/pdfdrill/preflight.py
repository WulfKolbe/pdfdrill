"""
Preflight attestation gate — the hard stop that disqualifies an LLM which did not
read the SKILL from silently driving pdfdrill into a disaster.

The failure mode this defends against: pdfdrill's prose output LOOKS authoritative,
so an LLM that skimmed or truncated the SKILL produces trusted-but-wrong results
(wrong extraction route, duplicate equations, a directory stat'ed as a PDF). A CLI
cannot force an LLM to read anything, so instead:

THE TOKEN IS THE OWNER'S (owner, 2026-12-26). It used to be a checksum of the
SKILL printed at the SKILL's end, so any reader of the file -- every agent
session -- could ack the gate itself, and one did for months. Now:

1. The SKILL carries no token. `pdfdrill preflight` prints the critical rules.
2. The owner sets a token once with `pdfdrill preflight --set-token`, which reads
   it from a terminal without echo (a person at a terminal, never a pipe) and
   stores only its sha256, beside the marker.
3. `--ack <TOKEN>` hashes the token and compares; a match writes a 24 h marker.
4. BUILD/COST commands hard-stop for a non-interactive caller without the marker;
   read-only bootstrap commands stay open. A person at a terminal is not gated
   (owner, 2026-11-10).

Escape hatch: `PDFDRILL_NO_PREFLIGHT=1` disables the gate (CI, tests, trusted
automation; an agent names it in every acceptance line);
`PDFDRILL_PREFLIGHT_TOKEN=<token>` attests statelessly with the owner's token.

Pure stdlib. Spec: docs/superpowers/specs/2026-07-14-preflight-attestation-gate.md.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

TOKEN_BEGIN = "<!-- PREFLIGHT-TOKEN:BEGIN -->"
TOKEN_END = "<!-- PREFLIGHT-TOKEN:END -->"
_TOKEN_PREFIX = "DRILL-"
_MARKER_NAME = ".pdfdrill-preflight.json"
_TTL_SECONDS = 24 * 3600

# Skill resolution mirrors skill_cmd: the bundled copy that ships with the package,
# else the repo's .claude/skills copy.
_BUNDLED = Path(__file__).with_name("skill")
_REPO_SKILL = Path(__file__).resolve().parents[2] / ".claude" / "skills" / "pdfdrill"

# Read-only bootstrap / introspection commands that are ALWAYS allowed, so the LLM
# can reach `preflight`, check the environment, and discover the gate. Everything
# NOT in this set is a build/mutate/cost command and is gated.
EXEMPT = frozenset({
    "preflight", "doctor", "help", "--help", "-h", "config", "skill",
    "size", "pdfinfo", "steps", "plan", "status", "corpusstatus", "artifacts",
    "ls", "links", "dests", "urls", "fonts", "fonts_layer", "images", "route",
    # `acceptance` runs other commands and extracts nothing itself. It was
    # gated by omission, so the runner could not start — and a runner that
    # cannot start reports nothing, which is the failure it exists to catch.
    # The lines it runs are still gated individually and reported NOT RUN.
    "acceptance",
})


# ── token ──────────────────────────────────────────────────────────────────

_OWNER_HASH_NAME = "preflight-owner.sha256"


def _strip_token_region(text: str) -> str:
    """The SKILL without the token region an older skillsync appended."""
    if TOKEN_BEGIN in text and TOKEN_END in text:
        pre = text[: text.index(TOKEN_BEGIN)]
        post = text[text.index(TOKEN_END) + len(TOKEN_END):]
        return pre + post
    return text


def render_token_block(text: str) -> str:
    """The SKILL with NO token in it (skillsync calls this). The token is the
    owner's and lives in no file a session reads."""
    return _strip_token_region(text).rstrip() + "\n"


def _digest(token: str) -> str:
    return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()


def _owner_hash_path() -> Path:
    return marker_dir() / _OWNER_HASH_NAME


def owner_hash() -> str:
    """sha256 of the owner's token, "" when none is set."""
    try:
        return _owner_hash_path().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_owner_token(token: str) -> bool:
    """Store the sha256 of `token` (never the token). The CLI calls this only for
    a person at a terminal; see `cli._do_preflight`."""
    token = (token or "").strip()
    if len(token) < 8:
        return False
    p = _owner_hash_path()
    try:
        p.write_text(_digest(token) + "\n", encoding="utf-8")
        os.chmod(p, 0o600)
    except OSError:
        return False
    return True


def _matches(token: str) -> bool:
    h = owner_hash()
    return bool(h and token and _digest(token) == h)


def skill_text() -> str:
    """pdfdrill's own copy of SKILL.md (bundled preferred, else repo). '' if none."""
    for d in (_BUNDLED, _REPO_SKILL):
        p = d / "SKILL.md"
        try:
            if p.is_file():
                return p.read_text(encoding="utf-8")
        except OSError:
            continue
    return ""


def skill_path() -> Path | None:
    """WHERE pdfdrill's own copy of SKILL.md is — the same search `skill_text`
    uses, so the path printed is the file whose token will be checked.

    `preflight` said "read SKILL.md to the END" and never said which SKILL.md
    or where (found by an auditing session, finding H; QUICKSTART meanwhile
    promised the command "prints the rules and where the SKILL is"). In the
    sandbox the caller's cwd is not the repo, there are two candidate copies —
    bundled and repo — and the one that counts is whichever this returns,
    because it is the file the rules are read from.
    """
    for d in (_BUNDLED, _REPO_SKILL):
        cand = d / "SKILL.md"
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    return None


# ── marker (attestation state) ───────────────────────────────────────────────

def marker_dir() -> Path:
    """Where the attestation marker lives: STABLE PER-USER STATE.

    It used to be `cfg.download_dir()`, which falls back to `~/Downloads` and
    then to `Path.cwd()`. On a machine with no `~/Downloads` and no configured
    download_dir — a fresh container, which is exactly where a stranger meets
    pdfdrill — that means the marker is written into WHATEVER DIRECTORY the
    command ran from. Found on a stranger's install (finding K, 2026-10-22): the
    marker landed in an unrelated git repo's tree, and the attestation then did
    not hold one directory later, so the gate re-blocked for no visible reason.

    Two defects in one fallback: a tool writing state into a directory it was
    merely invoked from, and an attestation whose scope depends on where you
    stood. The gate asks "has something read the SKILL recently" — that is a
    property of the user and the clock (it already carries a 24 h TTL), not of a
    download folder and not of the cwd. So it goes where per-user state goes.
    """
    import os as _os
    base = _os.environ.get("XDG_STATE_HOME")
    for cand in ([Path(base)] if base else []) + [
            Path.home() / ".local" / "state", Path.home() / ".cache"]:
        try:
            d = cand / "pdfdrill"
            d.mkdir(parents=True, exist_ok=True)
            return d
        except OSError:
            continue
    from . import config as cfg               # last resort, as before
    return cfg.download_dir()


def _legacy_marker_path() -> Path:
    """Where the marker used to be. Still READ, never written: a machine that
    attested before this moved must not be silently re-blocked."""
    from . import config as cfg
    return cfg.download_dir() / _MARKER_NAME


def _marker_path() -> Path:
    return marker_dir() / _MARKER_NAME


def attest(token: str) -> bool:
    """`token` against the owner's; on a match write a 24 h marker and return
    True. No owner token set, or a wrong one -> False, no marker."""
    if not _matches(token or ""):
        return False
    try:
        _marker_path().write_text(json.dumps(
            {"sha": owner_hash(), "ts": int(time.time())}), encoding="utf-8")
    except OSError:
        return False
    return True


def is_attested() -> bool:
    """True if `PDFDRILL_PREFLIGHT_TOKEN` is the owner's token, or a marker
    written by a matching ack is younger than 24 h. A marker from before the
    token became the owner's (it holds a SKILL checksum, not the owner hash)
    attests nothing."""
    env_tok = os.environ.get("PDFDRILL_PREFLIGHT_TOKEN")
    if env_tok and _matches(env_tok):
        return True
    h = owner_hash()
    if not h:
        return False
    for path in (_marker_path(), _legacy_marker_path()):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("sha") != h:
            continue
        if (time.time() - float(data.get("ts", 0))) < _TTL_SECONDS:
            return True
    return False


def clear() -> None:
    """Both places, or `clear` would leave the legacy marker still attesting."""
    for path in (_marker_path(), _legacy_marker_path()):
        try:
            path.unlink()
        except OSError:
            pass


# ── gate ─────────────────────────────────────────────────────────────────────

def enforced() -> bool:
    """The gate is on unless `PDFDRILL_NO_PREFLIGHT` is set truthy."""
    return os.environ.get("PDFDRILL_NO_PREFLIGHT", "").lower() not in ("1", "true", "yes")


#: 634 fix round 1 — a GATED command whose FLAG makes the invocation
#: read-only. The gate exists so a half-read SKILL cannot spend money or write
#: an artefact; `pdfdrill model --ledger` does neither — it REFUSES a stale or
#: absent model rather than rebuilding it, so there is no path from it to
#: MathPix. Named here rather than by putting `model` in EXEMPT, which would
#: open the build too. Every entry is a promise about the flag's code path,
#: not about its name: `model_ledger` must stay unable to write.
READ_ONLY_FORMS: dict = {"model": ("--ledger",)}


def is_read_only_form(cmd: str, args=()) -> bool:
    """True when this INVOCATION of a gated command cannot write or spend."""
    flags = READ_ONLY_FORMS.get(cmd)
    return bool(flags) and any(f in tuple(args) for f in flags)


def is_gated(cmd: str, args=()) -> bool:
    """True for build/mutate/cost commands (everything not in EXEMPT, and not
    a read-only flag form of one)."""
    return cmd not in EXEMPT and not is_read_only_form(cmd, args)


def interactive() -> bool:
    """Is a PERSON typing this command?

    `stdin.isatty()`, and stdin only. `pdfdrill md 2209.02970 | less` is still a
    person at a terminal, so requiring stdout to be a tty would re-gate the
    owner the moment they piped the output.

    FAILS CLOSED. If `isatty` raises — a detached process, a closed handle —
    the answer is "not a person" and the gate stays on. A guard that opens on
    an error is not a guard.
    """
    try:
        return bool(sys.stdin.isatty())
    except Exception:                       # noqa: BLE001
        return False


def blocks(cmd: str, args=()) -> bool:
    """The hard-stop decision: this command must be refused right now.

    OWNER'S DECISION, 2026-11-10: "Gate only non-interactive callers."

    The gate exists because "pdfdrill output looks authoritative, so using it
    without the usage rules produces silently-WRONG results" — which is the risk
    of an LLM or a script driving 170 commands from a half-read SKILL, not of a
    person who typed one command and is about to read the answer themselves. The
    attestation is per working directory, so the owner had to re-ack in every new
    folder, against their own requirement of "no path, prefixes, or complex
    command lines": `pdfdrill md 2209.02970` exited 2 for them.

    MEASURED, so the discriminator is not a guess:
      the owner in a shell       stdin IS a tty      -> open
      an agent/LLM subprocess    stdin is NOT a tty  -> gated
      drillui                    already exempt      -> drillui_chat.py:81 sets
                                                       PDFDRILL_NO_PREFLIGHT=1
    That third line is why a tty test works at all: drillui pipes both streams,
    so had it relied on this gate, a tty test would have locked the owner out of
    the front end they actually use.

    THE HOLE, STATED: an automated caller running under a pty is not gated. It
    is far narrower than what the owner was living with, the attestation and
    `PDFDRILL_NO_PREFLIGHT=1` both still exist, and it is written down rather
    than discovered later.
    """
    return (enforced() and is_gated(cmd, args)
            and not is_attested() and not interactive())


# ── prose ────────────────────────────────────────────────────────────────────

CRITICAL_RULES = [
    "Pass an identifier (path / https URL / bare arXiv id) as <pdf>; pdfdrill "
    "downloads + resolves it. NEVER curl/wget/tar/unzip a PDF or e-print yourself.",
    "Start shallow (size, pdfinfo, links, abstract) before building a model; "
    "escalate only when the question needs it.",
    "A built model may be a DIFFERENT species (geometry vs math). Trust `status`, "
    "not the bare MODEL_BUILT fact.",
    "Never present a math paper as complete without REAL LaTeX: the keyless OCR "
    "route emits equation REGIONS with garbled text, so an equation count proves "
    "nothing (model flags NEEDS_VISION_OCR → run mathpix/visionocr).",
    "One command per step; let pdfdrill manage prerequisites (`--ensure`, `steps`).",
    "Read outputs pdfdrill writes (llmtext, report, tables) from the drill folder; "
    "do not re-extract by hand.",
]


def rules_card() -> str:
    lines = ["pdfdrill CRITICAL RULES (read the full SKILL for the rest):"]
    lines += [f"  {i}. {r}" for i, r in enumerate(CRITICAL_RULES, 1)]
    return "\n".join(lines)


#: The words every refusal carries; `acceptance` reads them in a command's output to
#: report the line NOT RUN rather than failed.
GATE_MARK = "BLOCKED by the preflight gate"


def gate_message(cmd: str) -> str:
    return (
        f"⛔ pdfdrill STOP: `{cmd}` is a build/extract command, {GATE_MARK}: this "
        f"caller is not a person at a terminal.\n\n"
        f"Why: pdfdrill output looks authoritative, so using it without the usage "
        f"rules produces silently-WRONG results. Read the SKILL "
        f"(`pdfdrill preflight` prints where it is and the critical rules).\n"
        f"Then either:\n"
        f"  - automation: set PDFDRILL_NO_PREFLIGHT=1 and say so wherever you "
        f"report the result, or\n"
        f"  - the owner: `pdfdrill preflight --ack <TOKEN>` with the owner's token "
        f"(it is in no file; an agent never acks).")