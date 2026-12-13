// UX-TL-03: Settings lists the tools AURA can use for the person here, grouped, with where it
// asks first. The fixture is the shape `list_tools` in `aura_core/api/v3.py` returns.

import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/features/settings/presentation/tools_page.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

final _en = AppLocalizationsEn();

Map<String, Object?> _tool(String name, String category, String approval, {bool available = true}) => {
      'name': name,
      'description': '$name does a thing. A second sentence for the model.',
      'category': category,
      'side_effecting': approval != 'never',
      'requires_confirmation': approval == 'always',
      'approval': approval,
      'available': available,
      'parameters': {'type': 'object', 'properties': {}},
    };

final _tools = [
  _tool('send_email', 'communication', 'always'),
  _tool('create_task', 'productivity', 'untrusted_content'),
  _tool('calculator', 'utility', 'never'),
  _tool('run_command', 'development', 'always', available: false),
  _tool('mystery', 'something_new', 'never'),
];

class _Token extends TokenManager {
  _Token(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

/// What the server's list parses to.
List<ToolInfo> _parsed(List<Map<String, Object?>> tools) => ToolCatalog.fromJson({'tools': tools}).tools.toList();

/// [answers] are used one per load; the last one repeats. A null answer is a failed load.
Future<void> _pump(WidgetTester tester, List<List<Map<String, Object?>>?> answers,
    {Locale locale = const Locale('en')}) async {
  await tester.binding.setSurfaceSize(const Size(420, 2000));
  addTearDown(() => tester.binding.setSurfaceSize(null));
  var next = 0;
  await tester.pumpWidget(
    ProviderScope(
      retry: (_, _) => null,
      overrides: [
        toolListProvider.overrideWith((ref) async {
          final answer = answers[next < answers.length - 1 ? next++ : next];
          if (answer == null) throw Exception('load failed');
          return _parsed(answer);
        }),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const ToolsPage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

/// The real provider over a fake server, with Riverpod's own retry left as it is.
ProviderContainer _scope(http.Client client) {
  final container = ProviderContainer(
    overrides: [
      tokenManagerProvider.overrideWith((ref) => _Token(ref)),
      auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: client)),
    ],
  );
  addTearDown(container.dispose);
  return container;
}

/// The row of one tool.
Finder _row(String name) => find.byKey(ValueKey('tool-row-$name'));

Finder _in(String name, Finder matching) => find.descendant(of: _row(name), matching: matching);

void main() {
  testWidgets('tools are grouped under their category, in the server\'s order', (tester) async {
    await _pump(tester, [_tools]);

    final headings = [
      _en.toolCategoryUtility,
      _en.toolCategoryProductivity,
      _en.toolCategoryCommunication,
      _en.toolCategoryOther,
    ];
    final tops = [for (final h in headings) tester.getTopLeft(find.text(h.toUpperCase())).dy];
    expect(tops, [...tops]..sort());
    // Each tool sits under its own heading: the next heading is below it.
    expect(tester.getTopLeft(_row('create_task')).dy, greaterThan(tops[1]));
    expect(tester.getTopLeft(_row('create_task')).dy, lessThan(tops[2]));
    expect(_in('create_task', find.text('Create Task')), findsOneWidget);
    expect(_in('create_task', find.text('create_task does a thing.')), findsOneWidget);
  });

  testWidgets('each approval rule has its own words and icon; a read has neither', (tester) async {
    await _pump(tester, [_tools]);

    expect(_in('send_email', find.text(_en.toolsAsksBeforeRunning)), findsOneWidget);
    expect(_in('send_email', find.byIcon(Icons.verified_user_outlined)), findsOneWidget);
    expect(_in('create_task', find.text(_en.toolsAsksOnOutsideContent)), findsOneWidget);
    expect(_in('create_task', find.byIcon(Icons.gpp_maybe_outlined)), findsOneWidget);
    expect(_in('calculator', find.byType(Icon)), findsNothing);
    expect(_in('calculator', find.text(_en.toolsAsksBeforeRunning)), findsNothing);
  });

  testWidgets('a tool that cannot run here is not promised, nor is its category', (tester) async {
    await _pump(tester, [_tools]);

    expect(_row('run_command'), findsNothing);
    expect(find.text(_en.toolCategoryDevelopment.toUpperCase()), findsNothing);
  });

  testWidgets('nothing available is said in words', (tester) async {
    await _pump(tester, [
      [_tool('run_command', 'development', 'always', available: false)],
    ]);
    expect(find.text(_en.toolsEmptyTitle), findsOneWidget);
    expect(find.text(_en.toolsEmptyMessage), findsOneWidget);
  });

  testWidgets('a failed load says so, and Try again loads it', (tester) async {
    await _pump(tester, [null, _tools]);

    expect(find.text(_en.toolsLoadFailed), findsOneWidget);
    expect(find.text(_en.toolsEmptyTitle), findsNothing);

    await tester.tap(find.text(_en.toolsRetry));
    await tester.pumpAndSettle();
    expect(_row('calculator'), findsOneWidget);
    expect(find.text(_en.toolsLoadFailed), findsNothing);
  });

  testWidgets('Arabic names the groups and the approval rules', (tester) async {
    await _pump(tester, [_tools], locale: const Locale('ar'));
    expect(find.text('التواصل'.toUpperCase()), findsOneWidget);
    expect(_in('send_email', find.text('بتسألك قبل ما تتنفّذ')), findsOneWidget);
  });

  group('toolListProvider', () {
    test('asks GET /api/v3/tools and parses the answer', () async {
      http.Request? seen;
      final container = _scope(MockClient((request) async {
        seen = request;
        return http.Response(jsonEncode({'tools': _tools}), 200, headers: {'content-type': 'application/json'});
      }));
      final watch = container.listen(toolListProvider, (_, _) {});
      final tools = await container.read(toolListProvider.future);
      expect(seen!.url.path, '/api/v3/tools');
      expect(tools.firstWhere((t) => t.name == 'create_task').approval, 'untrusted_content');
      expect(tools.firstWhere((t) => t.name == 'run_command').available, isFalse);
      watch.close();
    });

    test('a failed fetch is an error to show, not an empty list, and is not retried by itself', () async {
      var requests = 0;
      final container = _scope(MockClient((_) async {
        requests++;
        return http.Response('boom', 500);
      }));
      final watch = container.listen(toolListProvider, (_, _) {});
      await expectLater(container.read(toolListProvider.future), throwsA(anything));
      await Future<void>.delayed(const Duration(milliseconds: 500));
      expect(container.read(toolListProvider).hasError, isTrue);
      expect(requests, 1);
      watch.close();
    });
  });

  group('a server that sends neither field', () {
    test('the tool is available, and asks only if it says it needs confirmation', () {
      final held = ToolInfo.fromJson({'name': 'a', 'requires_confirmation': true});
      final free = ToolInfo.fromJson({'name': 'b', 'side_effecting': true});
      expect((held.available, held.approval), (true, 'always'));
      expect((free.available, free.approval), (true, 'never'));
    });
  });
}
