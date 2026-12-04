import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/features/chat/presentation/widgets/loop_notes_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';

void main() {
  final l10n = lookupAppLocalizations(const Locale('en'));

  test('each loop note becomes one sentence, in arrival order', () {
    final texts = LoopNotesRow.texts(l10n, [
      'context_pressure:83',
      'critic:plan:2',
      'stuck:repeated_call',
      'pause_timeout',
      'redirected',
    ]);
    expect(texts, [
      "The conversation filled 83% of the model's context.",
      'A self-check flagged 2 issue(s) during this run.',
      'AURA stopped because it was repeating itself.',
      'A paused step timed out while waiting for you.',
      'This run was redirected by your new instructions.',
    ]);
  });

  test('a clean self-check, an empty pressure note and an unknown slug show nothing', () {
    expect(LoopNotesRow.texts(l10n, ['critic:answer:0', 'context_pressure:0', 'mystery:1']), isEmpty);
  });

  test('the same note twice is shown once', () {
    expect(LoopNotesRow.texts(l10n, ['stuck:a', 'stuck:b']), hasLength(1));
  });

  testWidgets('the row renders its sentences and nothing for no displayable notes', (tester) async {
    await tester.pumpWidget(MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const Scaffold(body: LoopNotesRow(notes: ['stuck:loop'])),
    ));
    expect(find.text('AURA stopped because it was repeating itself.'), findsOneWidget);

    await tester.pumpWidget(MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const Scaffold(body: LoopNotesRow(notes: ['critic:plan:0'])),
    ));
    expect(find.byIcon(Icons.info_outline), findsNothing);
  });
}
