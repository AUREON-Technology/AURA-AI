/// Which of the plan's allowances was nearly used when a reply came: the server's `plan_notice`, sent once
/// 80% of it is used and some is left (2026-12-28). Older servers send none.
class PlanNotice {
  const PlanNotice({
    required this.limit,
    required this.window,
    required this.used,
    required this.allowed,
    required this.resetsAt,
  });

  /// `messages` or `tokens`.
  final String limit;

  /// `hour`, `day` or `month`.
  final String window;
  final int used;
  final int allowed;
  final DateTime resetsAt;

  int get left => allowed > used ? allowed - used : 0;
  int get percent => (used * 100 / allowed).floor().clamp(0, 100);

  /// One refill of one allowance. The notice is shown once for each.
  String get key => '$limit:$window:${resetsAt.toUtc().toIso8601String()}';

  static PlanNotice? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final limit = raw['limit'];
    final window = raw['window'];
    final used = raw['used'];
    final allowed = raw['allowed'];
    final resetsAt = DateTime.tryParse('${raw['resets_at']}');
    if (!const {'messages', 'tokens'}.contains(limit) || !const {'hour', 'day', 'month'}.contains(window)) return null;
    if (used is! num || allowed is! num || allowed <= 0 || resetsAt == null) return null;
    return PlanNotice(
      limit: '$limit', window: '$window', used: used.toInt(), allowed: allowed.toInt(), resetsAt: resetsAt);
  }

  Map<String, dynamic> toJson() => {
        'limit': limit,
        'window': window,
        'used': used,
        'allowed': allowed,
        'resets_at': resetsAt.toUtc().toIso8601String(),
      };
}
