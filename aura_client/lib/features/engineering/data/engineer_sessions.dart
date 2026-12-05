/// The Engineer tab's code sessions: any chat with at least one Engineer reply, and how each one
/// stands. Everything here is what this device knows (its own rows and turn data) plus the
/// server's list of held approvals; nothing about a session run elsewhere is guessed.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';

/// How a session stands, most urgent first.
enum EngineerSessionStatus { needsApproval, running, done, failed, stopped }

class EngineerSession {
  const EngineerSession({
    required this.id,
    required this.status,
    required this.updatedAt,
    this.title,
    this.lastCommand,
    this.workspaceRoot,
    this.archived = false,
    this.heldUntil,
  });

  /// The conversation id.
  final String id;

  /// The chat's name, or its first message; null while it has neither.
  final String? title;

  final EngineerSessionStatus status;
  final DateTime updatedAt;

  /// The command of the newest `run_command` call of the latest reply, or null.
  final String? lastCommand;

  /// The folder on the user's computer, known only when this phone ran the turn there.
  final String? workspaceRoot;

  final bool archived;

  /// When the call this device holds stops being approvable, or null when it holds none.
  final DateTime? heldUntil;
}

/// The session as its newest reply shows it. The status is the first that applies: running while a
/// reply streams; needing approval while the server lists one, or this device still holds an
/// unanswered call inside the server's window ([kHeldTurnTtl]); failed (no connection, or the
/// turn was refused or withheld); stopped; else done.
EngineerSession engineerSessionFrom({
  required String id,
  required Message latestAssistant,
  required bool streaming,
  required bool serverPending,
  required DateTime now,
  String? title,
  bool archived = false,
}) {
  final meta = TurnMeta.decode(latestAssistant.turnMetaJson);
  final heldHere = meta.pendingToolCalls.isNotEmpty &&
      !meta.confirmationResolved &&
      latestAssistant.createdAt.isAfter(now.subtract(kHeldTurnTtl));
  final EngineerSessionStatus status;
  if (streaming) {
    status = EngineerSessionStatus.running;
  } else if (serverPending || heldHere) {
    status = EngineerSessionStatus.needsApproval;
  } else if (isChatConnectionErrorText(latestAssistant.content) || isChatRefusedText(latestAssistant.content)) {
    status = EngineerSessionStatus.failed;
  } else if (meta.interrupted) {
    status = EngineerSessionStatus.stopped;
  } else {
    status = EngineerSessionStatus.done;
  }
  return EngineerSession(
    id: id,
    title: title,
    status: status,
    updatedAt: latestAssistant.updatedAt ?? latestAssistant.createdAt,
    lastCommand: _lastCommand(latestAssistant, meta),
    workspaceRoot: meta.workspaceRoot,
    archived: archived,
    heldUntil: heldHere ? latestAssistant.createdAt.add(kHeldTurnTtl) : null,
  );
}

const _commandTool = 'run_command';

/// A call still held is newer than any the reply's tool frames named, so it comes first.
String? _lastCommand(Message reply, TurnMeta meta) {
  for (final call in meta.pendingToolCalls.reversed) {
    final command = call.arguments['command']?.toString();
    if (call.tool == _commandTool && command != null && command.isNotEmpty) return command;
  }
  final raw = reply.toolCallsJson;
  if (raw == null || raw.isEmpty) return null;
  try {
    for (final call in (jsonDecode(raw) as List).reversed) {
      if (call is! Map || call['name'] != _commandTool) continue;
      final arguments = call['arguments'];
      final command = arguments is Map ? arguments['command']?.toString() : null;
      if (command != null && command.isNotEmpty) return command;
    }
  } on FormatException catch (e) {
    debugPrint('[Engineer] unreadable tool calls on ${reply.id}: $e');
  }
  return null;
}

/// Needs approval first, then running, then everything else; newest first within each.
int _byUrgencyThenNewest(EngineerSession a, EngineerSession b) {
  int rank(EngineerSession s) => switch (s.status) {
        EngineerSessionStatus.needsApproval => 0,
        EngineerSessionStatus.running => 1,
        _ => 2,
      };
  final byRank = rank(a).compareTo(rank(b));
  return byRank != 0 ? byRank : b.updatedAt.compareTo(a.updatedAt);
}

final _latestRepliesProvider = StreamProvider.autoDispose<Map<String, Message>>(
  (ref) => ref.watch(chatRepositoryProvider).watchLatestAssistantMessages(),
);

/// The approvals the server is waiting on. Empty when it keeps no approval ledger or cannot be
/// reached: the list then shows what this device knows.
final _serverHeldProvider = FutureProvider.autoDispose<List<ServerApproval>>((ref) async {
  // Asked again when this device's held calls or replies in flight change.
  ref.watch(pendingConfirmationProvider);
  ref.watch(streamingMessagesProvider);
  try {
    return await ref.read(serverApprovalsClientProvider).pending();
  } catch (e) {
    debugPrint('[Engineer] could not read held approvals: $e');
    return const [];
  }
}, retry: (_, _) => null);

final engineerSessionsProvider = Provider.autoDispose<AsyncValue<List<EngineerSession>>>((ref) {
  final ids = ref.watch(agentConversationsStreamProvider(kEngineerAgentId));
  final replies = ref.watch(_latestRepliesProvider);
  final titles = ref.watch(conversationTitlesProvider).value ?? const <String, String?>{};
  final settings = ref.watch(conversationSettingsProvider).value ?? const <String, ChatConversation>{};
  final streaming = ref.watch(streamingMessagesProvider);
  final serverHeld = ref.watch(_serverHeldProvider).value ?? const <ServerApproval>[];
  final held = {for (final approval in serverHeld) ?approval.sessionId};

  for (final source in [ids, replies]) {
    if (source.hasError) return AsyncError(source.error!, source.stackTrace ?? StackTrace.empty);
  }
  if (!ids.hasValue || !replies.hasValue) return const AsyncLoading();

  final now = DateTime.now();
  final sessions = [
    for (final id in ids.requireValue)
      if (replies.requireValue[id] case final reply?)
        engineerSessionFrom(
          id: id,
          latestAssistant: reply,
          streaming: streaming.containsKey(id),
          serverPending: held.contains(id),
          now: now,
          title: settings[id]?.title ?? titles[id],
          archived: settings[id]?.archived ?? false,
        ),
  ]..sort(_byUrgencyThenNewest);

  // An approval stops waiting when its window closes, with nothing written to say so: look again
  // at the first such moment still ahead.
  final ahead = [
    for (final session in sessions) ?session.heldUntil,
    for (final approval in serverHeld) ?approval.expiresAt,
  ].where((moment) => moment.isAfter(now)).toList()
    ..sort();
  if (ahead.isNotEmpty) {
    final timer = Timer(ahead.first.difference(now) + const Duration(milliseconds: 500), () {
      ref.invalidate(_serverHeldProvider);
      ref.invalidateSelf();
    });
    ref.onDispose(timer.cancel);
  }
  return AsyncData(sessions);
});
