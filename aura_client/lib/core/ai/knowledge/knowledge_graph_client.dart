// The knowledge graph: the entities and relations AURA extracted from the person's own documents
// (`GET /api/v3/knowledge/graph`, `GET /api/v3/knowledge/graph/entities/{key}`; backend
// aura_core/api/v3.py). Read-only and owner-scoped by the server.

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../network/aura_api_client.dart';

class KnowledgeEntity {
  const KnowledgeEntity({
    required this.key,
    required this.name,
    required this.type,
    required this.aliases,
    required this.mentionCount,
    required this.confidence,
  });

  final String key;
  final String name;
  final String type;
  final List<String> aliases;
  final int mentionCount;
  final double confidence;

  /// Null for a row without a key or name, so one bad row cannot hide the rest.
  static KnowledgeEntity? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final key = raw['key'];
    final name = raw['name'];
    if (key is! String || name is! String) return null;
    final aliases = raw['aliases'];
    return KnowledgeEntity(
      key: key,
      name: name,
      type: raw['type'] is String ? raw['type'] as String : '',
      aliases: [if (aliases is List) for (final a in aliases) '$a'],
      mentionCount: raw['mention_count'] is num ? (raw['mention_count'] as num).toInt() : 0,
      confidence: raw['confidence'] is num ? (raw['confidence'] as num).toDouble() : 0,
    );
  }
}

class KnowledgeRelation {
  const KnowledgeRelation({required this.subject, required this.predicate, required this.object});

  /// Entity keys, and the verb between them.
  final String subject;
  final String predicate;
  final String object;

  static KnowledgeRelation? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final subject = raw['subject'];
    final predicate = raw['predicate'];
    final object = raw['object'];
    if (subject is! String || predicate is! String || object is! String) return null;
    return KnowledgeRelation(subject: subject, predicate: predicate, object: object);
  }
}

class KnowledgeGraph {
  const KnowledgeGraph({required this.enabled, required this.entities, required this.relations});

  /// False when the deployment has the graph switched off (the server still answers 200).
  final bool enabled;
  final List<KnowledgeEntity> entities;
  final List<KnowledgeRelation> relations;
}

class KnowledgeEntityDetail {
  const KnowledgeEntityDetail({
    required this.entity,
    required this.neighbours,
    required this.relations,
    required this.provenanceCount,
  });

  final KnowledgeEntity entity;
  final List<KnowledgeEntity> neighbours;
  final List<KnowledgeRelation> relations;

  /// How many source documents this entity was extracted from.
  final int provenanceCount;
}

class KnowledgeGraphClient {
  KnowledgeGraphClient(this._ref);

  final Ref _ref;

  AuraApiClient get _api => _ref.read(auraApiClientProvider);

  static const _path = '/api/v3/knowledge/graph';

  List<T> _all<T>(Object? rows, T? Function(Object?) parse) => [
        if (rows is List)
          for (final row in rows) ?parse(row),
      ];

  /// The person's entities (filtered by [query], a name fragment) and the relations among them.
  Future<KnowledgeGraph> graph({String query = '', int limit = 50}) async {
    final params = <String, String>{'limit': '$limit', if (query.isNotEmpty) 'query': query};
    final json = await _api.json(method: 'GET', path: '$_path?${Uri(queryParameters: params).query}');
    return KnowledgeGraph(
      enabled: json['enabled'] == true,
      entities: _all(json['entities'], KnowledgeEntity.tryParse),
      relations: _all(json['relations'], KnowledgeRelation.tryParse),
    );
  }

  /// One entity with its neighbours. Throws [AuraApiError] (404) for a key that is not theirs.
  Future<KnowledgeEntityDetail> entity(String key) async {
    final json = await _api.json(method: 'GET', path: '$_path/entities/${Uri.encodeComponent(key)}');
    final entity = KnowledgeEntity.tryParse(json['entity']);
    if (entity == null) throw const FormatException('Unexpected entity response');
    final provenance = json['provenance'];
    return KnowledgeEntityDetail(
      entity: entity,
      neighbours: _all(json['neighbours'], KnowledgeEntity.tryParse),
      relations: _all(json['relations'], KnowledgeRelation.tryParse),
      provenanceCount: provenance is List ? provenance.length : 0,
    );
  }
}

final knowledgeGraphClientProvider = Provider<KnowledgeGraphClient>((ref) => KnowledgeGraphClient(ref));
