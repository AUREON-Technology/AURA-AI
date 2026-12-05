/// What the IDE reports about the open folder as a "project" (phase 2 spec, P3 and P4).
library;

import 'dart:convert';
import 'dart:io';
import 'dart:isolate';

import 'package:crypto/crypto.dart';

/// Most files counted; a folder with more reports this number.
const int maxCountedFiles = 50000;

const Set<String> _skippedDirectories = {
  '.git',
  'node_modules',
  '.dart_tool',
  'build',
  '.gradle',
  '.idea',
  '__pycache__',
  '.venv',
  'venv',
  'target',
  'dist',
};

/// Stable per folder, safe to send (the path itself is not): `p` + 16 hex of sha-256. Case and
/// separators are normalised so Windows and POSIX spellings of one folder agree.
String remoteProjectId(String rootPath) {
  final normal = rootPath
      .replaceAll('\\', '/')
      .replaceAll(RegExp(r'/+$'), '')
      .toLowerCase();
  return 'p${sha256.convert(utf8.encode(normal)).toString().substring(0, 16)}';
}

String remoteProjectName(String rootPath) {
  final parts = rootPath
      .replaceAll('\\', '/')
      .split('/')
      .where((p) => p.isNotEmpty)
      .toList();
  return parts.isEmpty ? rootPath : parts.last;
}

/// Counts files under [root] on a background isolate, skipping build and VCS directories and not
/// following links. Stops at [cap]. `null` when the folder cannot be read.
Future<int?> countProjectFiles(String root, {int cap = maxCountedFiles}) =>
    Isolate.run(() => _count(root, cap));

int? _count(String root, int cap) {
  var count = 0;
  final pending = <Directory>[Directory(root)];
  try {
    while (pending.isNotEmpty && count < cap) {
      final dir = pending.removeLast();
      for (final entity in dir.listSync(followLinks: false)) {
        if (entity is Link) continue;
        if (entity is Directory) {
          final name =
              entity.uri.pathSegments.where((s) => s.isNotEmpty).lastOrNull ??
              '';
          if (!_skippedDirectories.contains(name)) pending.add(entity);
        } else if (entity is File) {
          if (++count >= cap) return cap;
        }
      }
    }
  } on FileSystemException {
    return count == 0 ? null : count;
  }
  return count;
}
