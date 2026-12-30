// Every opening starts a new chat (docs/plans/new-chat-on-open_plan.md): what the first chat of a
// start is, when coming back to the phone app counts as an opening, what the desktop app keeps
// between two starts, and the way back to the last chat on a phone's Home.
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/vision/chat_images.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/chat_opening.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_return.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/chats_list_grouping.dart';
import 'package:aura_client/features/chat/presentation/widgets/continue_last_chat.dart';
import 'package:aura_client/features/voice_live/presentation/live_voice_state.dart';
import 'package:aura_client/features/voice_live/presentation/live_voice_view_model.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' show Value;
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _NoApprovals implements ServerApprovalsClient {
  @override
  Future<List<ServerApproval>> pending() async => const [];
}

class _Call extends LiveVoiceViewModel {
  @override
  LiveVoiceState build() => const LiveVoiceState(phase: 'listening', sessionId: 'open');
  void end() => state = const LiveVoiceState();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));
  final ar = lookupAppLocalizations(const Locale('ar'));
  late AppDatabase db;
  late DateTime now;

  setUpAll(EncryptionService.init);

  setUp(() {
    SharedPreferences.setMockInitialValues({});
    db = AppDatabase.forTesting(NativeDatabase.memory());
    now = DateTime(2026, 12, 24, 20);
  });
  tearDown(() => db.close());

  ProviderContainer containerWith({ChatToReopen? reopen, _Call? call}) {
    final container = ProviderContainer(overrides: [
      databaseProvider.overrideWithValue(db),
      serverApprovalsClientProvider.overrideWithValue(_NoApprovals()),
      chatsListClockProvider.overrideWithValue(() => now),
      chatReturnClockProvider.overrideWithValue(() => now),
      if (reopen != null) chatToReopenProvider.overrideWithValue(reopen),
      if (call != null) liveVoiceViewModelProvider.overrideWith(() => call),
    ]);
    addTearDown(container.dispose);
    return container;
  }

  Future<void> message(String conv, String role, String content, {DateTime? at, TurnMeta? meta}) =>
      db.into(db.messages).insert(MessagesCompanion.insert(
            id: '$conv-$role-${content.hashCode}',
            conversationId: conv,
            role: role,
            content: content,
            createdAt: at ?? now,
            turnMetaJson: Value(meta?.encode()),
          ));

  group('the first chat of a start', () {
    test('is a new one each time, never the old fixed chat, and leaves nothing in the list', () async {
      final first = containerWith();
      final second = containerWith();
      final a = first.read(activeConversationIdProvider);
      final b = second.read(activeConversationIdProvider);
      expect(a, startsWith('session_'));
      expect(b, isNot(a));
      await pumpEventQueue();
      expect(await first.read(chatRepositoryProvider).watchConversations().first, isEmpty);
      expect((await SharedPreferences.getInstance()).getKeys(), isEmpty);
    });

    test('takes the model chosen for new chats', () async {
      await const ChatModelChoiceStore().saveForNewChats(const ChatModelChoice(model: 'haiku'));
      final id = containerWith().read(activeConversationIdProvider);
      expect((await const ChatModelChoiceStore().load(id)).model, 'haiku');
    });

    test('is the refreshed page\'s own chat, whose choices stay as they were', () async {
      await const ChatModelChoiceStore().saveForNewChats(const ChatModelChoice(model: 'haiku'));
      final container = containerWith(reopen: ChatToReopen((id: 'open', isNew: false)));
      expect(container.read(activeConversationIdProvider), 'open');
      await pumpEventQueue();
      expect((await const ChatModelChoiceStore().load('open')).isAutomatic, isTrue);
    });

    test('a refreshed page\'s chat is handed out once: signing out opens a new one', () {
      final container = containerWith(reopen: ChatToReopen((id: 'open', isNew: false)));
      expect(container.read(activeConversationIdProvider), 'open');
      container.read(activeConversationIdProvider.notifier).startNew();
      expect(container.read(activeConversationIdProvider), startsWith('session_'));
    });
  });

  group('coming back to the phone app', () {
    late ProviderContainer container;

    Future<bool> awayFor(Duration time, {void Function()? meanwhile}) {
      container.read(chatReturnProvider).left();
      meanwhile?.call();
      now = now.add(time);
      return container.read(chatReturnProvider).newChatIfDue();
    }

    String open() => container.read(activeConversationIdProvider);

    Future<void> openChat({_Call? call, TurnMeta? reply}) async {
      container = containerWith(call: call);
      container.read(activeConversationIdProvider.notifier).setSession('open');
      await message('open', 'user', 'Plan two days in Luxor');
      await message('open', 'assistant', 'Day 1: the West Bank.', meta: reply, at: DateTime.now());
    }

    test('after five minutes it is a new chat; a shorter trip changes nothing', () async {
      await openChat();
      expect(await awayFor(const Duration(minutes: 4, seconds: 59)), isFalse);
      expect(open(), 'open');
      expect(await awayFor(const Duration(minutes: 5)), isTrue);
      expect(open(), isNot('open'));
      // The chat itself is untouched.
      expect(await container.read(chatRepositoryProvider).watchConversations().first, ['open']);
    });

    test('an empty chat is already new, so it stays', () async {
      container = containerWith();
      final before = open();
      expect(await awayFor(const Duration(hours: 1)), isFalse);
      expect(open(), before);
    });

    test('coming back without having left changes nothing', () async {
      await openChat();
      expect(await container.read(chatReturnProvider).newChatIfDue(), isFalse);
      expect(open(), 'open');
    });

    test('unsent text keeps the chat', () async {
      await openChat();
      bool hasText() => true;
      container.read(chatDraftProbeProvider).attach(hasText);
      expect(await awayFor(const Duration(hours: 1)), isFalse);
      container.read(chatDraftProbeProvider).detach(hasText);
      expect(await awayFor(const Duration(hours: 1)), isTrue);
    });

    test('an attached picture keeps the chat', () async {
      await openChat();
      container.read(pendingChatImagesProvider('open').notifier).state = [
        ChatImageAttachment(name: 'a.png', bytes: Uint8List(1)),
      ];
      expect(await awayFor(const Duration(hours: 1)), isFalse);
    });

    test('a reply being written keeps the chat, even when it finished meanwhile', () async {
      await openChat();
      final streams = container.read(streamingMessagesProvider.notifier)..start('open', 'r1');
      expect(
        await awayFor(const Duration(hours: 1), meanwhile: () => streams.finish('open', 'r1')),
        isFalse,
      );
      // Read by now: the next time away is an ordinary one.
      expect(await awayFor(const Duration(hours: 1)), isTrue);
    });

    test('suggested actions keep the chat', () async {
      await openChat();
      container.read(pendingActionsProvider('open').notifier).setActions([
        {'type': 'add_task', 'params': {'title': 'Call the bank'}},
      ]);
      expect(await awayFor(const Duration(hours: 1)), isFalse);
    });

    test('a call waiting for approval keeps the chat', () async {
      await openChat(
        reply: const TurnMeta(pendingToolCalls: [PendingToolCall(tool: 'send_email', approvalId: 'a1')]),
      );
      expect(await awayFor(const Duration(hours: 1)), isFalse);
    });

    test('a live voice call keeps the chat, though leaving the app ends it', () async {
      final call = _Call();
      await openChat(call: call);
      container.read(liveVoiceViewModelProvider);
      expect(await awayFor(const Duration(hours: 1), meanwhile: call.end), isFalse);
    });

    test('a chat opened while it checks, as a tapped notification does, wins', () async {
      await openChat();
      final due = awayFor(const Duration(hours: 1));
      container.read(activeConversationIdProvider.notifier).setSession('from_alert');
      expect(await due, isFalse);
      expect(open(), 'from_alert');
    });

    test('the app\'s own lifecycle drives it on a phone, and not on a computer', () async {
      void go(List<AppLifecycleState> states) {
        for (final s in states) {
          WidgetsBinding.instance.handleAppLifecycleStateChanged(s);
        }
      }

      const away = [AppLifecycleState.inactive, AppLifecycleState.hidden, AppLifecycleState.paused];
      const back = [AppLifecycleState.hidden, AppLifecycleState.inactive, AppLifecycleState.resumed];
      Future<String> trip() async {
        container.read(activeConversationIdProvider.notifier).setSession('open');
        final sub = container.listen(chatReturnDriverProvider, (_, _) {});
        go(away);
        now = now.add(const Duration(minutes: 6));
        go(back);
        await Future<void>.delayed(const Duration(milliseconds: 300));
        sub.close();
        return open();
      }

      await openChat();
      expect(await trip(), isNot('open'));
      debugDefaultTargetPlatformOverride = TargetPlatform.macOS;
      container = containerWith();
      final onMac = await trip();
      debugDefaultTargetPlatformOverride = null;
      expect(onMac, 'open');
    });
  });

  group('the desktop app between two starts', () {
    const opening = DesktopChatOpening();
    setUp(() => debugDefaultTargetPlatformOverride = TargetPlatform.windows);
    tearDown(() => debugDefaultTargetPlatformOverride = null);

    test('opens the last new chat again while nothing was sent in it, as a new chat', () async {
      final id = containerWith().read(activeConversationIdProvider);
      await pumpEventQueue();
      await const ChatPermissionModeStore().save(id, kPermissionModes.last);
      await const ChatModelChoiceStore().save(id, const ChatModelChoice(model: 'old'));

      final start = await opening.load();
      expect(start, (id: id, isNew: true));
      expect(await const ChatPermissionModeStore().load(id), isNull);
      final next = containerWith(reopen: ChatToReopen(start));
      expect(next.read(activeConversationIdProvider), id);
      await pumpEventQueue();
      expect((await const ChatModelChoiceStore().load(id)).isAutomatic, isTrue);
      expect(await opening.load(), (id: id, isNew: true));
    });

    test('opens a new chat once the last one was used', () async {
      final id = containerWith().read(activeConversationIdProvider);
      await pumpEventQueue();
      await opening.markUsed('another');
      expect(await opening.load(), isNotNull);
      await opening.markUsed(id);
      expect(await opening.load(), isNull);
    });

    test('New chat is the one remembered', () async {
      final container = containerWith()..read(activeConversationIdProvider);
      container.read(chatViewModelProvider.notifier).startNewSession();
      await pumpEventQueue();
      expect((await opening.load())?.id, container.read(activeConversationIdProvider));
    });

    test('goes back to the open chat after a restart to update, once', () async {
      await opening.reopenAfterRestart('open');
      expect(await opening.load(), (id: 'open', isNew: false));
      expect(await opening.load(), isNull);
      await opening.reopenAfterRestart('open');
      await opening.cancelReopen();
      expect(await opening.load(), isNull);
    });
  });

  group('Continue your last chat', () {
    Future<ProviderContainer> pump(WidgetTester tester, {Locale locale = const Locale('en')}) async {
      final container = containerWith();
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.light,
          locale: locale,
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Consumer(
              builder: (_, ref, _) => ContinueLastChat(activeSessionId: ref.watch(activeConversationIdProvider)),
            ),
          ),
        ),
      ));
      for (var i = 0; i < 5; i++) {
        await tester.pump(const Duration(milliseconds: 10));
      }
      return container;
    }

    Future<void> close(WidgetTester tester) async {
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    }

    final card = find.byKey(const ValueKey('home-continue-last-chat'));

    testWidgets('names the newest chat and opens it', (tester) async {
      await tester.runAsync(() => message('older', 'user', 'Fix my build', at: DateTime(2026, 12, 23, 9)));
      await tester.runAsync(() => message('newest', 'user', 'Plan two days in Luxor', at: DateTime(2026, 12, 24, 19, 40)));
      final container = await pump(tester);
      expect(find.text(en.chatContinueNamed('Plan two days in Luxor')), findsOneWidget);
      // A screen reader also hears when.
      expect(find.bySemanticsLabel(RegExp('7:40')), findsOneWidget);
      expect(find.textContaining('Fix my build'), findsNothing);
      await tester.tap(card);
      expect(container.read(activeConversationIdProvider), 'newest');
      await close(tester);
    });

    testWidgets('says when that chat was cut off', (tester) async {
      await tester.runAsync(() => message('newest', 'user', 'Plan two days in Luxor'));
      await tester.runAsync(() => message('newest', 'assistant', 'Day 1',
          at: now.add(const Duration(seconds: 1)), meta: const TurnMeta(interrupted: true)));
      await pump(tester);
      expect(find.text(en.chatStatusStopped), findsOneWidget);
      await close(tester);
    });

    testWidgets('keeps the old fixed chat reachable, under its name', (tester) async {
      await tester.runAsync(() => message('default_session', 'user', 'Hello'));
      await pump(tester);
      expect(find.text(en.chatContinueNamed(en.chatDefaultSession)), findsOneWidget);
      await close(tester);
    });

    testWidgets('leaves out archived chats, and shows nothing without another chat', (tester) async {
      await tester.runAsync(() => message('newest', 'user', 'Plan two days in Luxor'));
      final container = await pump(tester);
      expect(card, findsOneWidget);
      await tester.runAsync(
          () => container.read(chatRepositoryProvider).setConversationArchived('newest', true));
      await tester.pump(const Duration(milliseconds: 50));
      await tester.pump(const Duration(milliseconds: 50));
      expect(card, findsNothing);
      await close(tester);
    });

    testWidgets('mirrors in Arabic', (tester) async {
      await tester.runAsync(() => message('newest', 'user', 'رتّبلي يومين في الأقصر'));
      await pump(tester, locale: const Locale('ar'));
      expect(tester.takeException(), isNull);
      final line = tester.widget<Text>(find.descendant(of: card, matching: find.byType(Text)));
      expect(line.data, ar.chatContinueNamed('رتّبلي يومين في الأقصر'));
      await close(tester);
    });
  });
}
