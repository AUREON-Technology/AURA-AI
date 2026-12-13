import 'package:flutter/material.dart';
import '../../../../core/design_system/design_system.dart';
import '../../../../l10n/l10n.dart';
import '../../data/tool_catalog_repository.dart';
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

/// One chip per tool call from the `tool_calls` SSE frame. Deliberately
/// honest about what `/api/v3/chat/stream` can actually show: there is no
/// separate "tool finished with result X" signal on this path, only the
/// model's inline call intent and the turn's own `done` frame -- so a chip
/// pulses while its message is still streaming and settles (stops pulsing)
/// when the whole turn finishes, not when this specific call "completes".
///
/// What a chip shows beyond its name comes from `GET /api/v3/tools` ([catalog]): the tool's category
/// picks its icon (a curated icon above still wins), its description is the tooltip, and a tool the
/// server holds for approval is marked as such. With no catalog (not fetched, or the call failed)
/// a chip is the generic icon + title-cased name it always was. With a catalog, a tool it does not
/// list gets no chip at all (KAN-20: chips for exactly the registered tools).
class ToolCallChips extends StatelessWidget {
  final List<Map<String, dynamic>> toolCalls;
  final ToolCatalog catalog;

  const ToolCallChips({super.key, required this.toolCalls, this.catalog = ToolCatalog.empty, this.engineerRows = false});

  /// The Code screens' look: one [EngineerToolRow] per call (icon, verb, file chip, counts)
  /// instead of a wrap of chips.
  final bool engineerRows;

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
          for (final call in shown)
            EngineerToolRow.fromToolCall(
              call,
              key: ValueKey('${call['name']}_${call.hashCode}'),
              label: prettyToolName((call['name'] as String?) ?? 'tool'),
            ),
        ],
      );
    }

    return Wrap(
      spacing: AuraSpacing.sm,
      runSpacing: AuraSpacing.sm,
      children: shown.map((call) {
        final name = (call['name'] as String?) ?? 'tool';
        final settled = call['settled'] as bool? ?? true;
        return _ToolCallChip(
          key: ValueKey('${name}_${call.hashCode}'),
          name: name,
          settled: settled,
          info: catalog[name],
        );
      }).toList(),
    );
  }
}

class _ToolCallChip extends StatefulWidget {
  final String name;
  final bool settled;
  final ToolInfo? info;

  const _ToolCallChip({super.key, required this.name, required this.settled, this.info});

  @override
  State<_ToolCallChip> createState() => _ToolCallChipState();
}

class _ToolCallChipState extends State<_ToolCallChip> with SingleTickerProviderStateMixin {
  late final AnimationController _controller;

  @override
  void initState() {
    super.initState();
    _controller = AnimationController(vsync: this, duration: const Duration(milliseconds: 900))..repeat(reverse: true);
  }

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final info = widget.info;
    final icon = _toolIcons[widget.name] ??
        (info == null ? Icons.build_outlined : iconForToolCategory(info.category));
    final label = prettyToolName(widget.name);
    final summary = info?.summary ?? '';
    final asksApproval = info?.requiresConfirmation ?? false;
    final reduceMotion = MediaQuery.of(context).disableAnimations;

    final chip = Container(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 4),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        borderRadius: BorderRadius.circular(AuraRadius.pill),
        border: Border.all(color: widget.settled ? palette.border : palette.brand),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 14, color: widget.settled ? palette.textSecondary : palette.brandOnSurfaceText),
          const SizedBox(width: 4),
          Text(label, style: TextStyle(fontSize: 12, color: widget.settled ? palette.textSecondary : palette.textPrimary)),
          if (asksApproval) ...[
            const SizedBox(width: 4),
            Icon(Icons.verified_user_outlined, size: 12, color: palette.textSecondary),
          ],
        ],
      ),
    );

    final described = summary.isEmpty && !asksApproval
        ? chip
        : Tooltip(
            message: [
              if (summary.isNotEmpty) summary,
              if (asksApproval) context.l10n.chatToolAsksApproval,
            ].join('\n'),
            child: chip,
          );

    if (widget.settled || reduceMotion) return described;

    return AnimatedBuilder(
      animation: _controller,
      builder: (context, child) => Opacity(opacity: 0.6 + (_controller.value * 0.4), child: child),
      child: described,
    );
  }
}
