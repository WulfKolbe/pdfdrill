"""T-0181: 27 of the born maths set's 282 displays of ours did not compile,
and a line that does not compile loses all its ink. Each rule here is one
of the causes found there."""
import pytest

D = pytest.importorskip("pdfreader.docmodel_six")


def test_a_hash_in_maths_is_a_character():
    assert D._sound_maths("x # y") == r"x \# y"
    assert D._sound_maths(r"\#") == r"\#"


def test_an_accent_or_radical_alone_gets_an_empty_argument():
    assert D._sound_maths(r"\sqrt") == r"\sqrt{}"
    assert D._sound_maths(r"\widehat\widetilde U") == r"\widehat{}\widetilde U"
    assert D._sound_maths(r"\hat x") == r"\hat x"
    assert D._sound_maths(r"\sqrt{2}") == r"\sqrt{2}"


def test_an_unmatched_left_or_right_is_its_plain_delimiter():
    assert D._sound_maths(r"\left\{") == r"\{"
    assert D._sound_maths(r"a \right\}") == r"a \}"
    assert D._sound_maths(r"\left( a \right)") == r"\left( a \right)"
    assert D._sound_maths(r"\left\{\right\}\{\right\}") == r"\left\{\right\}\{\}"
    assert D._sound_maths(r"x \right. y") == r"x  y"


def test_a_spacing_accent_stays_itself():
    # held-out lib:99ced4f13e9a p5: a free text dieresis beside its letter
    assert D._maths_char("\u00a8") == "\u00a8" and D._maths_char("\u02c6") == "\u02c6"


@pytest.mark.parametrize("ch, tex", [
    ("⊥", r"\perp"), ("♮", r"\natural"), ("†", r"\dagger"), ("△", r"\triangle"),
    ("ĥ", r"\hat{h}"), ("̸", r"\not"), ("", "("), ("", ""),
])
def test_a_raw_character_in_maths_gets_its_command(ch, tex):
    assert D._maths_char(ch) == tex


def test_the_unread_mark_stays_for_the_verdict():
    assert D._maths_char("�") == "�"


def test_an_accent_over_a_command_keeps_it_as_its_argument():
    # 1811.00252 p16 (born-0119): `\mu\vec\mid` compiled; `\vec{}` changed it
    assert D._sound_maths(r"\mu\vec\mid i") == r"\mu\vec\mid i"


@pytest.mark.parametrize("ch, tex", [
    ("︁", ""), ("⃓", ""), ("⏞", ""),                # no ink of their own
    ("⌊", r"\lfloor"), ("⟨", r"\langle"), ("⊔", r"\sqcup"),
    ("↪", r"\hookrightarrow"), ("≃", r"\simeq"), ("⎛", "("),
    ("⎝", ""), ("Ω", r"\Omega"), ("⊠", r"\boxtimes"),
])
def test_the_binary_generated_displays_characters(ch, tex):
    # T-0181: 346 of 2,548 displays of ours did not compile, 215 on U+FE01..4
    assert D._maths_char(ch) == tex



def test_springers_end_of_proof_box_is_one_square():
    # svjour's \qed: ⊓ over ⊔ (lib:58b03e9a7cdb p263, lib:daabfbd3281b p32)
    assert D._sound_maths(r"\sqcap\sqcup") == r"\square"
    assert D._sound_maths(r"sgn(\sigma). \sqcap\sqcup") == r"sgn(\sigma). \square"
    assert D._sound_maths(r"A \sqcap B \sqcup C") == r"A \sqcap B \sqcup C"


def test_a_language_letter_in_maths_keeps_itself():
    # held-out2 eiii_2011 p38: `Höhe` in a header the line typed as maths
    assert D._maths_char("ö") == "ö" and D._maths_char("é") == "é"
    assert D._maths_char("ĥ") == r"\hat{h}"
