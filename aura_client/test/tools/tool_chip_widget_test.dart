// UX-TL-01 and UX-TL-05: each state of a tool call is told by icon and words, not colour alone,
// on the chat chips and on the Code screens' rows.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/tool_catalog_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/tool_call_chip.dart';
import 'package:aura_client/features/chat/presentation/widgets/tool_call_state.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

final _catalog = ToolCatalog.fromJson({
  'tools': [
    {'name': 'create_task', 'description': 'Add a task.', 'category': 'productivity', 'side_effecting': true},
    {'name': 'delete_task', 'description': 'Delete a task.', 'category': 'productivity', 'requires_confirmation': true},
  ],
});

Widget _wrap(Widget child, {Locale locale = const Locale('en'), bool reduceMotion = false}) => MaterialApp(
      theme: AuraThemeV2.light,
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      builder: (context, app) => MediaQuery(
        data: MediaQuery.of(context).copyWith(disableAnimations: reduceMotion),
        child: app!,
      ),
      home: Scaffold(body: child),
    );

Map<String, dynamic> _call(String outcome, {String name = 'create_task', String? errorKind}) =>
    {'id': 's1', 'name': name, 'outcome': outcome, 'settled': outcome != 'running', 'error_kind': ?errorKind};

/// What each state looks like: stored outcome, whether the reply is streaming, word, icon.
const _states = [
  ('running', true, 'Running', null),
  ('running', false, 'Not finished', Icons.remove_circle_outline),
  ('done', false, 'Done', Icons.check_circle_outline),
  ('failed', false, 'Failed', Icons.warning_amber_outlined),
  ('refused', false, 'Refused', Icons.block),
  ('awaiting_approval', false, 'Awaiting approval', Icons.verified_user_outlined),
];

const _pulse = Key('tool-chip-pulse');

void main() {
  group('chips', () {
    for (final (outcome, live, word, icon) in _states) {
      testWidgets('$word is shown, drawn and spoken', (tester) async {
        final semantics = tester.ensureSemantics();
        await tester.pumpWidget(_wrap(ToolCallChips(toolCalls: [_call(outcome)], live: live)));

        expect(find.text('Create Task · $word'), findsOneWidget);
        expect(find.bySemanticsLabel('Create Task, ${word.toLowerCase()}'), findsOneWidget);
        if (icon == null) {
          expect(find.byType(CircularProgressIndicator), findsOneWidget);
        } else {
          expect(find.byIcon(icon), findsOneWidget);
          expect(find.byType(CircularProgressIndicator), findsNothing);
        }
        semantics.dispose();
      });
    }

    testWidgets('only the call still running pulses', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(
        live: true,
        toolCalls: [
          _call('done'),
          {..._call('running', name: 'delete_task'), 'id': 's2'},
        ],
      )));
      expect(find.byKey(_pulse), findsOneWidget);
    });

    testWidgets('the pulse stops when that call reports its result', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(toolCalls: [_call('running')], live: true)));
      expect(find.byKey(_pulse), findsOneWidget);

      await tester.pumpWidget(_wrap(ToolCallChips(toolCalls: [_call('done')], live: true)));
      await tester.pumpAndSettle();
      expect(find.byKey(_pulse), findsNothing);
    });

    testWidgets('with reduced motion nothing moves, and it still says Running', (tester) async {
      await tester.pumpWidget(
          _wrap(ToolCallChips(toolCalls: [_call('running')], live: true), reduceMotion: true));
      await tester.pumpAndSettle();
      expect(find.text('Create Task · Running'), findsOneWidget);
      expect(find.byKey(_pulse), findsNothing);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      expect(find.byIcon(Icons.hourglass_empty), findsOneWidget);
    });

    testWidgets('an entry stored before outcomes is a neutral chip that does not pulse', (tester) async {
      await tester.pumpWidget(_wrap(const ToolCallChips(
        live: true,
        toolCalls: [
          {'name': 'create_task', 'arguments': {}, 'settled': false},
        ],
      )));
      await tester.pumpAndSettle();
      expect(find.text('Create Task'), findsOneWidget);
      expect(find.byKey(_pulse), findsNothing);
      expect(find.byType(CircularProgressIndicator), findsNothing);
    });

    testWidgets('a waiting call of an approval tool shows one shield, not two', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(
        catalog: _catalog,
        toolCalls: [_call('awaiting_approval', name: 'delete_task')],
      )));
      expect(find.byIcon(Icons.verified_user_outlined), findsOneWidget);
    });

    testWidgets('a policy refusal says why in the tooltip', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(
        catalog: _catalog,
        toolCalls: [_call('refused', errorKind: 'policy_denied')],
      )));
      final tooltip = tester.widget<Tooltip>(find.byType(Tooltip));
      expect(tooltip.message, 'Add a task.\nNot allowed for your account');
    });

    testWidgets('a daily limit says when it resets, in UTC and on this clock', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(
        toolCalls: [_call('refused', errorKind: 'daily_cap_reached')],
      )));
      final context = tester.element(find.byType(ToolCallChips));
      final local = MaterialLocalizations.of(context)
          .formatTimeOfDay(TimeOfDay.fromDateTime(nextUtcMidnight(DateTime.now()).toLocal()));
      final tooltip = tester.widget<Tooltip>(find.byType(Tooltip));
      expect(tooltip.message, 'Daily limit reached. Resets at 00:00 UTC ($local your time)');
    });

    testWidgets('a refusal of any other kind gives no made-up reason', (tester) async {
      await tester.pumpWidget(_wrap(ToolCallChips(
        toolCalls: [_call('refused', errorKind: 'validation_error')],
      )));
      expect(find.byType(Tooltip), findsNothing);
    });

    testWidgets('states are translated', (tester) async {
      final semantics = tester.ensureSemantics();
      await tester.pumpWidget(_wrap(ToolCallChips(toolCalls: [_call('failed')]), locale: const Locale('ar')));
      await tester.pumpAndSettle();
      expect(find.text('Create Task · فشلت'), findsOneWidget);
      expect(find.bySemanticsLabel('Create Task، فشلت'), findsOneWidget);
      semantics.dispose();
    });
  });

  test('the daily limit resets at the next UTC midnight', () {
    expect(nextUtcMidnight(DateTime.utc(2026, 12, 13, 9, 30)), DateTime.utc(2026, 12, 14));
    expect(nextUtcMidnight(DateTime.utc(2026, 12, 31, 23, 59)), DateTime.utc(2027));
    expect(nextUtcMidnight(DateTime.utc(2026, 12, 14)), DateTime.utc(2026, 12, 15));
  });

  group('Code rows', () {
    for (final (outcome, live, word, _) in _states) {
      testWidgets('$word is shown and spoken', (tester) async {
        final semantics = tester.ensureSemantics();
        await tester.pumpWidget(_wrap(
            ToolCallChips(toolCalls: [_call(outcome, name: 'run_command')], engineerRows: true, live: live)));

        expect(find.text(word), findsOneWidget);
        // Only a finished call is told in the past tense; anything else names the tool, so a
        // refused command never reads as one that ran.
        final action = outcome == 'done' ? AppLocalizationsEn().codeToolRan : 'Run Command';
        expect(find.text(action), findsOneWidget);
        expect(find.bySemanticsLabel('$action, ${word.toLowerCase()}'), findsOneWidget);
        semantics.dispose();
      });
    }

    testWidgets('an edit keeps its file and line counts beside the state', (tester) async {
      await tester.pumpWidget(_wrap(const ToolCallChips(
        engineerRows: true,
        toolCalls: [
          {
            'id': 's1',
            'name': 'edit_file',
            'outcome': 'done',
            'settled': true,
            'arguments': {'path': 'lib/a.dart'},
            'added': 3,
            'removed': 1,
          },
        ],
      )));
      expect(find.text('a.dart'), findsOneWidget);
      expect(find.text('+3'), findsOneWidget);
      expect(find.text('Done'), findsOneWidget);
    });

    testWidgets('an entry stored before outcomes reads as before, with no state', (tester) async {
      await tester.pumpWidget(_wrap(const ToolCallChips(
        engineerRows: true,
        toolCalls: [
          {'name': 'run_command', 'arguments': {}, 'settled': false},
        ],
      )));
      await tester.pumpAndSettle();
      expect(find.text(AppLocalizationsEn().codeToolRan), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
    });
  });
}
