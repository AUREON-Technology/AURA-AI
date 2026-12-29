import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/core/design_system/components/aura_banner.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'auth_provider.dart';

/// Says, above every screen, that the server could not verify this phone (C1): there is no session
/// then, so chats, sync and alerts do not work, while what is on the phone stays usable.
///
/// It sits below the phone's status bar and has no "Dismiss": the condition is still true after
/// one, and it goes by itself when a check passes. "Try again" asks for a check now
/// ([TokenManager.retryDeviceCheck]).
class DeviceUnverifiedNotice extends ConsumerStatefulWidget {
  const DeviceUnverifiedNotice({super.key, required this.child});

  final Widget child;

  @override
  ConsumerState<DeviceUnverifiedNotice> createState() => _DeviceUnverifiedNoticeState();
}

class _DeviceUnverifiedNoticeState extends ConsumerState<DeviceUnverifiedNotice> {
  bool _checking = false;

  Future<void> _tryAgain() async {
    setState(() => _checking = true);
    try {
      await ref.read(tokenManagerProvider).retryDeviceCheck();
    } finally {
      if (mounted) setState(() => _checking = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final refused =
        ref.watch(authExchangeFailureProvider) == AuthExchangeFailure.deviceAttestationRejected;
    // Nothing to check for someone who has signed out.
    final show = refused && ref.watch(authProvider.select((auth) => auth.value != null));
    final l10n = context.l10n;
    // The same tree with and without the notice, so the screen below keeps its state.
    return Column(
      children: [
        if (show)
          ColoredBox(
            color: AuraPalette.of(context).background,
            child: SafeArea(
              bottom: false,
              child: AuraBanner(
                key: const Key('device-unverified-notice'),
                icon: Icons.phonelink_lock_outlined,
                message: l10n.deviceUnverifiedBanner,
                actionLabel: _checking ? l10n.deviceUnverifiedChecking : l10n.deviceUnverifiedTryAgain,
                actionEnabled: !_checking,
                onAction: _tryAgain,
              ),
            ),
          ),
        Expanded(
          key: const ValueKey('below-device-notice'),
          child: MediaQuery.removePadding(
            context: context,
            // The notice already keeps clear of the status bar.
            removeTop: show,
            child: widget.child,
          ),
        ),
      ],
    );
  }
}
