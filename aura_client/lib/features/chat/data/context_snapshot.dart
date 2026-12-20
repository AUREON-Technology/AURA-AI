/// How full one turn's context was, as the server's `done` frame reports it (`context`, 2026-12-20).
///
/// Counts only, never text. `used` is the whole prompt; `budget` is the most the prompt may take (the
/// model's window less the reply's room, or the operator's prompt cap if smaller). Older servers send
/// none, and then the chat shows no meter.
class ContextSnapshot {
  const ContextSnapshot({
    required this.used,
    required this.budget,
    this.window = 0,
    this.replyReserve = 0,
    this.parts = const {},
    this.keptMessages = 0,
    this.summarized = false,
    this.leftOut = 0,
    this.provider,
    this.model,
  });

  final int used;
  final int budget;
  final int window;
  final int replyReserve;

  /// Tokens per part, in the server's order: instructions, files, knowledge, memory, tools,
  /// conversation, summary.
  final Map<String, int> parts;
  final int keptMessages;
  final bool summarized;
  final int leftOut;
  final String? provider;
  final String? model;

  /// The meter's figure, 0 to 100.
  int get percent => budget <= 0 ? 0 : ((used * 100) / budget).round().clamp(0, 100);

  /// The level that changes the meter's colour and shows the warning above the message box.
  bool get nearlyFull => percent >= kContextWarnPercent;

  static ContextSnapshot? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final used = _int(raw['used']);
    final budget = _int(raw['budget']);
    if (used == null || budget == null || budget <= 0) return null;
    final rawParts = raw['parts'];
    final history = raw['history'];
    return ContextSnapshot(
      used: used,
      budget: budget,
      window: _int(raw['window']) ?? 0,
      replyReserve: _int(raw['reply_reserve']) ?? 0,
      parts: rawParts is Map
          ? {
              for (final e in rawParts.entries) e.key.toString(): ?_int(e.value),
            }
          : const {},
      keptMessages: history is Map ? _int(history['kept']) ?? 0 : 0,
      summarized: history is Map && history['summarized'] == true,
      leftOut: history is Map ? _int(history['left_out']) ?? 0 : 0,
      provider: raw['provider']?.toString(),
      model: raw['model']?.toString(),
    );
  }

  Map<String, dynamic> toJson() => {
        'used': used,
        'budget': budget,
        'window': window,
        'reply_reserve': replyReserve,
        'parts': parts,
        'history': {'kept': keptMessages, 'summarized': summarized, 'left_out': leftOut},
        'provider': ?provider,
        'model': ?model,
      };

  static int? _int(Object? v) => v is int ? v : (v is num ? v.round() : int.tryParse('${v ?? ''}'));
}

/// From this percent the meter turns amber and the chat suggests a new conversation.
const kContextWarnPercent = 80;

/// A rough count of the tokens [text] adds, about four characters each. Shown as "about".
int estimateTokens(String text) => text.trim().isEmpty ? 0 : (text.trim().length / 4).ceil();
