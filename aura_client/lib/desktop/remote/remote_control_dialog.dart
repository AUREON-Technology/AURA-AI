/// Remote Control: pair a phone with this IDE by typing the key the phone shows.
library;

import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/desktop/remote/phone_ready_checklist.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/l10n/l10n.dart';

Future<void> showRemoteControlDialog(BuildContext context) => showDialog<void>(
  context: context,
  builder: (_) => const RemoteControlDialog(),
);

/// How long the phone may stay silent before the link goes idle (`null` = never).
const List<int?> _idleChoices = [null, 15, 30, 60, 120];

String _platformName() =>
    Platform.isWindows ? 'windows' : (Platform.isMacOS ? 'macos' : 'linux');

/// IDE-15: what to tell the person when a Remote Control request fails. Every failure used to read
/// "Could not reach AURA", which sent people to check a network that was fine. The server's answers
/// (`aura_core/api/remote_control.py`) are told apart here: no answer at all, signed out (401), not
/// allowed (403), a link that is gone or a deployment without the feature (404), the computer's
/// remote-control switch or the device limit (409), too many tries (429), and anything else.
/// [pairing] is true for the key's own request, the only one where 400 and 429 are about the key.
String remoteControlFailureText(Object error, AppLocalizations l10n, {bool pairing = false}) {
  if (error is! AuraApiError) return l10n.ideRemoteError;
  final status = error.statusCode;
  if (status == null) return error.error == 'unreachable' ? l10n.ideRemoteFailed : l10n.ideRemoteError;
  return switch (status) {
    400 when pairing => l10n.ideRemoteKeyInvalid,
    401 => l10n.ideRemoteSignedOut,
    403 => l10n.ideRemoteForbidden,
    // A route's own 404 names the link it looked for; one without it means the deployment has no
    // Remote Control at all.
    404 => error.details.containsKey('link_id') ? l10n.ideRemoteLinkGone : l10n.ideRemoteUnavailable,
    409 when error.error == 'remote_control_disabled' => l10n.hostdCodeRemoteControlDisabled,
    409 when error.details['reason'] == 'too_many_links' => l10n.ideRemoteTooManyLinks,
    429 => pairing ? l10n.ideRemoteTooMany : l10n.coreApiErrorRateLimited,
    _ => l10n.ideRemoteError,
  };
}

class RemoteControlDialog extends ConsumerStatefulWidget {
  const RemoteControlDialog({super.key});

  @override
  ConsumerState<RemoteControlDialog> createState() =>
      _RemoteControlDialogState();
}

class _RemoteControlDialogState extends ConsumerState<RemoteControlDialog> {
  final _controller = TextEditingController();
  bool _busy = false;
  String? _error;
  bool _justPaired = false;

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  Future<void> _pair() async {
    final l10n = context.l10n;
    setState(() {
      _busy = true;
      _error = null;
      _justPaired = false;
    });
    try {
      await ref
          .read(remoteControlClientProvider)
          .accept(
            key: _controller.text,
            deviceName: Platform.localHostname,
            platform: _platformName(),
          );
      ref.invalidate(linkedPhonesProvider);
      if (!mounted) return;
      _controller.clear();
      setState(() => _justPaired = true);
    } on Object catch (e) {
      if (mounted) setState(() => _error = remoteControlFailureText(e, l10n, pairing: true));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _setIdle(LinkedPhone phone, int? minutes) async {
    try {
      await ref
          .read(remoteControlClientProvider)
          .setIdleTimeout(phone.linkId, minutes);
    } on Object catch (e) {
      if (mounted) setState(() => _error = remoteControlFailureText(e, context.l10n));
    }
    ref.invalidate(linkedPhonesProvider);
  }

  /// Unlinking cannot be undone from here (the phone needs a new key), so it asks first (IDE-15).
  Future<void> _unlink(LinkedPhone phone) async {
    final l10n = context.l10n;
    final name = phone.phoneName ?? l10n.ideRemoteUnnamedPhone;
    final confirmed = await AuraDialog.show<bool>(
      context: context,
      title: l10n.ideRemoteUnlinkTitle(name),
      child: Text(l10n.ideRemoteUnlinkBody(name)),
      confirmLabel: l10n.ideRemoteUnlink,
      cancelLabel: l10n.cancel,
      confirmDestructive: true,
      onConfirm: () => Navigator.of(context).pop(true),
    );
    if (confirmed != true || !mounted) return;
    setState(() => _error = null);
    try {
      await ref.read(remoteControlClientProvider).unlink(phone.linkId);
    } on Object catch (e) {
      if (mounted) setState(() => _error = remoteControlFailureText(e, context.l10n));
    }
    ref.invalidate(linkedPhonesProvider);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final phones = ref.watch(linkedPhonesProvider);
    final ready = isCompletePairingKey(_controller.text);
    return AlertDialog(
      backgroundColor: palette.surfaceVariant,
      title: Text(l10n.ideSettingsRemoteControl),
      content: SizedBox(
        width: 440,
        child: SingleChildScrollView(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const PhoneReadyChecklist(),
              const SizedBox(height: AuraSpacing.lg),
              Text(
                l10n.ideRemoteIntro,
                style: TextStyle(color: palette.textSecondary, fontSize: 13),
              ),
              const SizedBox(height: AuraSpacing.md),
              TextField(
                controller: _controller,
                autofocus: true,
                textCapitalization: TextCapitalization.characters,
                inputFormatters: [_PairingKeyFormatter()],
                onChanged: (_) => setState(() => _error = null),
                onSubmitted: (_) => ready && !_busy ? _pair() : null,
                style: const TextStyle(
                  fontSize: 20,
                  letterSpacing: 3,
                  fontFamily: AuraTypography.monoFamily,
                  fontFamilyFallback: AuraTypography.monoFallback,
                ),
                decoration: InputDecoration(
                  labelText: l10n.ideRemoteKeyLabel,
                  hintText: l10n.ideRemoteKeyHint,
                ),
              ),
              if (_error != null)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(
                    _error!,
                    key: const Key('remote-error'),
                    style: TextStyle(color: palette.danger, fontSize: 12),
                  ),
                ),
              if (_justPaired)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.sm),
                  child: Text(
                    l10n.ideRemotePaired,
                    style: TextStyle(color: palette.success, fontSize: 12),
                  ),
                ),
              const SizedBox(height: AuraSpacing.sm),
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: FilledButton(
                  onPressed: ready && !_busy ? _pair : null,
                  child: Text(l10n.ideRemotePair),
                ),
              ),
              const SizedBox(height: AuraSpacing.md),
              Text(
                l10n.ideRemotePhonesTitle.toUpperCase(),
                style: TextStyle(
                  color: palette.textSecondary,
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                ),
              ),
              phones.when(
                loading: () => const Padding(
                  padding: EdgeInsets.all(AuraSpacing.sm),
                  child: LinearProgressIndicator(),
                ),
                error: (e, _) => Text(
                  remoteControlFailureText(e, l10n),
                  key: const Key('remote-phones-error'),
                  style: TextStyle(color: palette.danger, fontSize: 12),
                ),
                data: (list) => list.isEmpty
                    ? Padding(
                        padding: const EdgeInsets.symmetric(
                          vertical: AuraSpacing.sm,
                        ),
                        child: Text(
                          l10n.ideRemoteNoPhones,
                          style: TextStyle(
                            color: palette.textDisabled,
                            fontSize: 12,
                          ),
                        ),
                      )
                    : Column(
                        children: [
                          for (final phone in list)
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                ListTile(
                                  dense: true,
                                  contentPadding: EdgeInsets.zero,
                                  leading: const Icon(Icons.smartphone, size: 18),
                                  title: Text(phone.phoneName ?? l10n.ideRemoteUnnamedPhone),
                                  subtitle: phone.isIdle
                                      ? Text(l10n.ideRemoteIdle, style: TextStyle(color: palette.warning))
                                      : null,
                                  trailing: TextButton(
                                    key: Key('unlink-${phone.linkId}'),
                                    onPressed: () => _unlink(phone),
                                    child: Text(l10n.ideRemoteUnlink),
                                  ),
                                ),
                                Padding(
                                  padding: const EdgeInsetsDirectional.only(start: 40),
                                  child: DropdownButton<int?>(
                                    key: Key('idle-${phone.linkId}'),
                                    isDense: true,
                                    isExpanded: true,
                                    value: _idleChoices.contains(phone.idleTimeoutMinutes) ? phone.idleTimeoutMinutes : null,
                                    underline: const SizedBox.shrink(),
                                    items: [
                                      for (final m in _idleChoices)
                                        DropdownMenuItem<int?>(
                                          value: m,
                                          child: Text(m == null ? l10n.ideRemoteIdleNever : l10n.ideRemoteIdleMinutes(m)),
                                        ),
                                    ],
                                    onChanged: (m) => _setIdle(phone, m),
                                  ),
                                ),
                              ],
                            ),
                        ],
                      ),
              ),
              const SizedBox(height: AuraSpacing.md),
              Text(
                l10n.ideRemoteIdleNote,
                style: TextStyle(color: palette.textDisabled, fontSize: 11),
              ),
              const SizedBox(height: AuraSpacing.xs),
              Text(
                l10n.ideRemoteApprovalNote,
                style: TextStyle(color: palette.textDisabled, fontSize: 11),
              ),
            ],
          ),
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(MaterialLocalizations.of(context).closeButtonLabel),
        ),
      ],
    );
  }
}

/// Shows `XXXX-XXXX-XXXX` as the person types: upper-case, key alphabet only, hyphen every four.
class _PairingKeyFormatter extends TextInputFormatter {
  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final text = formatPairingKey(newValue.text);
    return TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }
}
