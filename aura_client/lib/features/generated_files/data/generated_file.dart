// A file a chat turn made (ADR-084): a document, sheet, Markdown text, chart, image or short video.
// The server sends one `FileRef` per file on a finished step's frame and on the turn's `done` frame
// (`files`), and lists them all on `GET /api/v3/files`. The bytes stay on the server; this app keeps
// only the reference in the turn's (client-encrypted) data and fetches the bytes when asked.

/// The kinds the server sends. Anything else is shown as a plain document.
const kGeneratedFileKinds = {'document', 'sheet', 'text', 'chart', 'image', 'video'};

class GeneratedFile {
  const GeneratedFile({
    required this.id,
    required this.name,
    required this.kind,
    this.mediaType = 'application/octet-stream',
    this.sizeBytes = 0,
    this.pageCount,
    this.width,
    this.height,
    this.durationS,
    this.language,
    this.aiGenerated = false,
    this.hasPreview = false,
    this.createdAt,
    this.expiresAt,
    this.sourceKind,
    this.sourceId,
  });

  final String id;
  final String name;

  /// `document`, `sheet`, `text`, `chart`, `image` or `video`.
  final String kind;
  final String mediaType;
  final int sizeBytes;

  /// Documents only.
  final int? pageCount;

  /// Images, charts and videos.
  final int? width;
  final int? height;

  /// Videos only, in seconds.
  final double? durationS;
  final String? language;

  /// True for an image the image model made: the app shows an "AI-made" badge on it.
  final bool aiGenerated;

  /// Whether `GET /api/v3/files/{id}/preview` has a picture for it.
  final bool hasPreview;
  final DateTime? createdAt;

  /// Set on plans that keep files for a limited time.
  final DateTime? expiresAt;

  /// Where it was made (`GET /api/v3/files` only).
  final String? sourceKind;
  final String? sourceId;

  bool get isImageLike => kind == 'image' || kind == 'chart';
  bool get isVideo => kind == 'video';

  /// Markdown and CSV open in the app's own preview sheet.
  bool get previewsInApp => kind == 'text' || mediaType == 'text/csv' || extension == 'csv' || extension == 'md';

  bool get isCsv => mediaType == 'text/csv' || extension == 'csv';

  /// Past its keep time, by the server's own date.
  bool expiredAt(DateTime now) => expiresAt != null && !expiresAt!.isAfter(now);

  /// The file's extension, lower case, from its name or else its media type ("pdf", "xlsx").
  String get extension {
    final dot = name.lastIndexOf('.');
    if (dot > 0 && dot < name.length - 1) {
      final ext = name.substring(dot + 1).toLowerCase();
      if (ext.length <= 5) return ext;
    }
    return _extensionForMediaType[mediaType] ?? '';
  }

  /// A short type label for the card ("PDF", "XLSX"). Latin technical names, the same in Arabic.
  String get typeLabel => extension.toUpperCase();

  static const _extensionForMediaType = {
    'application/pdf': 'pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'docx',
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx',
    'text/csv': 'csv',
    'text/markdown': 'md',
    'image/png': 'png',
    'image/jpeg': 'jpg',
    'image/webp': 'webp',
    'video/mp4': 'mp4',
  };

  Map<String, dynamic> toJson() => {
        'id': id,
        'name': name,
        'kind': kind,
        'media_type': mediaType,
        'size_bytes': sizeBytes,
        'page_count': ?pageCount,
        'width': ?width,
        'height': ?height,
        'duration_s': ?durationS,
        'language': ?language,
        if (aiGenerated) 'ai_generated': true,
        if (hasPreview) 'has_preview': true,
        'created_at': ?createdAt?.toUtc().toIso8601String(),
        'expires_at': ?expiresAt?.toUtc().toIso8601String(),
        'source_kind': ?sourceKind,
        'source_id': ?sourceId,
      };

  /// Null for an entry without an id (nothing could be fetched for it).
  static GeneratedFile? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final id = raw['id']?.toString();
    if (id == null || id.isEmpty) return null;
    final kind = raw['kind']?.toString();
    return GeneratedFile(
      id: id,
      name: (raw['name']?.toString().trim().isNotEmpty ?? false) ? raw['name'].toString() : id,
      kind: kGeneratedFileKinds.contains(kind) ? kind! : 'document',
      mediaType: raw['media_type']?.toString() ?? 'application/octet-stream',
      sizeBytes: (raw['size_bytes'] as num?)?.toInt() ?? 0,
      pageCount: (raw['page_count'] as num?)?.toInt(),
      width: (raw['width'] as num?)?.toInt(),
      height: (raw['height'] as num?)?.toInt(),
      durationS: (raw['duration_s'] as num?)?.toDouble(),
      language: raw['language']?.toString(),
      aiGenerated: raw['ai_generated'] == true,
      hasPreview: raw['has_preview'] == true,
      createdAt: DateTime.tryParse(raw['created_at']?.toString() ?? ''),
      expiresAt: DateTime.tryParse(raw['expires_at']?.toString() ?? ''),
      sourceKind: raw['source_kind']?.toString(),
      sourceId: raw['source_id']?.toString(),
    );
  }

  /// The files of a frame's `files` list; an absent or malformed list is none.
  static List<GeneratedFile> listFrom(Object? raw) => raw is List
      ? [for (final entry in raw) ?GeneratedFile.tryParse(entry)]
      : const [];
}

/// How a size reads on a card: "184 KB", "1.2 MB".
String formatFileBytes(int bytes) {
  const kb = 1024;
  const mb = kb * 1024;
  const gb = mb * 1024;
  if (bytes >= gb) return '${_trim(bytes / gb)} GB';
  if (bytes >= mb) return '${_trim(bytes / mb)} MB';
  if (bytes >= kb) return '${(bytes / kb).round()} KB';
  return '$bytes B';
}

String _trim(double value) {
  final fixed = value.toStringAsFixed(1);
  return fixed.endsWith('.0') ? fixed.substring(0, fixed.length - 2) : fixed;
}

/// A video's length as "0:20" or "1:05".
String formatDuration(double seconds) {
  final total = seconds.round();
  final m = total ~/ 60;
  final s = total % 60;
  return '$m:${s.toString().padLeft(2, '0')}';
}

/// One count against its monthly allowance (`usage.month.<kind>`).
class MonthlyCount {
  const MonthlyCount({this.used = 0, this.allowed});

  final int used;

  /// Null when the server sends no allowance.
  final int? allowed;

  static MonthlyCount from(Object? raw) => raw is Map
      ? MonthlyCount(used: (raw['used'] as num?)?.toInt() ?? 0, allowed: (raw['allowed'] as num?)?.toInt())
      : const MonthlyCount();
}

/// `usage` of `GET /api/v3/files`: storage, the plan's keep time and this month's counts.
class GeneratedFilesUsage {
  const GeneratedFilesUsage({
    this.usedBytes = 0,
    this.allowedBytes = 0,
    this.files = 0,
    this.retentionDays,
    this.monthFiles = const MonthlyCount(),
    this.monthImages = const MonthlyCount(),
    this.monthVideos = const MonthlyCount(),
  });

  final int usedBytes;
  final int allowedBytes;
  final int files;

  /// Days a file is kept on the person's plan; null when files are kept.
  final int? retentionDays;
  final MonthlyCount monthFiles;
  final MonthlyCount monthImages;
  final MonthlyCount monthVideos;

  /// 0..1 of the storage used; 0 when the server sends no allowance.
  double get usedFraction => allowedBytes <= 0 ? 0 : (usedBytes / allowedBytes).clamp(0.0, 1.0);

  factory GeneratedFilesUsage.fromJson(Object? raw) {
    if (raw is! Map) return const GeneratedFilesUsage();
    final month = raw['month'];
    return GeneratedFilesUsage(
      usedBytes: (raw['used_bytes'] as num?)?.toInt() ?? 0,
      allowedBytes: (raw['allowed_bytes'] as num?)?.toInt() ?? 0,
      files: (raw['files'] as num?)?.toInt() ?? 0,
      retentionDays: (raw['retention_days'] as num?)?.toInt(),
      monthFiles: MonthlyCount.from(month is Map ? month['files'] : null),
      monthImages: MonthlyCount.from(month is Map ? month['images'] : null),
      monthVideos: MonthlyCount.from(month is Map ? month['videos'] : null),
    );
  }
}

/// One page of `GET /api/v3/files`.
class GeneratedFilesPage {
  const GeneratedFilesPage({required this.files, this.nextCursor, this.usage = const GeneratedFilesUsage()});

  final List<GeneratedFile> files;
  final String? nextCursor;
  final GeneratedFilesUsage usage;

  factory GeneratedFilesPage.fromJson(Map<String, dynamic> json) {
    final cursor = json['next_cursor']?.toString();
    return GeneratedFilesPage(
      files: GeneratedFile.listFrom(json['files']),
      nextCursor: cursor == null || cursor.isEmpty ? null : cursor,
      usage: GeneratedFilesUsage.fromJson(json['usage']),
    );
  }
}

/// `generated_media` of `GET /api/v3/capabilities`. All off when the server does not say.
class GeneratedMediaCapabilities {
  const GeneratedMediaCapabilities({
    this.files = false,
    this.images = false,
    this.codeFiles = false,
    this.videos = false,
    this.maxFileBytes = 0,
  });

  final bool files;
  final bool images;
  final bool codeFiles;
  final bool videos;
  final int maxFileBytes;

  static const off = GeneratedMediaCapabilities();

  factory GeneratedMediaCapabilities.fromCapabilities(Map<String, dynamic> json) {
    final media = json['generated_media'];
    if (media is! Map) return off;
    return GeneratedMediaCapabilities(
      files: media['files'] == true,
      images: media['images'] == true,
      codeFiles: media['code_files'] == true,
      videos: media['videos'] == true,
      maxFileBytes: (media['max_file_bytes'] as num?)?.toInt() ?? 0,
    );
  }
}
