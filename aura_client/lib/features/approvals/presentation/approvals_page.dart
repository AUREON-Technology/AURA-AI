import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/design_system/design_system.dart';
import '../../../core/network/async_shown.dart';
import '../../../core/network/aura_failure.dart';
import '../../../core/network/aura_failure_view.dart';
import '../../../core/platform/aura_platform.dart';
import '../../../l10n/l10n.dart';
import '../data/approvals_history.dart';
import '../data/tool_action_name.dart';
import 'held_approvals_section.dart';

/// The first page for a filter (`null` is every status). Further pages are fetched by the page.
final approvalsFirstPageProvider =
    FutureProvider.autoDispose.family<ApprovalsPageResult, ApprovalState?>(
  (ref, filter) => ref.read(approvalsHistoryClientProvider).page(status: filter?.name),
);

/// On the desktop IDE what waits on the person across their chats ([HeldApprovalsSection]), then
/// everywhere what AURA asked to do and what was decided -- `GET /approvals`, read-only.
class ApprovalsPage extends ConsumerStatefulWidget {
  const ApprovalsPage({super.key});

  @override
  ConsumerState<ApprovalsPage> createState() => _ApprovalsPageState();
}

class _ApprovalsPageState extends ConsumerState<ApprovalsPage> {
  ApprovalState? _filter;
  final _more = <ApprovalRecord>[];
  String? _cursor;
  bool _loadingMore = false;
  Object? _moreError;

  void _reset() {
    _more.clear();
    _cursor = null;
    _moreError = null;
  }

  Future<void> _loadMore(String cursor, ApprovalState? filter) async {
    setState(() {
      _loadingMore = true;
      _moreError = null;
    });
    try {
      final page = await ref.read(approvalsHistoryClientProvider).page(status: filter?.name, cursor: cursor);
      if (!mounted) return;
      setState(() {
        _more.addAll(page.records);
        _cursor = page.nextCursor;
        _loadingMore = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _moreError = error;
        _loadingMore = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final filter = _filter;
    final first = ref.watch(approvalsFirstPageProvider(filter));
    return Scaffold(
      appBar: AppBar(title: Text(l10n.approvalsTitle)),
      body: Column(
        children: [
          // Held calls across every chat, above the record of past decisions. Elsewhere than on the
          // desktop IDE they are in Notifications, and this page is the history alone.
          if (isDesktopIde) const HeldApprovalsSection(),
          SizedBox(
            height: 56,
            child: ListView(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
              children: [
                for (final option in <ApprovalState?>[
                  null,
                  ApprovalState.pending,
                  ApprovalState.approved,
                  ApprovalState.rejected,
                  ApprovalState.expired,
                ])
                  Padding(
                    padding: const EdgeInsetsDirectional.only(end: AuraSpacing.sm),
                    child: ChoiceChip(
                      key: Key('approvals-filter-${option?.name ?? 'all'}'),
                      label: Text(option == null ? l10n.approvalsFilterAll : approvalStateLabel(l10n, option)),
                      selected: filter == option,
                      onSelected: (_) {
                        setState(() {
                          _reset();
                          _filter = option;
                        });
                      },
                    ),
                  ),
              ],
            ),
          ),
          Expanded(
            child: first.whenShown(
              loading: () => const Center(child: CircularProgressIndicator()),
              error: (error, retrying) => AuraFailureView(
                failure: AuraFailure.from(error),
                retrying: retrying,
                onRetry: () => ref.invalidate(approvalsFirstPageProvider(filter)),
              ),
              data: (page) {
                final records = [...page.records, ..._more];
                final cursor = _more.isEmpty && _cursor == null ? page.nextCursor : _cursor;
                if (records.isEmpty) {
                  return Center(
                    child: AuraEmptyState(
                      key: const Key('approvals-empty'),
                      icon: Icons.fact_check_outlined,
                      title: l10n.approvalsEmpty,
                    ),
                  );
                }
                return ListView(
                  padding: const EdgeInsets.all(AuraSpacing.lg),
                  children: [
                    for (final record in records) _ApprovalRow(record: record),
                    if (_moreError != null)
                      Padding(
                        padding: const EdgeInsets.only(top: AuraSpacing.sm),
                        child: AuraFailureView(
                          failure: AuraFailure.from(_moreError!),
                          onRetry: cursor == null ? null : () => _loadMore(cursor, filter),
                        ),
                      ),
                    if (cursor != null && _moreError == null)
                      Padding(
                        padding: const EdgeInsets.only(top: AuraSpacing.sm),
                        child: Center(
                          child: _loadingMore
                              ? const CircularProgressIndicator()
                              : TextButton(
                                  key: const Key('approvals-load-more'),
                                  onPressed: () => _loadMore(cursor, filter),
                                  child: Text(l10n.approvalsLoadMore),
                                ),
                        ),
                      ),
                  ],
                );
              },
            ),
          ),
        ],
      ),
    );
  }
}

/// The word for a ledger status. A wire value this client does not know is shown as "Unknown"
/// rather than guessed at.
String approvalStateLabel(AppLocalizations l10n, ApprovalState state) => switch (state) {
      ApprovalState.pending => l10n.approvalsStatusPending,
      ApprovalState.approved => l10n.approvalsStatusApproved,
      ApprovalState.rejected => l10n.approvalsStatusRejected,
      ApprovalState.superseded => l10n.approvalsStatusSuperseded,
      ApprovalState.expired => l10n.approvalsStatusExpired,
      ApprovalState.unknown => l10n.approvalsStatusUnknown,
    };

class _ApprovalRow extends StatelessWidget {
  const _ApprovalRow({required this.record});

  final ApprovalRecord record;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final when = record.decidedAt ?? record.createdAt;
    final icon = switch (record.state) {
      ApprovalState.approved => (Icons.check_circle_outline, palette.success),
      ApprovalState.rejected => (Icons.cancel_outlined, palette.danger),
      ApprovalState.pending => (Icons.hourglass_top, palette.warning),
      _ => (Icons.history, palette.textSecondary),
    };
    final date = when == null ? null : MaterialLocalizations.of(context).formatShortDate(when.toLocal());
    return AuraListTile(
      key: Key('approval-${record.approvalId}'),
      icon: icon.$1,
      iconColor: icon.$2,
      title: record.tool.isEmpty ? l10n.approvalsUnknownTool : toolActionName(l10n, record.tool),
      subtitle: [approvalStateLabel(l10n, record.state), ?date].join(' · '),
    );
  }
}
