// The skills a turn can use (ADR-076, `aura_core/api/skills.py`): AURA's own library, read only,
// the ones the person approved, and the ones found online that wait for their approval. The
// server decides which skill a turn uses; this file only lists, approves, dismisses and removes.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// One skill the person can see: from AURA's library (`origin: library`) or one they approved
/// (`origin: approved`, with the address it came from in [source]).
///
/// A library skill also has a browsing [group], the [agents] it is for (empty: any agent) and its
/// Arabic [nameAr] and [descriptionAr] (2026-12-21). An older server sends none of them: the skill
/// then shows under Everyday, for any agent, in English.
class SkillInfo {
  const SkillInfo({
    required this.id,
    required this.name,
    this.description = '',
    this.origin = 'library',
    this.source = '',
    this.group = 'everyday',
    this.agents = const [],
    this.nameAr = '',
    this.descriptionAr = '',
  });

  final String id;
  final String name;
  final String description;
  final String origin;
  final String source;
  final String group;
  final List<String> agents;
  final String nameAr;
  final String descriptionAr;

  bool get approved => origin == 'approved';

  /// The name in the app's language: Arabic when the skill has one and the app is in Arabic.
  String displayName(String languageCode) => languageCode == 'ar' && nameAr.isNotEmpty ? nameAr : name;

  String displayDescription(String languageCode) =>
      languageCode == 'ar' && descriptionAr.isNotEmpty ? descriptionAr : description;

  factory SkillInfo.fromJson(Map<String, dynamic> json) => SkillInfo(
        id: json['id']?.toString() ?? '',
        name: json['name']?.toString() ?? '',
        description: json['description']?.toString() ?? '',
        origin: json['origin']?.toString() ?? 'library',
        source: json['source']?.toString() ?? '',
        group: (json['group']?.toString() ?? '').isEmpty ? 'everyday' : json['group'].toString(),
        agents: [for (final a in json['agents'] is List ? json['agents'] as List : const []) a.toString()],
        nameAr: json['name_ar']?.toString() ?? '',
        descriptionAr: json['description_ar']?.toString() ?? '',
      );
}

/// A skill found in a source the owner listed, waiting for the person's approval
/// (`SkillProposal.as_dict`). [body] is its whole text, shown before they approve it; it is
/// stored as text only and nothing in it is ever run.
class SkillProposal {
  const SkillProposal({
    required this.id,
    required this.name,
    this.description = '',
    this.source = '',
    this.status = 'pending',
    this.preview = '',
    this.body = '',
  });

  final String id;
  final String name;
  final String description;
  final String source;
  final String status;
  final String preview;
  final String body;

  /// What a reply keeps of it: everything but the whole text, which can run to 64 KB and is
  /// fetched again from `GET /skills/proposals` when the person asks to read it.
  Map<String, dynamic> toJson() => {
        'id': id,
        'name': name,
        'description': description,
        'source': source,
        'status': status,
        'preview': preview,
      };

  factory SkillProposal.fromJson(Map<String, dynamic> json) => SkillProposal(
        id: json['id']?.toString() ?? '',
        name: json['name']?.toString() ?? '',
        description: json['description']?.toString() ?? '',
        source: json['source']?.toString() ?? '',
        status: json['status']?.toString() ?? 'pending',
        preview: json['preview']?.toString() ?? '',
        body: (json['body'] ?? json['preview'])?.toString() ?? '',
      );
}

/// `GET /skills`: the library, the approved skills and whether the server matches and searches.
class SkillsOverview {
  const SkillsOverview({
    this.library = const [],
    this.approved = const [],
    this.matchMode = 'off',
    this.onlineSearch = false,
  });

  final List<SkillInfo> library;
  final List<SkillInfo> approved;

  /// `model`, `words` or `off` (`AURA_SKILL_MATCH`).
  final String matchMode;

  /// Whether the owner listed any sources to search when nothing matches.
  final bool onlineSearch;
}

Map<String, dynamic> _map(Object? v) =>
    v is Map ? v.map((k, value) => MapEntry(k.toString(), value)) : const <String, dynamic>{};

List<Map<String, dynamic>> _rows(Object? v) => [
      for (final r in v is List ? v : const []) if (r is Map) _map(r),
    ];

class SkillsClient {
  SkillsClient(this._api);
  final AuraApiClient _api;

  Future<SkillsOverview> overview() async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/skills');
    final settings = _map(decoded['settings']);
    return SkillsOverview(
      library: [for (final r in _rows(decoded['library'])) SkillInfo.fromJson(r)],
      approved: [for (final r in _rows(decoded['approved'])) SkillInfo.fromJson(r)],
      matchMode: settings['match']?.toString() ?? 'off',
      onlineSearch: settings['online_search'] == true,
    );
  }

  /// The skills found online that still wait for an answer.
  Future<List<SkillProposal>> proposals() async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/skills/proposals');
    return [for (final r in _rows(decoded['proposals'])) SkillProposal.fromJson(r)];
  }

  /// Approves [proposalId]: from the next run, a request it fits uses it.
  Future<SkillInfo> approve(String proposalId) async {
    final decoded = await _api.json(
      method: 'POST',
      path: '/api/v3/skills/proposals/${Uri.encodeComponent(proposalId)}/approve',
      body: const {},
    );
    return SkillInfo.fromJson(_map(decoded['skill']));
  }

  Future<void> dismiss(String proposalId) => _api.json(
        method: 'POST',
        path: '/api/v3/skills/proposals/${Uri.encodeComponent(proposalId)}/dismiss',
        body: const {},
      );

  /// Removes an approved skill. Library skills cannot be removed.
  Future<void> remove(String skillId) =>
      _api.json(method: 'DELETE', path: '/api/v3/skills/${Uri.encodeComponent(skillId)}');
}

final skillsClientProvider = Provider<SkillsClient>((ref) => SkillsClient(ref.read(auraApiClientProvider)));

final skillsOverviewProvider =
    FutureProvider.autoDispose<SkillsOverview>((ref) => ref.read(skillsClientProvider).overview());

final skillProposalsProvider =
    FutureProvider.autoDispose<List<SkillProposal>>((ref) => ref.read(skillsClientProvider).proposals());
