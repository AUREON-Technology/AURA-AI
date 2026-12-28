import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/plan_notice.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The newest reply of [messages] when it says an allowance is nearly used. Only the newest: an older
/// reply's count is out of date.
({String messageId, PlanNotice notice})? latestPlanNotice(List<Message> messages) {
  Message? latest;
  for (final m in messages) {
    if (m.role == 'assistant' && (latest == null || m.createdAt.isAfter(latest.createdAt))) latest = m;
  }
  final notice = latest == null ? null : TurnMeta.decode(latest.turnMetaJson).planNotice;
  return notice == null ? null : (messageId: latest!.id, notice: notice);
}

/// Which reply each notice was shown under, by [PlanNotice.key], kept on this device so one refill is
/// announced once and not under every reply until it is used up. Null until it is read.
class PlanNoticesShown extends Notifier<Map<String, String>?> {
  static const key = 'chat.plan_notices_shown';
  static const _kept = 40;

  @override
  Map<String, String>? build() {
    _load();
    return null;
  }

  Future<void> _load() async {
    var saved = const <String, String>{};
    try {
      final raw = (await SharedPreferences.getInstance()).getString(key);
      if (raw != null) {
        saved = {for (final e in (jsonDecode(raw) as Map).entries) '${e.key}': '${e.value}'};
      }
    } on Object {
      // No preference store, or a value this version cannot read: announced again at worst.
    }
    if (ref.mounted) state = saved;
  }

  Future<void> shown(String notice, String messageId) async {
    final now = state;
    if (now == null || now.containsKey(notice)) return;
    final next = {...now, notice: messageId};
    while (next.length > _kept) {
      next.remove(next.keys.first);
    }
    state = next;
    try {
      await (await SharedPreferences.getInstance()).setString(key, jsonEncode(next));
    } on Object {
      // Still remembered for this session.
    }
  }
}

final planNoticesShownProvider =
    NotifierProvider<PlanNoticesShown, Map<String, String>?>(PlanNoticesShown.new);

final _latestNoticeProvider = Provider.autoDispose.family<({String messageId, PlanNotice notice})?, String>(
  (ref, conversationId) =>
      latestPlanNotice(ref.watch(chatMessagesStreamProvider(conversationId)).value ?? const <Message>[]),
);

String planNoticeTitle(AppLocalizations l10n, PlanNotice n) => switch ((n.limit, n.window)) {
      ('messages', 'hour') => l10n.planNoticeMessagesHour(n.left),
      ('messages', 'day') => l10n.planNoticeMessagesDay(n.left),
      ('messages', _) => l10n.planNoticeMessagesMonth(n.left),
      (_, 'hour') => l10n.planNoticeTokensHour(n.percent),
      (_, 'day') => l10n.planNoticeTokensDay(n.percent),
      _ => l10n.planNoticeTokensMonth(n.percent),
    };

/// Above the message box, after the reply that brought an allowance to 80%: how much is left and when
/// it comes back, before the person is stopped by it (2026-12-28).
class PlanNoticeLine extends ConsumerWidget {
  const PlanNoticeLine({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final latest = ref.watch(_latestNoticeProvider(conversationId));
    final shown = ref.watch(planNoticesShownProvider);
    if (latest == null || shown == null) return const SizedBox.shrink();
    final notice = latest.notice;
    if (!notice.resetsAt.isAfter(DateTime.now())) return const SizedBox.shrink();
    final under = shown[notice.key];
    if (under != null && under != latest.messageId) return const SizedBox.shrink();
    if (under == null) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (context.mounted) ref.read(planNoticesShownProvider.notifier).shown(notice.key, latest.messageId);
      });
    }
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final title = planNoticeTitle(l10n, notice);
    final back = l10n.planNoticeBack(AuraFailure.comesBack(notice.window, notice.resetsAt.toIso8601String()));
    return Padding(
      key: const ValueKey('chat-plan-notice'),
      padding: const EdgeInsets.fromLTRB(AuraSpacing.md, 0, AuraSpacing.md, AuraSpacing.sm),
      child: Semantics(
        liveRegion: true,
        label: '$title. $back',
        excludeSemantics: true,
        child: Container(
          padding: const EdgeInsets.all(AuraSpacing.md),
          decoration: BoxDecoration(
            color: palette.surface,
            borderRadius: BorderRadius.circular(AuraRadius.md),
            border: Border.all(color: palette.warning.withValues(alpha: 0.45)),
          ),
          child: Row(
            children: [
              Icon(Icons.hourglass_bottom_outlined, size: 20, color: palette.warning),
              const SizedBox(width: AuraSpacing.md),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title,
                        style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary)),
                    const SizedBox(height: AuraSpacing.xs),
                    Text(back, style: TextStyle(fontSize: 13, height: 1.45, color: palette.textSecondary)),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
