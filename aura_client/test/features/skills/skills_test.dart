// ADR-076: the skill a turn used and the one it found online travel in `done`; the card under the
// reply approves (and runs the request again) or dismisses it; Settings → Skills lists AURA's own
// skills and the approved ones, each approved one with Remove; the skill step has its own icon.
import 'package:aura_client/core/ai/skills_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/skill_proposal_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_log_panel.dart';
import 'package:aura_client/features/chat/data/step_view_mode.dart';
import 'package:aura_client/features/skills/presentation/skills_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

const _proposalId = '7d1f1c1e-5c1a-4f6b-9a37-0a3b1b2c3d4e';
const _skillId = '0b6c1d2e-3f40-4a5b-8c6d-7e8f90a1b2c3';

const _proposal = SkillProposal(
  id: _proposalId,
  name: 'Release notes',
  description: 'Writes release notes from merged changes',
  source: 'https://github.com/acme/skills/blob/main/release-notes/SKILL.md',
  preview: '# Release notes\nShort preview',
);

class _FakeSkills implements SkillsClient {
  final List<String> approved = [];
  final List<String> dismissed = [];
  final List<String> removed = [];
  Object? approveError;
  List<SkillInfo> approvedSkills = const [
    SkillInfo(id: _skillId, name: 'Release notes', origin: 'approved', source: 'https://github.com/acme/skills'),
  ];
  String matchMode = 'model';

  @override
  Future<SkillsOverview> overview() async => SkillsOverview(
        library: const [SkillInfo(id: 'code-review', name: 'Code review', description: 'Reviews a change')],
        approved: approvedSkills,
        matchMode: matchMode,
      );

  @override
  Future<List<SkillProposal>> proposals() async =>
      [const SkillProposal(id: _proposalId, name: 'Release notes', body: '# Release notes\nThe whole text')];

  @override
  Future<SkillInfo> approve(String proposalId) async {
    if (approveError != null) throw approveError!;
    approved.add(proposalId);
    return const SkillInfo(id: _skillId, name: 'Release notes', origin: 'approved');
  }

  @override
  Future<void> dismiss(String proposalId) async => dismissed.add(proposalId);

  @override
  Future<void> remove(String skillId) async {
    removed.add(skillId);
    approvedSkills = const [];
  }
}

Future<void> _pump(WidgetTester tester, _FakeSkills fake, Widget home, {Locale? locale}) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [skillsClientProvider.overrideWithValue(fake)],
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
  group('TurnMeta', () {
    test('reads the skill and the found skill from done, and keeps them without the whole text', () {
      final meta = TurnMeta.fromJson({
        'skill': {'id': 'code-review', 'name': 'Code review', 'origin': 'library', 'method': 'model'},
        'skill_proposal': {..._proposal.toJson(), 'body': 'x' * 5000},
      });
      expect(meta.skillName, 'Code review');
      expect(meta.skillOrigin, 'library');
      expect(meta.offersSkillProposal, isTrue);

      final stored = meta.toJson();
      expect((stored['skill_proposal'] as Map).containsKey('body'), isFalse);
      final back = TurnMeta.decode(meta.encode());
      expect(back.skillProposal!.name, 'Release notes');
      expect(back.skillProposal!.body, _proposal.preview, reason: 'the preview stands in until the text is fetched');

      final resolved = TurnMeta.decode(meta.copyWith(skillProposalResolved: true).encode());
      expect(resolved.offersSkillProposal, isFalse);
    });

    test('an older done with no skill fields reads as no skill', () {
      final meta = TurnMeta.fromJson(const {'turn_id': 't1'});
      expect(meta.skillName, isNull);
      expect(meta.offersSkillProposal, isFalse);
    });
  });

  group('SkillProposalCard', () {
    testWidgets('Approve saves the skill, closes the card and runs the request again', (tester) async {
      final fake = _FakeSkills();
      var resolved = 0;
      var reran = 0;
      await _pump(
        tester,
        fake,
        SkillProposalCard(
          proposal: _proposal,
          onResolved: () async => resolved++,
          onRunAgain: () => reran++,
        ),
      );
      expect(find.text('Found a skill for this: Release notes'), findsOneWidget);
      expect(find.text('Approve and run again'), findsOneWidget);
      await tester.tap(find.byKey(const Key('skill-proposal-approve')));
      await tester.pumpAndSettle();
      expect(fake.approved, [_proposalId]);
      expect(resolved, 1);
      expect(reran, 1);
    });

    testWidgets('on an older reply Approve only saves it, for next time', (tester) async {
      final fake = _FakeSkills();
      var resolved = 0;
      await _pump(tester, fake, SkillProposalCard(proposal: _proposal, onResolved: () async => resolved++));
      expect(find.text('Approve'), findsOneWidget);
      await tester.tap(find.byKey(const Key('skill-proposal-approve')));
      await tester.pumpAndSettle();
      expect(fake.approved, [_proposalId]);
      expect(resolved, 1);
      expect(find.text('Approved. AURA will use it the next time a request fits.'), findsOneWidget);
    });

    testWidgets('Dismiss hides it and runs nothing', (tester) async {
      final fake = _FakeSkills();
      var resolved = 0;
      var reran = 0;
      await _pump(
        tester,
        fake,
        SkillProposalCard(proposal: _proposal, onResolved: () async => resolved++, onRunAgain: () => reran++),
      );
      await tester.tap(find.byKey(const Key('skill-proposal-dismiss')));
      await tester.pumpAndSettle();
      expect(fake.dismissed, [_proposalId]);
      expect(resolved, 1);
      expect(reran, 0);
    });

    testWidgets('one already decided elsewhere closes without running anything', (tester) async {
      final fake = _FakeSkills()..approveError = const AuraApiError(error: 'not_found', message: 'gone', retryable: false, statusCode: 404);
      var resolved = 0;
      var reran = 0;
      await _pump(
        tester,
        fake,
        SkillProposalCard(proposal: _proposal, onResolved: () async => resolved++, onRunAgain: () => reran++),
      );
      await tester.tap(find.byKey(const Key('skill-proposal-approve')));
      await tester.pumpAndSettle();
      expect(resolved, 1);
      expect(reran, 0);
    });

    testWidgets('Show skill fetches and shows the whole text', (tester) async {
      await _pump(tester, _FakeSkills(), SkillProposalCard(proposal: _proposal, onResolved: () async {}));
      await tester.tap(find.byKey(const Key('skill-proposal-show')));
      await tester.pumpAndSettle();
      expect(find.text('# Release notes\nThe whole text'), findsOneWidget);
    });

    testWidgets('reads in Arabic', (tester) async {
      await _pump(
        tester,
        _FakeSkills(),
        SkillProposalCard(proposal: _proposal, onResolved: () async {}, onRunAgain: () {}),
        locale: const Locale('ar'),
      );
      expect(find.text('وافق وشغّل تاني'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  group('SkillsPage', () {
    testWidgets('lists the approved skills with Remove and AURA\'s own read only', (tester) async {
      final fake = _FakeSkills();
      await _pump(tester, fake, const SkillsPage());
      expect(find.byKey(const Key('skill-row-$_skillId')), findsOneWidget);
      expect(find.byKey(const Key('skill-row-code-review')), findsOneWidget);
      expect(find.byKey(const Key('skill-remove-$_skillId')), findsOneWidget);
      expect(find.byKey(const Key('skill-remove-code-review')), findsNothing);
      // The pending one found online waits on the same card the chat shows.
      expect(find.byKey(const Key('skill-proposal-$_proposalId')), findsOneWidget);

      await tester.tap(find.byKey(const Key('skill-remove-$_skillId')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Remove').last);
      await tester.pumpAndSettle();
      expect(fake.removed, [_skillId]);
      expect(find.byKey(const Key('skills-approved-empty')), findsOneWidget);
    });

    testWidgets('says when matching is off on the server', (tester) async {
      await _pump(tester, _FakeSkills()..matchMode = 'off', const SkillsPage());
      expect(find.byKey(const Key('skills-matching-off')), findsOneWidget);
    });
  });

  testWidgets('the skill step has its own icon', (tester) async {
    await _pump(
      tester,
      _FakeSkills(),
      StepLogPanel(
        steps: const [TurnStep(stepId: 'skill', kind: 'skill', status: 'succeeded', label: 'Using the skill: Code review')],
        live: false,
        mode: StepViewMode.normal,
        onModeChanged: (_) {},
      ),
    );
    expect(find.text('Using the skill: Code review'), findsWidgets);
    expect(find.byIcon(Icons.auto_awesome), findsOneWidget);
  });
}
