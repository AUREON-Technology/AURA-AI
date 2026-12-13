// T2 (audit): AuraDialog.show opens on the ROOT navigator, but a page under a ShellRoute lives on the
// shell's nested one. A confirm button that popped `Navigator.of(context)` -- the page's context --
// therefore popped the PAGE and left the dialog open. These pin the three dialogs that did that
// (revoke a workspace root, "initialize git here", "allow control from my phone") to the root
// navigator, by running each one from a page pushed inside a ShellRoute.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/hostd/hostd_supervisor_state.dart';
import 'package:aura_client/features/engineering/presentation/git_init_prompt.dart';
import 'package:aura_client/features/engineering/presentation/host_daemon_page.dart';
import 'package:aura_client/features/engineering/presentation/remote_control_toggle.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final _l10n = AppLocalizationsEn();

class _FakeControlClient extends HostdControlClient {
  _FakeControlClient({this.failRevoke, this.failTrust});

  final Object? failRevoke;
  final Object? failTrust;
  final revoked = <String>[];
  final trusted = <String>[];
  final remoteControl = <bool>[];

  @override
  Future<void> revokeRoot(String path) async {
    if (failRevoke != null) throw failRevoke!;
    revoked.add(path);
  }

  @override
  Future<void> setTrusted(String path, bool trusted) async {
    if (failTrust != null) throw failTrust!;
    this.trusted.add('$path=$trusted');
  }

  @override
  Future<bool> setRemoteControl(bool enabled) async {
    remoteControl.add(enabled);
    return enabled;
  }
}

class _FixedPath extends HostdExecutablePathNotifier {
  @override
  Future<String?> build() async => null;
}

/// Pumps [page] pushed on top of a home route, both inside one ShellRoute, so the page's
/// `Navigator.of(context)` is the shell's nested navigator and not the root one.
Future<void> _pumpUnderShell(
  WidgetTester tester, {
  required Widget page,
  required _FakeControlClient client,
}) async {
  tester.view.physicalSize = const Size(1400, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final snapshot = HostdStatusSnapshot(
    reachable: true,
    authenticated: true,
    backendConnected: true,
    roots: [HostdRoot(path: '/home/dev/project', trusted: false)],
  );
  final router = GoRouter(
    initialLocation: '/home',
    routes: [
      ShellRoute(
        builder: (context, state, child) => child,
        routes: [
          GoRoute(
            path: '/home',
            builder: (context, _) => Scaffold(
              body: Center(
                child: TextButton(onPressed: () => context.push('/page'), child: const Text('open page')),
              ),
            ),
          ),
          GoRoute(path: '/page', builder: (_, _) => page),
        ],
      ),
    ],
  );
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        hostdStatusProvider.overrideWith((ref) => Stream.value(snapshot)),
        hostdControlClientProvider.overrideWithValue(client),
        hostdExecutablePathProvider.overrideWith(_FixedPath.new),
        hostdSupervisorStateProvider.overrideWith((ref) => Stream.value(HostdSupervisorState.idle)),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ),
  );
  await tester.pumpAndSettle();
  await tester.tap(find.text('open page'));
  await tester.pumpAndSettle();
}

Finder _inDialog(Finder matching) => find.descendant(of: find.byType(AuraDialog), matching: matching);

void main() {
  group('HostDaemonPage under a ShellRoute', () {
    const daemonPage = HostDaemonPage(platform: TargetPlatform.windows);

    testWidgets('confirming "revoke" closes the dialog, keeps the page, and revokes the root', (tester) async {
      final client = _FakeControlClient();
      await _pumpUnderShell(tester, page: daemonPage, client: client);

      await tester.tap(find.byTooltip(_l10n.engineeringRevoke));
      await tester.pumpAndSettle();
      expect(find.byType(AuraDialog), findsOneWidget);

      await tester.tap(_inDialog(find.text(_l10n.engineeringRevoke)));
      await tester.pumpAndSettle();

      expect(find.byType(AuraDialog), findsNothing, reason: 'the dialog must close');
      expect(find.byType(HostDaemonPage), findsOneWidget, reason: 'the page behind it must stay');
      expect(client.revoked, ['/home/dev/project']);
    });

    testWidgets('cancelling "revoke" revokes nothing', (tester) async {
      final client = _FakeControlClient();
      await _pumpUnderShell(tester, page: daemonPage, client: client);

      await tester.tap(find.byTooltip(_l10n.engineeringRevoke));
      await tester.pumpAndSettle();
      await tester.tap(_inDialog(find.text(_l10n.cancel)));
      await tester.pumpAndSettle();

      expect(find.byType(AuraDialog), findsNothing);
      expect(find.byType(HostDaemonPage), findsOneWidget);
      expect(client.revoked, isEmpty);
    });

    testWidgets('a daemon that stopped answering is a message, not an unhandled error (revoke)', (tester) async {
      final client = _FakeControlClient(failRevoke: HostdControlUnavailable('connection refused'));
      await _pumpUnderShell(tester, page: daemonPage, client: client);

      await tester.tap(find.byTooltip(_l10n.engineeringRevoke));
      await tester.pumpAndSettle();
      await tester.tap(_inDialog(find.text(_l10n.engineeringRevoke)));
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.text(_l10n.coreHostdNotRunningStartIt), findsOneWidget);
    });

    testWidgets('a daemon that refuses is a message, not an unhandled error (trust)', (tester) async {
      final client = _FakeControlClient(failTrust: HostdControlError(409, 'root is busy'));
      await _pumpUnderShell(tester, page: daemonPage, client: client);

      final rootSwitch = find.descendant(of: find.byType(ListTile).first, matching: find.byType(Switch));
      await tester.tap(rootSwitch);
      await tester.pumpAndSettle();

      expect(tester.takeException(), isNull);
      expect(find.text('root is busy'), findsOneWidget);
    });
  });

  group('confirmGitInit under a ShellRoute', () {
    for (final answer in [true, false]) {
      testWidgets(answer ? 'Initialize closes the dialog, keeps the page, answers true' : 'Cancel answers false',
          (tester) async {
        bool? result;
        await _pumpUnderShell(
          tester,
          client: _FakeControlClient(),
          page: Scaffold(
            body: Builder(
              builder: (context) => TextButton(
                onPressed: () async => result = await confirmGitInit(context, '/home/dev/project'),
                child: const Text('ask'),
              ),
            ),
          ),
        );

        await tester.tap(find.text('ask'));
        await tester.pumpAndSettle();
        expect(find.byType(AuraDialog), findsOneWidget);

        await tester.tap(_inDialog(find.text(answer ? _l10n.gitInitConfirmAction : _l10n.cancel)));
        await tester.pumpAndSettle();

        expect(find.byType(AuraDialog), findsNothing, reason: 'the dialog must close');
        expect(find.text('ask'), findsOneWidget, reason: 'the page behind it must stay');
        expect(result, answer);
      });
    }
  });

  group('remote-control confirmation under a ShellRoute', () {
    testWidgets('Allow closes the dialog, keeps the page, and turns control on', (tester) async {
      final client = _FakeControlClient();
      await _pumpUnderShell(
        tester,
        client: client,
        page: const Scaffold(body: HostdRemoteControlToggle(enabled: false)),
      );

      await tester.tap(find.byType(Switch));
      await tester.pumpAndSettle();
      expect(find.byType(AuraDialog), findsOneWidget);

      await tester.tap(_inDialog(find.text(_l10n.hostdRemoteControlConfirmAllow)));
      await tester.pumpAndSettle();

      expect(find.byType(AuraDialog), findsNothing, reason: 'the dialog must close');
      expect(find.byType(HostdRemoteControlToggle), findsOneWidget, reason: 'the page behind it must stay');
      expect(client.remoteControl, [true]);
    });
  });
}
