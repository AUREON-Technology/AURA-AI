/// Where new work in Code goes: the place, the repository and "Show me the plan first", as the
/// box on the Code page last had them. Kept on this device for each account and never synced; the
/// folder on the computer is remembered by `engineer_remote_folder.dart`.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:aura_client/core/ai/chat_repo_choice.dart' show normaliseRepo;
import 'package:aura_client/features/chat/data/engineer_remote_folder.dart' show engineerFolderAccountProvider;

/// Where AURA works on code. The wire names are the server's (`aura_core/domain/delivery.py`).
enum CodePlace {
  /// Files, branches and pull requests through the person's GitHub, with nothing run anywhere.
  github('github'),

  /// The person's own computer, in a folder they shared.
  computer('desktop'),

  /// AURA's own computers.
  cloud('cloud');

  const CodePlace(this.wire);

  final String wire;
}

/// What opens a new session: its first message, and the folder it works in when it works on the
/// person's computer.
class NewSessionRequest {
  const NewSessionRequest({required this.message, this.workspaceRoot});

  final String message;
  final String? workspaceRoot;
}

@immutable
class CodeStart {
  const CodeStart({this.place, this.repo, this.planFirst = false});

  /// Null until the person picks one.
  final CodePlace? place;

  /// `owner/name`, for GitHub and the cloud.
  final String? repo;

  /// The work begins with a plan the person approves (a build), instead of a session.
  final bool planFirst;

  /// The place shown and used. Until the person picks one it is their computer when that is ready,
  /// and GitHub otherwise. A picked place stays picked when it stops working: moving the work
  /// somewhere else without a word is what once started a session with none of the person's files.
  CodePlace effective({required bool computerReady}) =>
      place ?? (computerReady ? CodePlace.computer : CodePlace.github);

  /// Whether the work needs a repository to be picked first. A plan for the cloud may start from
  /// nothing: what it builds is a ZIP then.
  bool needsRepo(CodePlace where) => switch (where) {
        CodePlace.github => true,
        CodePlace.computer => false,
        CodePlace.cloud => !planFirst,
      };
}

class CodeStartNotifier extends Notifier<CodeStart> {
  bool _changed = false;
  String? _account;

  static String _key(String account, String what) => 'code_start.$account.$what';

  @override
  CodeStart build() {
    _account = ref.watch(engineerFolderAccountProvider);
    _changed = false;
    _load(_account);
    return const CodeStart();
  }

  Future<void> _load(String? account) async {
    if (account == null) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      final stored = CodeStart(
        place: CodePlace.values.where((p) => p.wire == prefs.getString(_key(account, 'place'))).firstOrNull,
        repo: normaliseRepo(prefs.getString(_key(account, 'repo'))),
        planFirst: prefs.getBool(_key(account, 'plan')) ?? false,
      );
      // A choice made while this was loading wins over the stored one.
      if (ref.mounted && !_changed && account == _account) state = stored;
    } on Object {
      // No preference store: nothing remembered.
    }
  }

  void choosePlace(CodePlace place) => _set(CodeStart(place: place, repo: state.repo, planFirst: state.planFirst));

  void chooseRepo(String repo) =>
      _set(CodeStart(place: state.place, repo: normaliseRepo(repo), planFirst: state.planFirst));

  void setPlanFirst(bool on) => _set(CodeStart(place: state.place, repo: state.repo, planFirst: on));

  Future<void> _set(CodeStart next) async {
    _changed = true;
    state = next;
    final account = _account;
    if (account == null) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (next.place case final place?) await prefs.setString(_key(account, 'place'), place.wire);
      if (next.repo case final repo?) await prefs.setString(_key(account, 'repo'), repo);
      await prefs.setBool(_key(account, 'plan'), next.planFirst);
    } on Object {
      // Still used for this session; only the remembering is lost.
    }
  }
}

final codeStartProvider = NotifierProvider<CodeStartNotifier, CodeStart>(CodeStartNotifier.new);

/// The id the next session on the Code page will have. It is made before the session is, so a photo
/// or a file added in the box is already that session's own.
class CodeDraftId extends Notifier<String> {
  @override
  String build() => _next();

  static String _next() => 'session_${DateTime.now().millisecondsSinceEpoch}';

  /// Hands out the id for the session being started, and makes a new one for the next.
  String take() {
    final id = state;
    final next = _next();
    state = next == id ? '${next}_b' : next;
    return id;
  }
}

final codeDraftIdProvider = NotifierProvider<CodeDraftId, String>(CodeDraftId.new);
