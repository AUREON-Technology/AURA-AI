// How much the Engineer asks before acting, and the lessons it learned that wait for approval
// (audit C7). `/engineering/policy` and `/memory/lessons` had no screen before this one.
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/features/engineering/data/engineer_preferences_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Whether the server says memory is switched off: the `feature_disabled` envelope naming
/// `memory` (every current gateway), or the `memory_disabled` an older one sent.
bool isMemoryOff(AuraApiError e) =>
    e.error == 'memory_disabled' || (e.error == 'feature_disabled' && e.details['feature'] == 'memory');

class EngineerPreferencesPage extends StatelessWidget {
  const EngineerPreferencesPage({super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        title: Text(context.l10n.engineerPrefsTitle, style: Theme.of(context).textTheme.headlineMedium),
      ),
      body: ListView(
        padding: const EdgeInsets.all(AuraSpacing.lg),
        children: const [
          ReviewProfileCard(),
          SizedBox(height: AuraSpacing.lg),
          PendingLessonsCard(),
        ],
      ),
    );
  }
}

String reviewProfileLabel(BuildContext context, String profile) => switch (profile) {
      'strict' => context.l10n.reviewProfileStrict,
      'standard' => context.l10n.reviewProfileStandard,
      'autonomous' => context.l10n.reviewProfileAutonomous,
      _ => profile,
    };

String _reviewProfileHelp(BuildContext context, String profile) => switch (profile) {
      'strict' => context.l10n.reviewProfileStrictHelp,
      'standard' => context.l10n.reviewProfileStandardHelp,
      'autonomous' => context.l10n.reviewProfileAutonomousHelp,
      _ => '',
    };

class ReviewProfileCard extends ConsumerStatefulWidget {
  const ReviewProfileCard({super.key});

  @override
  ConsumerState<ReviewProfileCard> createState() => _ReviewProfileCardState();
}

class _ReviewProfileCardState extends ConsumerState<ReviewProfileCard> {
  bool _saving = false;

  Future<void> _choose(String profile) async {
    final l10n = context.l10n;
    setState(() => _saving = true);
    try {
      await ref.read(engineerPreferencesRepositoryProvider).setReviewProfile(profile);
      ref.invalidate(reviewProfileProvider);
      if (mounted) AuraSnackbar.show(context, message: l10n.reviewProfileSaved, kind: AuraSnackbarKind.success);
    } catch (e) {
      if (!mounted) return;
      final message = e is AuraApiError && e.error == 'autonomy_not_enabled'
          ? l10n.reviewProfileAutonomousOff
          : AuraFailure.from(e).message;
      AuraSnackbar.show(context, message: message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final state = ref.watch(reviewProfileProvider);
    return AuraCard(
      key: const Key('review-profile'),
      child: state.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          compact: true,
          onRetry: () => ref.invalidate(reviewProfileProvider),
        ),
        data: (p) => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(l10n.reviewProfileTitle, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: AuraSpacing.xs),
            Text(l10n.reviewProfileExplainer, style: Theme.of(context).textTheme.bodySmall),
            const SizedBox(height: AuraSpacing.sm),
            // Its own Material: AuraCard paints a DecoratedBox, which would hide the tiles' ink.
            Material(
              type: MaterialType.transparency,
              child: RadioGroup<String>(
                groupValue: p.profile,
                onChanged: (v) {
                  if (v != null && v != p.profile && !_saving) _choose(v);
                },
                child: Column(
                  children: [
                    for (final option in p.profiles)
                      RadioListTile<String>(
                        key: Key('review-profile-$option'),
                        contentPadding: EdgeInsets.zero,
                        value: option,
                        enabled: !_saving && !(option == 'autonomous' && !p.autonomousEnabled),
                        title: Text(reviewProfileLabel(context, option)),
                        subtitle: Text(
                          option == 'autonomous' && !p.autonomousEnabled
                              ? l10n.reviewProfileAutonomousOff
                              : _reviewProfileHelp(context, option),
                        ),
                      ),
                  ],
                ),
              ),
            ),
            if (p.profile != p.effective) ...[
              const SizedBox(height: AuraSpacing.xs),
              Text(
                l10n.reviewProfileRunsAs(reviewProfileLabel(context, p.profile), reviewProfileLabel(context, p.effective)),
                key: const Key('review-profile-effective'),
                style: TextStyle(fontSize: 12, color: palette.warning),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class PendingLessonsCard extends ConsumerStatefulWidget {
  const PendingLessonsCard({super.key});

  @override
  ConsumerState<PendingLessonsCard> createState() => _PendingLessonsCardState();
}

class _PendingLessonsCardState extends ConsumerState<PendingLessonsCard> {
  final Set<String> _busy = {};

  Future<void> _decide(PendingLesson lesson, {required bool approve}) async {
    final l10n = context.l10n;
    setState(() => _busy.add(lesson.id));
    try {
      final repo = ref.read(engineerPreferencesRepositoryProvider);
      await (approve ? repo.approveLesson(lesson.id) : repo.rejectLesson(lesson.id));
      ref.invalidate(pendingLessonsProvider);
      if (mounted) {
        AuraSnackbar.show(
          context,
          message: approve ? l10n.lessonApproved : l10n.lessonRejected,
          kind: AuraSnackbarKind.success,
        );
      }
    } catch (e) {
      // Already decided elsewhere (another device): the list is simply stale.
      if (e is AuraApiError && e.statusCode == 404) ref.invalidate(pendingLessonsProvider);
      if (mounted) AuraSnackbar.show(context, message: AuraFailure.from(e).message, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _busy.remove(lesson.id));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final lessons = ref.watch(pendingLessonsProvider);
    return AuraCard(
      key: const Key('pending-lessons'),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(l10n.lessonsTitle, style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: AuraSpacing.xs),
          Text(l10n.lessonsExplainer, style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: AuraSpacing.md),
          lessons.when(
            loading: () => const Center(child: CircularProgressIndicator()),
            error: (e, _) => e is AuraApiError && isMemoryOff(e)
                ? Text(l10n.lessonsUnavailable, style: Theme.of(context).textTheme.bodyMedium)
                : AuraFailureView(
                    failure: AuraFailure.from(e),
                    compact: true,
                    onRetry: () => ref.invalidate(pendingLessonsProvider),
                  ),
            data: (rows) => rows.isEmpty
                ? Text(l10n.lessonsEmpty, key: const Key('lessons-empty'), style: Theme.of(context).textTheme.bodyMedium)
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      for (final lesson in rows)
                        Container(
                          key: Key('lesson-${lesson.id}'),
                          margin: const EdgeInsets.only(bottom: AuraSpacing.sm),
                          padding: const EdgeInsets.all(AuraSpacing.md),
                          decoration: BoxDecoration(
                            border: Border.all(color: palette.border),
                            borderRadius: BorderRadius.circular(AuraRadius.md),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              SelectableText(lesson.content, style: Theme.of(context).textTheme.bodyMedium),
                              if (lesson.expiresAt != null) ...[
                                const SizedBox(height: AuraSpacing.xs),
                                Text(
                                  l10n.lessonExpires(
                                    MaterialLocalizations.of(context).formatMediumDate(lesson.expiresAt!.toLocal()),
                                  ),
                                  style: TextStyle(fontSize: 12, color: palette.textSecondary),
                                ),
                              ],
                              const SizedBox(height: AuraSpacing.sm),
                              Wrap(
                                spacing: AuraSpacing.sm,
                                children: [
                                  AuraButton(
                                    key: Key('lesson-approve-${lesson.id}'),
                                    label: l10n.lessonApprove,
                                    icon: Icons.check,
                                    loading: _busy.contains(lesson.id),
                                    onPressed: _busy.contains(lesson.id) ? null : () => _decide(lesson, approve: true),
                                  ),
                                  AuraButton(
                                    key: Key('lesson-reject-${lesson.id}'),
                                    label: l10n.lessonReject,
                                    icon: Icons.close,
                                    variant: AuraButtonVariant.secondary,
                                    onPressed: _busy.contains(lesson.id) ? null : () => _decide(lesson, approve: false),
                                  ),
                                ],
                              ),
                            ],
                          ),
                        ),
                    ],
                  ),
          ),
        ],
      ),
    );
  }
}
