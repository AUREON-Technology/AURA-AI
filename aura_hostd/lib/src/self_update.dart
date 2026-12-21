/// Self-update for a daemon installed on its own (`aura_hostd update`).
///
/// A daemon bundled with the desktop app is never touched here: the desktop app's installer
/// replaces it (`aura_client/lib/desktop/update/desktop_update.dart`). This covers the standalone
/// binary, e.g. one installed on a Linux server or a Mac without the desktop app.
///
/// * **Feed.** GitHub Releases: `<kUpdateFeedBase>/channel-<channel>/hostd-update.json` and its
///   signature at the same URL + `.sig`. Channels are `stable` and `preview`.
/// * **Authenticity.** The signature (base64 of a 64-byte Ed25519 signature over the manifest's
///   exact bytes) is verified against the key compiled into this build ([kUpdatePublicKey])
///   *before* the manifest is parsed. No key configured: nothing is trusted, updates fail closed.
/// * **Integrity.** The binary is hashed as it streams to `<exe>.download`; a SHA-256 or size
///   mismatch deletes it.
/// * **Decision.** Builds, not version strings, are compared: a newer build is offered; an older
///   one only when the manifest says `"rollback": true` (the owner rolled the channel back).
/// * **Swap.** The running exe is renamed to `<exe>.old` and the download renamed into its place.
///   Both POSIX and Windows allow renaming a running executable. The running process keeps the
///   old code until it is restarted; this never stops another process. `--rollback` swaps
///   `<exe>.old` back.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:ffi' show Abi;
import 'dart:io';

import 'package:crypto/crypto.dart';
import 'package:cryptography/cryptography.dart' as ed;
import 'package:http/http.dart' as http;
import 'package:path/path.dart' as p;

import 'version.dart';

/// The update channels a daemon may follow.
const List<String> kUpdateChannels = ['stable', 'preview'];

/// The channel when none was ever chosen.
const String kDefaultUpdateChannel = 'stable';

/// The only manifest schema this daemon reads.
const int kHostdManifestSchema = 2;

/// `aura_hostd update --check` exit code when an update is available (0 when there is none).
const int kExitUpdateAvailable = 10;

/// Exit code when self-update is refused for this binary (bundled, `dart run`, source build).
const int kExitUpdateRefused = 2;

class UpdateFormatException implements Exception {
  UpdateFormatException(this.message);
  final String message;
  @override
  String toString() => 'UpdateFormatException: $message';
}

class UpdateSignatureException implements Exception {
  UpdateSignatureException(this.message);
  final String message;
  @override
  String toString() => 'UpdateSignatureException: $message';
}

class UpdateIntegrityException implements Exception {
  UpdateIntegrityException(this.message);
  final String message;
  @override
  String toString() => 'UpdateIntegrityException: $message';
}

/// The feed could not be read, or the swap could not be done.
class UpdateFailedException implements Exception {
  UpdateFailedException(this.message);
  final String message;
  @override
  String toString() => 'UpdateFailedException: $message';
}

/// The manifest key for an [abi], or `null` where no daemon build is published.
String? hostdPlatformKey([Abi? abi]) {
  switch (abi ?? Abi.current()) {
    case Abi.windowsX64:
      return 'windows-x64';
    case Abi.linuxX64:
      return 'linux-x64';
    case Abi.macosArm64:
      return 'macos-arm64';
    case Abi.macosX64:
      return 'macos-x64';
    default:
      return null;
  }
}

/// The manifest URL for [channel] under [feedBase].
Uri hostdManifestUrl(String feedBase, String channel) {
  final base = feedBase.endsWith('/') ? feedBase.substring(0, feedBase.length - 1) : feedBase;
  return Uri.parse('$base/channel-$channel/hostd-update.json');
}

/// Where the manifest's signature is published: the manifest URL plus `.sig`.
Uri hostdManifestSignatureUrl(Uri manifestUrl) => Uri.parse('$manifestUrl.sig');

List<int>? _decodeBase64(String text) {
  if (text.isEmpty) return null;
  try {
    return base64.decode(text);
  } on FormatException {
    return null;
  }
}

/// Whether [publicKeyBase64] is a usable raw 32-byte Ed25519 key.
bool isUsableUpdateKey(String publicKeyBase64) => _decodeBase64(publicKeyBase64.trim())?.length == 32;

/// Verifies [signatureText] (base64 of a 64-byte Ed25519 signature) over exactly [manifestBytes]
/// with [publicKeyBase64]. Throws [UpdateSignatureException] on anything short of a valid
/// signature, including a key that is not configured.
Future<void> verifyManifestSignature(List<int> manifestBytes, String signatureText, String publicKeyBase64) async {
  final key = _decodeBase64(publicKeyBase64.trim());
  if (key == null || key.length != 32) {
    throw UpdateSignatureException('no update signing key is configured in this build');
  }
  final signature = _decodeBase64(signatureText.trim());
  if (signature == null || signature.length != 64) {
    throw UpdateSignatureException('the manifest signature is malformed');
  }
  final bool valid;
  try {
    valid = await ed.Ed25519().verify(
      manifestBytes,
      signature: ed.Signature(signature, publicKey: ed.SimplePublicKey(key, type: ed.KeyPairType.ed25519)),
    );
  } catch (e) {
    throw UpdateSignatureException('the manifest signature could not be checked: $e');
  }
  if (!valid) throw UpdateSignatureException('the manifest signature does not match the release key');
}

class HostdUpdateAsset {
  const HostdUpdateAsset({required this.url, required this.sha256, this.size});

  final Uri url;
  final String sha256;
  final int? size;
}

/// `hostd-update.json`, schema 2.
class HostdUpdateManifest {
  const HostdUpdateManifest({
    required this.version,
    required this.build,
    required this.channel,
    required this.platforms,
    this.commit,
    this.rollback = false,
  });

  final String version;
  final int build;
  final String channel;
  final String? commit;
  final bool rollback;
  final Map<String, HostdUpdateAsset> platforms;

  static final _sha256 = RegExp(r'^[0-9a-f]{64}$');
  static final _version = RegExp(r'^\d+\.\d+\.\d+([-+][0-9A-Za-z.-]+)?$');

  /// Parses a manifest whose signature has already been verified. Refuses anything this daemon
  /// would not act on safely.
  factory HostdUpdateManifest.fromJson(Map<String, dynamic> json) {
    if (json['schema'] != kHostdManifestSchema) {
      throw UpdateFormatException('unsupported manifest schema ${json['schema']}');
    }
    if (json['kind'] != 'hostd') throw UpdateFormatException('manifest is not for aura_hostd (kind ${json['kind']})');
    final version = json['version'];
    if (version is! String || !_version.hasMatch(version)) throw UpdateFormatException('bad version $version');
    final build = json['build'];
    if (build is! int || build <= 0) throw UpdateFormatException('bad build $build');
    final channel = json['channel'];
    if (channel is! String || !kUpdateChannels.contains(channel)) throw UpdateFormatException('bad channel $channel');
    final commit = json['commit'];
    final rawPlatforms = json['platforms'];
    if (rawPlatforms is! Map || rawPlatforms.isEmpty) throw UpdateFormatException('no platforms');
    final platforms = <String, HostdUpdateAsset>{};
    for (final entry in rawPlatforms.entries) {
      final asset = entry.value;
      if (asset is! Map) throw UpdateFormatException('bad asset for ${entry.key}');
      final url = Uri.tryParse('${asset['url']}');
      if (url == null || url.scheme != 'https' || url.host.isEmpty) {
        throw UpdateFormatException('${entry.key}: asset URL must be https');
      }
      final hash = asset['sha256'];
      if (hash is! String || !_sha256.hasMatch(hash.toLowerCase())) {
        throw UpdateFormatException('${entry.key}: bad sha256');
      }
      final size = asset['size'];
      if (size != null && (size is! int || size <= 0)) throw UpdateFormatException('${entry.key}: bad size');
      platforms['${entry.key}'] = HostdUpdateAsset(url: url, sha256: hash.toLowerCase(), size: size as int?);
    }
    return HostdUpdateManifest(
      version: version,
      build: build,
      channel: channel,
      commit: commit is String && commit.isNotEmpty ? commit : null,
      rollback: json['rollback'] == true,
      platforms: platforms,
    );
  }
}

/// An update this build should take.
class HostdUpdate {
  const HostdUpdate({required this.manifest, required this.asset, required this.isRollback});

  final HostdUpdateManifest manifest;
  final HostdUpdateAsset asset;

  /// The channel was rolled back on purpose: this build is older than the running one.
  final bool isRollback;

  String get version => manifest.version;
  int get build => manifest.build;
}

/// Whether [manifest] has something for [currentBuild] on [platformKey]: a newer build, or an
/// older one only when the manifest is a deliberate rollback. The same build is never offered.
HostdUpdate? decideHostdUpdate(int currentBuild, HostdUpdateManifest manifest, String platformKey) {
  final asset = manifest.platforms[platformKey];
  if (asset == null) return null;
  if (manifest.build > currentBuild) return HostdUpdate(manifest: manifest, asset: asset, isRollback: false);
  if (manifest.rollback && manifest.build < currentBuild) {
    return HostdUpdate(manifest: manifest, asset: asset, isRollback: true);
  }
  return null;
}

/// Why this binary must not update itself, or `null` when it may. [executablePath] is
/// `Platform.resolvedExecutable` in production.
String? selfUpdateRefusal({required String executablePath, required int build}) {
  // Split on either separator so a Windows path reads the same on every host.
  final name = p.withoutExtension(executablePath.split(RegExp(r'[\\/]')).last).toLowerCase();
  if (name == 'dart' || name == 'dartaotruntime') {
    return 'aura_hostd is running under `dart run` (a source checkout); pull and rebuild it '
        'instead -- self-update only replaces a released binary.';
  }
  final dir = p.dirname(executablePath);
  for (final sibling in const ['aura_client.exe', 'aura_client']) {
    if (File(p.join(dir, sibling)).existsSync()) {
      return 'this aura_hostd is bundled with the AURA desktop app; the desktop app updates it.';
    }
  }
  if (build == 0) {
    return 'this is a source build of aura_hostd (no version or build number baked in), so it '
        'cannot tell which release it is; install a released binary, or rebuild from source.';
  }
  return null;
}

typedef MakeExecutable = Future<void> Function(String path);

Future<void> _chmodExecutable(String path) async {
  if (Platform.isWindows) return;
  final result = await Process.run('chmod', ['755', path]);
  if (result.exitCode != 0) {
    throw UpdateFailedException('could not make $path executable: ${result.stderr}');
  }
}

/// Checks the feed, downloads and swaps in a build, or rolls back. Every dependency is injectable
/// for tests: the HTTP client, the executable path, the build, the key and the platform key.
class HostdSelfUpdater {
  HostdSelfUpdater({
    http.Client? client,
    String? executablePath,
    this.currentBuild = kHostdBuild,
    this.currentVersion = kHostdVersion,
    this.feedBase = kUpdateFeedBase,
    this.publicKey = kUpdatePublicKey,
    String? platformKey,
    MakeExecutable? makeExecutable,
  })  : _client = client ?? http.Client(),
        executablePath = executablePath ?? Platform.resolvedExecutable,
        platformKey = platformKey ?? hostdPlatformKey(),
        _makeExecutable = makeExecutable ?? _chmodExecutable;

  final http.Client _client;
  final String executablePath;
  final int currentBuild;
  final String currentVersion;
  final String feedBase;
  final String publicKey;
  final String? platformKey;
  final MakeExecutable _makeExecutable;

  String get downloadPath => '$executablePath.download';
  String get oldPath => '$executablePath.old';

  /// Why this binary may not update itself, or `null`.
  String? refusal() {
    final reason = selfUpdateRefusal(executablePath: executablePath, build: currentBuild);
    if (reason != null) return reason;
    if (platformKey == null) return 'no aura_hostd build is published for this platform (${Abi.current()}).';
    return null;
  }

  /// Fetches and verifies [channel]'s manifest, and returns the update to take, or `null`.
  Future<HostdUpdate?> check(String channel) async {
    if (!kUpdateChannels.contains(channel)) throw ArgumentError.value(channel, 'channel');
    // Fail closed before touching the network: without a key nothing could be trusted anyway.
    if (!isUsableUpdateKey(publicKey)) {
      throw UpdateSignatureException('no update signing key is configured in this build');
    }
    final manifestUrl = hostdManifestUrl(feedBase, channel);
    final response = await _client.get(manifestUrl);
    if (response.statusCode == 404) {
      throw UpdateFailedException('no $channel release has been published yet ($manifestUrl)');
    }
    if (response.statusCode != 200) {
      throw UpdateFailedException('update manifest returned HTTP ${response.statusCode}');
    }
    final signature = await _client.get(hostdManifestSignatureUrl(manifestUrl));
    if (signature.statusCode != 200) {
      throw UpdateSignatureException('no manifest signature published (HTTP ${signature.statusCode})');
    }
    // The exact bytes as downloaded: re-encoding parsed JSON would not be what was signed.
    final manifestBytes = response.bodyBytes;
    await verifyManifestSignature(manifestBytes, signature.body, publicKey);
    final Object? decoded;
    try {
      decoded = jsonDecode(utf8.decode(manifestBytes));
    } on FormatException catch (e) {
      throw UpdateFormatException('manifest is not JSON: ${e.message}');
    }
    if (decoded is! Map<String, dynamic>) throw UpdateFormatException('manifest is not an object');
    final manifest = HostdUpdateManifest.fromJson(decoded);
    if (manifest.channel != channel) {
      throw UpdateFormatException('the $channel feed served a ${manifest.channel} manifest');
    }
    final key = platformKey;
    if (key == null) return null;
    return decideHostdUpdate(currentBuild, manifest, key);
  }

  /// Streams [update]'s binary to [downloadPath], hashing it as it goes. A hash or size mismatch
  /// deletes the file and throws [UpdateIntegrityException].
  Future<File> download(HostdUpdate update, {void Function(int received, int? total)? onProgress}) async {
    final file = File(downloadPath);
    final response = await _client.send(http.Request('GET', update.asset.url));
    if (response.statusCode != 200) {
      throw UpdateFailedException('update download returned HTTP ${response.statusCode}');
    }
    final expectedSize = update.asset.size;
    final sink = file.openWrite();
    final hashOutput = _Accumulator<Digest>();
    final hasher = sha256.startChunkedConversion(hashOutput);
    var received = 0;
    var tooBig = false;
    try {
      await for (final chunk in response.stream) {
        received += chunk.length;
        if (expectedSize != null && received > expectedSize) {
          tooBig = true;
          break;
        }
        hasher.add(chunk);
        sink.add(chunk);
        onProgress?.call(received, expectedSize ?? response.contentLength);
      }
    } catch (e) {
      hasher.close();
      await sink.close();
      if (file.existsSync()) file.deleteSync();
      throw UpdateFailedException('update download failed: $e');
    }
    hasher.close();
    await sink.close();
    final actual = hashOutput.events.single.toString();
    if (tooBig || (expectedSize != null && received != expectedSize) || actual != update.asset.sha256) {
      if (file.existsSync()) file.deleteSync();
      throw UpdateIntegrityException('downloaded file does not match the release checksum');
    }
    return file;
  }

  /// Moves the running exe to [oldPath] (replacing any earlier one) and [download] into its place.
  /// On failure the original exe is put back where possible.
  Future<void> swapIn(File download) async {
    final exe = File(executablePath);
    final old = File(oldPath);
    if (old.existsSync()) {
      try {
        old.deleteSync();
      } on FileSystemException catch (e) {
        throw UpdateFailedException('could not remove the previous backup $oldPath (is an older '
            'aura_hostd still running from it? restart the daemon first): ${e.message}');
      }
    }
    try {
      await _makeExecutable(download.path);
    } catch (e) {
      if (download.existsSync()) download.deleteSync();
      rethrow;
    }
    try {
      exe.renameSync(oldPath);
    } on FileSystemException catch (e) {
      throw UpdateFailedException('could not move the running binary aside: ${e.message}');
    }
    try {
      download.renameSync(executablePath);
    } on FileSystemException catch (e) {
      try {
        File(oldPath).renameSync(executablePath);
      } catch (_) {}
      throw UpdateFailedException('could not move the new binary into place: ${e.message}');
    }
  }

  /// Swaps [oldPath] and the exe, so a second rollback undoes the first. Returns false when there
  /// is no [oldPath] to go back to.
  bool rollback() {
    final old = File(oldPath);
    if (!old.existsSync()) return false;
    final aside = '$executablePath.rollback-$pid';
    try {
      File(executablePath).renameSync(aside);
    } on FileSystemException catch (e) {
      throw UpdateFailedException('could not move the running binary aside: ${e.message}');
    }
    try {
      old.renameSync(executablePath);
    } on FileSystemException catch (e) {
      try {
        File(aside).renameSync(executablePath);
      } catch (_) {}
      throw UpdateFailedException('could not restore $oldPath: ${e.message}');
    }
    File(aside).renameSync(oldPath);
    return true;
  }

  void close() => _client.close();
}

/// Collects a chunked conversion's output, kept local so no `package:convert` dependency is needed.
class _Accumulator<T> implements Sink<T> {
  final List<T> events = [];
  @override
  void add(T event) => events.add(event);
  @override
  void close() {}
}

/// `aura_hostd update [--channel stable|preview] [--check] [--rollback]`. Returns the exit code.
///
/// * 0: up to date, or the update/rollback was applied (restart the daemon to use it).
/// * [kExitUpdateAvailable] (10): `--check` found an update.
/// * 1: the check or the update failed (network, signature, checksum, file swap).
/// * [kExitUpdateRefused] (2): this binary does not update itself (bundled with the desktop app,
///   running under `dart run`, a source build, or no build for this platform).
/// * 64: bad arguments.
Future<int> runUpdateCommand(
  List<String> args, {
  required String? savedChannel,
  required void Function(String channel) saveChannel,
  HostdSelfUpdater? updater,
  void Function(String line)? out,
  void Function(String line)? err,
}) async {
  final print = out ?? stdout.writeln;
  final printErr = err ?? stderr.writeln;
  var check = false;
  var rollback = false;
  String? channel;
  for (var i = 0; i < args.length; i++) {
    final arg = args[i];
    if (arg == '--check') {
      check = true;
    } else if (arg == '--rollback') {
      rollback = true;
    } else if (arg == '--channel' && i + 1 < args.length) {
      channel = args[++i];
    } else if (arg.startsWith('--channel=')) {
      channel = arg.substring('--channel='.length);
    } else {
      printErr('Usage: aura_hostd update [--channel stable|preview] [--check] [--rollback]');
      return 64;
    }
  }
  if (channel != null && !kUpdateChannels.contains(channel)) {
    printErr('Unknown channel "$channel": use ${kUpdateChannels.join(' or ')}.');
    return 64;
  }
  if (check && rollback) {
    printErr('--check and --rollback cannot be used together.');
    return 64;
  }

  final self = updater ?? HostdSelfUpdater();
  try {
    final refusal = self.refusal();
    if (refusal != null) {
      printErr('Not updating: $refusal');
      return kExitUpdateRefused;
    }
    if (channel != null && channel != savedChannel) {
      saveChannel(channel);
      print('Update channel set to $channel.');
    }
    final effective = channel ?? savedChannel ?? kDefaultUpdateChannel;

    if (rollback) {
      if (!self.rollback()) {
        printErr('Nothing to roll back to: ${self.oldPath} does not exist.');
        return 1;
      }
      print('Rolled back: ${self.executablePath} is the previous binary again (the replaced one '
          'is kept as ${self.oldPath}). Restart the running daemon to use it.');
      return 0;
    }

    final current = versionLine(version: self.currentVersion, build: self.currentBuild);
    final update = await self.check(effective);
    if (update == null) {
      print('$current is up to date on the $effective channel.');
      return 0;
    }
    final what = '${update.version} (build ${update.build})';
    final verb = update.isRollback ? 'roll back to' : 'update to';
    if (check) {
      print('$current: would $verb $what from the $effective channel.');
      return kExitUpdateAvailable;
    }
    print('Downloading $what from the $effective channel...');
    final file = await self.download(update);
    await self.swapIn(file);
    print('${update.isRollback ? 'Rolled back' : 'Updated'} to $what. The previous binary is kept as '
        '${self.oldPath} (`aura_hostd update --rollback` restores it). Restart the running daemon '
        'to use the new build.');
    return 0;
  } on UpdateSignatureException catch (e) {
    printErr('Update refused: ${e.message}');
    return 1;
  } on UpdateFormatException catch (e) {
    printErr('Update refused: ${e.message}');
    return 1;
  } on UpdateIntegrityException catch (e) {
    printErr('Update refused: ${e.message}');
    return 1;
  } on UpdateFailedException catch (e) {
    printErr('Update failed: ${e.message}');
    return 1;
  } on http.ClientException catch (e) {
    printErr('Update failed: ${e.message}');
    return 1;
  } on SocketException catch (e) {
    printErr('Update failed: ${e.message}');
    return 1;
  } finally {
    if (updater == null) self.close();
  }
}

/// While `aura_hostd run` serves: checks [channel]'s feed after [firstDelay] and then every
/// [interval], and only logs `update available: build N` -- it never downloads or applies
/// anything. Returns `null` (nothing scheduled) for a source build, a binary that may not update
/// itself (bundled, `dart run`), or a build with no signing key. Cancel the returned timer to stop.
Timer? startBackgroundUpdateCheck({
  required String Function() channel,
  required void Function(String line) log,
  HostdSelfUpdater Function()? makeUpdater,
  Duration firstDelay = const Duration(minutes: 5),
  Duration interval = const Duration(days: 1),
}) {
  final probe = (makeUpdater ?? HostdSelfUpdater.new)();
  final skip = probe.currentBuild == 0 || probe.refusal() != null || !isUsableUpdateKey(probe.publicKey);
  probe.close();
  if (skip) return null;

  var running = false;
  Future<void> runOnce() async {
    if (running) return;
    running = true;
    final updater = (makeUpdater ?? HostdSelfUpdater.new)();
    try {
      final update = await updater.check(channel());
      if (update != null) {
        log('update available: build ${update.build} (${update.version}'
            '${update.isRollback ? ', a rollback' : ''}) -- run `aura_hostd update` to install it');
      }
    } catch (e) {
      log('update check failed: $e');
    } finally {
      updater.close();
      running = false;
    }
  }

  Timer? periodic;
  final first = Timer(firstDelay, () {
    runOnce();
    periodic = Timer.periodic(interval, (_) => runOnce());
  });
  return _ChainedTimer(first, () => periodic);
}

/// A [Timer] that cancels the first-delay timer and, once started, the periodic one.
class _ChainedTimer implements Timer {
  _ChainedTimer(this._first, this._periodic);

  final Timer _first;
  final Timer? Function() _periodic;

  @override
  void cancel() {
    _first.cancel();
    _periodic()?.cancel();
  }

  @override
  bool get isActive => _first.isActive || (_periodic()?.isActive ?? false);

  @override
  int get tick => _first.tick;
}
