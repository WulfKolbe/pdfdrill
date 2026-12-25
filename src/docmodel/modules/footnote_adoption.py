"""
FootnoteAdoptionProcessor (procOrder 15).

A footnote MathPix wrote as `\\footnotetext{...}` on plain `text` lines reaches
the model twice: FootnoteProcessor (2) builds a Footnote off the `footnote`
parent line, and ParagraphProcessor (13) builds a Paragraph over its child
lines. This module runs `docmodel.footnote_adoption.extract_footnote_paragraphs`
after the paragraphs exist: each body adopts its Footnote (or becomes one), and
the Paragraph keeps only what is not a footnote, or goes.

It was a clean-up of `pdfdrill model`, after the modules; `docmodel` alone then
printed 206 of 268 footnotes twice (docmodel-d3 on 2ff251a0), and a port that
follows the modules had no such step. One step outside the modules is a second
program.
"""
from __future__ import annotations

from ..base_module import BaseModule
from ..core import Document
from ..footnote_adoption import extract_footnote_paragraphs


class FootnoteAdoptionProcessor(BaseModule):

    def process_document(self, doc: Document) -> None:
        n = extract_footnote_paragraphs(doc)
        if n:
            self.bump("footnote_bodies_taken_from_paragraphs", n)
