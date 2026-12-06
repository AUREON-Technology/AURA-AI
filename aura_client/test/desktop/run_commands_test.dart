// WP-05 / FR-008: the Run menu's debugging commands drive the Debug Console's own notifier.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/components/aura_command_palette.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/debug/debug_notifier.dart';
import 'package:aura_client/desktop/editor/editor_abstraction.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Debug extends DebugNotifier {
  _Debug(DebugState initial) {
    state = initial;
  }
  final calls = <String>[];

  @override
  Future<void> start({required String rootPath, required String scriptPath}) async {
    calls.add('start $scriptPath');
  }

  @override
  Future<void> stop() async {
    calls.add('stop');
  }

  @override
  Future<void> stepOver() async {
    calls.add('stepOver');
  }

  @override
  void toggleBreakpoint(String path, int line) {
    calls.add('bp $path:$line');
  }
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

  Future<(List<AuraCommandItem>, _Debug, WidgetRef)> build(
    WidgetTester tester, {
    DebugState state = const DebugState(),
    bool withFile = true,
  }) async {
    final debug = _Debug(state);
    late List<AuraCommandItem> commands;
    late WidgetRef capturedRef;
    await tester.pumpWidget(ProviderScope(
      overrides: [
        databaseProvider.overrideWithValue(db),
        ideEventBusProvider.overrideWithValue(bus),
        workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        layoutNotifierProvider.overrideWith((ref) => LayoutNotifier(db, bus)),
        editorNotifierProvider.overrideWith((ref) => EditorNotifier(db, bus)),
        debugNotifierProvider.overrideWith((ref) => debug),
      ],
      child: MaterialApp(
        home: Consumer(builder: (context, ref, _) {
          capturedRef = ref;
          commands = buildDesktopCommands(ref, platform: TargetPlatform.windows);
          return const SizedBox.shrink();
        }),
      ),
    ));
    await tester.pumpAndSettle();
    if (withFile) {
      await capturedRef
          .read(workspaceNotifierProvider.notifier)
          .createWorkspace(id: 'ws', rootPath: '/proj', displayName: 'proj');
      final editor = capturedRef.read(editorNotifierProvider.notifier);
      await editor.openTab(tabId: 't1', path: 'bin/main.dart', workspaceId: 'ws');
      await tester.pumpAndSettle();
      editor.setContent('t1', 'a\nb\nc');
      await editor.updateCursor('t1', const EditorCursor(offset: 4)); // on line 3
      await tester.pumpAndSettle();
      // Rebuild the list against the new state, as opening the menu would.
      commands = buildDesktopCommands(capturedRef, platform: TargetPlatform.windows);
    }
    return (commands, debug, capturedRef);
  }

  AuraCommandItem byId(List<AuraCommandItem> c, String id) => c.firstWhere((x) => x.id == id);

  testWidgets('with no workspace every run command is disabled and says why', (tester) async {
    final (commands, _, _) = await build(tester, withFile: false);
    for (final id in ['run.start', 'run.stop', 'run.restart', 'run.stepOver', 'run.stepInto', 'run.stepOut']) {
      final c = byId(commands, id);
      expect(c.isEnabled, isFalse, reason: id);
      expect(c.disabledReason, isNotEmpty, reason: id);
    }
  });

  testWidgets('stop and step are enabled only while a session is live / paused', (tester) async {
    final (running, _, _) = await build(
      tester,
      state: const DebugState(status: DebugStatus.running),
      withFile: false,
    );
    expect(byId(running, 'run.stop').isEnabled, isTrue);
    expect(byId(running, 'run.stepOver').isEnabled, isFalse);
    expect(byId(running, 'run.start').isEnabled, isFalse, reason: 'already running');
  });

  testWidgets('paused session: step over reaches the notifier', (tester) async {
    final (commands, debug, _) = await build(
      tester,
      state: const DebugState(status: DebugStatus.paused),
      withFile: false,
    );
    expect(byId(commands, 'run.stepOver').isEnabled, isTrue);
    byId(commands, 'run.stepOver').onInvoke!();
    expect(debug.calls, ['stepOver']);
  });

  testWidgets('start runs the active file; restart stops first; breakpoint uses the cursor line',
      (tester) async {
    final (commands, debug, _) = await build(tester);
    byId(commands, 'run.start').onInvoke!();
    await tester.pump();
    expect(debug.calls, ['start bin/main.dart']);

    debug.calls.clear();
    byId(commands, 'run.restart').onInvoke!();
    await tester.pump();
    await tester.pump();
    expect(debug.calls, ['stop', 'start bin/main.dart']);

    debug.calls.clear();
    byId(commands, 'run.toggleBreakpoint').onInvoke!();
    expect(debug.calls, ['bp bin/main.dart:3']);
  });

  testWidgets('Save All saves every unsaved tab and is disabled when none is', (tester) async {
    final (commands, _, ref) = await build(tester);
    expect(byId(commands, 'file.saveAll').isEnabled, isFalse);
    await ref.read(editorNotifierProvider.notifier).markDirty('t1', true);
    final next = buildDesktopCommands(ref, platform: TargetPlatform.windows);
    expect(byId(next, 'file.saveAll').isEnabled, isTrue);
  });
}
