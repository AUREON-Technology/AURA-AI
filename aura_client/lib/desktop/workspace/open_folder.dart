/// "Open Folder" for the Desktop IDE, as one function any control can call.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:file_picker/file_picker.dart';
import 'package:path/path.dart' as p;
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart' show HostdControlUnavailable;
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Asks for a folder, makes it the active workspace and, when the host daemon is paired and the folder
/// is not shared yet, offers to grant it. Picking the folder already open keeps it as it is (only that
/// offer is made again); a folder already in the recent list is reopened as that workspace, with its
/// tabs and unsaved text, never added a second time. [pickDirectory] defaults to the system folder picker; `null`
/// from it means the person cancelled, and nothing changes.
///
/// [context] is only used before the picker is shown, and [ref] not at all. Opening the folder can
/// replace the widget that called this (the welcome page gives way to the workspace), taking its
/// context and ref with it, so everything goes through the provider container and the root
/// navigator, both found from [context] first, which outlive it.
Future<void> openFolderFlow(
  BuildContext context,
  WidgetRef ref, {
  Future<String?> Function()? pickDirectory,
}) async {
  final container = ProviderScope.containerOf(context, listen: false);
  final dialogContext = Navigator.of(context, rootNavigator: true).context;

  final picked = await (pickDirectory ?? FilePicker.platform.getDirectoryPath)();
  if (picked == null) return;

  final workspaceState = container.read(workspaceNotifierProvider);
  // A second entry for a folder already known would be a new session, with none of its tabs or
  // unsaved text (both are kept by workspace id), and a second line of the same name in Recents.
  final known = workspaceState.workspaces.where((w) => p.equals(w.rootPath, picked)).firstOrNull;
  final open = workspaceState.activeWorkspace;
  final alreadyOpen = open != null && p.equals(open.rootPath, picked);
  // As stored, which is what the daemon's granted roots are compared with.
  final path = alreadyOpen ? open.rootPath : (known?.rootPath ?? picked);

  // The folder already open is left as it is: reopening it would close and reload every tab.
  if (!alreadyOpen && known != null) {
    await container.read(workspaceNotifierProvider.notifier).setActiveWorkspace(known.id);
  } else if (!alreadyOpen) {
    final workspaceId = 'ws_${DateTime.now().millisecondsSinceEpoch}';
    final displayName = path.split('/').last.split('\\').last;

    await container
        .read(workspaceNotifierProvider.notifier)
        .createWorkspace(
          id: workspaceId,
          rootPath: path,
          displayName: displayName,
        );
  }

  // Offer to grant to hostd
  final hostStatus = await container
      .read(hostdControlClientProvider)
      .status()
      .catchError((_) => <String, dynamic>{});
  if (hostStatus['authenticated'] == true) {
    // Shared already, itself or with a folder around it: nothing new to agree to.
    if (await openIfShared(container, path)) return;
    if (!dialogContext.mounted) return;
    final shouldGrant = await _showGrantDialog(dialogContext, path);
    if (shouldGrant == true) {
      try {
        await container.read(hostdControlClientProvider).grantRoot(path);
        final notifier = container.read(workspaceNotifierProvider.notifier);
        await notifier.updateHostdRoots(
          withGrantedRoot(container.read(workspaceNotifierProvider).hostdRoots, path),
        );
      } catch (e) {
        if (dialogContext.mounted) {
          AuraSnackbar.show(
            dialogContext,
            message: dialogContext.l10n.explorerGrantFailed(e.toString()),
            kind: AuraSnackbarKind.error,
          );
        }
      }
    }
  }
}

/// Opens [path] in the host daemon without a question when it is shared already, itself or with a
/// folder around it. False when the person has to be asked, or the daemon could not say.
Future<bool> openIfShared(ProviderContainer container, String path) async {
  try {
    final shared = await container.read(hostdControlClientProvider).openSharedFolder(path);
    if (shared == null) return false;
    await container.read(workspaceNotifierProvider.notifier).updateHostdRoots(
      withGrantedRoot(container.read(workspaceNotifierProvider).hostdRoots, path, trusted: shared.trusted),
    );
    return true;
  } on HostdControlUnavailable {
    return false;
  }
}

/// [roots] with [path] added as a granted root, untrusted unless [trusted], unless it is already one of them
/// (granting the open folder again must not list it twice).
List<HostdRoot> withGrantedRoot(List<HostdRoot> roots, String path, {bool trusted = false}) {
  if (roots.any((root) => p.equals(root.path, path))) return roots;
  return [...roots, HostdRoot(path: path, trusted: trusted)];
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
