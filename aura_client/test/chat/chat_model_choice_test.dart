// Chat model picker, data layer: what a conversation's model choice puts on the request, how it is
// remembered per conversation on this device, and that a one-shot confirmation is spent once.
import 'package:aura_client/core/ai/chat_model_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('request fields', () {
    test('Automatic adds nothing, so the body is what it was before the picker', () {
      expect(ChatModelChoice.automatic.toRequestFields(), isEmpty);
      final body = chatStreamBody(message: 'hi', sessionId: 's', agentId: 'orchestrator');
      expect(body.containsKey('model'), isFalse);
      expect(body.containsKey('routing_policy'), isFalse);
      expect(body.containsKey('require_local'), isFalse);
      expect(body.containsKey('confirm_model_override'), isFalse);
    });

    test('a named model sends only the model, never a policy beside it', () {
      const choice = ChatModelChoice(model: 'hosted1', routingPolicy: 'cheapest', requireLocal: true);
      expect(choice.toRequestFields(), {'model': 'hosted1'});
    });

    test('a policy and local-only are sent for an automatic choice', () {
      expect(const ChatModelChoice(routingPolicy: 'quality_first').toRequestFields(),
          {'routing_policy': 'quality_first'});
      expect(const ChatModelChoice(requireLocal: true).toRequestFields(), {'require_local': true});
    });

    test('the body carries the model fields, and a confirmation only with a model', () {
      final withModel = chatStreamBody(
        message: 'hi', sessionId: 's', agentId: 'orchestrator',
        modelFields: const {'model': 'hosted1'}, confirmModelOverride: true,
      );
      expect(withModel['model'], 'hosted1');
      expect(withModel['confirm_model_override'], true);

      final policyOnly = chatStreamBody(
        message: 'hi', sessionId: 's', agentId: 'orchestrator',
        modelFields: const {'routing_policy': 'fastest'}, confirmModelOverride: true,
      );
      expect(policyOnly['routing_policy'], 'fastest');
      expect(policyOnly.containsKey('confirm_model_override'), isFalse,
          reason: 'a confirmation with no named model means nothing');

      final unconfirmed = chatStreamBody(
        message: 'hi', sessionId: 's', agentId: 'orchestrator', modelFields: const {'model': 'hosted1'},
      );
      expect(unconfirmed.containsKey('confirm_model_override'), isFalse);
    });
  });

  group('stored choice', () {
    test('a missing or unreadable value is Automatic, never an error', () {
      expect(ChatModelChoice.fromStored(null), ChatModelChoice.automatic);
      expect(ChatModelChoice.fromStored(''), ChatModelChoice.automatic);
      expect(ChatModelChoice.fromStored('not json'), ChatModelChoice.automatic);
      expect(ChatModelChoice.fromStored('[1,2]'), ChatModelChoice.automatic);
      expect(ChatModelChoice.fromStored('{"model": 7}'), ChatModelChoice.automatic);
    });

    test('each conversation keeps its own, and Automatic removes the entry', () async {
      const store = ChatModelChoiceStore();
      await store.save('a', const ChatModelChoice(model: 'local'));
      await store.save('b', const ChatModelChoice(routingPolicy: 'cheapest', requireLocal: true));

      expect(await store.load('a'), const ChatModelChoice(model: 'local'));
      expect(await store.load('b'), const ChatModelChoice(routingPolicy: 'cheapest', requireLocal: true));
      expect(await store.load('c'), ChatModelChoice.automatic, reason: 'a new chat starts Automatic');

      await store.save('a', ChatModelChoice.automatic);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getKeys().where((k) => k.contains('model_choice')), ['chat.model_choice.b']);
    });

    test('the notifier loads what was stored and writes a new choice through', () async {
      SharedPreferences.setMockInitialValues({'chat.model_choice.a': '{"model":"hosted1"}'});
      final container = ProviderContainer();
      addTearDown(container.dispose);

      container.listen(chatModelChoiceProvider('a'), (_, _) {});
      expect(container.read(chatModelChoiceProvider('a')), ChatModelChoice.automatic,
          reason: 'until the device answers');
      await Future<void>.delayed(Duration.zero);
      await Future<void>.delayed(Duration.zero);
      expect(container.read(chatModelChoiceProvider('a')), const ChatModelChoice(model: 'hosted1'));

      await container.read(chatModelChoiceProvider('a').notifier).choose(const ChatModelChoice(model: 'local'));
      expect(await const ChatModelChoiceStore().load('a'), const ChatModelChoice(model: 'local'));
      expect(container.read(chatModelChoiceProvider('b')), ChatModelChoice.automatic);
    });
  });

  group('prompt details', () {
    test('are read from the refusal and never assumed allowed', () {
      final prompt = ChatModelPrompt.fromRefusal(
        kind: ChatModelPromptKind.overrideRequired,
        conversationId: 'c',
        messageId: 'm',
        fallbackProvider: 'x',
        details: {'provider': 'hosted1', 'ceiling': 'internal', 'data_classification': 'sensitive'},
      );
      expect(prompt.provider, 'hosted1');
      expect(prompt.ceiling, 'internal');
      expect(prompt.classification, 'sensitive');
      expect(prompt.overrideAllowed, isFalse, reason: 'only an explicit true allows it');

      final bare = ChatModelPrompt.fromRefusal(
        kind: ChatModelPromptKind.unavailable,
        conversationId: 'c',
        messageId: 'm',
        fallbackProvider: 'chosen',
        details: null,
      );
      expect(bare.provider, 'chosen');
    });
  });

  test('a confirmation is consumed by the one send it was given for', () {
    final container = ProviderContainer();
    addTearDown(container.dispose);
    final confirmations = container.read(chatModelConfirmationsProvider.notifier);

    expect(confirmations.consume('a'), isFalse);
    confirmations.add('a');
    expect(confirmations.consume('b'), isFalse, reason: 'another conversation does not spend it');
    expect(confirmations.consume('a'), isTrue);
    expect(confirmations.consume('a'), isFalse, reason: 'spent');
  });
}
