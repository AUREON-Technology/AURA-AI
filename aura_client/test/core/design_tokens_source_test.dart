import 'dart:convert';
import 'dart:io';
import 'dart:ui' show Color;

import 'package:aura_client/core/design_system/aura_palette.dart';
import 'package:aura_client/core/design_system/tokens.dart';
import 'package:flutter_test/flutter_test.dart';

/// The palettes and scales must carry exactly what design/tokens/aura.tokens.json says, the file
/// the operator console is generated from too. A hand edit to the generated Dart file, or a JSON
/// edit without re-running `node design/tokens/build.mjs`, fails here.
Color _hex(String v) {
  final body = v.substring(1);
  final rgb = int.parse(body.substring(0, 6), radix: 16);
  final a = body.length == 8 ? int.parse(body.substring(6), radix: 16) : 0xFF;
  return Color((a << 24) | rgb);
}

void main() {
  final file = File('../design/tokens/aura.tokens.json');
  final source = jsonDecode(file.readAsStringSync()) as Map<String, dynamic>;
  final colors = source['color'] as Map<String, dynamic>;
  final gradients = source['gradient'] as Map<String, dynamic>;

  final palettes = <String, AuraPalette>{
    // The phone and web app's palettes are the navy tokens; the indigo `color.aura` set is the
    // operator console's only and has no Dart palette.
    'navy.dark': AuraPalette.dark,
    'navy.light': AuraPalette.light,
    'engineer.dark': AuraPalette.engineerDark,
    'engineer.light': AuraPalette.engineerLight,
  };

  for (final entry in palettes.entries) {
    test('${entry.key} palette matches the token source', () {
      final parts = entry.key.split('.');
      final roles = (colors[parts[0]] as Map)[parts[1]] as Map<String, dynamic>;
      final p = entry.value;
      final actual = <String, Color>{
        'background': p.background,
        'panel': p.panel,
        'surface': p.surface,
        'surfaceVariant': p.surfaceVariant,
        'border': p.border,
        'textPrimary': p.textPrimary,
        'textSecondary': p.textSecondary,
        'textDisabled': p.textDisabled,
        'brand': p.brand,
        'brandOnSurfaceText': p.brandOnSurfaceText,
        'onBrand': p.onBrand,
        'onUserBubble': p.onUserBubble,
        'brandFill': p.brandFill,
        'onSuccess': p.onSuccess,
        'onDanger': p.onDanger,
        'success': p.success,
        'warning': p.warning,
        'danger': p.danger,
        'info': p.info,
        'pending': p.pending,
      };
      expect(actual.keys.toSet(), roles.keys.toSet(), reason: 'every role is in the source');
      for (final role in roles.keys) {
        expect(actual[role]!.toARGB32(), _hex(roles[role] as String).toARGB32(), reason: role);
      }
      final g = (gradients[parts[0]] as Map)[parts[1]] as Map<String, dynamic>;
      expect(p.brandGradient.colors.map((c) => c.toARGB32()),
          (g['brand'] as List).map((v) => _hex(v as String).toARGB32()));
      expect(p.glassGradient.colors.map((c) => c.toARGB32()),
          (g['glass'] as List).map((v) => _hex(v as String).toARGB32()));
      expect(p.userBubbleGradient.colors.map((c) => c.toARGB32()),
          (g['userBubble'] as List).map((v) => _hex(v as String).toARGB32()));
    });
  }

  test('spacing, radius and motion match the token source', () {
    final spacing = source['spacing'] as Map<String, dynamic>;
    expect(AuraSpacing.xs, spacing['xs']);
    expect(AuraSpacing.lg, spacing['lg']);
    expect(AuraSpacing.xxxxl, spacing['xxxxl']);
    final radius = source['radius'] as Map<String, dynamic>;
    expect(AuraRadius.md, radius['md']);
    expect(AuraRadius.pill, radius['pill']);
    final motion = source['motion'] as Map<String, dynamic>;
    expect(AuraMotion.standard.inMilliseconds, motion['standardMs']);
  });
}
