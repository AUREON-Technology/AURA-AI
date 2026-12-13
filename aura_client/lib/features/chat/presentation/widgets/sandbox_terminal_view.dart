import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

/// A terminal-styled monospace block. Used two ways: rendering a `run_command` confirmation's
/// proposed command (before it has run, so there is no output yet -- pass [body] as the command
/// itself), and rendering a completed run's captured stdout/stderr from an `EngineerRun`'s
/// `sandbox_transcript` (Engineer Task History). The dark terminal look stays constant in both
/// contexts because "this is raw command text" is the thing being communicated either way.
class SandboxTerminalView extends StatelessWidget {
  const SandboxTerminalView({
    super.key,
    required this.body,
    this.commandLabel,
    this.maxLines = 200,
    this.wrap = false,
  });

  /// The command about to run, or the full transcript (command + stdout/stderr) already run.
  final String body;

  /// Shown as a `$ <label>` prompt line above [body], when the caller already has the command
  /// text separate from the transcript (e.g. a pending confirmation, where [body] duplicates
  /// [commandLabel] and this can be omitted).
  final String? commandLabel;

  final int maxLines;

  /// Wrap long lines onto the next line instead of scrolling them sideways. A command someone is
  /// asked to approve must never end past the edge with nothing to show it is cut off (audit C1),
  /// so the approval card sets this; a transcript keeps its columns and scrolls.
  final bool wrap;

  @override
  Widget build(BuildContext context) {
    final lines = body.split('\n');
    final truncated = lines.length > maxLines;
    final visible = truncated ? lines.take(maxLines).toList() : lines;

    // Code is code in every language: under an RTL locale the bidi algorithm would otherwise
    // reorder `./run.sh --force;` into something that is not the command (audit C1).
    return LtrContent(
      child: Container(
        margin: const EdgeInsets.only(top: AuraSpacing.xs),
        width: double.infinity,
        decoration: BoxDecoration(
          color: const Color(0xFF14161B),
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          border: Border.all(color: Colors.white.withValues(alpha: 0.08)),
        ),
        padding: const EdgeInsets.all(AuraSpacing.sm),
        child: LayoutBuilder(
          builder: (context, constraints) {
            final column = Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              mainAxisSize: MainAxisSize.min,
              children: [
                if (commandLabel != null)
                  Text(
                    '\$ $commandLabel',
                    style: const TextStyle(
                      fontFamily: 'Courier',
                      fontSize: 12,
                      color: Color(0xFF9CDCFE),
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                for (final line in visible)
                  Text(
                    line,
                    style: const TextStyle(
                      fontFamily: 'Courier',
                      fontSize: 12,
                      color: Color(0xFFD4D4D4),
                      height: 1.4,
                    ),
                  ),
                if (truncated)
                  Padding(
                    padding: const EdgeInsets.only(top: AuraSpacing.xs),
                    child: Text(
                      context.l10n.chatMoreLines(lines.length - maxLines),
                      style: const TextStyle(fontSize: 11, color: Color(0xFF808080)),
                    ),
                  ),
              ],
            );
            if (wrap) return column;
            // Sized to this block, not the screen: a minimum of the screen's width made the
            // block wider than its card, so the tail of a line sat clipped with no affordance.
            return SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: ConstrainedBox(
                constraints: BoxConstraints(minWidth: constraints.maxWidth),
                child: column,
              ),
            );
          },
        ),
      ),
    );
  }
}
