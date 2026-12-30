/// The commit of a person's own changes that they approved on a chat's card in this app (ADR-092).
///
/// The program on the computer asks its own question before a push, whatever a server says (D-07). When the
/// chat's card and that program are on the same computer, the person has just read and pressed the same
/// thing, so the IDE answers for them -- but only a question that is the same in every part, only once, and
/// only soon after. Anything else is shown to them as always. Nothing here is saved or sent.
library;

import 'package:flutter/foundation.dart' show immutable, listEquals;
import 'package:flutter_riverpod/flutter_riverpod.dart';

/// The tool that commits the person's own changes in the folder they opened.
const kFolderCommitTool = 'commit_folder_changes';

/// One commit, with everything its card shows.
@immutable
class FolderCommit {
  const FolderCommit({
    required this.files,
    required this.message,
    required this.branch,
    required this.push,
    required this.repo,
    required this.earlierCommits,
  });

  /// From a held call's arguments, or from the `commit` of the computer's own question. Null when a part
  /// is missing: such a commit is never answered for anyone.
  static FolderCommit? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final files = raw['files'], message = raw['message'], branch = raw['branch'], push = raw['push'];
    final repo = raw['repo'], earlier = raw['earlier_commits'];
    if (files is! List || files.any((f) => f is! String)) return null;
    if (message is! String || branch is! String || push is! bool || repo is! String || earlier is! int) return null;
    return FolderCommit(
      files: List.unmodifiable(files.cast<String>()),
      message: message,
      branch: branch,
      push: push,
      repo: repo,
      earlierCommits: earlier,
    );
  }

  final List<String> files;
  final String message;
  final String branch;
  final bool push;

  /// `owner/name` on GitHub; empty for a commit alone.
  final String repo;

  /// Commits made before that the push sends too.
  final int earlierCommits;

  /// This commit with the person's own words, or without its push: what the server makes of the same edit.
  FolderCommit edited({String? message, bool push = true}) => FolderCommit(
        files: files,
        message: message?.trim() ?? this.message,
        branch: branch,
        push: this.push && push,
        repo: push ? repo : '',
        earlierCommits: push ? earlierCommits : 0,
      );

  @override
  bool operator ==(Object other) =>
      other is FolderCommit &&
      listEquals(other.files, files) &&
      other.message == message &&
      other.branch == branch &&
      other.push == push &&
      other.repo == repo &&
      other.earlierCommits == earlierCommits;

  @override
  int get hashCode => Object.hash(Object.hashAll(files), message, branch, push, repo, earlierCommits);
}

/// How long after the card the computer's question may come: the server checks the folder again first.
const kCommitConsentFor = Duration(minutes: 2);

/// The last commit approved here, until it is used or too old.
class CommitConsent extends Notifier<({FolderCommit commit, String folder, DateTime at})?> {
  @override
  ({FolderCommit commit, String folder, DateTime at})? build() => null;

  void give(FolderCommit commit, String folder, {DateTime? now}) =>
      state = (commit: commit, folder: folder, at: now ?? DateTime.now());

  /// Whether the person has just approved [commit] in [folder]. A yes is used up by saying so.
  bool take(FolderCommit commit, String folder, {DateTime? now}) {
    final given = state;
    if (given == null || given.commit != commit || _plain(given.folder) != _plain(folder)) return false;
    state = null;
    final age = (now ?? DateTime.now()).difference(given.at);
    return !age.isNegative && age <= kCommitConsentFor;
  }

  /// One folder is written `E:\Shop`, `e:/shop/` or `\\?\E:\Shop`. Case counts where the drive has no letter.
  static String _plain(String folder) {
    var path = folder.replaceAll(r'\', '/').replaceFirst('//?/', '');
    if (path.length > 1 && path.endsWith('/')) path = path.substring(0, path.length - 1);
    return RegExp(r'^[A-Za-z]:').hasMatch(path) ? path.toLowerCase() : path;
  }
}

final commitConsentProvider =
    NotifierProvider<CommitConsent, ({FolderCommit commit, String folder, DateTime at})?>(CommitConsent.new);
