// The line under a Code session's message box: where the session runs, its permission mode, its model
// and how full its context is, in words. The same line for a session in the cloud and one on the
// person's computer, so what the next message will do reads the same in both.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_model_chip.dart';
import 'package:aura_client/features/permissions/presentation/permission_mode_chip.dart';
import 'package:aura_client/l10n/l10n.dart';

class CodeSessionBar extends StatelessWidget {
  const CodeSessionBar({
    super.key,
    required this.conversationId,
    this.enabled = true,
    this.cloud = false,
    this.remoteComputer = false,
    this.place,
    this.meter,
  });

  final String conversationId;
  final bool enabled;

  /// A session whose turns run in AURA's cloud. It says so, and offers no Auto mode: automatic
  /// approval does not apply there (ADR-072).
  final bool cloud;

  /// A session on the person's computer, opened from a phone or the web ([PermissionModeChip.remoteComputer]).
  final bool remoteComputer;

  /// Where the session works, for one that can still be moved (`code_place_sheet.dart`).
  final Widget? place;

  /// The context meter, at the end of the line.
  final Widget? meter;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      key: const Key('code-session-bar'),
      padding: const EdgeInsets.only(top: AuraSpacing.sm),
      child: Row(
        children: [
          Expanded(
            child: Wrap(
              spacing: AuraSpacing.sm,
              runSpacing: AuraSpacing.xs,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                ?place,
                if (cloud)
                  Row(
                    key: const Key('code-place-cloud'),
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.cloud_outlined, size: 16, color: palette.textSecondary),
                      const SizedBox(width: AuraSpacing.xs),
                      Text(
                        context.l10n.codePlaceCloud,
                        style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary),
                      ),
                    ],
                  ),
                PermissionModeChip(conversationId: conversationId, enabled: enabled, cloud: cloud, remoteComputer: remoteComputer),
                ChatModelChip(conversationId: conversationId, enabled: enabled, coding: true),
              ],
            ),
          ),
          ?meter,
        ],
      ),
    );
  }
}
