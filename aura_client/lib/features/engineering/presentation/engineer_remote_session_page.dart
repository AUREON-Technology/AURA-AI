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
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/server_approvals_banner.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/features/engineering/data/remote_sessions_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_session_notice.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_notice_bar.dart';
import 'package:aura_client/features/engineering/presentation/output_blocks_view.dart';
import 'package:go_router/go_router.dart';
import 'package:aura_client/l10n/l10n.dart';

class EngineerRemoteSessionPage extends ConsumerStatefulWidget {
  const EngineerRemoteSessionPage({
    super.key,
    required this.sessionId,
    this.waitSeconds = 20,
    this.retryDelay = const Duration(seconds: 2),
  });

  final String sessionId;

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
    unawaited(_load());
  }

  @override
  void dispose() {
    _disposed = true;
    _sleeper?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    _controller.dispose();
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
              _last = batch.lastSeq > _last ? batch.lastSeq : batch.events.last.seq;
              _lost = false;
            });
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

  Future<void> _openFile(RemoteEvent e) async {
    final path = e.filePath;
    if (path == null) return;
    final l10n = context.l10n;
    String? diff;
    try {
      diff = await _repo.fileDiff(widget.sessionId, path);
    } catch (_) {}
    if (!mounted) return;
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      builder: (_) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: diff == null || diff.trim().isEmpty
              ? Text(l10n.engineerRemoteDiffNone, key: const Key('remote-diff-none'))
              : SingleChildScrollView(child: SandboxDiffView(diffText: diff)),
        ),
      ),
    );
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

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final session = _session;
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
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(session?.title.isNotEmpty == true ? session!.title : l10n.engineerRemoteSession, overflow: TextOverflow.ellipsis),
            if (session != null)
              Text(_statusWord(session.status), key: const Key('remote-status'), style: Theme.of(context).textTheme.labelMedium),
          ],
        ),
        actions: [
          if (session?.status == RemoteSessionStatus.running)
            TextButton(
              key: const Key('remote-stop'),
              onPressed: _sending ? null : () => _run(() => _repo.stop(widget.sessionId)),
              child: Text(l10n.engineerRemoteStop),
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
                          padding: const EdgeInsets.all(AuraSpacing.md),
                          itemCount: _events.length,
                          itemBuilder: (context, i) => _eventTile(_events[i], palette),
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

  Widget _composer(AppLocalizations l10n, {bool readOnly = false}) => SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.sm),
          child: Row(children: [
            Expanded(
              child: TextField(
                key: const Key('remote-input'),
                enabled: !readOnly,
                controller: _controller,
                minLines: 1,
                maxLines: 4,
                textInputAction: TextInputAction.send,
                onSubmitted: (_) => _send(),
                decoration: InputDecoration(hintText: l10n.engineerRemoteMessageHint),
              ),
            ),
            IconButton(
              key: const Key('remote-send'),
              tooltip: l10n.chatSend,
              onPressed: _sending || readOnly ? null : _send,
              icon: const Icon(Icons.arrow_upward),
            ),
          ]),
        ),
      );

  Widget _eventTile(RemoteEvent e, AuraPalette palette) {
    switch (e.kind) {
      case RemoteEventKind.message:
        final mine = e.role == 'user';
        return Align(
          alignment: mine ? AlignmentDirectional.centerEnd : AlignmentDirectional.centerStart,
          child: Container(
            margin: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
            padding: const EdgeInsets.all(AuraSpacing.md),
            decoration: BoxDecoration(
              color: mine ? palette.brand.withValues(alpha: 0.16) : palette.surface,
              borderRadius: BorderRadius.circular(AuraRadius.lg),
            ),
            child: SelectableText(e.text),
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
        final counts = e.added == null
            ? ''
            : e.removed == null
                ? context.l10n.engineerChangeCountsUnknown(e.added!)
                : context.l10n.engineerChangeCounts(e.added!, e.removed!);
        return ListTile(
          key: Key('file-${e.seq}'),
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.edit_note),
          title: Text(e.filePath ?? '', style: AuraTypography.code(palette, fontSize: 13)),
          trailing: Text(counts),
          onTap: () => _openFile(e),
        );
      case RemoteEventKind.status:
        return Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Text(
            e.text,
            style: TextStyle(fontSize: 12, color: palette.textSecondary),
          ),
        );
    }
  }
}
