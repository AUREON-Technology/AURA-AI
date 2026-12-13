/// Appearance (navy redesign, PR 4; docs/plans/client-navy-redesign_plan.md decision 7): the
/// existing page restyled in the navy grouped-card look, with radio rows and no accent picker.
library;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/app_language.dart';
import 'package:aura_client/core/theme/theme_mode_controller.dart';
import 'package:aura_client/features/settings/presentation/appearance_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'dart:ui' show CheckedState;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

Future<ProviderContainer> _pump(WidgetTester tester, {Locale locale = const Locale('en')}) async {
  FlutterSecureStorage.setMockInitialValues({});
  await tester.binding.setSurfaceSize(const Size(420, 1200));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  final container = ProviderContainer();
  addTearDown(container.dispose);
  await tester.pumpWidget(
    UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const AppearancePage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return container;
}

Radio<ThemeMode> _radio(WidgetTester tester, ThemeMode mode) => tester.widget<Radio<ThemeMode>>(
      find.descendant(of: find.byKey(ValueKey('theme-${mode.name}')), matching: find.byType(Radio<ThemeMode>)),
    );

void main() {
  for (final locale in const [Locale('en'), Locale('ar')]) {
    final l10n = lookupAppLocalizations(locale);

    testWidgets('${locale.languageCode}: the three modes are radio rows in a grouped card, and a tap picks one',
        (tester) async {
      final container = await _pump(tester, locale: locale);

      expect(find.text(l10n.settingsSectionAppearanceTheme.toUpperCase()), findsOneWidget);
      expect(find.text(l10n.languageSectionTitle.toUpperCase()), findsOneWidget);
      for (final (mode, title) in [
        (ThemeMode.system, l10n.themeSystem),
        (ThemeMode.light, l10n.themeLight),
        (ThemeMode.dark, l10n.themeDark),
      ]) {
        final row = find.byKey(ValueKey('theme-${mode.name}'));
        expect(find.descendant(of: row, matching: find.text(title)), findsOneWidget, reason: '$mode');
        expect(find.ancestor(of: row, matching: find.byType(AuraCard)), findsOneWidget);
        // A bare accent icon, as on Settings, not the tinted circle.
        expect(find.descendant(of: row, matching: find.byType(CircleAvatar)), findsNothing);
      }
      expect(find.byType(Radio<ThemeMode>), findsNWidgets(3));
      expect(find.byType(Radio<AppLanguage>), findsNWidgets(AppLanguage.values.length));

      await tester.tap(find.byKey(const ValueKey('theme-dark')));
      await tester.pumpAndSettle();
      expect(container.read(themeModeProvider), ThemeMode.dark);
      final group = tester.widget<RadioGroup<ThemeMode>>(find.byType(RadioGroup<ThemeMode>));
      expect(group.groupValue, ThemeMode.dark);
      expect(_radio(tester, ThemeMode.dark).value, ThemeMode.dark);

      // The radio itself picks too.
      await tester.tap(find.descendant(
        of: find.byKey(const ValueKey('theme-light')),
        matching: find.byType(Radio<ThemeMode>),
      ));
      await tester.pumpAndSettle();
      expect(container.read(themeModeProvider), ThemeMode.light);

      expect(
        Directionality.of(tester.element(find.byType(AppearancePage))),
        locale.languageCode == 'ar' ? TextDirection.rtl : TextDirection.ltr,
      );
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('the chosen mode reads as checked to a screen reader', (tester) async {
    final handle = tester.ensureSemantics();
    final container = await _pump(tester);
    await container.read(themeModeProvider.notifier).setMode(ThemeMode.dark);
    await tester.pumpAndSettle();

    final dark = tester.getSemantics(find.descendant(
      of: find.byKey(const ValueKey('theme-dark')),
      matching: find.byType(Radio<ThemeMode>),
    ));
    expect(dark.flagsCollection.isChecked, CheckedState.isTrue);
    final light = tester.getSemantics(find.descendant(
      of: find.byKey(const ValueKey('theme-light')),
      matching: find.byType(Radio<ThemeMode>),
    ));
    expect(light.flagsCollection.isChecked, CheckedState.isFalse);
    handle.dispose();
  });
}
