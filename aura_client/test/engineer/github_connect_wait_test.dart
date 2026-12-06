// Audit E8: there is no deep link back from GitHub's authorization page, so after Connect the page
// waits and checks on its own (on resume, and every few seconds for a while) until the account is
// linked, instead of showing "not connected" until the person pulls to refresh.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/github_connection_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

GithubConnectionStatus _status({required bool connected}) =>
    GithubConnectionStatus.fromJson({'connected': connected, if (connected) 'github_login': 'octo'});

Future<({List<int> fetches, void Function() link})> _pump(WidgetTester tester, {bool opens = true}) async {
  var connected = false;
  final fetches = <int>[];
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        githubConnectionStatusProvider.overrideWith((ref) async {
          fetches.add(fetches.length);
          return _status(connected: connected);
        }),
        githubAuthorizeLauncherProvider.overrideWithValue(
          () async => (opened: opens, url: 'https://github.test/authorize'),
        ),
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
  return (fetches: fetches, link: () => connected = true);
}

void main() {
  testWidgets('after Connect the page waits, checks on its own, and says when it is linked', (tester) async {
    final probe = await _pump(tester);
    expect(find.byKey(const Key('github-waiting')), findsNothing);

    await tester.tap(find.text('Connect GitHub').first);
    await tester.pump();
    expect(find.byKey(const Key('github-waiting')), findsOneWidget);

    final before = probe.fetches.length;
    await tester.pump(githubConnectPollEvery);
    await tester.pump();
    expect(probe.fetches.length, greaterThan(before), reason: 'it checks again on its own');

    probe.link(); // the person finished in the browser
    await tester.pump(githubConnectPollEvery);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('github-waiting')), findsNothing);
    expect(find.textContaining('octo'), findsWidgets);
  });

  testWidgets('coming back to the app checks at once', (tester) async {
    final probe = await _pump(tester);
    await tester.tap(find.text('Connect GitHub').first);
    await tester.pump();
    final before = probe.fetches.length;

    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.paused);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.hidden);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.inactive);
    tester.binding.handleAppLifecycleStateChanged(AppLifecycleState.resumed);
    await tester.pump();
    expect(probe.fetches.length, greaterThan(before));
    // Stop the periodic check so the test ends with no pending timer.
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('it stops checking on its own after a while', (tester) async {
    final probe = await _pump(tester);
    await tester.tap(find.text('Connect GitHub').first);
    await tester.pump();
    await tester.pump(githubConnectWaitFor + githubConnectPollEvery);
    await tester.pump();
    final after = probe.fetches.length;
    await tester.pump(githubConnectPollEvery * 3);
    expect(probe.fetches.length, after, reason: 'no polling for ever');
    // "Check now" is still there for a slow browser.
    await tester.tap(find.byKey(const Key('github-check-now')));
    await tester.pump();
    expect(probe.fetches.length, after + 1);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('no browser opened: nothing to wait for', (tester) async {
    await _pump(tester, opens: false);
    await tester.tap(find.text('Connect GitHub').first);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('github-waiting')), findsNothing);
  });
}
