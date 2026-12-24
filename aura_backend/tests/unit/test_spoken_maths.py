r"""Formulas read aloud as words (``text/maths.py``). The same cases are in the app's
``test/core/markdown/math_words_test.dart``: change one, change the other."""

from __future__ import annotations

import pytest

from aura_core.adapters.spoken_text import prepare_spoken_text
from aura_core.text.maths import is_dollar_maths, speak_maths, spoken_formula

CASES = [
    (r"\int \tanh(x) \, dx = \ln|\cosh(x)| + C",
     "the integral of tanh of x d x equals the natural log of the absolute value of cosh of x plus C",
     "تكامل tanh x d x يساوي اللوغاريتم الطبيعي القيمة المطلقة لـ cosh x زائد C"),
    (r"x = \frac{-b \pm \sqrt{b^2-4ac}}{2a}",
     "x equals minus b plus or minus the square root of b squared minus 4 a c over 2 a",
     "x يساوي ناقص b زائد أو ناقص الجذر التربيعي لـ b تربيع ناقص 4 a c على 2 a"),
    (r"\sum_{n=1}^{\infty} \frac{1}{n^2} = \frac{\pi^2}{6}",
     "the sum from n equals 1 to infinity of 1 over n squared equals pi squared over 6",
     "مجموع من n يساوي 1 إلى ما لا نهاية 1 على n تربيع يساوي باي تربيع على 6"),
    (r"\lim_{x \to 0} \frac{\sin x}{x} = 1",
     "the limit as x goes to 0 of sine x over x equals 1", "نهاية عندما x تؤول إلى 0 جا x على x يساوي 1"),
    (r"\left(\frac{a}{b}\right)^2", "a over b squared", "a على b تربيع"),
    (r"e^{i\pi} + 1 = 0", "e to the power i pi plus 1 equals 0", "e أس i باي زائد 1 يساوي 0"),
    (r"x_1 + \sqrt[3]{x}", "x sub 1 plus the root 3 of x", "x 1 زائد الجذر 3 لـ x"),
    (r"90^\circ", "90 degrees", "90 درجة"),
    (r"\begin{pmatrix}1 & 2\end{pmatrix}", "a formula shown on screen", "معادلة ظاهرة على الشاشة"),
    (r"\frac{a}{", "a formula shown on screen", "معادلة ظاهرة على الشاشة"),
]


@pytest.mark.parametrize(("tex", "english", "arabic"), CASES)
def test_a_formula_is_said_in_words(tex: str, english: str, arabic: str) -> None:
    assert spoken_formula(tex) == english
    assert spoken_formula(tex, "ar") == arabic


@pytest.mark.parametrize("content", ["x", "x^2", "5n", "10n", "f(x)", "n+1", "5", r"\frac{a}{b}", "a=b", "x < 5"])
def test_maths_between_dollar_signs(content: str) -> None:
    assert is_dollar_maths(content)


@pytest.mark.parametrize("content", ["5 a month and the second", "5/", "PATH=", "AED", "", "HOME and "])
def test_not_maths_between_dollar_signs(content: str) -> None:
    assert not is_dollar_maths(content)


def test_prices_and_code_are_left_alone() -> None:
    text = r"It costs $5 to $10, or $20/$25. Type `\(x\)`."
    assert speak_maths(text) == text


def test_the_language_is_that_of_the_words_around_the_formula() -> None:
    assert speak_maths(r"قيمة \(x^2\) هنا") == "قيمة x تربيع هنا"
    assert speak_maths(r"The value \(x^2\) here") == "The value x squared here"


def test_read_aloud_has_no_backslash_left() -> None:
    spoken = prepare_spoken_text(
        "The integral of \\(\\tanh(x)\\) is:\n\n\\[ \\int \\tanh(x) \\, dx = \\ln|\\cosh(x)| + C \\]\n\nwhere \\(C\\) is a constant."
    )
    assert spoken == (
        "The integral of tanh of x is. the integral of tanh of x d x equals the natural log of the absolute "
        "value of cosh of x plus C. where C is a constant."
    )
