import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'knowledge_view_model.dart';

/// Looks for a passage inside the person's documents, as AURA does before it answers.
Future<void> showPassageSearchSheet(BuildContext context) => showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      constraints: const BoxConstraints(maxWidth: 560),
      builder: (_) => const PassageSearchSheet(),
    );

class PassageSearchSheet extends ConsumerStatefulWidget {
  const PassageSearchSheet({super.key});

  @override
  ConsumerState<PassageSearchSheet> createState() => _PassageSearchSheetState();
}

class _PassageSearchSheetState extends ConsumerState<PassageSearchSheet> {
  final _query = TextEditingController();
  bool _searching = false;

  /// Whether this sheet has searched: an answer left by an earlier one is not shown.
  bool _searched = false;

  @override
  void dispose() {
    _query.dispose();
    super.dispose();
  }

  Future<void> _search() async {
    final query = _query.text.trim();
    if (query.isEmpty || _searching) return;
    setState(() => _searching = true);
    await ref.read(knowledgeViewModelProvider.notifier).search(query);
    if (!mounted) return;
    setState(() {
      _searching = false;
      _searched = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final found = _searched ? ref.watch(knowledgeViewModelProvider).search : null;
    final style = Theme.of(context).textTheme;
    return SafeArea(
      child: ConstrainedBox(
        constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(context).height * 0.85),
        child: ListView(
          key: const ValueKey('passage-search-sheet'),
          shrinkWrap: true,
          padding: EdgeInsets.fromLTRB(
              AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg + MediaQuery.viewInsetsOf(context).bottom),
          children: [
            Text(l10n.libraryFindPassage, style: style.titleMedium),
            const SizedBox(height: AuraSpacing.lg),
            AuraTextField(
              key: const ValueKey('passage-search-field'),
              controller: _query,
              label: l10n.knowledgeSearchLabel,
              autofocus: true,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _search(),
            ),
            const SizedBox(height: AuraSpacing.md),
            AuraButton(
              key: const ValueKey('passage-search-go'),
              label: l10n.commonSearch,
              expand: true,
              loading: _searching,
              onPressed: _searching ? null : _search,
            ),
            if (found != null) ...[
              const SizedBox(height: AuraSpacing.lg),
              if (found.failure != null)
                Text(
                  found.failure!,
                  key: const ValueKey('knowledge-search-failed'),
                  style: TextStyle(color: AuraPalette.of(context).danger),
                )
              else if (found.searchedButEmpty || found.results.isEmpty)
                Text(l10n.knowledgeSearchEmpty)
              else
                for (final hit in found.results)
                  Padding(
                    padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                    child: Text((hit['citation'] ?? hit['content'] ?? '').toString(), style: style.bodyMedium),
                  ),
            ],
          ],
        ),
      ),
    );
  }
}
