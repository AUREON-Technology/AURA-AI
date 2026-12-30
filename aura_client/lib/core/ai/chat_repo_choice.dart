// The GitHub repository one chat works with, for engineering work.
//
// Chosen with the chat screen's Repository button (before the first message) or in Chat settings
// (after it). Remembered per conversation on this device, like the plan and model choices
// (`chat_plan_choice.dart`, `chat_model_choice.dart`), and never synced. Sent with every message
// of that chat as `repo` on `/chat/stream` (`aura_core/api/v3.py` `ChatRequest.repo`): the GitHub
// tools use it when a call names no repository, and the Engineer is told about it. It grants
// nothing: every call still goes through the person's own GitHub connection.
//
// An untouched conversation adds nothing to the request body.

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The server's `REPO_PATTERN` (`aura_core/domain/delivery.py`): `owner/name`.
final kRepoSlug = RegExp(r'^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$');

/// A stored or picked value as the server accepts it, or null.
String? normaliseRepo(String? raw) {
  final value = raw?.trim();
  if (value == null || value.isEmpty || !kRepoSlug.hasMatch(value)) return null;
  return value;
}

/// The repository's name without its owner, for a chip ("aura-ai" for "acme/aura-ai").
String repoShortName(String repo) => repo.contains('/') ? repo.substring(repo.indexOf('/') + 1) : repo;

/// The `/chat/stream` fields this choice adds. Empty when no repository is chosen.
Map<String, dynamic> repoRequestFields(String? repo) {
  final value = normaliseRepo(repo);
  return value == null ? const {} : {'repo': value};
}

/// Where an Engineer turn works, for `/chat/stream`'s `place`: the person's computer when the session
/// has a folder there, GitHub when it has a repository and no folder. Said, so that a session on
/// GitHub stays there while the computer happens to be on. Null, which leaves the server to work it
/// out as before, for every other agent, for a session with neither, and in the desktop app, whose
/// chat works on the computer it runs on.
String? turnPlace({required String agentId, String? workspaceRoot, String? repo, bool desktopApp = false}) {
  if (desktopApp || agentId != 'engineer') return null;
  if (workspaceRoot != null) return 'desktop';
  return normaliseRepo(repo) == null ? null : 'github';
}

/// Reads and writes the per-conversation choice on this device.
class ChatRepoChoiceStore {
  const ChatRepoChoiceStore();

  static String _key(String conversationId) => 'chat.repo_choice.$conversationId';

  /// The chosen repository, or null. A stored value the server would refuse is dropped, so a bad
  /// row never keeps a conversation from being answered.
  Future<String?> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    return normaliseRepo(prefs.getString(_key(conversationId)));
  }

  Future<void> save(String conversationId, String? repo) async {
    final prefs = await SharedPreferences.getInstance();
    final value = normaliseRepo(repo);
    if (value == null) {
      await prefs.remove(_key(conversationId));
    } else {
      await prefs.setString(_key(conversationId), value);
    }
  }
}

final chatRepoChoiceStoreProvider = Provider<ChatRepoChoiceStore>((ref) => const ChatRepoChoiceStore());

/// The repository for one conversation, as the UI shows it (null: none). Loads from the device on
/// first read and writes through on every change.
class ChatRepoChoiceNotifier extends Notifier<String?> {
  ChatRepoChoiceNotifier(this.conversationId);

  final String conversationId;
  bool _changed = false;

  @override
  String? build() {
    _load();
    return null;
  }

  Future<void> _load() async {
    final stored = await ref.read(chatRepoChoiceStoreProvider).load(conversationId);
    // A change made while this was loading wins over the stored one.
    if (ref.mounted && !_changed) state = stored;
  }

  /// [repo] is `owner/name`, or null for no repository.
  Future<void> choose(String? repo) async {
    _changed = true;
    state = normaliseRepo(repo);
    await ref.read(chatRepoChoiceStoreProvider).save(conversationId, state);
  }
}

final chatRepoChoiceProvider =
    NotifierProvider.family<ChatRepoChoiceNotifier, String?, String>(ChatRepoChoiceNotifier.new);
