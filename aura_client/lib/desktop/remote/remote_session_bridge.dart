/// Connects [RemoteSessionPublisher] to the running IDE: the open folder becomes a project, the
/// active agent conversation becomes a session, and the phone's `message` / `stop` commands act
/// on that conversation.
///
/// Mounted once in the shell. Best effort and silent: with no phone linked it does one cheap
/// `GET /remote/phones` a minute and nothing else; a failure anywhere is swallowed so the chat is
/// never affected.
///
/// A phone `message` goes into the same chat the person types in, but never as if it were typed
/// here. It is relayed only while this computer's own "allow control from my phone and the web"
/// switch is on (read from the daemon at that moment; anything else drops it, and the server
/// refuses such a message too), and it names the link it came over. The server then runs the turn
/// with the remote origin: each change it makes on this computer is held for approval, and the
/// daemon applies its Remote Control and terminal switches and its approvals, as it does for any
/// turn started from the phone. A `stop` only ends work and is always honoured.
library;

import 'dart:async';

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/desktop/remote/remote_project.dart';
import 'package:aura_client/desktop/remote/remote_session_publisher.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/active_agent.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';

/// The link a phone `message` may be relayed under, or null to drop it. Fail closed: a message
/// that can't say which link it came over is dropped, and so is one that arrives while this
/// computer's Remote Control switch is off, unreadable, or the check fails.
Future<String?> relayLinkFor(
  RemoteCommand command,
  Future<bool> Function() remoteControlOn,
) async {
  if (command.kind != 'message' || (command.text ?? '').trim().isEmpty) return null;
  final linkId = command.linkId;
  if (linkId == null || linkId.isEmpty) return null;
  try {
    return await remoteControlOn() ? linkId : null;
  } on Object {
    return null;
  }
}

final remoteSessionPublisherProvider = Provider<RemoteSessionPublisher>((ref) {
  final publisher = RemoteSessionPublisher(
    ref.read(remoteControlClientProvider),
  );
  ref.onDispose(publisher.dispose);
  return publisher;
});

class RemoteSessionBridge extends ConsumerStatefulWidget {
  const RemoteSessionBridge({super.key, required this.child});

  final Widget child;

  @override
  ConsumerState<RemoteSessionBridge> createState() =>
      _RemoteSessionBridgeState();
}

class _RemoteSessionBridgeState extends ConsumerState<RemoteSessionBridge> {
  static const _tick = Duration(seconds: 3);

  Timer? _timer;
  StreamSubscription<RemoteCommand>? _commands;
  RemoteSessionPublisher? _publisher;
  DateTime _lastRefresh = DateTime.fromMillisecondsSinceEpoch(0);
  DateTime _lastProject = DateTime.fromMillisecondsSinceEpoch(0);
  String? _projectKey;
  int _projectFiles = 0;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    // First tick after a delay: nothing happens during start-up, and nothing at all in a test
    // that finishes first.
    _timer = Timer.periodic(_tick, (_) => unawaited(_run()));
  }

  @override
  void dispose() {
    _timer?.cancel();
    _commands?.cancel();
    super.dispose();
  }

  RemoteSessionPublisher? _ensurePublisher() {
    try {
      final existing = _publisher;
      if (existing != null) return existing;
      final created = ref.read(remoteSessionPublisherProvider);
      _commands = created.commands.listen((c) => unawaited(_onCommand(c)));
      return _publisher = created;
    } on Object {
      return null;
    }
  }

  Future<void> _run() async {
    if (_busy || !mounted) return;
    _busy = true;
    try {
      final publisher = _ensurePublisher();
      if (publisher == null) return;
      final now = DateTime.now();
      // Looking for links is cheap but not free: once a minute while none, every 20 s once linked.
      if (now.difference(_lastRefresh) >
          Duration(seconds: publisher.hasLinks ? 20 : 60)) {
        _lastRefresh = now;
        await publisher.refreshLinks();
      }
      if (!publisher.hasLinks) return;
      await publisher.heartbeatDue();
      await _publishProject(publisher, now);
      final conversationId = ref.read(activeConversationIdProvider);
      await _publishSession(publisher, conversationId);
      await publisher.pollCommands(conversationId);
    } on Object {
      // Never let the phone link break the IDE.
    } finally {
      _busy = false;
    }
  }

  Future<void> _publishProject(
    RemoteSessionPublisher publisher,
    DateTime now,
  ) async {
    final workspace = ref.read(workspaceNotifierProvider).activeWorkspace;
    if (workspace == null) return;
    final root = workspace.rootPath;
    final changed = _projectKey != root;
    if (!changed && now.difference(_lastProject) < const Duration(minutes: 5)) {
      return;
    }
    _projectKey = root;
    _lastProject = now;
    if (changed) _projectFiles = await countProjectFiles(root) ?? 0;
    await publisher.publishProject(
      projectId: remoteProjectId(root),
      name: remoteProjectName(root),
      fileCount: _projectFiles,
    );
  }

  Future<void> _publishSession(
    RemoteSessionPublisher publisher,
    String conversationId,
  ) async {
    final root = ref.read(workspaceNotifierProvider).activeWorkspace?.rootPath;
    if (root == null) return;
    final messages =
        ref.read(chatMessagesStreamProvider(conversationId)).value ?? const [];
    final streaming = ref.read(streamingMessageIdProvider(conversationId));
    // Steps of the reply being written and of the newest reply: older turns' steps are history
    // the phone does not need, and the newest one's final statuses land with its reply.
    final replies = messages.where((m) => m.role == 'assistant').toList();
    final stepTurns = {?streaming, if (replies.isNotEmpty) replies.last.id};
    await publisher.publishSession(
      sessionId: conversationId,
      projectId: remoteProjectId(root),
      title: remoteProjectName(root),
      status: streaming != null ? 'running' : 'done',
      messages: [
        for (final m in messages)
          // A message still being written is sent when it is finished, never in pieces.
          if ((m.role == 'user' || m.role == 'assistant') && m.id != streaming)
            PublishedMessage(id: m.id, role: m.role, text: m.content),
      ],
      steps: [
        for (final m in messages)
          if (stepTurns.contains(m.id))
            PublishedTurnSteps(
              messageId: m.id,
              steps: [
                for (final s in _latestSteps(
                  TurnMeta.decode(m.turnMetaJson).steps,
                ))
                  if (s.stepId != null)
                    PublishedStep(
                      stepId: s.stepId!,
                      status: s.status,
                      label: s.label ?? s.kind ?? '',
                    ),
              ],
            ),
      ],
    );
  }

  /// One entry per step id with its latest status (rows stored before steps were updated in place
  /// hold one entry per status frame).
  static List<TurnStep> _latestSteps(List<TurnStep> steps) {
    final rows = <TurnStep>[];
    for (final step in steps) {
      upsertStep(rows, step);
    }
    return rows;
  }

  Future<void> _onCommand(RemoteCommand command) async {
    if (!mounted) return;
    try {
      final conversationId = ref.read(activeConversationIdProvider);
      if (command.kind == 'stop') {
        ref.read(chatRepositoryProvider).stopStreaming(conversationId);
        return;
      }
      // The server enforces consent on every Engineer turn; this only avoids sending a turn that
      // is certain to be refused, and never shows a sheet on someone else's behalf.
      final consent = ref.read(engineerConsentProvider).value;
      if (consent == null || !consent.isCurrent) return;
      if (ref.read(streamingMessageIdProvider(conversationId)) != null) return;
      final linkId = await relayLinkFor(command, ref.read(hostdRemoteControlCheckProvider));
      if (linkId == null || !mounted) return;
      final root = ref
          .read(workspaceNotifierProvider)
          .activeWorkspace
          ?.rootPath;
      await ref
          .read(chatViewModelProvider.notifier)
          .sendMessage(
            command.text!,
            conversationId: conversationId,
            agentId: ref.read(activeAgentIdProvider),
            workspaceRoot: root,
            desktopTaskIsolation: true,
            remoteLinkId: linkId,
          );
    } on Object {
      // The phone sees the message missing from the session; nothing here is worth a dialog.
    }
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
