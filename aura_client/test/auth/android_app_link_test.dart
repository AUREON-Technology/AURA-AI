/// The web app's "Install the Android app": under the sign-in card and in Settings, Help, in a
/// browser that is not an iPhone's. It opens the web service's `/android`, which knows the release.
library;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/auth/presentation/android_app_link.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

final _url = Uri.parse('https://web.aureon-ai.tech/android');

Widget _app(Widget home, List<Override> overrides, {Locale locale = const Locale('en')}) => ProviderScope(
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: home),
      ),
    );

void main() {
  test('it is offered in a browser, but not on an iPhone, and never in an installed app', () {
    for (final platform in [TargetPlatform.android, TargetPlatform.windows, TargetPlatform.macOS]) {
      expect(androidAppOffered(platform: platform, isWeb: true), isTrue, reason: '$platform');
      expect(androidAppOffered(platform: platform, isWeb: false), isFalse, reason: '$platform');
    }
    expect(androidAppOffered(platform: TargetPlatform.iOS, isWeb: true), isFalse);
  });

  test('the address sits next to the app on the same host, outside /app', () {
    expect(androidAppUrlFor('https://web.aureon-ai.tech/app'), _url);
    expect(androidAppUrlFor('http://localhost:8080/app'), Uri.parse('http://localhost:8080/android'));
    expect(androidAppUrlFor(''), isNull);
  });

  testWidgets('an installed app shows nothing', (tester) async {
    await tester.pumpWidget(_app(const AndroidAppLink(), const []));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('login-android-app')), findsNothing);
  });

  testWidgets('the link and the Settings row both open the download', (tester) async {
    final opened = <Uri>[];
    await tester.pumpWidget(_app(
      Column(children: [const AndroidAppLink(), AndroidAppRow(url: _url)]),
      [
        androidAppUrlProvider.overrideWithValue(_url),
        androidAppLauncherProvider.overrideWithValue((uri) async {
          opened.add(uri);
          return true;
        }),
      ],
    ));
    await tester.pumpAndSettle();
    expect(find.text('Install the Android app'), findsNWidgets(2));
    await tester.tap(find.byKey(const Key('login-android-app')));
    await tester.tap(find.byKey(const Key('settings-android-app')));
    await tester.pumpAndSettle();
    expect(opened, [_url, _url]);
  });

  testWidgets('it is offered in Arabic', (tester) async {
    await tester.pumpWidget(_app(
      const AndroidAppLink(),
      [androidAppUrlProvider.overrideWithValue(_url)],
      locale: const Locale('ar'),
    ));
    await tester.pumpAndSettle();
    expect(find.text('نزّل تطبيق أندرويد'), findsOneWidget);
  });
}
