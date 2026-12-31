/// SaaS P1-B: the sign-in screen offers Google, Apple (where Apple requires or supports it) and
/// email/password, and words every failure the identity provider can report.
library;

import 'dart:async';

import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/config/config.dart';
import 'package:aura_client/core/config/firebase_startup.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/auth/presentation/android_app_link.dart';
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/email_sign_in_form.dart';
import 'package:aura_client/features/auth/presentation/login_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:local_auth/local_auth.dart';

class _NoBiometrics implements LocalAuthentication {
  @override
  Future<bool> get canCheckBiometrics async => false;

  @override
  Future<List<BiometricType>> getAvailableBiometrics() async => const [];

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Records what the page asked for; [failWith] makes the next sign-in end in that error.
class _RecordingAuth extends AuthNotifier {
  final List<String> calls = [];
  Object? failWith;

  @override
  FutureOr<UserProfile?> build() => null;

  @override
  Future<bool> hasCachedCredentials() async => false;

  void _finish() {
    final error = failWith;
    state = error == null ? const AsyncValue.data(null) : AsyncValue.error(error, StackTrace.empty);
  }

  @override
  Future<void> signInWithGoogle() async {
    calls.add('google');
    _finish();
  }

  @override
  Future<void> signInWithApple() async {
    calls.add('apple');
    _finish();
  }

  /// When set, an email sign-in stays loading until it completes (MOB-4).
  Completer<void>? hold;

  @override
  Future<void> signInWithEmail(String email, String password) async {
    calls.add('email:$email:$password');
    final wait = hold;
    if (wait != null) {
      state = const AsyncValue.loading();
      await wait.future;
    }
    _finish();
  }

  @override
  Future<void> registerWithEmail(String email, String password, {String? displayName}) async {
    calls.add('register:$email:$password:$displayName');
    _finish();
  }

  @override
  Future<void> sendPasswordReset(String email) async => calls.add('reset:$email');

  @override
  Future<void> completeSecondFactor(IdentityUser user) async {
    calls.add('complete:${user.uid}');
    state = const AsyncValue.data(null);
  }

  @override
  Future<void> cancelSecondFactor() async {
    calls.add('cancel-second-factor');
    state = const AsyncValue.data(null);
  }
}

const _ann = IdentityUser(uid: 'u-ann', email: 'ann@example.com', displayName: 'Ann', emailVerified: true, provider: 'password');

SecondFactorRequired _challenge() => SecondFactorRequired(
      totp: true,
      resolve: (code) async =>
          code == '123456' ? _ann : throw const IdentityError(IdentityErrorKind.wrongCode, 'no'),
    );

Future<_RecordingAuth> _open(WidgetTester tester, {FirebaseStartup firebase = FirebaseStartup.ready, Uri? androidApp}) async {
  final auth = _RecordingAuth();
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        authProvider.overrideWith(() => auth),
        localAuthenticationProvider.overrideWithValue(_NoBiometrics()),
        firebaseStartupProvider.overrideWithValue(firebase),
        if (androidApp != null) androidAppUrlProvider.overrideWithValue(androidApp),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const LoginPage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return auth;
}

Future<void> _openEmailForm(WidgetTester tester) async {
  await tester.ensureVisible(find.text('Continue with email'));
  await tester.tap(find.text('Continue with email'));
  await tester.pumpAndSettle();
}

Future<void> _tapText(WidgetTester tester, String text) async {
  await tester.ensureVisible(find.text(text));
  await tester.tap(find.text(text));
  await tester.pumpAndSettle();
}

Future<void> _enter(WidgetTester tester, String label, String text) async {
  await tester.enterText(find.widgetWithText(TextField, label), text);
}

Future<void> _press(WidgetTester tester, String label) async {
  final button = find.widgetWithText(AuraButton, label);
  await tester.ensureVisible(button);
  await tester.tap(button);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('the desktop IDE signs in under its own product name', (tester) async {
    await _open(tester);

    expect(find.text('AURA AI IDE'), findsOneWidget);
    expect(find.text('AURA AI'), findsNothing);
  }, variant: const TargetPlatformVariant({TargetPlatform.windows, TargetPlatform.linux}));

  testWidgets('every other build signs in as AURA AI', (tester) async {
    await _open(tester);

    expect(find.text('AURA AI'), findsOneWidget);
    expect(find.text('AURA AI IDE'), findsNothing);
  }, variant: const TargetPlatformVariant(
      {TargetPlatform.android, TargetPlatform.iOS, TargetPlatform.macOS}));

  testWidgets('in a browser the Android app is offered under the sign-in card', (tester) async {
    await _open(tester);
    expect(find.text('Install the Android app'), findsNothing, reason: 'an installed app');

    await tester.pumpWidget(const SizedBox.shrink());
    await _open(tester, androidApp: Uri.parse('https://web.aureon-ai.tech/android'));
    expect(find.text('Install the Android app'), findsOneWidget);
    expect(
      tester.getTopLeft(find.text('Install the Android app')).dy,
      greaterThan(tester.getBottomLeft(find.byType(AuraCard)).dy),
    );
  });

  group('appleSignInOffered', () {
    test('iOS and macOS offer Apple, whatever the web flag says', () {
      expect(appleSignInOffered(platform: TargetPlatform.iOS, isWeb: false), isTrue);
      expect(appleSignInOffered(platform: TargetPlatform.macOS, isWeb: false), isTrue);
      expect(
          appleSignInOffered(platform: TargetPlatform.iOS, isWeb: false, webConfigured: false),
          isTrue);
    });
    test('the web offers Apple only when the build says Apple is configured (audit W-13)', () {
      expect(appleSignInOffered(platform: TargetPlatform.android, isWeb: true, webConfigured: true),
          isTrue);
      expect(appleSignInOffered(platform: TargetPlatform.android, isWeb: true, webConfigured: false),
          isFalse);
      // A browser reports its host OS: Safari on a Mac must not bring Apple back.
      expect(appleSignInOffered(platform: TargetPlatform.macOS, isWeb: true, webConfigured: false),
          isFalse);
      expect(appleSignInOffered(platform: TargetPlatform.iOS, isWeb: true, webConfigured: true),
          isTrue);
    });
    test('a build with no APPLE_SIGN_IN_WEB define leaves it off', () {
      expect(AppConfig.appleSignInOnWeb, isFalse);
      expect(appleSignInOffered(platform: TargetPlatform.android, isWeb: true), isFalse);
    });
    test('Android, Linux and Windows apps do not', () {
      expect(appleSignInOffered(platform: TargetPlatform.android, isWeb: false), isFalse);
      expect(appleSignInOffered(platform: TargetPlatform.linux, isWeb: false), isFalse);
      expect(appleSignInOffered(platform: TargetPlatform.windows, isWeb: false), isFalse);
    });
  });

  testWidgets('shows Apple on iOS and calls the Apple sign-in', (tester) async {
    debugDefaultTargetPlatformOverride = TargetPlatform.iOS;
    try {
      final auth = await _open(tester);
      expect(find.text('Continue with Apple'), findsOneWidget);
      await _press(tester, 'Continue with Apple');
      expect(auth.calls, ['apple']);
    } finally {
      debugDefaultTargetPlatformOverride = null;
    }
  });

  testWidgets('does not show Apple on Android', (tester) async {
    await _open(tester);
    expect(find.text('Continue with Apple'), findsNothing);
    expect(find.text('Continue with email'), findsOneWidget);
  });

  testWidgets('email sign-in sends the trimmed address and the password', (tester) async {
    final auth = await _open(tester);
    await _openEmailForm(tester);
    await _enter(tester, 'Email', '  ann@example.com ');
    await _enter(tester, 'Password', 'correct horse');
    await _press(tester, 'Sign in');
    expect(auth.calls, ['email:ann@example.com:correct horse']);
  });

  testWidgets('registration validates before calling the service', (tester) async {
    final auth = await _open(tester);
    await _openEmailForm(tester);
    await _tapText(tester, 'New to AURA? Create an account');

    await _enter(tester, 'Name', 'Ann');
    await _enter(tester, 'Email', 'not-an-email');
    await _enter(tester, 'Password', 'short');
    await _enter(tester, 'Confirm password', 'different');
    await _press(tester, 'Create account');
    expect(auth.calls, isEmpty);
    expect(find.text('Enter a valid email address.'), findsOneWidget);
    expect(find.text('Use at least 8 characters.'), findsOneWidget);
    expect(find.text("The passwords don't match."), findsOneWidget);

    await _enter(tester, 'Email', 'ann@example.com');
    await _enter(tester, 'Password', 'correct horse');
    await _enter(tester, 'Confirm password', 'correct horse');
    await _press(tester, 'Create account');
    expect(auth.calls, ['register:ann@example.com:correct horse:Ann']);
  });

  testWidgets('forgot password never reveals whether the account exists', (tester) async {
    final auth = await _open(tester);
    await _openEmailForm(tester);
    await _tapText(tester, 'Forgot password?');
    await _enter(tester, 'Email', 'nobody@example.com');
    await _press(tester, 'Send reset link');
    expect(auth.calls, ['reset:nobody@example.com']);
    expect(find.text("If an account exists for that address, we've sent a reset link."), findsOneWidget);
  });

  testWidgets('a wrong password is worded, not shown raw', (tester) async {
    final auth = await _open(tester);
    auth.failWith = const IdentityError(IdentityErrorKind.wrongCredentials, 'INVALID_LOGIN_CREDENTIALS');
    await _openEmailForm(tester);
    await _enter(tester, 'Email', 'ann@example.com');
    await _enter(tester, 'Password', 'nope nope');
    await _press(tester, 'Sign in');
    // The user-facing line is the worded one. (Debug builds also open the developer panel with
    // the provider's raw detail -- by design, and never in release.)
    expect(find.text("That email and password don't match an account."), findsOneWidget);
  });

  testWidgets('another sign-in method on the same email is explained', (tester) async {
    final auth = await _open(tester);
    auth.failWith = const IdentityError(IdentityErrorKind.accountExistsWithDifferentMethod, 'x');
    await _press(tester, 'Continue with email');
    await _enter(tester, 'Email', 'ann@example.com');
    await _enter(tester, 'Password', 'correct horse');
    await _press(tester, 'Sign in');
    expect(find.textContaining('already uses another sign-in method'), findsOneWidget);
  });

  testWidgets('a cancelled sign-in shows nothing', (tester) async {
    final auth = await _open(tester);
    await _press(tester, 'Continue with email');
    await _enter(tester, 'Email', 'ann@example.com');
    await _enter(tester, 'Password', 'correct horse');
    await _press(tester, 'Sign in');
    expect(auth.calls, hasLength(1));
    expect(find.byIcon(Icons.error_outline), findsNothing);
    expect(find.textContaining('match an account'), findsNothing);
  });

  group('the second sign-in step (SaaS P1-I)', () {
    testWidgets('a sign-in that needs a code opens the dialog once and finishes with the code', (tester) async {
      final auth = await _open(tester);
      auth.failWith = _challenge();
      await _openEmailForm(tester);
      await _enter(tester, 'Email', 'ann@example.com');
      await _enter(tester, 'Password', 'correct horse');
      await _press(tester, 'Sign in');
      expect(find.byKey(const Key('two-step-code')), findsOneWidget);
      expect(find.byType(Dialog), findsOneWidget);
      expect(find.textContaining('two-step'), findsNothing, reason: 'the challenge is not shown as an error');

      await tester.enterText(find.byKey(const Key('two-step-code')), '123456');
      await tester.tap(find.byKey(const Key('two-step-verify')));
      await tester.pumpAndSettle();
      expect(auth.calls.last, 'complete:u-ann');
      expect(find.byType(Dialog), findsNothing);
    });

    testWidgets('cancelling the code leaves the person signed out', (tester) async {
      final auth = await _open(tester);
      auth.failWith = _challenge();
      await _openEmailForm(tester);
      await _enter(tester, 'Email', 'ann@example.com');
      await _enter(tester, 'Password', 'correct horse');
      await _press(tester, 'Sign in');
      await tester.tap(find.byKey(const Key('two-step-cancel')));
      await tester.pumpAndSettle();
      expect(auth.calls.last, 'cancel-second-factor');
      expect(auth.calls.where((c) => c.startsWith('complete:')), isEmpty);
    });
  });

  group('Firebase did not start', () {
    test('only builds that sign in through Firebase are blocked', () {
      expect(firebaseSignInUnavailable(FirebaseStartup.ready, nativeSignIn: true), isFalse);
      expect(firebaseSignInUnavailable(FirebaseStartup.failed, nativeSignIn: true), isTrue);
      expect(firebaseSignInUnavailable(FirebaseStartup.notConfigured, nativeSignIn: true), isTrue);
      // Linux and Windows sign in through the browser and skip Firebase on purpose.
      expect(firebaseSignInUnavailable(FirebaseStartup.failed, nativeSignIn: false), isFalse);
    });

    testWidgets('the page says sign-in is unavailable instead of offering buttons that fail', (tester) async {
      final auth = await _open(tester, firebase: FirebaseStartup.failed);
      expect(find.byKey(const Key('login-firebase-unavailable')), findsOneWidget);
      expect(
        find.text("Sign-in isn't available on this build. Please update the app or try the web app."),
        findsOneWidget,
      );
      expect(find.text('Sign in with Google'), findsNothing);
      expect(find.text('Continue with email'), findsNothing);
      expect(find.text('Continue with Apple'), findsNothing);
      expect(auth.calls, isEmpty);
    }, variant: const TargetPlatformVariant({TargetPlatform.android, TargetPlatform.iOS}));

    testWidgets('a desktop app that skipped Firebase still signs in through the browser', (tester) async {
      await _open(tester, firebase: FirebaseStartup.failed);
      expect(find.byKey(const Key('login-firebase-unavailable')), findsNothing);
      expect(find.text('Sign in with Google (browser)'), findsOneWidget);
    }, variant: const TargetPlatformVariant({TargetPlatform.windows, TargetPlatform.linux}));
  });

  group('the email form while signing in (MOB-4)', () {
    testWidgets('an empty password is called missing, not short, and nothing is sent', (tester) async {
      final auth = await _open(tester);
      await _openEmailForm(tester);
      await _enter(tester, 'Email', 'ann@example.com');
      await _press(tester, 'Sign in');
      expect(auth.calls, isEmpty);
      expect(find.text('Enter your password.'), findsOneWidget);
      expect(find.text('Use at least 8 characters.'), findsNothing);
    });

    testWidgets('the form stays on screen, locked, while the sign-in runs, and keeps what was typed',
        (tester) async {
      final auth = await _open(tester);
      final hold = auth.hold = Completer<void>();
      auth.failWith = const IdentityError(IdentityErrorKind.wrongCredentials, 'INVALID_LOGIN_CREDENTIALS');
      await _openEmailForm(tester);
      await _enter(tester, 'Email', 'ann@example.com');
      await _enter(tester, 'Password', 'nope nope');
      final signIn = find.widgetWithText(AuraButton, 'Sign in');
      await tester.ensureVisible(signIn);
      await tester.tap(signIn);
      // A spinner never settles: pump frames by hand.
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 200));

      expect(find.byKey(const Key('login-progress')), findsOneWidget);
      expect(find.byType(EmailSignInForm), findsOneWidget);
      expect(
        tester.widget<IgnorePointer>(find.byKey(const Key('login-sign-in-options'))).ignoring,
        isTrue,
      );
      expect(find.text('ann@example.com'), findsOneWidget);

      hold.complete();
      await tester.pumpAndSettle();

      expect(auth.calls, ['email:ann@example.com:nope nope']);
      expect(find.byKey(const Key('login-progress')), findsNothing);
      expect(find.byType(EmailSignInForm), findsOneWidget);
      expect(find.text('ann@example.com'), findsOneWidget, reason: 'the address survives the failed try');
      expect(find.text("That email and password don't match an account."), findsOneWidget);
      expect(
        tester.widget<IgnorePointer>(find.byKey(const Key('login-sign-in-options'))).ignoring,
        isFalse,
      );
    });
  });
}
