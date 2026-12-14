"""reporttex — the LaTeX formula report as a COMMAND, not a tool.

Audit A2: the generator lived in tools/, invisible to the planner, status,
and --ensure. It is now src/pdfdrill/report_tex.py behind `pdfdrill
reporttex` with a manifest entry (requires: tiddlers).
"""
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from pdfdrill import report_tex as rt
from pdfdrill.report_tex import (build_report, renderable, texzip_images,
                                 col_widths, table_open)


def test_reporttex_is_a_registered_command_with_manifest_entry():
    from pdfdrill.cli import HANDLERS
    assert "reporttex" in HANDLERS
    import yaml
    man = yaml.safe_load(
        (Path(__file__).resolve().parent.parent /
         ".claude/skills/pdfdrill/commands.yaml").read_text())
    cmds = man["commands"] if isinstance(man, dict) else man
    entry = next(c for c in cmds if c["name"] == "reporttex")
    assert entry.get("requires") == ["model", "geometry", "injectlatex",
                                     "cdncrops", "tiddlers", "inkconvert"], \
        "reporttex must declare EVERYTHING it reads, not what it calls"


def test_renderable_repairs_the_snippet_that_hung_xelatex():
    # bh2_EQ0147: stray \end{itemize} + \[ \] — this one snippet cost a
    # 10-minute hang inside a longtable cell before validation existed.
    #
    # It used to be REFUSED outright. It is now REPAIRED: the stray closer is
    # dropped and the mathematics renders. The hang was caused by the
    # \end{itemize}, not by the equation, and refusing the row treated the
    # symptom — 24 of 0902.0431's 31 unrendered rows were this exact shape, at
    # confidences up to 1.000. The repaired form was compiled inside a real
    # longtable cell with a 120s ceiling: 0 errors, 1 page, no hang.
    #
    # What must still hold is the property this test was written for: the RAW
    # snippet never reaches xelatex.
    bad = r"\[ \left(s\right)_{1}^{4} . \] \end{itemize}"
    out = renderable(bad)
    assert out == r"\left(s\right)_{1}^{4} ."
    assert r"\end{itemize}" not in out and r"\]" not in out
    assert renderable(r"x_{5}") == "x_{5}"
    # \widehat{\}} is BALANCED (escaped brace), not a defect
    assert renderable(r"\widehat{\}}") == r"\widehat{\}}"


def test_texzip_image_names_parse_the_full_region(tmp_path):
    """282 — keyed on all five numbers, not (page, height, width) with a page
    fallback. out/279 verified the filename IS the region: 20,276 of 20,287
    corpus filenames match a lines.json region exactly."""
    (tmp_path / "images").mkdir()
    img = tmp_path / "images" / "uuid-400_1019_1078_5_106.jpg"
    img.write_bytes(b"x")
    by_region, n = texzip_images(tmp_path)
    assert n == 1
    assert by_region[(400, 1019, 1078, 5, 106)] == img
    # the old 3-tuple key and the page fallback are both gone: they attached
    # the first image of a page to every unmatched row on it
    assert (400, 1019, 1078) not in by_region


def test_col_widths_sum_within_usable_span():
    for usable in (174, 384):
        for with_image in (False, True):
            w = col_widths(usable, with_image)
            assert sum(w) <= usable - 10  # rules/padding reserve


def test_build_report_writes_all_sections(tmp_path):
    tiddlers = [
        {"title": "k_EQ0001", "latex": "a=b", "page": "003",
         "equation_number": "(1)", "width": "100"},
        {"title": "k_FO0001", "latex": "x_{5}"},
        {"title": "k_PARA_0001", "page": "002",
         "text": "see {{k_FO0001||FO}}"},
        {"title": "k_TAB_001", "page": "007", "width": "50", "height": "40"},
        {"title": "k_DIA_0001", "page": "009", "width": "80", "height": "60"},
    ]
    tp = tmp_path / "k.tiddlers.json"
    tp.write_text(json.dumps(tiddlers))
    r = build_report(tp, paper="a3", landscape=True, formulas="all")
    tex = (tmp_path / "report.tex").read_text()
    for k in ("image_named", "image_unnamed", "texzip_images",
              "image_rendered", "image_rendered_kept", "image_duplicated"):
        r.pop(k, None)
    assert r == {"equations": 1, "formulas": 1, "tables": 1,
                 # 460 — what the section shows, what the document has, why
                 "formulas_total": 1, "formula_rule": "all",
                 # 516 — None outside the findings shape: a build that did not
                 # select sections has no section counts, which is a different
                 # fact from four zeroes.
                 "findings": None,
                 # T-0116 — the OUTCOME of `render_provenance`, empty here
                 # because this build asked for no competing column. The
                 # exact-equality assertion is what caught the three keys
                 # being added, which is what it is for.
                 "render_provenance": "", "prov_rendered_ids": [],
                 "prov_absent_ids": [],
                 "unrecovered": 1, "out": tmp_path / "report.tex"}
    assert "a3paper,landscape" in tex
    # identifiers carry break opportunities after . and _ (P16 mechanism 3)
    assert "k\\_\\allowbreak{}EQ0001" in tex and "(1)" in tex
    # formula first-occurrence page came from the transcluding paragraph
    assert "k\\_\\allowbreak{}FO0001} & 002" in tex
    # 282 renamed it: the section names each row's tex.zip source, so calling
    # every region "unrecovered" was no longer what it shows.
    assert "Image regions" in tex
    assert "pdfdrill vision" in tex and "inkdrill" in tex


def test_dia_row_carries_cellrect_marks_end_to_end(tmp_path):
    """670 review, finding 2, end to end (not just the unit-level check in
    tests/test_geometry_signature.py): 607C's own fix made the DIA table's
    rows carry marks, but by reimplementing the mark sequence inline rather
    than by calling row()/the shared emitter — a second, independent copy
    of the judgement, found by review. Through the REAL pipeline
    (`build_report(cellrect=True)`, the same fixture
    test_build_report_writes_all_sections already uses), the DIA row's own
    identifier must carry a mark exactly like an EQ row's, and both must
    show up in `_CELLRECT["map"]` -- proving the DIA table and `row()` are
    now driven by the one shared function, not two independent ones."""
    tiddlers = [
        {"title": "k_EQ0001", "latex": "a=b", "page": "003"},
        {"title": "k_DIA_0001", "page": "009", "width": "80", "height": "60"},
    ]
    tp = tmp_path / "k.tiddlers.json"
    tp.write_text(json.dumps(tiddlers))
    build_report(tp, paper="a3", landscape=True, formulas="all",
                 cellrect=True)
    tex = (tmp_path / "report.tex").read_text()
    assert "\\pdrowpos{" in tex, "no cellrect marks were emitted at all"
    idents = {m["identifier"] for m in rt._CELLRECT["map"]}
    assert "k_DIA_0001" in idents, "the DIA row carries no mark (607C)"
    assert "k_EQ0001" in idents


def test_reporttex_autochain_sees_the_tiddlers_it_just_built(monkeypatch):
    """Live bug (BH3FR, 2026-08-18): cmd_tiddlers wrote the tiddler file and
    saved its OWN sidecar; cmd_reporttex re-read its stale in-memory Sidecar,
    found no tiddlers_path, and declared failure after a successful chain."""
    import pdfdrill.commands as C

    with tempfile.TemporaryDirectory() as d:
        pdf = Path(d) / "doc.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")

        def fake_tiddlers(p, *a, **k):
            (p.parent / "doc.tiddlers.json").write_text(json.dumps(
                [{"title": "doc_EQ0001", "latex": "a=b", "page": "001",
                  "equation_number": "", "width": "10"}]))
            return "Wrote 1 TiddlyWiki tiddlers"

        monkeypatch.setattr(C, "cmd_tiddlers", fake_tiddlers)
        out = C.cmd_reporttex(pdf, images=False)
        assert "did not produce one" not in out
        assert "Wrote" in out and (Path(d) / "report.tex").is_file()


def test_renderable_rejects_bare_align_markers_outside_environments():
    """Live hang (0902.0431 EQ0035, 2026-08-18): a bare & or \\\\ outside any
    environment is a longtable tab mark — TeX loops in error recovery."""
    assert renderable(r"a & b = c") == ""
    assert renderable(r"a \\ b") == ""
    assert renderable(
        r"\begin{aligned} a &= b \\ c &= d \end{aligned}") != ""
    assert renderable(r"a \& b") != ""       # escaped & is fine


def test_renderable_rejects_plain_tex_cr_family_macros():
    """Second live hang on 0902.0431: \\displaylines carries \\cr internally
    — invisible to the bare-& check, still a tab-mark recovery loop."""
    assert renderable(r"\displaylines{\hfill a=b \hfill}") == ""
    assert renderable(r"\eqalign{a&=b}") == ""
    assert renderable(r"a \cr b") == ""
    assert renderable(r"\crossproduct") != "" if True else None


def test_braces_shield_align_markers_from_the_longtable_scanner():
    r"""User 2026-08-19 (0711.0273): \substack{a \\ b} is a macro ARGUMENT,
    not an environment — braces shield the \\ from the alignment scanner, so
    it compiles inside a cell (verified with a probe longtable, 0 errors).
    The brace-blind guard demoted every 'multi-line text under an integral'
    equation to (not rendered): 3 of that document's 14 equations."""
    from pdfdrill.report_tex import has_bare_align_marker
    real = (r"Z\left(G_{N}, \Lambda\right)=\int_{\substack{\text { spacetime }"
            r" \\ \text { geometries } g \in \mathcal{G}}} \mathcal{D} g "
            r"\mathrm{e}^{i S^{\mathrm{EH}}[g]},")
    assert renderable(real)                       # renders again
    assert not has_bare_align_marker(r"\substack{a \\ b}")
    assert not has_bare_align_marker(r"\text{x} \& y")     # escaped &
    assert has_bare_align_marker(r"a & b")                 # depth 0: real
    assert has_bare_align_marker(r"a \\ b")
    assert has_bare_align_marker(r"\frac{p}{q} \\[2pt] r")


def test_env_strip_pairs_outer_begin_with_outer_end_not_inner():
    r"""659 — RULE 17: the fixture MUST nest the SAME environment name, or a
    broken pattern passes anyway. A `\begin{array}` nested inside a
    DIFFERENTLY-named env (`cases`) already worked before this fix, since
    the outer/inner pairing ambiguity only exists when both ends spell the
    same name — so a fixture like that proves nothing about this defect.

    Before the fix: a non-greedy `\begin{X}.*?\end{X}` paired the OUTER
    `\begin{array}` with the INNER `\end{array}`, leaving the outer array's
    own `&`/`\\` exposed at brace depth 0 and refusing the row
    (0902.0431: 5 of 1,219 Equation objects, obj_bb583b24e12c and 4 others).
    """
    from pdfdrill.report_tex import _strip_innermost_envs, has_bare_align_marker

    same_name_nest = (r"\begin{array}{cc} \begin{array}{c} a \\ b "
                       r"\end{array} & x \\ y & z \end{array}")
    # the OLD non-greedy behaviour, reproduced directly to document the
    # defect being replaced (not re-run against production code)
    old_stripped = same_name_nest
    for _ in range(6):
        red = re.sub(r"\\begin\{(\w+\*?)\}.*?\\end\{\1\}", " ",
                     old_stripped, flags=re.S)
        if red == old_stripped:
            break
        old_stripped = red
    assert has_bare_align_marker(old_stripped)      # the defect, reproduced

    # the fix: the outer pairs with the OUTER, so nothing survives at all
    assert _strip_innermost_envs(same_name_nest).strip() == ""
    assert renderable(same_name_nest) == same_name_nest

    # the disambiguating negative: a DIFFERENTLY-named nest already worked
    # against the broken code, and must keep working here too
    diff_name_nest = (r"\begin{cases} \begin{array}{c} a \\ b \end{array} "
                       r"& x \\ y & z \end{cases}")
    assert renderable(diff_name_nest) == diff_name_nest


def test_env_strip_terminates_on_malformed_input():
    """659 — an unmatched \\begin, an unmatched \\end, and a \\end before any
    \\begin must all terminate (the loop breaks on the first no-op
    substitution) rather than looping or raising."""
    from pdfdrill.report_tex import _strip_innermost_envs

    unmatched_begin = r"\begin{array}{c} a \\ b"
    unmatched_end = r"a \\ b \end{array}"
    # a \end with no PRECEDING \begin of its own name is unmatched by this
    # regex too (it only ever pairs a \begin{X} with a LATER \end{X}) — the
    # trailing, separately-closed array is a genuine complete environment
    # and legitimately strips; what must not happen is a hang or a crash.
    end_before_begin = r"\end{array} a \\ b \begin{array}{c} c \end{array}"
    for lx in (unmatched_begin, unmatched_end, end_before_begin):
        out = _strip_innermost_envs(lx)     # terminates: no hang, no raise
        assert renderable(lx) == ""          # residual \\ still refuses the row

    # genuinely nothing to match at all: no-op
    assert _strip_innermost_envs(unmatched_begin) == unmatched_begin
    assert _strip_innermost_envs(unmatched_end) == unmatched_end


def test_env_strip_cap_is_conservative_past_its_depth():
    """659 — a same-name nest deeper than the strip's iteration cap must
    never be silently PARTIALLY stripped and then pass the gate: the
    unpeeled residue must still carry an unshielded `\\`/`&` of its own, so
    the row is refused, not rendered wrong."""
    from pdfdrill.report_tex import (_strip_innermost_envs, _ENV_STRIP_CAP,
                                     has_bare_align_marker)

    def nest(n, name="array"):
        s = "x"
        for _ in range(n):
            s = r"\begin{%s}{c} %s \end{%s}" % (name, s, name)
        return s

    # a chain exactly at the cap fully peels (no marker anywhere to expose)
    at_cap = nest(_ENV_STRIP_CAP)
    assert _strip_innermost_envs(at_cap).strip() == ""

    # one level past the cap, with the OUTERMOST wrapper directly carrying
    # its own bare `\\` beside the (fully-peelable, cap-deep) inner chain —
    # the outer wrapper itself needs one MORE iteration than the cap allows,
    # so it must survive unstripped and refuse the row
    inner_chain = nest(_ENV_STRIP_CAP)
    past_cap = r"\begin{array}{c} a \\ b %s \end{array}" % inner_chain
    stripped = _strip_innermost_envs(past_cap)
    assert has_bare_align_marker(stripped)
    assert renderable(past_cap) == ""          # refused, never silently passed


# --- 661: the display -> in-math environment map ----------------------------

def test_to_inline_env_maps_each_of_the_seven_pairs():
    r"""RULE 17: every fixture here is a genuine DISPLAY environment with a
    bare `&`/`\\` inside it — never an already-in-math form. A fixture that
    started as `aligned`/`gathered` would pass against the unported code
    (nothing refuses `aligned` today) and would prove nothing about this
    map."""
    from pdfdrill.report_tex import to_inline_env

    pairs = (("align", "aligned"), ("alignat", "aligned"),
             ("flalign", "aligned"), ("eqnarray", "aligned"),
             ("gather", "gathered"), ("multline", "gathered"),
             ("split", "aligned"))
    for src, dst in pairs:
        raw = r"\begin{%s} a &= b \\ c &= d \end{%s}" % (src, src)
        out = to_inline_env(raw)
        assert out == r"\begin{%s} a &= b \\ c &= d \end{%s}" % (dst, dst), \
            (src, dst, out)
        # the source name must not survive anywhere in the output
        assert ("{%s}" % src) not in out and ("{%s*}" % src) not in out


def test_to_inline_env_maps_starred_forms_too():
    r"""`align*`/`gather*`/etc. map to the SAME unstarred in-math name —
    `aligned`/`gathered` have no starred variant of their own."""
    from pdfdrill.report_tex import to_inline_env

    raw = r"\begin{align*} a &= b \\ c &= d \end{align*}"
    assert (to_inline_env(raw) ==
           r"\begin{aligned} a &= b \\ c &= d \end{aligned}")
    raw2 = r"\begin{gather*} a = b \\ c = d \end{gather*}"
    assert (to_inline_env(raw2) ==
           r"\begin{gathered} a = b \\ c = d \end{gathered}")


def test_to_inline_env_strips_equation_wholesale():
    r"""`equation`/`equation*` carry no internal alignment marker to shield —
    amsmath has no in-math counterpart for them, so they are dropped
    outright rather than mapped to a name."""
    from pdfdrill.report_tex import to_inline_env

    assert to_inline_env(r"\begin{equation} a = b \end{equation}") == "a = b"
    assert to_inline_env(r"\begin{equation*} a = b \end{equation*}") == "a = b"


def test_to_inline_env_maps_not_unwraps():
    r"""The map must leave the `&`/`\\` SHIELDED inside a (renamed)
    environment, never loose at brace depth 0 — that is exactly the
    condition 659 spent a task removing from the opposite direction
    (an outer environment stripped while its own bare `&`/`\\` were left
    exposed).

    `has_bare_align_marker` alone cannot tell a shielded environment body
    from a bare one — it only walks LITERAL `{`/`}` depth, and
    `\begin{aligned}` closes its own brace before the body even starts, so
    it reads TRUE on `\begin{aligned} a &= b \end{aligned}` in isolation
    exactly as it does on `\begin{align} a &= b \end{align}`. The actual
    shielding mechanism is `_strip_innermost_envs`, which DELETES the whole
    `\begin{X}...\end{X}` span before `has_bare_align_marker` ever sees the
    interior — that pairing (strip, then check) is what `renderable()`
    itself does, and is what this test checks: the mapped form must strip
    to NOTHING (no environment body survives outside any wrapper) and
    `renderable()` must pass the mapped form through unchanged, exactly as
    it already does for the pre-existing `aligned`/`gathered` cases."""
    from pdfdrill.report_tex import (to_inline_env, _strip_innermost_envs,
                                     has_bare_align_marker, renderable)

    raw = r"\begin{align} a &= b \\ c &= d \end{align}"
    out = to_inline_env(raw)
    assert re.match(r"^\\begin\{aligned\}.*\\end\{aligned\}$", out)
    assert _strip_innermost_envs(out).strip() == ""
    assert not has_bare_align_marker(_strip_innermost_envs(out))
    assert renderable(out) == out

    # an UNWRAP (bare body, no environment at all) would fail this exact
    # check — reproduced here to show the map is not doing that
    unwrapped = re.sub(r"\\(?:begin|end)\{align\}", "", raw).strip()
    assert has_bare_align_marker(_strip_innermost_envs(unwrapped))
    assert renderable(unwrapped) == ""


def test_split_alone_reaches_renderable_but_is_not_yet_typesettable():
    r"""Confirms the auditor's OWN framing before testing the fix: raw
    `split` is not refused by `renderable()` at all (it structurally passes
    the gate — `_strip_innermost_envs` treats ANY environment name
    generically) — the defect this task fixes is not an over-refusal, it is
    that the passed value still cannot typeset (see the live-compile test
    below for the literal "won't work here" error)."""
    from pdfdrill.report_tex import renderable

    raw = r"\begin{split} a &= b \\ c &= d \end{split}"
    assert renderable(raw) == raw          # passes the gate, unrefused


def test_display_safe_maps_before_gating_for_every_pair():
    """`display_safe()` is where the map and the gate compose (661's design
    decision — see its own docstring). For each display environment, its
    output must carry the MAPPED name, not the original."""
    from pdfdrill.report_tex import display_safe

    for src, dst in (("align", "aligned"), ("alignat", "aligned"),
                     ("flalign", "aligned"), ("eqnarray", "aligned"),
                     ("gather", "gathered"), ("multline", "gathered"),
                     ("split", "aligned")):
        raw = r"\begin{%s} a &= b \\ c &= d \end{%s}" % (src, src)
        out = display_safe(raw)
        assert out, (src, "display_safe refused a mappable pair")
        assert ("\\begin{%s}" % dst) in out
        assert ("\\begin{%s}" % src) not in out
    assert display_safe("") == ""
    assert display_safe(None) == ""


def test_renderable_itself_does_not_map():
    r"""661's design decision, checked directly: `renderable()` is the GATE
    and must judge whatever it is given unchanged — it must NOT call
    `to_inline_env()` itself. A caller that wants the mapped form checked
    calls `renderable(to_inline_env(x))` (or `display_safe(x)`) explicitly."""
    from pdfdrill.report_tex import renderable

    raw = r"\begin{align} a &= b \\ c &= d \end{align}"
    assert renderable(raw) == raw          # unchanged: no mapping happened


def test_row_source_column_keeps_the_original_render_uses_the_mapped_form():
    r"""661's published-form decision: the LaTeX-source cell shows MathPix's
    reading UNCHANGED; the Rendered cell shows the SAME reading with its
    display environment mapped to an in-math form. The two must legitimately
    disagree on this population — that is the decision, not a bug."""
    from pdfdrill.report_tex import row, esc_source

    raw = r"\begin{align} a &= b \\ c &= d \end{align}"
    out = row("EQ0001", raw, "3")

    # the source column: esc_source(raw) verbatim — the environment name is
    # still "align", never remapped to "aligned". 709b: esc_source is
    # esc_text plus break penalties; the characters are the same.
    assert esc_source(raw) in out

    # the rendered cell: the MAPPED environment name, inside \FitMath, and
    # the source cell precedes it (columns appear in the order src, math)
    assert r"\FitMath{$\displaystyle \begin{aligned}" in out
    assert out.index(esc_source(raw)) < out.index(r"\FitMath{$\displaystyle ")

    # the raw name must NOT appear inside \FitMath's own argument
    fitmath_start = out.index(r"\FitMath{$\displaystyle ")
    fitmath_arg = out[fitmath_start:out.index("$}", fitmath_start)]
    assert r"\begin{align}" not in fitmath_arg
    assert r"\begin{aligned}" in fitmath_arg


def test_unresolved_formulas_uses_display_safe_verified_by_reverting_it(monkeypatch):
    r"""661 fix round 2 — the PREVIOUS version of this test used an `align`
    fixture and asserted `unresolved_formulas()` does not flag it (and that
    `row()` does not print "(not rendered)" for it). Both assertions are
    TRUE but neither DISCRIMINATES: round 0's own measurement already
    showed the bare gate never refuses align/gather/eqnarray/alignat/
    flalign/multline/split either way, so `unresolved_formulas()`'s
    `if latex and not display_safe(latex):` line (which reads only the
    BOOLEAN, never the returned string) gives the identical answer whether
    it calls `display_safe` or bare `renderable` for that population — the
    same structural gap the review found on `reports/residuals.py`'s
    identical call shape, caught here proactively rather than left as a
    second, unflagged instance of the same pattern.

    Kept below as a documented FACT, not a guard (no revert-check attached
    to it, on purpose):
    """
    from pdfdrill.report_tex import unresolved_formulas, row
    import pdfdrill.report_tex as rt

    align_like = r"\begin{align} a &= b \\ c &= d \end{align}"
    assert unresolved_formulas([("FO0001", align_like, "3", "")]) == []
    assert "(not rendered)" not in row("FO0001", align_like, "3")

    # A GENUINELY discriminating case, from `to_inline_env`'s `equation`/
    # `equation*` STRIP — a different mechanism from the seven-pair MAP:
    # `\begin{equation} a & b \end{equation}` passes the bare gate (the
    # generic env-strip in `_strip_innermost_envs` shields ANY
    # environment's own bare markers, `equation` included) but is refused
    # once the map STRIPS that wrapper and exposes the bare `&` to
    # `has_bare_align_marker`. This is where the regression guard belongs.
    raw = r"\begin{equation} a & b \end{equation}"
    fo = [("FO0002", raw, "3", "")]
    assert unresolved_formulas(fo) == [("FO0002", raw, "3", "")]

    # verified the way the reviewer verified the tex.py finding: revert
    # `display_safe` to bare `renderable` and watch it fail to
    # discriminate — i.e. the row is NO LONGER unresolved
    monkeypatch.setattr(rt, "display_safe",
                        lambda lx: (rt.renderable(lx) if lx else ""))
    assert unresolved_formulas(fo) == []


def test_split_alone_no_longer_won_t_work_here(tmp_path):
    r"""The auditor's own named symptom, reproduced and then fixed, compiled
    for real. `$\displaystyle \begin{split}...\end{split}$` (this module's
    own cell wrapping, `row()`'s `\FitMath{$\displaystyle %s$}`) raises
    amsmath's "\begin{split} won't work here" — split needs a host equation
    environment amsmath, `aligned` does not. After the map it compiles."""
    import shutil
    if shutil.which("xelatex") is None:
        import pytest
        pytest.skip("xelatex not installed")
    from pdfdrill.report_tex import preamble, to_inline_env

    def compiled(cell_latex, name):
        tex = tmp_path / name
        tex.write_text(preamble() +
                       "$\\displaystyle %s$\n\\end{document}\n" % cell_latex)
        import subprocess
        subprocess.run(["xelatex", "-interaction=nonstopmode", tex.name],
                       cwd=tmp_path, capture_output=True, timeout=120)
        log = tex.with_suffix(".log")
        txt = log.read_text(errors="replace") if log.exists() else ""
        return txt

    raw = r"\begin{split} a &= b \\ c &= d \end{split}"
    before = compiled(raw, "before.tex")
    assert "won't work here" in before

    mapped = to_inline_env(raw)
    after = compiled(mapped, "after.tex")
    assert "won't work here" not in after
    assert not re.search(r"^!", after, re.M), after


def test_source_column_never_breaks_after_a_backslash():
    r"""The break opportunity goes BEFORE the backslash. After it, a wrapped
    line ended with a naked `\` and the next started `mathrm{e}...`; copied
    out of the PDF that compiles to the literal letters "mathrme" — the
    defect the user pasted (0711.0273)."""
    from pdfdrill.report_tex import esc_text
    out = esc_text(r"\mathcal{D} g \mathrm{e}")
    assert r"\textbackslash{}\allowbreak{}" not in out     # never after
    assert r"\allowbreak{}\textbackslash{}" in out         # always before


def test_esc_source_changes_no_character():
    r"""709b — the property the source column's whole reason for existing
    rests on: `esc_source` adds `\allowbreak{}` penalties and NOTHING else,
    so with the penalties stripped it is `esc_text` exactly. `\allowbreak`
    is `\penalty0` — no glyph, no width, gone from a copy-out."""
    from pdfdrill.report_tex import esc_text, esc_source
    AB = r"\allowbreak{}"
    for raw in (r"\mathcal{D} g \mathrm{e}",
                r"\begin{aligned} a &= b \end{aligned}",
                r"C^{t o t}=108 \cdot c^{s u b}+\sum_{t}\left(0,005\right)",
                r"100\% of $x$ & #y ~ z_1^2"):
        assert esc_source(raw).replace(AB, "") == esc_text(raw).replace(AB, "")


def test_esc_source_never_breaks_after_a_backslash_or_inside_a_command():
    r"""The 0711.0273 defect, one character later. A line wrapped straight
    after `\textbackslash{}` copies out as `\` + newline + `mathrm{e}` and
    compiles to the literal letters "mathrme"; breaking INSIDE the command
    name (`\math` | `rm`) is the same defect. Neither may happen."""
    from pdfdrill.report_tex import esc_source
    AB = r"\allowbreak{}"
    BS = r"\textbackslash{}"
    out = esc_source(r"\mathcal{D} g \mathrm{e} \frac{1}{2}")
    assert BS + AB not in out                      # never after the backslash
    for name in ("mathcal", "mathrm", "frac"):     # the name arrives whole
        assert BS + name in out


def test_esc_source_has_no_leading_or_trailing_penalty():
    r"""WDorg4: a leading `\allowbreak` in a `p{}` cell gives an EMPTY first
    line in every such cell — 60 -> 83 pages (+38%). A trailing one can only
    produce an empty LAST line, so it goes too."""
    from pdfdrill.report_tex import esc_source
    AB = r"\allowbreak{}"
    for raw in (r"\begin{aligned} a &= b \end{aligned}", "x", r"\alpha"):
        out = esc_source(raw)
        assert not out.startswith(AB)
        assert not out.endswith(AB)


def test_esc_source_shortens_the_unbreakable_runs_that_straddle():
    r"""709b's purpose, measured on the shape the corpus actually carries:
    super/subscript markup with no backslash in it, which the
    before-a-backslash rule alone cannot break. On the shipped report.tex
    source cells the worst run falls 175 -> 30 (wzlxjtu-093_EQ0001),
    96 -> 24 (088_EQ0001), 92 -> 21 (013_EQ0002), at x2.40 markup."""
    from pdfdrill.report_tex import esc_text, esc_source
    AB = r"\allowbreak{}"
    raw = (r"V=\left(\sigma^{\prime}\right)^{2}+\frac{1}{4}"
           r"\left(-\left(\phi^{3\prime}\right)^{2}+\cos^{2}\phi^{3}\right)")

    def worst(s):
        return max((len(p) for p in s.split(AB)), default=0)

    assert worst(esc_text(raw)) > 40
    assert worst(esc_source(raw)) <= 25


def test_source_column_has_no_leading_penalty():
    r"""\allowbreak is \penalty0; at the START of a p{} cell TeX breaks there
    and the cell gets an EMPTY first line. Measured cost when it slipped in:
    WDorg4 83 pages vs 60 (+38%), corpus 941 -> 1,080 (inkdrill, 2026-08-20)."""
    from pdfdrill.report_tex import esc_text
    out = esc_text(r"\begin{aligned} a &= b \end{aligned}")
    assert not out.startswith(r"\allowbreak{}")
    assert out.startswith(r"\textbackslash{}")
    # interior breaks are still there, still before the backslash
    assert r"\allowbreak{}\textbackslash{}" in out
    assert r"\textbackslash{}\allowbreak{}" not in out


def test_error_counter_ignores_content_lines_that_start_with_bang():
    r"""A TeX error line is '! <message>'; a line starting '!}' is CONTENT
    echoed inside an Underfull-hbox report. Counting bare '^!' reported a
    phantom error on 1407.7814 after the trailing_punct migration — a false
    FAILURE, the mirror of handover rule 11's masked success."""
    import re
    log = ("Underfull \\hbox (badness 10000) in paragraph at lines 48--48\n"
           "!} \n"
           " []\n"
           "! Undefined control sequence.\n")
    assert len(re.findall(r"^!", log, re.M)) == 2      # the old, wrong count
    assert len(re.findall(r"^! ", log, re.M)) == 1     # the real error only


def test_report_preamble_carries_the_same_packages_as_the_standalone_renderer():
    r"""48 demoted rows were \mathscr and \llbracket: the report preamble had
    amsmath/amssymb but not mathrsfs/stmaryrd, which the standalone renderer
    has carried since task 022. The equations rendered perfectly alone and
    threw 'Undefined control sequence' inside the report, so every isolated
    reproduction succeeded and the cause hid for three hypotheses.
    0707.4470: 31 rows demoted before, 0 after."""
    from pdfdrill.report_tex import PREAMBLE
    import inspect
    from pdfdrill import commands
    standalone_src = inspect.getsource(commands.cmd_standalone)
    for pkg in ("mathrsfs", "stmaryrd", "amsmath", "amssymb"):
        assert pkg in PREAMBLE, f"report preamble is missing {pkg}"
        assert pkg in standalone_src, f"standalone renderer is missing {pkg}"


def test_confidence_flag_only_below_the_threshold():
    """064: the flag fires strictly below CONF_THRESHOLD, and never on an
    absent or unparseable value — a missing reading must not read as a
    confident one."""
    from pdfdrill.report_tex import CONF_THRESHOLD, conf_flag
    assert conf_flag("0.0405") == "\\lowconf{0.041}"
    assert conf_flag(CONF_THRESHOLD - 0.001).startswith("\\lowconf")
    assert conf_flag(CONF_THRESHOLD) == ""        # strict <, boundary excluded
    assert conf_flag("0.9") == ""
    for absent in ("", None, "abc", object()):
        assert conf_flag(absent) == "", absent


def test_confidence_flag_lands_in_the_identifier_column_only():
    """The mark goes in the ident column. Source/Rendered/Scan must stay
    byte-identical or the consumer's per-column ink probe moves for a reason
    that has nothing to do with the mathematics (HANDOVER rule 16)."""
    from pdfdrill.report_tex import row
    lo = row("K_EQ1", "a+b", "12", conf="0.02")
    hi = row("K_EQ1", "a+b", "12", conf="0.99")
    assert "\\lowconf{0.020}" in lo and "\\lowconf" not in hi
    # 099 gave confidence its own column, so the Conf. cell now legitimately
    # differs between the two. What must still be untouched is what the
    # consumer measures: Source, Rendered and Scan — everything from index 3.
    assert lo.split("&")[3:] == hi.split("&")[3:]


def test_rows_for_equation_tuple_arity_matches_every_unpack_site():
    """The eq tuple grew from 6 to 7 fields. Last time it grew, reporttex
    broke on all four books while the tests still passed, because nothing
    exercised the unpack. This asserts the arity the builder actually emits
    and that build_report consumes it."""
    import inspect

    from pdfdrill import report_tex
    tids = [{"title": "K_EQ1", "latex": "a+b", "page": "3",
             "equation_number": "(1)", "width": "100",
             "trailing_punct": ".", "confidence": "0.02"}]
    _fo, eq, _tab, _dia = report_tex.rows_for(tids, "K")
    assert len(eq) == 1 and len(eq[0]) == 7, eq
    assert eq[0][6] == "0.02"
    src = inspect.getsource(report_tex.build_report)
    for line in src.splitlines():
        if line.strip().endswith("in eq:"):
            names = line.split("for", 1)[1].split(" in ")[0]
            assert len([n for n in names.split(",") if n.strip()]) == 7, line


def test_confidence_cell_bands():
    """099: green >= 0.9, amber 0.5-0.9, red < 0.5, and an absent value is a
    dash — never a colour. A blank green square would assert a reading that
    was never taken."""
    from pdfdrill.report_tex import conf_cell
    assert "confgreen" in conf_cell("0.95") and "0.950" in conf_cell("0.95")
    assert "confamber" in conf_cell(0.661)
    assert "confred" in conf_cell(0.448)
    assert "confgreen" in conf_cell(0.9)      # boundary belongs to green
    assert "confamber" in conf_cell(0.5)      # boundary belongs to amber
    for absent in ("", None, "abc"):
        assert conf_cell(absent) == "---", absent


def test_row_has_the_confidence_column_and_scan_stays_last():
    """The Conf. column goes third. The consumer reads the LAST TWO columns,
    so Rendered and Scan must remain the final pair."""
    from pdfdrill.report_tex import row
    cells = row("K_EQ1", "a+b", "12", image="IMG", conf="0.42").split("&")
    assert len(cells) == 6
    assert "confred" in cells[2]
    assert "FitMath" in cells[4] and "IMG" in cells[5]


def test_col_widths_still_sum_to_the_span():
    """Adding a column must not overflow the page: the widths plus the
    tabcolsep reserve have to fit what geometry gives us."""
    from pdfdrill.report_tex import col_widths
    for usable in (261, 174):
        for img in (True, False):
            w = col_widths(usable, img)
            assert len(w) == (6 if img else 5)
            assert sum(w) <= usable, (usable, img, w, sum(w))
            assert all(x > 0 for x in w)


# --- 297: the compile runs in a private directory ---------------------------

def test_compile_leaves_no_aux_beside_the_document(tmp_path):
    """The .aux is the whole reason for the private build directory.

    Pass N writes it and pass N+1 READS it, so two builds sharing one produce a
    PDF whose cross-references were resolved against the other build's
    numbering — it compiles, and every reference is wrong. If an .aux is beside
    the document afterwards, a concurrent build can reach it.
    """
    import shutil
    if shutil.which("xelatex") is None:
        import pytest
        pytest.skip("xelatex not installed")
    from pdfdrill import report_tex as rt
    tex = tmp_path / "report.tex"
    tex.write_text("\\documentclass{article}\n\\begin{document}\n"
                   "\\section{A}\\label{s}\nSee \\ref{s}.\n\\end{document}\n")
    res = rt.compile_fixpoint(tex)
    assert res is not None
    pages, nerr, demoted = res
    assert pages == 1 and nerr == 0
    assert (tmp_path / "report.pdf").is_file()
    assert (tmp_path / "report.log").is_file()
    leftovers = sorted(p.name for p in tmp_path.iterdir()
                       if p.suffix in (".aux", ".out", ".toc", ".part"))
    assert not leftovers, leftovers


def test_compile_rewrites_the_tex_only_when_it_demoted_a_row(tmp_path):
    """An untouched .tex keeps its mtime, so the staleness guards stay honest."""
    import shutil
    if shutil.which("xelatex") is None:
        import pytest
        pytest.skip("xelatex not installed")
    from pdfdrill import report_tex as rt
    tex = tmp_path / "report.tex"
    tex.write_text("\\documentclass{article}\n\\begin{document}\nx\n"
                   "\\end{document}\n")
    before = tex.stat().st_mtime_ns
    rt.compile_fixpoint(tex)
    assert tex.stat().st_mtime_ns == before


def test_compile_fixpoint_default_cap_is_40():
    r"""634 — fong-spivak-invitation and fong-spivak-seven-sketches each had
    ~100 fatal `\boldsymbol{\operatorname{...}}` rows still in place after 6
    passes: the loop demotes exactly one fatal row per pass (a fatal row is
    invisible until the row before it is gone), so 6 was never enough. A
    normal document still exits after one or two passes via the "nothing
    changed" break below — the cap only matters when there IS something
    left to demote.
    """
    import inspect
    from pdfdrill import report_tex as rt
    assert inspect.signature(rt.compile_fixpoint).parameters["max_iter"].default == 40


# --- 321: the builder states its own table boundaries -----------------------

def test_table_record_carries_what_a_measurement_needs():
    from pdfdrill import report_tex as rt
    r = rt._table_record("Display equations", (20, 7, 13, 80, 80),
                         legend=True, endhead=True,
                         identifiers=["D_EQ0001", "D_EQ0002"])
    assert r["columns"] == 5
    assert r["rows"] == 2 and r["identifiers"][0] == "D_EQ0001"
    assert r["legend"] is True and r["endhead"] is True


def test_manifest_separates_two_adjacent_tables_of_equal_width(tmp_path):
    """The whole point. inkdrill groups pages into tables by contiguity plus
    equal width, which CANNOT separate 0049's equations and formulas — both
    5 columns, adjacent, so they group as one 28-row run. The builder knows
    it is 1 then 27 and now says so."""
    from pdfdrill import report_tex as rt
    tables = [
        rt._table_record("Display equations", (20, 7, 13, 80, 80),
                         True, True, ["D_EQ0001"]),
        rt._table_record("Inline formulas (first occurrence)",
                         (20, 7, 13, 80, 80), True, True,
                         ["D_FO%04d" % i for i in range(1, 28)]),
    ]
    assert tables[0]["columns"] == tables[1]["columns"] == 5
    assert [t["rows"] for t in tables] == [1, 27]
    # and the reconciliation a consumer performs against a 2-page run:
    # 1 + 27 identifiers + one legend row per page = 30, which is what
    # inkdrill measured on 0049.
    pages = 2
    legend_rows = sum(pages for t in tables if t["legend"] and t is tables[0])
    assert sum(t["rows"] for t in tables) + legend_rows == 30


def test_a_table_without_a_legend_adds_no_footer_row():
    """Image regions carry no legend and no \\endhead, and inkdrill measured
    exactly the identifier count there — 3 against 3."""
    from pdfdrill import report_tex as rt
    r = rt._table_record("Image regions — rendered against scan",
                         (20, 7, 12, 60, 60, 60), False, False,
                         ["D_DIA_0001", "D_DIA_0002", "D_DIA_0003"])
    assert r["legend"] is False and r["endhead"] is False
    assert r["rows"] == 3 and r["columns"] == 6


def test_longdiv_is_defined_in_the_shared_preamble():
    r"""442 — MathPix emits \longdiv for long division and NOTHING defines it.

    441 called this a package gap because `kpsewhich longdivision.sty` found a
    file. That package provides \longdivision and \intlongdivision; its
    `\def\longdiv@...` are internal macros with an @ in the name. Loading it
    changed nothing — measured, 0 of 7 rows compiled. Checking that a file
    exists is not checking that it defines the command.

    \providecommand rather than \newcommand: an injected author preamble that
    defines it should win, not abort the compile.
    """
    from pdfdrill import report_tex as rt
    assert r"\providecommand{\longdiv}" in rt.PREAMBLE
    assert r"\usepackage{longdivision}" not in rt.PREAMBLE


def test_fontspec_does_not_take_over_the_math_fonts():
    r"""665 — \setmainfont alone makes fontspec silently repoint EVERY math
    alphabet (\symoperators — the font behind \sin, \cos, \tan, \log, \lim,
    \max, \det, every amsopn name, every \DeclareMathOperator — plus
    \mathrm/\mathbf/\mathit/\mathsf/\mathtt) at the main text font, its own
    log calling this "Adjusting the maths setup". Under xelatex, DejaVu
    Serif's "operators" instance, re-measured across longtable's multi-pass
    box measurement, rendered the three-letter STRING "cos" as bold caps —
    glyph corruption at the xdvipdfmx/font-subsetting level; the PDF's own
    ToUnicode CMap still read "cos", and the /Widths metrics were unchanged
    (both were copied from the intended lowercase glyph, so neither a text
    extraction nor a width/metrics check can see this defect — only the
    rendered pixels can). \DeclareMathOperator{\mycos}{cos} broke the same
    way, proving it is not about the \cos control sequence.

    `[no-math]` stops fontspec from touching math fonts at all, restoring
    plain amsmath/amssymb Computer Modern math. This is a STATIC guard
    against silently dropping that option again.
    """
    from pdfdrill import report_tex as rt
    assert r"\usepackage[no-math]{fontspec}" in rt.PREAMBLE
    assert r"\usepackage{fontspec}" not in rt.PREAMBLE


def test_cos_in_a_longtable_compiles_without_fontspec_repointing_the_operators_font(tmp_path):
    r"""665 — Rule 17: a fixture that renders \cos in a `tabular` passes today
    and proves nothing, because the defect only appears inside `longtable`'s
    multi-pass box measurement. This fixture uses `longtable` AND the real,
    unmodified `report_tex.preamble()` — no hand-trimmed stand-in — with a
    custom `\DeclareMathOperator{\mycos}{cos}` alongside the real `\cos`
    (both were confirmed broken pre-fix; the custom one proves the defect
    was never about the `\cos` macro itself).

    A visual pixel check found no font-rendering-independent equivalent (see
    the docstring above: neither the text stream nor the glyph metrics show
    the corruption), so this asserts the verified MECHANISM instead: fontspec
    must not have engaged its automatic math-font takeover. Measured to
    discriminate perfectly across every variant tried during 665's
    investigation — present (with counts >0) whenever \cos rendered as bold
    caps, absent (0) whenever it rendered correctly.
    """
    import shutil
    if shutil.which("xelatex") is None:
        import pytest
        pytest.skip("xelatex not installed")
    from pdfdrill import report_tex as rt
    pre = rt.preamble().split(r"\begin{document}")[0]
    pre += r"\DeclareMathOperator{\mycos}{cos}" + "\n"
    body = (
        r"\begin{longtable}{|p{20mm}|}\hline $\cos x$ \\ \hline \end{longtable}"
        r"\begin{longtable}{|p{20mm}|}\hline $\mycos x$ \\ \hline \end{longtable}"
        r"\begin{longtable}{|p{20mm}|}\hline $\sin x$ \\ \hline \end{longtable}"
    )
    doc = pre + r"\begin{document}" + "\n" + body + "\n" + r"\end{document}" + "\n"
    tex = tmp_path / "report.tex"
    tex.write_text(doc)
    res = rt.compile_fixpoint(tex)
    assert res is not None
    pages, nerr, demoted = res
    assert nerr == 0 and demoted == 0
    log = (tmp_path / "report.log").read_text(errors="replace")
    assert "Adjusting the maths setup" not in log
    assert "Overwriting symbol font `operators'" not in log


def test_math_alphabets_render_computer_modern_not_the_main_text_font(tmp_path):
    r"""665 fix round 1 — a code-review finding: the preamble comment for
    `[no-math]` names FIVE alphabets fontspec's takeover re-points besides
    the operator names — \mathrm, \mathbf, \mathit, \mathsf, \mathtt — and
    none of them were rendered or checked before this task first shipped.
    Checked now, against both commits (249b9717 base, this fix), by reading
    the actual PDF font resource each alphabet used, not by comparing the
    two renders to each other:

      \mathrm  DejaVuSerif        -> CMR10   (Computer Modern Roman)
      \mathbf  DejaVuSerif-Bold   -> CMBX10  (Computer Modern Bold Extended)
      \mathit  DejaVuSerif-Italic -> CMTI10  (Computer Modern Text Italic)
      \mathsf  LMSans10-Regular   -> CMSS10  (Computer Modern Sans Serif)
      \mathtt  DejaVuSansMono     -> CMTT10  (Computer Modern Typewriter)

    \mathsf and \mathtt are the ones a pixel diff flags (LMSans10/
    DejaVuSansMono are not byte-identical to CMSS10/CMTT10) — the question
    the review asked and did not itself answer is whether the NEW glyphs
    are CORRECT or merely DIFFERENT. Read against what each alphabet is
    supposed to look like (rasterized at 300dpi, zoomed 6-8x, both
    commits): every one of the ten renders is a genuine, correctly shaped,
    appropriately serif/bold/italic/sans/monospace font — LMSans10 and
    DejaVuSansMono are both real sans/monospace fonts, not corrupted or
    collapsed to roman, unlike the actual \cos defect (font resource name
    correct, /Widths correct, DRAWN GLYPH wrong). This is a harmless font-
    family substitution — the exact same category of change \mathrm/
    \mathbf/\mathit also undergo — not a second latent bug.

    This test pins the POST-FIX state (Computer Modern for all five) so a
    future preamble edit that reintroduces fontspec's math takeover, or
    swaps in some other font, is caught here rather than requiring another
    pixel-by-pixel corpus review.
    """
    import shutil
    if shutil.which("xelatex") is None:
        import pytest
        pytest.skip("xelatex not installed")
    from pdfdrill_pdfminer.high_level import extract_pages
    from pdfdrill_pdfminer.layout import LTChar, LTTextContainer
    from pdfdrill import report_tex as rt
    pre = rt.preamble().split(r"\begin{document}")[0]
    macros = ["mathrm", "mathbf", "mathit", "mathsf", "mathtt"]
    rows = "".join(
        r"\begin{longtable}{|p{35mm}|}\hline $\%s{ABCxyz}$ \\ \hline \end{longtable} "
        % m for m in macros)
    doc = pre + r"\begin{document}" + "\n" + rows + "\n" + r"\end{document}" + "\n"
    tex = tmp_path / "report.tex"
    tex.write_text(doc)
    res = rt.compile_fixpoint(tex)
    assert res is not None
    pages, nerr, demoted = res
    assert nerr == 0 and demoted == 0

    fonts_seen = []
    for page_layout in extract_pages(str(tmp_path / "report.pdf")):
        for element in page_layout:
            if not isinstance(element, LTTextContainer):
                continue
            for line in element:
                chars = [c for c in line if isinstance(c, LTChar)]
                if chars and "".join(c.get_text() for c in chars) == "ABCxyz":
                    fonts_seen.append(chars[0].fontname.split("+", 1)[-1])
    expect = ["CMR10", "CMBX10", "CMTI10", "CMSS10", "CMTT10"]
    assert fonts_seen == expect, (fonts_seen, expect)
    assert not any("DejaVu" in f or "LMSans" in f for f in fonts_seen)


def test_align_only_refusal_is_exact_and_ignores_an_empty_value():
    r"""443 — the standalone route fires only when a depth-0 `&` is the SOLE
    objection.

    The empty case is the one that bit: an empty value passes every check and
    came back True, so `standalone_math` compiled an empty document into a
    blank PNG and four rows of johnston showed a blank image where they should
    have shown "---". A row with no LaTeX is not a row whose LaTeX is
    unrenderable.
    """
    from pdfdrill.report_tex import refused_for_align_only as f
    assert f("") is False
    assert f("   ") is False
    # a genuine depth-0 marker, everything else well formed
    assert f(r"\begin{array}{ll} a & b \end{array} & c") is True
    # refused for a DIFFERENT reason -> not this route's business
    assert f(r"\begin{figure} \[ x \] \end{figure}") is False
    assert f(r"x $ y") is False
    # renderable values are not refused at all
    assert f(r"a + b") is False


def test_renderable_accepts_an_escaped_dollar_and_refuses_a_bare_one():
    r"""446 — `\$` is currency and legal inside maths; the gate refused any `$`
    while the `%` check on the adjacent line strips its escape first.

    444 is the proof from outside: given `\$ 151` and the crop, the model
    returned `\$ 151` unchanged, and the gate refused its own input back.
    """
    from pdfdrill.report_tex import renderable
    assert renderable(r"\$ 151")
    assert renderable(r"\begin{array}{ll} 4 & \$ \\ 7 & \$ \end{array}")
    assert not renderable(r"a $ b")          # a BARE $ still ends the row


def test_dollar_inside_a_text_span_is_permitted_but_bare_still_refuses():
    r"""668 — scope the `$` half of the gate to `text_spans()` (662's
    promoted primitive), the same way `cjk_defect` already scopes CJK.

    A `$` bare in `lx` (math position) still ends the cell's own outer
    $...$ early and refuses, unchanged from 446. A `$` INSIDE a
    `\text{}`/`\mbox{}`/etc argument opens/closes ORDINARY nested inline
    math there — standard LaTeX, never touching the cell's own delimiters
    — and is now permitted.
    """
    from pdfdrill.report_tex import renderable
    assert not renderable(r"a $ b")                       # unchanged: bare, refuses
    assert renderable(r"\text{(add $3\mathbf{x}$)}")        # new: scoped, permitted
    # a $ OUTSIDE the text span, even on a value that also carries one
    # inside a text span, still refuses -- scoping is per-occurrence, not
    # a switch for the whole value.
    assert not renderable(r"\text{(add $3\mathbf{x}$)} + $y")


def test_dollar_pair_across_a_text_span_boundary_still_refuses():
    r"""668 — one `$` inside a `\text{}` argument and its "partner" outside
    it are two INDEPENDENT occurrences to `text_spans()`, not a matched
    pair; the one outside the span is not rescued by the one inside it."""
    from pdfdrill.report_tex import renderable
    assert not renderable(r"\text{a $x} b$ c")


def test_an_odd_dollar_count_inside_one_text_span_still_refuses():
    r"""668 fix round 1 (blocking finding 3) — MEMBERSHIP is not PARITY.
    Every `$` here sits inside the SAME `\text{}` argument (so the
    membership check alone would pass it), but there are three of them —
    an unclosed nested-math open, which a real compile turns into a
    cascading "Extra }, or forgotten $." This must still refuse."""
    from pdfdrill.report_tex import renderable
    assert not renderable(r"\text{a $ y b}")             # one, unclosed
    assert not renderable(r"\text{$a$ $b}")               # 3 total, one span
    assert renderable(r"\text{$a$ $b$}")                  # 4, balanced -> ok


def test_escaped_backslash_before_a_bare_dollar_is_not_mistaken_for_escaped_currency():
    r"""668 fix round 1 (minor finding 4) — the escape walk must consume a
    backslash together with whatever follows it as a PAIR (the same fix
    `text_escapes.text_spans` made for braces, 662), not look one
    character back. `a \\$ b`: the `\\` is ONE literal backslash
    character; the `$` immediately after it is a REAL, unescaped, bare
    dollar in math position and must still refuse -- a one-char-lookback
    walk mistakes it for `\$` (escaped currency) and lets it through."""
    from pdfdrill.report_tex import renderable, _bare_dollar_positions
    lx = r"a \\$ b"
    assert _bare_dollar_positions(lx) == [lx.index("$")]
    assert not renderable(r"a {x \\$ y} b")


def test_backslash_bracket_still_refuses_unconditionally_even_in_text():
    r"""668 — `\[`/`\]` are DISPLAY-math delimiters; unlike `$`, they are
    NOT scoped to `text_spans()`. Display mode cannot open inside inline
    math no matter which brace group it is typed from, so location never
    rescues them -- argued in out/668.txt."""
    from pdfdrill.report_tex import renderable
    assert not renderable(r"\text{\[ x \]}")
    assert not renderable(r"a \[ x \] b")


def test_johnston_linear_matrix_algebra_EQ0006_and_EQ0063_render():
    r"""668 — the two real corpus rows this task fixes, verbatim
    (johnston-linear-matrix-algebra objects obj_c291fcecac5b /
    obj_6dace6681c2e's `latex_refined`; see out/668.txt and
    ~/pdfdrill-library/.../out/668/668_verify_compile.py for the real
    compile through the published `reports.evidence` path). Every `$` in
    both sits inside a `\text{}` argument."""
    from pdfdrill.report_tex import display_safe
    eq0006 = (r"\begin{array}{rll}"
             r" & \mathbf{x}+2(\mathbf{v}+\mathbf{w}) = -\mathbf{v}-3(\mathbf{x}-\mathbf{w}) & \\"
             r"\Longrightarrow & \mathbf{x}+2\mathbf{v}+2\mathbf{w} = -\mathbf{v}-3\mathbf{x}+3\mathbf{w} & \text{(expand parentheses)} \\"
             r"\Longrightarrow & 4\mathbf{x} = -3\mathbf{v}+\mathbf{w} & \text{(add $3\mathbf{x}$, subtract $2\mathbf{v}+2\mathbf{w}$)} \\"
             r"\Longrightarrow & \mathbf{x} = \frac{1}{4}(\mathbf{w}-3\mathbf{v}). & \text{(divide both sides by 4)}"
             r"\end{array}")
    eq0063 = (r"\begin{aligned}"
             r"\Longrightarrow \quad 4\mathbf{x} &= -3\mathbf{v} + \mathbf{w} \qquad &&\text{(add $3\mathbf{x}$, subtract $2\mathbf{v}$)} \\"
             r"\Longrightarrow \quad \mathbf{x} &= \tfrac{1}{4}(\mathbf{w} - 3\mathbf{v}). \qquad &&\text{(divide both sides by $4$)}"
             r"\end{aligned}")
    assert display_safe(eq0006)
    assert display_safe(eq0063)


def test_a_leading_unmatched_opener_is_dropped_like_a_trailing_closer():
    r"""446 — the mirror of the \end{itemize} rule. Only an UNMATCHED opener:
    an environment that opens and closes inside the value keeps its own.
    """
    from pdfdrill.report_tex import renderable
    assert renderable(r"\begin{figure} \[ x = 1 \]")
    assert renderable(r"\begin{aligned} a &= b \end{aligned}")


def test_a_whole_float_with_its_caption_is_NOT_rescued():
    r"""446 — and this is the boundary that matters.

    Three johnston rows look like a glued-on opener and are not: they are a
    complete `\begin{figure} \[ … \] \caption{…} \end{figure}` — the equation
    AND its caption, captured as one "equation". 42 such rows across 21
    documents.

    Unwrapping one and typesetting it as mathematics would render a caption as
    maths. The row is mis-segmented, not mis-delimited, and it must keep
    failing the gate until it is re-segmented.
    """
    from pdfdrill.report_tex import renderable
    v = (r"\begin{figure} \[ x = 1 \] \caption{Figure 1.19: \(R\) rotates "
         r"the basis.} \end{figure}")
    assert not renderable(v)


# ---------------------------------------------------------------- 518

def test_delimiter_list_accepts_the_corner_and_arrow_delimiters():
    """\\lrcorner is as legal after \\right as ) is."""
    from pdfdrill.report_tex import is_delimiter
    for d in (r"\lrcorner", r"\llcorner", r"\ulcorner", r"\urcorner",
              r"\lfloor", r"\rfloor", r"\lceil", r"\rceil",
              r"\langle", r"\rangle", r"\vert", r"\Vert", r"\backslash",
              r"\uparrow", r"\downarrow", r"\updownarrow",
              r"\Uparrow", r"\Downarrow", r"\Updownarrow", ")", "|", "."):
        assert is_delimiter(d), d
    assert not is_delimiter(r"\lvertf")
    assert not is_delimiter(r"\Sigma")


def test_glued_delimiter_is_split_not_refused():
    r"""`\left\lvertf` is one undefined control sequence to TeX; repair it."""
    from pdfdrill.report_tex import renderable, split_glued_delimiter
    got = split_glued_delimiter(r"\left\lvertf(1)\right\rvert")
    assert got == r"\left\lvert f(1)\right\rvert"
    # and the repaired form is what renderable() hands back
    assert renderable(r"\left\lverte^{x}\right\rvert") == \
        r"\left\lvert e^{x}\right\rvert"


def test_a_real_delimiter_is_never_cut_down():
    r"""\rangle must not become \rangl + e."""
    from pdfdrill.report_tex import split_glued_delimiter
    for s in (r"\left\langle x\right\rangle", r"\left(x\right)",
              r"\left.\Sigma\right\lrcorner y"):
        assert split_glued_delimiter(s) == s


def test_mielke_eq0294_still_renders():
    r"""517's reference row: balanced, legal, and not this gate's business."""
    from pdfdrill.report_tex import renderable
    eq = (r"\left.\Sigma_{\alpha}=e_{\alpha} \downharpoonleft L-\left("
          r"e_{\alpha} \downharpoonleft D \Psi\right) \wedge \frac{\partial L}"
          r"{\partial D \Psi}-\left(e_{\alpha}\right\lrcorner \Psi\right) "
          r"\wedge \frac{\partial L}{\partial \Psi} .")
    assert renderable(eq)


def test_a_non_delimiter_after_left_is_refused():
    """Fires on no corpus row today; it is the list doing its stated job."""
    from pdfdrill.report_tex import renderable
    assert renderable(r"\left\Sigma x\right\Sigma") == ""


# ---------------------------------------------------------------- 634

def test_renderable_rewrites_boldsymbol_operatorname():
    r"""`\boldsymbol{\operatorname{X}}` is fatal under `bm`: "Improper
    alphabetic constant", then "Forbidden control sequence found while
    scanning use of \@savebox", which truncates the whole document rather
    than costing just this row. Measured: every one of ~100 remaining
    xelatex errors on fong-spivak-invitation and fong-spivak-seven-sketches
    was this exact shape. `\operatorname{\mathbf{X}}` renders identically and
    compiles clean.
    """
    from pdfdrill.report_tex import renderable
    out = renderable(r"\boldsymbol{\operatorname { R e l }}(S)")
    assert r"\operatorname{\mathbf{ R e l }}" in out
    assert r"\boldsymbol{\operatorname" not in out


def test_renderable_leaves_plain_boldsymbol_alone():
    from pdfdrill.report_tex import renderable
    assert renderable(r"\boldsymbol{x}") == r"\boldsymbol{x}"


# ---------------------------------------------------------------- 522

def test_latex_similarity_is_symmetric_on_long_strings():
    """difflib autojunk fires at 200 elements on the SECOND sequence only."""
    from pdfdrill.scoring import latex_similarity
    a = (r"\begin{array}{cccc} \lambda_1 - \lambda_2 = \alpha_1, & \lambda_1 - "
         r"\lambda_3 = 2\alpha_1 + 3\alpha_2, & \lambda_2 - \lambda_3 = "
         r"\alpha_1 + 3\alpha_2, \\ \lambda_1 = \alpha_1 + \alpha_2, & "
         r"\lambda_2 = \alpha_2, & -\lambda_3 = \alpha_1 + 2\alpha_2 \end{array}")
    b = (r"\begin{aligned} \lambda_{1}-\lambda_{2} & =\alpha_{1}, & "
         r"\lambda_{1}-\lambda_{3} & =2 \alpha_{1}+3 \alpha_{2}, & "
         r"\lambda_{2}-\lambda_{3} & =\alpha_{1}+3 \alpha_{2}, \\ \lambda_{1} "
         r"& =\alpha_{1}+\alpha_{2}, & \lambda_{2} & =\alpha_{2} \end{aligned}")
    ab, ba = latex_similarity(a, b), latex_similarity(b, a)
    assert abs(ab - ba) < 1e-9, (ab, ba)
    # and it is a real score, not the autojunk artefact near zero
    assert ab > 0.7, ab


def test_latex_similarity_identical_is_one():
    from pdfdrill.scoring import latex_similarity
    long = r"\alpha_{1}+\beta_{2}=\gamma_{3} \quad " * 20
    assert latex_similarity(long, long) == 1.0


# ---------------------------------------------------------------- 525

def test_task_dir_shape_and_library_default(tmp_path):
    from pdfdrill import taskout
    d = taskout.task_dir(tmp_path, 525)
    assert d == tmp_path / "out" / "525" and d.is_dir()
    # a file target resolves to its directory — measurements name the doc
    f = tmp_path / "x.pdf"; f.write_text("")
    assert taskout.task_dir(f, "525b") == tmp_path / "out" / "525b"


def test_task_dir_refuses_a_non_task_name(tmp_path):
    import pytest
    from pdfdrill import taskout
    for bad in ("", "scratch", "../etc", "5"):
        with pytest.raises(ValueError):
            taskout.task_dir(tmp_path, bad)


def test_saves_are_named_back_for_the_report(tmp_path):
    from pdfdrill import taskout
    taskout.save_script(tmp_path, 525, "print(1)\n")
    taskout.save_json(tmp_path, 525, "rows", {"n": 3})
    got = [p.name for p in taskout.paths(tmp_path, 525)]
    assert got == ["rows.json", "script.py"]
    assert "script.py" in taskout.report_lines(tmp_path, 525)
    assert "nothing inspectable" in taskout.report_lines(tmp_path, 999)


def test_taskout_survives_a_lone_surrogate(tmp_path):
    """504: a census that dies on one filename has an unknown hole."""
    from pdfdrill import taskout
    bad = "caf\udce8"                      # CP1252 byte, unpaired surrogate
    p = taskout.save_json(tmp_path, 527, "rows", {"doc": bad, "n": 1})
    assert p.is_file() and p.read_bytes()          # written, not raised
    q = taskout.save_text(tmp_path, 527, "note.txt", bad)
    assert q.is_file()


# ---------------------------------------------------------------- 529/530

def _lines_fixture(tmp_path):
    import json
    p = tmp_path / "d.lines.json"
    p.write_text(json.dumps({"pages": [{"lines": [
        {"type": "page_info", "text": r"arXiv:2010.14265v2 [stat.ML] $P$ 2021",
         "confidence": 0.2,
         "region": {"top_left_x": 0, "top_left_y": 0,
                    "width": 40, "height": 900}},
        {"type": "text", "text": r"we set $x^2$ here and $P$ again",
         "confidence": 0.91, "confidence_rate": 0.99,
         "region": {"top_left_x": 10, "top_left_y": 20,
                    "width": 300, "height": 40}},
        {"type": "math", "text": r"\alpha=\beta", "confidence": 0.5,
         "region": {"top_left_x": 1, "top_left_y": 2,
                    "width": 3, "height": 4}}]}]}))
    return p


def test_spans_are_in_document_order_and_math_lines_are_skipped(tmp_path):
    from pdfdrill import inlinectx
    spans = inlinectx.load_spans(_lines_fixture(tmp_path))
    assert [s["latex"] for s in spans] == ["P", "x^2", "P"]
    assert all(s["line_type"] != "math" for s in spans)


def test_first_occurrence_wins_and_it_is_an_equality_not_a_search(tmp_path):
    """535 — containment put `P` on a line about "the past"; order fixes it."""
    from pdfdrill import inlinectx
    spans = inlinectx.load_spans(_lines_fixture(tmp_path))
    first = inlinectx.first_occurrences(spans)
    # `P` occurs first in the page_info line and again in the prose line.
    # 699 — a running head is the page's own furniture and never hosts, so
    # the first HOSTABLE occurrence is the prose one. Before that decision
    # this asserted `page_info`; the rule it tests ("first occurrence wins,
    # by equality not by search") is unchanged, and `x^2` below still pins
    # it on a value that occurs once.
    assert first["P"]["line_type"] == "text"
    ctx = inlinectx.context_of(first["x^2"])
    assert ctx["page"] == 1 and ctx["confidence"] == 0.91
    assert (ctx["top_left_x"], ctx["width"]) == (10, 300)


def test_a_value_with_no_span_yields_no_context(tmp_path):
    """Absence of a host is not evidence of a confident one."""
    from pdfdrill import inlinectx
    spans = inlinectx.load_spans(_lines_fixture(tmp_path))
    first = inlinectx.first_occurrences(spans)
    assert inlinectx.context_of(first.get(r"\square")) == {}
    assert inlinectx.attach([r"\square"], _lines_fixture(tmp_path)) == {r"\square": {}}


# ---------------------------------------------------------------- 531

def test_every_katex_generator_carries_the_caveat():
    """One text, one place — and it must reach each emitted page.

    `docinspect` is NOT in this list (owner, 2026-10-29: "2 warnings are
    spending valuable area of my screen"). It is not an exception made to save
    space: the caveat's own first clause is "the rendered column is KaTeX", and
    the inspector has no rendered column — it is the document, with a detail
    pane. What the inspector says about KaTeX it says by measurement, in
    `katexAudit`, over its own formulas with its own renderer, and only when
    there is something to say. The pages below each put a KaTeX render BESIDE
    another reading in a column a reader compares, which is the judgement the
    caveat exists to qualify.
    """
    import pathlib
    from docops.katex_notice import KATEX_WARNING_HTML
    root = pathlib.Path(__file__).resolve().parent.parent
    for rel in ("src/docops/projectors/formula_report.py",
                "src/docops/projectors/comparison_html.py",
                "src/docops/projectors/distill_reader.py",
                "tools/corrections439.py"):
        src = (root / rel).read_text()
        assert "KATEX_WARNING_HTML" in src, rel
    # the text names the three measured numbers, so it cannot drift into
    # a vague caution
    for n in ("327", "10 documents", "11,088"):
        assert n in KATEX_WARNING_HTML, n


# ---------------------------------------------------------------- 543

def test_inspect_writes_only_paths_that_exist_and_are_non_empty(tmp_path):
    from pdfdrill import taskout
    good = tmp_path / "B.pdf"; good.write_bytes(b"%PDF-1.4\n")
    empty = tmp_path / "empty.pdf"; empty.write_bytes(b"")
    missing = tmp_path / "gone.pdf"
    r = taskout.inspect_list(tmp_path, 543, [
        (good, "B, 10 pages"), (empty, "an empty build"), (missing, "never built")])
    body = pathlib_read(r["path"])
    assert body.splitlines() == [str(good.resolve())]
    assert len(r["failed"]) == 2
    assert "is a promise" in taskout.inspect_report(r)
    # the reason is NOT in the file — drillui reads it
    assert "10 pages" not in body
    assert "10 pages" in taskout.inspect_report(r)


def pathlib_read(p):
    import pathlib
    return pathlib.Path(p).read_text()


def test_inspect_names_paths_drillui_cannot_open(tmp_path):
    """Half this library's folders have spaces in their names."""
    from pdfdrill import taskout
    d = tmp_path / "Geometric, Algebraic Methods"; d.mkdir()
    f = d / "B.pdf"; f.write_bytes(b"%PDF-1.4\n")
    r = taskout.inspect_list(tmp_path, 543, [(f, "B")])
    assert r["whitespace"] == [str(f.resolve())]
    assert "splits on whitespace" in taskout.inspect_report(r)


# ---------------------------------------------------------------- 550

def test_fo_tiddlers_carry_the_host_line_and_say_so(tmp_path):
    """The poorest row in the projection gains a page, a confidence and a
    region — and names whose confidence it is."""
    import json
    from docops.projectors.tiddlywiki import TiddlyWikiProjector  # noqa: F401
    from pdfdrill import inlinectx
    lines = tmp_path / "d.lines.json"
    lines.write_text(json.dumps({"pages": [{"lines": [
        {"type": "text", "text": r"we set $x^2$ here", "confidence": 0.91,
         "confidence_rate": 0.99,
         "region": {"top_left_x": 10, "top_left_y": 20,
                    "width": 300, "height": 40}}]}]}))
    first = inlinectx.first_occurrences(inlinectx.load_spans(lines))
    ctx = inlinectx.context_of(first.get("x^2"))
    # the fields the projector copies onto the tiddler
    assert ctx["page"] == 1
    assert ctx["confidence"] == 0.91
    assert (ctx["top_left_x"], ctx["width"], ctx["height"]) == (10, 300, 40)


def test_an_fo_row_is_never_flagged_or_doubted_by_a_line_confidence():
    """A line's confidence must not push an inline formula into a findings
    class that means the FORMULA was measured. FO rows carry no ink."""
    from pdfdrill.report_tex import INK_AGREES, INK_FLAGS
    code = ""                      # what an FO row's ink code is
    assert code[:1] not in INK_AGREES
    assert code[:1] not in INK_FLAGS


# ---------------------------------------------------------------- 551

def test_a_findings_build_describes_its_own_longtables(tmp_path):
    """551 — every append to tables_manifest sat inside `if not findings:`,
    so all 21 findings builds wrote report.tables.json EMPTY. inkmeasure
    reads it to segment the report and raises MeasureRefused without it."""
    import json
    from pdfdrill.report_tex import build_report, TABLES_MANIFEST
    tiddlers = [
        {"title": "k_EQ0001", "latex": r"x=1", "page": "1", "type": "equation",
         "confidence": "0.02"},
        {"title": "k_EQ0002", "latex": r"\zzz{", "page": "2", "type": "equation"},
    ]
    tp = tmp_path / "k.tiddlers.json"
    tp.write_text(json.dumps(tiddlers))
    build_report(tp, findings=True, formulas="none")
    man = json.loads((tmp_path / TABLES_MANIFEST).read_text())
    caps = [t["caption"] for t in man["tables"]]
    # the row that does not render is Unresolved, and the manifest says so
    assert "Unresolved" in caps, man
    for t in man["tables"]:
        assert t["rows"] == len(t["identifiers"]) and t["rows"] > 0


# ---------------------------------------------------------------- 563

def test_role_is_anchored_not_a_substring():
    """`Index Theorems` is body and `Literatur` inside prose is body."""
    from pdfdrill.regionrole import role_of_heading, BODY, TOC, BIBLIOGRAPHY, INDEX
    assert role_of_heading("References") == BIBLIOGRAPHY
    assert role_of_heading("5 Bibliography") == BIBLIOGRAPHY
    assert role_of_heading("Literaturverzeichnis") == BIBLIOGRAPHY
    assert role_of_heading("Inhaltsverzeichnis") == TOC
    assert role_of_heading("Stichwortverzeichnis") == INDEX
    # the two that must NOT match
    assert role_of_heading("Index Theorems") == BODY
    assert role_of_heading("die betreffende Literatur als Metapher") == BODY
    assert role_of_heading("Introduction") == BODY


def test_a_heading_ends_the_previous_region(tmp_path):
    """A region runs to the NEXT heading, not to the end of the document."""
    import json
    from pdfdrill import regionrole as rr
    p = tmp_path / "d.lines.json"
    p.write_text(json.dumps({"pages": [{"lines": [
        {"type": "text", "text": "prose"},
        {"type": "section_header", "text": "References"},
        {"type": "text", "text": "a citation"},
        {"type": "section_header", "text": "Appendix A"},
        {"type": "text", "text": "prose again"}]}]}))
    roles = [r[3] for r in rr.roles_for(p)]
    assert roles == [rr.BODY, rr.BIBLIOGRAPHY, rr.BIBLIOGRAPHY,
                     rr.BODY, rr.BODY]


def test_page_info_is_never_a_heading(tmp_path):
    """The one German structural word in this library sits in a running
    header on a page that is not the table of contents."""
    import json
    from pdfdrill import regionrole as rr
    p = tmp_path / "d.lines.json"
    p.write_text(json.dumps({"pages": [{"lines": [
        {"type": "page_info", "text": "Inhaltsverzeichnis"},
        {"type": "text", "text": "body prose"}]}]}))
    assert [r[3] for r in rr.roles_for(p)] == [rr.BODY, rr.BODY]


def test_the_german_branch_on_a_real_document(tmp_path):
    """WDorg4's shape: the TOC's own entry naming the bibliography must not
    open one, and the running header must not open a TOC."""
    import json
    from pdfdrill import regionrole as rr
    p = tmp_path / "d.lines.json"
    p.write_text(json.dumps({"pages": [{"lines": [
        {"type": "section_header", "text": "INHALTSVERZEICHNIS"},
        {"type": "page_info", "text": "Inhaltsverzeichnis"},
        {"type": "table_of_contents_item", "text": "Literaturverzeichnis"},
        {"type": "section_header", "text": "KAPITEL I"},
        {"type": "text", "text": "prose"},
        {"type": "section_header", "text": "LITERATURVERZEICHNIS"},
        {"type": "text", "text": "a citation"}]}]}))
    roles = [r[3] for r in rr.roles_for(p)]
    assert roles == [rr.TOC, rr.TOC, rr.TOC,
                     rr.BODY, rr.BODY,
                     rr.BIBLIOGRAPHY, rr.BIBLIOGRAPHY], roles


def test_table_open_heads_default_unchanged_and_overridable():
    """table_open's own six-column header is still 'Scan image' by default
    (every existing report stays byte-identical); an explicit `heads` lets a
    caller (pdfdrill.reports.tex) supply its own column names instead of
    forking the function."""
    default = table_open("x", (1, 2, 3, 4, 5, 6))
    assert "Scan image" in default

    from pdfdrill.reports import COLUMNS
    overridden = table_open("x", (1, 2, 3, 4, 5, 6), heads=COLUMNS)
    assert "\\textbf{Image}" in overridden
    assert "Scan image" not in overridden


def test_underscore_inside_text_is_escaped():
    r"""754 — MathPix transcribes an identifier verbatim into text mode:

        y_{t, \text { est }}^{\text {gb_imp }}

    `_` is a maths-mode operator; in text mode it is "Missing $ inserted".
    Measured: `$\text{gb_imp}$` gives 40 errors, `$\text{gb\_imp}$` none.
    wzlxjtu-067's second equation is one, and it is why that cell showed its
    source instead of the mathematics.
    """
    from pdfdrill.report_tex import display_safe
    assert display_safe(r"x^{\text {gb_imp }}") == r"x^{\text {gb\_imp }}"


def test_a_real_subscript_is_left_alone():
    """`\\mathrm` is maths mode: `x_1` there is a subscript, not an error."""
    from pdfdrill.report_tex import display_safe
    assert display_safe(r"\mathrm{x_1}") == r"\mathrm{x_1}"
    assert display_safe(r"a_{1} + b_{2}") == r"a_{1} + b_{2}"


def test_every_text_group_on_the_line_is_escaped():
    from pdfdrill.report_tex import _escape_text_underscore
    assert (_escape_text_underscore(r"\text{a_b} + \text{c_d}")
            == r"\text{a\_b} + \text{c\_d}")


def test_an_unbalanced_text_group_is_left_to_the_gate():
    """Rewriting inside a group whose brace never closes would corrupt the
    rest of the line; the delimiter checks below refuse it anyway."""
    from pdfdrill.report_tex import _escape_text_underscore
    assert _escape_text_underscore(r"\text{a_b") == r"\text{a_b"


# --- the fixpoint demotes a row for ITS OWN fault, not for collateral -------

def _log(*blocks):
    """A TeX log: each block is (message, source_line, context_lines)."""
    out = ["This is XeTeX, Version 3.141592653"]
    for msg, ln, ctx in blocks:
        out.append(msg)
        out.extend(ctx)
        out.append("l.%d \\emph{x} & $\\displaystyle y$" % ln)
        out.append("                 ")
        out.append("")
    out.append("Output written on t.pdf (3 pages, 1234 bytes).")
    return "\n".join(out)


def test_only_a_genuine_fault_demotes_its_row():
    r"""MEASURED ON vol35, one xelatex pass over a clean table: 14,936
    errors, of which 14,828 are `Misplaced alignment tab character &` and
    `Misplaced \noalign` — TeX complaining about every later `&` and
    `\hline` because ONE row already broke the alignment. Only 108 errors,
    on 31 distinct lines, are faults of the row they name.

    The loop harvested every `^l\.(\d+)` in the log regardless of which
    error printed it, so it demoted 2,814 lines to repair 31: vol35 lost
    2,359 rows, about 2,328 of them correct equations. The collateral says
    nothing about the row it is reported on.
    """
    from pdfdrill.report_tex import _fault_lines
    text = _log(
        ("! Package amsmath Error: \\tag not allowed here.", 315, []),
        ("! Misplaced alignment tab character &.", 316, ["<recently read> &"]),
        ("! Misplaced \\noalign.", 317, ["<recently read> \\noalign"]),
        ("! Misplaced alignment tab character &.", 318, []),
        ("! You can't use `\\eqno' in math mode.", 1811, []),
    )
    assert _fault_lines(text) == {315, 1811}


def test_a_log_of_pure_collateral_demotes_nothing():
    """So the loop stops instead of demoting the whole table — the collateral
    is a consequence of a row already demoted, and demoting more cannot
    remove it."""
    from pdfdrill.report_tex import _fault_lines
    text = _log(("! Misplaced alignment tab character &.", 500, []),
                ("! Misplaced \\noalign.", 501, []))
    assert _fault_lines(text) == set()


def test_an_extra_alignment_tab_is_the_rows_own_fault():
    r"""It LOOKS like alignment collateral and is not. Demoting vol35's 31
    genuine faults removed all 12,342 `Misplaced alignment tab` and all
    2,471 `Misplaced \noalign` in one pass, and left all 15 `Extra alignment
    tab has been changed to \cr` exactly where they were: a row with one `&`
    too many for the table's columns. Treating it as collateral left 15
    errors in the document that no further pass could ever clear."""
    from pdfdrill.report_tex import _fault_lines
    text = _log(("! Extra alignment tab has been changed to \\cr.", 777, []))
    assert _fault_lines(text) == {777}


def test_a_wrapped_source_line_is_not_an_error():
    r"""884's other half. TeX wraps its log at 79 columns, so a row carrying
    a factorial can put the `!` of `(n+1)!` at the start of the next log
    line. Eight volumes were reported with 1-2 errors that way and have
    none; here it would also demote an innocent row."""
    from pdfdrill.report_tex import _fault_lines
    wrapped = "x" * 79                       # exactly the wrap width
    text = "\n".join([
        "This is XeTeX",
        wrapped,
        "! = \\sqrt{2\\pi x} \\left(\\frac{x}{e}\\right)^{",
        "l.4242 a & b",
        "",
        "! Missing $ inserted.",
        "l.99 c & d",
        "",
    ])
    assert _fault_lines(text) == {99}
