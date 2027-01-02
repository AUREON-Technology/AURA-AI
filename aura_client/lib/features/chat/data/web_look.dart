/// What a turn searched and opened on the web (`done.web`, 2027-01-02): which pages it tried and how
/// each ended, so the reply can say "read 2 pages" and name them instead of showing raw errors. The
/// server's half is `aura_core/domain/web_reads.py`.
library;

/// One page the turn tried to open.
class WebPageRead {
  const WebPageRead({required this.url, this.title = '', this.site = '', this.status = '', this.elapsedMs});

  final String url;
  final String title;
  final String site;

  /// `opened`, `refused` (the site does not allow it), `missing`, `timeout` or `failed`.
  final String status;
  final double? elapsedMs;

  bool get opened => status == 'opened';
  bool get refused => status == 'refused';

  /// What the list calls it: its site, as the address bar would.
  String get name => site.isNotEmpty ? site : url;

  factory WebPageRead.fromJson(Map<String, dynamic> json) => WebPageRead(
        url: json['url']?.toString() ?? '',
        title: json['title']?.toString() ?? '',
        site: json['site']?.toString() ?? '',
        status: json['status']?.toString() ?? '',
        elapsedMs: (json['elapsed_ms'] as num?)?.toDouble(),
      );

  Map<String, dynamic> toJson() =>
      {'url': url, 'title': title, 'site': site, 'status': status, 'elapsed_ms': ?elapsedMs};
}

class WebLook {
  const WebLook({this.searches = 0, this.pages = const [], this.notice});

  final int searches;
  final List<WebPageRead> pages;

  /// The line the server put at the top of the answer because no page opened; null otherwise.
  final String? notice;

  int get opened => pages.where((p) => p.opened).length;
  List<WebPageRead> get shut => pages.where((p) => !p.opened).toList();

  /// Pages were tried and none opened.
  bool get nothingOpened => pages.isNotEmpty && opened == 0;

  /// The answer without [notice], which the reply shows as a card of its own.
  String withoutNotice(String answer) {
    final line = notice;
    if (line == null || !answer.startsWith(line)) return answer;
    return answer.substring(line.length).trimLeft();
  }

  static WebLook? from(Object? raw) {
    if (raw is! Map) return null;
    final pages = raw['pages'];
    return WebLook(
      searches: (raw['searches'] as num?)?.toInt() ?? 0,
      pages: [
        if (pages is List)
          for (final page in pages)
            if (page is Map) WebPageRead.fromJson(Map<String, dynamic>.from(page)),
      ],
      notice: raw['notice']?.toString(),
    );
  }

  Map<String, dynamic> toJson() => {
        'searches': searches,
        'pages': [for (final page in pages) page.toJson()],
        'notice': ?notice,
      };
}
