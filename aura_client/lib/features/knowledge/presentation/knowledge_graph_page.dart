import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/knowledge/knowledge_graph_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The search the graph page is showing; empty lists the most-mentioned entities.
class KnowledgeGraphQuery extends Notifier<String> {
  @override
  String build() => '';

  void set(String value) => state = value;
}

final knowledgeGraphQueryProvider =
    NotifierProvider.autoDispose<KnowledgeGraphQuery, String>(KnowledgeGraphQuery.new);

final knowledgeGraphProvider = FutureProvider.autoDispose<KnowledgeGraph>((ref) {
  return ref.read(knowledgeGraphClientProvider).graph(query: ref.watch(knowledgeGraphQueryProvider));
});

final knowledgeEntityProvider = FutureProvider.autoDispose.family<KnowledgeEntityDetail, String>((ref, key) {
  return ref.read(knowledgeGraphClientProvider).entity(key);
});

/// What AURA has learned from the person's own documents: entities (people, places, products...)
/// and how they relate. Read-only; a deployment with the graph off says so instead of looking empty.
class KnowledgeGraphPage extends ConsumerStatefulWidget {
  const KnowledgeGraphPage({super.key});

  @override
  ConsumerState<KnowledgeGraphPage> createState() => _KnowledgeGraphPageState();
}

class _KnowledgeGraphPageState extends ConsumerState<KnowledgeGraphPage> {
  final _search = TextEditingController();

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final graph = ref.watch(knowledgeGraphProvider);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(l10n.knowledgeGraphTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      body: ListView(
        padding: const EdgeInsets.all(AuraSpacing.lg),
        children: [
          AuraTextField(
            controller: _search,
            hintText: l10n.knowledgeGraphSearchHint,
            prefixIcon: Icons.search,
            textInputAction: TextInputAction.search,
            onSubmitted: (value) => ref.read(knowledgeGraphQueryProvider.notifier).set(value.trim()),
          ),
          const SizedBox(height: AuraSpacing.lg),
          graph.when(
            loading: () => const AuraSkeleton(height: 120),
            error: (_, _) => AuraEmptyState(
              icon: Icons.cloud_off_outlined,
              title: l10n.knowledgeGraphLoadFailed,
              actionLabel: l10n.retry,
              onAction: () => ref.invalidate(knowledgeGraphProvider),
            ),
            data: (data) {
              if (!data.enabled) {
                return AuraEmptyState(
                  icon: Icons.hub_outlined,
                  title: l10n.knowledgeGraphOffTitle,
                  message: l10n.knowledgeGraphOffMessage,
                );
              }
              if (data.entities.isEmpty) {
                return AuraEmptyState(
                  icon: Icons.hub_outlined,
                  title: l10n.knowledgeGraphEmptyTitle,
                  message: l10n.knowledgeGraphEmptyMessage,
                );
              }
              final names = {for (final e in data.entities) e.key: e.name};
              return Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  for (final entity in data.entities)
                    AuraListTile(
                      icon: Icons.circle_outlined,
                      title: entity.name,
                      subtitle: _subtitle(l10n, entity, data.relations, names),
                      onTap: () => _openEntity(context, entity),
                    ),
                ],
              );
            },
          ),
        ],
      ),
    );
  }

  static String _subtitle(
    AppLocalizations l10n,
    KnowledgeEntity entity,
    List<KnowledgeRelation> relations,
    Map<String, String> names,
  ) {
    final links = relations.where((r) => r.subject == entity.key || r.object == entity.key).length;
    final parts = [
      if (entity.type.isNotEmpty) entity.type,
      l10n.knowledgeGraphMentions(entity.mentionCount),
      if (links > 0) l10n.knowledgeGraphLinks(links),
    ];
    return parts.join(' · ');
  }

  void _openEntity(BuildContext context, KnowledgeEntity entity) {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (_) => _EntitySheet(entity: entity),
    );
  }
}

class _EntitySheet extends ConsumerWidget {
  const _EntitySheet({required this.entity});

  final KnowledgeEntity entity;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final detail = ref.watch(knowledgeEntityProvider(entity.key));
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.of(context).size.height * 0.7),
        child: ListView(
          shrinkWrap: true,
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
          children: [
            Text(entity.name, style: Theme.of(context).textTheme.titleLarge),
            if (entity.type.isNotEmpty) Text(entity.type, style: Theme.of(context).textTheme.bodySmall),
            if (entity.aliases.isNotEmpty) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.knowledgeGraphAliases(entity.aliases.join(', ')), style: Theme.of(context).textTheme.bodySmall),
            ],
            const SizedBox(height: AuraSpacing.lg),
            detail.when(
              loading: () => const AuraSkeleton(height: 80),
              error: (_, _) => Text(l10n.knowledgeGraphLoadFailed),
              data: (d) {
                final names = {entity.key: entity.name, for (final n in d.neighbours) n.key: n.name};
                String name(String key) => names[key] ?? key;
                return Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(l10n.knowledgeGraphSources(d.provenanceCount), style: Theme.of(context).textTheme.bodySmall),
                    const SizedBox(height: AuraSpacing.md),
                    if (d.relations.isEmpty)
                      Text(l10n.knowledgeGraphNoRelations)
                    else
                      for (final r in d.relations)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
                          child: Text(_relationLine(r, name)),
                        ),
                  ],
                );
              },
            ),
          ],
        ),
      ),
    );
  }
}

/// "Ada  —  wrote  →  Analytical Engine". Data only, so there is no sentence to translate.
String _relationLine(KnowledgeRelation r, String Function(String key) name) =>
    '${name(r.subject)}  —  ${r.predicate}  →  ${name(r.object)}';
