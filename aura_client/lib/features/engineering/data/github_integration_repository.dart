import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

/// `GET /api/v3/integrations/github/status` -- whether the signed-in user has connected a
/// personal GitHub account through the engineer agent's OAuth flow. Distinct from whatever admin
/// PAT the deployment may also have configured (`AURA_GITHUB_TOKEN`): this is per-user state, so
/// it can only ever say yes/no for the caller, never "GitHub is enabled for this deployment".
class GithubConnectionStatus {
  final bool connected;
  final String? githubLogin;
  final String? scopes;
  final DateTime? connectedAt;

  /// Whether the Engineer's GitHub tools can actually use the stored connection (audit G-03).
  /// `connected` only says a token is stored; it may have expired or been revoked. A backend that
  /// does not send `usable` yet is an older one, whose "connected" is all there is to go on, so a
  /// missing field counts as usable.
  final bool usable;

  /// Why [usable] is false, as the server names it (free-form, may be absent).
  final String? reason;

  const GithubConnectionStatus({
    required this.connected,
    this.githubLogin,
    this.scopes,
    this.connectedAt,
    this.usable = true,
    this.reason,
  });

  /// Connected on paper, but the tools cannot use it: the person has to connect again.
  bool get needsReconnect => connected && !usable;

  factory GithubConnectionStatus.fromJson(Map<String, dynamic> json) {
    return GithubConnectionStatus(
      connected: json['connected'] == true,
      githubLogin: json['github_login']?.toString(),
      scopes: json['scopes']?.toString(),
      connectedAt: DateTime.tryParse(json['connected_at']?.toString() ?? ''),
      usable: json['usable'] != false,
      reason: json['reason']?.toString(),
    );
  }

  static const disconnected = GithubConnectionStatus(connected: false);
}

/// `autoDispose` so the connection page always re-checks on open rather than showing a stale
/// "not connected" from before the user finished the browser round trip.
///
/// All three calls here go through [AuraApiClient] (INT-024): attestation headers, one retry on
/// 401, a deadline, and a typed [AuraApiError] on failure.
///
/// No automatic retry: Riverpod would otherwise re-run a failed check several times in a second and
/// stay "loading", which hides the page's own Retry and makes one failed poll look like a burst
/// of failures. The page polls and retries on its own terms.
final githubConnectionStatusProvider =
    FutureProvider.autoDispose<GithubConnectionStatus>(retry: (_, _) => null, (ref) async {
  final decoded = await ref.read(auraApiClientProvider).json(
        method: 'GET',
        path: '/api/v3/integrations/github/status',
      );
  return GithubConnectionStatus.fromJson(decoded);
});

/// `GET /api/v3/integrations/github/connect` -- returns the GitHub authorization URL to open in
/// a system browser. Deliberately a plain fetch-and-return rather than following a server-side
/// redirect: the backend authenticates this call by bearer JWT, which a browser navigation would
/// not carry, so the client has to be the one to open the URL it gets back.
///
/// Takes the [AuraApiClient] rather than a Riverpod `Ref` -- this is called from a
/// `ConsumerState`'s `WidgetRef` as well as from providers, and both can read
/// [auraApiClientProvider].
Future<String> fetchGithubAuthorizeUrl(AuraApiClient api) async {
  final decoded = await api.json(
    method: 'GET',
    path: '/api/v3/integrations/github/connect',
  );
  final url = decoded['authorize_url']?.toString();
  if (url == null || url.isEmpty) {
    throw Exception('Server did not return a GitHub authorization URL.');
  }
  // The URL is opened in a browser: only a plain https link may be (no javascript:, data:, file:
  // or a custom app scheme a server response could smuggle in).
  if (!isHttpsUrl(url)) {
    throw Exception('Server returned a GitHub authorization URL that is not https.');
  }
  return withAccountPicker(url);
}

/// True for an absolute `https://host/...` URL: the only kind this page may hand to the browser.
bool isHttpsUrl(String url) {
  final uri = Uri.tryParse(url);
  return uri != null && uri.scheme == 'https' && uri.host.isNotEmpty;
}

/// Adds `prompt=select_account` so GitHub asks which account to use instead of silently reusing
/// the one the browser is signed in to (GitHub-connect audit). The backend's `/connect` builds the URL and
/// does not set `prompt` today; if it ever does, its value stays and nothing is added twice.
String withAccountPicker(String authorizeUrl) {
  final uri = Uri.tryParse(authorizeUrl);
  if (uri == null || uri.queryParameters.containsKey('prompt')) return authorizeUrl;
  return uri.replace(queryParameters: {...uri.queryParameters, 'prompt': 'select_account'}).toString();
}

/// `POST /api/v3/integrations/github/disconnect` -- revokes AURA's stored copy of the token.
/// Does not revoke the GitHub App's own authorization (the user does that from github.com if
/// they want it gone entirely); this only removes what the engineer agent can use.
Future<void> disconnectGithub(AuraApiClient api) async {
  await api.json(
    method: 'POST',
    path: '/api/v3/integrations/github/disconnect',
  );
}

/// A repository the person's linked GitHub account can push to (ADR-064).
class GithubRepository {
  const GithubRepository({required this.fullName, required this.defaultBranch, this.private = false});

  final String fullName;
  final String defaultBranch;
  final bool private;
}

/// `GET /api/v3/integrations/github/repos`: newest push first. Null when no GitHub account is
/// linked (the composer then offers Connect GitHub).
final githubRepositoriesProvider = FutureProvider.autoDispose<List<GithubRepository>?>((ref) async {
  try {
    final decoded = await ref.read(auraApiClientProvider).json(
          method: 'GET',
          path: '/api/v3/integrations/github/repos',
        );
    final rows = decoded['repositories'];
    return [
      for (final r in (rows is List ? rows : const []).whereType<Map>())
        GithubRepository(
          fullName: r['full_name']?.toString() ?? '',
          defaultBranch: r['default_branch']?.toString() ?? 'main',
          private: r['private'] == true,
        ),
    ];
  } on AuraApiError catch (e) {
    if (e.statusCode == 409 && e.error == 'github_not_connected') return null;
    rethrow;
  }
}, retry: (_, _) => null);

/// One branch of a repository, from `GET /api/v3/integrations/github/repos/{owner}/{repo}/branches`.
class GithubBranch {
  const GithubBranch({
    required this.name,
    this.commitSha = '',
    this.isProtected = false,
    this.isDefault = false,
  });

  final String name;
  final String commitSha;
  final bool isProtected;
  final bool isDefault;
}

/// The branches of [fullName] (`owner/name`), default first: what the person picks the
/// Engineer's working branch from. Null when no GitHub account is linked.
Future<List<GithubBranch>?> fetchGithubBranches(AuraApiClient api, String fullName) async {
  try {
    final decoded = await api.json(
      method: 'GET',
      path: '/api/v3/integrations/github/repos/$fullName/branches',
    );
    final rows = decoded['branches'];
    return [
      for (final b in (rows is List ? rows : const []).whereType<Map>())
        GithubBranch(
          name: b['name']?.toString() ?? '',
          commitSha: b['commit_sha']?.toString() ?? '',
          isProtected: b['protected'] == true,
          isDefault: b['is_default'] == true,
        ),
    ];
  } on AuraApiError catch (e) {
    if (e.statusCode == 409 && e.error == 'github_not_connected') return null;
    rethrow;
  }
}

final githubBranchesProvider =
    FutureProvider.autoDispose.family<List<GithubBranch>?, String>((ref, fullName) {
  return fetchGithubBranches(ref.read(auraApiClientProvider), fullName);
}, retry: (_, _) => null);
