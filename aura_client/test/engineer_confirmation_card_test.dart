import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/github_branch_summary.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_diff_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_file_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/sandbox_terminal_view.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';

class _SeededPending extends PendingConfirmation {
  _SeededPending(this._seed);
  final List<PendingToolCall> _seed;

  @override
  List<PendingToolCall> build() => _seed;
}

Future<void> _pump(WidgetTester tester, List<PendingToolCall> pending, {String? turnId}) async {
  await tester.pumpWidget(
    ProviderScope(
      overrides: [
        pendingConfirmationProvider.overrideWith(() => _SeededPending(pending)),
      ],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        home: Scaffold(body: EngineerConfirmationCard(turnId: turnId)),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

Future<void> _pumpWhere(WidgetTester tester, ApprovalRunsOn? runsOn) async {
  const call = PendingToolCall(
    callId: 'step_s1', tool: 'run_command', arguments: {'command': 'pytest -q'}, turnId: 't1',
  );
  await tester.pumpWidget(
    ProviderScope(
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        home: Scaffold(
          body: SingleChildScrollView(
            child: EngineerConfirmationCard(
              turnId: 't1', calls: const [call], approveDeny: true, runsOn: runsOn,
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

class _RejectingViewModel extends ChatViewModel {
  _RejectingViewModel(this.delivered);
  final bool delivered;
  final rejected = <PendingToolCall>[];

  @override
  Future<bool> rejectTools(List<PendingToolCall> calls) async {
    rejected.addAll(calls);
    return delivered;
  }
}

Future<_RejectingViewModel> _pumpDeny(WidgetTester tester, {required bool delivered}) async {
  final vm = _RejectingViewModel(delivered);
  const call = PendingToolCall(
    callId: 'step_s1', tool: 'run_command', arguments: {'command': 'rm -r build'}, turnId: 't1',
    approvalId: 'a1',
  );
  await tester.pumpWidget(ProviderScope(
    overrides: [chatViewModelProvider.overrideWith(() => vm)],
    child: MaterialApp(
      theme: AuraThemeV2.dark,
      home: Scaffold(
        body: SingleChildScrollView(
          child: EngineerConfirmationCard(turnId: 't1', calls: const [call], approveDeny: true),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  await tester.tap(find.text('Deny'));
  await tester.pumpAndSettle();
  return vm;
}

void main() {
  testWidgets('renders nothing when there are no pending calls', (tester) async {
    await _pump(tester, const []);
    expect(find.byType(EngineerConfirmationCard), findsOneWidget);
    expect(find.text('Confirm action'), findsNothing);
  });

  testWidgets('write_file dispatches to SandboxFileView', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'write_file',
        arguments: {'path': 'main.py', 'content': 'print(1)'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.byType(SandboxFileView), findsOneWidget);
    expect(find.text('main.py'), findsOneWidget);
  });

  testWidgets('run_command dispatches to SandboxTerminalView', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'run_command',
        arguments: {'command': 'pytest -q'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.byType(SandboxTerminalView), findsOneWidget);
  });

  testWidgets('run_command is titled "Run a command": it may run on your computer, not only in a '
      'sandbox (WP8)', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'run_command',
        arguments: {'command': 'pytest -q'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.text(AppLocalizationsEn().chatConfirmRunCommand), findsOneWidget);
    expect(find.text('Run command in sandbox'), findsNothing);
  });

  testWidgets('edit_file dispatches to SandboxDiffView', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'edit_file',
        arguments: {'path': 'a.py', 'find': 'old', 'replace': 'new'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.byType(SandboxDiffView), findsOneWidget);
  });

  testWidgets('write_files shows every operation: its count, a written file and an edit as a diff', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'wf1',
        tool: 'write_files',
        arguments: {
          'operations': [
            {'path': 'src/new.py', 'content': 'print(1)\n'},
            {'path': 'src/old.py', 'find': 'a = 1', 'replace': 'a = 2'},
          ],
        },
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.text(AppLocalizationsEn().chatConfirmWriteFiles(2)), findsOneWidget);
    expect(find.text('Change 2 files'), findsOneWidget);
    expect(find.byType(SandboxFileView), findsOneWidget);
    expect(find.text('src/new.py'), findsWidgets);
    expect(find.text('src/old.py'), findsOneWidget);
    expect(find.byType(SandboxDiffView), findsOneWidget);
  });

  testWidgets('write_files with no readable operations still renders instead of throwing', (tester) async {
    await _pump(tester, [
      const PendingToolCall(callId: 'wf2', tool: 'write_files', arguments: {}, turnId: 't1'),
    ], turnId: 't1');
    expect(find.text('Change 0 files'), findsOneWidget);
  });

  testWidgets('git_commit with paths lists exactly the files it will commit', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'c1',
        tool: 'git_commit',
        arguments: {'message': 'fix parser', 'paths': ['src/parser.py', 'tests/test_parser.py']},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.text('fix parser'), findsOneWidget);
    expect(find.text('src/parser.py'), findsOneWidget);
    expect(find.text('tests/test_parser.py'), findsOneWidget);
  });

  testWidgets('github_create_branch dispatches to GithubBranchSummary', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'github_create_branch',
        arguments: {'branch': 'feature/x', 'from_ref': 'main'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.byType(GithubBranchSummary), findsOneWidget);
    expect(find.textContaining('main → feature/x'), findsOneWidget);
  });

  testWidgets('a commit with a real diffPreview renders SandboxDiffView, not CodePreview', (
    tester,
  ) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'github_commit_files',
        arguments: {
          'branch': 'main',
          'message': 'fix bug',
          'files': {'a.py': 'print(1)'},
        },
        diffPreview: '-print(0)\n+print(1)',
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.byType(SandboxDiffView), findsOneWidget);
  });

  testWidgets('only pending calls for the given turnId are shown', (tester) async {
    await _pump(tester, [
      const PendingToolCall(callId: 'step_a', tool: 'run_command', turnId: 't1'),
      const PendingToolCall(callId: 'step_b', tool: 'run_command', turnId: 't2'),
    ], turnId: 't1');
    // Only turn t1's call renders -- t2's must not leak into this message's card.
    expect(find.byType(SandboxTerminalView), findsOneWidget);
  });

  testWidgets('turnId null shows every pending call regardless of turn (live-voice mode)', (
    tester,
  ) async {
    await _pump(tester, [
      const PendingToolCall(callId: 'step_a', tool: 'run_command', turnId: 't1'),
      const PendingToolCall(callId: 'step_b', tool: 'run_command', turnId: 't2'),
    ]);
    expect(find.byType(SandboxTerminalView), findsNWidgets(2));
  });

  testWidgets('an unrecognized tool falls back to the generic summary', (tester) async {
    await _pump(tester, [
      const PendingToolCall(
        callId: 'step_s1',
        tool: 'some_future_tool',
        arguments: {'foo': 'bar'},
        turnId: 't1',
      ),
    ], turnId: 't1');
    expect(find.text('some_future_tool'), findsOneWidget);
    expect(find.textContaining('foo: bar'), findsOneWidget);
  });

  group('backend summary and risk chips (G.1)', () {
    testWidgets('a held call leads with its headline and chips and keeps the raw detail under Details',
        (tester) async {
      await _pump(tester, [
        const PendingToolCall(
          callId: 'c1',
          tool: 'run_command',
          arguments: {'command': 'pytest -q'},
          turnId: 't1',
          headline: 'Run: pytest -q',
          riskFlags: [RiskFlag(code: 'command', level: 'low', text: 'uses the network')],
        ),
      ], turnId: 't1');
      expect(find.byKey(const Key('confirmation_headline')), findsOneWidget);
      expect(find.text('Run: pytest -q'), findsOneWidget);
      expect(find.text(AppLocalizationsEn().chatRiskCommand), findsOneWidget);
      expect(find.text(AppLocalizationsEn().chatRiskAdvisory), findsOneWidget);
      // Collapsed: the raw terminal view is not built until "Details" is opened, and a tap opens it.
      expect(find.byType(SandboxTerminalView), findsNothing);
      await tester.tap(find.text(AppLocalizationsEn().chatConfirmDetails));
      await tester.pumpAndSettle();
      expect(find.byType(SandboxTerminalView), findsOneWidget);
    });

    testWidgets('a high-risk call opens its details at once, so it is never approved unseen', (tester) async {
      await _pump(tester, [
        const PendingToolCall(
          callId: 'c1',
          tool: 'run_command',
          arguments: {'command': 'rm -rf build'},
          turnId: 't1',
          headline: 'Run: rm -rf build',
          riskFlags: [
            RiskFlag(code: 'command', level: 'low', text: 'uses the network'),
            RiskFlag(code: 'command', level: 'high', text: 'deletes files recursively or by force'),
          ],
        ),
      ], turnId: 't1');
      expect(find.byType(SandboxTerminalView), findsOneWidget);
      expect(find.byType(Tooltip), findsWidgets);
    });

    // ENG-C06 (audit 2026-12-08): a risk level is never colour alone.
    testWidgets('a risk chip says its level in words and marks high risk with an icon', (tester) async {
      final semantics = tester.ensureSemantics();
      await _pump(tester, [
        const PendingToolCall(
          callId: 'c1',
          tool: 'run_command',
          arguments: {'command': 'rm -rf build'},
          turnId: 't1',
          headline: 'Run: rm -rf build',
          riskFlags: [
            RiskFlag(code: 'command', level: 'low', text: 'uses the network'),
            RiskFlag(code: 'command', level: 'high', text: 'deletes files recursively or by force'),
          ],
        ),
      ], turnId: 't1');
      expect(find.bySemanticsLabel('High risk: deletes files recursively or by force'), findsOneWidget);
      expect(find.bySemanticsLabel('Low risk: uses the network'), findsOneWidget);
      expect(find.byIcon(Icons.warning_amber_rounded), findsOneWidget);
      semantics.dispose();
    });

    testWidgets('an older backend (no headline) shows the raw card exactly as before', (tester) async {
      await _pump(tester, [
        const PendingToolCall(
          callId: 'c1',
          tool: 'run_command',
          arguments: {'command': 'pytest -q'},
          turnId: 't1',
        ),
      ], turnId: 't1');
      expect(find.byKey(const Key('confirmation_headline')), findsNothing);
      expect(find.byType(SandboxTerminalView), findsOneWidget);
    });

    testWidgets('confirming still works with the summary in front', (tester) async {
      var confirmed = false;
      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp(
            theme: AuraThemeV2.dark,
            home: Scaffold(
              body: EngineerConfirmationCard(
                calls: const [
                  PendingToolCall(
                    callId: 'c1',
                    tool: 'git_commit',
                    arguments: {'message': 'fix'},
                    headline: 'Commit: fix',
                  ),
                ],
                onConfirm: () => confirmed = true,
                onCancel: () {},
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.text(AppLocalizationsEn().commonConfirm));
      expect(confirmed, isTrue);
    });
  });

  test('PendingToolCall reads and writes the summary fields and survives an older frame', () {
    final call = PendingToolCall.fromJson({
      'call_id': 'c1',
      'tool': 'run_command',
      'arguments': {'command': 'ls'},
      'headline': 'Run: ls',
      'risk_flags': [
        {'code': 'command', 'level': 'medium', 'text': 'installs packages'},
        'junk',
      ],
    });
    expect(call.headline, 'Run: ls');
    expect(call.riskFlags.single.level, 'medium');
    final round = PendingToolCall.fromJson(call.toJson());
    expect(round.headline, 'Run: ls');
    expect(round.riskFlags.single.code, 'command');
    expect(call.copyWith(turnId: 't').riskFlags.length, 1);
    final old = PendingToolCall.fromJson({'call_id': 'c', 'tool': 'x'});
    expect(old.headline, isNull);
    expect(old.riskFlags, isEmpty);
  });

  // Audit 2026-12-08: a person approving a command must be told whose machine it touches.
  testWidgets('a held call on the computer says so, with its folder', (tester) async {
    await _pumpWhere(tester, const RunsOnComputer(r'C:\code\shop'));
    expect(find.byKey(const Key('approval-runs-on')), findsOneWidget);
    expect(find.text(r'Runs on your computer, in C:\code\shop'), findsOneWidget);
  });

  testWidgets('a held call on the server says it is not the computer', (tester) async {
    await _pumpWhere(tester, const RunsOnServer());
    expect(find.text("Runs on AURA's server, not on your computer"), findsOneWidget);
  });

  testWidgets('a card given no location says nothing about one', (tester) async {
    await _pumpWhere(tester, null);
    expect(find.byKey(const Key('approval-runs-on')), findsNothing);
  });

  testWidgets('a card left open past its expiry stops offering Approve without a rebuild from outside',
      (tester) async {
    const call = PendingToolCall(
      callId: 'step_s1', tool: 'run_command', arguments: {'command': 'pytest -q'}, turnId: 't1',
      approvalId: 'a1',
    );
    await tester.pumpWidget(ProviderScope(
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        home: Scaffold(
          body: SingleChildScrollView(
            child: EngineerConfirmationCard(
              turnId: 't1', calls: const [call], approveDeny: true,
              expiresAt: DateTime.now().add(const Duration(seconds: 2)),
            ),
          ),
        ),
      ),
    ));
    await tester.pump();
    expect(find.byKey(const Key('approval-blocked')), findsNothing);

    // Real time must pass for DateTime.now(); the card's own timer then rebuilds it.
    await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 2200)));
    await tester.pump(const Duration(seconds: 3));

    expect(find.byKey(const Key('approval-blocked')), findsOneWidget);
  });

  // ENG-C05 (audit 2026-12-08): a Deny that never reached the server used to look settled.
  testWidgets('a Deny the server did not take says the action is still approvable elsewhere',
      (tester) async {
    final vm = await _pumpDeny(tester, delivered: false);
    expect(vm.rejected, hasLength(1));
    expect(find.textContaining("Couldn't tell the server you said no"), findsOneWidget);
  });

  testWidgets('a Deny the server took shows no warning', (tester) async {
    await _pumpDeny(tester, delivered: true);
    expect(find.textContaining("Couldn't tell the server"), findsNothing);
  });
}
