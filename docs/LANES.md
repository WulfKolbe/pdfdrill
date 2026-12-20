# The lane contract

Which reading a document gets, decided once, in one pure function, and reported
in the same words by `route`, `drill` and `doctor`.

The decision lives in **`src/pdfdrill/ocr_router.py:choose_route`**. It is pure:
it reads no file and makes no call. Everything it needs is passed in, which is
why `PDFDRILL_SANDBOX=1` can ask a keyed machine what the keyless one will do
and get a true answer.

```
pdfdrill route <pdf>                  # the lane, and why
pdfdrill route <pdf> --run            # …and run it
PDFDRILL_SANDBOX=1 pdfdrill route <pdf>   # the answer the fresh sandbox gives
pdfdrill drill <pdf>                  # the whole way, by this contract, to an inspect.html
```

## Five lanes, in a fixed order

The order **is** the contract. A lane is taken only because every cheaper one
above it is unavailable, so the same document always gets the same answer and
the answer never depends on who asked.

| # | lane | when | cost | command |
|---|---|---|---|---|
| 1 | `born_digital` | the PDF carries its **own** text layer, and is not a scan with somebody's OCR underlaid | free | `pdfdrill model` |
| 2 | `source` | no text layer, but an arXiv e-print — the author's LaTeX | free | `pdfdrill model` |
| 3 | `gemma` | a scan, and a **local Ollama host** answers | free | `pdfdrill gemmaocr` |
| 3 | `gemma` | a scan, no local host, and `MAKORA_API_KEY` / `NOVITA_API_KEY` | **metered** | `pdfdrill gemmaocr` |
| 3b | `glyphscan` | a scan, and **GLYPHDRILL3 declared** — its words from the pixels, with the document's own dictionary (five pages read once, by lane 3 or by MathPix) | free | `pdfdrill glyphscan` |
| 4 | `mathpix` | a scan, no local host, no Makora key, `MATHPIX_APP_ID/KEY` | **paid** | `pdfdrill mathpix` |
| 5 | `geometry` | a scan, no local host, no GLYPHDRILL3 and **no reading key at all** — the sandbox's default | free | `pdfdrill gemmaocr --geometry-only` |
| — | `geometry`, `cost="none"` | …and no NumPy, so the lane's ink half cannot run: **this install has no lane for this document** | — | `pip install numpy` (a base dep), or a key |

1. **`born_digital`** wins at any page count: a text layer beats a page count.
   The glyphs are the author's, with their coordinates. On an arXiv document the
   author's LaTeX merges into it, so this lane gives geometry **and** gold math.
2. **`source`** is gold structure and gold math with no page geometry of its
   own; `geometry --layout` supplies the boxes (see below).
3. **`gemma`** is ONE lane on TWO hosts of the same model, and the cost is the
   host's. A **local Ollama host** (`ollama_host` in `pdfdrill config`, or
   `PDFDRILL_OLLAMA_HOST`; `pdfdrill doctor` says whether it answers) reads for
   nothing: no key, no account, nothing metered, no budget to refuse against.
   That is the free half of this lane, and it is why a keyless install is no
   longer confined to lane 5 for a scan's WORDS. Failing that, the same reader
   on Makora/Novita is metered at a measured **0.000718 EUR per printed page**
   (390 pages, 1,711,193 tokens, 0.28 EUR), refused against
   `PDFDRILL_OCR_BUDGET_EUR` before the first call. Same command, same reader,
   same artefact (`source: gemma4-ink-yolo`); `route` says which host served it
   and what it cost, and on a free route no price is printed at all.
   A local host is **not** a key, so it is not in `keys_present()`: it is a
   TOOL, reported with poppler and the layout detector, and `PDFDRILL_SANDBOX=1`
   answers as if it were absent.
4. **`mathpix`** is the richest reading there is. It is lane 4 and not lane 3
   because `gemmaocr` measured **88 % of its boxes on penev_A at about a
   fortieth of the price**.
3b. **`glyphscan`** is the lane that did not exist: a scan's WORDS for nothing,
   on the CPU, at about one page per second (measured 0.8 s/page), which is the
   loop's own budget — "one page per second, no GPU, 8 GB, free of charge".
   GLYPHDRILL3's compiled-in fonts read no scan, so the document is read with
   ITS OWN DICTIONARY, learned once from five of its pages read by any reader:
   ours on a local host (free), a MathPix reading of those pages dropped into
   the sidecar, or the owner's own. `gd3-learn` has its own gate on that
   dictionary — label rate 0.40, leave-one-page-out 0.85 — and a document
   whose labels are too weak is read with the compiled-in fonts instead, which
   on a scan means boxes and no words. What the dictionary is worth, measured
   on one page of a board scan: 0 of 44 lines carry text without it, 42 of 44
   with it. It is 3b and not 3 because the five pages have to come from
   somewhere, and it is above `mathpix` because free comes before paid. It
   needs the tree: declared (`PDFDRILL_GLYPHDRILL3`, `glyphdrill3` on PATH, or
   `glyphdrill3_home` in `~/.config/pdfdrill/config.json`), else a BUILT
   `~/GLYPHDRILL3` beside it (2026-12-20; until then there was no default path,
   for the reason given under lane 3). The sibling is named on stderr and in
   the reading's `gd3.home` / `gd3.found_by`, so which tree read a page is
   never an accident nobody can see.

   **`choose_route` DOES NOT PICK IT YET, and that is deliberate.** For a scan
   with a local host, lane 3 and lane 3b are both free and they are not the
   same reading: lane 3 types maths, tables and figures through the layout
   detector and spends minutes a page; 3b reads prose at 0.8 s/page and types
   what `gd3` types. Which of them a scan should get is what the board's six
   scan rows answer, so `glyphscan` is a NAMED COMMAND until those rows exist
   — a named command is an instruction, the rule `mathpix` already follows —
   and the router keeps saying `gemma`.
5. **`geometry`** reads no words. The detector is offline and free, so the
   page's *structure* can still be had — typed boxes, a page map — and saying
   what is missing beats refusing the document.

**OCR is the last resort, not the first.** Lanes 3–5 are reached only when the
document has neither a text layer of its own nor an author's source.

### The lane says what to BUY, not whether to read what is already there

A lane answers one question: which reading do we *acquire* for this document.
It does not answer whether to use characters the file already contains, and
conflating the two cost three board pages their reading.

A scan with somebody's OCR underlaid is a **scan** — lane 1 excludes it on
purpose, and `route` may never call it born-digital (two sessions lost a
morning on 2026-11-02 to `route` denying a layer that `size` reported). But
its characters are in the file, and `glyphlines` reads them with no key, no
network call and nothing to pay. Measured over the 30 board73 extracts
(T-0153 #1, by the pdf2mmd2 session on `e33b01a9`): on the three such pages
the board's `ours` read **5,652–7,538 characters a page** at a scan score of
0.48–0.59, while `pdfdrill drill` wrote geometry only and ended
`NOT REACHED — text: no reading`.

So the decision carries the fact (`RouteDecision.underlay`) and one pure
function names the consequence:

    ocr_router.free_reading_for(decision) -> "glyphlines" | None

`glyphlines` for `born_digital`, and for **any underlay, whatever lane the
document took**. `None` for everything else, and each `None` is a separate
rule: nothing to read on a textless scan (inventing words there is the defect
this contract exists to prevent); no lane at all when `cost="none"`; no glyphs
on the `source` lane; and a reading that was already **bought** is never
replaced by a free one (`planner.reading_producer`, in the caller).

**The lane's existence buys nothing.** The first version of this keyed the
free reading to `lane == "geometry"`, and the three board pages passed their
acceptance run byte-identical — under `PDFDRILL_SANDBOX=1`, which answers as
the *keyless* install. Asked with the real environment of the machine it was
written on, where `MAKORA_API_KEY` is set, all three route to `gemma` and the
free reading would not have run at all. `drill` never spends, so keying it to
the lane leaves the layer unread on exactly the machines that have keys. A
sandbox pass is not a pass on the install the user has.

So on a metered or paid lane with an underlay, `drill` reads the layer, names
the lane it did not run with its exact command, and takes its exit code **from
the verdict** — not `EXIT_LANE_NOT_RUN` (3), whose own sentence is "this
document has no reading and no inspect.html". It has both. The keyed and the
keyless machine then give the same answer on the same document, which is the
invariant worth having.

It is EITHER/OR, not both: there is one `lines.json` per document and the lane
that runs last owns it (`gemma_reader.expected_outputs`), so on an underlay
scan `drill` reads the layer and does **not** also run
`gemmaocr --geometry-only`. The structure is not lost — phase 4 runs
`geometry` on every reading and escalates to `geometry --layout` exactly where
the text match cannot place the objects, which is this document's case.

## There is no OCR engine any more

tesseract is gone from the distribution: `bootstrap.sh` does not install it,
`doctor` does not look for it, and no command runs it. The verb `pdfdrill ocr`
survives as a POINTER — it names the lane this document gets and the command
that replaced it — because three CLI sessions and three chat sessions know the
name, and `Unknown command` is a worse answer than the contract.

Two measurements retired it. `gemmaocr` reads a scan's words at 0.000718 EUR
per printed page with 88% of MathPix's boxes; `gemmaocr --geometry-only` gets
the page's shape for nothing. Against that, the keyless engine lane cost a
render plus a recognition pass per page and produced text that was unusable for
mathematics *by its own docstring* — its equation lines carried garbled glyphs
in the `latex` prop, which is exactly the failure `_has_usable_math` had to be
written to catch.

### Where a word box comes from now

Seven features wanted word geometry and every one of them got it by rendering
the page and running tesseract: `tsv`, `elements`, `continuity`, `ordered`,
`autosegment`, `fontid`, and `model`'s own fallback. That made an OCR engine a
*dependency of measurement* rather than a reading lane, and on a scan they all
produced words nobody chose to buy. `src/pdfdrill/word_boxes.py` replaced it
with three answers and no fourth:

| source | gives | who takes it |
|---|---|---|
| the PDF's own text layer (`pdftotext -tsv`) | word boxes **with their text**, in points | `tsv`, `elements`, `continuity` |
| the page's own ink (connected components, split at the inter-word gap) | word boxes with **no text**, in render pixels | `fontid` (it wanted the pixels, never the words) |
| nothing | the lane that would change that, in `route`'s words | everything else |

A reading bought from a provider is deliberately NOT a source: `gemmaocr` and
`mathpix` both emit LINE boxes, and a line box offered where a word box is
expected is a wrong measurement rather than a missing one. `ordered` and
`autosegment` take per-page TEXT from whatever reading is already on disk,
which is a different thing and allowed.

The inter-word gap is 0.35 of the row's median glyph height, measured on
2402.13444v1 — born digital, so its own text layer is the ground truth for both
a word's count and its extent. Ink words matched the text layer's 5,264 word
boxes at IoU ≥ 0.5 in 82.9% of cases (mean IoU 0.786, count ratio 0.951); 0.30
splits too many, 0.60 fuses too many. The 17% that never match are mostly the
inline formulas of a math paper, where "one word" is not a thing the ink can
know.

### What was lost with it, honestly

- **`continuity`, `elements`, `ordered` and `autosegment` on a SCAN.** They need
  a word with its text, which no free lane reads off a scan. They work on a
  born-digital document, and on a scan they name the lane instead of inventing
  words.
- **Cardinal page orientation in `scandrill`.** tesseract OSD could tell 0 from
  180; the ink cannot — upside-down text makes rows of exactly the same shape.
  `Tools.detect_orientation` now proves only that a page is a quarter-turn out,
  and `measure_orientation` records that as a WARNING and rotates nothing,
  because a quarter-turn guessed the wrong way leaves the text upside down.
- **The OCR text-layer graft in `scandrill` (`scan --ocr`).** It is refused, not
  removed quietly: a text layer on a scan makes `route` read it as born-digital
  and send it to the text-layer lane instead of one that can read it — the
  misroute this contract exists to prevent. The *detection* of an old grafted
  layer stays, because PDFs built when it existed are on disk.
- **Two passes inside the retired engine**: the text-layer merge (use `linescmp`
  to compare two readings) and the barcode pass (`pdfdrill qr` decodes every
  symbology with the same zxing-cpp engine, standalone).

## What the previous version got wrong

Two things, both now fixed, both worth keeping written down because each looked
reasonable when it was written:

- **MathPix stood above the free source lane.** `model` called `cmd_mathpix`
  whenever a key was present and no `lines.json` existed, which made `model` a
  paid command reachable from about forty places that do not say so. It bought
  9 pages of arXiv 2402.13444v1 during a session whose whole purpose was to
  measure the free lanes. The project's own rule — a paid layer is DECLARED in
  a chain and never auto-run — had been written for `--ensure` and did not
  reach one level down. `model` now names the paid lane and does not run it;
  `model --mathpix` is the explicit opt-in.
- **The scan lanes split on page count**: "≤ 20 pages → Gemma, > 20 → MathPix".
  That threshold was set when the only alternative to MathPix was a 50 s/page
  vision call, and it was left standing after `gemmaocr` made the large book
  the *cheap* case. Page count no longer selects a lane.

## The OCR path used for nothing but geometry

A reading has two halves and only one of them costs money. The words come from
a model; the **shape** — where the lines are, which is a formula, which is a
running head, which is a figure — comes from the page's own ink and from a
detector that runs offline. The second half is available on a document that
will never be OCR'd, and on an install with no key at all.

Three places this is already used:

### 1. `geometry --layout` — boxes for a model built from something else

A model built from the author's LaTeX knows what every object **is** and has
never seen a rendered page. `merge_page_geometry` joins the two by matching an
object's opening words against the page's text, which works for prose and
cannot work for anything whose printed form is not its text: an inline
formula's text is `ax^2+bx+c = 0` and the page carries a picture of it.

`src/pdfdrill/layoutgeom.py` gives those objects the detector's boxes, by a
**monotone walk between the objects the text match did place**. Each unboxed
object may only take a box of its own class lying between its neighbours'
anchors, and each box is taken once — the same discipline
`gemma_reader.align_anchored` uses on the ink, for the same reason: a single
monotone pass accumulates its errors and an anchor is what stops one wrong box
from shifting every box below it. Where the window holds no box of the right
class, **the object keeps none**: a wrong box cannot be detected downstream.

Measured on arXiv 2402.13444v1 (9 pages, keyless, cold):

| | elements | with no box |
|---|---|---|
| `drill` as it was (source model, no geometry) | 131 | **131** |
| + `merge_page_geometry` (the text match) | 131 | 54 |
| + `raw_text` consulted, so `.bbl` entries are matched | 131 | 29 |
| + `geometry --layout` | 131 | **8** |

0 boxes outside their page frame, 0 zero-area, furthest edge 0.949.

### The lane has two halves, and the detector is only one of them

The ink finds the lines; the DETECTOR types them. On an install with no
`PDFDRILL_YOLO_PYTHON` — which is what a plain sandbox is — the lane still runs
on NumPy alone: hilbert10 gave **355 boxed lines in 6.6 s** against 328 typed
lines in 39.3 s, so the untyped half is real and about six times faster. What it
loses is the type: every line comes out `text`, and a figure arrives as its ink
rows rather than as one object, so `geometry --layout` can no longer box a
Formula or a Table by class.

`route` says which half you have, and `cost="none"` is reserved for the install
where the INK cannot be had — no NumPy — whatever the detector can do. The first
version of this branch announced "there is no free lane on this install" and
`drill` then produced those 355 lines anyway — a decision function that is wrong
about its own install is worse than one that is coarse.

**And the check was in the wrong place, which is the same error mirrored.** It
asked about NumPy only inside the no-detector branch, so an install WITH the
detector and WITHOUT NumPy was told `[free]` and promised "a box and a type on
every line". The detector is a SEPARATE interpreter (`PDFDRILL_YOLO_PYTHON`), so
that combination is ordinary, not exotic. Measured on hilbert1902 in a
numpy-free venv: `route` said `[free]`, `drill` rendered ten page images
(8.58 MB) and then died in the ink, exit 0, no `lines.json`. The halves are not
symmetric — **no detector is a weaker lane; no ink is no lane** — so the ink is
asked first, for both branches.

### `drill`'s exit status

| status | meaning |
|---|---|
| `0` | a reading was made (or was already on disk) |
| `3` | a lane was **reported and not run** — `EXIT_LANE_NOT_RUN` |

Both halves of `3` are the same fact: `drill` promises "ends with an inspect.html
you can open", and there is none. Either the install cannot run the lane (no
NumPy, so no free lane for a scan) or the lane costs money and `drill` never
spends. The owner's decision, 2026-10-21, after the alternative — 0 for the paid
case, 3 for the broken one — was considered and rejected: a caller then has to
parse prose to learn whether it got a reading. Everything before the lane still
ran, and the message is unchanged; only the status is new.

`cost="none"` on the geometry lane therefore means *this is the lane that would
read the document, and this install cannot run it.* `drill` NAMES it and runs
nothing, exactly as it does for a paid lane, and `gemmaocr --geometry-only`
refuses before the rasterizer rather than after
(`tests/test_no_lane_means_no_work.py`). `doctor` says the same thing in the
same words, and its closing summary no longer claims "every route is available"
off the apt-package list.

### 2. `gemmaocr --geometry-only` — the keyless install's scan lane

Splits the sheets, detects the layout, and writes a `lines.json` in which every
line has a box and a **type** and no text: the ink gives the rows, the detector
gives each row its type, and a figure or a table is one object rather than the
sixty ink rows its strokes form. Free, offline, and it refuses to overwrite a
reading that was paid for.

Measured on 3 sheets of penev_A: **12 printed pages, 273 typed boxed lines,
0.0000 EUR.**

`model` is **not** its consumer — a model keeps what has prose, and 273 boxless
words come out as ten empty Paragraphs. Its consumers are `linescmp` (score the
geometry against a reading), `geometry --layout`, and the detector cache, which
makes the metered read cheaper when a key arrives.

### 3. The display anchors inside `gemmaocr`

Already shipped: the detector's display boxes anchor the ink alignment, which
took display formulas from 5 of 116 to 110 of 116 on penev_A.

### Further ideas, not built

- **Type the born-digital lane's lines.** `chars_to_lines` emits `text` for
  nearly everything; the detector's class for the box a line sits in would give
  a born-digital document MathPix-grade line types for free. That is the
  geometry-only lane's `_type_for_row` applied to glyph rows instead of ink
  rows, so most of it exists.
- **Grid detection for tables.** collatz14 has 522 non-empty cells with no
  boxes. The detector's `table` box plus the drawn rules (`inkmeasure` at 800
  dpi) would bound them without a reading.
- **A geometry-only reading as a CHECK on a bought one.** Both are boxes over
  the same page; `linescmp` already scores one against the other, so a page
  whose paid reading disagrees with the free geometry is a page to look at.
- **The table of contents.** The remaining gap on penev_A: 49 of 79
  `table_of_contents_row`. Neither reader *types* a contents list, so this is
  geometry on two sheets — a leader-dot run is a measurable thing and nothing
  looks for it.

## Simulating the sandbox

The work ships to an install with no keys; the machine it is built on has
seven, so every lane decision is a different decision on the two machines.

```
PDFDRILL_SANDBOX=1 pdfdrill doctor      # says it is answering as a keyless install
PDFDRILL_SANDBOX=1 pdfdrill route <pdf>
PDFDRILL_SANDBOX=1 pdfdrill drill <pdf>
```

Under `PDFDRILL_SANDBOX=1` every name in `env.CREDENTIAL_NAMES` answers empty
and `.env` is never read. Nothing else changes: the same code runs, it is simply
told the truth about a different install. `PDFDRILL_OCR_BUDGET_EUR` keeps
working — a budget of nothing is not the same as no budget.
