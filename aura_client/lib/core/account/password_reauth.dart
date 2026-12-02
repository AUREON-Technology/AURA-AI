// The proof `POST /api/v3/me/password` needs: a Firebase ID token from signing in with the
// CURRENT password just now (the server checks `sign_in_provider == "password"` and a recent
// `auth_time`). The server never sees the current password, only this token.
//
// A provider of its own rather than a method on IdentityService, so the many fakes of that
// interface do not each need a stub, and a widget test can replace just this step.
import 'package:firebase_auth/firebase_auth.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/auth/identity_service.dart';

typedef FreshPasswordToken = Future<String> Function(String currentPassword);

final freshPasswordTokenProvider = Provider<FreshPasswordToken>((ref) => (currentPassword) async {
      final user = FirebaseAuth.instance.currentUser;
      final email = user?.email;
      if (user == null || email == null || email.isEmpty) {
        throw const IdentityError(IdentityErrorKind.unavailable, 'no signed-in user with an email');
      }
      try {
        final credential = await user.reauthenticateWithCredential(
          EmailAuthProvider.credential(email: email, password: currentPassword),
        );
        final token = await (credential.user ?? user).getIdToken(true);
        if (token == null || token.isEmpty) {
          throw const IdentityError(IdentityErrorKind.unavailable, 'Firebase returned no ID token');
        }
        return token;
      } on FirebaseAuthException catch (e) {
        throw IdentityError(identityErrorKindFor(e.code), e.message ?? e.code);
      }
    });
