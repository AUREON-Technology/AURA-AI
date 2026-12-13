// Audit C12: Approve and run on the server-approvals banner says so when nothing was sent (a reply
// is streaming, or the request failed), instead of doing nothing.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/server_approvals.dart';
import 'package:aura_client/features/chat/presentation/widgets/server_approvals_banner.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';

class _Repo extends Fake implements ChatRepository {
  _Repo({required this.approves});
  final bool approves;
  var approveCalls = 0;

  @override
  Future<bool> approveServerHeld({
    required String conversationId,
    required List<ServerApproval> approvals,
    String? agentId,
  }) async {
    approveCalls++;
    return approves;
  }
}

Future<void> _pump(WidgetTester tester, _Repo repo, {bool previewFails = false}) async {
  final List<Override> overrides = [
    // AP-03: Approve exists only once the server has said what the held turn would do.
    serverApprovalPreviewProvider('apr.1').overrideWith(
      (ref) async => previewFails
          ? throw StateError('no preview')
          : const [HeldCallPreview(approvalId: 'apr.1', tool: 'run_command', headline: 'Run: npm test')],
    ),
    chatRepositoryProvider.overrideWithValue(repo),
    serverPendingApprovalsProvider('c1').overrideWith(
      (ref) async => const [
        ServerApproval(approvalId: 'apr.1', tool: 'run_command', sessionId: 'c1', turnId: 't1', expiresAt: null),
      ],
    ),
  ];
  await tester.pumpWidget(
    ProviderScope(
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const Scaffold(body: ServerApprovalsBanner(conversationId: 'c1', agentId: 'engineer')),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  final l10n = AppLocalizationsEn();

  testWidgets('an approve that was not sent says so', (tester) async {
    final repo = _Repo(approves: false);
    await _pump(tester, repo);

    await tester.tap(find.byKey(const ValueKey('server-approvals-approve')));
    await tester.pumpAndSettle();

    expect(repo.approveCalls, 1);
    expect(find.text(l10n.chatServerApprovalsNotSent), findsOneWidget);
  });

  testWidgets('an approve that was sent shows no error', (tester) async {
    final repo = _Repo(approves: true);
    await _pump(tester, repo);

    await tester.tap(find.byKey(const ValueKey('server-approvals-approve')));
    await tester.pumpAndSettle();

    expect(repo.approveCalls, 1);
    expect(find.text(l10n.chatServerApprovalsNotSent), findsNothing);
  });

  testWidgets('it says what the held call would do before Approve is offered (AP-03)', (tester) async {
    await _pump(tester, _Repo(approves: true));

    expect(find.text('Run: npm test'), findsOneWidget);
    final approve = tester.widget<AuraButton>(find.byKey(const ValueKey('server-approvals-approve')));
    expect(approve.onPressed, isNotNull);
  });

  testWidgets('without a preview Approve stays off and Reject still works (AP-03)', (tester) async {
    final repo = _Repo(approves: true);
    await _pump(tester, repo, previewFails: true);

    expect(find.byKey(const ValueKey('server-approvals-preview-failed')), findsOneWidget);
    final approve = tester.widget<AuraButton>(find.byKey(const ValueKey('server-approvals-approve')));
    expect(approve.onPressed, isNull);
    final reject = tester.widget<AuraButton>(find.byKey(const ValueKey('server-approvals-reject')));
    expect(reject.onPressed, isNotNull);
    expect(repo.approveCalls, 0);
  });
}
