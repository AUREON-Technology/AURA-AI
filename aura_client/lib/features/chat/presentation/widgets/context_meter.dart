import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/context_snapshot.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The context of the newest reply in [messages] that reported one, or null (an older server, or no
/// reply yet). The meter always speaks of the last turn: what the next message starts from.
ContextSnapshot? latestContextSnapshot(List<Message> messages) {
  Message? latest;
  ContextSnapshot? found;
  for (final m in messages) {
    if (m.role != 'assistant') continue;
    final snapshot = TurnMeta.decode(m.turnMetaJson).contextSnapshot;
    if (snapshot == null) continue;
    if (latest == null || m.createdAt.isAfter(latest.createdAt)) {
      latest = m;
      found = snapshot;
    }
  }
  return found;
}

/// "26.2k" for 26,200 and "812" for 812: token counts read at a glance.
String formatTokens(int tokens) {
  if (tokens < 1000) return '$tokens';
  final k = tokens / 1000;
  return k >= 100 ? '${k.round()}k' : '${k.toStringAsFixed(1).replaceAll(RegExp(r'\.0$'), '')}k';
}

Color contextMeterColor(AuraPalette palette, int percent) {
  if (percent >= 95) return palette.danger;
  if (percent >= kContextWarnPercent) return palette.warning;
  return palette.brandOnSurfaceText;
}

/// The context of a chat's newest reply that reported one, or null.
final chatContextProvider = Provider.autoDispose.family<ContextSnapshot?, String>((ref, conversationId) {
  final messages = ref.watch(chatMessagesStreamProvider(conversationId)).value ?? const <Message>[];
  return latestContextSnapshot(messages);
});

/// The ring in the chat's top bar: how full the last reply's context was. Tap for the breakdown.
/// Shows nothing until a reply from a server that reports its context.
class ContextMeterButton extends ConsumerWidget {
  const ContextMeterButton({
    super.key,
    required this.conversationId,
    this.compact = false,
    this.snapshot,
    this.newChat = true,
    this.onlyWhenNearlyFull = false,
  });

  final String conversationId;

  /// Shows nothing below [kContextWarnPercent] percent: a chat's top bar, where the figure matters
  /// only then and is otherwise under the three dots.
  final bool onlyWhenNearlyFull;

  /// The ring alone, for a phone's top bar, where the chat's title needs the room (2026-12-20);
  /// the percent is in the tooltip, the screen reader's label and the sheet.
  final bool compact;

  /// The figure itself, for a conversation the server holds (a cloud session); null reads it from the
  /// replies on this device.
  final ContextSnapshot? snapshot;

  /// Whether the sheet offers a new Copilot chat; off in a Code session, which is not one.
  final bool newChat;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final snapshot = this.snapshot ?? ref.watch(chatContextProvider(conversationId));
    if (snapshot == null || (onlyWhenNearlyFull && !snapshot.nearlyFull)) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final percent = snapshot.percent;
    final color = contextMeterColor(palette, percent);
    final label = context.l10n.chatContextMeterTooltip(percent);
    final percentText = '$percent%';
    return Semantics(
      button: true,
      label: label,
      excludeSemantics: true,
      child: Tooltip(
        message: label,
        child: InkWell(
          key: const ValueKey('chat-context-meter'),
          borderRadius: BorderRadius.circular(AuraRadius.md),
          onTap: () => showContextMeterSheet(context, conversationId, snapshot: this.snapshot, newChat: newChat),
          child: ConstrainedBox(
            constraints: const BoxConstraints(minWidth: 44, minHeight: 44),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xs),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  ContextRing(percent: percent, color: color, track: palette.surfaceVariant, size: compact ? 22 : 24),
                  if (!compact) ...[
                    const SizedBox(width: AuraSpacing.xs),
                    Text(percentText, style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: color)),
                  ],
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// A progress ring, drawn from the top and clockwise in both text directions.
class ContextRing extends StatelessWidget {
  const ContextRing({super.key, required this.percent, required this.color, required this.track, this.size = 24});

  final int percent;
  final Color color;
  final Color track;
  final double size;

  @override
  Widget build(BuildContext context) => SizedBox.square(
        dimension: size,
        child: CustomPaint(painter: _RingPainter(percent / 100, color, track, size / 7)),
      );
}

class _RingPainter extends CustomPainter {
  _RingPainter(this.fraction, this.color, this.track, this.stroke);

  final double fraction;
  final Color color;
  final Color track;
  final double stroke;

  @override
  void paint(Canvas canvas, Size size) {
    final rect = Offset(stroke / 2, stroke / 2) & Size(size.width - stroke, size.height - stroke);
    final base = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..color = track;
    canvas.drawArc(rect, 0, math.pi * 2, false, base);
    if (fraction <= 0) return;
    canvas.drawArc(
      rect,
      -math.pi / 2,
      math.pi * 2 * fraction.clamp(0.0, 1.0),
      false,
      base
        ..color = color
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_RingPainter old) => old.fraction != fraction || old.color != color || old.track != track;
}

Future<void> showContextMeterSheet(
  BuildContext context,
  String conversationId, {
  ContextSnapshot? snapshot,
  bool newChat = true,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => ContextMeterSheet(conversationId: conversationId, snapshot: snapshot, newChat: newChat),
  );
}

/// What fills the context: each part, how much of the conversation is in full, and a way to start
/// over with an empty context.
class ContextMeterSheet extends ConsumerWidget {
  const ContextMeterSheet({super.key, required this.conversationId, this.snapshot, this.newChat = true});

  final String conversationId;

  /// As on [ContextMeterButton].
  final ContextSnapshot? snapshot;
  final bool newChat;

  static const _order = ['instructions', 'files', 'knowledge', 'memory', 'tools', 'conversation', 'summary'];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final snapshot = this.snapshot ?? ref.watch(chatContextProvider(conversationId));
    if (snapshot == null) return const SizedBox.shrink();
    final colors = {
      'instructions': palette.brand,
      'files': palette.info,
      'knowledge': palette.success,
      'memory': palette.pending,
      'tools': palette.warning,
      'conversation': palette.brandOnSurfaceText,
      'summary': palette.textDisabled,
    };
    final names = {
      'instructions': l10n.chatContextPartInstructions,
      'files': l10n.chatContextPartFiles,
      'knowledge': l10n.chatContextPartKnowledge,
      'memory': l10n.chatContextPartMemory,
      'tools': l10n.chatContextPartTools,
      'conversation': l10n.chatContextPartConversation,
      'summary': l10n.chatContextPartSummary,
    };
    final parts = [for (final k in _order) if ((snapshot.parts[k] ?? 0) > 0) k];
    final percent = snapshot.percent;
    final free = math.max(snapshot.budget - snapshot.used, 0);
    final note = [
      l10n.chatContextHistoryKept(snapshot.keptMessages),
      if (snapshot.summarized) l10n.chatContextHistorySummarized,
      if (snapshot.leftOut > 0) l10n.chatContextHistoryLeftOut(snapshot.leftOut),
      if (snapshot.window > 0)
        l10n.chatContextWindowNote(formatTokens(snapshot.window), formatTokens(snapshot.replyReserve)),
    ].join(' ');
    final small = TextStyle(fontSize: 13, height: 1.45, color: palette.textSecondary);

    return SafeArea(
      child: SingleChildScrollView(
        key: const ValueKey('chat-context-sheet'),
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          children: [
            Row(
              children: [
                ContextRing(
                  percent: percent,
                  color: contextMeterColor(palette, percent),
                  track: palette.surfaceVariant,
                  size: 48,
                ),
                const SizedBox(width: AuraSpacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(l10n.chatContextTitle,
                          style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: palette.textPrimary)),
                      const SizedBox(height: AuraSpacing.xs),
                      Text(
                        l10n.chatContextUsedOf(formatTokens(snapshot.used), formatTokens(snapshot.budget), percent),
                        key: const ValueKey('chat-context-used'),
                        style: small,
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: AuraSpacing.lg),
            ClipRRect(
              borderRadius: BorderRadius.circular(AuraRadius.pill),
              child: SizedBox(
                height: 10,
                child: Row(
                  children: [
                    for (final k in parts)
                      Expanded(flex: math.max(1, snapshot.parts[k]!), child: ColoredBox(color: colors[k]!)),
                    if (free > 0) Expanded(flex: free, child: ColoredBox(color: palette.surfaceVariant)),
                  ],
                ),
              ),
            ),
            const SizedBox(height: AuraSpacing.md),
            for (final k in parts)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
                child: Row(
                  children: [
                    Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(color: colors[k], borderRadius: BorderRadius.circular(3)),
                    ),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(names[k]!, style: TextStyle(fontSize: 14, color: palette.textPrimary)),
                    ),
                    Text(formatTokens(snapshot.parts[k]!), style: small),
                  ],
                ),
              ),
            const SizedBox(height: AuraSpacing.md),
            Container(
              padding: const EdgeInsets.all(AuraSpacing.md),
              decoration: BoxDecoration(
                color: palette.surfaceVariant,
                borderRadius: BorderRadius.circular(AuraRadius.md),
              ),
              child: Text(note, key: const ValueKey('chat-context-history'), style: small),
            ),
            if (snapshot.model != null) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.chatContextMeasured(snapshot.model!), style: small),
            ],
            const SizedBox(height: AuraSpacing.lg),
            Row(
              children: [
                Expanded(
                  child: AuraButton(
                    label: l10n.chatContextClose,
                    variant: AuraButtonVariant.secondary,
                    onPressed: () => Navigator.of(context).pop(),
                  ),
                ),
                if (newChat) ...[
                  const SizedBox(width: AuraSpacing.md),
                  Expanded(
                    child: AuraButton(
                      key: const ValueKey('chat-context-new-chat'),
                      label: l10n.chatContextNewChat,
                      onPressed: () {
                        Navigator.of(context).pop();
                        ref.read(chatViewModelProvider.notifier).startNewSession();
                      },
                    ),
                  ),
                ],
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// Above the message box once the context is [kContextWarnPercent]% full: what that means, what the
/// draft adds, and a way to start a new chat.
class ContextMeterWarning extends ConsumerWidget {
  const ContextMeterWarning({super.key, required this.conversationId, required this.controller});

  final String conversationId;
  final TextEditingController controller;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final snapshot = ref.watch(chatContextProvider(conversationId));
    if (snapshot == null || !snapshot.nearlyFull) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final color = contextMeterColor(palette, snapshot.percent);
    return Padding(
      key: const ValueKey('chat-context-warning'),
      padding: const EdgeInsets.fromLTRB(AuraSpacing.md, 0, AuraSpacing.md, AuraSpacing.sm),
      child: Container(
        padding: const EdgeInsets.all(AuraSpacing.md),
        decoration: BoxDecoration(
          color: palette.surface,
          borderRadius: BorderRadius.circular(AuraRadius.md),
          border: Border.all(color: color.withValues(alpha: 0.45)),
        ),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ContextRing(percent: snapshot.percent, color: color, track: palette.surfaceVariant, size: 28),
            const SizedBox(width: AuraSpacing.md),
            Expanded(
              child: ValueListenableBuilder<TextEditingValue>(
                valueListenable: controller,
                builder: (context, value, _) {
                  final draft = estimateTokens(value.text);
                  return Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        l10n.chatContextWarningTitle(snapshot.percent),
                        style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600, color: palette.textPrimary),
                      ),
                      const SizedBox(height: AuraSpacing.xs),
                      Text(
                        draft > 0
                            ? '${l10n.chatContextWarningBody} ${l10n.chatContextDraftAdds(formatTokens(draft))}'
                            : l10n.chatContextWarningBody,
                        style: TextStyle(fontSize: 13, height: 1.45, color: palette.textSecondary),
                      ),
                    ],
                  );
                },
              ),
            ),
            TextButton(
              onPressed: () => ref.read(chatViewModelProvider.notifier).startNewSession(),
              child: Text(l10n.chatContextNewChatShort),
            ),
          ],
        ),
      ),
    );
  }
}
