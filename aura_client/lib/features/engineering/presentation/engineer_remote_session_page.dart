// A session running in AURA AI IDE on a linked computer, followed from the phone: its messages,
// steps, output and changed files as the IDE reports them, a message box, Stop, and the held calls
// to approve. Approving is not a command: it goes through the ordinary approvals path
// (`ServerApprovalsBanner`), so what is approved is bound to the exact call and nothing here can
// approve in bulk.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/chat/presentation/chat_scroll.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_log_panel.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/presentation/widgets/server_approvals_banner.dart';
import 'package:aura_client/features/engineering/data/engineer_file_repository.dart'
    show EngineerFileTarget, ideChangedFilesProvider;
import 'package:aura_client/features/engineering/presentation/changed_file_tree.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_session_notice.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_notice_bar.dart';
import 'package:aura_client/features/engineering/presentation/output_blocks_view.dart';
import 'package:aura_client/features/engineering/presentation/engineer_composer.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_header.dart';
import 'package:aura_client/features/engineering/presentation/engineer_tool_row.dart';
import 'package:aura_client/features/engineering/presentation/code_turn_view.dart';
import 'package:aura_client/features/engineering/presentation/turn_result_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart' show ChangedFile;
import 'package:go_router/go_router.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The events as the page shows them: each run of steps becomes one step list, and a step's later
/// event updates its row in place wherever that row is. A step with no id (an older IDE) is a
/// plain line, as before.
List<Object> remoteDisplayItems(List<RemoteEvent> events) {
  final items = <Object>[];
  final groupOf = <String, List<TurnStep>>{};
  for (final e in events) {
    final id = e.stepId;
    if (e.kind != RemoteEventKind.step || id == null) {
      items.add(e);
      continue;
    }
    final step = TurnStep(stepId: id, status: e.status, label: e.text);
    final known = groupOf[id];
    if (known != null) {
      upsertStep(known, step);
      continue;
    }
    final last = items.isEmpty ? null : items.last;
    final group = last is List<TurnStep> ? last : <TurnStep>[];
    if (!identical(group, last)) items.add(group);
    group.add(step);
    groupOf[id] = group;
  }
  return items;
}

/// The files one turn of a desktop session changed, for the card at its end.
class RemoteTurnResult {
  const RemoteTurnResult(this.files);

  final List<ChangedFile> files;
}

/// [items] with a result after each turn that changed files. A turn runs from one message of the
/// person's to the next; the last one has no result while the session is [running]. The desktop app
/// reports a file's latest state, so the last report of a file is its count, never a sum.
List<Object> withRemoteResults(List<Object> items, {required bool running}) {
  final out = <Object>[];
  var files = <String, ChangedFile>{};
  void close() {
    if (files.isNotEmpty) out.add(RemoteTurnResult(files.values.toList()));
    files = {};
  }

  for (final item in items) {
    if (item is RemoteEvent) {
      if (item.kind == RemoteEventKind.message && item.role == 'user') close();
      final path = item.filePath;
      if (item.kind == RemoteEventKind.fileChange && path != null) {
        files[path] = ChangedFile(path: path, added: item.added ?? 0, removed: item.removed ?? 0);
      }
    }
    out.add(item);
  }
  if (!running) close();
  return out;
}

/// What opening a remote session can carry as the route's `extra` besides a plain message: the file
/// view's "Ask Aura about this change" question, sent as the page opens.
class RemoteSessionStart {
  const RemoteSessionStart({required this.message, required this.send});

  final String message;

  /// True sends [message] as the page opens; false only puts it in the message box.
  final bool send;
}

class EngineerRemoteSessionPage extends ConsumerStatefulWidget {
  const EngineerRemoteSessionPage({
    super.key,
    required this.sessionId,
    this.waitSeconds = 20,
    this.retryDelay = const Duration(seconds: 2),
    this.initialMessage,
    this.sendInitial = false,
  });

  final String sessionId;

  /// Put in the message box on opening, and sent at once when [sendInitial] (the file view's
  /// "Ask Aura about this change"). A send the session refuses leaves it in the box.
  final String? initialMessage;
  final bool sendInitial;

  /// How long the server may hold a request open waiting for news (0 to 25).
  final int waitSeconds;

  /// How long to wait after a failed or empty request before asking again.
  final Duration retryDelay;

  @override
  ConsumerState<EngineerRemoteSessionPage> createState() => _EngineerRemoteSessionPageState();
}

class _EngineerRemoteSessionPageState extends ConsumerState<EngineerRemoteSessionPage>
    with WidgetsBindingObserver {
  final _controller = TextEditingController();
  // Follows the newest event while the reader is at the bottom; stops once they scroll up.
  final _scroll = StickyBottomController();
  final _events = <RemoteEvent>[];
  RemoteSession? _session;
  int _last = 0;
  bool _gone = false;
  bool _lost = false;
  bool _following = false;
  bool _paused = false;
  bool _disposed = false;
  Timer? _sleeper;
  bool _sending = false;
  RemoteCommandRefusal? _refusal;
  String? _linkIdleLink;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _controller.text = widget.initialMessage ?? '';
    unawaited(_load());
    // Through the page's own send path, so a refusal (offline computer, Remote Control off) is shown
    // the same way and the question stays in the box to send again.
    if (widget.sendInitial && _controller.text.trim().isNotEmpty) unawaited(Future.microtask(_send));
  }

  @override
  void dispose() {
    _disposed = true;
    _sleeper?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _controller.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    final away = state != AppLifecycleState.resumed;
    if (away == _paused) return;
    _paused = away;
    if (!away) unawaited(_follow());
  }

  RemoteSessionsRepository get _repo => ref.read(remoteSessionsRepositoryProvider);

  Future<void> _load() async {
    setState(() {
      _lost = false;
      _gone = false;
    });
    try {
      final session = await _repo.session(widget.sessionId);
      if (!mounted) return;
      if (session == null) return setState(() => _gone = true);
      setState(() => _session = session);
    } catch (e) {
      if (!mounted) return;
      return setState(() => _lost = true);
    }
    unawaited(_follow());
  }

  /// Asks for news until the page goes away or the app is put down. The server holds each request
  /// open, so an idle session costs one request every [EngineerRemoteSessionPage.waitSeconds].
  Future<void> _follow() async {
    if (_following) return;
    _following = true;
    var failures = 0;
    try {
      while (!_disposed && !_paused) {
        try {
          final batch = await _repo.events(widget.sessionId, after: _last, waitSeconds: widget.waitSeconds);
          if (_disposed) return;
          failures = 0;
          if (batch.events.isNotEmpty) {
            final sawStatus = batch.events.any((e) => e.kind == RemoteEventKind.status);
            setState(() {
              _events.addAll(batch.events);
              // The cursor moves to the last event actually received, never to the session's
              // newest seq (`batch.lastSeq`): pages are capped, and jumping ahead would skip every
              // event between this page and the newest, or one stored between the two queries. The
              // next request, with events still waiting, is answered at once, so a long backlog
              // drains without pausing.
              final newest = batch.events.last.seq;
              if (newest > _last) _last = newest;
              _lost = false;
            });
            _scroll.followIfPinned();
            if (sawStatus) unawaited(_refreshSession());
          } else {
            if (widget.waitSeconds == 0) await _sleep(widget.retryDelay);
          }
        } catch (_) {
          failures++;
          if (_disposed) return;
          if (failures >= 3) {
            setState(() => _lost = true);
            return;
          }
          await _sleep(widget.retryDelay);
        }
      }
    } finally {
      _following = false;
    }
  }

  /// A wait that dies with the page: no timer outlives it.
  Future<void> _sleep(Duration d) {
    final done = Completer<void>();
    _sleeper = Timer(d, done.complete);
    return done.future;
  }

  Future<void> _refreshSession() async {
    try {
      final session = await _repo.session(widget.sessionId);
      if (mounted && session != null) setState(() => _session = session);
    } catch (_) {
      // The next status event tries again.
    }
  }

  Future<void> _run(Future<void> Function() command, {VoidCallback? onSent}) async {
    setState(() {
      _sending = true;
      _refusal = null;
    });
    try {
      await command();
      onSent?.call();
    } on RemoteCommandRefused catch (r) {
      if (mounted) {
        setState(() {
          _refusal = r.reason;
          _linkIdleLink = _session?.linkId;
        });
      }
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _send() async {
    final text = _controller.text.trim();
    if (text.isEmpty || _sending) return;
    await _run(() => _repo.sendMessage(widget.sessionId, text), onSent: _controller.clear);
  }

  Future<void> _reconnect() async {
    final link = _linkIdleLink;
    if (link == null) return;
    try {
      await ref.read(hostDevicesRepositoryProvider).reconnect(link);
      ref.invalidate(pairedComputersProvider);
      if (mounted) setState(() => _refusal = null);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    }
  }

  /// The file view (phone spec 6.4): Changes and Full file, from what the IDE reported.
  void _openFile(RemoteEvent e) {
    final path = e.filePath;
    if (path != null) _openPath(path, added: e.added, removed: e.removed);
  }

  void _openPath(String path, {int? added, int? removed}) => unawaited(context.push(
        '/engineer-file',
        extra: EngineerFileTarget.ide(widget.sessionId, path: path, added: added, removed: removed),
      ));

  /// Every file the IDE reported changing in this session (`GET /remote/sessions/{id}/files`), as a
  /// list to open one from, not only the ones that scrolled past in the feed.
  void _showChangedFiles() {
    ref.invalidate(ideChangedFilesProvider(widget.sessionId));
    unawaited(showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (sheetContext) => Consumer(builder: (ctx, ref, _) {
        final l10n = ctx.l10n;
        final async = ref.watch(ideChangedFilesProvider(widget.sessionId));
        return SafeArea(
          child: ConstrainedBox(
            constraints: BoxConstraints(maxHeight: MediaQuery.sizeOf(ctx).height * 0.7),
            child: async.when(
              loading: () => const Padding(padding: EdgeInsets.all(AuraSpacing.xl), child: Center(child: CircularProgressIndicator())),
              error: (e, _) => Padding(
                padding: const EdgeInsets.all(AuraSpacing.xl),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Text(AuraFailure.from(e).message, key: const Key('remote-files-error')),
                  TextButton(
                    onPressed: () => ref.invalidate(ideChangedFilesProvider(widget.sessionId)),
                    child: Text(l10n.engineerRemoteRetry),
                  ),
                ]),
              ),
              data: (list) => list.files.isEmpty
                  ? Padding(
                      padding: const EdgeInsets.all(AuraSpacing.xl),
                      child: Text(l10n.engineerChangedFilesNone, key: const Key('remote-files-none')),
                    )
                  : SingleChildScrollView(
                      key: const Key('remote-files-list'),
                      child: ChangedFileTree(
                        files: list.files,
                        truncated: list.truncated,
                        fileKey: (f) => Key('remote-file-${f.path}'),
                        onOpen: (f) {
                          Navigator.of(sheetContext).pop();
                          unawaited(context.push(
                            '/engineer-file',
                            extra: EngineerFileTarget.ide(widget.sessionId, path: f.path, added: f.added, removed: f.removed),
                          ));
                        },
                      ),
                    ),
            ),
          ),
        );
      }),
    ));
  }

  String _statusWord(RemoteSessionStatus s) {
    final l10n = context.l10n;
    return switch (s) {
      RemoteSessionStatus.running => l10n.engineerRemoteStatusRunning,
      RemoteSessionStatus.waitingApproval => l10n.engineerRemoteStatusWaiting,
      RemoteSessionStatus.done => l10n.engineerRemoteStatusDone,
      RemoteSessionStatus.failed => l10n.engineerRemoteStatusFailed,
    };
  }

  static Color _statusColor(AuraPalette palette, RemoteSessionStatus s) => switch (s) {
        RemoteSessionStatus.running => palette.brandOnSurfaceText,
        RemoteSessionStatus.waitingApproval => palette.warning,
        RemoteSessionStatus.done => palette.success,
        RemoteSessionStatus.failed => palette.danger,
      };

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final session = _session;
    final items = withRemoteResults(
      remoteDisplayItems(_events),
      running: session == null ||
          session.status == RemoteSessionStatus.running ||
          session.status == RemoteSessionStatus.waitingApproval,
    );
    // This session's computer among the paired ones, and what that says (phone spec 6.3).
    final paired = ref.watch(pairedComputersProvider).value;
    final mine = paired?.computers.where((c) => c.linkId == session?.linkId).firstOrNull;
    final held = ref.watch(serverPendingApprovalsProvider(widget.sessionId)).value;
    final notice = engineerSessionNoticeFrom(
      onComputer: true,
      hasPairedComputer: session == null || paired == null || !paired.supported ? null : mine != null,
      computerOnline: mine?.online,
      linkIdle: mine?.idle ?? false,
      // The yes can only come at the computer when the server lists nothing this phone could answer.
      waitingAtComputer: session?.status == RemoteSessionStatus.waitingApproval && held != null && held.isEmpty,
    );
    final readOnly = notice == EngineerSessionNotice.notPaired;
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        centerTitle: true,
        title: EngineerSessionTitle(
          title: session?.title.isNotEmpty == true ? session!.title : l10n.engineerRemoteSession,
          status: session == null ? null : _statusWord(session.status),
          statusColor: session == null ? null : _statusColor(palette, session.status),
          statusKey: const Key('remote-status'),
          project: session == null ? null : (mine?.name ?? l10n.engineerComputerUnnamed),
        ),
        actions: [
          PopupMenuButton<String>(
            key: const Key('remote-menu'),
            tooltip: l10n.engineerMore,
            onSelected: (_) => _showChangedFiles(),
            itemBuilder: (_) => [
              PopupMenuItem(key: const Key('remote-files'), value: 'files', child: Text(l10n.engineerChangedFilesTitle)),
            ],
          ),
        ],
      ),
      body: _gone
          ? Center(child: Text(l10n.engineerRemoteGone, key: const Key('remote-gone')))
          : Column(
              children: [
                ServerApprovalsBanner(conversationId: widget.sessionId, agentId: 'engineer'),
                if (_lost)
                  Padding(
                    padding: const EdgeInsets.all(AuraSpacing.md),
                    child: Row(children: [
                      Expanded(child: Text(l10n.engineerRemoteLost, key: const Key('remote-lost'), style: TextStyle(color: palette.warning))),
                      TextButton(key: const Key('remote-retry'), onPressed: _load, child: Text(l10n.engineerRemoteRetry)),
                    ]),
                  ),
                Expanded(
                  child: _events.isEmpty && !_lost
                      ? Center(child: Text(l10n.engineerRemoteNoEvents, style: TextStyle(color: palette.textSecondary)))
                      : ListView.builder(
                          key: const Key('remote-events'),
                          controller: _scroll,
                          padding: const EdgeInsets.all(AuraSpacing.md),
                          itemCount: items.length,
                          itemBuilder: (context, i) => switch (items[i]) {
                            final RemoteEvent e => _eventTile(e, palette),
                            final List<TurnStep> steps => Padding(
                                padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
                                child: StepLogPanel(
                                  key: ValueKey('remote-steps-$i'),
                                  steps: steps,
                                  live: i == items.length - 1 && session?.status == RemoteSessionStatus.running,
                                ),
                              ),
                            final RemoteTurnResult r => TurnResultCard(
                                files: r.files,
                                onOpenFile: (f) => _openPath(f.path, added: f.added, removed: f.removed),
                                onReview: _showChangedFiles,
                              ),
                            _ => const SizedBox.shrink(),
                          },
                        ),
                ),
                if (notice != null)
                  EngineerSessionNoticeBar(
                    notice: notice,
                    onAction: () {
                      if (notice == EngineerSessionNotice.notPaired) {
                        unawaited(context.push('/engineer-remote-control'));
                      } else if (notice == EngineerSessionNotice.remoteEnded) {
                        _linkIdleLink = session?.linkId;
                        unawaited(_reconnect());
                      }
                    },
                  ),
                if (_refusal != null) _refusalBar(l10n, palette),
                _composer(l10n, readOnly: readOnly),
              ],
            ),
    );
  }

  Widget _refusalBar(AppLocalizations l10n, AuraPalette palette) {
    final text = switch (_refusal!) {
      RemoteCommandRefusal.linkIdle => l10n.engineerRemoteIdle,
      RemoteCommandRefusal.desktopOffline => l10n.engineerRemoteOffline,
      RemoteCommandRefusal.remoteControlOff => l10n.engineerRemoteControlOff,
      RemoteCommandRefusal.notFound => l10n.engineerRemoteGone,
    };
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md),
      child: Row(children: [
        Expanded(child: Text(text, key: const Key('remote-refusal'), style: TextStyle(color: palette.warning))),
        if (_refusal == RemoteCommandRefusal.linkIdle)
          TextButton(key: const Key('remote-reconnect'), onPressed: _reconnect, child: Text(l10n.engineerRcReconnect)),
      ]),
    );
  }

  /// While the session runs, the round button is Stop as in every other session; once something is
  /// typed it is Send, which the computer takes as the next message.
  Widget _composer(AppLocalizations l10n, {bool readOnly = false}) => ListenableBuilder(
        listenable: _controller,
        builder: (_, _) => _box(
          l10n,
          readOnly: readOnly,
          stops: !readOnly && _session?.status == RemoteSessionStatus.running && _controller.text.trim().isEmpty,
        ),
      );

  Widget _box(AppLocalizations l10n, {required bool readOnly, required bool stops}) => EngineerComposer(
        controller: _controller,
        stopKey: const Key('remote-stop'),
        stopTooltip: l10n.engineerRemoteStop,
        onStop: stops && !_sending ? () => _run(() => _repo.stop(widget.sessionId)) : null,
        hintText: l10n.engineerRemoteMessageHint,
        fieldKey: const Key('remote-input'),
        sendKey: const Key('remote-send'),
        enabled: !readOnly,
        maxLines: 4,
        textInputAction: TextInputAction.send,
        onSubmitted: (_) => _send(),
        onSend: _sending || readOnly ? null : _send,
        footer: l10n.codeRunningOnDesktop,
      );

  Widget _eventTile(RemoteEvent e, AuraPalette palette) {
    switch (e.kind) {
      case RemoteEventKind.message:
        // The person's message is a flat rounded bubble; the Engineer's reply is formatted text. Both can
        // be selected and copied.
        return SelectionArea(
          child: e.role == 'user'
              ? CodeMessageBubble(text: e.text)
              : Padding(
                  padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
                  child: CodeReplyText(text: e.text),
                ),
        );
      case RemoteEventKind.step:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Text(e.text, style: TextStyle(color: palette.textSecondary)),
        );
      case RemoteEventKind.output:
        return OutputBlocksView(blocks: e.blocks);
      case RemoteEventKind.fileChange:
        return EngineerToolRow(
          key: Key('file-${e.seq}'),
          kind: EngineerToolKind.edited,
          path: e.filePath ?? '',
          added: e.added,
          removed: e.added == null ? null : e.removed,
          onTap: e.filePath == null ? null : () => _openFile(e),
        );
      case RemoteEventKind.status:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Text(
            e.text,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
          ),
        );
    }
  }
}
