// Audit C7: the Engineer's review profile (`/engineering/policy`) and the lessons waiting for
// approval (`/memory/lessons`), driven against a fake repository.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/engineering/data/engineer_preferences_repository.dart';
import 'package:aura_client/features/engineering/presentation/engineer_preferences_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeRepo implements EngineerPreferencesRepository {
  ReviewProfile profile = const ReviewProfile(
    profile: 'standard',
    effective: 'standard',
    profiles: ['strict', 'standard', 'autonomous'],
    autonomousEnabled: false,
    isDefault: true,
  );
  List<PendingLesson> lessons = [
    PendingLesson(
      id: 'l1',
      content: 'Run the tests with -q in this repository.',
      expiresAt: DateTime.utc(2026, 12, 31),
    ),
    const PendingLesson(id: 'l2', content: 'The main branch is protected.'),
  ];
  Object? lessonsError;
  final List<String> profileWrites = [];
  final List<String> approved = [];
  final List<String> rejected = [];

  @override
  Future<ReviewProfile> reviewProfile() async => profile;

  @override
  Future<ReviewProfile> setReviewProfile(String value) async {
    profileWrites.add(value);
    profile = ReviewProfile(
      profile: value,
      effective: value,
      profiles: profile.profiles,
      autonomousEnabled: profile.autonomousEnabled,
    );
    return profile;
  }

  @override
  Future<List<PendingLesson>> pendingLessons() async {
    if (lessonsError != null) throw lessonsError!;
    return lessons;
  }

  @override
  Future<void> approveLesson(String id) async {
    approved.add(id);
    lessons = lessons.where((l) => l.id != id).toList();
  }

  @override
  Future<void> rejectLesson(String id) async {
    rejected.add(id);
    lessons = lessons.where((l) => l.id != id).toList();
  }
}

Future<void> _pump(WidgetTester tester, _FakeRepo repo) async {
  tester.view.physicalSize = const Size(1200, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(
    ProviderScope(
      overrides: [engineerPreferencesRepositoryProvider.overrideWithValue(repo)],
      child: MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: const EngineerPreferencesPage(),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('choosing Strict saves it', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);

    await tester.tap(find.byKey(const Key('review-profile-strict')));
    await tester.pumpAndSettle();

    expect(repo.profileWrites, ['strict']);
    expect(find.text('Saved. New Engineer turns use it.'), findsOneWidget);
  });

  testWidgets('Autonomous cannot be chosen where the server has not enabled it', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);

    final tile = tester.widget<RadioListTile<String>>(find.byKey(const Key('review-profile-autonomous')));
    expect(tile.enabled, isFalse);
    expect(find.text('Not enabled on this server.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('review-profile-autonomous')));
    await tester.pumpAndSettle();
    expect(repo.profileWrites, isEmpty);
  });

  testWidgets('a stored Autonomous that the server ignores says what turns run as', (tester) async {
    final repo = _FakeRepo()
      ..profile = const ReviewProfile(
        profile: 'autonomous',
        effective: 'standard',
        profiles: ['strict', 'standard', 'autonomous'],
        autonomousEnabled: false,
      );
    await _pump(tester, repo);
    expect(find.byKey(const Key('review-profile-effective')), findsOneWidget);
    expect(find.textContaining('works as Standard'), findsOneWidget);
  });

  testWidgets('lessons are listed and can be approved or discarded', (tester) async {
    final repo = _FakeRepo();
    await _pump(tester, repo);

    expect(find.text('Run the tests with -q in this repository.'), findsOneWidget);
    expect(find.textContaining('unless you approve it'), findsOneWidget);

    await tester.tap(find.byKey(const Key('lesson-approve-l1')));
    await tester.pumpAndSettle();
    expect(repo.approved, ['l1']);
    expect(find.text('Run the tests with -q in this repository.'), findsNothing);

    await tester.tap(find.byKey(const Key('lesson-reject-l2')));
    await tester.pumpAndSettle();
    expect(repo.rejected, ['l2']);
    expect(find.byKey(const Key('lessons-empty')), findsOneWidget);
  });

  testWidgets('a server without memory says lessons are unavailable', (tester) async {
    final repo = _FakeRepo()
      ..lessonsError = const AuraApiError(
          error: 'memory_disabled', message: 'memory_disabled', retryable: false, statusCode: 503);
    await _pump(tester, repo);
    expect(find.text('Lessons are not available on this server.'), findsOneWidget);
  });

  testWidgets('the feature_disabled envelope naming memory reads the same way', (tester) async {
    final repo = _FakeRepo()
      ..lessonsError = const AuraApiError(
          error: 'feature_disabled',
          message: 'memory is not enabled on this install',
          retryable: false,
          statusCode: 503,
          details: {'feature': 'memory'});
    await _pump(tester, repo);
    expect(find.text('Lessons are not available on this server.'), findsOneWidget);
  });

  test('only memory being off hides the lessons card', () {
    AuraApiError off(String feature) => AuraApiError(
        error: 'feature_disabled', message: 'm', retryable: false, statusCode: 503, details: {'feature': feature});
    expect(isMemoryOff(off('memory')), isTrue);
    expect(isMemoryOff(off('cag')), isFalse);
  });

  test('ReviewProfile reads the server body', () {
    final p = ReviewProfile.fromJson({
      'profile': 'autonomous',
      'source': 'user',
      'profiles': ['strict', 'standard', 'autonomous'],
      'autonomous_enabled': false,
      'effective': 'standard',
    });
    expect(p.profile, 'autonomous');
    expect(p.effective, 'standard');
    expect(p.isDefault, isFalse);
  });
}
