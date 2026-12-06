import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

/// `createdAt` is stored in whole seconds, so a prompt and its reply (saved milliseconds apart)
/// usually tie. The chat list must still show the prompt first: ties break on insertion order.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late AppDatabase db;
  late ChatRepository repo;
  late ProviderContainer container;

  setUp(() async {
    await EncryptionService.init();
    db = AppDatabase.forTesting(NativeDatabase.memory());
    container = ProviderContainer(overrides: [databaseProvider.overrideWithValue(db)]);
    repo = container.read(chatRepositoryProvider);
  });

  tearDown(() => container.dispose());

  final sameSecond = DateTime(2026, 1, 1, 12, 0, 0);

  Future<void> insert(String id, String role, DateTime at) => db.into(db.messages).insert(
        MessagesCompanion.insert(
          id: id,
          conversationId: 'c1',
          role: role,
          content: id,
          createdAt: at,
        ),
      );

  // Ids sort so that "a" would come first by id, to prove id is not the tie-break.
  test('a prompt and reply saved in the same second show prompt first (limited)', () async {
    await insert('z-user', 'user', sameSecond);
    await insert('a-assistant', 'assistant', sameSecond);
    final messages = await repo.watchMessages('c1', limit: 50).first;
    expect(messages.map((m) => m.id), ['z-user', 'a-assistant']);
  });

  test('a prompt and reply saved in the same second show prompt first (unlimited)', () async {
    await insert('z-user', 'user', sameSecond);
    await insert('a-assistant', 'assistant', sameSecond);
    final messages = await repo.watchMessages('c1').first;
    expect(messages.map((m) => m.id), ['z-user', 'a-assistant']);
  });

  test('two turns inside one second keep their order', () async {
    for (final (id, role) in [('u1', 'user'), ('a1', 'assistant'), ('u2', 'user'), ('a2', 'assistant')]) {
      await insert(id, role, sameSecond);
    }
    final messages = await repo.watchMessages('c1', limit: 50).first;
    expect(messages.map((m) => m.id), ['u1', 'a1', 'u2', 'a2']);
  });

  test('a limit keeps the newest rows in chronological order across ties', () async {
    await insert('old', 'user', sameSecond.subtract(const Duration(minutes: 5)));
    await insert('u', 'user', sameSecond);
    await insert('a', 'assistant', sameSecond);
    final messages = await repo.watchMessages('c1', limit: 2).first;
    expect(messages.map((m) => m.id), ['u', 'a']);
  });
}
