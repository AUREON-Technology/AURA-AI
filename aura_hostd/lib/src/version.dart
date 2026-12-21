/// Which build of `aura_hostd` this is, and where it looks for its own updates.
///
/// Every value here is baked in at compile time by CI:
///
/// ```bash
/// dart compile exe bin/aura_hostd.dart \
///   --define=AURA_HOSTD_VERSION=3.0.1 --define=AURA_HOSTD_BUILD=1234 \
///   --define=AURA_UPDATE_PUBLIC_KEY=<base64 raw 32-byte Ed25519 public key> \
///   -o build/aura_hostd
/// ```
///
/// A build from source (`dart run`, or `dart compile exe` without the defines) has an empty
/// version and build 0: it reports itself as a source build and never updates itself.
library;

/// The release version, e.g. `3.0.1`. Empty for a source build.
const String kHostdVersion = String.fromEnvironment('AURA_HOSTD_VERSION');

/// The CI build number (monotonic across releases; updates compare this, not [kHostdVersion]).
/// 0 for a source build.
const int kHostdBuild = int.fromEnvironment('AURA_HOSTD_BUILD');

/// Base of the GitHub Releases download URLs the update feed lives under. The manifest for a
/// channel is `<base>/channel-<channel>/hostd-update.json`, its signature the same URL + `.sig`.
const String kUpdateFeedBase = String.fromEnvironment(
  'AURA_UPDATE_FEED_BASE',
  defaultValue: 'https://github.com/AUREON-Technology/AURA-AI/releases/download',
);

/// Base64 (standard alphabet) of the raw 32-byte Ed25519 public key the update manifest must be
/// signed with. Empty: updates fail closed -- nothing is downloaded or installed.
const String kUpdatePublicKey = String.fromEnvironment('AURA_UPDATE_PUBLIC_KEY');

/// Whether this binary came from CI with a version baked in.
bool get isSourceBuild => kHostdBuild == 0;

/// One line for `aura_hostd --version`: `aura_hostd 3.0.1 (build 1234)` or
/// `aura_hostd source build`.
String versionLine({String version = kHostdVersion, int build = kHostdBuild}) =>
    build == 0 ? 'aura_hostd source build' : 'aura_hostd ${version.isEmpty ? '?' : version} (build $build)';
