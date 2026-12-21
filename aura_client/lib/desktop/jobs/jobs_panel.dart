/// The desktop IDE's Jobs tab (ADR-085): the background commands the Engineer started in this
/// chat, each with a live dot, its command and, once ended, its exit code; View opens its output
/// as it arrives, Stop ends it, and Stop all ends every running one.
library;

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show activeConversationIdProvider;
import 'package:aura_client/features/chat/data/live_command_output.dart';
import 'package:aura_client/features/chat/presentation/widgets/ansi_output.dart';
import 'package:aura_client/features/engineering/data/engineer_jobs_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The Engineer chat the panel lists jobs for, as the desktop chat turns send it: the active chat,
/// the open workspace's folder and this computer's paired device. Null with no workspace open.
final engineerJobsScopeProvider = Provider<EngineerJobsScope?>((ref) {
  final root = ref.watch(workspaceNotifierProvider.select((s) => s.activeWorkspace?.rootPath));
  if (root == null) return null;
  final sessionId = ref.watch(activeConversationIdProvider);
  if (sessionId.isEmpty) return null;
  // Recomputed when the daemon's status changes, which is what the device id is read from.
  ref.watch(hostdStatusProvider);
  return EngineerJobsScope(
    sessionId: sessionId,
    workspaceRoot: root,
    hostDeviceId: localHostDeviceId(ref, appBackendUrl: ref.read(backendUrlProvider)),
  );
});

class JobsPanel extends ConsumerStatefulWidget {
  const JobsPanel({
    super.key,
    this.listEvery = const Duration(seconds: 3),
    this.outputEvery = const Duration(seconds: 1),
  });

  /// How often the list is fetched while the tab is open.
  final Duration listEvery;

  /// How often an open job's output is fetched while it runs.
  final Duration outputEvery;

  @override
  ConsumerState<JobsPanel> createState() => _JobsPanelState();
}

class _JobsPanelState extends ConsumerState<JobsPanel> {
  BackgroundJobList? _list;
  bool _failed = false;
  Timer? _listTimer;
  bool _listing = false;
  EngineerJobsScope? _scope;

  // The job whose output is open.
  BackgroundJob? _viewing;
  LiveOutputBuffer? _output;
  int _offset = 0;
  bool _viewRunning = false;
  int? _viewExit;
  Timer? _outputTimer;
  bool _reading = false;

  final Set<String> _stopping = {};

  @override
  void initState() {
    super.initState();
    _listTimer = Timer.periodic(widget.listEvery, (_) => _refresh());
    WidgetsBinding.instance.addPostFrameCallback((_) => _refresh());
  }

  @override
  void dispose() {
    _listTimer?.cancel();
    _outputTimer?.cancel();
    _output?.dispose();
    super.dispose();
  }

  EngineerJobsRepository get _repo => ref.read(engineerJobsRepositoryProvider);

  Future<void> _refresh() async {
    if (!mounted || _listing) return;
    final scope = ref.read(engineerJobsScopeProvider);
    if (scope != _scope) {
      _scope = scope;
      _closeView();
      if (mounted) setState(() => _list = null);
    }
    if (scope == null) return;
    _listing = true;
    try {
      final list = await _repo.list(scope);
      if (!mounted || scope != _scope) return;
      setState(() {
        _list = list;
        _failed = false;
      });
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    } finally {
      _listing = false;
    }
  }

  void _closeView() {
    _outputTimer?.cancel();
    _outputTimer = null;
    final old = _output;
    _viewing = null;
    _output = null;
    // Disposed after the frame that stops drawing it.
    if (old != null) WidgetsBinding.instance.addPostFrameCallback((_) => old.dispose());
  }

  void _view(BackgroundJob job) {
    setState(() {
      _closeView();
      _viewing = job;
      _output = LiveOutputBuffer();
      _offset = 0;
      _viewRunning = job.running;
      _viewExit = job.exitCode;
    });
    unawaited(_readOutput());
    _outputTimer = Timer.periodic(widget.outputEvery, (_) {
      if (_viewRunning) unawaited(_readOutput());
    });
  }

  Future<void> _readOutput() async {
    final job = _viewing;
    final scope = _scope;
    final buffer = _output;
    if (job == null || scope == null || buffer == null || _reading) return;
    _reading = true;
    try {
      final slice = await _repo.output(job.id, scope, offset: _offset);
      if (!mounted || !identical(buffer, _output)) return;
      if (slice == null) {
        setState(() => _viewRunning = false);
        return;
      }
      buffer.append(slice.output);
      _offset = slice.nextOffset;
      if (_viewRunning != slice.running || _viewExit != slice.exitCode) {
        setState(() {
          _viewRunning = slice.running;
          _viewExit = slice.exitCode;
        });
      }
      // The output may still have more than one slice to send after the job ended.
      if (!slice.running && slice.output.isNotEmpty && slice.totalChars != null && _offset < slice.totalChars!) {
        _reading = false;
        await _readOutput();
      }
    } catch (_) {
      // A failed read is tried again on the next tick.
    } finally {
      _reading = false;
    }
  }

  Future<bool> _confirm(String title, String body, String action) async {
    final palette = AuraPalette.of(context);
    final answer = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(title),
        content: LtrContent(
          child: Text(body, style: AuraTypography.code(palette, fontSize: 12)),
        ),
        actions: [
          TextButton(
            key: const Key('jobs-confirm-cancel'),
            onPressed: () => Navigator.of(context).pop(false),
            child: Text(context.l10n.cancel),
          ),
          FilledButton(
            key: const Key('jobs-confirm-stop'),
            style: FilledButton.styleFrom(backgroundColor: palette.danger),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(action),
          ),
        ],
      ),
    );
    return answer == true;
  }

  Future<void> _stop(BackgroundJob job) async {
    final l10n = context.l10n;
    if (!await _confirm(l10n.jobsStopConfirmTitle, job.command, l10n.jobsStop)) return;
    await _stopJobs([job]);
  }

  Future<void> _stopAll() async {
    final l10n = context.l10n;
    final running = (_list?.running ?? const <BackgroundJob>[]).toList();
    if (running.isEmpty) return;
    final body = running.map((j) => j.command).join('\n');
    if (!await _confirm(l10n.jobsStopAllConfirmTitle(running.length), body, l10n.jobsStopAll)) return;
    await _stopJobs(running);
  }

  Future<void> _stopJobs(List<BackgroundJob> jobs) async {
    final scope = _scope;
    if (scope == null) return;
    setState(() => _stopping.addAll(jobs.map((j) => j.id)));
    var failed = false;
    for (final job in jobs) {
      try {
        await _repo.stop(job.id, scope);
      } catch (_) {
        failed = true;
      }
    }
    if (!mounted) return;
    setState(() => _stopping.removeAll(jobs.map((j) => j.id)));
    if (failed) {
      ScaffoldMessenger.maybeOf(context)?.showSnackBar(SnackBar(content: Text(context.l10n.jobsStopFailed)));
    }
    await _refresh();
    if (_viewing != null && jobs.any((j) => j.id == _viewing!.id)) await _readOutput();
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // A new chat or workspace: list its jobs now rather than at the next tick.
    ref.listen(engineerJobsScopeProvider, (_, _) => _refresh());
    final scope = ref.watch(engineerJobsScopeProvider);
    final list = _list;
    final jobs = list?.jobs ?? const <BackgroundJob>[];
    final runningCount = jobs.where((j) => j.running).length;

    final header = Container(
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: AuraSpacing.xs),
      decoration: BoxDecoration(border: Border(bottom: BorderSide(color: palette.border))),
      child: Row(
        children: [
          Expanded(
            child: Text(
              runningCount > 0 ? l10n.jobsRunningCount(runningCount) : l10n.jobsTitle,
              style: TextStyle(fontSize: 12, color: palette.textSecondary),
            ),
          ),
          TextButton.icon(
            key: const Key('jobs-stop-all'),
            onPressed: runningCount > 0 ? _stopAll : null,
            style: TextButton.styleFrom(foregroundColor: palette.danger, visualDensity: VisualDensity.compact),
            icon: const Icon(Icons.stop_circle_outlined, size: 16),
            label: Text(l10n.jobsStopAll),
          ),
        ],
      ),
    );

    Widget body;
    if (scope == null) {
      body = _Empty(text: l10n.jobsNoWorkspace);
    } else if (list == null && !_failed) {
      body = const Center(child: SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)));
    } else if (jobs.isEmpty) {
      body = _Empty(text: _failed && list == null ? l10n.jobsLoadFailed : l10n.jobsEmpty);
    } else {
      body = ListView.separated(
        key: const Key('jobs-list'),
        padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
        itemCount: jobs.length,
        separatorBuilder: (_, _) => Divider(height: 1, color: palette.border),
        itemBuilder: (context, i) {
          final job = jobs[i];
          return _JobRow(
            job: job,
            selected: _viewing?.id == job.id,
            stopping: _stopping.contains(job.id),
            onView: () => _view(job),
            onStop: () => _stop(job),
          );
        },
      );
    }

    final viewing = _viewing;
    final output = _output;
    return Container(
      color: palette.panel,
      child: Column(
        children: [
          header,
          Expanded(
            child: viewing == null || output == null
                ? body
                : Row(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Expanded(flex: 2, child: body),
                      VerticalDivider(width: 1, color: palette.border),
                      Expanded(
                        flex: 3,
                        child: _OutputPane(
                          job: viewing,
                          buffer: output,
                          running: _viewRunning,
                          exitCode: _viewExit,
                          onClose: () => setState(_closeView),
                        ),
                      ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}

class _Empty extends StatelessWidget {
  const _Empty({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Center(
      child: Padding(
        padding: const EdgeInsets.all(AuraSpacing.md),
        child: Text(
          text,
          key: const Key('jobs-empty'),
          textAlign: TextAlign.center,
          style: TextStyle(color: palette.textDisabled, fontSize: 12),
        ),
      ),
    );
  }
}

/// The running dot: green while the job runs, grey once it ended.
class _LiveDot extends StatelessWidget {
  const _LiveDot({required this.running});
  final bool running;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Container(
      width: 8,
      height: 8,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: running ? palette.success : palette.textDisabled,
      ),
    );
  }
}

class _JobRow extends StatelessWidget {
  const _JobRow({
    required this.job,
    required this.selected,
    required this.stopping,
    required this.onView,
    required this.onStop,
  });

  final BackgroundJob job;
  final bool selected;
  final bool stopping;
  final VoidCallback onView;
  final VoidCallback onStop;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final status = job.running
        ? l10n.jobsRunning
        : job.exitCode == null
            ? l10n.jobsEnded
            : l10n.jobsExitCode(job.exitCode!);
    return Container(
      key: Key('jobs-row-${job.id}'),
      color: selected ? palette.surfaceVariant : null,
      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
      child: Row(
        children: [
          Semantics(label: status, child: _LiveDot(running: job.running)),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Tooltip(
              message: job.command,
              child: Text(
                job.command,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                textDirection: TextDirection.ltr,
                style: AuraTypography.code(palette, color: palette.textPrimary, fontSize: 12),
              ),
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Text(
            status,
            key: Key('jobs-status-${job.id}'),
            style: TextStyle(
              fontSize: 11,
              color: !job.running && (job.exitCode ?? 0) != 0 ? palette.danger : palette.textSecondary,
            ),
          ),
          const SizedBox(width: AuraSpacing.xs),
          TextButton(
            key: Key('jobs-view-${job.id}'),
            onPressed: onView,
            style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
            child: Text(l10n.jobsView),
          ),
          if (job.running)
            TextButton(
              key: Key('jobs-stop-${job.id}'),
              onPressed: stopping ? null : onStop,
              style: TextButton.styleFrom(foregroundColor: palette.danger, visualDensity: VisualDensity.compact),
              child: Text(l10n.jobsStop),
            ),
        ],
      ),
    );
  }
}

class _OutputPane extends StatelessWidget {
  const _OutputPane({
    required this.job,
    required this.buffer,
    required this.running,
    required this.exitCode,
    required this.onClose,
  });

  final BackgroundJob job;
  final LiveOutputBuffer buffer;
  final bool running;
  final int? exitCode;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Column(
      key: const Key('jobs-output-pane'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsetsDirectional.only(start: AuraSpacing.sm),
          child: Row(
            children: [
              _LiveDot(running: running),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(
                child: Text(
                  job.command,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  textDirection: TextDirection.ltr,
                  style: AuraTypography.code(palette, color: palette.textPrimary, fontSize: 12),
                ),
              ),
              if (!running)
                Text(
                  exitCode == null ? l10n.jobsEnded : l10n.jobsExitCode(exitCode!),
                  style: TextStyle(fontSize: 11, color: palette.textSecondary),
                ),
              IconButton(
                key: const Key('jobs-output-close'),
                tooltip: l10n.jobsCloseOutput,
                iconSize: 16,
                visualDensity: VisualDensity.compact,
                onPressed: onClose,
                icon: const Icon(Icons.close),
              ),
            ],
          ),
        ),
        Expanded(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(AuraSpacing.sm, 0, AuraSpacing.sm, AuraSpacing.sm),
            child: ListenableBuilder(
              listenable: buffer,
              builder: (context, _) => buffer.isEmpty
                  ? _Empty(text: running ? l10n.jobsWaitingForOutput : l10n.jobsNoOutput)
                  : LiveTerminalOutput(buffer: buffer, expand: true),
            ),
          ),
        ),
      ],
    );
  }
}
