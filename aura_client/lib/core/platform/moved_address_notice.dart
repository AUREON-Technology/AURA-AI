import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../l10n/l10n.dart';
import '../design_system/aura_palette.dart';
import '../design_system/components/aura_banner.dart';
import '../design_system/components/aura_empty_state.dart' show AuraStateTone;

/// The web app's address before the move (docs/plans/aura-new-addresses_plan.md).
const _oldWebHost = 'web.aureon-ai.tech';

/// Where the web app lives now.
final movedWebApp = Uri.parse('https://aura.aureon-ai.tech/web/');

/// Where to send someone who opened the app at [page], or null when it is not the old address.
@visibleForTesting
Uri? movedWebAppFor(Uri page, {bool isWeb = kIsWeb}) =>
    isWeb && page.host == _oldWebHost ? movedWebApp : null;

/// [movedWebAppFor] for this page. A provider so a test can stand at the old address.
final movedWebAppProvider = Provider<Uri?>((ref) => movedWebAppFor(Uri.base));

/// Opens the new address in this tab. A provider so a test can see what would open.
final movedWebAppLauncherProvider = Provider<Future<bool> Function(Uri)>(
  (ref) => (uri) => launchUrl(uri, webOnlyWindowName: '_self'),
);

/// Says, above every screen of the web app at its old address, that it is moving.
///
/// A browser keeps its data per address, so people sign in once more at the new one. The old address
/// forwards only some days after this shows (`AURA_FORWARD_TO`, aura_web/Dockerfile): whoever opens it
/// in that time is online, so what they wrote here offline reaches the server first. It has no "Dismiss", like every [AuraBanner].
class MovedAddressNotice extends ConsumerWidget {
  const MovedAddressNotice({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final moved = ref.watch(movedWebAppProvider);
    // The answer never changes while the page is open, so the tree below never moves.
    if (moved == null) return child;
    final l10n = context.l10n;
    return Column(
      children: [
        ColoredBox(
          color: AuraPalette.of(context).background,
          child: SafeArea(
            bottom: false,
            child: AuraBanner(
              key: const Key('moved-address-notice'),
              icon: Icons.open_in_new,
              tone: AuraStateTone.neutral,
              message: l10n.movedAddressBanner,
              actionLabel: l10n.movedAddressOpen,
              onAction: () => ref.read(movedWebAppLauncherProvider)(moved),
            ),
          ),
        ),
        Expanded(child: MediaQuery.removePadding(context: context, removeTop: true, child: child)),
      ],
    );
  }
}
