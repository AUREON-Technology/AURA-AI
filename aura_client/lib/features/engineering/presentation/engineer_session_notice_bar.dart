import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/engineer_session_notice.dart';

/// One session state in words, with the one thing the person can do about it (Pair to control,
/// Ask again, Reconnect). Never an error and never a dead button; "waiting at the computer" has
/// no action because only the computer can answer.
class EngineerSessionNoticeBar extends StatelessWidget {
  const EngineerSessionNoticeBar({super.key, required this.notice, this.onAction});

  final EngineerSessionNotice notice;

  /// What the notice's button does; the button is absent without it (and for a notice with none).
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final (String words, String? action, IconData icon) = switch (notice) {
      EngineerSessionNotice.notPaired => (l10n.engineerNoticeNotPaired, l10n.engineerNoticePair, Icons.link_off),
      EngineerSessionNotice.remoteEnded =>
        (l10n.engineerNoticeRemoteEnded, l10n.engineerRcReconnect, Icons.power_settings_new),
      EngineerSessionNotice.approvalExpired =>
        (l10n.engineerNoticeApprovalExpired, l10n.engineerNoticeAskAgain, Icons.timer_off_outlined),
      EngineerSessionNotice.waitingAtComputer =>
        (l10n.engineerNoticeWaitingAtComputer, null, Icons.desktop_windows_outlined),
    };
    return Semantics(
      container: true,
      liveRegion: true,
      child: Container(
        key: ValueKey('engineer-notice-${notice.name}'),
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
        decoration: BoxDecoration(
          color: palette.warning.withValues(alpha: 0.10),
          border: Border(top: BorderSide(color: palette.warning)),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(icon, size: 18, color: palette.warning),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(child: Text(words, style: Theme.of(context).textTheme.bodySmall)),
              ],
            ),
            if (action != null && onAction != null)
              Align(
                alignment: AlignmentDirectional.centerEnd,
                child: TextButton(
                  key: const ValueKey('engineer-notice-action'),
                  onPressed: onAction,
                  child: Text(action),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
