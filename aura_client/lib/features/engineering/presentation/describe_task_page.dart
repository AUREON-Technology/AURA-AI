import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/ai/voice/voice_client.dart';
import 'package:aura_client/core/ai/voice/voice_task.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/idempotency.dart';
import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:aura_client/features/chat/presentation/widgets/voice_recorder_button.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/agent_task_outbox.dart' show kMaxAgentGoalChars;
import '../data/agent_task_repository.dart';
import 'engineer_consent_sheet.dart';

/// The server's ceiling for the text it reads into a task (`/voice/task`'s `text`, max_length 8000).
const int kDescribeTaskMaxChars = 8000;

/// What the server's extractor recognises as a deliverable when a sentence names one
/// (`aura_core/voice/task_extractor.py`): the phrase appended to the request for a choice.
const _deliverablePhrases = {
  'pull_request': 'a pull request',
  'summary': 'a summary',
  'report': 'a report',
  'document': 'a document',
  'answer': 'an answer',
};

enum _Step { input, clarify, confirm }

/// "Describe a task": a request typed (or, where the app can record, spoken) is read by the server
/// into a structured task (`POST /voice/task`, which starts nothing), the questions it cannot guess
/// are asked here, and the task is sent through `POST /agents/tasks` only when the person taps Send.
///
/// The typed text works everywhere, the web included. The microphone shows only where voice notes
/// can be recorded ([voiceNoteAvailable]); it fills the same field, so what was heard can be read
/// and corrected before anything is read into a task.
///
/// The task goes to the analyst, like the Tasks page's own box and a new project (owner decision
/// D-6: the plan is approved before the Engineer builds). The server's `persona_hint` of `engineer`
/// is a hint, not an instruction, and is not followed.
class DescribeTaskPage extends ConsumerStatefulWidget {
  const DescribeTaskPage({super.key, @visibleForTesting this.isWeb = kIsWeb});

  /// Whether this is the browser build: no microphone there. A parameter only so a test can ask the
  /// web's answer on the test host.
  final bool isWeb;

  @override
  ConsumerState<DescribeTaskPage> createState() => _DescribeTaskPageState();
}

class _DescribeTaskPageState extends ConsumerState<DescribeTaskPage> {
  final _input = TextEditingController();
  final List<TextEditingController> _answers = [];
  final Map<int, String> _chosen = {};

  _Step _step = _Step.input;
  VoiceTaskDraft? _draft;

  /// The text the current draft was read from (it grows by the answers on a re-check).
  String _sourceText = '';
  bool _busy = false;
  String? _error;

  /// What the confirm step will send. The server's suggestion, or the person's own words and
  /// answers when they chose to use them as written.
  String _goal = '';
  String? _priority;

  /// The task's `client_request_id`: made once for a given task text and kept across retries, so a
  /// send whose answer was lost and is tapped again is recognised by the server (HTTP 200
  /// `idempotent_replay`) and runs once.
  String? _requestKey;
  String? _requestKeyFor;

  @override
  void dispose() {
    _input.dispose();
    for (final c in _answers) {
      c.dispose();
    }
    super.dispose();
  }

  void _clearAnswers() {
    for (final c in _answers) {
      c.dispose();
    }
    _answers.clear();
    _chosen.clear();
  }

  /// Reads [text] into a task and moves to the step it calls for.
  Future<void> _analyze(String text) async {
    final l10n = context.l10n;
    final trimmed = text.trim();
    if (trimmed.isEmpty || _busy) return;
    if (trimmed.length > kDescribeTaskMaxChars) {
      setState(() => _error = l10n.newProjectTooLong(kDescribeTaskMaxChars));
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final draft = await ref.read(voiceClientProvider).extractTask(trimmed);
      if (!mounted) return;
      setState(() {
        _draft = draft;
        _sourceText = trimmed;
        _clearAnswers();
        if (draft.isReady) {
          _enterConfirm(draft.suggestedGoal!, draft.suggestedPriority);
        } else if (draft.questions.isEmpty) {
          // Needs clarification but names nothing to ask (an older or odd answer): the person's own
          // words are all there is, so offer them as written.
          _enterConfirm(trimmed, draft.suggestedPriority);
        } else {
          for (var i = 0; i < draft.questions.length; i++) {
            _answers.add(TextEditingController());
          }
          _step = _Step.clarify;
        }
      });
    } catch (error) {
      if (mounted) setState(() => _error = AuraFailure.from(error).message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _enterConfirm(String goal, String? priority) {
    _goal = goal.length > kMaxAgentGoalChars ? goal.substring(0, kMaxAgentGoalChars) : goal;
    _priority = priority;
    _step = _Step.confirm;
    final signature = '$_priority\n$_goal';
    if (_requestKeyFor != signature) {
      _requestKey = null;
      _requestKeyFor = signature;
    }
  }

  /// What the person answered to question [i]: their typed answer, else the option they chose.
  String? _answerOf(int i) {
    final typed = _answers[i].text.trim();
    if (typed.isNotEmpty) return typed;
    return _chosen[i];
  }

  bool _chosenIsOption(int i) => _answers[i].text.trim().isEmpty && _chosen[i] != null;

  /// The sentence that adds the answer to question [i] to the request, in words the server's reader
  /// recognises (a deliverable is "Deliver it as a pull request.", a repository is its own name).
  String? _sentenceFor(int i) {
    final q = _draft!.questions[i];
    final answer = _answerOf(i);
    if (answer == null) return null;
    if (q.field == 'deliverable') {
      final phrase = _deliverablePhrases[answer];
      return phrase != null && _chosenIsOption(i) ? 'Deliver it as $phrase.' : 'I want $answer.';
    }
    return answer;
  }

  /// The task text when the person goes ahead without every question settled: their words, then each
  /// answer, with the repository and the deliverable labelled as the server labels them.
  String _writtenGoal() {
    final lines = [_sourceText];
    for (var i = 0; i < _draft!.questions.length; i++) {
      final answer = _answerOf(i);
      if (answer == null) continue;
      final q = _draft!.questions[i];
      lines.add(switch (q.field) {
        'repository' => 'Repository: $answer',
        'deliverable' => 'Deliverable: ${_chosenIsOption(i) ? (_deliverablePhrases[answer] ?? answer) : answer}',
        _ => answer,
      });
    }
    return lines.join('\n');
  }

  Future<void> _recheck() async {
    final lines = [_sourceText];
    for (var i = 0; i < _draft!.questions.length; i++) {
      final sentence = _sentenceFor(i);
      if (sentence != null) lines.add(sentence);
    }
    if (lines.length == 1) {
      setState(() => _error = context.l10n.voiceTaskAnswerNeeded);
      return;
    }
    await _analyze(lines.join('\n'));
  }

  void _useAsWritten() {
    setState(() {
      _error = null;
      _enterConfirm(_writtenGoal(), _validPriority(_draft?.priority));
    });
  }

  static String? _validPriority(String? value) => const {'high', 'normal', 'low'}.contains(value) ? value : null;

  Future<void> _send() async {
    if (_busy) return;
    // The analyst's planning is Engineer work and needs the same consent as a new project.
    if (!await ensureEngineerConsent(context, ref) || !mounted) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    final l10n = context.l10n;
    final key = _requestKey ??= newIdempotencyKey();
    try {
      final accepted = await ref.read(agentTaskRepositoryProvider).submit(
            goal: _goal,
            clientRequestId: key,
            persona: 'analyst',
            priority: _priority,
          );
      ref.invalidate(agentTasksProvider);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(l10n.newProjectSubmitted)));
      // In this page's place, so Back leads to where the build was started from.
      context.pushReplacement('/engineer-tasks/${accepted.task.id}');
    } catch (error) {
      if (!mounted) return;
      // A refusal the server will give again for this text frees the key; a failure that may have
      // been accepted (no answer, 5xx, busy) keeps it, so the next tap cannot send a second task.
      if (error is AuraApiError && _refusedForGood(error)) _requestKey = null;
      setState(() => _error = AuraFailure.from(error).message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  static bool _refusedForGood(AuraApiError e) {
    final code = e.statusCode;
    if (code == null || code >= 500 || code < 400) return false;
    if (code == 429 || code == 401 || code == 408) return false;
    if (code == 409 && e.error == 'idempotency_in_progress') return false;
    return true;
  }

  String _optionLabel(AppLocalizations l10n, String code) => switch (code) {
        'pull_request' => l10n.voiceTaskOptionPullRequest,
        'summary' => l10n.voiceTaskOptionSummary,
        'report' => l10n.voiceTaskOptionReport,
        'document' => l10n.voiceTaskOptionDocument,
        'answer' => l10n.voiceTaskOptionAnswer,
        _ => code,
      };

  String _priorityLabel(AppLocalizations l10n, String priority) => switch (priority) {
        'high' => l10n.voiceTaskPriorityHigh,
        'low' => l10n.voiceTaskPriorityLow,
        _ => l10n.voiceTaskPriorityNormal,
      };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.voiceTaskTitle)),
      body: ListView(
        key: const ValueKey('describe-task-list'),
        padding: const EdgeInsets.all(AuraSpacing.md),
        children: [
          ...switch (_step) {
            _Step.input => _inputStep(context),
            _Step.clarify => _clarifyStep(context),
            _Step.confirm => _confirmStep(context),
          },
          if (_error != null)
            Padding(
              padding: const EdgeInsets.only(top: AuraSpacing.md),
              child: Text(_error!, key: const ValueKey('describe-task-error'), style: TextStyle(color: palette.danger)),
            ),
        ],
      ),
    );
  }

  List<Widget> _inputStep(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final over = _input.text.length > kDescribeTaskMaxChars;
    return [
      Text(l10n.voiceTaskIntro, style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
      const SizedBox(height: AuraSpacing.md),
      AuraTextField(
        key: const ValueKey('describe-task-input'),
        controller: _input,
        hintText: l10n.voiceTaskHint,
        maxLines: 8,
        onChanged: (_) => setState(() {}),
      ),
      const SizedBox(height: AuraSpacing.xs),
      Row(
        children: [
          // Only where a voice note can be recorded; the web has the field alone.
          if (voiceNoteAvailable(isWeb: widget.isWeb))
            VoiceRecorderButton(
              key: const ValueKey('describe-task-mic'),
              enabled: !_busy,
              onTranscribed: (text) => setState(() {
                final existing = _input.text;
                _input.text = existing.isEmpty ? text : '$existing $text';
                _input.selection = TextSelection.collapsed(offset: _input.text.length);
              }),
            ),
          const Spacer(),
          Text(
            over
                ? l10n.newProjectTooLong(kDescribeTaskMaxChars)
                : l10n.newProjectCounter(_input.text.length, kDescribeTaskMaxChars),
            key: const ValueKey('describe-task-counter'),
            style: Theme.of(context).textTheme.labelSmall?.copyWith(color: over ? palette.danger : palette.textSecondary),
          ),
        ],
      ),
      const SizedBox(height: AuraSpacing.md),
      AuraButton(
        key: const ValueKey('describe-task-check'),
        label: l10n.voiceTaskCheck,
        icon: Icons.fact_check_outlined,
        expand: true,
        loading: _busy,
        onPressed: _input.text.trim().isEmpty || over ? null : () => _analyze(_input.text),
      ),
    ];
  }

  List<Widget> _clarifyStep(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final draft = _draft!;
    return [
      AuraSectionHeader(title: l10n.voiceTaskQuestionsTitle),
      const SizedBox(height: AuraSpacing.sm),
      for (var i = 0; i < draft.questions.length; i++)
        Padding(
          padding: const EdgeInsets.only(bottom: AuraSpacing.md),
          child: Column(
            key: ValueKey('describe-task-question-$i'),
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                draft.questions[i].question,
                textDirection: directionOfText(draft.questions[i].question),
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(fontWeight: FontWeight.w600),
              ),
              if (draft.questions[i].options.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: AuraSpacing.xs),
                  child: Wrap(
                    spacing: AuraSpacing.sm,
                    children: [
                      for (final option in draft.questions[i].options)
                        ChoiceChip(
                          key: ValueKey('describe-task-option-$i-$option'),
                          label: Text(_optionLabel(l10n, option)),
                          selected: _chosen[i] == option && _answers[i].text.trim().isEmpty,
                          onSelected: (on) => setState(() {
                            if (on) {
                              _chosen[i] = option;
                              _answers[i].clear();
                            } else {
                              _chosen.remove(i);
                            }
                          }),
                        ),
                    ],
                  ),
                ),
              const SizedBox(height: AuraSpacing.xs),
              AuraTextField(
                key: ValueKey('describe-task-answer-$i'),
                controller: _answers[i],
                hintText: l10n.voiceTaskAnswerHint,
                onChanged: (_) => setState(() {}),
              ),
            ],
          ),
        ),
      AuraButton(
        key: const ValueKey('describe-task-recheck'),
        label: l10n.voiceTaskCheckAgain,
        icon: Icons.fact_check_outlined,
        expand: true,
        loading: _busy,
        onPressed: _recheck,
      ),
      const SizedBox(height: AuraSpacing.sm),
      AuraButton(
        key: const ValueKey('describe-task-as-written'),
        label: l10n.voiceTaskUseAsWritten,
        variant: AuraButtonVariant.secondary,
        expand: true,
        onPressed: _busy ? null : _useAsWritten,
      ),
      Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.xs),
        child: Text(l10n.voiceTaskUseAsWrittenNote,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
      ),
      const SizedBox(height: AuraSpacing.sm),
      TextButton(
        key: const ValueKey('describe-task-back'),
        onPressed: _busy ? null : () => setState(() => _backToInput()),
        child: Text(l10n.voiceTaskEdit),
      ),
    ];
  }

  void _backToInput() {
    _error = null;
    _input.text = _sourceText;
    _step = _Step.input;
  }

  List<Widget> _confirmStep(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return [
      AuraSectionHeader(title: l10n.voiceTaskConfirmTitle),
      const SizedBox(height: AuraSpacing.sm),
      AuraCard(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.voiceTaskTaskLabel,
                style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary)),
            const SizedBox(height: 2),
            SelectableText(_goal, key: const ValueKey('describe-task-goal'), textDirection: directionOfText(_goal)),
            if (_priority != null) ...[
              const SizedBox(height: AuraSpacing.sm),
              Text(l10n.voiceTaskPriorityLabel,
                  style: Theme.of(context).textTheme.labelMedium?.copyWith(color: palette.textSecondary)),
              const SizedBox(height: 2),
              Text(_priorityLabel(l10n, _priority!), key: const ValueKey('describe-task-priority')),
            ],
          ],
        ),
      ),
      Padding(
        padding: const EdgeInsets.only(top: AuraSpacing.sm),
        child: Text(l10n.voiceTaskPlanNote,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary)),
      ),
      const SizedBox(height: AuraSpacing.md),
      AuraButton(
        key: const ValueKey('describe-task-send'),
        label: l10n.voiceTaskSend,
        icon: Icons.send_outlined,
        expand: true,
        loading: _busy,
        onPressed: _send,
      ),
      const SizedBox(height: AuraSpacing.sm),
      TextButton(
        key: const ValueKey('describe-task-edit'),
        onPressed: _busy ? null : () => setState(() => _backToInput()),
        child: Text(l10n.voiceTaskEdit),
      ),
    ];
  }
}
