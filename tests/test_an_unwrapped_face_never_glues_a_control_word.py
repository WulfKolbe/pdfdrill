r"""Unwrapping a face command never glues a control word to a letter.

`strip_face_wrappers` takes `\textit{...}` and its siblings off where the
reading enters the model. `\setminus\textit{ev}_{1}` became
`\setminusev_{1}`, an undefined command that stopped xelatex on pdfreader
readings (docmodel-d3's 250 library files; also `\inftyand`, `\sumev`). The
reading itself was valid. The content below is invented.
"""
from docmodel.text_utils import strip_face_wrappers


def test_a_control_word_ends_before_the_unwrapped_letters():
    assert strip_face_wrappers(r"\setminus\textit{ev}_{1}") == r"\setminus ev_{1}"
    assert strip_face_wrappers(r"\textit{\alpha}b") == r"\alpha b"


def test_nothing_else_changes():
    assert strip_face_wrappers(r"x\\\textit{y}") == r"x\\y"
    assert strip_face_wrappers(r"\textbf{3} RANKINGS") == "3 RANKINGS"
    assert strip_face_wrappers("a{b}c") == "a{b}c"
    assert strip_face_wrappers(r"\textbf{\textit{x}}") == "x"
