import 'package:flutter/material.dart';

import '../aura_palette.dart';
import '../tokens.dart';

/// The wide-window workspace: a list of sessions on the start side, the conversation in the
/// middle, and an optional inspector on the end side that opens and closes without moving the
/// conversation's own scroll position. Narrow windows do not use it: a phone keeps the drawer.
///
/// The shell only lays out. What each pane shows, and whether the inspector is open, belong to
/// the page that builds it.
class AuraWorkspaceShell extends StatelessWidget {
  const AuraWorkspaceShell({
    super.key,
    required this.sidebar,
    required this.center,
    this.inspector,
    this.inspectorOpen = false,
    this.inspectorWidth = defaultInspectorWidth,
  });

  static const double defaultInspectorWidth = 320;

  /// Below this width the inspector would squeeze the conversation under a readable column, so
  /// it is not offered at all.
  static const double minWidthForInspector = 1100;

  final Widget sidebar;
  final Widget center;
  final Widget? inspector;
  final bool inspectorOpen;
  final double inspectorWidth;

  /// Whether a window of [width] has room for the inspector beside the conversation.
  static bool fitsInspector(double width) => width >= minWidthForInspector;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final showInspector =
        inspector != null && inspectorOpen && fitsInspector(MediaQuery.sizeOf(context).width);
    return Row(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        sidebar,
        VerticalDivider(width: 1, thickness: 1, color: palette.border),
        Expanded(child: center),
        if (showInspector) ...[
          VerticalDivider(width: 1, thickness: 1, color: palette.border),
          SizedBox(
            key: const ValueKey('aura-workspace-inspector'),
            width: inspectorWidth,
            child: ColoredBox(color: palette.panel, child: inspector),
          ),
        ],
      ],
    );
  }
}

/// One titled block of an inspector: a heading and its content, spaced the same everywhere.
class AuraInspectorSection extends StatelessWidget {
  const AuraInspectorSection({super.key, required this.title, required this.child});

  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: AuraSpacing.xl),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Semantics(
            header: true,
            child: Text(
              title,
              style: TextStyle(
                color: palette.textSecondary,
                fontSize: 11,
                fontWeight: FontWeight.bold,
                letterSpacing: 1.2,
              ),
            ),
          ),
          const SizedBox(height: AuraSpacing.sm),
          child,
        ],
      ),
    );
  }
}

/// A label and a value on one line, for facts in an inspector section (tokens used, a model).
class AuraInspectorFact extends StatelessWidget {
  const AuraInspectorFact({super.key, required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Text(label, style: TextStyle(color: palette.textSecondary, fontSize: 13)),
          ),
          const SizedBox(width: AuraSpacing.sm),
          Flexible(
            child: Text(
              value,
              textAlign: TextAlign.end,
              style: TextStyle(color: palette.textPrimary, fontSize: 13, fontWeight: FontWeight.w600),
            ),
          ),
        ],
      ),
    );
  }
}
