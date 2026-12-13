import 'package:flutter/material.dart';

import '../aura_palette.dart';
import '../tokens.dart';

/// What a status means, which picks its colour. Each maps to one palette role, so a status reads
/// the same on every screen and in both themes.
enum AuraStatusTone {
  /// Running now (an answer streaming, an agent working).
  working,

  /// Waiting on the person: an approval or a choice. Not a warning: nothing is wrong yet.
  attention,

  /// Finished as asked.
  success,

  /// Ended with an error.
  danger,

  /// Ended early or set aside, with nothing wrong (stopped, archived).
  neutral,
}

/// A small dot and label for a status: a session in a list, a run, a step. The label is the
/// text a screen reader reads, so it must say the status in words; the colour only repeats it.
class AuraStatusBadge extends StatelessWidget {
  const AuraStatusBadge({super.key, required this.label, required this.tone, this.pulse = false});

  final String label;
  final AuraStatusTone tone;

  /// Draws the dot as a ring while something is in progress. Respects reduced motion by never
  /// animating: the ring itself is the signal.
  final bool pulse;

  static Color colorFor(AuraPalette palette, AuraStatusTone tone) => switch (tone) {
        AuraStatusTone.working => palette.info,
        AuraStatusTone.attention => palette.pending,
        AuraStatusTone.success => palette.success,
        AuraStatusTone.danger => palette.danger,
        AuraStatusTone.neutral => palette.textSecondary,
      };

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final color = colorFor(palette, tone);
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 8,
          height: 8,
          decoration: BoxDecoration(
            shape: BoxShape.circle,
            color: pulse ? Colors.transparent : color,
            border: pulse ? Border.all(color: color, width: 2) : null,
          ),
        ),
        const SizedBox(width: AuraSpacing.xs + 2),
        Flexible(
          child: Text(
            label,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(color: color, fontSize: 12, fontWeight: FontWeight.w600),
          ),
        ),
      ],
    );
  }
}
