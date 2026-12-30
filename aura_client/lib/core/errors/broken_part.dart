/// What a release build shows where a part of a page failed to draw.
///
/// Flutter's own answer there is a plain grey box: it looks like a page that never opened, and says
/// nothing about what to do (desktop test, 2026-12-30). Debug and profile builds keep the red one,
/// which carries the error.
library;

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Makes [BrokenPart] the app's answer to a widget that throws while it is built. Called once, by
/// `main`, in a release build.
void showBrokenPartsInWords() => ErrorWidget.builder = (_) => const BrokenPart();

/// Says that this part couldn't be shown and that the rest still works.
///
/// It can stand anywhere, above the app's own Localizations and Theme included, and in a space of any
/// size, so it relies on nothing around it: the text comes from [currentL10n], it brings its own
/// direction and style, and in a space too small for the words it is cut instead of overflowing.
/// The error itself is never shown: it can hold what the page was about.
class BrokenPart extends StatelessWidget {
  const BrokenPart({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = currentL10n;
    final palette = AuraPalette.of(context);
    TextStyle style(double size, FontWeight weight, Color color) => TextStyle(
          fontSize: size,
          fontWeight: weight,
          color: color,
          decoration: TextDecoration.none,
        );
    return Directionality(
      textDirection: l10n.localeName.startsWith('ar') ? TextDirection.rtl : TextDirection.ltr,
      child: SingleChildScrollView(
        physics: const NeverScrollableScrollPhysics(),
        primary: false,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.brokenPartTitle, style: style(14, FontWeight.w600, palette.textPrimary)),
              const SizedBox(height: 4),
              Text(l10n.brokenPartMessage, style: style(12, FontWeight.w400, palette.textSecondary)),
            ],
          ),
        ),
      ),
    );
  }
}
