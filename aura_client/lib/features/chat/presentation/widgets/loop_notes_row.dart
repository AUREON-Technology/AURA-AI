import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// What the agent loop's own frames said about a finished turn (`TurnMeta.loopNotes`, built by
/// `loopFrameNote`), as short sentences under the answer: it stopped because it was repeating
/// itself, a self-check flagged issues, the context filled up, a paused step timed out, the run
/// was redirected. The notes carry slugs and counts only, so the wording lives here.
class LoopNotesRow extends StatelessWidget {
  const LoopNotesRow({super.key, required this.notes});

  final List<String> notes;

  /// One sentence per note, in the order they arrived. A note that needs no sentence (a self-check
  /// that found nothing, a slug this client does not know) is skipped rather than shown raw.
  static List<String> texts(AppLocalizations l10n, List<String> notes) {
    final out = <String>[];
    for (final note in notes) {
      final parts = note.split(':');
      final String? text;
      switch (parts.first) {
        case 'stuck':
          text = l10n.chatLoopStuck;
        case 'critic':
          final count = parts.length > 2 ? int.tryParse(parts[2]) ?? 0 : 0;
          text = count > 0 ? l10n.chatLoopCritic(count) : null;
        case 'context_pressure':
          final percent = parts.length > 1 ? int.tryParse(parts[1]) : null;
          text = percent != null && percent > 0 ? l10n.chatLoopContextPressure(percent) : null;
        case 'pause_timeout':
          text = l10n.chatLoopPauseTimeout;
        case 'redirected':
          text = l10n.chatLoopRedirected;
        default:
          text = null;
      }
      if (text != null && !out.contains(text)) out.add(text);
    }
    return out;
  }

  @override
  Widget build(BuildContext context) {
    final lines = texts(context.l10n, notes);
    if (lines.isEmpty) return const SizedBox.shrink();
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(top: AuraSpacing.xs),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          for (final line in lines)
            Padding(
              padding: const EdgeInsets.only(bottom: 2),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.info_outline, size: 14, color: palette.textSecondary),
                  const SizedBox(width: AuraSpacing.xs),
                  Expanded(
                    child: Text(line, style: TextStyle(fontSize: 12, color: palette.textSecondary)),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}
