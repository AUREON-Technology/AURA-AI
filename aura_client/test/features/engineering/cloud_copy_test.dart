// WP-09: the copy a customer reads has no operator-only wording, in either language.
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('the locked-Engineer and GitHub-connect copy do not tell a customer to ask an operator', () {
    final en = lookupAppLocalizations(const Locale('en'));
    final ar = AppLocalizationsAr();
    for (final text in [
      en.agentLockedMessage,
      en.engineeringGithubDisconnectedBody,
      ar.agentLockedMessage,
      ar.engineeringGithubDisconnectedBody,
    ]) {
      expect(text.toLowerCase(), isNot(contains('operator')), reason: text);
      expect(text, isNot(contains('مشغّل')), reason: text);
      expect(text, isNot(contains('token مشترك')), reason: text);
    }
    expect(en.agentLockedMessage, contains('Pro and Team'));
  });
}
