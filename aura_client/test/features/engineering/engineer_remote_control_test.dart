// Settings > Connected apps > Computers: every computer once, stopping phone control, signing one out,
// and the steps to add one.

import 'dart:async';

import 'package:aura_client/core/auth/desktop_devices_client.dart';
import 'package:aura_client/features/engineering/presentation/hostd_pairing_flow.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/computers_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Repo implements HostDevicesRepository {
  _Repo(this.result);

  PairedComputers result;
  final disconnected = <String>[];

  /// When set, the list waits on it: the page stays loading.
  Completer<void>? hold;

  @override
  Future<PairedComputers> list() async {
    await hold?.future;
    return result;
  }

  final reconnected = <String>[];

  @override
  Future<void> reconnect(String linkId) async => reconnected.add(linkId);

  PairingState state = PairingState.pending;
  bool failCreate = false;
  int keysMade = 0;

  @override
  Future<PairingKey> createKey() async {
    if (failCreate) throw StateError('429');
    keysMade++;
    return PairingKey(pairingId: 'p$keysMade', key: 'A7K92XMNPQR3', expiresIn: const Duration(minutes: 10));
  }

  @override
  Future<PairingProgress> pairingProgress(String pairingId) async =>
      PairingProgress(state, desktopName: state == PairingState.linked ? 'ANAS-PC' : null);

  @override
  Future<void> disconnect(String linkId) async {
    disconnected.add(linkId);
    result = PairedComputers(computers: [
      for (final c in result.computers)
        if (c.linkId != linkId) c,
    ]);
  }
}

class _Devices implements DesktopDevicesClient {
  _Devices(this.devices);

  List<DesktopDevice> devices;
  final revoked = <String>[];
  bool failList = false;
  bool failRevoke = false;

  @override
  Future<List<DesktopDevice>> list() async => failList ? throw StateError('down') : devices;

  @override
  Future<void> revoke(String deviceId) async {
    if (failRevoke) throw StateError('no');
    revoked.add(deviceId);
    devices = [for (final d in devices) if (d.deviceId != deviceId) d];
  }
}

void main() {
  test('rows without an id are dropped and names are trimmed', () {
    expect(PairedComputer.tryParse({'device_name': 'x'}), isNull);
    final c = PairedComputer.tryParse({'link_id': 'd', 'device_name': '  Desk ', 'online': true, 'remote_control': false})!;
    expect((c.name, c.online, c.remoteControl), ('Desk', true, false));
    expect(PairedComputer.tryParse({'link_id': 'd', 'device_name': ' '})!.name, isNull);
  });

  Future<_Repo> pump(
    WidgetTester tester,
    PairedComputers result, {
    String locale = 'en',
    double? width,
    Completer<void>? hold,
    _Devices? devices,
  }) async {
    if (width != null) {
      tester.view
        ..physicalSize = Size(width, 900)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
    }
    final repo = _Repo(result)..hold = hold;
    await tester.pumpWidget(ProviderScope(
      overrides: [
        hostDevicesRepositoryProvider.overrideWithValue(repo),
        desktopDevicesClientProvider.overrideWithValue(devices ?? _Devices(const [])),
      ],
      child: MaterialApp(
        locale: Locale(locale),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const ComputersPage(pairPollInterval: Duration(milliseconds: 50)),
      ),
    ));
    if (hold == null) await tester.pumpAndSettle();
    return repo;
  }

  testWidgets('online and offline computers say so in words, with last seen for the offline one', (tester) async {
    await pump(
      tester,
      PairedComputers(computers: [
        const PairedComputer(linkId: 'a', name: 'Work desktop', online: true, remoteControl: true),
        PairedComputer(linkId: 'b', name: 'Laptop', online: false, lastSeen: DateTime(2026, 12, 4, 9, 30)),
        const PairedComputer(linkId: 'c', name: null, online: false),
      ]),
    );
    expect(find.text('Work desktop'), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('status-a'))).data, _en.engineerRcOnline);
    expect(find.text(_en.computersControlled), findsNWidgets(3));
    expect(tester.widget<Text>(find.byKey(const Key('status-b'))).data, startsWith(_en.engineerRcOffline));
    expect(tester.widget<Text>(find.byKey(const Key('status-b'))).data, contains('Dec 4'));
    expect(tester.widget<Text>(find.byKey(const Key('status-c'))).data, _en.engineerRcOffline);
    expect(find.text(_en.engineerRcUnnamed), findsOneWidget);
    // No switch nobody can move: when AURA asks is set in Settings, Permissions.
    expect(find.byType(Switch), findsNothing);
  });

  testWidgets('with none paired it says how to pair, not an error', (tester) async {
    await pump(tester, const PairedComputers(computers: []));
    expect(find.byKey(const Key('rc-none')), findsOneWidget);
    expect(find.text(_en.computersNoneHint), findsOneWidget);
    expect(find.text(_en.computersStepInstall), findsOneWidget);
    expect(find.text(_en.computersStepAllow), findsOneWidget);
  });

  testWidgets('an older server says it cannot list computers, not "none paired"', (tester) async {
    await pump(tester, const PairedComputers(computers: [], supported: false));
    expect(find.byKey(const Key('rc-old-server')), findsOneWidget);
    expect(find.byKey(const Key('rc-none')), findsNothing);
  });

  testWidgets('stopping phone control asks first, then unpairs and refreshes', (tester) async {
    final repo = await pump(
      tester,
      const PairedComputers(computers: [PairedComputer(linkId: 'a', name: 'Work desktop', online: true)]),
    );
    await tester.tap(find.byKey(const Key('disconnect-a')));
    await tester.pumpAndSettle();
    expect(find.text(_en.computersStopTitle('Work desktop')), findsOneWidget);
    expect(repo.disconnected, isEmpty, reason: 'nothing happens before the person confirms');
    await tester.tap(find.byKey(const Key('confirm-disconnect')));
    await tester.pumpAndSettle();
    expect(repo.disconnected, ['a']);
    expect(find.text('Work desktop'), findsNothing);
  });

  testWidgets('pairing shows the key, then says the desktop is connected', (tester) async {
    final repo = await pump(tester, const PairedComputers(computers: []));
    await tester.tap(find.byKey(const Key('pair-desktop')));
    await tester.pump();
    await tester.pump();
    expect(tester.widget<SelectableText>(find.byKey(const Key('pair-key'))).data, 'A7K9-2XMN-PQR3');
    expect(find.text(_en.engineerRcKeyHelp), findsOneWidget);
    repo.state = PairingState.linked;
    await tester.pump(const Duration(milliseconds: 60));
    await tester.pump();
    expect(find.text(_en.engineerRcKeyLinked('ANAS-PC')), findsOneWidget);
  });

  testWidgets('an expired key says so and offers a new one', (tester) async {
    final repo = await pump(tester, const PairedComputers(computers: []));
    await tester.tap(find.byKey(const Key('pair-desktop')));
    await tester.pump();
    await tester.pump();
    repo.state = PairingState.expired;
    await tester.pump(const Duration(milliseconds: 60));
    await tester.pump();
    expect(find.byKey(const Key('pair-expired')), findsOneWidget);
    repo.state = PairingState.pending;
    await tester.tap(find.byKey(const Key('pair-new-key')));
    await tester.pump();
    await tester.pump();
    expect(repo.keysMade, 2);
    expect(find.byKey(const Key('pair-key')), findsOneWidget);
  });

  testWidgets('a key that could not be made says so', (tester) async {
    final repo = await pump(tester, const PairedComputers(computers: []));
    repo.failCreate = true;
    await tester.tap(find.byKey(const Key('pair-desktop')));
    await tester.pump();
    await tester.pump();
    expect(find.byKey(const Key('pair-failed')), findsOneWidget);
  });

  testWidgets('an older server shows no Pair button', (tester) async {
    await pump(tester, const PairedComputers(computers: [], supported: false));
    expect(find.byKey(const Key('pair-desktop')), findsNothing);
  });

  testWidgets('an idle link says so and reconnects with one tap', (tester) async {
    final repo = await pump(
      tester,
      const PairedComputers(computers: [PairedComputer(linkId: 'a', name: 'Work desktop', online: true, idle: true)]),
    );
    expect(tester.widget<Text>(find.byKey(const Key('status-a'))).data, _en.engineerRcIdle);
    await tester.tap(find.byKey(const Key('reconnect-a')));
    await tester.pumpAndSettle();
    expect(repo.reconnected, ['a']);
  });

  testWidgets('an active link offers no Reconnect', (tester) async {
    await pump(tester, const PairedComputers(computers: [PairedComputer(linkId: 'a', name: 'Desk', online: true)]));
    expect(find.byKey(const Key('reconnect-a')), findsNothing);
  });

  group('one computer, once', () {
    const desk = PairedComputer(linkId: 'a', name: 'ANAS-PC', online: true, remoteControl: true);
    DesktopDevice signIn(String id, String name, {String kind = 'app', String? link}) =>
        DesktopDevice(deviceId: id, kind: kind, name: name, linkId: link, createdAt: DateTime(2026, 12, 3));

    testWidgets('its sign-ins are part of its card, and signing it out also ends phone control', (tester) async {
      final devices = _Devices([
        signIn('app', 'ANAS-PC', link: 'a'),
        signIn('helper', 'ANAS-PC', kind: 'daemon', link: 'a'),
        signIn('old', 'LAPTOP'),
      ]);
      final repo = await pump(tester, const PairedComputers(computers: [desk]), devices: devices);
      expect(find.text('ANAS-PC'), findsOneWidget);
      expect(find.byKey(const Key('sign-in-old')), findsOneWidget);
      expect(find.byKey(const Key('sign-in-app')), findsNothing);

      await tester.tap(find.byKey(const Key('sign-out-a')));
      await tester.pumpAndSettle();
      expect(find.text(_en.computersSignOutTitle('ANAS-PC')), findsOneWidget);
      expect([...devices.revoked, ...repo.disconnected], isEmpty, reason: 'nothing before the person confirms');
      await tester.tap(find.byKey(const Key('confirm-sign-out')));
      await tester.pumpAndSettle();
      expect(devices.revoked, ['app', 'helper']);
      expect(repo.disconnected, ['a']);
      expect(find.text('ANAS-PC'), findsNothing);
      expect(find.byKey(const Key('sign-in-old')), findsOneWidget);
    });

    testWidgets('a sign-in the server cannot place is listed apart, and signs out alone', (tester) async {
      final devices = _Devices([signIn('x', 'ANAS-PC')]);
      final repo = await pump(tester, const PairedComputers(computers: [desk]), devices: devices);
      // The same name is no proof that it is the same computer.
      expect(find.byKey(const Key('sign-out-a')), findsNothing);
      expect(find.text(_en.computersOther.toUpperCase()), findsOneWidget);
      await tester.ensureVisible(find.byKey(const Key('sign-out-x')));
      await tester.tap(find.byKey(const Key('sign-out-x')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-sign-out')));
      await tester.pumpAndSettle();
      expect(devices.revoked, ['x']);
      expect(repo.disconnected, isEmpty);
      expect(find.text(_en.computersOther.toUpperCase()), findsNothing);
    });

    testWidgets('a sign-out that fails says so and keeps the computer', (tester) async {
      final devices = _Devices([signIn('app', 'ANAS-PC', link: 'a')])..failRevoke = true;
      final repo = await pump(tester, const PairedComputers(computers: [desk]), devices: devices);
      await tester.tap(find.byKey(const Key('sign-out-a')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('confirm-sign-out')));
      await tester.pumpAndSettle();
      expect(find.text(_en.computersSignOutFailed), findsOneWidget);
      expect(repo.disconnected, isEmpty);
      expect(find.byKey(const Key('computer-a')), findsOneWidget);
    });

    testWidgets('sign-ins that did not load are said, and the computers still show', (tester) async {
      await pump(tester, const PairedComputers(computers: [desk]), devices: _Devices(const [])..failList = true);
      expect(find.byKey(const Key('computer-a')), findsOneWidget);
      expect(find.byKey(const Key('sign-ins-failed')), findsOneWidget);
    });

    testWidgets('a computer that refuses phone control says so', (tester) async {
      await pump(tester, const PairedComputers(computers: [
        PairedComputer(linkId: 'a', name: 'Desk', online: true, remoteControl: false),
      ]));
      expect(find.text(_en.engineerRcRemoteOff), findsOneWidget);
      expect(find.text(_en.computersControlled), findsNothing);
    });
  });

  group('navy redesign', () {
    testWidgets('one heading, Computers, whose + leads to the steps', (tester) async {
      await pump(tester, const PairedComputers(computers: [PairedComputer(linkId: 'a', name: 'Desk', online: true)]));
      expect(find.descendant(of: find.byType(AppBar), matching: find.text(_en.computersTitle)), findsOneWidget);
      await tester.tap(find.byKey(const Key('computers-add')));
      await tester.pumpAndSettle();
      expect(find.text(_en.computersStepPair).hitTestable(), findsOneWidget);
    });

    testWidgets('pairing is a card on the page, with Copy and the key laid out left to right', (tester) async {
      final copied = <String>[];
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') copied.add((call.arguments as Map)['text'] as String);
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));

      final repo = await pump(tester, const PairedComputers(computers: []), locale: 'ar');
      expect(find.byKey(const Key('pair-card')), findsOneWidget);
      expect(repo.keysMade, 0, reason: 'no key until the person asks for one');
      await tester.tap(find.byKey(const Key('pair-desktop')));
      await tester.pump();
      await tester.pump();
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.descendant(of: find.byKey(const Key('pair-card')), matching: find.byKey(const Key('pair-key'))), findsOneWidget);
      expect(Directionality.of(tester.element(find.byKey(const Key('pair-card')))), TextDirection.rtl);
      expect(Directionality.of(tester.element(find.byKey(const Key('pair-key')))), TextDirection.ltr);

      await tester.tap(find.byKey(const Key('pair-copy')));
      await tester.pump();
      expect(copied, ['A7K9-2XMN-PQR3']);

      await tester.tap(find.byKey(const Key('pair-close')));
      await tester.pump();
      expect(find.byKey(const Key('pair-key')), findsNothing);
      expect(find.byKey(const Key('pair-desktop')), findsOneWidget);
      await tester.pump(const Duration(seconds: 5));
    });

    testWidgets('skeleton rows while the list loads', (tester) async {
      final hold = Completer<void>();
      await pump(tester, const PairedComputers(computers: []), hold: hold);
      await tester.pump();
      expect(find.byKey(const Key('rc-loading')), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      hold.complete();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('rc-none')), findsOneWidget);
    });

    testWidgets('renders in Arabic at 320 px with an idle desktop and the key showing', (tester) async {
      await pump(
        tester,
        const PairedComputers(computers: [
          PairedComputer(linkId: 'a', name: 'A computer with a fairly long name', online: true, idle: true, remoteControl: false),
        ]),
        locale: 'ar',
        width: 320,
      );
      expect(tester.takeException(), isNull);
      await tester.tap(find.byKey(const Key('pair-desktop')));
      await tester.pump();
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(find.byKey(const Key('pair-key')), findsOneWidget);
      await tester.tap(find.byKey(const Key('pair-close')));
      await tester.pump(const Duration(seconds: 5));
    });
  });

  test('a refused pairing approval is said in words, never as the raw response', () {
    for (final status in [400, 401, 403, 404, 409, 410, 429, 500, 503]) {
      final message = pairApprovalRefusedMessage(status);
      expect(message, isNot(contains('HTTP')), reason: '$status');
      expect(message, isNot(contains('$status')), reason: '$status');
    }
    expect(pairApprovalRefusedMessage(401), _en.codePairSignInAgain);
    expect(pairApprovalRefusedMessage(503), _en.codePairServerProblem);
    expect(pairApprovalRefusedMessage(410), _en.codePairRefused);
  });
}
