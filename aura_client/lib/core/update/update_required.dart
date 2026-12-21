/// The server's minimum app build (docs/guides/app-updates.md, "Minimum app build").
///
/// Every API request of a release-train build carries `X-AURA-Client-Platform` and
/// `X-AURA-Client-Build` ([clientBuildHeaders]). When the owner sets a minimum in the console's
/// App versions page and this build is older, the server answers `426` with
/// `{"error": "client_update_required", "min_build": N, ...}`; [AuraApiClient] reports it here and
/// the app shows the Update required screen instead of failing request by request. The app also
/// reads the public policy once at start ([clientUpdatePolicyCheckProvider]), so the screen shows
/// before the first failed request.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/update/app_build_info.dart';

/// The headers that tell the server which build this is. Empty for a source build or the web
/// (the web app is always the newest), so neither is ever held back.
Map<String, String> clientBuildHeaders({int build = kAppBuild, String? platform}) {
  final name = platform ?? clientPlatformName();
  if (build <= 0 || name == 'web') return const {};
  return {'X-AURA-Client-Platform': name, 'X-AURA-Client-Build': '$build'};
}

/// The minimum build the server asked for, once this build is known to be older; `null` while it
/// is fine.
class UpdateRequiredNotifier extends Notifier<int?> {
  /// Tests stand in for a release build (a test binary is a source build, build 0).
  @visibleForTesting
  static int? currentBuildOverride;

  @override
  int? build() => null;

  /// Records [minBuild] when this build is older than it. Ignores a figure this build meets, so a
  /// stale answer can never lock a current app out.
  void report(int minBuild, {int? currentBuild}) {
    final current = currentBuild ?? currentBuildOverride ?? kAppBuild;
    if (current <= 0 || minBuild <= current) return;
    if (state == null || minBuild > state!) state = minBuild;
  }
}

final updateRequiredProvider = NotifierProvider<UpdateRequiredNotifier, int?>(UpdateRequiredNotifier.new);

/// The `min_build` of a 426 `client_update_required` body, or `null` for any other answer.
int? minBuildFromUpdateRequired(int statusCode, String body) {
  if (statusCode != 426) return null;
  try {
    final decoded = jsonDecode(body);
    if (decoded is! Map || decoded['error'] != 'client_update_required') return null;
    final top = decoded['min_build'];
    if (top is int) return top;
    final details = decoded['details'];
    if (details is Map && details['min_build'] is int) return details['min_build'] as int;
  } catch (_) {}
  return null;
}

/// The minimum build for [platform] in the public policy body, or `null` when there is none.
int? minBuildFromPolicy(Map<String, dynamic> body, String platform) {
  final platforms = body['platforms'];
  if (platforms is! Map) return null;
  final entry = platforms[platform];
  if (entry is! Map) return null;
  final min = entry['min_build'];
  return min is int && min > 0 ? min : null;
}

/// Reads `GET /api/v3/client/update-policy` once per launch (no sign-in needed) and reports a
/// minimum this build misses. Fails quietly: a server that cannot answer still answers 426 later.
final clientUpdatePolicyCheckProvider = FutureProvider<void>((ref) async {
  if (!hasReleaseBuild) return;
  final platform = clientPlatformName();
  if (platform == 'web') return;
  final base = ref.read(backendUrlProvider);
  try {
    final response = await http
        .get(Uri.parse('$base/api/v3/client/update-policy'))
        .timeout(const Duration(seconds: 10));
    if (response.statusCode != 200) return;
    final decoded = jsonDecode(response.body);
    if (decoded is! Map<String, dynamic>) return;
    final min = minBuildFromPolicy(decoded, platform);
    if (min != null) ref.read(updateRequiredProvider.notifier).report(min);
  } catch (error) {
    debugPrint('[UpdatePolicy] could not read the update policy: $error');
  }
});
