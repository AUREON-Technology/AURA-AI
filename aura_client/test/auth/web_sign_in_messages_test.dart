// Audit W-13: a blocked pop-up and a provider that is not set up are not "isn't available right
// now": the first says what to do, the second says it is not the person's doing.
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/features/auth/presentation/login_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final en = lookupAppLocalizations(const Locale('en'));
  final ar = lookupAppLocalizations(const Locale('ar'));

  group('identityErrorKindFor', () {
    test('a blocked pop-up is its own kind', () {
      expect(identityErrorKindFor('popup-blocked'), IdentityErrorKind.popupBlocked);
    });

    test('a provider or domain Firebase has not been set up for is "not configured"', () {
      for (final code in [
        'unauthorized-domain',
        'operation-not-allowed',
        'configuration-not-found',
        'CONFIGURATION_NOT_FOUND',
      ]) {
        expect(identityErrorKindFor(code), IdentityErrorKind.notConfigured, reason: code);
      }
    });

    test('closing the window is still a cancellation, and the rest stays unavailable', () {
      expect(identityErrorKindFor('popup-closed-by-user'), IdentityErrorKind.cancelled);
      expect(identityErrorKindFor('cancelled-popup-request'), IdentityErrorKind.cancelled);
      expect(identityErrorKindFor('internal-error'), IdentityErrorKind.unavailable);
    });
  });

  group('identityErrorText', () {
    test('pop-up blocked tells the person to allow pop-ups and try again', () {
      final text = identityErrorText(IdentityErrorKind.popupBlocked, en);
      expect(text, contains('pop-ups'));
      expect(text, contains('try again'));
      expect(text, isNot(en.identityUnavailable));
    });

    test('not configured is neither the generic message nor the pop-up one', () {
      final text = identityErrorText(IdentityErrorKind.notConfigured, en);
      expect(text, isNot(en.identityUnavailable));
      expect(text, isNot(en.identityPopupBlocked));
      expect(text, contains("isn't set up"));
    });

    test('both are translated', () {
      expect(identityErrorText(IdentityErrorKind.popupBlocked, ar), ar.identityPopupBlocked);
      expect(identityErrorText(IdentityErrorKind.notConfigured, ar), ar.identityNotConfigured);
      expect(ar.identityPopupBlocked, isNot(en.identityPopupBlocked));
      expect(ar.identityNotConfigured, isNot(en.identityNotConfigured));
    });
  });
}
