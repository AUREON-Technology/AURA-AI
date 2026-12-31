import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform, kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/config/app_links.dart';
import '../../../core/design_system/design_system.dart';
import '../../../l10n/l10n.dart';
import 'legal_links_text.dart' show openLegalPage;

/// Where the web app offers the Android app: every browser but an iPhone's, which cannot install it.
/// The installed apps never offer it; they update themselves.
bool androidAppOffered({required TargetPlatform platform, required bool isWeb}) =>
    isWeb && platform != TargetPlatform.iOS;

/// The web service's `/android`, a sibling of the app on the same host (`/app/`). It sends the
/// browser to the newest APK released on GitHub, or to a page that says there is none
/// (aura_web/nginx/default.conf.template), so this build never names a version. Null when [appBase]
/// is not a web address.
Uri? androidAppUrlFor(String appBase) {
  final uri = Uri.tryParse(appBase);
  if (uri == null || !uri.hasAuthority) return null;
  return Uri(scheme: uri.scheme, host: uri.host, port: uri.hasPort ? uri.port : null, path: '/android');
}

/// The Android app's address where this build offers it, else null.
final androidAppUrlProvider = Provider<Uri?>(
  (ref) => androidAppOffered(platform: defaultTargetPlatform, isWeb: kIsWeb)
      ? androidAppUrlFor(ref.watch(appBaseUrlProvider))
      : null,
);

/// Opens the download in this tab: it is a file, so the page stays where it is. A provider so a test
/// can see what would open.
final androidAppLauncherProvider = Provider<Future<bool> Function(Uri)>(
  (ref) => (uri) => launchUrl(uri, webOnlyWindowName: '_self'),
);

/// "Install the Android app" under the sign-in card; nothing where it is not offered.
class AndroidAppLink extends ConsumerWidget {
  const AndroidAppLink({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final url = ref.watch(androidAppUrlProvider);
    if (url == null) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.lg),
      child: AuraButton(
        key: const Key('login-android-app'),
        label: context.l10n.webInstallAndroidApp,
        icon: Icons.android,
        variant: AuraButtonVariant.ghost,
        onPressed: () => openLegalPage(context, ref.read(androidAppLauncherProvider), url),
      ),
    );
  }
}

/// The same link as a row in Settings, Help, for someone already signed in.
class AndroidAppRow extends ConsumerWidget {
  const AndroidAppRow({super.key, required this.url});

  final Uri url;

  @override
  Widget build(BuildContext context, WidgetRef ref) => AuraListTile(
        key: const Key('settings-android-app'),
        icon: Icons.android,
        title: context.l10n.webInstallAndroidApp,
        trailing: Icon(Icons.download_outlined, size: 18, color: AuraPalette.of(context).textDisabled),
        onTap: () => openLegalPage(context, ref.read(androidAppLauncherProvider), url),
      );
}
