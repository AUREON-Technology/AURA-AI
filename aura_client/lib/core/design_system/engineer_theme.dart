import 'package:flutter/material.dart';

import 'aura_theme_v2.dart';

/// The phone's Engineer screens: grey with #3170DC (desktop IDE spec 4.1), light or dark as the
/// app around them is. The shell with the bottom bar stays outside it.
class EngineerTheme extends StatelessWidget {
  const EngineerTheme({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) => Theme(
        data: Theme.of(context).brightness == Brightness.dark
            ? AuraThemeV2.engineerDark
            : AuraThemeV2.engineerLight,
        child: child,
      );
}
