import 'package:drift/drift.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:uuid/uuid.dart';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/network/aura_api_client.dart';

/// The backend's limit for `FeedbackRequest.comment` (`aura_core/api/v3.py`).
const kFeedbackCommentMax = 2000;

class FeedbackRepository {
  final AppDatabase _db;
  final AuraApiClient _api;
  final _uuid = const Uuid();

  FeedbackRepository(this._db, this._api);

  Stream<List<LearningLog>> watchLocal() {
    return (_db.select(_db.learningLogs)
          ..orderBy([
            (t) => OrderingTerm(expression: t.createdAt, mode: OrderingMode.desc),
          ]))
        .watch();
  }

  Future<void> submit({
    required String turnId,
    required int rating,
    String? correction,
    // A free-text note about the answer (`FeedbackRequest.comment`, at most [kFeedbackCommentMax]).
    // Not the same as [correction]: that is what the answer should have said, and curation trains
    // on it; a comment is only recorded beside the rating.
    String? comment,
    String? prompt,
    String? response,
  }) async {
    await _api.json(
      method: 'POST',
      path: '/api/v3/feedback',
      body: {
        'turn_id': turnId,
        'rating': rating,
        if (correction != null && correction.isNotEmpty) 'correction': correction,
        if (comment != null && comment.trim().isNotEmpty) 'comment': comment.trim(),
        if (prompt != null && prompt.isNotEmpty) 'prompt': prompt,
        if (response != null && response.isNotEmpty) 'response': response,
      },
    );
    await _db.into(_db.learningLogs).insert(
      LearningLogsCompanion.insert(
        id: _uuid.v4(),
        prompt: prompt ?? '',
        response: response ?? '',
        rating: rating,
        correction: Value(correction),
        modelUsed: const Value('server'),
        createdAt: DateTime.now(),
      ),
    );
  }
}

final feedbackRepositoryProvider = Provider<FeedbackRepository>((ref) {
  return FeedbackRepository(
    ref.watch(databaseProvider),
    ref.watch(auraApiClientProvider),
  );
});

final localFeedbackStreamProvider =
    StreamProvider.autoDispose<List<LearningLog>>((ref) {
  return ref.watch(feedbackRepositoryProvider).watchLocal();
});
