/// "Open Folder" for the Desktop IDE, as one function any control can call.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:file_picker/file_picker.dart';
import 'package:path/path.dart' as p;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Asks for a folder, makes it the active workspace and, when the host daemon is paired, offers to
/// grant it. Picking the folder already open keeps it as it is (only the offer is made again).
/// [pickDirectory] defaults to the system folder picker; `null` from it means the person
/// cancelled, and nothing changes.
///
/// [context] and [ref] are used again after the picker returns, so they must belong to a widget
/// that stays mounted for the whole call (not a menu item that closes when chosen).
Future<void> openFolderFlow(
  BuildContext context,
  WidgetRef ref, {
  Future<String?> Function()? pickDirectory,
}) async {
  final picked = await (pickDirectory ?? FilePicker.platform.getDirectoryPath)();
  if (picked == null) return;

  // A second entry for the open folder would be a new session, closing every open tab.
  final open = ref.read(workspaceNotifierProvider).activeWorkspace;
  final alreadyOpen = open != null && p.equals(open.rootPath, picked);
  // As stored, which is what the daemon's granted roots are compared with.
  final path = alreadyOpen ? open.rootPath : picked;

  if (!alreadyOpen) {
    final workspaceId = 'ws_${DateTime.now().millisecondsSinceEpoch}';
    final displayName = path.split('/').last.split('\\').last;

    await ref
        .read(workspaceNotifierProvider.notifier)
        .createWorkspace(
          id: workspaceId,
          rootPath: path,
          displayName: displayName,
        );
  }

  // Offer to grant to hostd
  final hostStatus = await ref
      .read(hostdControlClientProvider)
      .status()
      .catchError((_) => <String, dynamic>{});
  if (hostStatus['authenticated'] == true) {
    if (!context.mounted) return;
    final shouldGrant = await _showGrantDialog(context, path);
    if (shouldGrant == true) {
      try {
        await ref.read(hostdControlClientProvider).grantRoot(path);
        ref.read(workspaceNotifierProvider.notifier).updateHostdRoots([
          ...ref.read(workspaceNotifierProvider).hostdRoots,
          HostdRoot(path: path, trusted: false),
        ]);
      } catch (e) {
        if (context.mounted) {
          AuraSnackbar.show(
            context,
            message: context.l10n.explorerGrantFailed(e.toString()),
            kind: AuraSnackbarKind.error,
          );
        }
      }
    }
  }
}

Future<bool?> _showGrantDialog(BuildContext context, String path) {
  return AuraDialog.show<bool>(
    context: context,
    title: context.l10n.explorerGrantTitle,
    child: Text(context.l10n.workspaceGrantBody(path)),
    confirmLabel: context.l10n.explorerGrant,
    cancelLabel: context.l10n.workspaceNotNow,
    onConfirm: () => Navigator.of(context).pop(true),
  );
}
