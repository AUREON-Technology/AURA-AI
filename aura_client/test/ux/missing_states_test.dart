// UX-08: the engine status page and the computer's file browser each say when something is
// loading or failed, and never show a state a check has not confirmed.
import 'package:aura_client/core/ai/ai_router/aura_ai_router.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/features/engineering/presentation/host_file_browser_page.dart';
import 'package:aura_client/features/models/presentation/model_manager_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// Answers [probeGateway] when [answer] completes, recording an unreachable status as the real
/// router does.
class _Router implements AuraAIRouter {
  _Router(this.ref, {required this.ok});
  final Ref ref;
  bool ok;
  int probes = 0;

  @override
  Future<bool> probeGateway() async {
    probes++;
    await Future<void>.delayed(const Duration(milliseconds: 50));
    ref.read(aiRouterStatusProvider.notifier).updateStatus(AIRouterStatus(
          activeModel: 'server',
          latencyMs: 42,
          status: ok ? 'Online' : 'AURA unreachable',
          isOffline: !ok,
        ));
    return ok;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => throw UnimplementedError('${invocation.memberName}');
}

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
  group('Engine status', () {
    // The page's lower section reads the server; only the reachability card is under test.
    Widget card() => const ModelManagerPage();

    testWidgets('says it is checking, never "reachable", until a check answers', (tester) async {
      late _Router router;
      await tester.pumpWidget(_app(card(), [
        aiRouter.overrideWith((ref) => router = _Router(ref, ok: true)),
      ]));
      await tester.pump();
      expect(find.text('Checking whether AURA can be reached'), findsOneWidget);
      expect(find.byIcon(Icons.cloud_done_outlined), findsNothing);
      await tester.pump(const Duration(milliseconds: 100));
      expect(router.probes, 1);
      expect(find.text('AURA can be reached'), findsOneWidget);
    });

    testWidgets('an unreachable AURA is said, with what to do, and Check again checks', (tester) async {
      late _Router router;
      await tester.pumpWidget(_app(card(), [
        aiRouter.overrideWith((ref) => router = _Router(ref, ok: false)),
      ]));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));
      expect(find.text("AURA can't be reached right now"), findsOneWidget);
      expect(find.byKey(const Key('models-unreachable-help')), findsOneWidget);

      router.ok = true;
      await tester.tap(find.byKey(const Key('models-check-again')));
      await tester.pump();
      expect(find.text('Checking whether AURA can be reached'), findsOneWidget);
      await tester.pump(const Duration(milliseconds: 100));
      expect(router.probes, 2);
      expect(find.text('AURA can be reached'), findsOneWidget);
    });
  });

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
