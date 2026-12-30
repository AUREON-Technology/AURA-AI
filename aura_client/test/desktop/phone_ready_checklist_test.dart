// File access on the computer: asked once whether it starts with AURA, Stop respected, and the
// three things a phone needs in one list (Settings > Remote Control and the pairing dialog).

import 'dart:async';

import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/file_access.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/hostd/hostd_providers.dart' as hostd show HostdRoot;
import 'package:aura_client/core/hostd/hostd_supervisor.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/host/host_panel.dart';
import 'package:aura_client/desktop/remote/phone_ready_checklist.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/desktop/remote/remote_control_dialog.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _server = 'https://aura.test';

/// This computer's daemon: on or off, and what `/status` says while it is on.
class _Computer {
  bool on = false;
  bool paired = true;
  bool control = true;
  List<String> roots = [r'C:\Work\shop'];
  int shutdowns = 0;

  HostdStatusSnapshot get status => on
      ? HostdStatusSnapshot(
          reachable: true,
          authenticated: paired,
          backendConnected: paired,
          backendUrl: _server,
          remoteControl: control,
          roots: [for (final path in roots) hostd.HostdRoot(path: path, trusted: true)],
        )
      : HostdStatusSnapshot(reachable: false);
}

class _Supervisor extends HostdSupervisor {
  _Supervisor(this.computer);
  final _Computer computer;
  final started = <String>[];
  bool _here = false;
  final _ends = StreamController<HostdExit>.broadcast();

  @override
  Stream<HostdExit> get exits => _ends.stream;

  @override
  bool get isSpawnedHere => _here;

  @override
  Future<void> start(String executablePath) async {
    started.add(executablePath);
    computer.on = true;
    _here = true;
  }

  @override
  void stop() {
    computer.on = false;
    _here = false;
    _ends.add(const HostdExit(code: null, stoppedHere: true));
  }
}

class _Client extends HostdControlClient {
  _Client(this.computer);
  final _Computer computer;

  @override
  Future<Map<String, dynamic>> status() async => computer.on ? {} : throw HostdControlUnavailable('off');

  @override
  Future<void> shutdown() async {
    computer.shutdowns++;
    computer.on = false;
  }
}

class _Path extends HostdExecutablePathNotifier {
  _Path(this.saved);
  final String saved;

  @override
  Future<String?> build() async => saved;

  @override
  Future<void> set(String path) async => state = AsyncData(path.isEmpty ? r'C:\AURA\aura_hostd.exe' : path);
}

class _Url extends BackendUrlNotifier {
  @override
  String build() => _server;
}

void main() {
  late AppDatabase db;
  late _Computer computer;
  late _Supervisor supervisor;
  late ProviderContainer container;

  setUpAll(EncryptionService.init);
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    computer = _Computer();
    supervisor = _Supervisor(computer);
  });
  tearDown(() => db.close());

  Future<AppLocalizations> pump(
    WidgetTester tester, {
    Widget child = const PhoneReadyChecklist(),
    Locale locale = const Locale('en'),
    String saved = r'C:\AURA\aura_hostd.exe',
    double width = 440,
  }) async {
    tester.view.physicalSize = Size(width, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        databaseProvider.overrideWithValue(db),
        backendUrlProvider.overrideWith(_Url.new),
        hostdStatusProvider.overrideWith((ref) => Stream.value(computer.status)),
        hostdSupervisorProvider.overrideWithValue(supervisor),
        hostdSupervisorStateProvider.overrideWith((ref) => Stream.value(HostdSupervisorState.idle)),
        hostdControlClientProvider.overrideWithValue(_Client(computer)),
        hostdExecutablePathProvider.overrideWith(() => _Path(saved)),
        linkedPhonesProvider.overrideWith((ref) async => const []),
        bundledHostdPathProvider.overrideWithValue(r'C:\AURA\aura_hostd.exe'),
      ],
    );
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      ),
    ));
    await tester.pumpAndSettle();
    return lookupAppLocalizations(locale);
  }

  /// Drift's stream-close timer fires inside the test.
  Future<void> unmount(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox.shrink());
    container.dispose();
    await tester.pump(const Duration(milliseconds: 1));
    await tester.pump(const Duration(milliseconds: 1));
  }

  Finder inRow(String row, Finder finder) => find.descendant(of: find.byKey(Key('phone-ready-$row')), matching: finder);
  bool done(WidgetTester tester, String row) =>
      tester.widget<Icon>(inRow(row, find.byType(Icon)).first).icon == Icons.check_circle;

  /// Not pumpAndSettle: the button spins while its question is open.
  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> tap(WidgetTester tester, Finder finder) async {
    await tester.tap(finder);
    await settle(tester);
  }

  testWidgets('the first Start asks once; Always is kept and later starts do not ask', (tester) async {
    final l10n = await pump(tester);
    await tap(tester, find.byKey(const Key('phone-ready-start')));
    expect(find.text(l10n.fileAccessAskTitle), findsOneWidget);
    expect(supervisor.started, isEmpty, reason: 'nothing starts before the answer');

    await tap(tester, find.text(l10n.fileAccessAskAlways));
    expect(supervisor.started, hasLength(1));
    expect(find.text(l10n.fileAccessOnWithApp), findsOneWidget);
    expect(container.read(fileAccessStartProvider).value?.withApp, isTrue);

    await tap(tester, find.byKey(const Key('phone-ready-stop')));
    await tap(tester, find.byKey(const Key('phone-ready-start')));
    expect(find.text(l10n.fileAccessAskTitle), findsNothing);
    expect(supervisor.started, hasLength(2));
    await unmount(tester);
  });

  testWidgets('"Just this time" starts it now and not with AURA', (tester) async {
    final l10n = await pump(tester);
    await tap(tester, find.byKey(const Key('phone-ready-start')));
    // Clicking beside the question is not an answer.
    await tester.tapAt(const Offset(5, 5));
    await settle(tester);
    expect(find.text(l10n.fileAccessAskTitle), findsOneWidget);

    await tap(tester, find.text(l10n.fileAccessAskOnce));
    expect(supervisor.started, hasLength(1));
    expect(find.text(l10n.fileAccessOn), findsOneWidget);
    expect(container.read(fileAccessStartProvider).value?.withApp, isFalse);
    await unmount(tester);
  });

  testWidgets('Stop keeps it off for the next opening until Start, and says when it was', (tester) async {
    SharedPreferences.setMockInitialValues({FileAccessStartNotifier.withAppKey: true});
    computer.on = true; // started by an earlier run of the app
    await pump(tester);
    await tap(tester, find.byKey(const Key('phone-ready-stop')));

    expect(computer.shutdowns, 1, reason: 'not started here, so it is asked to stop');
    expect(container.read(fileAccessStartProvider).value?.startsNow, isFalse);
    expect(find.textContaining('You turned it off on'), findsOneWidget);

    await tap(tester, find.byKey(const Key('phone-ready-start')));
    expect(container.read(fileAccessStartProvider).value?.startsNow, isTrue);
    await unmount(tester);
  });

  testWidgets('each of the three says whether it is done, in both languages, at a narrow width', (tester) async {
    for (final locale in AppLocalizations.supportedLocales) {
      for (final (set, access, control, folder) in <(void Function(), bool, bool, bool)>[
        (() => computer = _Computer(), false, false, false),
        (() => computer = _Computer()..on = true, true, true, true),
        (() => computer = _Computer()
          ..on = true
          ..control = false, true, false, true),
        (() => computer = _Computer()
          ..on = true
          ..roots = [], true, true, false),
        (() => computer = _Computer()
          ..on = true
          ..paired = false, false, true, true),
      ]) {
        set();
        final l10n = await pump(tester, locale: locale, width: 320);
        expect(done(tester, 'access'), access);
        expect(done(tester, 'control'), control);
        expect(done(tester, 'folder'), folder);
        final all = access && control && folder;
        expect(find.text(all ? l10n.phoneReadyDone : l10n.phoneReadyIntro), findsOneWidget);
        expect(tester.takeException(), isNull, reason: '$locale');
        await unmount(tester);
      }
    }
  });

  testWidgets('the Host panel says how it ended, and offers the copy that came with AURA', (tester) async {
    SharedPreferences.setMockInitialValues({
      FileAccessStartNotifier.withAppKey: false,
      FileAccessEndNotifier.key:
          FileAccessEnd(at: DateTime(2026, 12, 30, 1, 25), kind: FileAccessEndKind.closed).encode(),
    });
    final l10n = await pump(tester, child: const HostPanel(), saved: r'D:\old\aura_hostd.exe');
    expect(find.text(l10n.hostStatusNotRunning), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('host-last-end'))).data, contains('Dec 30'));
    expect(find.text(l10n.fileAccessOtherCopy(r'D:\old\aura_hostd.exe')), findsOneWidget);

    await tap(tester, find.byKey(const Key('file-access-use-bundled')));
    expect(find.byKey(const Key('file-access-other-copy')), findsNothing);
    expect(supervisor.started, isEmpty, reason: 'it was off, and choosing a copy does not turn it on');
    await unmount(tester);
  });

  testWidgets('replacing a copy that is running restarts file access with the bundled one', (tester) async {
    computer.on = true;
    await pump(tester, saved: r'D:\old\aura_hostd.exe');
    await tap(tester, find.byKey(const Key('file-access-use-bundled')));
    expect(computer.shutdowns, 1);
    expect(supervisor.started, [r'C:\AURA\aura_hostd.exe']);
    await unmount(tester);
  });

  testWidgets('the pairing dialog shows the list and the words the phone uses', (tester) async {
    computer.on = true;
    computer.control = false;
    final l10n = await pump(tester, child: const RemoteControlDialog(), width: 700);
    expect(find.byType(PhoneReadyChecklist), findsOneWidget);
    expect(done(tester, 'control'), isFalse);
    // The directions name what the phone really shows.
    expect(l10n.ideRemoteIntro, allOf(contains(l10n.sideMenuSettings), contains(l10n.computersTitle), contains(l10n.codeGetPairCode)));
    final ar = lookupAppLocalizations(const Locale('ar'));
    expect(ar.ideRemoteIntro, allOf(contains(ar.sideMenuSettings), contains(ar.computersTitle), contains(ar.codeGetPairCode)));
    await unmount(tester);
  });

  testWidgets('the switch changes whether it starts with AURA', (tester) async {
    await pump(tester, child: const FileAccessWithAppSwitch());
    await tap(tester, find.byKey(const Key('file-access-with-app')));
    expect(container.read(fileAccessStartProvider).value?.withApp, isTrue);
    await tap(tester, find.byKey(const Key('file-access-with-app')));
    expect(container.read(fileAccessStartProvider).value?.withApp, isFalse);
    await unmount(tester);
  });
}
