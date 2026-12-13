import 'package:flutter/material.dart';

import 'aura_theme_v2.dart';

/// The phone and web app's Code screens: the app's navy palettes set in Inter, light or dark as
/// the app around them is (docs/plans/client-navy-redesign_plan.md). The desktop IDE has its own
/// grey Engineer themes.
class EngineerTheme extends StatelessWidget {
  const EngineerTheme({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => Theme(
        data: Theme.of(context).brightness == Brightness.dark
            ? AuraThemeV2.codeDark
            : AuraThemeV2.codeLight,
        child: child,
      );
}
