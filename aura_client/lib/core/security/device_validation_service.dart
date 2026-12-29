import 'dart:convert';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;

import '../config/backend_url_policy.dart';
import '../config/config.dart';
import '../platform/client_language.dart';
import '../platform/device_timezone.dart';
import 'app_attest_client.dart';
import 'hardware_attestation_client.dart';
import 'play_integrity_client.dart';

/// The headers that describe this device to the backend.
///
/// Every ordinary API call takes [requestHeaders]: platform, language and time zone. Only the
/// sign-in exchange (`POST /api/v3/auth/token`) also carries a device attestation
/// ([getAttestationHeaders]), because it is the one call the backend checks it on
/// (`services/security.py`, `verify_token`). Asking Google for one with every call used up Play
/// Integrity's limit of five a minute per install, and then sign-in itself got none.
///
/// Debug builds talking to a local gateway send `aura_dev_attestation`.
/// A debug APK aimed at production (`run_client_device.ps1`) must request
/// real Play Integrity / App Attest — staging/production refuse mock tokens.
class DeviceValidationService {
  static const String devToken = 'aura_dev_attestation';
  static const String unsupportedMarker = 'aura_attestation_unsupported';

  static Future<DeviceAttestation> resolve({
    bool? debugMode,
    String? platform,
    HardwareAttestationClient? client,
    String? backendUrl,
    http.Client? httpClient,
  }) async {
    final isDebug = debugMode ?? kDebugMode;
    final platformName = platform ?? _platformName();
    final targetUrl = backendUrl ?? AppConfig.backendUrl;
    final useDebugMock =
        isDebug && !BackendUrlPolicy.isSafeForRelease(targetUrl);

    if (useDebugMock) {
      return DeviceAttestation(
        platform: platformName,
        token: devToken,
        isHardwareAttestation: false,
        isDebugBypass: true,
      );
    }

    final sdk = client ?? _defaultClient(platformName);
    String? hardwareToken;
    String? nonce;
    if (sdk != null) {
      // Server-issued so the backend's replay-protection cache (H1) has
      // something to correlate this attestation call against — a
      // purely client-generated nonce can never be checked server-side.
      nonce = await _serverNonce(backendUrl: backendUrl, httpClient: httpClient);
      try {
        hardwareToken = await sdk.requestToken(nonce: nonce);
      } catch (error) {
        // An attestation SDK that fails must degrade to `unsupportedMarker`, never propagate: a
        // throw here would read as "could not reach AURA" at sign-in, with the real cause only in
        // a log.
        // "The SDK could not produce a token" is already a first-class outcome below (the
        // `hasHardware` branch), and PlayIntegrityClient/AppAttestClient each already return null
        // for the two failure modes they anticipated (MissingPluginException, PlatformException);
        // this closes the gap for every mode they did not -- a Play Services build that throws
        // something else, a channel that isn't there at all. The marker sent is identical to the
        // no-token case, so the backend's decision about what to accept is unchanged.
        debugPrint('Device attestation SDK failed for $platformName: $error');
        hardwareToken = null;
      }
    }

    final hasHardware = hardwareToken != null && hardwareToken.isNotEmpty;
    return DeviceAttestation(
      platform: platformName,
      token: hasHardware ? hardwareToken : unsupportedMarker,
      isHardwareAttestation: hasHardware,
      isDebugBypass: false,
      nonce: hasHardware ? nonce : null,
    );
  }

  /// What every API call but the sign-in exchange sends about this device. No attestation, no
  /// nonce, no call to Google, Apple or the backend.
  static Future<Map<String, String>> requestHeaders({String? platform}) async {
    final headers = {
      'X-Device-Platform': platform ?? _platformName(),
      // The language the app shows, so the backend answers in it (see client_language.dart).
      clientLanguageHeader: ClientLanguage.current(),
    };
    // The user's own zone, so the assistant's calendar and task tools read "14:30" as theirs
    // (audit AG-002). Omitted, not sent empty, when the platform cannot say.
    final zone = await ClientTimezone.current();
    if (zone != null) headers[clientTimezoneHeader] = zone;
    return headers;
  }

  /// [requestHeaders] plus a device attestation, for `POST /api/v3/auth/token` only.
  ///
  /// Always a fresh server nonce and a fresh attestation: the backend consumes the nonce there
  /// (`services/security.py`, `nonce_replay`), so a reused one would be refused as an unverified
  /// device on the next sign-in (audit INT-011).
  static Future<Map<String, String>> getAttestationHeaders({
    bool? debugMode,
    String? platform,
    HardwareAttestationClient? client,
    String? backendUrl,
    http.Client? httpClient,
  }) async {
    final attestation = await resolve(
      debugMode: debugMode,
      platform: platform,
      client: client,
      backendUrl: backendUrl,
      httpClient: httpClient,
    );
    return {
      ...await requestHeaders(platform: attestation.platform),
      'X-Device-Attestation': attestation.token,
      if (attestation.nonce != null) 'X-Device-Attestation-Nonce': attestation.nonce!,
    };
  }

  /// Fetches a single-use nonce from POST /api/v3/auth/nonce to bind into
  /// the attestation SDK call. Falls back to a locally-generated nonce on
  /// any network failure so a backend hiccup degrades to today's
  /// (unreplay-protected) behaviour rather than blocking attestation
  /// entirely -- the server-side check only runs when a nonce is present.
  static Future<String> _serverNonce({String? backendUrl, http.Client? httpClient}) async {
    try {
      final url = "${backendUrl ?? AppConfig.backendUrl}/api/v3/auth/nonce";
      final uri = Uri.parse(url);
      final sent = httpClient != null ? httpClient.post(uri) : http.post(uri);
      final response = await sent.timeout(const Duration(seconds: 5));
      if (response.statusCode == 200) {
        final body = jsonDecode(response.body) as Map<String, dynamic>;
        final nonce = body['nonce'] as String?;
        if (nonce != null && nonce.isNotEmpty) return nonce;
      }
    } catch (_) {
      // Network error, timeout, or malformed response — fall through.
    }
    return _freshNonce();
  }

  static HardwareAttestationClient? _defaultClient(String platform) {
    switch (platform) {
      case 'android':
        return PlayIntegrityClient();
      case 'ios':
        return AppAttestClient();
      default:
        return null;
    }
  }

  static String _freshNonce() {
    final random = Random.secure();
    final bytes = List<int>.generate(16, (_) => random.nextInt(256));
    return base64UrlEncode(bytes);
  }

  static String _platformName() {
    if (kIsWeb) return 'web';
    switch (defaultTargetPlatform) {
      case TargetPlatform.android:
        return 'android';
      case TargetPlatform.iOS:
        return 'ios';
      case TargetPlatform.windows:
        return 'windows';
      case TargetPlatform.macOS:
        return 'macos';
      case TargetPlatform.linux:
        return 'linux';
      default:
        return 'unknown';
    }
  }
}

class DeviceAttestation {
  final String platform;
  final String token;
  final bool isHardwareAttestation;
  final bool isDebugBypass;

  /// The server-issued nonce bound into [token], when a hardware attestation
  /// was actually produced. Echoed back as X-Device-Attestation-Nonce so the
  /// backend's replay-protection cache can check it (H1).
  final String? nonce;

  const DeviceAttestation({
    required this.platform,
    required this.token,
    required this.isHardwareAttestation,
    required this.isDebugBypass,
    this.nonce,
  });
}
