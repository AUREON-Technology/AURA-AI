import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_preferences_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_preferences_page.dart' show PendingLessonsCard;
import 'package:aura_client/features/memory/presentation/memory_save_feedback.dart';
import 'package:aura_client/features/memory/presentation/memory_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'settings_groups.dart';
import 'settings_rows.dart';

/// Settings > Personalization (simpler app, step 4): the lasting memory switch, what AURA remembers
/// in plain sentences to edit or remove, the lessons a build learned that wait for a yes, and the
/// skills. It takes the place of Library's Memory and Skills tabs.
class PersonalizationPage extends ConsumerStatefulWidget {
  const PersonalizationPage({super.key});

  @override
  ConsumerState<PersonalizationPage> createState() => _PersonalizationPageState();
}

class _PersonalizationPageState extends ConsumerState<PersonalizationPage> {
  /// How many memories show before "Show all": the switch, Skills and Clear stay within reach.
  static const _short = 8;

  bool _all = false;
  bool _clearing = false;

  /// Hidden at once and forgotten when the Undo window closes, as a task or a chat is (F-34). How it
  /// went is said then, where it did not simply work.
  void _remove(String id) {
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

  /// Adds a memory, or with [item] replaces its words.
  Future<void> _write({MemoryItem? item}) async {
    final l10n = context.l10n;
    final text = await showDialog<String>(
      context: context,
      useRootNavigator: true,
      builder: (_) => _MemoryDialog(initial: item?.content ?? ''),
    );
    if (text == null || text.isEmpty || text == item?.content || !mounted) return;
    try {
      final outcome = await ref.read(memoryViewModelProvider.notifier).write(text, replacing: item);
      if (mounted) showMemorySaveOutcome(context, outcome, text);
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: l10n.memoryForgetFailed(AuraFailure.from(e).message), kind: AuraSnackbarKind.error);
      }
    }
  }

  Future<void> _clear() async {
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.personalizationClearTitle,
      confirmLabel: l10n.personalizationClear,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      // showDialog pushes onto the root navigator; this page sits under a ShellRoute.
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(l10n.personalizationClearBody, style: Theme.of(context).textTheme.bodyMedium),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _clearing = true);
    try {
      final done = await ref.read(memoryViewModelProvider.notifier).clear();
      if (mounted) {
        AuraSnackbar.show(
          context,
          message: done ? l10n.personalizationCleared : l10n.personalizationClearedLater,
          kind: done ? AuraSnackbarKind.success : AuraSnackbarKind.info,
        );
      }
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: l10n.memoryForgetFailed(AuraFailure.from(e).message), kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _clearing = false);
    }
  }

  Widget _memoryRow(MemoryItem item) {
    final l10n = context.l10n;
    return Material(
      type: MaterialType.transparency,
      child: ListTile(
        key: Key('memory-${item.id}'),
        title: Text(item.content, style: Theme.of(context).textTheme.bodyMedium),
        trailing: PopupMenuButton<bool>(
          key: Key('memory-menu-${item.id}'),
          tooltip: l10n.personalizationMore,
          icon: const Icon(Icons.more_horiz),
          onSelected: (edit) => edit ? unawaited(_write(item: item)) : _remove(item.id),
          itemBuilder: (_) => [
            PopupMenuItem(value: true, child: Text(l10n.personalizationEdit)),
            PopupMenuItem(value: false, child: Text(l10n.personalizationRemove)),
          ],
        ),
      ),
    );
  }

  List<Widget> _memories(MemoryUiState state, List<MemoryItem> visible) {
    final l10n = context.l10n;
    final add = AuraListTile(
      key: const Key('memory-add'),
      icon: Icons.add,
      title: l10n.personalizationAdd,
      trailing: const SizedBox.shrink(),
      onTap: () => unawaited(_write()),
    );
    if (state.loading && visible.isEmpty) return const [SizedBox(height: 200, child: AuraSkeletonList(key: Key('memory-loading'), rows: 3))];
    final failure = state.error == null
        ? null
        : AuraFailureView(
            failure: AuraFailure.from(state.error),
            showDetail: false,
            compact: visible.isNotEmpty,
            onRetry: () => ref.read(memoryViewModelProvider.notifier).refresh(),
          );
    final shown = _all ? visible : visible.take(_short).toList();
    return [
      // Said above the list when there is one: the rows are what this device last had.
      ?failure,
      settingsCard([
        if (visible.isEmpty && failure == null)
          Padding(
            key: const Key('memory-empty'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            child: Align(
              alignment: AlignmentDirectional.centerStart,
              child: Text(l10n.personalizationEmpty, style: Theme.of(context).textTheme.bodyMedium),
            ),
          ),
        for (final item in shown) _memoryRow(item),
        if (shown.length < visible.length)
          AuraListTile(
            key: const Key('memory-show-all'),
            icon: Icons.expand_more,
            title: l10n.personalizationShowAll(visible.length),
            trailing: const SizedBox.shrink(),
            onTap: () => setState(() => _all = true),
          ),
        add,
      ]),
    ];
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    // A queued save the server later refused in the background (F22).
    ref.listen(memorySaveRefusalsProvider, (_, next) {
      if (next.isEmpty) return;
      for (final fact in ref.read(memorySaveRefusalsProvider.notifier).take()) {
        AuraSnackbar.show(context, message: l10n.memorySaveRefused(fact), kind: AuraSnackbarKind.error);
      }
    });
    final state = ref.watch(memoryViewModelProvider);
    // One waiting out its Undo is already gone from the list.
    final leaving = ref.watch(undoableDeletesProvider);
    final visible = [for (final m in state.items) if (!leaving.contains(memoryUndoKey(m.id))) m];
    final waiting = ref.watch(skillProposalsProvider).value?.length ?? 0;
    final lessons = ref.watch(pendingLessonsProvider).value ?? const [];
    return AuraListTileStyle(
      child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          title: Text(l10n.settingsPersonalizationTitle, style: Theme.of(context).textTheme.headlineMedium),
        ),
        body: AuraReadableWidth(
          enabled: true,
          maxWidth: 720,
          child: RefreshIndicator(
            onRefresh: () => ref.read(memoryViewModelProvider.notifier).refresh(),
            child: ListView(
              key: ValueKey('settings-group-page-${SettingsGroup.personalization.name}'),
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: [
                AuraCard(
                  padding: EdgeInsets.zero,
                  child: Material(
                    type: MaterialType.transparency,
                    child: SwitchListTile(
                      key: const Key('use-memory'),
                      title: Text(l10n.personalizationUseMemory),
                      subtitle: Text(l10n.personalizationUseMemoryHint),
                      value: ref.watch(useMemoryProvider).value ?? true,
                      onChanged: (on) => unawaited(ref.read(useMemoryProvider.notifier).set(on)),
                    ),
                  ),
                ),
                const SizedBox(height: AuraSpacing.xl),
                AuraSectionLabel(l10n.personalizationRemembers),
                ..._memories(state, visible),
                // What a build learned is used only after a yes; nothing to show without one waiting.
                if (lessons.isNotEmpty) ...[
                  const SizedBox(height: AuraSpacing.lg),
                  const PendingLessonsCard(),
                ],
                const SizedBox(height: AuraSpacing.xl),
                AuraSectionLabel(l10n.skillsTitle),
                settingsCard([
                  AuraListTile(
                    key: const Key('skills-tile'),
                    icon: Icons.auto_awesome_outlined,
                    title: l10n.personalizationSkills,
                    subtitle: waiting > 0 ? l10n.personalizationSkillsWaiting(waiting) : null,
                    onTap: () => unawaited(context.push('/skills')),
                  ),
                ]),
                if (visible.isNotEmpty) ...[
                  const SizedBox(height: AuraSpacing.xl),
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: TextButton(
                      key: const Key('memory-clear'),
                      style: TextButton.styleFrom(foregroundColor: palette.danger),
                      onPressed: _clearing ? null : _clear,
                      child: _clearing
                          ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
                          : Text(l10n.personalizationClear),
                    ),
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Owns its controller, so the field outlives the dialog's closing animation.
class _MemoryDialog extends StatefulWidget {
  const _MemoryDialog({required this.initial});

  final String initial;

  @override
  State<_MemoryDialog> createState() => _MemoryDialogState();
}

class _MemoryDialogState extends State<_MemoryDialog> {
  late final _text = TextEditingController(text: widget.initial);

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return AuraDialog(
      title: widget.initial.isEmpty ? l10n.memoryAddTitle : l10n.personalizationEditTitle,
      confirmLabel: l10n.commonSave,
      cancelLabel: l10n.cancel,
      onConfirm: () => Navigator.of(context).pop(_text.text.trim()),
      child: AuraTextField(
        key: const Key('memory-text'),
        controller: _text,
        hintText: l10n.personalizationAddHint,
        maxLines: 3,
      ),
    );
  }
}
