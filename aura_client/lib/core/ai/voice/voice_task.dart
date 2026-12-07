// What `POST /api/v3/voice/task` answers (aura_core/api/v3.py `voice_to_task`,
// aura_core/voice/task_extractor.py): a request read into a structured task, never started.

/// One thing the server needs answered before it will suggest a task. [question] is already worded
/// in the language the request was in; [options] (when present) are the server's own codes for a
/// closed choice (`pull_request`, `summary`, ... for a deliverable, or the repositories it found).
class VoiceTaskQuestion {
  const VoiceTaskQuestion({required this.field, required this.question, this.options = const []});

  /// `goal`, `repository`, `deliverable` or `scope`; another name a newer server adds is kept.
  final String field;
  final String question;
  final List<String> options;

  static VoiceTaskQuestion? tryParse(Object? raw) {
    if (raw is! Map) return null;
    final question = raw['question']?.toString().trim() ?? '';
    if (question.isEmpty) return null;
    final options = raw['options'];
    return VoiceTaskQuestion(
      field: raw['field']?.toString() ?? '',
      question: question,
      options: [
        if (options is List)
          for (final o in options)
            if (o is String && o.trim().isNotEmpty) o,
      ],
    );
  }
}

class VoiceTaskDraft {
  const VoiceTaskDraft({
    required this.goal,
    required this.transcript,
    required this.needsClarification,
    this.constraints = const [],
    this.repository,
    this.deliverable,
    this.priority,
    this.questions = const [],
    this.language,
    this.suggestedGoal,
    this.suggestedPriority,
    this.suggestedPersonaHint,
  });

  /// Null when the answer is not a task description at all.
  static VoiceTaskDraft? tryParse(Object? raw) {
    if (raw is! Map) return null;
    String? text(Object? v) {
      final s = v?.toString().trim();
      return s == null || s.isEmpty ? null : s;
    }

    final questions = raw['questions'];
    final suggested = raw['suggested_request'];
    final priority = suggested is Map ? suggested['priority']?.toString() : null;
    return VoiceTaskDraft(
      goal: raw['goal']?.toString() ?? '',
      transcript: raw['transcript']?.toString() ?? '',
      needsClarification: raw['needs_clarification'] == true,
      constraints: [
        if (raw['constraints'] is List)
          for (final c in raw['constraints'] as List)
            if (c is String && c.trim().isNotEmpty) c,
      ],
      repository: text(raw['repository']),
      deliverable: text(raw['deliverable']),
      priority: text(raw['priority']),
      questions: [
        if (questions is List)
          for (final q in questions) ?VoiceTaskQuestion.tryParse(q),
      ],
      language: text(raw['language']),
      suggestedGoal: suggested is Map ? text(suggested['goal']) : null,
      // `POST /agents/tasks` accepts exactly these three (`pattern="^(high|normal|low)$"`); anything
      // else is dropped rather than sent to be refused.
      suggestedPriority: const {'high', 'normal', 'low'}.contains(priority) ? priority : null,
      suggestedPersonaHint: suggested is Map ? text(suggested['persona_hint']) : null,
    );
  }

  /// The goal as the server read it (short; shown for confirmation).
  final String goal;
  final List<String> constraints;
  final String? repository;
  final String? deliverable;
  final String? priority;

  /// The text it read: what was typed, or what the server transcribed from audio.
  final String transcript;
  final bool needsClarification;
  final List<VoiceTaskQuestion> questions;
  final String? language;

  /// `suggested_request.goal`: the whole task text for `POST /agents/tasks` (goal, repository,
  /// deliverable and constraints on their own lines). The server sends it only when nothing needs
  /// asking.
  final String? suggestedGoal;
  final String? suggestedPriority;

  /// `engineer` when a repository was named. A hint only: the app decides who gets the task.
  final String? suggestedPersonaHint;

  /// Nothing left to ask and the server has a task to suggest.
  bool get isReady => !needsClarification && suggestedGoal != null;
}
