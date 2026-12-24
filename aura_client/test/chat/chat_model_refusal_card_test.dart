// The card for a turn the picked model did not answer: each case says what happened in plain words and
// offers a way on, never a code, in both languages.
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_model_refusal_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/turn_status_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final now = DateTime(2026, 12, 24, 20);

  Future<void> show(WidgetTester tester, Widget child, {Locale locale = const Locale('en')}) async {
    tester.view.physicalSize = const Size(320, 700);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(
      theme: AuraThemeV2.dark,
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    ));
    await tester.pump();
    expect(tester.takeException(), isNull);
  }

  Future<ChatModelWayOn?> Function() card(
    WidgetTester tester, String reason, {DateTime? at, bool latest = true, bool newChat = true, Locale? locale,
  }) {
    ChatModelWayOn? chosen;
    return () async {
      await show(
        tester,
        ChatModelRefusalCard(
          refusal: ChatModelRefusal(reason: reason, provider: 'm', name: 'Claude Haiku 5.5', retryAt: at),
          canRetry: latest, offerNewChat: newChat, now: () => now, onWayOn: (way) => chosen = way,
        ),
        locale: locale ?? const Locale('en'),
      );
      return chosen;
    };
  }

  Finder way(ChatModelWayOn w) => find.byKey(Key('chat-model-way-${w.name}'));
  void offers(Set<ChatModelWayOn> ways) {
    for (final w in ChatModelWayOn.values) {
      expect(way(w), ways.contains(w) ? findsOneWidget : findsNothing, reason: w.name);
    }
  }

  const automatic = ChatModelWayOn.automatic, another = ChatModelWayOn.another;
  const retry = ChatModelWayOn.retry, newChat = ChatModelWayOn.newChat;

  testWidgets('at its limit: when it is back, with the day when that is not today', (tester) async {
    await card(tester, 'limit_reached', at: DateTime(2026, 12, 24, 22))();
    expect(find.text('Claude Haiku 5.5 is at its limit'), findsOneWidget);
    expect(find.textContaining("It's back at 10:00"), findsOneWidget);
    offers({automatic, another});
    await card(tester, 'limit_reached', at: DateTime(2026, 12, 25, 2))();
    expect(find.textContaining('Dec 25'), findsOneWidget);
    await card(tester, 'limit_reached', at: DateTime(2026, 12, 24, 19))();
    offers({retry, automatic});
  });

  testWidgets('not answering, taken off, and private content each have their own words', (tester) async {
    await card(tester, 'circuit_open')();
    expect(find.text("Claude Haiku 5.5 isn't answering"), findsOneWidget);
    expect(find.textContaining('circuit_open'), findsNothing);
    offers({retry, automatic});
    await card(tester, 'not_offered')();
    expect(find.text('This chat is back on Automatic. Your message is saved.'), findsOneWidget);
    expect(find.text('Send with Automatic'), findsOneWidget);
    offers({automatic, another});
    await card(tester, ChatModelRefusal.private)();
    offers({newChat, automatic});
    await card(tester, ChatModelRefusal.private, newChat: false)();
    offers({automatic});
    await card(tester, 'third_party_image')();
    expect(find.textContaining("can't look at pictures"), findsOneWidget);
    offers({automatic, another});
  });

  testWidgets('an older turn says so and offers nothing to press', (tester) async {
    await card(tester, 'circuit_open', latest: false)();
    offers({});
  });

  testWidgets('every case fits a narrow phone in Arabic', (tester) async {
    for (final reason in ['limit_reached', 'circuit_open', 'not_offered', ChatModelRefusal.private,
        'third_party_image', 'context_window_too_small', 'workload_not_allowed']) {
      await card(tester, reason, at: DateTime(2026, 12, 25, 2), locale: const Locale('ar'))();
      expect(find.textContaining('Claude Haiku 5.5'), findsWidgets, reason: reason);
    }
  });

  testWidgets('an answer written without the documents says whose limit that was and offers Automatic', (tester) async {
    var asked = 0;
    const meta = TurnMeta(
      degraded: true, degradedReasons: ['private_context_skipped'], pickedModel: 'Claude Haiku 5.5',
    );
    await show(tester, TurnStatusRow(meta: meta, hasCitations: false, onAskAutomatic: () => asked++));
    expect(find.text("Written without your documents and memories. Claude Haiku 5.5 isn't allowed to read them."),
        findsOneWidget);
    await tester.tap(find.byKey(const Key('turn-ask-automatic')));
    expect(asked, 1);
    expect(TurnMeta.decode(meta.encode()).pickedModel, 'Claude Haiku 5.5');

    await show(tester, const TurnStatusRow(
        meta: TurnMeta(degraded: true, degradedReasons: ['private_context_skipped']), hasCitations: false));
    expect(find.byKey(const Key('turn-ask-automatic')), findsNothing);
    expect(find.textContaining("this server can't send them"), findsOneWidget);
  });
}
