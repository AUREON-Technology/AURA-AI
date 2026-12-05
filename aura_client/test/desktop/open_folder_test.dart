// Open Folder as one function, shared by the welcome page and (later) the File menu.
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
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

  Future<ProviderContainer> pumpHome(WidgetTester tester, Widget home) async {
    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          databaseProvider.overrideWithValue(db),
          // No daemon, whatever this machine's own config directory holds. (`dynamic`: the
          // analyzer resolves the provider's conditional export to the web stub.)
          hostdControlClientProvider.overrideWithValue(
            HostdControlClient(discoverEndpoint: () async => null) as dynamic,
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
}
