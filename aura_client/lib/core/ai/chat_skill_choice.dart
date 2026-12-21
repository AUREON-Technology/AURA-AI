// The skill one chat uses, picked by the person (built-in skills plan, 2026-12-21).
//
// Chosen with Use this skill on the Skills page, or removed with the chip above the message box.
// Remembered per conversation on this device, like the plan, model and repository choices
// (`chat_repo_choice.dart`), and never synced. Sent with every message of that chat as `skill_id`
// on `/chat/stream` (`aura_core/api/v3.py` `ChatRequest.skill_id`): the server uses that skill
// instead of matching one, and a skill made for certain agents moves the turn to one of them.
//
// An untouched conversation adds nothing to the request body.
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The server's `skill_id` pattern: a library folder name or an approved skill's uuid.
final kSkillId = RegExp(r'^[A-Za-z0-9._-]{1,120}$');

/// A picked skill: its id, and the names the chip shows (English and Arabic).
class PickedSkill {
  const PickedSkill({required this.id, required this.name, this.nameAr = ''});

  final String id;
  final String name;
  final String nameAr;

  /// The name for the app's language: Arabic when there is one and the app is in Arabic.
  String label(String languageCode) => languageCode == 'ar' && nameAr.isNotEmpty ? nameAr : name;

  Map<String, dynamic> toJson() => {'id': id, 'name': name, 'name_ar': nameAr};

  static PickedSkill? fromJson(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id']?.toString() ?? '';
    if (!kSkillId.hasMatch(id)) return null;
    final name = raw['name']?.toString() ?? '';
    return PickedSkill(id: id, name: name.isEmpty ? id : name, nameAr: raw['name_ar']?.toString() ?? '');
  }

  @override
  bool operator ==(Object other) => other is PickedSkill && other.id == id;

  @override
  int get hashCode => id.hashCode;
}

/// The `/chat/stream` fields this choice adds. Empty when no skill is picked.
Map<String, dynamic> skillRequestFields(PickedSkill? skill) =>
    skill == null || !kSkillId.hasMatch(skill.id) ? const {} : {'skill_id': skill.id};

/// Reads and writes the per-conversation choice on this device.
class ChatSkillChoiceStore {
  const ChatSkillChoiceStore();

  static String _key(String conversationId) => 'chat.skill_choice.$conversationId';

  /// The picked skill, or null. A stored value the server would refuse is dropped, so a bad row
  /// never keeps a conversation from being answered.
  Future<PickedSkill?> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_key(conversationId));
    if (raw == null) return null;
    try {
      return PickedSkill.fromJson(jsonDecode(raw));
    } catch (_) {
      return null;
    }
  }

  Future<void> save(String conversationId, PickedSkill? skill) async {
    final prefs = await SharedPreferences.getInstance();
    if (skill == null || !kSkillId.hasMatch(skill.id)) {
      await prefs.remove(_key(conversationId));
    } else {
      await prefs.setString(_key(conversationId), jsonEncode(skill.toJson()));
    }
  }
}

final chatSkillChoiceStoreProvider = Provider<ChatSkillChoiceStore>((ref) => const ChatSkillChoiceStore());

/// The picked skill for one conversation, as the UI shows it (null: AURA picks). Loads from the
/// device on first read and writes through on every change.
class ChatSkillChoiceNotifier extends Notifier<PickedSkill?> {
  ChatSkillChoiceNotifier(this.conversationId);

  final String conversationId;
  bool _changed = false;

  @override
  PickedSkill? build() {
    _load();
    return null;
  }

  Future<void> _load() async {
    final stored = await ref.read(chatSkillChoiceStoreProvider).load(conversationId);
    // A change made while this was loading wins over the stored one.
    if (ref.mounted && !_changed) state = stored;
  }

  /// [skill] is the one to use from the next message on, or null to let AURA pick again.
  Future<void> choose(PickedSkill? skill) async {
    _changed = true;
    state = skill;
    await ref.read(chatSkillChoiceStoreProvider).save(conversationId, skill);
  }
}

final chatSkillChoiceProvider =
    NotifierProvider.family<ChatSkillChoiceNotifier, PickedSkill?, String>(ChatSkillChoiceNotifier.new);
