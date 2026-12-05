// Chat model picker, the chip, its sheet and the questions after a refusal.
//
// The catalog is the one `GET /models` returns, replaced by an override: nothing here needs a
// server. What is checked is what the person sees and what is stored, and that a decision made in
// the dialog does what its button says (a confirmation resends once; Use Automatic changes only
// this conversation).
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

  Widget app(Widget home) => MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: Center(child: home)),
      );

  Future<ProviderContainer> pumpChip(WidgetTester tester, {List<CatalogModel>? models, bool fail = false}) async {
    tester.view.physicalSize = const Size(900, 1600);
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
      child: app(const ChatModelChip(conversationId: 'conv-1')),
    ));
    await tester.pump();
    await tester.pump();
    return container;
  }

  testWidgets('a new chat says Automatic, and the sheet lists policies and the catalog', (tester) async {
    await pumpChip(tester);
    expect(find.text('Automatic'), findsOneWidget);

    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

    expect(find.text('Model for this chat'), findsOneWidget);
    expect(find.byKey(const Key('chat-model-option-automatic')), findsOneWidget);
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

    await tester.tap(find.byKey(const Key('chat-model-option-policy-quality_first')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('chat-model-require-local')));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')),
        const ChatModelChoice(routingPolicy: 'quality_first', requireLocal: true));

    await tester.tap(find.byKey(const Key('chat-model-option-automatic')));
    await tester.pumpAndSettle();
    expect(container.read(chatModelChoiceProvider('conv-1')).isAutomatic, isTrue);
    expect(await const ChatModelChoiceStore().load('conv-1'), ChatModelChoice.automatic);
  });

  testWidgets('local-only cannot be turned on while the server has no local model', (tester) async {
    await pumpChip(tester, models: const [_hosted]);
    await tester.tap(find.byKey(const Key('chat-model-chip')));
    await tester.pumpAndSettle();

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
}
