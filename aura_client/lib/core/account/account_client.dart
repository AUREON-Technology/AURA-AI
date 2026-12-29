// The signed-in person's own account on this server (audit C7): profile and password
// (`/api/v3/me`), standing model preferences (`/api/v3/me/model-settings`, `/api/v3/models`) and
// usage (`/api/v3/me/usage`, `/api/v3/me/usage/history`). Until this file the app called none of
// them, so a person could not rename themselves, change a password, see which models serve them
// or how much of their plan they had used.
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

int? _int(Object? v) => v is num ? v.toInt() : null;
double? _double(Object? v) => v is num ? v.toDouble() : null;
Map<String, dynamic> _map(Object? v) =>
    v is Map ? v.map((k, value) => MapEntry(k.toString(), value)) : const <String, dynamic>{};

/// `GET /me`. [email] is null while the account has only a placeholder address.
class AccountProfile {
  const AccountProfile({
    required this.id,
    required this.displayName,
    required this.language,
    required this.role,
    this.email,
    this.emailVerified = false,
    this.photoUrl,
    this.timezone,
  });

  final String id;
  final String? email;
  final bool emailVerified;
  final String displayName;
  final String? photoUrl;
  final String language;
  final String? timezone;
  final String role;

  factory AccountProfile.fromJson(Map<String, dynamic> json) => AccountProfile(
        id: json['id']?.toString() ?? '',
        email: json['email'] as String?,
        emailVerified: json['email_verified'] == true,
        displayName: json['display_name']?.toString() ?? '',
        photoUrl: json['photo_url'] as String?,
        language: json['language']?.toString() ?? 'en',
        timezone: json['timezone'] as String?,
        role: json['role']?.toString() ?? 'User',
      );
}

/// What `POST /me/password` answered. The server revoked every session, so the app signs out.
class PasswordChangeResult {
  const PasswordChangeResult({required this.revocationIncomplete});
  final bool revocationIncomplete;
}

/// One model this deployment can serve (`GET /models`). Capabilities and who runs it only.
class CatalogModel {
  const CatalogModel({
    required this.id,
    required this.model,
    required this.local,
    required this.available,
    this.contextWindow,
    this.thirdParty = false,
    this.maxDataClassification,
    this.mayTrainOnPrompts = false,
    this.vision = false,
    this.tools = false,
    this.reasoning = false,
    this.name,
    this.maker,
    this.hostedBy,
    this.goodFor = const [],
    this.pace,
    this.readsDocuments,
    this.coding = true,
    this.backAt,
  });

  final String id;

  /// The model's technical id. For showing, use [displayName].
  final String model;

  /// Its everyday name, who made it and who runs it. Null from an older server.
  final String? name;
  final String? maker;
  final String? hostedBy;

  /// What it is good for, as codes the app translates (`all_round`, `short_questions`, ...).
  final List<String> goodFor;

  /// `fast`, `balanced` or `strong`; null from an older server.
  final String? pace;

  /// Whether a chat that uses the person's documents or memories may go to it. Null: not said.
  final bool? readsDocuments;

  /// Whether it can be chosen for coding work.
  final bool coding;

  /// When a model that is out of requests or budget can answer again; null when it is not.
  final DateTime? backAt;

  String get displayName => name ?? (model.isEmpty ? id : model);
  final bool local;
  final bool available;
  final int? contextWindow;
  final bool thirdParty;
  final String? maxDataClassification;
  final bool mayTrainOnPrompts;
  final bool vision;
  final bool tools;
  final bool reasoning;

  factory CatalogModel.fromJson(Map<String, dynamic> json) {
    final supports = _map(json['supports']);
    final privacy = _map(json['privacy']);
    return CatalogModel(
      id: json['id']?.toString() ?? '',
      model: json['model']?.toString() ?? '',
      local: json['local'] == true,
      available: json['available'] != false,
      contextWindow: _int(json['context_window']),
      thirdParty: privacy['third_party'] == true,
      maxDataClassification: privacy['max_data_classification'] as String?,
      mayTrainOnPrompts: privacy['may_train_on_prompts'] == true,
      vision: supports['vision'] == true,
      tools: supports['tools'] == true,
      reasoning: supports['reasoning'] == true,
      name: _text(json['name']),
      maker: _text(json['maker']),
      hostedBy: _text(json['hosted_by']),
      goodFor: [for (final use in json['good_for'] is List ? json['good_for'] as List : const []) use.toString()],
      pace: _text(json['pace']),
      readsDocuments: json['reads_documents'] as bool?,
      coding: json['coding'] != false,
      backAt: DateTime.tryParse(_text(_map(json['limit'])['retry_at']) ?? ''),
    );
  }

  static String? _text(Object? value) => value is String && value.isNotEmpty ? value : null;
}

/// A person's standing preferences. A null field means "no preference": the server default
/// applies. `PUT` replaces all four, so an edit must send back the ones it does not change.
class ModelPreferences {
  const ModelPreferences({this.routingPolicy, this.requireLocal, this.temperature, this.maxOutputTokens});

  final String? routingPolicy;
  final bool? requireLocal;
  final double? temperature;
  final int? maxOutputTokens;

  factory ModelPreferences.fromJson(Map<String, dynamic> json) => ModelPreferences(
        routingPolicy: json['routing_policy'] as String?,
        requireLocal: json['require_local'] as bool?,
        temperature: _double(json['temperature']),
        maxOutputTokens: _int(json['max_output_tokens']),
      );

  Map<String, dynamic> toJson() => {
        'routing_policy': routingPolicy,
        'require_local': requireLocal,
        'temperature': temperature,
        'max_output_tokens': maxOutputTokens,
      };

  ModelPreferences copyWith({
    Object? routingPolicy = _keep,
    Object? requireLocal = _keep,
  }) =>
      ModelPreferences(
        routingPolicy: identical(routingPolicy, _keep) ? this.routingPolicy : routingPolicy as String?,
        requireLocal: identical(requireLocal, _keep) ? this.requireLocal : requireLocal as bool?,
        temperature: temperature,
        maxOutputTokens: maxOutputTokens,
      );

  bool get isEmpty => routingPolicy == null && requireLocal == null && temperature == null && maxOutputTokens == null;
}

const Object _keep = Object();

/// `GET /me/model-settings` plus `GET /models`, which the page shows together.
class ModelSettingsView {
  const ModelSettingsView({
    required this.settings,
    required this.effective,
    required this.routingPolicies,
    required this.models,
  });

  final ModelPreferences settings;
  /// What applies when a chat names nothing: the stored preference, or the server default.
  final ModelPreferences effective;
  final List<String> routingPolicies;
  final List<CatalogModel> models;

  bool get anyLocalModel => models.any((m) => m.local);
}

/// One of `GET /me/usage`'s `windows` (2026-12-20): this hour, today or this month. An allowed of 0
/// means that window has no limit.
class UsageWindow {
  const UsageWindow({
    required this.name,
    required this.messagesUsed,
    required this.messagesAllowed,
    this.tokensUsed,
    this.tokensAllowed,
    this.resetsAt,
  });

  /// `hour`, `day` or `month`.
  final String name;
  final int messagesUsed;
  final int messagesAllowed;
  final int? tokensUsed;
  final int? tokensAllowed;
  final DateTime? resetsAt;

  static List<UsageWindow> listFrom(Object? raw) {
    if (raw is! Map) return const [];
    return [
      for (final name in const ['hour', 'day', 'month'])
        if (raw[name] case final Map w)
          UsageWindow(
            name: name,
            messagesUsed: _int(_map(w['messages'])['used']) ?? 0,
            messagesAllowed: _int(_map(w['messages'])['allowed']) ?? 0,
            tokensUsed: w['tokens'] is Map ? _int(_map(w['tokens'])['used']) : null,
            tokensAllowed: w['tokens'] is Map ? _int(_map(w['tokens'])['allowed']) : null,
            resetsAt: DateTime.tryParse(w['resets_at']?.toString() ?? ''),
          ),
    ];
  }
}

/// `GET /me/usage` and `GET /me/usage/history`, reduced to what the page shows.
class AccountUsage {
  const AccountUsage({
    required this.metered,
    required this.period,
    this.resetsAt,
    this.planId,
    this.messagesUsed,
    this.messagesAllowed,
    this.storageUsedBytes,
    this.storageAllowedBytes,
    this.tokensAvailable = false,
    this.turns,
    this.totalTokens,
    this.planTokensUsed,
    this.planTokensAllowed,
    this.history = const [],
    this.windows = const [],
    this.hourSharePercent = 0,
    this.codingTokensUsed,
    this.codingTokensAllowed,
  });

  /// Engineer tokens this month where the plan counts them apart from chat (2026-12-28), and that
  /// allowance (0: no limit). Null when coding shares the chat's tokens, or from an older server.
  final int? codingTokensUsed;
  final int? codingTokensAllowed;

  /// This hour, today and this month (2026-12-20); empty from an older server.
  final List<UsageWindow> windows;

  /// The most of a day one clock hour may use, in percent; 0: no hourly limit.
  final int hourSharePercent;

  /// False for an operator role or a deployment without plans: there is no allowance to show.
  final bool metered;
  final String period;
  final DateTime? resetsAt;
  final String? planId;
  final int? messagesUsed;
  final int? messagesAllowed;
  final int? storageUsedBytes;
  final int? storageAllowedBytes;
  final bool tokensAvailable;
  final int? turns;
  final int? totalTokens;

  /// Tokens counted against the plan's monthly allowance in the personal workspace, and that
  /// allowance (0: the plan sets no token limit). Null when unmetered or from an older server.
  final int? planTokensUsed;
  final int? planTokensAllowed;
  /// Messages per month, newest first.
  final List<({String period, int messagesUsed})> history;

  factory AccountUsage.fromJson(Map<String, dynamic> usage, Map<String, dynamic> history) {
    final plan = _map(usage['plan']);
    final messages = _map(usage['messages']);
    final storage = _map(usage['storage']);
    final tokens = _map(usage['tokens']);
    final months = history['messages'];
    return AccountUsage(
      metered: usage['metered'] == true,
      period: usage['period']?.toString() ?? '',
      resetsAt: DateTime.tryParse(usage['resets_at']?.toString() ?? ''),
      planId: plan['id'] as String?,
      messagesUsed: _int(messages['used']),
      messagesAllowed: _int(messages['allowed']),
      storageUsedBytes: _int(storage['used_bytes']),
      storageAllowedBytes: _int(storage['allowed_bytes']),
      tokensAvailable: tokens['available'] == true,
      turns: _int(tokens['turns']),
      totalTokens: _int(tokens['total_tokens']),
      planTokensUsed: _int(_map(usage['plan_tokens'])['used']),
      planTokensAllowed: _int(_map(usage['plan_tokens'])['allowed']),
      windows: UsageWindow.listFrom(usage['windows']),
      codingTokensUsed: _int(_map(usage['coding_tokens'])['used']),
      codingTokensAllowed: _int(_map(usage['coding_tokens'])['allowed']),
      hourSharePercent: _int(_map(usage['windows'])['hour_share_percent']) ?? 0,
      history: [
        for (final m in months is List ? months : const [])
          if (m is Map && m['period'] != null)
            (period: m['period'].toString(), messagesUsed: _int(m['messages_used']) ?? 0),
      ],
    );
  }
}

class AccountClient {
  AccountClient(this._api);
  final AuraApiClient _api;

  Future<AccountProfile> profile() async =>
      AccountProfile.fromJson(await _api.json(method: 'GET', path: '/api/v3/me'));

  /// `PATCH /me` with only the fields that changed.
  Future<AccountProfile> updateProfile({String? displayName, String? language, String? timezone}) async {
    final body = <String, dynamic>{
      'display_name': ?displayName,
      'language': ?language,
      'timezone': ?timezone,
    };
    return AccountProfile.fromJson(await _api.json(method: 'PATCH', path: '/api/v3/me', body: body));
  }

  /// `POST /me/password`. [freshIdToken] proves the current password (a sign-in made just now).
  Future<PasswordChangeResult> changePassword({required String newPassword, required String freshIdToken}) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/me/password',
      body: {'new_password': newPassword, 'id_token': freshIdToken},
    );
    return PasswordChangeResult(revocationIncomplete: decoded['revocation_incomplete'] == true);
  }

  Future<ModelSettingsView> modelSettings() async {
    final results = await Future.wait([
      _api.json(method: 'GET', path: '/api/v3/me/model-settings'),
      _api.json(method: 'GET', path: '/api/v3/models'),
    ]);
    final settings = results[0];
    final catalog = results[1];
    final models = catalog['models'];
    return ModelSettingsView(
      settings: ModelPreferences.fromJson(_map(settings['settings'])),
      effective: ModelPreferences.fromJson(_map(settings['effective'])),
      routingPolicies: [
        for (final p in (settings['routing_policies'] ?? catalog['routing_policies'] ?? const []) as List) p.toString(),
      ],
      models: [
        for (final m in models is List ? models : const [])
          if (m is Map) CatalogModel.fromJson(_map(m)),
      ],
    );
  }

  /// `PUT /me/model-settings`: replaces all four preferences.
  Future<void> saveModelSettings(ModelPreferences preferences) =>
      _api.json(method: 'PUT', path: '/api/v3/me/model-settings', body: preferences.toJson());

  /// `DELETE /me/model-settings`: back to the server defaults.
  Future<void> resetModelSettings() => _api.json(method: 'DELETE', path: '/api/v3/me/model-settings');

  /// `GET /me/export`: the person's own data as one JSON bundle, and the file name the server
  /// suggests (`aura-data-<date>.json`). Rate-limited on the server.
  Future<({String fileName, Uint8List bytes})> exportMyData() async {
    final response = await _api.request(
      method: 'GET',
      path: '/api/v3/me/export',
      timeout: const Duration(seconds: 120),
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw AuraApiError.fromResponse(
        statusCode: response.statusCode,
        body: response.body,
        retryAfterHeader: response.headers['retry-after'],
        correlationId: response.headers['x-correlation-id'],
      );
    }
    final named = RegExp(r'filename="([^"/\\]+)"').firstMatch(response.headers['content-disposition'] ?? '');
    final today = DateTime.now().toUtc().toIso8601String().substring(0, 10);
    return (fileName: named?.group(1) ?? 'aura-data-$today.json', bytes: response.bodyBytes);
  }

  Future<AccountUsage> usage() async {
    final results = await Future.wait([
      _api.json(method: 'GET', path: '/api/v3/me/usage'),
      _api.json(method: 'GET', path: '/api/v3/me/usage/history?months=6&days=30'),
    ]);
    return AccountUsage.fromJson(results[0], results[1]);
  }
}

final accountClientProvider = Provider<AccountClient>((ref) => AccountClient(ref.read(auraApiClientProvider)));

/// No automatic retry: Riverpod would otherwise ask ten times over, and show a spinner between
/// them, before the page could say why the details are missing.
final accountProfileProvider = FutureProvider.autoDispose<AccountProfile>(
  (ref) => ref.read(accountClientProvider).profile(),
  retry: (_, _) => null,
);

final modelSettingsProvider =
    FutureProvider.autoDispose<ModelSettingsView>((ref) => ref.read(accountClientProvider).modelSettings());

final accountUsageProvider =
    FutureProvider.autoDispose<AccountUsage>((ref) => ref.read(accountClientProvider).usage());
