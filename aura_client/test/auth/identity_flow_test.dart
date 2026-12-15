/// SaaS P1-B: one Firebase identity layer for Google, Apple and email/password sign-in.
///
/// Every method ends in the same place: the Firebase ID token is exchanged for a backend session
/// (`TokenManager.startSession`), the previous account's local data goes if this is someone else,
/// and the profile is the Firebase uid -- which, after the subject-preserving import, is the same
/// id an existing Google user's data is stored under.
library;

import 'dart:convert';

import 'package:aura_client/core/auth/account_client.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/refresh_token_store.dart';
import 'package:aura_client/core/auth/sign_in_refused.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _MemoryRefreshTokenStore implements RefreshTokenStore {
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

class _CountingDb extends AppDatabase {
  _CountingDb() : super.forTesting(NativeDatabase.memory());
  int wipes = 0;
  @override
  Future<void> wipeUserData() async => wipes++;
}

class FakeIdentityService implements IdentityService {
  @override
  Future<List<SecondFactor>> secondFactors() async => const [];
  @override
  Future<TotpEnrollment> startTotpEnrollment() async =>
      const TotpEnrollment(secretKey: 'KEY', otpauthUrl: 'otpauth://totp/AURA:x?secret=KEY');
  @override
  Future<void> finishTotpEnrollment(TotpEnrollment enrollment, String code) async {}
  @override
  Future<void> removeSecondFactor(String uid) async {}
  @override
  List<String> linkedProviders() => const [];
  @override
  Future<void> linkGoogle() async {}
  @override
  Future<void> linkApple() async {}
  @override
  Future<void> linkEmailPassword(String email, String password) async {}

  FakeIdentityService({this.user, this.error, this.token = 'firebase-id-token'});

  IdentityUser? user;
  IdentityError? error;

  /// The account has a second step (SaaS P1-I): sign-in throws this instead of signing in.
  SecondFactorRequired? secondFactor;
  String? token;
  final List<String> calls = [];

  Future<IdentityUser> _signIn(String how) async {
    calls.add(how);
    if (error != null) throw error!;
    if (secondFactor != null) throw secondFactor!;
    return current = user!;
  }

  @override
  IdentityUser? current;

  @override
  Future<void> initialize() async {}

  @override
  Future<IdentityUser?> restore() async => current;

  @override
  Future<IdentityUser> signInWithGoogle() => _signIn('google');

  @override
  Future<IdentityUser> signInWithApple() => _signIn('apple');

  @override
  Future<IdentityUser> signInWithEmail(String email, String password) => _signIn('email:$email');

  @override
  Future<IdentityUser> registerWithEmail(String email, String password, {String? displayName}) =>
      _signIn('register:$email');

  @override
  Future<void> sendPasswordReset(String email) async => calls.add('reset:$email');

  @override
  Future<void> resendVerification() async => calls.add('resend');

  bool verifyOnReload = false;
  bool? lastForceRefresh;

  @override
  Future<IdentityUser?> reload() async {
    calls.add('reload');
    final now = current;
    if (now != null && verifyOnReload) {
      current = IdentityUser(
        uid: now.uid, email: now.email, displayName: now.displayName,
        emailVerified: true, provider: now.provider,
      );
    }
    return current;
  }

  @override
  Future<String?> idToken({bool forceRefresh = false}) async {
    lastForceRefresh = forceRefresh;
    return current == null ? null : token;
  }

  @override
  Future<void> signOut() async {
    calls.add('signOut');
    current = null;
  }

  /// What deleting the identity account answers (account deletion).
  IdentityDeletion deletion = IdentityDeletion.deleted;

  @override
  Future<IdentityDeletion> deleteCurrentUser() async {
    calls.add('deleteUser');
    return deletion;
  }
}

/// The server's side of account deletion: answers [result], or refuses with [error].
class _Account implements AccountClient {
  _Account({this.error});

  final Object? error;
  int calls = 0;

  @override
  Future<AccountDeletionResult> deleteAccount() async {
    calls++;
    if (error != null) throw error!;
    return const AccountDeletionResult(forgotten: true);
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

const _ann = IdentityUser(
  uid: '109876543210987654321',
  email: 'ann@example.com',
  displayName: 'Ann',
  emailVerified: true,
  provider: 'password',
);

void main() {
  late List<http.Request> exchanges;
  late _CountingDb db;

  ProviderContainer container(FakeIdentityService identity, {int status = 200, AccountClient? account}) {
    exchanges = [];
    db = _CountingDb();
    final client = MockClient((request) async {
      exchanges.add(request);
      if (request.url.path.endsWith('/token')) {
        return status == 200
            ? http.Response(jsonEncode({'access_token': 'a', 'refresh_token': 'r', 'expires_in': 900}), 200)
            : http.Response('{"detail":"Invalid or expired credentials."}', status);
      }
      return http.Response('{}', 200);
    });
    final c = ProviderContainer(overrides: [
      backendUrlProvider.overrideWith(_LocalBackend.new),
      identityServiceProvider.overrideWithValue(identity),
      if (account != null) accountClientProvider.overrideWithValue(account),
      databaseProvider.overrideWith((ref) {
        ref.onDispose(db.close);
        return db;
      }),
      tokenManagerProvider.overrideWith(
        (ref) => TokenManager(ref, httpClient: client, store: _MemoryRefreshTokenStore()),
      ),
    ]);
    addTearDown(c.dispose);
    return c;
  }

  setUp(() => FlutterSecureStorage.setMockInitialValues({}));

  test('email sign-in starts the backend session with the Firebase token', () async {
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');

    expect(identity.calls, ['email:ann@example.com']);
    expect(exchanges.single.url.path, '/api/v3/auth/token');
    expect(exchanges.single.headers['Authorization'], 'Bearer firebase-id-token');
    final profile = c.read(authProvider).value!;
    expect(profile.id, _ann.uid);
    expect(profile.email, 'ann@example.com');
  });

  test('Apple sign-in goes through the same completion', () async {
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithApple();

    expect(identity.calls, ['apple']);
    expect(exchanges, hasLength(1));
    expect(c.read(authProvider).value?.id, _ann.uid);
  });

  test('a refused exchange signs out of the identity provider and reports a refusal', () async {
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity, status: 401);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithGoogle();

    expect(identity.calls, ['google', 'signOut']);
    expect(c.read(authProvider).error, isA<SignInRefused>());
  });

  test('a cancelled sign-in is silent: no exchange, no error', () async {
    final identity = FakeIdentityService(
      error: const IdentityError(IdentityErrorKind.cancelled, 'closed'),
    );
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithGoogle();

    expect(exchanges, isEmpty);
    expect(c.read(authProvider).hasError, isFalse);
    expect(c.read(authProvider).value, isNull);
  });

  test('a wrong password surfaces as an IdentityError the page can word', () async {
    final identity = FakeIdentityService(
      error: const IdentityError(IdentityErrorKind.wrongCredentials, 'bad'),
    );
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'nope');

    final error = c.read(authProvider).error;
    expect(error, isA<IdentityError>());
    expect((error! as IdentityError).kind, IdentityErrorKind.wrongCredentials);
    expect(exchanges, isEmpty);
  });

  test('switching to another account forgets the previous account\'s local data', () async {
    FlutterSecureStorage.setMockInitialValues({'user_id': 'someone-else'});
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');

    expect(db.wipes, 1);
  });

  test('the same account signing in again keeps its local data', () async {
    FlutterSecureStorage.setMockInitialValues({'user_id': _ann.uid});
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');

    expect(db.wipes, 0);
  });

  test('getIdToken asks the identity provider, not a cached Google token', () async {
    final identity = FakeIdentityService(user: _ann, token: 'fresh-firebase-token');
    final c = container(identity);
    await c.read(authProvider.future);
    await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');

    expect(await c.read(authProvider.notifier).getIdToken(), 'fresh-firebase-token');
  });

  test('password reset and verification resend reach the identity provider', () async {
    final identity = FakeIdentityService(user: _ann);
    final c = container(identity);
    await c.read(authProvider.future);

    await c.read(authProvider.notifier).sendPasswordReset('ann@example.com');
    await c.read(authProvider.notifier).resendVerification();

    expect(identity.calls, ['reset:ann@example.com', 'resend']);
  });

  group('confirmEmailVerified (review B#1)', () {
    const unverified = IdentityUser(
      uid: 'u-unverified', email: 'dana@example.com', displayName: 'Dana', emailVerified: false, provider: 'password',
    );

    test('once verified, re-exchanges a force-refreshed token so the server sees it', () async {
      final identity = FakeIdentityService(user: unverified, token: 'token-after-verify');
      final c = container(identity);
      await c.read(authProvider.future);
      await c.read(authProvider.notifier).signInWithEmail('dana@example.com', 'correct horse');
      exchanges.clear();
      identity.verifyOnReload = true;

      expect(await c.read(authProvider.notifier).confirmEmailVerified(), isTrue);
      expect(identity.calls, contains('reload'));
      expect(identity.lastForceRefresh, isTrue);
      expect(exchanges.single.headers['Authorization'], 'Bearer token-after-verify');
    });

    test('still unverified: nothing is exchanged', () async {
      final identity = FakeIdentityService(user: unverified);
      final c = container(identity);
      await c.read(authProvider.future);
      await c.read(authProvider.notifier).signInWithEmail('dana@example.com', 'correct horse');
      exchanges.clear();

      expect(await c.read(authProvider.notifier).confirmEmailVerified(), isFalse);
      expect(exchanges, isEmpty);
    });
  });

  group('identityErrorKindFor', () {
    const table = {
      'wrong-password': IdentityErrorKind.wrongCredentials,
      'user-not-found': IdentityErrorKind.wrongCredentials,
      'invalid-credential': IdentityErrorKind.wrongCredentials,
      'invalid-login-credentials': IdentityErrorKind.wrongCredentials,
      'email-already-in-use': IdentityErrorKind.emailInUse,
      'weak-password': IdentityErrorKind.weakPassword,
      'invalid-email': IdentityErrorKind.invalidEmail,
      'network-request-failed': IdentityErrorKind.network,
      'account-exists-with-different-credential': IdentityErrorKind.accountExistsWithDifferentMethod,
      'popup-closed-by-user': IdentityErrorKind.cancelled,
      'cancelled-popup-request': IdentityErrorKind.cancelled,
      'web-context-canceled': IdentityErrorKind.cancelled,
      'canceled': IdentityErrorKind.cancelled,
      // A provider or domain the Firebase project is not set up for is told apart (audit W-13).
      'operation-not-allowed': IdentityErrorKind.notConfigured,
      'unauthorized-domain': IdentityErrorKind.notConfigured,
      'configuration-not-found': IdentityErrorKind.notConfigured,
      'popup-blocked': IdentityErrorKind.popupBlocked,
      'something-new': IdentityErrorKind.unavailable,
    };
    for (final entry in table.entries) {
      test(entry.key, () => expect(identityErrorKindFor(entry.key), entry.value));
    }
  });

  group('TokenManager.exchangePathFor', () {
    test('mobile uses the attested route', () {
      expect(TokenManager.exchangePathFor(isWeb: false), '/token');
    });
    test('the web uses the customer route', () {
      expect(TokenManager.exchangePathFor(isWeb: true), '/consumer/token');
    });
  });

  test('on the web the exchange goes to the customer route without attestation', () async {
    final requests = <http.Request>[];
    final client = MockClient((request) async {
      requests.add(request);
      return http.Response(jsonEncode({'access_token': 'a', 'refresh_token': 'r', 'expires_in': 900}), 200);
    });
    final c = ProviderContainer(overrides: [
      backendUrlProvider.overrideWith(_LocalBackend.new),
      tokenManagerProvider.overrideWith(
        (ref) => TokenManager(ref, httpClient: client, store: _MemoryRefreshTokenStore(), isWeb: true),
      ),
    ]);
    addTearDown(c.dispose);

    expect(await c.read(tokenManagerProvider).startSession('firebase-web'), SessionStart.started);
    expect(requests.single.url.path, '/api/v3/auth/consumer/token');
    expect(requests.single.headers.keys.map((k) => k.toLowerCase()), isNot(contains('x-device-attestation')));
  });

  group('two-step verification (SaaS P1-I)', () {
    SecondFactorRequired challengeFor(FakeIdentityService identity, {bool totp = true}) => SecondFactorRequired(
          totp: totp,
          resolve: (code) async {
            identity.calls.add('code:$code');
            if (code != '123456') throw const IdentityError(IdentityErrorKind.wrongCode, 'no');
            return identity.current = _ann;
          },
        );

    test('a second step: no session until the code, a wrong code can be retried, then one session', () async {
      final identity = FakeIdentityService(user: _ann);
      identity.secondFactor = challengeFor(identity);
      final c = container(identity);
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');
      final state = c.read(authProvider);
      expect(state.error, isA<SecondFactorRequired>());
      expect(exchanges, isEmpty, reason: 'no backend session before the second step');

      final challenge = state.error! as SecondFactorRequired;
      await expectLater(challenge.resolve('000000'),
          throwsA(isA<IdentityError>().having((e) => e.kind, 'kind', IdentityErrorKind.wrongCode)));
      final user = await challenge.resolve('123456');
      await c.read(authProvider.notifier).completeSecondFactor(user);

      expect(exchanges.single.url.path, '/api/v3/auth/token');
      expect(c.read(authProvider).value!.id, _ann.uid);
      expect(identity.calls, ['email:ann@example.com', 'code:000000', 'code:123456']);
    });

    test('cancelling the second step leaves the person signed out with no session', () async {
      final identity = FakeIdentityService(user: _ann);
      identity.secondFactor = challengeFor(identity);
      final c = container(identity);
      await c.read(authProvider.future);

      await c.read(authProvider.notifier).signInWithGoogle();
      await c.read(authProvider.notifier).cancelSecondFactor();

      expect(c.read(authProvider).value, isNull);
      expect(c.read(authProvider).hasError, isFalse);
      expect(exchanges, isEmpty);
      expect(identity.calls, contains('signOut'));
    });

    test('Firebase error codes for the second step', () {
      expect(identityErrorKindFor('invalid-verification-code'), IdentityErrorKind.wrongCode);
      expect(identityErrorKindFor('requires-recent-login'), IdentityErrorKind.reauthRequired);
    });
  });

  group('account deletion removes the sign-in account too', () {
    Future<ProviderContainer> signedIn(FakeIdentityService identity, _Account account) async {
      final c = container(identity, account: account);
      await c.read(authProvider.future);
      await c.read(authProvider.notifier).signInWithEmail('ann@example.com', 'correct horse');
      expect(c.read(authProvider).value?.id, _ann.uid);
      return c;
    }

    test('after the server confirms, the Firebase user is deleted, then this device signs out', () async {
      final identity = FakeIdentityService(user: _ann);
      final account = _Account();
      final c = await signedIn(identity, account);

      final result = await c.read(authProvider.notifier).deleteAccount();

      expect(result.forgotten, isTrue);
      expect(account.calls, 1);
      expect(identity.calls, ['email:ann@example.com', 'deleteUser', 'signOut']);
      expect(c.read(authProvider).value, isNull);
      expect(c.read(authProvider).hasError, isFalse);
    });

    test('Firebase wanting a recent sign-in does not fail the deletion: the device signs out', () async {
      final identity = FakeIdentityService(user: _ann)..deletion = IdentityDeletion.needsRecentLogin;
      final c = await signedIn(identity, _Account());

      final result = await c.read(authProvider.notifier).deleteAccount();

      expect(result.forgotten, isTrue);
      expect(identity.calls, ['email:ann@example.com', 'deleteUser', 'signOut']);
      expect(c.read(authProvider).value, isNull);
      expect(c.read(authProvider).hasError, isFalse);
    });

    test('when the server refuses, the sign-in account is left alone and the person stays signed in',
        () async {
      final identity = FakeIdentityService(user: _ann);
      final c = await signedIn(identity, _Account(error: http.ClientException('offline')));

      await expectLater(c.read(authProvider.notifier).deleteAccount(), throwsA(isA<http.ClientException>()));

      expect(identity.calls, ['email:ann@example.com']);
      expect(c.read(authProvider).value?.id, _ann.uid);
    });
  });
}
