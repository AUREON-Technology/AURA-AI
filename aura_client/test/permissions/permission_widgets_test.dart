// ADR-085 ("approve once") on screen: the approval card's answers (unlocked, locked, several calls,
// a plan), the composer's mode chip and its sheet, and Settings > Permissions.
import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/engineer_preferences_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/permissions/data/permissions_repository.dart';
import 'package:aura_client/features/permissions/presentation/permission_mode_chip.dart';
import 'package:aura_client/features/permissions/presentation/permissions_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _RecordingViewModel extends ChatViewModel {
  final confirmed = <({List<String?> ids, List<ApprovalRemember> remember})>[];
  final rejected = <PendingToolCall>[];

  @override
  Future<bool> confirmTools(
    List<PendingToolCall> calls, {
    String? conversationId,
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
  }) async {
    confirmed.add((ids: [for (final c in calls) c.approvalId], remember: remember));
    return true;
  }

  @override
  Future<bool> rejectTools(List<PendingToolCall> calls) async {
    rejected.addAll(calls);
    return true;
  }
}

const _suggested = PendingToolCall(
  callId: 'step_s1',
  tool: 'run_command',
  arguments: {'command': 'npm test -- auth --watch=false'},
  turnId: 't1',
  approvalId: 'apr.1',
  ruleSuggestion: RuleSuggestion(tool: 'command', pattern: 'npm test *', label: 'Command(npm test *)'),
);

const _locked = PendingToolCall(
  callId: 'step_s2',
  tool: 'send_email',
  arguments: {'to': 'a@example.com'},
  turnId: 't1',
  approvalId: 'apr.2',
  headline: 'Send an email',
  permissionLock: 'outside',
);

const _paid = PermissionsInfo(
  supported: true,
  modes: ['ask', 'plan', 'edits', 'auto'],
  scopes: ['once', 'chat', 'always'],
  paid: true,
);

const _free = PermissionsInfo(supported: true, modes: ['ask', 'plan', 'edits'], scopes: ['once', 'chat']);

Widget _app(Widget child, List<Override> overrides, {Locale locale = const Locale('en')}) => ProviderScope(
      overrides: overrides,
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        supportedLocales: AppLocalizations.supportedLocales,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        home: Scaffold(body: child),
      ),
    );

Future<_RecordingViewModel> _pumpCard(
  WidgetTester tester,
  List<PendingToolCall> calls, {
  PermissionsInfo info = _paid,
  Locale locale = const Locale('en'),
}) async {
  final vm = _RecordingViewModel();
  tester.view.physicalSize = const Size(390, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(_app(
    SingleChildScrollView(
      child: EngineerConfirmationCard(turnId: 't1', calls: calls, approveDeny: true, conversationId: 'conv-1'),
    ),
    [
      chatViewModelProvider.overrideWith(() => vm),
      permissionsInfoProvider.overrideWith((ref) async => info),
    ],
    locale: locale,
  ));
  await tester.pumpAndSettle();
  return vm;
}

void main() {
  final en = AppLocalizationsEn();
  final ar = AppLocalizationsAr();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('approval card', () {
    testWidgets('an unlocked call with a suggestion offers every answer, and "Allow for this chat" remembers it',
        (tester) async {
      final vm = await _pumpCard(tester, [_suggested]);

      expect(find.byKey(const Key('approval-allow-chat')), findsOneWidget);
      expect(find.text(en.permAllowChat), findsOneWidget);
      expect(find.text('npm test *'), findsOneWidget);
      expect(find.byKey(const Key('approval-allow-once')), findsOneWidget);
      expect(find.byKey(const Key('approval-always')), findsOneWidget);
      expect(find.byKey(const Key('approval-deny')), findsOneWidget);
      expect(find.byKey(const Key('approval-deny-explain')), findsOneWidget);
      expect(find.text(en.permNotCovered), findsOneWidget);
      expect(find.byKey(const Key('approval-lock-note')), findsNothing);

      await tester.tap(find.byKey(const Key('approval-allow-chat')));
      await tester.pumpAndSettle();
      expect(vm.confirmed.single.ids, ['apr.1']);
      expect(vm.confirmed.single.remember,
          [const ApprovalRemember(approvalId: 'apr.1', scope: 'chat', pattern: 'npm test *')]);
    });

    testWidgets('"Allow once" remembers nothing; "Always allow" saves an always rule', (tester) async {
      final vm = await _pumpCard(tester, [_suggested]);
      await tester.tap(find.byKey(const Key('approval-allow-once')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('approval-always')));
      await tester.pumpAndSettle();
      expect(vm.confirmed[0].remember, isEmpty);
      expect(vm.confirmed[1].remember,
          [const ApprovalRemember(approvalId: 'apr.1', scope: 'always', pattern: 'npm test *')]);
    });

    testWidgets('"Always allow" is not offered when the plan has no always scope', (tester) async {
      await _pumpCard(tester, [_suggested], info: _free);
      expect(find.byKey(const Key('approval-allow-chat')), findsOneWidget);
      expect(find.byKey(const Key('approval-always')), findsNothing);
    });

    testWidgets('"Deny and explain" opens the note field; Deny refuses', (tester) async {
      final vm = await _pumpCard(tester, [_suggested]);
      await tester.tap(find.byKey(const Key('approval-deny-explain')));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsOneWidget);
      await tester.tap(find.byKey(const Key('approval-deny')));
      await tester.pumpAndSettle();
      expect(vm.rejected.single.approvalId, 'apr.1');
      expect(vm.confirmed, isEmpty);
    });

    testWidgets('a locked call shows the lock note and offers only Allow once and Deny', (tester) async {
      final vm = await _pumpCard(tester, [_locked]);

      expect(find.byKey(const Key('approval-lock-note')), findsOneWidget);
      expect(find.text(en.permLockNote), findsOneWidget);
      expect(find.text(en.permLockOutside), findsOneWidget);
      expect(find.byKey(const Key('approval-allow-chat')), findsNothing);
      expect(find.byKey(const Key('approval-always')), findsNothing);
      expect(find.byKey(const Key('approval-deny-explain')), findsNothing);
      expect(find.text(en.chatPlanFeedbackAction), findsNothing);
      expect(find.text(en.permAllowOnce), findsOneWidget);
      expect(find.text(en.permDeny), findsOneWidget);

      await tester.tap(find.byKey(const Key('approval-allow-once')));
      await tester.pumpAndSettle();
      expect(vm.confirmed.single.ids, ['apr.2']);
      expect(vm.confirmed.single.remember, isEmpty);
    });

    testWidgets('an older server entry keeps the old card', (tester) async {
      await _pumpCard(tester, [
        const PendingToolCall(callId: 's', tool: 'run_command', arguments: {'command': 'ls'}, turnId: 't1', approvalId: 'a'),
      ]);
      expect(find.text(en.engineerApprove), findsOneWidget);
      expect(find.text(en.engineerDeny), findsOneWidget);
      expect(find.byKey(const Key('approval-allow-chat')), findsNothing);
    });

    testWidgets('several calls: a per-row "Remember for this chat" switch, sent only for selected calls',
        (tester) async {
      const second = PendingToolCall(
        callId: 'step_s3',
        tool: 'write_file',
        arguments: {'path': 'src/auth.ts', 'content': 'x'},
        turnId: 't1',
        approvalId: 'apr.3',
        ruleSuggestion: RuleSuggestion(tool: 'edit', pattern: 'src/**', label: 'Edit(src/**)'),
      );
      final vm = await _pumpCard(tester, [_suggested, second, _locked]);

      expect(find.byType(Switch), findsNWidgets(2));
      expect(find.byKey(const Key('approval-lock-note')), findsOneWidget);
      await tester.tap(find.byType(Switch).first);
      await tester.pumpAndSettle();
      await tester.tap(find.text(en.engineerApprove));
      await tester.pumpAndSettle();
      expect(vm.confirmed.single.ids, ['apr.1', 'apr.3', 'apr.2']);
      expect(vm.confirmed.single.remember,
          [const ApprovalRemember(approvalId: 'apr.1', scope: 'chat', pattern: 'npm test *')]);
    });

    testWidgets('a plan held for review is approved as a whole, with Runs and Asks markers', (tester) async {
      final vm = await _pumpCard(tester, [
        const PendingToolCall(callId: 'a', tool: 'write_file', arguments: {'path': 'src/auth.ts'}, turnId: 't1',
            approvalId: 'p1', headline: 'Edit src/auth.ts', review: true),
        const PendingToolCall(callId: 'b', tool: 'run_command', arguments: {'command': 'npm test -- auth'},
            turnId: 't1', approvalId: 'p2', review: true),
        const PendingToolCall(callId: 'c', tool: 'git_push', turnId: 't1', approvalId: 'p3', review: true,
            headline: 'Push branch fix-login', permissionLock: 'outside'),
      ]);

      expect(find.text(en.permPlanTitle), findsOneWidget);
      expect(find.text(en.permPlanRuns), findsNWidgets(2));
      expect(find.text(en.permPlanAsks), findsOneWidget);
      expect(find.byType(Checkbox), findsNothing);
      expect(find.byKey(const Key('approval-plan-change')), findsOneWidget);
      expect(find.text(en.chatPlanFeedbackAction), findsNothing);

      await tester.tap(find.byKey(const Key('approval-plan-approve')));
      await tester.pumpAndSettle();
      expect(vm.confirmed.single.ids, ['p1', 'p2', 'p3']);

      await tester.tap(find.byKey(const Key('approval-plan-change')));
      await tester.pumpAndSettle();
      expect(find.byType(TextField), findsOneWidget);
    });

    testWidgets('in Arabic the card reads right to left, the pattern left to right', (tester) async {
      await _pumpCard(tester, [_suggested], locale: const Locale('ar'));
      expect(find.text(ar.permAllowChat), findsOneWidget);
      expect(find.text(ar.permAllowOnce), findsOneWidget);
      final pattern = find.byKey(const Key('approval-allow-chat-pattern'));
      expect(Directionality.of(tester.element(pattern)), TextDirection.ltr);
      expect(Directionality.of(tester.element(find.text(ar.permAllowChat))), TextDirection.rtl);
      expect(tester.takeException(), isNull);
    });
  });

  group('mode chip and sheet', () {
    Future<ProviderContainer> pumpChip(WidgetTester tester, PermissionsInfo info) async {
      tester.view.physicalSize = const Size(390, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(_app(
        const Column(children: [
          PermissionRunningBanner(conversationId: 'conv-1'),
          PermissionComposerRow(conversationId: 'conv-1'),
        ]),
        [permissionsInfoProvider.overrideWith((ref) async => info)],
      ));
      await tester.pumpAndSettle();
      return ProviderScope.containerOf(tester.element(find.byType(Column).first));
    }

    testWidgets('hidden on a server without permissions', (tester) async {
      await pumpChip(tester, PermissionsInfo.unsupported);
      expect(find.byKey(const Key('permission-mode-chip')), findsNothing);
    });

    testWidgets('shows the mode; the sheet offers four, Auto disabled on Free with a note; picking one sets it',
        (tester) async {
      final container = await pumpChip(tester, _free);
      expect(find.text(en.permModeAsk), findsOneWidget);

      await tester.tap(find.byKey(const Key('permission-mode-chip')));
      await tester.pumpAndSettle();
      expect(find.text(en.permModeSheetTitle), findsOneWidget);
      for (final mode in kPermissionModes) {
        expect(find.byKey(Key('permission-mode-$mode')), findsOneWidget);
      }
      expect(find.text(en.permModeAutoDesc), findsOneWidget);
      expect(find.byKey(const Key('permission-mode-auto-note')), findsOneWidget);
      expect(tester.widget<ListTile>(find.byKey(const Key('permission-mode-auto'))).enabled, isFalse);

      await tester.tap(find.byKey(const Key('permission-mode-plan')));
      await tester.pumpAndSettle();
      expect(find.text(en.permModeSheetTitle), findsNothing);
      expect(container.read(chatPermissionModeProvider('conv-1')), 'plan');
      expect(find.text(en.permModePlan), findsOneWidget);
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString('chat.permission_mode.conv-1'), 'plan');
    });

    testWidgets('Auto can be picked on Pro and Team', (tester) async {
      final container = await pumpChip(tester, _paid);
      await tester.tap(find.byKey(const Key('permission-mode-chip')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('permission-mode-auto-note')), findsNothing);
      await tester.tap(find.byKey(const Key('permission-mode-auto')));
      await tester.pumpAndSettle();
      expect(container.read(chatPermissionModeProvider('conv-1')), 'auto');
    });
  });

  group('Settings > Permissions', () {
    final info = PermissionsInfo.fromJson({
      'default_mode': 'ask',
      'modes': ['ask', 'plan', 'edits'],
      'scopes': ['once', 'chat'],
      'rules': [
        {'id': 'r1', 'effect': 'allow', 'tool': 'command', 'pattern': 'npm test *', 'label': 'Command(npm test *)',
         'scope': 'chat', 'session_id': 'conv-1'},
        {'id': 'r2', 'effect': 'deny', 'tool': 'edit', 'pattern': '.env*', 'label': 'Edit(.env*)', 'scope': 'always'},
      ],
      'scheduled': [
        {'id': 'p1', 'effect': 'allow', 'tool': 'create_task', 'label': 'Create task', 'scope': 'always',
         'agent': 'planner', 'runs': 'scheduled', 'source': 'preapproval'},
      ],
      'always_asks': ['money', 'outside'],
      'limits': {'chat_rule_hours': 24, 'always_rule_days': 90, 'run_actions': 100, 'run_minutes': 30},
    });

    Future<void> openAdvanced(WidgetTester tester) async {
      await tester.tap(find.byKey(const Key('permissions-advanced')));
      await tester.pumpAndSettle();
    }

    Future<void> pumpPage(WidgetTester tester, PermissionsInfo info, {Locale locale = const Locale('en')}) async {
      tester.view.physicalSize = const Size(390, 2400);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(ProviderScope(
        overrides: [
          permissionsInfoProvider.overrideWith((ref) async => info),
          reviewProfileProvider.overrideWith((ref) async => throw StateError('not in this test')),
          permissionActivityProvider.overrideWith((ref) async => [
                PermissionActivity(action: 'tool.run_command.permitted', tool: 'run_command',
                    at: DateTime.utc(2026, 12, 21, 8), reason: 'rule'),
              ]),
        ],
        child: MaterialApp(
          theme: AuraThemeV2.dark,
          locale: locale,
          supportedLocales: AppLocalizations.supportedLocales,
          localizationsDelegates: const [
            AppLocalizations.delegate,
            GlobalMaterialLocalizations.delegate,
            GlobalWidgetsLocalizations.delegate,
            GlobalCupertinoLocalizations.delegate,
          ],
          home: const PermissionsPage(),
        ),
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('default mode, rules grouped with scope badges, always-asks and activity', (tester) async {
      await pumpPage(tester, info);
      expect(find.byKey(const Key('permissions-default-ask')), findsOneWidget);
      expect(tester.widget<ListTile>(find.byKey(const Key('permissions-default-auto'))).enabled, isFalse);
      expect(find.byKey(const Key('permissions-group-allow')), findsOneWidget);
      expect(find.byKey(const Key('permissions-group-deny')), findsOneWidget);
      expect(find.byKey(const Key('permissions-group-ask')), findsNothing);
      expect(find.text('Command(npm test *)'), findsOneWidget);
      expect(find.text(en.permScopeChat), findsOneWidget);
      expect(find.text(en.permScopeAlways), findsOneWidget);
      expect(find.text(en.permScopeScheduled), findsOneWidget);
      // The rest is folded away until asked for.
      expect(find.text(en.permLockMoney).hitTestable(), findsNothing);
      await openAdvanced(tester);
      expect(find.text(en.permLockMoney), findsOneWidget);
      expect(find.text(en.permLockOutside), findsOneWidget);
      expect(find.text(en.permActivityRan('run_command')), findsOneWidget);
      expect(find.text(en.permLimits(24, 90)), findsOneWidget);
      // Free with no chat to attach a rule to: Add rule is off and says why.
      expect(find.text(en.permAddRuleNeedsChat), findsOneWidget);
    });

    testWidgets('revoke asks first; Cancel keeps the rule', (tester) async {
      await pumpPage(tester, info);
      await tester.tap(find.byKey(const Key('permissions-revoke-r1')));
      await tester.pumpAndSettle();
      expect(find.text(en.permRevokeTitle), findsOneWidget);
      await tester.tap(find.text(en.cancel));
      await tester.pumpAndSettle();
      expect(find.text('Command(npm test *)'), findsOneWidget);
    });

    testWidgets('an older server says so', (tester) async {
      await pumpPage(tester, PermissionsInfo.unsupported);
      expect(find.byKey(const Key('permissions-unsupported')), findsOneWidget);
    });

    testWidgets('in Arabic the page lays out right to left with rules left to right', (tester) async {
      await pumpPage(tester, info, locale: const Locale('ar'));
      expect(find.text(ar.permTitle), findsOneWidget);
      expect(Directionality.of(tester.element(find.text('Edit(.env*)'))), TextDirection.ltr);
      expect(tester.takeException(), isNull);
    });
  });

  group('a session on the computer, from a phone', () {
    Future<void> pump(WidgetTester tester, String mode, {bool remoteComputer = true, Locale locale = const Locale('en')}) async {
      SharedPreferences.setMockInitialValues({'chat.permission_mode.c1': mode});
      await tester.pumpWidget(_app(
        PermissionModeChip(conversationId: 'c1', remoteComputer: remoteComputer),
        [permissionsInfoProvider.overrideWith((ref) async => _paid)],
        locale: locale,
      ));
      await tester.pumpAndSettle();
    }

    testWidgets('Auto says that it asks there, and the sheet says when', (tester) async {
      await pump(tester, 'auto');
      expect(find.text(AppLocalizationsEn().permModeStillAsks), findsOneWidget);
      await tester.tap(find.byKey(const Key('permission-mode-chip')));
      await tester.pumpAndSettle();
      expect(find.text(AppLocalizationsEn().permModeComputerNote), findsOneWidget);
    });

    testWidgets('in Arabic', (tester) async {
      await pump(tester, 'auto', locale: const Locale('ar'));
      expect(find.text(AppLocalizationsAr().permModeStillAsks), findsOneWidget);
    });

    testWidgets('Ask first needs no note, and anywhere else Auto is Auto', (tester) async {
      await pump(tester, 'ask');
      expect(find.text(AppLocalizationsEn().permModeAsk), findsOneWidget);
      await tester.pumpWidget(const SizedBox()); // a new scope, so the next mode is read again
      await pump(tester, 'auto', remoteComputer: false);
      expect(find.text(AppLocalizationsEn().permModeAuto), findsOneWidget);
    });
  });
}
