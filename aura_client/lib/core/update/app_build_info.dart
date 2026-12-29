/// What this build is and where it looks for updates (release train, docs/guides/app-updates.md).
///
/// `deploy_app.ps1` (or `release-train.yml`) bakes every value in with `--dart-define`; a build from source has none of
/// them, so it reports build 0, sends no build header and never offers an update.
library;

import 'package:flutter/foundation.dart';

/// The marketing version (pubspec `version:` without `+build`). Empty for a source build.
const String kAppVersion = String.fromEnvironment('AURA_APP_VERSION');

/// The release-train build number: one counter for every app, which is what updates compare.
/// 0 for a source build.
const int kAppBuild = int.fromEnvironment('AURA_APP_BUILD');

/// Where the update channels live: `<base>/channel-<channel>/<kind>-update.json`. Empty for a
/// source build.
const String kUpdateFeedBase = String.fromEnvironment('AURA_UPDATE_FEED_BASE');

/// Whether this build takes part in updates and the server's minimum-build check at all.
bool get hasReleaseBuild => kAppBuild > 0;

/// The manifest URL of [kind] (`desktop`, `android`) on [channel] (`stable`, `preview`), or `null`
/// when this build has no feed.
String? updateFeedUrl(String kind, String channel, {String base = kUpdateFeedBase}) {
  if (!base.startsWith('https://')) return null;
  final trimmed = base.endsWith('/') ? base.substring(0, base.length - 1) : base;
  return '$trimmed/channel-$channel/$kind-update.json';
}

/// The platform name the server's minimum-build policy uses (`X-AURA-Client-Platform`).
String clientPlatformName({bool web = kIsWeb, TargetPlatform? platform}) {
  if (web) return 'web';
  return switch (platform ?? defaultTargetPlatform) {
    TargetPlatform.android => 'android',
    TargetPlatform.iOS => 'ios',
    TargetPlatform.windows => 'windows',
    TargetPlatform.linux => 'linux',
    TargetPlatform.macOS => 'macos',
    TargetPlatform.fuchsia => 'web',
  };
}

/// "3.0.1 (build 1042)", or the plain version for a build without a number.
String appVersionLabel({String version = kAppVersion, int build = kAppBuild}) {
  if (version.isEmpty && build <= 0) return '';
  if (build <= 0) return version;
  return '$version ($build)';
}
