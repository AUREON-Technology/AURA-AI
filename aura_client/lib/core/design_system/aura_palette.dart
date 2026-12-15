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

  /// Text and icons on the user's own chat message ([userBubbleGradient]). The same as [onBrand]
  /// where the bubble is a brand fill; the navy dark palette draws the bubble in a quiet navy
  /// step instead, so its text is light while [onBrand] is a dark ink on the light-blue accent.
  final Color onUserBubble;

  /// Solid fill for primary buttons and info snackbars, i.e. anything that paints [onBrand] text
  /// on a brand-coloured block. [brand] itself stays the identity colour (icons, gradients,
  /// focus rings); on the console's indigo it is 4.47:1 under white, just short of AA, so the
  /// fill there is the next step darker (indigo-600). WP-04 / UI-005.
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

  /// Fill behind the user's own chat messages, which carry body text in [onUserBubble]. Both
  /// stops are in [aaTextPairs].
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
    required this.onUserBubble,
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

  /// The phone and web app's pair (navy redesign, docs/plans/client-navy-redesign_plan.md): navy
  /// with a light-blue accent in dark mode, and the light greys with a blue accent in light mode.
  /// The operator console keeps the indigo `color.aura` tokens.
  static const AuraPalette dark = AuraPalette(
    background: AuraTokenColors.navyDarkBackground,
    panel: AuraTokenColors.navyDarkPanel,
    surface: AuraTokenColors.navyDarkSurface,
    surfaceVariant: AuraTokenColors.navyDarkSurfaceVariant,
    border: AuraTokenColors.navyDarkBorder,
    textPrimary: AuraTokenColors.navyDarkTextPrimary,
    textSecondary: AuraTokenColors.navyDarkTextSecondary,
    textDisabled: AuraTokenColors.navyDarkTextDisabled,
    brand: AuraTokenColors.navyDarkBrand,
    brandOnSurfaceText: AuraTokenColors.navyDarkBrandOnSurfaceText,
    onBrand: AuraTokenColors.navyDarkOnBrand,
    onUserBubble: AuraTokenColors.navyDarkOnUserBubble,
    brandFill: AuraTokenColors.navyDarkBrandFill,
    onSuccess: AuraTokenColors.navyDarkOnSuccess,
    onDanger: AuraTokenColors.navyDarkOnDanger,
    success: AuraTokenColors.navyDarkSuccess,
    warning: AuraTokenColors.navyDarkWarning,
    danger: AuraTokenColors.navyDarkDanger,
    info: AuraTokenColors.navyDarkInfo,
    pending: AuraTokenColors.navyDarkPending,
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.navyDarkBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.navyDarkGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.navyDarkUserBubble,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  static const AuraPalette light = AuraPalette(
    background: AuraTokenColors.navyLightBackground,
    panel: AuraTokenColors.navyLightPanel,
    surface: AuraTokenColors.navyLightSurface,
    surfaceVariant: AuraTokenColors.navyLightSurfaceVariant,
    border: AuraTokenColors.navyLightBorder,
    textPrimary: AuraTokenColors.navyLightTextPrimary,
    textSecondary: AuraTokenColors.navyLightTextSecondary,
    textDisabled: AuraTokenColors.navyLightTextDisabled,
    brand: AuraTokenColors.navyLightBrand,
    brandOnSurfaceText: AuraTokenColors.navyLightBrandOnSurfaceText,
    onBrand: AuraTokenColors.navyLightOnBrand,
    onUserBubble: AuraTokenColors.navyLightOnUserBubble,
    brandFill: AuraTokenColors.navyLightBrandFill,
    onSuccess: AuraTokenColors.navyLightOnSuccess,
    onDanger: AuraTokenColors.navyLightOnDanger,
    success: AuraTokenColors.navyLightSuccess,
    warning: AuraTokenColors.navyLightWarning,
    danger: AuraTokenColors.navyLightDanger,
    info: AuraTokenColors.navyLightInfo,
    pending: AuraTokenColors.navyLightPending,
    brandGradient: LinearGradient(
      colors: AuraTokenGradients.navyLightBrand,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: AuraTokenGradients.navyLightGlass,
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: AuraTokenGradients.navyLightUserBubble,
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
    onUserBubble: AuraTokenColors.engineerDarkOnUserBubble,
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
    onUserBubble: AuraTokenColors.engineerLightOnUserBubble,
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
    Color? onUserBubble,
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
      onUserBubble: onUserBubble ?? this.onUserBubble,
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
      onUserBubble: Color.lerp(onUserBubble, other.onUserBubble, t)!,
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
        // Material's own buttons (FilledButton, ElevatedButton, the floating button) paint onBrand
        // on brand, not on brandFill. White on the old phone indigo measured 4.47:1.
        (onBrand, brand, 'onBrand/brand'),
        (onDanger, danger, 'onDanger/danger'),
        (onSuccess, success, 'onSuccess/success'),
        // The user's own chat message: body text on both ends of the bubble's gradient.
        for (var i = 0; i < userBubbleGradient.colors.length; i++)
          (onUserBubble, userBubbleGradient.colors[i], 'onUserBubble/userBubbleGradient[$i]'),
      ];
}
