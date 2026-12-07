/// Remote Control: pair a phone with this IDE by typing the key the phone shows.
library;

import 'dart:io' show Platform;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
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
    } on AuraApiError catch (e) {
      if (!mounted) return;
      setState(
        () => _error = switch (e.statusCode) {
          400 => l10n.ideRemoteKeyInvalid,
          429 => l10n.ideRemoteTooMany,
          _ => l10n.ideRemoteFailed,
        },
      );
    } catch (_) {
      if (mounted) setState(() => _error = l10n.ideRemoteFailed);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _setIdle(LinkedPhone phone, int? minutes) async {
    try {
      await ref
          .read(remoteControlClientProvider)
          .setIdleTimeout(phone.linkId, minutes);
    } on Object {
      if (mounted) setState(() => _error = context.l10n.ideRemoteFailed);
    }
    ref.invalidate(linkedPhonesProvider);
  }

  Future<void> _unlink(LinkedPhone phone) async {
    try {
      await ref.read(remoteControlClientProvider).unlink(phone.linkId);
    } on Object {
      if (mounted) setState(() => _error = context.l10n.ideRemoteFailed);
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
                  fontFamily: 'monospace',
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
                error: (_, _) => Text(
                  l10n.ideRemoteFailed,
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
