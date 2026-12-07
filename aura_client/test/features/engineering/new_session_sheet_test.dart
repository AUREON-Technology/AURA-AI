// Phone Engineer tab, phase 1, Task 8: where a new code session works (a folder on the person's
// computer, or no code) and its first message.

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/engineering/presentation/git_init_prompt.dart';
import 'package:aura_client/features/engineering/presentation/new_session_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

const _computer = HostFolders(
  connected: true,
  remoteControl: true,
  roots: [
    HostFolder(path: '/home/me/api', trusted: true, isGit: true),
    HostFolder(path: '/home/me/notes', trusted: true, isGit: false),
  ],
);

const _start = ValueKey('new-session-start');
const _message = ValueKey('new-session-message');

void main() {
  late Future<NewSessionRequest?> result;

  setUp(() => SharedPreferences.setMockInitialValues({}));

  /// Opens the sheet from a button, on a computer answering [folders] (null: unreachable).
  Future<void> open(WidgetTester tester, {HostFolders? folders = _computer}) async {
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        hostFoldersProvider.overrideWith((ref) async => folders ?? (throw StateError('unreachable'))),
        engineerFolderAccountProvider.overrideWithValue('u1'),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: Builder(
            builder: (context) => TextButton(
              onPressed: () => result = showNewSessionSheet(context),
              child: const Text('open'),
            ),
          ),
        ),
      ),
    ));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
  }

  Future<void> write(WidgetTester tester, String text) async {
    await tester.enterText(find.byKey(_message), text);
    await tester.pump();
  }

  Future<NewSessionRequest?> startAndRead(WidgetTester tester) async {
    await tester.ensureVisible(find.byKey(_start));
    await tester.tap(find.byKey(_start));
    await tester.pumpAndSettle();
    return result;
  }

  AuraButton startButton(WidgetTester tester) => tester.widget<AuraButton>(find.byKey(_start));

  testWidgets('with a computer, its folders are listed and the chosen one is returned', (tester) async {
    await open(tester);
    expect(find.text('/home/me/api'), findsOneWidget);
    expect(find.text('/home/me/notes'), findsOneWidget);

    await tester.tap(find.text('/home/me/notes'));
    await tester.pumpAndSettle();
    await write(tester, '  Fix the login test  ');

    final request = await startAndRead(tester);
    expect(request!.message, 'Fix the login test');
    expect(request.workspaceRoot, '/home/me/notes');
  });

  testWidgets('the folder remembered from before is preselected', (tester) async {
    SharedPreferences.setMockInitialValues({EngineerRemoteFolderChoice.keyFor('u1'): '/home/me/notes'});
    await open(tester);
    await write(tester, 'Tidy up');

    expect((await startAndRead(tester))!.workspaceRoot, '/home/me/notes');
  });

  testWidgets('a folder that is not a repository offers to initialize git there', (tester) async {
    await open(tester);
    expect(find.byType(CompactGitInitRow), findsNothing, reason: 'the first folder is a repository');

    await tester.tap(find.text('/home/me/notes'));
    await tester.pumpAndSettle();
    expect(find.byType(CompactGitInitRow), findsOneWidget);
  });

  testWidgets('no code can be chosen even with a computer, and sends no folder', (tester) async {
    await open(tester);
    await tester.tap(find.text(_en.engineerWhereNoCode));
    await tester.pumpAndSettle();
    expect(find.text('/home/me/api'), findsNothing);
    await write(tester, 'Explain closures');

    expect((await startAndRead(tester))!.workspaceRoot, isNull);
  });

  testWidgets('without a usable computer, Computer says why and cannot be chosen; No code is selected',
      (tester) async {
    for (final (folders, words) in [
      (const HostFolders(connected: false), _en.engineerDesktopNotConnected),
      (const HostFolders(connected: true, remoteControl: false), _en.engineerDesktopRemoteOff),
      (const HostFolders(connected: true, remoteControl: true), _en.engineerDesktopNoFolders),
      (null, _en.engineerDesktopCheckFailed),
    ]) {
      await open(tester, folders: folders);
      expect(find.text(words), findsOneWidget, reason: words);
      await tester.tap(find.text(_en.engineerWhereComputer));
      await tester.pumpAndSettle();
      await write(tester, 'Hello');

      expect((await startAndRead(tester))!.workspaceRoot, isNull, reason: words);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('Cloud is shown as not available', (tester) async {
    await open(tester);

    expect(
      find.ancestor(of: find.text(_en.engineerWhereCloud), matching: find.byType(AuraUnavailable)),
      findsOneWidget,
    );
  });

  testWidgets('Start stays disabled while the message is blank', (tester) async {
    await open(tester);
    expect(startButton(tester).onPressed, isNull);

    await write(tester, '   ');
    expect(startButton(tester).onPressed, isNull);

    await write(tester, 'Go');
    expect(startButton(tester).onPressed, isNotNull);
  });

  testWidgets('closing the sheet returns null', (tester) async {
    await open(tester);
    await write(tester, 'Never mind');
    await tester.tapAt(const Offset(10, 10));
    await tester.pumpAndSettle();

    expect(await result, isNull);
  });
}
