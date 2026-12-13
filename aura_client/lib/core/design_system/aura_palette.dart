import 'package:flutter/material.dart';

import 'generated/aura_design_tokens.dart';

/// Semantic color roles for one theme (light or dark). The values come from
/// design/tokens/aura.tokens.json, which the console shares. Widgets should always
/// read colors through [AuraPalette.of(context)], never as hardcoded hex —
/// this is what makes light/dark (and future brand re-skins) a config
/// change instead of a per-screen rewrite, unlike V1's single hardcoded
/// `AuraTheme` class.
///
/// `xOnSurface` colors are contrast-checked against [surface]/[background]
/// for text use (WCAG AA, verified by `tool/check_contrast.dart`).
/// `xBrand` colors are decorative fills (buttons, icons, gradients) and are
/// only held to the looser 3:1 UI-component contrast requirement.
@immutable
class AuraPalette extends ThemeExtension<AuraPalette> {
  final Color background;

  /// The bottom panel and the chat column. Only the Engineer palettes tell it apart from [surface].
  final Color panel;
  final Color surface;
  final Color surfaceVariant;
  final Color border;

  final Color textPrimary;
  final Color textSecondary;
  final Color textDisabled;

  /// Decorative brand fill — buttons, active nav icons, gradients.
  final Color brand;
  final Color brandOnSurfaceText;
  final Color onBrand;

  /// Solid fill for primary buttons and info snackbars, i.e. anything that paints [onBrand] text
  /// on a brand-coloured block. [brand] itself stays the identity colour (icons, gradients,
  /// focus rings); on the indigo palettes it is 4.47:1 under white, just short of AA, so the fill
  /// is the next step darker (indigo-600). WP-04 / UI-005.
  final Color brandFill;

  /// Text and icons drawn ON a [success] / [danger] fill (snackbars, destructive buttons). White
  /// where the fill is dark enough (light palettes), a near-black ink where it is not (dark
  /// palettes, where the status colours are bright). Chosen by WCAG ratio, pinned by
  /// [aaTextPairs]. WP-04 / UI-004, UI-005.
  final Color onSuccess;
  final Color onDanger;

  final Color success;
  final Color warning;
  final Color danger;
  final Color info;

  /// Queued / awaiting-a-decision, as distinct from [warning]. An approval
  /// waiting on the user and a plan step that has not started yet are not
  /// warnings — nothing is wrong — but they are not neutral either, and
  /// before this token existed every such surface reached for amber and
  /// said "something needs attention" when it meant "this has not happened
  /// yet".
  final Color pending;

  final LinearGradient brandGradient;
  final LinearGradient glassGradient;

  /// Fill behind the user's own chat messages, which carry body text in [onBrand]. The
  /// decorative [brandGradient] measures only 4.2-4.5:1 against white, below AA for 15px text,
  /// so the bubble uses the indigo-600 -> violet-700 steps of the same hues instead (6.3:1 and
  /// 7.1:1). Both stops are in [aaTextPairs].
  final LinearGradient userBubbleGradient;

  const AuraPalette({
    required this.background,
    required this.panel,
    required this.surface,
    required this.surfaceVariant,
    required this.border,
    required this.textPrimary,
    required this.textSecondary,
    required this.textDisabled,
    required this.brand,
    required this.brandOnSurfaceText,
    required this.onBrand,
    required this.brandFill,
    required this.onSuccess,
    required this.onDanger,
    required this.success,
    required this.warning,
    required this.danger,
    required this.info,
    required this.pending,
    required this.brandGradient,
    required this.glassGradient,
    required this.userBubbleGradient,
  });

  static AuraPalette of(BuildContext context) {
    return Theme.of(context).extension<AuraPalette>() ?? dark;
  }

  static const AuraPalette dark = AuraPalette(
    background: AuraTokenColors.auraDarkBackground,
    panel: AuraTokenColors.auraDarkPanel,
    surface: AuraTokenColors.auraDarkSurface,
    surfaceVariant: AuraTokenColors.auraDarkSurfaceVariant,
    border: AuraTokenColors.auraDarkBorder,
    textPrimary: AuraTokenColors.auraDarkTextPrimary,
    textSecondary: AuraTokenColors.auraDarkTextSecondary,
    // slate-400 on dark: 5.1:1 on surface, 4.6:1 on surfaceVariant. The old slate-500 measured
    // 3.7:1, below AA for the small hint/section text this token is used for.
    textDisabled: AuraTokenColors.auraDarkTextDisabled,
    brand: AuraTokenColors.auraDarkBrand,
    brandOnSurfaceText: AuraTokenColors.auraDarkBrandOnSurfaceText, // indigo-400: brighter for AA on dark surfaces
    onBrand: AuraTokenColors.auraDarkOnBrand,
    brandFill: AuraTokenColors.auraDarkBrandFill,
    onSuccess: AuraTokenColors.auraDarkOnSuccess,
    onDanger: AuraTokenColors.auraDarkOnDanger,
    success: AuraTokenColors.auraDarkSuccess,
    warning: AuraTokenColors.auraDarkWarning,
    danger: AuraTokenColors.auraDarkDanger,
    info: AuraTokenColors.auraDarkInfo,
    pending: AuraTokenColors.auraDarkPending, // violet-300: 9.59:1 on surface, clear of the indigo brand
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.auraDarkBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.auraDarkGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.auraDarkUserBubble,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  static const AuraPalette light = AuraPalette(
    background: AuraTokenColors.auraLightBackground,
    panel: AuraTokenColors.auraLightPanel,
    surface: AuraTokenColors.auraLightSurface,
    surfaceVariant: AuraTokenColors.auraLightSurfaceVariant,
    border: AuraTokenColors.auraLightBorder,
    textPrimary: AuraTokenColors.auraLightTextPrimary,
    textSecondary: AuraTokenColors.auraLightTextSecondary, // slate-700: safe AA margin on white
    // 5.4:1 on white, 5.2:1 on the page background. The old slate-400 measured 2.6:1.
    textDisabled: AuraTokenColors.auraLightTextDisabled,
    brand: AuraTokenColors.auraLightBrand,
    brandOnSurfaceText: AuraTokenColors.auraLightBrandOnSurfaceText, // indigo-600: AA-safe as text/links on light
    onBrand: AuraTokenColors.auraLightOnBrand,
    brandFill: AuraTokenColors.auraLightBrandFill,
    onSuccess: AuraTokenColors.auraLightOnSuccess,
    onDanger: AuraTokenColors.auraLightOnDanger,
    success: AuraTokenColors.auraLightSuccess,
    warning: AuraTokenColors.auraLightWarning,
    danger: AuraTokenColors.auraLightDanger,
    // sky-700, not sky-600 (0xFF0284C7): the lighter value measures 4.10:1 on white,
    // below AA for text, and was the only one of the four status colours never
    // darkened for the light theme the way success/warning/danger already were.
    info: AuraTokenColors.auraLightInfo,
    pending: AuraTokenColors.auraLightPending, // violet-700: 7.10:1 on white
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.auraLightBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.auraLightGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.auraLightUserBubble,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  /// The desktop IDE's pair ("Engineer", AURA AI IDE design spec 4.1): greys and one blue accent.
  /// Phone and web keep [light] and [dark].
  static const AuraPalette engineerDark = AuraPalette(
    background: AuraTokenColors.engineerDarkBackground,
    panel: AuraTokenColors.engineerDarkPanel,
    surface: AuraTokenColors.engineerDarkSurface,
    surfaceVariant: AuraTokenColors.engineerDarkSurfaceVariant,
    border: AuraTokenColors.engineerDarkBorder,
    textPrimary: AuraTokenColors.engineerDarkTextPrimary,
    textSecondary: AuraTokenColors.engineerDarkTextSecondary,
    textDisabled: AuraTokenColors.engineerDarkTextDisabled,
    brand: AuraTokenColors.engineerDarkBrand,
    brandOnSurfaceText: AuraTokenColors.engineerDarkBrandOnSurfaceText,
    onBrand: AuraTokenColors.engineerDarkOnBrand,
    brandFill: AuraTokenColors.engineerDarkBrandFill,
    onSuccess: AuraTokenColors.engineerDarkOnSuccess,
    onDanger: AuraTokenColors.engineerDarkOnDanger,
    success: AuraTokenColors.engineerDarkSuccess,
    warning: AuraTokenColors.engineerDarkWarning,
    danger: AuraTokenColors.engineerDarkDanger,
    info: AuraTokenColors.engineerDarkInfo,
    pending: AuraTokenColors.engineerDarkPending,
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.engineerDarkBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.engineerDarkGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.engineerDarkUserBubble,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  static const AuraPalette engineerLight = AuraPalette(
    background: AuraTokenColors.engineerLightBackground,
    panel: AuraTokenColors.engineerLightPanel,
    surface: AuraTokenColors.engineerLightSurface,
    surfaceVariant: AuraTokenColors.engineerLightSurfaceVariant,
    border: AuraTokenColors.engineerLightBorder,
    textPrimary: AuraTokenColors.engineerLightTextPrimary,
    textSecondary: AuraTokenColors.engineerLightTextSecondary,
    textDisabled: AuraTokenColors.engineerLightTextDisabled,
    brand: AuraTokenColors.engineerLightBrand,
    brandOnSurfaceText: AuraTokenColors.engineerLightBrandOnSurfaceText,
    onBrand: AuraTokenColors.engineerLightOnBrand,
    brandFill: AuraTokenColors.engineerLightBrandFill,
    onSuccess: AuraTokenColors.engineerLightOnSuccess,
    onDanger: AuraTokenColors.engineerLightOnDanger,
    success: AuraTokenColors.engineerLightSuccess,
    warning: AuraTokenColors.engineerLightWarning,
    danger: AuraTokenColors.engineerLightDanger,
    info: AuraTokenColors.engineerLightInfo,
    pending: AuraTokenColors.engineerLightPending,
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.engineerLightBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.engineerLightGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.engineerLightUserBubble,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  @override
  AuraPalette copyWith({
    Color? background,
    Color? panel,
    Color? surface,
    Color? surfaceVariant,
    Color? border,
    Color? textPrimary,
    Color? textSecondary,
    Color? textDisabled,
    Color? brand,
    Color? brandOnSurfaceText,
    Color? onBrand,
    Color? brandFill,
    Color? onSuccess,
    Color? onDanger,
    Color? success,
    Color? warning,
    Color? danger,
    Color? info,
    Color? pending,
    LinearGradient? brandGradient,
    LinearGradient? glassGradient,
    LinearGradient? userBubbleGradient,
  }) {
    return AuraPalette(
      background: background ?? this.background,
      panel: panel ?? this.panel,
      surface: surface ?? this.surface,
      surfaceVariant: surfaceVariant ?? this.surfaceVariant,
      border: border ?? this.border,
      textPrimary: textPrimary ?? this.textPrimary,
      textSecondary: textSecondary ?? this.textSecondary,
      textDisabled: textDisabled ?? this.textDisabled,
      brand: brand ?? this.brand,
      brandOnSurfaceText: brandOnSurfaceText ?? this.brandOnSurfaceText,
      onBrand: onBrand ?? this.onBrand,
      brandFill: brandFill ?? this.brandFill,
      onSuccess: onSuccess ?? this.onSuccess,
      onDanger: onDanger ?? this.onDanger,
      success: success ?? this.success,
      warning: warning ?? this.warning,
      danger: danger ?? this.danger,
      info: info ?? this.info,
      pending: pending ?? this.pending,
      brandGradient: brandGradient ?? this.brandGradient,
      glassGradient: glassGradient ?? this.glassGradient,
      userBubbleGradient: userBubbleGradient ?? this.userBubbleGradient,
    );
  }

  @override
  AuraPalette lerp(ThemeExtension<AuraPalette>? other, double t) {
    if (other is! AuraPalette) return this;
    return AuraPalette(
      background: Color.lerp(background, other.background, t)!,
      panel: Color.lerp(panel, other.panel, t)!,
      surface: Color.lerp(surface, other.surface, t)!,
      surfaceVariant: Color.lerp(surfaceVariant, other.surfaceVariant, t)!,
      border: Color.lerp(border, other.border, t)!,
      textPrimary: Color.lerp(textPrimary, other.textPrimary, t)!,
      textSecondary: Color.lerp(textSecondary, other.textSecondary, t)!,
      textDisabled: Color.lerp(textDisabled, other.textDisabled, t)!,
      brand: Color.lerp(brand, other.brand, t)!,
      brandOnSurfaceText: Color.lerp(brandOnSurfaceText, other.brandOnSurfaceText, t)!,
      onBrand: Color.lerp(onBrand, other.onBrand, t)!,
      brandFill: Color.lerp(brandFill, other.brandFill, t)!,
      onSuccess: Color.lerp(onSuccess, other.onSuccess, t)!,
      onDanger: Color.lerp(onDanger, other.onDanger, t)!,
      success: Color.lerp(success, other.success, t)!,
      warning: Color.lerp(warning, other.warning, t)!,
      danger: Color.lerp(danger, other.danger, t)!,
      info: Color.lerp(info, other.info, t)!,
      pending: Color.lerp(pending, other.pending, t)!,
      brandGradient: LinearGradient.lerp(brandGradient, other.brandGradient, t)!,
      glassGradient: LinearGradient.lerp(glassGradient, other.glassGradient, t)!,
      userBubbleGradient: LinearGradient.lerp(userBubbleGradient, other.userBubbleGradient, t)!,
    );
  }

  /// All (foreground, background, label) triples that must hold WCAG AA.
  /// Read by `tool/check_contrast.dart` — add a new text color here whenever
  /// one is added above, so a regression fails CI instead of shipping.
  List<(Color, Color, String)> get aaTextPairs => [
        (textPrimary, background, 'textPrimary/background'),
        (textPrimary, surface, 'textPrimary/surface'),
        (textSecondary, background, 'textSecondary/background'),
        (textSecondary, surface, 'textSecondary/surface'),
        (textPrimary, panel, 'textPrimary/panel'),
        (textSecondary, panel, 'textSecondary/panel'),
        (textDisabled, panel, 'textDisabled/panel'),
        (brandOnSurfaceText, surface, 'brandOnSurfaceText/surface'),
        (success, surface, 'success/surface'),
        (warning, surface, 'warning/surface'),
        (danger, surface, 'danger/surface'),
        (info, surface, 'info/surface'),
        (pending, surface, 'pending/surface'),
        // Hint and section-label text (rail section header, timestamps, empty panels).
        (textDisabled, background, 'textDisabled/background'),
        (textDisabled, surface, 'textDisabled/surface'),
        (textDisabled, surfaceVariant, 'textDisabled/surfaceVariant'),
        // Text drawn ON a status or brand fill: AuraButton primary/destructive and AuraSnackbar.
        (onBrand, brandFill, 'onBrand/brandFill'),
        (onDanger, danger, 'onDanger/danger'),
        (onSuccess, success, 'onSuccess/success'),
        // The user's own chat message: body text on both ends of the bubble's gradient.
        for (var i = 0; i < userBubbleGradient.colors.length; i++)
          (onBrand, userBubbleGradient.colors[i], 'onBrand/userBubbleGradient[$i]'),
      ];
}
