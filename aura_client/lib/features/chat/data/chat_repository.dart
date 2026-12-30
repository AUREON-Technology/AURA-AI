import 'dart:async';
import 'dart:convert';
import 'package:drift/drift.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/commit_consent.dart';
import 'package:aura_client/core/ai/chat_previous_agent.dart';
import 'package:aura_client/core/ai/chat_remote_relay.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/sync/remote_deletes.dart';
import 'package:aura_client/core/sync/sync_payloads.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/platform/open_chat_memory.dart';
import 'package:aura_client/core/platform/page_lifecycle.dart';
import 'active_agent.dart';
import 'chat_connection_error.dart';
import 'chat_opening.dart';
import 'live_command_output.dart';
import 'pending_action_types.dart';
import 'server_approvals.dart';
import 'session_steer.dart';
import 'tool_chips.dart';
import 'turn_meta.dart';
import '../../../core/ai/chat_model_choice.dart';
import '../../../core/ai/chat_plan_choice.dart';
import '../../../core/ai/chat_sources_choice.dart';

// `interrupted`: the stream ended early (Stop, a drop, or the idle timeout) and whatever text had
// arrived was kept, marked [TurnMeta.interrupted] -- never replaced by the error bubble.
/// `unavailable`: the backend refused the turn's content class (`capability_unavailable`, the
/// chat-only launch). Not a connection error, so it gets plain copy and no Retry card.
/// `consentRequired` / `quotaExhausted`: the Engineer refusals of D-03 and D-05
/// (`consent_required`, `user_quota_exhausted`, both `retryable: false`). Retrying reaches the
/// same refusal, so neither gets a Retry card: the first asks for consent, the second says when
/// the daily limit resets.
enum _SseSendOutcome {
  succeeded,
  failed,
  interrupted,
  unavailable,
  withheld,
  blocked,
  consentRequired,
  quotaExhausted,
  approvalExpired,
  planLimit,
  // The model the person chose for this chat needs their confirmation to receive the content
  // (`model_override_required`), or cannot answer (`model_unavailable`). Neither is retried as
  // sent, and no other model was tried.
  modelOverrideRequired,
  modelUnavailable,
}

class _SseResult {
  final _SseSendOutcome outcome;
  final String? message;
  final Object? details;
  const _SseResult(this.outcome, [this.message, this.details]);
}

/// The outcome for a refusal the server marks as needing something other than a retry, or null.
_SseSendOutcome? _engineerRefusal(String? errorKind) => switch (errorKind) {
      'consent_required' => _SseSendOutcome.consentRequired,
      'user_quota_exhausted' => _SseSendOutcome.quotaExhausted,
      // G-14b: an approval id the server no longer holds (expired after its TTL, already used,
      // or unknown). Retrying would resend the original message as a brand-new turn.
      'confirmation_invalid' => _SseSendOutcome.approvalExpired,
      'model_override_required' => _SseSendOutcome.modelOverrideRequired,
      'model_unavailable' => _SseSendOutcome.modelUnavailable,
      _ => null,
    };

/// How long the server keeps a held turn's approval ids (its confirmation TTL): a held call older
/// than this cannot be approved any more, so it is not offered again after a restart.
const kHeldTurnTtl = Duration(hours: 1);

/// How a plan-feedback comment (`POST /api/v3/chat/plan-feedback`) ended.
enum PlanFeedbackStatus {
  /// The planner rewrote the plan; the held calls were replaced and carry new approval ids.
  revised,

  /// Nothing changed (an approval, or a question): the held calls and their ids are as they were.
  unchanged,

  /// The held plan is gone: expired, already used, or not this person's (`409
  /// confirmation_invalid`). Approving it would fail the same way.
  expired,

  /// The plan cannot be revised (the revision allowance is used, or the planner could not do it).
  /// The original is untouched and can still be approved.
  notRevisable,

  /// Anything else: no network, a server error, a bad request. The original is untouched.
  failed,
}

class PlanFeedbackOutcome {
  const PlanFeedbackOutcome(this.status, {this.note, this.approved = false, this.calls = const []});

  final PlanFeedbackStatus status;

  /// The server's own English sentence for the outcome; the UI uses its own localized words.
  final String? note;

  /// The comment read as an approval of the plan as written ([PlanFeedbackStatus.unchanged]).
  final bool approved;

  /// The calls now awaiting approval, with their new ids ([PlanFeedbackStatus.revised]).
  final List<PendingToolCall> calls;
}

/// The suggested actions of one conversation, waiting for the user.
class PendingActions extends Notifier<List<dynamic>> {
  PendingActions(this.conversationId);

  final String conversationId;

  @override
  List<dynamic> build() => [];
  
  /// Keeps only the actions the app has a screen for ([actionsWithScreen]): an older server, the
  /// live voice session or a stored turn can still suggest a calendar, finance or health entry,
  /// which would be saved where nobody can see it.
  void setActions(List<dynamic> actions) => state = actionsWithScreen(actions);
  void clear() => state = [];
}

final pendingActionsProvider =
    NotifierProvider.family<PendingActions, List<dynamic>, String>(PendingActions.new);

class PendingConfirmation extends Notifier<List<PendingToolCall>> {
  @override
  List<PendingToolCall> build() => [];

  void setPending(List<PendingToolCall> calls) => state = calls;

  /// Adds to the existing pending list rather than replacing it, so a second turn's pending
  /// calls don't discard a still-unresolved earlier turn's -- each call carries its own [turnId]
  /// (Phase 2's per-message confirmation card filters by it).
  void addPending(List<PendingToolCall> calls) => state = [...state, ...calls];

  void removeByCallId(String callId) =>
      state = state.where((c) => c.callId != callId).toList();

  /// Call ids are positional per turn (`step_s1` recurs in every turn); an approval id is
  /// unique, so this removes exactly one call.
  void removeByApprovalId(String approvalId) =>
      state = state.where((c) => c.approvalId != approvalId).toList();

  void removeByTurnId(String turnId) =>
      state = state.where((c) => c.turnId != turnId).toList();

  void clear() => state = [];
}

final pendingConfirmationProvider =
    NotifierProvider<PendingConfirmation, List<PendingToolCall>>(PendingConfirmation.new);

/// The replies in flight: conversation id to the assistant message receiving the stream. One per
/// conversation, not one per app -- an Engineer session and Copilot's chat can both be answering.
class StreamingMessages extends Notifier<Map<String, String>> {
  @override
  Map<String, String> build() => const {};

  void start(String conversationId, String messageId) =>
      state = {...state, conversationId: messageId};

  /// Does nothing unless [messageId] is still the one streaming there: a stopped turn finishing
  /// late must not unlock the reply sent after it.
  void finish(String conversationId, String messageId) {
    if (state[conversationId] != messageId) return;
    state = {...state}..remove(conversationId);
  }
}

final streamingMessagesProvider =
    NotifierProvider<StreamingMessages, Map<String, String>>(StreamingMessages.new);

/// The id of the assistant message of [conversationId] currently receiving a stream, or null
/// when nothing is in flight there. Distinct from "content is empty" -- lets the
/// UI show a loading skeleton only while a turn is genuinely still
/// streaming, not forever on a message that legitimately finished empty.
final streamingMessageIdProvider = Provider.family<String?, String>(
  (ref, conversationId) => ref.watch(streamingMessagesProvider.select((all) => all[conversationId])),
);

class ChatRepository {
  final AppDatabase _db;
  final Ref _ref;
  final _uuid = const Uuid();

  // Each in-flight turn's event stream by conversation, kept so [stopStreaming] can cancel it,
  // and the assistant messages that Stop was pressed for.
  final Map<String, StreamIterator<SseChatEvent>> _activeStreams = {};
  /// FSA-006: the workspace root each conversation last sent, so a retry (`retryLastFailedTurn`) or an
  /// approval resend (`confirmPendingCalls`) keeps running in the root the user was looking at
  /// rather than falling back to the daemon's first granted root.
  final Map<String, String> _lastWorkspaceRoot = {};
  /// WP4: the conversations whose turns asked for an isolated worktree, kept for the same reason.
  final Set<String> _isolatedConversations = {};
  final Set<String> _stoppedMessageIds = {};
  /// Conversations with a send that has passed the in-flight gate but has not marked its reply as
  /// streaming yet (it is still saving its rows). Without it, two sends started in the same frame
  /// -- a double tap on Retry -- would both pass the gate and both reach the server.
  final Set<String> _claimingSend = {};
  /// Conversations with a retry between its gate and its send, for the same reason (F2).
  final Set<String> _retrying = {};

  ChatRepository(this._db, this._ref);

  /// Forgets the folder [conversationId] last worked in, so a send without one carries none. For
  /// a screen where the person chose "no folder" after a turn that had one.
  void forgetWorkspace(String conversationId) {
    _lastWorkspaceRoot.remove(conversationId);
    _isolatedConversations.remove(conversationId);
  }

  /// Whether [conversationId] has a reply in flight.
  bool _isStreaming(String conversationId) =>
      _ref.read(streamingMessagesProvider).containsKey(conversationId);

  /// Stops [conversationId]'s in-flight response (the composer's Stop button). That chat unlocks
  /// at once -- the streaming id is cleared here, not when the network notices -- and the text
  /// received so far stays in the bubble, marked interrupted, when [sendChatMessage] finishes
  /// the turn. Other conversations keep answering.
  void stopStreaming(String conversationId) {
    final streamingId = _ref.read(streamingMessagesProvider)[conversationId];
    if (streamingId == null) return;
    _stoppedMessageIds.add(streamingId);
    _ref.read(streamingMessagesProvider.notifier).finish(conversationId, streamingId);
    // A pending `moveNext` completes with false on cancel, so the turn loop ends right away.
    final active = _activeStreams[conversationId];
    if (active != null) unawaited(active.cancel().catchError((_) {}));
  }

  // Watch messages for a specific conversation session.
  //
  // `limit`, when given, bounds the query to the most recent `limit` messages instead of the
  // whole conversation. Each row's encrypted columns (content, citations, tool calls, turn meta)
  // are decrypted synchronously on this isolate by Drift's `EncryptedTextConverter` when the
  // query result is mapped -- an unbounded history load on a long conversation means hundreds of
  // back-to-back AES-GCM calls on the UI isolate right as the chat screen builds, which is real,
  // measurable jank (most visible in debug builds, where the pure-Dart cipher isn't JIT-warmed).
  // Ordering by `createdAt DESC` to take the most recent `limit` rows, then reversing back to
  // ascending order for display, keeps this a single indexed query rather than a full scan.
  //
  // `createdAt` is stored in whole seconds, so a prompt and its reply (saved milliseconds apart)
  // usually tie. `rowId` -- insertion order -- breaks the tie, in the same direction, so the
  // prompt is always shown before its reply.
  Stream<List<Message>> watchMessages(String conversationId, {int? limit}) {
    if (_recoveredConversations.add(conversationId)) {
      unawaited(recoverInterruptedTurns(conversationId: conversationId).catchError((_) => 0));
    }
    final query = _db.select(_db.messages)
      ..where((m) => m.conversationId.equals(conversationId));
    if (limit == null) {
      query.orderBy([
        (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.asc),
        (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.asc),
      ]);
      return query.watch();
    }
    query
      ..orderBy([
        (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc),
        (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.desc),
      ])
      ..limit(limit);
    return query.watch().map((rows) => rows.reversed.toList());
  }

  // Watch all active conversations (grouped by conversationId), the one with the newest message
  // first. The comment used to say "ordering by latest" while the query had no ORDER BY, so the
  // sidebar listed conversations in whatever order SQLite grouped them.
  Stream<List<String>> watchConversations() {
    final newest = _db.messages.createdAt.max();
    final query = _db.selectOnly(_db.messages)
      ..addColumns([_db.messages.conversationId, newest])
      ..groupBy([_db.messages.conversationId])
      ..orderBy([OrderingTerm.desc(newest)]);

    return query.map((row) => row.read(_db.messages.conversationId)!).watch();
  }

  /// What to call [conversationId] in a list: its first message, so a conversation is known by
  /// what it was about rather than by an id. Null while it has no user message yet.
  Stream<String?> watchConversationTitle(String conversationId) {
    final query = _db.select(_db.messages)
      ..where((m) => m.conversationId.equals(conversationId) & m.role.equals('user'))
      ..orderBy([(m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.asc)])
      ..limit(1);
    return query.watchSingleOrNull().map((row) => row == null ? null : conversationTitleFrom(row.content));
  }

  /// Every conversation's list title at once: id -> [conversationTitleFrom] of its first user
  /// message. One query for the whole sidebar, where a [watchConversationTitle] per row opened one
  /// stream per conversation (audit F7). Mapped through the table, so `content` is decrypted the
  /// same way as everywhere else; a conversation with no user message yet is simply absent.
  Stream<Map<String, String?>> watchConversationTitles() {
    return _db
        .customSelect(
          'SELECT m.* FROM messages m WHERE m.role = \'user\' AND m.created_at = '
          '(SELECT MIN(f.created_at) FROM messages f '
          'WHERE f.conversation_id = m.conversation_id AND f.role = \'user\')',
          readsFrom: {_db.messages},
        )
        .watch()
        .map((rows) {
      final titles = <String, String?>{};
      for (final row in rows) {
        final message = _db.messages.map(row.data);
        // Two first messages with the same timestamp: keep one, like the per-row query did.
        titles.putIfAbsent(message.conversationId, () => conversationTitleFrom(message.content));
      }
      return titles;
    });
  }

  /// Every conversation's newest assistant reply at once, by conversation id: what a list of
  /// sessions needs to say how each one stands. One query, as [watchConversationTitles] is, and
  /// mapped through the table so the encrypted columns are decrypted as everywhere else.
  Stream<Map<String, Message>> watchLatestAssistantMessages() {
    return _db
        .customSelect(
          'SELECT m.* FROM messages m WHERE m.role = \'assistant\' AND m.created_at = '
          '(SELECT MAX(f.created_at) FROM messages f '
          'WHERE f.conversation_id = m.conversation_id AND f.role = \'assistant\')',
          readsFrom: {_db.messages},
        )
        .watch()
        .map((rows) {
      final latest = <String, Message>{};
      for (final row in rows) {
        final message = _db.messages.map(row.data);
        latest.putIfAbsent(message.conversationId, () => message);
      }
      return latest;
    });
  }

  /// One message as stored now, or null when there is no such row. What a queued message reads to
  /// see how the reply it waited for ended before it is sent.
  Future<Message?> messageById(String id) =>
      (_db.select(_db.messages)..where((m) => m.id.equals(id))).getSingleOrNull();

  /// The person's own prompts in [conversationId], newest first, with a prompt repeated straight
  /// after itself kept once: what Up recalls in the composer. Only this device's rows.
  Future<List<String>> recentUserPrompts(String conversationId, {int limit = 50}) async {
    final rows = await (_db.select(_db.messages)
          ..where((m) => m.conversationId.equals(conversationId) & m.role.equals('user'))
          ..orderBy([
            (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc),
            (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.desc),
          ])
          ..limit(limit))
        .get();
    final prompts = <String>[];
    for (final row in rows) {
      final text = row.content.trim();
      if (text.isEmpty || (prompts.isNotEmpty && prompts.last == text)) continue;
      prompts.add(text);
    }
    return prompts;
  }

  /// What the person set on each chat (its title, pin and archive flag), by conversation id. Only chats that
  /// have something set are present.
  Stream<Map<String, ChatConversation>> watchConversationSettings() {
    return _db.select(_db.conversations).watch().map((rows) => {for (final r in rows) r.conversationId: r});
  }

  /// Longest title a rename keeps; the list shows one line of it anyway.
  static const int maxConversationTitleLength = 120;

  /// Names [conversationId] [title]. Null or blank goes back to the automatic title (its first
  /// message). Synced to the person's other devices.
  Future<void> renameConversation(String conversationId, String? title) {
    var name = title?.replaceAll(RegExp(r'\s+'), ' ').trim();
    if (name != null && name.length > maxConversationTitleLength) {
      name = name.substring(0, maxConversationTitleLength).trimRight();
    }
    return _saveConversationSettings(
      conversationId,
      title: Value(name == null || name.isEmpty ? null : name),
    );
  }

  /// Pins [conversationId] to the top of the list, or unpins it. Synced.
  Future<void> setConversationPinned(String conversationId, bool pinned) {
    return _saveConversationSettings(conversationId, pinned: Value(pinned));
  }

  /// Archives [conversationId] (out of the list, into its Archived section) or brings it back.
  /// Synced. Archiving also unpins: a chat cannot sit at the top of a list it has left.
  Future<void> setConversationArchived(String conversationId, bool archived) {
    return _saveConversationSettings(
      conversationId,
      archived: Value(archived),
      pinned: archived ? const Value(false) : const Value.absent(),
    );
  }

  Future<void> _unarchiveOnActivity(String conversationId) async {
    final row = await (_db.select(_db.conversations)..where((c) => c.conversationId.equals(conversationId)))
        .getSingleOrNull();
    if (row != null && row.archived) await setConversationArchived(conversationId, false);
  }

  /// Creates or updates the chat's settings row and queues the whole row for the server, in one
  /// transaction so the local change and its upload cannot come apart.
  Future<void> _saveConversationSettings(
    String conversationId, {
    Value<String?> title = const Value.absent(),
    Value<bool> pinned = const Value.absent(),
    Value<bool> archived = const Value.absent(),
  }) async {
    await _db.transaction(() async {
      final existing = await (_db.select(_db.conversations)
            ..where((c) => c.conversationId.equals(conversationId)))
          .getSingleOrNull();
      final id = existing?.id ?? _uuid.v4();
      final change = ConversationsCompanion(
        id: Value(id),
        conversationId: Value(conversationId),
        title: title,
        pinned: pinned,
        archived: archived,
        updatedAt: Value(DateTime.now()),
      );
      if (existing == null) {
        await _db.into(_db.conversations).insert(change);
      } else {
        await (_db.update(_db.conversations)..where((c) => c.id.equals(id))).write(change);
      }
      final row = await (_db.select(_db.conversations)..where((c) => c.id.equals(id))).getSingle();
      await _db.enqueueOutbox(
        table: 'conversations',
        recordId: id,
        operation: 'upsert',
        payload: SyncPayloads.conversation(row),
      );
    });
  }

  /// Same as [watchConversations], scoped to conversations that have at least one assistant
  /// message tagged with [agentId] -- `agentId` is only ever set on the assistant placeholder row
  /// (`sendChatMessage` below), never the user's own message, so filtering on it is what makes
  /// this "conversations involving this persona" rather than "every conversation in the app."
  /// Used by the Desktop IDE's `AgentPanel` (D6/D7 Part B.D1) to show only Engineer-persona
  /// sessions as switchable "tasks," not the mobile Copilot's sessions for other personas.
  Stream<List<String>> watchConversationsForAgent(String agentId) {
    final query = _db.selectOnly(_db.messages, distinct: true)
      ..addColumns([_db.messages.conversationId])
      ..where(_db.messages.agentId.equals(agentId));

    return query.map((row) => row.read(_db.messages.conversationId)!).watch();
  }

  Future<void> _enqueueUpsert(String id) async {
    final row = await (_db.select(_db.messages)..where((m) => m.id.equals(id))).getSingleOrNull();
    if (row == null) return;
    await _db.enqueueOutbox(
      table: 'messages',
      recordId: id,
      operation: 'upsert',
      payload: SyncPayloads.message(row),
    );
  }

  Future<void> _enqueueDelete(String id) async {
    await _db.enqueueOutbox(table: 'messages', recordId: id, operation: 'delete');
  }

  /// The id of [conversationId]'s newest assistant message, or null when it has none. A failed
  /// turn offers Retry only while it is the newest (F2): an older one has been followed by
  /// other turns, and resending it now would answer out of order.
  Stream<String?> watchLatestAssistantId(String conversationId) {
    final query = _db.select(_db.messages)
      ..where((m) => m.conversationId.equals(conversationId) & m.role.equals('assistant'))
      ..orderBy([(m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc)])
      ..limit(1);
    return query.watch().map((rows) => rows.isEmpty ? null : rows.first.id);
  }

  /// Sends a message and streams the response, saving to Drift as it arrives.
  ///
  /// Returns false when the send was ignored because this conversation already has a reply in
  /// flight (other conversations do not count), and
  /// otherwise whether the turn got an answer: false too when it ended as a connection failure
  /// ([kChatConnectionErrorPrefix], the bubble with Retry). [onAccepted] runs once the send has
  /// passed the in-flight gate and saved its rows, before the request goes out.
  /// [replacing] names the rows this turn takes the place of (a retry's failed turn); they go in the
  /// same transaction that saves its own.
  Future<bool> sendChatMessage({
    required String conversationId,
    required String userContent,
    List<String> approvalIds = const [],
    bool persistUserMessage = true,
    List<ChatImageAttachment> images = const [],
    // The Desktop IDE's active workspace root (FSA-006), or null from any surface without one.
    // Remembered per conversation so a retry of this message runs its commands in the same place.
    String? workspaceRoot,
    // WP4 (D-09): work in the conversation's own git worktree. Remembered like [workspaceRoot].
    bool desktopTaskIsolation = false,
    // G-14c: the persona to ask and to label the reply with. Null means the active persona; an
    // approval resend passes the held turn's own, which the user may have switched away from.
    String? agentId,
    // The person confirmed sending this chat's content to the model they chose although its data
    // ceiling is below it (answer to a `model_override_required` prompt). One send only.
    bool confirmModelOverride = false,
    // Remote Control: the link this message came over from the phone, when the IDE relays it.
    // The server then runs the turn under the phone's rules. One send only; a retry from the
    // desk is the desk's own turn.
    String? remoteLinkId,
    // An approval resend: the agent that led the held turn, so the new reply is labelled with it
    // ("<agent> · after your approval") instead of the persona the resend was asked under.
    String? continuesAgent,
    // ADR-085: with [approvalIds] only, the answers that save a rule ("Allow for this chat",
    // "Always allow"). One send only, like [remoteLinkId].
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
    Future<void> Function()? onAccepted,
    List<String> replacing = const [],
  }) async {
    if (_claimingSend.contains(conversationId) || _isStreaming(conversationId)) {
      debugPrint("[ChatRepository] ignoring send while a stream is already in flight");
      return false;
    }
    _claimingSend.add(conversationId);
    if (workspaceRoot != null) {
      _lastWorkspaceRoot[conversationId] = workspaceRoot;
    }
    if (desktopTaskIsolation) _isolatedConversations.add(conversationId);
    final effectiveRoot = workspaceRoot ?? _lastWorkspaceRoot[conversationId];
    final effectiveIsolation = desktopTaskIsolation || _isolatedConversations.contains(conversationId);
    final String assistantMsgId;
    final String activeAgentId;
    final ChatModelChoice picked;

    try {
      _ref.read(pendingActionsProvider(conversationId).notifier).clear();
      // Pending confirmations are turn-scoped (each `PendingToolCall.turnId`), not cleared wholesale
      // here -- a new message must not silently discard a still-unresolved earlier turn's pending
      // calls. `confirmPendingCalls`/`rejectPendingCalls` remove entries as they resolve.

      assistantMsgId = _uuid.v4();
      activeAgentId = agentId ?? _ref.read(activeAgentIdProvider);
      picked = await _ref.read(chatModelChoiceStoreProvider).load(conversationId);
      // One transaction, so a retry swaps the failed turn for its resend in a single step: written
      // apart, the transcript showed the question twice and the old error card beside the new reply.
      await _db.transaction(() async {
        for (final id in replacing) {
          await (_db.delete(_db.messages)..where((m) => m.id.equals(id))).go();
          await _enqueueDelete(id);
        }
        if (persistUserMessage) {
          final userMsgId = _uuid.v4();
          // Before the insert, so the bubble's first frame already has its thumbnails.
          _ref.read(sentChatImagesProvider.notifier).remember(userMsgId, images);
          await _db.into(_db.messages).insert(
            MessagesCompanion.insert(
              id: userMsgId,
              conversationId: conversationId,
              role: "user",
              // The bytes stay in memory for this one request (ADR-031); the transcript keeps the
              // same marker the server's session history does.
              content: images.isEmpty
                  ? userContent
                  : '$userContent\n${imagesAttachedNote(images.length)}',
              createdAt: DateTime.now(),
              updatedAt: Value(DateTime.now()),
            ),
          );
          await _enqueueUpsert(userMsgId);
          // Writing in an archived chat brings it back to the list, where the conversation now is.
          await _unarchiveOnActivity(conversationId);
        }

        // 2. Save Placeholder Assistant Message
        await _db.into(_db.messages).insert(
          MessagesCompanion.insert(
            id: assistantMsgId,
            conversationId: conversationId,
            role: "assistant",
            content: "",
            modelUsed: Value(activeAgentId),
            agentId: Value(activeAgentId),
            // Where the turn runs, from the start: a turn that fails before `done` is retried in the
            // same folder and worktree, after a restart too (F2).
            // Always written (W-10): `inProgress` is what lets a restart tell a reply that was cut
            // off by a closed tab from one that finished.
            turnMetaJson: Value(
              TurnMeta(
                workspaceRoot: effectiveRoot,
                desktopTaskIsolation: effectiveIsolation,
                inProgress: true,
                continuesAgent: continuesAgent,
                approvalIds: approvalIds,
              ).encode(),
            ),
            createdAt: DateTime.now(),
            updatedAt: Value(DateTime.now()),
          ),
        );
        await _enqueueUpsert(assistantMsgId);
      });

      // 3. Stream against the v3 kernel. Conversation history is loaded server-side
      // from episodic memory keyed by session_id. SSE errors stay a retry bubble;
      // there is no v1 orchestrator fallback.
      _ref.read(streamingMessagesProvider.notifier).start(conversationId, assistantMsgId);
    } finally {
      _claimingSend.remove(conversationId);
    }
    EngineerConsentPrompt? consentPrompt;
    ChatModelPrompt? modelPrompt;
    var answered = true;
    // AP-02: the refusals below are raised before the server consumes a held turn (plan admission,
    // consent, model choice, quota), so an approval resend that ends in one still holds its
    // approval. Only `confirmation_invalid` and a finished turn mean it is spent or gone; for
    // the others the card must stay, as it does for a connection failure.
    var approvalUnspent = false;
    try {
      if (onAccepted != null) {
        try {
          await onAccepted();
        } catch (e) {
          debugPrint("[ChatRepository] after-accept step failed: $e");
        }
      }
      // The person's confirmation covers this one send: the stream client consumes it when it
      // builds the request, and it is cleared below whether or not it was.
      if (confirmModelOverride) _ref.read(chatModelConfirmationsProvider.notifier).add(conversationId);
      if (remoteLinkId != null) _ref.read(chatRemoteRelaysProvider.notifier).set(conversationId, remoteLinkId);
      if (approvalIds.isNotEmpty && remember.isNotEmpty) {
        _ref.read(chatApprovalRemembersProvider.notifier).set(conversationId, remember);
      }
      if (approvalIds.isNotEmpty && edits.isNotEmpty) {
        _ref.read(chatApprovalEditsProvider.notifier).set(conversationId, edits);
      }
      // ADR-079: an automatic turn tells the server which agent answered last, so a short
      // follow-up stays with it. Best effort: without it the server simply routes afresh.
      if (activeAgentId == kAutoAgentId) {
        try {
          final previous = await _lastAnsweringAgent(conversationId, exceptId: assistantMsgId);
          if (previous != null) _ref.read(chatPreviousAgentsProvider.notifier).set(conversationId, previous);
        } catch (e) {
          debugPrint("[ChatRepository] could not read the previous agent: $e");
        }
      }
      // What this chat may draw on, for a first send and a resend alike.
      final sources = await _ref.read(chatSourcesChoiceStoreProvider).load(conversationId);
      final sseOutcome = await _sendViaSse(
        message: userContent,
        sessionId: conversationId,
        agentId: activeAgentId,
        useRag: sources.documents,
        useMemory: sources.memory,
        useTools: sources.tools,
        approvalIds: approvalIds,
        assistantMsgId: assistantMsgId,
        images: images,
        workspaceRoot: effectiveRoot,
        desktopTaskIsolation: effectiveIsolation,
        continuesAgent: continuesAgent,
        pickedModel: picked.model == null ? null : picked.name ?? picked.model,
      );

      if (approvalIds.isNotEmpty) {
        approvalUnspent = switch (sseOutcome.outcome) {
          _SseSendOutcome.planLimit ||
          _SseSendOutcome.consentRequired ||
          _SseSendOutcome.quotaExhausted ||
          _SseSendOutcome.modelOverrideRequired ||
          _SseSendOutcome.modelUnavailable =>
            true,
          _ => false,
        };
      }
      if (sseOutcome.outcome == _SseSendOutcome.interrupted) {
        // Partial text, already saved and marked by `_sendViaSse`.
      } else if (sseOutcome.outcome == _SseSendOutcome.withheld) {
        await _updateMessageText(assistantMsgId, kChatWithheldText);
      } else if (sseOutcome.outcome == _SseSendOutcome.blocked) {
        await _updateMessageText(assistantMsgId, kChatBlockedText);
      } else if (sseOutcome.outcome == _SseSendOutcome.planLimit) {
        await _updateMessageText(assistantMsgId, sseOutcome.message!);
      } else if (sseOutcome.outcome == _SseSendOutcome.unavailable) {
        // Deliberately without `kChatConnectionErrorPrefix`: that prefix is what puts a Retry
        // card on the row, and retrying this turn reaches the same refusal.
        await _updateMessageText(assistantMsgId, chatUnavailableText(sseOutcome.details, agentId: continuesAgent ?? activeAgentId));
      } else if (sseOutcome.outcome == _SseSendOutcome.consentRequired) {
        // Consent was withdrawn elsewhere, or the notice changed: what this app knew is stale.
        await _updateMessageText(assistantMsgId, kChatEngineerConsentNeededText);
        _ref.invalidate(engineerConsentProvider);
        final details = sseOutcome.details;
        final current = details is Map ? details['current_version'] : null;
        consentPrompt = EngineerConsentPrompt(
          conversationId: conversationId,
          messageId: assistantMsgId,
          currentVersion: current is String ? current : null,
        );
      } else if (sseOutcome.outcome == _SseSendOutcome.modelOverrideRequired ||
          sseOutcome.outcome == _SseSendOutcome.modelUnavailable) {
        final details = sseOutcome.details;
        final refusal = ChatModelRefusal.from(
          needsConfirmation: sseOutcome.outcome == _SseSendOutcome.modelOverrideRequired,
          provider: picked.model ?? '',
          name: picked.name,
          details: details,
        );
        if (refusal.reason == ChatModelRefusal.private && details is Map && details['override_allowed'] == true) {
          await _updateMessageText(assistantMsgId, kChatModelOverrideNeededText);
          modelPrompt = ChatModelPrompt(
            conversationId: conversationId,
            messageId: assistantMsgId,
            provider: refusal.provider,
            name: refusal.name,
            ceiling: details['ceiling']?.toString(),
            classification: details['data_classification']?.toString(),
          );
        } else {
          await _updateMessageText(assistantMsgId, refusal.toText());
          if (refusal.reason == 'not_offered') await _forgetModel(conversationId, refusal.provider);
        }
      } else if (sseOutcome.outcome == _SseSendOutcome.quotaExhausted) {
        await _updateMessageText(assistantMsgId, engineerLimitReachedText(sseOutcome.details));
      } else if (sseOutcome.outcome == _SseSendOutcome.approvalExpired) {
        await _updateMessageText(
          assistantMsgId,
          await _alreadyApproved(approvalIds) ? kChatApprovalAlreadyUsedText : kChatApprovalExpiredText,
        );
      } else if (approvalIds.isNotEmpty &&
          sseOutcome.outcome == _SseSendOutcome.failed &&
          await _alreadyApproved(approvalIds)) {
        // The server took the approval and only its answer was lost. The card has to close: the same
        // approval cannot be given twice.
        await _updateMessageText(assistantMsgId, kChatApprovalAlreadyUsedText);
      } else if (sseOutcome.message != null || sseOutcome.outcome == _SseSendOutcome.failed) {
        answered = false;
        // A machine code, never exception or server prose (W-12): this row is synced to every
        // device, and the bubble renders its own localized copy. `message` here is the error's
        // code (`unreachable`, `http_503`, `user_concurrency_limit`); the prose is in telemetry.
        await _updateMessageText(assistantMsgId, chatConnectionErrorText(sseOutcome.message, sseOutcome.details));
      }
    } finally {
      await _settleTurn(assistantMsgId);
      _ref.read(chatModelConfirmationsProvider.notifier).consume(conversationId);
      _ref.read(chatRemoteRelaysProvider.notifier).consume(conversationId);
      _ref.read(chatApprovalRemembersProvider.notifier).consume(conversationId);
      _ref.read(chatApprovalEditsProvider.notifier).consume(conversationId);
      _stoppedMessageIds.remove(assistantMsgId);
      _ref.read(streamingMessagesProvider.notifier).finish(conversationId, assistantMsgId);
    }
    // After the stream is released: agreeing in the sheet resends this turn, and a send is
    // ignored while a stream is still marked in flight.
    if (consentPrompt != null) {
      _ref.read(engineerConsentPromptProvider.notifier).request(consentPrompt);
    }
    if (modelPrompt != null) {
      _ref.read(chatModelPromptProvider.notifier).request(modelPrompt);
    }
    // False for an approval resend whose approval is still unspent: callers keep the card.
    return answered && !approvalUnspent;
  }

  /// Re-sends the turn of the assistant message [errorMessageId] -- a connection-error bubble,
  /// an empty answer, or a turn that asked for Engineer consent -- with that turn's own user
  /// message, persona, workspace root and isolation (F2 / INT-108). It used to resend whichever
  /// user message was last, whatever bubble was tapped, and in the active persona.
  ///
  /// Returns false, changing nothing, while this conversation has a reply in flight or when the turn is no
  /// longer in the conversation. The failed rows are deleted only once the resend has been
  /// accepted, so a refused retry cannot lose the message. An approval resend that failed has
  /// no user message of its own (it resumed a held turn): its retry gives the same approval again.
  /// It used to ask as a new turn without it, and the person got a second set of the same commands
  /// to approve (Dec 30).
  Future<bool> retryLastFailedTurn({
    required String conversationId,
    required String errorMessageId,
    bool confirmModelOverride = false,
  }) async {
    if (_retrying.contains(conversationId) || _isStreaming(conversationId)) return false;
    _retrying.add(conversationId);
    try {
      final turn = await _turnOf(conversationId, (m) => m.id == errorMessageId);
      if (turn == null) return false;
      // Again after the await: a reply may have started meanwhile.
      if (_isStreaming(conversationId)) return false;

      final ownUser = turn.ownUserMessage;
      final meta = TurnMeta.decode(turn.assistant.turnMetaJson);
      if (meta.approvalIds.isNotEmpty) {
        return (await _sendApproval(
          conversationId: conversationId,
          approvalIds: meta.approvalIds,
          userContent: turn.userContent,
          agentId: turn.assistant.agentId,
          workspaceRoot: meta.workspaceRoot,
          desktopTaskIsolation: meta.desktopTaskIsolation,
          continuesAgent: meta.continuesAgent,
          replacing: [errorMessageId],
        ))
            .accepted;
      }
      // The stored text carries the image marker, not the images (ADR-031): resend the text
      // alone, with the images themselves while this session still holds them.
      final images = ownUser == null
          ? const <ChatImageAttachment>[]
          : _ref.read(sentChatImagesProvider)[ownUser.id] ?? const <ChatImageAttachment>[];
      var accepted = false;
      await sendChatMessage(
        conversationId: conversationId,
        userContent: turn.userContent,
        images: images,
        persistUserMessage: ownUser != null,
        agentId: turn.assistant.agentId,
        workspaceRoot: meta.workspaceRoot,
        desktopTaskIsolation: meta.desktopTaskIsolation,
        confirmModelOverride: confirmModelOverride,
        replacing: [errorMessageId, if (ownUser != null) ownUser.id],
        onAccepted: () async => accepted = true,
      );
      return accepted;
    } finally {
      _retrying.remove(conversationId);
    }
  }

  /// Approves [calls] -- held calls from ONE turn -- by their server-issued approval ids (F-04).
  ///
  /// The approval references the pending calls themselves, never "the latest message": the
  /// backend resumes the turn it stored when it asked, and runs only calls identical to the
  /// approved ones. The resend carries the user message of the bubble's own turn, so a later
  /// message in the conversation can neither be replayed nor consume the approval.
  ///
  /// Returns false, changing nothing, while this conversation has a stream in flight (the send would be
  /// dropped and the approval silently lost) or when [calls] have no approval id or span turns.
  /// Pending entries are removed only once the server has answered the resend: one that ended
  /// as a connection failure leaves the card up, so the approval can be given again.
  ///
  /// [remember] (ADR-085) asks the server to save a chat or always rule for some of [calls]; an
  /// entry for a call that is not approved here, or that the server locked, is dropped.
  ///
  /// [edits] (ADR-092): what the person changed on the card of a commit of their own files. That commit
  /// is also noted in this app, so that the computer's own question about it is not put to them again.
  Future<bool> confirmPendingCalls({
    required String conversationId,
    required List<PendingToolCall> calls,
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
  }) async {
    if (_isStreaming(conversationId)) return false;
    final approvable = calls.where((c) => c.canConfirm && c.turnId != null).toList();
    if (approvable.isEmpty) return false;
    final turnId = approvable.first.turnId!;
    if (approvable.any((c) => c.turnId != turnId)) return false;

    final held = await _heldTurn(conversationId, turnId);
    if (held == null) return false;
    // Again after the await: `sendChatMessage` drops a send while a stream is in flight, and
    // the entries below must not be removed for a send that never happened.
    if (_isStreaming(conversationId)) return false;

    final heldMeta = TurnMeta.decode(held.assistant.turnMetaJson);
    final folder = heldMeta.workspaceRoot;
    if (folder != null) {
      for (final call in approvable.where((c) => c.tool == kFolderCommitTool)) {
        final edit = edits.where((e) => e.approvalId == call.approvalId).firstOrNull;
        final commit = FolderCommit.tryParse(call.arguments)?.edited(message: edit?.message, push: edit?.push ?? true);
        if (commit != null) _ref.read(commitConsentProvider.notifier).give(commit, folder);
      }
    }
    final sent = await _sendApproval(
      conversationId: conversationId,
      userContent: held.userContent,
      approvalIds: approvable.map((c) => c.approvalId!).toList(),
      // G-14c: the held turn's persona, whatever is active now.
      agentId: held.assistant.agentId,
      // Where the held turn ran -- still known after a restart, unlike the in-memory maps.
      workspaceRoot: heldMeta.workspaceRoot,
      desktopTaskIsolation: heldMeta.desktopTaskIsolation,
      // The reply carries on the held turn, so it is labelled with the agent that led it.
      continuesAgent: heldMeta.route?.lead ?? heldMeta.resolvedAgent ?? held.assistant.agentId,
      remember: [
        for (final item in remember)
          if (approvable.any((c) => c.approvalId == item.approvalId && c.permissionLock == null)) item,
      ],
      edits: edits,
    );
    return sent.accepted;
  }

  /// Sends [approvalIds], held calls of one turn, and closes their card once the server has taken them.
  Future<({bool accepted, bool answered})> _sendApproval({
    required String conversationId,
    required String userContent,
    required List<String> approvalIds,
    String? agentId,
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
    String? continuesAgent,
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
    List<String> replacing = const [],
  }) async {
    var accepted = false;
    final answered = await sendChatMessage(
      conversationId: conversationId,
      userContent: userContent,
      approvalIds: approvalIds,
      persistUserMessage: false,
      agentId: agentId,
      workspaceRoot: workspaceRoot,
      desktopTaskIsolation: desktopTaskIsolation,
      continuesAgent: continuesAgent,
      remember: remember,
      edits: edits,
      replacing: replacing,
      onAccepted: () async => accepted = true,
    );
    // F-04: a resend that failed before the server answered left the approval unused, so the card
    // stays and the user can approve again (an id the server did spend comes back as "expired").
    if (accepted && answered) await _closeHeldTurn(conversationId, approvalIds);
    return (accepted: accepted, answered: answered);
  }

  /// The server consumed the whole held turn [approvalIds] belong to: the approved calls ran, and
  /// anything still needing approval came back under the new turn with fresh ids. Its card and its
  /// saved calls are dead. Nothing to do for a turn this device never had.
  Future<void> _closeHeldTurn(String conversationId, List<String> approvalIds) async {
    final waiting = _ref.read(pendingConfirmationProvider.notifier);
    // The cards on screen know their turn themselves; the saved reply may not name its calls.
    final turnIds = {
      for (final c in _ref.read(pendingConfirmationProvider))
        if (approvalIds.contains(c.approvalId)) c.turnId,
    };
    turnIds.whereType<String>().forEach(waiting.removeByTurnId);
    bool holds(TurnMeta meta) => meta.pendingToolCalls.any((c) => approvalIds.contains(c.approvalId));
    final held = await _turnOf(conversationId, (m) => holds(TurnMeta.decode(m.turnMetaJson)));
    if (held == null) return;
    final meta = TurnMeta.decode(held.assistant.turnMetaJson);
    waiting.removeByTurnId(meta.turnId ?? held.assistant.id);
    await _resolveHeldCalls(
      held.assistant,
      meta.pendingToolCalls.map((c) => c.approvalId),
      continuedBelow: true,
    );
  }

  /// Approves held calls this device only knows from the server's list (audit E3): it has no
  /// local copy of the held turn, so it resends just their approval ids. The server resumes the
  /// held turn as it was proposed -- its own message, persona, folder and computer -- and streams
  /// the answer into this conversation. Returns whether the turn was answered.
  ///
  /// [agentId] is the persona of the screen that approved, which the reply is asked for and
  /// labelled with; null means the active persona.
  Future<bool> approveServerHeld({
    required String conversationId,
    required List<ServerApproval> approvals,
    String? agentId,
  }) async {
    if (approvals.isEmpty || _isStreaming(conversationId)) return false;
    return sendChatMessage(
      conversationId: conversationId,
      // Replaced server-side by the held turn's own message; never stored here.
      userContent: 'approve',
      approvalIds: [for (final a in approvals) a.approvalId],
      persistUserMessage: false,
      agentId: agentId,
    );
  }

  /// Refuses held calls this device only knows from the server's list (audit E3). One request
  /// per held turn: refusing one call discards the turn server-side.
  /// Returns whether the server took every refusal (see [_refuseOnServer]).
  Future<bool> rejectServerHeld(List<ServerApproval> approvals) async {
    final perTurn = <String, String>{};
    for (final a in approvals) {
      perTurn.putIfAbsent(a.turnId ?? a.approvalId, () => a.approvalId);
    }
    return _refuseOnServer(perTurn.values);
  }

  /// `POST /approvals/{id}/reject` for each id. Returns false when any could not be delivered
  /// (offline, a 5xx), so the screen can say the "no" did not reach the server and the call stays
  /// approvable from another device until it expires (audit 2026-12-08, ENG-C05) -- before, a
  /// failure only reached the debug log. A 404 or 409 means the server no longer holds the call
  /// (expired, or resolved elsewhere): nothing is left to refuse, so that counts as delivered.
  Future<bool> _refuseOnServer(Iterable<String> approvalIds) async {
    var delivered = true;
    for (final approvalId in approvalIds) {
      try {
        await _ref.read(auraApiClientProvider).json(
              method: 'POST',
              path: '/api/v3/approvals/${Uri.encodeComponent(approvalId)}/reject',
              timeout: const Duration(seconds: 15),
            );
      } on AuraApiError catch (e) {
        if (e.statusCode == 404 || e.statusCode == 409) continue;
        debugPrint('[Chat] server-side reject of $approvalId failed: $e');
        delivered = false;
      } catch (e) {
        debugPrint('[Chat] server-side reject of $approvalId failed: $e');
        delivered = false;
      }
    }
    return delivered;
  }

  /// Whether the server already released [approvalIds] to run (audit E7): an approval resent
  /// after its first answer was lost is refused as no longer valid, and that must not read as
  /// "expired, ask again" for an action that ran. Best-effort: anything unknown reads as expired.
  Future<bool> _alreadyApproved(List<String> approvalIds) async {
    if (approvalIds.isEmpty) return false;
    try {
      final row = await _ref.read(auraApiClientProvider).json(
            method: 'GET',
            path: '/api/v3/approvals/${Uri.encodeComponent(approvalIds.first)}',
            timeout: const Duration(seconds: 10),
          );
      return row['status'] == 'approved';
    } catch (_) {
      return false;
    }
  }

  /// G-14a: offers again the held calls of [conversationId] that were neither approved nor
  /// declined and are still inside the server's TTL ([kHeldTurnTtl], from the turn), so an app
  /// restart does not lose a confirmation the server is still waiting for. Idempotent.
  Future<void> rehydratePendingConfirmations(String conversationId, {DateTime? now}) async {
    final cutoff = (now ?? DateTime.now()).subtract(kHeldTurnTtl);
    final rows = await (_db.select(_db.messages)
          ..where((m) => m.conversationId.equals(conversationId) & m.role.equals('assistant'))
          ..orderBy([
            (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.asc),
            (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.asc),
          ]))
        .get();
    final notifier = _ref.read(pendingConfirmationProvider.notifier);
    final known = _ref.read(pendingConfirmationProvider).map((c) => c.approvalId).toSet();
    for (final row in rows) {
      if (!row.createdAt.isAfter(cutoff)) continue;
      final meta = TurnMeta.decode(row.turnMetaJson);
      if (meta.confirmationResolved || meta.pendingToolCalls.isEmpty) continue;
      final turnId = meta.turnId ?? row.id;
      final fresh = meta.pendingToolCalls
          .where((c) => c.canConfirm && !known.contains(c.approvalId))
          .map((c) => c.copyWith(turnId: turnId))
          .toList();
      if (fresh.isNotEmpty) notifier.addPending(fresh);
    }
  }

  /// Persists that the user answered [approvalIds] of [assistant]'s held calls, so they are not
  /// offered again after a restart; the turn is resolved once none is left.
  ///
  /// [continuedBelow]: the calls were approved and the server carried the turn on in a new reply,
  /// so this one no longer reads as an unfinished plan.
  Future<void> _resolveHeldCalls(
    Message assistant,
    Iterable<String?> approvalIds, {
    bool continuedBelow = false,
  }) async {
    final answered = approvalIds.whereType<String>().toSet();
    final meta = TurnMeta.decode(assistant.turnMetaJson);
    final left = meta.pendingToolCalls.where((c) => !answered.contains(c.approvalId)).toList();
    await _updateMessageTurnMeta(
      assistant.id,
      meta.copyWith(
        pendingToolCalls: left,
        confirmationResolved: left.isEmpty,
        continuedBelow: continuedBelow ? true : null,
      ),
    );
    await _withdrawAwaitingChips(assistant.id, [
      for (final call in meta.pendingToolCalls)
        if (answered.contains(call.approvalId)) call.tool,
    ]);
  }

  /// Takes "Awaiting approval" off [messageId]'s chips for the calls that are no longer waiting.
  Future<void> _withdrawAwaitingChips(String messageId, List<String> tools) async {
    if (tools.isEmpty) return;
    final row = await (_db.select(_db.messages)..where((m) => m.id.equals(messageId))).getSingleOrNull();
    final raw = row?.toolCallsJson;
    if (raw == null || raw.isEmpty) return;
    final List<Map<String, dynamic>> calls;
    try {
      calls = [for (final call in jsonDecode(raw) as List) Map<String, dynamic>.from(call as Map)];
    } catch (e) {
      debugPrint("[ChatRepository] unreadable tool calls on $messageId: $e");
      return;
    }
    if (withdrawAwaiting(calls, tools)) await _updateMessageToolCalls(messageId, calls);
  }

  /// The assistant bubble of [turnId] (its `turn_id`, or the message id standing in for one)
  /// and the user message that produced it, or null when that turn is no longer in the
  /// conversation.
  Future<({Message assistant, String userContent})?> _heldTurn(String conversationId, String turnId) async {
    // The server resumes the stored turn (F-04); its images were already understood then.
    final turn = await _turnOf(
      conversationId,
      (m) => m.id == turnId || TurnMeta.decode(m.turnMetaJson).turnId == turnId,
    );
    return turn == null ? null : (assistant: turn.assistant, userContent: turn.userContent);
  }

  /// The first assistant message of [conversationId] that [matches], the text of the user
  /// message that produced it, and that user message itself when it belongs to this turn alone
  /// -- null for an approval resend, which follows its held turn's reply rather than a message
  /// of its own. Null when no such turn is in the conversation.
  Future<({Message assistant, String userContent, Message? ownUserMessage})?> _turnOf(
    String conversationId,
    bool Function(Message assistant) matches,
  ) async {
    final messages = await (_db.select(_db.messages)
          ..where((m) => m.conversationId.equals(conversationId))
          ..orderBy([
            (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.asc),
            (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.asc),
          ]))
        .get();
    final index = messages.indexWhere((m) => m.role == 'assistant' && matches(m));
    if (index < 0) return null;
    var own = true;
    for (var i = index - 1; i >= 0; i--) {
      if (messages[i].role == 'user') {
        return (
          assistant: messages[index],
          userContent: splitImagesNote(messages[i].content).text,
          ownUserMessage: own ? messages[i] : null,
        );
      }
      if (messages[i].role == 'assistant') own = false;
    }
    return null;
  }

  /// Tells a held plan what to change (`POST /api/v3/chat/plan-feedback`, ADR-047). Nothing runs.
  ///
  /// [calls] are one turn's held calls; their approval ids name the held plan. When the planner
  /// revises it, the server issues **new** approval ids and the old ones stop working, so the held
  /// calls are replaced here in memory and in the saved turn (a restart then offers the revised
  /// plan, not the dead one). A comment that is an approval or a question leaves everything as it
  /// was. A failure leaves the original plan held and approvable.
  Future<PlanFeedbackOutcome> revisePendingPlan({
    required String conversationId,
    required List<PendingToolCall> calls,
    required String feedback,
  }) async {
    final text = feedback.trim();
    final approvable = calls.where((c) => c.canConfirm && c.turnId != null).toList();
    if (text.isEmpty || approvable.isEmpty) return const PlanFeedbackOutcome(PlanFeedbackStatus.failed);
    final turnId = approvable.first.turnId!;
    if (approvable.any((c) => c.turnId != turnId)) return const PlanFeedbackOutcome(PlanFeedbackStatus.failed);

    final Map<String, dynamic> json;
    try {
      json = await _ref.read(auraApiClientProvider).json(
            method: 'POST',
            path: '/api/v3/chat/plan-feedback',
            body: {
              'approval_ids': [for (final c in approvable) c.approvalId!],
              'feedback': text,
              'session_id': conversationId,
            },
            // The planner writes the revised plan: a model call, as slow as planning a turn.
            timeout: const Duration(seconds: 200),
          );
    } on AuraApiError catch (e) {
      if (e.statusCode == 409) return PlanFeedbackOutcome(PlanFeedbackStatus.expired, note: e.message);
      if (e.statusCode == 500 && e.error == 'planning_error') {
        return PlanFeedbackOutcome(PlanFeedbackStatus.notRevisable, note: e.message);
      }
      return PlanFeedbackOutcome(PlanFeedbackStatus.failed, note: e.message);
    }

    final note = json['note']?.toString();
    if (json['revised'] != true) {
      return PlanFeedbackOutcome(PlanFeedbackStatus.unchanged, note: note, approved: json['approved'] == true);
    }

    final fresh = [
      for (final raw in (json['pending_tool_calls'] as List? ?? const []))
        if (raw is Map) PendingToolCall.fromJson(Map<String, dynamic>.from(raw)).copyWith(turnId: turnId),
    ];
    final steps = [
      for (final raw in (json['plan'] as List? ?? const []))
        if (raw is Map) PlanStep.fromJson(Map<String, dynamic>.from(raw)),
    ];
    // The old ids are dead on the server: swap them for the new ones before anything can send them.
    final notifier = _ref.read(pendingConfirmationProvider.notifier);
    notifier.removeByTurnId(turnId);
    notifier.addPending(fresh);
    final held = await _heldTurn(conversationId, turnId);
    if (held != null) {
      final meta = TurnMeta.decode(held.assistant.turnMetaJson);
      await _updateMessageTurnMeta(
        held.assistant.id,
        meta.copyWith(
          pendingToolCalls: fresh,
          plan: steps.isEmpty ? null : steps,
          revised: true,
          confirmationResolved: fresh.isEmpty,
        ),
      );
      final dropped = [for (final call in meta.pendingToolCalls) call.tool];
      for (final call in fresh) {
        dropped.remove(call.tool);
      }
      await _withdrawAwaitingChips(held.assistant.id, dropped);
    }
    return PlanFeedbackOutcome(PlanFeedbackStatus.revised, note: note, calls: fresh);
  }

  /// Rejects pending calls: resolved on this device first (persisted on the held turn, so a
  /// restart does not offer them again; G-14a), then refused on the server with
  /// `POST /approvals/{id}/reject`, so another device can no longer approve them and the ledger
  /// records "rejected" rather than an expiry (audit E2). Refusing one call discards its whole
  /// held turn on the server, so one request per turn is enough. The server call is best-effort:
  /// offline, or already resolved elsewhere (409), the held turn still expires as before.
  ///
  /// Returns whether the server took every refusal; false means the card is resolved here but
  /// another device could still approve the call until it expires, which the caller says.
  Future<bool> rejectPendingCalls(List<PendingToolCall> calls) async {
    await _rejectLocally(calls);
    final perTurn = <String, String>{};
    for (final call in calls) {
      final approvalId = call.approvalId;
      if (approvalId == null) continue;
      perTurn.putIfAbsent(call.turnId ?? approvalId, () => approvalId);
    }
    return _refuseOnServer(perTurn.values);
  }

  Future<void> _rejectLocally(List<PendingToolCall> calls) async {
    final notifier = _ref.read(pendingConfirmationProvider.notifier);
    for (final call in calls) {
      if (call.approvalId != null) {
        notifier.removeByApprovalId(call.approvalId!);
      } else if (call.callId != null) {
        notifier.removeByCallId(call.callId!);
      }
    }
    for (final turnId in calls.map((c) => c.turnId).whereType<String>().toSet()) {
      final rows = await (_db.select(_db.messages)..where((m) => m.role.equals('assistant'))).get();
      for (final row in rows) {
        if (row.id == turnId || TurnMeta.decode(row.turnMetaJson).turnId == turnId) {
          await _resolveHeldCalls(row, calls.where((c) => c.turnId == turnId).map((c) => c.approvalId));
        }
      }
    }
  }

  /// The model this chat was set to is not offered any more: the chat goes back to Automatic, and so
  /// do new chats if they were set to start with it. Nothing is sent; the card asks first.
  Future<void> _forgetModel(String conversationId, String model) async {
    await _ref.read(chatModelChoiceProvider(conversationId).notifier).choose(ChatModelChoice.automatic);
    if ((await _ref.read(chatModelChoiceStoreProvider).loadForNewChats()).model == model) {
      await _ref.read(chatModelForNewChatsProvider.notifier).set(ChatModelChoice.automatic);
    }
  }

  Future<_SseResult> _sendViaSse({
    required String message,
    required String sessionId,
    required String agentId,
    required bool useRag,
    required bool useMemory,
    required bool useTools,
    List<String> approvalIds = const [],
    required String assistantMsgId,
    List<ChatImageAttachment> images = const [],
    String? workspaceRoot,
    bool desktopTaskIsolation = false,
    String? continuesAgent,
    String? pickedModel,
    // The server-run turn this reply was following when the app was closed: read again from its first
    // frame instead of sending anything.
    String? rejoin,
  }) async {
    final stopwatch = Stopwatch()..start();
    String displayText = "";
    DateTime lastDbUpdate = DateTime.now();
    final citations = <String>[];
    final toolCalls = <Map<String, dynamic>>[];
    var meta = TurnMeta(
      workspaceRoot: workspaceRoot,
      desktopTaskIsolation: desktopTaskIsolation,
      inProgress: true,
      continuesAgent: continuesAgent,
      pickedModel: pickedModel,
      serverRunId: rejoin,
      approvalIds: approvalIds,
    );
    final steps = <TurnStep>[];
    final loopNotes = <String>[];
    // F21: only a `done` frame says the turn finished. A stream that simply ends without one was
    // cut short (a proxy closing the connection, a server restart) and must not read as complete.
    var sawDone = false;

    // Keeps what already arrived instead of swapping it for the error bubble: the user has read
    // it, and a dropped connection does not make it wrong (F-31).
    Future<_SseResult> keepPartial(String reason, {String? error}) async {
      await _updateMessageText(assistantMsgId, displayText);
      await _updateMessageTurnMeta(
        assistantMsgId,
        meta.copyWith(steps: List.of(steps), interrupted: true),
      );
      await _logTelemetry(
        eventType: "interrupted",
        isOffline: false,
        latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
        modelUsed: "server-sse",
        errorMessage: error == null ? reason : '$reason: $error',
      );
      return const _SseResult(_SseSendOutcome.interrupted);
    }

    StreamIterator<SseChatEvent>? events;
    void Function()? unhookPageHide;
    try {
      final client = _ref.read(sseAgentClientProvider);
      final stream = rejoin != null ? client.followRun(rejoin) : client.streamAgentEvents(
        message: message,
        sessionId: sessionId,
        agentId: agentId,
        useKnowledge: useRag,
        useMemory: useMemory,
        useTools: useTools,
        approvalIds: approvalIds,
        images: images,
        workspaceRoot: workspaceRoot,
        desktopTaskIsolation: desktopTaskIsolation,
      );

      events = StreamIterator(stream);
      _activeStreams[sessionId] = events;
      // Best effort when the tab is closed or reloaded mid-stream: write what has arrived. The
      // write may not finish before the page goes; the `inProgress` marker is what recovery
      // relies on (W-10).
      unhookPageHide = onPageHide(() {
        if (displayText.isNotEmpty) {
          unawaited(_updateMessageText(assistantMsgId, displayText, enqueue: false).catchError((_) {}));
        }
      });
      // Stop pressed while this turn was still saving its placeholder: nothing to wait for.
      if (_stoppedMessageIds.contains(assistantMsgId)) unawaited(events.cancel().catchError((_) {}));

      while (await events.moveNext()) {
        final event = events.current;
        switch (event.kind) {
          case SseEventKind.token:
            displayText += event.text ?? "";
            final now = DateTime.now();
            if (now.difference(lastDbUpdate).inMilliseconds > 500) {
              await _updateMessageText(assistantMsgId, displayText, enqueue: false);
              lastDbUpdate = now;
            }
            break;
          case SseEventKind.toolCalls:
            // What the model said it would call. Nothing runs it (ADR-006), so it never makes a
            // chip: only a `step` frame says a call was dispatched or held (UX-TL-02).
            break;
          case SseEventKind.step:
            if (event.step != null) {
              // G-14d: a later frame for the same `step_id` is that step's new status.
              upsertStep(steps, event.step!);
              meta = meta.copyWith(steps: List.of(steps));
              // One write for the step list and the chips: written apart, the list showed a
              // step as failed while its chip still said Running until the second write landed.
              final chipsChanged = applyStepToToolCalls(toolCalls, event.step!);
              // A step that is no longer running shows its result, not the live output.
              if (event.step!.status != 'running') {
                LiveCommandOutputs.instance.clearStep(assistantMsgId, event.step!.stepId);
              }
              await _updateMessageTurnMeta(assistantMsgId, meta, toolCalls: chipsChanged ? toolCalls : null);
            }
            break;
          case SseEventKind.toolOutput:
            // ADR-085: a running command's output. Held in memory under its step while it runs,
            // never written to the reply (its result is, as before).
            final running = liveOutputStep(steps, event.tool);
            if (running != null) {
              LiveCommandOutputs.instance.append(
                assistantMsgId,
                running.stepId,
                event.text ?? '',
                stderr: event.outputStream == 'stderr',
              );
            }
            break;
          case SseEventKind.actions:
            _ref.read(pendingActionsProvider(sessionId).notifier).setActions(event.actions ?? []);
            break;
          case SseEventKind.citations:
            citations
              ..clear()
              ..addAll((event.citations ?? []).map((c) => c.toString()));
            await _updateMessageCitations(assistantMsgId, citations);
            break;
          case SseEventKind.revision:
            displayText = event.text ?? displayText;
            // `revised` reads "changed by a safety check" in the status row. A correction the
            // kernel appended to an unbacked action claim is not that; the done frame's
            // degraded reasons say what it is instead.
            if (event.reason != 'unbacked_action_claim') {
              meta = meta.copyWith(revised: true);
            }
            await _updateMessageText(assistantMsgId, displayText);
            await _updateMessageTurnMeta(assistantMsgId, meta);
            break;
          case SseEventKind.error:
            debugPrint("[ChatRepository] SSE stream error event: ${event.message}");
            if (event.details != null) {
              debugPrint("[ChatRepository] SSE stream error details: ${event.details}");
            }
            if (event.errorKind == 'safety_violation' || event.postHoc) {
              // Never keep a guarded answer as a partial (F-31's rule is for dropped
              // connections): it would stay on screen and sync to every device.
              final withheld = event.postHoc || displayText.isNotEmpty;
              displayText = '';
              await _logTelemetry(
                eventType: "error",
                isOffline: false,
                latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
                modelUsed: "server-sse",
                errorMessage: withheld ? 'safety_violation: post_hoc' : 'safety_violation',
              );
              return _SseResult(withheld ? _SseSendOutcome.withheld : _SseSendOutcome.blocked);
            }
            final engineerRefusal = _engineerRefusal(event.errorKind);
            if (engineerRefusal != null) {
              // Refused before any provider call, so there is no partial text to keep.
              await _logTelemetry(
                eventType: "error",
                isOffline: false,
                latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
                modelUsed: "server-sse",
                errorMessage: event.errorKind,
              );
              return _SseResult(engineerRefusal, null, event.details);
            }
            if (displayText.isNotEmpty) {
              return await keepPartial("stream_error", error: event.message);
            }
            if (event.errorKind == 'capability_unavailable') {
              await _logTelemetry(
                eventType: "error",
                isOffline: false,
                latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
                modelUsed: "server-sse",
                errorMessage: 'capability_unavailable',
              );
              return _SseResult(_SseSendOutcome.unavailable, null, event.details);
            }
            await _logTelemetry(
              eventType: "error",
              isOffline: false,
              latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
              modelUsed: "server-sse",
              errorMessage: event.message,
            );
            return _SseResult(_SseSendOutcome.failed, event.errorKind ?? 'stream_error', event.details);
          case SseEventKind.done:
            sawDone = true;
            if (citations.isEmpty && (event.citations ?? []).isNotEmpty) {
              citations.addAll(event.citations!.map((c) => c.toString()));
              await _updateMessageCitations(assistantMsgId, citations);
            }
            final done = event.turnMeta ?? const TurnMeta();
            // G-14d: the turn is over, so nothing it reported as running still is.
            for (var i = 0; i < steps.length; i++) {
              if (steps[i].status == 'running') steps[i] = steps[i].withStatus(kStepUnfinished);
            }
            meta = done.copyWith(
              revised: meta.revised,
              steps: steps,
              // The loop's own frames arrive before `done`, which does not repeat them.
              loopNotes: loopNotes,
              steered: meta.steered,
              // Client-side: where the turn ran, so approving its held calls after a restart
              // resumes it in the same folder and worktree (G-14a, WP4).
              workspaceRoot: workspaceRoot,
              desktopTaskIsolation: desktopTaskIsolation,
              continuesAgent: continuesAgent,
              pickedModel: pickedModel,
              // The message id doubles as this turn's scoping key for pending confirmations --
              // stable even when the backend's own `turn_id` is absent (an un-upgraded backend).
              turnId: done.turnId ?? assistantMsgId,
            );
            await _updateMessageTurnMeta(assistantMsgId, meta);
            // The definition of done was for this task: spent once the turn is over, but not while
            // a plan is held for approval -- the approval resend runs it and must carry them again.
            if (meta.pendingToolCalls.isEmpty && !(meta.planMode?.awaitingApproval ?? false)) {
              await _spendCriteria(sessionId);
            }
            if (meta.pendingToolCalls.isNotEmpty) {
              // The backend's `pending_tool_calls` (the actual confirm-gated calls, with their
              // real arguments) replaces the old guess from `toolCalls` -- those are the native,
              // informational-only tool-call frames (ADR-006, never executed), which merely
              // often happened to line up with the real confirm-gated tool by coincidence.
              // `addPending` (not `setPending`): an earlier turn's still-unresolved confirmation
              // must not be silently dropped just because a later turn also produced one.
              _ref.read(pendingConfirmationProvider.notifier).addPending(
                    meta.pendingToolCalls
                        .map((p) => p.copyWith(turnId: meta.turnId))
                        .toList(),
                  );
            }
            // No name-only fallback any more: a tool name cannot approve anything (F-04), so a
            // guessed entry from informational `tool_calls` frames could never be confirmed.
            break;
          case SseEventKind.loop:
            // A message sent to this turn while it ran: whether the run read it, and its words.
            _ref.read(steerReceiptsProvider(sessionId).notifier).read(event.loopType, event.loopData);
            final added = event.loopType == 'redirected' ? steeredTexts(event.loopData) : const <String>[];
            if (added.isNotEmpty) {
              meta = meta.copyWith(steered: [...meta.steered, ...added]);
              await _updateMessageTurnMeta(assistantMsgId, meta);
              break;
            }
            final note = loopFrameNote(event.loopType, event.loopData);
            if (note != null && !loopNotes.contains(note)) {
              loopNotes.add(note);
              meta = meta.copyWith(loopNotes: List.of(loopNotes));
              await _updateMessageTurnMeta(assistantMsgId, meta);
            }
            break;
          case SseEventKind.run:
            // Kept from the start, so an app that is closed meanwhile finds the turn again.
            meta = meta.copyWith(serverRunId: event.runId);
            await _updateMessageTurnMeta(assistantMsgId, meta);
            break;
          case SseEventKind.backup:
            meta = meta.copyWith(smallBackup: true);
            await _updateMessageTurnMeta(assistantMsgId, meta);
            break;
          case SseEventKind.unknown:
            debugPrint("[ChatRepository] ignoring unrecognised SSE frame type: ${event.unknownType}");
            break;
        }
      }

      if (_stoppedMessageIds.contains(assistantMsgId)) return await keepPartial("stopped_by_user");
      if (!sawDone) {
        if (displayText.isNotEmpty) return await keepPartial("ended_without_done");
        await _logTelemetry(
          eventType: "failover",
          isOffline: false,
          latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
          modelUsed: "server-sse",
          errorMessage: "ended_without_done",
        );
        return const _SseResult(_SseSendOutcome.failed);
      }
      await _updateMessageText(assistantMsgId, displayText);
      await _logTelemetry(eventType: "request", isOffline: false, latencyMs: stopwatch.elapsedMilliseconds.toDouble(), modelUsed: "server-sse");
      return const _SseResult(_SseSendOutcome.succeeded);
    } on AuraApiError catch (e) {
      debugPrint("[ChatRepository] SSE path failed: $e");
      // The same refusals as an HTTP status (403 / 429) before the stream opened.
      final engineerRefusal = _engineerRefusal(e.error);
      if (engineerRefusal != null && displayText.isEmpty) {
        await _logTelemetry(
          eventType: "error",
          isOffline: false,
          latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
          modelUsed: "server-sse",
          errorMessage: e.error,
        );
        return _SseResult(engineerRefusal, null, e.details);
      }
      if (displayText.isNotEmpty || _stoppedMessageIds.contains(assistantMsgId)) {
        return await keepPartial("stream_failed", error: e.message);
      }
      if (e.statusCode == 402 && e.error == 'plan_limit') {
        // Refused before generating: not a connection problem, and retrying cannot help.
        return _SseResult(_SseSendOutcome.planLimit, chatPlanLimitText(e));
      }
      await _logTelemetry(
        eventType: "failover",
        isOffline: false,
        latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
        modelUsed: "server-sse",
        errorMessage: e.message,
      );
      return _SseResult(_SseSendOutcome.failed, e.error, e.details);
    } catch (e) {
      debugPrint("[ChatRepository] SSE path failed: $e");
      // Includes the idle timeout (`ChatStreamIdleTimeoutException`) after a partial answer.
      if (displayText.isNotEmpty || _stoppedMessageIds.contains(assistantMsgId)) {
        return await keepPartial("stream_failed", error: e.toString());
      }
      await _logTelemetry(
        eventType: "failover",
        isOffline: false,
        latencyMs: stopwatch.elapsedMilliseconds.toDouble(),
        modelUsed: "server-sse",
        errorMessage: e.toString(),
      );
      return const _SseResult(_SseSendOutcome.failed);
    } finally {
      // Every `return keepPartial` above is awaited, so this runs after its writes, not beside them.
      await _settleToolCalls(assistantMsgId, toolCalls);
      LiveCommandOutputs.instance.clearScope(assistantMsgId);
      unhookPageHide?.call();
      if (identical(_activeStreams[sessionId], events)) _activeStreams.remove(sessionId);
      // Ends the generator (and its connection) on every early return above; a no-op once the
      // stream has finished on its own.
      if (events != null) unawaited(events.cancel().catchError((_) {}));
    }
  }

  /// Drops the definition of done a finished turn used (`chat_plan_choice.dart`). The plan mode
  /// stays: it is the person's standing choice for this conversation. Never fails the turn.
  Future<void> _spendCriteria(String conversationId) async {
    try {
      if (await _ref.read(chatPlanChoiceStoreProvider).clearCriteria(conversationId)) {
        // A sheet or badge that is showing this conversation reloads from the store.
        _ref.invalidate(chatPlanChoiceProvider(conversationId));
      }
    } catch (e) {
      debugPrint("[ChatRepository] could not clear the definition of done: $e");
    }
  }

  /// Records a user-initiated connection-issue report in local telemetry.
  /// Does not claim a remote ticket was opened.
  Future<void> reportConnectionIssue({
    required String conversationId,
    required String messageId,
  }) async {
    await _logTelemetry(
      eventType: "user_report",
      isOffline: false,
      latencyMs: 0,
      modelUsed: "server-sse",
      errorMessage: "connection_issue conversation=$conversationId message=$messageId",
    );
  }

  Future<void> _logTelemetry({
    required String eventType,
    required bool isOffline,
    required double latencyMs,
    required String modelUsed,
    String? errorMessage,
  }) async {
    try {
      await _db.insertTelemetry(TelemetryLogsCompanion.insert(
        id: _uuid.v4(),
        eventType: eventType,
        latencyMs: latencyMs,
        agentUsed: "chat_repository",
        modelUsed: modelUsed,
        isOffline: isOffline,
        errorMessage: Value(errorMessage),
        createdAt: DateTime.now(),
      ));
    } catch (e) {
      debugPrint("[ChatRepository] Failed to log telemetry: $e");
    }
  }

  // Updates message content in Drift database
  /// Clears the in-progress marker once a turn has settled in this session (W-10). Not synced:
  /// turn meta stays on the device.
  Future<void> _settleTurn(String messageId) async {
    final row = await (_db.select(_db.messages)..where((m) => m.id.equals(messageId))).getSingleOrNull();
    if (row == null) return;
    final meta = TurnMeta.decode(row.turnMetaJson);
    if (!meta.inProgress) return;
    await (_db.update(_db.messages)..where((m) => m.id.equals(messageId))).write(
      MessagesCompanion(turnMetaJson: Value(meta.copyWith(inProgress: false).encode())),
    );
  }

  final _recoveredConversations = <String>{};

  /// Marks assistant replies that a previous session left mid-stream as interrupted (W-10).
  ///
  /// A reload or closed tab never reaches [sendChatMessage]'s cleanup, so the row keeps its
  /// in-progress marker while the in-memory streaming flag is gone: whatever partial text it
  /// holds then reads as a finished answer, and the empty placeholder had already synced to
  /// other devices. Rows still being streamed by this session are left alone. A partial answer
  /// is kept, marked [TurnMeta.interrupted] (the same mark Stop and a dropped stream use) and
  /// queued so the other devices get the text; an empty one needs no text, and its retry card
  /// shows once the marker is cleared. Returns how many rows were recovered.
  Future<int> recoverInterruptedTurns({String? conversationId}) async {
    final streaming = _ref.read(streamingMessagesProvider).values.toSet();
    // Turn meta is stored encrypted, so it cannot be matched in SQL: take the newest assistant
    // rows (an orphan is a recent one) and read the marker from each.
    final since = DateTime.now().subtract(const Duration(days: 3));
    final query = _db.select(_db.messages)
      ..where((m) =>
          m.role.equals('assistant') &
          m.createdAt.isBiggerThanValue(since) &
          (conversationId == null ? const Constant(true) : m.conversationId.equals(conversationId)))
      ..orderBy([
        (m) => OrderingTerm(expression: m.createdAt, mode: OrderingMode.desc),
        (m) => OrderingTerm(expression: m.rowId, mode: OrderingMode.desc),
      ])
      ..limit(50);
    var recovered = 0;
    for (final row in await query.get()) {
      if (streaming.contains(row.id)) continue;
      final meta = TurnMeta.decode(row.turnMetaJson);
      if (!meta.inProgress) continue;
      if (meta.serverRunId != null && !_isStreaming(row.conversationId)) {
        // The server held this turn, so closing the app did not cut it off.
        unawaited(_rejoinRun(row, meta).catchError((e) => debugPrint("[ChatRepository] rejoin failed: $e")));
        continue;
      }
      final hasText = row.content.trim().isNotEmpty;
      await _updateMessageTurnMeta(
        row.id,
        meta.copyWith(inProgress: false, interrupted: hasText || meta.interrupted),
      );
      recovered++;
    }
    return recovered;
  }

  /// Finishes the reply [row] from the run it was following when the app was closed: whatever the
  /// server wrote meanwhile, and the rest live when the run is still going.
  Future<void> _rejoinRun(Message row, TurnMeta meta) async {
    final conversationId = row.conversationId;
    _ref.read(streamingMessagesProvider.notifier).start(conversationId, row.id);
    try {
      final result = await _sendViaSse(
        message: '',
        sessionId: conversationId,
        agentId: row.agentId ?? _ref.read(activeAgentIdProvider),
        useRag: false,
        useMemory: false,
        useTools: false,
        approvalIds: meta.approvalIds,
        assistantMsgId: row.id,
        workspaceRoot: meta.workspaceRoot,
        desktopTaskIsolation: meta.desktopTaskIsolation,
        continuesAgent: meta.continuesAgent,
        pickedModel: meta.pickedModel,
        rejoin: meta.serverRunId,
      );
      switch (result.outcome) {
        case _SseSendOutcome.succeeded || _SseSendOutcome.interrupted:
          break;
        case _SseSendOutcome.withheld:
          await _updateMessageText(row.id, kChatWithheldText);
        case _SseSendOutcome.blocked:
          await _updateMessageText(row.id, kChatBlockedText);
        default:
          // The run is no longer kept, or ended without an answer.
          final hasText = row.content.trim().isNotEmpty;
          if (hasText) {
            final now = await messageById(row.id);
            await _updateMessageTurnMeta(row.id, TurnMeta.decode(now?.turnMetaJson).copyWith(interrupted: true));
          } else {
            await _updateMessageText(
              row.id,
              await _alreadyApproved(meta.approvalIds)
                  ? kChatApprovalAlreadyUsedText
                  : chatConnectionErrorText(result.message, result.details),
            );
          }
      }
      if (meta.approvalIds.isNotEmpty) await _closeHeldTurn(conversationId, meta.approvalIds);
    } finally {
      await _settleTurn(row.id);
      _stoppedMessageIds.remove(row.id);
      _ref.read(streamingMessagesProvider.notifier).finish(conversationId, row.id);
    }
  }

  Future<void> _updateMessageText(String messageId, String text, {bool enqueue = true}) async {
    await (_db.update(_db.messages)..where((m) => m.id.equals(messageId))).write(
      MessagesCompanion(
        content: Value(text),
        updatedAt: Value(DateTime.now()),
      ),
    );
    if (enqueue) await _enqueueUpsert(messageId);
  }

  // Persists RAG citation labels for a message, called each time the `citations` (or, as a
  // fallback, `done`) SSE frame arrives.
  Future<void> _updateMessageCitations(String messageId, List<String> citations) async {
    await (_db.update(_db.messages)..where((m) => m.id.equals(messageId))).write(
      MessagesCompanion(
        citationsJson: Value(jsonEncode(citations)),
        updatedAt: Value(DateTime.now()),
      ),
    );
    await _enqueueUpsert(messageId);
  }

  /// Persists that the person answered [messageId]'s found skill (approved or dismissed), so the
  /// reply no longer offers it, here or after a restart (ADR-076).
  Future<void> markSkillProposalResolved(String messageId) async {
    final row = await (_db.select(_db.messages)..where((m) => m.id.equals(messageId))).getSingleOrNull();
    if (row == null) return;
    final meta = TurnMeta.decode(row.turnMetaJson);
    if (meta.skillProposal == null || meta.skillProposalResolved) return;
    await _updateMessageTurnMeta(messageId, meta.copyWith(skillProposalResolved: true));
  }

  /// The agent that answered [conversationId]'s latest reply before [exceptId] (ADR-079): the
  /// lead the server picked for an automatic turn, or the persona it resolved to. Null when the
  /// chat has no earlier reply, or that reply does not say.
  Future<String?> _lastAnsweringAgent(String conversationId, {required String exceptId}) async {
    final rows = await (_db.select(_db.messages)
          ..where((m) =>
              m.conversationId.equals(conversationId) & m.role.equals('assistant') & m.id.equals(exceptId).not())
          ..orderBy([(m) => OrderingTerm.desc(m.createdAt)])
          ..limit(1))
        .get();
    if (rows.isEmpty) return null;
    final meta = TurnMeta.decode(rows.first.turnMetaJson);
    final agent = meta.route?.lead ?? meta.resolvedAgent;
    return agent == null || agent.isEmpty || agent == kAutoAgentId ? null : agent;
  }

  /// Writes the turn's meta and, when given, its [toolCalls] in the same row update, so the step
  /// list and the tool chips under a reply never show two different states of one step.
  Future<void> _updateMessageTurnMeta(
    String messageId,
    TurnMeta meta, {
    List<Map<String, dynamic>>? toolCalls,
  }) async {
    await (_db.update(_db.messages)..where((m) => m.id.equals(messageId))).write(
      MessagesCompanion(
        turnId: Value(meta.turnId),
        turnMetaJson: Value(meta.encode()),
        toolCallsJson: toolCalls == null ? const Value.absent() : Value(jsonEncode(toolCalls)),
        updatedAt: Value(DateTime.now()),
      ),
    );
    await _enqueueUpsert(messageId);
  }

  /// Once a turn's stream is over nothing in it is still running. `outcome` keeps what the server
  /// last said; `settled` is what stops the pulse in older app versions.
  Future<void> _settleToolCalls(String messageId, List<Map<String, dynamic>> toolCalls) async {
    if (toolCalls.every((c) => c['settled'] == true)) return;
    for (final call in toolCalls) {
      call['settled'] = true;
    }
    try {
      await _updateMessageToolCalls(messageId, toolCalls);
    } catch (e) {
      debugPrint("[ChatRepository] could not settle tool calls: $e");
    }
  }

  // Persists a reply's tool calls, written as each `step` frame changes them.
  Future<void> _updateMessageToolCalls(String messageId, List<Map<String, dynamic>> toolCalls) async {
    await (_db.update(_db.messages)..where((m) => m.id.equals(messageId))).write(
      MessagesCompanion(
        toolCallsJson: Value(jsonEncode(toolCalls)),
        updatedAt: Value(DateTime.now()),
      ),
    );
    await _enqueueUpsert(messageId);
  }

  // Delete Conversation session history
  //
  // Local rows, their sync copies (tombstones through the outbox), and the
  // server's transcript of the session, which the assistant re-reads on every
  // later turn of it. That last part used to be missing: a deleted chat's
  // history kept being injected into new turns (audit F-07). It is retried by
  // [RemoteDeletes] until the server confirms it.
  Future<void> clearConversation(String conversationId) async {
    final rows = await (_db.select(_db.messages)..where((m) => m.conversationId.equals(conversationId))).get();
    await (_db.delete(_db.messages)..where((m) => m.conversationId.equals(conversationId))).go();
    for (final row in rows) {
      await _enqueueDelete(row.id);
    }
    // Its title and pin go with it, on every device.
    final settings = await (_db.select(_db.conversations)..where((c) => c.conversationId.equals(conversationId))).get();
    await (_db.delete(_db.conversations)..where((c) => c.conversationId.equals(conversationId))).go();
    for (final row in settings) {
      await _db.enqueueOutbox(table: 'conversations', recordId: row.id, operation: 'delete');
    }
    await _ref.read(remoteDeletesProvider).request(RemoteDeleteKind.chatSession, conversationId);
    // This device's plan choice for the conversation goes with it.
    await _ref.read(chatPlanChoiceStoreProvider).clear(conversationId);
    await _ref.read(chatPermissionModeStoreProvider).clear(conversationId);
    await _ref.read(chatSourcesChoiceStoreProvider).clear(conversationId);
  }
}

final chatRepositoryProvider = Provider<ChatRepository>((ref) {
  final db = ref.watch(databaseProvider);
  return ChatRepository(db, ref);
});

/// G-14a: brings back a conversation's unanswered held calls (still inside the server's TTL)
/// the first time it is shown in this app session. The chat screens watch it for the open
/// conversation; it runs once per conversation.
final pendingConfirmationRehydrationProvider = FutureProvider.family<void, String>(
  (ref, conversationId) => ref.read(chatRepositoryProvider).rehydratePendingConfirmations(conversationId),
);

/// See [ChatRepository.watchLatestAssistantId]: which of a conversation's failed turns may still
/// offer Retry. Not retried on error: the bubble then simply keeps its Retry, as before.
final latestAssistantMessageIdProvider = StreamProvider.autoDispose.family<String?, String>(
  (ref, conversationId) => ref.watch(chatRepositoryProvider).watchLatestAssistantId(conversationId),
  retry: (_, _) => null,
);

/// The open conversation. An app start opens a new, empty one ([newConversationId]), unless it is a
/// page refresh or a restart that goes back to a chat ([chatToReopenProvider]). Signing out calls
/// [startNew], so whoever signs in next starts on a new one.
///
/// It used to start on one fixed chat, `default_session` ("Default Workspace"), which is now a chat
/// like any other.
class ActiveConversation extends Notifier<String> {
  @override
  String build() {
    final start = ref.read(chatToReopenProvider).take();
    final id = start?.id ?? newConversationId();
    if (start == null || start.isNew) startNewChat(ref, id);
    rememberOpenChat(id);
    return id;
  }

  void setSession(String id) {
    rememberOpenChat(id);
    state = id;
  }

  /// Opens a new, empty chat.
  void startNew() {
    final id = newConversationId();
    startNewChat(ref, id);
    setSession(id);
  }
}

final activeConversationIdProvider = NotifierProvider<ActiveConversation, String>(() {
  return ActiveConversation();
});

/// How many of a conversation's most recent messages are loaded, per conversation. Starts at
/// [ChatVisibleMessageLimit.pageSize] and grows via [ChatVisibleMessageLimit.loadMore] --
/// bounding the initial decrypt cost of opening a long conversation (see [ChatRepository.watchMessages]).
class ChatVisibleMessageLimit extends Notifier<int> {
  ChatVisibleMessageLimit(this.conversationId);

  final String conversationId;
  static const int pageSize = 60;

  @override
  int build() => pageSize;

  void loadMore() => state += pageSize;
}

final chatVisibleMessageLimitProvider =
    NotifierProvider.family<ChatVisibleMessageLimit, int, String>(
        (conversationId) => ChatVisibleMessageLimit(conversationId));

// Messages List stream provider
final chatMessagesStreamProvider = StreamProvider.family.autoDispose<List<Message>, String>((ref, conversationId) {
  final repository = ref.watch(chatRepositoryProvider);
  final limit = ref.watch(chatVisibleMessageLimitProvider(conversationId));
  return repository.watchMessages(conversationId, limit: limit);
});

/// Leaves out sessions whose delete is still inside its undo window -- see
/// undoable_deletes.dart for why the delete itself waits.
Stream<List<String>> _withoutPendingDeletes(Ref ref, Stream<List<String>> sessions) {
  final pendingDeletes = ref.watch(undoableDeletesProvider);
  if (pendingDeletes.isEmpty) return sessions;
  return sessions.map(
    (list) => list.where((s) => !pendingDeletes.contains(chatSessionUndoKey(s))).toList(),
  );
}

/// The title a conversation list shows for a first message [content]: its text (not the
/// "[N images attached]" marker), on one line, at most [maxLength] characters. Null when nothing
/// readable is left.
String? conversationTitleFrom(String content, {int maxLength = 48}) {
  final text = splitImagesNote(content).text.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (text.isEmpty) return null;
  if (text.length <= maxLength) return text;
  return '${text.substring(0, maxLength - 1).trimRight()}…';
}

/// One conversation's list title; null until it has a message of the user's own.
final conversationTitleProvider = StreamProvider.autoDispose.family<String?, String>((ref, conversationId) {
  return ref.watch(chatRepositoryProvider).watchConversationTitle(conversationId);
});

/// What the person set on each chat (title, pin), by conversation id.
final conversationSettingsProvider = StreamProvider.autoDispose<Map<String, ChatConversation>>((ref) {
  return ref.watch(chatRepositoryProvider).watchConversationSettings();
});

/// Every conversation's list title, from one query (see [ChatRepository.watchConversationTitles]).
final conversationTitlesProvider = StreamProvider.autoDispose<Map<String, String?>>((ref) {
  return ref.watch(chatRepositoryProvider).watchConversationTitles();
});

// Conversations list stream provider
final conversationsStreamProvider = StreamProvider.autoDispose<List<String>>((ref) {
  final repository = ref.watch(chatRepositoryProvider);
  return _withoutPendingDeletes(ref, repository.watchConversations());
});

/// Conversations involving one specific persona -- see [ChatRepository.watchConversationsForAgent].
final agentConversationsStreamProvider =
    StreamProvider.family.autoDispose<List<String>, String>((ref, agentId) {
  final repository = ref.watch(chatRepositoryProvider);
  return _withoutPendingDeletes(ref, repository.watchConversationsForAgent(agentId));
});
