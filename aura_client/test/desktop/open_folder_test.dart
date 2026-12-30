// Open Folder as one function, shared by the welcome page and (later) the File menu.
import 'dart:async';
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' show hostdControlClientProvider;
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart' show HostdRoot;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/workspace/open_folder.dart';
import 'package:aura_client/desktop/workspace/workspace_welcome_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakePicker extends FilePicker {
  _FakePicker(this.path);

  final String path;

  @override
  Future<String?> getDirectoryPath({
    String? dialogTitle,
    bool lockParentWindow = false,
    String? initialDirectory,
  }) async =>
      path;
}

/// A daemon that is running and paired, so Open Folder offers to share the folder with it, unless it is
/// [shared] already.
class _PairedHostd extends HostdControlClient {
  _PairedHostd({this.shared}) : super(discoverEndpoint: () async => null);

  final ({bool trusted})? shared;

  @override
  Future<({bool trusted})?> openSharedFolder(String path) async => shared;

  /// Answers after a moment, as a real daemon does: by then the welcome page that asked is gone.
  @override
  Future<Map<String, dynamic>> status() async {
    await Future<void>.delayed(const Duration(milliseconds: 1));
    return {'authenticated': true};
  }
}

void main() {
  late AppDatabase db;
  late IdeEventBus bus;
  late Directory folder;

  setUpAll(EncryptionService.init);

  setUp(() {
    db = AppDatabase.forTesting(NativeDatabase.memory());
    bus = IdeEventBus();
    folder = Directory.systemTemp.createTempSync('aura_open_folder_');
  });

  tearDown(() async {
    await bus.close();
    await db.close();
    folder.deleteSync(recursive: true);
  });

  Future<ProviderContainer> pumpHome(WidgetTester tester, Widget home, {HostdControlClient? hostd}) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          // No daemon, whatever this machine's own config directory holds. (`dynamic`: the
          // analyzer resolves the provider's conditional export to the web stub.)
          hostdControlClientProvider.overrideWithValue(
            (hostd ?? HostdControlClient(discoverEndpoint: () async => null)) as dynamic,
          ),
          workspaceNotifierProvider.overrideWith((ref) => WorkspaceNotifier(db, bus)),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: home,
        ),
      ),
    );
    await tester.pumpAndSettle();
    return ProviderScope.containerOf(tester.element(find.byType(MaterialApp)));
  }

  void expectOpened(ProviderContainer container) {
    final state = container.read(workspaceNotifierProvider);
    final workspace = state.workspaces.single;
    expect(workspace.rootPath, folder.path);
    expect(workspace.displayName, folder.uri.pathSegments.lastWhere((s) => s.isNotEmpty));
    expect(state.activeWorkspaceId, workspace.id);
  }

  Future<ProviderContainer> runFlow(WidgetTester tester, Future<String?> Function() pickDirectory) async {
    late BuildContext context;
    late WidgetRef ref;
    final container = await pumpHome(
      tester,
      Consumer(
        builder: (c, r, _) {
          context = c;
          ref = r;
          return const SizedBox.shrink();
        },
      ),
    );
    await openFolderFlow(context, ref, pickDirectory: pickDirectory);
    await tester.pumpAndSettle();
    return container;
  }

  testWidgets('a picked folder becomes a workspace and the active one', (tester) async {
    final container = await runFlow(tester, () async => folder.path);

    expectOpened(container);
    expect(tester.takeException(), isNull);
  });

  // A second entry for it would be a new session: every open tab would close.
  testWidgets('picking the folder already open changes nothing', (tester) async {
    final opened = <WorkspaceOpened>[];
    bus.stream.listen((event) {
      if (event is WorkspaceOpened) opened.add(event);
    });
    late BuildContext context;
    late WidgetRef ref;
    final container = await pumpHome(
      tester,
      Consumer(
        builder: (c, r, _) {
          context = c;
          ref = r;
          return const SizedBox.shrink();
        },
      ),
    );

    await openFolderFlow(context, ref, pickDirectory: () async => folder.path);
    await tester.pumpAndSettle();
    final first = container.read(workspaceNotifierProvider).activeWorkspaceId;
    // The picker may answer with a trailing separator.
    await openFolderFlow(context, ref, pickDirectory: () async => '${folder.path}${Platform.pathSeparator}');
    await tester.pumpAndSettle();

    expectOpened(container);
    expect(container.read(workspaceNotifierProvider).activeWorkspaceId, first);
    expect(opened, hasLength(1));
  });

  testWidgets('the welcome page is headed with the product name', (tester) async {
    await pumpHome(tester, const WorkspaceWelcomePage());

    expect(find.text('AURA AI IDE'), findsOneWidget);
    expect(find.text('AURA Desktop IDE'), findsNothing);
  });

  testWidgets('a cancelled picker changes nothing', (tester) async {
    var asked = 0;
    final container = await runFlow(tester, () async {
      asked++;
      return null;
    });

    expect(asked, 1);
    expect(container.read(workspaceNotifierProvider).workspaces, isEmpty);
    expect(container.read(workspaceNotifierProvider).activeWorkspaceId, isNull);
    expect(await db.select(db.desktopWorkspaces).get(), isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('the welcome page button opens the folder the system picker returns', (tester) async {
    FilePicker.platform = _FakePicker(folder.path);
    final container = await pumpHome(tester, const WorkspaceWelcomePage());

    await tester.tap(find.text('Open Folder'));
    await tester.pumpAndSettle();

    expectOpened(container);
    expect(tester.takeException(), isNull);
  });

  // Its tabs and unsaved text are kept under its workspace id: a new id would lose sight of both,
  // and Recents would list the folder twice.
  testWidgets('reopening a recent folder returns to its workspace, tabs and unsaved text', (tester) async {
    final editor = EditorNotifier(db, bus, backupDelay: const Duration(hours: 1));
    final other = Directory.systemTemp.createTempSync('aura_open_folder_other_');
    addTearDown(() => other.deleteSync(recursive: true));
    late BuildContext context;
    late WidgetRef ref;
    final container = await pumpHome(
      tester,
      Consumer(
        builder: (c, r, _) {
          context = c;
          ref = r;
          return const SizedBox.shrink();
        },
      ),
    );

    await openFolderFlow(context, ref, pickDirectory: () async => folder.path);
    await tester.pumpAndSettle();
    final first = container.read(workspaceNotifierProvider).activeWorkspaceId!;
    await editor.openTab(tabId: 'tab-1', path: 'lib/main.dart', workspaceId: first);
    editor.setContent('tab-1', 'half-written');
    await editor.markDirty('tab-1', true);

    // Leave it for another folder, then pick it again. (A new workspace's id is the time in
    // milliseconds: let one pass, so the two ids differ.)
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 5)));
    await openFolderFlow(context, ref, pickDirectory: () async => other.path);
    await tester.pumpAndSettle();
    expect(container.read(workspaceNotifierProvider).activeWorkspaceId, isNot(first));
    await openFolderFlow(context, ref, pickDirectory: () async => folder.path);
    await tester.pumpAndSettle();

    final state = container.read(workspaceNotifierProvider);
    expect(state.activeWorkspaceId, first);
    expect(state.workspaces, hasLength(2));
    expect(state.workspaces.where((w) => w.rootPath == folder.path), hasLength(1));
    expect(editor.state.workspaceId, first);
    expect(editor.state.tabs.single.isDirty, isTrue);
    expect(editor.contentFor('tab-1'), 'half-written');
    expect(tester.takeException(), isNull);
    editor.dispose();
  });

  // Opening the folder swaps the welcome page for the workspace while the daemon is being asked,
  // so the offer must not depend on the page that started it.
  testWidgets('the welcome page offers to share the folder with a paired daemon', (tester) async {
    FilePicker.platform = _FakePicker(folder.path);
    final container = await pumpHome(
      tester,
      Consumer(
        builder: (context, ref, _) => ref.watch(workspaceNotifierProvider).activeWorkspace == null
            ? const WorkspaceWelcomePage()
            : const SizedBox.shrink(),
      ),
      hostd: _PairedHostd(),
    );

    await tester.tap(find.text('Open Folder'));
    // The folder is open and the welcome page gone while the daemon has not answered yet.
    await tester.pump();
    await tester.pump();
    expectOpened(container);
    expect(find.byType(WorkspaceWelcomePage), findsNothing);
    expect(find.text('Share this folder with AURA?'), findsNothing);

    await tester.pump(const Duration(milliseconds: 1));
    await tester.pumpAndSettle();
    expect(find.text('Share this folder with AURA?'), findsOneWidget);

    await tester.tap(find.text('Not now'));
    await tester.pumpAndSettle();
    expect(find.text('Share this folder with AURA?'), findsNothing);
    expect(container.read(workspaceNotifierProvider).hostdRoots, isEmpty);
    expect(tester.takeException(), isNull);
  });

  // Opening a folder inside a shared one used to ask to share it again (desktop test, 2026-12-30).
  testWidgets('a folder that is shared already opens without a question, with the trust it has', (tester) async {
    late BuildContext context;
    late WidgetRef ref;
    final container = await pumpHome(
      tester,
      Consumer(
        builder: (c, r, _) {
          context = c;
          ref = r;
          return const SizedBox.shrink();
        },
      ),
      hostd: _PairedHostd(shared: (trusted: true)),
    );

    unawaited(openFolderFlow(context, ref, pickDirectory: () async => folder.path));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1));
    await tester.pumpAndSettle();

    expectOpened(container);
    expect(find.text('Share this folder with AURA?'), findsNothing);
    final root = container.read(workspaceNotifierProvider).hostdRoots.single;
    expect((root.path, root.trusted), (folder.path, true));
  });

  test('granting a folder that is already granted does not list it twice', () {
    final once = withGrantedRoot(const [], folder.path);
    expect(once.single.path, folder.path);
    expect(once.single.trusted, isFalse);

    expect(withGrantedRoot(once, folder.path), hasLength(1));
    expect(withGrantedRoot(once, '${folder.path}${Platform.pathSeparator}'), hasLength(1));
    const trusted = HostdRoot(path: '/elsewhere', trusted: true);
    expect(withGrantedRoot(const [trusted], folder.path).map((r) => r.path), ['/elsewhere', folder.path]);
  });
}
