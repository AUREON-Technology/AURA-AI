// The server notification inbox (backend api/notifications.py): the paths and verbs the client
// sends, the payload it reads, and how a kind becomes words. The response shapes below are the
// ones `Notification.as_dict()` and the route handlers return.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Map<String, dynamic> _row(String id, String kind, {bool read = false, String at = '2026-11-20T10:00:00+00:00'}) => {
      'id': id,
      'kind': kind,
      'params': {'tool': 'github_create_branch'},
      'read': read,
      'created_at': at,
      'read_at': read ? at : null,
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final requests = <http.Request>[];
  late http.Response Function(http.Request) respond;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    requests.clear();
    respond = (_) => http.Response('{}', 200);
    setCurrentL10n(lookupAppLocalizations(const Locale('en')));
  });

  ProviderContainer scope() {
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((r) async {
            requests.add(r);
            return respond(r);
          }))),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  test('list GETs /api/v3/notifications and reads rows and the server unread count', () async {
    respond = (_) => http.Response(
          jsonEncode({
            'notifications': [_row('n1', 'approval_pending'), _row('n2', 'run_failed', read: true)],
            'next_cursor': null,
            'unread_count': 1,
          }),
          200,
        );
    final inbox = await scope().read(notificationsClientProvider).list();

    expect(requests.single.method, 'GET');
    expect(requests.single.url.path, '/api/v3/notifications');
    expect(requests.single.url.queryParameters['limit'], '50');
    expect(requests.single.headers['Authorization'], 'Bearer jwt-test');
    expect(inbox.unread, 1);
    expect(inbox.items.map((n) => n.id), ['n1', 'n2']);
    expect(inbox.items.map((n) => n.read), [false, true]);
  });

  test('a row the client cannot read is skipped, not fatal', () async {
    respond = (_) => http.Response(
          jsonEncode({
            'notifications': [
              _row('ok', 'run_failed'),
              {'id': 'no-date', 'kind': 'run_failed'},
              'garbage',
              {'kind': 'run_failed', 'created_at': '2026-11-20T10:00:00+00:00'},
            ],
            'unread_count': 4,
          }),
          200,
        );
    final inbox = await scope().read(notificationsClientProvider).list();
    expect(inbox.items.map((n) => n.id), ['ok']);
    expect(inbox.unread, 4);
  });

  test('markAllRead POSTs /read-all with an idempotency key and returns the count', () async {
    respond = (_) => http.Response(jsonEncode({'marked': 3, 'unread': 0}), 200);
    final marked = await scope().read(notificationsClientProvider).markAllRead();

    expect(requests.single.method, 'POST');
    expect(requests.single.url.path, '/api/v3/notifications/read-all');
    expect(requests.single.headers.keys.map((k) => k.toLowerCase()), contains('idempotency-key'));
    expect(marked, 3);
  });

  test('markRead POSTs /{id}/read with an idempotency key and the id encoded', () async {
    respond = (_) => http.Response(jsonEncode(_row('a/b', 'run_failed', read: true)), 200);
    await scope().read(notificationsClientProvider).markRead('a/b');
    expect(requests.single.method, 'POST');
    expect(requests.single.url.toString(), endsWith('/api/v3/notifications/a%2Fb/read'));
    expect(requests.single.headers.keys.map((k) => k.toLowerCase()), contains('idempotency-key'));
  });

  test('serverId strips the list namespace; a device row has none', () {
    final server = AppNotification.fromServerNotification(ServerNotification.tryParse(_row('n9', 'run_failed'))!);
    expect(server.serverId, 'n9');
    final device = AppNotification(
        id: 'n9', title: 't', message: 'm', createdAt: DateTime(2026), isError: false);
    expect(device.serverId, isNull);
  });

  test('delete DELETEs one notification by its encoded id', () async {
    respond = (_) => http.Response(jsonEncode({'deleted': true}), 200);
    await scope().read(notificationsClientProvider).delete('a/b');
    expect(requests.single.method, 'DELETE');
    expect(requests.single.url.toString(), endsWith('/api/v3/notifications/a%2Fb'));
  });

  test('a 404 (a deployment with no inbox) surfaces as an AuraApiError for the provider to absorb', () async {
    respond = (_) => http.Response(jsonEncode({'error': 'not_found', 'message': 'notifications are not stored'}), 404);
    expect(scope().read(notificationsClientProvider).list(), throwsA(isA<AuraApiError>()));
  });

  group('kind to words', () {
    final en = lookupAppLocalizations(const Locale('en'));
    ServerNotification n(String kind) => ServerNotification.tryParse(_row('x', kind))!;

    test('each kind the backend defines has its own title', () {
      // domain/notifications.py KINDS
      const kinds = [
        'approval_pending',
        'run_failed',
        'payment_received',
        'renewal_due',
        'payment_past_due',
        'usage_limit_reached',
        'price_change',
        'plan_ready',
        'task_finished',
        'chat_reply',
        'session_finished',
        'session_failed',
        'membership_ended',
      ];
      final titles = {for (final k in kinds) AppNotification.fromServerNotification(n(k)).title};
      expect(titles, hasLength(kinds.length));
      expect(titles, isNot(contains(en.notifUnknownTitle)));
    });

    test('a kind a newer server adds falls back to a generic line instead of vanishing', () {
      final item = AppNotification.fromServerNotification(n('some_future_kind'));
      expect(item.title, en.notifUnknownTitle);
      expect(item.fromServer, isTrue);
    });

    test('failures read as errors and the server read flag carries over', () {
      expect(AppNotification.fromServerNotification(n('run_failed')).isError, isTrue);
      expect(AppNotification.fromServerNotification(n('payment_received')).isError, isFalse);
      final read = ServerNotification.tryParse(_row('r', 'run_failed', read: true))!;
      expect(AppNotification.fromServerNotification(read).serverRead, isTrue);
    });

    test('Arabic has the same kinds', () {
      final ar = lookupAppLocalizations(const Locale('ar'));
      setCurrentL10n(ar);
      expect(AppNotification.fromServerNotification(n('run_failed')).title, ar.notifRunFailedTitle);
      expect(ar.notifRunFailedTitle, isNot(en.notifRunFailedTitle));
    });
  });
}
