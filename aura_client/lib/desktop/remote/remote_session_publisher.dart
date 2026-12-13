/// Publishes the IDE's agent session to the phones linked to it, and reads their commands back.
///
/// Spec: `docs/superpowers/specs/2026-12-05-aura-ide-desktop-phase2-design.md`. Contract:
/// `docs/superpowers/specs/2026-12-05-ide-backend-api-contract.md` sections 2-4.
///
/// **Never approves anything.** The only things this class sends are heartbeats, projects,
/// sessions and events; the only thing it reads back is `message` and `stop` commands. A held call
/// is approved through the chat's own approval card (IDE) or `/approvals` (phone); there is no
/// approval method here, and `test/desktop/remote_session_publisher_test.dart` pins that.
///
/// Best effort: every public method swallows its own failures (backing off per link) so a flaky
/// network can never break the chat. With no linked phone nothing is sent at all.
library;

import 'dart:async';

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';

/// The contract's cap on a message's text.
const int maxEventTextChars = 8000;
const int maxEventsPerCall = 50;

/// A chat message ready to publish: settled (no longer streaming) and not a system message.
class PublishedMessage {
  const PublishedMessage({
    required this.id,
    required this.role,
    required this.text,
  });

  final String id;

  /// `user` or `assistant`.
  final String role;
  final String text;
}

/// One step of an agent's turn, as the IDE's chat shows it (`TurnStep`).
class PublishedStep {
  const PublishedStep({required this.stepId, this.status, this.label = ''});

  /// The server's id for the step, unique within its turn only.
  final String stepId;

  /// The chat's status word; only the contract's five are sent, anything else as none.
  final String? status;
  final String label;
}

/// The steps of one turn, keyed by that turn's message id so ids from two turns never meet.
class PublishedTurnSteps {
  const PublishedTurnSteps({required this.messageId, required this.steps});

  final String messageId;
  final List<PublishedStep> steps;
}

const _stepStatuses = {'running', 'succeeded', 'failed', 'skipped', 'blocked'};

/// The contract's step status for the chat's word: `done` is `succeeded`, a word it has no
/// match for (`degraded`, an unknown one) is sent as none rather than guessed.
String? remoteStepStatus(String? status) => switch (status) {
  'done' => 'succeeded',
  final s? when _stepStatuses.contains(s) => s,
  _ => null,
};

final _notIdChar = RegExp(r'[^A-Za-z0-9._:-]');

/// A `step_id` the server accepts (`[A-Za-z0-9._:-]{1,64}`) that is unique across turns: the
/// turn's message id (shortened) and the step's own id.
String remoteStepId(String messageId, String stepId) {
  final turn = messageId.replaceAll(_notIdChar, '');
  final step = stepId.replaceAll(_notIdChar, '');
  final id =
      '${turn.length > 16 ? turn.substring(0, 16) : turn}:${step.isEmpty ? 'step' : step}';
  return id.length > 64 ? id.substring(0, 64) : id;
}

enum LinkHealth { active, idle }

class LinkState {
  LinkState(this.link);

  LinkedPhone link;
  LinkHealth health = LinkHealth.active;
  DateTime nextHeartbeat = DateTime.fromMillisecondsSinceEpoch(0);
  Duration backoff = Duration.zero;
}

class RemoteSessionPublisher {
  RemoteSessionPublisher(
    this._client, {
    DateTime Function()? now,
    this.heartbeatEvery = const Duration(seconds: 30),
    this.idleHeartbeatEvery = const Duration(seconds: 120),
    this.maxBackoff = const Duration(seconds: 120),
  }) : _now = now ?? DateTime.now;

  final RemoteControlClient _client;
  final DateTime Function() _now;
  final Duration heartbeatEvery;
  final Duration idleHeartbeatEvery;
  final Duration maxBackoff;

  final Map<String, LinkState> _links = {};
  final Map<String, Set<String>> _sentMessages =
      {}; // "$link|$session" -> message ids
  // "$link|$session" -> step_id -> "status|label" last sent, so a step goes again only when it
  // changes.
  final Map<String, Map<String, String>> _sentSteps = {};
  final Map<String, int> _commandCursor = {}; // "$link|$session" -> last seq
  // "$link|$session" pairs whose cursor was seeded past the server's backlog (see pollCommands).
  final Set<String> _cursorSeeded = {};
  final StreamController<RemoteCommand> _commands =
      StreamController.broadcast();
  final StreamController<void> _changed = StreamController.broadcast();

  /// Commands from any linked phone for the session being polled.
  Stream<RemoteCommand> get commands => _commands.stream;

  /// Fires when a link's health changes or a link appears or goes.
  Stream<void> get changed => _changed.stream;

  Map<String, LinkState> get links => Map.unmodifiable(_links);
  bool get hasLinks => _links.isNotEmpty;

  void _drop(String linkId) {
    if (_links.remove(linkId) != null) {
      _sentMessages.removeWhere((k, _) => k.startsWith('$linkId|'));
      _sentSteps.removeWhere((k, _) => k.startsWith('$linkId|'));
      _commandCursor.removeWhere((k, _) => k.startsWith('$linkId|'));
      _cursorSeeded.removeWhere((k) => k.startsWith('$linkId|'));
      _changed.add(null);
    }
  }

  /// Reads the linked phones. A new link is tracked; one that is gone is forgotten. Links live on
  /// the server, so this is all a restarted IDE needs to resume: there is no re-pairing.
  Future<void> refreshLinks() async {
    final List<LinkedPhone> phones;
    try {
      phones = await _client.phones();
    } on Object {
      return;
    }
    final ids = {for (final p in phones) p.linkId};
    for (final gone in _links.keys.where((id) => !ids.contains(id)).toList()) {
      _drop(gone);
    }
    var changed = false;
    for (final p in phones) {
      final existing = _links[p.linkId];
      if (existing == null) {
        _links[p.linkId] = LinkState(p)
          ..health = p.isIdle ? LinkHealth.idle : LinkHealth.active;
        changed = true;
      } else {
        existing.link = p;
      }
    }
    if (changed) _changed.add(null);
  }

  /// One heartbeat round: every link that is due. Idle links are beaten less often.
  Future<void> heartbeatDue() async {
    for (final entry in _links.entries.toList()) {
      final state = entry.value;
      if (_now().isBefore(state.nextHeartbeat)) continue;
      try {
        final status = await _client.heartbeat(entry.key);
        final health = status == 'idle_disconnected'
            ? LinkHealth.idle
            : LinkHealth.active;
        if (health != state.health) {
          state.health = health;
          _changed.add(null);
        }
        state.backoff = Duration.zero;
        state.nextHeartbeat = _now().add(
          health == LinkHealth.idle ? idleHeartbeatEvery : heartbeatEvery,
        );
      } on AuraApiError catch (e) {
        if (e.statusCode == 404) {
          _drop(entry.key); // the phone unlinked it
        } else {
          _backOff(state);
        }
      } on Object {
        _backOff(state);
      }
    }
  }

  void _backOff(LinkState state) {
    final next = state.backoff == Duration.zero
        ? const Duration(seconds: 5)
        : state.backoff * 2;
    state.backoff = next > maxBackoff ? maxBackoff : next;
    state.nextHeartbeat = _now().add(state.backoff);
  }

  Iterable<String> get _activeLinkIds => _links.entries
      .where((e) => e.value.health == LinkHealth.active)
      .map((e) => e.key);

  Future<void> publishProject({
    required String projectId,
    required String name,
    int? fileCount,
    String? branch,
  }) async {
    for (final id in _activeLinkIds.toList()) {
      try {
        await _client.putProject(
          id,
          projectId,
          name: name,
          fileCount: fileCount,
          branch: branch,
        );
      } on Object {
        // Best effort: the next refresh sends it again.
      }
    }
  }

  /// Upserts the session, then sends the messages not yet sent for it, oldest first, at most
  /// [maxEventsPerCall] per call. A failed call leaves those messages unsent for next time.
  ///
  /// [steps] are the live steps of the turns worth showing (the one running and the newest
  /// reply). A step is sent when it is new or its status or text changed, before its turn's
  /// reply, so the phone shows the work and then its summary, as the IDE does.
  Future<void> publishSession({
    required String sessionId,
    required String projectId,
    required String title,
    required String status,
    required List<PublishedMessage> messages,
    List<PublishedTurnSteps> steps = const [],
  }) async {
    for (final id in _activeLinkIds.toList()) {
      final key = '$id|$sessionId';
      final sent = _sentMessages.putIfAbsent(key, () => <String>{});
      try {
        await _client.putSession(
          id,
          sessionId,
          projectId: projectId,
          title: title,
          status: status,
        );
        final sentSteps = _sentSteps.putIfAbsent(key, () => <String, String>{});
        // Each pending event with what marks it sent once its call succeeds.
        final pending = <(Map<String, dynamic>, void Function())>[];
        final stepsByTurn = {for (final t in steps) t.messageId: t};
        void addSteps(PublishedTurnSteps turn) {
          for (final step in turn.steps) {
            final stepId = remoteStepId(turn.messageId, step.stepId);
            final status = remoteStepStatus(step.status);
            final text = step.label.length > maxEventTextChars
                ? step.label.substring(0, maxEventTextChars)
                : step.label;
            final mark = '${status ?? ''}|$text';
            if (sentSteps[stepId] == mark) continue;
            pending.add((
              {
                'kind': 'step',
                'step_id': stepId,
                'status': ?status,
                'text': text,
              },
              () => sentSteps[stepId] = mark,
            ));
          }
        }

        for (final m in messages) {
          if (sent.contains(m.id) || m.text.trim().isEmpty) continue;
          final turn = stepsByTurn.remove(m.id);
          if (turn != null) addSteps(turn);
          pending.add((
            {
              'kind': 'message',
              'role': m.role,
              'text': m.text.length > maxEventTextChars
                  ? m.text.substring(0, maxEventTextChars)
                  : m.text,
            },
            () => sent.add(m.id),
          ));
        }
        // A turn still running has no reply yet: its steps go on their own.
        stepsByTurn.values.forEach(addSteps);
        for (var i = 0; i < pending.length; i += maxEventsPerCall) {
          final batch = pending.skip(i).take(maxEventsPerCall).toList();
          await _client.postEvents(id, sessionId, [
            for (final (e, _) in batch) e,
          ]);
          for (final (_, markSent) in batch) {
            markSent();
          }
        }
      } on Object {
        // Unsent ids stay out of `sent`, so they go next time.
      }
    }
  }

  /// Output blocks from a finished command (`aura_hostd`'s `blocks`), as an `output` event.
  Future<void> publishOutput(
    String sessionId,
    List<Map<String, dynamic>> blocks,
  ) async {
    if (blocks.isEmpty) return;
    for (final id in _activeLinkIds.toList()) {
      try {
        await _client.postEvents(id, sessionId, [
          {'kind': 'output', 'blocks': blocks},
        ]);
      } on Object {
        // Best effort.
      }
    }
  }

  /// Reads new `message` and `stop` commands for [sessionId] and emits them. Unknown kinds are
  /// dropped. The cursor only advances past what was read, so nothing is read twice.
  ///
  /// The first poll of a (link, session) pair in this publisher emits nothing: it only moves the
  /// cursor to the newest command the server still holds. The server keeps up to 200 commands per
  /// session and acknowledges none, and the cursor lives only in memory, so after an IDE restart
  /// `after: 0` would return every old command and the bridge would run each as a new Engineer
  /// turn (and a stale `stop` would kill a live stream). Skipping the backlog loses nothing real:
  /// a phone can only send a command to a session that already exists on the server, and this
  /// publisher is what upserts it ([publishSession] runs before the poll), so a command that
  /// predates this publisher's first poll was sent to an earlier IDE run, not to this one. The
  /// only commands that could fall in the gap are ones sent in the milliseconds between the
  /// session upsert and this first read.
  Future<void> pollCommands(String sessionId) async {
    for (final id in _activeLinkIds.toList()) {
      final key = '$id|$sessionId';
      try {
        if (!_cursorSeeded.contains(key)) {
          await _seedCursor(id, sessionId, key);
          continue;
        }
        final list = await _client.commands(
          id,
          sessionId,
          after: _commandCursor[key] ?? 0,
        );
        for (final c in list) {
          _commandCursor[key] = c.seq > (_commandCursor[key] ?? 0)
              ? c.seq
              : _commandCursor[key]!;
          if (c.kind == 'message' && (c.text ?? '').trim().isNotEmpty ||
              c.kind == 'stop') {
            _commands.add(c.withLink(id));
          }
        }
      } on Object {
        // Try again on the next poll (an unseeded pair is seeded again, never emitted).
      }
    }
  }

  /// Pages through the server's retained commands without emitting them and leaves the cursor at
  /// the newest seq. The pair counts as seeded only once the end was reached, so a failure part-way
  /// retries on the next poll instead of emitting the rest of the backlog.
  Future<void> _seedCursor(String linkId, String sessionId, String key) async {
    var cursor = _commandCursor[key] ?? 0;
    // At most 200 commands are retained and a page holds at least 50: a safety bound only.
    for (var page = 0; page < 20; page++) {
      final list = await _client.commands(linkId, sessionId, after: cursor);
      if (list.isEmpty) break;
      for (final c in list) {
        if (c.seq > cursor) cursor = c.seq;
      }
      _commandCursor[key] = cursor;
    }
    _commandCursor[key] = cursor;
    _cursorSeeded.add(key);
  }

  Future<void> dispose() async {
    await _commands.close();
    await _changed.close();
  }
}
