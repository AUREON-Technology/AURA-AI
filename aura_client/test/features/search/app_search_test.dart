/// The menu's search (`/search`, simpler app, step 2): chats by name and by what was said, files,
/// documents and tasks in one list.
library;

import 'package:aura_client/core/ai/knowledge/knowledge_center.dart' show knowledgeCenterProvider, KnowledgeCenter;
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/generated_files/data/generated_file.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/features/knowledge/domain/knowledge_document.dart';
import 'package:aura_client/features/search/data/app_search.dart';
import 'package:aura_client/features/search/presentation/search_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/drift.dart' show Value;
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import '../../desktop/ide_app_harness.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

const _phone = Size(400, 1400);

ChatText _said(String chat, String text, [int minute = 0]) =>
    ChatText(conversationId: chat, at: DateTime(2026, 12, 1, 10, minute), text: text);

class _Files extends Fake implements GeneratedFilesRepository {
  _Files(this.pages);

  /// Null answers as a server that has no files.
  final List<List<GeneratedFile>>? pages;

  @override
  Future<GeneratedFilesPage> list({String? kind, String? before, int limit = 50}) async {
    final pages = this.pages;
    if (pages == null) throw const AuraApiError(error: 'none', retryable: false, statusCode: 404, message: 'none');
    final at = before == null ? 0 : int.parse(before);
    return GeneratedFilesPage(files: pages[at], nextCursor: at + 1 < pages.length ? '${at + 1}' : null);
  }
}

class _Knowledge extends Fake implements KnowledgeCenter {
  _Knowledge(this.documents);

  /// Null answers as a server that failed.
  final List<KnowledgeDocument>? documents;

  @override
  Future<List<KnowledgeDocument>> listDocuments() async =>
      documents ?? (throw const AuraApiError(error: 'down', retryable: false, statusCode: 500, message: 'down'));
}

void main() {
  group('the rules', () {
    test('by name first, then by what was said, each newest first', () {
      final hits = searchChats(
        query: 'aswan',
        sessions: const ['hotels', 'trip', 'other'],
        labels: const {'hotels': 'Places to stay', 'trip': 'Trip to Aswan', 'other': 'Groceries'},
        texts: [
          _said('hotels', 'Three hotels in ASWAN with a view', 3),
          _said('hotels', 'aswan is warm', 2),
          _said('other', 'Milk and eggs', 1),
        ],
      );
      expect(hits.map((h) => h.id), ['trip', 'hotels']);
      expect(hits.first.snippet, isNull);
      expect(hits.last.snippet, 'Three hotels in ASWAN with a view', reason: 'its newest matching message');
    });

    test('Arabic letters written for each other match', () {
      final hits = searchChats(
        query: 'اسوان',
        sessions: const ['a', 'b'],
        labels: const {'a': 'رحلة أسوان', 'b': 'حاجة تانية'},
        texts: [_said('b', 'القطر رايح أسوان بالليل')],
      );
      expect(hits.map((h) => h.id), ['a', 'b']);
      expect(foldForSearch('مكتبة').length, 'مكتبة'.length);
    });

    test('one letter is looked for in the names alone', () {
      final hits = searchChats(
        query: 'z',
        sessions: const ['a'],
        labels: const {'a': 'Groceries'},
        texts: [_said('a', 'zebra')],
      );
      expect(hits, isEmpty);
    });

    test('a long message is cut around the match, at spaces', () {
      final text = '${'word ' * 60}the sleeper to Aswan leaves at nine ${'more ' * 60}'.trim();
      final cut = snippetAround(text, text.indexOf('Aswan'), 5);
      expect(cut, contains('Aswan'));
      expect(cut, startsWith('…'));
      expect(cut, endsWith('…'));
      expect(cut.length, lessThan(100));
    });
  });

  group('the page', () {
    final app = IdeAppHarness()..register();

    Future<void> message(String id, String chat, String role, String text, int minute) =>
        app.db.into(app.db.messages).insert(MessagesCompanion.insert(
              id: id,
              conversationId: chat,
              role: role,
              content: text,
              createdAt: DateTime(2026, 12, 1, 10, minute),
            ));

    Future<void> seed(WidgetTester tester) => tester.runAsync(() async {
          await message('u1', 'trip', 'user', 'Plan two days in the south', 0);
          await message('a1', 'trip', 'assistant', 'The 9 PM sleeper to **Aswan** leaves from Cairo', 1);
          await message('u2', 'food', 'user', 'Groceries for the week', 2);
          await message('s1', 'food', 'system', 'aswan is only in a system line', 3);
          await app.db.into(app.db.tasks).insert(TasksCompanion.insert(
                id: 't1',
                title: 'Book the Aswan train',
                priority: 'medium',
                isCompleted: false,
                category: 'personal',
                createdAt: DateTime(2026, 12, 1),
                dueDate: Value(DateTime(2026, 12, 31)),
              ));
        });

    final found = [
      generatedFilesRepositoryProvider.overrideWithValue(_Files([
        [const GeneratedFile(id: 'f1', name: 'Aswan budget.xlsx', kind: 'sheet')],
        [const GeneratedFile(id: 'f2', name: 'Old Aswan photo.png', kind: 'image')],
      ])),
      knowledgeCenterProvider.overrideWithValue(_Knowledge(const [
        KnowledgeDocument(id: 'd1', title: 'Aswan guide', version: 1, status: 'active'),
      ])),
    ];

    /// Past the pause after typing, then as long as the messages take to read.
    Future<void> type(WidgetTester tester, String text) async {
      await tester.enterText(find.byKey(const ValueKey('search-field')), text);
      await tester.pump(const Duration(milliseconds: 250));
      await settle(tester);
    }

    testWidgets('finds chats by what was said, files, documents and tasks', (tester) async {
      await seed(tester);
      await app.withApp(tester, TargetPlatform.android, size: _phone, overrides: found, (router, container) async {
        router.go(SearchPage.path);
        await settle(tester);
        expect(find.byKey(const ValueKey('search-intro')), findsOneWidget);

        await type(tester, 'aswan');
        expect(find.byKey(const ValueKey('search-chat-trip')), findsOneWidget);
        expect(find.text('The 9 PM sleeper to Aswan leaves from Cairo'), findsOneWidget);
        expect(find.byKey(const ValueKey('search-chat-food')), findsNothing, reason: 'a system line is not said');
        for (final key in ['search-file-f1', 'search-file-f2', 'search-document-d1', 'search-task-t1']) {
          expect(find.byKey(ValueKey(key)), findsOneWidget, reason: key);
        }
        expect(find.byKey(const ValueKey('search-reading')), findsNothing);
        expect(find.byKey(const ValueKey('search-files-incomplete')), findsNothing);

        await tester.tap(find.byKey(const ValueKey('search-kind-tasks')));
        await settle(tester);
        expect(find.byKey(const ValueKey('search-task-t1')), findsOneWidget);
        expect(find.byKey(const ValueKey('search-chat-trip')), findsNothing);

        await type(tester, 'groceries');
        expect(find.text(_en.searchNothing('groceries')), findsOneWidget, reason: 'only tasks are on');
        await tester.tap(find.byKey(const ValueKey('search-kind-all')));
        await settle(tester);
        await tester.tap(find.byKey(const ValueKey('search-chat-food')));
        await settle(tester);
        expect(location(router), '/chat');
        expect(container.read(activeConversationIdProvider), 'food');
        tester.takeException();
      });
    });

    testWidgets('no files on this server is not a failure; no answer is said', (tester) async {
      await seed(tester);
      await app.withApp(tester, TargetPlatform.android, size: _phone, overrides: [
        generatedFilesRepositoryProvider.overrideWithValue(_Files(null)),
        knowledgeCenterProvider.overrideWithValue(_Knowledge(null)),
      ], (router, container) async {
        router.go(SearchPage.path);
        await settle(tester);
        await type(tester, 'aswan');
        expect(find.byKey(const ValueKey('search-chat-trip')), findsOneWidget);
        expect(find.text(_en.searchFilesIncomplete), findsOneWidget);
        final files = await container.read(searchableFilesProvider.future);
        expect(files.made, isEmpty);
        expect(files.incomplete, isTrue);
        tester.takeException();
      });
    });

    testWidgets('Arabic: opened from the menu, right to left, and Back returns', (tester) async {
      await seed(tester);
      await app.withApp(tester, TargetPlatform.android, size: _phone, locale: const Locale('ar'), overrides: found,
          (router, container) async {
        await tester.tap(find.byKey(const ValueKey('side-menu-button')).first);
        await settle(tester);
        await tester.tap(find.byKey(const ValueKey('side-menu-search')));
        await settle(tester);
        expect(location(router), SearchPage.path);
        expect(find.text(_ar.searchIntro), findsOneWidget);
        await type(tester, 'Aswan');
        expect(find.text(_ar.searchFileMade), findsWidgets);
        expect(tester.takeException(), isNull);
        await tester.tap(find.byType(BackButton));
        await settle(tester);
        expect(location(router), '/chat');
        tester.takeException();
      });
    });
  });
}
