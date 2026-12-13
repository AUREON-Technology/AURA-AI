import 'package:flutter/material.dart';
import '../aura_palette.dart';
import '../tokens.dart';

/// Title + optional trailing action, used to head every card/section.
/// Replaces the `Row(mainAxisAlignment: spaceBetween, children: [Text(...),
/// TextButton(...)])` block duplicated in nearly every V1 card builder.
class AuraSectionHeader extends StatelessWidget {
  final String title;
  final String? actionLabel;
  final VoidCallback? onAction;

  /// Draws [title] as a small uppercase overline in the secondary text colour, with letter
  /// spacing (the navy design's "ACTIVE", "EARLIER", "APPROVALS" headers) instead of a
  /// title-small heading. Uppercasing leaves scripts without case, such as Arabic, unchanged.
  final bool overline;

  const AuraSectionHeader({
    super.key,
    required this.title,
    this.actionLabel,
    this.onAction,
    this.overline = false,
  });

  /// The overline style, for a header drawn outside this widget (a group inside a card).
  static TextStyle? overlineStyle(BuildContext context) =>
      Theme.of(context).textTheme.labelMedium?.copyWith(
            color: AuraPalette.of(context).textSecondary,
            fontWeight: FontWeight.w600,
            letterSpacing: 1.2,
          );

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final heading = Text(
      overline ? title.toUpperCase() : title,
      maxLines: 1,
      overflow: TextOverflow.ellipsis,
      style: overline ? overlineStyle(context) : Theme.of(context).textTheme.titleSmall,
    );
    return Row(
      children: [
        Expanded(
          child: overline
              ? Padding(
                  padding: const EdgeInsetsDirectional.only(top: AuraSpacing.md, bottom: AuraSpacing.sm),
                  child: Semantics(header: true, child: heading),
                )
              : heading,
        ),
        if (actionLabel != null && onAction != null)
          Semantics(
            button: true,
            label: actionLabel,
            child: InkWell(
              onTap: onAction,
              borderRadius: BorderRadius.circular(AuraRadius.sm),
              child: Padding(
                padding: const EdgeInsets.symmetric(
                  horizontal: AuraSpacing.sm,
                  vertical: AuraSpacing.xs,
                ),
                child: Text(
                  actionLabel!,
                  style: Theme.of(context).textTheme.labelMedium?.copyWith(
                        color: palette.brandOnSurfaceText,
                        fontWeight: FontWeight.w600,
                      ),
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// The small uppercase heading over a grouped card of rows (the navy Settings and Appearance
/// pages, as the design draws them). Uppercasing does nothing to Arabic, which reads as written.
class AuraSectionLabel extends StatelessWidget {
  final String text;

  const AuraSectionLabel(this.text, {super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(
        AuraSpacing.sm,
        0,
        AuraSpacing.sm,
        AuraSpacing.sm,
      ),
      child: Semantics(
        header: true,
        child: Text(
          text.toUpperCase(),
          style: TextStyle(
            color: palette.textSecondary,
            fontSize: 11,
            fontWeight: FontWeight.w700,
            letterSpacing: 1.2,
          ),
        ),
      ),
    );
  }
}
