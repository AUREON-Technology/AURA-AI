// WP-05 / A11Y-005, UI-014: editor tabs are focusable, labelled and keyboard-switchable, and the
// tab menu closes, pins and copies.
import 'dart:ui' show Tristate;

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/editor/editor_tab_bar.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_shortcuts.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late AppDatabase db;
  late IdeEventBus bus;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
  });
  tearDown(() async {
    await bus.close();
    await db.close();
  });

  Future<ProviderContainer> pump(WidgetTester tester, {List<String> ids = const ['a', 'b', 'c']}) async {
    tester.view.physicalSize = const Size(1200, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        databaseProvider.overrideWithValue(db),
        ideEventBusProvider.overrideWithValue(bus),
        workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        editorNotifierProvider.overrideWith((ref) => EditorNotifier(db, bus)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.engineerDark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(body: DesktopShortcuts(child: EditorTabBar())),
      ),
    ));
    final container = ProviderScope.containerOf(tester.element(find.byType(EditorTabBar)), listen: false);
    for (final id in ids) {
      await container.read(editorNotifierProvider.notifier).openTab(tabId: id, path: 'lib/$id.dart', workspaceId: 'ws');
    }
    await tester.pumpAndSettle();
    return container;
  }

  String? active(ProviderContainer c) => c.read(editorNotifierProvider).activeTabId;

  testWidgets('a tab is a labelled, selected button for a screen reader', (tester) async {
    final handle = tester.ensureSemantics();
    final c = await pump(tester);
    expect(active(c), 'c');
    final semantics = tester.getSemantics(find.byKey(const Key('editor-tab-c')));
    expect(semantics.label, 'c.dart');
    expect(semantics.flagsCollection.isSelected, Tristate.isTrue);
    expect(tester.getSemantics(find.byKey(const Key('editor-tab-a'))).flagsCollection.isSelected, Tristate.isFalse);
    expect(find.bySemanticsLabel('Close a.dart'), findsOneWidget);
    handle.dispose();
  });

  testWidgets('Tab reaches a tab and Enter activates it', (tester) async {
    final c = await pump(tester);
    await tester.sendKeyEvent(LogicalKeyboardKey.tab); // first focus stop: tab a
    await tester.pump();
    final focused = FocusManager.instance.primaryFocus!.context!;
    expect(focused.findAncestorWidgetOfExactType<InkWell>()?.key, const Key('editor-tab-a'));
    await tester.sendKeyEvent(LogicalKeyboardKey.enter);
    await tester.pump();
    expect(active(c), 'a');
  });

  testWidgets('Ctrl+Tab and Ctrl+PageUp move between tabs, wrapping', (tester) async {
    final c = await pump(tester);
    Future<void> chord(LogicalKeyboardKey key, {bool shift = false}) async {
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      if (shift) await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(key);
      if (shift) await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await tester.pump();
    }

    expect(active(c), 'c');
    await chord(LogicalKeyboardKey.tab); // forwards from the last: wraps to a
    expect(active(c), 'a');
    await chord(LogicalKeyboardKey.tab, shift: true); // back: wraps to c
    expect(active(c), 'c');
    await chord(LogicalKeyboardKey.pageUp);
    expect(active(c), 'b');
    await chord(LogicalKeyboardKey.pageDown);
    expect(active(c), 'c');
  });

  testWidgets('right-click opens the menu: pin, close others (pinned stays), unbuilt entries disabled',
      (tester) async {
    final c = await pump(tester);
    Future<void> menuOn(String id) async {
      await tester.tap(find.byKey(Key('editor-tab-$id')), buttons: kSecondaryMouseButton);
      await tester.pumpAndSettle();
    }

    await menuOn('a');
    expect(find.text('Close Others'), findsOneWidget);
    final reveal = tester.widget<PopupMenuItem<String>>(
      find.ancestor(of: find.text('Reveal in Explorer'), matching: find.byType(PopupMenuItem<String>)),
    );
    expect(reveal.enabled, isFalse);
    await tester.tap(find.text('Pin'));
    await tester.pumpAndSettle();
    expect(c.read(editorNotifierProvider).tabs.firstWhere((t) => t.id == 'a').isPinned, isTrue);

    await menuOn('b');
    await tester.tap(find.text('Close Others'));
    await tester.pumpAndSettle();
    // a is pinned and stays; c closes; b is the one the menu was on.
    expect(c.read(editorNotifierProvider).tabs.map((t) => t.id), ['a', 'b']);
  });

  testWidgets('Copy Relative Path puts the tab path on the clipboard', (tester) async {
    final copied = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied.add((call.arguments as Map)['text'] as String);
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await pump(tester);
    await tester.tap(find.byKey(const Key('editor-tab-b')), buttons: kSecondaryMouseButton);
    await tester.pumpAndSettle();
    await tester.tap(find.text('Copy Relative Path'));
    await tester.pumpAndSettle();
    expect(copied, ['lib/b.dart']);
  });
}
