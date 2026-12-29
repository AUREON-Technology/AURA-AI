// Phone Engineer tab: notification settings (switches and quiet hours) and push registration.

import 'dart:async';

import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/core/notifications/push_registration.dart';
import 'package:aura_client/core/notifications/push_token_source.dart';
import 'package:aura_client/features/engineering/data/notification_settings_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_notifications_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _FakeSettingsRepo implements NotificationSettingsRepository {
  _FakeSettingsRepo(this.stored, {this.failSave = false});

  NotificationSettings stored;
  final bool failSave;
  final saves = <NotificationSettings>[];

  @override
  Future<NotificationSettings> load() async => stored;

  @override
  Future<NotificationSettings> save(NotificationSettings settings) async {
    if (failSave) throw StateError('offline');
    saves.add(settings);
    return stored = settings;
  }

  @override
  Future<String> deviceZone() async => 'Africa/Cairo';
}

class _FakeSource implements PushTokenSource {
  _FakeSource({this.supported = true, this.state = PushPermission.notAsked, this.answer = PushPermission.granted});

  @override
  final bool supported;
  PushPermission state;
  final PushPermission answer;
  int prompts = 0;

  @override
  Future<PushPermission> permission() async => supported ? state : PushPermission.unsupported;

  @override
  Future<PushPermission> request() async {
    prompts++;
    return state = answer;
  }

  @override
  Future<String?> token() async => 'tok-1';

  @override
  Stream<String> get tokenRefreshes => const Stream.empty();

  @override
  Stream<PushOpen> get opens => const Stream.empty();

  @override
  Stream<PushAlert> get foreground => const Stream.empty();
}

class _FakeClient implements PushRegistrationClient {
  _FakeClient({this.delivering = true, this.offline = false, this.test = PushTestResult.sent});

  bool delivering;
  bool offline;
  final PushTestResult test;
  final registered = <(String, String, String)>[];
  final removed = <String>[];
  final tested = <String>[];

  @override
  Future<PushTestResult> sendTest(String deviceId) async {
    tested.add(deviceId);
    return test;
  }

  @override
  Future<PushRegistration> register({required String deviceId, required String token, required String platform}) async {
    if (offline) throw StateError('offline');
    registered.add((deviceId, token, platform));
    return PushRegistration(registered: true, delivering: delivering);
  }

  @override
  Future<bool> unregister(String deviceId) async {
    removed.add(deviceId);
    return true;
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('settings model', () {
    test('a switch is on only when every kind it covers is on, and flips them together', () {
      const s = NotificationSettings(disabledKinds: {'session_failed'});
      expect(s.isOn(EngineerAlertKinds.failed), isFalse, reason: 'one of its two kinds is off');
      final on = s.withKinds(EngineerAlertKinds.failed, on: true);
      expect(on.disabledKinds, isEmpty);
      expect(on.withKinds(EngineerAlertKinds.failed, on: false).disabledKinds, {'session_failed', 'run_failed'});
    });

    test('kinds the page does not show survive an edit', () {
      final s = NotificationSettings.fromJson({
        'kinds': {'renewal_due': false, 'approval_pending': true, 'session_finished': true},
        'quiet_hours': {'enabled': true, 'start': '23:00', 'end': '06:00', 'timezone': 'Africa/Cairo'},
      });
      final edited = s.withKinds(EngineerAlertKinds.sessionFinished, on: false);
      expect(edited.toJson()['disabled_kinds'], ['renewal_due', 'session_finished', 'task_finished']);
      expect((edited.toJson()['quiet_hours'] as Map)['timezone'], 'Africa/Cairo');
    });

    test('times go over the wire as HH:MM and an unreadable time falls back to the default window', () {
      final q = QuietHours.fromJson({'enabled': true, 'start': '23:05', 'end': '06:30', 'timezone': 'UTC'});
      expect((q.startMinute, q.endMinute), (23 * 60 + 5, 6 * 60 + 30));
      expect(q.toJson(), {'enabled': true, 'start': '23:05', 'end': '06:30', 'timezone': 'UTC'});
      expect(QuietHours.fromJson({'enabled': true, 'start': '25:00', 'end': 'x'}).startMinute, 22 * 60);
    });

    test('a server that sends no quiet hours reads as off', () {
      expect(NotificationSettings.fromJson({'kinds': {}}).quietHours.enabled, isFalse);
      expect(NotificationSettings.fromJson({'kinds': {}}).pushEnabled, isTrue);
      expect(NotificationSettings.fromJson({'kinds': {}, 'push_enabled': false}).pushEnabled, isFalse);
    });
  });

  group('page', () {
    Future<_FakeSettingsRepo> pump(
      WidgetTester tester, {
      NotificationSettings initial = const NotificationSettings(),
      bool failSave = false,
      PushPermission permission = PushPermission.granted,
      PushPermission answer = PushPermission.granted,
      _FakeClient? client,
      String locale = 'en',
    }) async {
      SharedPreferences.setMockInitialValues({});
      tester.view
        ..physicalSize = const Size(400, 1400)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final repo = _FakeSettingsRepo(initial, failSave: failSave);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          notificationSettingsRepositoryProvider.overrideWithValue(repo),
          pushTokenSourceProvider.overrideWithValue(_FakeSource(state: permission, answer: answer)),
          pushRegistrationClientProvider.overrideWithValue(client ?? _FakeClient()),
        ],
        child: MaterialApp(
          locale: Locale(locale),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const EngineerNotificationsPage(),
        ),
      ));
      await tester.pumpAndSettle();
      return repo;
    }

    testWidgets('switches show their state and saving sends every off kind', (tester) async {
      final repo = await pump(tester, initial: const NotificationSettings(disabledKinds: {'renewal_due'}));
      expect(tester.widget<SwitchListTile>(find.byKey(const Key('notif-needs-approval'))).value, isTrue);
      await tester.tap(find.byKey(const Key('notif-finished')));
      await tester.pumpAndSettle();
      expect(repo.saves.single.disabledKinds, {'renewal_due', 'session_finished', 'task_finished'});
      expect(tester.widget<SwitchListTile>(find.byKey(const Key('notif-finished'))).value, isFalse);
    });

    testWidgets('quiet hours: off hides the times; on shows them in this phone\'s zone and saves', (tester) async {
      final repo = await pump(tester);
      expect(find.byKey(const Key('quiet-from')), findsNothing);
      expect(find.byKey(const Key('quiet-schedule')), findsNothing);
      await tester.tap(find.byKey(const Key('quiet-hours-switch')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('quiet-schedule')), findsOneWidget);
      expect(find.text(_en.engineerQuietZone('Africa/Cairo')), findsOneWidget);
      // Each end of the window is edited from the Schedule row's sheet.
      await tester.tap(find.byKey(const Key('quiet-schedule')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('quiet-from')), findsOneWidget);
      expect(find.byKey(const Key('quiet-to')), findsOneWidget);
      expect(repo.saves.single.quietHours.enabled, isTrue);
      expect(repo.saves.single.quietHours.timezone, 'Africa/Cairo');
    });

    testWidgets('a failed save puts the switch back and says so', (tester) async {
      await pump(tester, failSave: true);
      await tester.tap(find.byKey(const Key('notif-failed')));
      await tester.pumpAndSettle();
      expect(tester.widget<SwitchListTile>(find.byKey(const Key('notif-failed'))).value, isTrue);
      expect(find.text(_en.engineerNotifSaveFailed), findsOneWidget);
    });

    testWidgets('refused permission is said in words', (tester) async {
      await pump(tester, permission: PushPermission.denied);
      expect(find.text(_en.engineerNotifDenied), findsOneWidget);
    });

    testWidgets('a build that cannot receive push says so', (tester) async {
      await pump(tester, permission: PushPermission.unsupported);
      expect(find.text(_en.engineerNotifUnsupported), findsOneWidget);
    });

    testWidgets('never asked: says alerts are off, and Turn on asks, registers and says they are on', (tester) async {
      final client = _FakeClient();
      await pump(tester, permission: PushPermission.notAsked, client: client);
      expect(find.text(_en.alertsOff), findsOneWidget);
      expect(client.registered, isEmpty);
      await tester.tap(find.byKey(const Key('alerts-turn-on')));
      await tester.pumpAndSettle();
      expect(find.text(_en.alertsOn), findsOneWidget);
      expect(client.registered, isNotEmpty);
    });

    testWidgets('Turn on, then refused: the page says where to allow them', (tester) async {
      await pump(tester, permission: PushPermission.notAsked, answer: PushPermission.denied);
      await tester.tap(find.byKey(const Key('alerts-turn-on')));
      await tester.pumpAndSettle();
      expect(find.text(_en.engineerNotifDenied), findsOneWidget);
    });

    testWidgets('allowed, but the server sends none yet: the page does not claim they are on', (tester) async {
      await pump(tester, client: _FakeClient(delivering: false));
      expect(find.text(_en.alertsWaiting), findsOneWidget);
      expect(find.text(_en.alertsOn), findsNothing);
      expect(find.byKey(const Key('alerts-test')), findsNothing);
    });

    testWidgets('allowed, but the server could not be reached: Retry registers', (tester) async {
      final client = _FakeClient(offline: true);
      await pump(tester, client: client);
      expect(find.text(_en.alertsNotRegistered), findsOneWidget);
      client.offline = false;
      await tester.tap(find.byKey(const Key('alerts-retry')));
      await tester.pumpAndSettle();
      expect(find.text(_en.alertsOn), findsOneWidget);
    });

    for (final (result, words) in [
      (PushTestResult.sent, _en.alertsTestSent),
      (PushTestResult.tooSoon, _en.alertsTestTooSoon),
      (PushTestResult.failed, _en.alertsTestFailed),
    ]) {
      testWidgets('test alert, ${result.name}: asks for this phone and says what happened', (tester) async {
        final client = _FakeClient(test: result);
        await pump(tester, client: client);
        await tester.tap(find.byKey(const Key('alerts-test')));
        await tester.pumpAndSettle();
        expect(client.tested, [client.registered.first.$1]);
        expect(find.text(words), findsOneWidget);
      });
    }

    testWidgets('all alerts and replies have switches, and saving either keeps the rest', (tester) async {
      final repo = await pump(tester, initial: const NotificationSettings(disabledKinds: {'renewal_due'}));
      await tester.tap(find.byKey(const Key('notif-all')));
      await tester.pumpAndSettle();
      expect(repo.saves.last.toJson(), containsPair('push_enabled', false));
      expect(find.text(_en.alertsSwitchedOff), findsOneWidget);
      expect(find.text(_en.alertsOn), findsNothing, reason: 'their own switch keeps this phone quiet');
      await tester.tap(find.byKey(const Key('notif-replies')));
      await tester.pumpAndSettle();
      expect(repo.saves.last.disabledKinds, {'renewal_due', 'chat_reply'});
      expect(repo.saves.last.pushEnabled, isFalse, reason: 'editing a kind must not turn alerts back on');
      await tester.tap(find.byKey(const Key('quiet-hours-switch')));
      await tester.pumpAndSettle();
      expect(repo.saves.last.pushEnabled, isFalse);
    });

    testWidgets('the status, its button and the switches fit an Arabic phone', (tester) async {
      await pump(tester, permission: PushPermission.notAsked, locale: 'ar');
      tester.view.physicalSize = const Size(320, 1400);
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.text(lookupAppLocalizations(const Locale('ar')).alertsTurnOn), findsOneWidget);
    });
  });

  group('registrar', () {
    setUp(() => SharedPreferences.setMockInitialValues({}));

    test('permission is asked on enable, once, and the token is registered under a stable id', () async {
      final source = _FakeSource();
      final client = _FakeClient();
      final registrar = PushRegistrar(source, client);
      expect(await registrar.enable(), PushPermission.granted);
      expect(await registrar.enable(), PushPermission.granted);
      expect(source.prompts, 1, reason: 'already answered the second time');
      expect(client.registered.length, 2);
      expect(client.registered[0].$1, client.registered[1].$1, reason: 'one id per install');
      expect(client.registered.first.$2, 'tok-1');
    });

    test('a refusal registers nothing and is reported', () async {
      final client = _FakeClient();
      final registrar = PushRegistrar(_FakeSource(answer: PushPermission.denied), client);
      expect(await registrar.enable(), PushPermission.denied);
      expect(client.registered, isEmpty);
    });

    test('syncIfAllowed never prompts', () async {
      final source = _FakeSource();
      final client = _FakeClient();
      await PushRegistrar(source, client).syncIfAllowed();
      expect(source.prompts, 0);
      expect(client.registered, isEmpty);
    });

    test('an unsupported build does nothing at all', () async {
      final source = _FakeSource(supported: false);
      final client = _FakeClient();
      final registrar = PushRegistrar(source, client);
      expect(await registrar.enable(), PushPermission.unsupported);
      await registrar.unregister();
      expect(client.registered, isEmpty);
      expect(client.removed, isEmpty);
    });

    test('sign-out unregisters the id it registered', () async {
      final client = _FakeClient();
      final registrar = PushRegistrar(_FakeSource(state: PushPermission.granted), client);
      await registrar.register();
      await registrar.unregister();
      expect(client.removed, [client.registered.single.$1]);
    });

    test('alerts open their session or build, and nothing else', () {
      expect(routeForPush(const PushOpen(type: 'session_failed', sessionId: 's 1')), '/engineer-session/s%201');
      expect(routeForPush(const PushOpen(type: 'approval_needed', sessionId: 's1')), '/engineer-session/s1');
      expect(routeForPush(const PushOpen(type: 'plan_ready', taskId: 't9')), '/engineer-tasks/t9');
      expect(routeForPush(const PushOpen(type: 'session_finished')), '/engineer-history');
      expect(routeForPush(const PushOpen(type: 'something_new')), isNull);
    });

    // WP-06 / INT-001: a held task names itself, so the tap opens the task that needs the answer.
    test('an approval alert for a task opens that task, not the chat session', () {
      expect(routeForPush(const PushOpen(type: 'approval_needed', sessionId: 's1', taskId: 't 9')),
          '/engineer-tasks/t%209');
      // A held chat turn has no task id and still opens its session.
      expect(routeForPush(const PushOpen(type: 'approval_needed', sessionId: 's1')), '/engineer-session/s1');
    });

    // FR-004 / UI-003: every session alert type x every session family.
    group('routeForPush by session family', () {
      const sessionTypes = ['session_finished', 'session_failed', 'chat_reply', 'approval_needed'];
      for (final type in sessionTypes) {
        test('$type: an IDE session opens the joined session page', () {
          expect(routeForPush(PushOpen(type: type, sessionId: 'r 1', linkId: 'l1', sessionKind: 'ide')),
              '/engineer-remote-session/r%201');
        });
        test('$type: a link id alone (older server) still means an IDE session', () {
          expect(routeForPush(PushOpen(type: type, sessionId: 'r1', linkId: 'l1')), '/engineer-remote-session/r1');
        });
        test('$type: a cloud session opens its own page', () {
          expect(routeForPush(PushOpen(type: type, sessionId: 'c 1', sessionKind: 'cloud')),
              '/engineer-cloud-session/c%201');
        });
        test('$type: a local chat opens its own page', () {
          expect(routeForPush(PushOpen(type: type, sessionId: 's1')), '/engineer-session/s1');
          expect(routeForPush(PushOpen(type: type, sessionId: 's1', sessionKind: 'local')), '/engineer-session/s1');
        });
        test('$type: an empty id opens Engineer home, whatever the family', () {
          for (final kind in ['', 'ide', 'cloud', 'local']) {
            expect(routeForPush(PushOpen(type: type, sessionKind: kind, linkId: kind == 'ide' ? 'l1' : '')),
                '/engineer-history');
          }
        });
        test('$type: an unknown family falls back to a local chat, not a crash', () {
          expect(routeForPush(PushOpen(type: type, sessionId: 's1', sessionKind: 'future')), '/engineer-session/s1');
        });
      }
    });
  });

  group('navy redesign', () {
    setUp(() => SharedPreferences.setMockInitialValues({}));

    Future<void> pumpPage(
      WidgetTester tester,
      NotificationSettingsRepository repo, {
      String locale = 'en',
      double width = 400,
      bool settle = true,
    }) async {
      tester.view
        ..physicalSize = Size(width, 900)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          notificationSettingsRepositoryProvider.overrideWithValue(repo),
          pushTokenSourceProvider.overrideWithValue(_FakeSource(state: PushPermission.granted)),
          pushRegistrationClientProvider.overrideWithValue(_FakeClient()),
        ],
        child: MaterialApp(
          locale: Locale(locale),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const EngineerNotificationsPage(),
        ),
      ));
      if (settle) await tester.pumpAndSettle();
    }

    const quiet = NotificationSettings(
      quietHours: QuietHours(enabled: true, startMinute: 23 * 60, endMinute: 7 * 60, timezone: 'Africa/Cairo'),
    );

    testWidgets('quiet hours are one row: Schedule and the window from the saved values', (tester) async {
      await pumpPage(tester, _FakeSettingsRepo(quiet));
      final row = find.byKey(const Key('quiet-schedule'));
      expect(find.descendant(of: row, matching: find.text(_en.codeQuietSchedule)), findsOneWidget);
      expect(tester.widget<Text>(find.byKey(const Key('quiet-range'))).data, '11:00 PM – 7:00 AM');
      expect(find.descendant(of: row, matching: find.byIcon(Icons.chevron_right)), findsOneWidget);
      expect(find.byKey(const Key('quiet-from')), findsNothing, reason: 'the ends are in the sheet, not on the page');
    });

    testWidgets('sections have uppercase headers and rows are divided', (tester) async {
      await pumpPage(tester, _FakeSettingsRepo(quiet));
      expect(find.text(_en.codeNotifSessionsSection.toUpperCase()), findsOneWidget);
      expect(find.text(_en.engineerQuietTitle.toUpperCase()), findsOneWidget);
      expect(find.byType(Divider), findsNWidgets(4), reason: 'three between the four kinds, one above Schedule');
    });

    testWidgets('skeleton while the settings load', (tester) async {
      final repo = _HeldRepo(quiet);
      await pumpPage(tester, repo, settle: false);
      await tester.pump();
      expect(find.byKey(const Key('notifications-loading')), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      repo.hold.complete();
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('quiet-schedule')), findsOneWidget);
    });

    testWidgets('renders in Arabic at 320 px, right to left', (tester) async {
      await pumpPage(tester, _FakeSettingsRepo(quiet), locale: 'ar', width: 320);
      expect(tester.takeException(), isNull);
      final ar = lookupAppLocalizations(const Locale('ar'));
      final row = find.byKey(const Key('quiet-schedule'));
      await tester.scrollUntilVisible(row, 200);
      expect(find.text(ar.codeQuietSchedule), findsOneWidget);
      expect(Directionality.of(tester.element(row)), TextDirection.rtl);
      expect(
        tester.getCenter(find.text(ar.codeQuietSchedule)).dx,
        greaterThan(tester.getCenter(find.byKey(const Key('quiet-range'))).dx),
        reason: 'the label is on the right in Arabic, the window on the left',
      );
    });
  });
}

class _HeldRepo extends _FakeSettingsRepo {
  _HeldRepo(super.stored);

  final hold = Completer<void>();

  @override
  Future<NotificationSettings> load() async {
    await hold.future;
    return stored;
  }
}
