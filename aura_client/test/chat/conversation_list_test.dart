// The sidebar names a conversation by what it was about, lists the newest first, and does not
// throw on a short session id.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_sidebar.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('conversationTitleFrom', () {
    test('is the first message on one line', () {
      expect(conversationTitleFrom('  Summarise\n the   migration plan  '), 'Summarise the migration plan');
    });

    test('cuts a long message at the limit with an ellipsis', () {
      final title = conversationTitleFrom('word ' * 40)!;
      expect(title.length, lessThanOrEqualTo(48));
      expect(title, endsWith('…'));
    });

    test('is null when nothing readable is left', () {
      expect(conversationTitleFrom('   \n '), isNull);
    });

    test('drops the images-attached marker', () {
      expect(conversationTitleFrom('What is in this photo?\n\n[2 images attached]'), 'What is in this photo?');
    });
  });

  group('shortSessionId', () {
    test('takes at most five characters of the last segment', () {
      expect(shortSessionId('session_1700000000000'), '17000');
    });

    test('does not throw on a short segment or a bare id', () {
      expect(shortSessionId('session_ab'), 'ab');
      expect(shortSessionId('x'), 'x');
      expect(shortSessionId(''), '');
    });
  });

  group('repository', () {
    late AppDatabase db;
    late ProviderContainer container;

    Future<void> insert(String id, String conversation, String role, String content, int minute) {
      return db.into(db.messages).insert(MessagesCompanion.insert(
            id: id,
            conversationId: conversation,
            role: role,
            content: content,
            createdAt: DateTime(2026, 11, 30, 12, minute),
          ));
    }

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
      container = ProviderContainer(overrides: [databaseProvider.overrideWith((ref) => db)]);
    });

    tearDown(() async {
      container.dispose();
      await db.close();
    });

    test('lists the conversation with the newest message first', () async {
      await insert('a1', 'old_chat', 'user', 'first', 1);
      await insert('b1', 'busy_chat', 'user', 'second', 2);
      await insert('c1', 'new_chat', 'user', 'third', 3);
      // The oldest conversation gets a fresh message: it moves to the top.
      await insert('a2', 'old_chat', 'assistant', 'reply', 4);

      final list = await container.read(chatRepositoryProvider).watchConversations().first;
      expect(list, ['old_chat', 'new_chat', 'busy_chat']);
    });

    test('titles a conversation by its first user message, not the assistant\'s', () async {
      await insert('a1', 'chat_1', 'assistant', 'Welcome!', 1);
      await insert('u1', 'chat_1', 'user', 'Plan the release', 2);
      await insert('u2', 'chat_1', 'user', 'And the rollback', 3);

      final title = await container.read(chatRepositoryProvider).watchConversationTitle('chat_1').first;
      expect(title, 'Plan the release');
    });

    test('has no title until the user has written something', () async {
      await insert('a1', 'chat_2', 'assistant', 'Welcome!', 1);
      final title = await container.read(chatRepositoryProvider).watchConversationTitle('chat_2').first;
      expect(title, isNull);
    });

    test('titles every conversation from one query, decrypted, first user message each', () async {
      await insert('a1', 'chat_1', 'assistant', 'Welcome!', 1);
      await insert('u1', 'chat_1', 'user', 'Plan the release', 2);
      await insert('u2', 'chat_1', 'user', 'And the rollback', 3);
      await insert('u3', 'chat_2', 'user', 'Summarise\n the   logs', 4);
      await insert('a2', 'chat_3', 'assistant', 'Only a greeting', 5);

      final titles = await container.read(chatRepositoryProvider).watchConversationTitles().first;
      expect(titles, {'chat_1': 'Plan the release', 'chat_2': 'Summarise the logs'});
    });
  });
}
