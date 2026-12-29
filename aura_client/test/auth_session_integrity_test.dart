// Session-integrity defects across the auth boundary (integration audit 2026-11-17):
//
// * INT-010 -- an account deleted elsewhere answers `account_deleted`; the client wipes and
//   ends the session instead of silently re-exchanging into a recreated account.
// * INT-011 -- `/token` never gets a cached attestation: its server nonce is single-use.
// * INT-012 -- a `/refresh` that got no answer is retried with the same `retry_key`, so the
//   server can tell it from a replay instead of revoking the whole family.
// * INT-027 -- a refresh still in flight at sign-out cannot write a token back afterwards.

import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/security/device_validation_service.dart';
import 'package:aura_client/core/security/hardware_attestation_client.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemoryRefreshTokenStore implements RefreshTokenStore {
  String? token;
  _MemoryRefreshTokenStore([this.token]);

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;

  @override
  Future<void> delete() async => token = null;
}

/// Signed in, with a Google identity still available for a silent re-exchange -- exactly the
/// second phone INT-010 is about.
class _SignedInAuth extends AuthNotifier {
  int deletedAccountEnds = 0;

  @override
  Future<UserProfile?> build() async =>
      UserProfile(id: 'user-1', email: 'a@example.com', displayName: 'A');

  @override
  Future<String?> getIdToken() async => 'google-still-signed-in';

  final expiries = <bool>[];

  @override
  Future<void> expireSession({bool planRequired = false}) async {
    expiries.add(planRequired);
    await ref.read(tokenManagerProvider).clear();
    state = const AsyncValue.data(null);
  }

  @override
  Future<void> endDeletedAccount() async {
    deletedAccountEnds++;
    await ref.read(tokenManagerProvider).clear();
    state = const AsyncValue.data(null);
  }
}

class _FakeAttestationClient implements HardwareAttestationClient {
  final nonces = <String?>[];

  @override
  Future<String?> requestToken({String? nonce}) async {
    nonces.add(nonce);
    return 'attestation-for-$nonce';
  }
}

http.Response _issued(String access, String refresh) => http.Response(
      jsonEncode({'access_token': access, 'refresh_token': refresh, 'expires_in': 900}),
      200,
    );

const _accountDeleted =
    '{"detail":{"error":"account_deleted","message":"This account has been deleted.","retryable":false}}';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<http.Request> requests;
  late _MemoryRefreshTokenStore store;

  (ProviderContainer, TokenManager) scope(
    Future<http.Response> Function(http.Request) backend, {
    TokenExchangeAttestation? attestation,
  }) {
    requests = [];
    final client = MockClient((request) {
      requests.add(request);
      return backend(request);
    });
    final container = ProviderContainer(overrides: [
      authProvider.overrideWith(_SignedInAuth.new),
      tokenManagerProvider.overrideWith((ref) => TokenManager(
            ref,
            httpClient: client,
            store: store,
            attestationHeaders: attestation ?? (_) async => {'X-Device-Attestation': 'a'},
          )),
    ]);
    addTearDown(container.dispose);
    return (container, container.read(tokenManagerProvider));
  }

  Iterable<String> paths() => requests.map((r) => r.url.path.substring(r.url.path.lastIndexOf('/')));

  // WP11: a desktop customer downgraded off a plan with the Engineer. The server refuses the
  // refresh with `X-Aura-Refusal: plan_required`; the session ends at once, with that reason, and
  // no /token re-exchange is tried (it could not change the plan).
  group('WP11: a refresh refused because the plan no longer includes the Engineer', () {
    http.Response planRefusal() => http.Response(
          '{"detail":"The desktop Engineer needs a Pro or Team plan. Upgrade, then sign in again."}',
          401,
          headers: {'x-aura-refusal': 'plan_required'},
        );

    test('ends the session with the plan reason and never calls /token', () async {
      store = _MemoryRefreshTokenStore('refresh-of-downgraded-customer');
      final (container, tm) = scope((request) async {
        if (request.url.path.endsWith('/auth/refresh')) return planRefusal();
        return _issued('access-x', 'refresh-x');
      });
      await container.read(authProvider.future);

      tm.invalidateAccessToken();
      expect(await tm.getValidAccessToken(), isNull);

      expect(paths(), isNot(contains('/token')));
      expect((container.read(authProvider.notifier) as _SignedInAuth).expiries, [true]);
      expect(container.read(authProvider).value, isNull);
      expect(store.token, isNull);
    });

    test('ends it even on a routine renewal, with no 401 before it', () async {
      store = _MemoryRefreshTokenStore('refresh-of-downgraded-customer');
      final (container, tm) = scope((request) async {
        if (request.url.path.endsWith('/auth/refresh')) return planRefusal();
        return _issued('access-x', 'refresh-x');
      });
      await container.read(authProvider.future);

      expect(await tm.getValidAccessToken(), isNull);
      expect((container.read(authProvider.notifier) as _SignedInAuth).expiries, [true]);
      expect(paths(), isNot(contains('/token')));
    });

    test('a refusal without the marker is not a plan refusal', () async {
      store = _MemoryRefreshTokenStore('refresh-revoked');
      final (container, tm) = scope((request) async {
        if (request.url.path.endsWith('/auth/refresh')) {
          return http.Response('{"detail":"Device access has been revoked."}', 401);
        }
        return http.Response('{"detail":"no"}', 401);
      });
      await container.read(authProvider.future);

      tm.invalidateAccessToken();
      await tm.getValidAccessToken();
      expect((container.read(authProvider.notifier) as _SignedInAuth).expiries, isNot(contains(true)));
    });
  });

  group('INT-010: an account deleted elsewhere', () {
    test('a refresh answered account_deleted wipes the session and never calls /token', () async {
      store = _MemoryRefreshTokenStore('refresh-of-deleted-account');
      final (container, tm) = scope((request) async {
        if (request.url.path.endsWith('/auth/refresh')) return http.Response(_accountDeleted, 401);
        return _issued('access-recreated', 'refresh-recreated');
      });
      await container.read(authProvider.future);

      tm.invalidateAccessToken();
      expect(await tm.getValidAccessToken(), isNull);

      expect(paths(), isNot(contains('/token')),
          reason: 'a silent re-exchange is what recreated the deleted account');
      expect((container.read(authProvider.notifier) as _SignedInAuth).deletedAccountEnds, 1);
      expect(container.read(authProvider).value, isNull);
      expect(store.token, isNull);
    });

    test('a silent /token answered account_deleted ends the account the same way', () async {
      store = _MemoryRefreshTokenStore();
      final (container, tm) = scope((_) async => http.Response(_accountDeleted, 401));
      await container.read(authProvider.future);

      expect(await tm.getValidAccessToken(), isNull);

      expect(requests.single.headers[signInHeader], isNull,
          reason: 'only a deliberate sign-in may start a fresh account under the subject');
      expect((container.read(authProvider.notifier) as _SignedInAuth).deletedAccountEnds, 1);
      expect(container.read(authProvider).value, isNull);
    });

    test('an ordinary refused refresh still re-exchanges as before', () async {
      store = _MemoryRefreshTokenStore('refresh-dead');
      final (container, tm) = scope((request) async {
        if (request.url.path.endsWith('/auth/refresh')) {
          return http.Response('{"detail":"Refresh token is invalid, expired, or already used."}', 401);
        }
        return _issued('access-2', 'refresh-2');
      });
      await container.read(authProvider.future);

      expect(await tm.getValidAccessToken(), 'access-2');
      expect((container.read(authProvider.notifier) as _SignedInAuth).deletedAccountEnds, 0);
    });

    test('a deliberate sign-in says so', () async {
      store = _MemoryRefreshTokenStore();
      final (_, tm) = scope((_) async => _issued('access-1', 'refresh-1'));

      expect(await tm.startSession('google-new'), SessionStart.started);
      expect(requests.single.headers[signInHeader], 'interactive');
    });
  });

  group('INT-011: /token never replays a nonce', () {
    test('two sign-ins send two different nonces', () async {
      var issuedNonces = 0;
      final nonceServer = MockClient((request) async {
        if (request.url.path.endsWith('/auth/nonce')) {
          issuedNonces++;
          return http.Response(jsonEncode({'nonce': 'server-nonce-$issuedNonces'}), 200);
        }
        return http.Response('not found', 404);
      });
      final sdk = _FakeAttestationClient();
      Future<Map<String, String>> attest(String _) => DeviceValidationService.getAttestationHeaders(
            debugMode: false,
            platform: 'android',
            client: sdk,
            httpClient: nonceServer,
          );
      store = _MemoryRefreshTokenStore();
      final (_, tm) = scope((_) async => _issued('access', 'refresh'), attestation: attest);

      await tm.startSession('google-1');
      await tm.clear(revoke: false);
      await tm.startSession('google-2');

      final sent = requests
          .where((r) => r.url.path.endsWith('/auth/token'))
          .map((r) => r.headers['X-Device-Attestation-Nonce'])
          .toList();
      expect(sent, ['server-nonce-1', 'server-nonce-2']);
      expect(sdk.nonces, ['server-nonce-1', 'server-nonce-2']);
    });
  });

  // Every API call without a session used to ask Google for another check, which spent Google's
  // five a minute and kept a refused phone refused.
  group('after the server refuses this phone', () {
    http.Response refused() =>
        http.Response('{"detail":"Device attestation validation failed. (device_verdict)"}', 403);

    late DateTime clock;
    late int checks;
    late Future<http.Response> Function(http.Request) backend;

    (ProviderContainer, TokenManager) phone() {
      clock = DateTime(2026, 12, 29, 12);
      checks = 0;
      requests = [];
      store = _MemoryRefreshTokenStore();
      final container = ProviderContainer(overrides: [
        authProvider.overrideWith(_SignedInAuth.new),
        tokenManagerProvider.overrideWith((ref) => TokenManager(
              ref,
              httpClient: MockClient((r) => backend(r)),
              store: store,
              now: () => clock,
              attestationHeaders: (_) async {
                checks++;
                return {'X-Device-Attestation': 'a'};
              },
            )),
      ]);
      addTearDown(container.dispose);
      return (container, container.read(tokenManagerProvider));
    }

    test('it waits 1, 2, 5, then 15 minutes before asking Google again', () async {
      backend = (_) async => refused();
      final (container, tm) = phone();
      expect(await tm.getValidAccessToken(), isNull);
      expect(checks, 1);
      expect(container.read(authExchangeFailureProvider), AuthExchangeFailure.deviceAttestationRejected);

      for (final (i, minutes) in [1, 2, 5, 15, 15].indexed) {
        clock = clock.add(Duration(minutes: minutes) - const Duration(seconds: 1));
        await tm.getValidAccessToken();
        expect(checks, i + 1, reason: 'still inside the $minutes-minute wait');
        clock = clock.add(const Duration(seconds: 1));
        await tm.getValidAccessToken();
        expect(checks, i + 2, reason: 'the $minutes-minute wait is over');
      }
    });

    test('waiting does not end the session after a 401', () async {
      backend = (_) async => refused();
      final (container, tm) = phone();
      await container.read(authProvider.future);
      await tm.getValidAccessToken();
      tm.invalidateAccessToken();
      await tm.getValidAccessToken();
      expect((container.read(authProvider.notifier) as _SignedInAuth).expiries, isEmpty);
      expect(container.read(authProvider).value, isNotNull);
    });

    test('Try again checks at once, and a phone that passes is let in', () async {
      backend = (_) async => refused();
      final (container, tm) = phone();
      await tm.getValidAccessToken();
      clock = clock.add(TokenManager.deviceCheckMinGap);

      backend = (_) async => _issued('access-1', 'refresh-1');
      expect(await tm.retryDeviceCheck(), isTrue);
      expect(checks, 2);
      expect(container.read(authExchangeFailureProvider), AuthExchangeFailure.none);

      // The next refusal starts from the short wait again.
      backend = (_) async => refused();
      store.token = null;
      await tm.clear();
      await tm.getValidAccessToken();
      expect(checks, 3);
      clock = clock.add(const Duration(minutes: 1));
      await tm.getValidAccessToken();
      expect(checks, 4);
    });

    testWidgets('Try again right after a refusal waits out the gap first', (tester) async {
      backend = (_) async => refused();
      final (_, tm) = phone();
      unawaited(tm.getValidAccessToken());
      await tester.pump();
      expect(checks, 1);

      clock = clock.add(const Duration(seconds: 5));
      unawaited(tm.retryDeviceCheck());
      await tester.pump(const Duration(seconds: 9));
      expect(checks, 1);
      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      expect(checks, 2);
    });

    test('a person signing in is not held back', () async {
      backend = (_) async => refused();
      final (_, tm) = phone();
      await tm.getValidAccessToken();
      expect(await tm.startSession('google-new'), SessionStart.deviceUnverified);
      expect(checks, 2);
    });

    test('a dropped connection on the next try does not take the notice away', () async {
      backend = (_) async => refused();
      final (container, tm) = phone();
      await tm.getValidAccessToken();
      clock = clock.add(const Duration(minutes: 1));
      backend = (_) async => throw http.ClientException('offline');
      await tm.getValidAccessToken();
      expect(checks, 2);
      expect(container.read(authExchangeFailureProvider), AuthExchangeFailure.deviceAttestationRejected);
    });

    test('a 401 then reads as an unverified phone, never as "sign in again"', () async {
      backend = (_) async => refused();
      final (container, tm) = phone();
      const body = '{"detail":"Not authenticated"}';
      expect(AuraFailure.from(AuraApiError.fromResponse(statusCode: 401, body: body)).kind,
          AuraFailureKind.authRequired);

      await tm.getValidAccessToken();
      final failure = AuraFailure.from(AuraApiError.fromResponse(statusCode: 401, body: body));
      expect(failure.kind, AuraFailureKind.deviceUnverified);
      expect(failure.canRetry, isFalse);
      expect(failure.message, contains("Signing out won't fix it"));

      container.read(authExchangeFailureProvider.notifier).set(AuthExchangeFailure.none);
      expect(AuraFailure.from(AuraApiError.fromResponse(statusCode: 401, body: body)).kind,
          AuraFailureKind.authRequired);
    });
  });

  group('INT-012: a refresh whose answer was lost', () {
    test('is retried with the same token and the same retry key', () async {
      store = _MemoryRefreshTokenStore('refresh-1');
      var calls = 0;
      final (_, tm) = scope((request) async {
        if (!request.url.path.endsWith('/auth/refresh')) throw http.ClientException('offline');
        calls++;
        if (calls == 1) throw http.ClientException('timed out'); // rotated server-side; answer lost
        return _issued('access-2', 'refresh-3');
      });

      expect(await tm.getValidAccessToken(), isNull);
      expect(store.token, 'refresh-1', reason: 'no answer is not a refusal');
      expect(await tm.getValidAccessToken(), 'access-2');

      final bodies = requests
          .where((r) => r.url.path.endsWith('/auth/refresh'))
          .map((r) => jsonDecode(r.body) as Map<String, dynamic>)
          .toList();
      expect(bodies[0]['refresh_token'], 'refresh-1');
      expect(bodies[1]['refresh_token'], 'refresh-1');
      expect(bodies[0]['retry_key'], isNotEmpty);
      expect(bodies[1]['retry_key'], bodies[0]['retry_key']);
    });

    test('a new refresh after an answered one uses a new key', () async {
      store = _MemoryRefreshTokenStore('refresh-1');
      var n = 0;
      final (_, tm) = scope((_) async {
        n++;
        return http.Response(
          jsonEncode({'access_token': 'access-$n', 'refresh_token': 'refresh-${n + 1}', 'expires_in': 1}),
          200,
        );
      });

      await tm.getValidAccessToken();
      await tm.getValidAccessToken(); // expires_in 1 s: inside the freshness margin, so renewed
      final keys = requests.map((r) => (jsonDecode(r.body) as Map)['retry_key']).toList();
      expect(keys, hasLength(2));
      expect(keys[0], isNot(keys[1]));
    });
  });

  group('INT-027: sign-out during a refresh', () {
    test('the refresh that lands afterwards writes nothing and its token is revoked', () async {
      store = _MemoryRefreshTokenStore('refresh-1');
      final answer = Completer<http.Response>();
      final (_, tm) = scope((request) {
        if (request.url.path.endsWith('/auth/refresh')) return answer.future;
        return Future.value(http.Response('{"status":"revoked"}', 200));
      });

      final renewal = tm.getValidAccessToken();
      await Future<void>.delayed(Duration.zero);
      await tm.clear(revoke: false); // the user signs out
      answer.complete(_issued('access-late', 'refresh-late'));

      expect(await renewal, isNull);
      expect(store.token, isNull, reason: 'the signed-out session must not come back');
      expect(await tm.hasCachedRefreshToken(), isFalse);
      final revoked = requests
          .where((r) => r.url.path.endsWith('/auth/revoke'))
          .map((r) => (jsonDecode(r.body) as Map)['refresh_token']);
      expect(revoked, ['refresh-late']);
    });

    test('a new sign-in is not overwritten by the old session\'s late refresh', () async {
      store = _MemoryRefreshTokenStore('refresh-old');
      final answer = Completer<http.Response>();
      final (_, tm) = scope((request) {
        final path = request.url.path;
        if (path.endsWith('/auth/refresh')) return answer.future;
        if (path.endsWith('/auth/token')) return Future.value(_issued('access-new', 'refresh-new'));
        return Future.value(http.Response('{"status":"revoked"}', 200));
      });

      final renewal = tm.getValidAccessToken();
      await Future<void>.delayed(Duration.zero);
      expect(await tm.startSession('google-new'), SessionStart.started);
      answer.complete(_issued('access-old-late', 'refresh-old-late'));
      await renewal;

      expect(store.token, 'refresh-new');
      expect(await tm.getValidAccessToken(), 'access-new');
    });
  });
}
