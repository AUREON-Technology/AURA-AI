/// Formulas in an answer (LaTeX) as words, for read aloud and for a screen reader.
///
/// The server does the same for what reaches it unprepared (`aura_core/text/maths.py`): the two share
/// their rules and their test cases, and should stay in step.
library;

import 'package:aura_client/core/ai/voice/speech_language.dart';
import 'package:aura_client/core/markdown/math_spans.dart';

const _en = <String, String>{
  'over': 'over',
  'root': 'the square root of',
  'nth_root': 'the root {n} of',
  'squared': 'squared',
  'cubed': 'cubed',
  'power': 'to the power',
  'sub': 'sub',
  'of': 'of',
  'from': 'from',
  'to': 'to',
  'as': 'as',
  'goes_to': 'goes to',
  'abs': 'the absolute value of',
  'prime': 'prime',
  'degrees': 'degrees',
  'percent': 'percent',
  'choose': 'choose',
  'unreadable': 'a formula shown on screen',
};

const _ar = <String, String>{
  'over': 'على',
  'root': 'الجذر التربيعي لـ',
  'nth_root': 'الجذر {n} لـ',
  'squared': 'تربيع',
  'cubed': 'تكعيب',
  'power': 'أس',
  'sub': '',
  'of': '',
  'from': 'من',
  'to': 'إلى',
  'as': 'عندما',
  'goes_to': 'تؤول إلى',
  'abs': 'القيمة المطلقة لـ',
  'prime': 'شرطة',
  'degrees': 'درجة',
  'percent': 'بالمئة',
  'choose': 'فوق',
  'unreadable': 'معادلة ظاهرة على الشاشة',
};

/// Symbol or command -> (English, Arabic).
const _words = <String, (String, String)>{
  '+': ('plus', 'زائد'),
  '-': ('minus', 'ناقص'),
  '−': ('minus', 'ناقص'),
  '=': ('equals', 'يساوي'),
  '<': ('is less than', 'أصغر من'),
  '>': ('is greater than', 'أكبر من'),
  '/': ('over', 'على'),
  '*': ('times', 'في'),
  'times': ('times', 'في'),
  'cdot': ('times', 'في'),
  'ast': ('times', 'في'),
  'div': ('divided by', 'على'),
  'pm': ('plus or minus', 'زائد أو ناقص'),
  'mp': ('minus or plus', 'ناقص أو زائد'),
  'le': ('is at most', 'أصغر من أو يساوي'),
  'leq': ('is at most', 'أصغر من أو يساوي'),
  'ge': ('is at least', 'أكبر من أو يساوي'),
  'geq': ('is at least', 'أكبر من أو يساوي'),
  'ne': ('is not equal to', 'لا يساوي'),
  'neq': ('is not equal to', 'لا يساوي'),
  'approx': ('is about', 'تقريبًا'),
  'equiv': ('is equivalent to', 'يكافئ'),
  'sim': ('is similar to', 'يشبه'),
  'propto': ('is proportional to', 'يتناسب مع'),
  'to': ('to', 'إلى'),
  'rightarrow': ('to', 'إلى'),
  'in': ('in', 'ينتمي إلى'),
  'infty': ('infinity', 'ما لا نهاية'),
  'implies': ('so', 'إذن'),
  'Rightarrow': ('so', 'إذن'),
  'iff': ('if and only if', 'إذا وفقط إذا'),
  'therefore': ('so', 'إذن'),
  'partial': ('partial', 'مشتقة جزئية'),
  'nabla': ('nabla', 'نابلا'),
  'dots': ('and so on', 'وهكذا'),
  'ldots': ('and so on', 'وهكذا'),
  'cdots': ('and so on', 'وهكذا'),
  'int': ('the integral', 'تكامل'),
  'iint': ('the double integral', 'التكامل الثنائي'),
  'oint': ('the closed integral', 'التكامل المغلق'),
  'sum': ('the sum', 'مجموع'),
  'prod': ('the product', 'حاصل ضرب'),
  'lim': ('the limit', 'نهاية'),
  'sin': ('sine', 'جا'),
  'cos': ('cosine', 'جتا'),
  'tan': ('tan', 'ظا'),
  'ln': ('the natural log', 'اللوغاريتم الطبيعي'),
  'log': ('log', 'لوغاريتم'),
  'exp': ('exp', 'الدالة الأسية'),
  'max': ('the maximum', 'أكبر قيمة'),
  'min': ('the minimum', 'أصغر قيمة'),
  'alpha': ('alpha', 'ألفا'),
  'beta': ('beta', 'بيتا'),
  'gamma': ('gamma', 'جاما'),
  'delta': ('delta', 'دلتا'),
  'Delta': ('delta', 'دلتا'),
  'theta': ('theta', 'ثيتا'),
  'lambda': ('lambda', 'لامدا'),
  'mu': ('mu', 'ميو'),
  'pi': ('pi', 'باي'),
  'sigma': ('sigma', 'سيجما'),
  'Sigma': ('sigma', 'سيجما'),
  'omega': ('omega', 'أوميجا'),
  'Omega': ('omega', 'أوميجا'),
  'phi': ('phi', 'فاي'),
  'rho': ('rho', 'رو'),
  'epsilon': ('epsilon', 'إبسيلون'),
  'varepsilon': ('epsilon', 'إبسيلون'),
};

/// Said by their own name in both languages.
final _named = (
  'sec csc cot sinh cosh tanh coth sech csch arcsin arccos arctan det dim ker gcd deg arg eta '
  'zeta kappa nu xi tau chi psi iota upsilon varphi vartheta Gamma Theta Lambda Pi Phi Psi Xi'
).split(' ').toSet();

final _functions = (
  'sin cos tan sec csc cot sinh cosh tanh coth sech csch arcsin arccos arctan ln log exp det '
  'max min gcd'
).split(' ').toSet();

/// Written with limits that are read "from a to b".
const _ranged = {'int', 'iint', 'oint', 'sum', 'prod'};

/// Commands that change only how their argument looks.
final _wrappers = (
  'text textbf textit textrm mathrm mathbf mathit mathsf mathbb mathcal boldsymbol operatorname '
  'mbox boxed displaystyle textstyle limits nolimits vec hat bar overline underline tilde dot '
  'left right big Big bigg Bigg bigl bigr Bigl Bigr'
).split(' ').toSet();

const _silent = {',', ';', ':', '!', ' ', 'quad', 'qquad', r'\', 'nonumber'};
const _functionLetters = {'f', 'g', 'h', 'F', 'G', 'P', 'u', 'v'};

final _token = RegExp(r'\\[A-Za-z]+|\\.|[A-Za-z]|\d+(?:[.,]\d+)*|[\u0600-\u06FF]+|\S');
final _letter = RegExp(r'^[A-Za-z]$');
final _name = RegExp(r'^\\?[A-Za-z]+$');
const _maxChars = 400;

class _Unreadable implements Exception {
  const _Unreadable();
}

/// Reads one formula, left to right, into words.
class _Reader {
  _Reader(String tex, {required this.arabic})
      : _tokens = [for (final m in _token.allMatches(tex)) m[0]!],
        _w = arabic ? _ar : _en;

  final List<String> _tokens;
  final bool arabic;
  final Map<String, String> _w;
  int _at = 0;

  String read() => _until(null).join(' ');

  String? get _peek => _at < _tokens.length ? _tokens[_at] : null;

  String _word(String name) => arabic ? _words[name]!.$2 : _words[name]!.$1;

  /// "of", which Arabic does without.
  List<String> get _ofWord => [if (_w['of']!.isNotEmpty) _w['of']!];

  List<String> _until(String? end) {
    final out = <String>[];
    while (_peek != null) {
      if (_peek == end) {
        _at++;
        return out;
      }
      out.addAll(_one());
    }
    if (end != null) throw const _Unreadable();
    return out;
  }

  List<String> _argument() {
    final token = _peek;
    if (token == null) throw const _Unreadable();
    if (token == '{') {
      _at++;
      return _until('}');
    }
    return _one(scripts: false);
  }

  List<String> _one({bool scripts = true}) {
    final token = _tokens[_at++];
    List<String> withScripts(List<String> words) => scripts ? [...words, ..._scripts()] : words;

    if (token == '{') return withScripts(_until('}'));
    if (token.startsWith(r'\')) {
      final name = token.substring(1);
      final words = _command(name);
      if (_silent.contains(name) || _wrappers.contains(name)) return words.isEmpty ? words : withScripts(words);
      if (_ranged.contains(name) || name == 'lim') return words;
      if (_functions.contains(name)) return [...words, ..._scripts(), ..._of()];
      return withScripts(words);
    }
    if (token == '|') return withScripts(_absolute('|'));
    if (token == ')' || token == ']') return _scripts();
    if ('([.,;:!&~'.contains(token)) return const [];
    if (token == "'") return [_w['prime']!];
    if (token == '%') return [_w['percent']!];
    if ('}^_'.contains(token)) throw const _Unreadable();
    if (_words.containsKey(token)) return [_word(token)];
    if (scripts && _letter.hasMatch(token)) return [token, ..._scripts(), ..._of()];
    return withScripts([token]);
  }

  /// The "of" before a bracket or bars that hold an argument: f(x), sin(x), ln|x|. Only after a
  /// function or a letter that usually names one, because a(b + c) is a product.
  List<String> _of() {
    var ahead = _peek;
    if (ahead == r'\left' && _at + 1 < _tokens.length) ahead = _tokens[_at + 1];
    if (ahead != '(' && ahead != '|') return const [];
    final before = _tokens.sublist(0, _at).lastWhere(_name.hasMatch, orElse: () => '');
    return before.startsWith(r'\') || _functionLetters.contains(before) ? _ofWord : const [];
  }

  /// Any ^ and _ that follow: "squared", "to the power n", "sub 1".
  List<String> _scripts() {
    final out = <String>[];
    while (_peek == '^' || _peek == '_' || _peek == "'") {
      final mark = _tokens[_at++];
      if (mark == "'") {
        out.add(_w['prime']!);
        continue;
      }
      final words = _argument();
      final only = words.length == 1 ? words.single : null;
      if (mark == '_') {
        out.addAll([_w['sub']!, ...words].where((w) => w.isNotEmpty));
      } else if (only == '2') {
        out.add(_w['squared']!);
      } else if (only == '3') {
        out.add(_w['cubed']!);
      } else if (only == _w['degrees'] || only == _w['prime']) {
        out.addAll(words);
      } else {
        out.addAll([_w['power']!, ...words]);
      }
    }
    return out;
  }

  (List<String>, List<String>) _limits() {
    var low = const <String>[];
    var high = const <String>[];
    while (const {'^', '_', r'\limits', r'\nolimits'}.contains(_peek)) {
      final mark = _tokens[_at++];
      if (mark == '_') low = _argument();
      if (mark == '^') high = _argument();
    }
    return (low, high);
  }

  List<String> _absolute(String end) => [_w['abs']!, ..._until(end)];

  List<String> _command(String name) {
    if (_silent.contains(name)) return const [];
    if (_wrappers.contains(name)) return _peek == '{' ? _argument() : const [];
    switch (name) {
      case 'frac' || 'dfrac' || 'tfrac' || 'cfrac':
        return [..._argument(), _w['over']!, ..._argument()];
      case 'binom':
        return [..._argument(), _w['choose']!, ..._argument()];
      case 'sqrt':
        if (_peek != '[') return [_w['root']!, ..._argument()];
        _at++;
        final n = _until(']').join(' ');
        return [_w['nth_root']!.replaceFirst('{n}', n), ..._argument()];
      case 'lim':
        final low = [for (final w in _limits().$1) w == _word('to') ? _w['goes_to']! : w];
        return [_word(name), if (low.isNotEmpty) ...[_w['as']!, ...low], ..._ofWord];
      case 'lvert':
        return _absolute(r'\rvert');
      case 'vert':
        return _absolute(r'\vert');
      case 'circ':
        return [_w['degrees']!];
      case '%':
        return [_w['percent']!];
      case r'$' || '{' || '}' || '|' || '#' || '_' || '&':
        return const [];
    }
    if (_ranged.contains(name)) {
      final (low, high) = _limits();
      return [
        _word(name),
        if (low.isNotEmpty) ...[_w['from']!, ...low],
        if (high.isNotEmpty) ...[_w['to']!, ...high],
        ..._ofWord,
      ];
    }
    if (_words.containsKey(name)) return [_word(name)];
    if (_named.contains(name)) return [name.toLowerCase()];
    throw const _Unreadable();
  }
}

/// [tex] as words in [language] ("en" or "ar"). One it cannot say (a matrix, a command it does not
/// know) is "a formula shown on screen" rather than noise.
String spokenFormula(String tex, {String language = 'en'}) {
  final arabic = language == 'ar';
  final unreadable = (arabic ? _ar : _en)['unreadable']!;
  if (tex.length > _maxChars) return unreadable;
  try {
    final said = _Reader(tex, arabic: arabic).read().replaceAll(RegExp(r'\s+'), ' ').trim();
    return said.isEmpty ? unreadable : said;
  } on _Unreadable {
    return unreadable;
  }
}

/// [text] with every formula outside code replaced by words, in the language of the words around it.
String speakMaths(String text) {
  if (mathSpans(text).isEmpty) return text;
  // Letters inside a formula say nothing about the language.
  final language = detectSpeechLanguage(mapMaths(text, math: (_) => ' '));
  return mapMaths(text, math: (span) {
    final said = spokenFormula(span.tex, language: language);
    // A formula on its own line is a sentence of its own; one inside a sentence is part of it.
    return span.display ? '\n$said\n' : said;
  });
}
