"""latexin: the author's LaTeX source as a reading (T-0214, DESIGN D-14).

`reading.compile_source` compiles the source with SyncTeX in a private build folder; `reading.to_lines_json` writes
it as a lines.json reading with page and box per source line; `synctex.read` parses the SyncTeX file. The merge with
the PDF reading happens in the docmodel.
"""
