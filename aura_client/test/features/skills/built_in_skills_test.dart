// The built-in skill library (2026-12-21): the Skills page groups and searches AURA's skills in
// the app's language and opens each one's details; Use this skill keeps a skill on for a chat,
// shown as a chip above the message box, and every message of that chat sends it as `skill_id`.
import 'package:aura_client/core/ai/chat_skill_choice.dart';
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_skill_chip.dart';
import 'package:aura_client/features/skills/presentation/skills_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

const _library = [
  SkillInfo(
    id: 'meeting-notes',
    name: 'Meeting notes',
    description: 'Decisions and action items from a meeting',
    group: 'everyday',
    nameAr: 'ملاحظات الاجتماع',
    descriptionAr: 'القرارات والمهام من الاجتماع',
  ),
  SkillInfo(
    id: 'monthly-budget',
    name: 'Monthly budget',
    description: 'A budget from income and spending',
    group: 'money',
    agents: ['finance_advisor', 'orchestrator'],
    nameAr: 'ميزانية الشهر',
  ),
  SkillInfo(id: 'sql-helper', name: 'SQL helper', description: 'Write or fix a query', group: 'code'),
];

class _FakeSkills implements SkillsClient {
  @override
  Future<SkillsOverview> overview() async => const SkillsOverview(library: _library, matchMode: 'model');

  @override
  Future<List<SkillProposal>> proposals() async => const [];

  @override
  Future<SkillInfo> approve(String proposalId) => throw UnimplementedError();

  @override
  Future<void> dismiss(String proposalId) async {}

  @override
  Future<void> remove(String skillId) async {}
}

Future<void> _pump(WidgetTester tester, Widget home, {Size size = const Size(400, 900), Locale? locale}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [skillsClientProvider.overrideWithValue(_FakeSkills())],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        locale: locale,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: home),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('SkillInfo', () {
    test('reads the group, the agents and the Arabic text', () {
      final skill = SkillInfo.fromJson({
        'id': 'monthly-budget', 'name': 'Monthly budget', 'group': 'money',
        'agents': ['finance_advisor'], 'name_ar': 'ميزانية الشهر', 'description_ar': 'ميزانية',
      });
      expect(skill.group, 'money');
      expect(skill.agents, ['finance_advisor']);
      expect(skill.displayName('ar'), 'ميزانية الشهر');
      expect(skill.displayName('en'), 'Monthly budget');
    });

    test('an older server\'s row reads as an Everyday skill for any agent', () {
      final skill = SkillInfo.fromJson({'id': 'code-review', 'name': 'Code review'});
      expect(skill.group, 'everyday');
      expect(skill.agents, isEmpty);
      expect(skill.displayName('ar'), 'Code review');
    });
  });

  group('the picked skill on the wire', () {
    test('a picked skill is sent as skill_id, and none adds nothing', () {
      const picked = PickedSkill(id: 'meeting-notes', name: 'Meeting notes');
      final body = chatStreamBody(
        message: 'hi', sessionId: 's1', agentId: 'auto', skillFields: skillRequestFields(picked),
      );
      expect(body['skill_id'], 'meeting-notes');
      final plain = chatStreamBody(message: 'hi', sessionId: 's1', agentId: 'auto');
      expect(plain.containsKey('skill_id'), isFalse);
    });

    test('a stored value the server would refuse is dropped', () async {
      expect(PickedSkill.fromJson({'id': '../etc', 'name': 'x'}), isNull);
      const store = ChatSkillChoiceStore();
      await store.save('c1', const PickedSkill(id: 'sql-helper', name: 'SQL helper'));
      expect((await store.load('c1'))?.id, 'sql-helper');
      await store.save('c1', null);
      expect(await store.load('c1'), isNull);
    });
  });

  group('SkillsPage', () {
    testWidgets('groups AURA\'s skills and searches them', (tester) async {
      await _pump(tester, const SkillsPage());
      expect(find.text('Everyday · 1'), findsOneWidget);
      expect(find.text('Money · 1'), findsOneWidget);
      expect(find.byKey(const Key('skill-row-sql-helper')), findsOneWidget);

      await tester.enterText(find.byType(TextField).first, 'budget');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('skill-row-monthly-budget')), findsOneWidget);
      expect(find.byKey(const Key('skill-row-sql-helper')), findsNothing);

      await tester.enterText(find.byType(TextField).first, 'nothing like this');
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('skills-no-results')), findsOneWidget);
    });

    testWidgets('a group chip shows only that group', (tester) async {
      await _pump(tester, const SkillsPage());
      await tester.tap(find.byKey(const Key('skills-group-code')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('skill-row-sql-helper')), findsOneWidget);
      expect(find.byKey(const Key('skill-row-meeting-notes')), findsNothing);
    });

    testWidgets('on a phone a skill opens its details in a sheet', (tester) async {
      await _pump(tester, const SkillsPage());
      await tester.tap(find.byKey(const Key('skill-row-monthly-budget')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('skill-detail-monthly-budget')), findsOneWidget);
      expect(find.text('Works with Finance Advisor, Orchestrator'), findsOneWidget);
      expect(find.byKey(const Key('skill-use-new-monthly-budget')), findsOneWidget);
    });

    testWidgets('on a wide window the details sit beside the list', (tester) async {
      await _pump(tester, const SkillsPage(), size: const Size(1280, 900));
      expect(find.byKey(const Key('skill-detail-meeting-notes')), findsOneWidget);
      await tester.tap(find.byKey(const Key('skill-row-sql-helper')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('skill-detail-sql-helper')), findsOneWidget);
    });

    testWidgets('reads in Arabic', (tester) async {
      await _pump(tester, const SkillsPage(), locale: const Locale('ar'));
      expect(find.text('ملاحظات الاجتماع'), findsOneWidget);
      expect(find.text('يومي (1)'), findsOneWidget);
      // A skill with no Arabic name keeps its English one.
      expect(find.text('SQL helper'), findsOneWidget);
    });
  });

  group('ChatSkillChip', () {
    testWidgets('shows the picked skill and Remove lets AURA pick again', (tester) async {
      await _pump(tester, const ChatSkillChip(conversationId: 'c1'));
      expect(find.byKey(const Key('chat-skill-chip')), findsNothing);

      final container = ProviderScope.containerOf(tester.element(find.byType(ChatSkillChip)));
      await container
          .read(chatSkillChoiceProvider('c1').notifier)
          .choose(const PickedSkill(id: 'meeting-notes', name: 'Meeting notes', nameAr: 'ملاحظات الاجتماع'));
      await tester.pumpAndSettle();
      expect(find.text('Skill: Meeting notes'), findsOneWidget);

      await tester.tap(find.byTooltip('Remove the picked skill'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('chat-skill-chip')), findsNothing);
      expect(await const ChatSkillChoiceStore().load('c1'), isNull);
    });
  });
}
