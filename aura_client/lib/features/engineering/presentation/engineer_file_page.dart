// The file view (phone spec 6.4): one file a session changed, with its Changes (diff, copy, counts)
// and Full file tabs, Ask Aura about it, and Undo where the server offers it (cloud sessions only).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/engineer/engineer_workspaces.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_file_view.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/engineer_file_repository.dart';
import '../data/engineer_run_repository.dart' show RunDiff;
import 'changed_file_tree.dart';
import 'cloud_session_page.dart' show CloudSessionStart;
import 'engineer_changes_view.dart';
import 'engineer_composer.dart';
import 'engineer_remote_session_page.dart' show RemoteSessionStart;

String _baseName(String path) {
  final parts = path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();
  return parts.isEmpty ? path : parts.last;
}

/// Between the folder and the counts under the file name: punctuation, not words.
const _separator = ' · ';

/// The folder the file is in, with a trailing slash (`src/api/`), or empty at the top level.
String _folderOf(String path) {
  final parts = path.split(RegExp(r'[\\/]+')).where((p) => p.isNotEmpty).toList();
  if (parts.length < 2) return '';
  return '${parts.sublist(0, parts.length - 1).join('/')}/';
}

/// Changes and Full file as two segments in a rounded track, the open one filled.
class _SegmentedTabs extends StatelessWidget {
  const _SegmentedTabs({required this.labels});

  final List<String> labels;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme.labelLarge;
    return Container(
      height: 44,
      padding: const EdgeInsets.all(AuraSpacing.xs),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: TabBar(
        key: const Key('engineer-file-tabs'),
        dividerColor: Colors.transparent,
        indicatorSize: TabBarIndicatorSize.tab,
        indicator: BoxDecoration(
          color: palette.brandFill.withValues(alpha: 0.22),
          borderRadius: BorderRadius.circular(AuraRadius.sm),
        ),
        labelColor: palette.textPrimary,
        unselectedLabelColor: palette.textSecondary,
        labelStyle: text?.copyWith(fontWeight: FontWeight.w600),
        unselectedLabelStyle: text,
        splashBorderRadius: BorderRadius.circular(AuraRadius.sm),
        tabs: [for (final l in labels) Tab(height: 36, text: l)],
      ),
    );
  }
}

/// "Ask Aura about this change…": the session's pill message box at the foot of the file view. An
/// empty box sends nothing; a sent question leaves the box empty.
class _AskAuraComposer extends StatefulWidget {
  const _AskAuraComposer({required this.onAsk});

  final ValueChanged<String> onAsk;

  @override
  State<_AskAuraComposer> createState() => _AskAuraComposerState();
}

class _AskAuraComposerState extends State<_AskAuraComposer> {
  final _controller = TextEditingController();

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  void _send() {
    final question = _controller.text.trim();
    if (question.isEmpty) return;
    _controller.clear();
    widget.onAsk(question);
  }

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<TextEditingValue>(
      valueListenable: _controller,
      builder: (context, value, _) => EngineerComposer(
        key: const Key('engineer-file-ask'),
        controller: _controller,
        hintText: context.l10n.engineerFileAsk,
        fieldKey: const Key('engineer-file-ask-field'),
        sendKey: const Key('engineer-file-ask-send'),
        maxLines: 4,
        textInputAction: TextInputAction.send,
        onSubmitted: (_) => _send(),
        onSend: value.text.trim().isEmpty ? null : _send,
        safeArea: false,
      ),
    );
  }
}

class EngineerFilePage extends ConsumerWidget {
  const EngineerFilePage({super.key, required this.target});

  final EngineerFileTarget target;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(engineerFileProvider(target));
    final file = async.value;
    final added = file?.added ?? target.added;
    final removed = file?.removed ?? target.removed;
    final counts = added == null
        ? ''
        : removed == null
            ? l10n.engineerChangeCountsUnknown(added)
            : l10n.engineerChangeCounts(added, removed);

    final name = _baseName(target.path);
    final folder = _folderOf(target.path);
    final subtitleStyle = Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary);

    return DefaultTabController(
      length: 2,
      child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: palette.background,
          centerTitle: true,
          title: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                name,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                key: const Key('engineer-file-name'),
                style: AuraTypography.code(palette, fontSize: 15).copyWith(fontWeight: FontWeight.w600),
              ),
              if (folder.isNotEmpty || counts.isNotEmpty)
                Row(
                  key: const Key('engineer-file-subtitle'),
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (folder.isNotEmpty)
                      Flexible(
                        // A path reads left to right whatever the app language.
                        child: LtrContent(
                          child: Text(
                            folder,
                            key: const Key('engineer-file-folder'),
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: subtitleStyle,
                          ),
                        ),
                      ),
                    if (folder.isNotEmpty && counts.isNotEmpty) Text(_separator, style: subtitleStyle),
                    if (counts.isNotEmpty)
                      Flexible(
                        child: Text(
                          counts,
                          key: const Key('change-counts'),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: subtitleStyle,
                        ),
                      ),
                  ],
                ),
            ],
          ),
          actions: [
            Builder(
              // Copies what the open tab shows: the diff, or the whole file where there is one.
              builder: (context) => IconButton(
                key: const Key('copy-diff'),
                tooltip: l10n.engineerChangesCopy,
                icon: const Icon(Icons.copy_outlined, size: 20),
                onPressed: file == null
                    ? null
                    : () {
                        final full = DefaultTabController.of(context).index == 1 && file.content != null;
                        unawaited(Clipboard.setData(ClipboardData(text: full ? file.content! : file.diff)));
                        AuraSnackbar.show(context, message: l10n.commonCopied, kind: AuraSnackbarKind.success);
                      },
              ),
            ),
          ],
          bottom: PreferredSize(
            preferredSize: const Size.fromHeight(52),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.sm),
              child: _SegmentedTabs(labels: [l10n.engineerFileTabChanges, l10n.engineerFileTabFull]),
            ),
          ),
        ),
        body: Column(
          children: [
            Expanded(
              child: AuraReadableWidth(
                child: TabBarView(
                  children: [
                    ListView(
                      key: const Key('engineer-file-changes-tab'),
                      padding: const EdgeInsets.symmetric(vertical: AuraSpacing.md),
                      children: [
                        EngineerChangesBody(
                          fileView: true,
                          counts: counts,
                          diff: async.whenData((f) => RunDiff(path: f.path, diff: f.diff, truncated: f.truncated)),
                          onRetry: () => ref.invalidate(engineerFileProvider(target)),
                          showBasis: target.source == EngineerFileSource.run,
                        ),
                      ],
                    ),
                    ListView(
                      key: const Key('engineer-file-full-tab'),
                      padding: const EdgeInsets.all(AuraSpacing.lg),
                      children: [_fullFile(context, ref, async)],
                    ),
                  ],
                ),
              ),
            ),
            _actions(context, ref, file),
          ],
        ),
      ),
    );
  }

  /// The whole file where the source keeps it; where it does not, in words why, never blank.
  Widget _fullFile(BuildContext context, WidgetRef ref, AsyncValue<EngineerFile> async) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    Widget words(String text, Key key) => Text(text, key: key, style: TextStyle(color: palette.textSecondary));
    return async.when(
      loading: () => const Padding(padding: EdgeInsets.all(AuraSpacing.md), child: LinearProgressIndicator()),
      error: (e, _) => isSecretFileRefusal(e)
          ? words(l10n.engineerChangesSecret, const Key('full-secret'))
          : AuraFailureView(
              failure: AuraFailure.from(e),
              compact: true,
              onRetry: () => ref.invalidate(engineerFileProvider(target)),
            ),
      data: (file) {
        final content = file.content;
        if (content != null) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              SandboxFileView(path: file.path, content: content, maxLines: 600),
              if (file.truncated)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.xs),
                  child: Text(l10n.engineerFileFullCut, key: const Key('full-cut'), style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.warning)),
                ),
            ],
          );
        }
        if (file.saved && file.withheld == null) {
          return words(l10n.engineerFileFullSaved, const Key('full-saved'));
        }
        if (file.workspaceState != null && file.workspaceState != 'ready' && !file.saved) {
          return words(l10n.engineerFileFullAsleep, const Key('full-asleep'));
        }
        final reason = switch (file.withheld) {
          'binary' => l10n.engineerFileWithheldBinary,
          'symlink' => l10n.engineerFileWithheldSymlink,
          'too_large' => l10n.engineerFileWithheldTooLarge,
          'deleted' => l10n.engineerFileWithheldDeleted,
          _ => null,
        };
        if (reason != null) return words(reason, const Key('full-withheld'));
        // A recorded run never keeps the file; an IDE that did not send it says so differently.
        return words(
          target.source == EngineerFileSource.run ? l10n.engineerFileFullLocal : l10n.engineerFileFullNone,
          const Key('full-none'),
        );
      },
    );
  }

  Widget _actions(BuildContext context, WidgetRef ref, EngineerFile? file) {
    final l10n = context.l10n;
    final session = target.sessionId;
    final canUndo = target.source == EngineerFileSource.cloud && (file?.undoable ?? false);
    if (session == null && !canUndo) return const SizedBox.shrink();
    return SafeArea(
      top: false,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (canUndo)
            Padding(
              padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, 0),
              child: AuraButton(
                key: const Key('engineer-file-undo'),
                label: l10n.engineerFileUndoAction,
                icon: Icons.undo,
                expand: true,
                variant: AuraButtonVariant.destructive,
                onPressed: () => unawaited(_undo(context, ref, session!)),
              ),
            ),
          if (session != null)
            _AskAuraComposer(onAsk: (question) => _ask(context, session, question))
          else
            const SizedBox(height: AuraSpacing.md),
        ],
      ),
    );
  }

  /// Back to the session, sending the question there with the file named, through the session
  /// page's own send path (a refusal there leaves the question in its message box).
  void _ask(BuildContext context, String session, String question) {
    final message = '${context.l10n.engineerFileAskMessage(target.path)}$question';
    if (target.source == EngineerFileSource.cloud) {
      unawaited(context.push('/engineer-cloud-session/${Uri.encodeComponent(session)}',
          extra: CloudSessionStart(message: message, send: true)));
    } else {
      unawaited(context.push('/engineer-remote-session/${Uri.encodeComponent(session)}',
          extra: RemoteSessionStart(message: message, send: true)));
    }
  }

  Future<void> _undo(BuildContext context, WidgetRef ref, String session) async {
    final l10n = context.l10n;
    final sure = await showDialog<bool>(
      context: context,
      builder: (dialog) => AlertDialog(
        title: Text(l10n.engineerFileUndoConfirmTitle),
        content: Text(l10n.engineerFileUndoConfirmBody(target.path)),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialog).pop(false), child: Text(l10n.cancel)),
          TextButton(
            key: const Key('engineer-file-undo-confirm'),
            onPressed: () => Navigator.of(dialog).pop(true),
            child: Text(l10n.engineerFileUndoConfirm),
          ),
        ],
      ),
    );
    if (sure != true || !context.mounted) return;
    String? problem;
    try {
      await ref.read(engineerFileRepositoryProvider).undoCloud(session, target.path);
    } on UndoRefused catch (r) {
      problem = switch (r.reason) {
        UndoRefusal.alreadyPushed => l10n.engineerFileUndoPushed,
        UndoRefusal.notChanged => l10n.engineerFileUndoNotChanged,
        UndoRefusal.noWorkspace => l10n.engineerFileUndoNoWorkspace,
        UndoRefusal.needsConfirmation => l10n.engineerFileUndoNeedsConfirmation,
        UndoRefusal.other => l10n.engineerFileUndoFailed,
      };
    } catch (_) {
      problem = l10n.engineerFileUndoFailed;
    }
    ref.invalidate(cloudChangedFilesProvider(session));
    if (!context.mounted) return;
    if (problem != null) {
      AuraSnackbar.show(context, message: problem, kind: AuraSnackbarKind.error);
      return;
    }
    AuraSnackbar.show(context, message: l10n.engineerFileUndone, kind: AuraSnackbarKind.success);
    // The file is no longer changed: there is nothing left to look at.
    if (context.canPop()) context.pop();
  }
}

/// A cloud session's changed files, each opening the file view. Reached from the cloud session page;
/// the file view is what this exists to lead to.
class EngineerChangedFilesPage extends ConsumerWidget {
  const EngineerChangedFilesPage({super.key, required this.sessionId});

  final String sessionId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(cloudChangedFilesProvider(sessionId));
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.engineerChangedFilesTitle)),
      body: async.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          onRetry: () => ref.invalidate(cloudChangedFilesProvider(sessionId)),
        ),
        data: (list) {
          final saved = list.savedAt;
          if (list.workspaceState != 'ready' && saved == null) {
            // A session with no workspace has changed nothing.
            return list.workspaceState == 'asleep'
                ? _AsleepCard(sessionId: sessionId, workspaceId: list.workspaceId)
                : Center(child: Padding(padding: const EdgeInsets.all(AuraSpacing.xl), child: Text(l10n.engineerChangedFilesNone, key: const Key('changed-files-none'))));
          }
          if (list.files.isEmpty) {
            return Center(child: Padding(padding: const EdgeInsets.all(AuraSpacing.xl), child: Text(l10n.engineerChangedFilesNone, key: const Key('changed-files-none'))));
          }
          return ListView(
            key: const Key('changed-files'),
            padding: const EdgeInsets.all(AuraSpacing.md),
            children: [
              if (saved != null)
                Padding(
                  padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                  child: Text(
                    l10n.engineerChangedFilesSaved(_moment(context, saved)),
                    key: const Key('changed-files-saved'),
                    style: TextStyle(fontSize: 13, color: palette.textSecondary),
                  ),
                ),
              ChangedFileTree(
                files: list.files,
                truncated: list.truncated,
                fileKey: (f) => Key('changed-file-${f.path}'),
                subtitle: (f) => switch (f.state) {
                  'pushed' => l10n.engineerFileStatePushed,
                  'committed' => l10n.engineerFileStateCommitted,
                  'uncommitted' => l10n.engineerFileStateUncommitted,
                  _ => null,
                },
                onOpen: (f) => unawaited(context.push(
                  '/engineer-file',
                  extra: EngineerFileTarget.cloud(sessionId, path: f.path, added: f.added, removed: f.removed),
                )),
              ),
              // A pushed change is in the repository for good; one that is not lasts as long as the workspace.
              if (saved != null && list.files.any((f) => f.state != 'pushed')) ...[
                const SizedBox(height: AuraSpacing.md),
                AuraButton(
                  key: const Key('changed-files-draft'),
                  label: l10n.codeDraftPullRequest,
                  variant: AuraButtonVariant.secondary,
                  onPressed: () => unawaited(context.push(
                    '/engineer-cloud-session/${Uri.encodeComponent(sessionId)}',
                    extra: CloudSessionStart(message: l10n.codeDraftPullRequestMessage, send: true),
                  )),
                ),
                if (_daysLeft(list.keptUntil) case final days?)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.md),
                    child: Text(
                      l10n.engineerChangedFilesKept(days),
                      key: const Key('changed-files-kept'),
                      style: TextStyle(fontSize: 13, color: palette.textSecondary),
                    ),
                  ),
              ],
            ],
          );
        },
      ),
    );
  }
}

/// Whole days until [until], the one it is now in counted; null when it is past or not known.
int? _daysLeft(DateTime? until) {
  if (until == null) return null;
  final left = until.difference(DateTime.now());
  return left.isNegative ? null : (left.inMinutes / Duration.minutesPerDay).ceil().clamp(1, 365);
}

/// The time, with the day in front when it was not today.
String _moment(BuildContext context, DateTime at) {
  final local = at.toLocal();
  final time = TimeOfDay.fromDateTime(local).format(context);
  return DateUtils.isSameDay(local, DateTime.now())
      ? time
      : '$time$_separator${MaterialLocalizations.of(context).formatMediumDate(local)}';
}

/// A session whose list was not kept (its last message ended before AURA kept it): the workspace has to be
/// awake to read it, which takes sandbox time, so the person decides.
class _AsleepCard extends ConsumerStatefulWidget {
  const _AsleepCard({required this.sessionId, required this.workspaceId});

  final String sessionId;

  /// Null from a server that does not name it; then there is nothing to press.
  final String? workspaceId;

  @override
  ConsumerState<_AsleepCard> createState() => _AsleepCardState();
}

class _AsleepCardState extends ConsumerState<_AsleepCard> {
  bool _waking = false;

  Future<void> _wake(String workspaceId) async {
    setState(() => _waking = true);
    try {
      await ref.read(engineerWorkspacesClientProvider).lifecycle(workspaceId, 'start');
      if (!mounted) return;
      ref.invalidate(cloudChangedFilesProvider(widget.sessionId));
      await ref.read(cloudChangedFilesProvider(widget.sessionId).future);
    } on WorkspaceCapacityRefused catch (e) {
      if (mounted) AuraSnackbar.show(context, message: e.message, kind: AuraSnackbarKind.error);
    } catch (e) {
      if (mounted) {
        AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
      }
    } finally {
      if (mounted) setState(() => _waking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return ListView(
      key: const Key('changed-files-asleep'),
      padding: const EdgeInsets.all(AuraSpacing.lg),
      children: [
        AuraCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _waking ? l10n.codeStatusWaking : l10n.engineerChangedFilesAsleepTitle,
                style: Theme.of(context).textTheme.titleMedium?.copyWith(color: palette.textPrimary),
              ),
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.engineerChangedFilesAsleepText, style: TextStyle(color: palette.textSecondary)),
              if (_waking) ...const [
                SizedBox(height: AuraSpacing.lg),
                LinearProgressIndicator(),
              ] else if (widget.workspaceId case final workspaceId?) ...[
                const SizedBox(height: AuraSpacing.lg),
                AuraButton(
                  key: const Key('changed-files-wake'),
                  label: l10n.engineerChangedFilesWake,
                  onPressed: () => unawaited(_wake(workspaceId)),
                ),
              ],
            ],
          ),
        ),
      ],
    );
  }
}
