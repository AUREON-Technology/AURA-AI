/// What an Engineer approval card may honestly offer: when the held call stops being approvable,
/// and whether Approve would be wasted because the computer that must run it cannot take it.
///
/// Why Approve is blocked while the computer is offline (checked against the server, 2026-12-06):
/// `/chat` with an approval id first CLAIMS the held turn (`PendingConfirmationStore._take`, which
/// deletes the record and bumps a single-use counter) and only then resumes it; the resumed turn
/// asks the host registry for the computer and, when it is not connected, fails with "this
/// computer's AURA daemon is not connected" (`HostAgentSandboxRunner.create_task`). Nothing checks
/// the computer before the claim, so approving into a dead link spends the approval and the person
/// has to ask again. The server does not handle it; the card does.
library;

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show kHeldTurnTtl;
import 'package:aura_client/features/chat/data/turn_meta.dart';

/// Why Approve is not offered. Null from [approveBlockFor] means it is.
enum ApproveBlock {
  /// No paired computer is online.
  computerOffline,

  /// The computer is online but takes no control from the phone, so it would refuse the call.
  remoteControlOff,

  /// A shell command while the computer takes no control from the phone. The only terminal switch
  /// the phone can see today is that one: the server reports no separate "terminal allowed" flag
  /// (IDE spec 4.4 is not built), so this is derived from `remote_control`, nothing more.
  terminalNotAllowed,
}

const _commandTool = 'run_command';

/// [computer] is null while unknown (still loading, or the check failed): never a reason to block.
/// [onComputer] is whether the held call runs on the person's own computer rather than in the
/// cloud or with no code at all.
ApproveBlock? approveBlockFor({
  required bool onComputer,
  required HostFoldersState? computer,
  required Iterable<PendingToolCall> calls,
}) {
  if (!onComputer) return null;
  return switch (computer) {
    HostFoldersState.notConnected => ApproveBlock.computerOffline,
    HostFoldersState.remoteControlOff =>
      calls.any((c) => c.tool == _commandTool) ? ApproveBlock.terminalNotAllowed : ApproveBlock.remoteControlOff,
    _ => null,
  };
}

/// When a held approval stops working. The server's own `expires_at` wins; without it the shortest
/// window the server uses today, [kHeldTurnTtl] after the call was raised. The 24 hours of spec P7
/// apply only when the server runs with `AURA_APPROVAL_HOLD_ENABLED` and a cloud workspace (off by
/// default), and in that case the server's `expires_at` says so.
DateTime? approvalExpiry({DateTime? serverExpiresAt, DateTime? raisedAt}) =>
    serverExpiresAt ?? raisedAt?.add(kHeldTurnTtl);
