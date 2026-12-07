import 'package:flutter_riverpod/flutter_riverpod.dart';

/// What a person has typed or chosen on an Engineer page that is not saved anywhere yet.
///
/// On the web the page sits beside its list on a wide window and fills the screen on a narrow
/// one, and a resize or a zoom moves it between the two layouts. A page's own state would be
/// disposed by that move, taking an unsent message and a folder choice with it. These providers
/// outlive the page (they are not auto-disposed), so the page that comes back reads them again.
class EngineerSessionDraft {
  const EngineerSessionDraft({this.text = '', this.picked = false, this.pickedPath});

  /// The unsent message in the composer.
  final String text;

  /// Whether a folder, or "no folder", was chosen on the page for this session.
  final bool picked;
  final String? pickedPath;

  EngineerSessionDraft copyWith({String? text, bool? picked, String? pickedPath, bool clearPath = false}) =>
      EngineerSessionDraft(
        text: text ?? this.text,
        picked: picked ?? this.picked,
        pickedPath: clearPath ? null : (pickedPath ?? this.pickedPath),
      );
}

class EngineerSessionDraftNotifier extends Notifier<EngineerSessionDraft> {
  EngineerSessionDraftNotifier(this.sessionId);

  final String sessionId;

  @override
  EngineerSessionDraft build() => const EngineerSessionDraft();

  void setText(String text) {
    if (text == state.text) return;
    state = state.copyWith(text: text);
  }

  void setFolder(String? path) => state = state.copyWith(picked: true, pickedPath: path, clearPath: path == null);

  void clearText() => setText('');
}

final engineerSessionDraftProvider =
    NotifierProvider.family<EngineerSessionDraftNotifier, EngineerSessionDraft, String>(EngineerSessionDraftNotifier.new);

/// The feedback a person is writing on a plan, per task.
class AgentTaskFeedbackDraft {
  const AgentTaskFeedbackDraft({this.text = '', this.open = false});

  final String text;

  /// Whether the feedback box is open.
  final bool open;
}

class AgentTaskFeedbackDraftNotifier extends Notifier<AgentTaskFeedbackDraft> {
  AgentTaskFeedbackDraftNotifier(this.taskId);

  final String taskId;

  @override
  AgentTaskFeedbackDraft build() => const AgentTaskFeedbackDraft();

  void save({String? text, bool? open}) =>
      state = AgentTaskFeedbackDraft(text: text ?? state.text, open: open ?? state.open);
}

final agentTaskFeedbackDraftProvider =
    NotifierProvider.family<AgentTaskFeedbackDraftNotifier, AgentTaskFeedbackDraft, String>(
        AgentTaskFeedbackDraftNotifier.new);
