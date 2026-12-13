import 'package:aura_client/core/design_system/design_system.dart';
import 'package:flutter_test/flutter_test.dart';

import '../ux/source_scan.dart';

// IDE-6: the IDE asked for `fontFamily: 'Courier'` in 22 places (terminal, editor, chat panel,
// debug console, ...). Linux desktops rarely have a family by that name, and when a requested
// family is missing Flutter falls back to the default, proportional face: code lost its columns.
// Every monospace call site now names AuraTypography.monoFamily with its fallback chain; this
// pins it so a bare Courier family cannot come back anywhere under lib/.

/// A string literal that is exactly `Courier`, in either quote style.
final _courierLiteral = RegExp(r'''(['"])Courier\1''');

/// The `path:line` of every real `'Courier'` literal in [source] (comments do not count).
List<String> courierLiterals(String path, String source) {
  final masked = maskDart(source);
  final hits = <String>[];
  for (final m in _courierLiteral.allMatches(source)) {
    // maskDart keeps a literal's opening quote and blanks comments and string contents, so a
    // quote still present at the match start is a literal of its own, not text in a comment or
    // inside another string.
    if (masked[m.start] == source[m.start]) hits.add('$path:${lineOf(source, m.start)}');
  }
  return hits;
}

void main() {
  test('the scan finds a literal and ignores comments and other strings', () {
    expect(courierLiterals('a', "TextStyle(fontFamily: 'Courier')"), hasLength(1));
    expect(courierLiterals('a', 'TextStyle(fontFamily: "Courier")'), hasLength(1));
    expect(courierLiterals('a', "// was fontFamily: 'Courier'\nTextStyle()"), isEmpty);
    expect(courierLiterals('a', "const s = \"not 'Courier' here\";"), isEmpty);
    expect(courierLiterals('a', "const fallback = ['Courier New'];"), isEmpty);
  });

  test("no source under lib/ asks for the 'Courier' family", () {
    final files = dartSources('lib');
    expect(files, isNotEmpty, reason: 'scanned nothing: is the test running from aura_client/?');
    final offenders = <String>[
      for (final file in files) ...courierLiterals(file.path, file.readAsStringSync()),
    ];
    expect(
      offenders,
      isEmpty,
      reason: 'Use fontFamily: AuraTypography.monoFamily with fontFamilyFallback: '
          'AuraTypography.monoFallback (or AuraTypography.code / terminal):\n${offenders.join('\n')}',
    );
  });

  test('the fallback chain covers macOS, Windows and Linux before the generic alias', () {
    expect(AuraTypography.monoFamily, 'monospace');
    expect(
      AuraTypography.monoFallback,
      containsAll(<String>['Menlo', 'Cascadia Mono', 'Consolas', 'DejaVu Sans Mono', 'Liberation Mono']),
    );
    expect(AuraTypography.monoFallback.last, 'monospace');
    expect(AuraTypography.monoFallback, isNot(contains('Courier')));
  });
}
