import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_repo_choice.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart' show kDefaultImageQuestion;
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_repository.dart';
import '../data/cloud_sessions_repository.dart';
import '../data/code_start.dart';
import '../data/computer_status.dart';
import 'cloud_refusal.dart';
import 'cloud_session_page.dart' show CloudSessionStart;
import 'code_place_sheet.dart';
import 'engineer_consent_sheet.dart';
import 'engineer_drafts.dart';
import 'task_files.dart';

/// The server's limit on a build's description (`TaskCreateRequest.goal`).
const _maxPlanChars = 32000;

/// The box at the foot of the Code page: what AURA should work on, the repository, the place, and
/// send. One box starts every kind of work. A session opens with its first message sent; with "Show
/// me the plan first" on, the work begins with a plan the person approves.
class CodeBox extends ConsumerStatefulWidget {
  const CodeBox({super.key, required this.onOpen});

  /// Opens the session just made, on GitHub or on the person's computer.
  final void Function(String id, NewSessionRequest start) onOpen;

  /// The key its unsent text is kept under (`engineer_drafts.dart`).
  static const draftKey = 'code-box';

  @override
  ConsumerState<CodeBox> createState() => _CodeBoxState();
}

class _CodeBoxState extends ConsumerState<CodeBox> {
  final _controller = TextEditingController();
  final _files = TaskFiles();
  bool _sending = false;

  /// What is typed outlives this page: it is written before the place it goes to is ready, and a
  /// look at Computers or GitHub on the way must not lose it.
  late final ProviderContainer _container = ProviderScope.containerOf(context, listen: false);

  @override
  void initState() {
    super.initState();
    _controller.text = _container.read(engineerSessionDraftProvider(CodeBox.draftKey)).text;
    _controller.addListener(_saveDraft);
    _files.addListener(_filesChanged);
  }

  void _filesChanged() {
    if (mounted) setState(() {});
  }

  void _saveDraft() {
    final text = _controller.text;
    Future.microtask(() => _container.read(engineerSessionDraftProvider(CodeBox.draftKey).notifier).setText(text));
  }

  @override
  void dispose() {
    _controller.removeListener(_saveDraft);
    _controller.dispose();
    _files.dispose();
    super.dispose();
  }

  CodeStartNotifier get _start => ref.read(codeStartProvider.notifier);

  /// The computer as last reported, and the folder work would go to there.
  ({ComputerCheck check, String? folder}) _computer() {
    final check = watchComputer(ref, withName: false);
    final folder = check.ready
        ? effectiveRemoteFolder(check.folders, ref.watch(engineerRemoteFolderChoiceProvider).value)
        : null;
    return (check: check, folder: folder);
  }

  Future<void> _pickPlace(CodePlace shown, String? folder) async {
    final pick = await showCodePlaceSheet(
      context,
      place: shown,
      folder: folder,
      planFirst: ref.read(codeStartProvider).planFirst,
      onPlanFirst: _setPlanFirst,
    );
    if (pick == null || !mounted) return;
    _start.choosePlace(pick.place);
    if (pick.folder case final path?) await ref.read(engineerRemoteFolderChoiceProvider.notifier).choose(path);
    if (!mounted) return;
    final start = ref.read(codeStartProvider);
    if (start.repo == null && start.needsRepo(pick.place)) await _pickRepo();
  }

  /// Photos added for a session become files of the plan: a build has no chat to keep them in.
  void _setPlanFirst(bool on) {
    _start.setPlanFirst(on);
    if (!on) return;
    final id = ref.read(codeDraftIdProvider);
    final images = ref.read(pendingChatImagesProvider(id));
    if (images.isEmpty) return;
    ref.read(pendingChatImagesProvider(id).notifier).clear();
    unawaited(_files.add(ref, context.l10n, [for (final image in images) (image.name, image.bytes)]));
  }

  Future<void> _pickRepo() async {
    final repo = await showCodeRepoSheet(context, selected: ref.read(codeStartProvider).repo);
    if (repo != null && mounted) _start.chooseRepo(repo);
  }

  void _say(String message, {AuraSnackbarKind kind = AuraSnackbarKind.error}) =>
      AuraSnackbar.show(context, message: message, kind: kind);

  Future<void> _send() async {
    if (_sending) return;
    final l10n = context.l10n;
    final start = ref.read(codeStartProvider);
    final folders = ref.read(hostFoldersProvider).value;
    final ready = folders?.state == HostFoldersState.available;
    final place = start.effective(computerReady: ready);
    final folder = effectiveRemoteFolder(folders, ref.read(engineerRemoteFolderChoiceProvider).value);
    final id = ref.read(codeDraftIdProvider);
    final hasImages = ref.read(pendingChatImagesProvider(id)).isNotEmpty;
    final typed = _controller.text.trim();
    if (typed.isEmpty && !hasImages) return;

    // What is missing opens where it is chosen; the text stays in the box.
    final usable = switch (place) {
      CodePlace.github => true,
      CodePlace.computer => ready && folder != null,
      CodePlace.cloud => ref.read(cloudExecutionProvider).cloudAvailable,
    };
    if (!usable) return _pickPlace(place, folder);
    if (start.repo == null && start.needsRepo(place)) return _pickRepo();

    if (start.planFirst) {
      if (typed.length > _maxPlanChars) return _say(l10n.newProjectTooLong(_maxPlanChars));
      if (_files.uploading) return _say(l10n.attachStatusUploading, kind: AuraSnackbarKind.info);
      return _busy(() => _sendPlan(typed, place, start.repo, folder, folders));
    }
    if (_files.files.isNotEmpty) return _say(l10n.codeFilesNeedPlan);
    if (place == CodePlace.cloud) {
      if (hasImages) return _say(l10n.codeCloudNoPhotos);
      return _busy(() => _openCloud(start.repo!, typed));
    }
    // The alerts prompt is asked here, when a first session is started, never at launch.
    unawaited(ref.read(pushRegistrarProvider).enable());
    if (place == CodePlace.github) {
      await ref.read(chatRepoChoiceProvider(id).notifier).choose(start.repo);
      if (!mounted) return;
    }
    _controller.clear();
    widget.onOpen(
      ref.read(codeDraftIdProvider.notifier).take(),
      NewSessionRequest(
        message: typed.isEmpty ? kDefaultImageQuestion : typed,
        workspaceRoot: place == CodePlace.computer ? folder : null,
      ),
    );
  }

  Future<void> _busy(Future<void> Function() work) async {
    setState(() => _sending = true);
    try {
      await work();
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  /// A build: the analyst's plan first, and nothing changed before the person approves it.
  Future<void> _sendPlan(String goal, CodePlace place, String? repo, String? folder, HostFolders? folders) async {
    // The planning can reach the coding model, so it needs the same consent (the server refuses
    // without it). Not now: nothing is sent, and the text stays.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    unawaited(ref.read(pushRegistrarProvider).enable());
    final onComputer = place == CodePlace.computer;
    final git = folders?.roots.where((r) => r.path == folder).firstOrNull?.isGit != false;
    try {
      final accepted = await ref.read(agentTaskRepositoryProvider).submit(
            goal: goal,
            clientRequestId: newIdempotencyKey(),
            persona: 'analyst',
            attachments: _files.ids,
            delivery: {'target': place.wire, if (!onComputer) 'repo': ?repo},
            workspaceRoot: onComputer ? folder : null,
            // Its own worktree, as every turn on the person's computer; a folder without git has none.
            desktopTaskIsolation: onComputer && git,
          );
      ref.invalidate(agentTasksProvider);
      if (!mounted) return;
      _controller.clear();
      _files.clear();
      _say(context.l10n.codePlanSent, kind: AuraSnackbarKind.success);
      unawaited(context.push('/engineer-tasks/${accepted.task.id}'));
    } catch (error) {
      if (mounted) _say(AuraFailure.from(error).message);
    }
  }

  /// Opens (creating it if need be) the cloud session bound to [repo]. A repository has at most one
  /// open session: when it already had one, that one opens with the new message in its box rather
  /// than sent, and the person is told.
  Future<void> _openCloud(String repo, String message) async {
    final l10n = context.l10n;
    unawaited(ref.read(pushRegistrarProvider).enable());
    final CloudSession session;
    try {
      session = await ref.read(cloudSessionsClientProvider).create(repo, title: cloudSessionTitleFrom(message));
    } catch (e) {
      if (mounted) _say(cloudRefusalTextFor(l10n, e) ?? l10n.engineerCloudCreateFailed);
      return;
    }
    if (!mounted) return;
    if (!session.created) AuraSnackbar.show(context, message: l10n.engineerCloudExistingSession(session.repo));
    _controller.clear();
    unawaited(context.push('/engineer-cloud-session/${session.sessionId}',
        extra: CloudSessionStart(message: message, send: session.created)));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final start = ref.watch(codeStartProvider);
    final (:check, :folder) = _computer();
    final cloud = ref.watch(cloudExecutionProvider);
    final place = start.effective(computerReady: check.ready);
    final (icon, label, latin) = codePlaceLook(l10n, place, folder: folder);
    final broken = switch (place) {
      CodePlace.github => false,
      // Not known yet is not broken.
      CodePlace.computer => check.failed || (check.state != null && !check.ready),
      CodePlace.cloud => cloud.known && !cloud.cloudAvailable,
    };
    return Column(
      key: const ValueKey('code-box'),
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (_files.files.isNotEmpty)
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 160),
            child: ListView(
              shrinkWrap: true,
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
              children: [
                for (final file in _files.files)
                  TaskFileRow(
                    file: file,
                    onRemove: () => _files.remove(file),
                    onRetry: () => _files.upload(ref, l10n, file),
                  ),
              ],
            ),
          ),
        ChatComposer(
          controller: _controller,
          isMobile: true,
          pill: true,
          enabled: !_sending,
          conversationId: ref.watch(codeDraftIdProvider),
          agentId: kEngineerAgentId,
          onSend: () => unawaited(_send()),
          start: ComposerStart(
            hint: start.planFirst ? l10n.codeBoxPlanHint : l10n.codeBoxHint,
            add: start.planFirst
                ? IconButton(
                    key: const ValueKey('code-attach'),
                    tooltip: l10n.newProjectAttach,
                    icon: const Icon(Icons.add),
                    onPressed: _sending ? null : () => unawaited(_files.pick(ref, l10n)),
                  )
                // A cloud session takes words only.
                : place == CodePlace.cloud
                    ? const SizedBox(width: AuraSpacing.sm)
                    : null,
            controls: Row(
              children: [
                if (place != CodePlace.computer) ...[
                  Flexible(
                    child: CodeChoicePill(
                      key: const ValueKey('code-repo-pill'),
                      icon: Icons.folder_outlined,
                      label: start.repo == null ? l10n.chatRepoChip : repoShortName(start.repo!),
                      latin: start.repo != null,
                      tooltip: start.repo ?? l10n.chatRepoSheetTitle,
                      onPressed: _sending ? null : () => unawaited(_pickRepo()),
                    ),
                  ),
                  const SizedBox(width: AuraSpacing.xs),
                ],
                Flexible(
                  child: CodeChoicePill(
                    key: const ValueKey('code-place-pill'),
                    icon: icon,
                    label: label,
                    latin: latin,
                    warn: broken,
                    tooltip: l10n.codePlaceTitle,
                    onPressed: _sending ? null : () => unawaited(_pickPlace(place, folder)),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}
