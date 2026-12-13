// Remote Control: "Connected desktops" with whether each is online (phone spec 6.6).
//
// Each desktop is a card with a monitor tile and an outlined Disconnect. Pairing is a card on the page:
// it makes a one-time key on request and shows it left to right with Copy. Under APPROVALS, commands
// always ask (a fixed switch) and auto-approve of file edits is shown off and "Not available yet".
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';

import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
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

  /// Whether the pairing card is showing a key: off until the person asks for one, since each key
  /// is a one-time grant the server counts.
  bool _pairing = false;

  void _pair() => setState(() => _pairing = true);

  void _closePairing() {
    setState(() => _pairing = false);
    ref.invalidate(pairedComputersProvider);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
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
          loading: () => const AuraSkeletonList(key: Key('rc-loading'), rows: 3),
          error: (e, _) => AuraFailureView(
            failure: AuraFailure.from(e),
            onRetry: () => ref.invalidate(pairedComputersProvider),
          ),
          data: (result) => ListView(
            key: const Key('engineer-remote-control'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: [
              if (!result.supported)
                Text(l10n.engineerRcOldServer, key: const Key('rc-old-server'), style: text.bodyMedium)
              else if (result.computers.isEmpty)
                AuraEmptyState(
                  key: const Key('rc-none'),
                  icon: Icons.desktop_windows_outlined,
                  title: l10n.engineerRcNone,
                  message: l10n.engineerRcNoneMessage,
                )
              else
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
                    style: text.bodyMedium?.copyWith(color: palette.warning),
                  ),
                ),
              if (result.supported) ...[
                const SizedBox(height: AuraSpacing.sm),
                _PairCard(
                  showing: _pairing,
                  pollInterval: widget.pairPollInterval,
                  onStart: _pair,
                  onClose: _closePairing,
                ),
              ],
              const SizedBox(height: AuraSpacing.xl),
              _Overline(l10n.codeApprovalsSection),
              const SizedBox(height: AuraSpacing.sm),
              AuraCard(
                key: const Key('rc-approvals'),
                padding: EdgeInsets.zero,
                child: Column(
                  children: [
                    // Commands always ask: the server holds every command for a yes. Shown on and fixed.
                    _SwitchRow(
                      key: const Key('rc-commands-ask'),
                      title: l10n.codeAskBeforeCommands,
                      subtitle: l10n.engineerRcCommandsAlwaysAsk,
                      value: true,
                    ),
                    Divider(height: 1, color: palette.border),
                    // Designed, not built: shown, plainly not usable, and saying so in words.
                    AuraUnavailable(
                      label: l10n.engineerRcAutoApprove,
                      child: _SwitchRow(
                        key: const Key('rc-auto-approve'),
                        title: l10n.engineerRcAutoApprove,
                        subtitle: l10n.codeAutoApproveBody,
                        value: false,
                      ),
                    ),
                    Padding(
                      padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.md),
                      child: Align(
                        alignment: AlignmentDirectional.centerStart,
                        child: Text(
                          l10n.ideNotAvailableYet,
                          key: const Key('rc-auto-approve-unavailable'),
                          style: text.bodySmall?.copyWith(color: palette.textSecondary),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// A small uppercase section label (APPROVALS).
class _Overline extends StatelessWidget {
  const _Overline(this.label);

  final String label;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsetsDirectional.only(start: AuraSpacing.xs),
        child: Text(
          label.toUpperCase(),
          style: Theme.of(context).textTheme.labelSmall?.copyWith(
                color: AuraPalette.of(context).textSecondary,
                letterSpacing: 1.0,
                fontWeight: FontWeight.w600,
              ),
        ),
      );
}

/// A title, a line under it and a switch that cannot be changed here.
class _SwitchRow extends StatelessWidget {
  const _SwitchRow({super.key, required this.title, required this.subtitle, required this.value});

  final String title;
  final String subtitle;
  final bool value;

  @override
  Widget build(BuildContext context) {
    final text = Theme.of(context).textTheme;
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(title, style: text.titleSmall),
                const SizedBox(height: 2),
                Text(subtitle, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
              ],
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Switch(value: value, onChanged: null),
        ],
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
    final text = Theme.of(context).textTheme;
    final seen = computer.lastSeen;
    final status = computer.online
        ? l10n.engineerRcOnline
        : seen == null
            ? l10n.engineerRcOffline
            : '${l10n.engineerRcOffline} · ${l10n.engineerRcLastSeen(DateFormat.MMMd().add_jm().format(seen))}';
    final remote = computer.remoteControl;
    final small = text.bodySmall;
    return AuraCard(
      key: Key('computer-${computer.linkId}'),
      padding: const EdgeInsets.all(AuraSpacing.md),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            key: Key('computer-tile-${computer.linkId}'),
            width: 40,
            height: 40,
            decoration: BoxDecoration(
              color: palette.surfaceVariant,
              borderRadius: BorderRadius.circular(AuraRadius.md),
            ),
            child: Icon(Icons.desktop_windows_outlined, size: 20, color: palette.brandOnSurfaceText),
          ),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(computer.name ?? l10n.engineerRcUnnamed, style: text.titleSmall),
                const SizedBox(height: 2),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    // The word carries the state; the dot only repeats it.
                    Padding(
                      padding: const EdgeInsetsDirectional.only(top: 5, end: AuraSpacing.xs),
                      child: Icon(Icons.circle, size: 7, color: computer.online && !computer.idle ? palette.success : palette.textDisabled),
                    ),
                    Expanded(
                      child: Text(
                        computer.idle ? l10n.engineerRcIdle : status,
                        key: Key('status-${computer.linkId}'),
                        style: small?.copyWith(color: computer.online && !computer.idle ? palette.success : palette.textSecondary),
                      ),
                    ),
                  ],
                ),
                if (computer.online && remote != null)
                  Text(
                    remote ? l10n.engineerRcRemoteOn : l10n.engineerRcRemoteOff,
                    style: small?.copyWith(color: remote ? palette.textSecondary : palette.warning),
                  ),
                if (computer.idle)
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: TextButton(
                      key: Key('reconnect-${computer.linkId}'),
                      style: TextButton.styleFrom(padding: EdgeInsets.zero, visualDensity: VisualDensity.compact),
                      onPressed: onReconnect,
                      child: Text(l10n.engineerRcReconnect),
                    ),
                  ),
              ],
            ),
          ),
          const SizedBox(width: AuraSpacing.sm),
          OutlinedButton(
            key: Key('disconnect-${computer.linkId}'),
            style: OutlinedButton.styleFrom(
              foregroundColor: palette.textPrimary,
              side: BorderSide(color: palette.border),
              shape: const StadiumBorder(),
              visualDensity: VisualDensity.compact,
            ),
            onPressed: onDisconnect,
            child: Text(l10n.engineerRcDisconnect),
          ),
        ],
      ),
    );
  }
}

/// "Pair a new desktop": a card on the page, not a dialog. Asks for a one-time key only when the
/// person taps, shows it left to right (it is typed at a computer, whatever the app language) with a
/// Copy button, asks the server every few seconds whether a computer has typed it, and says so in
/// words when it has or the key ran out.
class _PairCard extends StatelessWidget {
  const _PairCard({required this.showing, required this.pollInterval, required this.onStart, required this.onClose});

  final bool showing;
  final Duration pollInterval;
  final VoidCallback onStart;
  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;
    final palette = AuraPalette.of(context);
    return AuraCard(
      key: const Key('pair-card'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.codePairNewDesktop, style: text.titleSmall),
          const SizedBox(height: AuraSpacing.xs),
          if (!showing) ...[
            Text(l10n.engineerRcKeyHelp, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
            const SizedBox(height: AuraSpacing.md),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: OutlinedButton.icon(
                key: const Key('pair-desktop'),
                onPressed: onStart,
                icon: const Icon(Icons.add_link),
                label: Text(l10n.codeGetPairCode),
              ),
            ),
          ] else
            _PairKey(pollInterval: pollInterval, onClose: onClose),
        ],
      ),
    );
  }
}

class _PairKey extends ConsumerStatefulWidget {
  const _PairKey({required this.pollInterval, required this.onClose});

  final Duration pollInterval;
  final VoidCallback onClose;

  @override
  ConsumerState<_PairKey> createState() => _PairKeyState();
}

class _PairKeyState extends ConsumerState<_PairKey> {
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
      if (progress.state == PairingState.linked) ref.invalidate(pairedComputersProvider);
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
    final text = Theme.of(context).textTheme;
    final key = _key;
    final state = _progress?.state;
    final secondary = text.bodySmall?.copyWith(color: palette.textSecondary);
    final close = TextButton(key: const Key('pair-close'), onPressed: widget.onClose, child: Text(l10n.cancel));
    final List<Widget> children;
    if (_failed) {
      children = [
        Text(l10n.engineerRcKeyFailed, key: const Key('pair-failed'), style: text.bodyMedium),
        Wrap(children: [TextButton(key: const Key('pair-new-key'), onPressed: _make, child: Text(l10n.engineerRcKeyNew)), close]),
      ];
    } else if (key == null) {
      children = const [
        Padding(padding: EdgeInsets.symmetric(vertical: AuraSpacing.sm), child: AuraSkeleton(key: Key('pair-loading'), height: 56)),
      ];
    } else if (state == PairingState.linked) {
      children = [
        Text(
          l10n.engineerRcKeyLinked(_progress?.desktopName ?? l10n.engineerRcUnnamed),
          key: const Key('pair-linked'),
          style: text.bodyMedium?.copyWith(color: palette.success, fontWeight: FontWeight.w600),
        ),
        Align(alignment: AlignmentDirectional.centerEnd, child: TextButton(key: const Key('pair-done'), onPressed: widget.onClose, child: Text(l10n.commonDone))),
      ];
    } else if (state == PairingState.expired) {
      children = [
        Text(l10n.engineerRcKeyExpired, key: const Key('pair-expired'), style: text.bodyMedium?.copyWith(color: palette.warning)),
        Wrap(children: [TextButton(key: const Key('pair-new-key'), onPressed: _make, child: Text(l10n.engineerRcKeyNew)), close]),
      ];
    } else {
      final shown = _shown(key.key);
      children = [
        Text(l10n.engineerRcKeyHelp, style: secondary),
        const SizedBox(height: AuraSpacing.md),
        Container(
          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, AuraSpacing.sm, AuraSpacing.xs, AuraSpacing.sm),
          decoration: BoxDecoration(
            color: palette.background,
            borderRadius: BorderRadius.circular(AuraRadius.md),
            border: Border.all(color: palette.border),
          ),
          child: Row(
            children: [
              Expanded(
                // A key is typed at a computer, character by character: always left to right.
                child: LtrContent(
                  key: const Key('pair-key-ltr'),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    alignment: Alignment.centerLeft,
                    child: SelectableText(
                      shown,
                      key: const Key('pair-key'),
                      style: AuraTypography.code(palette, fontSize: 26).copyWith(fontWeight: FontWeight.w600, letterSpacing: 2),
                    ),
                  ),
                ),
              ),
              IconButton(
                key: const Key('pair-copy'),
                tooltip: l10n.codeCopyPairCode,
                icon: Icon(Icons.copy_outlined, size: 20, color: palette.textSecondary),
                onPressed: () {
                  unawaited(Clipboard.setData(ClipboardData(text: shown)));
                  AuraSnackbar.show(context, message: l10n.commonCopied, kind: AuraSnackbarKind.success);
                },
              ),
            ],
          ),
        ),
        const SizedBox(height: AuraSpacing.sm),
        Text(l10n.engineerRcKeyExpires, style: secondary),
        Align(alignment: AlignmentDirectional.centerEnd, child: close),
      ];
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: children);
  }
}
