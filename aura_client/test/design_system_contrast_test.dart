import 'dart:ui' show Brightness;

import 'package:flutter_test/flutter_test.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/design_system/contrast.dart';
import 'package:aura_client/desktop/editor/providers/flutter_code_editor_provider.dart';

// Design-token contrast gate: fails CI if any text/surface color pair in
// the V2 design system regresses below WCAG AA (4.5:1). Run as part of the
// normal `flutter test` suite, so no separate tooling/CI step is needed.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  // The theme names its fonts; a test must not fetch them over the network.
  GoogleFonts.config.allowRuntimeFetching = false;
  group('AuraPalette WCAG AA contrast', () {
    for (final entry in {
      'light': AuraPalette.light,
      'dark': AuraPalette.dark,
      'engineerLight': AuraPalette.engineerLight,
      'engineerDark': AuraPalette.engineerDark,
    }.entries) {
      final themeName = entry.key;
      final palette = entry.value;

      for (final pair in palette.aaTextPairs) {
        final (fg, bg, label) = pair;
        test('$themeName: $label meets 4.5:1', () {
          final ratio = contrastRatio(fg, bg);
          expect(
            ratio,
            greaterThanOrEqualTo(4.5),
            reason: '$label contrast is ${ratio.toStringAsFixed(2)}:1, below WCAG AA (4.5:1)',
          );
        });
      }
    }
  });

  // MOB-11: a text field's hint was about 3.2:1 on its fill and its edge about 1.2:1, in both navy
  // palettes. The hint is text (4.5:1); the edge is what shows where the field is (3:1, WCAG
  // 1.4.11). Measured on the fill the theme gives every filled field.
  group('Phone and web input fields', () {
    // Built inside each test: a theme loads its fonts, which needs the test binding.
    for (final entry in {'light': () => AuraThemeV2.light, 'dark': () => AuraThemeV2.dark}.entries) {
      testWidgets('${entry.key}: the hint meets 4.5:1 on the field fill', (tester) async {
        final input = entry.value().inputDecorationTheme;
        final fill = input.fillColor!;
        final ratio = contrastRatio(input.hintStyle!.color!, fill);
        expect(ratio, greaterThanOrEqualTo(4.5), reason: 'hint is ${ratio.toStringAsFixed(2)}:1');
      });

      testWidgets('${entry.key}: the enabled border meets 3:1 on the field fill', (tester) async {
        final input = entry.value().inputDecorationTheme;
        final fill = input.fillColor!;
        final ratio = contrastRatio(input.enabledBorder!.borderSide.color, fill);
        expect(ratio, greaterThanOrEqualTo(3.0), reason: 'border is ${ratio.toStringAsFixed(2)}:1');
      });
    }
  });

  // The light IDE's editor field is the palette's white surface; its syntax colours must read on
  // it, and on the light greys the editor sits beside. (Dark keeps One Dark, unchanged.)
  group('Light editor syntax colours WCAG AA contrast', () {
    const palette = AuraPalette.engineerLight;
    final backgrounds = {
      'surface': palette.surface,
      'panel': palette.panel,
      'background': palette.background,
      'surfaceVariant': palette.surfaceVariant,
    };
    for (final token in EditorSyntaxColors.light.byToken.entries) {
      for (final bg in backgrounds.entries) {
        test('${token.key} on ${bg.key} meets 4.5:1', () {
          final ratio = contrastRatio(token.value, bg.value);
          expect(
            ratio,
            greaterThanOrEqualTo(4.5),
            reason: '${token.key} is ${ratio.toStringAsFixed(2)}:1 on ${bg.key}, below WCAG AA (4.5:1)',
          );
        });
      }
    }

    test('the editor picks the set by brightness', () {
      expect(EditorSyntaxColors.of(Brightness.light), same(EditorSyntaxColors.light));
      expect(EditorSyntaxColors.of(Brightness.dark), same(EditorSyntaxColors.dark));
    });
  });
}
