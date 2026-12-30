// UX-08: the computer's file browser says when something is loading or failed, and never shows a
// state a check has not confirmed.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/features/engineering/presentation/host_file_browser_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Hostd implements HostdControlClient {
  Object? failList;
  Object? failRead;

  @override
  Future<Map<String, dynamic>> listDirectory({required String root, String path = ''}) async {
    if (failList != null) throw failList!;
    return {
      'entries': [
        {'name': 'lib', 'is_dir': true},
        {'name': 'README.md', 'is_dir': false},
      ],
    };
  }

  @override
  Future<Map<String, dynamic>> readFile({required String root, required String path}) async {
    if (failRead != null) throw failRead!;
    return {'content': '# Hello', 'truncated': false};
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => throw UnimplementedError('${invocation.memberName}');
}

Widget _app(Widget home, List overrides) => ProviderScope(
      overrides: [...overrides],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: home,
      ),
    );

void main() {
  group('Computer file browser', () {
    testWidgets('a folder that cannot be read says so, and Retry reads it again', (tester) async {
      final hostd = _Hostd()..failList = HostdControlError(503, 'The computer is not answering');
      await tester.pumpWidget(_app(const HostFileBrowserPage(root: '/home/me/app'), [
        hostdControlClientProvider.overrideWithValue(hostd),
      ]));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('host-files-error')), findsOneWidget);
      expect(find.byKey(const Key('host-files-retry')), findsOneWidget);

      hostd.failList = null;
      await tester.tap(find.byKey(const Key('host-files-retry')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('host-files-error')), findsNothing);
      expect(find.text('README.md'), findsOneWidget);
    });

    testWidgets('a file that cannot be opened is said and the folder stays listed', (tester) async {
      final hostd = _Hostd()..failRead = HostdControlError(403, 'Not allowed');
      await tester.pumpWidget(_app(const HostFileBrowserPage(root: '/home/me/app'), [
        hostdControlClientProvider.overrideWithValue(hostd),
      ]));
      await tester.pumpAndSettle();
      await tester.tap(find.text('README.md'));
      await tester.pumpAndSettle();
      expect(find.text('Could not open this file: Not allowed'), findsOneWidget);
      expect(find.text('lib'), findsOneWidget);
      expect(find.byKey(const Key('host-files-error')), findsNothing);
    });
  });
}
