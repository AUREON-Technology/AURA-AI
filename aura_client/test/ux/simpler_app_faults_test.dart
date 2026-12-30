/// Step 1 of the simpler app (docs/plans/simpler-app-screens_plan.md): the faults that have no test
/// file of their own. A delete can be taken back, a pasted text survives a failed save, a stopped
/// answer is not an error, and the permission sheet leads to Permissions.
library;

import 'dart:async';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
import 'package:aura_client/features/chat/presentation/open_conversation.dart';
import 'package:aura_client/features/knowledge/domain/knowledge_document.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_center_page.dart';
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/features/memory/presentation/memory_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/features/permissions/data/permissions_repository.dart';
import 'package:aura_client/features/permissions/presentation/permission_mode_chip.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart' show debugDefaultTargetPlatformOverride;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

Widget _app(Widget home, List<Override> overrides, {Locale locale = const Locale('en')}) => ProviderScope(
      retry: (_, _) => null,
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: home,
      ),
    );

class _Memories extends MemoryRepository {
  _Memories(super.db, super.ref);

  final items = [MemoryItem(id: 'm1', content: 'Likes tea'), MemoryItem(id: 'm2', content: 'Lives in Cairo')];
  final deleted = <String>[];

  /// What a delete answers: the server confirmed it, only this device did, or it failed.
  Object answer = true;

  @override
  Future<List<MemoryItem>> syncMemories({int limit = 100, int offset = 0, bool throwOnFailure = false}) async =>
      List.of(items);

  @override
  Future<bool> deleteMemory(String id) async {
    deleted.add(id);
    if (answer is! bool) throw answer;
    items.removeWhere((m) => m.id == id);
    return answer as bool;
  }
}

class _Knowledge extends KnowledgeViewModel {
  final removed = <String>[];
  final saved = <String>[];
  Completer<bool>? storing;

  @override
  KnowledgeUiState build() => const KnowledgeUiState(documents: [
        KnowledgeDocument(id: 'd1', title: 'Lease', version: 1, status: 'ready'),
        KnowledgeDocument(id: 'd2', title: 'Recipes', version: 1, status: 'ready'),
      ]);

  @override
  Future<bool> ingest({required String title, required String content, String? documentId}) {
    saved.add(content);
    return (storing = Completer<bool>()).future;
  }

  @override
  Future<void> remove(String documentId) async {
    removed.add(documentId);
    state = state.copyWith(documents: [for (final d in state.documents) if (d.id != documentId) d]);
  }
}

TelemetryLog _log(String id, String type, String? error) => TelemetryLog(
      id: id,
      eventType: type,
      isOffline: false,
      latencyMs: 1,
      modelUsed: 'server-sse',
      agentUsed: 'auto',
      errorMessage: error,
      createdAt: DateTime(2026, 12, 30),
    );

/// One animation (a snackbar coming or going) from its first frame to its last.
Future<void> _step(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 800));
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('forgetting a memory', () {
    late _Memories memories;

    Future<void> pump(WidgetTester tester, {Locale locale = const Locale('en')}) async {
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      await tester.pumpWidget(_app(const MemoryPage(), [
        databaseProvider.overrideWithValue(db),
        memoryRepositoryProvider.overrideWith((ref) => memories = _Memories(db, ref)),
      ], locale: locale));
      await tester.pumpAndSettle();
    }

    testWidgets('hides it at once, and Undo brings it back with nothing deleted', (tester) async {
      await pump(tester);
      await tester.tap(find.byIcon(Icons.delete_outline).first);
      await _step(tester);
      expect(find.text('Likes tea'), findsNothing);
      expect(find.text('Lives in Cairo'), findsOneWidget);
      expect(memories.deleted, isEmpty, reason: 'not before the Undo window closes');
      await tester.tap(find.text(_en.commonUndo));
      await tester.pumpAndSettle();
      expect(find.text('Likes tea'), findsOneWidget);
      expect(memories.deleted, isEmpty);
    });

    testWidgets('deletes it once the window closes, and says when the server did not confirm', (tester) async {
      await pump(tester, locale: const Locale('ar'));
      memories.answer = false;
      await tester.tap(find.byIcon(Icons.delete_outline).first);
      await _step(tester);
      expect(find.text(_ar.memoryForgotten), findsOneWidget);
      await tester.pump(const Duration(seconds: 10));
      await _step(tester);
      await _step(tester);
      expect(memories.deleted, ['m1']);
      expect(find.text('Likes tea'), findsNothing);
      expect(find.text(_ar.memoryForgottenLocally), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 1));
    });

    testWidgets('a delete that fails brings it back and says why', (tester) async {
      await pump(tester);
      memories.answer = StateError('no');
      await tester.tap(find.byIcon(Icons.delete_outline).first);
      await _step(tester);
      await tester.pump(const Duration(seconds: 10));
      await _step(tester);
      await _step(tester);
      expect(find.text('Likes tea'), findsOneWidget);
      expect(find.textContaining('Could not forget this memory'), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 1));
    });
  });

  group('documents', () {
    late _Knowledge knowledge;

    Future<void> pump(WidgetTester tester) async {
      tester.view.physicalSize = const Size(420, 2000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(_app(const KnowledgeCenterPage(), [
        knowledgeViewModelProvider.overrideWith(() => knowledge = _Knowledge()),
      ]));
      await tester.pumpAndSettle();
    }

    testWidgets('a deleted one can be taken back, and goes once the window closes', (tester) async {
      await pump(tester);
      await tester.tap(find.byIcon(Icons.delete_outline).first);
      await _step(tester);
      expect(find.text('Lease'), findsNothing);
      expect(knowledge.removed, isEmpty);
      await tester.tap(find.text(_en.commonUndo));
      await tester.pumpAndSettle();
      expect(find.text('Lease'), findsOneWidget);

      await tester.tap(find.byIcon(Icons.delete_outline).first);
      await _step(tester);
      expect(find.text(_en.knowledgeDocumentDeleted), findsOneWidget);
      await tester.pump(const Duration(seconds: 10));
      await tester.pumpAndSettle();
      expect(knowledge.removed, ['d1']);
      expect(find.text('Lease'), findsNothing);
    });

    testWidgets('a pasted text stays until it is stored', (tester) async {
      await pump(tester);
      final fields = find.byType(TextField);
      await tester.enterText(fields.at(0), 'Notes');
      await tester.enterText(fields.at(1), 'A long pasted text');
      final save = find.byType(AuraButton).first;
      await tester.tap(save);
      await tester.pump();
      expect(tester.widget<AuraButton>(save).loading, isTrue);
      expect(tester.widget<AuraButton>(save).onPressed, isNull, reason: 'a second tap must not store it twice');

      knowledge.storing!.complete(false);
      await tester.pumpAndSettle();
      expect(find.text('A long pasted text'), findsOneWidget, reason: 'the save failed');

      await tester.tap(save);
      await tester.pump();
      knowledge.storing!.complete(true);
      await tester.pumpAndSettle();
      expect(knowledge.saved, ['A long pasted text', 'A long pasted text']);
      expect(find.text('A long pasted text'), findsNothing);
      expect(find.text('Notes'), findsNothing);
    });
  });

  group('notifications', () {
    test('an answer the person stopped is not a failure anywhere; a real one still is', () {
      expect(AppNotification.fromTelemetry(_log('a', 'interrupted', 'stopped_by_user')), isNull);
      expect(AppNotification.fromTelemetry(_log('b', 'error', 'boom'))?.isError, isTrue);
    });

    for (final (platform, ids) in [
      (TargetPlatform.android, ['server:n1']),
      (TargetPlatform.windows, ['server:n1', 'b']),
    ]) {
      testWidgets('the device log is listed on the desktop app only (${platform.name})', (tester) async {
        debugDefaultTargetPlatformOverride = platform;
        final db = _Log();
        final container = ProviderContainer(overrides: [
          databaseProvider.overrideWithValue(db),
          serverInboxProvider.overrideWith((ref) async => ServerInbox(items: [
                ServerNotification(
                  id: 'n1', kind: 'plan_ready', params: const {'task_id': 't'}, read: false,
                  createdAt: DateTime(2026, 12, 31),
                ),
              ], unread: 1)),
        ]);
        container.listen(notificationsProvider, (_, _) {});
        await container.read(serverInboxProvider.future);
        await tester.pump();
        await tester.pump();
        final listed = await container.read(notificationsProvider.future);
        expect([for (final n in listed) n.id], ids);
        container.dispose();
        debugDefaultTargetPlatformOverride = null;
      });
    }

    testWidgets('one about a Code session on this device opens its Code page', (tester) async {
      AppNotification about(String id) => AppNotification(
            id: 'server:$id', title: 'about $id', message: '', createdAt: DateTime(2026), isError: false,
            fromServer: true, serverRead: true, conversationId: id,
          );
      final router = GoRouter(routes: [
        GoRoute(
          path: '/',
          builder: (_, _) => Scaffold(
            body: Column(children: [
              for (final id in ['chat-1', 'code-1']) NotificationTile(item: about(id), inSheet: false),
            ]),
          ),
        ),
        GoRoute(path: '/chat', builder: (_, _) => const Scaffold(body: Text('chat page'))),
        GoRoute(
          path: '/engineer-session/:id',
          builder: (_, state) => Scaffold(body: Text('code ${state.pathParameters['id']}')),
        ),
      ]);
      await tester.pumpWidget(ProviderScope(
        overrides: [codeConversationIdsProvider.overrideWithValue(const {'code-1'})],
        child: MaterialApp.router(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ));
      await tester.pumpAndSettle();
      await tester.tap(find.text('about code-1'));
      await tester.pumpAndSettle();
      expect(find.text('code code-1'), findsOneWidget);
      router.pop();
      await tester.pumpAndSettle();
      await tester.tap(find.text('about chat-1'));
      await tester.pumpAndSettle();
      expect(find.text('chat page'), findsOneWidget);
    });
  });

  testWidgets('the permission sheet leads to Permissions, for the chat it was opened from', (tester) async {
    final router = GoRouter(routes: [
      GoRoute(
        path: '/',
        builder: (_, _) => const Scaffold(body: PermissionModeChip(conversationId: 'chat-1')),
      ),
      GoRoute(path: '/permissions', builder: (_, state) => Scaffold(body: Text('permissions of ${state.uri.queryParameters['session']}'))),
    ]);
    await tester.pumpWidget(ProviderScope(
      overrides: [
        permissionsInfoProvider.overrideWith((ref) async =>
            const PermissionsInfo(supported: true, modes: ['ask', 'plan', 'edits'], scopes: ['once', 'chat'])),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        locale: const Locale('ar'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('permission-mode-chip')));
    await tester.pumpAndSettle();
    expect(find.text(_ar.permManage), findsOneWidget);
    await tester.tap(find.byKey(const Key('permission-mode-manage')));
    await tester.pumpAndSettle();
    expect(find.text('permissions of chat-1'), findsOneWidget);
    expect(find.byType(PermissionModeSheet), findsNothing);
  });

  test('the first screen no longer promises a reminder', () {
    for (final l10n in [_en, _ar]) {
      expect(l10n.chatSuggestTaskPrompt.toLowerCase(), isNot(anyOf(contains('remind'), contains('ذكّر'))));
    }
  });
}

/// A device log with a stopped answer and a real failure in it.
class _Log implements AppDatabase {
  @override
  Stream<List<TelemetryLog>> watchTelemetry() =>
      Stream.value([_log('a', 'interrupted', 'stopped_by_user'), _log('b', 'error', 'boom')]);

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
