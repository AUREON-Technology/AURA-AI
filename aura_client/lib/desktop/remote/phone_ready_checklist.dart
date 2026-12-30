/// What a phone needs before it can start a session on this computer, in one place: file access,
/// control from the phone, and a shared folder. Shown in Settings > Remote Control and in the
/// pairing dialog, so that a phone never looks ready before the computer is.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/file_access.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/hostd/hostd_supervisor.dart';
import 'package:aura_client/desktop/explorer/explorer_access.dart';
import 'package:aura_client/desktop/host/host_access.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/engineering/presentation/hostd_pairing_flow.dart';
import 'package:aura_client/features/engineering/presentation/remote_control_toggle.dart';
import 'package:aura_client/l10n/l10n.dart';

class PhoneReadyChecklist extends ConsumerStatefulWidget {
  const PhoneReadyChecklist({super.key});

  @override
  ConsumerState<PhoneReadyChecklist> createState() => _PhoneReadyChecklistState();
}

class _PhoneReadyChecklistState extends ConsumerState<PhoneReadyChecklist> {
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
    // Until the first poll answers, "off" would be a guess.
    final status = ref.watch(hostdStatusProvider).value;
    if (status == null) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final otherServer = status.pairedToDifferentServer(ref.watch(backendUrlProvider));
    final needsPairing = status.reachable && (!status.authenticated || status.needsRepair || otherServer);
    // Null is a daemon too old to say; it is not known to be disconnected.
    final accessOn = status.reachable && !needsPairing && status.backendConnected != false;
    final done = accessOn && status.remoteControl && status.roots.isNotEmpty;

    return Column(
      key: const Key('phone-ready-checklist'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          done ? l10n.phoneReadyDone : l10n.phoneReadyIntro,
          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
        ),
        const SizedBox(height: AuraSpacing.sm),
        _accessRow(status, on: accessOn, needsPairing: needsPairing, otherServer: otherServer),
        // Under the row's words, not under its mark.
        const Padding(padding: EdgeInsetsDirectional.only(start: 26), child: OtherHostdNotice()),
        const SizedBox(height: AuraSpacing.sm),
        if (status.reachable)
          _Row(
            key: const Key('phone-ready-control'),
            done: status.remoteControl,
            child: HostdRemoteControlToggle(enabled: status.remoteControl),
          )
        else
          _Row(
            key: const Key('phone-ready-control'),
            done: false,
            child: _Words(title: l10n.hostdRemoteControlTitle, detail: l10n.fileAccessOff),
          ),
        const SizedBox(height: AuraSpacing.sm),
        _folderRow(status, canShare: status.reachable && !needsPairing),
      ],
    );
  }

  Widget _accessRow(
    HostdStatusSnapshot status, {
    required bool on,
    required bool needsPairing,
    required bool otherServer,
  }) {
    final l10n = context.l10n;
    final supervisor = ref.watch(hostdSupervisorProvider);
    final state = ref.watch(hostdSupervisorStateProvider).value ?? supervisor.state;
    final restarting = !status.reachable && state.phase == HostdSupervisorPhase.restarting;
    final ended = fileAccessEndText(context, ref.watch(fileAccessEndProvider).value);
    final detail = restarting
        ? l10n.hostStatusRestarting(state.nextRestartIn?.inSeconds ?? 0)
        : !status.reachable
            ? [l10n.fileAccessOff, ?ended].join('. ')
            : status.needsRepair
                ? l10n.hostStatusRepairRequired
                : otherServer
                    ? l10n.hostStatusRunningOtherServer
                    : !status.authenticated
                        ? l10n.hostStatusRunningNotPaired
                        : !on
                            ? l10n.hostStatusReconnecting
                            : ref.watch(fileAccessStartProvider).value?.withApp == true
                                ? l10n.fileAccessOnWithApp
                                : l10n.fileAccessOn;
    return _Row(
      key: const Key('phone-ready-access'),
      done: on,
      trailing: !status.reachable
          ? AuraButton(
              key: const Key('phone-ready-start'),
              label: l10n.hostStart,
              loading: _busy,
              onPressed: () => _run(() => startHostDaemon(context, ref)),
            )
          : needsPairing
              ? AuraButton(
                  key: const Key('phone-ready-pair'),
                  label: status.authenticated ? l10n.hostRepair : l10n.hostPair,
                  loading: _busy,
                  onPressed: () => _run(() => pairHostDaemon(context, ref)),
                )
              : TextButton(
                  key: const Key('phone-ready-stop'),
                  onPressed: _busy ? null : () => _run(() => stopHostDaemon(context, ref)),
                  child: Text(l10n.hostStop),
                ),
      child: _Words(title: l10n.fileAccessTitle, detail: detail),
    );
  }

  Widget _folderRow(HostdStatusSnapshot status, {required bool canShare}) {
    final l10n = context.l10n;
    final roots = status.roots;
    final open = ref.watch(workspaceNotifierProvider.select((w) => w.activeWorkspace?.rootPath));
    return _Row(
      key: const Key('phone-ready-folder'),
      done: roots.isNotEmpty,
      trailing: roots.isEmpty && canShare && open != null
          ? AuraButton(
              key: const Key('phone-ready-share'),
              label: l10n.explorerGrantAccess,
              variant: AuraButtonVariant.secondary,
              loading: _busy,
              onPressed: () => _run(() => grantWorkspaceAccess(
                    context,
                    ref,
                    open,
                    onGranted: () => ref.invalidate(hostdStatusProvider),
                  )),
            )
          : null,
      child: _Words(
        title: l10n.phoneReadyFolder,
        // A daemon that is off lists none; that says nothing about what is shared.
        detail: !status.reachable
            ? '–'
            : roots.isEmpty
                ? (open == null ? l10n.phoneReadyOpenFolder : l10n.engineerComputerNoFolder)
                : roots.length == 1
                    ? roots.single.path
                    : l10n.phoneReadyFolderMore(roots.first.path, roots.length - 1),
        detailIsPath: roots.length == 1,
      ),
    );
  }
}

class _Row extends StatelessWidget {
  const _Row({super.key, required this.done, required this.child, this.trailing});

  final bool done;
  final Widget child;
  final Widget? trailing;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 2),
          // A shape as well as a colour says which ones are done.
          child: Icon(
            done ? Icons.check_circle : Icons.radio_button_unchecked,
            size: 18,
            color: done ? palette.success : palette.warning,
          ),
        ),
        const SizedBox(width: AuraSpacing.sm),
        Expanded(child: child),
        if (trailing case final action?) ...[const SizedBox(width: AuraSpacing.sm), action],
      ],
    );
  }
}

class _Words extends StatelessWidget {
  const _Words({required this.title, required this.detail, this.detailIsPath = false});

  final String title;
  final String detail;
  final bool detailIsPath;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(title, style: text.titleSmall),
        Text(
          detail,
          // A path reads left to right whatever the app language.
          textDirection: detailIsPath ? TextDirection.ltr : null,
          style: text.bodySmall?.copyWith(color: AuraPalette.of(context).textSecondary),
        ),
      ],
    );
  }
}

/// "Start file access when AURA opens", with what closing AURA does and does not do.
class FileAccessWithAppSwitch extends ConsumerWidget {
  const FileAccessWithAppSwitch({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final start = ref.watch(fileAccessStartProvider).value;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Expanded(child: Text(l10n.fileAccessWithAppTitle, style: text.titleSmall)),
            Switch(
              key: const Key('file-access-with-app'),
              value: start?.withApp ?? false,
              onChanged: start == null
                  ? null
                  : (value) => ref.read(fileAccessStartProvider.notifier).setWithApp(value),
            ),
          ],
        ),
        Text(
          l10n.fileAccessWithAppNote,
          style: text.bodySmall?.copyWith(color: AuraPalette.of(context).textSecondary),
        ),
      ],
    );
  }
}
