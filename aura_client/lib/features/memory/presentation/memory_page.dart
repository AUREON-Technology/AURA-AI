import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'memory_save_feedback.dart';
import 'memory_view_model.dart';

class MemoryPage extends ConsumerWidget {
  const MemoryPage({super.key, this.embedded = false});

  /// True inside a hub's tab (Plan or Library), whose own app bar names the page: no app bar here.
  final bool embedded;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // A queued save the server later refused in the background (F22).
    ref.listen(memorySaveRefusalsProvider, (_, next) {
      if (next.isEmpty) return;
      for (final fact in ref.read(memorySaveRefusalsProvider.notifier).take()) {
        AuraSnackbar.show(context,
            message: context.l10n.memorySaveRefused(fact), kind: AuraSnackbarKind.error);
      }
    });
    final state = ref.watch(memoryViewModelProvider);
    // One waiting out its Undo is already gone from the list.
    final leaving = ref.watch(undoableDeletesProvider);
    final visible = [for (final m in state.visible) if (!leaving.contains(memoryUndoKey(m.id))) m];
    final palette = AuraPalette.of(context);

    return Scaffold(
      backgroundColor: palette.background,
      appBar: embedded ? null : AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(context.l10n.memoryTitle, style: Theme.of(context).textTheme.headlineMedium),
        actions: [
          IconButton(
            tooltip: context.l10n.commonRefresh,
            onPressed: () => ref.read(memoryViewModelProvider.notifier).refresh(),
            icon: const Icon(Icons.refresh),
          ),
        ],
      ),
      // The tooltip is also the button's accessible name: without it a screen reader said only
      // "button" (MOB-3).
      floatingActionButton: FloatingActionButton(
        key: const Key('memory-add'),
        heroTag: 'add_memory',
        tooltip: context.l10n.memoryAddTooltip,
        onPressed: () => _showAdd(context, ref),
        child: const Icon(Icons.add),
      ),
      body: Column(
        children: [
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
            child: Row(
              children: [
                Padding(
                  padding: const EdgeInsetsDirectional.only(end: AuraSpacing.sm),
                  child: FilterChip(
                    label: Text(context.l10n.memoryFilterAll),
                    selected: state.kindFilter == null,
                    onSelected: (_) =>
                        ref.read(memoryViewModelProvider.notifier).setFilter(null),
                  ),
                ),
                for (final kind in kMemoryKinds)
                  Padding(
                    padding: const EdgeInsetsDirectional.only(end: AuraSpacing.sm),
                    child: FilterChip(
                      label: Text(memoryKindLabel(context.l10n, kind)),
                      selected: state.kindFilter == kind,
                      onSelected: (_) =>
                          ref.read(memoryViewModelProvider.notifier).setFilter(kind),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(height: AuraSpacing.md),
          // Above the list when there is one, so a failed refresh is said
          // even while older memories are still on screen.
          if (!state.loading && state.error != null && visible.isNotEmpty)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
              child: AuraFailureView(
                failure: AuraFailure.from(state.error),
                showDetail: false,
                compact: true,
                onRetry: () => ref.read(memoryViewModelProvider.notifier).refresh(),
              ),
            ),
          Expanded(
            child: state.loading
                ? const Center(child: CircularProgressIndicator())
                : state.error != null && visible.isEmpty
                    ? AuraFailureView(
                        failure: AuraFailure.from(state.error),
                        showDetail: false,
                        onRetry: () => ref.read(memoryViewModelProvider.notifier).refresh(),
                      )
                    : visible.isEmpty
                    ? AuraEmptyState(
                        icon: Icons.psychology_outlined,
                        title: context.l10n.memoryEmptyTitle,
                        message: context.l10n.memoryEmptyMessage,
                      )
                    : ListView.separated(
                        padding: const EdgeInsets.fromLTRB(
                          AuraSpacing.lg,
                          0,
                          AuraSpacing.lg,
                          88,
                        ),
                        itemCount: visible.length,
                        separatorBuilder: (_, _) =>
                            const SizedBox(height: AuraSpacing.sm),
                        itemBuilder: (context, index) {
                          final item = visible[index];
                          return AuraCard(
                            child: ListTile(
                              contentPadding: EdgeInsets.zero,
                              title: Text(item.content),
                              subtitle: Text(
                                [
                                  memoryKindLabel(context.l10n, item.kind),
                                  if (item.subject != null && item.subject!.isNotEmpty)
                                    item.subject,
                                ].join(' · '),
                              ),
                              trailing: IconButton(
                                tooltip: context.l10n.commonDelete,
                                icon: const Icon(Icons.delete_outline),
                                onPressed: () => _remove(context, ref, item.id),
                              ),
                            ),
                          );
                        },
                      ),
          ),
        ],
      ),
    );
  }

  /// Hidden at once and forgotten when the Undo window closes, as a task or a chat is (F-34): one
  /// tap used to forget it for good. How it went is said then, where it did not simply work.
  void _remove(BuildContext context, WidgetRef ref, String id) {
    final memory = ref.read(memoryViewModelProvider.notifier);
    final l10n = context.l10n;
    final messenger = ScaffoldMessenger.of(context);
    final palette = AuraPalette.of(context);
    deleteWithUndo(
      context,
      ref,
      key: memoryUndoKey(id),
      message: l10n.memoryForgotten,
      commit: () async {
        try {
          if (await memory.remove(id)) return;
          AuraSnackbar.showOn(messenger, palette: palette, message: l10n.memoryForgottenLocally);
        } catch (e) {
          AuraSnackbar.showOn(
            messenger,
            palette: palette,
            message: l10n.memoryForgetFailed(AuraFailure.from(e).message),
            kind: AuraSnackbarKind.error,
          );
        }
      },
    );
  }

  Future<void> _showAdd(BuildContext context, WidgetRef ref) async {
    final content = TextEditingController();
    final subject = TextEditingController();
    var kind = 'semantic';
    await AuraDialog.show<void>(
      context: context,
      title: context.l10n.memoryAddTitle,
      confirmLabel: context.l10n.commonSave,
      cancelLabel: context.l10n.cancel,
      onConfirm: () async {
        final text = content.text.trim();
        if (text.isEmpty) return;
        final outcome = await ref.read(memoryViewModelProvider.notifier).add(
              content: text,
              kind: kind,
              subject: subject.text.trim().isEmpty ? null : subject.text.trim(),
            );
        if (!context.mounted) return;
        Navigator.of(context).pop();
        showMemorySaveOutcome(context, outcome, text);
      },
      child: StatefulBuilder(
        builder: (context, setState) {
          return Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              AuraTextField(controller: content, label: context.l10n.memoryFactLabel, maxLines: 3),
              const SizedBox(height: AuraSpacing.md),
              AuraTextField(controller: subject, label: context.l10n.memorySubjectLabel),
              const SizedBox(height: AuraSpacing.md),
              DropdownButtonFormField<String>(
                initialValue: kind,
                items: [
                  for (final value in kMemoryKinds)
                    DropdownMenuItem(value: value, child: Text(memoryKindLabel(context.l10n, value))),
                ],
                onChanged: (value) {
                  if (value != null) setState(() => kind = value);
                },
                decoration: InputDecoration(labelText: context.l10n.memoryKindField),
              ),
            ],
          );
        },
      ),
    );
    content.dispose();
    subject.dispose();
  }
}

/// A memory kind (a backend identifier such as `semantic`) in the language on screen; an
/// unknown kind is shown as sent.
String memoryKindLabel(AppLocalizations l10n, String kind) {
  switch (kind) {
    case 'working':
      return l10n.memoryKindWorking;
    case 'episodic':
      return l10n.memoryKindEpisodic;
    case 'semantic':
      return l10n.memoryKindSemantic;
    case 'entity':
      return l10n.memoryKindEntity;
    case 'procedural':
      return l10n.memoryKindProcedural;
    case 'reflection':
      return l10n.memoryKindReflection;
    default:
      return kind;
  }
}
