/// The sources under an answer as a person reads them (2026-12-20): one card per file or
/// document, with its title, and the answer's copied source labels turned into `[n]`.
///
/// The server sends them as `done.sources` (`aura_core/domain/answer_sources.py`). An answer
/// saved before that, or from an older server, has only its `citations` strings; [legacySources]
/// builds the same cards from those, so older chats read the same way.
library;

import 'package:aura_client/core/markdown/math_spans.dart';

/// One thing the answer was given to read.
class TurnSource {
  const TurnSource({
    required this.n,
    required this.kind,
    required this.title,
    this.detail = '',
    this.refs = const [],
    this.cited = false,
    this.used,
    this.url = '',
    this.site = '',
    this.opened,
  });

  final int n;

  /// `chat_file`, `knowledge`, `library`, `web` or `context`.
  final String kind;

  /// What to show. Empty for a source whose title the server did not have (the app words it).
  final String title;

  /// A place in it (a page or a heading), or empty.
  final String detail;

  /// The raw provenance strings this source stands for.
  final List<String> refs;

  /// Whether the answer pointed at it.
  final bool cited;

  /// Whether the answer used it: pointed at it, or its words come from it. Null for an answer
  /// saved before the server said so (2026-12-24).
  final bool? used;

  /// For a page this turn found on the web: its address and site, and whether AURA opened it or only
  /// saw it in the search results. Empty and null for any other source.
  final String url;
  final String site;
  final bool? opened;

  bool get isChatFile => kind == 'chat_file';

  factory TurnSource.fromJson(Map<String, dynamic> json) => TurnSource(
        n: (json['n'] as num?)?.toInt() ?? 0,
        kind: json['kind']?.toString() ?? 'context',
        title: json['title']?.toString() ?? '',
        detail: json['detail']?.toString() ?? '',
        refs: json['refs'] is List ? [for (final r in json['refs'] as List) r.toString()] : const [],
        cited: json['cited'] == true,
        used: json['used'] is bool ? json['used'] as bool : null,
        url: json['url']?.toString() ?? '',
        site: json['site']?.toString() ?? '',
        opened: json['opened'] is bool ? json['opened'] as bool : null,
      );

  Map<String, dynamic> toJson() => {
        'n': n,
        'kind': kind,
        'title': title,
        if (detail.isNotEmpty) 'detail': detail,
        if (refs.isNotEmpty) 'refs': refs,
        if (cited) 'cited': true,
        'used': ?used,
        if (url.isNotEmpty) 'url': url,
        if (site.isNotEmpty) 'site': site,
        'opened': ?opened,
      };

  static List<TurnSource> listFrom(Object? raw) {
    if (raw is! List) return const [];
    return [
      for (final item in raw)
        if (item is Map) TurnSource.fromJson(Map<String, dynamic>.from(item)),
    ].where((s) => s.n > 0).toList(growable: false);
  }
}

/// A source label a model copied into its answer: `【source=x】`, `[source=x]`, `(source: x)`.
final RegExp sourceTag = RegExp(
  r'''\s?[\[【(]\s*(?:source|src)\s*[=:]\s*["']?([^\]】)"'\s]+)["']?\s*[\]】)]''',
  caseSensitive: false,
);

final RegExp _chatFileRef = RegExp(r'^chat-file-([0-9A-Za-z-]+?)-(?:h|p?\d+)$');
final RegExp _documentRef = RegExp(r'^(.+?)@v(\S+?)(?:\s*\((.+)\))?$');
final RegExp _chunkOnly = RegExp(r'^chunk \d+$');

bool _matches(String ref, TurnSource source) {
  if (ref.length < 6) return false;
  for (final raw in source.refs) {
    if (ref == raw || raw.startsWith(ref) || ref.startsWith(raw.split('@').first)) return true;
    final file = _chatFileRef.firstMatch(raw);
    if (file != null && ref.startsWith('chat-file-${file.group(1)}')) return true;
  }
  return false;
}

/// An internal id that reads as nothing to a person: a chat file part, a document version, a
/// chunk number, or a long opaque id (uuid or hash). Same rule as the server's.
final RegExp _internalRef = RegExp(
  r'^(?:chat-file-.+|web-\d+|.+@v\S+|chunk[-_ ]?\d+|[0-9a-f]{8}-[0-9a-f-]{20,}|[0-9a-f]{16,}|[a-z]+[-_][0-9a-f-]{8,})$',
  caseSensitive: false,
);

/// Whether a label that matched no source is AURA's own id (dropped) rather than a note the
/// answer means, such as `(source: WHO)` (kept as written). `【...】` is only ever AURA's own.
bool isInternalRef(String tagText, String ref) => tagText.contains('【') || _internalRef.hasMatch(ref);

/// [text] with each copied source label replaced by ` [n]`, or dropped when it is an internal id
/// that names nothing in [sources]; any other label, such as `(source: WHO)`, stays as written.
/// The same marker twice in a row is kept once. Text without a label is returned as is.
String rewriteSourceTags(String text, List<TurnSource> sources) {
  if (!sourceTag.hasMatch(text)) return text;
  final replaced = text.replaceAllMapped(sourceTag, (m) {
    final ref = m.group(1)!;
    for (final source in sources) {
      if (_matches(ref, source)) return ' [${source.n}]';
    }
    return isInternalRef(m.group(0)!, ref) ? '' : m.group(0)!;
  });
  return replaced.replaceAllMapped(RegExp(r'( \[\d+\])\1+'), (m) => m.group(1)!);
}

/// Cards for an answer that has only `citations` strings: one per attached file and one per
/// document, never an id as a title (the app words the kind instead), the answer's own labels
/// first.
List<TurnSource> legacySources(List<String> citations, {String answer = ''}) {
  final drafts = <String, ({String kind, String detail, List<String> refs})>{};
  for (final label in citations) {
    if (label.trim().isEmpty) continue;
    final file = _chatFileRef.firstMatch(label);
    final doc = _documentRef.firstMatch(label);
    String key;
    String kind;
    var detail = '';
    if (file != null) {
      key = 'file:${file.group(1)}';
      kind = 'chat_file';
    } else if (doc != null) {
      final id = doc.group(1)!;
      key = 'doc:$id';
      kind = id.startsWith('GD-') ? 'library' : 'knowledge';
      final location = doc.group(3)?.trim() ?? '';
      detail = _chunkOnly.hasMatch(location) ? '' : location;
    } else {
      key = 'ctx:$label';
      kind = 'context';
    }
    final existing = drafts[key];
    if (existing == null) {
      drafts[key] = (kind: kind, detail: detail, refs: [label]);
    } else {
      existing.refs.add(label);
    }
  }
  var sources = [
    for (final d in drafts.values)
      TurnSource(n: 0, kind: d.kind, title: d.kind == 'context' ? d.refs.first : '', detail: d.detail, refs: d.refs),
  ];
  final citedRefs = [for (final m in sourceTag.allMatches(answer)) m.group(1)!];
  final cited = <TurnSource>[];
  for (final ref in citedRefs) {
    for (final s in sources) {
      if (!cited.contains(s) && _matches(ref, s)) {
        cited.add(s);
        break;
      }
    }
  }
  sources = [...cited, ...sources.where((s) => !cited.contains(s))];
  return [
    for (var i = 0; i < sources.length; i++)
      TurnSource(
        n: i + 1,
        kind: sources[i].kind,
        title: sources[i].title,
        detail: sources[i].detail,
        refs: sources[i].refs,
        cited: cited.contains(sources[i]),
      ),
  ];
}

/// Which cards show and which fold under "N more read, not used": what the answer used and the
/// chat's own files show, the rest folds, even when that leaves nothing to show (2026-12-24: an
/// answer that used no source listed every one of them).
///
/// An answer saved before the server said what was used shows what it cited. Its other passages of
/// the public library are left out altogether: they were matched on as little as one shared word.
({List<TurnSource> shown, List<TurnSource> folded}) splitSources(List<TurnSource> sources) {
  final shown = <TurnSource>[];
  final folded = <TurnSource>[];
  for (final s in sources) {
    if (s.cited || s.isChatFile || (s.used ?? s.kind == 'context')) {
      shown.add(s);
    } else if (s.used != null || s.kind != 'library') {
      folded.add(s);
    }
  }
  return (shown: shown, folded: folded);
}

/// `[n]` markers in [text] as markdown links the bubble can open (`aura-source:n`), for the
/// numbers that name one of [sources]. Inside code and formulas (`\sqrt[3]{x}`), nothing changes.
String linkSourceMarkers(String text, List<TurnSource> sources) {
  if (sources.isEmpty) return text;
  final numbers = {for (final s in sources) s.n};
  String link(String prose) => prose.replaceAllMapped(RegExp(r'\[(\d{1,2})\](?![(\[:])'), (m) {
        final n = int.parse(m.group(1)!);
        return numbers.contains(n) ? '[[$n]](aura-source:$n)' : m.group(0)!;
      });
  // Formulas are found in the whole text, because they never cross a code span.
  final held = <String>[];
  final prose = mapMaths(text, math: (span) {
    held.add(text.substring(span.start, span.end));
    return '\u0000${held.length - 1}\u0000';
  });
  final parts = prose.split('`');
  for (var i = 0; i < parts.length; i += 2) {
    parts[i] = link(parts[i]);
  }
  return parts.join('`').replaceAllMapped(RegExp('\u0000(\\d+)\u0000'), (m) => held[int.parse(m[1]!)]);
}
