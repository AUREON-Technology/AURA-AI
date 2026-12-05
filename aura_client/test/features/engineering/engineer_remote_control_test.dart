// Phone Engineer tab: Remote Control lists the paired computers and whether each is online.

import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_remote_control_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Repo implements HostDevicesRepository {
  _Repo(this.result);

  PairedComputers result;
  final disconnected = <String>[];

  @override
  Future<PairedComputers> list() async => result;

  @override
  Future<void> disconnect(String deviceId) async {
    disconnected.add(deviceId);
    result = PairedComputers(computers: [
      for (final c in result.computers)
        if (c.deviceId != deviceId) c,
    ]);
  }
}

void main() {
  test('rows without an id are dropped and names are trimmed', () {
    expect(PairedComputer.tryParse({'name': 'x'}), isNull);
    final c = PairedComputer.tryParse({'device_id': 'd', 'name': '  Desk ', 'online': true, 'remote_control': false})!;
    expect((c.name, c.online, c.remoteControl), ('Desk', true, false));
    expect(PairedComputer.tryParse({'device_id': 'd', 'name': ' '})!.name, isNull);
  });

  Future<_Repo> pump(WidgetTester tester, PairedComputers result) async {
    final repo = _Repo(result);
    await tester.pumpWidget(ProviderScope(
      overrides: [hostDevicesRepositoryProvider.overrideWithValue(repo)],
      child: const MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: EngineerRemoteControlPage(),
      ),
    ));
    await tester.pumpAndSettle();
    return repo;
  }

  testWidgets('online and offline computers say so in words, with last seen for the offline one', (tester) async {
    await pump(
      tester,
      PairedComputers(computers: [
        const PairedComputer(deviceId: 'a', name: 'Work desktop', online: true, remoteControl: true),
        PairedComputer(deviceId: 'b', name: 'Laptop', online: false, lastSeen: DateTime(2026, 12, 4, 9, 30)),
        const PairedComputer(deviceId: 'c', name: null, online: false),
      ]),
    );
    expect(find.text('Work desktop'), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('status-a'))).data, _en.engineerRcOnline);
    expect(find.text(_en.engineerRcRemoteOn), findsOneWidget);
    expect(tester.widget<Text>(find.byKey(const Key('status-b'))).data, startsWith(_en.engineerRcOffline));
    expect(tester.widget<Text>(find.byKey(const Key('status-b'))).data, contains('Dec 4'));
    expect(tester.widget<Text>(find.byKey(const Key('status-c'))).data, _en.engineerRcOffline);
    expect(find.text(_en.engineerRcUnnamed), findsOneWidget);
    expect(find.text(_en.engineerRcCommandsAlwaysAsk), findsOneWidget);
  });

  testWidgets('with none paired it says how to pair, not an error', (tester) async {
    await pump(tester, const PairedComputers(computers: []));
    expect(find.byKey(const Key('rc-none')), findsOneWidget);
    expect(find.text(_en.engineerRcNoneMessage), findsOneWidget);
  });

  testWidgets('an older server says it cannot list computers, not "none paired"', (tester) async {
    await pump(tester, const PairedComputers(computers: [], supported: false));
    expect(find.byKey(const Key('rc-old-server')), findsOneWidget);
    expect(find.byKey(const Key('rc-none')), findsNothing);
  });

  testWidgets('disconnect asks first, then unpairs and refreshes', (tester) async {
    final repo = await pump(
      tester,
      const PairedComputers(computers: [PairedComputer(deviceId: 'a', name: 'Work desktop', online: true)]),
    );
    await tester.tap(find.byKey(const Key('disconnect-a')));
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerRcDisconnectTitle('Work desktop')), findsOneWidget);
    expect(repo.disconnected, isEmpty, reason: 'nothing happens before the person confirms');
    await tester.tap(find.byKey(const Key('confirm-disconnect')));
    await tester.pumpAndSettle();
    expect(repo.disconnected, ['a']);
    expect(find.text('Work desktop'), findsNothing);
  });

  testWidgets('auto-approve of file edits is shown as not available', (tester) async {
    await pump(tester, const PairedComputers(computers: []));
    expect(
      find.descendant(of: find.byType(AuraUnavailable), matching: find.text(_en.engineerRcAutoApprove)),
      findsOneWidget,
    );
  });
}
