// W-22: the "images too big in total" message was a hard-coded English string.
import 'dart:convert';
import 'dart:io';

import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('chatImageTotalTooLarge exists in both ARB files with both placeholders', () {
    for (final lang in ['en', 'ar']) {
      final arb = jsonDecode(File('lib/l10n/app_$lang.arb').readAsStringSync()) as Map<String, dynamic>;
      final text = arb['chatImageTotalTooLarge'] as String;
      expect(text, contains('{name}'), reason: lang);
      expect(text, contains('{mb}'), reason: lang);
    }
  });

  test('it is localised: Arabic differs from English and fills both placeholders', () {
    final en = AppLocalizationsEn().chatImageTotalTooLarge('a.png', '20');
    final ar = AppLocalizationsAr().chatImageTotalTooLarge('a.png', '20');
    expect(en, 'a.png was not added: one message can carry at most 20 MB of images.');
    expect(ar, isNot(en));
    expect(ar, allOf(contains('a.png'), contains('20')));
  });
}
