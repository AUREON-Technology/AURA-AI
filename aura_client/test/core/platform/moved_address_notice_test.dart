// The web app's old address tells people about the new one before it forwards them
// (docs/plans/aura-new-addresses_plan.md, stage 4).
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/moved_address_notice.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('only the web app at the old address has somewhere to go', () {
    Uri? at(String page, {bool isWeb = true}) => movedWebAppFor(Uri.parse(page), isWeb: isWeb);
    expect(at('https://web.aureon-ai.tech/app/#/chat'), movedWebApp);
    expect(at('https://web.aureon-ai.tech/web/'), movedWebApp);
    for (final page in [
      'https://aura.aureon-ai.tech/web/',
      'https://aura.aureon-ai.tech/app/',
      'http://localhost:8080/app/',
      'https://web.aureon-ai.tech.evil.example/app/',
    ]) {
      expect(at(page), isNull, reason: page);
    }
    expect(at('https://web.aureon-ai.tech/app/', isWeb: false), isNull);
  });

  Future<List<Uri>> open(WidgetTester tester, {required Uri? moved, Locale locale = const Locale('en')}) async {
    final opened = <Uri>[];
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          movedWebAppProvider.overrideWithValue(moved),
          movedWebAppLauncherProvider.overrideWithValue((uri) async {
            opened.add(uri);
            return true;
          }),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.light,
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          builder: (context, child) => MovedAddressNotice(child: child!),
          home: const Scaffold(body: Text('the app')),
        ),
      ),
    );
    return opened;
  }

  for (final language in ['en', 'ar']) {
    testWidgets('at the old address it names the new one and opens it ($language)', (tester) async {
      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final opened = await open(tester, moved: movedWebApp, locale: Locale(language));
      expect(find.text('the app'), findsOneWidget);
      expect(find.textContaining('aura.aureon-ai.tech'), findsOneWidget);
      await tester.tap(find.byType(TextButton));
      expect(opened, [Uri.parse('https://aura.aureon-ai.tech/web/')]);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('everywhere else there is nothing above the app', (tester) async {
    await open(tester, moved: null);
    expect(find.text('the app'), findsOneWidget);
    expect(find.byKey(const Key('moved-address-notice')), findsNothing);
  });
}
