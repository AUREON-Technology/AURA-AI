// Remote Control: "Connected desktops" with whether each is online (phone spec 6.6).
//
// Not built here, said plainly on the page: pairing by a key shown on the phone (the computer's own
// daemon has to redeem it), and auto-approve of file edits, which stays greyed.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class EngineerRemoteControlPage extends ConsumerStatefulWidget {
  const EngineerRemoteControlPage({super.key});

  @override
  ConsumerState<EngineerRemoteControlPage> createState() => _EngineerRemoteControlPageState();
}

class _EngineerRemoteControlPageState extends ConsumerState<EngineerRemoteControlPage> {
  Future<void> _disconnect(PairedComputer computer) async {
    final l10n = context.l10n;
    final name = computer.name ?? l10n.engineerRcUnnamed;
    final ok = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: Text(l10n.engineerRcDisconnectTitle(name)),
        content: Text(l10n.engineerRcDisconnectBody),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialogContext).pop(false), child: Text(l10n.cancel)),
          TextButton(
            key: const Key('confirm-disconnect'),
            onPressed: () => Navigator.of(dialogContext).pop(true),
            child: Text(l10n.engineerRcDisconnect),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await ref.read(hostDevicesRepositoryProvider).disconnect(computer.deviceId);
      ref.invalidate(pairedComputersProvider);
      if (mounted) AuraSnackbar.show(context, message: l10n.engineerRcDisconnected, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(pairedComputersProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.engineerRcTitle)),
      body: RefreshIndicator(
        onRefresh: () async => ref.refresh(pairedComputersProvider.future),
        child: async.when(
          loading: () => const Center(child: CircularProgressIndicator()),
          error: (e, _) => AuraFailureView(
            failure: AuraFailure.from(e),
            onRetry: () => ref.invalidate(pairedComputersProvider),
          ),
          data: (result) => ListView(
            key: const Key('engineer-remote-control'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: [
              Text(l10n.engineerRcDesktops, style: Theme.of(context).textTheme.titleMedium),
              const SizedBox(height: AuraSpacing.sm),
              if (!result.supported)
                Text(l10n.engineerRcOldServer, key: const Key('rc-old-server'))
              else if (result.computers.isEmpty) ...[
                Text(l10n.engineerRcNone, key: const Key('rc-none'), style: Theme.of(context).textTheme.titleSmall),
                const SizedBox(height: AuraSpacing.xs),
                Text(l10n.engineerRcNoneMessage, style: TextStyle(color: palette.textSecondary)),
              ] else
                for (final computer in result.computers) ...[
                  _ComputerCard(computer: computer, onDisconnect: () => _disconnect(computer)),
                  const SizedBox(height: AuraSpacing.sm),
                ],
              const SizedBox(height: AuraSpacing.md),
              Text(l10n.engineerRcCommandsAlwaysAsk, style: TextStyle(color: palette.textSecondary)),
              const SizedBox(height: AuraSpacing.sm),
              // Designed, not built: shown, and plainly not usable.
              AuraUnavailable(
                label: l10n.engineerRcAutoApprove,
                child: Text(l10n.engineerRcAutoApprove, style: TextStyle(color: palette.textPrimary)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class _ComputerCard extends StatelessWidget {
  const _ComputerCard({required this.computer, required this.onDisconnect});

  final PairedComputer computer;
  final VoidCallback onDisconnect;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final seen = computer.lastSeen;
    final status = computer.online
        ? l10n.engineerRcOnline
        : seen == null
            ? l10n.engineerRcOffline
            : '${l10n.engineerRcOffline} · ${l10n.engineerRcLastSeen(DateFormat.MMMd().add_jm().format(seen))}';
    final remote = computer.remoteControl;
    return AuraCard(
      key: Key('computer-${computer.deviceId}'),
      child: Row(
        children: [
          // The word carries the state; the dot only repeats it.
          Icon(Icons.circle, size: 10, color: computer.online ? palette.success : palette.textDisabled),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(computer.name ?? l10n.engineerRcUnnamed, style: Theme.of(context).textTheme.titleSmall),
                Text(status, key: Key('status-${computer.deviceId}'), style: TextStyle(color: palette.textSecondary)),
                if (computer.online && remote != null)
                  Text(
                    remote ? l10n.engineerRcRemoteOn : l10n.engineerRcRemoteOff,
                    style: TextStyle(fontSize: 12, color: remote ? palette.success : palette.warning),
                  ),
              ],
            ),
          ),
          TextButton(
            key: Key('disconnect-${computer.deviceId}'),
            onPressed: onDisconnect,
            child: Text(l10n.engineerRcDisconnect),
          ),
        ],
      ),
    );
  }
}
