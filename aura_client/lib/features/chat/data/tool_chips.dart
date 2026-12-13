import 'turn_meta.dart';

/// What became of one tool call (UX-TL-01). [notFinished] is the client's own: the server said
/// `running` and the reply stopped before any result arrived.
enum ToolCallState { running, notFinished, done, failed, refused, awaitingApproval }

const _outcomeRunning = 'running';
const _outcomeAwaiting = 'awaiting_approval';

/// Applies one `step` frame to [calls], the entries stored in a reply's `toolCallsJson`, and says
/// whether it changed anything.
///
/// A chip exists only for a call the execution engine dispatched or held (ADR-006): the model's
/// `tool_calls` frames are intent and never come here. Each dispatch is its own entry. A retry
/// sends `running` again after its failure, and a replan may give a new step the id of a failed
/// one, so a `running` frame never overwrites a finished call.
///
/// The entry keeps `name`, `settled` and `arguments`, which older app versions read from a
/// synced message.
bool applyStepToToolCalls(List<Map<String, dynamic>> calls, TurnStep step) {
  final id = step.stepId;
  final tool = step.tool;
  final latest = id == null ? -1 : calls.lastIndexWhere((c) => c['id'] == id);

  if (tool == null) {
    // The server ends a step that could not start, or raised, with a frame that no longer names
    // its tool. It only ever closes a call already shown as running.
    if (latest < 0 || calls[latest]['outcome'] != _outcomeRunning) return false;
    if (step.status == 'failed') {
      calls[latest] = {...calls[latest], 'outcome': 'failed', 'settled': true};
      return true;
    }
    if (step.status == 'skipped') {
      calls.removeAt(latest);
      return true;
    }
    return false;
  }

  final outcome = step.outcome ?? _outcomeRunning;
  final sameTool = latest >= 0 && calls[latest]['name'] == tool;
  final replace = sameTool && (outcome != _outcomeRunning || calls[latest]['outcome'] == _outcomeRunning);
  final arguments = {'path': ?step.path, 'command': ?step.command};
  final entry = <String, dynamic>{
    if (replace) ...calls[latest],
    'id': ?id,
    'name': tool,
    'outcome': outcome,
    'settled': outcome != _outcomeRunning,
    'error_kind': ?step.errorKind,
    if (arguments.isNotEmpty) 'arguments': arguments,
    'added': ?step.added,
    'removed': ?step.removed,
  };
  if (replace) {
    calls[latest] = entry;
  } else {
    calls.add(entry);
  }
  return true;
}

/// Takes "Awaiting approval" off the chips of held calls the person has answered: one chip per
/// name in [answeredTools]. The reply that runs them reports their real outcome, so the old chip
/// goes back to naming the tool and nothing else.
bool withdrawAwaiting(List<Map<String, dynamic>> calls, Iterable<String> answeredTools) {
  var changed = false;
  for (final tool in answeredTools) {
    final index = calls.indexWhere((c) => c['name'] == tool && c['outcome'] == _outcomeAwaiting);
    if (index < 0) continue;
    calls[index] = {...calls[index]}..remove('outcome');
    changed = true;
  }
  return changed;
}

/// The state [call] is shown in, or null for an entry with no outcome (stored before this, or an
/// approval already answered) and for an outcome this app does not know. [live] is whether the
/// reply is still streaming: only then is anything running.
ToolCallState? toolCallState(Map<String, dynamic> call, {required bool live}) => switch (call['outcome']) {
      _outcomeRunning => live ? ToolCallState.running : ToolCallState.notFinished,
      'done' => ToolCallState.done,
      'failed' => ToolCallState.failed,
      'refused' => ToolCallState.refused,
      _outcomeAwaiting => ToolCallState.awaitingApproval,
      _ => null,
    };
