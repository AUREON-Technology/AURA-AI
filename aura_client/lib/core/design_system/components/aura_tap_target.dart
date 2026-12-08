import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// A custom-drawn control that behaves like a button: a keyboard focus stop (Tab / Enter / Space),
/// a pointer cursor on web and desktop, a visible focus ring, and a screen-reader button node.
///
/// A bare `GestureDetector` is none of those: it is invisible to the keyboard and to assistive
/// technology. Use this for chips, tabs and grid cells whose look is a custom `Container`; use
/// the Material buttons when a stock look will do.
class AuraTapTarget extends StatefulWidget {
  const AuraTapTarget({
    super.key,
    required this.onTap,
    required this.semanticLabel,
    required this.child,
    this.selected,
    this.borderRadius = const BorderRadius.all(Radius.circular(10)),
    this.focusColor,
  });

  final VoidCallback onTap;

  /// What a screen reader announces (the visible text alone is often not enough, e.g. a day
  /// number without its month).
  final String semanticLabel;

  /// Whether this is the chosen item of a group; null when it has no selected state.
  final bool? selected;

  final BorderRadius borderRadius;
  final Color? focusColor;
  final Widget child;

  @override
  State<AuraTapTarget> createState() => _AuraTapTargetState();
}

class _AuraTapTargetState extends State<AuraTapTarget> {
  bool _focused = false;

  @override
  Widget build(BuildContext context) {
    final ring = widget.focusColor ?? Theme.of(context).colorScheme.primary;
    return Semantics(
      button: true,
      selected: widget.selected,
      label: widget.semanticLabel,
      excludeSemantics: true,
      onTap: widget.onTap,
      child: FocusableActionDetector(
        mouseCursor: SystemMouseCursors.click,
        onShowFocusHighlight: (value) => setState(() => _focused = value),
        shortcuts: const {
          SingleActivator(LogicalKeyboardKey.enter): ActivateIntent(),
          SingleActivator(LogicalKeyboardKey.space): ActivateIntent(),
        },
        actions: {
          ActivateIntent: CallbackAction<ActivateIntent>(onInvoke: (_) {
            widget.onTap();
            return null;
          }),
        },
        child: GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTap: widget.onTap,
          child: DecoratedBox(
            position: DecorationPosition.foreground,
            decoration: BoxDecoration(
              borderRadius: widget.borderRadius,
              border: _focused ? Border.all(color: ring, width: 2) : null,
            ),
            child: widget.child,
          ),
        ),
      ),
    );
  }
}
