// The person's own settings for their Engineer (audit C7): how much it asks before acting
// (`/api/v3/engineering/policy`, ADR-041's review profiles) and the lessons it learned that wait for
// their approval (`/api/v3/memory/lessons`, ADR-040). The app called neither before.
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/network/aura_api_client.dart';

/// `GET/PUT /engineering/policy`.
class ReviewProfile {
  const ReviewProfile({
    required this.profile,
    required this.effective,
    required this.profiles,
    required this.autonomousEnabled,
    this.isDefault = false,
  });

  /// What the person chose (`strict`, `standard`, `autonomous`).
  final String profile;

  /// What turns run under: `autonomous` reads as `standard` where the operator has not enabled it.
  final String effective;
  final List<String> profiles;
  final bool autonomousEnabled;

  /// No choice stored: the deployment's default applies.
  final bool isDefault;

  factory ReviewProfile.fromJson(Map<String, dynamic> json) {
    final profile = json['profile']?.toString() ?? 'standard';
    final profiles = json['profiles'];
    return ReviewProfile(
      profile: profile,
      effective: json['effective']?.toString() ?? profile,
      profiles: profiles is List ? [for (final p in profiles) p.toString()] : const ['strict', 'standard', 'autonomous'],
      autonomousEnabled: json['autonomous_enabled'] == true,
      isDefault: json['source']?.toString() == 'default',
    );
  }
}

/// One lesson waiting for approval (`GET /memory/lessons`).
class PendingLesson {
  const PendingLesson({required this.id, required this.content, this.kind, this.createdAt, this.expiresAt});

  final String id;
  final String content;
  final String? kind;
  final DateTime? createdAt;
  final DateTime? expiresAt;

  factory PendingLesson.fromJson(Map<String, dynamic> json) => PendingLesson(
        id: json['id']?.toString() ?? '',
        content: json['content']?.toString() ?? '',
        kind: json['kind'] as String?,
        createdAt: DateTime.tryParse(json['created_at']?.toString() ?? ''),
        expiresAt: DateTime.tryParse(json['expires_at']?.toString() ?? ''),
      );
}

class EngineerPreferencesRepository {
  EngineerPreferencesRepository(this._api);
  final AuraApiClient _api;

  Future<ReviewProfile> reviewProfile() async =>
      ReviewProfile.fromJson(await _api.json(method: 'GET', path: '/api/v3/engineering/policy'));

  Future<ReviewProfile> setReviewProfile(String profile) async => ReviewProfile.fromJson(
        await _api.json(method: 'PUT', path: '/api/v3/engineering/policy', body: {'profile': profile}),
      );

  Future<List<PendingLesson>> pendingLessons() async {
    final decoded = await _api.json(method: 'GET', path: '/api/v3/memory/lessons');
    final rows = decoded['lessons'];
    return [
      for (final r in rows is List ? rows : const [])
        if (r is Map) PendingLesson.fromJson(r.map((k, v) => MapEntry(k.toString(), v))),
    ];
  }

  Future<void> approveLesson(String id) =>
      _api.json(method: 'POST', path: '/api/v3/memory/lessons/${Uri.encodeComponent(id)}/approve', body: const {});

  Future<void> rejectLesson(String id) =>
      _api.json(method: 'POST', path: '/api/v3/memory/lessons/${Uri.encodeComponent(id)}/reject', body: const {});
}

final engineerPreferencesRepositoryProvider = Provider<EngineerPreferencesRepository>(
  (ref) => EngineerPreferencesRepository(ref.read(auraApiClientProvider)),
);

final reviewProfileProvider = FutureProvider.autoDispose<ReviewProfile>(
  (ref) => ref.read(engineerPreferencesRepositoryProvider).reviewProfile(),
  retry: (_, _) => null,
);

final pendingLessonsProvider = FutureProvider.autoDispose<List<PendingLesson>>(
  (ref) => ref.read(engineerPreferencesRepositoryProvider).pendingLessons(),
  retry: (_, _) => null,
);
