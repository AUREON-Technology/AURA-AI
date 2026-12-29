import 'package:flutter/foundation.dart';

/// One part of a coding task that AURA divided between agents (ADR-090), as its step's `part` says it:
/// what the helper was given, which model does it and how far it is. The step itself has its title and
/// how it ended.
@immutable
class AgentPart {
  const AgentPart({
    required this.job,
    this.model = '',
    this.difficulty = '',
    this.why = '',
    this.files = const [],
    this.activity = '',
    this.did = const [],
    this.stepsDone = 0,
    this.stepsTotal = 0,
    this.tries = 0,
    this.limitPercent = 0,
    this.waiting = const [],
  });

  static AgentPart? tryParse(Object? raw) {
    if (raw is! Map) return null;
    String text(String key) => raw[key]?.toString().trim() ?? '';
    int count(String key) => (raw[key] as num?)?.toInt() ?? 0;
    List<String> texts(String key) => switch (raw[key]) {
          final List list => [for (final v in list) if ('$v'.trim().isNotEmpty) '$v'.trim()],
          _ => const [],
        };
    return AgentPart(
      job: text('job'),
      model: text('model'),
      difficulty: text('difficulty'),
      why: text('why'),
      files: texts('files'),
      activity: text('activity'),
      did: texts('did'),
      stepsDone: count('steps_done'),
      stepsTotal: count('steps_total'),
      tries: count('tries'),
      limitPercent: count('limit_percent').clamp(0, 100),
      waiting: [
        for (final w in raw['waiting'] is List ? raw['waiting'] as List : const [])
          if (w is Map && w['step_id'] != null) (stepId: '${w['step_id']}', title: '${w['title'] ?? ''}'),
      ],
    );
  }

  final String job;

  /// The model's everyday name, as the operator set it.
  final String model;

  /// `simple`, `reading`, `medium` or `hard`.
  final String difficulty;
  final String why;

  /// The files this helper may write; empty for one that only reads.
  final List<String> files;

  /// What it is doing now, and the last things it finished.
  final String activity;
  final List<String> did;
  final int stepsDone;
  final int stepsTotal;

  /// How often it was tried: the second time on a stronger model.
  final int tries;

  /// How much of the whole task's limit was used when this was said.
  final int limitPercent;

  /// The parts that no agent had started then.
  final List<({String stepId, String title})> waiting;

  Map<String, dynamic> toJson() => {
        'job': job,
        'model': model,
        'difficulty': difficulty,
        'why': why,
        'files': files,
        'activity': activity,
        'did': did,
        'steps_done': stepsDone,
        'steps_total': stepsTotal,
        'tries': tries,
        'limit_percent': limitPercent,
        'waiting': [for (final w in waiting) {'step_id': w.stepId, 'title': w.title}],
      };
}
