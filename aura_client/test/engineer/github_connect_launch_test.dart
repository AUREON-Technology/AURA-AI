// Audit W-14: when the browser will not open GitHub (a blocked window, a slow network), Connect is
// not a dead end: the fetched address is shown to open or copy, and the page then waits as usual.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:aura_client/features/engineering/presentation/github_connection_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _url = 'https://github.com/login/oauth/authorize?client_id=x&state=y';

Future<void> _pump(WidgetTester tester, Future<GithubLaunch> Function() launch) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        githubConnectionStatusProvider
            .overrideWith((ref) async => GithubConnectionStatus.fromJson({'connected': false})),
        githubAuthorizeLauncherProvider.overrideWithValue(launch),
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
}

void main() {
  testWidgets('a browser that would not open GitHub still gets the link, to copy or open', (tester) async {
    await _pump(tester, () async => (opened: false, url: _url));
    expect(find.byKey(const Key('github-manual-url')), findsNothing);

    await tester.tap(find.text('Connect GitHub').first);
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('github-manual-url')), findsOneWidget);
    expect(find.text(_url), findsOneWidget);
    expect(find.byKey(const Key('github-open-link')), findsOneWidget);
    expect(find.byKey(const Key('github-waiting')), findsNothing, reason: 'nothing opened yet');

    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
    await tester.tap(find.byKey(const Key('github-copy-link')));
    await tester.pump();
    expect(copied, _url);
    // Copying hands the link to the person: the page now waits for them to finish.
    expect(find.byKey(const Key('github-waiting')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('a launch that worked shows no link', (tester) async {
    await _pump(tester, () async => (opened: true, url: _url));
    await tester.tap(find.text('Connect GitHub').first);
    await tester.pump();
    expect(find.byKey(const Key('github-manual-url')), findsNothing);
    expect(find.byKey(const Key('github-waiting')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('no address at all (the fetch failed) shows the failure, not a link', (tester) async {
    await _pump(tester, () async => throw Exception('boom'));
    await tester.tap(find.text('Connect GitHub').first);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('github-manual-url')), findsNothing);
    expect(find.byKey(const Key('github-waiting')), findsNothing);
  });

  testWidgets('Connect asks the launcher before anything else is awaited (the click must reach it)',
      (tester) async {
    var calls = 0;
    await _pump(tester, () {
      calls++;
      return Future.value((opened: true, url: _url));
    });
    await tester.tap(find.text('Connect GitHub').first);
    // No pump in between: the launcher already ran, inside the tap.
    expect(calls, 1);
    await tester.pump();
    await tester.pumpWidget(const SizedBox());
  });
}
