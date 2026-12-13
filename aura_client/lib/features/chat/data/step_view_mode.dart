/// How much of a reply's steps to show (UX-06): a one-line count, the list of steps, or every
/// step with its status, kind and time. Remembered on this device; Normal until the person picks.
library;

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

enum StepViewMode { summary, normal, detailed }

class StepViewModeChoice extends Notifier<StepViewMode> {
  static const key = 'chat.step_view_mode';

  /// Set once the person picks, so a slow read of the saved choice never overrides theirs.
  bool _chosen = false;

  @override
  StepViewMode build() {
    _load();
    return StepViewMode.normal;
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final saved = prefs.getString(key);
      final mode = StepViewMode.values.where((m) => m.name == saved).firstOrNull;
      if (mode != null && ref.mounted && !_chosen) state = mode;
    } on Object {
      // No preference store (a test without one, a locked-down browser): Normal for now.
    }
  }

  Future<void> choose(StepViewMode mode) async {
    _chosen = true;
    state = mode;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(key, mode.name);
    } on Object {
      // Still used for this session; only the remembering is lost.
    }
  }
}

final stepViewModeProvider = NotifierProvider<StepViewModeChoice, StepViewMode>(StepViewModeChoice.new);
