// How one chat is planned, and what "done" means for its next message.
//
// Two things the backend's `/chat/stream` accepts and no client sent until now
// (`aura_core/api/v3.py` `ChatRequest`):
//
// * `plan_mode` -- `fast` | `plan` | `review` (ADR-040). `auto` is deliberately not offered: the
//   default here is "send nothing", which is the server's own behaviour (today's heuristics, or
//   the operator's `AURA_REASONING_DEFAULT_PLAN_MODE` when one is set). The choice is remembered
//   per conversation on this device, like the model choice (`chat_model_choice.dart`), and is
//   never synced.
// * `success_criteria` -- what "done" means (ADR-047): at most 20 statements of at most 300
//   characters each. They describe one task, so they are used for the next message and cleared
//   once a turn finishes without holding calls for approval (a held plan is resumed by a second
//   request that must carry them again). A turn that failed keeps them, so Retry sends them too.
//
// An untouched conversation adds nothing to the request body.

import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The plan modes a person can pick. `null` in [ChatPlanChoice.mode] is "Automatic": nothing sent.
const kChatPlanModes = ['fast', 'plan', 'review'];

/// The backend's limits for `success_criteria` (`execution/acceptance.py`).
const kMaxCriteria = 20;
const kMaxCriterionChars = 300;

/// Trimmed, de-duplicated and bounded the way the server does it, so what is sent is what is shown.
List<String> normaliseCriteria(Iterable<String> raw) {
  final out = <String>[];
  for (final item in raw) {
    var text = item.trim().replaceAll(RegExp(r'\s+'), ' ');
    if (text.length > kMaxCriterionChars) text = text.substring(0, kMaxCriterionChars);
    if (text.isNotEmpty && !out.contains(text)) out.add(text);
    if (out.length >= kMaxCriteria) break;
  }
  return out;
}

class ChatPlanChoice {
  const ChatPlanChoice({this.mode, this.criteria = const []});

  /// Nothing chosen: the server decides, and nothing is sent.
  static const automatic = ChatPlanChoice();

  /// One of [kChatPlanModes], or null for Automatic.
  final String? mode;

  /// The definition of done for the next message.
  final List<String> criteria;

  bool get isAutomatic => mode == null && criteria.isEmpty;

  ChatPlanChoice copyWith({String? mode, bool clearMode = false, List<String>? criteria}) =>
      ChatPlanChoice(mode: clearMode ? null : (mode ?? this.mode), criteria: criteria ?? this.criteria);

  /// The `/chat/stream` fields this choice adds. Empty for [automatic].
  Map<String, dynamic> toRequestFields() => {
        if (mode != null) 'plan_mode': mode,
        if (criteria.isNotEmpty) 'success_criteria': criteria,
      };

  Map<String, dynamic> toJson() => {
        if (mode != null) 'plan_mode': mode,
        if (criteria.isNotEmpty) 'success_criteria': criteria,
      };

  /// A stored value, or [automatic] when it is missing or unreadable: a bad row must never keep a
  /// conversation from being answered. A mode this app does not offer (`auto`, a future one) is
  /// dropped rather than sent.
  static ChatPlanChoice fromStored(String? raw) {
    if (raw == null || raw.isEmpty) return automatic;
    try {
      final json = jsonDecode(raw);
      if (json is! Map) return automatic;
      final mode = json['plan_mode'];
      final criteria = json['success_criteria'];
      return ChatPlanChoice(
        mode: mode is String && kChatPlanModes.contains(mode) ? mode : null,
        criteria: criteria is List ? normaliseCriteria(criteria.whereType<String>()) : const [],
      );
    } catch (_) {
      return automatic;
    }
  }

  @override
  bool operator ==(Object other) =>
      other is ChatPlanChoice && other.mode == mode && _sameList(other.criteria, criteria);

  @override
  int get hashCode => Object.hash(mode, Object.hashAll(criteria));

  static bool _sameList(List<String> a, List<String> b) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (a[i] != b[i]) return false;
    }
    return true;
  }
}

/// Reads and writes the per-conversation choice on this device.
class ChatPlanChoiceStore {
  const ChatPlanChoiceStore();

  static String _key(String conversationId) => 'chat.plan_choice.$conversationId';

  Future<ChatPlanChoice> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    return ChatPlanChoice.fromStored(prefs.getString(_key(conversationId)));
  }

  Future<void> save(String conversationId, ChatPlanChoice choice) async {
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

  /// Keeps the mode and drops the definition of done. True when there was one to drop.
  Future<bool> clearCriteria(String conversationId) async {
    final current = await load(conversationId);
    if (current.criteria.isEmpty) return false;
    await save(conversationId, current.copyWith(criteria: const []));
    return true;
  }
}

final chatPlanChoiceStoreProvider = Provider<ChatPlanChoiceStore>((ref) => const ChatPlanChoiceStore());

/// The choice for one conversation, as the UI shows it. Loads from the device on first read and
/// writes through on every change.
class ChatPlanChoiceNotifier extends Notifier<ChatPlanChoice> {
  ChatPlanChoiceNotifier(this.conversationId);

  final String conversationId;
  bool _changed = false;

  @override
  ChatPlanChoice build() {
    _load();
    return ChatPlanChoice.automatic;
  }

  Future<void> _load() async {
    final stored = await ref.read(chatPlanChoiceStoreProvider).load(conversationId);
    // A change made while this was loading wins over the stored one.
    if (ref.mounted && !_changed) state = stored;
  }

  Future<void> _set(ChatPlanChoice next) async {
    _changed = true;
    state = next;
    await ref.read(chatPlanChoiceStoreProvider).save(conversationId, next);
  }

  /// [mode] is one of [kChatPlanModes], or null for Automatic.
  Future<void> setMode(String? mode) =>
      _set(mode == null ? state.copyWith(clearMode: true) : state.copyWith(mode: mode));

  Future<void> setCriteria(Iterable<String> criteria) => _set(state.copyWith(criteria: normaliseCriteria(criteria)));
}

final chatPlanChoiceProvider =
    NotifierProvider.family<ChatPlanChoiceNotifier, ChatPlanChoice, String>(ChatPlanChoiceNotifier.new);
