// The Chats list files each chat under Today, Yesterday or Earlier by the local date of its newest
// message, and shows a short time or date beside its title. Every case here uses a fixed "now",
// so none of it depends on when or where the suite runs.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chats_list_activity.dart';
import 'package:aura_client/features/chat/presentation/chats_list_grouping.dart';
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('chatsListDayOf', () {
    final now = DateTime(2026, 12, 12, 14, 30);

    test('the same local day is Today, the day before Yesterday, older Earlier', () {
      expect(chatsListDayOf(DateTime(2026, 12, 12, 0, 0), now), ChatsListDay.today);
      expect(chatsListDayOf(DateTime(2026, 12, 12, 14, 29), now), ChatsListDay.today);
      expect(chatsListDayOf(DateTime(2026, 12, 11, 23, 59), now), ChatsListDay.yesterday);
      expect(chatsListDayOf(DateTime(2026, 12, 11, 0, 0), now), ChatsListDay.yesterday);
      expect(chatsListDayOf(DateTime(2026, 12, 10, 23, 59), now), ChatsListDay.earlier);
      expect(chatsListDayOf(DateTime(2025, 12, 12, 14, 30), now), ChatsListDay.earlier);
    });

    test('just after midnight, a message one minute old is Yesterday', () {
      final justAfterMidnight = DateTime(2026, 12, 12, 0, 0, 30);
      expect(chatsListDayOf(DateTime(2026, 12, 11, 23, 59, 30), justAfterMidnight), ChatsListDay.yesterday);
      expect(chatsListDayOf(DateTime(2026, 12, 12, 0, 0, 0), justAfterMidnight), ChatsListDay.today);
      // And just before midnight, a message from the morning is still Today.
      final justBeforeMidnight = DateTime(2026, 12, 12, 23, 59, 59);
      expect(chatsListDayOf(DateTime(2026, 12, 12, 0, 0, 1), justBeforeMidnight), ChatsListDay.today);
      expect(chatsListDayOf(DateTime(2026, 12, 11, 0, 0, 1), justBeforeMidnight), ChatsListDay.yesterday);
    });

    test('Yesterday crosses a month and a year boundary by date', () {
      final newYear = DateTime(2027, 1, 1, 0, 5);
      expect(chatsListDayOf(DateTime(2026, 12, 31, 22, 0), newYear), ChatsListDay.yesterday);
      expect(chatsListDayOf(DateTime(2026, 12, 30, 22, 0), newYear), ChatsListDay.earlier);
      final march = DateTime(2027, 3, 1, 9, 0);
      expect(chatsListDayOf(DateTime(2027, 2, 28, 9, 0), march), ChatsListDay.yesterday);
    });

    test('a time stored in UTC is compared on the local calendar', () {
      final local = DateTime(2026, 12, 12, 0, 10);
      expect(chatsListDayOf(local.toUtc(), DateTime(2026, 12, 12, 9, 0)), ChatsListDay.today);
      expect(chatsListDayOf(local.toUtc(), DateTime(2026, 12, 13, 9, 0)), ChatsListDay.yesterday);
    });

    test('a time a little ahead of this device, and an unknown time', () {
      expect(chatsListDayOf(now.add(const Duration(minutes: 3)), now), ChatsListDay.today);
      expect(chatsListDayOf(DateTime(2026, 12, 14), now), ChatsListDay.today);
      expect(chatsListDayOf(null, now), ChatsListDay.earlier);
    });
  });

  test('groupChatsByDay keeps the incoming order inside each group and leaves out empty ones', () {
    final now = DateTime(2026, 12, 12, 9, 0);
    final groups = groupChatsByDay(
      ['a', 'b', 'c', 'd', 'e'],
      {
        'a': DateTime(2026, 12, 12, 8, 0),
        'b': DateTime(2026, 12, 12, 7, 0),
        'c': DateTime(2026, 11, 30),
        'd': DateTime(2026, 11, 2),
        // 'e' has no message on this device yet.
      },
      now,
    );
    expect(groups.map((g) => g.day), [ChatsListDay.today, ChatsListDay.earlier]);
    expect(groups[0].ids, ['a', 'b']);
    expect(groups[1].ids, ['c', 'd', 'e']);
    expect(groupChatsByDay(const [], const {}, now), isEmpty);
  });

  group('chatsListTimeLabel', () {
    final now = DateTime(2026, 12, 12, 16, 0); // a Saturday

    test('time today, weekday this week, month and day this year, full date before', () {
      expect(chatsListTimeLabel(DateTime(2026, 12, 12, 14, 14), now, 'en'), contains('2:14'));
      expect(chatsListTimeLabel(DateTime(2026, 12, 12, 14, 14), now, 'en'), contains('PM'));
      expect(chatsListTimeLabel(DateTime(2026, 12, 12, 14, 14), now, 'en', use24Hour: true), '14:14');
      expect(chatsListTimeLabel(DateTime(2026, 12, 11, 9, 0), now, 'en'), 'Fri');
      expect(chatsListTimeLabel(DateTime(2026, 12, 6, 9, 0), now, 'en'), 'Sun');
      expect(chatsListTimeLabel(DateTime(2026, 12, 5, 9, 0), now, 'en'), 'Dec 5');
      expect(chatsListTimeLabel(DateTime(2026, 11, 17, 9, 0), now, 'en'), 'Nov 17');
      expect(chatsListTimeLabel(DateTime(2025, 11, 17, 9, 0), now, 'en'), 'Nov 17, 2025');
    });
  });

  group('chatPreviewFrom', () {
    test('one line, without Markdown marks or the images marker', () {
      expect(chatPreviewFrom('## Plan\n\nUse **two** steps:\n- `git pull`'), 'Plan Use two steps: - git pull');
      expect(chatPreviewFrom('> quoted\nanswer'), 'quoted answer');
      expect(chatPreviewFrom('```dart\nvoid main() {}\n```'), 'dart void main() {}');
      expect(chatPreviewFrom('   '), isNull);
      expect(chatPreviewFrom(''), isNull);
    });

    test('a long message is cut with an ellipsis', () {
      final preview = chatPreviewFrom('word ' * 100, maxLength: 20)!;
      expect(preview.length, 20);
      expect(preview.endsWith('…'), isTrue);
    });
  });

  test('watchChatsListActivity gives each chat its newest message, decrypted', () async {
    await EncryptionService.init();
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    addTearDown(db.close);
    Future<void> add(String id, String conv, String role, String content, DateTime at) =>
        db.into(db.messages).insert(MessagesCompanion.insert(
              id: id,
              conversationId: conv,
              role: role,
              content: content,
              createdAt: at,
            ));
    await add('1', 'chat_a', 'user', 'Fix the loop', DateTime(2026, 12, 12, 14, 0));
    await add('2', 'chat_a', 'assistant', 'The dependency array changes every render.', DateTime(2026, 12, 12, 14, 1));
    await add('3', 'chat_b', 'user', 'Older question', DateTime(2026, 11, 17, 9, 0));
    await add('4', 'chat_c', 'user', 'Waiting', DateTime(2026, 12, 12, 15, 0));
    await add('5', 'chat_c', 'assistant', '', DateTime(2026, 12, 12, 15, 0));

    final activity = await watchChatsListActivity(db).first;
    expect(activity['chat_a']!.at, DateTime(2026, 12, 12, 14, 1));
    expect(activity['chat_a']!.preview, 'The dependency array changes every render.');
    expect(activity['chat_b']!.preview, 'Older question');
    // Two newest rows at the same time: the one with text wins.
    expect(activity['chat_c']!.preview, 'Waiting');
  });
}
