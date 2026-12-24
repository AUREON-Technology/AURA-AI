import 'dart:async';

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The card for a turn no provider had room to answer: every one that could was at its request
/// limit or today's budget. It says when AURA can answer again, and its button wakes then.
class ChatLimitCard extends StatefulWidget {
  const ChatLimitCard({
    super.key,
    required this.retryAt,
    required this.canRetry,
    required this.onRetry,
    required this.onReport,
    this.now = DateTime.now,
  });

  /// When a provider is free again; null when the server did not say (the button is then ready).
  final DateTime? retryAt;

  /// False once a later message followed this one.
  final bool canRetry;
  final VoidCallback onRetry;
  final VoidCallback onReport;
  final DateTime Function() now;

  @override
  State<ChatLimitCard> createState() => _ChatLimitCardState();
}

class _ChatLimitCardState extends State<ChatLimitCard> {
  Timer? _wake;

  @override
  void initState() {
    super.initState();
    _schedule();
  }

  @override
  void didUpdateWidget(ChatLimitCard old) {
    super.didUpdateWidget(old);
    if (old.retryAt != widget.retryAt) _schedule();
  }

  @override
  void dispose() {
    _wake?.cancel();
    super.dispose();
  }

  bool get _waiting => widget.retryAt?.isAfter(widget.now()) ?? false;

  void _schedule() {
    _wake?.cancel();
    _wake = null;
    if (!_waiting) return;
    // Checked again on every wake: a phone that slept, or whose clock was set, fires early or late.
    final left = widget.retryAt!.difference(widget.now()) + const Duration(milliseconds: 200);
    const longest = Duration(minutes: 5);
    _wake = Timer(left < longest ? left : longest, () {
      if (!mounted) return;
      setState(_schedule);
    });
  }

  /// The time ("3:19 AM"), and the day ("Dec 25") when that is not today.
  (String?, String) _when(BuildContext context) {
    final at = widget.retryAt!.toLocal();
    final today = widget.now().toLocal();
    final words = MaterialLocalizations.of(context);
    final time = words.formatTimeOfDay(TimeOfDay.fromDateTime(at));
    final sameDay = at.year == today.year && at.month == today.month && at.day == today.day;
    return (sameDay ? null : words.formatShortMonthDay(at), time);
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final waiting = _waiting;
    final (day, time) = waiting ? _when(context) : (null, '');
    return AuraCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.schedule, color: palette.warning, size: 20),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  l10n.chatLimitTitle,
                  style: TextStyle(fontWeight: FontWeight.bold, color: palette.textPrimary, fontSize: 14),
                ),
              ),
            ],
          ),
          const SizedBox(height: AuraSpacing.sm),
          Text(
            !widget.canRetry
                ? l10n.chatRetryOnlyLatestTurn
                : waiting
                    ? (day == null ? l10n.chatLimitBody(time) : l10n.chatLimitBodyOn(day, time))
                    : l10n.chatLimitBodyReady,
            style: TextStyle(color: palette.textSecondary, fontSize: 13, height: 1.4),
          ),
          const SizedBox(height: AuraSpacing.md),
          Wrap(
            spacing: AuraSpacing.sm,
            runSpacing: AuraSpacing.sm,
            children: [
              if (widget.canRetry)
                AuraButton(
                  key: const Key('chat-limit-retry'),
                  label: waiting ? l10n.chatLimitTryAgainAt(day == null ? time : '$day, $time') : l10n.retry,
                  icon: Icons.refresh,
                  onPressed: waiting ? null : widget.onRetry,
                ),
              AuraButton(
                label: l10n.chatReportIssue,
                icon: Icons.bug_report_outlined,
                variant: AuraButtonVariant.secondary,
                onPressed: widget.onReport,
              ),
            ],
          ),
        ],
      ),
    );
  }
}
