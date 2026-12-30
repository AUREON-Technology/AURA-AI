import 'package:aura_client/features/approvals/data/tool_action_name.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/widgets.dart' show Locale;
import 'package:flutter_test/flutter_test.dart';

void main() {
  final en = lookupAppLocalizations(const Locale('en'));
  final ar = lookupAppLocalizations(const Locale('ar'));

  test('a tool is said in words, in both languages', () {
    expect(toolActionName(en, 'run_command'), 'Run a command');
    expect(toolActionName(en, 'github_create_draft_pull_request'), 'Open a draft pull request');
    expect(toolActionName(ar, 'run_command'), 'تشغيل أمر');
    expect(toolActionName(en, 'cancel_agent_task'), 'Cancel an agent’s task');
  });

  test('a tool without words is its name, title-cased; a headline stays as the server wrote it', () {
    expect(toolActionName(en, 'jira_create_issue'), 'Jira Create Issue');
    expect(toolActionName(en, 'Send the report to Sara'), 'Send the report to Sara');
    expect(toolActionName(en, 'npm test'), 'npm test');
  });

  test('the same action several times is said once, with how many', () {
    expect(heldCallsLine(en, ['run_command', 'git_commit', 'run_command']), 'Run a command ×2, Commit changes');
    expect(heldCallsLine(en, const []), '');
  });
}
