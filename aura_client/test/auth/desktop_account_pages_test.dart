// The Windows and Linux apps sign in through the browser and never start Firebase, so the pages
// that manage Firebase sign-in send people to the web app instead of rendering as a grey box.

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/config/app_links.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/auth/presentation/linked_accounts_page.dart';
import 'package:aura_client/features/auth/presentation/two_step_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget page, {String base = ''}) => ProviderScope(
      // The real identity service, with no Firebase app behind it: what a desktop build has.
      overrides: [appBaseUrlProvider.overrideWithValue(base)],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: page,
      ),
    );

void main() {
  test('without a Firebase app the identity service reports no user instead of throwing', () {
    final identity = FirebaseIdentityService();
    expect(identity.current, isNull);
    expect(identity.linkedProviders(), isEmpty);
  });

  const desktop = TargetPlatformVariant({TargetPlatform.windows, TargetPlatform.linux});

  for (final (name, page) in const [
    ('sign-in methods', LinkedAccountsPage() as Widget),
    ('two-step verification', TwoStepPage() as Widget),
  ]) {
    testWidgets('$name points at the web app on desktop', (tester) async {
      await tester.pumpWidget(_app(page, base: 'https://web.example.test/app'));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('account-on-web')), findsOneWidget);
      expect(find.text('Open the web app'), findsOneWidget);
    }, variant: desktop);

    testWidgets('$name offers no button when the build has no web address', (tester) async {
      await tester.pumpWidget(_app(page));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('account-on-web')), findsOneWidget);
      expect(find.text('Open the web app'), findsNothing);
    }, variant: desktop);
  }
}
