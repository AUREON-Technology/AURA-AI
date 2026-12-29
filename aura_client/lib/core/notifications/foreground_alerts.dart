// Shows an alert that arrives while the app is open. The phone displays nothing itself then, so until
// now such an alert was lost.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../l10n/l10n.dart';
import '../design_system/design_system.dart';
import 'push_registrar.dart';

/// Wraps every page (`AuraApp`), so an alert is seen whatever is on screen.
class ForegroundAlerts extends ConsumerWidget {
  const ForegroundAlerts({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.listen(foregroundAlertProvider, (_, alert) {
      if (alert == null) return;
      final route = routeForPush(alert.open);
      AuraSnackbar.show(
        context,
        message: alert.body,
        actionLabel: route == null ? null : context.l10n.inboxOpen,
        onAction: route == null ? null : () => ref.read(pushNavigatorProvider)(route),
        duration: const Duration(seconds: 6),
      );
    });
    return child;
  }
}
