/// What a path is, as far as reading its content goes.
///
/// Engineer audit D-P3 (2026-12-10): `File(path).existsSync()` is true for a FIFO, a socket or a
/// device as well as a regular file, so a `read_file` or a write's before-snapshot of a named pipe
/// with no writer blocked forever inside a synchronous read and stalled every other call on this
/// daemon. Anything that reads a file's content asks this first and refuses all but a regular
/// file. The path passed in is already canonical (symlinks resolved by `requireContained`).
library;

import 'dart:io';

enum FileKind { absent, regular, other }

FileKind fileKind(String path) {
  final type = FileStat.statSync(path).type;
  if (type == FileSystemEntityType.notFound) return FileKind.absent;
  if (type == FileSystemEntityType.file) return FileKind.regular;
  return FileKind.other;
}

/// The message every caller uses for [FileKind.other], so the refusal reads the same everywhere.
String notARegularFileMessage(String path) =>
    '"$path" is not a regular file (a directory, pipe, socket or device) -- refusing to read it';
