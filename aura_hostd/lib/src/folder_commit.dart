/// The person's own uncommitted changes, in their own folder (ADR-092): what is there (`folder_changes`)
/// and committing exactly what they approved (`commit_changes`). Every other call of a chat works in the
/// chat's own copy of the folder (`isolated_task_registry.dart`), where these changes are not.
///
/// The backend shows the person the files, the branch, the repository and the message, and sends back what
/// it showed. This side holds the folder to it: if the branch, the remote, the commits a push would send or
/// any listed file is no longer as shown -- also after a question answered on this computer -- nothing is
/// committed and nothing is pushed.
library;

import 'error_codes.dart';
import 'git_service.dart';

/// What the person was shown and approved.
class CommitRequest {
  CommitRequest({
    required this.files,
    required this.message,
    required this.branch,
    required this.push,
    required this.repo,
    required this.earlierCommits,
    required this.remotes,
  });

  /// Reads the parameters of `commit_changes`, or throws [FormatException].
  factory CommitRequest.from(Map<String, dynamic> params) {
    String text(String key) => params[key] is String ? params[key] as String : throw FormatException('missing "$key"');
    final files = params['files'];
    if (files is! List || files.any((f) => f is! String || f.isEmpty || f.contains('\u0000'))) {
      throw const FormatException('"files" must be a list of paths');
    }
    final request = CommitRequest(
      files: files.cast<String>().toList(growable: false),
      message: text('message'),
      branch: text('branch'),
      push: params['push'] == true,
      repo: text('repo'),
      earlierCommits: params['earlier_commits'] is int ? params['earlier_commits'] as int : 0,
      remotes: text('remotes'),
    );
    if (request.files.isEmpty && !request.push) throw const FormatException('there is nothing to commit or push');
    if (request.files.isNotEmpty && request.message.trim().isEmpty) {
      throw const FormatException('the commit message is empty');
    }
    if (request.branch.isEmpty || request.branch.startsWith('-')) throw const FormatException('"branch" is not a branch');
    return request;
  }

  /// Paths from the top of the repository, with `/`.
  final List<String> files;
  final String message;
  final String branch;
  final bool push;

  /// `owner/name`, for the question asked on this computer.
  final String repo;

  /// Commits made before this one that the push sends too.
  final int earlierCommits;

  /// `git remote -v` as the backend read it, to tell that it has not changed.
  final String remotes;

  /// The question in one line, for a list that shows commands.
  String get summary {
    final what = files.isEmpty ? '' : 'git commit (${files.length} files on $branch)';
    final where = push ? 'git push origin $branch ($repo)' : '';
    return [what, where].where((part) => part.isNotEmpty).join(' && ');
  }

  Map<String, Object?> toJson() => {
        'files': files,
        'message': message,
        'branch': branch,
        'push': push,
        'repo': repo,
        'earlier_commits': earlierCommits,
      };
}

/// The folder is not as the person was shown it.
class FolderChangedError implements Exception {
  const FolderChangedError(this.what);
  final String what;
  String get code => HostdErrorCode.folderChanged;
  @override
  String toString() => 'the folder has changed since you were asked ($what), so nothing was committed or pushed';
}

/// `git status --porcelain=v2 --branch -z`, as far as [checkUnchanged] needs it.
class FolderStatus {
  FolderStatus._(this.branch, this.hasUpstream, this.ahead, this.changed, this.untracked);

  factory FolderStatus.parse(String text) {
    var branch = '';
    var hasUpstream = false;
    var ahead = 0;
    final changed = <String>{}, untracked = <String>{};
    final entries = text.split('\u0000');
    // The path is what follows the fixed number of fields of its kind of entry.
    String after(String entry, int fields) => entry.split(' ').skip(fields).join(' ');
    for (var i = 0; i < entries.length; i++) {
      final entry = entries[i];
      if (entry.startsWith('# branch.head ')) {
        branch = entry.substring('# branch.head '.length);
      } else if (entry.startsWith('# branch.upstream ')) {
        hasUpstream = true;
      } else if (entry.startsWith('# branch.ab +')) {
        ahead = int.tryParse(entry.substring('# branch.ab +'.length).split(' ').first) ?? 0;
      } else if (entry.startsWith('1 ')) {
        changed.add(after(entry, 8));
      } else if (entry.startsWith('2 ')) {
        changed.add(after(entry, 9));
        if (i + 1 < entries.length) changed.add(entries[++i]); // the old name is an entry of its own
      } else if (entry.startsWith('? ')) {
        changed.add(entry.substring(2));
        untracked.add(entry.substring(2));
      }
    }
    return FolderStatus._(branch, hasUpstream, ahead, changed, untracked);
  }

  final String branch;
  final bool hasUpstream;
  final int ahead;
  final Set<String> changed;
  final Set<String> untracked;
}

/// Throws [FolderChangedError] unless the folder is still as [request] says; answers its status.
Future<FolderStatus> checkUnchanged(GitService git, String root, CommitRequest request, {required bool trusted}) async {
  final now = await git.folderChanges(root, trusted: trusted);
  final status = FolderStatus.parse(now.status);
  if (status.branch != request.branch) throw const FolderChangedError('another branch is open');
  if (request.push && now.remotes != request.remotes) throw const FolderChangedError('origin is another repository');
  if (request.push && status.ahead != request.earlierCommits) throw const FolderChangedError('there are other commits to push');
  if (!status.changed.containsAll(request.files)) throw const FolderChangedError('some of the files have no changes now');
  return status;
}
