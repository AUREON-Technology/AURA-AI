/// The one wrapper for a control that is designed but not built yet.
///
/// Such a control is visible and never looks clickable: [child] is faded, takes no pointer and no
/// keyboard focus, a screen reader hears [label] as unavailable, and hovering says why. Use this
/// rather than a `null` callback or a bespoke greyed style, so "not built yet" looks and reads the
/// same everywhere.
library;

import 'package:flutter/material.dart';

import 'package:aura_client/l10n/l10n.dart';

class AuraUnavailable extends StatelessWidget {
  const AuraUnavailable({super.key, required this.label, required this.child});

  /// What the control is, for a screen reader: [child]'s own semantics are dropped.
  final String label;

  /// The control as it will look once it exists.
  final Widget child;

  /// Material's opacity for disabled content.
  static const _disabledOpacity = 0.38;

  @override
  Widget build(BuildContext context) {
    final reason = context.l10n.ideNotAvailableYet;
    return Semantics(
      container: true,
      button: true,
      enabled: false,
      label: label,
      tooltip: reason,
      excludeSemantics: true,
      child: Tooltip(
        message: reason,
        // Outside the AbsorbPointer, so the tooltip still gets the hover the child does not.
        child: ExcludeFocus(
          child: AbsorbPointer(
            child: Opacity(opacity: _disabledOpacity, child: child),
          ),
        ),
      ),
    );
  }
}
