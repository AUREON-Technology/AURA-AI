import 'dart:async';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/chat_files/chat_files.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../../calendar/data/calendar_repository.dart';
import '../../finance/data/finance_repository.dart';
import '../../health/data/health_repository.dart';
import '../../sync/sync_engine.dart';
import '../../tasks/data/task_repository.dart';
import '../data/chat_repository.dart';
import '../data/turn_meta.dart';
import 'pending_actions_executor.dart';

/// What an image-only message asks, in the language on screen when it is sent.
String get kDefaultImageQuestion => currentL10n.chatDefaultImageQuestion;

@immutable
class ChatUiState {
  final bool useRag;
  final bool useMemory;
  final bool useTools;
  /// Conversations with a send still being carried out; each locks only its own composer.
  final Set<String> sendingIn;
  final bool consumedInitialQuery;

  /// Suggested actions are being carried out (F20): Approve shows a spinner and a second tap is
  /// ignored rather than creating every task and expense twice.
  final bool approvingActions;

  const ChatUiState({
    this.useRag = true,
    this.useMemory = true,
    this.useTools = true,
    this.sendingIn = const {},
    this.consumedInitialQuery = false,
    this.approvingActions = false,
  });

  bool composerLocked(String conversationId, {required bool isStreaming}) =>
      sendingIn.contains(conversationId) || isStreaming;

  /// Text, or at least one attached image, and nothing already in flight in that conversation.
  bool canSend(String text, {required String conversationId, required bool isStreaming, bool hasImages = false}) {
    if (composerLocked(conversationId, isStreaming: isStreaming)) return false;
    return text.trim().isNotEmpty || hasImages;
  }

  bool canConsumeInitialQuery(String? query) {
    if (consumedInitialQuery) return false;
    final trimmed = query?.trim();
    return trimmed != null && trimmed.isNotEmpty;
  }

  ChatUiState copyWith({
    bool? useRag,
    bool? useMemory,
    bool? useTools,
    Set<String>? sendingIn,
    bool? consumedInitialQuery,
    bool? approvingActions,
  }) {
    return ChatUiState(
      useRag: useRag ?? this.useRag,
      useMemory: useMemory ?? this.useMemory,
      useTools: useTools ?? this.useTools,
      sendingIn: sendingIn ?? this.sendingIn,
      consumedInitialQuery: consumedInitialQuery ?? this.consumedInitialQuery,
      approvingActions: approvingActions ?? this.approvingActions,
    );
  }
}

class ChatViewModel extends Notifier<ChatUiState> {
  @override
  ChatUiState build() => const ChatUiState();

  void _startSending(String conversationId) {
    state = state.copyWith(sendingIn: {...state.sendingIn, conversationId});
  }

  void _doneSending(String conversationId) {
    state = state.copyWith(sendingIn: {...state.sendingIn}..remove(conversationId));
  }

  void setUseRag(bool value) {
    state = state.copyWith(useRag: value);
  }

  void setUseMemory(bool value) {
    state = state.copyWith(useMemory: value);
  }

  void setUseTools(bool value) {
    state = state.copyWith(useTools: value);
  }

  void startNewSession() {
    final newId = 'session_${DateTime.now().millisecondsSinceEpoch}';
    // "Use for new chats too": written before the first message can be sent (the store waits for it).
    unawaited(ref.read(chatModelChoiceStoreProvider).start(newId));
    ref.read(activeConversationIdProvider.notifier).setSession(newId);
  }

  void selectSession(String sessionId) {
    ref.read(activeConversationIdProvider.notifier).setSession(sessionId);
  }

  /// Deleting the active session switches to a fresh session id rather than
  /// back to `default_session`:
  /// if the server has not confirmed clearing the deleted session's
  /// transcript yet (offline), reusing an id could still carry its history
  /// into the next turn (F-07).
  Future<void> deleteSession(String sessionId) async {
    if (ref.read(activeConversationIdProvider) == sessionId) startNewSession();
    await ref.read(chatRepositoryProvider).clearConversation(sessionId);
  }

  Future<void> synchronize() {
    return ref.read(syncEngineProvider.notifier).synchronize();
  }

  /// Auto-sends the Home capture-bar query once. Returns false if already consumed.
  /// [workspaceRoot] as for [sendMessage].
  Future<bool> consumeInitialQuery(String query, {String? workspaceRoot, bool desktopTaskIsolation = false}) async {
    if (!state.canConsumeInitialQuery(query)) return false;
    final sessionId = ref.read(activeConversationIdProvider);
    state = state.copyWith(consumedInitialQuery: true);
    _startSending(sessionId);
    try {
      await ref.read(chatRepositoryProvider).sendChatMessage(
            conversationId: sessionId,
            userContent: query.trim(),
            useRag: state.useRag,
            useMemory: state.useMemory,
            useTools: state.useTools,
            workspaceRoot: workspaceRoot,
            desktopTaskIsolation: desktopTaskIsolation,
          );
      return true;
    } finally {
      _doneSending(sessionId);
    }
  }

  /// Send-in-flight lock: ignores empty text and overlapping streams. Attached images
  /// (`pendingChatImagesProvider`) go with this message and are cleared once it is sent; with
  /// images and no text, the question defaults to [kDefaultImageQuestion].
  ///
  /// [conversationId] and [agentId] name where it goes and who answers, for a screen that is not
  /// the app's open chat (an Engineer session). Null means the active conversation and persona;
  /// naming them changes neither.
  ///
  /// [workspaceRoot] is the folder on the user's computer the turn works in: the Desktop IDE's
  /// active workspace root (FSA-006), or the folder a phone or web Engineer chat picked in its
  /// desktop bar (WP8). The backend forwards it to the paired daemon as the `cwd` of every
  /// command. Null from any surface without one.
  ///
  /// [desktopTaskIsolation] asks the daemon to do the turn's work in the conversation's own git
  /// worktree (WP4, D-09) -- every Engineer turn on the user's computer does.
  ///
  /// [remoteLinkId] marks a message the phone sent over Remote Control that the Desktop IDE
  /// relays: the server runs that turn under the phone's rules, not the desk's.
  Future<bool> sendMessage(
    String text, {
    String? conversationId,
    String? agentId,
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
    String? remoteLinkId,
  }) async {
    final String sessionId = conversationId ?? ref.read(activeConversationIdProvider);
    final isStreaming = ref.read(streamingMessageIdProvider(sessionId)) != null;
    final images = ref.read(pendingChatImagesProvider(sessionId));
    if (!state.canSend(text, conversationId: sessionId, isStreaming: isStreaming, hasImages: images.isNotEmpty)) {
      return false;
    }

    _startSending(sessionId);
    try {
      final trimmed = text.trim();
      ref.read(pendingChatImagesProvider(sessionId).notifier).clear();
      await ref.read(chatRepositoryProvider).sendChatMessage(
            conversationId: sessionId,
            userContent: trimmed.isEmpty ? kDefaultImageQuestion : trimmed,
            useRag: state.useRag,
            useMemory: state.useMemory,
            useTools: state.useTools,
            images: images,
            agentId: agentId,
            workspaceRoot: workspaceRoot,
            desktopTaskIsolation: desktopTaskIsolation,
            remoteLinkId: remoteLinkId,
          );
      // ADR-082: the server may have kept what it saw in the images as a file of this chat.
      if (images.isNotEmpty) await ref.read(chatFilesProvider(sessionId).notifier).refresh();
      return true;
    } finally {
      _doneSending(sessionId);
    }
  }

  /// Approves [calls] -- held calls of one turn, as one confirmation card shows them -- by their
  /// server-issued approval ids, never by tool name or by "the latest message" (F-04). Returns
  /// false, changing nothing, while that conversation still has a reply streaming.
  ///
  /// [remember] (ADR-085): the card's "Allow for this chat" / "Always allow" answers, sent with the
  /// approval so the server saves the rule.
  Future<bool> confirmTools(
    List<PendingToolCall> calls, {
    String? conversationId,
    List<ApprovalRemember> remember = const [],
  }) {
    final String sessionId = conversationId ?? ref.read(activeConversationIdProvider);
    return ref.read(chatRepositoryProvider).confirmPendingCalls(
          conversationId: sessionId,
          calls: calls,
          remember: remember,
        );
  }

  /// Sends free-text feedback on the held plan the given calls belong to; see
  /// [ChatRepository.revisePendingPlan].
  Future<PlanFeedbackOutcome> revisePlan(
    List<PendingToolCall> calls,
    String feedback, {
    String? conversationId,
  }) {
    return ref.read(chatRepositoryProvider).revisePendingPlan(
          conversationId: conversationId ?? ref.read(activeConversationIdProvider),
          calls: calls,
          feedback: feedback,
        );
  }

  /// Declines the given pending calls without sending anything to the backend -- their approval
  /// ids are never sent, so they never run, and the held turn expires server-side.
  /// Whether the server took the refusal; false means another device could still approve the
  /// call until it expires (ENG-C05), which the screen tells the person.
  Future<bool> rejectTools(List<PendingToolCall> calls) =>
      ref.read(chatRepositoryProvider).rejectPendingCalls(calls);

  void rejectPendingActions({String? conversationId}) {
    final String sessionId = conversationId ?? ref.read(activeConversationIdProvider);
    ref.read(pendingActionsProvider(sessionId).notifier).clear();
  }

  /// Carries out the suggested actions once. Returns null, doing nothing, while an approval is
  /// already running or when there is nothing to approve (F20): the actions are claimed before
  /// the first one runs, so a double tap cannot run them twice.
  Future<PendingActionsOutcome?> approvePendingActions({String? conversationId}) async {
    if (state.approvingActions) return null;
    final String sessionId = conversationId ?? ref.read(activeConversationIdProvider);
    final actions = ref.read(pendingActionsProvider(sessionId));
    if (actions.isEmpty) return null;
    state = state.copyWith(approvingActions: true);
    final executor = PendingActionsExecutor(
      addTask: ref.read(taskRepositoryProvider).addTask,
      addEvent: ({
        required String title,
        String? description,
        required DateTime startTime,
        required DateTime endTime,
      }) {
        return ref.read(calendarRepositoryProvider).addEvent(
              title: title,
              description: description,
              startTime: startTime,
              endTime: endTime,
            );
      },
      addTransaction: ref.read(financeRepositoryProvider).addTransaction,
      logWater: ref.read(healthRepositoryProvider).logWater,
      logSleep: ref.read(healthRepositoryProvider).logSleep,
      logCalories: ref.read(healthRepositoryProvider).logCalories,
      logExercise: ref.read(healthRepositoryProvider).logExercise,
      logWeight: ref.read(healthRepositoryProvider).logWeight,
    );
    try {
      return await executor.execute(actions);
    } finally {
      // Only these actions: a turn that arrived meanwhile may have suggested new ones.
      if (identical(ref.read(pendingActionsProvider(sessionId)), actions)) {
        ref.read(pendingActionsProvider(sessionId).notifier).clear();
      }
      state = state.copyWith(approvingActions: false);
    }
  }
}

final chatViewModelProvider = NotifierProvider<ChatViewModel, ChatUiState>(ChatViewModel.new);
