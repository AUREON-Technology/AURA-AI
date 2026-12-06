// W-12 / W-26: network failures read as short localized copy without browser exception text,
// other failures stay out of the "unreachable" bucket, a timeout aborts the request, and a retry
// of the same write can reuse its key.
import 'dart:async';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

class _BrokenTokens extends TokenManager {
  _BrokenTokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => throw const FormatException('bad token blob');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  ProviderContainer scope(http.Client client, {Duration? timeout, bool brokenTokens = false}) {
    final container = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => brokenTokens ? _BrokenTokens(ref) : _Tokens(ref)),
      auraApiClientProvider.overrideWith(
        (ref) => AuraApiClient(ref, httpClient: client, timeout: timeout ?? AuraApiClient.defaultTimeout),
      ),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  test('a browser fetch failure is a short sentence with no exception text or URL', () async {
    final client = MockClient((_) async => throw http.ClientException(
        'Failed to fetch, uri=https://api.example.test/api/v3/chat'));
    final api = scope(client).read(auraApiClientProvider);

    final error = await api.request(method: 'GET', path: '/api/v3/x').then<Object>((_) => 'no error', onError: (e) => e);

    expect(error, isA<AuraApiError>());
    final e = error as AuraApiError;
    expect(e.error, 'unreachable');
    expect(e.retryable, isTrue);
    expect(e.message, 'Could not reach AURA.');
    expect(e.message, isNot(contains('Failed to fetch')));
    expect(e.message, isNot(contains('example.test')));
    expect(e.details['cause'], contains('Failed to fetch'), reason: 'kept for a details view');
    expect(e.correlationId, isNotNull, reason: 'the id to quote in a report');
  });

  test('a failure on this device is not reported as unreachable', () async {
    final client = MockClient((_) async => http.Response('{}', 200));
    final api = scope(client, brokenTokens: true).read(auraApiClientProvider);

    final error = await api.request(method: 'GET', path: '/api/v3/x').then<Object>((_) => 'no error', onError: (e) => e);

    final e = error as AuraApiError;
    expect(e.error, 'client_error');
    expect(e.retryable, isFalse);
    expect(e.message, isNot(contains('bad token blob')));
    expect(e.details['cause'], contains('bad token blob'));
  });

  test('a timeout aborts the underlying request', () async {
    var aborted = false;
    final client = _HangingClient(onAbort: () => aborted = true);
    final api = scope(client, timeout: const Duration(milliseconds: 50)).read(auraApiClientProvider);

    final error = await api
        .request(method: 'POST', path: '/api/v3/x', body: const {'a': 1})
        .then<Object>((_) => 'no error', onError: (e) => e);

    expect((error as AuraApiError).error, 'unreachable');
    expect(aborted, isTrue, reason: 'the request must be cancelled, not just abandoned');
  });

  test('an unanswered write hands back its key so a retry sends the same one', () async {
    final seen = <String?>[];
    var calls = 0;
    final client = MockClient((request) async {
      seen.add(request.headers[idempotencyKeyHeader]);
      if (++calls == 1) throw http.ClientException('Failed to fetch');
      return http.Response('{}', 200);
    });
    final api = scope(client).read(auraApiClientProvider);

    final first = await api.request(method: 'POST', path: '/api/v3/x', body: const {'a': 1})
        .then<Object>((_) => 'no error', onError: (e) => e) as AuraApiError;
    expect(first.idempotencyKey, seen.first);
    expect(first.idempotencyKey, isNotNull);

    await api.request(method: 'POST', path: '/api/v3/x', body: const {'a': 1}, idempotencyKey: first.idempotencyKey);
    expect(seen, [first.idempotencyKey, first.idempotencyKey]);
  });

  test('a read carries no key and a normal response still returns', () async {
    final seen = <String?>[];
    final client = MockClient((r) async {
      seen.add(r.headers[idempotencyKeyHeader]);
      return http.Response('{"ok":true}', 200);
    });
    final json = await scope(client).read(auraApiClientProvider).json(method: 'GET', path: '/api/v3/x');
    expect(json['ok'], isTrue);
    expect(seen, [null]);
  });
}

/// A client whose request never answers; it reports when the abort trigger fires.
class _HangingClient extends http.BaseClient {
  _HangingClient({required this.onAbort});
  final void Function() onAbort;

  @override
  Future<http.StreamedResponse> send(http.BaseRequest request) {
    final completer = Completer<http.StreamedResponse>();
    if (request is http.Abortable && request.abortTrigger != null) {
      request.abortTrigger!.then((_) {
        onAbort();
        if (!completer.isCompleted) completer.completeError(http.RequestAbortedException(request.url));
      });
    }
    return completer.future;
  }
}
