// Phone Engineer tab, phase 1, Task 8: where a new code session works (a folder on the person's
// computer, or no code) and its first message.

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/git_init_prompt.dart';
import 'package:aura_client/features/engineering/presentation/new_session_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

PairedComputers _pc({required bool online}) =>
    PairedComputers(computers: [PairedComputer(linkId: 'l1', name: 'Office PC', online: online)]);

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

  /// What the computer answers now (null: unreachable), and how often it was asked.
  HostFolders? answer;
  var asked = 0;

  /// Opens the sheet from a button, on a computer answering [folders] (null: unreachable).
  Future<void> open(
    WidgetTester tester, {
    HostFolders? folders = _computer,
    PairedComputers? paired,
    Locale locale = const Locale('en'),
  }) async {
    answer = folders;
    asked = 0;
    tester.view.physicalSize = const Size(420, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        hostFoldersProvider.overrideWith((ref) async {
          asked++;
          return answer ?? (throw StateError('unreachable'));
        }),
        pairedComputersProvider.overrideWith((ref) async => paired ?? _pc(online: true)),
        engineerFolderAccountProvider.overrideWithValue('u1'),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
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

  testWidgets('the computer is named, and one status says what is missing with the step that is left', (tester) async {
    for (final (locale, l10n) in [(const Locale('en'), _en), (const Locale('ar'), _ar)]) {
      for (final (folders, paired, status, step) in [
        (
          const HostFolders(connected: false),
          _pc(online: true),
          l10n.engineerComputerFileAccessOff,
          l10n.engineerComputerStepStart,
        ),
        (
          const HostFolders(connected: true, remoteControl: false),
          _pc(online: true),
          l10n.engineerComputerControlOff,
          l10n.engineerComputerStepControl,
        ),
        (
          const HostFolders(connected: true, remoteControl: true),
          _pc(online: true),
          l10n.engineerComputerNoFolder,
          l10n.engineerComputerStepFolder,
        ),
        (
          const HostFolders(connected: false),
          _pc(online: false),
          l10n.engineerComputerIsOffline,
          l10n.engineerComputerStepOpen,
        ),
      ]) {
        await open(tester, folders: folders, paired: paired, locale: locale);
        expect(find.text('Office PC'), findsOneWidget);
        expect(find.text(status), findsOneWidget, reason: status);
        expect(find.text(step), findsOneWidget, reason: status);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox());
      }
      await open(tester, locale: locale);
      expect(find.text(l10n.engineerComputerReady), findsOneWidget);
      expect(find.byKey(const ValueKey('new-session-computer-step')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets('a computer that is not ready picks nothing for the person: Start waits for a choice', (tester) async {
    await open(tester, folders: const HostFolders(connected: false));
    await tester.tap(find.text('Office PC'));
    await tester.pumpAndSettle();
    await write(tester, 'Hello');
    expect(startButton(tester).onPressed, isNull);

    await tester.ensureVisible(find.text(_en.engineerWhereNoCode));
    await tester.tap(find.text(_en.engineerWhereNoCode));
    await tester.pumpAndSettle();
    final request = await startAndRead(tester);
    expect(request!.workspaceRoot, isNull);
    expect(request.message, 'Hello');
  });

  testWidgets('Check again finds the computer ready and picks it', (tester) async {
    await open(tester, folders: const HostFolders(connected: false));
    await write(tester, 'Hello');
    answer = _computer;
    await tester.tap(find.byKey(const ValueKey('new-session-check-again')));
    await tester.pumpAndSettle();

    expect(find.text(_en.engineerComputerReady), findsOneWidget);
    expect((await startAndRead(tester))!.workspaceRoot, '/home/me/api');
  });

  testWidgets('the sheet asks the computer again each time it opens', (tester) async {
    await open(tester);
    expect(asked, 2, reason: 'once to build, once because it opened');
  });

  testWidgets('a check that cannot reach the server says so and offers another look', (tester) async {
    await open(tester, folders: null);
    expect(find.text(_en.engineerDesktopCheckFailed), findsOneWidget);
    expect(find.byKey(const ValueKey('new-session-check-again')), findsOneWidget);
    await write(tester, 'Hello');
    expect(startButton(tester).onPressed, isNull);
  });

  testWidgets('with no computer paired it says so and offers to pair one', (tester) async {
    await open(tester, folders: const HostFolders(connected: false), paired: const PairedComputers(computers: []));
    expect(find.text(_en.engineerComputerNonePaired), findsOneWidget);
    expect(find.byKey(const ValueKey('new-session-pair')), findsOneWidget);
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
