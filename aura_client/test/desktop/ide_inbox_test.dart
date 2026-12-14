/// The title bar's bell is the inbox (2026-12-13): its badge counts the approvals, the tasks that
/// wait for the person and an update that is ready, and it opens a short list of them. It took over
/// the status bar's bell, so the update offer and a failed update check are checked here too.
///
/// Pumped inside the real IDE, so a tap is checked by where it lands.
library;

import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/agent/agent_panel.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'ide_app_harness.dart';

class _Control extends Fake implements HostdControlClient {
  final responses = <(String, bool)>[];

  @override
  Future<void> respondToApproval(String id, bool approved) async => responses.add((id, approved));
}

class _NoAsset implements UpdateAsset {
  const _NoAsset();

  @override
  Uri get url => Uri.parse('https://example.invalid/aura.exe');

  @override
  String get sha256 => '';

  @override
  int? get size => null;
}

const _update = AvailableUpdate(
  version: AppVersion(9, 9, 9),
  asset: _NoAsset(),
  isRollback: false,
);

PendingApprovalSnapshot _approval(String id) => PendingApprovalSnapshot(
      id: id,
      kind: PendingApprovalKind.command,
      command: 'flutter pub get',
      cwd: '/tmp/ws-1',
      root: '/tmp/ws-1',
      requestedAt: DateTime(2026, 12, 13),
    );

const _held = HeldApprovalGroup(
  conversationId: 'c1',
  title: 'Release notes',
  calls: ['send_email'],
  onThisDevice: false,
  expiresAt: null,
);

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final app = IdeAppHarness()..register();
  final l10n = lookupAppLocalizations(const Locale('en'));

  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
  });

  final bell = find.byKey(const ValueKey('ide-inbox-button'));
  final inbox = find.byKey(const ValueKey('ide-inbox'));

  Finder inInbox(Finder finder) => find.descendant(of: inbox, matching: finder);

  /// No update, no task waiting and no chats, unless a test says otherwise: the real providers
  /// read the network.
  List<Override> quiet({AvailableUpdate? update, int waiting = 0}) => [
        desktopUpdateProvider.overrideWith((ref) => Future.value(update)),
        waitingTaskCountProvider.overrideWith((ref) => waiting),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ];

  /// A tap that lands on something else (a scrim, a floating panel) is a failure, not a warning.
  Future<void> tap(WidgetTester tester, Finder finder) async {
    WidgetController.hitTestWarningShouldBeFatal = true;
    try {
      await tester.tap(finder);
    } finally {
      WidgetController.hitTestWarningShouldBeFatal = false;
    }
    await settle(tester);
  }

  testWidgets('with nothing waiting the bell says so, and opens and closes', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: quiet(), (router, container) async {
      expect(find.byTooltip(l10n.ideInboxTitle), findsOneWidget);
      expect(inbox, findsNothing);

      await tap(tester, bell);
      expect(inInbox(find.byKey(const ValueKey('ide-inbox-empty'))), findsOneWidget);
      expect(inInbox(find.text(l10n.ideInboxEmpty)), findsOneWidget);

      await tap(tester, bell);
      expect(inbox, findsNothing);
    });
  });

  testWidgets('the badge counts approvals, waiting tasks and an update, and says so', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      approvals: [_approval('a0')],
      held: const [_held],
      overrides: quiet(update: _update, waiting: 2),
      (router, container) async {
        // 1 on this computer + 1 chat + 2 tasks + the update.
        expect(find.byTooltip(l10n.ideInboxBadge(5)), findsOneWidget);
        expect(find.descendant(of: bell, matching: find.text('5')), findsOneWidget);

        await tap(tester, bell);
        expect(inInbox(find.byKey(const ValueKey('ide-inbox-host-a0'))), findsOneWidget);
        expect(inInbox(find.byKey(const ValueKey('ide-inbox-held-c1-server'))), findsOneWidget);
        expect(inInbox(find.text('send_email')), findsOneWidget);
        expect(inInbox(find.text(l10n.ideInboxTasksWaiting(2))), findsOneWidget);
        expect(inInbox(find.byKey(const ValueKey('ide-inbox-update'))), findsOneWidget);
        expect(inInbox(find.byKey(const ValueKey('ide-inbox-empty'))), findsNothing);
      },
    );
  });

  testWidgets('an approval is answered in the inbox', (tester) async {
    final control = _Control();
    await app.withApp(
      tester,
      TargetPlatform.windows,
      control: control,
      approvals: [_approval('a0')],
      overrides: quiet(),
      (router, container) async {
        expect(find.byTooltip(l10n.ideInboxBadge(1)), findsOneWidget);
        await tap(tester, bell);
        expect(inInbox(find.text(l10n.ideInboxRunCommand('flutter pub get', '/tmp/ws-1'))), findsOneWidget);

        await tap(tester, inInbox(find.byKey(const ValueKey('host-approval-approve-a0'))));

        expect(control.responses, [('a0', true)]);
        expect(find.byTooltip(l10n.ideInboxTitle), findsOneWidget);
      },
    );
  });

  testWidgets('Open approvals shows the Agent panel on Approvals and closes the inbox', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      held: const [_held],
      overrides: quiet(),
      (router, container) async {
        await tap(tester, bell);
        await tap(tester, inInbox(find.byKey(const ValueKey('ide-inbox-open-approvals'))));

        final layout = container.read(layoutNotifierProvider);
        expect(layout.showPrimarySidebar, isTrue);
        expect(layout.primarySidebarPanel, PrimarySidebarPanel.agent);
        expect(layout.agentTab, IdeAgentTab.approvals);
        expect(inbox, findsNothing);
        expect(find.byKey(const ValueKey('ide-held-approval-c1-server')), findsOneWidget);
      },
    );
  });

  testWidgets('a chat that holds a call opens from the inbox', (tester) async {
    await app.withApp(
      tester,
      TargetPlatform.windows,
      held: const [_held],
      overrides: quiet(),
      (router, container) async {
        await tap(tester, bell);
        await tap(
          tester,
          find.descendant(
            of: find.byKey(const ValueKey('ide-inbox-held-c1-server')),
            matching: find.text(l10n.approvalCenterOpen),
          ),
        );

        expect(inbox, findsNothing);
        expect(container.read(layoutNotifierProvider).showSecondarySidebar, isTrue);
        expect(find.byType(AgentPanel), findsOneWidget);
      },
    );
  });

  testWidgets('waiting tasks open the Agent panel on Tasks', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: quiet(waiting: 1), (router, container) async {
      await tap(tester, bell);
      expect(inInbox(find.text(l10n.ideInboxTasksWaiting(1))), findsOneWidget);

      // Only where the tap lands matters: the tab itself reads the server.
      final reportError = FlutterError.onError;
      FlutterError.onError = (_) {};
      try {
        await tap(tester, inInbox(find.byKey(const ValueKey('ide-inbox-tasks'))));
      } finally {
        FlutterError.onError = reportError;
      }

      final layout = container.read(layoutNotifierProvider);
      expect(layout.primarySidebarPanel, PrimarySidebarPanel.agent);
      expect(layout.agentTab, IdeAgentTab.tasks);
      expect(inbox, findsNothing);
    });
  });

  testWidgets('an update is offered in the inbox and still asks before it downloads', (tester) async {
    await app.withApp(tester, TargetPlatform.windows, overrides: quiet(update: _update), (router, container) async {
      await tap(tester, bell);
      expect(inInbox(find.text(l10n.ideInboxUpdates)), findsOneWidget);

      await tap(tester, inInbox(find.byKey(const ValueKey('ide-inbox-update'))));
      expect(find.byType(AlertDialog), findsOneWidget);
      expect(find.text(l10n.ideUpdateTitle('9.9.9')), findsOneWidget);
      await tap(tester, find.text(l10n.ideNotNow));
      expect(find.byType(AlertDialog), findsNothing);
    });
  });

  testWidgets('a failed update check is not "nothing needs you", and can be retried', (tester) async {
    var checks = 0;
    await app.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [
        desktopUpdateProvider.overrideWith((ref) async {
          checks++;
          throw UpdateSignatureException('no key');
        }),
        waitingTaskCountProvider.overrideWith((ref) => 0),
        engineerSessionsProvider.overrideWithValue(const AsyncData([])),
      ],
      (router, container) async {
        await tap(tester, bell);
        expect(inInbox(find.byKey(const ValueKey('ide-inbox-empty'))), findsNothing);
        expect(inInbox(find.text(l10n.ideStatusUpdateCheckFailed)), findsOneWidget);
        final before = checks;

        await tap(tester, inInbox(find.byKey(const ValueKey('ide-inbox-update-retry'))));

        expect(checks, before + 1);
      },
    );
  });

  // The bell is in the title bar at every width, mirrored with it in Arabic.
  for (final locale in const [Locale('en'), Locale('ar')]) {
    for (final size in const [Size(1280, 800), Size(800, 600), Size(640, 800)]) {
      testWidgets('the bell and its inbox fit ${size.width.toInt()} wide — ${locale.languageCode}', (tester) async {
        final strings = lookupAppLocalizations(locale);
        await app.withApp(
          tester,
          TargetPlatform.windows,
          size: size,
          locale: locale,
          approvals: [for (var i = 0; i < 12; i++) _approval('a$i')],
          held: const [_held],
          overrides: quiet(update: _update, waiting: 3),
          (router, container) async {
            expect(tester.takeException(), isNull);
            final screen = Offset.zero & size;
            expect(screen.contains(tester.getCenter(bell)), isTrue);
            expect(bell.hitTestable(), findsOneWidget);
            // The bell sits at the end of the title bar: the right in English, the left in Arabic.
            final x = tester.getCenter(bell).dx;
            expect(locale.languageCode == 'ar' ? x < size.width / 2 : x > size.width / 2, isTrue);

            await tap(tester, bell);
            expect(tester.takeException(), isNull);
            expect(inbox, findsOneWidget);
            final popover = tester.getRect(inbox);
            expect(popover.left, greaterThanOrEqualTo(0));
            expect(popover.right, lessThanOrEqualTo(size.width));
            expect(inInbox(find.text(strings.ideInboxOpenApprovals)), findsOneWidget);
            // At most three of each kind; the Agent panel has the rest.
            for (var i = 0; i < 12; i++) {
              expect(inInbox(find.byKey(ValueKey('ide-inbox-host-a$i'))), i < 3 ? findsOneWidget : findsNothing);
            }
          },
        );
      });
    }
  }
}
