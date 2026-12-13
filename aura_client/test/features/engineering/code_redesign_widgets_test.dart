// The Code screens' navy redesign: the shared pieces the session pages draw (a tool row, the
// approval card's Code look, a command and its output as one block), in English and Arabic.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/engineering/presentation/engineer_tool_row.dart';
import 'package:aura_client/features/engineering/presentation/output_blocks_view.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));
final AppLocalizations _ar = lookupAppLocalizations(const Locale('ar'));

Future<void> _pump(WidgetTester tester, Widget child, {String locale = 'en', double width = 400}) async {
  tester.view
    ..physicalSize = Size(width, 900)
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(ProviderScope(
    child: MaterialApp(
      locale: Locale(locale),
      theme: AuraThemeV2.dark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    ),
  ));
  await tester.pumpAndSettle();
}

void main() {
  group('EngineerToolRow', () {
    testWidgets('shows the verb, the file name and +A −R in success and danger', (tester) async {
      await _pump(
        tester,
        const EngineerToolRow(kind: EngineerToolKind.edited, path: 'src/routes/items.js', added: 12, removed: 3),
      );
      final palette = AuraPalette.of(tester.element(find.byType(EngineerToolRow)));
      expect(find.text(_en.codeToolEdited), findsOneWidget);
      expect(find.text('items.js'), findsOneWidget, reason: 'the last segment of the path');
      final added = tester.widget<Text>(find.byKey(const Key('engineer-tool-added')));
      final removed = tester.widget<Text>(find.byKey(const Key('engineer-tool-removed')));
      expect(added.data, '+12');
      expect(removed.data, '−3');
      expect(added.style?.color, palette.success);
      expect(removed.style?.color, palette.danger);
    });

    testWidgets('an unknown count is not shown as zero', (tester) async {
      await _pump(tester, const EngineerToolRow(kind: EngineerToolKind.read, path: 'a.py'));
      expect(find.byKey(const Key('engineer-tool-added')), findsNothing);
      expect(find.byKey(const Key('engineer-tool-removed')), findsNothing);
    });

    testWidgets('a tap opens the file view where there is one', (tester) async {
      var taps = 0;
      await _pump(
        tester,
        EngineerToolRow(kind: EngineerToolKind.created, path: 'b.dart', added: 4, onTap: () => taps++),
      );
      await tester.tap(find.byType(EngineerToolRow));
      expect(taps, 1);
    });

    test('a tool call maps to its verb and file', () {
      final row = EngineerToolRow.fromToolCall(
        const {'name': 'edit_file', 'arguments': {'path': 'lib/x.dart'}, 'added': 2, 'removed': 1},
        label: 'Tool',
      );
      expect(row.kind, EngineerToolKind.edited);
      expect(row.path, 'lib/x.dart');
      expect((row.added, row.removed), (2, 1));
    });
  });

  group('approval card, Code look', () {
    const call = PendingToolCall(
      callId: 'step_s1', tool: 'run_command', arguments: {'command': 'npm install zod'}, turnId: 't1',
      approvalId: 'a1',
    );

    testWidgets('an overline, the command in a sentence, and Approve and Deny', (tester) async {
      await _pump(
        tester,
        const EngineerConfirmationCard(
          turnId: 't1', calls: [call], approveDeny: true, runsOn: RunsOnComputer('/home/me/shop'),
        ),
      );
      final palette = AuraPalette.of(tester.element(find.byKey(const Key('approval-card'))));
      final overline = tester.widget<Text>(find.byKey(const Key('approval-overline')));
      expect(overline.data, _en.codeNeedsApproval.toUpperCase());
      expect(overline.style?.color, palette.warning);
      expect(tester.widget<Text>(find.byKey(const Key('approval-command'))).data, 'npm install zod');
      expect(find.text(_en.engineerApprove), findsOneWidget);
      expect(find.text(_en.engineerDeny), findsOneWidget);
    });

    testWidgets('in Arabic the card reads right to left and the command stays left to right', (tester) async {
      await _pump(
        tester,
        const EngineerConfirmationCard(turnId: 't1', calls: [call], approveDeny: true),
        locale: 'ar',
        width: 320,
      );
      expect(tester.takeException(), isNull);
      expect(find.text(_ar.codeNeedsApproval), findsOneWidget);
      expect(Directionality.of(tester.element(find.byKey(const Key('approval-overline')))), TextDirection.rtl);
      expect(Directionality.of(tester.element(find.byKey(const Key('approval-command')))), TextDirection.ltr);
      expect(find.text(_ar.engineerApprove), findsOneWidget);
      expect(find.text(_ar.engineerDeny), findsOneWidget);
    });
  });

  group('CommandOutputBlock', () {
    testWidgets('exit 0 says Passed in the success colour, over the output', (tester) async {
      await _pump(tester, const CommandOutputBlock(command: 'npm test', exitCode: 0, output: '12 passing'));
      final palette = AuraPalette.of(tester.element(find.byKey(const Key('command-block'))));
      final exit = tester.widget<Text>(find.byKey(const Key('block-exit')));
      expect(exit.data, _en.engineerBlockPassed);
      expect(exit.style?.color, palette.success);
      expect(tester.widget<Text>(find.byKey(const Key('block-command'))).data, 'npm test');
      expect(find.textContaining('12 passing'), findsOneWidget);
      expect(find.byKey(const Key('command-block')), findsOneWidget, reason: 'one bordered box');
    });

    testWidgets('a non-zero exit says Failed with its code in the danger colour', (tester) async {
      await _pump(tester, const CommandOutputBlock(command: 'npm test', exitCode: 2, output: '1 failing'));
      final palette = AuraPalette.of(tester.element(find.byKey(const Key('command-block'))));
      final exit = tester.widget<Text>(find.byKey(const Key('block-exit')));
      expect(exit.data, _en.engineerBlockExitCode(2));
      expect(exit.style?.color, palette.danger);
    });

    testWidgets('still running shows no result', (tester) async {
      await _pump(tester, const CommandOutputBlock(command: 'npm test'));
      expect(find.byKey(const Key('block-exit')), findsNothing);
    });
  });
}
