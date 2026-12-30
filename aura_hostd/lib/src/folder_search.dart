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

/// Folders of generated or fetched files, which nobody means when they search a project.
const Set<String> skippedFolders = {
  '.git', 'node_modules', '.venv', 'venv', '__pycache__', '.dart_tool', 'build', 'dist', '.next',
};

const int _maxFiles = 1000;
const int _maxLines = 200;
const int _maxLineChars = 300;
const int _maxFileBytes = 1024 * 1024;
const int _maxVisited = 50000;
const Duration _maxTime = Duration(seconds: 15);

/// What a search found. [more]: there was more than it returns, or it stopped looking.
typedef FolderSearch = ({List<String> lines, bool more});

/// The files under [start], or the lines holding [text], with paths relative to [root]. Both are
/// canonical, and [start] is inside [root].
Future<FolderSearch> searchFolder(String root, String start, {String? text, Duration maxTime = _maxTime}) async {
  final lines = <String>[];
  final watch = Stopwatch()..start();
  final folders = [start];
  final limit = text == null ? _maxFiles : _maxLines;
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
      if (++visited > _maxVisited || watch.elapsed > maxTime) return (lines: lines, more: true);
      final name = p.basename(entry.path);
      if (entry is Directory) {
        if (!skippedFolders.contains(name.toLowerCase()) && !protected.any((tree) => p.equals(tree, entry.path))) {
          inside.add(entry.path);
        }
        continue;
      }
      if (entry is! File) continue; // a link may lead out of the folder
      final shown = p.posix.joinAll(p.split(p.relative(entry.path, from: root)));
      if (text == null) {
        if (lines.length >= limit) return (lines: lines, more: true);
        lines.add(shown);
        continue;
      }
      if (isSecretFile(entry.path)) continue;
      for (final (number, line) in await _matches(entry, text)) {
        if (lines.length >= limit) return (lines: lines, more: true);
        lines.add('$shown:$number:${line.length > _maxLineChars ? line.substring(0, _maxLineChars) : line}');
      }
    }
    // Last in, first out: the first folder by name is looked in next.
    folders.addAll(inside.reversed);
  }
  return (lines: lines, more: false);
}

/// The lines of [file] that hold [text], with their numbers. None for a file that is not text.
Future<List<(int, String)>> _matches(File file, String text) async {
  try {
    if (fileKind(file.path) != FileKind.regular || await file.length() > _maxFileBytes) return const [];
    final bytes = await file.readAsBytes();
    if (bytes.contains(0)) return const [];
    final content = utf8.decode(bytes, allowMalformed: true);
    if (!content.contains(text)) return const [];
    final lines = const LineSplitter().convert(content);
    return [
      for (var i = 0; i < lines.length; i++)
        if (lines[i].contains(text)) (i + 1, lines[i].trim()),
    ];
  } on FileSystemException {
    return const [];
  }
}
