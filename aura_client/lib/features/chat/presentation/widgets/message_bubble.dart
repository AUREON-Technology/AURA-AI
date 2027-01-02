import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/markdown/answer_segments.dart';
import 'package:aura_client/core/markdown/code_highlight.dart';
import 'package:aura_client/core/markdown/gated_markdown_image.dart';
import 'package:aura_client/core/markdown/gated_markdown_link.dart';
import 'package:aura_client/core/markdown/math_markdown.dart';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import '../../data/step_view_mode.dart';
import '../../data/active_agent.dart';
import '../../data/agents_repository.dart';
import '../../data/approval_gate.dart';
import '../../data/server_approvals.dart';
import '../../data/chat_connection_error.dart';
import '../../data/chat_repository.dart';
import '../../data/turn_meta.dart';
import 'chat_image_attachments.dart';
import 'chat_limit_card.dart';
import 'chat_model_chip.dart' show showChatModelSheet;
import 'chat_model_refusal_card.dart';
import 'answer_sources_view.dart';
import 'answer_table.dart';
import 'empty_answer_retry_card.dart';
import 'folder_no_answer_card.dart';
import 'engineer_confirmation_card.dart';
import 'feedback_sheet.dart';
import 'persona_badge.dart';
import 'skill_proposal_card.dart';
import 'incomplete_plan_notice.dart';
import 'loop_notes_row.dart';
import 'step_log_panel.dart';
import 'files_changed_card.dart';
import 'step_messages.dart';
import 'web_look_views.dart';
import 'streaming_message_skeleton.dart';
import '../../data/tool_catalog_repository.dart';
import 'tool_call_chip.dart';
import 'turn_status_row.dart';
import 'user_facing_citations.dart';
import '../../data/answer_sources.dart';
import 'voice_playback_button.dart';
import 'package:aura_client/features/engineering/presentation/code_turn_view.dart' show SteeredNotes;
import 'package:aura_client/features/engineering/presentation/turn_result_card.dart';
import 'package:aura_client/features/workspaces/presentation/plan_limit_card.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/presentation/generated_file_card.dart';
import '../chat_view_model.dart';
import 'package:aura_client/l10n/l10n.dart';

class MessageBubble extends ConsumerWidget {
  final Message message;
  final bool isUser;
  final String? userPrompt;
  const MessageBubble({
    super.key,
    required this.message,
    required this.isUser,
    this.userPrompt,
    this.engineerApproval = false,
    this.engineerLayout = false,
    this.onDraftPullRequest,
  });

  /// Whether this bubble's approval card uses the Engineer tab's wording.
  final bool engineerApproval;

  /// The Code screens' look (navy design): the reply as plain text on the page rather than in a
  /// card, its tool calls as rows, and the person's message as a flat rounded bubble. Copilot keeps
  /// the chat look.
  final bool engineerLayout;

  /// The Code screens' result card asks the Engineer for a draft pull request with this; null hides
  /// that button.
  final VoidCallback? onDraftPullRequest;

  List<String> _decodeCitations() {
    final raw = message.citationsJson;
    if (raw == null || raw.isEmpty) return const [];
    try {
      return (jsonDecode(raw) as List<dynamic>)
          .map((c) => c.toString())
          .toList();
    } catch (_) {
      return const [];
    }
  }

  /// The fixed notices the repository stores in English (persisted and synced as the turn's
  /// text) are shown in the language on screen; anything else is the model's own answer.
  static String _displayContent(BuildContext context, String content) {
    final l10n = context.l10n;
    if (content == kChatWithheldText) return l10n.chatWithheldNotice;
    if (content == kChatBlockedText) return l10n.chatBlockedNotice;
    if (content == kChatApprovalExpiredText) return l10n.chatApprovalExpiredNotice;
    if (content == kChatApprovalAlreadyUsedText) return l10n.chatApprovalAlreadyUsedNotice;
    if (content == kChatFeatureUnavailableText) return l10n.chatFeatureUnavailableNotice;
    return localizedEngineerRefusal(content, l10n) ?? content;
  }

  /// The answer as shown and copied: its fixed notices in the screen's language, and any source
  /// label the model copied from its prompt (`【source=...】`) as the `[n]` of the card it names.
  static String _answerText(BuildContext context, String content, List<TurnSource> sources) =>
      rewriteSourceTags(_displayContent(context, content), sources);

  List<Map<String, dynamic>> _decodeToolCalls() {
    final raw = message.toolCallsJson;
    if (raw == null || raw.isEmpty) return const [];
    try {
      return (jsonDecode(raw) as List<dynamic>).cast<Map<String, dynamic>>();
    } catch (_) {
      return const [];
    }
  }

  /// Whether this reply is its conversation's newest: only then does a failed turn offer Retry
  /// (F2). While that is not known yet (the lookup is loading, or failed) Retry stays, as before;
  /// the repository resends the tapped turn's own message either way.
  bool _isLatestTurn(WidgetRef ref) {
    final latest = ref.watch(latestAssistantMessageIdProvider(message.conversationId)).value;
    return latest == null || latest == message.id;
  }

  /// The image view's Make another: a new message in this chat asking for another version.
  void _makeAnother(BuildContext context, WidgetRef ref, GeneratedFile file) {
    unawaited(
      ref.read(chatViewModelProvider.notifier).sendMessage(
            context.l10n.generatedImageMakeAnotherPrompt(file.name),
            conversationId: message.conversationId,
          ),
    );
  }

  /// Resends this bubble's own turn -- not "the last message" (F2 / INT-108). The repository
  /// refuses while another reply is streaming and removes the failed rows only once the resend
  /// is accepted, so nothing here touches Drift or `ref` after the bubble unmounts.
  void _retry(WidgetRef ref) {
    unawaited(
      ref.read(chatRepositoryProvider).retryLastFailedTurn(
            conversationId: message.conversationId,
            errorMessageId: message.id,
          ),
    );
  }

  /// What the person chose on the card of a turn their picked model did not answer.
  Future<void> _wayOn(BuildContext context, WidgetRef ref, ChatModelRefusal refusal, ChatModelWayOn way) async {
    final id = message.conversationId;
    final choice = ref.read(chatModelChoiceProvider(id).notifier);
    final repository = ref.read(chatRepositoryProvider);
    Future<void> resend() => repository.retryLastFailedTurn(conversationId: id, errorMessageId: message.id);
    switch (way) {
      case ChatModelWayOn.retry:
        await resend();
      case ChatModelWayOn.automatic:
        await choice.choose(ChatModelChoice.automatic);
        await resend();
      case ChatModelWayOn.another:
        final store = ref.read(chatModelChoiceStoreProvider);
        await showChatModelSheet(context, id, coding: message.agentId == kEngineerAgentId);
        // Picking one is the answer to "who should answer this?". Closing without a new pick is not.
        final picked = await store.load(id);
        if (picked.model != null && picked.model != refusal.provider) await resend();
      case ChatModelWayOn.newChat:
        final chat = ref.read(chatViewModelProvider.notifier);
        final store = ref.read(chatModelChoiceStoreProvider);
        chat.startNewSession();
        final fresh = ref.read(activeConversationIdProvider);
        final freshChoice = ref.read(chatModelChoiceProvider(fresh).notifier);
        await store.load(fresh); // the choice for new chats is written first, then replaced
        await freshChoice.choose(ChatModelChoice(model: refusal.provider, name: refusal.name));
        await chat.sendMessage(userPrompt!, conversationId: fresh);
    }
  }

  /// The same question again, to be answered by Automatic: a new message, so the answer that was
  /// written without the person's documents stays.
  Future<void> _askAutomatic(WidgetRef ref) async {
    final id = message.conversationId;
    final chat = ref.read(chatViewModelProvider.notifier);
    await ref.read(chatModelChoiceProvider(id).notifier).choose(ChatModelChoice.automatic);
    await chat.sendMessage(userPrompt!, conversationId: id, agentId: message.agentId);
  }

  Future<void> _reportIssue(BuildContext context, WidgetRef ref) async {
    final messenger = ScaffoldMessenger.of(context);
    final recorded = context.l10n.chatIssueRecorded;
    final success = AuraPalette.of(context).success;
    await ref.read(chatRepositoryProvider).reportConnectionIssue(
          conversationId: message.conversationId,
          messageId: message.id,
        );
    messenger.showSnackBar(SnackBar(content: Text(recorded), backgroundColor: success));
  }

  /// The approval card for this reply. In the Engineer tab it also says when the call expires and
  /// withholds Approve while the computer that must run it cannot take it (see [approveBlockFor]).
  Widget _engineerApprovalCard(BuildContext context, WidgetRef ref, TurnMeta turnMeta) {
    final turnId = turnMeta.turnId ?? message.id;
    if (!engineerApproval) {
      return EngineerConfirmationCard(turnId: turnId, conversationId: message.conversationId);
    }
    final held = [
      for (final call in ref.watch(pendingConfirmationProvider))
        if (call.turnId == turnId) call,
    ];
    // Nothing is asked of the server or the computer for a reply with nothing held.
    if (held.isEmpty) {
      return EngineerConfirmationCard(
          turnId: turnId, conversationId: message.conversationId, approveDeny: true);
    }
    final serverExpiry = ref.watch(serverApprovalExpiriesProvider).value;
    final folders = ref.watch(hostFoldersProvider);
    final id = held.map((c) => c.approvalId).whereType<String>().firstOrNull;
    return EngineerConfirmationCard(
      turnId: turnId,
      conversationId: message.conversationId,
      approveDeny: true,
      // Said only when certain: a turn carrying a folder on the computer runs there or is refused
      // (ENG-B05). One without a folder may still reach a connected computer, so the card does
      // not guess; it would need the server to say where each held call runs.
      runsOn: turnMeta.workspaceRoot != null ? RunsOnComputer(turnMeta.workspaceRoot!) : null,
      expiresAt: approvalExpiry(
        serverExpiresAt: id == null ? null : serverExpiry?[id],
        raisedAt: message.createdAt,
      ),
      approveBlock: approveBlockFor(
        // A turn this phone ran on a computer carries its folder; a cloud or no-code turn does not.
        onComputer: turnMeta.workspaceRoot != null,
        computer: folders.hasError ? null : folders.value?.state,
        calls: held,
      ),
    );
  }

  /// A reply sits in a card in the chat look, and straight on the page in the Code look.
  Widget _replyFrame({required Widget child}) => engineerLayout
      ? Padding(
          key: const ValueKey('engineer-reply'),
          padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
          child: child,
        )
      : AuraCard(child: child);

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final formattedTime = DateFormat('jm').format(message.createdAt);
    final maxWidthFraction = MediaQuery.of(context).size.width < 768
        ? 0.85
        : 0.65;

    if (!isUser && isChatPlanLimitText(message.content)) {
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          margin: const EdgeInsets.only(bottom: AuraSpacing.lg),
          constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * maxWidthFraction),
          child: PlanLimitCard(text: message.content.substring(kChatPlanLimitPrefix.length + 2)),
        ),
      );
    }

    final refusal = isUser ? null : ChatModelRefusal.parse(message.content);
    if (refusal != null) {
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          margin: const EdgeInsets.only(bottom: AuraSpacing.lg),
          constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * maxWidthFraction),
          child: ChatModelRefusalCard(
            refusal: refusal,
            canRetry: _isLatestTurn(ref),
            offerNewChat: !engineerLayout && userPrompt != null,
            onWayOn: (way) => unawaited(_wayOn(context, ref, refusal, way)),
          ),
        ),
      );
    }

    if (!isUser && isChatLimitText(message.content)) {
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          margin: const EdgeInsets.only(bottom: AuraSpacing.lg),
          constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * maxWidthFraction),
          child: ChatLimitCard(
            retryAt: chatLimitRetryAt(message.content),
            canRetry: _isLatestTurn(ref),
            onRetry: () => _retry(ref),
            onReport: () => unawaited(_reportIssue(context, ref)),
          ),
        ),
      );
    }

    if (!isUser && isChatConnectionErrorText(message.content)) {
      final canRetry = _isLatestTurn(ref);
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: Container(
          margin: const EdgeInsets.only(bottom: AuraSpacing.lg),
          constraints: BoxConstraints(
            maxWidth: MediaQuery.of(context).size.width * maxWidthFraction,
          ),
          child: AuraCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Icon(Icons.cloud_off, color: palette.danger, size: 20),
                    const SizedBox(width: AuraSpacing.sm),
                    Expanded(
                      child: Text(
                        context.l10n.chatCloudUnavailableTitle,
                        style: TextStyle(
                          fontWeight: FontWeight.bold,
                          color: palette.textPrimary,
                          fontSize: 14,
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: AuraSpacing.sm),
                Text(
                  canRetry
                      ? context.l10n.chatCloudUnavailableBody
                      : context.l10n.chatRetryOnlyLatestTurn,
                  style: TextStyle(
                    color: palette.textSecondary,
                    fontSize: 13,
                    height: 1.4,
                  ),
                ),
                const SizedBox(height: AuraSpacing.md),
                Wrap(
                  spacing: AuraSpacing.sm,
                  runSpacing: AuraSpacing.sm,
                  children: [
                    if (canRetry)
                      AuraButton(
                        label: context.l10n.retry,
                        icon: Icons.refresh,
                        onPressed: () => _retry(ref),
                      ),
                    AuraButton(
                      label: context.l10n.chatReportIssue,
                      icon: Icons.bug_report_outlined,
                      variant: AuraButtonVariant.secondary,
                      onPressed: () => unawaited(_reportIssue(context, ref)),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      );
    }

    final isStreaming =
        !isUser && ref.watch(streamingMessageIdProvider(message.conversationId)) == message.id;
    final showSkeleton = isStreaming && message.content.isEmpty;
    final citations = isUser
        ? const <String>[]
        : userFacingCitations(_decodeCitations());
    final toolCalls = isUser
        ? const <Map<String, dynamic>>[]
        : _decodeToolCalls();
    final agentId = message.agentId;
    final turnMeta = TurnMeta.decode(message.turnMetaJson);
    // One readable card per file or document (2026-12-20): the server's `sources`, or the same
    // built from the citations of an answer saved before it sent them.
    final sources = isUser
        ? const <TurnSource>[]
        : (turnMeta.sources.isNotEmpty ? turnMeta.sources : legacySources(citations, answer: message.content));
    // A reply's steps show as one message each above the answer (not in the Code screens' rows).
    final stepMessages = !isUser && !engineerLayout && turnMeta.steps.isNotEmpty;
    // The tool chips say the same as the tool steps, so they go once the steps carry the tools.
    final toolsAsSteps = stepMessages && turnMeta.steps.any((s) => s.tool != null);
    // No page opened: the card above the answer says it, so the same line is not read twice.
    final notOpened = !isUser && !engineerLayout && WebNotOpenedCard.showsFor(turnMeta.web);
    final shownContent = notOpened ? turnMeta.web!.withoutNotice(message.content) : message.content;
    // ADR-079: an automatic turn is labelled with the agent the server picked to answer, once the
    // reply says so; until then (and for a turn that named its persona) with the one asked.
    final route = turnMeta.route;
    // A reply that carries on a held turn after approval is labelled with the agent that led it.
    final answeringId = route?.lead ??
        turnMeta.continuesAgent ??
        (agentId == kAutoAgentId ? (turnMeta.resolvedAgent ?? agentId) : agentId);
    final personaInfo = answeringId != null
        ? answeringAgentDisplay(answeringId, name: route?.leadAgent?.name)
        : null;
    final helperLabels = [
      for (final helper in route?.helpers ?? const <TurnRouteAgent>[])
        if (helper.helped) answeringAgentDisplay(helper.id, name: helper.name).$1,
    ];
    // G-14a: whether this turn's held calls are on offer right now (live, or brought back after a
    // restart). A held turn with none left was answered, or outlived the server's TTL.
    final turnKey = turnMeta.turnId ?? message.id;
    final awaitingHere = !isUser &&
        turnMeta.needsConfirmation &&
        ref.watch(pendingConfirmationProvider.select((all) => all.any((c) => c.turnId == turnKey)));
    // ADR-031: the stored text ends in the "[N images attached]" marker; the bubble shows the
    // images (or a count) instead of the marker itself.
    final userImages = isUser
        ? splitImagesNote(message.content)
        : (text: message.content, imageCount: 0);

    return Align(
      alignment: isUser ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
      child: Padding(
        padding: const EdgeInsets.only(bottom: AuraSpacing.lg),
        child: ConstrainedBox(
        constraints: BoxConstraints(
          maxWidth:
              MediaQuery.of(context).size.width *
              (isUser ? 0.75 : (engineerLayout ? 1.0 : maxWidthFraction)),
        ),
        child: isUser
            ? Container(
                padding: const EdgeInsets.all(AuraSpacing.lg),
                decoration: BoxDecoration(
                  // Not brandGradient: that one is decorative and too light for body text (AA).
                  gradient: palette.userBubbleGradient,
                  // The square "tail" corner sits on the side the bubble is aligned to (end). The
                  // Code look is a flat bubble, rounded all round.
                  borderRadius: engineerLayout
                      ? BorderRadius.circular(AuraRadius.xl)
                      : const BorderRadiusDirectional.only(
                          topStart: Radius.circular(AuraRadius.lg),
                          topEnd: Radius.circular(AuraRadius.lg),
                          bottomStart: Radius.circular(AuraRadius.lg),
                          bottomEnd: Radius.circular(0),
                        ),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (userImages.imageCount > 0) ...[
                      SentImagesView(
                        messageId: message.id,
                        imageCount: userImages.imageCount,
                        foreground: palette.onUserBubble,
                      ),
                      const SizedBox(height: AuraSpacing.sm),
                    ],
                    Text(
                      userImages.text,
                      style: TextStyle(
                        color: palette.onUserBubble,
                        fontSize: 15,
                        height: 1.4,
                      ),
                    ),
                    if (!engineerLayout) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      Align(
                        alignment: AlignmentDirectional.bottomEnd,
                        child: Text(
                          formattedTime,
                          style: TextStyle(
                            fontSize: 10,
                            color: palette.onUserBubble.withValues(alpha: 0.85),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
              )
            : _replyFrame(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (personaInfo != null && !engineerLayout) ...[
                      PersonaBadge(
                        label: personaInfo.$1,
                        icon: personaInfo.$2,
                        helpers: helperLabels,
                        afterApproval: turnMeta.continuesAgent != null,
                      ),
                      const SizedBox(height: AuraSpacing.sm),
                    ],
                    // Only for a persona the turn named: an automatic turn answers with whichever
                    // agent the server picked, which is not a fallback.
                    if (!isStreaming &&
                        turnMeta.resolvedAgent != null &&
                        agentId != null &&
                        agentId != kAutoAgentId &&
                        turnMeta.resolvedAgent != agentId) ...[
                      _ResolvedAgentMismatchBanner(
                        requested: agentId,
                        resolved: turnMeta.resolvedAgent!,
                      ),
                      const SizedBox(height: AuraSpacing.sm),
                    ],
                    // One message per step, above the answer, while the work happens and after it
                    // (folded). The Code screens keep their own rows below.
                    if (stepMessages) ...[
                      StepMessages(
                        steps: turnMeta.steps,
                        live: isStreaming,
                        plannedSteps: turnMeta.plan.length,
                        awaitingApproval: awaitingHere,
                        approved: turnMeta.continuedBelow,
                        outputScope: message.id,
                        elapsedMs: turnMeta.elapsedMs,
                        usedDocuments: splitSources(sources).shown.any((s) => !s.isChatFile),
                        web: turnMeta.web,
                      ),
                      const SizedBox(height: AuraSpacing.sm),
                    ],
                    if (notOpened) ...[
                      WebNotOpenedCard(look: turnMeta.web!),
                      const SizedBox(height: AuraSpacing.sm),
                    ],
                    if (showSkeleton && turnMeta.smallBackup)
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          const StreamingMessageSkeleton(),
                          const SizedBox(height: AuraSpacing.sm),
                          Text(
                            context.l10n.chatSmallBackupAnswering,
                            key: const Key('chat-small-backup'),
                            style: TextStyle(color: palette.textSecondary, fontSize: 13, height: 1.4),
                          ),
                        ],
                      )
                    else if (showSkeleton)
                      const StreamingMessageSkeleton()
                    else if (!isStreaming &&
                        message.content.trim().isEmpty &&
                        turnMeta.needsConfirmation)
                      // The card is below; if it is gone without an answer, the approval expired
                      // (no Retry: it would resend the message as a new turn).
                      awaitingHere
                          ? _AwaitingConfirmationHint(text: context.l10n.chatAwaitingConfirmation)
                          : turnMeta.confirmationResolved
                              ? const SizedBox.shrink()
                              : _AwaitingConfirmationHint(text: context.l10n.chatApprovalExpiredNotice)
                    else if (!isStreaming && message.content.trim().isEmpty)
                      EmptyAnswerRetryCard(
                        onRetry: _isLatestTurn(ref) ? () => _retry(ref) : null,
                      )
                    else
                      // The message reads in its own direction (first strong letter outside
                      // code); its fenced code blocks stay left-to-right (text_direction.dart).
                      Directionality(
                        textDirection: directionOfText(shownContent) ?? Directionality.of(context),
                        child: AnswerMarkdown(
                          data: linkSourceMarkers(_answerText(context, shownContent, sources), sources),
                          onSource: (n) {
                            final source = sources.where((s) => s.n == n).firstOrNull;
                            if (source != null) showAnswerSource(context, source, turnMeta.chatFiles);
                          },
                          streaming: isStreaming,
                        ),
                      ),
                    if (toolCalls.isNotEmpty && !toolsAsSteps) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      ToolCallChips(
                        toolCalls: toolCalls,
                        catalog: ref.watch(toolCatalogProvider).value ?? ToolCatalog.empty,
                        engineerRows: engineerLayout,
                        live: isStreaming,
                        outputScope: message.id,
                      ),
                    ],
                    // What the Engineer changed, once its answer is in: each file, and every change.
                    if (stepMessages && !isStreaming) FilesChangedCard(steps: turnMeta.steps),
                    // The files this turn made (ADR-084), one card each, as soon as a step reports one.
                    if (turnMeta.displayFiles.isNotEmpty)
                      GeneratedFilesList(
                        files: turnMeta.displayFiles,
                        onMakeAnother: (file) => _makeAnother(context, ref, file),
                      ),
                    if (turnMeta.steps.isNotEmpty && !stepMessages) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      StepLogPanel(
                        steps: turnMeta.steps,
                        live: isStreaming,
                        showCount: engineerLayout,
                        awaitingApproval: isStreaming || awaitingHere,
                        approved: turnMeta.continuedBelow,
                        mode: ref.watch(stepViewModeProvider),
                        onModeChanged: ref.read(stepViewModeProvider.notifier).choose,
                      ),
                    ],
                    // What the person added while it worked, and in the Code screens the turn's result on
                    // one card.
                    if (turnMeta.steered.isNotEmpty) SteeredNotes(texts: turnMeta.steered),
                    if (engineerLayout && !isStreaming)
                      TurnResultCard.ofSteps(turnMeta.steps, onDraftPullRequest: onDraftPullRequest),
                    // Only once the turn has finished: mid-stream, a step that
                    // has not completed yet is simply a step in progress.
                    if (!isStreaming)
                      if (FolderNoAnswerCard.reasonIn(turnMeta) case final reason?)
                        FolderNoAnswerCard(
                          reason: reason,
                          onRetry: _isLatestTurn(ref) &&
                                  ref.watch(streamingMessageIdProvider(message.conversationId)) == null
                              ? () => _retry(ref)
                              : null,
                          onOpenFileAccess: localDaemonAvailable()
                              ? () => unawaited(GoRouter.of(context).push('/engineer-daemon'))
                              : null,
                        ),
                    if (showIncompletePlanNotice(turnMeta, isStreaming: isStreaming))
                      IncompletePlanNotice(plan: turnMeta.planToExplain),
                    // The person approved this turn's calls and the work carried on in the next reply.
                    if (!isStreaming && turnMeta.continuedBelow) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      _AwaitingConfirmationHint(
                        key: const Key('approved-continued-below'),
                        text: context.l10n.chatApprovedContinuedBelow,
                        icon: Icons.south_rounded,
                      ),
                    ],
                    if (!isStreaming) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      _engineerApprovalCard(context, ref, turnMeta),
                    ],
                    // A skill found online for this request, waiting for the person's approval
                    // (ADR-076). Approve on the newest reply runs the request again with it.
                    if (!isStreaming && turnMeta.offersSkillProposal) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      SkillProposalCard(
                        proposal: turnMeta.skillProposal!,
                        onResolved: () =>
                            ref.read(chatRepositoryProvider).markSkillProposalResolved(message.id),
                        onRunAgain: _isLatestTurn(ref) &&
                                ref.watch(streamingMessageIdProvider(message.conversationId)) == null
                            ? () => _retry(ref)
                            : null,
                      ),
                    ],
                    if (sources.isNotEmpty) ...[
                      const SizedBox(height: AuraSpacing.sm),
                      AnswerSourcesView(sources: sources, chatFiles: turnMeta.chatFiles),
                    ],
                    if (!isStreaming && WebShutLine.showsFor(turnMeta.web)) WebShutLine(look: turnMeta.web!),
                    if (!isStreaming)
                      TurnStatusRow(
                        meta: turnMeta,
                        onAskAutomatic: userPrompt != null && _isLatestTurn(ref)
                            ? () => unawaited(_askAutomatic(ref))
                            : null,
                      ),
                    if (!isStreaming && turnMeta.loopNotes.isNotEmpty)
                      LoopNotesRow(notes: turnMeta.loopNotes),
                    const SizedBox(height: AuraSpacing.sm),
                    Row(
                      children: [
                        if (turnMeta.turnId != null && !isStreaming)
                          IconButton(
                            tooltip: context.l10n.chatRateAnswer,
                            visualDensity: VisualDensity.compact,
                            icon: Icon(Icons.thumb_up_outlined, size: 18, color: palette.textSecondary),
                            onPressed: () => showFeedbackSheet(
                              context: context,
                              ref: ref,
                              turnId: turnMeta.turnId!,
                              prompt: userPrompt,
                              response: message.content,
                            ),
                          ),
                        // Copy what the bubble shows (the localized notice for a withheld or
                        // blocked answer, not the internal marker text).
                        if (!isStreaming && message.content.trim().isNotEmpty)
                          IconButton(
                            tooltip: context.l10n.commonCopy,
                            visualDensity: VisualDensity.compact,
                            icon: Icon(Icons.content_copy_outlined, size: 18, color: palette.textSecondary),
                            onPressed: () async {
                              final text = _answerText(context, message.content, sources);
                              final copied = context.l10n.commonCopied;
                              await Clipboard.setData(ClipboardData(text: text));
                              if (context.mounted) {
                                AuraSnackbar.show(context, message: copied, kind: AuraSnackbarKind.success);
                              }
                            },
                          ),
                        // Retry the newest answer even when it succeeded (audit F4): the same
                        // resend as a failed turn's, which replaces this reply once the new one is
                        // accepted. Not on a turn waiting for an approval: that would resend the
                        // request the user has not answered yet.
                        if (!isStreaming &&
                            message.content.trim().isNotEmpty &&
                            !turnMeta.needsConfirmation &&
                            _isLatestTurn(ref))
                          IconButton(
                            key: const ValueKey('chat-retry-answer'),
                            tooltip: context.l10n.chatRetryAnswer,
                            visualDensity: VisualDensity.compact,
                            icon: Icon(Icons.refresh, size: 18, color: palette.textSecondary),
                            onPressed: ref.watch(streamingMessageIdProvider(message.conversationId)) != null
                                ? null
                                : () => _retry(ref),
                          ),
                        if (!isStreaming && message.content.trim().isNotEmpty)
                          VoicePlaybackButton(text: message.content),
                        const Spacer(),
                        Text(
                          formattedTime,
                          style: TextStyle(
                            fontSize: 10,
                            color: palette.textSecondary,
                          ),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
        ),
      ),
    );
  }
}

/// Shown when the backend answered with a different persona than the one requested --
/// `AgentRegistry.resolve()` silently falls back to the orchestrator when the caller lacks a
/// persona's required capability, with no error anywhere else in the response. Only a surface
/// that names its persona can meet this: chat lets the server pick (ADR-079).
class _ResolvedAgentMismatchBanner extends StatelessWidget {
  const _ResolvedAgentMismatchBanner({required this.requested, required this.resolved});

  final String requested;
  final String resolved;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final (requestedLabel, _) = personaDisplay(requested);
    final (resolvedLabel, _) = personaDisplay(resolved);
    return Container(
      padding: const EdgeInsets.all(AuraSpacing.sm),
      decoration: BoxDecoration(
        color: palette.warning.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(AuraRadius.sm),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline, size: 16, color: palette.warning),
          const SizedBox(width: AuraSpacing.xs),
          Expanded(
            child: Text(
              context.l10n.chatPersonaFallback(resolvedLabel, requestedLabel),
              style: TextStyle(color: palette.textSecondary, fontSize: 12, height: 1.4),
            ),
          ),
        ],
      ),
    );
  }
}

/// Shown instead of [EmptyAnswerRetryCard] when a turn ended with no text because it is
/// waiting on the user to confirm a proposed tool action, not because it failed outright --
/// retrying would just resend the same unconfirmed request.
class _AwaitingConfirmationHint extends StatelessWidget {
  const _AwaitingConfirmationHint({super.key, required this.text, this.icon = Icons.pending_actions_outlined});

  final String text;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 16, color: palette.textSecondary),
        const SizedBox(width: 6),
        Expanded(
          child: Text(
            text,
            style: TextStyle(color: palette.textSecondary, fontSize: 13, height: 1.4),
          ),
        ),
      ],
    );
  }
}


/// An answer's markdown as the chat draws it: formulas as maths, and closed fenced code blocks
/// left-to-right whatever the message's direction: in a right-to-left paragraph a line like `foo();` would show its trailing
/// punctuation on the wrong side (docs/plans/arabic-language_plan.md, stage 2). Prose between
/// the blocks renders through [MarkdownBody] as before; an unclosed fence (mid-stream) is a code
/// block to the end. Tables get [AnswerTable], which stacks rows on a phone.
class AnswerMarkdown extends StatelessWidget {
  const AnswerMarkdown({super.key, required this.data, this.streaming = false, this.onSource});

  final String data;

  /// Whether more of [data] is on its way (a formula with no end yet is not shown as code).
  final bool streaming;

  /// A tapped `[n]` source marker (`aura-source:n`, answer_sources.dart).
  final void Function(int n)? onSource;

  void _tapLink(BuildContext context, String text, String? href) {
    if (href != null && href.startsWith('aura-source:')) {
      final n = int.tryParse(href.substring('aura-source:'.length));
      if (n != null) onSource?.call(n);
      return;
    }
    openGatedMarkdownLink(context, text, href);
  }

  static MarkdownStyleSheet _style(AuraPalette palette) => MarkdownStyleSheet(
        p: TextStyle(color: palette.textPrimary, fontSize: 15, height: 1.4),
        // A real monospace stack (Courier is missing on Android and most Linux, where columns fell
        // back to a proportional font), in the body colour: amber read as "something is wrong".
        code: AuraTypography.code(palette, fontSize: 13).copyWith(backgroundColor: palette.surfaceVariant),
        codeblockDecoration: BoxDecoration(
          color: palette.background,
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          border: Border.all(color: palette.border),
        ),
      );

  @override
  Widget build(BuildContext context) {
    void tap(String text, String? href, String _) => _tapLink(context, text, href);
    final styleSheet = _style(AuraPalette.of(context));
    Widget prose(String text) => MathMarkdownBody(
          data: text,
          styleSheet: styleSheet,
          streaming: streaming,
          sizedImageBuilder: gatedMarkdownImage,
          onTapLink: tap,
        );
    Widget codeBlock(String language, String code) => LtrContent(
          child: ChatCodeBlock(
            language: language,
            code: code,
            decoration: styleSheet.codeblockDecoration,
            style: styleSheet.code,
          ),
        );
    final segments = splitAnswer(data);
    if (segments.length == 1 && segments.single is ProseSegment) return prose(data);

    // Fences are read line by line (answer_segments.dart), so a four-backtick block that shows
    // markdown with code inside stays one block instead of spilling its inner code as prose.
    final children = <Widget>[
      for (final segment in segments)
        switch (segment) {
          ProseSegment(:final text) => prose(text),
          TableSegment() => Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
              child: AnswerTable(
                table: segment,
                styleSheet: styleSheet,
                imageBuilder: gatedMarkdownImage,
                codeBuilder: codeBlock,
                onTapLink: tap,
              ),
            ),
          // A fence named "math" holds a formula, as on GitHub.
          CodeSegment(language: 'math', :final code) when code.trim().isNotEmpty =>
            DisplayMath(tex: code.trim(), style: styleSheet.p!),
          CodeSegment(:final language, :final code) => Padding(
              padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
              child: codeBlock(language, code),
            ),
        },
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
  }
}

/// One closed fenced code block in an answer: a header with the fence's language (when it names
/// one) and a Copy button, over the code itself. Copy puts exactly the block's text on the
/// clipboard, without the fences or the language tag.
class ChatCodeBlock extends StatelessWidget {
  const ChatCodeBlock({
    super.key,
    required this.language,
    required this.code,
    this.decoration,
    this.style,
  });

  final String language;
  final String code;
  final Decoration? decoration;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Container(
      width: double.infinity,
      clipBehavior: Clip.hardEdge,
      decoration: decoration,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Container(
            padding: const EdgeInsetsDirectional.only(start: AuraSpacing.sm),
            decoration: BoxDecoration(
              color: palette.surfaceVariant,
              border: Border(bottom: BorderSide(color: palette.border)),
            ),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    language,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: AuraTypography.code(palette, color: palette.textSecondary, fontSize: 11),
                  ),
                ),
                IconButton(
                  key: const ValueKey('chat-code-copy'),
                  tooltip: l10n.commonCopy,
                  visualDensity: VisualDensity.compact,
                  icon: Icon(Icons.content_copy_outlined, size: 16, color: palette.textSecondary),
                  onPressed: () async {
                    final copied = l10n.commonCopied;
                    await Clipboard.setData(ClipboardData(text: code));
                    if (context.mounted) {
                      AuraSnackbar.show(context, message: copied, kind: AuraSnackbarKind.success);
                    }
                  },
                ),
              ],
            ),
          ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.all(AuraSpacing.sm),
            child: Builder(builder: (context) {
              final spans = highlightCode(
                code,
                language,
                chatSyntaxColors(palette, Theme.of(context).brightness),
              );
              if (spans == null) return Text(code, style: style);
              return Text.rich(
                key: const ValueKey('chat-code-highlighted'),
                TextSpan(style: style, children: spans),
              );
            }),
          ),
        ],
      ),
    );
  }
}
