import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Settings > Tools (UX-TL-03): what AURA can use for the signed-in person here, grouped by
/// category, and where it asks first. The list is the server's, already cut to what this account,
/// plan and deployment allow.
class ToolsPage extends ConsumerWidget {
  const ToolsPage({super.key, this.embedded = false});

  /// True inside a hub's tab (Plan or Library), whose own app bar names the page: no app bar here.
  final bool embedded;

  /// The server's categories, in its order. Anything else is listed last, as "Other".
  static const _categories = [
    'utility',
    'knowledge',
    'memory',
    'productivity',
    'communication',
    'development',
    'data',
    'media',
    'system',
  ];

  static String _categoryName(AppLocalizations l10n, String category) => switch (category) {
        'utility' => l10n.toolCategoryUtility,
        'knowledge' => l10n.toolCategoryKnowledge,
        'memory' => l10n.toolCategoryMemory,
        'productivity' => l10n.toolCategoryProductivity,
        'communication' => l10n.toolCategoryCommunication,
        'development' => l10n.toolCategoryDevelopment,
        'data' => l10n.toolCategoryData,
        'media' => l10n.toolCategoryMedia,
        'system' => l10n.toolCategorySystem,
        _ => l10n.toolCategoryOther,
      };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: embedded ? null : AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.toolsTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      body: ref.watch(toolListProvider).when(
            skipLoadingOnRefresh: false,
            loading: () => const Center(child: CircularProgressIndicator()),
            error: (_, _) => AuraEmptyState(
              icon: Icons.cloud_off_outlined,
              title: l10n.toolsLoadFailed,
              actionLabel: l10n.toolsRetry,
              onAction: () => ref.invalidate(toolListProvider),
              tone: AuraStateTone.error,
            ),
            data: (tools) => _list(context, tools),
          ),
    );
  }

  Widget _list(BuildContext context, List<ToolInfo> tools) {
    final l10n = context.l10n;
    final groups = <String, List<ToolInfo>>{};
    for (final tool in tools.where((t) => t.available)) {
      final category = _categories.contains(tool.category) ? tool.category : '';
      groups.putIfAbsent(category, () => []).add(tool);
    }
    if (groups.isEmpty) {
      return AuraEmptyState(
        icon: Icons.build_outlined,
        title: l10n.toolsEmptyTitle,
        message: l10n.toolsEmptyMessage,
      );
    }
    return ListView(
      padding: const EdgeInsets.all(AuraSpacing.lg),
      children: [
        for (final category in [..._categories, '']) ...[
          if (groups[category] case final group?) ...[
            AuraSectionLabel(_categoryName(l10n, category)),
            AuraCard(
              padding: EdgeInsets.zero,
              child: Column(
                children: [
                  for (final (i, tool) in (group..sort((a, b) => a.name.compareTo(b.name))).indexed) ...[
                    if (i > 0) const Divider(height: 1),
                    _ToolRow(tool: tool, key: ValueKey('tool-row-${tool.name}')),
                  ],
                ],
              ),
            ),
            const SizedBox(height: AuraSpacing.xl),
          ],
        ],
      ],
    );
  }
}

class _ToolRow extends StatelessWidget {
  const _ToolRow({super.key, required this.tool});

  final ToolInfo tool;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final mark = switch (tool.approval) {
      'always' => (Icons.verified_user_outlined, l10n.toolsAsksBeforeRunning),
      'untrusted_content' => (Icons.gpp_maybe_outlined, l10n.toolsAsksOnOutsideContent),
      _ => null,
    };
    return MergeSemantics(
      child: Padding(
        padding: const EdgeInsets.all(AuraSpacing.md),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(tool.label, style: text.bodyLarge?.copyWith(color: palette.textPrimary)),
            if (tool.summary.isNotEmpty) ...[
              const SizedBox(height: 2),
              Text(tool.summary, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
            ],
            if (mark != null) ...[
              const SizedBox(height: AuraSpacing.xs),
              Row(
                children: [
                  Icon(mark.$1, size: 14, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.xs),
                  Expanded(child: Text(mark.$2, style: text.bodySmall?.copyWith(color: palette.textPrimary))),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}
