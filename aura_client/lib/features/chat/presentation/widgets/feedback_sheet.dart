import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/chat/data/feedback_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

Future<void> showFeedbackSheet({
  required BuildContext context,
  required WidgetRef ref,
  required String turnId,
  String? prompt,
  String? response,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    showDragHandle: true,
    builder: (_) => _FeedbackSheet(ref: ref, turnId: turnId, prompt: prompt, response: response),
  );
}

/// The sheet owns its text controllers: they are disposed with the widget, after the closing
/// animation, not when the route's future completes (which is when it starts).
class _FeedbackSheet extends StatefulWidget {
  const _FeedbackSheet({required this.ref, required this.turnId, this.prompt, this.response});

  final WidgetRef ref;
  final String turnId;
  final String? prompt;
  final String? response;

  @override
  State<_FeedbackSheet> createState() => _FeedbackSheetState();
}

class _FeedbackSheetState extends State<_FeedbackSheet> {
  final _correction = TextEditingController();
  final _comment = TextEditingController();
  var _rating = 5;

  @override
  void dispose() {
    _correction.dispose();
    _comment.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    try {
      await widget.ref.read(feedbackRepositoryProvider).submit(
            turnId: widget.turnId,
            rating: _rating,
            correction: _correction.text.trim(),
            comment: _comment.text,
            prompt: widget.prompt,
            response: widget.response,
          );
      if (mounted) {
        Navigator.of(context).pop();
        AuraSnackbar.show(
          context,
          message: context.l10n.chatFeedbackSent,
          kind: AuraSnackbarKind.success,
        );
      }
    } on AuraApiError catch (e) {
      if (mounted) {
        AuraSnackbar.show(
          context,
          message: e.message,
          kind: AuraSnackbarKind.error,
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final bottom = MediaQuery.viewInsetsOf(context).bottom;
    return Padding(
      padding: EdgeInsets.fromLTRB(
        AuraSpacing.xl,
        AuraSpacing.md,
        AuraSpacing.xl,
        AuraSpacing.xl + bottom,
      ),
      // Scrolls: with two fields and the keyboard up, a short phone has no room for all of it.
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(context.l10n.chatRateAnswer, style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: AuraSpacing.md),
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                for (var i = 1; i <= 5; i++)
                  IconButton(
                    tooltip: context.l10n.chatRatingStar(i, 5),
                    onPressed: () => setState(() => _rating = i),
                    icon: Icon(
                      i <= _rating ? Icons.star : Icons.star_border,
                      color: AuraPalette.of(context).warning,
                    ),
                  ),
              ],
            ),
            AuraTextField(
              controller: _correction,
              label: context.l10n.chatFeedbackCorrection,
              maxLines: 3,
            ),
            const SizedBox(height: AuraSpacing.md),
            // A note about the answer, kept beside the rating. The field above is what the answer
            // should have said, which curation can train on; this one is only ever a comment.
            AuraTextField(
              key: const Key('feedback-comment'),
              controller: _comment,
              label: context.l10n.chatFeedbackComment,
              maxLines: 2,
              maxLength: kFeedbackCommentMax,
            ),
            const SizedBox(height: AuraSpacing.lg),
            AuraButton(
              label: context.l10n.chatFeedbackSend,
              expand: true,
              onPressed: _send,
            ),
          ],
        ),
      ),
    );
  }
}
