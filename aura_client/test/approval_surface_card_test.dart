// Approval-surface audit, card findings: C1 (a command is code: left-to-right under Arabic, and
// never clipped), C4 (no Approve/Deny while a plan revision is in flight) and C6 (a confirm-gated
// tool's arguments are shown in full, not ended with an ellipsis).
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_terminal_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';

Future<void> _pump(
  WidgetTester tester,
  List<PendingToolCall> calls, {
  Locale locale = const Locale('en'),
  double width = 360,
  List<Override> overrides = const [],
}) async {
  tester.view.physicalSize = Size(width, 900);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: EngineerConfirmationCard(turnId: 't1', calls: calls, approveDeny: true),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

PendingToolCall _call(String tool, Map<String, dynamic> arguments, {String? approvalId}) => PendingToolCall(
      callId: 'step_$tool',
      tool: tool,
      arguments: arguments,
      turnId: 't1',
      approvalId: approvalId,
    );

TextDirection _directionAbove(WidgetTester tester, Finder finder) {
  final nearest = find.ancestor(of: finder, matching: find.byType(Directionality)).first;
  return tester.widget<Directionality>(nearest).textDirection;
}

/// The Approve or Deny button, by its label.
AuraButton _button(WidgetTester tester, String label) =>
    tester.widgetList<AuraButton>(find.byType(AuraButton)).singleWhere((b) => b.label == label);

class _SlowRevision extends ChatViewModel {
  final release = Completer<PlanFeedbackOutcome>();

  @override
  Future<PlanFeedbackOutcome> revisePlan(List<PendingToolCall> calls, String feedback, {String? conversationId}) =>
      release.future;

  @override
  Future<bool> confirmTools(
    List<PendingToolCall> calls, {
    String? conversationId,
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
  }) async =>
      true;
}

void main() {
  final en = AppLocalizationsEn();

  group('C1: a command is left-to-right and fully visible', () {
    const command = './run.sh --force;';

    testWidgets('under Arabic the command still lays out left-to-right', (tester) async {
      await _pump(tester, [_call('run_command', {'command': command})], locale: const Locale('ar'));

      expect(find.text(command), findsOneWidget);
      expect(find.ancestor(of: find.text(command), matching: find.byType(LtrContent)), findsWidgets);
      expect(_directionAbove(tester, find.text(command)), TextDirection.ltr);
    });

    testWidgets('a long command wraps inside the card instead of running past its edge', (tester) async {
      final long = List.generate(40, (i) => 'step$i --flag=value$i').join(' ');
      await _pump(tester, [_call('run_command', {'command': long})], width: 320);

      final text = find.text(long);
      expect(text, findsOneWidget);
      final view = tester.getRect(find.byType(SandboxTerminalView));
      final rect = tester.getRect(text);
      expect(rect.right, lessThanOrEqualTo(view.right), reason: 'the tail must not sit clipped past the block');
      expect(rect.height, greaterThan(40), reason: 'it wraps onto several lines');
      expect(
        find.descendant(of: find.byType(SandboxTerminalView), matching: find.byType(SingleChildScrollView)),
        findsNothing,
        reason: 'nothing here scrolls sideways, so nothing is hidden',
      );
      expect(view.right, lessThanOrEqualTo(320), reason: 'sized to the card, not wider than the screen');
    });

    testWidgets('a transcript keeps scrolling sideways, sized to its block', (tester) async {
      await tester.pumpWidget(const MaterialApp(
        home: Scaffold(body: SizedBox(width: 200, child: SandboxTerminalView(body: 'a  b  c'))),
      ));
      expect(tester.getSize(find.byType(SandboxTerminalView)).width, 200);
      expect(find.byType(SingleChildScrollView), findsOneWidget);
    });

    testWidgets('branches and paths are left-to-right too', (tester) async {
      await _pump(
        tester,
        [
          _call('git_checkout_branch', {'branch': 'feature/x'}),
          _call('git_commit', {'message': 'm', 'paths': ['src/a.dart']}),
          _call('github_create_draft_pull_request', {'title': 't', 'branch': 'feat', 'base': 'main'}),
        ],
        locale: const Locale('ar'),
      );

      for (final text in ['feature/x', 'src/a.dart', 'feat → main']) {
        expect(_directionAbove(tester, find.text(text)), TextDirection.ltr, reason: text);
      }
    });
  });

  group('C4: no decision while a plan revision is in flight', () {
    testWidgets('Approve and Deny are off until the revision settles', (tester) async {
      final vm = _SlowRevision();
      await _pump(
        tester,
        [_call('run_command', {'command': 'migrate'}, approvalId: 'apr.1')],
        overrides: [chatViewModelProvider.overrideWith(() => vm)],
      );
      expect(_button(tester, en.engineerApprove).onPressed, isNotNull);
      expect(_button(tester, en.engineerDeny).onPressed, isNotNull);

      await tester.tap(find.text(en.chatPlanFeedbackAction));
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField), 'drop the second step');
      await tester.tap(find.text(en.chatPlanFeedbackSend));
      await tester.pump();

      expect(_button(tester, en.engineerApprove).onPressed, isNull);
      expect(_button(tester, en.engineerDeny).onPressed, isNull);

      vm.release.complete(const PlanFeedbackOutcome(PlanFeedbackStatus.failed));
      await tester.pumpAndSettle();

      expect(_button(tester, en.engineerApprove).onPressed, isNotNull);
      expect(_button(tester, en.engineerDeny).onPressed, isNotNull);
    });
  });

  group('C6: every argument of a gated call is shown in full', () {
    testWidgets('a long value is fully in the tree, selectable and bounded in height', (tester) async {
      final payload = List.generate(60, (i) => 'line $i of the payload').join('\n');
      await _pump(tester, [
        _call('some_mcp_tool', {'target': 'origin/main', 'payload': payload}),
      ]);

      expect(find.textContaining('line 59 of the payload', findRichText: true), findsOneWidget);
      expect(find.textContaining('target: origin/main'), findsOneWidget);
      expect(find.byType(SelectableText), findsNWidgets(2));
      // The long one scrolls inside a box rather than taking over the card.
      final box = tester.getSize(find.ancestor(of: find.byType(SelectableText).last, matching: find.byType(ConstrainedBox)).first);
      expect(box.height, lessThanOrEqualTo(140));
    });

    testWidgets('a nested value reads as indented JSON, not a Dart map dump', (tester) async {
      await _pump(tester, [
        _call('some_mcp_tool', {'options': {'force': true, 'refs': ['a', 'b']}}),
      ]);

      expect(find.textContaining('"force": true', findRichText: true), findsOneWidget);
    });
  });
}
