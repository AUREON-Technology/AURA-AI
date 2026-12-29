// What a coding turn came to, on one card: the files it changed with their line counts, how its last
// test run ended, whether it opened a pull request, and what to do next (Review changes, Draft pull
// request). The same card for a session in the cloud, on this person's computer, and followed from the
// desktop app.
//
// Every figure is one the server or the desktop app reported. A line with nothing behind it is not
// shown: no test line means that no test run was reported, never that the tests passed.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/files_changed_card.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_messages.dart'
    show addedCount, removedCount, showStepChangeSheet;
import 'package:aura_client/l10n/l10n.dart';

const _pullRequestTool = 'github_create_draft_pull_request';

/// The files shown before "and N more files".
const _maxFiles = 6;

/// The last test run of [steps] that gave figures, or null.
StepTests? lastTests(List<TurnStep> steps) => steps.map((s) => s.tests).whereType<StepTests>().lastOrNull;

/// Whether a step of [steps] opened a draft pull request.
bool openedPullRequest(List<TurnStep> steps) =>
    steps.any((s) => s.tool == _pullRequestTool && (s.status == 'succeeded' || s.status == 'done'));

class TurnResultCard extends StatelessWidget {
  const TurnResultCard({
    super.key,
    required this.files,
    this.tests,
    this.pullRequestOpened = false,
    this.onOpenFile,
    this.onReview,
    this.onDraftPullRequest,
  });

  /// The result of a turn's [steps]. Files open the change their step carried.
  TurnResultCard.ofSteps(
    List<TurnStep> steps, {
    super.key,
    this.onOpenFile,
    this.onReview,
    this.onDraftPullRequest,
  })  : files = changedFiles(steps),
        tests = lastTests(steps),
        pullRequestOpened = openedPullRequest(steps);

  final List<ChangedFile> files;
  final StepTests? tests;
  final bool pullRequestOpened;

  /// Opens one file; without it a file opens the change its step carried, if there is one.
  final void Function(ChangedFile file)? onOpenFile;

  /// Opens every change; without it the changes the steps carried open in a sheet.
  final VoidCallback? onReview;

  /// Asks the Engineer to open a draft pull request; null where it cannot be asked now.
  final VoidCallback? onDraftPullRequest;

  @override
  Widget build(BuildContext context) {
    final tests = this.tests;
    if (files.isEmpty && tests == null && !pullRequestOpened) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final code = AuraTypography.code(palette, fontSize: 12);
    final strong = TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: palette.textPrimary);
    final review = onReview ??
        (files.any((f) => f.diffs.isNotEmpty) ? () => showAllChanges(context, files) : null);
    final draft = pullRequestOpened ? null : onDraftPullRequest;

    Widget counts(int added, int removed) => Directionality(
          textDirection: TextDirection.ltr,
          child: Text.rich(
            TextSpan(children: [
              if (added > 0) TextSpan(text: addedCount(added), style: TextStyle(color: palette.success)),
              if (added > 0 && removed > 0) const TextSpan(text: ' '),
              if (removed > 0) TextSpan(text: removedCount(removed), style: TextStyle(color: palette.danger)),
            ]),
            style: code,
          ),
        );

    Widget line(IconData icon, Color color, String text, Key key) => Padding(
          padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs),
          child: Row(
            children: [
              Icon(icon, size: 16, color: color),
              const SizedBox(width: AuraSpacing.sm),
              Expanded(child: Text(text, key: key, style: TextStyle(fontSize: 13, color: palette.textPrimary))),
            ],
          ),
        );

    return Container(
      key: const Key('turn-result-card'),
      width: double.infinity,
      margin: const EdgeInsets.only(top: AuraSpacing.sm),
      padding: const EdgeInsets.all(AuraSpacing.md),
      decoration: BoxDecoration(
        color: palette.surface,
        borderRadius: BorderRadius.circular(AuraRadius.md),
        border: Border.all(color: palette.border),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          if (files.isNotEmpty) ...[
            Row(
              children: [
                Icon(Icons.difference_outlined, size: 16, color: palette.textSecondary),
                const SizedBox(width: AuraSpacing.sm),
                Expanded(child: Text(l10n.chatFilesChangedCount(files.length), style: strong)),
                counts(
                  files.fold(0, (total, f) => total + f.added),
                  files.fold(0, (total, f) => total + f.removed),
                ),
              ],
            ),
            for (final f in files.take(_maxFiles))
              InkWell(
                key: Key('turn-result-file-${f.path}'),
                borderRadius: BorderRadius.circular(AuraRadius.sm),
                onTap: onOpenFile != null
                    ? () => onOpenFile!(f)
                    : (f.diffs.isEmpty
                        ? null
                        : () => showStepChangeSheet(context, path: f.path, diff: f.diffs.join('\n'))),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: AuraSpacing.xs + 2),
                  child: Row(
                    children: [
                      // A path is Latin text: it reads left to right in Arabic too.
                      Expanded(
                        child: Text(
                          f.path,
                          textDirection: TextDirection.ltr,
                          textAlign: Directionality.of(context) == TextDirection.rtl ? TextAlign.end : TextAlign.start,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: code.copyWith(color: palette.textPrimary),
                        ),
                      ),
                      const SizedBox(width: AuraSpacing.sm),
                      counts(f.added, f.removed),
                    ],
                  ),
                ),
              ),
            if (files.length > _maxFiles)
              Text(
                l10n.codeMoreFiles(files.length - _maxFiles),
                key: const Key('turn-result-more'),
                style: TextStyle(fontSize: 12, color: palette.textSecondary),
              ),
          ],
          if (tests != null)
            tests.failed > 0
                ? line(Icons.cancel_outlined, palette.danger,
                    l10n.codeTestsFailed(tests.failed, tests.failed + tests.passed), const Key('turn-result-tests'))
                : line(Icons.check_circle_outline, palette.success, l10n.codeTestsPassed(tests.passed),
                    const Key('turn-result-tests')),
          if (pullRequestOpened)
            line(Icons.merge_type, palette.success, l10n.codePullRequestOpened, const Key('turn-result-pr')),
          if (files.isNotEmpty && (review != null || draft != null))
            Padding(
              padding: const EdgeInsets.only(top: AuraSpacing.sm),
              child: Wrap(
                spacing: AuraSpacing.sm,
                runSpacing: AuraSpacing.sm,
                children: [
                  if (review != null)
                    // As wide as its words, so the two sit side by side where they fit.
                    IntrinsicWidth(
                      child: AuraButton(
                        key: const Key('turn-result-review'),
                        label: l10n.codeReviewChanges,
                        onPressed: review,
                      ),
                    ),
                  if (draft != null)
                    IntrinsicWidth(
                      child: AuraButton(
                        key: const Key('turn-result-draft-pr'),
                        label: l10n.codeDraftPullRequest,
                        variant: AuraButtonVariant.secondary,
                        onPressed: draft,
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
