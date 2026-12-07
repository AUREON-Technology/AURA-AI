import 'package:aura_client/features/engineering/data/engineer_run_repository.dart';
import 'package:aura_client/features/engineering/presentation/output_blocks_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

void main() {
  test('blocks parse; an unknown type or a non-map is skipped', () {
    final blocks = OutputBlock.parseAll([
      {'type': 'command', 'command': 'pytest -q', 'exit_code': 1, 'stdout': 'x', 'stderr': 'e', 'truncated': true},
      {'type': 'test', 'command': 'pytest', 'exit_code': 1, 'passed': 41, 'failed': 2, 'summary': '2 failed, 41 passed'},
      {'type': 'diff', 'path': 'a.py', 'added': 1, 'removed': 0, 'diff': '+x'},
      {'type': 'hologram'},
      'junk',
    ]);
    expect(blocks.map((b) => b.runtimeType.toString()), ['CommandBlock', 'TestBlock', 'DiffBlock']);
    expect(OutputBlock.parseAll(null), isEmpty);
    final run = EngineerRun.fromJson({'id': 'r', 'blocks': [{'type': 'diff', 'path': 'a'}]});
    expect(run.blocks, hasLength(1));
  });

  Future<void> pump(WidgetTester t, List<OutputBlock> blocks) => t.pumpWidget(MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: OutputBlocksView(blocks: blocks))),
      ));

  testWidgets('a failed command says its exit code in words and notes a cut', (t) async {
    await pump(t, const [CommandBlock(command: 'pytest -q', exitCode: 1, stdout: 'boom', stderr: '', truncated: true)]);
    expect(find.text(_en.engineerBlockExitCode(1)), findsOneWidget);
    expect(find.text('pytest -q'), findsOneWidget);
    expect(find.byKey(const Key('block-cut')), findsOneWidget);
  });

  testWidgets('a passing command says passed', (t) async {
    await pump(t, const [CommandBlock(command: 'ls', exitCode: 0, stdout: '', stderr: '', truncated: false)]);
    expect(find.text(_en.engineerBlockPassed), findsOneWidget);
    expect(find.byKey(const Key('block-cut')), findsNothing);
  });

  testWidgets('test blocks say passed or failed in words with the summary', (t) async {
    await pump(t, const [TestBlock(command: 'x', exitCode: 1, passed: 41, failed: 2, summary: '2 failed, 41 passed')]);
    expect(find.text(_en.engineerBlockTestsFailed), findsOneWidget);
    expect(find.text('2 failed, 41 passed'), findsOneWidget);
    await pump(t, const [TestBlock(command: 'x', exitCode: 0, passed: 3, failed: 0, summary: '3 passed')]);
    expect(find.text(_en.engineerBlockTestsPassed), findsOneWidget);
  });

  testWidgets('a diff block shows its path, counts and lines', (t) async {
    await pump(t, const [DiffBlock(path: 'src/a.py', added: 2, removed: 1, diff: '-old\n+new\n')]);
    expect(find.textContaining('src/a.py'), findsOneWidget);
    expect(find.textContaining('+2 −1'), findsOneWidget);
    expect(find.textContaining('+new'), findsOneWidget);
  });
}
