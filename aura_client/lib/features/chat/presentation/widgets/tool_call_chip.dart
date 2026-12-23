import 'package:flutter/material.dart';
import '../../../../core/design_system/design_system.dart';
import '../../../../l10n/l10n.dart';
import '../../data/tool_catalog_repository.dart';
import '../../data/tool_chips.dart';
import 'ansi_output.dart';
import 'tool_call_state.dart';
import 'package:aura_client/features/engineering/presentation/engineer_tool_row.dart';

const Map<String, IconData> _toolIcons = {
  'calculator': Icons.calculate_outlined,
  'current_datetime': Icons.schedule_outlined,
  'search_knowledge': Icons.search,
  'recall_memory': Icons.psychology_outlined,
  'remember_fact': Icons.bookmark_add_outlined,
  'list_files': Icons.folder_outlined,
  'read_file': Icons.description_outlined,
  'fetch_url': Icons.link,
  'get_weather': Icons.cloud_outlined,
};

/// One chip per tool call the server dispatched or held (UX-TL-01), from the entries the reply
/// stores (`applyStepToToolCalls`). Each says what became of the call, in an icon and words, and a
/// screen reader hears the same: "Create Task, failed".
///
/// An entry with no outcome (a reply stored before outcomes, or an approval already answered) is a
/// neutral chip with the tool's name. Only a call that is running, in a reply still streaming
/// ([live]), turns and pulses, and it stops when that call's own result arrives.
///
/// What a chip shows beyond that comes from `GET /api/v3/tools` ([catalog]): the tool's category
/// picks its icon (a curated icon above still wins), its description is the tooltip, and a tool the
/// server holds for approval is marked as such. With no catalog (not fetched, or the call failed)
/// a chip has the generic icon and title-cased name. With a catalog, a tool it does not list gets
/// no chip at all (KAN-20: chips for exactly the registered tools).
class ToolCallChips extends StatelessWidget {
  final List<Map<String, dynamic>> toolCalls;
  final ToolCatalog catalog;

  const ToolCallChips({
    super.key,
    required this.toolCalls,
    this.catalog = ToolCatalog.empty,
    this.engineerRows = false,
    this.live = false,
    this.outputScope,
  });

  /// The reply these calls belong to (its message id): a running call's live output is read from
  /// there (`LiveCommandOutputs`) and shown under its row. Null: none is shown.
  final String? outputScope;

  /// The Code screens' look: one [EngineerToolRow] per call (icon, verb, file chip, counts)
  /// instead of a wrap of chips.
  final bool engineerRows;

  /// Whether the reply these calls belong to is still streaming.
  final bool live;

  @override
  Widget build(BuildContext context) {
    if (toolCalls.isEmpty) return const SizedBox.shrink();

    // With a catalog loaded, a chip exists only for a tool the server lists (KAN-20): a name the
    // model made up, or one this caller cannot use, gets none. Without a catalog (not fetched, or
    // the call failed) every call still shows a chip.
    final shown = catalog.isEmpty
        ? toolCalls
        : toolCalls.where((c) => catalog[(c['name'] as String?) ?? 'tool'] != null).toList();
    if (shown.isEmpty) return const SizedBox.shrink();

    if (engineerRows) {
      return Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          for (var i = 0; i < shown.length; i++) ...[
            EngineerToolRow.fromToolCall(
              shown[i],
              key: ValueKey('${shown[i]['name']}_$i'),
              label: toolDisplayName(
                context.l10n,
                (shown[i]['name'] as String?) ?? 'tool',
                running: toolCallState(shown[i], live: live) == ToolCallState.running,
              ),
              live: live,
            ),
            if (outputScope != null && toolCallState(shown[i], live: live) == ToolCallState.running)
              LiveStepOutput(
                key: ValueKey('live-output-${shown[i]['id']}_$i'),
                scope: outputScope!,
                stepId: shown[i]['id']?.toString(),
              ),
          ],
        ],
      );
    }

    return Wrap(
      spacing: AuraSpacing.sm,
      runSpacing: AuraSpacing.sm,
      children: [
        for (var i = 0; i < shown.length; i++)
          _ToolCallChip(
            key: ValueKey('${shown[i]['name']}_$i'),
            name: (shown[i]['name'] as String?) ?? 'tool',
            state: toolCallState(shown[i], live: live),
            errorKind: shown[i]['error_kind'],
            info: catalog[(shown[i]['name'] as String?) ?? 'tool'],
          ),
      ],
    );
  }
}

class _ToolCallChip extends StatelessWidget {
  const _ToolCallChip({super.key, required this.name, this.state, this.errorKind, this.info});

  final String name;
  final ToolCallState? state;
  final Object? errorKind;
  final ToolInfo? info;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final info = this.info;
    final state = this.state;
    final icon = _toolIcons[name] ?? (info == null ? Icons.build_outlined : iconForToolCategory(info.category));
    final label = toolDisplayName(l10n, name, running: state == ToolCallState.running);
    final word = state == null ? null : toolStateWord(l10n, state);
    final summary = info?.summary ?? '';
    final asksApproval = info?.requiresConfirmation ?? false;
    final reason = toolRefusalReason(context, state, errorKind);
    final active = state == ToolCallState.running || state == ToolCallState.awaitingApproval;

    Widget chip = Container(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 4),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.pill),
        border: Border.all(color: toolStateBorder(palette, state)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: active ? palette.brandOnSurfaceText : palette.textSecondary),
          const SizedBox(width: 4),
          Flexible(
            child: Text(
              word == null ? label : '$label · $word',
              style: TextStyle(fontSize: 12, color: active ? palette.textPrimary : palette.textSecondary),
            ),
          ),
          if (state != null) ...[
            const SizedBox(width: 4),
            ToolStateMark(state: state),
          ],
          // A call already waiting shows the shield as its state.
          if (asksApproval && state != ToolCallState.awaitingApproval) ...[
            const SizedBox(width: 4),
            Icon(Icons.verified_user_outlined, size: 12, color: palette.textSecondary),
          ],
        ],
      ),
    );

    if (word != null) {
      chip = Semantics(
        container: true,
        excludeSemantics: true,
        label: l10n.toolStateSemantics(label, word.toLowerCase()),
        child: chip,
      );
    }

    final help = [
      if (summary.isNotEmpty) summary,
      if (asksApproval) l10n.chatToolAsksApproval,
      ?reason,
    ];
    if (help.isNotEmpty) chip = Tooltip(message: help.join('\n'), child: chip);

    if (state != ToolCallState.running || MediaQuery.of(context).disableAnimations) return chip;
    return _Pulse(key: const Key('tool-chip-pulse'), child: chip);
  }
}

/// Fades its child in and out while the call it shows is running.
class _Pulse extends StatefulWidget {
  const _Pulse({super.key, required this.child});

  final Widget child;

  @override
  State<_Pulse> createState() => _PulseState();
}

class _PulseState extends State<_Pulse> with SingleTickerProviderStateMixin {
  late final AnimationController _controller =
      AnimationController(vsync: this, duration: const Duration(milliseconds: 900))..repeat(reverse: true);

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AnimatedBuilder(
        animation: _controller,
        builder: (context, child) => Opacity(opacity: 0.6 + (_controller.value * 0.4), child: child),
        child: widget.child,
      );
}

/// A tool's name as words. The background-command tools (ADR-085) say what they do, in the tense of
/// where the call stands; any other tool is its name, title-cased.
String toolDisplayName(AppLocalizations l10n, String name, {bool running = false}) => switch (name) {
      'start_background_command' =>
        running ? l10n.chatStepStartingBackground : l10n.chatStepStartedBackground,
      'read_background_output' => running ? l10n.chatStepReadingBackground : l10n.chatStepReadBackground,
      'list_background_commands' => running ? l10n.chatStepListingBackground : l10n.chatStepListedBackground,
      'stop_background_command' => running ? l10n.chatStepStoppingBackground : l10n.chatStepStoppedBackground,
      _ => prettyToolName(name),
    };
