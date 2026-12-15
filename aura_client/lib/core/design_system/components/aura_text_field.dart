import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import '../aura_palette.dart';
import '../tokens.dart';

class AuraTextField extends StatelessWidget {
  final TextEditingController? controller;
  final String? hintText;
  final String? label;
  final String? errorText;
  final int maxLines;
  final bool enabled;
  final TextInputAction? textInputAction;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onChanged;

  /// Takes focus when first built. Needed by anything that opens *as* a search
  /// — a command palette the user reached by keyboard should not then require
  /// a click before it accepts typing.
  final bool autofocus;
  final FocusNode? focusNode;

  /// Leading glyph inside the field, e.g. a magnifier on a search input.
  final IconData? prefixIcon;

  /// Hides the text (passwords).
  final bool obscureText;
  final TextInputType? keyboardType;

  /// Platform autofill hints, e.g. [AutofillHints.email] / [AutofillHints.password].
  final Iterable<String>? autofillHints;

  /// The most characters the field takes (a server limit the person would otherwise only meet
  /// as a refused request). Null is no limit; the counter stays hidden.
  final int? maxLength;

  const AuraTextField({
    super.key,
    this.controller,
    this.hintText,
    this.label,
    this.errorText,
    this.maxLines = 1,
    this.enabled = true,
    this.textInputAction,
    this.onSubmitted,
    this.onChanged,
    this.autofocus = false,
    this.focusNode,
    this.prefixIcon,
    this.obscureText = false,
    this.keyboardType,
    this.autofillHints,
    this.maxLength,
  });

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return TextField(
      controller: controller,
      focusNode: focusNode,
      autofocus: autofocus,
      enabled: enabled,
      maxLines: obscureText ? 1 : maxLines,
      obscureText: obscureText,
      keyboardType: keyboardType,
      autofillHints: autofillHints,
      inputFormatters: maxLength == null ? null : [LengthLimitingTextInputFormatter(maxLength)],
      autocorrect: !obscureText,
      enableSuggestions: !obscureText,
      textInputAction: textInputAction,
      onSubmitted: onSubmitted,
      onChanged: onChanged,
      style: TextStyle(color: palette.textPrimary, fontSize: 15),
      decoration: InputDecoration(
        labelText: label,
        hintText: hintText,
        prefixIcon: prefixIcon == null
            ? null
            : Icon(prefixIcon, size: 18, color: palette.textSecondary),
        errorText: errorText,
        filled: true,
        fillColor: palette.surfaceVariant,
        contentPadding: const EdgeInsets.symmetric(
          horizontal: AuraSpacing.lg,
          vertical: AuraSpacing.md,
        ),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(AuraRadius.md),
          borderSide: BorderSide(color: palette.border),
        ),
        // The theme's field edge (MOB-11: at least 3:1 on the fill on phone and web).
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(AuraRadius.md),
          borderSide: BorderSide(
            color: Theme.of(context).inputDecorationTheme.enabledBorder?.borderSide.color ?? palette.border,
          ),
        ),
        focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(AuraRadius.md),
          borderSide: BorderSide(color: palette.brand, width: 1.4),
        ),
      ),
    );
  }
}
