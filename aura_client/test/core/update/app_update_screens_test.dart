/// The update screens (designs "AURA auto-update on every merge"): Update required and
/// Settings › Updates, in English and Arabic.
library;

import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/update/presentation/app_update_overlays.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget child, {Locale locale = const Locale('en')}) => ProviderScope(
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      ),
    );

void main() {
  testWidgets('Update required names both builds and keeps a way out', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 860));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(const SizedBox(height: 800, child: UpdateRequiredScreen(minBuild: 1050, currentBuild: 1042))));
    expect(find.text('Update AURA to keep going'), findsOneWidget);
    expect(find.textContaining('build 1042'), findsOneWidget);
    expect(find.textContaining('build 1050 or newer'), findsOneWidget);
    expect(find.byKey(const ValueKey('update-required-primary')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Update required reads right to left in Arabic', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 860));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(
      const SizedBox(height: 800, child: UpdateRequiredScreen(minBuild: 1050, currentBuild: 1042)),
      locale: const Locale('ar'),
    ));
    await tester.pumpAndSettle();
    expect(find.text('حدّث AURA عشان تكمل'), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(UpdateRequiredScreen))), TextDirection.rtl);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a source build says it does not update itself and offers no channel', (tester) async {
    await tester.pumpWidget(_app(const AppUpdatesCard(appBuild: 0, appVersion: '')));
    await tester.pump();
    expect(find.text("This build was made from source, so it doesn't update itself."), findsOneWidget);
    expect(find.byKey(const ValueKey('updates-channel')), findsNothing);
  });

  testWidgets('a release build shows its build, the channel and background downloads', (tester) async {
    await tester.binding.setSurfaceSize(const Size(400, 1200));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(_app(const AppUpdatesCard(appBuild: 1042, appVersion: '3.0.1')));
    await tester.pump();
    expect(find.text('3.0.1 (1042)'), findsOneWidget);
    expect(find.byKey(const ValueKey('updates-channel')), findsOneWidget);
    expect(find.byKey(const ValueKey('updates-auto-download')), findsOneWidget);
    // Off Android the phone check offers nothing: up to date, never an error.
    expect(find.text('Up to date'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
