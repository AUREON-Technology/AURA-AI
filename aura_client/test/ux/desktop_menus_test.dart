/// The IDE's menus (File, Edit, View, Go, Run, Terminal, Help): built from the same command list as
/// the palette, so an entry is live or disabled-with-a-reason in one place, and usable without a
/// mouse. Since 2026-12-13 a menu lists only what the IDE can do: nothing greyed as "not built".
library;

import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/design_system/components/aura_command_palette.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/bottom_panel.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/shell/menu/desktop_menus.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:aura_client/desktop/window/window_chrome.dart';
import 'package:drift/native.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import '../desktop/ide_app_harness.dart';

class _Picker extends FilePicker {
  _Picker(this.path);

  final String path;

  @override
  Future<String?> getDirectoryPath({
    String? dialogTitle,
    bool lockParentWindow = false,
    String? initialDirectory,
  }) async =>
      path;
}

/// Records closing; the backup it is handed runs first, as the real window's does.
class _Window implements WindowChrome {
  final calls = <String>[];

  @override
  bool get isCustom => false;

  @override
  Future<void> minimize() async {}

  @override
  Future<void> toggleMaximize() async {}

  @override
  Future<void> close(Future<void> Function() beforeClose) async {
    await beforeClose();
    calls.add('closed');
  }

  @override
  Widget dragArea({required Widget child}) => child;

  @override
  Widget resizeArea({required Widget child}) => child;
}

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

  /// The menu bar over a text field holding 'abc', with the clipboard recorded.
  Future<List<String>> pumpMenus(WidgetTester tester, {Widget? below}) async {
    final copied = <String>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied.add((call.arguments as Map)['text'] as String);
      if (call.method == 'Clipboard.getData') return {'text': copied.isEmpty ? '' : copied.last};
      if (call.method == 'Clipboard.hasStrings') return {'value': copied.isNotEmpty};
      return null;
    });
    addTearDown(
      () => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null),
    );
    tester.view.physicalSize = const Size(1400, 900);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
          editorNotifierProvider.overrideWith((ref) => EditorNotifier(db, bus)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.engineerDark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Column(
              children: [
                const DesktopMenuBar(),
                below ??
                    TextField(
                      key: const Key('field'),
                      controller: TextEditingController(text: 'abc'),
                    ),
              ],
            ),
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    return copied;
  }

  Finder menuItem(String label) => find.widgetWithText(MenuItemButton, label);

  Future<void> choose(WidgetTester tester, String menu, String item) async {
    await tester.tap(find.widgetWithText(SubmenuButton, menu));
    await tester.pumpAndSettle();
    await tester.tap(menuItem(item));
    await tester.pumpAndSettle();
  }

  testWidgets('every MenuCommand id exists in buildDesktopCommands', (tester) async {
    late Set<String> ids;
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
          layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
          editorNotifierProvider.overrideWith((ref) => EditorNotifier(db, bus)),
        ],
        child: MaterialApp(
          home: Consumer(
            builder: (context, ref, _) {
              ids = {for (final c in buildDesktopCommands(ref, platform: TargetPlatform.windows)) c.id};
              return const SizedBox.shrink();
            },
          ),
        ),
      ),
    );
    final menus = buildDesktopMenus(lookupAppLocalizations(const Locale('en')), mod: 'Ctrl');

    expect(menus.map((m) => m.title), ['File', 'Edit', 'View', 'Go', 'Run', 'Terminal', 'Help']);
    final used = [
      for (final menu in menus)
        for (final entry in menu.entries)
          if (entry is MenuCommand) entry.commandId,
    ];
    expect(used, isNotEmpty);
    for (final id in used) {
      expect(ids, contains(id), reason: '$id is in a menu but not a command');
    }
    // The live entries, and only those. Run's debugging entries drive the Debug Console's
    // notifier since WP-05; Find, Toggle Line Comment and Save All since the same.
    expect(
      used.toSet(),
      {
        'file.openFolder', 'file.save', 'file.closeTab', 'view.settings', 'app.exit',
        'edit.undo', 'edit.redo', 'edit.cut', 'edit.copy', 'edit.paste', 'edit.selectAll',
        'view.commandPalette', 'view.explorer', 'view.sourceControl', 'view.agent',
        'aura.toggleAgentPanel', 'view.shortcuts', 'view.problems', 'view.output', 'view.debugConsole',
        'view.focusTerminal', 'view.toggleSidebar', 'view.togglePanel', 'file.goToFile',
        // Since the empty editor replaced the welcome page once a folder is open.
        'file.openRecent',
        'edit.find', 'edit.toggleLineComment', 'file.saveAll',
        // Built on 2026-12-30: Search in files.
        'view.search',
        'run.start', 'run.stop', 'run.restart', 'run.stepOver', 'run.stepInto', 'run.stepOut',
        'run.toggleBreakpoint',
      },
    );
    // Nothing greyed as "not built yet": a menu lists only what runs.
    for (final menu in menus) {
      expect(menu.entries.whereType<MenuUnavailable>(), isEmpty, reason: menu.title);
    }
    // View has one way to the Agent panel, not one per tab.
    final view = menus.firstWhere((m) => m.title == 'View').entries.whereType<MenuCommand>();
    expect(view.where((e) => e.commandId == 'view.agent'), hasLength(1));
    expect(view.map((e) => e.commandId), isNot(contains('view.tasks')));
  });

  testWidgets('Edit > Select All then Copy act on the focused field', (tester) async {
    final copied = await pumpMenus(tester);
    await tester.tap(find.byKey(const Key('field')));
    await tester.pumpAndSettle();

    await choose(tester, 'Edit', 'Select All');
    await choose(tester, 'Edit', 'Copy');

    expect(copied, ['abc']);
  });

  testWidgets('Edit commands are disabled when no text field had focus', (tester) async {
    await pumpMenus(tester, below: const Text('nothing to edit'));

    await tester.tap(find.widgetWithText(SubmenuButton, 'Edit'));
    await tester.pumpAndSettle();

    for (final label in const ['Undo', 'Redo', 'Cut', 'Copy', 'Paste']) {
      final button = tester.widget<MenuItemButton>(menuItem(label));
      expect(button.onPressed, isNull, reason: label);
    }
    // Disabled with a reason, not silently: the reason is the item's tooltip.
    expect(
      find.ancestor(of: menuItem('Copy'), matching: find.byType(Tooltip)),
      findsWidgets,
    );
    // Find now acts on the focused editor like the others (so it is disabled here, with a reason);
    // Replace is not built, so it is not listed.
    expect(tester.widget<MenuItemButton>(menuItem('Find')).onPressed, isNull);
    expect(find.text('Replace'), findsNothing);
    expect(find.byType(AuraUnavailable), findsNothing);
  });

  testWidgets('Exit backs up an unsaved edit before the window closes', (tester) async {
    final window = _Window();
    late WidgetRef ref;
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          ideEventBusProvider.overrideWithValue(bus),
          windowChromeProvider.overrideWithValue(window),
        ],
        child: Consumer(
          builder: (context, r, _) {
            ref = r;
            return const SizedBox.shrink();
          },
        ),
      ),
    );
    final editor = ref.read(editorNotifierProvider.notifier);
    // An edit still waiting for its backup timer, as in window_chrome_test.dart.
    await editor.openTab(tabId: 'tab-1', path: 'lib/main.dart', workspaceId: 'ws-1');
    editor.setContent('tab-1', 'v1');
    editor.setContent('tab-1', 'v1 + unsaved');
    await editor.markDirty('tab-1', true);

    buildDesktopCommands(ref, platform: TargetPlatform.windows).firstWhere((c) => c.id == 'app.exit').onInvoke!();
    for (var i = 0; i < 5; i++) {
      await tester.pump(const Duration(milliseconds: 10));
    }

    expect(window.calls, ['closed']);
    expect(await db.select(db.desktopUnsavedBuffers).get(), hasLength(1));
  });

  group('in the IDE', () {
    final harness = IdeAppHarness()..register();

    testWidgets('menus open and activate with the keyboard only', (tester) async {
      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        // F10 moves focus to the menu bar, as on Windows.
        await tester.sendKeyEvent(LogicalKeyboardKey.f10);
        await tester.pumpAndSettle();
        // Along the bar to View, open it, and run its first entry, Command Palette.
        for (var i = 0; i < 2; i++) {
          await tester.sendKeyEvent(LogicalKeyboardKey.arrowRight);
          await tester.pumpAndSettle();
        }
        await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
        await tester.pumpAndSettle();
        expect(menuItem('Command Palette...'), findsOneWidget);
        await tester.sendKeyEvent(LogicalKeyboardKey.enter);
        await tester.pumpAndSettle();

        expect(menuItem('Command Palette...'), findsNothing, reason: 'the menu closes once an entry runs');
        expect(find.byType(AuraCommandPalette), findsOneWidget);
      });
    });

    testWidgets('File > Open Folder opens the chosen folder after the menu has closed', (tester) async {
      final parent = Directory.systemTemp.createTempSync('aura_menu_open_');
      addTearDown(() => parent.deleteSync(recursive: true));
      // A short name: the Explorer's header does not yet shorten a long one.
      final folder = Directory('${parent.path}${Platform.pathSeparator}proj')..createSync();
      FilePicker? previous;
      try {
        previous = FilePicker.platform;
      } catch (_) {}
      FilePicker.platform = _Picker(folder.path);
      addTearDown(() {
        if (previous != null) FilePicker.platform = previous;
      });

      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        await choose(tester, 'File', 'Open Folder...');
        await settle(tester);

        final workspace = container.read(workspaceNotifierProvider).activeWorkspace;
        expect(workspace?.rootPath, folder.path);
      });
    });

    testWidgets('File > Exit closes the window through the window chrome', (tester) async {
      final window = _Window();
      await harness.withApp(
        tester,
        TargetPlatform.windows,
        overrides: [windowChromeProvider.overrideWithValue(window)],
        (router, container) async {
          await choose(tester, 'File', 'Exit');
          await settle(tester);

          expect(window.calls, ['closed']);
        },
      );
    });

    // The welcome page's recent list is gone from the editor area once a folder is open (the empty
    // state is there), and Close Folder is not built: File > Open Recent is the way to it.
    testWidgets('File > Open Recent switches folders and drops one from the list', (tester) async {
      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        final workspaces = container.read(workspaceNotifierProvider.notifier);
        for (final id in ['ws-1', 'ws-2', 'ws-3']) {
          await workspaces.createWorkspace(id: id, rootPath: '/tmp/$id', displayName: 'folder $id');
        }
        await settle(tester);
        Finder inDialog(Finder finder) => find.descendant(of: find.byType(AlertDialog), matching: finder);

        await choose(tester, 'File', 'Open Recent');
        await settle(tester);
        await tester.tap(inDialog(find.byTooltip('Remove from recent')).first);
        await settle(tester);
        expect(container.read(workspaceNotifierProvider).workspaces, hasLength(2));

        final other = container
            .read(workspaceNotifierProvider)
            .workspaces
            .firstWhere((w) => w.id != 'ws-3');
        await tester.tap(inDialog(find.text(other.displayName)));
        await settle(tester);

        expect(find.byType(AlertDialog), findsNothing);
        expect(container.read(workspaceNotifierProvider).activeWorkspaceId, other.id);
      });
    });

    // Reloading the session would drop the buffers and disk bases under tabs whose views are not
    // rebuilt: a save could then overwrite a change on disk without asking.
    testWidgets('File > Open Recent on the folder already open leaves its files alone', (tester) async {
      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        await container
            .read(workspaceNotifierProvider.notifier)
            .createWorkspace(id: 'ws-1', rootPath: '/tmp/ws-1', displayName: 'folder ws-1');
        await settle(tester);
        final editor = container.read(editorNotifierProvider.notifier);
        // Buffered, so nothing reads the disk.
        editor.setContent('a.txt', 'on disk');
        await editor.openTab(tabId: 'a.txt', path: 'a.txt', workspaceId: 'ws-1');
        editor.recordDiskBase('a.txt', 'on disk');
        await settle(tester);
        expect(editor.hasDiskChanged('a.txt', 'changed by git'), isTrue);

        await choose(tester, 'File', 'Open Recent');
        await settle(tester);
        await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.text('folder ws-1')));
        await settle(tester);

        expect(find.byType(AlertDialog), findsNothing);
        expect(editor.contentFor('a.txt'), 'on disk');
        expect(editor.hasDiskChanged('a.txt', 'changed by git'), isTrue);
        // Let the editor's debounced writes happen before the database closes.
        await tester.pump(const Duration(seconds: 2));
      });
    });

    testWidgets('File > Open Recent says why it cannot run with nothing recent', (tester) async {
      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        await tester.tap(find.widgetWithText(SubmenuButton, 'File'));
        await tester.pumpAndSettle();

        final entry = tester.widget<MenuItemButton>(menuItem('Open Recent'));
        expect(entry.onPressed, isNull);
        expect(find.byTooltip('No recent workspaces'), findsOneWidget);
      });
    });

    testWidgets('View > Output shows the panel on the Output tab', (tester) async {
      await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
        expect(container.read(layoutNotifierProvider).showBottomPanel, isFalse);

        await choose(tester, 'View', 'Output');
        await settle(tester);

        expect(container.read(layoutNotifierProvider).showBottomPanel, isTrue);
        final tabs = tester.widget<TabBar>(
          find.descendant(of: find.byType(BottomPanel), matching: find.byType(TabBar)),
        );
        expect(tabs.controller!.index, bottomTabIndex(BottomTab.output));
      });
    });
  });
}
