import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/shortcuts/shortcut_reference.dart';
import 'package:aura_client/desktop/shell/desktop_shortcuts.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget child) => MaterialApp(
      theme: AuraThemeV2.light,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

bool _same(ShortcutActivator a, SingleActivator b) =>
    a is SingleActivator &&
    a.trigger == b.trigger &&
    a.control == b.control &&
    a.meta == b.meta &&
    a.shift == b.shift &&
    a.alt == b.alt;

void main() {
  testWidgets('every IDE key the reference lists is one the IDE binds, on both platforms', (tester) async {
    await tester.pumpWidget(ProviderScope(child: _app(const DesktopShortcuts(child: SizedBox()))));
    final bound = tester
        .widget<Shortcuts>(find.descendant(of: find.byType(DesktopShortcuts), matching: find.byType(Shortcuts)).first)
        .shortcuts
        .keys
        .toList();
    for (final entry in desktopIdeShortcutEntries) {
      expect(bound.any((k) => _same(k, entry.key)), isTrue, reason: 'not bound: ${entry.key}');
      final apple = entry.appleKey ?? withCommand(entry.key);
      expect(bound.any((k) => _same(k, apple)), isTrue, reason: 'not bound on macOS: $apple');
    }
  });

  test('keys are written with Ctrl, and with Command on Apple platforms', () {
    const key = SingleActivator(LogicalKeyboardKey.keyP, control: true, shift: true);
    expect(keyLabels(key, platform: TargetPlatform.windows), ['Ctrl', 'Shift', 'P']);
    expect(keyLabels(key, platform: TargetPlatform.macOS), ['⌘', '⇧', 'P']);
    final nextTab = desktopIdeShortcutEntries.firstWhere((e) => e.appleKey?.trigger == LogicalKeyboardKey.arrowRight);
    expect(entryKeyLabels(nextTab, platform: TargetPlatform.linux), ['Ctrl', 'Tab']);
    expect(entryKeyLabels(nextTab, platform: TargetPlatform.macOS), ['⌘', '⌥', '→']);
  });

  test('the tab keys follow the number of tabs and are left out in a browser', () {
    List<ShortcutEntry> app(List<ShortcutSection> sections) => sections.first.entries;
    expect(app(shortcutSections(desktopIde: false, tabCount: 3, web: false)).length, 5);
    expect(app(shortcutSections(desktopIde: true, tabCount: 2, web: false)).length, 4);
    expect(app(shortcutSections(desktopIde: false, tabCount: 3, web: true)).length, 2);
  });

  test('the IDE section is shown only where the IDE runs', () {
    expect(shortcutSections(desktopIde: false, tabCount: 3, web: false).length, 2);
    expect(shortcutSections(desktopIde: true, tabCount: 2, web: false).length, 3);
  });

  testWidgets('the reference lists each section and its keys', (tester) async {
    await tester.pumpWidget(_app(ShortcutReferenceDialog(
      sections: shortcutSections(desktopIde: false, tabCount: 3, web: false),
      platform: TargetPlatform.windows,
    )));
    expect(find.text('Keyboard shortcuts'), findsOneWidget);
    expect(find.text('Anywhere in the app'), findsOneWidget);
    expect(find.text('Writing a message'), findsOneWidget);
    expect(find.text('Search and go anywhere'), findsOneWidget);
    expect(find.text('Open tab 3'), findsOneWidget);
    expect(find.text('New line'), findsOneWidget);
    expect(find.text('Desktop IDE'), findsNothing);
  });
}
