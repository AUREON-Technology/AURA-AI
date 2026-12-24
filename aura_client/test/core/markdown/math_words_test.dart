import 'package:aura_client/core/ai/voice/speech_text.dart';
import 'package:aura_client/core/markdown/math_spans.dart';
import 'package:aura_client/core/markdown/math_words.dart';
import 'package:flutter_test/flutter_test.dart';

/// LaTeX, English, Arabic. The server's `tests/unit/test_spoken_maths.py` has the same cases:
/// change one, change the other.
const _cases = [
  (
    r'\int \tanh(x) \, dx = \ln|\cosh(x)| + C',
    'the integral of tanh of x d x equals the natural log of the absolute value of cosh of x plus C',
    'تكامل tanh x d x يساوي اللوغاريتم الطبيعي القيمة المطلقة لـ cosh x زائد C',
  ),
  (
    r'x = \frac{-b \pm \sqrt{b^2-4ac}}{2a}',
    'x equals minus b plus or minus the square root of b squared minus 4 a c over 2 a',
    'x يساوي ناقص b زائد أو ناقص الجذر التربيعي لـ b تربيع ناقص 4 a c على 2 a',
  ),
  (
    r'\sum_{n=1}^{\infty} \frac{1}{n^2} = \frac{\pi^2}{6}',
    'the sum from n equals 1 to infinity of 1 over n squared equals pi squared over 6',
    'مجموع من n يساوي 1 إلى ما لا نهاية 1 على n تربيع يساوي باي تربيع على 6',
  ),
  (
    r'\lim_{x \to 0} \frac{\sin x}{x} = 1',
    'the limit as x goes to 0 of sine x over x equals 1',
    'نهاية عندما x تؤول إلى 0 جا x على x يساوي 1',
  ),
  (
    r'\left(\frac{a}{b}\right)^2',
    'a over b squared',
    'a على b تربيع',
  ),
  (
    r'e^{i\pi} + 1 = 0',
    'e to the power i pi plus 1 equals 0',
    'e أس i باي زائد 1 يساوي 0',
  ),
  (
    r'x_1 + \sqrt[3]{x}',
    'x sub 1 plus the root 3 of x',
    'x 1 زائد الجذر 3 لـ x',
  ),
  (
    r'90^\circ',
    '90 degrees',
    '90 درجة',
  ),
  (
    r'\begin{pmatrix}1 & 2\end{pmatrix}',
    'a formula shown on screen',
    'معادلة ظاهرة على الشاشة',
  ),
  (
    r'\frac{a}{',
    'a formula shown on screen',
    'معادلة ظاهرة على الشاشة',
  ),
];

void main() {
  for (final (tex, english, arabic) in _cases) {
    test('says $tex in words', () {
      expect(spokenFormula(tex), english);
      expect(spokenFormula(tex, language: 'ar'), arabic);
    });
  }

  test('what between two dollar signs is maths, and what is not', () {
    for (final maths in ['x', 'x^2', '5n', '10n', 'f(x)', 'n+1', '5', r'\frac{a}{b}', 'a=b', 'x < 5']) {
      expect(isDollarMaths(maths), isTrue, reason: maths);
    }
    for (final other in ['5 a month and the second', '5/', 'PATH=', 'AED', '', 'HOME and ']) {
      expect(isDollarMaths(other), isFalse, reason: other);
    }
  });

  test('prices, price ranges and code hold no formula', () {
    for (final text in [
      r'It costs $5 to $10, or $20/$25.',
      r'Between US$1,200 and US$1,500 a month.',
      r'A $$ place and a $$$ place.',
      r'Type `\(x\)` or `$x^2$`.',
      '```\n\\[ x \\]\n```',
      r'Set $HOME and $PATH first.',
    ]) {
      expect(mathSpans(text), isEmpty, reason: text);
      expect(speakMaths(text), text);
    }
  });

  test('speaks the language of the words around the formula', () {
    expect(speakMaths(r'قيمة \(x^2\) هنا'), 'قيمة x تربيع هنا');
    expect(speakMaths(r'The value \(x^2\) here'), 'The value x squared here');
  });

  test('read aloud sends no backslash', () {
    expect(
      prepareSpeechText(
        'The integral of \\(\\tanh(x)\\) is:\n\n\\[ \\int \\tanh(x) \\, dx = \\ln|\\cosh(x)| + C \\]\n\nwhere \\(C\\) is a constant.',
      ),
      'The integral of tanh of x is. the integral of tanh of x d x equals the natural log of the absolute '
      'value of cosh of x plus C. where C is a constant.',
    );
  });
}
