/// Account deletion also deletes the Firebase user behind the AURA account, and revokes Apple's
/// tokens where the person signed in with Apple (App Store guideline 5.1.1(v)). Firebase and
/// Apple are faked: these check what `FirebaseIdentityService.deleteCurrentUser` asks of them.
library;

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter_test/flutter_test.dart';

class _Provider extends Fake implements UserInfo {
  _Provider(this.providerId);

  @override
  final String providerId;
}

class _AdditionalInfo extends Fake implements AdditionalUserInfo {
  _AdditionalInfo(this.authorizationCode);

  @override
  final String? authorizationCode;
}

class _Credential extends Fake implements UserCredential {
  _Credential(this.additionalUserInfo);

  @override
  final AdditionalUserInfo? additionalUserInfo;
}

class _User extends Fake implements User {
  _User(this.calls, {required List<String> providers, this.deleteError, this.reauthError, this.code = 'apple-code'})
      : providerData = [for (final p in providers) _Provider(p)];

  final List<String> calls;
  final FirebaseAuthException? deleteError;
  final Object? reauthError;
  final String? code;

  @override
  final List<UserInfo> providerData;

  @override
  Future<UserCredential> reauthenticateWithProvider(AuthProvider provider) async {
    calls.add('reauth:${provider.providerId}');
    if (reauthError != null) throw reauthError!;
    return _Credential(_AdditionalInfo(code));
  }

  @override
  Future<void> delete() async {
    calls.add('delete');
    if (deleteError != null) throw deleteError!;
  }
}

class _Auth extends Fake implements FirebaseAuth {
  _Auth(this.currentUser, this.calls);

  @override
  final User? currentUser;
  final List<String> calls;

  @override
  Future<void> revokeTokenWithAuthorizationCode(String authorizationCode) async =>
      calls.add('revoke:$authorizationCode');
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late List<String> calls;

  setUp(() => calls = []);

  FirebaseIdentityService service(_User? user, {bool appleRevocation = true}) => FirebaseIdentityService(
        auth: _Auth(user, calls),
        appleRevocation: appleRevocation,
      );

  test('a Google or email account is simply deleted', () async {
    final user = _User(calls, providers: ['google.com', 'password']);
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.deleted);
    expect(calls, ['delete']);
  });

  test('an Apple account: a fresh Apple prompt, its code revokes the tokens, then the delete', () async {
    final user = _User(calls, providers: ['apple.com']);
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.deleted);
    expect(calls, ['reauth:apple.com', 'revoke:apple-code', 'delete']);
  });

  test('where no Apple code can be had (the web, Android), Apple is not prompted', () async {
    final user = _User(calls, providers: ['apple.com']);
    expect(await service(user, appleRevocation: false).deleteCurrentUser(), IdentityDeletion.deleted);
    expect(calls, ['delete']);
  });

  test('a cancelled Apple prompt skips the revocation but still deletes', () async {
    final user = _User(calls, providers: ['apple.com'], reauthError: FirebaseAuthException(code: 'canceled'));
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.deleted);
    expect(calls, ['reauth:apple.com', 'delete']);
  });

  test('Apple handing back no code skips the revocation', () async {
    final user = _User(calls, providers: ['apple.com'], code: null);
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.deleted);
    expect(calls, ['reauth:apple.com', 'delete']);
  });

  test('requires-recent-login is reported, not thrown', () async {
    final user = _User(calls, providers: ['password'], deleteError: FirebaseAuthException(code: 'requires-recent-login'));
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.needsRecentLogin);
  });

  test('any other Firebase failure is reported, not thrown', () async {
    final user = _User(calls, providers: ['password'], deleteError: FirebaseAuthException(code: 'network-request-failed'));
    expect(await service(user).deleteCurrentUser(), IdentityDeletion.failed);
  });

  test('no one signed in with Firebase: nothing to delete', () async {
    expect(await service(null).deleteCurrentUser(), IdentityDeletion.noUser);
    expect(calls, isEmpty);
  });
}
