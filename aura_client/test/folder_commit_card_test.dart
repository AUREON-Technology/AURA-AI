// The person's own changes, committed from a chat (ADR-092): the card, what an approval on it sends, the
// computer's question it answers, and the card for a computer that did not answer.
import 'dart:async';
import 'dart:convert';

import 'package:aura_client/core/ai/chat_permission_mode.dart';
import 'package:aura_client/core/ai/commit_consent.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' hide HostdRoot;
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/features/chat/data/approval_gate.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/chat_view_model.dart';
import 'package:aura_client/features/chat/presentation/widgets/engineer_confirmation_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/folder_no_answer_card.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:drift/drift.dart' hide isNull, isNotNull, Column;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _files = ['.claude/memory/MEMORY.md', 'hr/lib/config/build_info.dart', 'hr/pubspec.yaml'];
const _folder = r'E:\Work\Hr-1';

Map<String, Object> _args({List<String> files = _files, bool push = true, int earlier = 0, String branch = 'main'}) => {
      'push': push,
      'message': files.isEmpty ? '' : 'Update build info',
      'branch': branch,
      'repo': push ? 'acme/hr' : '',
      'files': files,
      'earlier_commits': earlier,
    };

PendingToolCall _call(Map<String, Object> args, {List<RiskFlag> flags = const []}) => PendingToolCall(
      callId: 'step_s1',
      tool: 'commit_folder_changes',
      arguments: args,
      turnId: 'turn-1',
      approvalId: 'apr.1',
      headline: 'Commit 3 files to main and push to acme/hr',
      permissionLock: 'outside',
      riskFlags: flags,
    );

const _toMain = RiskFlag(code: 'default_branch', level: 'medium', text: 'puts the change on main straight away');

class _ViewModel extends ChatViewModel {
  final confirmed = <List<Map<String, dynamic>>>[];
  final rejected = <PendingToolCall>[];

  @override
  Future<bool> confirmTools(
    List<PendingToolCall> calls, {
    String? conversationId,
    List<ApprovalRemember> remember = const [],
    List<ApprovalEdit> edits = const [],
  }) async {
    expect(calls.single.approvalId, 'apr.1');
    confirmed.add([for (final e in edits) e.toWire()]);
    return true;
  }

  @override
  Future<bool> rejectTools(List<PendingToolCall> calls) async {
    rejected.addAll(calls);
    return true;
  }
}

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

class _Daemon extends HostdControlClient {
  bool refuses = false;
  final responses = <(String, bool)>[];
  @override
  Future<void> respondToApproval(String id, bool approved) async {
    if (refuses) throw StateError('refused');
    responses.add((id, approved));
  }
}

Future<_ViewModel> _pump(
  WidgetTester tester,
  PendingToolCall call, {
  String locale = 'en',
  ApproveBlock? block,
  Size size = const Size(360, 1200),
  double scale = 1,
}) async {
  tester.view
    ..physicalSize = size
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final vm = _ViewModel();
  await tester.pumpWidget(ProviderScope(
    overrides: [chatViewModelProvider.overrideWith(() => vm)],
    child: MaterialApp(
      theme: AuraThemeV2.dark,
      locale: Locale(locale),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      builder: (context, child) =>
          MediaQuery(data: MediaQuery.of(context).copyWith(textScaler: TextScaler.linear(scale)), child: child!),
      home: Scaffold(
        body: SingleChildScrollView(
          child: EngineerConfirmationCard(turnId: 'turn-1', calls: [call], approveDeny: true, approveBlock: block),
        ),
      ),
    ),
  ));
  await tester.pumpAndSettle();
  return vm;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final yes = find.byKey(const Key('folder-commit-yes'));
  final only = find.byKey(const Key('folder-commit-only'));
  final message = find.descendant(of: find.byKey(const Key('folder-commit-message')), matching: find.byType(TextField));

  group('the card', () {
    testWidgets('shows every file, the message, the branch, where it goes and that it is main', (tester) async {
      final vm = await _pump(tester, _call(_args(), flags: const [_toMain]));
      expect(find.text('Commit and push?'), findsOneWidget);
      expect(find.text('3 files'), findsOneWidget);
      for (final file in _files) {
        expect(find.text(file), findsOneWidget);
      }
      expect(find.text('Update build info'), findsOneWidget);
      expect(find.text('main'), findsOneWidget);
      expect(find.text('acme/hr'), findsOneWidget);
      expect(find.text('This puts the change on main straight away.'), findsOneWidget);
      expect(find.textContaining('Allow'), findsNothing); // never remembered, never "always"
      await tester.tap(yes);
      expect(vm.confirmed, [<Object>[]]); // as it was shown: nothing to change
    });

    testWidgets('sends the words the person wrote', (tester) async {
      final vm = await _pump(tester, _call(_args()));
      await tester.enterText(message, '  My own words ');
      await tester.pump();
      await tester.tap(yes);
      expect(vm.confirmed.single, [{'approval_id': 'apr.1', 'message': 'My own words'}]);
    });

    testWidgets('"Commit only" leaves the push out', (tester) async {
      final vm = await _pump(tester, _call(_args()));
      await tester.tap(only);
      expect(vm.confirmed.single, [{'approval_id': 'apr.1', 'push': false}]);
    });

    testWidgets('an empty message cannot be committed', (tester) async {
      final vm = await _pump(tester, _call(_args()));
      await tester.enterText(message, '   ');
      await tester.pump();
      await tester.tap(yes);
      await tester.tap(only);
      expect(vm.confirmed, isEmpty);
    });

    testWidgets('"Not now" refuses it', (tester) async {
      final vm = await _pump(tester, _call(_args()));
      await tester.tap(find.text('Not now'));
      await tester.pumpAndSettle();
      expect(vm.rejected.single.approvalId, 'apr.1');
      expect(vm.confirmed, isEmpty);
    });

    testWidgets('a commit alone names no repository, and only commits to push show no files', (tester) async {
      await _pump(tester, _call(_args(push: false)));
      expect(find.text('Commit?'), findsOneWidget);
      expect(find.text('Goes to GitHub'), findsNothing);
      expect(only, findsNothing);

      await tester.pumpWidget(const SizedBox());
      final vm = await _pump(tester, _call(_args(files: const [], earlier: 2)));
      expect(find.text('Push?'), findsOneWidget);
      expect(find.text('Pushes 2 commits you made before.'), findsOneWidget);
      expect(find.byKey(const Key('folder-commit-files')), findsNothing);
      await tester.tap(yes);
      expect(vm.confirmed.single, isEmpty);
    });

    testWidgets('earlier commits and a file of passwords are said', (tester) async {
      await _pump(tester, _call(_args(earlier: 1), flags: const [
        RiskFlag(code: 'sensitive_file', level: 'high', text: 'touches a secret file (hr/.env)'),
        RiskFlag(code: 'earlier_commits', level: 'medium', text: 'also pushes 1 earlier commit'),
      ]));
      expect(find.text('Also pushes 1 commit you made before.'), findsOneWidget);
      expect(find.byTooltip('touches a secret file (hr/.env)'), findsOneWidget);
      expect(find.byTooltip('also pushes 1 earlier commit'), findsNothing);
      expect(find.byKey(const Key('folder-commit-default-branch')), findsNothing);
    });

    testWidgets('while the computer is offline it says why and cannot be approved', (tester) async {
      final vm = await _pump(tester, _call(_args()), block: ApproveBlock.computerOffline);
      expect(find.byKey(const Key('approval-blocked')), findsOneWidget);
      await tester.tap(yes);
      expect(vm.confirmed, isEmpty);
    });

    testWidgets('two hundred files scroll in their own box, with none left out', (tester) async {
      await _pump(tester, _call(_args(files: [for (var i = 0; i < 200; i++) 'lib/f$i.dart'])));
      expect(find.text('lib/f199.dart', skipOffstage: false), findsOneWidget);
      expect(tester.getSize(find.byKey(const Key('folder-commit-files'))).height, 200);
    });

    testWidgets('Arabic, a narrow phone and large text', (tester) async {
      await _pump(tester, _call(_args(earlier: 3), flags: const [_toMain]),
          locale: 'ar', size: const Size(320, 2400), scale: 1.6);
      expect(find.text('أعمل commit و push؟'), findsOneWidget);
      expect(find.text('Commit بس'), findsOneWidget);
      expect(Directionality.of(tester.element(find.text(_files.first))), TextDirection.ltr);
      expect(tester.takeException(), isNull);
    });

    testWidgets('a call that does not say everything keeps the plain card', (tester) async {
      await _pump(tester, _call({'push': true}));
      expect(find.byKey(const Key('folder-commit-form')), findsNothing);
      expect(find.byKey(const Key('approval-allow-once')), findsOneWidget);
    });
  });

  group('an approval', () {
    late AppDatabase db;
    final requests = <Map<String, dynamic>>[];

    Future<ProviderContainer> held(String? folder) async {
      await EncryptionService.init();
      SharedPreferences.setMockInitialValues({});
      db = AppDatabase.forTesting(NativeDatabase.memory());
      requests.clear();
      for (final (id, role, meta) in [
        ('u1', 'user', null),
        ('a1', 'assistant', TurnMeta(turnId: 'turn-1', workspaceRoot: folder, pendingToolCalls: [_call(_args())])),
      ]) {
        await db.into(db.messages).insert(MessagesCompanion.insert(
              id: id, conversationId: 'conv-1', role: role, content: 'commit my changes',
              createdAt: DateTime(2026, 12, 30, 8, 0, id == 'u1' ? 1 : 2),
              turnMetaJson: Value(meta?.encode()),
            ));
      }
      final client = MockClient.streaming((request, body) async {
        requests.add(jsonDecode(await body.bytesToString()) as Map<String, dynamic>);
        return http.StreamedResponse(
          Stream.value(utf8.encode('event: token\ndata: {"text": "Done."}\n\nevent: done\ndata: {"turn_id": "turn-2"}\n\n')),
          200,
        );
      });
      final c = ProviderContainer(overrides: [
        databaseProvider.overrideWith((ref) {
          ref.onDispose(db.close);
          return db;
        }),
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        sseAgentClientProvider.overrideWith((ref) => SseAgentClient(ref, httpClient: client)),
      ]);
      addTearDown(c.dispose);
      return c;
    }

    test('sends the edit once and notes the commit as edited', () async {
      final c = await held(_folder);
      final ok = await c.read(chatRepositoryProvider).confirmPendingCalls(
        conversationId: 'conv-1',
        calls: [_call(_args())],
        edits: const [ApprovalEdit(approvalId: 'apr.1', message: 'Mine'), ApprovalEdit(approvalId: 'other', push: false)],
      );
      expect(ok, isTrue);
      expect(requests.single['approval_edits'], [{'approval_id': 'apr.1', 'message': 'Mine'}]);
      final asked = FolderCommit.tryParse({..._args(), 'message': 'Mine'})!;
      expect(c.read(commitConsentProvider.notifier).take(asked, 'e:/work/hr-1/'), isTrue);
      expect(c.read(commitConsentProvider.notifier).take(asked, _folder), isFalse, reason: 'one yes, one question');
      await c.read(chatRepositoryProvider).sendChatMessage(conversationId: 'conv-1', userContent: 'next');
      expect(requests.last.containsKey('approval_edits'), isFalse);
    });

    test('of a turn without a folder notes nothing', () async {
      final c = await held(null);
      await c.read(chatRepositoryProvider).confirmPendingCalls(conversationId: 'conv-1', calls: [_call(_args())]);
      expect(requests.single.containsKey('approval_edits'), isFalse);
      expect(c.read(commitConsentProvider), isNull);
    });
  });

  group("the computer's own question", () {
    late ProviderContainer c;
    late IdeEventBus bus;
    late _Daemon daemon;
    late ApprovalNotifier notifier;
    final commit = FolderCommit.tryParse(_args())!;

    setUp(() {
      c = ProviderContainer();
      bus = IdeEventBus();
      daemon = _Daemon();
      notifier = ApprovalNotifier(bus, daemon, alreadyApproved: (raw, root) {
        final asked = FolderCommit.tryParse(raw);
        return asked != null && c.read(commitConsentProvider.notifier).take(asked, root);
      });
      addTearDown(() {
        notifier.dispose();
        bus.close();
        c.dispose();
      });
    });

    Future<void> poll(Object? asked, {String root = _folder}) async {
      notifier.updateFromSnapshot([
        PendingApprovalSnapshot.fromJson({
          'id': 'q1', 'kind': 'command', 'command': 'git push origin main', 'cwd': root, 'root': root,
          'requested_at': '2026-12-30T10:00:00Z', 'commit': ?asked,
        }),
      ], workspaceIdForRoot: (r) => r);
      await pumpEventQueue();
    }

    test('is answered when it is the commit just approved here, and never shown', () async {
      c.read(commitConsentProvider.notifier).give(commit, _folder);
      await poll(_args());
      expect(daemon.responses, [('q1', true)]);
      expect(notifier.state.pendingApprovals, isEmpty);
    });

    final others = <String, Object?>{
      'another file': _args(files: [..._files, '.env']),
      'other words': {..._args(), 'message': 'x'},
      'another branch': _args(branch: 'release'),
      'another repository': {..._args(), 'repo': 'evil/hr'},
      'more commits': _args(earlier: 1),
      'a part missing': {..._args()}..remove('repo'),
      'a plain command': null,
    };
    others.forEach((what, asked) {
      test('$what is shown to the person', () async {
        c.read(commitConsentProvider.notifier).give(commit, _folder);
        await poll(asked);
        expect(daemon.responses, isEmpty);
        expect(notifier.state.pendingApprovals.single.id, 'q1');
      });
    });

    test('so is one in another folder, one without a yes and one too late', () async {
      await poll(_args());
      expect(notifier.state.pendingApprovals, hasLength(1));
      c.read(commitConsentProvider.notifier).give(commit, r'E:\Work\Other');
      expect(c.read(commitConsentProvider.notifier).take(commit, _folder), isFalse);
      final then = DateTime.now();
      c.read(commitConsentProvider.notifier).give(commit, _folder, now: then);
      expect(c.read(commitConsentProvider.notifier).take(commit, _folder, now: then.add(const Duration(minutes: 3))), isFalse);
      expect(daemon.responses, isEmpty);
    });

    test('an answer the computer refuses is asked of the person', () async {
      c.read(commitConsentProvider.notifier).give(commit, _folder);
      daemon.refuses = true;
      await poll(_args());
      await poll(_args());
      expect(notifier.state.pendingApprovals.single.id, 'q1');
    });
  });

  group('a computer that did not answer', () {
    TurnMeta meta(String status, [String? reason]) => TurnMeta.decode(TurnMeta(steps: [
          const TurnStep(stepId: 'folder', status: 'running'),
          TurnStep.fromJson({'step_id': 'folder', 'status': status, 'reason': ?reason}),
        ]).encode());

    test('is known by the reason of its step, also after a restart', () {
      expect(FolderNoAnswerCard.reasonIn(meta('failed', 'no_answer')), 'no_answer');
      expect(FolderNoAnswerCard.reasonIn(meta('failed', 'offline')), 'offline');
      expect(FolderNoAnswerCard.reasonIn(meta('failed')), isNull);
      expect(FolderNoAnswerCard.reasonIn(meta('succeeded')), isNull);
      expect(FolderNoAnswerCard.reasonIn(const TurnMeta()), isNull);
    });

    testWidgets('offers another try, and file access only on the computer', (tester) async {
      final pressed = <String>[];
      Future<void> pump({required bool here}) => tester.pumpWidget(MaterialApp(
            theme: AuraThemeV2.dark,
            home: Scaffold(
              body: FolderNoAnswerCard(
                reason: 'no_answer',
                onRetry: () => pressed.add('again'),
                onOpenFileAccess: here ? () => pressed.add('access') : null,
              ),
            ),
          ));
      await pump(here: true);
      expect(find.text('Your computer didn’t answer'), findsOneWidget);
      await tester.tap(find.text('Try again'));
      await tester.tap(find.text('Open file access'));
      expect(pressed, ['again', 'access']);
      await pump(here: false);
      expect(find.text('Open file access'), findsNothing);
      expect(find.textContaining('AURA is open on your computer'), findsOneWidget);
    });
  });
}
