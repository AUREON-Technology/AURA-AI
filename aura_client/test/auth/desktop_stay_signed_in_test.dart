/// The desktop app stays signed in between launches (plan: docs/plans/desktop-stay-signed-in_plan.md).
///
/// * On Windows with Hello set up, the launch resume asked `local_auth` for a fingerprint-only
///   check, which `local_auth_windows` refuses, so every launch landed on the sign-in page. The
///   desktop apps now resume straight away; phones keep their fingerprint or face check.
/// * The saved session is renewed as the desktop app opens: a refused one ends with its reason,
///   an unanswered one opens on the saved profile.
/// * "Keep me signed in on this computer", unticked, leaves nothing a later launch can resume.
/// * The names the stored session is tied to on Windows stay as they are.
library;

import 'dart:async';
import 'dart:io';

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/config/firebase_startup.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/login_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:local_auth/local_auth.dart';

class _MemoryRefreshTokenStore implements RefreshTokenStore {
  _MemoryRefreshTokenStore([this.token]);
  String? token;

  @override
  Future<String?> read() async => token;

  @override
  Future<void> write(String value) async => token = value;

  @override
  Future<void> delete() async => token = null;
}

class _LocalBackend extends BackendUrlNotifier {
  @override
  String build() => 'http://127.0.0.1:8000';
}

/// No identity-provider session: the desktop app has none, so the refresh token is what resumes.
class _NoIdentity implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  Future<void> initialize() async {}

  @override
  Future<IdentityUser?> restore() async => null;

  @override
  Future<String?> idToken({bool forceRefresh = false}) async => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _NoBiometrics implements LocalAuthentication {
  @override
  Future<bool> get canCheckBiometrics async => false;

  @override
  Future<List<BiometricType>> getAvailableBiometrics() async => const [];

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

const _savedProfile = {
  'user_id': 'u-ann',
  'user_email': 'ann@example.com',
  'user_name': 'Ann',
};

void main() {
  group('which platforms offer the check at launch', () {
    test('phones do', () {
      expect(appLockOffered(platform: TargetPlatform.android, isWeb: false), isTrue);
      expect(appLockOffered(platform: TargetPlatform.iOS, isWeb: false), isTrue);
    });

    test('the desktop apps and the web resume straight away', () {
      for (final platform in [TargetPlatform.windows, TargetPlatform.linux, TargetPlatform.macOS]) {
        expect(appLockOffered(platform: platform, isWeb: false), isFalse, reason: '$platform');
      }
      expect(appLockOffered(platform: TargetPlatform.android, isWeb: true), isFalse);
    });
  });

  group('where "Keep me signed in" is offered', () {
    test('Windows and Linux', () {
      expect(keepSignedInOffered(platform: TargetPlatform.windows, isWeb: false), isTrue);
      expect(keepSignedInOffered(platform: TargetPlatform.linux, isWeb: false), isTrue);
    });

    test('not phones, macOS or the web', () {
      for (final platform in [TargetPlatform.android, TargetPlatform.iOS, TargetPlatform.macOS]) {
        expect(keepSignedInOffered(platform: platform, isWeb: false), isFalse, reason: '$platform');
      }
      expect(keepSignedInOffered(platform: TargetPlatform.windows, isWeb: true), isFalse);
    });
  });

  group('the saved session is renewed as the desktop app opens', () {
    late _MemoryRefreshTokenStore store;
    late List<String> calls;

    ProviderContainer container(Future<http.Response> Function(http.Request) refresh) {
      final c = ProviderContainer(overrides: [
        backendUrlProvider.overrideWith(_LocalBackend.new),
        identityServiceProvider.overrideWithValue(_NoIdentity()),
        renewSessionAtLaunchProvider.overrideWithValue(true),
        tokenManagerProvider.overrideWith((ref) => TokenManager(
              ref,
              store: store,
              httpClient: MockClient((r) async {
                calls.add(r.url.path);
                if (r.url.path.endsWith('/refresh')) return refresh(r);
                return http.Response('{}', 404);
              }),
            )),
      ]);
      addTearDown(c.dispose);
      return c;
    }

    setUp(() {
      FlutterSecureStorage.setMockInitialValues(Map.of(_savedProfile));
      store = _MemoryRefreshTokenStore('saved-refresh');
      calls = [];
    });

    test('a renewed session opens on the saved account', () async {
      final c = container((_) async => http.Response(
            '{"access_token":"a1","refresh_token":"rotated","token_type":"bearer","expires_in":900}',
            200,
          ));
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInCached();

      expect(c.read(authProvider).value?.id, 'u-ann');
      expect(store.token, 'rotated', reason: 'the rotated refresh token is saved for next launch');
      expect(c.read(sessionExpiredProvider), isFalse);
    });

    test('a refused session ends at launch, saying why', () async {
      final c = container((_) async => http.Response('{"detail":"Invalid refresh token"}', 401));
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInCached();

      expect(c.read(authProvider).value, isNull);
      expect(store.token, isNull);
      expect(c.read(sessionExpiredProvider), isTrue);
      expect(c.read(savedSessionRefusedProvider), isTrue);
      expect(c.read(sessionEndedForPlanProvider), isFalse);
    });

    test('a plan that no longer includes the desktop app says so instead', () async {
      final c = container((_) async => http.Response(
            '{"detail":"plan"}',
            403,
            headers: {'x-aura-refusal': 'plan_required'},
          ));
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInCached();

      expect(c.read(authProvider).value, isNull);
      expect(c.read(sessionEndedForPlanProvider), isTrue);
      expect(c.read(savedSessionRefusedProvider), isFalse);
    });

    test('no answer (offline) opens on the saved profile and keeps the token', () async {
      final c = container((_) async => throw http.ClientException('offline'));
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInCached();

      expect(c.read(authProvider).value?.id, 'u-ann');
      expect(store.token, 'saved-refresh');
      expect(c.read(sessionExpiredProvider), isFalse);
    });

    test('phones and the web do not wait on the network to resume', () async {
      final c = ProviderContainer(overrides: [
        backendUrlProvider.overrideWith(_LocalBackend.new),
        identityServiceProvider.overrideWithValue(_NoIdentity()),
        renewSessionAtLaunchProvider.overrideWithValue(false),
        tokenManagerProvider.overrideWith((ref) => TokenManager(
              ref,
              store: store,
              httpClient: MockClient((r) async {
                calls.add(r.url.path);
                return http.Response('{}', 500);
              }),
            )),
      ]);
      addTearDown(c.dispose);
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInCached();

      expect(c.read(authProvider).value?.id, 'u-ann');
      expect(calls, isEmpty);
    });
  });

  group('"Keep me signed in" unticked', () {
    test('the token manager keeps the session in memory only', () async {
      final store = _MemoryRefreshTokenStore('left-by-an-earlier-session');
      final c = ProviderContainer(overrides: [
        backendUrlProvider.overrideWith(_LocalBackend.new),
        tokenManagerProvider.overrideWith((ref) => TokenManager(
              ref,
              store: store,
              httpClient: MockClient((r) async => http.Response('{}', 200)),
            )),
      ]);
      addTearDown(c.dispose);
      final tokens = c.read(tokenManagerProvider)..setKeepSignedIn(false);

      await tokens.applyDesktopSession({
        'access_token': 'a1',
        'refresh_token': 'memory-only',
        'token_type': 'bearer',
        'expires_in': 900,
      });

      expect(store.token, isNull, reason: 'nothing for the next launch to resume');
      expect(await tokens.getValidAccessToken(), 'a1', reason: 'this launch still works');
    });

    test('a saved profile marked "not kept" is not offered for resume', () async {
      FlutterSecureStorage.setMockInitialValues({..._savedProfile, 'desktop_keep_signed_in': 'off'});
      final c = ProviderContainer(overrides: [
        identityServiceProvider.overrideWithValue(_NoIdentity()),
      ]);
      addTearDown(c.dispose);
      await c.read(authProvider.future);

      expect(await c.read(authProvider.notifier).hasCachedCredentials(), isFalse);
      expect(await c.read(authProvider.notifier).cachedIdentity(), isNull);
    });
  });

  group('the login page while a saved session resumes', () {
    testWidgets('shows who is being signed back in, and "Use another account" signs them out',
        (tester) async {
      final auth = _SlowResume();
      await tester.pumpWidget(_page(auth));
      await tester.pump();
      await tester.pump();

      expect(find.byKey(const Key('login-resuming')), findsOneWidget);
      expect(find.text('Signing you back in as Ann'), findsOneWidget);
      expect(find.byKey(const Key('login-sign-in-options')), findsNothing);

      await tester.tap(find.byKey(const Key('login-use-another-account')));
      await tester.pump();
      auth.release.complete();
      await tester.pumpAndSettle();

      expect(auth.calls, ['resume', 'signOut']);
      expect(find.byKey(const Key('login-resuming')), findsNothing);
      expect(find.byKey(const Key('login-sign-in-options')), findsOneWidget);
    });

    testWidgets('the Windows sign-in page offers "Keep me signed in", ticked', (tester) async {
      debugDefaultTargetPlatformOverride = TargetPlatform.windows;
      try {
        final auth = _NoSavedSession();
        await tester.pumpWidget(_page(auth));
        await tester.pumpAndSettle();

        final box = find.byKey(const Key('login-keep-signed-in'));
        await tester.ensureVisible(box);
        expect(tester.widget<CheckboxListTile>(box).value, isTrue);
        expect(find.text('Unlock with biometrics'), findsNothing);
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });

    testWidgets('a phone does not offer it', (tester) async {
      final auth = _NoSavedSession();
      await tester.pumpWidget(_page(auth));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('login-keep-signed-in')), findsNothing);
    });
  });

  group('names the saved Windows session is tied to', () {
    // flutter_secure_storage keeps it under the app's company and product names, and Windows
    // knows the installed app by the installer's AppId: renaming any of them signs every user
    // out at the next update.
    test('stay unchanged', () {
      final rc = File('windows/runner/Runner.rc').readAsStringSync();
      expect(rc, contains('VALUE "CompanyName", "com.auraai"'));
      expect(rc, contains('VALUE "ProductName", "AURA AI"'));
      final iss = File('windows/installer/aura.iss').readAsStringSync();
      expect(iss, contains('AppId={{62D1F24E-FBE0-4CD3-AA49-031547C5B4E4}'));
    });
  });
}

Widget _page(AuthNotifier auth) => ProviderScope(
      overrides: [
        authProvider.overrideWith(() => auth),
        localAuthenticationProvider.overrideWithValue(_NoBiometrics()),
        firebaseStartupProvider.overrideWithValue(FirebaseStartup.ready),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const LoginPage(),
      ),
    );

class _NoSavedSession extends AuthNotifier {
  @override
  FutureOr<UserProfile?> build() => null;

  @override
  Future<bool> hasCachedCredentials() async => false;
}

/// A saved session whose resume waits for [release].
class _SlowResume extends AuthNotifier {
  final calls = <String>[];
  final release = Completer<void>();

  @override
  FutureOr<UserProfile?> build() => null;

  @override
  Future<bool> hasCachedCredentials() async => true;

  @override
  Future<({String name, String email})?> cachedIdentity() async =>
      (name: 'Ann', email: 'ann@example.com');

  @override
  Future<void> signInCached() async {
    calls.add('resume');
    state = const AsyncValue.loading();
    await release.future;
    state = const AsyncValue.data(null);
  }

  @override
  Future<void> signOut() async {
    calls.add('signOut');
    state = const AsyncValue.data(null);
  }
}
