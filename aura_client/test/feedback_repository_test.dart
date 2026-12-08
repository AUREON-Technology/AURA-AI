import 'dart:convert';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/features/chat/data/feedback_repository.dart';
import 'package:aura_client/features/chat/presentation/widgets/feedback_sheet.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:drift/native.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _StubTokenManager extends TokenManager {
  _StubTokenManager(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  test('submit POSTs /api/v3/feedback and caches the correction locally', () async {
    await EncryptionService.init();
    final db = AppDatabase.forTesting(NativeDatabase.memory());
    http.Request? recorded;
    final httpClient = MockClient((request) async {
      recorded = request;
      return http.Response('{"recorded":true}', 200);
    });

    final container = ProviderContainer(
      overrides: [
        databaseProvider.overrideWith((ref) {
          ref.onDispose(db.close);
          return db;
        }),
        tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
        auraApiClientProvider.overrideWith(
          (ref) => AuraApiClient(ref, httpClient: httpClient),
        ),
      ],
    );
    addTearDown(container.dispose);

    await container.read(feedbackRepositoryProvider).submit(
          turnId: 'turn-1',
          rating: 4,
          correction: 'Say Cairo, not Egypt only.',
          response: 'You live in Egypt.',
        );

    expect(recorded!.method, 'POST');
    expect(recorded!.url.path, '/api/v3/feedback');
    final body = jsonDecode(recorded!.body) as Map<String, dynamic>;
    expect(body['turn_id'], 'turn-1');
    expect(body['rating'], 4);
    expect(body['correction'], 'Say Cairo, not Egypt only.');

    final logs = await db.select(db.learningLogs).get();
    expect(logs, hasLength(1));
    expect(logs.first.rating, 4);
    expect(logs.first.correction, 'Say Cairo, not Egypt only.');
  });

  group('comment (FeedbackRequest.comment)', () {
    late AppDatabase db;
    late List<Map<String, dynamic>> bodies;

    ProviderContainer containerWithServer() {
      bodies = [];
      final container = ProviderContainer(
        overrides: [
          databaseProvider.overrideWith((ref) {
            ref.onDispose(db.close);
            return db;
          }),
          tokenManagerProvider.overrideWith((ref) => _StubTokenManager(ref)),
          auraApiClientProvider.overrideWith(
            (ref) => AuraApiClient(ref, httpClient: MockClient((request) async {
              bodies.add(jsonDecode(request.body) as Map<String, dynamic>);
              return http.Response('{"recorded":true}', 200);
            })),
          ),
        ],
      );
      addTearDown(container.dispose);
      return container;
    }

    setUp(() async {
      await EncryptionService.init();
      db = AppDatabase.forTesting(NativeDatabase.memory());
    });

    test('a comment is sent beside the rating, trimmed, and is not the correction', () async {
      final container = containerWithServer();
      await container.read(feedbackRepositoryProvider).submit(
            turnId: 't1',
            rating: 2,
            correction: 'It is Cairo.',
            comment: '  Too long-winded. ',
          );
      expect(bodies.single['comment'], 'Too long-winded.');
      expect(bodies.single['correction'], 'It is Cairo.');
    });

    test('no comment, or a blank one, leaves the key out, so the body is what it was', () async {
      final container = containerWithServer();
      final repo = container.read(feedbackRepositoryProvider);
      await repo.submit(turnId: 't1', rating: 5);
      await repo.submit(turnId: 't2', rating: 5, comment: '   ');
      expect(bodies[0].containsKey('comment'), isFalse);
      expect(bodies[1].containsKey('comment'), isFalse);
    });

    testWidgets('the sheet has a comment field next to the correction and sends both', (tester) async {
      final container = containerWithServer();
      tester.view.physicalSize = const Size(900, 1600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      await tester.pumpWidget(UncontrolledProviderScope(
        container: container,
        child: MaterialApp(
          theme: AuraThemeV2.light,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: Consumer(
              builder: (context, ref, _) => TextButton(
                onPressed: () => showFeedbackSheet(context: context, ref: ref, turnId: 'turn-9', prompt: 'p', response: 'r'),
                child: const Text('open'),
              ),
            ),
          ),
        ),
      ));
      await tester.tap(find.text('open'));
      await tester.pumpAndSettle();

      final comment = find.byKey(const Key('feedback-comment'));
      expect(comment, findsOneWidget);
      await tester.enterText(comment, 'Please be shorter');
      await tester.tap(find.text('Send feedback'));
      await tester.pumpAndSettle();

      expect(bodies.single['turn_id'], 'turn-9');
      expect(bodies.single['comment'], 'Please be shorter');
      expect(bodies.single.containsKey('correction'), isFalse, reason: 'an empty correction is not sent');
      await tester.pumpWidget(const SizedBox());
      await tester.pump(const Duration(seconds: 1));
    });
  });
}
