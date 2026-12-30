/// What the desktop IDE shows when a panel needs the host daemon and cannot have it yet.
///
/// Source Control and the terminal used to say "Grant this workspace to the host daemon"
/// whenever the workspace was missing from the daemon's granted roots. With the daemon not
/// running at all that list is always empty, so they asked for a grant that could not succeed
/// while the status bar beside them said "Host Not Running". [HostAccessNotice] reads the same
/// `/status` poll the status bar does and asks for the one step that is actually next: start
/// the daemon, pair it, or grant this workspace.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/file_access.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_error_messages.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/hostd/hostd_supervisor.dart';
import 'package:aura_client/desktop/explorer/explorer_access.dart';
import 'package:aura_client/features/engineering/presentation/hostd_pairing_flow.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The step the daemon needs before a workspace's files can be reached.
enum HostAccessStep { start, pair, grant }

/// Which step is next, from the latest `/status` snapshot. Null [status] (not polled yet) and an
/// unreachable daemon both mean "start": nothing else can succeed before it answers.
HostAccessStep hostAccessStepFor(HostdStatusSnapshot? status) {
  if (status == null || !status.reachable) return HostAccessStep.start;
  if (!status.authenticated) return HostAccessStep.pair;
  return HostAccessStep.grant;
}

/// Asks, once on this computer, whether file access should start with AURA from now on. Saves the
/// answer. Not dismissible, so that closing it by accident is not taken as one.
Future<void> _askStartWithApp(BuildContext context, WidgetRef ref) async {
  final l10n = context.l10n;
  final always = await showDialog<bool>(
    context: context,
    barrierDismissible: false,
    builder: (dialog) => AuraDialog(
      title: l10n.fileAccessAskTitle,
      confirmLabel: l10n.fileAccessAskAlways,
      cancelLabel: l10n.fileAccessAskOnce,
      onConfirm: () => Navigator.of(dialog).pop(true),
      child: SingleChildScrollView(child: Text(l10n.fileAccessAskBody)),
    ),
  );
  await ref.read(fileAccessStartProvider.notifier).setWithApp(always ?? false);
}

/// Turns file access on: starts the host daemon from [executable], or else from the path saved in
/// Settings. The first time, it also asks whether to do so whenever AURA opens. Returns whether a
/// start was attempted and did not throw.
Future<bool> startHostDaemon(BuildContext context, WidgetRef ref, {String? executable}) async {
  final path = executable ?? await ref.read(hostdExecutablePathProvider.future);
  if (path == null || path.isEmpty) {
    if (context.mounted) {
      AuraSnackbar.show(
        context,
        message: context.l10n.hostSetExecutableFirst,
        kind: AuraSnackbarKind.error,
      );
    }
    return false;
  }
  final start = await ref.read(fileAccessStartProvider.future);
  if (!context.mounted) return false;
  if (start.withApp == null) {
    await _askStartWithApp(context, ref);
    if (!context.mounted) return false;
  }
  try {
    await ref.read(hostdSupervisorProvider).start(path);
    await ref.read(fileAccessStartProvider.notifier).setTurnedOff(false);
    await Future<void>.delayed(const Duration(milliseconds: 500));
    if (context.mounted) ref.invalidate(hostdStatusProvider);
    return true;
  } catch (error) {
    if (context.mounted) {
      AuraSnackbar.show(
        context,
        message: context.l10n.hostCouldNotStart(describeHostdError(error)),
        kind: AuraSnackbarKind.error,
      );
    }
    return false;
  }
}

/// Turns file access off, whoever started the daemon, until the person starts it again. False when
/// the daemon could not be asked to stop.
Future<bool> stopHostDaemon(BuildContext context, WidgetRef ref) async {
  final supervisor = ref.read(hostdSupervisorProvider);
  final start = ref.read(fileAccessStartProvider.notifier);
  final end = ref.read(fileAccessEndProvider.notifier);
  if (supervisor.isSpawnedHere || supervisor.state.phase == HostdSupervisorPhase.restarting) {
    // Also what cancels a restart after a crash.
    supervisor.stop();
  } else {
    try {
      await ref.read(hostdControlClientProvider).shutdown();
    } catch (error) {
      if (context.mounted) {
        AuraSnackbar.show(
          context,
          message: context.l10n.hostCouldNotStop(describeHostdError(error)),
          kind: AuraSnackbarKind.error,
        );
      }
      return false;
    }
    await end.turnedOff();
  }
  await start.setTurnedOff(true);
  await Future<void>.delayed(const Duration(milliseconds: 500));
  if (context.mounted) ref.invalidate(hostdStatusProvider);
  return true;
}

/// Goes back to the daemon that came with this app, and restarts file access with it when it is on.
Future<void> useBundledHostDaemon(BuildContext context, WidgetRef ref) async {
  final supervisor = ref.read(hostdSupervisorProvider);
  final client = ref.read(hostdControlClientProvider);
  final l10n = context.l10n;
  final running = ref.read(hostdStatusProvider).value?.reachable ?? false;
  await ref.read(hostdExecutablePathProvider.notifier).set('');
  final path = await ref.read(hostdExecutablePathProvider.future);
  if (path == null) return;
  try {
    if (running) {
      supervisor.isSpawnedHere ? supervisor.stop() : await client.shutdown();
      // The new one cannot take over the control file until the old one is gone.
      for (var i = 0; i < 20 && await _answers(client); i++) {
        await Future<void>.delayed(const Duration(milliseconds: 250));
      }
      await supervisor.start(path);
    }
    if (!context.mounted) return;
    ref.invalidate(hostdStatusProvider);
    AuraSnackbar.show(context, message: l10n.fileAccessUseBundledDone, kind: AuraSnackbarKind.success);
  } catch (error) {
    if (context.mounted) {
      AuraSnackbar.show(
        context,
        message: l10n.hostCouldNotStart(describeHostdError(error)),
        kind: AuraSnackbarKind.error,
      );
    }
  }
}

Future<bool> _answers(HostdControlClient client) async {
  try {
    await client.status();
    return true;
  } on Object {
    return false;
  }
}

/// How and when file access last ended, in words; null when it never has, as far as this app knows.
String? fileAccessEndText(BuildContext context, FileAccessEnd? end) {
  if (end == null) return null;
  final l10n = context.l10n;
  final when = DateFormat.MMMd(Localizations.localeOf(context).toString()).add_jm().format(end.at);
  return switch (end.kind) {
    FileAccessEndKind.turnedOff => l10n.fileAccessEndTurnedOff(when),
    FileAccessEndKind.closed => l10n.fileAccessEndClosed(when),
    FileAccessEndKind.crashed => l10n.fileAccessEndCrashed(when, end.exitCode ?? 0),
  };
}

/// The offer to go back to the daemon that came with this app, shown only when a saved path points
/// at another copy ([otherHostdPathProvider]).
class OtherHostdNotice extends ConsumerStatefulWidget {
  const OtherHostdNotice({super.key});

  @override
  ConsumerState<OtherHostdNotice> createState() => _OtherHostdNoticeState();
}

class _OtherHostdNoticeState extends ConsumerState<OtherHostdNotice> {
  bool _busy = false;

  @override
  Widget build(BuildContext context) {
    final other = ref.watch(otherHostdPathProvider);
    if (other == null) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Column(
      key: const Key('file-access-other-copy'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          l10n.fileAccessOtherCopy(other),
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.warning),
        ),
        TextButton(
          key: const Key('file-access-use-bundled'),
          onPressed: _busy
              ? null
              : () async {
                  setState(() => _busy = true);
                  await useBundledHostDaemon(context, ref);
                  if (mounted) setState(() => _busy = false);
                },
          child: Text(l10n.fileAccessUseBundled),
        ),
      ],
    );
  }
}

/// A centred message plus the one button that moves things forward. [grantMessage] is the
/// panel's own wording for the last step ("…to use Source Control"), shown only once the daemon
/// is running and paired.
class HostAccessNotice extends ConsumerStatefulWidget {
  const HostAccessNotice({
    super.key,
    required this.workspaceRoot,
    required this.grantMessage,
    this.background,
    this.textStyle,
  });

  final String workspaceRoot;
  final String grantMessage;
  final Color? background;
  final TextStyle? textStyle;

  @override
  ConsumerState<HostAccessNotice> createState() => _HostAccessNoticeState();
}

class _HostAccessNoticeState extends ConsumerState<HostAccessNotice> {
  bool _busy = false;

  Future<void> _run(Future<void> Function() action) async {
    setState(() => _busy = true);
    try {
      await action();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final step = hostAccessStepFor(ref.watch(hostdStatusProvider).value);
    final (message, label, icon) = switch (step) {
      HostAccessStep.start => (
        l10n.hostRequiredNotRunning,
        l10n.hostStart,
        Icons.play_arrow,
      ),
      HostAccessStep.pair => (
        l10n.hostRequiredNotPaired,
        l10n.hostPair,
        Icons.link,
      ),
      HostAccessStep.grant => (
        widget.grantMessage,
        l10n.explorerGrantAccess,
        Icons.key,
      ),
    };

    return Container(
      color: widget.background ?? palette.surface,
      child: Center(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(AuraSpacing.lg),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                message,
                textAlign: TextAlign.center,
                style:
                    widget.textStyle ?? TextStyle(color: palette.textSecondary),
              ),
              const SizedBox(height: AuraSpacing.md),
              AuraButton(
                label: label,
                icon: icon,
                loading: _busy,
                onPressed: () => _run(() async {
                  switch (step) {
                    case HostAccessStep.start:
                      await startHostDaemon(context, ref);
                    case HostAccessStep.pair:
                      await pairHostDaemon(context, ref);
                    case HostAccessStep.grant:
                      await grantWorkspaceAccess(
                        context,
                        ref,
                        widget.workspaceRoot,
                      );
                  }
                }),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
