import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_repo_choice.dart' show chatRepoChoiceProvider, repoShortName;
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/chat/data/agents_repository.dart' show AgentInfo, agentsProvider;
import 'package:aura_client/features/chat/data/approval_gate.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_message_queue.dart';
import 'package:aura_client/features/chat/presentation/chat_scroll.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart' show RenameConversationDialog;
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/features/chat/presentation/widgets/pending_actions_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/server_approvals_banner.dart';
import 'package:aura_client/features/workspaces/presentation/share_with_team_button.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/code_start.dart' show CodePlace;
import '../data/engineer_session_notice.dart';
import '../data/engineer_sessions.dart';
import '../data/computer_status.dart';
import '../data/host_devices_repository.dart';
import 'code_place_sheet.dart';
import 'engineer_consent_sheet.dart';
import 'engineer_drafts.dart';
import 'engineer_session_header.dart';
import 'engineer_session_notice_bar.dart';
import 'engineer_session_status.dart';
import 'git_init_prompt.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_model_chip.dart';

/// Where a send from this page would work. [known] is false while the person has to choose.
typedef _Folder = ({bool known, String? path});

/// One code session: the Engineer's chat, on the engine Copilot uses, without touching Copilot's
/// open chat or persona.
class EngineerSessionPage extends ConsumerStatefulWidget {
  const EngineerSessionPage({
    super.key,
    required this.sessionId,
    this.initialMessage,
    this.initialWorkspaceRoot,
    this.onClosed,
  });

  final String sessionId;

  /// A new session's first message, sent once the page opens.
  final String? initialMessage;

  /// The folder a new session was started in; null for no code.
  final String? initialWorkspaceRoot;

  /// Called instead of leaving the route, when the page sits beside the list.
  final VoidCallback? onClosed;

  @override
  ConsumerState<EngineerSessionPage> createState() => _EngineerSessionPageState();
}

class _EngineerSessionPageState extends ConsumerState<EngineerSessionPage> {
  final _controller = TextEditingController();
  final _scroll = StickyBottomController();

  bool _openedSent = false;

  String get _id => widget.sessionId;

  /// What was typed and chosen here before this page was last disposed (a resize across the
  /// split width moves the page between layouts), and where it is saved from now on.
  late final ProviderContainer _container = ProviderScope.containerOf(context, listen: false);

  @override
  void initState() {
    super.initState();
    _controller.text = _container.read(engineerSessionDraftProvider(_id)).text;
    _controller.addListener(_saveDraft);
  }

  /// Saved after the frame: the opening message is set while the page builds, and a provider
  /// must not change during a build.
  void _saveDraft() {
    final text = _controller.text;
    Future.microtask(() => _container.read(engineerSessionDraftProvider(_id).notifier).setText(text));
  }

  @override
  void dispose() {
    _controller.removeListener(_saveDraft);
    _controller.dispose();
    _scroll.dispose();
    super.dispose();
  }

  /// First match: chosen on this page; the latest turn this device ran; the folder the session
  /// was started with; none. A session with history that this device never ran has to ask, so the
  /// folder remembered for another chat is never used silently.
  _Folder _folderFor(List<Message> messages) {
    final draft = ref.read(engineerSessionDraftProvider(_id));
    if (draft.picked) return (known: true, path: draft.pickedPath);
    for (final message in messages.reversed) {
      if (message.role == 'assistant' && message.turnMetaJson != null) {
        return (known: true, path: TurnMeta.decode(message.turnMetaJson).workspaceRoot);
      }
    }
    if (widget.initialWorkspaceRoot != null) return (known: true, path: widget.initialWorkspaceRoot);
    // A repository chosen for this chat on this device says where it works too.
    return (known: messages.isEmpty || widget.initialMessage != null || _repo != null, path: null);
  }

  /// The repository this session works with on GitHub, when it has no folder.
  String? get _repo => ref.read(chatRepoChoiceProvider(_id));

  /// Moves the session: to another folder of the person's computer, or to a repository on GitHub.
  Future<void> _changePlace(_Folder folder) async {
    final repo = _repo;
    final pick = await showCodePlaceSheet(
      context,
      place: folder.path != null ? CodePlace.computer : (repo == null ? null : CodePlace.github),
      folder: folder.path,
      cloud: false,
    );
    if (pick == null || !mounted) return;
    if (pick.place == CodePlace.computer) return _pick(pick.folder);
    final chosen = await showCodeRepoSheet(context, selected: repo);
    if (chosen == null || !mounted) return;
    await ref.read(chatRepoChoiceProvider(_id).notifier).choose(chosen);
    if (mounted) _pick(null);
  }

  void _pick(String? path) => setState(() {
        ref.read(engineerSessionDraftProvider(_id).notifier).setFolder(path);
      });

  /// Why the computer cannot take a turn in [path] now, in words; null when it can.
  String? _computerProblem(String path) {
    final l10n = context.l10n;
    final check = watchComputer(ref, withName: false);
    final problem = computerProblem(l10n, check);
    if (problem != null || !check.ready || path.isEmpty) return problem;
    return check.folders!.roots.any((r) => r.path == path) ? null : l10n.engineerSessionFolderNotShared;
  }

  /// Sends what is typed, or [preset] (a button's own message), which leaves what is typed alone.
  Future<void> _send([String? preset]) async {
    final messages = ref.read(chatMessagesStreamProvider(_id)).value;
    if (messages == null) return;
    final folder = _folderFor(messages);
    // The question is on screen; the message stays in the composer until it is answered.
    if (!folder.known) return;

    final text = preset ?? _controller.text;
    final canSend = ref.read(chatViewModelProvider).canSend(
          text,
          conversationId: _id,
          isStreaming: ref.read(streamingMessageIdProvider(_id)) != null,
          hasImages: ref.read(pendingChatImagesProvider(_id)).isNotEmpty,
        );
    if (!canSend) return;
    // Before the composer is cleared: after "Not now" the message is still there.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;

    if (preset == null) _controller.clear();
    FocusScope.of(context).unfocus();
    final root = folder.path;
    if (root == null) ref.read(chatRepositoryProvider).forgetWorkspace(_id);
    await ref.read(chatViewModelProvider.notifier).sendMessage(
          text,
          conversationId: _id,
          agentId: kEngineerAgentId,
          workspaceRoot: root,
          desktopTaskIsolation: root != null,
        );
  }

  /// A new session's first message goes out once, when the session is still empty.
  void _sendOpeningMessage(List<Message> messages) {
    final opening = widget.initialMessage?.trim();
    if (_openedSent || opening == null || opening.isEmpty) return;
    _openedSent = true;
    if (messages.isNotEmpty) return;
    _controller.text = opening;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) unawaited(_send());
    });
  }

  Future<void> _rename(String current, {required bool custom}) async {
    final repo = ref.read(chatRepositoryProvider);
    final name = await showDialog<String>(context: context, builder: (_) => RenameConversationDialog(initial: current));
    if (name == null) return;
    // Saving the automatic name unchanged would freeze it; only a real change is a title.
    if (!custom && name.trim() == current) return;
    await repo.renameConversation(_id, name);
  }

  /// The state this session shows in words, if any (phone spec 6.3). See [engineerSessionNoticeFrom].
  EngineerSessionNotice? _notice(List<Message> messages, {required String? path, required HostFoldersState? computer}) {
    final onComputer = path != null;
    final paired = onComputer ? ref.watch(pairedComputersProvider).value : null;
    final expiries = ref.watch(serverApprovalExpiriesProvider).value;
    final reply = messages.where((m) => m.role == 'assistant').lastOrNull;
    var expired = false;
    if (reply != null && reply.turnMetaJson != null && ref.watch(streamingMessageIdProvider(_id)) == null) {
      final meta = TurnMeta.decode(reply.turnMetaJson);
      if (meta.pendingToolCalls.isNotEmpty && !meta.confirmationResolved) {
        final id = meta.pendingToolCalls.map((c) => c.approvalId).whereType<String>().firstOrNull;
        final by = approvalExpiry(serverExpiresAt: id == null ? null : expiries?[id], raisedAt: reply.createdAt);
        expired = by != null && !by.isAfter(DateTime.now());
      }
    }
    return engineerSessionNoticeFrom(
      onComputer: onComputer,
      hasPairedComputer: paired == null || !paired.supported ? null : paired.computers.isNotEmpty,
      computerOnline: computer == null ? null : computer != HostFoldersState.notConnected,
      linkIdle: paired?.computers.any((c) => c.idle) ?? false,
      approvalExpired: expired,
    );
  }

  Future<void> _noticeAction(EngineerSessionNotice notice, List<Message> messages) async {
    switch (notice) {
      case EngineerSessionNotice.notPaired:
        unawaited(context.push('/engineer-remote-control'));
      case EngineerSessionNotice.remoteEnded:
        final idle = ref.read(pairedComputersProvider).value?.computers.where((c) => c.idle).firstOrNull;
        if (idle == null) return;
        try {
          await ref.read(hostDevicesRepositoryProvider).reconnect(idle.linkId);
        } catch (e) {
          if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
        }
        ref.invalidate(pairedComputersProvider);
        ref.invalidate(hostFoldersProvider);
      case EngineerSessionNotice.approvalExpired:
        // The same message again, as a new turn with a new approval: through the ordinary send, so
        // the consent and the folder rules still apply.
        final last = messages.where((m) => m.role == 'user').lastOrNull;
        if (last == null) return;
        _controller.text = last.content;
        await _send();
      case EngineerSessionNotice.waitingAtComputer:
        break;
    }
  }

  Future<void> _archive() async {
    await ref.read(chatRepositoryProvider).setConversationArchived(_id, true);
    if (!mounted) return;
    if (widget.onClosed case final closed?) {
      closed();
    } else if (context.canPop()) {
      context.pop();
    } else {
      context.go('/engineer-history');
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // The same gate as the Engineer home: a link to a session must not offer a composer to an
    // account the server will not give the Engineer.
    final agents = ref.watch(agentsProvider).value ?? const <AgentInfo>[];
    final locked = agents.any((a) => a.id == kEngineerAgentId && !a.usable);
    final unservable = !locked && agents.any((a) => a.id == kEngineerAgentId && !a.servable);
    if (locked || unservable) {
      return Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(backgroundColor: palette.background),
        body: Center(
          child: AuraEmptyState(
            icon: locked ? Icons.lock_outline : Icons.cloud_off_outlined,
            title: locked ? l10n.engineerUnavailableTitle : l10n.engineerUnservableTitle,
            message: locked ? l10n.engineerUnavailableMessage : l10n.engineerUnavailableNotice,
          ),
        ),
      );
    }

    final messagesAsync = ref.watch(chatMessagesStreamProvider(_id));
    final messages = messagesAsync.value;
    // A confirmation still waiting from before a restart comes back with its card.
    ref.watch(pendingConfirmationRehydrationProvider(_id));
    if (messages != null) _sendOpeningMessage(messages);
    ref.listen(chatMessagesStreamProvider(_id), (previous, next) {
      final now = next.value;
      if (now == null || now.isEmpty) return;
      final before = previous?.value;
      if (before != null && before.isNotEmpty && before.last.id == now.last.id) {
        _scroll.followIfPinned();
        return;
      }
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _scroll.scrollToEnd();
      });
    });

    final setting = ref.watch(conversationSettingsProvider).value?[_id];
    final automatic = ref.watch(conversationTitleProvider(_id)).value;
    final title = setting?.title ?? automatic ?? l10n.engineerNewSession;
    final listed = ref.watch(engineerSessionsProvider).value?.where((s) => s.id == _id).firstOrNull;
    final status = listed?.status;

    final folder = messages == null ? null : _folderFor(messages);
    final path = folder?.path;
    final repo = ref.watch(chatRepoChoiceProvider(_id));
    final place = [
      if (path != null) ...[folderName(path), l10n.engineerComputerUnnamed]
      else if (repo != null) ...[repoShortName(repo), l10n.codePlaceGithub],
    ];
    // Asked of the computer only when this session works on it, or is asking where to work.
    final computer = path != null || folder?.known == false ? ref.watch(hostFoldersProvider) : null;
    final problem = path != null && computer != null ? _computerProblem(path) : null;
    final team = ref.watch(activeWorkspaceProvider)?.isTeam ?? false;
    final notice = messages == null ? null : _notice(messages, path: path, computer: computer?.value?.state);

    return EngineerConsentPromptListener(
      child: ChatModelPromptListener(child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: palette.background,
          // Beside the list the page has no route to leave: a close control puts the pane back to
          // its prompt, and the list keeps its place.
          automaticallyImplyLeading: widget.onClosed == null,
          leading: widget.onClosed == null
              ? null
              : IconButton(
                  key: const ValueKey('engineer-pane-close'),
                  tooltip: l10n.close,
                  icon: const Icon(Icons.close),
                  onPressed: widget.onClosed,
                ),
          // Centred, with "● status · project" under the name (the navy design's session header).
          centerTitle: true,
          title: EngineerSessionTitle(
            title: title,
            status: status == null ? null : EngineerStatusLabel.wordFor(l10n, status),
            statusColor: status == null ? null : EngineerStatusLabel.colorFor(palette, status),
            project: place.isEmpty ? null : place.join(' · '),
          ),
          actions: [
            PopupMenuButton<String>(
              tooltip: l10n.engineerMore,
              onSelected: (value) {
                switch (value) {
                  case 'rename':
                    unawaited(_rename(setting?.title ?? automatic ?? '', custom: setting?.title != null));
                  case 'share':
                    unawaited(shareChatWithTeam(context, ref, _id));
                  case 'archive':
                    unawaited(_archive());
                }
              },
              itemBuilder: (context) => [
                PopupMenuItem(value: 'rename', child: Text(l10n.chatRename)),
                if (team) PopupMenuItem(value: 'share', child: Text(l10n.shareWithTeam)),
                PopupMenuItem(value: 'archive', child: Text(l10n.chatArchive)),
              ],
            ),
          ],
        ),
        body: Column(
          children: [
            Expanded(
              child: AuraReadableWidth(
                child: messagesAsync.when(
                  data: (messages) => _transcript(
                    messages,
                    // Only a session that works in a folder has changes to open one from.
                    canDraft: path != null && problem == null && notice == null,
                  ),
                  loading: () => Center(child: CircularProgressIndicator(color: palette.brand)),
                  error: (err, _) => Center(child: AuraFailureView(failure: AuraFailure.from(err))),
                ),
              ),
            ),
            PendingActionsCard(conversationId: _id),
            AuraReadableWidth(child: ServerApprovalsBanner(conversationId: _id, agentId: kEngineerAgentId)),
            if (notice != null)
              AuraReadableWidth(
                child: EngineerSessionNoticeBar(
                  notice: notice,
                  onAction: () => unawaited(_noticeAction(notice, messages!)),
                ),
              ),
            if (folder != null) AuraReadableWidth(child: _folderBar(folder, computer: computer, problem: problem)),
            AuraReadableWidth(
              child: ChatComposer(
                controller: _controller,
                isMobile: true,
                engineerStyle: true,
                remoteComputer: path != null && !isDesktopApp,
                onSend: () => unawaited(_send()),
                conversationId: _id,
                agentId: kEngineerAgentId,
                place: folder == null || !folder.known ? null : _placePill(folder, repo),
                // Read-only where this phone is not paired with the computer.
                enabled: problem == null && notice != EngineerSessionNotice.notPaired,
              ),
            ),
          ],
        ),
      )),
    );
  }

  /// Where the session works, under the box; tapping it moves the session.
  Widget _placePill(_Folder folder, String? repo) {
    final l10n = context.l10n;
    final path = folder.path;
    return CodeChoicePill(
      key: const ValueKey('session-place'),
      icon: path != null ? Icons.computer_outlined : Icons.account_tree_outlined,
      label: path != null ? folderName(path) : (repo == null ? l10n.codePlaceChoose : repoShortName(repo)),
      latin: path != null || repo != null,
      tooltip: path ?? repo ?? l10n.codePlaceTitle,
      onPressed: () => unawaited(_changePlace(folder)),
    );
  }

  Widget _transcript(List<Message> messages, {required bool canDraft}) {
    final idle = !ref.watch(chatComposerBusyProvider(_id));
    final latestReply = messages.isEmpty || messages.last.role != 'assistant' ? null : messages.last;
    final draftable = canDraft &&
        idle &&
        latestReply != null &&
        !TurnMeta.decode(latestReply.turnMetaJson).needsConfirmation;
    final limit = ref.watch(chatVisibleMessageLimitProvider(_id));
    final hasMore = messages.length >= limit;
    final promptFor = <String, String>{};
    String? lastUser;
    for (final m in messages) {
      if (m.role == 'user') {
        lastUser = m.content;
      } else if (lastUser != null) {
        promptFor[m.id] = lastUser;
      }
    }
    return SelectionArea(
      child: ListView.builder(
        controller: _scroll,
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.md),
        itemCount: messages.length + (hasMore ? 1 : 0),
        itemBuilder: (context, index) {
          if (hasMore && index == 0) {
            return Center(
              child: TextButton(
                onPressed: () => ref.read(chatVisibleMessageLimitProvider(_id).notifier).loadMore(),
                child: Text(context.l10n.chatLoadEarlier),
              ),
            );
          }
          final message = messages[hasMore ? index - 1 : index];
          return MessageBubble(
            message: message,
            isUser: message.role == 'user',
            userPrompt: promptFor[message.id],
            engineerApproval: true,
            engineerLayout: true,
            onDraftPullRequest: draftable && message.id == latestReply.id
                ? () => unawaited(_send(context.l10n.codeDraftPullRequestMessage))
                : null,
          );
        },
      ),
    );
  }

  /// The question where to work when that is not known, and what stands in the way of the folder.
  Widget _folderBar(_Folder folder, {AsyncValue<HostFolders>? computer, String? problem}) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final asking = !folder.known;
    final shared = computer?.value?.state == HostFoldersState.available ? computer!.value!.roots : const <HostFolder>[];
    final root = shared.where((r) => r.path == folder.path).firstOrNull;
    final notGit = root?.isGit == false ? root : null;
    final small = TextStyle(fontSize: 12, color: palette.textSecondary);
    // Where it works is said in the header and under the box; this bar is for what needs an answer or
    // changes what the work starts from.
    if (!asking && problem == null && root == null) return const SizedBox.shrink();

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
      decoration: BoxDecoration(
        color: palette.surfaceVariant,
        border: Border(top: BorderSide(color: palette.border)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (asking) ...[
            Text(l10n.engineerSessionChooseFolder, style: TextStyle(fontSize: 13, color: palette.textPrimary)),
            Wrap(
              spacing: AuraSpacing.sm,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                for (final root in shared)
                  // A path reads left to right whatever the app language.
                  OutlinedButton(
                    onPressed: () => _pick(root.path),
                    child: Text(root.path, textDirection: TextDirection.ltr),
                  ),
                TextButton(onPressed: () => _pick(null), child: Text(l10n.engineerSessionContinueWithout)),
              ],
            ),
            if (computer != null && shared.isEmpty && !computer.isLoading)
              Text(_computerProblem('') ?? '', style: small),
          ] else if (root?.isGit == true)
            // The session has its own copy, made from the last commit: a change that is not committed
            // yet is not in it.
            Text(l10n.engineerSessionWorkingInCommit(folder.path!), maxLines: 1, overflow: TextOverflow.ellipsis, style: small),
          if (!asking && problem != null)
            Row(
              children: [
                Icon(Icons.cloud_off_outlined, size: 16, color: palette.danger),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(child: Text(problem, style: TextStyle(fontSize: 12, color: palette.danger))),
                // Standard density: a 48 dp target (audit 2026-12-08, ENG-C06).
                IconButton(
                  tooltip: l10n.engineerDesktopRefresh,
                  icon: Icon(Icons.refresh, size: 18, color: palette.textSecondary),
                  onPressed: () => recheckComputer(ref),
                ),
              ],
            ),
          if (!asking && root != null && !root.trusted && !isDesktopApp)
            Text(l10n.engineerSessionFolderUntrusted, key: const Key('engineer-folder-untrusted'), style: small),
          // Isolating the work needs git; the same offer as in Copilot's Engineer chat.
          if (!asking && notGit != null)
            CompactGitInitRow(
              key: ValueKey('git-init-${notGit.path}'),
              path: notGit.path,
              onInit: () async {
                await ref.read(hostFoldersClientProvider).initGit(notGit.path);
                ref.invalidate(hostFoldersProvider);
              },
            ),
        ],
      ),
    );
  }
}
