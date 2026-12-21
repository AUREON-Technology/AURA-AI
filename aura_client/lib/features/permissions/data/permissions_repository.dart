/// The person's permission mode and saved rules (ADR-085, "approve once"): `GET /api/v3/permissions`
/// and the routes beside it. A rule is only ever made by the person: from an approval card's
/// "Allow for this chat" / "Always allow" (sent with the approval, see `chat_permission_mode.dart`)
/// or from the Settings page through [PermissionsRepository.addRule].
///
/// An older server has no `/permissions`: its 404 reads as [PermissionsInfo.unsupported], and every
/// surface then hides the feature and behaves as before.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/network/aura_api_error.dart';

/// One saved rule, or one scheduled-run pre-approval (ADR-077) shown as a rule.
class PermissionRule {
  const PermissionRule({
    required this.id,
    required this.effect,
    required this.tool,
    required this.label,
    required this.scope,
    this.pattern,
    this.sessionId,
    this.agent,
    this.runs,
    this.source,
    this.createdAt,
    this.expiresAt,
  });

  final String id;

  /// `allow`, `ask` or `deny`.
  final String effect;

  /// A kind (`command`, `edit`, `clone`, `push`) or a tool name.
  final String tool;
  final String? pattern;

  /// How the server writes it: `Command(npm test *)`.
  final String label;

  /// `chat` or `always`.
  final String scope;
  final String? sessionId;
  final String? agent;

  /// `scheduled` for a scheduled-run pre-approval; null or anything else for chats.
  final String? runs;

  /// `card`, `settings` or `preapproval`.
  final String? source;
  final DateTime? createdAt;
  final DateTime? expiresAt;

  /// A scheduled-run pre-approval: revoked through the agent's pre-approval route.
  bool get isScheduled => runs == 'scheduled' || source == 'preapproval';

  factory PermissionRule.fromJson(Map<String, dynamic> json) {
    final tool = json['tool']?.toString() ?? '';
    final pattern = json['pattern']?.toString();
    final label = json['label']?.toString();
    return PermissionRule(
      id: json['id']?.toString() ?? '',
      effect: json['effect']?.toString() ?? 'allow',
      tool: tool,
      pattern: pattern == null || pattern.isEmpty ? null : pattern,
      label: label == null || label.isEmpty ? (pattern == null ? tool : '$tool($pattern)') : label,
      scope: json['scope']?.toString() ?? 'always',
      sessionId: json['session_id']?.toString(),
      agent: json['agent']?.toString(),
      runs: json['runs']?.toString(),
      source: json['source']?.toString(),
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? ''),
      expiresAt: DateTime.tryParse(json['expires_at']?.toString() ?? ''),
    );
  }
}

/// The plan limits the page states.
class PermissionLimits {
  const PermissionLimits({
    this.chatRules,
    this.alwaysRules,
    this.runActions,
    this.runMinutes,
    this.chatRuleHours,
    this.alwaysRuleDays,
  });

  final int? chatRules;
  final int? alwaysRules;
  final int? runActions;
  final int? runMinutes;
  final int? chatRuleHours;
  final int? alwaysRuleDays;

  static int? _int(Object? v) => v is num ? v.toInt() : int.tryParse(v?.toString() ?? '');

  factory PermissionLimits.fromJson(Object? json) {
    if (json is! Map) return const PermissionLimits();
    return PermissionLimits(
      chatRules: _int(json['chat_rules']),
      alwaysRules: _int(json['always_rules']),
      runActions: _int(json['run_actions']),
      runMinutes: _int(json['run_minutes']),
      chatRuleHours: _int(json['chat_rule_hours']),
      alwaysRuleDays: _int(json['always_rule_days']),
    );
  }
}

/// `GET /permissions`.
class PermissionsInfo {
  const PermissionsInfo({
    required this.supported,
    this.defaultMode = kDefaultPermissionMode,
    this.modes = const ['ask', 'plan', 'edits'],
    this.scopes = const ['once', 'chat'],
    this.paid = false,
    this.rules = const [],
    this.scheduled = const [],
    this.alwaysAsks = const [],
    this.kinds = const [],
    this.limits = const PermissionLimits(),
  });

  /// An older server without the routes: the feature is hidden.
  static const unsupported = PermissionsInfo(supported: false, modes: [], scopes: ['once']);

  final bool supported;
  final String defaultMode;

  /// The modes this person's plan allows (Auto is Pro and Team).
  final List<String> modes;

  /// `once`, `chat`, and `always` on Pro and Team.
  final List<String> scopes;
  final bool paid;
  final List<PermissionRule> rules;
  final List<PermissionRule> scheduled;

  /// The always-asks keys (`money`, `outside`, ...), read-only.
  final List<String> alwaysAsks;

  /// The kinds a rule can name instead of a tool (`clone`, `command`, `edit`, `push`).
  final List<String> kinds;
  final PermissionLimits limits;

  bool get canAlwaysAllow => scopes.contains('always');

  /// Chat rules, always rules and scheduled pre-approvals with [effect], in that order.
  List<PermissionRule> withEffect(String effect) => [
        for (final rule in [...rules, ...scheduled])
          if (rule.effect == effect) rule,
      ];

  static List<String> _strings(Object? raw) => raw is List ? [for (final v in raw) v.toString()] : const [];

  static List<PermissionRule> _rules(Object? raw) => raw is List
      ? [
          for (final v in raw)
            if (v is Map) PermissionRule.fromJson(Map<String, dynamic>.from(v)),
        ]
      : const [];

  factory PermissionsInfo.fromJson(Map<String, dynamic> json) {
    final modes = _strings(json['modes']).where(kPermissionModes.contains).toList();
    final defaultMode = json['default_mode']?.toString();
    final scopes = _strings(json['scopes']);
    return PermissionsInfo(
      supported: true,
      defaultMode: kPermissionModes.contains(defaultMode) ? defaultMode! : kDefaultPermissionMode,
      modes: modes.isEmpty ? const [kDefaultPermissionMode] : modes,
      scopes: scopes.isEmpty ? const ['once'] : scopes,
      paid: json['paid'] == true,
      rules: _rules(json['rules']),
      scheduled: _rules(json['scheduled']),
      alwaysAsks: _strings(json['always_asks']),
      kinds: _strings(json['kinds']),
      limits: PermissionLimits.fromJson(json['limits']),
    );
  }
}

/// One line of `GET /permissions/activity`: a call that ran because of a rule, the mode or the
/// approved plan, or a change to the rules.
class PermissionActivity {
  const PermissionActivity({required this.action, this.at, this.tool, this.reason, this.ruleId});

  final DateTime? at;

  /// `tool.<name>.permitted`, `permission_rule.add`, `permission_rule.revoke`, `permission_mode.default`.
  final String action;
  final String? tool;

  /// Why it ran (`permission_mode_auto`, `rule`, `plan`, ...), as the server's bounded slug.
  final String? reason;
  final String? ruleId;

  factory PermissionActivity.fromJson(Map<String, dynamic> json) => PermissionActivity(
        at: DateTime.tryParse(json['at']?.toString() ?? ''),
        action: json['action']?.toString() ?? '',
        tool: json['tool']?.toString(),
        reason: json['reason']?.toString(),
        ruleId: json['rule_id']?.toString(),
      );
}

class PermissionsRepository {
  PermissionsRepository(this._ref);

  final Ref _ref;

  AuraApiClient get _api => _ref.read(auraApiClientProvider);

  /// The page. A 404 means an older server: [PermissionsInfo.unsupported]. Also records the
  /// default mode, which chats that have no mode of their own follow.
  Future<PermissionsInfo> fetch() async {
    try {
      final json = await _api.json(method: 'GET', path: '/api/v3/permissions', timeout: const Duration(seconds: 15));
      final info = PermissionsInfo.fromJson(json);
      _ref.read(permissionDefaultModeProvider.notifier).set(info.defaultMode);
      return info;
    } on AuraApiError catch (e) {
      if (e.statusCode == 404) return PermissionsInfo.unsupported;
      rethrow;
    }
  }

  Future<void> setDefaultMode(String mode) async {
    await _api.json(method: 'PUT', path: '/api/v3/permissions/default-mode', body: {'mode': mode});
    _ref.read(permissionDefaultModeProvider.notifier).set(mode);
  }

  /// `POST /permissions/rules`. [sessionId] is needed for a chat rule.
  Future<PermissionRule> addRule({
    required String effect,
    required String tool,
    String? pattern,
    required String scope,
    String? sessionId,
    String? agent,
  }) async {
    final trimmed = pattern?.trim();
    final json = await _api.json(
      method: 'POST',
      path: '/api/v3/permissions/rules',
      body: {
        'effect': effect,
        'tool': tool,
        if (trimmed != null && trimmed.isNotEmpty) 'pattern': trimmed,
        'scope': scope,
        'session_id': ?sessionId,
        'agent': ?agent,
      },
    );
    return PermissionRule.fromJson(json);
  }

  /// Revokes [rule]: a saved rule by its id, a scheduled-run pre-approval through its agent's route.
  /// A 404 means it is already gone, which is what was asked.
  Future<void> revoke(PermissionRule rule) async {
    final path = rule.isScheduled && rule.agent != null
        ? '/api/v3/agents/${Uri.encodeComponent(rule.agent!)}/tool-preapprovals/${Uri.encodeComponent(rule.tool)}'
        : '/api/v3/permissions/rules/${Uri.encodeComponent(rule.id)}';
    try {
      await _api.json(method: 'DELETE', path: path);
    } on AuraApiError catch (e) {
      if (e.statusCode != 404) rethrow;
    }
  }

  Future<List<PermissionActivity>> activity({int limit = 50}) async {
    final json = await _api.json(method: 'GET', path: '/api/v3/permissions/activity?limit=$limit');
    final events = json['events'];
    if (events is! List) return const [];
    return [
      for (final e in events)
        if (e is Map) PermissionActivity.fromJson(Map<String, dynamic>.from(e)),
    ];
  }
}

final permissionsRepositoryProvider = Provider<PermissionsRepository>((ref) => PermissionsRepository(ref));

/// The permissions page as the server last said it. Kept once read (the chip, the card and the page
/// share it); invalidate after a change. No background retry: the next reader asks again.
final permissionsInfoProvider = FutureProvider.autoDispose<PermissionsInfo>(
  (ref) async {
    final info = await ref.read(permissionsRepositoryProvider).fetch();
    ref.keepAlive();
    return info;
  },
  retry: (_, _) => null,
);

final permissionActivityProvider = FutureProvider.autoDispose<List<PermissionActivity>>(
  (ref) => ref.read(permissionsRepositoryProvider).activity(),
  retry: (_, _) => null,
);
