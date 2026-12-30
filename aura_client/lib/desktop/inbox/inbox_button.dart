/// The title bar's bell: the inbox of what needs the person (2026-12-13). Its badge counts the
/// approvals, the tasks waiting on a plan review or an approval and an update that is ready
/// ([ideInboxCountProvider]); it opens a short list of them:
///
/// * the daemon's approvals, answered right there (Reject, Approve);
/// * the calls held in chats, each opening its chat, where its card approves it;
/// * the tasks that wait, opening the Agent panel's Tasks tab;
/// * the update offer (and a failed update check), as the status bar's bell had them.
///
/// "Open approvals" opens the Agent panel on its Approvals tab, where all of them are.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/agent/agent_approvals_tab.dart' show heldApprovalSubtitle, openHeldApprovalChat;
import 'package:aura_client/desktop/approvals/host_approval_tile.dart';
import 'package:aura_client/desktop/inbox/ide_inbox.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/tasks/tasks_panel.dart' show waitingTaskCountProvider;
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/desktop/update/update_flow.dart';
import 'package:aura_client/features/approvals/data/tool_action_name.dart';
import 'package:aura_client/l10n/l10n.dart';

const double _kInboxWidth = 320;
const double _kInboxMaxHeight = 460;

/// At most this many of each kind are listed; the Agent panel has the rest.
const int _kInboxPerKind = 3;

class InboxButton extends ConsumerStatefulWidget {
  const InboxButton({super.key, this.agentPanelFloating = false});

  /// The chat floats over the primary sidebar (narrow windows), so it is closed before the Agent
  /// panel is shown underneath it.
  final bool agentPanelFloating;

  @override
  ConsumerState<InboxButton> createState() => _InboxButtonState();
}

class _InboxButtonState extends ConsumerState<InboxButton> {
  final _menu = MenuController();

  void _showAgent(IdeAgentTab tab) {
    _menu.close();
    final layout = ref.read(layoutNotifierProvider.notifier);
    if (widget.agentPanelFloating) layout.toggleSecondarySidebar();
    layout.showAgentPanel(tab);
  }

  Widget _section(BuildContext context, String title) => Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.md, bottom: AuraSpacing.xs),
        child: Semantics(
          header: true,
          child: Text(
            title,
            style: Theme.of(context).textTheme.labelMedium?.copyWith(
                  fontWeight: FontWeight.w600,
                  color: AuraPalette.of(context).textSecondary,
                ),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final count = ref.watch(ideInboxCountProvider);
    final hostApprovals = ref.watch(approvalNotifierProvider).pendingApprovals;
    final held = ref.watch(ideHeldApprovalsProvider);
    final waitingTasks = ref.watch(waitingTaskCountProvider);
    final updateCheck = ref.watch(desktopUpdateProvider);
    final update = updateCheck.hasError ? null : updateCheck.value;
    final checkFailed = updateCheckFailed(updateCheck);
    final approvals = hostApprovals.length + held.length;
    final empty = approvals == 0 && waitingTasks == 0 && update == null && !checkFailed;
    final tooltip = count > 0 ? l10n.ideInboxBadge(count) : l10n.ideInboxTitle;

    final entries = <Widget>[
      Text(l10n.ideInboxTitle, style: Theme.of(context).textTheme.titleSmall),
      if (empty)
        Padding(
          padding: const EdgeInsets.only(top: AuraSpacing.md),
          child: Text(
            l10n.ideInboxEmpty,
            key: const ValueKey('ide-inbox-empty'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      if (approvals > 0) _section(context, l10n.ideAgentTabApprovals),
      for (final approval in hostApprovals.take(_kInboxPerKind))
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
          child: HostApprovalTile(key: ValueKey('ide-inbox-host-${approval.id}'), approval: approval, compact: true),
        ),
      for (final group in held.take(_kInboxPerKind))
        Padding(
          key: ValueKey('ide-inbox-held-${group.conversationId ?? 'none'}-${group.onThisDevice ? 'here' : 'server'}'),
          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Builder(builder: (context) {
                final title = group.calls.isEmpty
                    ? (group.title ?? l10n.approvalCenterUnknownChat)
                    : heldCallsLine(l10n, group.calls);
                return Text(
                  title,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  textDirection: directionOfText(title),
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                );
              }),
              Text(
                [
                  l10n.ideInboxFromChat,
                  if (group.calls.isNotEmpty && group.title != null) group.title!,
                  heldApprovalSubtitle(context, group, withCalls: false),
                ].where((part) => part.isNotEmpty).join(' · '),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 11, color: palette.textSecondary),
              ),
              if (group.conversationId != null)
                Align(
                  alignment: AlignmentDirectional.centerStart,
                  child: TextButton(
                    onPressed: () {
                      _menu.close();
                      openHeldApprovalChat(ref, group);
                    },
                    child: Text(l10n.approvalCenterOpen),
                  ),
                ),
            ],
          ),
        ),
      if (waitingTasks > 0) ...[
        _section(context, l10n.ideAgentTabTasks),
        Row(
          children: [
            Expanded(
              child: Text(l10n.ideInboxTasksWaiting(waitingTasks), style: Theme.of(context).textTheme.bodySmall),
            ),
            TextButton(
              key: const ValueKey('ide-inbox-tasks'),
              onPressed: () => _showAgent(IdeAgentTab.tasks),
              child: Text(l10n.agentTaskReview),
            ),
          ],
        ),
      ],
      if (update != null || checkFailed) _section(context, l10n.ideInboxUpdates),
      if (update != null) ...[
        Text(desktopUpdateNotice(l10n, update), style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(
          key: const ValueKey('ide-inbox-update'),
          label: desktopUpdateAction(l10n, update),
          expand: true,
          onPressed: () {
            _menu.close();
            confirmDesktopUpdate(context, ref, update);
          },
        ),
      ],
      // Audit D2: a check that failed is not "nothing new".
      if (checkFailed) ...[
        if (update != null) const SizedBox(height: AuraSpacing.sm),
        Text(l10n.ideStatusUpdateCheckFailed, style: Theme.of(context).textTheme.bodySmall),
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(
          key: const ValueKey('ide-inbox-update-retry'),
          label: l10n.retry,
          variant: AuraButtonVariant.secondary,
          expand: true,
          onPressed: () {
            _menu.close();
            ref.invalidate(desktopUpdateProvider);
          },
        ),
      ],
      if (approvals > 0) ...[
        const SizedBox(height: AuraSpacing.md),
        AuraButton(
          key: const ValueKey('ide-inbox-open-approvals'),
          label: l10n.ideInboxOpenApprovals,
          variant: AuraButtonVariant.secondary,
          expand: true,
          onPressed: () => _showAgent(IdeAgentTab.approvals),
        ),
      ],
    ];

    return MenuAnchor(
      controller: _menu,
      menuChildren: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: _kInboxWidth, maxHeight: _kInboxMaxHeight),
          child: SizedBox(
            width: _kInboxWidth,
            child: SingleChildScrollView(
              key: const ValueKey('ide-inbox'),
              padding: const EdgeInsets.all(AuraSpacing.md),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: entries,
              ),
            ),
          ),
        ),
      ],
      child: IconButton(
        key: const ValueKey('ide-inbox-button'),
        tooltip: tooltip,
        onPressed: () => _menu.isOpen ? _menu.close() : _menu.open(),
        iconSize: 16,
        visualDensity: VisualDensity.compact,
        constraints: const BoxConstraints.tightFor(width: 32, height: 28),
        padding: EdgeInsets.zero,
        color: palette.textSecondary,
        icon: Stack(
          clipBehavior: Clip.none,
          children: [
            Icon(count > 0 ? Icons.notifications_active_outlined : Icons.notifications_none),
            if (count > 0)
              PositionedDirectional(
                top: -5,
                end: -8,
                // The number is the signal, not the colour.
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 1),
                  constraints: const BoxConstraints(minWidth: 14),
                  decoration: BoxDecoration(
                    color: palette.brand,
                    borderRadius: BorderRadius.circular(AuraRadius.pill),
                  ),
                  child: Text(
                    count > 99 ? '99+' : '$count',
                    textAlign: TextAlign.center,
                    style: TextStyle(fontSize: 9, height: 1.2, fontWeight: FontWeight.w700, color: palette.onBrand),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
