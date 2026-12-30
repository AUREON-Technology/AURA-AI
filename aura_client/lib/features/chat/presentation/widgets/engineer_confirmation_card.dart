import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/commit_consent.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/features/chat/data/approval_gate.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/permissions/data/permissions_repository.dart';
import 'package:aura_client/features/permissions/presentation/permission_labels.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'code_preview.dart';
import 'folder_commit_card.dart';
import 'github_branch_summary.dart';
import 'sandbox_diff_view.dart';
import 'sandbox_file_view.dart';
import 'sandbox_terminal_view.dart';

/// Renders what a confirm-gated tool call actually proposes (branch/files/PR title/body for
/// GitHub tools, real file/command/diff views for sandbox tools), not just its name, so
/// approving a draft PR or a shell command no longer means approving it blind.
///
/// Scoped to one turn (per-message): when [turnId] is set, only pending calls whose
/// [PendingToolCall.turnId] matches are shown here -- the single global card this replaced had
/// no way to say which assistant bubble it belonged to. Pass `turnId: null` to show every chat
/// pending call regardless of turn, or [calls] to show a list the caller owns (live voice keeps
/// its own, separate from chat's).
///
/// Confirming sends the selected calls' server-issued approval ids, bound to this card's turn
/// (F-04). A call without an approval id cannot be confirmed, and Confirm is disabled while
/// that conversation has a reply streaming -- a send then would be dropped, losing the approval.
/// Where an approved call will run, shown so a person approving a command knows whose machine it
/// touches. Pass it only when it is certain: a turn that carries a folder on the person's computer
/// runs there or is refused when that computer is not connected -- never moved to the server
/// (audit 2026-12-08, ENG-B05). A turn without a folder can still reach a connected computer, so
/// [RunsOnServer] is for a caller that knows, such as a server-run cloud session.
sealed class ApprovalRunsOn {
  const ApprovalRunsOn();
}

/// On the person's own computer, in [folder] (its path as the desktop app sent it).
final class RunsOnComputer extends ApprovalRunsOn {
  const RunsOnComputer(this.folder);
  final String folder;
}

/// On AURA's server (a server workspace, or GitHub through the server), not the person's computer.
final class RunsOnServer extends ApprovalRunsOn {
  const RunsOnServer();
}

class EngineerConfirmationCard extends ConsumerStatefulWidget {
  const EngineerConfirmationCard({
    super.key,
    this.turnId,
    this.calls,
    this.onConfirm,
    this.onConfirmCalls,
    this.onCancel,
    this.conversationId,
    this.approveDeny = false,
    this.expiresAt,
    this.approveBlock,
    this.runsOn,
    this.planGoal,
  });

  /// The request a plan held for review answers ("fix the login test"), for the plan card's title
  /// ("Plan for: ..."). Null titles it "Plan to approve".
  final String? planGoal;

  /// Where the approved calls run; null shows nothing (Copilot's card, live voice).
  final ApprovalRunsOn? runsOn;

  /// When the held call stops being approvable (the Engineer tab shows it; Copilot's card passes
  /// none and looks as before). At or past it the card says so and offers no Approve.
  final DateTime? expiresAt;

  /// Why Approve is not offered right now (see [approveBlockFor]); the card says why in words.
  final ApproveBlock? approveBlock;

  /// The Engineer tab's wording, "Deny" and "Approve", instead of "Cancel" and "Confirm".
  final bool approveDeny;

  final String? turnId;

  /// The conversation the held turn belongs to: where Confirm resends and feedback goes. Null
  /// means the app's active conversation.
  final String? conversationId;

  /// When set, the calls to show, instead of reading [pendingConfirmationProvider].
  final List<PendingToolCall>? calls;

  /// When set, used instead of [chatViewModelProvider.confirmTools] and receives every pending
  /// call shown by this card (selection is not exposed to this callback -- callers using it,
  /// e.g. live voice, don't yet support per-call selection there).
  final VoidCallback? onConfirm;

  /// Like [onConfirm], but receives exactly the calls the person left ticked, for a caller that can
  /// approve some of a turn's calls and not the others (a cloud session).
  final ValueChanged<List<PendingToolCall>>? onConfirmCalls;

  /// When set, used instead of [chatViewModelProvider.rejectTools].
  final VoidCallback? onCancel;

  @override
  ConsumerState<EngineerConfirmationCard> createState() => _EngineerConfirmationCardState();
}

class _EngineerConfirmationCardState extends ConsumerState<EngineerConfirmationCard> {
  /// The longest command that still reads as part of the approval sentence.
  static const _headlineCommandMax = 60;

  final Set<String> _deselected = {};

  /// ADR-085: the calls of a several-call card whose "Remember for this chat" switch is on.
  final Set<String> _rememberChat = {};
  final _feedback = TextEditingController();
  bool _giving = false;
  bool _sending = false;

  /// Rebuilds the card the moment its approval expires (audit 2026-12-08, ENG-C04). "Expired" is
  /// computed in [build], so without this a card left open past its deadline kept an enabled
  /// Approve, and tapping it only spent a request on an approval the server already refuses.
  Timer? _expiryTimer;

  @override
  void initState() {
    super.initState();
    _scheduleExpiry();
  }

  @override
  void didUpdateWidget(covariant EngineerConfirmationCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.expiresAt != widget.expiresAt) _scheduleExpiry();
  }

  void _scheduleExpiry() {
    _expiryTimer?.cancel();
    _expiryTimer = null;
    final at = widget.expiresAt;
    if (at == null) return;
    final wait = at.difference(DateTime.now());
    if (wait.isNegative) return; // already expired: the next build says so
    _expiryTimer = Timer(wait + const Duration(milliseconds: 50), () {
      if (mounted) setState(() {});
    });
  }

  /// Refuses [calls] and, when the refusal did not reach the server, says so (ENG-C05). The card
  /// is gone by then (resolved locally first), so the messenger and palette are read up front.
  Future<void> _reject(List<PendingToolCall> calls) async {
    final messenger = ScaffoldMessenger.maybeOf(context);
    final palette = AuraPalette.of(context);
    final message = context.l10n.engineerRejectNotDelivered;
    final delivered = await ref.read(chatViewModelProvider.notifier).rejectTools(calls);
    if (!delivered && messenger != null) {
      AuraSnackbar.showOn(messenger, palette: palette, message: message, kind: AuraSnackbarKind.error);
    }
  }

  /// Approves [calls], asking the server to remember [remember] with them (ADR-085).
  void _approve(
    List<PendingToolCall> calls, {
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
  }) {
    unawaited(ref
        .read(chatViewModelProvider.notifier)
        .confirmTools(calls, conversationId: widget.conversationId, remember: remember, edits: edits));
  }

  /// "Allow for this chat" / "Always allow" on a single call: approve it and save its rule.
  void _approveRemembering(PendingToolCall call, String scope) {
    final id = call.approvalId;
    final suggestion = call.ruleSuggestion;
    if (id == null || suggestion == null) return;
    _approve([call], remember: [ApprovalRemember(approvalId: id, scope: scope, pattern: suggestion.pattern)]);
  }

  @override
  void dispose() {
    _expiryTimer?.cancel();
    _feedback.dispose();
    super.dispose();
  }

  /// Sends the note and says, in words, what became of the plan. A revised plan comes back with
  /// new approval ids and replaces this card's calls (the old ids no longer work).
  Future<void> _sendFeedback(List<PendingToolCall> pending) async {
    final text = _feedback.text.trim();
    if (text.isEmpty || _sending) return;
    final l10n = context.l10n;
    setState(() => _sending = true);
    final outcome = await ref
        .read(chatViewModelProvider.notifier)
        .revisePlan(pending, text, conversationId: widget.conversationId);
    if (!mounted) return;
    final settled = outcome.status == PlanFeedbackStatus.revised || outcome.status == PlanFeedbackStatus.unchanged;
    setState(() {
      _sending = false;
      if (outcome.status == PlanFeedbackStatus.revised) _deselected.clear();
      if (settled) {
        _giving = false;
        _feedback.clear();
      }
    });
    final message = switch (outcome.status) {
      PlanFeedbackStatus.revised => l10n.chatPlanFeedbackRevised,
      PlanFeedbackStatus.unchanged =>
        outcome.approved ? l10n.chatPlanFeedbackApproved : l10n.chatPlanFeedbackUnchanged,
      PlanFeedbackStatus.expired => l10n.chatPlanFeedbackExpired,
      PlanFeedbackStatus.notRevisable => l10n.chatPlanFeedbackNotRevisable,
      PlanFeedbackStatus.failed => l10n.chatPlanFeedbackFailed,
    };
    AuraSnackbar.show(
      context,
      message: message,
      kind: outcome.status == PlanFeedbackStatus.revised || outcome.status == PlanFeedbackStatus.unchanged
          ? AuraSnackbarKind.success
          : AuraSnackbarKind.error,
    );
  }

  static String? _key(PendingToolCall call) => call.approvalId ?? call.callId;

  /// "5:30 PM" when it is today, else "Dec 7, 5:30 PM", in the app's language.
  static String _expiryWords(BuildContext context, DateTime at) {
    final locale = Localizations.localeOf(context).toString();
    final local = at.toLocal();
    final now = DateTime.now();
    final today = local.year == now.year && local.month == now.month && local.day == now.day;
    return today
        ? DateFormat.jm(locale).format(local)
        : '${DateFormat.MMMd(locale).format(local)}, ${DateFormat.jm(locale).format(local)}';
  }

  @override
  Widget build(BuildContext context) {
    final List<PendingToolCall> all = widget.calls ?? ref.watch(pendingConfirmationProvider);
    final List<PendingToolCall> pending = widget.turnId == null
        ? all
        : all.where((c) => c.turnId == widget.turnId).toList();
    if (pending.isEmpty) return const SizedBox.shrink();

    final onConfirmCalls = widget.onConfirmCalls;
    final ownsConfirm = widget.onConfirm != null || onConfirmCalls != null;
    final streaming = !ownsConfirm &&
        ref.watch(streamingMessageIdProvider(
                widget.conversationId ?? ref.watch(activeConversationIdProvider))) !=
            null;
    // Only a call the server issued an approval id for can be approved from here; a caller with
    // its own confirm path (live voice) approves server-side state and needs none.
    final confirmable = ownsConfirm ? pending : pending.where((c) => c.canConfirm).toList();
    final selectable = confirmable.where((c) => _key(c) != null).length;
    final toConfirm = confirmable
        .where((c) => _key(c) == null || !_deselected.contains(_key(c)))
        .toList();
    final expiresAt = widget.expiresAt;
    final expired = expiresAt != null && !expiresAt.isAfter(DateTime.now());
    final block = widget.approveBlock;
    // `_sending`: a plan revision is in flight, and an approve now would race it (audit C4).
    final canPress = toConfirm.isNotEmpty && !streaming && !expired && block == null && !_sending;
    final hideApprove = block == ApproveBlock.terminalNotAllowed;
    // ADR-085: a plan held for review is approved as a whole; a single locked call (always asks) is
    // offered only Allow once / Deny; a single call the server suggested a rule for is offered the
    // remembered answers too. A caller with its own confirm path (live voice) keeps the old card.
    final planReview = !ownsConfirm && pending.every((c) => c.review);
    final single = pending.length == 1 ? pending.single : null;
    final singleLocked = !ownsConfirm && !planReview && single != null && single.locked;
    final suggestion =
        !ownsConfirm && !planReview && single != null && !single.locked && single.canConfirm ? single.ruleSuggestion : null;
    final newAnswers = singleLocked || suggestion != null;
    final canAlways =
        suggestion != null && (ref.watch(permissionsInfoProvider).asData?.value.canAlwaysAllow ?? false);
    final reason = expired
        ? context.l10n.engineerApprovalExpired
        : switch (block) {
            ApproveBlock.computerOffline => context.l10n.engineerApproveBlockedOffline,
            ApproveBlock.remoteControlOff => context.l10n.engineerApproveBlockedRemoteOff,
            ApproveBlock.terminalNotAllowed => context.l10n.engineerApproveBlockedTerminal,
            null => null,
          };

    final palette = AuraPalette.of(context);
    final codeLook = widget.approveDeny;
    // ADR-092: a commit of the person's own changes has a card of its own, with what they may change on it.
    final commit = !ownsConfirm && !planReview && single != null && single.tool == kFolderCommitTool && single.canConfirm
        ? FolderCommit.tryParse(single.arguments)
        : null;
    if (commit != null) {
      final small = Theme.of(context).textTheme.bodySmall;
      return _frame(
        palette,
        FolderCommitForm(
          commit: commit,
          toDefaultBranch: single!.riskFlags.any((f) => f.code == 'default_branch'),
          warnings: [
            for (final flag in single.riskFlags)
              if (!const {'default_branch', 'earlier_commits', 'remote_write'}.contains(flag.code)) _RiskChip(flag: flag),
          ],
          notes: [
            if (expiresAt != null && !expired)
              Text(
                context.l10n.engineerApprovalExpires(_expiryWords(context, expiresAt)),
                key: const Key('approval-expiry'),
                style: small?.copyWith(color: palette.textSecondary),
              ),
            if (reason != null)
              Text(reason, key: const Key('approval-blocked'), style: small?.copyWith(color: palette.warning)),
          ],
          showButtons: !hideApprove,
          onCommit: canPress
              ? ({String? message, required bool push}) => _approve(
                    [single],
                    edits: [
                      if (message != null || push != commit.push)
                        ApprovalEdit(approvalId: single.approvalId!, message: message, push: push == commit.push ? null : push),
                    ],
                  )
              : null,
          onNotNow: _sending ? null : () => _reject(pending),
        ),
      );
    }
    // Only a short one-line command goes in the sentence; a long or multi-line one keeps its own
    // wrapping block below, so it is always shown whole.
    final rawCommand = pending.length == 1 && pending.single.tool == 'run_command'
        ? (pending.single.arguments['command'] as Object?)?.toString().trim()
        : null;
    final command = codeLook &&
            rawCommand != null &&
            rawCommand.isNotEmpty &&
            rawCommand.length <= _headlineCommandMax &&
            !rawCommand.contains('\n')
        ? rawCommand
        : null;
    // The sentence says all the plain run-command row would, so that row is left out; a call the
    // server described (headline and risk chips) keeps its row.
    final rowInHeadline = command != null && (pending.single.headline ?? '').isEmpty;
    final body = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            if (codeLook) ...[
              // The Code screens' look: a warning-coloured overline, then the request in one
              // sentence with the command in an inline code chip.
              Text(
                context.l10n.codeNeedsApproval.toUpperCase(),
                key: const Key('approval-overline'),
                style: AuraSectionHeader.overlineStyle(context)?.copyWith(color: palette.warning),
              ),
              if (command != null) ...[
                const SizedBox(height: AuraSpacing.sm),
                _CommandHeadline(
                  command: command,
                  onComputer: widget.runsOn is RunsOnComputer,
                ),
              ],
            ] else if (!planReview)
              Text(
                pending.length > 1 ? context.l10n.chatConfirmActions : context.l10n.chatConfirmAction,
                style: Theme.of(context).textTheme.titleSmall,
              ),
            if (planReview) ...[
              if (codeLook) const SizedBox(height: AuraSpacing.sm),
              Text(
                widget.planGoal == null || widget.planGoal!.trim().isEmpty
                    ? context.l10n.permPlanTitle
                    : context.l10n.permPlanFor(widget.planGoal!.trim()),
                key: const Key('approval-plan-title'),
                style: Theme.of(context).textTheme.titleMedium,
              ),
            ],
            if (suggestion != null) ...[
              const SizedBox(height: AuraSpacing.xs),
              Text(
                context.l10n.permNotCovered,
                key: const Key('approval-not-covered'),
                style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
              ),
            ],
            const SizedBox(height: AuraSpacing.sm),
            if (planReview)
              for (final call in pending) _PlanStepRow(call: call)
            else if (!rowInHeadline)
            for (var i = 0; i < pending.length; i++) ...[
              if (i > 0) const SizedBox(height: AuraSpacing.md),
              _PendingCallRow(
                call: pending[i],
                selected: toConfirm.contains(pending[i]),
                selectable: selectable > 1 && confirmable.contains(pending[i]) &&
                    _key(pending[i]) != null,
                onToggle: (value) => setState(() {
                  final id = _key(pending[i]);
                  if (id == null) return;
                  if (value) {
                    _deselected.remove(id);
                  } else {
                    _deselected.add(id);
                  }
                }),
                // ADR-085: on a several-call card, each call the server suggested a rule for can be
                // remembered for this chat; a locked call says it always asks.
                lock: pending.length > 1 && !ownsConfirm ? pending[i].permissionLock : null,
                remember: pending.length > 1 &&
                        !ownsConfirm &&
                        !pending[i].locked &&
                        pending[i].ruleSuggestion != null &&
                        pending[i].approvalId != null
                    ? _rememberChat.contains(pending[i].approvalId)
                    : null,
                onRemember: (value) => setState(() {
                  final id = pending[i].approvalId;
                  if (id == null) return;
                  if (value) {
                    _rememberChat.add(id);
                  } else {
                    _rememberChat.remove(id);
                  }
                }),
              ),
            ],
            if (singleLocked) ...[
              const SizedBox(height: AuraSpacing.sm),
              _LockNote(lock: single.permissionLock),
            ],
            if (widget.runsOn case final runsOn?) ...[
              const SizedBox(height: AuraSpacing.sm),
              Row(
                key: const Key('approval-runs-on'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(
                    runsOn is RunsOnComputer ? Icons.computer_outlined : Icons.cloud_outlined,
                    size: 18,
                    color: AuraPalette.of(context).textSecondary,
                  ),
                  const SizedBox(width: AuraSpacing.xs),
                  Expanded(
                    child: Text(
                      switch (runsOn) {
                        RunsOnComputer(:final folder) => context.l10n.engineerApprovalRunsOnComputer(folder),
                        RunsOnServer() => context.l10n.engineerApprovalRunsOnServer,
                      },
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ),
                ],
              ),
            ],
            if (expiresAt != null && !expired) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(
                context.l10n.engineerApprovalExpires(_expiryWords(context, expiresAt)),
                key: const Key('approval-expiry'),
                style: Theme.of(context)
                    .textTheme
                    .labelMedium
                    ?.copyWith(color: AuraPalette.of(context).textSecondary),
              ),
            ],
            if (reason != null) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(
                reason,
                key: const Key('approval-blocked'),
                style: Theme.of(context)
                    .textTheme
                    .bodySmall
                    ?.copyWith(color: AuraPalette.of(context).warning),
              ),
            ],
            const SizedBox(height: AuraSpacing.md),
            if (planReview)
              _AnswerColumn(children: [
                if (!hideApprove)
                  AuraButton(
                    key: const Key('approval-plan-approve'),
                    label: context.l10n.permPlanApprove,
                    expand: true,
                    onPressed: canPress ? () => _approve(toConfirm) : null,
                  ),
                if (!_giving)
                  AuraButton(
                    key: const Key('approval-plan-change'),
                    label: context.l10n.permPlanChange,
                    expand: true,
                    variant: AuraButtonVariant.secondary,
                    onPressed: _sending || streaming || confirmable.isEmpty ? null : () => setState(() => _giving = true),
                  ),
                AuraButton(
                  key: const Key('approval-deny'),
                  label: context.l10n.permDeny,
                  expand: true,
                  variant: AuraButtonVariant.ghost,
                  onPressed: _sending ? null : (widget.onCancel ?? () => _reject(pending)),
                ),
              ])
            else if (suggestion != null)
              _AnswerColumn(children: [
                if (!hideApprove) ...[
                  _AllowForChatButton(
                    pattern: suggestion.pattern ?? suggestion.label,
                    onPressed: canPress ? () => _approveRemembering(single!, 'chat') : null,
                  ),
                  AuraButton(
                    key: const Key('approval-allow-once'),
                    label: context.l10n.permAllowOnce,
                    expand: true,
                    variant: AuraButtonVariant.secondary,
                    onPressed: canPress ? () => _approve(toConfirm) : null,
                  ),
                  if (canAlways)
                    AuraButton(
                      key: const Key('approval-always'),
                      label: context.l10n.permAlwaysAllow,
                      expand: true,
                      variant: AuraButtonVariant.secondary,
                      onPressed: canPress ? () => _approveRemembering(single!, 'always') : null,
                    ),
                ],
                Row(
                  children: [
                    Expanded(
                      child: AuraButton(
                        key: const Key('approval-deny'),
                        label: context.l10n.permDeny,
                        expand: true,
                        variant: AuraButtonVariant.secondary,
                        onPressed: _sending ? null : (widget.onCancel ?? () => _reject(pending)),
                      ),
                    ),
                    if (!_giving && !streaming) ...[
                      const SizedBox(width: AuraSpacing.md),
                      Expanded(
                        child: AuraButton(
                          key: const Key('approval-deny-explain'),
                          label: context.l10n.permDenyExplain,
                          expand: true,
                          variant: AuraButtonVariant.ghost,
                          onPressed: _sending ? null : () => setState(() => _giving = true),
                        ),
                      ),
                    ],
                  ],
                ),
              ])
            else
            Row(
              children: [
                Expanded(
                  child: AuraButton(
                    key: newAnswers ? const Key('approval-deny') : null,
                    label: newAnswers
                        ? context.l10n.permDeny
                        : (widget.approveDeny ? context.l10n.engineerDeny : context.l10n.cancel),
                    // Each takes half the card: a long label ends in an ellipsis, not an overflow.
                    expand: true,
                    variant: AuraButtonVariant.secondary,
                    onPressed: _sending ? null : (widget.onCancel ?? () => _reject(pending)),
                  ),
                ),
                if (!hideApprove) const SizedBox(width: AuraSpacing.md),
                if (!hideApprove)
                Expanded(
                  child: AuraButton(
                    expand: true,
                    key: newAnswers ? const Key('approval-allow-once') : null,
                    label: newAnswers
                        ? context.l10n.permAllowOnce
                        : toConfirm.length < pending.length
                            ? context.l10n.chatConfirmSelected
                            : (widget.approveDeny ? context.l10n.engineerApprove : context.l10n.commonConfirm),
                    onPressed: !canPress
                        ? null
                        : onConfirmCalls != null
                        ? () => onConfirmCalls(toConfirm)
                        : (widget.onConfirm ??
                            () => _approve(toConfirm, remember: [
                                  for (final c in toConfirm)
                                    if (c.approvalId != null &&
                                        !c.locked &&
                                        c.ruleSuggestion != null &&
                                        _rememberChat.contains(c.approvalId))
                                      ApprovalRemember(
                                        approvalId: c.approvalId!,
                                        scope: 'chat',
                                        pattern: c.ruleSuggestion!.pattern,
                                      ),
                                ])),
                  ),
                ),
              ],
            ),
            // Free-text feedback goes to the server's plan reviser, which only a chat turn's held
            // plan has; a caller with its own confirm path (live voice) has none.
            // A locked call has nothing to explain to a planner: it is allowed once or denied.
            if (!ownsConfirm && confirmable.isNotEmpty && !streaming && !singleLocked) ...[
              const SizedBox(height: AuraSpacing.sm),
              // The plan card and the remembered answers have their own "Change plan" / "Deny and
              // explain" button; the field below opens from it.
              if (!_giving && (planReview || suggestion != null))
                const SizedBox.shrink()
              else if (!_giving)
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: AuraButton(
                    label: context.l10n.chatPlanFeedbackAction,
                    icon: Icons.edit_note,
                    // Expanding lets a long label shrink to an ellipsis: at 320 px the natural
                    // width overflowed by a few pixels.
                    expand: true,
                    variant: AuraButtonVariant.ghost,
                    onPressed: () => setState(() => _giving = true),
                  ),
                )
              else ...[
                AuraTextField(
                  controller: _feedback,
                  hintText: context.l10n.chatPlanFeedbackHint,
                  maxLines: 3,
                  // The server's limit (PlanFeedbackRequest.feedback).
                  maxLength: 2000,
                  enabled: !_sending,
                  autofocus: true,
                ),
                const SizedBox(height: AuraSpacing.sm),
                Row(
                  children: [
                    Expanded(
                      child: AuraButton(
                        label: context.l10n.cancel,
                        variant: AuraButtonVariant.ghost,
                        onPressed: _sending ? null : () => setState(() => _giving = false),
                      ),
                    ),
                    const SizedBox(width: AuraSpacing.md),
                    Expanded(
                      child: AuraButton(
                        label: context.l10n.chatPlanFeedbackSend,
                        loading: _sending,
                        onPressed: _sending ? null : () => _sendFeedback(confirmable),
                      ),
                    ),
                  ],
                ),
              ],
            ],
          ],
        );

    return _frame(palette, body);
  }

  Widget _frame(AuraPalette palette, Widget body) => Padding(
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
      child: widget.approveDeny
          ? Container(
              key: const Key('approval-card'),
              padding: const EdgeInsets.all(AuraSpacing.lg),
              decoration: BoxDecoration(
                color: palette.surface,
                borderRadius: BorderRadius.circular(AuraRadius.lg),
                border: Border.all(color: palette.warning.withValues(alpha: 0.55)),
              ),
              child: body,
            )
          : AuraCard(child: body),
    );
}

/// "Aura wants to run `npm install zod` on your desktop.", with the command in an inline code chip
/// that reads left to right whatever the app language.
class _CommandHeadline extends StatelessWidget {
  const _CommandHeadline({required this.command, required this.onComputer});

  final String command;
  final bool onComputer;

  /// Stands in for the command while the sentence is split around it; never shown.
  static const _slot = '\u0000';

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final sentence = onComputer ? l10n.codeApprovalRunCommandDesktop(_slot) : l10n.codeApprovalRunCommand(_slot);
    final parts = sentence.split(_slot);
    final chip = Container(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
      decoration: BoxDecoration(
        color: palette.background,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: LtrContent(
        child: Text(
          command,
          key: const Key('approval-command'),
          style: AuraTypography.code(palette, fontSize: 14),
        ),
      ),
    );
    return Text.rich(
      key: const Key('approval-headline'),
      TextSpan(
        style: Theme.of(context).textTheme.bodyLarge,
        children: [
          TextSpan(text: parts.first),
          WidgetSpan(alignment: PlaceholderAlignment.middle, child: chip),
          if (parts.length > 1) TextSpan(text: parts.sublist(1).join()),
        ],
      ),
    );
  }
}

class _PendingCallRow extends StatelessWidget {
  const _PendingCallRow({
    required this.call,
    required this.selected,
    required this.selectable,
    required this.onToggle,
    this.lock,
    this.remember,
    this.onRemember,
  });

  final PendingToolCall call;
  final bool selected;
  final bool selectable;
  final ValueChanged<bool> onToggle;

  /// ADR-085: why this call always asks, shown under it; null for none.
  final String? lock;

  /// ADR-085: the state of this row's "Remember for this chat" switch; null shows no switch.
  final bool? remember;
  final ValueChanged<bool>? onRemember;

  @override
  Widget build(BuildContext context) {
    Widget summary = call.headline == null || call.headline!.isEmpty
        ? _PendingCallSummary(call: call)
        : HeadlinedCall(call: call);
    final suggestion = call.ruleSuggestion;
    if (lock != null || (remember != null && suggestion != null)) {
      summary = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          summary,
          if (lock != null) ...[
            const SizedBox(height: AuraSpacing.xs),
            _LockNote(lock: lock, compact: true),
          ] else if (remember != null && suggestion != null)
            _RememberSwitch(
              value: remember!,
              rule: suggestion.label,
              // Only a selected call is approved, so only its rule can be saved.
              onChanged: selected ? onRemember : null,
            ),
        ],
      );
    }
    if (!selectable) return summary;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Checkbox(value: selected, onChanged: (v) => onToggle(v ?? true)),
        Expanded(child: summary),
      ],
    );
  }
}

/// "Remember for this chat", with the rule it saves in code type, left to right in either language.
class _RememberSwitch extends StatelessWidget {
  const _RememberSwitch({required this.value, required this.rule, required this.onChanged});

  final bool value;
  final String rule;
  final ValueChanged<bool>? onChanged;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return MergeSemantics(
      child: Row(
        key: Key('approval-remember-$rule'),
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(l10n.permRememberForChat, style: Theme.of(context).textTheme.bodySmall),
                Semantics(
                  label: l10n.permRuleWillSave(rule),
                  excludeSemantics: true,
                  child: LtrContent(
                    child: Text(rule, style: AuraTypography.code(palette, fontSize: 12, color: palette.textSecondary)),
                  ),
                ),
              ],
            ),
          ),
          Switch(value: value, onChanged: onChanged),
        ],
      ),
    );
  }
}

/// ADR-085: a call on the always-asks list. Says why and that no rule can skip it.
class _LockNote extends StatelessWidget {
  const _LockNote({required this.lock, this.compact = false});

  final String? lock;
  final bool compact;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final note = Text(
      compact ? '${permissionLockLabel(l10n, lock)}. ${l10n.permLockNote}' : l10n.permLockNote,
      style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
    );
    return Container(
      key: const Key('approval-lock-note'),
      padding: EdgeInsets.all(compact ? AuraSpacing.xs : AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.danger.withValues(alpha: 0.08),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.lock_outline, size: 16, color: palette.danger),
          const SizedBox(width: AuraSpacing.xs),
          Expanded(
            child: compact
                ? note
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        permissionLockLabel(l10n, lock),
                        style: Theme.of(context).textTheme.labelLarge,
                      ),
                      note,
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}

/// The answers stacked full width, one above the other, as the phone design has them.
class _AnswerColumn extends StatelessWidget {
  const _AnswerColumn({required this.children});

  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (final (i, child) in children.indexed) ...[
            if (i > 0) const SizedBox(height: AuraSpacing.sm),
            child,
          ],
        ],
      );
}

/// "Allow for this chat" with the pattern it saves under it, the card's primary answer.
class _AllowForChatButton extends StatelessWidget {
  const _AllowForChatButton({required this.pattern, required this.onPressed});

  final String pattern;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final enabled = onPressed != null;
    final fg = enabled ? palette.onBrand : palette.textDisabled;
    return Semantics(
      button: true,
      enabled: enabled,
      label: '${l10n.permAllowChat}, ${l10n.permRuleWillSave(pattern)}',
      excludeSemantics: true,
      child: Material(
        color: enabled ? palette.brandFill : palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        child: InkWell(
          key: const Key('approval-allow-chat'),
          borderRadius: BorderRadius.circular(AuraRadius.md),
          onTap: onPressed,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 48),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(
                    l10n.permAllowChat,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.labelLarge?.copyWith(color: fg),
                  ),
                  const SizedBox(height: 2),
                  LtrContent(
                    child: Text(
                      pattern,
                      key: const Key('approval-allow-chat-pattern'),
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      textAlign: TextAlign.center,
                      style: AuraTypography.code(palette, fontSize: 12, color: fg),
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// One step of a plan held for review: what it does, and whether it runs once the plan is approved
/// or still asks (a step on the always-asks list).
class _PlanStepRow extends StatelessWidget {
  const _PlanStepRow({required this.call});

  final PendingToolCall call;

  static String _describe(PendingToolCall call) {
    final headline = call.headline?.trim();
    if (headline != null && headline.isNotEmpty) return headline;
    final command = call.arguments['command'] ?? call.arguments['path'] ?? call.arguments['repo'];
    return command == null ? call.tool : '${call.tool}: $command';
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final asks = call.locked;
    final text = _describe(call);
    return Padding(
      key: Key('approval-plan-step-${call.approvalId ?? call.callId ?? call.tool}'),
      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            asks ? Icons.help_outline : Icons.check_circle_outline,
            size: 18,
            color: asks ? palette.warning : palette.success,
          ),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            // A command or path reads left to right inside an Arabic card.
            child: Text(
              text,
              textDirection: directionOfText(text) ?? Directionality.of(context),
              style: Theme.of(context).textTheme.bodyMedium,
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Text(
            asks ? l10n.permPlanAsks : l10n.permPlanRuns,
            style: Theme.of(context).textTheme.labelMedium?.copyWith(
                  color: asks ? palette.warning : palette.textSecondary,
                ),
          ),
        ],
      ),
    );
  }
}

/// What the person decides on, phone-sized: the backend's one-line description and its advisory risk
/// chips lead, and the raw command / arguments / diff sit one tap away under "Details" (open at once
/// when something is flagged high, so a risky call is never approved without its detail in view).
///
/// Shared with the held-call card on a task's page (WP-06, G-14), so a call is described the same way
/// wherever the person is asked to approve it. Needs `call.headline`; callers without one show the raw call.
class HeadlinedCall extends StatelessWidget {
  const HeadlinedCall({super.key, required this.call});

  final PendingToolCall call;

  static const _order = {'high': 0, 'medium': 1, 'low': 2};

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final flags = [...call.riskFlags]..sort((a, b) => (_order[a.level] ?? 3).compareTo(_order[b.level] ?? 3));
    final hasHigh = flags.any((f) => f.level == 'high');
    return Container(
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            call.headline!,
            key: const Key('confirmation_headline'),
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
          ),
          if (flags.isNotEmpty) ...[
            const SizedBox(height: AuraSpacing.xs),
            Wrap(
              spacing: AuraSpacing.xs,
              runSpacing: AuraSpacing.xs,
              children: [for (final flag in flags) _RiskChip(flag: flag)],
            ),
          ],
          // A call known only by its headline (another device's turn) has no details to open.
          if (call.arguments.isNotEmpty || call.diffPreview != null)
          // ExpansionTile paints on the nearest Material; inside this coloured box that would hide its ink.
          Material(
            type: MaterialType.transparency,
            child: Theme(
              data: Theme.of(context).copyWith(dividerColor: Colors.transparent),
              child: ExpansionTile(
                key: ValueKey('details_${call.callId}_$hasHigh'),
                tilePadding: EdgeInsets.zero,
                childrenPadding: EdgeInsets.zero,
                initiallyExpanded: hasHigh,
                title: Text(context.l10n.chatConfirmDetails, style: Theme.of(context).textTheme.bodySmall),
                children: [_PendingCallSummary(call: call)],
              ),
            ),
          ),
          Text(
            context.l10n.chatRiskAdvisory,
            style: Theme.of(context).textTheme.labelSmall?.copyWith(color: palette.textSecondary),
          ),
        ],
      ),
    );
  }
}

class _RiskChip extends StatelessWidget {
  const _RiskChip({required this.flag});

  final RiskFlag flag;

  String _label(BuildContext context) {
    final l10n = context.l10n;
    switch (flag.code) {
      case 'command':
        return l10n.chatRiskCommand;
      case 'sensitive_file':
        return l10n.chatRiskSensitiveFile;
      case 'migration':
        return l10n.chatRiskMigration;
      case 'pipeline':
        return l10n.chatRiskPipeline;
      case 'deployment':
        return l10n.chatRiskDeployment;
      case 'remote_write':
        return l10n.chatRiskRemoteWrite;
      case 'large_change':
        return l10n.chatRiskLargeChange;
      default:
        return flag.text;
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final color = switch (flag.level) {
      'high' => scheme.error,
      'medium' => scheme.tertiary,
      _ => scheme.outline,
    };
    // ENG-C06 (audit 2026-12-08): the level is not carried by colour alone -- high and medium
    // carry an icon, and a screen reader hears the level in words, once (the tooltip is excluded).
    final l10n = context.l10n;
    final level = switch (flag.level) {
      'high' => l10n.chatRiskLevelHigh,
      'medium' => l10n.chatRiskLevelMedium,
      _ => l10n.chatRiskLevelLow,
    };
    final icon = switch (flag.level) {
      'high' => Icons.warning_amber_rounded,
      'medium' => Icons.info_outline,
      _ => null,
    };
    return Semantics(
      label: '$level: ${flag.text}',
      excludeSemantics: true,
      child: Tooltip(
        message: flag.text,
        excludeFromSemantics: true,
        child: Container(
          padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
          decoration: BoxDecoration(
            color: color.withValues(alpha: 0.12),
            border: Border.all(color: color),
            borderRadius: BorderRadius.circular(AuraRadius.sm),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              if (icon != null) ...[
                Icon(icon, size: 12, color: color),
                const SizedBox(width: AuraSpacing.xs),
              ],
              // Wraps in large text on a narrow phone instead of overflowing.
              Flexible(
                child: Text(
                  _label(context),
                  style: Theme.of(context).textTheme.labelSmall?.copyWith(color: color, fontWeight: FontWeight.w600),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Dispatches to a per-tool sub-card by `call.tool`, falling back to a generic card built from
/// `GET /api/v3/tools` (the tool's own description and argument descriptions) for anything the
/// client has no purpose-built card for.
class _PendingCallSummary extends ConsumerWidget {
  const _PendingCallSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    switch (call.tool) {
      case 'github_create_draft_pull_request':
        return _DraftPrSummary(call: call);
      case 'github_commit_files':
        return _CommitFilesSummary(call: call);
      case 'github_create_branch':
        return _SummaryShell(
          icon: Icons.call_split,
          title: context.l10n.chatCreateBranch,
          children: [GithubBranchSummary(arguments: call.arguments)],
        );
      case 'write_file':
        return _WriteFileSummary(call: call);
      case 'write_files':
        return _WriteFilesSummary(call: call);
      case 'edit_file':
        return _EditFileSummary(call: call);
      case 'run_command':
        return _RunCommandSummary(call: call);
      case 'git_commit':
        return _GitCommitSummary(call: call);
      case 'git_checkout_branch':
        return _SummaryShell(
          icon: Icons.call_split,
          title: context.l10n.chatConfirmSwitchBranch,
          children: [
            LtrContent(
              child: Text(
                '${call.arguments['branch'] ?? '?'}',
                style: AuraTypography.code(AuraPalette.of(context), fontSize: 13),
              ),
            ),
          ],
        );
      default:
        return _GenericToolSummary(
          call: call,
          info: (ref.watch(toolCatalogProvider).value ?? ToolCatalog.empty)[call.tool],
        );
    }
  }
}

class _SummaryShell extends StatelessWidget {
  const _SummaryShell({required this.icon, required this.title, required this.children});

  final IconData icon;
  final String title;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Container(
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Icon(icon, size: 16, color: palette.brand),
              const SizedBox(width: AuraSpacing.xs),
              Expanded(
                child: Text(
                  title,
                  style: Theme.of(context).textTheme.bodySmall?.copyWith(
                        fontWeight: FontWeight.w600,
                        color: palette.textSecondary,
                      ),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          ),
          ...children,
        ],
      ),
    );
  }
}

class _DraftPrSummary extends StatelessWidget {
  const _DraftPrSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final a = call.arguments;
    return _SummaryShell(
      icon: Icons.merge_type,
      title: context.l10n.chatConfirmOpenDraftPr,
      children: [
        const SizedBox(height: AuraSpacing.xs),
        if (a['title'] != null)
          Text(
            '${a['title']}',
            style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
          ),
        if (a['branch'] != null && a['base'] != null)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: LtrContent(
              child: Text(
                '${a['branch']} → ${a['base']}',
                style: AuraTypography.code(palette, fontSize: 12, color: palette.textSecondary),
              ),
            ),
          ),
        if (a['body'] != null && '${a['body']}'.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: AuraSpacing.xs),
            child: Text(
              '${a['body']}',
              style: Theme.of(context).textTheme.bodySmall,
              maxLines: 6,
              overflow: TextOverflow.ellipsis,
            ),
          ),
      ],
    );
  }
}

class _CommitFilesSummary extends StatelessWidget {
  const _CommitFilesSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final a = call.arguments;
    final files = a['files'];
    final fileEntries = files is Map ? files.entries.toList() : const [];
    return _SummaryShell(
      icon: Icons.upload_file,
      title: a['branch'] != null
          ? context.l10n.chatConfirmCommitFilesToBranch(fileEntries.length, '${a['branch']}')
          : context.l10n.chatConfirmCommitFiles(fileEntries.length),
      children: [
        if (a['message'] != null)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text('${a['message']}', style: Theme.of(context).textTheme.bodyMedium),
          ),
        // A real diff when the backend could produce one (an active sandbox session at
        // confirmation time); otherwise fall back to the old add-only content preview per file.
        if (call.diffPreview != null && call.diffPreview!.trim().isNotEmpty)
          SandboxDiffView(diffText: call.diffPreview!)
        else
          for (final entry in fileEntries)
            CodePreview(path: entry.key.toString(), content: entry.value?.toString() ?? ''),
      ],
    );
  }
}

class _WriteFileSummary extends StatelessWidget {
  const _WriteFileSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final a = call.arguments;
    return _SummaryShell(
      icon: Icons.note_add_outlined,
      title: context.l10n.chatConfirmWriteFile,
      children: [
        SandboxFileView(
          path: a['path']?.toString() ?? '?',
          content: a['content']?.toString() ?? '',
        ),
      ],
    );
  }
}

/// `write_files`: every operation of the all-or-nothing batch, in the order it will be applied. An
/// operation with `content` is a whole-file write; one with `find` and `replace` is an edit and shows
/// as a diff, exactly as `write_file` and `edit_file` do on their own.
class _WriteFilesSummary extends StatelessWidget {
  const _WriteFilesSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final raw = call.arguments['operations'];
    final operations = raw is List ? raw.whereType<Map>().toList() : const <Map>[];
    return _SummaryShell(
      icon: Icons.difference_outlined,
      title: context.l10n.chatConfirmWriteFiles(operations.length),
      children: [
        for (final op in operations)
          if (op['content'] != null)
            SandboxFileView(path: op['path']?.toString() ?? '?', content: op['content'].toString())
          else ...[
            Padding(
              padding: const EdgeInsets.only(top: 2),
              child: LtrContent(
                child: Text(
                  op['path']?.toString() ?? '?',
                  style: AuraTypography.code(AuraPalette.of(context), fontSize: 13),
                ),
              ),
            ),
            SandboxDiffView.fromBeforeAfter(
              before: op['find']?.toString() ?? '',
              after: op['replace']?.toString() ?? '',
            ),
          ],
      ],
    );
  }
}

class _EditFileSummary extends StatelessWidget {
  const _EditFileSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final a = call.arguments;
    return _SummaryShell(
      icon: Icons.edit_note_outlined,
      title: a['path'] != null
          ? context.l10n.chatConfirmEditFile('${a['path']}')
          : context.l10n.chatConfirmEditFileUnnamed,
      children: [
        SandboxDiffView.fromBeforeAfter(
          before: a['find']?.toString() ?? '',
          after: a['replace']?.toString() ?? '',
        ),
      ],
    );
  }
}

class _RunCommandSummary extends StatelessWidget {
  const _RunCommandSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final command = call.arguments['command']?.toString() ?? '';
    return _SummaryShell(
      icon: Icons.terminal,
      // Not "in sandbox": a host-routed command runs on the user's own computer (WP8).
      title: context.l10n.chatConfirmRunCommand,
      children: [SandboxTerminalView(body: command, wrap: true)],
    );
  }
}

class _GitCommitSummary extends StatelessWidget {
  const _GitCommitSummary({required this.call});

  final PendingToolCall call;

  @override
  Widget build(BuildContext context) {
    final message = call.arguments['message']?.toString() ?? '';
    // `paths` limits the commit to those files (git_commit); without it every change is committed.
    final rawPaths = call.arguments['paths'];
    final paths = rawPaths is List ? rawPaths.map((p) => p.toString()).toList() : const <String>[];
    return _SummaryShell(
      icon: Icons.commit,
      title: context.l10n.chatConfirmCommitSandbox,
      children: [
        if (message.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(message, style: Theme.of(context).textTheme.bodyMedium),
          ),
        for (final path in paths.take(20))
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: LtrContent(child: Text(path, style: AuraTypography.code(AuraPalette.of(context), fontSize: 12))),
          ),
        if (paths.length > 20)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(_moreCount(paths.length - 20), style: Theme.of(context).textTheme.bodySmall),
          ),
        if (call.diffPreview != null && call.diffPreview!.trim().isNotEmpty)
          SandboxDiffView(diffText: call.diffPreview!),
      ],
    );
  }
}

class _GenericToolSummary extends StatelessWidget {
  const _GenericToolSummary({required this.call, this.info});

  final PendingToolCall call;

  /// What the server says this tool is. `null` (catalog not fetched, or the tool is not listed)
  /// renders the plain name-and-arguments table this card always was.
  final ToolInfo? info;

  @override
  Widget build(BuildContext context) {
    final info = this.info;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;
    return _SummaryShell(
      icon: info == null ? Icons.build_outlined : iconForToolCategory(info.category),
      title: info == null ? call.tool : prettyToolName(call.tool),
      children: [
        if (info != null && info.summary.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Text(info.summary, style: textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
          ),
        for (final entry in call.arguments.entries)
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Tooltip(
              // The schema's own description of this argument, when the tool declares one.
              message: info?.parameterDescriptions[entry.key] ?? '',
              child: _ArgumentText(text: '${entry.key}: ${_argumentText(entry.value)}', style: textTheme.bodySmall),
            ),
          ),
        if (info != null && info.sideEffecting)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text(
              context.l10n.chatToolChangesThings,
              style: textTheme.labelSmall?.copyWith(color: palette.warning),
            ),
          ),
      ],
    );
  }
}

/// An argument's value as the person should read it: strings as they are, structures as indented
/// JSON, so a nested object or list is not one line of `{a: b, ...}` noise.
String _argumentText(Object? value) {
  if (value is Map || value is List) {
    try {
      return const JsonEncoder.withIndent('  ').convert(value);
    } catch (_) {
      // Not JSON-encodable: fall through to Dart's own text rather than hide it.
    }
  }
  return '$value';
}

/// One argument of a call the person is asked to approve (audit C6). The whole value is always in
/// the tree and selectable -- a `git_push` target or an MCP tool's payload must not end in an
/// ellipsis -- and a long one gets a bounded, scrollable box instead of taking over the card.
class _ArgumentText extends StatefulWidget {
  const _ArgumentText({required this.text, this.style});

  final String text;
  final TextStyle? style;

  /// Past this many characters or lines the value scrolls inside a [_maxHeight] box.
  static const _longChars = 240;
  static const _longLines = 6;
  static const _maxHeight = 140.0;

  @override
  State<_ArgumentText> createState() => _ArgumentTextState();
}

class _ArgumentTextState extends State<_ArgumentText> {
  final _scroll = ScrollController();

  @override
  void dispose() {
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final text = SelectableText(widget.text, style: widget.style);
    final long = widget.text.length > _ArgumentText._longChars ||
        '\n'.allMatches(widget.text).length >= _ArgumentText._longLines;
    if (!long) return text;
    return ConstrainedBox(
      constraints: const BoxConstraints(maxHeight: _ArgumentText._maxHeight),
      child: Scrollbar(
        controller: _scroll,
        thumbVisibility: true,
        child: SingleChildScrollView(controller: _scroll, child: text),
      ),
    );
  }
}

/// "... +N": only a count and punctuation, no words, so there is nothing to translate; kept out of
/// a `Text('...')` literal so the hard-coded-text ratchet counts words, not symbols.
String _moreCount(int n) => '... +$n';
