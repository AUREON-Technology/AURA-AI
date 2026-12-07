import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// SEC-006 (decision D2, spec 2026-12-04 O4): the feature is "Remote Control" on both sides, never
/// "Pair mobile". Reads the two source arb files, so a new string cannot bring the wording back.
void main() {
  for (final file in ['lib/l10n/app_en.arb', 'lib/l10n/app_ar.arb']) {
    test('$file never says "Pair mobile"', () {
      final text = File(file).readAsStringSync();
      expect(RegExp('pair mobile', caseSensitive: false).hasMatch(text), isFalse);
      expect(text.contains('إقران جوال'), isFalse);
    });
  }

  test('the IDE key hint is the twelve-character form', () {
    expect(File('lib/l10n/app_en.arb').readAsStringSync(), contains('"ideRemoteKeyHint": "XXXX-XXXX-XXXX"'));
  });
}
