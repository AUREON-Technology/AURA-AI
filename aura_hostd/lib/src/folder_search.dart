/// Finding files and lines in a granted folder without running a program (the `search` RPC).
///
/// From the phone or the web every command asks, and Windows has no `grep`, so the agent could not learn
/// which files a folder holds without a question. This looks only: it opens no link, no pipe or device
/// ([fileKind]), nothing over [_maxFileBytes], and shows no line of a file of secrets ([isSecretFile]),
/// in a trusted folder too.
library;

import 'dart:convert';
import 'dart:io';

import 'package:path/path.dart' as p;

import 'command_policy.dart' show isSecretFile;
import 'containment.dart';
import 'regular_file.dart';

/// Folders of generated or fetched files, which nobody means when they search a project, and the chats'
/// own copies of it, where every line would be found again.
const Set<String> skippedFolders = {
  '.git', 'node_modules', '.venv', 'venv', '__pycache__', '.dart_tool', 'build', 'dist', '.next', '.aura-workspaces',
};

const int _maxFiles = 1000;
const int _maxLines = 200;
const int _maxLineChars = 300;
const int _maxFileBytes = 1024 * 1024;
const int _maxVisited = 50000;
const Duration _maxTime = Duration(seconds: 15);

/// What a search found. [more]: there was more than it returns, or it stopped looking.
typedef FolderSearch = ({List<String> lines, bool more});

/// One line that holds the text: the file, relative to the folder and with `/`, and the line's number.
typedef FoundLine = ({String path, int line, String text});

/// The files under [start], or the lines holding [text], with paths relative to [root]. Both are
/// canonical, and [start] is inside [root].
Future<FolderSearch> searchFolder(String root, String start, {String? text, Duration maxTime = _maxTime}) async {
  if (text != null) {
    final found = await searchLines(root, start, text, maxTime: maxTime);
    return (lines: [for (final m in found.lines) '${m.path}:${m.line}:${m.text}'], more: found.more);
  }
  final files = <String>[];
  final all = await _visit(root, start, maxTime, (_, shown) async {
    if (files.length >= _maxFiles) return false;
    files.add(shown);
    return true;
  });
  return (lines: files, more: !all);
}

/// The lines under [start] that hold [text]; see [searchFolder].
Future<({List<FoundLine> lines, bool more})> searchLines(
  String root,
  String start,
  String text, {
  bool ignoreCase = false,
  Duration maxTime = _maxTime,
}) async {
  final lines = <FoundLine>[];
  final all = await _visit(root, start, maxTime, (file, shown) async {
    if (isSecretFile(file.path)) return true;
    for (final (number, line) in await _matches(file, text, ignoreCase: ignoreCase)) {
      if (lines.length >= _maxLines) return false;
      lines.add((
        path: shown,
        line: number,
        text: line.length > _maxLineChars ? line.substring(0, _maxLineChars) : line,
      ));
    }
    return true;
  });
  return (lines: lines, more: !all);
}

/// Hands every file under [start] to [look], folder by folder in the order of their names, until it
/// answers false or a limit is reached. True when it saw them all.
Future<bool> _visit(
  String root,
  String start,
  Duration maxTime,
  Future<bool> Function(File file, String shown) look,
) async {
  final watch = Stopwatch()..start();
  final folders = [start];
  final protected = defaultProtectedTrees();
  var visited = 0;
  while (folders.isNotEmpty) {
    final List<FileSystemEntity> entries;
    try {
      entries = await Directory(folders.removeLast()).list(followLinks: false).toList();
    } on FileSystemException {
      continue; // not readable: the rest still is
    }
    entries.sort((a, b) => a.path.compareTo(b.path));
    final inside = <String>[];
    for (final entry in entries) {
      if (++visited > _maxVisited || watch.elapsed > maxTime) return false;
      if (entry is Directory) {
        if (!skippedFolders.contains(p.basename(entry.path).toLowerCase()) &&
            !protected.any((tree) => p.equals(tree, entry.path))) {
          inside.add(entry.path);
        }
        continue;
      }
      if (entry is! File) continue; // a link may lead out of the folder
      if (!await look(entry, p.posix.joinAll(p.split(p.relative(entry.path, from: root))))) return false;
    }
    // Last in, first out: the first folder by name is looked in next.
    folders.addAll(inside.reversed);
  }
  return true;
}

/// The lines of [file] that hold [text], with their numbers. None for a file that is not text.
Future<List<(int, String)>> _matches(File file, String text, {required bool ignoreCase}) async {
  try {
    if (fileKind(file.path) != FileKind.regular || await file.length() > _maxFileBytes) return const [];
    final bytes = await file.readAsBytes();
    if (bytes.contains(0)) return const [];
    final content = utf8.decode(bytes, allowMalformed: true);
    final wanted = ignoreCase ? text.toLowerCase() : text;
    bool holds(String s) => (ignoreCase ? s.toLowerCase() : s).contains(wanted);
    if (!holds(content)) return const [];
    final lines = const LineSplitter().convert(content);
    return [
      for (var i = 0; i < lines.length; i++)
        if (holds(lines[i])) (i + 1, lines[i].trim()),
    ];
  } on FileSystemException {
    return const [];
  }
}
