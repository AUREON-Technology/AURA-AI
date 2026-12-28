/// One cloud session (ADR-072, WP-09): a server record bound to a GitHub repository whose turns the
/// *server* runs. This page only follows them: a closed app or a locked phone does not stop a turn,
/// and Stop is an explicit request to the server.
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

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_log_panel.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'cloud_approval_section.dart';
import 'cloud_refusal.dart';
import 'engineer_composer.dart';
import 'engineer_session_header.dart';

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

/// One line of the transcript this page has seen.
class _Line {
  _Line(this.mine, this.text);

  final bool mine;
  String text;

  /// What the server said went wrong with this reply, kept apart from [text]: an ordinary `error`
  /// frame is not part of the answer, so it is never written into it (audit UX-05).
  String? error;

  /// The reply's steps as the run's `step` frames reported them, one per `step_id`, each with its
  /// latest status -- the same rows a chat turn shows, so a cloud run's progress is live too.
  final List<TurnStep> steps = [];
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

class _CloudSessionPageState extends ConsumerState<CloudSessionPage> {
  final _controller = TextEditingController();
  final _lines = <_Line>[];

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
    _controller.dispose();
    super.dispose();
  }

  Future<void> _send([String? override]) async {
    final text = (override ?? _controller.text).trim();
    if (text.isEmpty) return;
    final started = await _start(message: text);
    if (!mounted) return;
    if (started) {
      if (override == null) setState(_controller.clear);
    } else if (override != null) {
      // The text stays in the composer on every refusal.
      setState(() => _controller.text = override);
    }
  }

  /// Approves held calls: the server resumes the turn that held them with its own message, so nothing is
  /// added to the transcript as the person's words.
  Future<void> _approve(List<String> approvalIds) async {
    if (approvalIds.isEmpty) return;
    await _start(message: 'approve', approvalIds: approvalIds);
  }

  /// Starts a server-run turn and follows it. False when the server did not start one; the reason is then
  /// in [_notice].
  Future<bool> _start({required String message, List<String> approvalIds = const []}) async {
    if (_running || _starting) return false;
    final approving = approvalIds.isNotEmpty;
    final l10n = context.l10n;
    final failed = approving ? l10n.engineerCloudApproveFailed : l10n.engineerCloudCreateFailed;
    _starting = true;
    setState(() {
      _notice = null;
      _busyNotice = false;
    });
    final CloudRun run;
    try {
      run = await ref.read(cloudRunsClientProvider).start(
            sessionId: widget.sessionId,
            message: message,
            approvalIds: approvalIds,
          );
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
      if (!approving) _lines.add(_Line(true, message));
      _beginFollowing(run.runId);
    });
    unawaited(_follow());
    return true;
  }

  /// Points the page at [runId] with an empty reply line for its frames, from the start of the run.
  void _beginFollowing(String runId) {
    _lines.add(_Line(false, ''));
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
        if (page.done || (page.status != 'running' && page.frames.isEmpty)) {
          if (!mounted) return;
          setState(() {
            _running = false;
            if (_busyNotice) {
              _busyNotice = false;
              _notice = null;
            }
          });
          ref.invalidate(cloudSessionProvider(widget.sessionId));
          ref.invalidate(cloudSessionApprovalsProvider(widget.sessionId));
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
          reply.text = context.l10n.chatWithheldNotice;
          break;
        }
        final message = frame.data['message'];
        if (message is String && message.isNotEmpty) reply.error = message;
      // A step as it starts and ends: one row per `step_id`, updated in place, exactly as chat does.
      case 'step':
        if (reply != null) upsertStep(reply.steps, TurnStep.fromJson(frame.data));
      // The turn ended holding calls: the approval card shows them whole.
      case 'done':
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
    } else if (clone != null && clone.isReady) {
      body = Row(children: [
        Icon(Icons.check_circle_outline, size: 18, color: palette.success),
        const SizedBox(width: AuraSpacing.sm),
        Expanded(child: Text(l10n.cloudCloneReady, key: const ValueKey('cloud-clone-ready'))),
      ]);
    } else {
      final failed = clone != null && clone.isFailed;
      body = Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            failed ? _cloneFailureText(clone) : l10n.cloudCloneNone,
            key: ValueKey(failed ? 'cloud-clone-failed' : 'cloud-clone-none'),
            style: failed ? TextStyle(color: palette.danger) : small,
          ),
          const SizedBox(height: AuraSpacing.sm),
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: AuraButton(
              key: ValueKey(failed ? 'cloud-clone-retry' : 'cloud-clone-start'),
              label: failed ? l10n.retry : l10n.cloudCloneStart,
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

  String _statusText(String status) {
    final l10n = context.l10n;
    return switch (status) {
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
        'running' => palette.brandOnSurfaceText,
        'waiting_approval' => palette.warning,
        'stopped' || 'expired' => palette.textSecondary,
        _ => palette.danger,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final session = ref.watch(cloudSessionProvider(widget.sessionId));
    final record = session.value;
    final status = _status ?? record?.status;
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
          project: record?.title.isNotEmpty == true ? record!.repo : null,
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
                  child: ListView(
                    padding: const EdgeInsets.all(AuraSpacing.lg),
                    children: [
                      if (record != null && !record.archived)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: _cloneCard(clone),
                        ),
                      if (record != null && record.text.isNotEmpty)
                        Text(record.text, key: const ValueKey('cloud-record-text')),
                      for (final line in _lines)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: Align(
                            alignment: line.mine ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
                            child: Column(
                              crossAxisAlignment: line.mine ? CrossAxisAlignment.end : CrossAxisAlignment.start,
                              children: [
                                // The person's message is a flat rounded bubble; the reply is plain text.
                                if (line.mine)
                                  Container(
                                    margin: const EdgeInsetsDirectional.only(start: AuraSpacing.xxl),
                                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.md),
                                    decoration: BoxDecoration(
                                      gradient: palette.userBubbleGradient,
                                      borderRadius: BorderRadius.circular(AuraRadius.xl),
                                    ),
                                    child: Text(
                                      line.text,
                                      textDirection: directionOfText(line.text),
                                      style: Theme.of(context).textTheme.bodyLarge?.copyWith(color: palette.onUserBubble),
                                    ),
                                  )
                                else if (line.text.isNotEmpty || line.error == null)
                                  Text(
                                    line.text,
                                    textDirection: directionOfText(line.text),
                                    style: Theme.of(context).textTheme.bodyLarge,
                                  ),
                                if (line.steps.isNotEmpty)
                                  StepLogPanel(
                                    key: const ValueKey('cloud-reply-steps'),
                                    steps: line.steps,
                                    // Only the reply still being followed can have a running step.
                                    live: _running && identical(line, _lines.last),
                                  ),
                                if (line.error != null)
                                  Padding(
                                    padding: EdgeInsets.only(top: line.text.isEmpty ? 0 : AuraSpacing.xs),
                                    child: Row(
                                      key: const ValueKey('cloud-reply-error'),
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        Icon(Icons.error_outline, size: 16, color: palette.danger),
                                        const SizedBox(width: AuraSpacing.xs),
                                        Flexible(
                                          child: Text(
                                            line.error!,
                                            textDirection: directionOfText(line.error!),
                                            style: TextStyle(color: palette.danger),
                                          ),
                                        ),
                                      ],
                                    ),
                                  ),
                              ],
                            ),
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
                  ),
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
                _composer(l10n),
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

  Widget _composer(AppLocalizations l10n) => EngineerComposer(
        controller: _controller,
        hintText: l10n.engineerCloudMessageHint,
        fieldKey: const ValueKey('cloud-message'),
        sendKey: const ValueKey('cloud-send'),
        sendTooltip: l10n.engineerCloudSend,
        maxLines: 5,
        onChanged: (_) => setState(() {}),
        onSend: _controller.text.trim().isEmpty || _starting ? null : _send,
        // While a turn runs, the round button is Stop: an explicit request to the server.
        onStop: _running ? _stop : null,
        stopKey: const ValueKey('cloud-stop'),
        stopTooltip: l10n.engineerCloudStop,
      );
}
