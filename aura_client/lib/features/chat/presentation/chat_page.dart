import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/database/database.dart';

import '../../engineering/presentation/engineer_consent_sheet.dart';
import '../data/active_agent.dart';
import '../data/chat_repository.dart';
import '../data/engineer_remote_folder.dart';
import 'chat_return.dart';
import 'chat_scroll.dart';
import 'chat_view_model.dart';
import 'widgets/chat_composer.dart';
import 'widgets/chat_header.dart';
import 'widgets/chat_sidebar.dart';
import 'widgets/context_meter.dart';
import 'widgets/plan_notice_line.dart';
import 'widgets/continue_last_chat.dart';
import 'widgets/empty_state_chat.dart';
import 'widgets/engineer_desktop_bar.dart';
import 'widgets/message_bubble.dart';
import 'widgets/pending_actions_card.dart';
import 'widgets/server_approvals_banner.dart';
import 'widgets/session_inspector.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/l10n/l10n.dart';
import '../../workspaces/presentation/over_limit_banner.dart';
import 'widgets/chat_model_chip.dart';

/// "Copilot" -- chat, rebuilt on the V2 design system.
///
/// Locally scoped to [AuraThemeV2] via the [Theme] wrapper in [build] rather
/// than flipping the app-wide theme, matching how home_page.dart/
/// settings_page.dart already do this (see Doc/V2_BLUEPRINT.md §13 Phase 2 --
/// a deliberate incremental migration, not a big-bang swap).
class ChatPage extends ConsumerStatefulWidget {
  final String? initialQuery;

  const ChatPage({super.key, this.initialQuery});

  @override
  ConsumerState<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends ConsumerState<ChatPage> {
  final _messageController = TextEditingController();
  final _scrollController = StickyBottomController();
  final _scaffoldKey = GlobalKey<ScaffoldState>();

  /// Tells a return to the app that there is unsent text here (chat_return.dart).
  late final ChatDraftProbe _draftProbe;
  bool _hasDraft() => _messageController.text.trim().isNotEmpty;

  /// Whether the session details panel is open beside the conversation (wide windows only).
  bool _inspectorOpen = false;

  /// Phones keep the drawer and the conversation alone; wider windows get the list beside it, and
  /// at [AuraWorkspaceShell.minWidthForInspector] the session details when they are open.
  Widget _workspace({
    required bool isMobile,
    required Widget sidebar,
    required Widget inspector,
    required Widget center,
  }) {
    if (isMobile) return center;
    return AuraWorkspaceShell(
      sidebar: sidebar,
      center: center,
      inspector: inspector,
      inspectorOpen: _inspectorOpen,
    );
  }

  @override
  void initState() {
    super.initState();
    _draftProbe = ref.read(chatDraftProbeProvider)..attach(_hasDraft);
    final q = widget.initialQuery?.trim();
    if (q == null || q.isEmpty) return;
    _messageController.text = q;
    WidgetsBinding.instance.addPostFrameCallback((_) => _consumeInitialQuery(q));
  }

  /// Auto-sends the Home capture-bar query once. [ChatUiState.consumedInitialQuery]
  /// prevents a second send on rebuild; we intentionally do not call [GoRouter.go]
  /// here because re-navigating to `/chat` would dispose this page mid-callback.
  Future<void> _consumeInitialQuery(String query) async {
    if (!mounted) return;
    // The query stays in the composer when the user declines the Engineer notice.
    if (!await _engineerConsentGiven() || !mounted) return;
    _messageController.clear();
    final root = _remoteWorkspaceRoot();
    unawaited(ref
        .read(chatViewModelProvider.notifier)
        .consumeInitialQuery(query, workspaceRoot: root, desktopTaskIsolation: root != null));
  }

  @override
  void dispose() {
    _draftProbe.detach(_hasDraft);
    _messageController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  void _scrollToBottom() => _scrollController.scrollToEnd();

  /// WP8 (D-10): an Engineer turn from here works in the folder the desktop bar shows, on the
  /// user's own computer. Null for any other persona, and whenever the computer offers none.
  String? _remoteWorkspaceRoot() => ref.read(activeAgentIdProvider) == kEngineerAgentId
      ? ref.read(engineerRemoteWorkspaceRootProvider)
      : null;

  /// D-03: an Engineer send waits for consent. Any other persona sends at once, with no request.
  Future<bool> _engineerConsentGiven() async {
    if (ref.read(activeAgentIdProvider) != kEngineerAgentId) return true;
    return ensureEngineerConsent(context, ref);
  }

  Future<void> _sendMessage() async {
    final text = _messageController.text;
    final chat = ref.read(chatViewModelProvider);
    final conversationId = ref.read(activeConversationIdProvider);
    final isStreaming = ref.read(streamingMessageIdProvider(conversationId)) != null;
    final hasImages = ref.read(pendingChatImagesProvider(conversationId)).isNotEmpty;
    if (!chat.canSend(text, conversationId: conversationId, isStreaming: isStreaming, hasImages: hasImages)) return;
    // Before the composer is cleared: after "Not now" the message is still there to send later.
    if (!await _engineerConsentGiven() || !mounted) return;

    _messageController.clear();
    if (mounted) FocusScope.of(context).unfocus();

    // WP4 (D-09): work on the user's computer happens in the conversation's own git worktree.
    final root = _remoteWorkspaceRoot();
    final sent = await ref
        .read(chatViewModelProvider.notifier)
        .sendMessage(
          text,
          conversationId: conversationId,
          agentId: ref.read(activeAgentIdProvider),
          workspaceRoot: root,
          desktopTaskIsolation: root != null,
        );
    if (!sent || !mounted) return;
    Future.delayed(const Duration(milliseconds: 100), () {
      if (mounted) _scrollToBottom();
    });
  }

  @override
  Widget build(BuildContext context) {
    return _buildScaffold(context);
  }

  Widget _buildScaffold(BuildContext context) {
    final palette = AuraPalette.of(context);
    final activeSessionId = ref.watch(activeConversationIdProvider);
    final messagesAsync = ref.watch(chatMessagesStreamProvider(activeSessionId));
    // G-14a: a confirmation still waiting from before a restart comes back with its card.
    ref.watch(pendingConfirmationRehydrationProvider(activeSessionId));
    final visibleLimit = ref.watch(chatVisibleMessageLimitProvider(activeSessionId));
    final sessionsAsync = ref.watch(conversationsStreamProvider);
    final isMobile = MediaQuery.of(context).size.width < 768;
    final agentId = ref.watch(activeAgentIdProvider);
    final isEngineer = agentId == kEngineerAgentId;
    // An empty conversation is Home: the composer is drawn as its rounded box, with the disclaimer
    // under it (navy redesign). Not while the messages are still loading.
    final isHome = messagesAsync.asData?.value.isEmpty ?? false;

    ref.listen<AsyncValue<List<Message>>>(
      chatMessagesStreamProvider(activeSessionId),
      (previous, next) {
        final messages = next.asData?.value;
        if (messages == null || messages.isEmpty || !mounted) return;
        // "Load earlier messages" also emits a new list (grown at the front) -- only auto-scroll
        // when the newest message actually changed, not on every emission, or loading history
        // would immediately yank the view back to the bottom.
        final previousMessages = previous?.asData?.value;
        final previousLast = (previousMessages != null && previousMessages.isNotEmpty)
            ? previousMessages.last
            : null;
        if (previousLast != null && previousLast.id == messages.last.id) {
          // The newest message grew (a streamed answer): follow it, unless the reader has
          // scrolled up to read something earlier.
          _scrollController.followIfPinned();
          return;
        }
        WidgetsBinding.instance.addPostFrameCallback((_) {
          if (mounted) _scrollToBottom();
        });
      },
    );

    return EngineerConsentPromptListener(
      child: ChatModelPromptListener(child: Scaffold(
        key: _scaffoldKey,
        backgroundColor: palette.background,
        drawer: isMobile
            ? Drawer(
                child: ChatSidebar(
                  activeSessionId: activeSessionId,
                  sessionsAsync: sessionsAsync,
                  isMobile: true,
                ),
              )
            : null,
        body: _workspace(
          isMobile: isMobile,
          sidebar: ChatSidebar(
            activeSessionId: activeSessionId,
            sessionsAsync: sessionsAsync,
            isMobile: false,
          ),
          inspector: SessionInspector(conversationId: activeSessionId),
          center: Container(
                decoration: BoxDecoration(
                  gradient: RadialGradient(
                    center: const Alignment(-0.6, -0.6),
                    radius: 1.4,
                    colors: [palette.brand.withValues(alpha: 0.05), Colors.transparent],
                  ),
                ),
                child: Column(
                  children: [
                    ChatHeader(
                      isMobile: isMobile,
                      onOpenDrawer: () => _scaffoldKey.currentState?.openDrawer(),
                      inspectorOpen: _inspectorOpen,
                      onToggleInspector: isMobile || !AuraWorkspaceShell.fitsInspector(MediaQuery.sizeOf(context).width)
                          ? null
                          : () => setState(() => _inspectorOpen = !_inspectorOpen),
                      // Once the chat has started the settings leave the box for this button.
                      settingsConversationId: isHome ? null : activeSessionId,
                    ),
                    Expanded(
                      // Web: a readable column in the middle of a wide window. A no-op elsewhere.
                      child: AuraReadableWidth(child: messagesAsync.when(
                        data: (messages) {
                          if (messages.isEmpty) {
                            return EmptyStateChat(
                              onSuggestionSelected: (prompt) => _messageController.text = prompt,
                              // A wide window has the list of chats beside it.
                              lastChat: isMobile ? ContinueLastChat(activeSessionId: activeSessionId) : null,
                            );
                          }

                          // A full page came back, so there may be older messages this query
                          // didn't fetch (see ChatVisibleMessageLimit's paging, added to bound
                          // how many encrypted rows get decrypted on first load of a long
                          // conversation). Fewer than the limit means history is exhausted.
                          final hasMoreHistory = messages.length >= visibleLimit;
                          // Each reply's prompt (for feedback), worked out once per list rather than
                          // by scanning back from every row on every build (audit F8).
                          final promptFor = <String, String>{};
                          String? lastUser;
                          for (final m in messages) {
                            if (m.role == 'user') {
                              lastUser = m.content;
                            } else if (lastUser != null) {
                              promptFor[m.id] = lastUser;
                            }
                          }
                          final itemCount = messages.length + (hasMoreHistory ? 1 : 0);

                          // Selectable, so any part of an answer can be copied (a browser and a
                          // desktop window have no other way to get text out of the app).
                          final list = SelectionArea(child: ListView.builder(
                            controller: _scrollController,
                            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xl, vertical: AuraSpacing.lg),
                            itemCount: itemCount,
                            itemBuilder: (context, index) {
                              if (hasMoreHistory && index == 0) {
                                return Padding(
                                  padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                                  child: Center(
                                    child: TextButton(
                                      onPressed: () => ref
                                          .read(chatVisibleMessageLimitProvider(activeSessionId).notifier)
                                          .loadMore(),
                                      child: Text(context.l10n.chatLoadEarlier),
                                    ),
                                  ),
                                );
                              }
                              final msg = messages[hasMoreHistory ? index - 1 : index];
                              return MessageBubble(
                                message: msg,
                                isUser: msg.role == 'user',
                                userPrompt: promptFor[msg.id],
                              );
                            },
                          ));
                          // While AURA answers, scrolling up shows a Latest button to come back.
                          return Stack(
                            children: [
                              list,
                              PositionedDirectional(
                                start: 0,
                                end: 0,
                                bottom: AuraSpacing.md,
                                child: Center(
                                  child: JumpToLatestButton(
                                    controller: _scrollController,
                                    working: ref.watch(streamingMessageIdProvider(activeSessionId)) != null,
                                  ),
                                ),
                              ),
                            ],
                          );
                        },
                        loading: () => Center(child: CircularProgressIndicator(color: palette.brand)),
                        error: (err, _) => Center(
                          child: AuraFailureView(
                            failure: AuraFailure.from(err),
                            // A local database error has no wording a user should see.
                            showDetail: false,
                            onRetry: () => ref.invalidate(chatMessagesStreamProvider(activeSessionId)),
                          ),
                        ),
                      )),
                    ),
                    PendingActionsCard(conversationId: activeSessionId),
                    // Audit E3: held calls of this chat raised on another device.
                    AuraReadableWidth(
                      child: ServerApprovalsBanner(conversationId: activeSessionId, agentId: agentId),
                    ),
                    // WP-6 (UX-020): a workspace over its seats is read-only, and one over its
                    // storage takes no uploads; say so before either is refused.
                    const AuraReadableWidth(child: OverLimitChatBanner()),
                    // WP8: which folder on the user's computer an Engineer turn works in.
                    if (isEngineer) const EngineerDesktopBar(),
                    // 2026-12-20: once the context is nearly full, say so and offer a new chat.
                    if (!isHome)
                      AuraReadableWidth(
                        child: ContextMeterWarning(conversationId: activeSessionId, controller: _messageController),
                      ),
                    // 2026-12-28: once 80% of the plan's allowance is used, say what is left.
                    if (!isHome) AuraReadableWidth(child: PlanNoticeLine(conversationId: activeSessionId)),
                    AuraReadableWidth(
                      child: ChatComposer(
                        controller: _messageController,
                        isMobile: isMobile,
                        onSend: _sendMessage,
                        conversationId: activeSessionId,
                        agentId: agentId,
                        pill: isHome,
                      ),
                    ),
                    if (isHome) const AuraReadableWidth(child: HomeDisclaimer()),
                  ],
                ),
              ),
        ),
      )),
    );
  }
}
