// UX-16: one app-wide "can't reach AURA" signal, fed by the app's own traffic, and the banner
// that shows it. Unknown shows nothing; any answer clears it; only a request that got no answer
// sets it.
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/backend_reachability.dart';
import 'package:aura_client/core/network/backend_reachability_banner.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

/// A server that can be switched off and on between requests.
class _Server {
  bool up = true;
  int status = 200;
  late final client = MockClient((_) async {
    if (!up) throw http.ClientException('Failed to fetch');
    return http.Response('{}', status);
  });
}

List<Override> _overrides(_Server server) => [
      tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: server.client)),
    ];

Future<void> _call(ProviderContainer c) => c
    .read(auraApiClientProvider)
    .request(method: 'GET', path: '/api/v3/x')
    .then<void>((_) {}, onError: (_) {});

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  ProviderContainer scope(_Server server) {
    final c = ProviderContainer(overrides: _overrides(server));
    addTearDown(c.dispose);
    return c;
  }

  test('starts unknown, which is neither online nor offline', () {
    final c = scope(_Server());
    final s = c.read(backendReachabilityProvider);
    expect(s.status, BackendReachability.unknown);
    expect(s.isUnreachable, isFalse);
    expect(s.since, isNull);
  });

  test('a request with no answer marks the server unreachable, the next answer clears it', () async {
    final server = _Server()..up = false;
    final c = scope(server);

    await _call(c);
    expect(c.read(backendReachabilityProvider).status, BackendReachability.unreachable);

    server.up = true;
    await _call(c);
    expect(c.read(backendReachabilityProvider).status, BackendReachability.reachable);
  });

  test('an error status is still an answer: the network path works', () async {
    final server = _Server()..status = 500;
    final c = scope(server);
    await _call(c);
    expect(c.read(backendReachabilityProvider).status, BackendReachability.reachable);
  });

  test('a failure on this device is not reported as the server being unreachable', () async {
    final c = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _BrokenTokens(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: _Server().client)),
    ]);
    addTearDown(c.dispose);
    await _call(c);
    expect(c.read(backendReachabilityProvider).status, BackendReachability.unknown);
  });

  test('repeated failures keep the time it first went away', () async {
    final server = _Server()..up = false;
    final c = scope(server);
    var clock = DateTime.utc(2026, 12, 11, 10);
    c.read(backendReachabilityProvider.notifier).now = () => clock;

    await _call(c);
    clock = clock.add(const Duration(minutes: 5));
    await _call(c);

    expect(c.read(backendReachabilityProvider).since, DateTime.utc(2026, 12, 11, 10));
  });

  test('checkNow asks the health route and goes by its answer', () async {
    final server = _Server()..up = false;
    final c = scope(server);
    final notifier = c.read(backendReachabilityProvider.notifier);

    await notifier.checkNow();
    expect(c.read(backendReachabilityProvider).status, BackendReachability.unreachable);
    expect(c.read(backendReachabilityProvider).checking, isFalse);

    server
      ..up = true
      ..status = 503;
    await notifier.checkNow();
    expect(c.read(backendReachabilityProvider).status, BackendReachability.reachable,
        reason: 'a 503 from /health/ready is the server answering');
  });

  group('banner', () {
    Future<ProviderContainer> pump(WidgetTester tester, _Server server) async {
      final c = ProviderContainer(overrides: _overrides(server), retry: (_, _) => null);
      addTearDown(c.dispose);
      await tester.pumpWidget(UncontrolledProviderScope(
        container: c,
        child: MaterialApp(
          theme: ThemeData(extensions: const [AuraPalette.light]),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: const Scaffold(body: BackendReachabilityBanner()),
        ),
      ));
      return c;
    }

    testWidgets('shows nothing until the server has been shown unreachable', (tester) async {
      final server = _Server();
      final c = await pump(tester, server);
      expect(find.byKey(const Key('backend-unreachable-banner')), findsNothing);

      await tester.runAsync(() => _call(c));
      await tester.pump();
      expect(find.byKey(const Key('backend-unreachable-banner')), findsNothing,
          reason: 'reachable is not announced; only a problem is');
    });

    testWidgets('appears on an unanswered request and its Try again clears it', (tester) async {
      final server = _Server()..up = false;
      final c = await pump(tester, server);

      await tester.runAsync(() => _call(c));
      await tester.pump();
      expect(find.byKey(const Key('backend-unreachable-banner')), findsOneWidget);
      expect(find.textContaining("AURA can't be reached"), findsOneWidget);
      expect(find.textContaining('offline'), findsNothing,
          reason: 'it cannot know the device is offline, only that AURA did not answer');

      server.up = true;
      await tester.tap(find.text('Try again'));
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 20)));
      await tester.pump();
      expect(find.byKey(const Key('backend-unreachable-banner')), findsNothing);
    });
  });
}

class _BrokenTokens extends TokenManager {
  _BrokenTokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => throw const FormatException('bad token blob');
}
