r"""AmendmentProcessor (procOrder 1001): the corrections a reader made, and their undo, in the model.

D-19 / T-0217: the reader corrects what is on the page. Each correction is an amendment checked against the ink,
written into its lines.json (pdfreader `--amend`). pdfdrill's part is to show them. A customer sees every
corrected place and can undo it, because the value before is kept.

THE FIELDS (pdfreader 3751f5d, as eqlists writes the amendment files)
- `amendments_applied` (top level): one record per `--amend` run (file, source, judge, items, applied, candidates,
  ...). It goes into `doc.meta["amendments_applied"]` unchanged.
- `amendments` (on a line): one entry per item, in file order, with `item`, `status` ("applied" | "candidate"),
  `field` ("text" | "type"), `span` (null = the whole field), `before`, `value`, `source`, `amendment_file`, `judge`,
  `ink_before`, `ink_after` (or `*_na` with the reason when not scored), and `evidence` (an object).
  - Applied: the line's field already holds `value`, and `before` is the undo.
  - Candidate: the field is unchanged, and `value` is the offer.

Read as FIELDS, never from `text_display` (contracts/reading.md section 7).

ONE OBJECT PER ENTRY, type `Amendment`. Its props are the entry's fields as written, plus where it is: the line's
id, page and region, and `host`, the id of the object whose realization holds the line. It takes NO realization of
its own, so no module counts the line as claimed and the reading order is unchanged. That is why it runs last,
after the flow and structure passes.
"""
from __future__ import annotations

from typing import Any

from ..base_module import BaseModule
from ..core import Document, DocObject

_CONTAINERS = frozenset({"Page", "Document", "Amendment"})
#: the entry's own fields, passed through as written
_FIELDS = ("item", "status", "field", "span", "before", "value", "source", "amendment_file", "judge",
           "ink_before", "ink_after", "ink_before_na", "ink_after_na", "evidence")


class AmendmentProcessor(BaseModule):
    """One `Amendment` object per entry in a line's `amendments`."""

    def _hosts(self, doc: Document) -> dict:
        """anchor -> the id of the narrowest object whose realization covers it (by the number of lines it spans)."""
        order = doc.stream(self.LINES_STREAM).anchors
        index = {a: i for i, a in enumerate(order)}
        best: dict = {}
        for obj in doc.objects.values():
            if obj.type in _CONTAINERS:
                continue
            for rz in obj.realizations:
                if rz.stream != self.LINES_STREAM:
                    continue
                i, j = index.get(rz.start), index.get(rz.end)
                if i is None or j is None:
                    continue
                i, j = min(i, j), max(i, j)
                for a in order[i:j + 1]:
                    if a not in best or j - i < best[a][0]:
                        best[a] = (j - i, obj.id)
        return {a: oid for a, (_, oid) in best.items()}

    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        hosts = None
        items: list[dict[str, Any]] = []
        for anchor in stream.anchors:
            payload = stream.payload[anchor]
            entries = payload.get("amendments")
            if not isinstance(entries, list) or not entries:
                continue
            if hosts is None:
                hosts = self._hosts(doc)
            for e in entries:
                if not isinstance(e, dict):
                    continue
                items.append({"entry": e, "line_id": payload.get("id"), "page": payload.get("_page"),
                              "region": payload.get("region"), "image_id": payload.get("_image_id"),
                              "host": hosts.get(anchor)})
        return items

    def create_object(self, item: dict[str, Any], doc: Document):
        e = item["entry"]
        props = {k: e[k] for k in _FIELDS if k in e}
        props.update(line_id=item["line_id"], page=item["page"], region=item["region"])
        if item.get("image_id") is not None:
            props["image_id"] = item["image_id"]
        if item.get("host"):
            props["host"] = item["host"]
        self.bump("amendments_%s" % (e.get("status") or "unstated"))
        return DocObject(type="Amendment", props=props)
