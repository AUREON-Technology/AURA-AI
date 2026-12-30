// Chat model picker, the chip, its sheet and the questions after a refusal.
//
// The catalog is the one `GET /models` returns, replaced by an override: nothing here needs a
// server. What is checked is what the person sees and what is stored, and that a decision made in
// the dialog does what its button says (a confirmation resends once; Use Automatic changes only
// this conversation).
import 'dart:async';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_model_chip.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _local = CatalogModel(id: 'local', model: 'qwen2.5:3b', local: true, available: true);
const _hosted = CatalogModel(
  id: 'hosted1', model: 'gpt-oss-120b', local: false, available: true, thirdParty: true,
  maxDataClassification: 'internal',
);
const _down = CatalogModel(id: 'hosted2', model: 'llama-70b', local: false, available: false, thirdParty: true);

ModelSettingsView _view({List<CatalogModel> models = const [_local, _hosted, _down]}) => ModelSettingsView(
      settings: const ModelPreferences(),
      effective: const ModelPreferences(),
      routingPolicies: const ['local_first', 'cheapest', 'fastest', 'quality_first', 'balanced'],
      models: models,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  Widget app(Widget home, [Locale? locale]) => MaterialApp(
        locale: locale,
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: Center(child: home)),
      );

  Future<ProviderContainer> pumpChip(WidgetTester tester, {
    List<CatalogModel>? models, bool fail = false, bool coding = false, Size size = const Size(900, 1600),
    Locale? locale,
  }) async {
    tester.view.physicalSize = size;
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final container = ProviderContainer(
        // Riverpod 3 retries a failed provider on a timer; the failing-catalog test must not leave one.
        retry: (_, _) => null,
        overrides: [
      modelSettingsProvider.overrideWith((ref) async {
        if (fail) throw Exception('down');
        return _view(models: models ?? const [_local, _hosted, _down]);
      }),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: app(ChatModelChip(conversationId: 'conv-1', coding: coding), locale),
    ));
    await tester.pump();
    await tester.pump();
    return container;
  }

  Future<void> openHowAutomatic(WidgetTester tester) async {
    await tester.ensureVisible(find.byKey(const Key('chat-model-how-automatic')));
    await tester.tap(find.byKey(const Key('chat-model-how-automatic')));
    await tester.pumpAndSettle();
  }

  testWidgets('a new chat says Automatic, and the sheet lists policies and the catalog', (tester) async {
    await pumpChip(tester);
    expect(find.text('Automatic'), findsOneWidget);

    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    expect(find.text('Who answers?'), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-automatic')), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-policy-cheapest')), findsNothing, reason: 'behind a row of its own');
    await openHowAutomatic(tester);
    expect(find.byKey(const Key('chat-model-option-policy-cheapest')), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-model-local')), findsOneWidget);
    expect(find.text('gpt-oss-120b'), findsOneWidget);
    expect(find.textContaining('Hosted by a third party'), findsWidgets);
    expect(find.textContaining('Not answering right now'), findsOneWidget, reason: 'a down model is marked');
  });

  testWidgets('choosing a model pins it for this conversation, shows it on the chip, and stores it',
      (tester) async {
    final container = await pumpChip(tester);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('chat-model-option-model-hosted1')));
    await tester.pumpAndSettle();

    expect(container.read(chatModelChoiceProvider('conv-1')), const ChatModelChoice(model: 'hosted1'));
    expect(container.read(chatModelChoiceProvider('conv-2')), ChatModelChoice.automatic);
    expect(await const ChatModelChoiceStore().load('conv-1'), const ChatModelChoice(model: 'hosted1'));
    expect(find.textContaining('Only this model answers'), findsOneWidget,
        reason: 'the sheet says nothing else will be tried');

    await tester.tapAt(const Offset(10, 10)); // dismiss the sheet
    await tester.pumpAndSettle();
    expect(find.descendant(of: find.byKey(const Key('chat-model-chip')), matching: find.text('gpt-oss-120b')),
        findsOneWidget);
  });

  testWidgets('a policy and local-only apply to an automatic choice; Automatic clears them', (tester) async {
    final container = await pumpChip(tester);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    await openHowAutomatic(tester);
    await tester.tap(find.byKey(const Key('chat-model-option-policy-quality_first')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(find.byKey(const Key('chat-model-require-local')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('chat-model-require-local')));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')),
        const ChatModelChoice(routingPolicy: 'quality_first', requireLocal: true));

    await tester.drag(find.byKey(const Key('chat-model-panel')), const Offset(0, 1500));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('chat-model-option-automatic')));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')).isAutomatic, isTrue);
    expect(await const ChatModelChoiceStore().load('conv-1'), ChatModelChoice.automatic);
  });

  testWidgets('local-only cannot be turned on while the server has no local model', (tester) async {
    await pumpChip(tester, models: const [_hosted]);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    await openHowAutomatic(tester);
    expect(tester.widget<SwitchListTile>(find.byKey(const Key('chat-model-require-local'))).onChanged, isNull);
  });

  testWidgets('if the catalog cannot load, Automatic is still offered and the failure is said', (tester) async {
    await pumpChip(tester, fail: true);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('chat-model-load-failed')), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-automatic')), findsOneWidget);
  });

  testWidgets('a stored choice that is no longer offered stays visible and can be left', (tester) async {
    SharedPreferences.setMockInitialValues({'chat.model_choice.conv-1': '{"model":"retired"}'});
    final container = await pumpChip(tester);
    await tester.pump();
    expect(container.read(chatModelChoiceProvider('conv-1')).model, 'retired');

    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();
    expect(find.text('retired (no longer offered)'), findsOneWidget);

    await tester.tap(find.byKey(const Key('chat-model-option-automatic')));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')).isAutomatic, isTrue);
  });

  const haiku = CatalogModel(
    id: 'haiku', model: 'claude-haiku-5-5', local: false, available: true, thirdParty: true, name: 'Claude Haiku 5.5',
    maker: 'Anthropic', goodFor: ['quick_writing', 'coding'], pace: 'fast', readsDocuments: false,
  );
  const small = CatalogModel(
    id: 'small', model: 'gpt-oss-20b', local: false, available: true, thirdParty: true, name: 'GPT-OSS 20B',
    maker: 'OpenAI', hostedBy: 'Groq', goodFor: ['short_questions'], pace: 'balanced', readsDocuments: true,
    coding: false,
  );

  testWidgets('each model says who runs it, what it is good for and whether it sees documents', (tester) async {
    await pumpChip(tester, models: [
      haiku, small,
      CatalogModel(id: 'ergo', model: 'ergo', local: false, available: true, name: 'Amazon Ergo',
          hostedBy: 'OpenRouter', pace: 'strong', backAt: DateTime.now().add(const Duration(minutes: 1))),
    ]);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    expect(find.text("Anthropic · Quick, clear writing · Doesn't see your documents"), findsOneWidget);
    expect(find.text('OpenAI, on Groq · Short questions · Can use your documents'), findsOneWidget);
    expect(find.textContaining('On OpenRouter · At its limit, back at '), findsOneWidget);
    for (final tag in ['Default', 'Fast', 'Balanced', 'Strong']) {
      expect(find.text(tag), findsOneWidget);
    }
    expect(find.textContaining('claude-haiku-5-5'), findsNothing, reason: 'no technical names');
  });

  testWidgets('"Use for new chats too" is off until asked for, follows the choice, and leaves other chats alone',
      (tester) async {
    final container = await pumpChip(tester, models: const [haiku, small]);
    const store = ChatModelChoiceStore();
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();
    SwitchListTile sw() => tester.widget(find.byKey(const Key('chat-model-for-new-chats')));
    expect((sw().value, sw().onChanged), (false, null), reason: 'new chats already start on Automatic');

    await tester.tap(find.byKey(const Key('chat-model-option-model-haiku')));
    await tester.pumpAndSettle();
    expect((await store.loadForNewChats()).isAutomatic, isTrue);
    await tester.tap(find.byKey(const Key('chat-model-for-new-chats')));
    await tester.pumpAndSettle();
    expect(sw().value, isTrue);
    await tester.tap(find.byKey(const Key('chat-model-option-model-small')));
    await tester.pumpAndSettle();
    expect((await store.loadForNewChats()).model, 'small');

    unawaited(store.start('new-1'));
    expect((await store.load('new-1')).model, 'small', reason: 'a message sent at once already goes to it');
    expect((await store.load('old-1')).isAutomatic, isTrue);
    expect(container.read(chatModelChoiceProvider('conv-1')).name, 'GPT-OSS 20B');

    await tester.tap(find.byKey(const Key('chat-model-option-automatic')));
    await tester.pumpAndSettle();
    expect((await store.loadForNewChats()).isAutomatic, isTrue);
  });

  testWidgets('a long catalog shows two and keeps the rest behind More models, but never the chosen one',
      (tester) async {
    CatalogModel m(String id) => CatalogModel(id: id, model: id, local: false, available: true, name: 'Model $id');
    final container = await pumpChip(tester, models: [for (final id in ['a', 'b', 'c', 'd']) m(id)]);
    Finder row(String id) => find.byKey(Key('chat-model-option-model-$id'));
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();
    expect([for (final id in ['a', 'b', 'c', 'd']) row(id).evaluate().length], [1, 1, 0, 0]);
    expect(find.text('Model c, Model d'), findsOneWidget);

    await tester.tap(find.byKey(const Key('chat-model-more')));
    await tester.pumpAndSettle();
    await tester.ensureVisible(row('d'));
    await tester.tap(row('d'));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')).model, 'd');
    expect(row('d'), findsOneWidget);
    expect(find.text('Model c'), findsWidgets);
  });

  testWidgets('for coding only models allowed to are listed', (tester) async {
    await pumpChip(tester, models: const [haiku, small], coding: true);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('chat-model-option-model-haiku')), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-model-small')), findsNothing);
  });

  testWidgets('a model that is gone keeps the name the person knew', (tester) async {
    SharedPreferences.setMockInitialValues(
        {'chat.model_choice.conv-1': '{"model":"claude1","name":"Claude Opus 5.5"}'});
    await pumpChip(tester, models: const [haiku]);
    await tester.pump();
    expect(find.text('Claude Opus 5.5'), findsOneWidget);
  });

  testWidgets('on a wide screen it opens beside the chip and stays inside the window', (tester) async {
    await pumpChip(tester, models: const [haiku, small]);
    final chip = tester.getRect(find.byKey(const Key('chat-model-chip')));
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();
    final panel = tester.getRect(find.byKey(const Key('chat-model-panel')));
    expect(panel.width, 420);
    expect(panel.bottom <= chip.top || panel.top >= chip.bottom, isTrue);
    expect(const Rect.fromLTWH(0, 0, 900, 1600).contains(panel.topLeft), isTrue);
  });

  for (final locale in const [Locale('en'), Locale('ar')]) {
    testWidgets('on a narrow phone nothing overflows (${locale.languageCode})', (tester) async {
      await pumpChip(tester, models: const [haiku, small], size: const Size(320, 640), locale: locale);
      await tester.tap(find.byKey(const Key('chat-model-chip')));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
      expect(find.byType(BottomSheet), findsOneWidget);
      final radio = tester.getCenter(find.descendant(
          of: find.byKey(const Key('chat-model-option-automatic')), matching: find.byType(Icon)));
      expect(radio.dx > 160, locale.languageCode == 'ar');
    });
  }
}
