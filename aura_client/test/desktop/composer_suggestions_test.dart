import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/agent/composer_suggestions.dart';
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('triggerAt', () {
    test('/ opens only at the start of the message', () {
      expect(triggerAt('/fi', 3)?.kind, SuggestionKind.action);
      expect(triggerAt('/fi', 3)?.query, 'fi');
      expect(triggerAt('see src/main', 12), isNull);
      expect(triggerAt('fix /fi', 7), isNull);
      expect(triggerAt('/a/b', 4), isNull);
    });

    test('@ opens at any word start and reports where', () {
      final t = triggerAt('look at @pro', 12)!;
      expect(t.kind, SuggestionKind.mention);
      expect(t.query, 'pro');
      expect(t.start, 8);
      expect(triggerAt('mail a@b', 8), isNull); // `a@b` is one word that does not start with @
      expect(triggerAt('plain', 5), isNull);
      expect(triggerAt('', 0), isNull);
    });
  });

  test('matching filters by prefix', () {
    expect(matchingActions('').length, ChatAction.values.length);
    expect(matchingActions('ex'), [ChatAction.explain]);
    expect(matchingActions('n'), [ChatAction.newChat]);
    expect(matchingMentions('c'), [ChatMention.changes]);
    expect(matchingMentions('zz'), isEmpty);
  });

  test('applySuggestion replaces the trigger and keeps the rest', () {
    final t = triggerAt('look @pro', 9)!;
    final (text, cursor) = applySuggestion('look @pro', 9, t, '@problems ');
    expect(text, 'look @problems ');
    expect(cursor, text.length);
  });

  test('expandMentions inlines problems and changes, and says so when empty', () {
    const d = Diagnostic(
      range: EditorRange(startLine: 4, startColumn: 1, endLine: 4, endColumn: 2),
      severity: DiagnosticSeverity.error,
      message: 'boom',
    );
    final out = expandMentions(
      'fix @problems then check @changes',
      problems: {'lib/a.dart': [d]},
      changes: const [
        GitFileChange(path: 'lib/a.dart', indexStatus: ' ', worktreeStatus: 'M', staged: false),
      ],
    );
    expect(out, contains('lib/a.dart:4: error: boom'));
    expect(out, contains(' M lib/a.dart'));
    expect(out, isNot(contains('@problems')));
    final empty = expandMentions('@problems @changes', problems: {}, changes: const []);
    expect(empty, contains('(no problems reported)'));
    expect(empty, contains('(no uncommitted changes)'));
    // Not whole-word matches stay as typed.
    expect(expandMentions('@problemsX me@changes', problems: {}, changes: const []), '@problemsX me@changes');
  });

  testWidgets('typing / lists actions; picking one edits the text; /new calls back', (tester) async {
    final c = TextEditingController();
    addTearDown(c.dispose);
    ChatAction? called;
    await tester.pumpWidget(MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: ComposerSuggestions(controller: c, onAction: (a) => called = a)),
    ));
    expect(find.byType(ListTile), findsNothing);

    c.value = const TextEditingValue(text: '/', selection: TextSelection.collapsed(offset: 1));
    await tester.pump();
    expect(find.byType(ListTile), findsNWidgets(ChatAction.values.length));

    c.value = const TextEditingValue(text: '/fi', selection: TextSelection.collapsed(offset: 3));
    await tester.pump();
    await tester.tap(find.byKey(const Key('chat-action-fix')));
    await tester.pump();
    expect(c.text, 'Fix ');

    c.value = const TextEditingValue(text: '/n', selection: TextSelection.collapsed(offset: 2));
    await tester.pump();
    await tester.tap(find.byKey(const Key('chat-action-new')));
    await tester.pump();
    expect(called, ChatAction.newChat);
    expect(c.text, '');
  });

  testWidgets('@ lists mentions; unbuilt ones cannot be picked', (tester) async {
    final c = TextEditingController();
    addTearDown(c.dispose);
    await tester.pumpWidget(MaterialApp(
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: ComposerSuggestions(controller: c, onAction: (_) {})),
    ));
    c.value = const TextEditingValue(text: '@', selection: TextSelection.collapsed(offset: 1));
    await tester.pump();
    await tester.tap(find.byKey(const Key('chat-mention-file')), warnIfMissed: false);
    await tester.pump();
    expect(c.text, '@', reason: 'file is not built yet');
    await tester.tap(find.byKey(const Key('chat-mention-problems')));
    await tester.pump();
    expect(c.text, '@problems ');
  });
}
