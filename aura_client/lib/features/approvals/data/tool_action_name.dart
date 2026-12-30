/// What a held or past approval lets AURA do, in the person's words instead of the tool's name.
library;

import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

final _toolName = RegExp(r'^[a-z0-9]+(_[a-z0-9]+)*$');

/// `run_command` -> "Run a command". A tool this app has no words for is its name, title-cased.
/// Text that is not a tool's name (the server's own headline for a call) is returned as it is.
String toolActionName(AppLocalizations l10n, String tool) {
  if (!_toolName.hasMatch(tool)) return tool;
  final known = l10n.toolActionName(tool);
  return known == tool ? prettyToolName(tool) : known;
}

/// The held calls of one chat on one line. The same words several times are said once, with how
/// many: a chat that holds three commands reads "Run a command ×3".
String heldCallsLine(AppLocalizations l10n, List<String> calls) {
  final counts = <String, int>{};
  for (final call in calls) {
    counts.update(toolActionName(l10n, call), (n) => n + 1, ifAbsent: () => 1);
  }
  return [for (final e in counts.entries) e.value == 1 ? e.key : '${e.key} ×${e.value}'].join(', ');
}
