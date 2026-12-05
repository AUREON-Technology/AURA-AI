/// Account entry point of the IDE: who is signed in, Remote Control, Control Center, sign out.
///
/// The design had no sign-in, account or sign-out; this is the one place the IDE offers them.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/remote/remote_control_dialog.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/l10n.dart';

enum _AccountAction { remoteControl, controlCenter, signOut }

class AccountMenuButton extends ConsumerWidget {
  const AccountMenuButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final profile = ref.watch(authProvider).value;
    final who = profile == null
        ? l10n.ideAccountNotSignedIn
        : l10n.ideAccountSignedInAs(profile.displayName.isNotEmpty ? profile.displayName : profile.email);
    return PopupMenuButton<_AccountAction>(
      tooltip: l10n.ideAccountTooltip,
      position: PopupMenuPosition.over,
      color: palette.surfaceVariant,
      icon: Icon(Icons.account_circle_outlined, size: 22, color: palette.textSecondary),
      onSelected: (action) async {
        switch (action) {
          case _AccountAction.remoteControl:
            await showRemoteControlDialog(context);
          case _AccountAction.controlCenter:
            ref.read(layoutNotifierProvider.notifier).showControlCenterPanel();
          case _AccountAction.signOut:
            await ref.read(authProvider.notifier).signOut();
        }
      },
      itemBuilder: (context) => [
        PopupMenuItem<_AccountAction>(
          enabled: false,
          child: Text(who, style: TextStyle(color: palette.textSecondary, fontSize: 12)),
        ),
        const PopupMenuDivider(),
        PopupMenuItem(
          value: _AccountAction.remoteControl,
          enabled: profile != null,
          child: Text(l10n.ideAccountRemoteControl),
        ),
        PopupMenuItem(value: _AccountAction.controlCenter, child: Text(l10n.ideAccountControlCenter)),
        PopupMenuItem(
          value: _AccountAction.signOut,
          enabled: profile != null,
          child: Text(l10n.ideAccountSignOut),
        ),
      ],
    );
  }
}
