/// Settings > Personalization (simpler app, step 4): the lasting memory switch, and what AURA
/// remembers in plain sentences to add, edit, remove or clear.
library;

import 'package:aura_client/core/ai/chat_sources_choice.dart';
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/memory_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_preferences_repository.dart';
import 'package:aura_client/features/settings/presentation/personalization_page.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

class _Memories extends MemoryRepository {
  _Memories(super.db, super.ref, this.items);

  final List<MemoryItem> items;
  final calls = <String>[];

  /// What a delete answers: the server confirmed it, only this device did, or it failed.
  Object answer = true;

  /// Words the server refuses to keep.
  String? refused;

  @override
  Future<List<MemoryItem>> syncMemories({int limit = 100, int offset = 0, bool throwOnFailure = false}) async =>
      List.of(items);

  @override
  Future<MemorySaveOutcome> saveMemory(String fact, {String kind = 'semantic', String? subject}) async {
    calls.add('save:$fact');
    if (fact == refused) throw StateError('refused');
    items.insert(0, MemoryItem(id: 'new', content: fact));
    return MemorySaveOutcome.saved;
  }

  @override
  Future<bool> deleteMemory(String id) async {
    calls.add('forget:$id');
    if (answer is! bool) throw answer;
    items.removeWhere((m) => m.id == id);
    return answer as bool;
  }
}

/// A row leaving with its Undo keeps a timer, so these tests step rather than settle.
Future<void> _step(WidgetTester tester) async {
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 400));
}

void main() {
  late _Memories memories;

  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<void> pump(WidgetTester tester, {Locale locale = const Locale('en'), List<MemoryItem>? items}) async {
    tester.view.physicalSize = const Size(390, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    addTearDown(db.close);
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [
        databaseProvider.overrideWithValue(db),
        memoryRepositoryProvider.overrideWith((ref) => memories = _Memories(
            db, ref, items ?? [MemoryItem(id: 'm1', content: 'Likes tea'), MemoryItem(id: 'm2', content: 'Lives in Cairo')])),
        skillProposalsProvider.overrideWith((ref) async => const []),
        pendingLessonsProvider.overrideWith((ref) async => const []),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const PersonalizationPage(),
      ),
    ));
    await tester.pumpAndSettle();
  }

  Future<void> menu(WidgetTester tester, String id, String choice) async {
    await tester.tap(find.byKey(Key('memory-menu-$id')));
    await tester.pumpAndSettle();
    await tester.tap(find.text(choice).last);
    await _step(tester);
  }

  testWidgets('the memory switch lasts, and a chat nobody touched follows it', (tester) async {
    await pump(tester);
    bool on() => tester.widget<SwitchListTile>(find.byKey(const Key('use-memory'))).value;
    expect(on(), isTrue);
    await tester.tap(find.byKey(const Key('use-memory')));
    await tester.pumpAndSettle();
    expect(on(), isFalse);
    final store = ProviderScope.containerOf(tester.element(find.byType(PersonalizationPage)))
        .read(chatSourcesChoiceStoreProvider);
    expect(await store.loadUseMemory(), isFalse);
  });

  testWidgets('adding saves the sentence as it was typed', (tester) async {
    await pump(tester);
    await tester.tap(find.byKey(const Key('memory-add')));
    await tester.pumpAndSettle();
    await tester.enterText(
        find.descendant(of: find.byKey(const Key('memory-text')), matching: find.byType(TextField)), ' I prefer short answers ');
    await tester.tap(find.text(_en.commonSave));
    await tester.pumpAndSettle();
    expect(memories.calls, ['save:I prefer short answers']);
    expect(find.text('I prefer short answers'), findsOneWidget);
  });

  testWidgets('editing replaces the old words, and closing without a change does nothing', (tester) async {
    await pump(tester);
    await menu(tester, 'm1', _en.personalizationEdit);
    await tester.pumpAndSettle();
    expect(find.text(_en.personalizationEditTitle), findsOneWidget);
    await tester.tap(find.text(_en.commonSave));
    await tester.pumpAndSettle();
    expect(memories.calls, isEmpty);

    await menu(tester, 'm1', _en.personalizationEdit);
    await tester.pumpAndSettle();
    await tester.enterText(
        find.descendant(of: find.byKey(const Key('memory-text')), matching: find.byType(TextField)), 'Likes coffee');
    await tester.tap(find.text(_en.commonSave));
    await tester.pumpAndSettle();
    expect(memories.calls.toSet(), {'forget:m1', 'save:Likes coffee'});
    expect(find.text('Likes tea'), findsNothing);
    expect(find.text('Likes coffee'), findsOneWidget);
  });

  testWidgets('an edit the server refuses keeps what was there', (tester) async {
    await pump(tester);
    memories.refused = 'secret';
    await menu(tester, 'm1', _en.personalizationEdit);
    await tester.pumpAndSettle();
    await tester.enterText(
        find.descendant(of: find.byKey(const Key('memory-text')), matching: find.byType(TextField)), 'secret');
    await tester.tap(find.text(_en.commonSave));
    await tester.pumpAndSettle();
    expect(memories.calls, ['forget:m1', 'save:secret', 'save:Likes tea']);
    expect(find.text('Likes tea'), findsOneWidget);
  });

  group('removing one', () {
    testWidgets('hides it at once, and Undo brings it back with nothing deleted', (tester) async {
      await pump(tester);
      await menu(tester, 'm1', _en.personalizationRemove);
      expect(find.text('Likes tea'), findsNothing);
      expect(find.text('Lives in Cairo'), findsOneWidget);
      expect(memories.calls, isEmpty, reason: 'not before the Undo window closes');
      await tester.tap(find.text(_en.commonUndo));
      await tester.pumpAndSettle();
      expect(find.text('Likes tea'), findsOneWidget);
      expect(memories.calls, isEmpty);
    });

    testWidgets('deletes it once the window closes, and says when the server did not confirm', (tester) async {
      await pump(tester, locale: const Locale('ar'));
      memories.answer = false;
      await menu(tester, 'm1', _ar.personalizationRemove);
      expect(find.text(_ar.memoryForgotten), findsOneWidget);
      await tester.pump(const Duration(seconds: 10));
      await _step(tester);
      await _step(tester);
      expect(memories.calls, ['forget:m1']);
      expect(find.text('Likes tea'), findsNothing);
      expect(find.text(_ar.memoryForgottenLocally), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 1));
    });

    testWidgets('a delete that fails brings it back and says why', (tester) async {
      await pump(tester);
      memories.answer = StateError('no');
      await menu(tester, 'm1', _en.personalizationRemove);
      await tester.pump(const Duration(seconds: 10));
      await _step(tester);
      await _step(tester);
      expect(find.text('Likes tea'), findsOneWidget);
      expect(find.textContaining('Could not forget this memory'), findsOneWidget);
      await tester.pumpAndSettle(const Duration(seconds: 1));
    });
  });

  testWidgets('clearing asks first, then empties the list', (tester) async {
    await pump(tester);
    await tester.tap(find.byKey(const Key('memory-clear')));
    await tester.pumpAndSettle();
    expect(find.text(_en.personalizationClearTitle), findsOneWidget);
    await tester.tap(find.text(_en.cancel));
    await tester.pumpAndSettle();
    expect(memories.calls, isEmpty);

    await tester.tap(find.byKey(const Key('memory-clear')));
    await tester.pumpAndSettle();
    await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.text(_en.personalizationClear)));
    await tester.pumpAndSettle();
    expect(memories.calls, ['forget:m1', 'forget:m2']);
    expect(find.byKey(const Key('memory-empty')), findsOneWidget);
    expect(find.byKey(const Key('memory-clear')), findsNothing, reason: 'nothing left to clear');
  });

  testWidgets('a long list shows its first eight, and the rest on Show all', (tester) async {
    await pump(tester, items: [for (var i = 0; i < 12; i++) MemoryItem(id: '$i', content: 'Fact $i')]);
    expect(find.textContaining('Fact '), findsNWidgets(8));
    await tester.tap(find.byKey(const Key('memory-show-all')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Fact '), findsNWidgets(12));
    expect(find.byKey(const Key('memory-show-all')), findsNothing);
  });
}
