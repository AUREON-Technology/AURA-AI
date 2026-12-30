/// Path containment: the daemon's actual security boundary.
///
/// ADR-011 states the reason this exists in `aura_hostd` and not only on the server: "a confused
/// or compromised backend must not be able to touch the user's whole filesystem." Server-side
/// `ToolPolicy` (aura_backend) answers "is this call authorized at all" -- it cannot answer "is
/// `/etc/passwd` a path this user meant to grant." Only code running on this machine can, so this
/// check is never optional and no consent tier is allowed to bypass it.
///
/// The discipline matches `aura_backend/aura_core/tools/builtin.py::build_file_tools`'s
/// `resolve_within`: resolve symlinks *first*, then check containment against the resolved path.
/// Checking containment before resolving symlinks is the classic bypass -- a symlink inside a
/// granted root pointing outside it would pass a naive prefix check.
library;

import 'dart:io';

import 'package:path/path.dart' as p;

import 'error_codes.dart';

/// Absolute paths that can never be granted as a workspace root, regardless of what the user
/// asks for. This is a hard floor under the user's own consent -- granting one of these as a root
/// would make "contained to the workspace" meaningless, so the daemon refuses at grant time
/// rather than trusting the human not to fat-finger a path.
///
/// Filesystem roots themselves (`/`, every Windows drive root, every UNC share root) are not
/// listed here: there is no finite list of them, so [isFilesystemRoot] refuses them by shape.
final List<String> _rootDenylist = _buildRootDenylist();

/// Folders whose *whole tree* is off limits (audit 2026-12-08, ENG-D07): the user's credential
/// folders and every place this daemon keeps its own config, which holds the device token and the
/// control-server token. Unlike [_rootDenylist] (exact paths), a root is refused if it equals,
/// lies inside, or *contains* one of these -- granting `~/.config` would otherwise hand the agent
/// `~/.config/aura_hostd/config.json` -- and [WorkspaceRoots.requireContained] refuses any path
/// that resolves into one, which also covers a broad root granted before this rule existed.
List<String> defaultProtectedTrees({Map<String, String>? environment}) {
  final env = environment ?? Platform.environment;
  final home = Platform.isWindows ? env['USERPROFILE'] : env['HOME'];
  final trees = <String>{};
  if (home != null && home.isNotEmpty) {
    for (final name in const [
      '.ssh', '.aws', '.gnupg', '.kube', '.docker', '.azure', '.config/gcloud', '.config/gh',
      '.aura_hostd', '.config/aura_hostd', 'Library/Application Support/aura_hostd',
    ]) {
      trees.add(p.join(home, name));
    }
  }
  for (final base in [env['APPDATA'], env['XDG_CONFIG_HOME']]) {
    if (base != null && base.isNotEmpty) trees.add(p.join(base, 'aura_hostd'));
  }
  return trees.toList(growable: false);
}

List<String> _buildRootDenylist() {
  final home = _homeDirectory();
  final entries = <String>{
    '/etc',
    '/usr',
    '/bin',
    '/sbin',
    '/boot',
    '/dev',
    '/proc',
    '/sys',
    '/var',
    '/System',
    '/Library',
    // macOS: /etc and /var are symlinks into /private, and a root is compared after symlink
    // resolution, so without these two a grant of /etc would resolve past the entries above.
    '/private/etc',
    '/private/var',
    r'C:\Windows',
    r'C:\Program Files',
    r'C:\Program Files (x86)',
  };
  if (Platform.isWindows) {
    // Windows is not always on C:. These name wherever this machine actually put it.
    for (final name in ['SystemRoot', 'ProgramFiles', 'ProgramFiles(x86)', 'ProgramW6432']) {
      final value = Platform.environment[name];
      if (value != null && value.isNotEmpty) entries.add(value);
    }
  }
  if (home != null) {
    // The home directory itself is denied (too broad to be a meaningful boundary); a project
    // folder *inside* home is fine and is exactly the common case.
    entries.add(home);
  }
  return entries.map(_foldForRefusal).toList(growable: false);
}

/// Whether [path] is a filesystem root itself rather than something inside one: `/` on POSIX; on
/// Windows any drive root (`C:\`, `D:\`, ... -- not just `C:\`), a bare drive (`D:`), the
/// current-drive root `\`, and a UNC server or share root (`\\server`, `\\server\share`),
/// including their `\\?\` / `\\?\UNC\` / `\\.\` long-path spellings.
///
/// [style] defaults to the host platform's; passing it lets the Windows rules be checked on any
/// host. Pure string logic -- touches no filesystem.
bool isFilesystemRoot(String path, {p.Style? style}) {
  final context = style == null ? p.context : p.Context(style: style);
  var candidate = path;
  if (context.style == p.Style.windows) {
    candidate = candidate.replaceAll('/', r'\');
    final lower = candidate.toLowerCase();
    if (lower.startsWith(r'\\?\unc\')) {
      candidate = '\\\\${candidate.substring(8)}';
    } else if (lower.startsWith(r'\\?\') || lower.startsWith(r'\\.\')) {
      candidate = candidate.substring(4);
    }
    if (RegExp(r'^[A-Za-z]:\\*$').hasMatch(candidate)) return true;
  }
  final normalized = context.normalize(candidate);
  return context.isAbsolute(normalized) && context.split(normalized).length == 1;
}

String? _homeDirectory() {
  if (Platform.isWindows) {
    return Platform.environment['USERPROFILE'];
  }
  return Platform.environment['HOME'];
}

String _normalizeForCompare(String path) {
  final normalized = p.normalize(path);
  return Platform.isWindows ? normalized.toLowerCase() : normalized;
}

/// The form a path is compared in when the question is "must this be refused?" -- the denylist
/// and the protected credential trees -- as opposed to "is this inside the root?".
///
/// Audit D-P3 (2026-12-10): on macOS the default volume is case-insensitive, and resolving
/// symlinks does not restore a path's on-disk case, so `~/.SSH` or `/USR` named the same folder as
/// `~/.ssh` and `/usr` but passed a case-sensitive refusal check. Folding case here on every
/// platform can only refuse more: on a case-sensitive volume it refuses a folder that differs from
/// a protected one by case alone, which no real project is. Containment itself is not folded,
/// because there folding would *allow* more (`/proj/X` inside a root `/proj/x` that is a different
/// folder on a case-sensitive volume).
String _foldForRefusal(String path) => p.normalize(path).toLowerCase();

class ContainmentViolation implements Exception {
  ContainmentViolation(this.message);
  final String message;

  /// Stable machine code for [message] (`error_codes.dart`).
  String get code => HostdErrorCode.outsideWorkspace;

  @override
  String toString() => 'ContainmentViolation: $message';
}

/// Thrown when a call names (or was bound to) a workspace root that has since been revoked --
/// the grant is checked at use, not only when the task was created (audit INT-002).
class RootRevokedError implements Exception {
  RootRevokedError(this.message);
  final String message;

  @override
  String toString() => message;
}

/// Thrown by [WorkspaceRoots.addRoot] when the requested path is denylisted or otherwise unfit
/// to be a workspace root (does not exist, is not a directory, or resolves to a denylisted path
/// through a symlink).
class InvalidRootError implements Exception {
  InvalidRootError(this.message, {required this.code});

  /// English, for the CLI and for apps that predate [code].
  final String message;

  /// Stable machine code for [message] (`error_codes.dart`), which an app translates.
  final String code;

  @override
  String toString() => 'InvalidRootError: $message';
}

/// A single granted workspace root. `trusted` controls command policy (see `command_policy.dart`)
/// -- it never controls containment, which is unconditional for every root.
class WorkspaceRoot {
  WorkspaceRoot({required this.canonicalPath, required this.trusted, this.within});

  final String canonicalPath;
  final bool trusted;

  /// Set on a folder that was only opened, inside one the person had granted
  /// ([WorkspaceRoots.openWithin]): that folder's canonical path. It gives nothing the granted folder
  /// does not, takes its trust, and goes when it goes.
  final String? within;

  WorkspaceRoot copyWith({bool? trusted}) =>
      WorkspaceRoot(canonicalPath: canonicalPath, trusted: trusted ?? this.trusted, within: within);

  Map<String, Object?> toJson() => {'path': canonicalPath, 'trusted': trusted, 'within': ?within};

  static WorkspaceRoot fromJson(Map<String, dynamic> json) => WorkspaceRoot(
        canonicalPath: json['path'] as String,
        trusted: json['trusted'] as bool? ?? false,
        within: json['within'] as String?,
      );
}

/// Resolves a symlink chain without requiring the target to exist -- `File.resolveSymbolicLinks`
/// throws on a missing target, which is exactly the case a new file being written needs to
/// tolerate. Resolves the longest existing prefix and reattaches the remainder unresolved (safe:
/// any symlink component within that remainder does not exist yet either, by definition).
String _resolveAsFarAsPossible(String rawPath, {int linkHops = 0}) {
  var current = p.normalize(p.isAbsolute(rawPath) ? rawPath : p.absolute(rawPath));
  final trailing = <String>[];
  while (true) {
    final type = FileSystemEntity.typeSync(current, followLinks: false);
    if (type != FileSystemEntityType.notFound) {
      final String resolved;
      try {
        resolved = File(current).resolveSymbolicLinksSync();
      } on FileSystemException {
        // A *dangling* symlink (its target does not exist yet) cannot be resolved by the OS, but
        // writing through it creates the target -- wherever it points. Found by driving the real
        // daemon: a link to a path outside the folder surfaced as a bare "Cannot resolve symbolic
        // links" error, refused only by accident and without a containment code. Follow the link
        // by hand instead, so it is judged by where it actually leads (inside: allowed; outside:
        // `outside_workspace`), and give up -- as a violation -- on a cycle.
        if (type != FileSystemEntityType.link || linkHops >= 40) {
          if (type == FileSystemEntityType.link) {
            throw ContainmentViolation('$rawPath is a symbolic link that cannot be resolved (loop)');
          }
          rethrow;
        }
        final target = Link(current).targetSync();
        final next = p.isAbsolute(target) ? target : p.join(p.dirname(current), target);
        final followed = _resolveAsFarAsPossible(next, linkHops: linkHops + 1);
        return trailing.isEmpty ? followed : p.joinAll([followed, ...trailing.reversed]);
      }
      return trailing.isEmpty ? resolved : p.joinAll([resolved, ...trailing.reversed]);
    }
    final parent = p.dirname(current);
    if (parent == current) {
      // Hit the filesystem root without finding anything that exists.
      return p.joinAll([current, ...trailing.reversed]);
    }
    trailing.add(p.basename(current));
    current = parent;
  }
}

/// Holds the set of roots the user has granted and answers the one question that matters:
/// "is this path inside one of them, after resolving symlinks?"
class WorkspaceRoots {
  WorkspaceRoots(Iterable<WorkspaceRoot> initial, {Iterable<String>? protectedTrees})
      : _roots = List.of(initial),
        _protected = [
          for (final tree in protectedTrees ?? defaultProtectedTrees())
            _foldForRefusal(_canonicalIfExists(tree)),
        ];

  final List<WorkspaceRoot> _roots;

  /// [defaultProtectedTrees], canonical and normalized for comparison.
  final List<String> _protected;

  static String _canonicalIfExists(String path) {
    try {
      return Directory(path).existsSync() ? Directory(path).resolveSymbolicLinksSync() : p.normalize(path);
    } on FileSystemException {
      return p.normalize(path);
    }
  }

  static bool _within(String normalizedChild, String normalizedParent) =>
      normalizedChild == normalizedParent ||
      normalizedChild.startsWith('$normalizedParent${p.separator}');

  /// The protected tree [normalized] lies in, or `null`.
  String? _protectedTreeHolding(String normalized) {
    for (final tree in _protected) {
      if (_within(normalized, tree)) return tree;
    }
    return null;
  }

  List<WorkspaceRoot> get all => List.unmodifiable(_roots);

  /// Replaces every grant with [roots], in place, so every holder of this instance sees the
  /// change at once (`WorkspaceStore.live`, audit INT-002).
  void replaceAll(Iterable<WorkspaceRoot> roots) {
    final next = List.of(roots);
    _roots
      ..clear()
      ..addAll(next);
  }

  /// The granted root whose canonical path is exactly [canonicalPath], or `null` if it is no
  /// longer granted. Used to re-read a root's current trust after it was bound to a task.
  WorkspaceRoot? byCanonicalPath(String canonicalPath) {
    for (final root in _roots) {
      if (root.canonicalPath == canonicalPath) return root;
    }
    return null;
  }

  /// Validates and adds [rawPath] as a granted root. Throws [InvalidRootError] if the path is
  /// denylisted (directly or through a symlink), does not exist, or is not a directory.
  WorkspaceRoot addRoot(String rawPath, {bool trusted = false}) => _add(rawPath, trusted: trusted);

  /// The root for a folder the person opened, when it is already granted or lies inside a folder that
  /// is; null when nothing covers it, and then opening it has to ask. A folder inside a granted one
  /// becomes a root of its own, so that git, the file tree and the agent work in it and not in the
  /// folder around it. That widens nothing: every path in it was reachable already, its trust is the
  /// trust of the folder that covers it, and revoking that folder takes this one along.
  WorkspaceRoot? openWithin(String rawPath) {
    final canonical = _tryResolve(rawPath);
    if (canonical == null || !Directory(canonical).existsSync()) return null;
    final covering = findContainingRoot(canonical);
    if (covering == null || covering.canonicalPath == canonical) return covering;
    return _add(canonical, trusted: covering.trusted, within: covering.within ?? covering.canonicalPath);
  }

  WorkspaceRoot _add(String rawPath, {required bool trusted, String? within}) {
    if (!Directory(rawPath).existsSync()) {
      throw InvalidRootError(
        '$rawPath does not exist or is not a directory',
        code: HostdErrorCode.rootNotADirectory,
      );
    }
    final canonical = File(rawPath).resolveSymbolicLinksSync();
    if (!Directory(canonical).existsSync()) {
      throw InvalidRootError(
        '$rawPath does not resolve to a directory',
        code: HostdErrorCode.rootNotADirectory,
      );
    }
    if (isFilesystemRoot(canonical)) {
      throw InvalidRootError(
        '$rawPath resolves to $canonical, a filesystem root, which is on the denylist and can '
        'never be a workspace root -- grant a project folder inside it instead',
        code: HostdErrorCode.rootIsFilesystemRoot,
      );
    }
    final normalized = _foldForRefusal(canonical);
    for (final tree in _protected) {
      if (_within(normalized, tree) || _within(tree, normalized)) {
        throw InvalidRootError(
          '$rawPath resolves to $canonical, which is or holds a credential folder or this '
          "daemon's own config ($tree) and can never be a workspace root -- grant a project "
          'folder instead',
          code: HostdErrorCode.rootDenylisted,
        );
      }
    }
    for (final denied in _rootDenylist) {
      if (normalized == denied) {
        throw InvalidRootError(
          '$rawPath resolves to $canonical, which is on the denylist and can never be a '
          'workspace root -- grant a project folder inside it instead',
          code: HostdErrorCode.rootDenylisted,
        );
      }
    }
    final existingIndex = _roots.indexWhere((r) => r.canonicalPath == canonical);
    final root = WorkspaceRoot(canonicalPath: canonical, trusted: trusted, within: within);
    if (existingIndex >= 0) {
      _roots[existingIndex] = root;
    } else {
      _roots.add(root);
    }
    return root;
  }

  bool removeRoot(String rawPath) {
    final canonical = _tryResolve(rawPath) ?? p.normalize(rawPath);
    final before = _roots.length;
    final paths = {canonical, p.normalize(rawPath)};
    _roots.removeWhere((r) => paths.contains(r.canonicalPath) || paths.contains(r.within));
    return _roots.length != before;
  }

  WorkspaceRoot? setTrusted(String rawPath, bool trusted) {
    final canonical = _tryResolve(rawPath) ?? p.normalize(rawPath);
    final index = _roots.indexWhere((r) => r.canonicalPath == canonical);
    if (index < 0) return null;
    for (var i = 0; i < _roots.length; i++) {
      // A folder opened inside this one follows its trust, both ways.
      if (i == index || _roots[i].within == canonical) _roots[i] = _roots[i].copyWith(trusted: trusted);
    }
    return _roots[index];
  }

  String? _tryResolve(String rawPath) {
    try {
      return File(rawPath).resolveSymbolicLinksSync();
    } on FileSystemException {
      return null;
    }
  }

  /// Resolves [rawPath] (relative paths are taken relative to [root]'s canonical path) and
  /// returns its canonical, symlink-resolved absolute form -- but only if that resolved path is
  /// contained within [root]. Throws [ContainmentViolation] otherwise. This is the single
  /// enforcement point every filesystem/command RPC handler must call before touching disk.
  String requireContained(WorkspaceRoot root, String rawPath) {
    final candidate = p.isAbsolute(rawPath) ? rawPath : p.join(root.canonicalPath, rawPath);
    final resolved = _resolveAsFarAsPossible(candidate);
    final normalizedResolved = _normalizeForCompare(resolved);
    final normalizedRoot = _normalizeForCompare(root.canonicalPath);
    final isContained = normalizedResolved == normalizedRoot ||
        normalizedResolved.startsWith('$normalizedRoot${p.separator}');
    if (!isContained) {
      throw ContainmentViolation(
        '$rawPath resolves to $resolved, which is outside the granted workspace root '
        '${root.canonicalPath} -- grant that path as its own root to use it',
      );
    }
    final protectedTree = _protectedTreeHolding(_foldForRefusal(resolved));
    if (protectedTree != null) {
      throw ContainmentViolation(
        "$rawPath resolves into $protectedTree, a credential folder or this daemon's own config, "
        'which no workspace may reach',
      );
    }
    return resolved;
  }

  /// Finds the granted root that contains [rawPath] once fully resolved, or `null` if none does.
  /// Used when a call does not name which root it means (paths are workspace-relative from the
  /// tool layer's point of view) and the daemon must find it among everything granted.
  ///
  /// When granted roots nest, the most specific (longest) containing root wins, whatever the
  /// grant order: trust is per root, and a path under an untrusted `/work/vendor` granted after a
  /// trusted `/work` must not inherit the outer root's trust just because it was granted first.
  WorkspaceRoot? findContainingRoot(String rawPath) {
    WorkspaceRoot? best;
    for (final root in _roots) {
      try {
        requireContained(root, rawPath);
      } on ContainmentViolation {
        continue;
      }
      if (best == null || root.canonicalPath.length > best.canonicalPath.length) {
        best = root;
      }
    }
    return best;
  }
}
