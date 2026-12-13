/// What needs the person in the Desktop IDE, counted once for the title bar's bell, the activity
/// bar's Agent badge and the Agent panel's Approvals tab, so the three cannot disagree.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';

/// The calls held in chats that wait for the person, as the approval center lists them. Its own
/// provider so the IDE (and its tests) can be given a list without the chats' database and the
/// server's approval ledger behind it.
final ideHeldApprovalsProvider = Provider.autoDispose<List<HeldApprovalGroup>>(
  (ref) => ref.watch(heldApprovalsProvider),
);

/// Approvals waiting for the person: the daemon's on this computer, plus one per chat that holds
/// calls.
final ideApprovalCountProvider = Provider.autoDispose<int>((ref) {
  final onThisComputer = ref.watch(approvalNotifierProvider.select((s) => s.pendingApprovals.length));
  return onThisComputer + ref.watch(ideHeldApprovalsProvider).length;
});

/// What the bell counts: approvals, tasks waiting on a plan review or an approval, and an update
/// that is ready. A failed update check is listed in the inbox but not counted: it asks nothing.
final ideInboxCountProvider = Provider.autoDispose<int>((ref) {
  final updateCheck = ref.watch(desktopUpdateProvider);
  final update = updateCheck.hasError ? null : updateCheck.value;
  final int approvals = ref.watch(ideApprovalCountProvider);
  final int waitingTasks = ref.watch(waitingTaskCountProvider);
  return approvals + waitingTasks + (update == null ? 0 : 1);
});
