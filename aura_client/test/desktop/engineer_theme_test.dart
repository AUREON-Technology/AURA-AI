// The "Engineer" grey-and-blue theme of the desktop IDE (spec 4.1 of
// docs/superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md).
// Phone and web keep today's indigo theme.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/main.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

// Building a theme starts a google_fonts load. As in the other theme tests, themes are built inside
// `testWidgets`: its fake clock leaves the load pending, where a plain `test` would see it fail.
void main() {
  test('engineer palettes carry the spec colours', () {
    const d = AuraPalette.engineerDark, l = AuraPalette.engineerLight;
    expect([d.background, d.panel, d.surface, d.surfaceVariant],
        const [Color(0xFF181818), Color(0xFF1A1A1A), Color(0xFF1E1E1E), Color(0xFF242424)]);
    expect([l.background, l.panel, l.surface, l.surfaceVariant],
        const [Color(0xFFF3F3F3), Color(0xFFF8F8F8), Color(0xFFFFFFFF), Color(0xFFECECEC)]);
    expect(d.brand, const Color(0xFF3170DC));
    expect(l.brand, const Color(0xFF3170DC));
  });

  test('engineer text, link and status colours are the spec ones', () {
    List<Color> roles(AuraPalette p) => [
          p.textPrimary,
          p.textSecondary,
          p.textDisabled,
          p.brandOnSurfaceText,
          p.onBrand,
          p.success,
          p.warning,
          p.danger,
          p.info,
          p.pending,
          p.border,
        ];
    expect(roles(AuraPalette.engineerDark), const [
      Color(0xFFE4E4E4), Color(0xFFA8A8A8), Color(0xFF8C8C8C), Color(0xFF6BA1F5), Colors.white,
      Color(0xFF10B981), Color(0xFFF59E0B), Color(0xFFF87171), Color(0xFF38BDF8), Color(0xFFC4B5FD),
      Color(0x14FFFFFF),
    ]);
    expect(roles(AuraPalette.engineerLight), const [
      Color(0xFF1F1F1F), Color(0xFF454545), Color(0xFF616161), Color(0xFF1D58B8), Colors.white,
      Color(0xFF047857), Color(0xFF9A4A08), Color(0xFFC42020), Color(0xFF0369A1), Color(0xFF6D28D9),
      Color(0x1F000000),
    ]);
  });

  test('engineer gradients are the one blue accent', () {
    for (final p in [AuraPalette.engineerDark, AuraPalette.engineerLight]) {
      expect(p.brandGradient.colors, const [Color(0xFF3170DC), Color(0xFF3170DC)]);
      expect(p.userBubbleGradient.colors, const [Color(0xFF3170DC), Color(0xFF2A5FBA)]);
    }
    expect(AuraPalette.engineerDark.glassGradient.colors,
        const [Color(0x1F3170DC), Color(0x0A3170DC)]);
    expect(AuraPalette.engineerLight.glassGradient.colors,
        const [Color(0x0F3170DC), Color(0x053170DC)]);
  });

  test('every engineer text colour is legible on all four backgrounds', () {
    for (final p in [AuraPalette.engineerDark, AuraPalette.engineerLight]) {
      for (final bg in [p.background, p.panel, p.surface, p.surfaceVariant]) {
        for (final fg in [
          p.textPrimary,
          p.textSecondary,
          p.textDisabled,
          p.brandOnSurfaceText,
          p.success,
          p.warning,
          p.danger,
          p.info,
          p.pending,
        ]) {
          expect(contrastRatio(fg, bg), greaterThanOrEqualTo(4.5), reason: '$fg on $bg');
        }
      }
    }
  });

  test('panel is the surface in the existing palettes, and is carried by copyWith and lerp', () {
    expect(AuraPalette.light.panel, AuraPalette.light.surface);
    expect(AuraPalette.dark.panel, AuraPalette.dark.surface);
    const marker = Color(0xFF123456);
    expect(AuraPalette.engineerDark.copyWith(panel: marker).panel, marker);
    expect(AuraPalette.engineerDark.copyWith().panel, AuraPalette.engineerDark.panel);
    final mid = AuraPalette.engineerDark.lerp(AuraPalette.engineerLight, 0.5);
    expect(mid.panel,
        Color.lerp(AuraPalette.engineerDark.panel, AuraPalette.engineerLight.panel, 0.5));
  });

  testWidgets('the desktop app uses the engineer theme and name; others do not', (tester) async {
    expect(appThemes(desktopIde: true).dark.extension<AuraPalette>()!.brand, const Color(0xFF3170DC));
    expect(appThemes(desktopIde: true).title, 'AURA AI IDE');
    expect(appThemes(desktopIde: false).dark.extension<AuraPalette>()!.brand, const Color(0xFF6366F1));
    expect(appThemes(desktopIde: false).title, 'AURA AI');
  });

  testWidgets('light and dark are paired with their own palette', (tester) async {
    final desktop = appThemes(desktopIde: true);
    expect(desktop.light.brightness, Brightness.light);
    expect(desktop.light.extension<AuraPalette>(), same(AuraPalette.engineerLight));
    expect(desktop.dark.brightness, Brightness.dark);
    expect(desktop.dark.extension<AuraPalette>(), same(AuraPalette.engineerDark));
  });

  testWidgets('engineer menus and outlines take the palette greys; phone and web keep the seed',
      (tester) async {
    final dark = AuraThemeV2.engineerDark.colorScheme;
    const d = AuraPalette.engineerDark;
    // Menus and menu bars draw on surfaceContainer.
    expect(dark.surfaceContainer, d.surface);
    expect([dark.surfaceContainerLowest, dark.surfaceContainerLow, dark.surfaceContainerHigh, dark.surfaceContainerHighest],
        [d.background, d.panel, d.surfaceVariant, d.surfaceVariant]);
    expect([dark.outline, dark.outlineVariant], [d.textDisabled, d.border]);

    final light = AuraThemeV2.engineerLight.colorScheme;
    const l = AuraPalette.engineerLight;
    expect([light.surfaceContainerLowest, light.surfaceContainerLow, light.surfaceContainer, light.surfaceContainerHigh],
        [l.surface, l.panel, l.background, l.surfaceVariant]);
    expect([light.outline, light.outlineVariant], [l.textDisabled, l.border]);

    // Phone and web: what the seed gives, untouched.
    for (final (theme, palette, brightness) in [
      (AuraThemeV2.dark, AuraPalette.dark, Brightness.dark),
      (AuraThemeV2.light, AuraPalette.light, Brightness.light),
    ]) {
      final seeded = ColorScheme.fromSeed(
        seedColor: palette.brand,
        brightness: brightness,
        primary: palette.brand,
        onPrimary: palette.onBrand,
        surface: palette.surface,
        onSurface: palette.textPrimary,
        error: palette.danger,
      );
      expect(theme.colorScheme.surfaceContainer, seeded.surfaceContainer);
      expect(theme.colorScheme.outline, seeded.outline);
      expect(theme.colorScheme.outlineVariant, seeded.outlineVariant);
    }
  });

  testWidgets('engineer input hints take textDisabled; phone and web keep their faded hint',
      (tester) async {
    for (final theme in [AuraThemeV2.engineerLight, AuraThemeV2.engineerDark]) {
      final palette = theme.extension<AuraPalette>()!;
      expect(theme.inputDecorationTheme.hintStyle!.color, palette.textDisabled);
    }
    for (final theme in [AuraThemeV2.light, AuraThemeV2.dark]) {
      final palette = theme.extension<AuraPalette>()!;
      expect(theme.inputDecorationTheme.hintStyle!.color,
          palette.textSecondary.withValues(alpha: 0.6));
    }
  });

  testWidgets('engineer themes read Inter and keep the Arabic fallback; others keep Outfit',
      (tester) async {
    for (final theme in [AuraThemeV2.engineerLight, AuraThemeV2.engineerDark]) {
      for (final style in [
        theme.textTheme.bodyMedium,
        theme.textTheme.titleLarge,
        theme.textTheme.labelLarge,
        theme.elevatedButtonTheme.style!.textStyle!.resolve({}),
        theme.snackBarTheme.contentTextStyle,
      ]) {
        expect(style!.fontFamily, startsWith('Inter'));
        expect(style.fontFamilyFallback, contains('Cairo'));
      }
    }
    for (final theme in [AuraThemeV2.light, AuraThemeV2.dark]) {
      expect(theme.textTheme.bodyMedium!.fontFamily, startsWith('Outfit'));
      expect(theme.textTheme.bodyMedium!.fontFamilyFallback, contains('Cairo'));
    }
  });
}
