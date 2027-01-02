import 'package:flutter/foundation.dart';

/// What the server found out about a file a person added: its real type, how much of it was read and
/// why the rest was not (`details` on a chat file and a project attachment, `file` on a Library
/// document; ADR-095). The server sends codes and counts, and `file_words.dart` puts them into the
/// person's language.
@immutable
class FileDetails {
  const FileDetails({
    this.type = '',
    this.label = '',
    this.family = '',
    this.reason = '',
    this.claimed = '',
    this.pages = 0,
    this.unreadPages = 0,
    this.rows = 0,
    this.sheets = 0,
    this.totals = 0,
    this.files = 0,
    this.filesRead = 0,
    this.seconds = 0,
    this.readSeconds = 0,
    this.pictures = 0,
    this.progressDone = 0,
    this.progressTotal = 0,
    this.progressUnit = '',
    this.wordsOnly = false,
    this.members = const [],
  });

  /// Nothing known: an older server, or a file added before it kept this.
  static const none = FileDetails();

  /// A stable code (`docx`, `xls`, `fig`), and the server's English name for it.
  final String type;
  final String label;

  /// What kind of thing it is: `document`, `sheet`, `image`, `audio`, `archive`, `program` ...
  final String family;

  /// Why some or all of it was not read: `program`, `password`, `pages`, `members` ...
  final String reason;

  /// The type its name promised, when it is something else.
  final String claimed;

  final int pages;
  final int unreadPages;
  final int rows;
  final int sheets;

  /// Number columns whose totals were worked out.
  final int totals;

  /// Files inside an archive, or attached to an email, and how many of them were read.
  final int files;
  final int filesRead;

  /// A recording's or film's length, and how much of it was listened to.
  final int seconds;
  final int readSeconds;

  /// Pictures taken from a film and read.
  final int pictures;

  /// How far reading has got, in [progressUnit] (`pages` or `minutes`). Zero when not known.
  final int progressDone;
  final int progressTotal;
  final String progressUnit;

  /// A picture whose words were read and nothing else.
  final bool wordsOnly;
  final List<FileMember> members;

  bool get isKnown => type.isNotEmpty;

  factory FileDetails.fromJson(Object? raw) {
    if (raw is! Map) return none;
    int n(String key) => (raw[key] as num?)?.toInt() ?? 0;
    String s(String key) => raw[key]?.toString() ?? '';
    return FileDetails(
      type: s('type'),
      label: s('label'),
      family: s('family'),
      reason: s('reason'),
      claimed: s('claimed'),
      pages: n('pages'),
      unreadPages: n('unread_pages'),
      rows: n('rows'),
      sheets: n('sheets'),
      totals: n('totals'),
      files: n('files'),
      filesRead: n('files_read'),
      seconds: n('seconds'),
      readSeconds: n('read_seconds'),
      pictures: n('pictures'),
      progressDone: n('progress_done'),
      progressTotal: n('progress_total'),
      progressUnit: s('progress_unit'),
      wordsOnly: raw['words_only'] == true,
      members: [
        if (raw['members'] is List)
          for (final m in raw['members'] as List)
            if (m is Map)
              FileMember(
                name: m['name']?.toString() ?? '',
                status: m['status']?.toString() ?? '',
                type: m['type']?.toString() ?? '',
                label: m['label']?.toString() ?? '',
              ),
      ],
    );
  }
}

/// One file inside an archive, or attached to an email.
@immutable
class FileMember {
  const FileMember({required this.name, this.status = '', this.type = '', this.label = ''});

  final String name;
  final String status;
  final String type;
  final String label;
}
