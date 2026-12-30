/// Notifications (`/inbox`, the Inbox until step 2 of the simpler app, 2026-12-30): what waits on the person and the
/// updates, each row opening the place where its own card is. Nothing here approves or refuses.
library;

import 'dart:io' show SocketException;

import 'package:aura_client/core/ai/engineer/engineer_consent_repository.dart' show kEngineerAgentId;
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/approvals/data/held_approvals.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/engineering/data/agent_task_repository.dart';
import 'package:aura_client/features/engineering/data/engineer_sessions.dart';
import 'package:aura_client/features/inbox/presentation/inbox_page.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

final _en = lookupAppLocalizations(const Locale('en'));
final _ar = lookupAppLocalizations(const Locale('ar'));

const _chatHeld = HeldApprovalGroup(
  conversationId: 'chat-1',
  title: 'Trip plans',
  calls: ['send_email'],
  onThisDevice: true,
  expiresAt: null,
);

const _codeHeld = HeldApprovalGroup(
  conversationId: 'code-1',
  title: 'Fix login',
  calls: ['run_command'],
  onThisDevice: true,
  expiresAt: null,
);

AgentTask _task(String id, String status) =>
    AgentTask(id: id, goal: 'Build $id', persona: 'engineer', status: status, createdAt: DateTime.utc(2026, 12, 13));

GoRouter _router() => GoRouter(
      initialLocation: InboxPage.path,
      routes: [
        GoRoute(path: InboxPage.path, builder: (_, _) => const InboxPage()),
        for (final path in [
          '/chat',
          '/approvals',
          '/engineer-notifications',
          '/engineer-session/:id',
          '/engineer-tasks/:id',
          '/library',
        ])
          GoRoute(path: path, builder: (_, state) => Scaffold(body: Text('at ${state.uri.path}'))),
      ],
    );

Future<(GoRouter, ProviderContainer)> _pump(
  WidgetTester tester, {
  List<HeldApprovalGroup> held = const [],
  List<AgentTask> builds = const [],
  Object? buildsError,
  List<SkillProposal> skills = const [],
  List<AppNotification> notifications = const [],
  ServerInbox inbox = ServerInbox.empty,
  Locale locale = const Locale('en'),
}) async {
  tester.view.physicalSize = const Size(420, 1400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final router = _router();
  await tester.pumpWidget(ProviderScope(
    retry: (_, _) => null,
    overrides: [
      heldApprovalsProvider.overrideWithValue(held),
      agentConversationsStreamProvider(kEngineerAgentId).overrideWith((ref) => Stream.value(const ['code-1'])),
      engineerHomeSessionsProvider.overrideWithValue(const AsyncData(<EngineerSession>[])),
      agentTasksProvider.overrideWith((ref) async => buildsError == null ? builds : throw buildsError),
      skillProposalsProvider.overrideWith((ref) async => skills),
      notificationsProvider.overrideWith((ref) => Stream.value(notifications)),
      serverInboxProvider.overrideWith((ref) async => inbox),
    ],
    child: MaterialApp.router(
      theme: AuraThemeV2.light,
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      routerConfig: router,
    ),
  ));
  await tester.pumpAndSettle();
  return (router, ProviderScope.containerOf(tester.element(find.byType(InboxPage))));
}

String _path(GoRouter router) => router.routerDelegate.currentConfiguration.last.matchedLocation;

void main() {
  testWidgets('nothing waiting and no updates: both say so', (tester) async {
    await _pump(tester);

    expect(find.text(_en.sideMenuInbox), findsOneWidget);
    expect(find.text(_en.inboxNeedsYou(0).toUpperCase()), findsOneWidget);
    expect(find.byKey(const Key('inbox-nothing-waits')), findsOneWidget);
    expect(find.byKey(const Key('inbox-no-updates')), findsOneWidget);
    expect(find.byKey(const Key('inbox-server-unreachable')), findsNothing);
    // What was approved and refused is a page of Settings > Permissions now.
    expect(find.text(_en.inboxApprovalHistory), findsNothing);
  });

  testWidgets('a held chat call, a held Code call and a waiting build are listed, each with its kind',
      (tester) async {
    await _pump(
      tester,
      held: const [_chatHeld, _codeHeld],
      builds: [_task('b1', 'plan_ready'), _task('b2', 'running')],
    );

    expect(find.text(_en.inboxNeedsYou(3).toUpperCase()), findsOneWidget);
    expect(find.text(_en.inboxDecideWhereAsked), findsOneWidget);
    for (final i in [0, 1, 2]) {
      expect(find.byKey(Key('inbox-needs-you-$i')), findsOneWidget, reason: '$i');
    }
    expect(find.byKey(const Key('inbox-needs-you-3')), findsNothing, reason: 'a running build waits on no one');
    expect(find.text('Trip plans'), findsOneWidget);
    expect(find.text('Fix login'), findsOneWidget);
    expect(find.text('Build b1'), findsOneWidget);
    expect(find.textContaining(_en.inboxKindChat), findsOneWidget);
    expect(find.textContaining(_en.inboxKindCode), findsOneWidget);
    // Nothing here approves or refuses.
    expect(find.text(_en.engineerApprove), findsNothing);
  });

  testWidgets('a chat row opens that chat; a Code row its session; a build its task', (tester) async {
    final (router, container) = await _pump(
      tester,
      held: const [_chatHeld, _codeHeld],
      builds: [_task('b1', 'awaiting_approval')],
    );

    await tester.tap(find.byKey(const Key('inbox-needs-you-0')));
    await tester.pumpAndSettle();
    expect(_path(router), '/chat');
    expect(container.read(activeConversationIdProvider), 'chat-1');

    router.go(InboxPage.path);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('inbox-needs-you-1')));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-session/code-1'), findsOneWidget);
    router.pop();
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('inbox-needs-you-2')));
    await tester.pumpAndSettle();
    expect(find.text('at /engineer-tasks/b1'), findsOneWidget);
  });

  testWidgets('a skill that waits for an answer is listed and opens Skills', (tester) async {
    final (router, _) = await _pump(tester, skills: const [
      SkillProposal(id: 'p1', name: 'Invoice layout'),
      SkillProposal(id: 'p2', name: 'Old one', status: 'dismissed'),
    ]);
    expect(find.text(_en.inboxNeedsYou(1).toUpperCase()), findsOneWidget);
    expect(find.text(_en.inboxKindSkill), findsOneWidget);
    await tester.tap(find.byKey(const Key('inbox-needs-you-0')));
    await tester.pumpAndSettle();
    expect(router.state.uri.toString(), '/library?tab=skills');
  });

  testWidgets('no answer about the builds is not "nothing is waiting"; a refusal is an answer', (tester) async {
    await _pump(tester, buildsError: const SocketException('no route'));
    expect(find.text(_en.inboxNeedsYouUnknown), findsOneWidget);
    expect(find.text(_en.inboxNothingNeedsYou), findsNothing);

    await tester.pumpWidget(const SizedBox());
    await _pump(tester, buildsError: const AuraApiError(error: 'no', retryable: false, statusCode: 403, message: 'no'));
    expect(find.text(_en.inboxNothingNeedsYou), findsOneWidget);
  });

  testWidgets('updates list the notifications, and say when the server could not be asked', (tester) async {
    await _pump(
      tester,
      notifications: [
        AppNotification(
          id: 'n1',
          title: 'Build finished',
          message: 'Your API build is done',
          createdAt: DateTime.utc(2026, 12, 13, 9),
          isError: false,
        ),
      ],
      inbox: ServerInbox.unavailable,
    );
    expect(find.text('Build finished'), findsOneWidget);
    expect(find.byKey(const Key('inbox-no-updates')), findsNothing);
    expect(find.byKey(const Key('inbox-server-unreachable')), findsOneWidget);
  });

  testWidgets('notification settings open from the bar', (tester) async {
    final (router, _) = await _pump(tester);
    await tester.tap(find.byKey(const Key('inbox-notification-settings')));
    await tester.pumpAndSettle();
    expect(_path(router), '/engineer-notifications');
  });

  testWidgets('Arabic: right to left, in Arabic, without overflow', (tester) async {
    await _pump(tester, held: const [_chatHeld], locale: const Locale('ar'));
    expect(tester.takeException(), isNull);
    expect(find.text(_ar.sideMenuInbox), findsOneWidget);
    expect(find.textContaining(_ar.inboxKindChat), findsOneWidget);
    expect(Directionality.of(tester.element(find.byType(InboxPage))), TextDirection.rtl);
    // The row's icon is on its right.
    final row = find.byKey(const Key('inbox-needs-you-0'));
    final icon = tester.getCenter(find.descendant(of: row, matching: find.byIcon(Icons.chat_bubble_outline)));
    final title = tester.getCenter(find.text('Trip plans'));
    expect(icon.dx, greaterThan(title.dx));
  });
}
