/// Workspace welcome page for Desktop IDE.
///
/// Shows recent workspaces and "Open Folder" button. The recent list is also the content of
/// File > Open Recent ([showRecentFolders]), which is how it is reached once a folder is open.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/workspace/open_folder.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The recent folders in a dialog: choosing one opens it and closes the dialog; the others can be
/// removed from the list there too.
Future<void> showRecentFolders(BuildContext context) {
  return showDialog<void>(
    context: context,
    builder: (dialogContext) => Consumer(
      builder: (context, ref, _) {
        final state = ref.watch(workspaceNotifierProvider);
        final palette = AuraPalette.of(context);
        final ideDensity = context.ideDensity;
        return AlertDialog(
          title: Text(context.l10n.workspaceRecentWorkspaces),
          content: SizedBox(
            width: 480,
            child: SingleChildScrollView(
              child: state.workspaces.isEmpty
                  ? _EmptyRecent(palette: palette, ideDensity: ideDensity)
                  : _RecentWorkspacesList(
                      workspaces: state.workspaces,
                      activeWorkspaceId: state.activeWorkspaceId,
                      ideDensity: ideDensity,
                      palette: palette,
                      onOpened: () => Navigator.of(dialogContext).pop(),
                    ),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.of(dialogContext).pop(), child: Text(context.l10n.close)),
          ],
        );
      },
    ),
  );
}

class WorkspaceWelcomePage extends ConsumerWidget {
  const WorkspaceWelcomePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final ideDensity = context.ideDensity;
    final workspaceState = ref.watch(workspaceNotifierProvider);

    return Scaffold(
      backgroundColor: palette.surface,
      // Scrolls rather than overflowing: with the terminal panel open the editor area can be
      // half the window, too short for the logo, the button and more than a couple of recents.
      body: Center(
        child: SingleChildScrollView(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 600),
            child: Padding(
              padding: EdgeInsets.all(ideDensity.spacingScale * AuraSpacing.xl),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // Logo
                  ClipRRect(
                    borderRadius: BorderRadius.circular(AuraRadius.lg),
                    child: Image.asset(
                      'assets/app_icon.png',
                      width: 96,
                      height: 96,
                      fit: BoxFit.contain,
                    ),
                  ),
                  const SizedBox(height: AuraSpacing.md),
                  Text(
                    context.l10n.appNameIde,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineMedium?.copyWith(
                      fontWeight: FontWeight.w700,
                      color: palette.textPrimary,
                    ),
                  ),
                  const SizedBox(height: AuraSpacing.xs),
                  Text(
                    context.l10n.workspaceWelcomeSubtitle,
                    textAlign: TextAlign.center,
                    style: TextStyle(color: palette.textSecondary),
                  ),
                  const SizedBox(height: AuraSpacing.xxxl),

                  // Open Folder button
                  AuraButton(
                    label: context.l10n.workspaceOpenFolder,
                    icon: Icons.folder_open,
                    onPressed: () => openFolderFlow(context, ref),
                  ),
                  const SizedBox(height: AuraSpacing.lg),

                  // Divider
                  Row(
                    children: [
                      Expanded(child: Divider(color: palette.border)),
                      Padding(
                        padding: EdgeInsets.symmetric(
                          horizontal: ideDensity.spacingScale * AuraSpacing.md,
                        ),
                        child: Text(
                          context.l10n.workspaceRecent,
                          style: TextStyle(color: palette.textSecondary),
                        ),
                      ),
                      Expanded(child: Divider(color: palette.border)),
                    ],
                  ),
                  const SizedBox(height: AuraSpacing.lg),

                  // Recent workspaces
                  if (workspaceState.workspaces.isEmpty)
                    _EmptyRecent(palette: palette, ideDensity: ideDensity)
                  else
                    _RecentWorkspacesList(
                      workspaces: workspaceState.workspaces,
                      activeWorkspaceId: workspaceState.activeWorkspaceId,
                      ideDensity: ideDensity,
                      palette: palette,
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _EmptyRecent extends StatelessWidget {
  const _EmptyRecent({required this.palette, required this.ideDensity});

  final AuraPalette palette;
  final AuraIdeDensity ideDensity;

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        Icon(Icons.folder_outlined, size: 64, color: palette.textDisabled),
        const SizedBox(height: AuraSpacing.md),
        Text(
          context.l10n.workspaceNoRecent,
          style: TextStyle(color: palette.textSecondary),
        ),
        const SizedBox(height: AuraSpacing.xs),
        Text(
          context.l10n.workspaceNoRecentHint,
          style: TextStyle(color: palette.textDisabled, fontSize: 12),
        ),
      ],
    );
  }
}

class _RecentWorkspacesList extends ConsumerWidget {
  const _RecentWorkspacesList({
    required this.workspaces,
    required this.activeWorkspaceId,
    required this.ideDensity,
    required this.palette,
    this.onOpened,
  });

  /// Called after a folder was chosen.
  final VoidCallback? onOpened;

  final List<DesktopWorkspace> workspaces;
  final String? activeWorkspaceId;
  final AuraIdeDensity ideDensity;
  final AuraPalette palette;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    return Column(
      children: workspaces.map((ws) {
        final isActive = ws.id == activeWorkspaceId;
        return Padding(
          padding: EdgeInsets.only(
            bottom: ideDensity.spacingScale * AuraSpacing.sm,
          ),
          child: AuraCard(
            padding: EdgeInsets.all(ideDensity.spacingScale * AuraSpacing.md),
            child: InkWell(
              onTap: () {
                // Not the folder already open: that would reload its session under the open
                // files, dropping their buffers and what they were read from on disk.
                if (!isActive) ref.read(workspaceNotifierProvider.notifier).setActiveWorkspace(ws.id);
                onOpened?.call();
              },
              borderRadius: BorderRadius.circular(AuraRadius.md),
              child: Row(
                children: [
                  Icon(
                    Icons.folder_outlined,
                    color: isActive ? palette.brand : palette.textSecondary,
                  ),
                  const SizedBox(width: AuraSpacing.md),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          ws.displayName,
                          style: TextStyle(
                            fontWeight: isActive
                                ? FontWeight.w600
                                : FontWeight.w400,
                            color: palette.textPrimary,
                          ),
                        ),
                        Text(
                          ws.rootPath,
                          style: TextStyle(
                            fontSize: 12,
                            color: palette.textSecondary,
                            fontFamily: AuraTypography.monoFamily,
                            fontFamilyFallback: AuraTypography.monoFallback,
                          ),
                          overflow: TextOverflow.ellipsis,
                        ),
                      ],
                    ),
                  ),
                  if (isActive)
                    Icon(Icons.check_circle, color: palette.brand, size: 20)
                  else
                    IconButton(
                      icon: Icon(
                        Icons.close,
                        size: 18,
                        color: palette.textDisabled,
                      ),
                      onPressed: () => ref
                          .read(workspaceNotifierProvider.notifier)
                          .removeWorkspace(ws.id),
                      tooltip: context.l10n.workspaceRemoveFromRecent,
                    ),
                ],
              ),
            ),
          ),
        );
      }).toList(),
    );
  }
}
