// Schema 17 adds `conversations` (a chat's title and pin, synced). A device on schema 16 must
// gain the table on upgrade with its existing chats untouched.
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:drift/drift.dart' hide isNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('upgrading from 16 creates conversations and keeps messages', () async {
    await EncryptionService.init();
    final dir = await Directory.systemTemp.createTemp('aura_schema_');
    addTearDown(() => dir.delete(recursive: true));
    final file = File('${dir.path}/app.sqlite');

    // A schema-16 database: today's tables minus `conversations`, with one chat in it.
    final old = AppDatabase.forTesting(NativeDatabase(file));
    await old.into(old.messages).insert(MessagesCompanion.insert(
          id: 'm1',
          conversationId: 'session_1',
          role: 'user',
          content: 'Plan the release',
          createdAt: DateTime(2026, 12, 1),
        ));
    await old.customStatement('DROP TABLE conversations');
    await old.customStatement('PRAGMA user_version = 16');
    await old.close();

    final upgraded = AppDatabase.forTesting(NativeDatabase(file));
    addTearDown(upgraded.close);

    expect(await upgraded.select(upgraded.conversations).get(), isEmpty);
    await upgraded.into(upgraded.conversations).insert(
          ConversationsCompanion.insert(id: 'c1', conversationId: 'session_1', title: const Value('Release')),
        );
    expect((await upgraded.select(upgraded.conversations).getSingle()).title, 'Release');
    expect((await upgraded.select(upgraded.messages).getSingle()).content, 'Plan the release');
    final version = await upgraded.customSelect('PRAGMA user_version').getSingle();
    expect(version.data.values.single, 17);
  });
}
