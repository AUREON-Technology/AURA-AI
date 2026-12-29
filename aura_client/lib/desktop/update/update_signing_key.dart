/// The public half of the key that signs every update manifest (F18): `desktop-update.json`,
/// `android-update.json` and the daemon's `hostd-update.json`.
///
/// `deploy_app.ps1` signs the manifest bytes with the private half, which stays on the owner's PC (the
/// manual workflows use a copy in GitHub's `release-train` and `release` environments)
/// and publishes the signature next to it as `<manifest>.sig`: Ed25519 over the exact manifest
/// bytes, base64 (standard alphabet). The app refuses any update whose manifest does not verify
/// against this key -- so a release whose files and checksums were swapped together, which the
/// SHA-256 alone cannot catch, is not installed.
///
/// The key is baked in at build time (`--dart-define=AURA_UPDATE_PUBLIC_KEY=...`). **A build without it
/// fails closed**: no update is offered, and the check reports why. Neither the script nor the
/// workflows publish such a build. Rotating the key means shipping a build with the new key before signing with the new
/// private key.
library;

/// Not a key: verification fails closed while this is the configured value.
const String kUpdateSigningKeyPlaceholder = 'UNSET-generate-an-ed25519-keypair-and-paste-the-public-key';

/// Base64 (standard alphabet) of the raw 32-byte Ed25519 public key.
const String kUpdateSigningPublicKeyBase64 =
    String.fromEnvironment('AURA_UPDATE_PUBLIC_KEY', defaultValue: kUpdateSigningKeyPlaceholder);
