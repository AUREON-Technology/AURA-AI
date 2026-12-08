// Remote Control: "Connected desktops" with whether each is online (phone spec 6.6).
//
// Not built here, said plainly on the page: pairing by a key shown on the phone (the computer's own
// daemon has to redeem it), and auto-approve of file edits, which stays greyed.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/ai/engineer/host_status_client.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/features/engineering/data/host_devices_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class EngineerRemoteControlPage extends ConsumerStatefulWidget {
  const EngineerRemoteControlPage({super.key, this.pairPollInterval = const Duration(seconds: 3)});

  /// How often the key dialog asks whether the computer has typed it. A parameter for tests.
  final Duration pairPollInterval;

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
      await ref.read(hostDevicesRepositoryProvider).disconnect(computer.linkId);
      ref.invalidate(pairedComputersProvider);
      if (mounted) AuraSnackbar.show(context, message: l10n.engineerRcDisconnected, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    }
  }

  Future<void> _reconnect(PairedComputer computer) async {
    try {
      await ref.read(hostDevicesRepositoryProvider).reconnect(computer.linkId);
      ref.invalidate(pairedComputersProvider);
    } catch (e) {
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    }
  }

  Future<void> _pair() async {
    await showDialog<void>(
      context: context,
      builder: (_) => _PairKeyDialog(pollInterval: widget.pairPollInterval),
    );
    ref.invalidate(pairedComputersProvider);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(pairedComputersProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        title: Text(l10n.engineerRcTitle),
        actions: [AuraRefreshAction(onRefresh: () => ref.refresh(pairedComputersProvider.future))],
      ),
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
                  _ComputerCard(
                    computer: computer,
                    onDisconnect: () => _disconnect(computer),
                    onReconnect: () => _reconnect(computer),
                  ),
                  const SizedBox(height: AuraSpacing.sm),
                ],
              // `GET /host/status`: a daemon that holds a connection but did not answer. Unknown (loading,
              // failed, nothing connected) shows nothing rather than a guess.
              if (ref.watch(hostStatusProvider).value?.connectedButSilent ?? false)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.xs),
                  child: Text(
                    l10n.engineerRcSilent,
                    key: const Key('rc-silent'),
                    style: TextStyle(color: palette.warning),
                  ),
                ),
              if (result.supported) ...[
                const SizedBox(height: AuraSpacing.md),
                OutlinedButton.icon(
                  key: const Key('pair-desktop'),
                  onPressed: _pair,
                  icon: const Icon(Icons.add_link),
                  label: Text(l10n.engineerRcPair),
                ),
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
  const _ComputerCard({required this.computer, required this.onDisconnect, required this.onReconnect});

  final PairedComputer computer;
  final VoidCallback onDisconnect;
  final VoidCallback onReconnect;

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
      key: Key('computer-${computer.linkId}'),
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
                Text(computer.idle ? l10n.engineerRcIdle : status, key: Key('status-${computer.linkId}'), style: TextStyle(color: palette.textSecondary)),
                if (computer.online && remote != null)
                  Text(
                    remote ? l10n.engineerRcRemoteOn : l10n.engineerRcRemoteOff,
                    style: TextStyle(fontSize: 12, color: remote ? palette.success : palette.warning),
                  ),
              ],
            ),
          ),
          if (computer.idle)
            TextButton(
              key: Key('reconnect-${computer.linkId}'),
              onPressed: onReconnect,
              child: Text(l10n.engineerRcReconnect),
            ),
          TextButton(
            key: Key('disconnect-${computer.linkId}'),
            onPressed: onDisconnect,
            child: Text(l10n.engineerRcDisconnect),
          ),
        ],
      ),
    );
  }
}

/// Shows a one-time key, asks the server every few seconds whether a computer has typed it, and
/// says so in words when it has or the key ran out.
class _PairKeyDialog extends ConsumerStatefulWidget {
  const _PairKeyDialog({required this.pollInterval});

  final Duration pollInterval;

  @override
  ConsumerState<_PairKeyDialog> createState() => _PairKeyDialogState();
}

class _PairKeyDialogState extends ConsumerState<_PairKeyDialog> {
  PairingKey? _key;
  PairingProgress? _progress;
  bool _failed = false;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    unawaited(_make());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _make() async {
    _timer?.cancel();
    setState(() {
      _key = null;
      _progress = null;
      _failed = false;
    });
    try {
      final key = await ref.read(hostDevicesRepositoryProvider).createKey();
      if (!mounted) return;
      setState(() => _key = key);
      _timer = Timer.periodic(widget.pollInterval, (_) => unawaited(_poll(key)));
    } catch (_) {
      if (mounted) setState(() => _failed = true);
    }
  }

  Future<void> _poll(PairingKey key) async {
    try {
      final progress = await ref.read(hostDevicesRepositoryProvider).pairingProgress(key.pairingId);
      if (!mounted) return;
      if (progress.state != PairingState.pending) _timer?.cancel();
      setState(() => _progress = progress);
    } catch (_) {
      // A missed poll is retried on the next tick.
    }
  }

  /// `XXXX-XXXX-XXXX`: the twelve characters in groups of four, easier to read aloud and type.
  static String _shown(String key) {
    final plain = key.replaceAll('-', '');
    return plain.length == 12
        ? '${plain.substring(0, 4)}-${plain.substring(4, 8)}-${plain.substring(8)}'
        : key;
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final key = _key;
    final state = _progress?.state;
    return AlertDialog(
      title: Text(l10n.engineerRcPair),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (_failed)
            Text(l10n.engineerRcKeyFailed, key: const Key('pair-failed'))
          else if (key == null)
            const Center(child: CircularProgressIndicator())
          else if (state == PairingState.linked)
            Text(
              l10n.engineerRcKeyLinked(_progress?.desktopName ?? l10n.engineerRcUnnamed),
              key: const Key('pair-linked'),
              style: TextStyle(color: palette.success, fontWeight: FontWeight.w600),
            )
          else if (state == PairingState.expired)
            Text(l10n.engineerRcKeyExpired, key: const Key('pair-expired'), style: TextStyle(color: palette.warning))
          else ...[
            Text(l10n.engineerRcKeyHelp),
            const SizedBox(height: AuraSpacing.md),
            Center(
              child: SelectableText(
                _shown(key.key),
                key: const Key('pair-key'),
                style: AuraTypography.code(palette, fontSize: 32),
              ),
            ),
            const SizedBox(height: AuraSpacing.sm),
            Text(l10n.engineerRcKeyExpires, style: TextStyle(color: palette.textSecondary)),
          ],
        ],
      ),
      actions: [
        if (_failed || state == PairingState.expired)
          TextButton(key: const Key('pair-new-key'), onPressed: _make, child: Text(l10n.engineerRcKeyNew)),
        TextButton(onPressed: () => Navigator.of(context).pop(), child: Text(l10n.cancel)),
      ],
    );
  }
}
