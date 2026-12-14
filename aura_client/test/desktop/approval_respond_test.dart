/// Audit C3: a daemon that refuses an approval answer (403 `operator_secret_required`) used to be
/// swallowed -- the row vanished, the 2 s poll put it back, nothing said why, and the agent stayed
/// blocked. The answer now reports failure: the row stays, the daemon's reason is shown, and
/// [ApprovalResponded] is published only for an answer the daemon accepted.
library;

import 'dart:async';

import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_error_codes.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

/// What the daemon says to an operator-less caller, as the real client builds it.
HostdControlError _refusal() => HostdControlError(
      403,
      hostdCodeMessage('operator_secret_required', 'operator secret required'),
      code: 'operator_secret_required',
    );

class _Daemon extends HostdControlClient {
  Object? respondError;
  Completer<void>? gate;
  Object? listError;
  final responses = <(String, bool)>[];

  @override
  Future<void> respondToApproval(String id, bool approved) async {
    await gate?.future;
    if (respondError case final Object error) throw error;
    responses.add((id, approved));
  }

  @override
  Future<List<Map<String, dynamic>>> listApprovals() async {
    if (listError case final Object error) throw error;
    return const [];
  }
}

PendingApprovalSnapshot _snapshot(String id) => PendingApprovalSnapshot(
      id: id,
      kind: PendingApprovalKind.command,
      command: 'flutter pub get',
      cwd: '/tmp/ws-1',
      root: '/tmp/ws-1',
      requestedAt: DateTime(2026, 12, 5),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final l10n = AppLocalizationsEn();
  final refusal = l10n.hostdCodeOperatorSecretRequired;

  group('ApprovalNotifier.respond', () {
    late IdeEventBus bus;
    late _Daemon daemon;
    late ApprovalNotifier notifier;
    late List<IdeEvent> events;

    setUp(() async {
      bus = IdeEventBus();
      daemon = _Daemon();
      events = [];
      bus.stream.listen(events.add);
      notifier = ApprovalNotifier(bus, daemon);
      addTearDown(() {
        notifier.dispose();
        bus.close();
      });
      notifier.updateFromSnapshot([_snapshot('a0'), _snapshot('a1')], workspaceIdForRoot: (r) => r);
      await pumpEventQueue();
      events.clear();
    });

    test('a refused answer keeps the row, shows why and publishes nothing', () async {
      daemon.respondError = _refusal();

      final accepted = await notifier.respond('a0', true);
      await pumpEventQueue();

      expect(accepted, isFalse);
      expect(notifier.state.pendingApprovals.map((a) => a.id), ['a0', 'a1'], reason: 'restored in place');
      expect(notifier.state.errors['a0'], refusal);
      expect(events.whereType<ApprovalResponded>(), isEmpty);
    });

    test('the next poll does not duplicate a restored row, and an answer that works clears the reason', () async {
      daemon.respondError = _refusal();
      await notifier.respond('a0', true);
      notifier.updateFromSnapshot([_snapshot('a0'), _snapshot('a1')], workspaceIdForRoot: (r) => r);
      await pumpEventQueue();
      expect(notifier.state.pendingApprovals.where((a) => a.id == 'a0'), hasLength(1));

      daemon.respondError = null;
      expect(await notifier.respond('a0', true), isTrue);
      await pumpEventQueue();

      expect(notifier.state.pendingApprovals.map((a) => a.id), ['a1']);
      expect(notifier.state.errors, isEmpty);
      expect(events.whereType<ApprovalResponded>().map((e) => (e.approvalId, e.approved)), [('a0', true)]);
    });

    test('a poll while the answer is in flight does not bring the row back', () async {
      daemon.gate = Completer<void>();
      final pending = notifier.respond('a0', false);
      notifier.updateFromSnapshot([_snapshot('a0'), _snapshot('a1')], workspaceIdForRoot: (r) => r);
      await pumpEventQueue();
      expect(notifier.state.pendingApprovals.map((a) => a.id), ['a1']);

      daemon.gate!.complete();
      expect(await pending, isTrue);
      expect(daemon.responses, [('a0', false)]);
    });

    test('a reason for a row the daemon no longer lists is dropped', () async {
      daemon.respondError = _refusal();
      await notifier.respond('a0', true);

      notifier.updateFromSnapshot([_snapshot('a1')], workspaceIdForRoot: (r) => r);

      expect(notifier.state.pendingApprovals.map((a) => a.id), ['a1']);
      expect(notifier.state.errors, isEmpty);
    });
  });

  group('the poll', () {
    test('a daemon that refuses to list is reported, and the approvals already shown are kept', () async {
      final daemon = _Daemon()..listError = _refusal();
      final container = ProviderContainer(overrides: [
        hostdControlClientProvider.overrideWithValue(daemon),
      ]);
      addTearDown(container.dispose);
      final updates = <AsyncValue<List<PendingApprovalSnapshot>>>[];
      container.listen(pendingApprovalsProvider, (_, next) => updates.add(next), fireImmediately: true);

      await pumpEventQueue(times: 50);

      expect(container.read(approvalsFetchErrorProvider), refusal);
      expect(updates.where((u) => u.hasValue), isEmpty, reason: 'no empty list that would wipe the rows');
    });
  });

  // The status bar's approvals item opens them in the Agent panel's Approvals tab (2026-12-13; it
  // was a dialog).
  group('the approvals tab', () {
    final app = IdeAppHarness()..register();
    const narrow = Size(800, 600);

    setUp(() => FlutterSecureStorage.setMockInitialValues({}));

    Finder item(String name) => find.byKey(ValueKey('status-bar-$name'));

    testWidgets('a refused Approve leaves the row and says why; a later one that works clears it', (tester) async {
      final daemon = _Daemon()..respondError = _refusal();
      final responded = <ApprovalResponded>[];
      await app.withApp(
        tester,
        TargetPlatform.windows,
        size: narrow,
        control: daemon,
        approvals: [_snapshot('a0')],
        (router, container) async {
          app.bus.stream.where((e) => e is ApprovalResponded).cast<ApprovalResponded>().listen(responded.add);
          await tester.tap(item('approvals'));
          await tester.pumpAndSettle();

          await tester.tap(find.byKey(const ValueKey('host-approval-approve-a0')));
          await tester.pumpAndSettle();

          expect(find.byKey(const ValueKey('host-approval-a0')), findsOneWidget);
          expect(find.text('flutter pub get'), findsOneWidget);
          expect(find.byKey(const ValueKey('approval-error-a0')), findsOneWidget);
          expect(find.text(refusal), findsOneWidget);
          expect(responded, isEmpty);

          daemon.respondError = null;
          await tester.tap(find.byKey(const ValueKey('host-approval-approve-a0')));
          await tester.pumpAndSettle();

          expect(daemon.responses, [('a0', true)]);
          expect(find.byKey(const ValueKey('host-approval-a0')), findsNothing);
          expect(responded.map((e) => e.approvalId), ['a0']);
        },
      );
    });

    testWidgets('a daemon that cannot list shows its reason in the tab', (tester) async {
      await app.withApp(
        tester,
        TargetPlatform.windows,
        size: narrow,
        approvals: [_snapshot('a0')],
        (router, container) async {
          container.read(approvalsFetchErrorProvider.notifier).set(refusal);
          await tester.pumpAndSettle();
          await tester.tap(item('approvals'));
          await tester.pumpAndSettle();

          expect(find.byKey(const ValueKey('approvals-fetch-error')), findsOneWidget);
          expect(find.text(refusal), findsOneWidget);
          expect(find.text('flutter pub get'), findsOneWidget);
        },
      );
    });
  });
}
