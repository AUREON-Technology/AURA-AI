// The chat's permission mode (ADR-085): a chip beside the message box that names the mode, the
// sheet it opens (a dialog on wide windows and the desktop app), and the "Running on your approval"
// banner shown while a turn runs in any mode but Ask first.
//
// All three are hidden while the server has not said it supports permissions (an older server
// answers 404, offline answers nothing): the chat then behaves exactly as before.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/permissions_repository.dart';
import 'permission_labels.dart';

/// Whether this server offers permission modes, as far as is known: false while loading or offline.
bool permissionsSupported(WidgetRef ref) => ref.watch(permissionsInfoProvider).asData?.value.supported ?? false;

/// The modes this person may pick ([PermissionsInfo.modes]); Ask first while unknown.
List<String> allowedPermissionModes(WidgetRef ref) =>
    ref.watch(permissionsInfoProvider).asData?.value.modes ?? const [kDefaultPermissionMode];

class PermissionModeChip extends ConsumerWidget {
  const PermissionModeChip({
    super.key,
    required this.conversationId,
    this.enabled = true,
    this.compact = false,
    this.cloud = false,
    this.remoteComputer = false,
  });

  final String conversationId;
  final bool enabled;

  /// A cloud session: Auto is not offered, and one saved as Auto reads as Ask first
  /// ([cloudPermissionMode]).
  final bool cloud;

  /// A session on the person's computer, opened from a phone or the web. There every command and change
  /// asks whatever the mode (the server's `remote_device` lock), so a mode that says otherwise says so too.
  final bool remoteComputer;

  /// Icon only, with the mode in its tooltip (the Code composer's row of small buttons).
  final bool compact;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!permissionsSupported(ref)) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final chosen = ref.watch(chatPermissionModeProvider(conversationId));
    final mode = cloud ? cloudPermissionMode(chosen) : chosen;
    final named = permissionModeLabel(l10n, mode);
    final label = remoteComputer && (mode == kAutoPermissionMode || mode == 'edits') ? l10n.permModeStillAsks : named;
    final tooltip = l10n.permModeChipTooltip(label);
    final onTap = enabled ? () => showPermissionModeSheet(context, conversationId, cloud: cloud, remoteComputer: remoteComputer) : null;
    if (compact) {
      return IconButton(
        key: const Key('permission-mode-chip'),
        tooltip: tooltip,
        onPressed: onTap,
        icon: Icon(permissionModeIcon(mode), color: mode == 'ask' ? palette.textSecondary : palette.brand),
      );
    }
    final active = mode != 'ask';
    return Semantics(
      button: true,
      label: tooltip,
      excludeSemantics: true,
      child: Material(
        color: active ? palette.brand.withValues(alpha: 0.12) : palette.surfaceVariant,
        shape: StadiumBorder(side: BorderSide(color: active ? palette.brand.withValues(alpha: 0.5) : palette.border)),
        child: InkWell(
          key: const Key('permission-mode-chip'),
          customBorder: const StadiumBorder(),
          onTap: onTap,
          child: ConstrainedBox(
            constraints: const BoxConstraints(minHeight: 32),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(permissionModeIcon(mode), size: 16, color: active ? palette.brand : palette.textSecondary),
                  const SizedBox(width: AuraSpacing.xs),
                  Flexible(
                    child: Text(
                      label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.labelMedium?.copyWith(
                            color: active ? palette.brandOnSurfaceText : palette.textPrimary,
                          ),
                    ),
                  ),
                  Icon(Icons.arrow_drop_down, size: 18, color: palette.textSecondary),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Opens the mode picker for [conversationId]: a bottom sheet on a phone, a dialog on a wide
/// window or the desktop app.
Future<void> showPermissionModeSheet(
  BuildContext context,
  String conversationId, {
  bool cloud = false,
  bool remoteComputer = false,
}) {
  final wide = isDesktopApp || MediaQuery.sizeOf(context).width >= 720;
  if (wide) {
    return showDialog<void>(
      context: context,
      builder: (context) => Dialog(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 460),
          child: Padding(
            padding: const EdgeInsets.only(top: AuraSpacing.lg),
            child: PermissionModeSheet(conversationId: conversationId, cloud: cloud, remoteComputer: remoteComputer),
          ),
        ),
      ),
    );
  }
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => PermissionModeSheet(conversationId: conversationId, cloud: cloud, remoteComputer: remoteComputer),
  );
}

/// The four modes with one line each. Picking one sets this chat's mode and closes the sheet; a
/// mode the plan does not include (Auto on Free) is shown, disabled, with "Pro and Team".
class PermissionModeSheet extends ConsumerWidget {
  const PermissionModeSheet({super.key, required this.conversationId, this.cloud = false, this.remoteComputer = false});

  final String conversationId;

  /// Leaves Auto out: automatic approval does not apply in a cloud session (ADR-072).
  final bool cloud;

  /// Says that commands and changes ask in every mode ([PermissionModeChip.remoteComputer]).
  final bool remoteComputer;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final chosen = ref.watch(chatPermissionModeProvider(conversationId));
    final current = cloud ? cloudPermissionMode(chosen) : chosen;
    final allowed = allowedPermissionModes(ref);
    return SafeArea(
      child: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(l10n.permModeSheetTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.permModeSheetIntro, style: Theme.of(context).textTheme.bodySmall),
            if (remoteComputer) ...[
              const SizedBox(height: AuraSpacing.sm),
              Row(
                key: const Key('permission-mode-computer-note'),
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.computer_outlined, size: 16, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.sm),
                  Expanded(child: Text(l10n.permModeComputerNote, style: Theme.of(context).textTheme.bodySmall)),
                ],
              ),
            ],
            const SizedBox(height: AuraSpacing.sm),
            for (final mode in kPermissionModes.where((m) => !cloud || m != kAutoPermissionMode))
              _ModeRow(
                mode: mode,
                selected: mode == current,
                enabled: allowed.contains(mode),
                onTap: () async {
                  final navigator = Navigator.of(context);
                  await ref.read(chatPermissionModeProvider(conversationId).notifier).setMode(mode);
                  if (navigator.mounted && navigator.canPop()) navigator.pop();
                },
                note: allowed.contains(mode) ? null : l10n.permModeProTeam,
                palette: palette,
              ),
            // Where the default and the "Always allow" rules saved from an approval card are kept.
            // The desktop IDE has them in its own Settings.
            if (!isDesktopIde && GoRouter.maybeOf(context) != null)
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: TextButton.icon(
                  key: const Key('permission-mode-manage'),
                  onPressed: () {
                    final router = GoRouter.of(context);
                    Navigator.of(context).pop();
                    unawaited(router.push(Uri(path: '/permissions', queryParameters: {'session': conversationId}).toString()));
                  },
                  icon: const Icon(Icons.tune, size: 18),
                  label: Text(l10n.permManage),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _ModeRow extends StatelessWidget {
  const _ModeRow({
    required this.mode,
    required this.selected,
    required this.enabled,
    required this.onTap,
    required this.palette,
    this.note,
  });

  final String mode;
  final bool selected;
  final bool enabled;
  final VoidCallback onTap;
  final AuraPalette palette;
  final String? note;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return ListTile(
      key: Key('permission-mode-$mode'),
      contentPadding: EdgeInsets.zero,
      enabled: enabled,
      selected: selected,
      leading: Icon(selected ? Icons.radio_button_checked : Icons.radio_button_unchecked),
      title: Row(
        children: [
          Flexible(child: Text(permissionModeLabel(l10n, mode))),
          if (note != null) ...[
            const SizedBox(width: AuraSpacing.sm),
            Container(
              key: Key('permission-mode-$mode-note'),
              padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
              decoration: BoxDecoration(
                color: palette.surfaceVariant,
                borderRadius: BorderRadius.circular(AuraRadius.pill),
              ),
              child: Text(note!, style: Theme.of(context).textTheme.labelSmall),
            ),
          ],
        ],
      ),
      subtitle: Text(permissionModeDescription(l10n, mode)),
      onTap: enabled ? onTap : null,
    );
  }
}

/// "Running on your approval" with Stop, over the message box while a turn of [conversationId]
/// runs in a mode other than Ask first. Stop is the composer's own stop.
class PermissionRunningBanner extends ConsumerWidget {
  const PermissionRunningBanner({super.key, required this.conversationId});

  final String conversationId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!permissionsSupported(ref)) return const SizedBox.shrink();
    final mode = ref.watch(chatPermissionModeProvider(conversationId));
    final running = ref.watch(streamingMessageIdProvider(conversationId)) != null;
    if (mode == 'ask' || !running) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Container(
        key: const Key('permission-running-banner'),
        padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.xs, AuraSpacing.xs, AuraSpacing.xs),
        decoration: BoxDecoration(
          color: palette.success.withValues(alpha: 0.1),
          borderRadius: BorderRadius.circular(AuraRadius.md),
          border: Border.all(color: palette.success.withValues(alpha: 0.4)),
        ),
        child: Row(
          children: [
            Icon(Icons.circle, size: 10, color: palette.success),
            const SizedBox(width: AuraSpacing.sm),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    l10n.permRunningBanner,
                    style: Theme.of(context).textTheme.labelLarge,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  Text(
                    l10n.permRunningMode(permissionModeLabel(l10n, mode)),
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                ],
              ),
            ),
            TextButton.icon(
              key: const Key('permission-running-stop'),
              onPressed: () => ref.read(chatRepositoryProvider).stopStreaming(conversationId),
              icon: Icon(Icons.stop_rounded, color: palette.danger),
              label: Text(l10n.permStop, style: TextStyle(color: palette.danger)),
            ),
          ],
        ),
      ),
    );
  }
}

/// The chip on its own line above the message box, start-aligned; nothing at all while the server
/// has not said it supports permissions, so the composer keeps its height.
class PermissionComposerRow extends ConsumerWidget {
  const PermissionComposerRow({super.key, required this.conversationId, this.enabled = true, this.always = true});

  final String conversationId;
  final bool enabled;

  /// Whether the row shows for Ask first too, the usual mode, rather than only for the others.
  final bool always;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!permissionsSupported(ref)) return const SizedBox.shrink();
    if (!always && ref.watch(chatPermissionModeProvider(conversationId)) == kDefaultPermissionMode) {
      return const SizedBox.shrink();
    }
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.sm),
      child: Align(
        alignment: AlignmentDirectional.centerStart,
        child: PermissionModeChip(conversationId: conversationId, enabled: enabled),
      ),
    );
  }
}
