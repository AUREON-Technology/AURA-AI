/// One cloud session (ADR-072, WP-09): a server record bound to a GitHub repository whose turns the
/// *server* runs. This page only follows them: a closed app or a locked phone does not stop a turn,
/// and Stop is an explicit request to the server.
///
/// The conversation is the server's too (`events` of the session): opening the session again shows it,
/// and a turn that is still running is followed from its first frame. While one runs, a message can be
/// handed to it or kept for after (`../../chat/presentation/chat_message_queue.dart`).
///
/// It is its own page, not the local-chat session page: a cloud session's text lives on the server
/// and never in Copilot's conversations, so opening one cannot change Copilot's open chat or persona
/// (UX-003).
///
/// A held action is approved or denied here (`cloud_approval_section.dart`); approving starts a new
/// server-run turn, which the page follows like any other. Changed files and undo are reached from the
/// page's menu (`/engineer-cloud-files/:id`).
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_repo_choice.dart' show repoShortName;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/data/context_snapshot.dart';
import 'package:aura_client/features/chat/data/session_steer.dart';
import 'package:aura_client/features/chat/presentation/chat_message_queue.dart';
import 'package:aura_client/features/chat/presentation/chat_scroll.dart';
import 'package:aura_client/features/chat/presentation/widgets/context_meter.dart';
import 'package:aura_client/features/chat/presentation/widgets/queued_message_bar.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'cloud_approval_section.dart';
import 'cloud_refusal.dart';
import 'code_session_bar.dart';
import 'code_turn_view.dart';
import 'engineer_composer.dart';
import 'engineer_session_header.dart';
import 'stopped_early_card.dart';

/// What opening a cloud session carries as the route's `extra`.
class CloudSessionStart {
  const CloudSessionStart({required this.message, required this.send});

  final String message;

  /// True for a session just created (the message is sent); false when the repository already had
  /// an open one (the message only fills the box).
  final bool send;
}

/// The session as the server holds it.
final cloudSessionProvider = FutureProvider.autoDispose.family<CloudSession, String>(
  (ref, id) => ref.read(cloudSessionsClientProvider).get(id),
  retry: (_, _) => null,
);

/// One line of the transcript: what the person sent, or one reply.
class _Line {
  _Line(this.mine, this.text, {this.runId});

  final bool mine;
  String text;

  /// The run this line belongs to, by which the server's copy of it is known.
  final String? runId;

  /// What the server said went wrong with this reply, kept apart from [text]: an ordinary `error`
  /// frame is not part of the answer, so it is never written into it (audit UX-05).
  String? error;

  /// How the reply ended (`done`, `stopped`, `failed`, ...); null while its turn runs.
  String? status;

  /// Why the turn left work undone though it ended by itself (`stopped_early`); null when it did not.
  String? stoppedEarly;

  /// When the allowance that stopped the turn comes back (`allowance_resets_at`).
  DateTime? resetsAt;

  /// The answer was withheld after it was shown: the notice takes its place.
  bool withheld = false;

  /// Some of the turn's frames were gone before the server could keep them.
  bool partial = false;

  /// The reply's steps as the run's `step` frames reported them, one per `step_id`, each with its
  /// latest status -- the same rows a chat turn shows, so a cloud run's progress is live too.
  final List<TurnStep> steps = [];

  /// What the person added while the turn worked and the run read.
  final List<String> steered = [];

  ContextSnapshot? context;
}

/// The conversation as the server kept it ([CloudSession.events]). An entry this app does not know is
/// left out.
List<_Line> _storedLines(List<Map<String, dynamic>> events) {
  final lines = <_Line>[];
  for (final e in events) {
    final runId = e['run_id']?.toString();
    final text = e['text']?.toString() ?? '';
    switch (e['kind']) {
      case 'message':
        if (text.isNotEmpty) lines.add(_Line(true, text, runId: runId));
      case 'reply':
        final error = e['error']?.toString();
        final steps = e['steps'];
        final steered = e['steered'];
        final line = _Line(false, text, runId: runId)
          ..status = e['status']?.toString() ?? 'done'
          ..error = error == null || error.isEmpty ? null : error
          ..stoppedEarly = e['stopped_early']?.toString()
          ..resetsAt = DateTime.tryParse(e['allowance_resets_at']?.toString() ?? '')
          ..withheld = e['withheld'] == true
          ..partial = e['partial'] == true
          ..context = ContextSnapshot.tryParse(e['context']);
        for (final step in steps is List ? steps : const []) {
          if (step is Map) upsertStep(line.steps, TurnStep.fromJson(Map<String, dynamic>.from(step)));
        }
        line.steered.addAll([for (final t in steered is List ? steered : const []) '$t']);
        lines.add(line);
    }
  }
  return lines;
}

class CloudSessionPage extends ConsumerStatefulWidget {
  const CloudSessionPage({
    super.key,
    required this.sessionId,
    this.initialMessage,
    this.sendInitial = true,
    this.pollGap = const Duration(milliseconds: 400),
    this.clonePollEvery = const Duration(seconds: 2),
  });

  final String sessionId;

  /// A new session's first message. Sent when the page opens when [sendInitial]; otherwise (the
  /// repository already had an open session) it only fills the composer.
  final String? initialMessage;
  final bool sendInitial;

  /// Pause when the server answered an events request with nothing, so a server that ignores the
  /// long-poll wait cannot make this a busy loop.
  final Duration pollGap;

  /// How often the repository checkout's progress is read while it is running.
  final Duration clonePollEvery;

  @override
  ConsumerState<CloudSessionPage> createState() => _CloudSessionPageState();
}

class _CloudSessionPageState extends ConsumerState<CloudSessionPage> with WidgetsBindingObserver {
  final _controller = TextEditingController();
  final _scroll = StickyBottomController();

  /// The turns this page followed itself. The server's copy of a turn takes its place once the session
  /// is read again after it ended ([_dropStored]).
  final _lines = <_Line>[];

  /// The conversation the server kept, and the record it was read from.
  List<_Line> _stored = const [];
  CloudSession? _storedFrom;

  /// The session's last reply as it stood when the page opened, for a server that keeps no conversation.
  /// Not read again: what follows is on screen as this page followed it.
  String _openingText = '';

  /// The session was opened while its turn was running.
  bool _rejoined = false;

  String? _runId;
  int _lastSeq = 0;
  bool _running = false;

  /// A start request is in flight. Set before the first await so a second tap on Send cannot send
  /// the same message twice while the server is still answering; [_running] only follows the reply.
  bool _starting = false;

  /// The busy notice is up because another turn is being followed; it goes when that turn ends.
  bool _busyNotice = false;
  bool _following = false;
  bool _gap = false;
  bool _lost = false;

  /// The calls the followed turn ended holding, in full, by approval id.
  Map<String, PendingToolCall> _held = const {};

  /// The server's status for the session, once a run has told us; else the record's.
  String? _status;
  String? _notice;

  /// The repository checkout, as the latest start / poll said; falls back to the record's.
  CloudClone? _clone;
  Timer? _cloneTimer;
  bool _cloneBusy = false;
  bool _clonePolling = false;

  /// The server has no cloning (404): said once, no button.
  bool _cloneUnavailable = false;

  /// The last status read failed: say so and offer to check again (the copy itself is unaffected).
  bool _cloneLost = false;
  String? _cloneNotice;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    final first = widget.initialMessage;
    if (first != null && first.trim().isNotEmpty) {
      if (widget.sendInitial) {
        unawaited(Future.microtask(() => _send(first.trim())));
      } else {
        _controller.text = first;
      }
    }
  }

  @override
  void dispose() {
    // Leaving ends only this follower; the turn keeps running on the server.
    _following = false;
    _cloneTimer?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _controller.dispose();
    _scroll.dispose();
    super.dispose();
  }

  /// Back from the background: follow on from the last frame seen, or look whether a turn was started
  /// meanwhile (on another device).
  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state != AppLifecycleState.resumed || !mounted) return;
    if (_running) {
      if (_lost) unawaited(_follow());
    } else if (!_starting) {
      ref.invalidate(cloudSessionProvider(widget.sessionId));
    }
  }

  /// Takes the conversation from the session as the server just gave it, and joins the turn it says is
  /// running.
  void _takeRecord(CloudSession record) {
    if (identical(record, _storedFrom)) return;
    final first = _storedFrom == null;
    _storedFrom = record;
    setState(() {
      if (first) _openingText = record.text;
      _stored = _storedLines(record.events);
      _dropStored();
      final run = record.run;
      if (run != null && run.isRunning && !_running && !_starting && run.runId != _runId) {
        _rejoined = true;
        _beginFollowing(run.runId);
        unawaited(Future.microtask(_follow));
      }
    });
  }

  /// A turn the server has kept whole is shown from its copy. The one being followed is not: its reply
  /// is still coming, so the server's copy of it, if any, is left out instead ([_shown]).
  void _dropStored() {
    final kept = {for (final l in _stored) if (!l.mine) l.runId};
    _lines.removeWhere((l) => l.runId != null && kept.contains(l.runId) && !(_running && l.runId == _runId));
  }

  /// The lines on screen, oldest first: the server's, then the ones this page followed.
  List<_Line> get _shown {
    final live = {for (final l in _lines) if (!l.mine) l.runId};
    final sent = {for (final l in _lines) if (l.mine) l.runId};
    return [
      for (final l in _stored)
        if (l.runId == null || !(l.mine ? sent : live).contains(l.runId)) l,
      ..._lines,
    ];
  }

  /// How full the last reply's context was: what the next message starts from.
  ContextSnapshot? get _context => _shown.map((l) => l.context).whereType<ContextSnapshot>().lastOrNull;

  Future<void> _send([String? override]) async {
    final text = (override ?? _controller.text).trim();
    if (text.isEmpty) return;
    if (_running) {
      _queue();
      return;
    }
    final started = await _start(message: text);
    if (!mounted) return;
    if (started) {
      if (override == null) setState(_controller.clear);
    } else if (override != null) {
      // The text stays in the composer on every refusal, unless something else is typed there.
      setState(() {
        if (_controller.text.trim().isEmpty) _controller.text = override;
      });
    }
  }

  ChatMessageQueue get _queued => ref.read(chatMessageQueueProvider(widget.sessionId).notifier);

  /// Keeps what is typed for after the running turn.
  void _queue() {
    if (_controller.text.trim().isEmpty) return;
    _queued.queue(_controller.text);
    setState(_controller.clear);
  }

  /// Hands what is typed to the running turn. It is queued first, so a turn that ends before reading it
  /// still gets it as the next message.
  void _steer() {
    _queue();
    unawaited(_queued.steer());
  }

  /// The turn [runId] has ended: the queued message goes only if it ended on its own and nothing else is
  /// typed; otherwise it waits for the person.
  Future<void> _afterTurn(String runId, String status) async {
    final provider = chatMessageQueueProvider(widget.sessionId);
    final before = ref.read(provider);
    if (before == null || before.held) return;
    if (before.givenToRun) await _queued.steerSettled();
    if (!mounted) return;
    final queued = ref.read(provider);
    if (queued == null || queued.id != before.id || _running || _starting) return;
    if (status != 'done' || _controller.text.trim().isNotEmpty) {
      _queued.hold();
      return;
    }
    await _sendQueued(queued, after: runId);
  }

  /// Sends the queued message as the next turn. A server that says the session is busy with [after], the
  /// turn that just ended, is only closing it: that is asked again, not shown.
  Future<void> _sendQueued(QueuedChatMessage queued, {String? after}) async {
    if (_controller.text.trim().isNotEmpty) return;
    final taken = _queued.take(queued);
    if (taken == null) return;
    final started = await _start(message: taken.text, justEnded: after);
    // The text goes back to the box on every refusal.
    if (!started && mounted) setState(() => _controller.text = taken.text);
  }

  void _editQueued(QueuedChatMessage queued) {
    final taken = _queued.take(queued);
    if (taken == null) return;
    final typed = _controller.text;
    setState(() => _controller.text = typed.trim().isEmpty ? taken.text : '$typed\n${taken.text}');
  }

  /// Approves held calls: the server resumes the turn that held them with its own message, so nothing is
  /// added to the transcript as the person's words.
  Future<void> _approve(List<String> approvalIds) async {
    if (approvalIds.isEmpty) return;
    await _start(message: 'approve', approvalIds: approvalIds);
  }

  /// Starts a server-run turn and follows it. False when the server did not start one; the reason is then
  /// in [_notice].
  Future<bool> _start({
    required String message,
    List<String> approvalIds = const [],
    String? justEnded,
  }) async {
    if (_running || _starting) return false;
    final approving = approvalIds.isNotEmpty;
    final l10n = context.l10n;
    final failed = approving ? l10n.engineerCloudApproveFailed : l10n.engineerCloudCreateFailed;
    _starting = true;
    setState(() {
      _notice = null;
      _busyNotice = false;
      _rejoined = false;
    });
    final CloudRun run;
    try {
      run = await _startRun(message, approvalIds, justEnded);
    } on AuraApiError catch (e) {
      _starting = false;
      if (!mounted) return false;
      // 409 `turn_in_progress` carries the run that holds the session: follow it, so the person
      // sees that turn instead of only being told it exists. The message is not sent.
      final busyRun = e.error == 'turn_in_progress' ? e.details['run_id']?.toString() : null;
      setState(() {
        _notice = switch (e.error) {
          // An approval has no message to keep, so it gets its own words.
          'turn_in_progress' when !approving => l10n.engineerCloudBusy,
          'server_run_disabled' || 'server_run_unsupported' => l10n.engineerCloudServerRunOff,
          _ => cloudRefusalTextFor(l10n, e) ?? failed,
        };
        if (busyRun != null && busyRun.isNotEmpty) {
          _busyNotice = true;
          _beginFollowing(busyRun);
        }
      });
      if (busyRun != null && busyRun.isNotEmpty) unawaited(_follow());
      return false;
    } catch (_) {
      _starting = false;
      if (!mounted) return false;
      setState(() => _notice = failed);
      return false;
    }
    _starting = false;
    if (!mounted) return true;
    setState(() {
      if (!approving) _lines.add(_Line(true, message, runId: run.runId));
      _beginFollowing(run.runId);
    });
    _toEnd();
    unawaited(_follow());
    return true;
  }

  Future<CloudRun> _startRun(String message, List<String> approvalIds, String? justEnded) async {
    for (var attempt = 0; ; attempt++) {
      try {
        return await ref
            .read(cloudRunsClientProvider)
            .start(sessionId: widget.sessionId, message: message, approvalIds: approvalIds);
      } on AuraApiError catch (e) {
        final closing = e.error == 'turn_in_progress' && justEnded != null && e.details['run_id'] == justEnded;
        if (!closing || attempt >= 4 || !mounted) rethrow;
        await Future<void>.delayed(widget.pollGap);
      }
    }
  }

  void _toEnd() => WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _scroll.scrollToEnd();
      });

  /// Points the page at [runId] with an empty reply line for its frames, from the start of the run.
  void _beginFollowing(String runId) {
    _lines
      ..removeWhere((l) => !l.mine && l.runId == runId)
      ..add(_Line(false, '', runId: runId));
    _runId = runId;
    _lastSeq = 0;
    _running = true;
    _status = 'running';
    _gap = false;
    _held = const {};
  }

  /// Reads the run's frames after the last one seen until it ends. Safe to start again after a
  /// lost connection: it resumes from [_lastSeq] and the turn was never affected.
  Future<void> _follow() async {
    final runId = _runId;
    if (runId == null || _following) return;
    _following = true;
    setState(() => _lost = false);
    try {
      while (mounted && _following) {
        final page = await ref.read(cloudRunsClientProvider).events(runId, after: _lastSeq);
        if (!mounted || !_following) return;
        setState(() {
          for (final frame in page.frames) {
            _apply(frame);
          }
          _lastSeq = page.lastSeq;
          _gap = _gap || page.gap;
          if (page.status != 'running') _status = page.status;
        });
        _scroll.followIfPinned();
        if (page.done || (page.status != 'running' && page.frames.isEmpty)) {
          if (!mounted) return;
          setState(() {
            _running = false;
            _rejoined = false;
            final reply = _lines.where((l) => !l.mine && l.runId == runId).lastOrNull;
            if (reply != null) {
              reply.status = page.status;
              for (var i = 0; i < reply.steps.length; i++) {
                if (reply.steps[i].status == 'running') reply.steps[i] = reply.steps[i].withStatus(kStepUnfinished);
              }
            }
            if (_busyNotice) {
              _busyNotice = false;
              _notice = null;
            }
          });
          ref.invalidate(cloudSessionProvider(widget.sessionId));
          ref.invalidate(cloudSessionApprovalsProvider(widget.sessionId));
          unawaited(_afterTurn(runId, page.status));
          return;
        }
        if (page.frames.isEmpty) await Future<void>.delayed(widget.pollGap);
      }
    } catch (_) {
      if (mounted) setState(() => _lost = true);
    } finally {
      _following = false;
    }
  }

  void _apply(CloudRunFrame frame) {
    final reply = _lines.isNotEmpty && !_lines.last.mine ? _lines.last : null;
    switch (frame.type) {
      case 'token':
        final t = frame.data['text'];
        if (t is String && reply != null) reply.text += t;
      // The output guard runs after the tokens streamed (03-turn-pipeline §3.2). A `revision`
      // carries the whole corrected answer -- redacted, or with an unbacked claim noted -- and
      // replaces what was shown, never appends to it, exactly as the chat stream does.
      case 'revision':
        final t = frame.data['text'];
        if (t is String && reply != null) reply.text = t;
      case 'error':
        if (reply == null) break;
        // `post_hoc`: the streamed answer was withheld after it was shown. It must not stay on
        // screen with the error under it; the reply becomes the withheld notice instead.
        if (frame.data['post_hoc'] == true) {
          reply.withheld = true;
          break;
        }
        final message = frame.data['message'];
        if (message is String && message.isNotEmpty) reply.error = message;
        // Nothing broke: today's allowance is used up, and the card says when it comes back.
        if (frame.data['error'] == 'user_quota_exhausted') {
          final details = frame.data['details'];
          reply
            ..stoppedEarly = 'allowance'
            ..resetsAt = DateTime.tryParse(details is Map ? details['reset_at']?.toString() ?? '' : '');
        }
      // A step as it starts and ends: one row per `step_id`, updated in place, exactly as chat does.
      case 'step':
        if (reply != null) upsertStep(reply.steps, TurnStep.fromJson(frame.data));
      // A message sent to the turn while it ran: whether the run read it, and its words.
      case 'redirected' || 'redirect_failed':
        ref.read(steerReceiptsProvider(widget.sessionId).notifier).read(frame.type, frame.data);
        if (frame.type == 'redirected') reply?.steered.addAll(steeredTexts(frame.data));
      // The turn ended holding calls: the approval card shows them whole.
      case 'done':
        reply?.context = ContextSnapshot.tryParse(frame.data['context']) ?? reply.context;
        reply?.stoppedEarly = frame.data['stopped_early']?.toString();
        final calls = frame.data['pending_tool_calls'];
        _held = {
          for (final raw in (calls is List ? calls : const []))
            if (raw is Map)
              if (PendingToolCall.fromJson(Map<String, dynamic>.from(raw)) case final call when call.canConfirm)
                call.approvalId!: call,
        };
      // `actions`, `citations`, the loop's own frames and any type this app does not know are
      // ignored rather than guessed at: nothing is shown that the server did not say in text.
      default:
        break;
    }
  }

  Future<void> _stop() async {
    final runId = _runId;
    if (runId == null) return;
    try {
      final status = await ref.read(cloudRunsClientProvider).stop(runId);
      if (mounted) setState(() => _status = status);
    } catch (_) {
      // The turn may still be running; the next events page says how it ended.
      if (mounted) setState(() => _notice = context.l10n.engineerCloudStopFailed);
    }
  }

  /// Deletes the session with its messages, results and workspace (the notice promises the person can).
  Future<void> _confirmAndDelete(NavigatorState nav) async {
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.engineerCloudDeleteTitle,
      confirmLabel: l10n.engineerCloudDelete,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(context, rootNavigator: true).pop(true),
      child: Text(l10n.engineerCloudDeleteBody, style: Theme.of(context).textTheme.bodyMedium),
    );
    if (confirmed != true || !mounted) return;
    try {
      await ref.read(cloudSessionsClientProvider).delete(widget.sessionId);
      if (!mounted) return;
      ref.invalidate(cloudSessionsListProvider);
      if (nav.canPop()) nav.pop();
    } catch (_) {
      if (mounted) setState(() => _notice = l10n.engineerCloudDeleteFailed);
    }
  }

  void _scheduleClonePoll() {
    _cloneTimer?.cancel();
    _cloneTimer = Timer(widget.clonePollEvery, _pollClone);
  }

  Future<void> _pollClone() async {
    _cloneTimer = null;
    if (!mounted || _clonePolling) return;
    _clonePolling = true;
    try {
      final read = await ref.read(cloudSessionsClientProvider).cloneStatus(widget.sessionId);
      if (!mounted) return;
      setState(() {
        _cloneLost = false;
        if (read != null) _clone = read;
      });
      if (read != null && read.isActive) _scheduleClonePoll();
    } on AuraApiError catch (e) {
      if (!mounted) return;
      setState(() {
        if (e.statusCode == 404) {
          _cloneUnavailable = true;
        } else {
          _cloneLost = true;
        }
      });
    } catch (_) {
      if (mounted) setState(() => _cloneLost = true);
    } finally {
      _clonePolling = false;
    }
  }

  /// `POST .../clone`: starts the copy, or retries a failed one.
  Future<void> _startClone() async {
    final l10n = context.l10n;
    setState(() {
      _cloneBusy = true;
      _cloneNotice = null;
      _cloneLost = false;
    });
    try {
      final started = await ref.read(cloudSessionsClientProvider).startClone(widget.sessionId);
      if (!mounted) return;
      setState(() => _clone = started);
      if (started.isActive) _scheduleClonePoll();
    } on AuraApiError catch (e) {
      if (!mounted) return;
      setState(() {
        if (e.statusCode == 404 && cloudRefusalTextFor(l10n, e) == null) {
          _cloneUnavailable = true;
        } else {
          _cloneNotice = cloudRefusalTextFor(l10n, e) ?? l10n.cloudCloneStartFailed;
        }
      });
    } catch (_) {
      if (mounted) setState(() => _cloneNotice = l10n.cloudCloneStartFailed);
    } finally {
      if (mounted) setState(() => _cloneBusy = false);
    }
  }

  /// The words for why a copy failed: each code the server defines has its own; another one reads as
  /// the general failure (the server's English message is not shown in a translated page).
  String _cloneFailureText(CloudClone clone) {
    final l10n = context.l10n;
    return switch (clone.reasonCode) {
      'clone_repo_too_large' => l10n.cloudCloneFailedTooLarge,
      'clone_too_many_files' => l10n.cloudCloneFailedTooManyFiles,
      'clone_timeout' => l10n.cloudCloneFailedTimeout,
      'clone_interrupted' => l10n.cloudCloneFailedInterrupted,
      _ => l10n.cloudCloneFailedOther,
    };
  }

  /// Whether the copy of the repository needs a card. One that is there, or was never asked for, does
  /// not: starting it is in the menu.
  bool _cloneSaysSomething(CloudClone? clone) =>
      _cloneUnavailable || _cloneLost || _cloneNotice != null || (clone != null && !clone.isReady);

  Widget _cloneCard(CloudClone? clone) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final small = TextStyle(fontSize: 12, color: palette.textSecondary);
    final Widget body;
    if (_cloneUnavailable) {
      body = Text(l10n.cloudCloneUnavailable, key: const ValueKey('cloud-clone-unavailable'), style: small);
    } else if (clone != null && clone.isActive) {
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(l10n.cloudCloneRunning, key: const ValueKey('cloud-clone-running'), style: small),
          const SizedBox(height: AuraSpacing.xs),
          // A bar with a value when git reports one, else the indeterminate one; the figure is also
          // written, so the progress is not only a bar.
          LinearProgressIndicator(value: clone.percent == null ? null : clone.percent! / 100),
          if (clone.percent != null) Text(l10n.cloudClonePercent(clone.percent!), key: const ValueKey('cloud-clone-percent'), style: small),
        ],
      );
    } else {
      final failed = clone != null && clone.isFailed;
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (failed) ...[
            Text(
              _cloneFailureText(clone),
              key: const ValueKey('cloud-clone-failed'),
              style: TextStyle(color: palette.danger),
            ),
            const SizedBox(height: AuraSpacing.sm),
          ],
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: AuraButton(
              key: const ValueKey('cloud-clone-retry'),
              label: l10n.retry,
              variant: AuraButtonVariant.secondary,
              onPressed: _cloneBusy ? null : _startClone,
            ),
          ),
        ],
      );
    }
    return AuraCard(
      key: const ValueKey('cloud-clone-card'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(l10n.cloudCloneTitle, style: Theme.of(context).textTheme.titleSmall),
          const SizedBox(height: AuraSpacing.xs),
          body,
          if (_cloneNotice != null)
            Padding(
              padding: const EdgeInsets.only(top: AuraSpacing.sm),
              child: Text(_cloneNotice!, key: const ValueKey('cloud-clone-notice'), style: TextStyle(color: palette.danger)),
            ),
          if (_cloneLost)
            Row(children: [
              Expanded(child: Text(l10n.cloudCloneLost, key: const ValueKey('cloud-clone-lost'), style: small)),
              TextButton(
                key: const ValueKey('cloud-clone-recheck'),
                onPressed: _pollClone,
                child: Text(l10n.engineerCloudCheckAgain),
              ),
            ]),
        ],
      ),
    );
  }

  /// The session's status for its header: `done` (or `failed`, for want of allowance), but `stopped_early` while the last reply left work
  /// undone. The server's word stays as it is everywhere else.
  static String? _headerStatus(String? status, List<_Line> shown) {
    final last = shown.lastOrNull;
    if (last == null || last.mine) return status;
    if (status == 'running' && last.steps.any((s) => s.stepId == 'waking' && s.status == 'running')) return 'waking';
    if ((status == 'done' || status == 'failed') && last.stoppedEarly != null) return 'stopped_early';
    if (status == 'done' && !last.withheld && _question.hasMatch(last.text.trimRight())) return 'question';
    return status;
  }

  /// A reply whose last words ask something, also inside bold or quotes.
  static final _question = RegExp(r'[?؟][*_"”)\s]*$');

  String _statusText(String status) {
    final l10n = context.l10n;
    return switch (status) {
      'stopped_early' => l10n.engineerStatusStoppedEarly,
      'waking' => l10n.codeStatusWaking,
      'question' => l10n.codeStatusQuestion,
      'running' => l10n.engineerCloudStatusRunning,
      'waiting_approval' => l10n.engineerCloudStatusWaitingApproval,
      'done' => l10n.engineerCloudStatusDone,
      'stopped' => l10n.engineerCloudStatusStopped,
      'expired' => l10n.engineerCloudStatusExpired,
      _ => l10n.engineerCloudStatusFailed, // failed, interrupted, anything that is not a clean end
    };
  }

  /// The status colour: done green, running the accent, waiting amber, anything else that is not a
  /// clean end red. The word beside it carries the meaning.
  static Color _statusColor(AuraPalette palette, String status) => switch (status) {
        'done' => palette.success,
        'running' || 'waking' || 'question' => palette.brandOnSurfaceText,
        'waiting_approval' || 'stopped_early' => palette.warning,
        'stopped' || 'expired' => palette.textSecondary,
        _ => palette.danger,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final session = ref.watch(cloudSessionProvider(widget.sessionId));
    final record = session.value;
    if (record != null && !identical(record, _storedFrom)) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        final first = _storedFrom == null;
        _takeRecord(record);
        if (first) _toEnd();
      });
    }
    final queued = ref.watch(chatMessageQueueProvider(widget.sessionId));
    final shown = _shown;
    final status = _headerStatus(_status ?? record?.status, shown);
    final title = record?.title.isNotEmpty == true ? record!.title : (record?.repo ?? '');
    final clone = _clone ?? record?.clone;
    // A copy the record says is running is followed from the moment the page has it.
    if (clone != null && clone.isActive && _cloneTimer == null && !_clonePolling && !_cloneUnavailable && !_cloneLost && !_cloneBusy) {
      _scheduleClonePoll();
    }

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        // Centred, with "● status · repository" under the name (the navy design's session header).
        // A repository name reads left to right whatever the app language.
        centerTitle: true,
        title: EngineerSessionTitle(
          title: title,
          titleDirection: record?.title.isNotEmpty == true ? null : TextDirection.ltr,
          status: status == null ? null : _statusText(status),
          statusColor: status == null ? null : _statusColor(palette, status),
          statusKey: const ValueKey('cloud-status'),
          project: [
            if (record?.title.isNotEmpty == true) repoShortName(record!.repo),
            l10n.codePlaceCloud,
          ].join(' · '),
        ),
        actions: [
          if (record != null)
            PopupMenuButton<String>(
              key: const ValueKey('cloud-session-menu'),
              onSelected: (value) async {
                // The file view is reached from here (phone spec 6.4); the page itself is the
                // cloud-sessions plan's.
                if (value == 'files') {
                  unawaited(context.push('/engineer-cloud-files/${Uri.encodeComponent(widget.sessionId)}'));
                  return;
                }
                if (value == 'copy') {
                  await _startClone();
                  return;
                }
                final nav = Navigator.of(context);
                if (value == 'delete') {
                  await _confirmAndDelete(nav);
                  return;
                }
                try {
                  await ref.read(cloudSessionsClientProvider).archive(widget.sessionId);
                  if (nav.canPop()) nav.pop();
                } catch (_) {
                  if (mounted) setState(() => _notice = l10n.engineerCloudSessionNotFound);
                }
              },
              itemBuilder: (_) => [
                PopupMenuItem(value: 'files', child: Text(l10n.engineerChangedFilesTitle)),
                if (clone == null && !_cloneUnavailable && !_cloneBusy && !record.archived)
                  PopupMenuItem(key: const ValueKey('cloud-clone-start'), value: 'copy', child: Text(l10n.cloudCloneStart)),
                PopupMenuItem(value: 'archive', child: Text(l10n.engineerCloudArchive)),
                PopupMenuItem(value: 'delete', child: Text(l10n.engineerCloudDelete)),
              ],
            ),
        ],
      ),
      body: session.hasError && record == null
          ? _loadFailed(session.error!)
          : Column(
              children: [
                Expanded(
                  // Everything said here can be selected and copied.
                  child: SelectionArea(child: ListView(
                    controller: _scroll,
                    padding: const EdgeInsets.all(AuraSpacing.lg),
                    children: [
                      // Only while there is something to say: a copy that runs, failed or was lost sight of.
                      if (record != null && !record.archived && _cloneSaysSomething(clone))
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: _cloneCard(clone),
                        ),
                      // A server from before the conversation was kept: the last reply is all it has.
                      if (_stored.isEmpty && _openingText.isNotEmpty)
                        CodeReplyText(key: const ValueKey('cloud-record-text'), text: _openingText),
                      if (record != null && record.events.firstOrNull?['trimmed'] == true)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: Text(
                            l10n.codeEarlierTrimmed,
                            key: const ValueKey('cloud-trimmed'),
                            style: TextStyle(fontSize: 13, color: palette.textSecondary),
                          ),
                        ),
                      for (final line in shown)
                        Padding(
                          key: ValueKey('cloud-line-${line.runId}-${line.mine}'),
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: line.mine
                              ? CodeMessageBubble(text: line.text)
                              : _reply(line, approved: _wentOn(line, shown), last: identical(line, shown.last), waiting: status == 'waiting_approval'),
                        ),
                      if (_rejoined && _running)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: Row(
                            children: [
                              Icon(Icons.sync, size: 16, color: palette.textSecondary),
                              const SizedBox(width: AuraSpacing.sm),
                              Expanded(
                                child: Text(
                                  l10n.codeBackToRunning,
                                  key: const ValueKey('cloud-back'),
                                  style: TextStyle(fontSize: 13, color: palette.textSecondary),
                                ),
                              ),
                            ],
                          ),
                        ),
                      if (_gap) Text(l10n.engineerCloudGap, key: const ValueKey('cloud-gap')),
                      if (record != null && !record.archived && !_running)
                        CloudApprovalSection(
                          sessionId: widget.sessionId,
                          waiting: status == 'waiting_approval',
                          held: _held,
                          onApprove: _approve,
                          onDenied: () => setState(() {
                            _status = 'stopped';
                            _notice = l10n.engineerCloudApprovalDenied;
                          }),
                          onCheckAgain: () {
                            setState(() => _status = null);
                            ref.invalidate(cloudSessionProvider(widget.sessionId));
                            ref.invalidate(cloudSessionApprovalsProvider(widget.sessionId));
                          },
                        ),
                    ],
                  )),
                ),
                if (_notice != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
                    child: Text(_notice!, key: const ValueKey('cloud-notice')),
                  ),
                if (_lost)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg),
                    child: Row(children: [
                      Expanded(child: Text(l10n.engineerCloudFollowLost, key: const ValueKey('cloud-lost'))),
                      TextButton(
                        key: const ValueKey('cloud-recheck'),
                        onPressed: _follow,
                        child: Text(l10n.engineerCloudCheckAgain),
                      ),
                    ]),
                  ),
                _composer(l10n, queued),
              ],
            ),
    );
  }

  Widget _loadFailed(Object error) {
    final l10n = context.l10n;
    final missing = error is AuraApiError && error.statusCode == 404;
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(AuraSpacing.xl),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Text(missing ? l10n.engineerCloudSessionNotFound : l10n.engineerCloudLoadFailed,
              key: const ValueKey('cloud-load-failed')),
          if (!missing)
            TextButton(
              onPressed: () => ref.invalidate(cloudSessionProvider(widget.sessionId)),
              child: Text(l10n.engineerCloudCheckAgain),
            ),
        ]),
      ),
    );
  }

  /// Whether the person approved what [line] was held for: the work then went on in a reply of its own, with
  /// no message of theirs before it.
  static bool _wentOn(_Line line, List<_Line> shown) {
    if (line.status != 'waiting_approval') return false;
    final next = shown.indexOf(line) + 1;
    return next < shown.length && !shown[next].mine;
  }

  Widget _reply(_Line line, {required bool last, required bool waiting, required bool approved}) {
    final l10n = context.l10n;
    final live = _running && line.runId == _runId;
    // The card under such a reply says it in the person's words, and when to come back.
    final noAllowance = line.stoppedEarly == 'allowance' && !live;
    final text = line.withheld ? l10n.chatWithheldNotice : line.text;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        CodeReplyView(
          text: text,
          steps: line.steps,
          live: live,
          error: noAllowance ? null : line.error,
          // Said only when the reply itself does not: a stop, or an end with nothing in it.
          note: live || line.status == null || noAllowance
              ? null
              : switch (line.status) {
                  'stopped' => l10n.engineerCloudStatusStopped,
                  'waiting_approval' => null,
                  'done' => text.isEmpty && line.steps.isEmpty ? l10n.codeReplyNone : null,
                  final other => text.isEmpty ? _statusText(other!) : null,
                },
          steered: line.steered,
          awaitingApproval: live || (last && waiting),
          approved: approved,
          onReview: () =>
              unawaited(context.push('/engineer-cloud-files/${Uri.encodeComponent(widget.sessionId)}')),
          onDraftPullRequest: last && !_running && !_starting && !waiting
              ? () => unawaited(_send(l10n.codeDraftPullRequestMessage))
              : null,
          onStopPart: live
              ? (stepId) => ref.read(steerClientProvider).stopPart(sessionId: widget.sessionId, stepId: stepId)
              : null,
        ),
        if (line.stoppedEarly case final reason? when !live)
          StoppedEarlyCard(
            reason: reason,
            steps: line.steps,
            resetsAt: line.resetsAt,
            onCarryOn: last && !_running && !_starting && !waiting ? (message) => unawaited(_send(message)) : null,
          ),
        if (line.partial)
          Text(
            l10n.engineerCloudGap,
            key: ValueKey('cloud-partial-${line.runId}'),
            style: TextStyle(fontSize: 12, color: AuraPalette.of(context).textSecondary),
          ),
      ],
    );
  }

  Widget _composer(AppLocalizations l10n, QueuedChatMessage? queued) => EngineerComposer(
        controller: _controller,
        hintText: queued != null
            ? l10n.chatQueuedFieldHint
            : (_running ? l10n.chatComposerQueueHintShort : l10n.engineerCloudMessageHint),
        // One held message at a time, as in Copilot's chat.
        enabled: queued == null,
        fieldKey: const ValueKey('cloud-message'),
        sendKey: const ValueKey('cloud-send'),
        sendTooltip: l10n.engineerCloudSend,
        maxLines: 5,
        onChanged: (_) {
          setState(() {});
          // The box grows upwards (the two buttons, a second line): the newest text stays in view.
          _scroll.followIfPinned();
        },
        onSend: _controller.text.trim().isEmpty || _starting ? null : _send,
        // While a turn runs, the round button is Stop: an explicit request to the server.
        onStop: _running ? _stop : null,
        stopKey: const ValueKey('cloud-stop'),
        stopTooltip: l10n.engineerCloudStop,
        above: [
          if (queued != null)
            QueuedMessageBar(
              queued: queued,
              waiting: _running || _starting,
              onSendNow: _running || _starting ? null : () => unawaited(_sendQueued(queued)),
              onEdit: () => _editQueued(queued),
              onRemove: _queued.clear,
              onSteer: _running ? () => unawaited(_queued.steer()) : null,
            ),
          if (_running && queued == null)
            SendWhileWorking(controller: _controller, onNow: _steer, onAfter: _queue),
        ],
        below: CodeSessionBar(
          conversationId: widget.sessionId,
          enabled: !_running && !_starting,
          cloud: true,
          meter: _context == null
              ? null
              : ContextMeterButton(conversationId: widget.sessionId, snapshot: _context, newChat: false),
        ),
      );
}
