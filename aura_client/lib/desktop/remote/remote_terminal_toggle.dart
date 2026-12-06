/// IDE Settings > Remote Control: "Allow terminal commands from phone" and the greyed
/// "Require approval for each action" (decision D2, spec 2026-12-04 O8).
///
/// The terminal switch talks to the local daemon's control server, never to the backend, so a
/// phone cannot turn it on; the daemon enforces it on every command from a paired phone. It is
/// off by default and turning it on asks first. "Require approval for each action" is shown
/// unavailable with its reason: what it adds, now that the phone no longer auto-approves, is the
/// owner's open decision OD1. There is no auto-approve anywhere here.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_error_messages.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/l10n/l10n.dart';

class HostdRemoteTerminalToggle extends ConsumerStatefulWidget {
  const HostdRemoteTerminalToggle({super.key, required this.enabled});

  /// What the daemon's `/status` last reported.
  final bool enabled;

  @override
  ConsumerState<HostdRemoteTerminalToggle> createState() => _State();
}

class _State extends ConsumerState<HostdRemoteTerminalToggle> {
  bool _busy = false;
  bool? _answered;

  @override
  void didUpdateWidget(HostdRemoteTerminalToggle oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.enabled != widget.enabled) _answered = null;
  }

  Future<bool> _confirmEnable() async {
    final l10n = context.l10n;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.ideRemoteTerminalConfirmTitle,
      child: Text(l10n.ideRemoteTerminalConfirmBody),
      confirmLabel: l10n.hostdRemoteControlConfirmAllow,
      cancelLabel: l10n.cancel,
      onConfirm: () => Navigator.of(context).pop(true),
    );
    return confirmed == true;
  }

  Future<void> _set(bool enabled) async {
    if (enabled && !await _confirmEnable()) return;
    if (!mounted) return;
    setState(() => _busy = true);
    try {
      final now = await ref.read(hostdControlClientProvider).setRemoteTerminal(enabled);
      if (!mounted) return;
      setState(() => _answered = now);
      ref.invalidate(hostdStatusProvider);
    } catch (error) {
      if (mounted) {
        AuraSnackbar.show(
          context,
          message: context.l10n.ideRemoteTerminalFailed(describeHostdError(error)),
          kind: AuraSnackbarKind.error,
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final value = _answered ?? widget.enabled;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Expanded(
              child: Text(
                l10n.ideRemoteTerminalTitle,
                style: Theme.of(context).textTheme.titleSmall,
              ),
            ),
            Switch(
              key: const Key('remote-terminal-switch'),
              value: value,
              onChanged: _busy ? null : _set,
            ),
          ],
        ),
        Text(
          l10n.ideRemoteTerminalExplanation,
          style: TextStyle(fontSize: 12, color: palette.textSecondary),
        ),
      ],
    );
  }
}

/// "Require approval for each action": present so the contract is visible, but unavailable until
/// the owner decides what it does (OD1). A greyed row with its reason, never an inert live switch.
class RemoteApprovalEachRow extends StatelessWidget {
  const RemoteApprovalEachRow({super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Opacity(
      opacity: 0.6,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  l10n.ideRemoteApprovalEachTitle,
                  style: Theme.of(context).textTheme.titleSmall,
                ),
              ),
              const Switch(
                key: Key('remote-approval-each-switch'),
                value: false,
                onChanged: null,
              ),
            ],
          ),
          Text(
            l10n.ideRemoteApprovalEachUnavailable,
            style: TextStyle(fontSize: 12, color: palette.textSecondary),
          ),
        ],
      ),
    );
  }
}
