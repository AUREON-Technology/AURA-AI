// WP-06 (UI-011, FR-003): the Engineer approval card says when it expires and does not offer
// Approve where the server would spend the approval on a dead link.

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/approval_gate.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _Seeded extends PendingConfirmation {
  _Seeded(this._seed);
  final List<PendingToolCall> _seed;

  @override
  List<PendingToolCall> build() => _seed;
}

const _command = PendingToolCall(
  callId: 'c1',
  tool: 'run_command',
  arguments: {'command': 'npm install zod'},
  turnId: 't1',
  approvalId: 'apr.x.y',
);

Future<void> _pump(
  WidgetTester tester, {
  DateTime? expiresAt,
  ApproveBlock? block,
  Locale locale = const Locale('en'),
}) async {
  tester.view
    ..physicalSize = const Size(320 * 2, 800 * 2)
    ..devicePixelRatio = 2;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [pendingConfirmationProvider.overrideWith(() => _Seeded([_command]))],
      child: MaterialApp(
        locale: locale,
        supportedLocales: AppLocalizations.supportedLocales,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        theme: AuraThemeV2.light,
        home: Scaffold(
          body: SingleChildScrollView(
            child: EngineerConfirmationCard(
              turnId: 't1',
              conversationId: 'chat-1',
              approveDeny: true,
              expiresAt: expiresAt,
              approveBlock: block,
            ),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

AppLocalizations _l(String code) => lookupAppLocalizations(Locale(code));

void main() {
  group('approveBlockFor', () {
    test('no block for a turn that does not run on a computer', () {
      expect(approveBlockFor(onComputer: false, computer: HostFoldersState.notConnected, calls: const [_command]),
          isNull);
    });
    test('an unknown computer never blocks', () {
      expect(approveBlockFor(onComputer: true, computer: null, calls: const [_command]), isNull);
    });
    test('an offline computer blocks', () {
      expect(approveBlockFor(onComputer: true, computer: HostFoldersState.notConnected, calls: const [_command]),
          ApproveBlock.computerOffline);
    });
    test('control off blocks a command as "terminal not allowed" and anything else as control off', () {
      expect(approveBlockFor(onComputer: true, computer: HostFoldersState.remoteControlOff, calls: const [_command]),
          ApproveBlock.terminalNotAllowed);
      const edit = PendingToolCall(tool: 'edit_file', approvalId: 'a');
      expect(approveBlockFor(onComputer: true, computer: HostFoldersState.remoteControlOff, calls: const [edit]),
          ApproveBlock.remoteControlOff);
    });
    test('a connected computer does not block', () {
      expect(approveBlockFor(onComputer: true, computer: HostFoldersState.available, calls: const [_command]),
          isNull);
    });
  });

  group('approvalExpiry', () {
    final raised = DateTime.utc(2026, 12, 6, 9);
    test('the server\'s own expiry wins', () {
      final server = DateTime.utc(2026, 12, 7, 9);
      expect(approvalExpiry(serverExpiresAt: server, raisedAt: raised), server);
    });
    test('without it, the window the server enforces by default (one hour) from when it was raised', () {
      expect(approvalExpiry(raisedAt: raised), raised.add(const Duration(hours: 1)));
      expect(kHeldTurnTtl, const Duration(hours: 1));
    });
    test('unknown when nothing is known', () => expect(approvalExpiry(), isNull));
  });

  for (final code in ['en', 'ar']) {
    group('card in $code at 320 px', () {
      testWidgets('shows when it expires and keeps Approve live', (tester) async {
        await _pump(tester,
            expiresAt: DateTime.now().add(const Duration(minutes: 40)), locale: Locale(code));
        expect(find.byKey(const Key('approval-expiry')), findsOneWidget);
        expect(find.text(_l(code).engineerApprove), findsOneWidget);
        final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, _l(code).engineerApprove));
        expect(approve.onPressed, isNotNull);
        expect(tester.takeException(), isNull);
      });

      testWidgets('offline computer: Approve is disabled and says why', (tester) async {
        await _pump(tester,
            expiresAt: DateTime.now().add(const Duration(minutes: 40)),
            block: ApproveBlock.computerOffline,
            locale: Locale(code));
        final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, _l(code).engineerApprove));
        expect(approve.onPressed, isNull);
        expect(find.text(_l(code).engineerApproveBlockedOffline), findsOneWidget);
        // Deny stays available: refusing wastes nothing.
        final deny = tester.widget<AuraButton>(find.widgetWithText(AuraButton, _l(code).engineerDeny));
        expect(deny.onPressed, isNotNull);
        expect(tester.takeException(), isNull);
      });

      testWidgets('terminal not allowed: there is no Approve button, and the reason says how to allow it',
          (tester) async {
        await _pump(tester, block: ApproveBlock.terminalNotAllowed, locale: Locale(code));
        expect(find.text(_l(code).engineerApprove), findsNothing);
        expect(find.text(_l(code).engineerApproveBlockedTerminal), findsOneWidget);
        expect(find.text(_l(code).engineerDeny), findsOneWidget);
        expect(tester.takeException(), isNull);
      });

      testWidgets('approval expired: says so, Approve is disabled', (tester) async {
        await _pump(tester, expiresAt: DateTime.now().subtract(const Duration(minutes: 1)), locale: Locale(code));
        expect(find.text(_l(code).engineerApprovalExpired), findsOneWidget);
        expect(find.byKey(const Key('approval-expiry')), findsNothing);
        final approve = tester.widget<AuraButton>(find.widgetWithText(AuraButton, _l(code).engineerApprove));
        expect(approve.onPressed, isNull);
        expect(tester.takeException(), isNull);
      });
    });
  }
}
