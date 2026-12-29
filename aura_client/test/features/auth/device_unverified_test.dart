// What a person sees while the server cannot verify their phone: one notice under the status bar on
// every screen, and a profile page that does not send them to sign out.
import 'dart:async';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/device_unverified_notice.dart';
import 'package:aura_client/features/auth/presentation/profile_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Auth extends AuthNotifier {
  _Auth(this.profile);
  final UserProfile? profile;

  @override
  Future<UserProfile?> build() async => profile;
}

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  int retries = 0;
  final answer = Completer<bool>();

  @override
  Future<bool> retryDeviceCheck() {
    retries++;
    return answer.future;
  }
}

class _RefusedAccount implements AccountClient {
  @override
  Future<AccountProfile> profile() async =>
      throw AuraApiError.fromResponse(statusCode: 401, body: '{"detail":"Not authenticated"}');

  @override
  dynamic noSuchMethod(Invocation invocation) => throw StateError('no server in this test');
}

class _NoIdentity implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => throw StateError('no identity in this test');
}

const _statusBar = 40.0;

void main() {
  final person = UserProfile(id: 'u1', email: 'a@example.com', displayName: 'Anas');

  late _Tokens tokens;

  Future<ProviderContainer> pump(
    WidgetTester tester, {
    required Widget home,
    UserProfile? as,
    Locale locale = const Locale('en'),
    bool refused = true,
    double textScale = 1,
  }) async {
    tester.view.physicalSize = const Size(360, 780);
    tester.view.devicePixelRatio = 1;
    tester.view.padding = const FakeViewPadding(top: _statusBar);
    tester.view.viewPadding = const FakeViewPadding(top: _statusBar);
    addTearDown(tester.view.reset);
    final container = ProviderContainer(overrides: [
      authProvider.overrideWith(() => _Auth(as)),
      tokenManagerProvider.overrideWith((ref) => tokens = _Tokens(ref)),
      accountClientProvider.overrideWithValue(_RefusedAccount()),
      accountHasPasswordProvider.overrideWithValue(false),
      identityServiceProvider.overrideWithValue(_NoIdentity()),
    ]);
    addTearDown(container.dispose);
    if (refused) {
      container.read(authExchangeFailureProvider.notifier).set(AuthExchangeFailure.deviceAttestationRejected);
    }
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        builder: (context, child) => MediaQuery(
          data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(textScale)),
          child: DeviceUnverifiedNotice(child: child!),
        ),
        home: home,
      ),
    ));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    return container;
  }

  final notice = find.byKey(const Key('device-unverified-notice'));

  for (final (language, scale) in [('en', 1.0), ('ar', 1.0), ('en', 2.0), ('ar', 2.0)]) {
    final l10n = lookupAppLocalizations(Locale(language));

    testWidgets('the notice is under the status bar and says what is off ($language, text x$scale)', (tester) async {
      await pump(tester,
          home: Scaffold(appBar: AppBar(title: const Text('Title'))),
          as: person,
          locale: Locale(language),
          textScale: scale);

      expect(find.text(l10n.deviceUnverifiedBanner), findsOneWidget);
      expect(find.text(l10n.deviceUnverifiedTryAgain), findsOneWidget);
      expect(tester.getTopLeft(notice).dy, _statusBar);
      // The page below starts right after it, with no second gap for the status bar.
      expect(tester.getTopLeft(find.byType(AppBar)).dy, tester.getBottomLeft(notice).dy);
      expect(tester.getSize(find.byType(AppBar)).height, kToolbarHeight);
      expect(tester.takeException(), isNull);
    });

    testWidgets('the profile page says it in full and shows Sign out whole ($language, text x$scale)', (tester) async {
      await pump(tester, home: const ProfilePage(), as: person, locale: Locale(language), textScale: scale);

      expect(find.text(l10n.accountDetailsWaitTitle), findsOneWidget);
      expect(find.text(l10n.accountDetailsWaitBody), findsOneWidget);
      expect(find.text(l10n.failureAuthRequiredTitle), findsNothing);
      // The letter is drawn here: no name is sent to an image service.
      expect(find.byType(Image), findsNothing);
      expect(tester.widget<CircleAvatar>(find.byType(CircleAvatar)).foregroundImage, isNull);
      expect(find.text('A'), findsOneWidget);

      await tester.scrollUntilVisible(find.text(l10n.signOut), 200);
      await tester.pumpAndSettle();
      final signOut = tester.getRect(find.byKey(const ValueKey('settings-sign-out')));
      expect(signOut.left, 24);
      expect(signOut.right, 360 - 24);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Try again shows that it is checking, then goes when the phone passes', (tester) async {
    final container = await pump(tester, home: const Scaffold(), as: person);
    await tester.tap(find.text('Try again'));
    await tester.pump();
    expect(tokens.retries, 1);
    expect(find.text('Checking…'), findsOneWidget);
    await tester.tap(find.text('Checking…'));
    expect(tokens.retries, 1, reason: 'not pressable while it runs');

    container.read(authExchangeFailureProvider.notifier).set(AuthExchangeFailure.none);
    tokens.answer.complete(true);
    await tester.pumpAndSettle();
    expect(notice, findsNothing);
  });

  testWidgets('the screen below keeps what was typed when the notice comes and goes', (tester) async {
    final container = await pump(tester, home: const Scaffold(body: TextField()), as: person, refused: false);
    expect(notice, findsNothing);
    await tester.enterText(find.byType(TextField), 'half a sentence');
    final failure = container.read(authExchangeFailureProvider.notifier);
    failure.set(AuthExchangeFailure.deviceAttestationRejected);
    await tester.pumpAndSettle();
    expect(notice, findsOneWidget);
    failure.set(AuthExchangeFailure.none);
    await tester.pumpAndSettle();
    expect(notice, findsNothing);
    expect(find.text('half a sentence'), findsOneWidget);
  });

  testWidgets('nobody signed in, no notice', (tester) async {
    await pump(tester, home: const Scaffold());
    expect(notice, findsNothing);
  });
}
