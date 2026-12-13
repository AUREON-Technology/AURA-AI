// How Firebase came up at launch (main.dart), so the login page can say up front that sign-in
// cannot work on this build instead of letting each sign-in button fail in turn.

import 'package:flutter_riverpod/flutter_riverpod.dart';

enum FirebaseStartup {
  /// Firebase started (or the test or build never needed it).
  ready,

  /// A web build given no Firebase options (core/config/firebase_web_options.dart).
  notConfigured,

  /// `Firebase.initializeApp` threw: a missing or broken google-services.json or plist.
  failed,
}

/// Set once in main.dart. Defaults to [FirebaseStartup.ready], so a test that does not set it
/// sees the login page as it always was.
final firebaseStartupProvider = Provider<FirebaseStartup>((ref) => FirebaseStartup.ready);

/// Whether Google, Apple and email sign-in cannot work here. Only where they go through Firebase
/// ([nativeSignIn]: the web, Android, iOS and macOS): the Linux and Windows apps sign in through
/// the browser and skip Firebase on purpose, so a failed start there blocks nothing.
bool firebaseSignInUnavailable(FirebaseStartup startup, {required bool nativeSignIn}) =>
    nativeSignIn && startup != FirebaseStartup.ready;
