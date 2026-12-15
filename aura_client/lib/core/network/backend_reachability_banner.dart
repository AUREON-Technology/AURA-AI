/// The one app-wide "can't reach AURA" strip (UX-16).
///
/// Sits in the shell next to `SyncAlertBanner`, so it travels with the user from screen to
/// screen. It renders nothing unless the app's own traffic has shown the server unreachable
/// ([backendReachabilityProvider]); an unknown state is never shown as offline or as online.
///
/// It says what is true and no more: the server did not answer this device. It does not claim
/// the device has no internet, because a reachable internet with a down gateway looks the same.
library;

import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../design_system/components/aura_banner.dart';
import '../design_system/components/aura_empty_state.dart' show AuraStateTone;
import 'backend_reachability.dart';

class BackendReachabilityBanner extends ConsumerWidget {
  const BackendReachabilityBanner({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final reach = ref.watch(backendReachabilityProvider);
    if (!reach.isUnreachable) return const SizedBox.shrink();
    final l10n = context.l10n;
    return KeyedSubtree(
      key: const Key('backend-unreachable-banner'),
      child: AuraBanner(
        icon: Icons.cloud_off_outlined,
        tone: AuraStateTone.offline,
        message: l10n.coreUnreachableBanner,
        semanticLabel: l10n.coreUnreachableBannerSemantic,
        actionLabel: reach.checking ? l10n.coreUnreachableChecking : l10n.coreUnreachableRetry,
        // checkNow ignores a second tap while one check is in flight.
        onAction: () => ref.read(backendReachabilityProvider.notifier).checkNow(),
      ),
    );
  }
}
