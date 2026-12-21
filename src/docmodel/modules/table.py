"""
TableProcessor (procOrder 4).

Tables are line type='table' with children_ids pointing to rows/cells.
We create a Table DocObject with TableRow and TableCell children, all linked
back to their source line anchors.

The TS version also stripped table lines from the document; we preserve the
source stream and just emit objects on top.
"""
from __future__ import annotations

from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization
from ._captions import TABLE_KINDS, adjacent_label_caption, parse_caption


_TABLE_TYPES = {"table"}
_ROW_TYPES = {"table_row"}
# table_spanning_cell carries the layout structure (a header covering N
# columns / a row-group label covering N rows); it was missing here, which
# silently dropped every spanning cell from the model.
# 259 — `table_split_cell` is the fourth cell type: a \backslashbox /
# \slashbox diagonal header ("\backslashbox{Publication Type}{Language}"),
# 10 lines in 7 documents. It was named in the type contract as a GAP and
# belonged here all along; without it the corner cell of a cross-tabulation
# is dropped and the table reads as if it had no row/column heading.
_CELL_TYPES = {"simple_cell", "complex_cell", "table_spanning_cell",
               "table_split_cell"}
# MathPix per-cell grid coordinates, kept verbatim on the collected child.
_CELL_COORD_KEYS = ("cell_row", "cell_column", "cell_row_span", "cell_col_span",
                    "region")


def _stated_caption(payload: dict, by_id: dict) -> str:
    r"""The caption the READER named, via `caption_id`, or "".

    819c — pdf2mmd's `_add_table_containers` names a table's caption outright
    ("`caption_id` rather than nesting the caption as a child, because a caption
    is printed ABOVE the table in most styles and BELOW in others, and a tree
    that makes it a child has to pick one"). That is a MEASUREMENT, not an
    adjacency guess, so it outranks `adjacent_label_caption` wherever it exists
    — and it was ignored: the pdf2mmd lane produced 0 captions and 0 `\label`
    on four papers whose lines.json states one per table.

    MathPix has no equivalent field, so this simply does not fire there and the
    adjacency rule stays the only route for it.
    """
    cid = payload.get("caption_id")
    if not cid:
        return ""
    cap = by_id.get(cid) or {}
    return str(cap.get("text") or cap.get("text_display") or "").strip()


class TableProcessor(BaseModule):
    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        by_id = self.build_line_index(doc)
        anchor_by_id = self.build_anchor_index(doc)
        items: list[dict[str, Any]] = []

        for anchor in stream.anchors:
            payload = stream.payload[anchor]
            if payload.get("type") not in _TABLE_TYPES:
                continue
            children = self._collect_children(payload, by_id, anchor_by_id)
            items.append({
                "anchor": anchor,
                "page": payload.get("_page"),
                "line_id": payload.get("id"),
                "children": children,
                # The table's own MathPix region (top_left_x/y/width/height) — so
                # the Table object is region-addressable like an Equation.
                "region": payload.get("region"),
                # MathPix's own linearised table LaTeX (`\begin{tabular}…`) — the
                # matchable form a source tabular overlays onto (SequenceMatcher).
                "mathpix_text": payload.get("text"),
                # T-0214: the author's tabular `mergesource` found set in this
                # table's box, macros expanded, and the crop of it cut from the
                # author's compile (a path beside the PDF).
                "latex_tabular": payload.get("latex_tabular"),
                "crop": payload.get("crop"),
                "raw_text": "\n".join(c["text"] for c in children if c["text"]),
                # 819b — THE CAPTION, so the table can carry a `\label`.
                #
                # This module had no caption handling at all: only 196 of 7,765
                # Table objects carried one, so almost no table could be
                # `\ref`ed — and an internal link is precisely what MathPix's
                # own .tex has none of. Measured over 260 documents: 5,166 of
                # 6,789 `table` container lines (76%) have a labelled line
                # IMMEDIATELY above them, and 5,168 of those are typed
                # `figure_label` — MathPix's own caption type, attached to
                # nothing until now.
                #
                # `TABLE_KINDS` is the guard: without it a `Fig. 8.` caption
                # beside a table would become the table's own.
                "caption": (_stated_caption(payload, by_id)
                            or adjacent_label_caption(
                                stream, anchor, kinds=TABLE_KINDS,
                                allow_bare=True)),
            })
        return items

    def _collect_children(
        self, table_payload: dict, by_id: dict, anchor_by_id: dict,
    ) -> list[dict[str, Any]]:
        """Resolve children_ids -> child payloads with their stream anchors."""
        out: list[dict[str, Any]] = []
        for cid in table_payload.get("children_ids", []) or []:
            child = by_id.get(cid)
            if not child:
                continue
            ctype = child.get("type")
            if ctype not in (_ROW_TYPES | _CELL_TYPES):
                continue
            anchor = anchor_by_id.get(cid)
            entry: dict[str, Any] = {
                "anchor": anchor,
                "type": ctype,
                "text": child.get("text_display") or child.get("text") or "",
                "line_id": cid,
            }
            for key in _CELL_COORD_KEYS:
                if key in child:
                    entry[key] = child[key]
            entry["line"] = child          # so `ink.*` can be carried onto the cell
            out.append(entry)
        return out

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        # The Table itself.
        props: dict[str, Any] = {
            "page": item["page"],
            "raw_text": item["raw_text"],
            "bibkey": self.bibkey,
        }
        if item.get("region"):
            props["region"] = item["region"]          # region-addressable table
        if item.get("mathpix_text"):
            props["mathpix_text"] = item["mathpix_text"]   # for source-overlay match
        for k in ("latex_tabular", "crop"):
            if item.get(k):
                props[k] = item[k]
        cap = (item.get("caption") or "").strip()
        if cap:
            props["caption"] = cap
            # The refnum is the document's OWN number ("Table 3" -> "3"), which
            # is what makes the emitted label readable (`tab:3`) instead of an
            # object id. `_figure_label` checks it is unique before using it.
            kind, refnum, _body = parse_caption(cap)
            if refnum:
                props["refnum"] = refnum
        # Span-aware cell structure: a value lives once at its anchor slot and
        # covers a range (cell_row/cell_column/cell_row_span/cell_col_span come
        # straight from MathPix). columns = flattened, linefeed-free header
        # names so a column is findable by name later.
        from pdfdrill.table_structure import cells_from_mathpix, column_headers
        cells, n_rows, n_cols = cells_from_mathpix(item["children"])
        if cells:
            columns, header_rows = column_headers(cells, n_cols)
            props.update(cells=cells, n_rows=n_rows, n_cols=n_cols,
                         columns=columns, header_rows=header_rows)
        # 429 — THE TABLE'S CONFIDENCE IS THE MINIMUM OVER ITS CELLS.
        #
        # A table region carries no confidence of its own — MathPix puts one
        # on each `simple_cell` and none on the parent — so the report showed
        # a dash for every table row. The dash is honest for the container and
        # it discards a real signal: on chung2019combinatorics the 1,924 cells
        # under 42 tables include one at 0.091.
        #
        # THE MINIMUM, not the mean, and this is measurable rather than a
        # preference. Banding the same 42 tables both ways:
        #
        #     red <0.5    amber 0.5-0.9   green >=0.9
        #     MIN    1              5              36
        #     MEAN   0              1              41
        #
        # The mean hides five of the six tables that contain a bad cell — the
        # 14-cell table whose worst cell reads 0.091 averages to 0.790, and a
        # 119-cell table with one bad cell would average to 1.000 and show
        # green. A reader scanning this column is hunting for the defect, so
        # the aggregate has to be the one that cannot average it away. It is
        # also MathPix's own convention for rolling child confidence up to a
        # table parent.
        # The confidence is on the MathPix line `_collect_children` stashes as
        # `entry["line"]`, not on the entry itself — and only CELLS carry one,
        # so rows are excluded rather than silently contributing nothing.
        confs = []
        for c in item.get("children", []) or []:
            if not isinstance(c, dict) or c.get("type") not in _CELL_TYPES:
                continue
            v = (c.get("line") or {}).get("confidence")
            if v is not None:
                confs.append(float(v))
        if confs:
            props["confidence"] = min(confs)
        obj = DocObject(
            type="Table",
            props=props,
        )
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["anchor"], end=item["anchor"],
            role="surface",
        ))
        doc.add(obj)

        # Children: rows and cells, as separate DocObjects nested under the Table.
        for child in item["children"]:
            sub_type = "TableRow" if child["type"] in _ROW_TYPES else "TableCell"
            # `ink.*` measurements ride on the LINE and would die here: the
            # stream keeps every field of a line, but object construction
            # copies only the props it names. Namespaced keys are carried
            # through so an inkdrill-produced lines.json reaches the model.
            from pdfdrill.ink_crosscheck import ink_props
            sub = DocObject(
                type=sub_type,
                props={"text": child["text"], "bibkey": self.bibkey,
                       **ink_props(child.get("line"))},
            )
            if child["anchor"] is not None:
                sub.add_realization(Realization(
                    stream=self.LINES_STREAM,
                    start=child["anchor"], end=child["anchor"],
                    role="surface",
                ))
            doc.add_child(obj, sub)

        self.bump("tables_created")
        # Return None because we added the parent ourselves and don't want
        # the BaseModule's default loop to add it again.
        return None

    def process_document(self, doc: Document) -> None:
        # We override directly because create_object adds children itself.
        items = self.find_items(doc)
        for item in items:
            self.create_object(item, doc)
