/// One cloud session (ADR-072, WP-09): a server record bound to a GitHub repository whose turns the
/// *server* runs. This page only follows them: a closed app or a locked phone does not stop a turn,
/// and Stop is an explicit request to the server.
///
/// It is its own page, not the local-chat session page: a cloud session's text lives on the server
/// and never in Copilot's conversations, so opening one cannot change Copilot's open chat or persona
/// (UX-003).
///
/// What is **not built yet** is said in words and nothing stands in for it: approving a held action
/// (WP-06) and changed files / undo (WP-08).
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'cloud_refusal.dart';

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
}

class CloudSessionPage extends ConsumerStatefulWidget {
  const CloudSessionPage({
    super.key,
    required this.sessionId,
    this.initialMessage,
    this.sendInitial = true,
    this.pollGap = const Duration(milliseconds: 400),
  });

  final String sessionId;

  /// A new session's first message. Sent when the page opens when [sendInitial]; otherwise (the
  /// repository already had an open session) it only fills the composer.
  final String? initialMessage;
  final bool sendInitial;

  /// Pause when the server answered an events request with nothing, so a server that ignores the
  /// long-poll wait cannot make this a busy loop.
  final Duration pollGap;

  @override
  ConsumerState<CloudSessionPage> createState() => _CloudSessionPageState();
}

class _CloudSessionPageState extends ConsumerState<CloudSessionPage> {
  final _controller = TextEditingController();
  final _lines = <_Line>[];

  String? _runId;
  int _lastSeq = 0;
  bool _running = false;
  bool _following = false;
  bool _gap = false;
  bool _lost = false;

  /// The server's status for the session, once a run has told us; else the record's.
  String? _status;
  String? _notice;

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
    _controller.dispose();
    super.dispose();
  }

  Future<void> _send([String? override]) async {
    final text = (override ?? _controller.text).trim();
    if (text.isEmpty || _running) return;
    final l10n = context.l10n;
    setState(() => _notice = null);
    final CloudRun run;
    try {
      run = await ref.read(cloudRunsClientProvider).start(sessionId: widget.sessionId, message: text);
    } on AuraApiError catch (e) {
      if (!mounted) return;
      // The text stays in the composer on every refusal.
      if (override != null) _controller.text = override;
      setState(() => _notice = switch (e.error) {
            'turn_in_progress' => l10n.engineerCloudBusy,
            'server_run_disabled' || 'server_run_unsupported' => l10n.engineerCloudServerRunOff,
            _ => cloudRefusalTextFor(l10n, e) ?? l10n.engineerCloudCreateFailed,
          });
      return;
    } catch (_) {
      if (!mounted) return;
      if (override != null) _controller.text = override;
      setState(() => _notice = l10n.engineerCloudCreateFailed);
      return;
    }
    if (!mounted) return;
    if (override == null) _controller.clear();
    setState(() {
      _lines
        ..add(_Line(true, text))
        ..add(_Line(false, ''));
      _runId = run.runId;
      _lastSeq = 0;
      _running = true;
      _status = 'running';
      _gap = false;
    });
    unawaited(_follow());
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
          setState(() => _running = false);
          ref.invalidate(cloudSessionProvider(widget.sessionId));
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
      case 'error':
        final message = frame.data['message'];
        if (message is String && message.isNotEmpty && reply != null) {
          reply.text += reply.text.isEmpty ? message : '\n$message';
        }
      // `step`, `actions`, `citations`, the loop's own frames and any type this app does not know
      // are ignored rather than guessed at: nothing is shown that the server did not say in text.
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
      // The turn is still running; the next events page says how it ended.
    }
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

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final session = ref.watch(cloudSessionProvider(widget.sessionId));
    final record = session.value;
    final status = _status ?? record?.status;
    final title = record?.title.isNotEmpty == true ? record!.title : (record?.repo ?? '');

    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(title, textDirection: TextDirection.ltr),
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
              ],
            ),
        ],
      ),
      body: session.hasError && record == null
          ? _loadFailed(session.error!)
          : Column(
              children: [
                if (status != null)
                  Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.sm),
                    child: Align(
                      alignment: AlignmentDirectional.centerStart,
                      // A word as well as a colour: status is never colour alone (UX-001).
                      child: Text(_statusText(status),
                          key: const ValueKey('cloud-status'),
                          style: TextStyle(fontWeight: FontWeight.w600, color: palette.textSecondary)),
                    ),
                  ),
                Expanded(
                  child: ListView(
                    padding: const EdgeInsets.all(AuraSpacing.lg),
                    children: [
                      if (record != null && record.text.isNotEmpty && _lines.isEmpty)
                        Text(record.text, key: const ValueKey('cloud-record-text')),
                      for (final line in _lines)
                        Padding(
                          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
                          child: Align(
                            alignment: line.mine ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
                            child: Text(
                              line.text,
                              textDirection: directionOfText(line.text),
                              style: TextStyle(color: line.mine ? palette.brand : palette.textPrimary),
                            ),
                          ),
                        ),
                      if (_gap) Text(l10n.engineerCloudGap, key: const ValueKey('cloud-gap')),
                      // What is not built yet, said plainly (nothing is faked in its place).
                      if (status == 'waiting_approval')
                        _note(l10n.engineerCloudApprovalNotYet, const ValueKey('cloud-approval-not-yet')),
                      _note(l10n.engineerCloudFilesNotYet, const ValueKey('cloud-files-not-yet')),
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

  Widget _note(String text, Key key) => Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.sm),
        child: Text(text, key: key, style: TextStyle(fontSize: 12, color: AuraPalette.of(context).textSecondary)),
      );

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

  Widget _composer(AppLocalizations l10n) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.md),
          child: Row(children: [
            Expanded(
              child: TextField(
                key: const ValueKey('cloud-message'),
                controller: _controller,
                minLines: 1,
                maxLines: 5,
                textDirection: directionOfText(_controller.text) ?? Directionality.of(context),
                onChanged: (_) => setState(() {}),
                decoration: InputDecoration(hintText: l10n.engineerCloudMessageHint),
              ),
            ),
            const SizedBox(width: AuraSpacing.sm),
            if (_running)
              AuraButton(
                key: const ValueKey('cloud-stop'),
                label: l10n.engineerCloudStop,
                variant: AuraButtonVariant.secondary,
                onPressed: _stop,
              )
            else
              AuraButton(
                key: const ValueKey('cloud-send'),
                label: l10n.engineerCloudSend,
                onPressed: _controller.text.trim().isEmpty ? null : _send,
              ),
          ]),
        ),
      );
}
