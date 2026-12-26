"""
AbstractProcessor (procOrder 6).

Each line of type='abstract' becomes an Abstract DocObject. Multiple abstract
lines collapse into one DocObject when they appear contiguously.
"""
from __future__ import annotations
from docmodel.line_content import line_content

import re
from typing import Any, Optional

from ..base_module import BaseModule
from ..core import Document, DocObject, Realization
from ..text_utils import doc_hyphen_compounds, join_stated_lines


_BEGIN_RE = re.compile(r"\\begin\{abstract\}")
_END_RE = re.compile(r"\\end\{abstract\}")
_SECTION_RE = re.compile(r"\\section\*\{(?:Abstract|ABSTRACT|abstract)\}")


#: Lines that may open or carry a text-fenced abstract (ParagraphProcessor's prose types), and the lines that end one
#: that never closes: the next heading.
_FENCE_PROSE = {"text", "title", "quote"}
_FENCE_STOP = {"section_header", "chapter_header", "title"}
_FENCE_BEGIN = re.compile(r"\\begin\{abstract\}|\\section\*\{[Aa][Bb][Ss][Tt][Rr][Aa][Cc][Tt]\}")


def text_fenced_abstracts(stream) -> list[list]:
    r"""The runs of anchors of an abstract fenced by markup in `text` lines, for a reading that types no `abstract`.

    A run starts at a prose line holding `\begin{abstract}` or `\section*{Abstract}` and ends at the line holding
    `\end{abstract}` (taken) or before the next heading (not taken). ParagraphProcessor skips these lines and this
    module makes them the Abstract; both read the fence here, so a line is in exactly one of them. The fence used to
    close at `\end{abstract}` alone: lib:cc2aa3c823e1 sets `\section*{Abstract}` on a text line and no end, and the
    abstract took 1,490 of the reading's 1,537 lines, which no object held (docmodel's step 6 test plan)."""
    if any((stream.payload.get(a) or {}).get("type") == "abstract" for a in stream.anchors):
        return []
    runs, cur = [], None
    for a in stream.anchors:
        p = stream.payload[a]
        t = p.get("type")
        text = line_content(p) if t in _FENCE_PROSE else ""
        if cur is not None and t in _FENCE_STOP and not _FENCE_BEGIN.search(text):
            runs.append(cur)
            cur = None
        if cur is None:
            if t in _FENCE_PROSE and _FENCE_BEGIN.search(text):
                cur = [a]
                if _END_RE.search(text):
                    runs.append(cur)
                    cur = None
            continue
        cur.append(a)
        if t in _FENCE_PROSE and _END_RE.search(text):
            runs.append(cur)
            cur = None
    if cur is not None:
        runs.append(cur)
    return runs


class AbstractProcessor(BaseModule):
    def find_items(self, doc: Document) -> list[dict[str, Any]]:
        if self.LINES_STREAM not in doc.streams:
            return []
        stream = doc.stream(self.LINES_STREAM)
        by_id = self.build_line_index(doc)
        items: list[dict[str, Any]] = []

        for anchor in stream.anchors:
            payload = stream.payload[anchor]
            if payload.get("type") != "abstract":
                continue
            if payload.get("children_ids"):
                parts = []
                for cid in payload["children_ids"]:
                    child = by_id.get(cid)
                    if not child:
                        continue
                    parts.append((line_content(child),
                                  child.get("subtype") or "", child.get("text") or ""))
                # 256/T-0010 — honour the stated join, as the paragraph
                # composer does; an abstract hyphenates like any prose.
                text = join_stated_lines(parts, compounds=doc_hyphen_compounds(doc, self.LINES_STREAM))
            else:
                text = line_content(payload)
            text = _BEGIN_RE.sub("", text)
            text = _END_RE.sub("", text)
            text = _SECTION_RE.sub("", text)
            items.append({
                "anchor": anchor,
                "text": text.strip(),
                "page": payload.get("_page"),
            })
        for run in text_fenced_abstracts(stream):
            parts = [(line_content(stream.payload[a]), stream.payload[a].get("subtype") or "",
                      stream.payload[a].get("text") or "")
                     for a in run if stream.payload[a].get("type") in _FENCE_PROSE]
            text = join_stated_lines(parts, compounds=doc_hyphen_compounds(doc, self.LINES_STREAM))
            for rx in (_BEGIN_RE, _END_RE, _SECTION_RE):
                text = rx.sub("", text)
            items.append({"anchor": run[0], "end": run[-1], "text": text.strip(),
                          "page": stream.payload[run[0]].get("_page")})
        return items

    def create_object(self, item: dict[str, Any], doc: Document) -> Optional[DocObject]:
        if not item["text"]:
            return None
        obj = DocObject(
            type="Abstract",
            props={
                "text": item["text"],
                "page": item["page"],
                "bibkey": self.bibkey,
            },
        )
        obj.add_realization(Realization(
            stream=self.LINES_STREAM,
            start=item["anchor"], end=item.get("end", item["anchor"]),
            role="surface",
        ))
        self.bump("abstracts_created")
        return obj
