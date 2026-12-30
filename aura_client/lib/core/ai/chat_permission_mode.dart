// How much one chat may do without asking (ADR-085, "approve once"), and what an approval asks the
// server to remember.
//
// * `permission_mode` -- `ask` | `plan` | `edits` | `auto`, sent on every turn. The choice is kept per
//   conversation on this device, like the plan choice (`chat_plan_choice.dart`). A chat nobody has
//   set follows the person's default from `GET /permissions` ([PermissionDefaultMode]); while that is
//   unknown (offline, or an older server without the route) nothing is sent and the server applies
//   its own default.
// * `remember` -- with an approval only: `[{approval_id, scope, pattern}]`, so the server saves a
//   chat or always rule for the held call the person answered "Allow for this chat" or "Always
//   allow" on. It covers exactly one send: the repository sets it, the stream client consumes it.
//
// Older servers ignore both fields.

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// The modes, least to most autonomous.
const kPermissionModes = ['ask', 'plan', 'edits', 'auto'];

/// The mode a chat is in when nothing else is known: today's behaviour.
const kDefaultPermissionMode = 'ask';

/// The mode that runs everything except what always asks.
const kAutoPermissionMode = 'auto';

/// The mode a cloud session works in when the person's choice or default is [mode]: automatic approval
/// does not apply to work on AURA's servers (ADR-072), so Auto is Ask first there.
String cloudPermissionMode(String mode) => mode == kAutoPermissionMode ? kDefaultPermissionMode : mode;

/// The scopes an approval can be remembered with (`once` is the plain approval and sends nothing).
const kRememberScopes = ['chat', 'always'];

/// One remembered answer on an approval card.
class ApprovalRemember {
  const ApprovalRemember({required this.approvalId, required this.scope, this.pattern});

  /// The held call's server-issued approval id.
  final String approvalId;

  /// `chat` or `always`.
  final String scope;

  /// The pattern the card showed (`npm test *`), or null for the whole tool.
  final String? pattern;

  Map<String, dynamic> toWire() => {'approval_id': approvalId, 'scope': scope, 'pattern': pattern};

  @override
  bool operator ==(Object other) =>
      other is ApprovalRemember && other.approvalId == approvalId && other.scope == scope && other.pattern == pattern;

  @override
  int get hashCode => Object.hash(approvalId, scope, pattern);
}

/// Reads and writes the per-conversation mode on this device. Null means "not chosen".
class ChatPermissionModeStore {
  const ChatPermissionModeStore();

  static String _key(String conversationId) => 'chat.permission_mode.$conversationId';

  Future<String?> load(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(_key(conversationId));
    return kPermissionModes.contains(raw) ? raw : null;
  }

  Future<void> save(String conversationId, String mode) async {
    if (!kPermissionModes.contains(mode)) return;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_key(conversationId), mode);
  }

  Future<void> clear(String conversationId) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_key(conversationId));
  }
}

final chatPermissionModeStoreProvider =
    Provider<ChatPermissionModeStore>((ref) => const ChatPermissionModeStore());

/// The person's default mode as the server last said it (`GET /permissions` `default_mode`), or
/// null while unknown. Set by the permissions repository each time it reads the page.
class PermissionDefaultMode extends Notifier<String?> {
  @override
  String? build() => null;

  void set(String? mode) => state = kPermissionModes.contains(mode) ? mode : null;
}

final permissionDefaultModeProvider =
    NotifierProvider<PermissionDefaultMode, String?>(PermissionDefaultMode.new);

/// The mode the next turn of [conversationId] is sent with: the chat's own choice, else the known
/// default, else null (send nothing).
Future<String?> permissionModeForRequest(Ref ref, String conversationId) async {
  final stored = await ref.read(chatPermissionModeStoreProvider).load(conversationId);
  return stored ?? ref.read(permissionDefaultModeProvider);
}

/// The mode one chat shows and sends. Loads the chat's own choice from the device on first read
/// and follows the person's default until one is chosen.
class ChatPermissionModeNotifier extends Notifier<String> {
  ChatPermissionModeNotifier(this.conversationId);

  final String conversationId;
  String? _chosen;
  bool _loaded = false;

  @override
  String build() {
    final fallback = ref.watch(permissionDefaultModeProvider) ?? kDefaultPermissionMode;
    if (!_loaded) _load();
    return _chosen ?? fallback;
  }

  Future<void> _load() async {
    _loaded = true;
    final stored = await ref.read(chatPermissionModeStoreProvider).load(conversationId);
    // A choice made while this was loading wins over the stored one.
    if (ref.mounted && _chosen == null && stored != null) {
      _chosen = stored;
      state = stored;
    }
  }

  /// [mode] is one of [kPermissionModes].
  Future<void> setMode(String mode) async {
    if (!kPermissionModes.contains(mode)) return;
    _chosen = mode;
    state = mode;
    await ref.read(chatPermissionModeStoreProvider).save(conversationId, mode);
  }
}

final chatPermissionModeProvider =
    NotifierProvider.family<ChatPermissionModeNotifier, String, String>(ChatPermissionModeNotifier.new);

/// What the next send of a conversation asks the server to remember. Set by the repository with an
/// approval, consumed by the stream client when it builds that one request, so a remembered answer
/// is never sent with a later message.
class ChatApprovalRemembers extends Notifier<Map<String, List<ApprovalRemember>>> {
  @override
  Map<String, List<ApprovalRemember>> build() => const {};

  void set(String conversationId, List<ApprovalRemember> remember) {
    if (remember.isEmpty) {
      consume(conversationId);
      return;
    }
    state = {...state, conversationId: List.unmodifiable(remember)};
  }

  /// The entries for [conversationId] (empty when none); clears them either way.
  List<ApprovalRemember> consume(String conversationId) {
    final found = state[conversationId];
    if (found == null) return const [];
    state = {...state}..remove(conversationId);
    return found;
  }
}

final chatApprovalRemembersProvider =
    NotifierProvider<ChatApprovalRemembers, Map<String, List<ApprovalRemember>>>(ChatApprovalRemembers.new);

/// What the person changed on the card of a held call before approving it (ADR-092): their own commit
/// message, or no push after all. The server takes less of the call, never more.
class ApprovalEdit {
  const ApprovalEdit({required this.approvalId, this.message, this.push});

  final String approvalId;
  final String? message;
  final bool? push;

  Map<String, dynamic> toWire() => {'approval_id': approvalId, 'message': ?message, 'push': ?push};
}

/// The [ApprovalEdit]s of a conversation's next send, set and consumed like [ChatApprovalRemembers].
class ChatApprovalEdits extends Notifier<Map<String, List<ApprovalEdit>>> {
  @override
  Map<String, List<ApprovalEdit>> build() => const {};

  void set(String conversationId, List<ApprovalEdit> edits) => state = {...state, conversationId: edits};

  List<ApprovalEdit> consume(String conversationId) {
    final found = state[conversationId];
    if (found == null) return const [];
    state = {...state}..remove(conversationId);
    return found;
  }
}

final chatApprovalEditsProvider =
    NotifierProvider<ChatApprovalEdits, Map<String, List<ApprovalEdit>>>(ChatApprovalEdits.new);
