// The knowledge graph (backend aura_core/api/v3.py `/knowledge/graph`): the request the client
// sends, the shapes it reads (`_entity_json`, `_relation_json`), and the page's states.

import 'dart:convert';

import 'package:aura_client/core/ai/knowledge/knowledge_graph_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_graph_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Map<String, dynamic> _entity(String key, String name, {String type = 'person', int mentions = 3}) => {
      'key': key,
      'name': name,
      'type': type,
      'aliases': ['A. Lovelace'],
      'confidence': 0.9,
      'mention_count': mentions,
      'sources': ['doc1'],
      'valid_from': null,
      'valid_to': null,
    };

Map<String, dynamic> _relation(String s, String p, String o) => {
      'subject': s,
      'predicate': p,
      'object': o,
      'confidence': 0.8,
      'sources': [],
      'valid_from': null,
      'valid_to': null,
    };

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final requests = <http.Request>[];
  late http.Response Function(http.Request) respond;

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    requests.clear();
  });

  ProviderContainer scope() {
    final c = ProviderContainer(overrides: [
      tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: MockClient((r) async {
            requests.add(r);
            return respond(r);
          }))),
    ]);
    addTearDown(c.dispose);
    return c;
  }

  group('client', () {
    test('graph GETs /knowledge/graph with limit and query and reads entities and relations', () async {
      respond = (_) => http.Response(
            jsonEncode({
              'enabled': true,
              'entities': [_entity('ada', 'Ada'), 'garbage', {'key': 'x'}],
              'relations': [_relation('ada', 'wrote', 'engine'), {'subject': 'a'}],
            }),
            200,
          );
      final g = await scope().read(knowledgeGraphClientProvider).graph(query: 'ad a');

      expect(requests.single.method, 'GET');
      expect(requests.single.url.path, '/api/v3/knowledge/graph');
      expect(requests.single.url.queryParameters, {'limit': '50', 'query': 'ad a'});
      expect(g.enabled, isTrue);
      expect(g.entities.map((e) => e.name), ['Ada']);
      expect(g.entities.single.mentionCount, 3);
      expect(g.relations.single.predicate, 'wrote');
    });

    test('an empty query sends no query parameter', () async {
      respond = (_) => http.Response(jsonEncode({'enabled': false, 'entities': [], 'relations': []}), 200);
      final g = await scope().read(knowledgeGraphClientProvider).graph();
      expect(requests.single.url.queryParameters.containsKey('query'), isFalse);
      expect(g.enabled, isFalse);
    });

    test('entity GETs by encoded key and counts provenance', () async {
      respond = (_) => http.Response(
            jsonEncode({
              'entity': _entity('org/x', 'X'),
              'provenance': [
                {'source': 's', 'document_id': 'd', 'document_version': 1, 'extractor': 'e', 'confidence': 0.5, 'retired_at': null},
                {'source': 's2', 'document_id': 'd2', 'document_version': 1, 'extractor': 'e', 'confidence': 0.5, 'retired_at': null},
              ],
              'neighbours': [_entity('b', 'B')],
              'relations': [_relation('org/x', 'knows', 'b')],
            }),
            200,
          );
      final d = await scope().read(knowledgeGraphClientProvider).entity('org/x');
      expect(requests.single.url.toString(), endsWith('/api/v3/knowledge/graph/entities/org%2Fx'));
      expect(d.provenanceCount, 2);
      expect(d.neighbours.single.name, 'B');
    });
  });

  group('page', () {
    Future<void> pump(WidgetTester tester, KnowledgeGraph graph) async {
      tester.view.physicalSize = const Size(800, 1200);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          knowledgeGraphProvider.overrideWith((ref) async => graph),
          knowledgeEntityProvider.overrideWith((ref, key) async => KnowledgeEntityDetail(
                entity: graph.entities.first,
                neighbours: [KnowledgeEntity.tryParse(_entity('engine', 'Analytical Engine', type: 'thing'))!],
                relations: [const KnowledgeRelation(subject: 'ada', predicate: 'wrote', object: 'engine')],
                provenanceCount: 2,
              )),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          supportedLocales: AppLocalizations.supportedLocales,
          home: const KnowledgeGraphPage(),
        ),
      ));
      await tester.pumpAndSettle();
    }

    final en = lookupAppLocalizations(const Locale('en'));

    testWidgets('lists entities and opens one with its links and source count', (tester) async {
      await pump(
        tester,
        KnowledgeGraph(
          enabled: true,
          entities: [KnowledgeEntity.tryParse(_entity('ada', 'Ada'))!],
          relations: [const KnowledgeRelation(subject: 'ada', predicate: 'wrote', object: 'engine')],
        ),
      );
      expect(find.text('Ada'), findsOneWidget);
      expect(find.textContaining(en.knowledgeGraphMentions(3)), findsOneWidget);

      await tester.tap(find.text('Ada'));
      await tester.pumpAndSettle();
      expect(find.text(en.knowledgeGraphSources(2)), findsOneWidget);
      expect(find.textContaining('Analytical Engine'), findsOneWidget);
    });

    testWidgets('says when the server has the graph off instead of looking empty', (tester) async {
      await pump(tester, const KnowledgeGraph(enabled: false, entities: [], relations: []));
      expect(find.text(en.knowledgeGraphOffTitle), findsOneWidget);
    });

    testWidgets('an enabled graph with nothing in it says so', (tester) async {
      await pump(tester, const KnowledgeGraph(enabled: true, entities: [], relations: []));
      expect(find.text(en.knowledgeGraphEmptyTitle), findsOneWidget);
    });
  });
}
