// GitHub-connect audit: G-03 (a stored connection the Engineer cannot use offers Reconnect), G-06
// (Disconnect asks first), and the polling states (a timed-out wait stops spinning; one failed
// check does not end the wait).
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/github_connection_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

GithubConnectionStatus _status(Map<String, dynamic> json) => GithubConnectionStatus.fromJson(json);

class _Harness {
  _Harness(this.next);

  /// What the next status check answers; an Exception throws.
  Object Function() next;
  int checks = 0;
  int launches = 0;
}

Future<_Harness> _pump(
  WidgetTester tester,
  Object Function() next, {
  bool opens = true,
}) async {
  final harness = _Harness(next);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        githubConnectionStatusProvider.overrideWith((ref) async {
          harness.checks++;
          final answer = harness.next();
          if (answer is Exception) throw answer;
          return answer as GithubConnectionStatus;
        }),
        githubAuthorizeLauncherProvider.overrideWithValue(() async {
          harness.launches++;
          return (opened: opens, url: 'https://github.test/authorize');
        }),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const GithubConnectionPage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return harness;
}

void main() {
  final en = lookupAppLocalizations(const Locale('en'));

  group('GithubConnectionStatus', () {
    test('a backend that does not send usable is treated as usable', () {
      final s = _status({'connected': true, 'github_login': 'octo'});
      expect(s.usable, isTrue);
      expect(s.needsReconnect, isFalse);
    });
    test('connected with usable false needs a reconnect, and keeps the reason', () {
      final s = _status({'connected': true, 'usable': false, 'reason': 'token_expired'});
      expect(s.needsReconnect, isTrue);
      expect(s.reason, 'token_expired');
    });
    test('not connected never "needs reconnect"', () {
      expect(_status({'connected': false, 'usable': false}).needsReconnect, isFalse);
    });
  });

  group('authorize URL', () {
    test('asks GitHub to show the account picker', () {
      final url = withAccountPicker('https://github.com/login/oauth/authorize?client_id=x&state=y');
      expect(Uri.parse(url).queryParameters, {'client_id': 'x', 'state': 'y', 'prompt': 'select_account'});
    });
    test('leaves a prompt the backend already set alone', () {
      const url = 'https://github.com/login/oauth/authorize?client_id=x&prompt=consent';
      expect(withAccountPicker(url), url);
    });
  });

  group('Reconnect (G-03)', () {
    testWidgets('a connection the tools cannot use offers Reconnect, not a plain "Connected"', (tester) async {
      final h = await _pump(
        tester,
        () => _status({'connected': true, 'github_login': 'octo', 'usable': false, 'reason': 'refresh_expired'}),
      );
      expect(find.byKey(const Key('github-reconnect')), findsOneWidget);
      expect(find.text(en.engineeringGithubNeedsReconnect), findsOneWidget);
      expect(find.text(en.engineeringGithubReasonExpired), findsOneWidget);
      expect(find.text(en.engineeringGithubConnectedBody), findsNothing);

      await tester.tap(find.byKey(const Key('github-reconnect')));
      await tester.pump();
      expect(h.launches, 1, reason: 'Reconnect goes through the ordinary connect flow');
      expect(find.byKey(const Key('github-waiting')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    for (final reason in ['token_expired', 'refresh_expired', 'refresh_failed']) {
      testWidgets('the backend reason "$reason" gets the expired sentence', (tester) async {
        await _pump(tester, () => _status({'connected': true, 'usable': false, 'reason': reason}));
        expect(find.text(en.engineeringGithubReasonExpired), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
      });
    }

    testWidgets('an unknown reason gets the general sentence, never the raw string', (tester) async {
      await _pump(tester, () => _status({'connected': true, 'usable': false, 'reason': 'client_unusable_42'}));
      expect(find.text(en.engineeringGithubReasonGeneric), findsOneWidget);
      expect(find.textContaining('client_unusable_42'), findsNothing);
    });

    testWidgets('a working connection shows Disconnect and no Reconnect', (tester) async {
      await _pump(tester, () => _status({'connected': true, 'github_login': 'octo'}));
      expect(find.byKey(const Key('github-reconnect')), findsNothing);
      expect(find.text(en.engineeringGithubDisconnect), findsOneWidget);
    });

    testWidgets('once the connection is usable again the wait ends', (tester) async {
      var usable = false;
      await _pump(tester, () => _status({'connected': true, 'github_login': 'octo', 'usable': usable}));
      await tester.tap(find.byKey(const Key('github-reconnect')));
      await tester.pump();
      expect(find.byKey(const Key('github-waiting')), findsOneWidget);

      usable = true;
      await tester.pump(githubConnectPollEvery);
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('github-waiting')), findsNothing);
      expect(find.byKey(const Key('github-reconnect')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    });
  });

  group('Disconnect (G-06)', () {
    testWidgets('asks first, says the tools stop, and does nothing on Cancel', (tester) async {
      final h = await _pump(tester, () => _status({'connected': true, 'github_login': 'octo'}));
      await tester.tap(find.byKey(const Key('github-disconnect')));
      await tester.pumpAndSettle();

      expect(find.text(en.engineeringGithubDisconnectTitle), findsOneWidget);
      expect(find.text(en.engineeringGithubDisconnectBody), findsOneWidget);
      final checksBefore = h.checks;

      await tester.tap(find.text(en.cancel));
      await tester.pumpAndSettle();
      expect(find.text(en.engineeringGithubDisconnectTitle), findsNothing);
      expect(h.checks, checksBefore, reason: 'cancelling disconnects nothing');
      expect(find.text(en.engineeringGithubConnectedAs('octo')), findsOneWidget);
    });
  });

  group('waiting states', () {
    testWidgets('a wait that runs out stops the spinner and offers Check now and Try again', (tester) async {
      final h = await _pump(tester, () => _status({'connected': false}));
      await tester.tap(find.text(en.engineeringGithubConnect).first);
      await tester.pump();
      expect(find.byKey(const Key('github-waiting')), findsOneWidget);

      await tester.pump(githubConnectWaitFor + githubConnectPollEvery * 2);
      await tester.pump();
      expect(find.byKey(const Key('github-waiting')), findsNothing);
      expect(find.byType(CircularProgressIndicator), findsNothing, reason: 'no spinner promising progress');
      expect(find.byKey(const Key('github-timed-out')), findsOneWidget);
      expect(find.text(en.engineeringGithubTimedOut), findsOneWidget);

      await tester.tap(find.byKey(const Key('github-try-again')));
      await tester.pump();
      expect(h.launches, 2, reason: 'Try again starts the connect flow again');
      expect(find.byKey(const Key('github-timed-out')), findsNothing);
      expect(find.byKey(const Key('github-waiting')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('one failed check does not end the wait or the page', (tester) async {
      var fail = false;
      await _pump(tester, () => fail ? Exception('blip') : _status({'connected': false}));
      await tester.tap(find.text(en.engineeringGithubConnect).first);
      await tester.pump();

      fail = true;
      await tester.pump(githubConnectPollEvery);
      await tester.pump();
      expect(find.byKey(const Key('github-waiting')), findsOneWidget, reason: 'still waiting');
      expect(find.text(en.engineeringGithubConnect), findsWidgets, reason: 'the page is still there');

      fail = false;
      await tester.pump(githubConnectPollEvery);
      await tester.pump();
      expect(find.byKey(const Key('github-waiting')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });

    testWidgets('several failed checks in a row give up, and say so', (tester) async {
      var fail = false;
      await _pump(tester, () => fail ? Exception('down') : _status({'connected': false}));
      await tester.tap(find.text(en.engineeringGithubConnect).first);
      await tester.pump();

      fail = true;
      for (var i = 0; i < githubConnectMaxPollErrors + 1; i++) {
        await tester.pump(githubConnectPollEvery);
        await tester.pump();
      }
      expect(find.byKey(const Key('github-waiting')), findsNothing);
      expect(find.byKey(const Key('github-checks-failed')), findsOneWidget);
      expect(find.text(en.engineeringGithubChecksFailed), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    });
  });
}
