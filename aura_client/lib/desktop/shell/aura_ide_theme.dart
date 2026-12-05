/// The desktop IDE's own look: neutral grey surfaces and one blue (design 2026-12-04).
///
/// Scoped to the IDE subtree only, through [applyAuraIdeTheme] -- `DesktopShell` wraps its body in
/// the result. The app-wide brand (indigo to violet, approved 2026-11-17) is untouched: phone,
/// web and Control Center screens outside the shell keep it. Every IDE widget already reads
/// `AuraPalette.of(context)`, so replacing that one extension inside the subtree re-colours them
/// all without a per-widget change.
library;

import 'package:flutter/material.dart';
import 'package:aura_client/core/design_system/design_system.dart';

/// Colours the IDE needs that [AuraPalette] has no slot for.
@immutable
class AuraIdeTheme extends ThemeExtension<AuraIdeTheme> {
  const AuraIdeTheme({
    required this.editorBackground,
    required this.sidebarBackground,
    required this.accent,
    required this.accentText,
  });

  /// `#1E1E1E`: the editor and panels' body.
  final Color editorBackground;

  /// `#181818`: activity bar, sidebars, status bar.
  final Color sidebarBackground;

  /// `#3170DC`: fills (buttons, selection, badges). White on it is 4.9:1.
  final Color accent;

  /// Accent for text and icons on the grey surfaces, where the fill blue is too dark to read.
  final Color accentText;

  static const AuraIdeTheme dark = AuraIdeTheme(
    editorBackground: Color(0xFF1E1E1E),
    sidebarBackground: Color(0xFF181818),
    accent: Color(0xFF3170DC),
    accentText: Color(0xFF6EA8FC),
  );

  static AuraIdeTheme of(BuildContext context) => Theme.of(context).extension<AuraIdeTheme>() ?? dark;

  @override
  AuraIdeTheme copyWith({Color? editorBackground, Color? sidebarBackground, Color? accent, Color? accentText}) =>
      AuraIdeTheme(
        editorBackground: editorBackground ?? this.editorBackground,
        sidebarBackground: sidebarBackground ?? this.sidebarBackground,
        accent: accent ?? this.accent,
        accentText: accentText ?? this.accentText,
      );

  @override
  AuraIdeTheme lerp(ThemeExtension<AuraIdeTheme>? other, double t) {
    if (other is! AuraIdeTheme) return this;
    return AuraIdeTheme(
      editorBackground: Color.lerp(editorBackground, other.editorBackground, t)!,
      sidebarBackground: Color.lerp(sidebarBackground, other.sidebarBackground, t)!,
      accent: Color.lerp(accent, other.accent, t)!,
      accentText: Color.lerp(accentText, other.accentText, t)!,
    );
  }
}

/// The IDE palette: the dark brand palette with greys and blue swapped in. Status colours
/// (success, warning, danger, info) are kept, since they carry meaning rather than brand.
AuraPalette auraIdePalette(AuraPalette base, {AuraIdeTheme ide = AuraIdeTheme.dark}) => base.copyWith(
      background: ide.editorBackground,
      surface: ide.sidebarBackground,
      surfaceVariant: const Color(0xFF252526),
      border: const Color(0x1FFFFFFF),
      textPrimary: const Color(0xFFE6E6E6),
      textSecondary: const Color(0xFFB0B0B0),
      textDisabled: const Color(0xFF9A9A9A),
      brand: ide.accent,
      brandOnSurfaceText: ide.accentText,
      onBrand: Colors.white,
      pending: ide.accentText,
      brandGradient: LinearGradient(colors: [ide.accent, ide.accent]),
      glassGradient: const LinearGradient(colors: [Color(0x14FFFFFF), Color(0x08FFFFFF)]),
      userBubbleGradient: LinearGradient(colors: [ide.accent, ide.accent]),
    );

/// [appTheme] with the IDE look. Only meant for the desktop shell's subtree.
ThemeData applyAuraIdeTheme(ThemeData appTheme) {
  const ide = AuraIdeTheme.dark;
  final base = appTheme.extension<AuraPalette>() ?? AuraPalette.dark;
  final extensions = Map<Object, ThemeExtension<dynamic>>.of(appTheme.extensions)
    ..[AuraPalette] = auraIdePalette(base, ide: ide)
    ..[AuraIdeTheme] = ide;
  return appTheme.copyWith(
    colorScheme: appTheme.colorScheme.copyWith(
      primary: ide.accent,
      onPrimary: Colors.white,
      surface: ide.sidebarBackground,
      secondary: ide.accentText,
    ),
    scaffoldBackgroundColor: ide.editorBackground,
    extensions: extensions.values,
  );
}
