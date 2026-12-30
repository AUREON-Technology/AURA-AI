// What one chat may draw on: the person's documents, their memory, and tools.
//
// Chosen in the + sheet of the message box (documents and memory) and in the Code box's menu
// (all three). Remembered per conversation on this device, like the plan, model and repository
// choices (`chat_plan_choice.dart`), and never synced. Before this the three were one setting for
// the whole app that lasted until it closed, so switching one off for one chat switched it off in
// every other chat too.
//
// Everything on is the default and is not stored.
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

@immutable
class ChatSourcesChoice {
  const ChatSourcesChoice({this.documents = true, this.memory = true, this.tools = true});

  /// `use_knowledge`: whether answers may search the person's documents.
  final bool documents;

  /// `use_memory`: whether answers may use what AURA remembers about the person.
  final bool memory;

  /// `use_tools`.
  final bool tools;

  static const all = ChatSourcesChoice();

  bool get isDefault => documents && memory && tools;

  ChatSourcesChoice copyWith({bool? documents, bool? memory, bool? tools}) => ChatSourcesChoice(
        documents: documents ?? this.documents,
        memory: memory ?? this.memory,
        tools: tools ?? this.tools,
      );

  Map<String, dynamic> toJson() => {'documents': documents, 'memory': memory, 'tools': tools};

  /// A row that cannot be read counts as everything on, as an untouched chat does.
  static ChatSourcesChoice fromStored(String? raw) {
    if (raw == null) return all;
    try {
      final json = jsonDecode(raw);
      if (json is! Map) return all;
      return ChatSourcesChoice(
        documents: json['documents'] != false,
        memory: json['memory'] != false,
        tools: json['tools'] != false,
      );
    } catch (_) {
      return all;
    }
  }

  @override
  bool operator ==(Object other) =>
      other is ChatSourcesChoice &&
      other.documents == documents &&
      other.memory == memory &&
      other.tools == tools;

  @override
  int get hashCode => Object.hash(documents, memory, tools);
}

/// Reads and writes the per-conversation choice on this device.
class ChatSourcesChoiceStore {
  const ChatSourcesChoiceStore();

  static String _key(String conversationId) => 'chat.sources_choice.$conversationId';

  Future<ChatSourcesChoice> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    return ChatSourcesChoice.fromStored(prefs.getString(_key(conversationId)));
  }

  Future<void> save(String conversationId, ChatSourcesChoice choice) async {
    final prefs = await SharedPreferences.getInstance();
    if (choice.isDefault) {
      await prefs.remove(_key(conversationId));
    } else {
      await prefs.setString(_key(conversationId), jsonEncode(choice.toJson()));
    }
  }

  Future<void> clear(String conversationId) => save(conversationId, ChatSourcesChoice.all);
}

final chatSourcesChoiceStoreProvider =
    Provider<ChatSourcesChoiceStore>((ref) => const ChatSourcesChoiceStore());

/// The choice for one conversation, as the UI shows it. Loads from the device on first read and
/// writes through on every change.
class ChatSourcesChoiceNotifier extends Notifier<ChatSourcesChoice> {
  ChatSourcesChoiceNotifier(this.conversationId);

  final String conversationId;
  Future<ChatSourcesChoice>? _loading;
  bool _loaded = false;

  @override
  ChatSourcesChoice build() {
    _loaded = false;
    _loading = _load();
    return ChatSourcesChoice.all;
  }

  Future<ChatSourcesChoice> _load() async {
    final stored = await ref.read(chatSourcesChoiceStoreProvider).load(conversationId);
    if (ref.mounted && !_loaded) {
      _loaded = true;
      state = stored;
    }
    return stored;
  }

  /// Changes one of the three and keeps the others. It waits for the stored choice first, so a
  /// switch turned right after the chat opens never writes the defaults over the other two.
  Future<void> set({bool? documents, bool? memory, bool? tools}) async {
    if (!_loaded) await _loading;
    if (!ref.mounted) return;
    state = state.copyWith(documents: documents, memory: memory, tools: tools);
    await ref.read(chatSourcesChoiceStoreProvider).save(conversationId, state);
  }
}

final chatSourcesChoiceProvider =
    NotifierProvider.family<ChatSourcesChoiceNotifier, ChatSourcesChoice, String>(ChatSourcesChoiceNotifier.new);
