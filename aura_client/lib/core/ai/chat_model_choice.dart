// The model a person chose for one chat (chat model picker).
//
// Applies to that conversation only and is remembered on this device, keyed by the conversation
// id; the saved preferences in Settings (`/me/model-settings`) are never touched, and a new chat
// starts from them ("Automatic"). Nothing here is synced: it is a per-device choice.
//
// A choice is one of: automatic, a routing policy (+ "only this server's own hardware"), or one
// named model. A named model is sent as `model` and the server then uses that model and no
// other; the policy fields are for the automatic modes and are not sent alongside a model.

import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

class ChatModelChoice {
  const ChatModelChoice({this.model, this.routingPolicy, this.requireLocal = false});

  /// Nothing chosen: the server applies the person's saved preferences.
  static const automatic = ChatModelChoice();

  /// A catalog id from `GET /models`. When set, nothing else is sent.
  final String? model;

  /// One of the server's routing policies, for an automatic choice.
  final String? routingPolicy;

  /// Only models on the server's own hardware (automatic choice).
  final bool requireLocal;

  bool get isAutomatic => model == null && routingPolicy == null && !requireLocal;

  /// The `/chat/stream` fields this choice adds. Empty for [automatic], so such a turn is exactly
  /// the body it was before the picker existed.
  Map<String, dynamic> toRequestFields() {
    if (model != null) return {'model': model};
    return {
      if (routingPolicy != null) 'routing_policy': routingPolicy,
      if (requireLocal) 'require_local': true,
    };
  }

  Map<String, dynamic> toJson() => {
        if (model != null) 'model': model,
        if (routingPolicy != null) 'routing_policy': routingPolicy,
        if (requireLocal) 'require_local': true,
      };

  /// A stored value, or [automatic] when it is missing or unreadable: a bad row must never keep a
  /// conversation from being answered.
  static ChatModelChoice fromStored(String? raw) {
    if (raw == null || raw.isEmpty) return automatic;
    try {
      final json = jsonDecode(raw);
      if (json is! Map) return automatic;
      final model = json['model'];
      final policy = json['routing_policy'];
      return ChatModelChoice(
        model: model is String && model.isNotEmpty ? model : null,
        routingPolicy: policy is String && policy.isNotEmpty ? policy : null,
        requireLocal: json['require_local'] == true,
      );
    } catch (_) {
      return automatic;
    }
  }

  @override
  bool operator ==(Object other) =>
      other is ChatModelChoice &&
      other.model == model &&
      other.routingPolicy == routingPolicy &&
      other.requireLocal == requireLocal;

  @override
  int get hashCode => Object.hash(model, routingPolicy, requireLocal);
}

/// Reads and writes the per-conversation choice on this device.
class ChatModelChoiceStore {
  const ChatModelChoiceStore();

  static String _key(String conversationId) => 'chat.model_choice.$conversationId';

  Future<ChatModelChoice> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    return ChatModelChoice.fromStored(prefs.getString(_key(conversationId)));
  }

  Future<void> save(String conversationId, ChatModelChoice choice) async {
    final prefs = await SharedPreferences.getInstance();
    if (choice.isAutomatic) {
      await prefs.remove(_key(conversationId));
    } else {
      await prefs.setString(_key(conversationId), jsonEncode(choice.toJson()));
    }
  }

  Future<void> clear(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_key(conversationId));
  }
}

final chatModelChoiceStoreProvider = Provider<ChatModelChoiceStore>((ref) => const ChatModelChoiceStore());

/// The choice for one conversation, as the UI shows it. Loads from the device on first read and
/// writes through on [choose].
class ChatModelChoiceNotifier extends Notifier<ChatModelChoice> {
  ChatModelChoiceNotifier(this.conversationId);

  final String conversationId;
  bool _chosen = false;

  @override
  ChatModelChoice build() {
    _load();
    return ChatModelChoice.automatic;
  }

  Future<void> _load() async {
    final stored = await ref.read(chatModelChoiceStoreProvider).load(conversationId);
    // A choice made while this was loading wins over the stored one.
    if (ref.mounted && !_chosen) state = stored;
  }

  Future<void> choose(ChatModelChoice choice) async {
    _chosen = true;
    state = choice;
    await ref.read(chatModelChoiceStoreProvider).save(conversationId, choice);
  }
}

final chatModelChoiceProvider =
    NotifierProvider.family<ChatModelChoiceNotifier, ChatModelChoice, String>(ChatModelChoiceNotifier.new);

/// Conversations whose next send carries the person's confirmation to send content to the model
/// they chose although its data ceiling is below it. Added by the repository when they confirm,
/// consumed (removed) by the stream client when it builds that one request, so a confirmation is
/// never reused for a later message.
class ChatModelConfirmations extends Notifier<Set<String>> {
  @override
  Set<String> build() => const {};

  void add(String conversationId) => state = {...state, conversationId};

  /// True if [conversationId] was confirmed; clears it either way.
  bool consume(String conversationId) {
    if (!state.contains(conversationId)) return false;
    state = {...state}..remove(conversationId);
    return true;
  }
}

final chatModelConfirmationsProvider =
    NotifierProvider<ChatModelConfirmations, Set<String>>(ChatModelConfirmations.new);

/// Why a turn did not run on the model the person chose.
enum ChatModelPromptKind {
  /// `model_override_required`: the model may not receive this content unless the person confirms.
  overrideRequired,

  /// `model_unavailable`: the model cannot answer; nothing else was tried.
  unavailable,
}

/// A refusal the chat surface that is showing turns into a question for the person.
class ChatModelPrompt {
  const ChatModelPrompt({
    required this.kind,
    required this.conversationId,
    required this.messageId,
    required this.provider,
    this.ceiling,
    this.classification,
    this.overrideAllowed = false,
    this.reason,
  });

  final ChatModelPromptKind kind;
  final String conversationId;

  /// The assistant row holding the refusal notice; resending replaces it.
  final String messageId;

  /// The catalog id the person chose.
  final String provider;

  /// For [ChatModelPromptKind.overrideRequired]: the most sensitive content the model is set up
  /// to receive, what this conversation holds, and whether this server lets the person confirm.
  final String? ceiling;
  final String? classification;
  final bool overrideAllowed;

  /// For [ChatModelPromptKind.unavailable]: the server's reason (`circuit_open`, ...).
  final String? reason;

  /// From the refusal's `details`, which carry only ids and labels, never content.
  static ChatModelPrompt fromRefusal({
    required ChatModelPromptKind kind,
    required String conversationId,
    required String messageId,
    required String fallbackProvider,
    Object? details,
  }) {
    final map = details is Map ? details : const {};
    String? text(String key) => map[key] is String ? map[key] as String : null;
    return ChatModelPrompt(
      kind: kind,
      conversationId: conversationId,
      messageId: messageId,
      provider: text('provider') ?? fallbackProvider,
      ceiling: text('ceiling'),
      classification: text('data_classification'),
      overrideAllowed: map['override_allowed'] == true,
      reason: text('reason'),
    );
  }
}

/// The pending [ChatModelPrompt], if any. One surface handles it: whoever [take]s it first.
class ChatModelPrompts extends Notifier<ChatModelPrompt?> {
  @override
  ChatModelPrompt? build() => null;

  void request(ChatModelPrompt prompt) => state = prompt;

  ChatModelPrompt? take() {
    final prompt = state;
    if (prompt != null) state = null;
    return prompt;
  }
}

final chatModelPromptProvider = NotifierProvider<ChatModelPrompts, ChatModelPrompt?>(ChatModelPrompts.new);
