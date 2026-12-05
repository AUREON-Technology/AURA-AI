import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/core/design_system/contrast.dart';
import 'package:aura_client/desktop/shell/aura_ide_theme.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  final app = ThemeData(brightness: Brightness.dark, extensions: const [AuraPalette.dark]);
  final ide = applyAuraIdeTheme(app);
  final palette = ide.extension<AuraPalette>()!;
  const ext = AuraIdeTheme.dark;

  test('the IDE look is grey and blue, as designed', () {
    expect(ext.sidebarBackground, const Color(0xFF181818));
    expect(ext.editorBackground, const Color(0xFF1E1E1E));
    expect(ext.accent, const Color(0xFF3170DC));
    expect(palette.brand, ext.accent);
  });

  test('it is scoped: the app theme keeps the approved brand', () {
    expect(app.extension<AuraPalette>()!.brand, AuraPalette.dark.brand);
    expect(app.extension<AuraIdeTheme>(), isNull);
    expect(ide.extension<AuraIdeTheme>(), isNotNull);
    expect(identical(app.extension<AuraPalette>(), ide.extension<AuraPalette>()), isFalse);
  });

  test('status colours still mean something', () {
    expect(palette.danger, AuraPalette.dark.danger);
    expect(palette.success, AuraPalette.dark.success);
  });

  test('text pairs meet WCAG AA on the IDE surfaces', () {
    for (final bg in [palette.surface, palette.background, palette.surfaceVariant]) {
      expect(meetsAA(palette.textPrimary, bg), isTrue, reason: 'primary on $bg');
      expect(meetsAA(palette.textSecondary, bg), isTrue, reason: 'secondary on $bg');
      expect(meetsAA(palette.textDisabled, bg), isTrue, reason: 'disabled on $bg');
      expect(meetsAA(palette.brandOnSurfaceText, bg), isTrue, reason: 'accent text on $bg');
      expect(meetsAA(palette.danger, bg), isTrue, reason: 'danger on $bg');
    }
    expect(meetsAA(palette.onBrand, palette.brand), isTrue, reason: 'white on the blue fill');
  });
}
