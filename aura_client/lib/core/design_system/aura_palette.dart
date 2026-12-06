import 'package:flutter/material.dart';

/// Semantic color roles for one theme (light or dark). Widgets should always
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
    background: Color(0xFF0F0C1B),
    panel: Color(0xFF17162B),
    surface: Color(0xFF17162B),
    surfaceVariant: Color(0xFF221F3B),
    border: Color(0x1F94A3B8),
    textPrimary: Color(0xFFF8FAFC),
    textSecondary: Color(0xFF94A3B8),
    // slate-400 on dark: 5.1:1 on surface, 4.6:1 on surfaceVariant. The old slate-500 measured
    // 3.7:1, below AA for the small hint/section text this token is used for.
    textDisabled: Color(0xFF7C8BA1),
    brand: Color(0xFF6366F1),
    brandOnSurfaceText: Color(0xFF818CF8), // indigo-400: brighter for AA on dark surfaces
    onBrand: Colors.white,
    brandFill: Color(0xFF4F46E5),
    onSuccess: Color(0xFF0F0C1B),
    onDanger: Color(0xFF0F0C1B),
    success: Color(0xFF10B981),
    warning: Color(0xFFF59E0B),
    danger: Color(0xFFF87171),
    info: Color(0xFF38BDF8),
    pending: Color(0xFFC4B5FD), // violet-300: 9.59:1 on surface, clear of the indigo brand
    brandGradient: LinearGradient(
      colors: [Color(0xFF6366F1), Color(0xFF8B5CF6)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: [Color(0x1F6366F1), Color(0x0A8B5CF6)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: [Color(0xFF4F46E5), Color(0xFF6D28D9)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  static const AuraPalette light = AuraPalette(
    background: Color(0xFFF8FAFC),
    panel: Color(0xFFFFFFFF),
    surface: Color(0xFFFFFFFF),
    surfaceVariant: Color(0xFFF1F5F9),
    border: Color(0x14000000),
    textPrimary: Color(0xFF0F172A),
    textSecondary: Color(0xFF334155), // slate-700: safe AA margin on white
    // 5.4:1 on white, 5.2:1 on the page background. The old slate-400 measured 2.6:1.
    textDisabled: Color(0xFF5B6B82),
    brand: Color(0xFF6366F1),
    brandOnSurfaceText: Color(0xFF4F46E5), // indigo-600: AA-safe as text/links on light
    onBrand: Colors.white,
    brandFill: Color(0xFF4F46E5),
    onSuccess: Colors.white,
    onDanger: Colors.white,
    success: Color(0xFF047857),
    warning: Color(0xFFB45309),
    danger: Color(0xFFDC2626),
    // sky-700, not sky-600 (0xFF0284C7): the lighter value measures 4.10:1 on white,
    // below AA for text, and was the only one of the four status colours never
    // darkened for the light theme the way success/warning/danger already were.
    info: Color(0xFF0369A1),
    pending: Color(0xFF6D28D9), // violet-700: 7.10:1 on white
    brandGradient: LinearGradient(
      colors: [Color(0xFF6366F1), Color(0xFF8B5CF6)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: [Color(0x0F6366F1), Color(0x058B5CF6)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: [Color(0xFF4F46E5), Color(0xFF6D28D9)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  /// The desktop IDE's pair ("Engineer", AURA AI IDE design spec 4.1): greys and one blue accent.
  /// Phone and web keep [light] and [dark].
  static const AuraPalette engineerDark = AuraPalette(
    background: Color(0xFF181818),
    panel: Color(0xFF1A1A1A),
    surface: Color(0xFF1E1E1E),
    surfaceVariant: Color(0xFF242424),
    border: Color(0x14FFFFFF),
    textPrimary: Color(0xFFE4E4E4),
    textSecondary: Color(0xFFA8A8A8),
    textDisabled: Color(0xFF8C8C8C),
    brand: Color(0xFF3170DC),
    brandOnSurfaceText: Color(0xFF6BA1F5),
    onBrand: Colors.white,
    brandFill: Color(0xFF3170DC),
    onSuccess: Color(0xFF181818),
    onDanger: Color(0xFF181818),
    success: Color(0xFF10B981),
    warning: Color(0xFFF59E0B),
    danger: Color(0xFFF87171),
    info: Color(0xFF38BDF8),
    pending: Color(0xFFC4B5FD),
    brandGradient: LinearGradient(
      colors: [Color(0xFF3170DC), Color(0xFF3170DC)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: [Color(0x1F3170DC), Color(0x0A3170DC)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: [Color(0xFF3170DC), Color(0xFF2A5FBA)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
  );

  static const AuraPalette engineerLight = AuraPalette(
    background: Color(0xFFF3F3F3),
    panel: Color(0xFFF8F8F8),
    surface: Color(0xFFFFFFFF),
    surfaceVariant: Color(0xFFECECEC),
    border: Color(0x1F000000),
    textPrimary: Color(0xFF1F1F1F),
    textSecondary: Color(0xFF454545),
    textDisabled: Color(0xFF616161),
    brand: Color(0xFF3170DC),
    brandOnSurfaceText: Color(0xFF1D58B8),
    onBrand: Colors.white,
    brandFill: Color(0xFF3170DC),
    onSuccess: Colors.white,
    onDanger: Colors.white,
    success: Color(0xFF047857),
    warning: Color(0xFF9A4A08),
    danger: Color(0xFFC42020),
    info: Color(0xFF0369A1),
    pending: Color(0xFF6D28D9),
    brandGradient: LinearGradient(
      colors: [Color(0xFF3170DC), Color(0xFF3170DC)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    glassGradient: LinearGradient(
      colors: [Color(0x0F3170DC), Color(0x053170DC)],
      begin: Alignment.topLeft,
      end: Alignment.bottomRight,
    ),
    userBubbleGradient: LinearGradient(
      colors: [Color(0xFF3170DC), Color(0xFF2A5FBA)],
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
