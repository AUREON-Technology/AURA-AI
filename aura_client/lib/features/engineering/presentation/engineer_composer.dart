// The Code screens' message box (the navy design): a pill-shaped field with a round send button at
// its end, and an optional small line under it ("Running on your desktop"). One widget for the
// local, remote and cloud session pages, so the three look and behave alike.
import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The round button at the end of the pill: send (↑) or stop (■).
class EngineerRoundButton extends StatelessWidget {
  const EngineerRoundButton({super.key, required this.icon, required this.tooltip, this.onPressed, this.buttonKey});

  /// The key the inner [IconButton] carries, so a caller can find and read it as an IconButton.
  final Key? buttonKey;

  final IconData icon;
  final String tooltip;

  /// Null shows the button disabled.
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final enabled = onPressed != null;
    return IconButton(
      key: buttonKey,
      tooltip: tooltip,
      onPressed: onPressed,
      style: IconButton.styleFrom(
        backgroundColor: palette.brandFill,
        disabledBackgroundColor: palette.surfaceVariant,
        foregroundColor: palette.onBrand,
        disabledForegroundColor: palette.textDisabled,
        fixedSize: const Size(40, 40),
        minimumSize: const Size(40, 40),
        shape: const CircleBorder(),
      ),
      icon: Icon(icon, size: 20, color: enabled ? palette.onBrand : palette.textDisabled),
    );
  }
}

class EngineerComposer extends StatelessWidget {
  const EngineerComposer({
    super.key,
    required this.controller,
    required this.hintText,
    required this.onSend,
    this.enabled = true,
    this.fieldKey,
    this.sendKey,
    this.stopKey,
    this.onStop,
    this.stopTooltip,
    this.footer,
    this.below,
    this.leading = const <Widget>[],
    this.trailing = const <Widget>[],
    this.above = const <Widget>[],
    this.fieldWrapper,
    this.maxLines = 6,
    this.textInputAction,
    this.onSubmitted,
    this.onChanged,
    this.sendTooltip,
    this.safeArea = true,
  });

  final TextEditingController controller;
  final String hintText;

  /// Null disables send (nothing typed, a send already going, read-only).
  final VoidCallback? onSend;

  /// False makes the field read-only (the computer is not paired, say).
  final bool enabled;

  final Key? fieldKey;
  final Key? sendKey;

  /// When [onStop] is set the round button is Stop instead of Send.
  final Key? stopKey;
  final VoidCallback? onStop;
  final String? stopTooltip;

  /// A small line under the pill, in the secondary colour.
  final String? footer;

  /// A row of controls under the pill (`code_session_bar.dart`), over [footer].
  final Widget? below;

  /// Controls inside the pill before the field (options, model, attachments) and after it
  /// (voice, queue), as the chat composer has them.
  final List<Widget> leading;
  final List<Widget> trailing;

  /// Shown above the pill (a queued message, attachments waiting to go).
  final List<Widget> above;

  /// Wraps the field, for a caller that handles keys itself (Enter to send, history).
  final Widget Function(Widget field)? fieldWrapper;

  final int maxLines;
  final TextInputAction? textInputAction;
  final ValueChanged<String>? onSubmitted;
  final ValueChanged<String>? onChanged;
  final String? sendTooltip;

  /// Keeps the box above the system's bottom inset; off where the page already does.
  final bool safeArea;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final text = Theme.of(context).textTheme;

    final field = ValueListenableBuilder<TextEditingValue>(
      valueListenable: controller,
      // Arabic typed into an English app reads right-to-left, and English or code typed into an
      // Arabic app left-to-right: the field follows its own first strong letter.
      builder: (context, value, _) => TextField(
        key: fieldKey,
        controller: controller,
        enabled: enabled,
        minLines: 1,
        maxLines: maxLines,
        keyboardType: TextInputType.multiline,
        textInputAction: textInputAction,
        onSubmitted: onSubmitted,
        onChanged: onChanged,
        textDirection: directionOfText(value.text) ?? Directionality.of(context),
        style: text.bodyLarge?.copyWith(color: palette.textPrimary),
        decoration: InputDecoration(
          hintText: hintText,
          hintStyle: text.bodyLarge?.copyWith(color: palette.textSecondary),
          border: InputBorder.none,
          enabledBorder: InputBorder.none,
          focusedBorder: InputBorder.none,
          disabledBorder: InputBorder.none,
          filled: false,
          isDense: true,
          contentPadding: const EdgeInsetsDirectional.symmetric(vertical: AuraSpacing.md),
        ),
      ),
    );

    final button = onStop != null
        ? EngineerRoundButton(
            buttonKey: stopKey,
            icon: Icons.stop_rounded,
            tooltip: stopTooltip ?? l10n.chatStopGenerating,
            onPressed: onStop,
          )
        : EngineerRoundButton(
            buttonKey: sendKey,
            icon: Icons.arrow_upward,
            tooltip: sendTooltip ?? l10n.chatSend,
            onPressed: enabled ? onSend : null,
          );

    final box = Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.md, AuraSpacing.sm, AuraSpacing.md, AuraSpacing.sm),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          ...above,
          Container(
            key: const Key('engineer-composer'),
            padding: EdgeInsetsDirectional.fromSTEB(
              leading.isEmpty ? AuraSpacing.lg : AuraSpacing.xs,
              AuraSpacing.xs,
              AuraSpacing.xs,
              AuraSpacing.xs,
            ),
            decoration: BoxDecoration(
              color: palette.surface,
              borderRadius: BorderRadius.circular(AuraRadius.pill),
              border: Border.all(color: palette.border),
            ),
            child: Row(
              // Send stays at the bottom edge as the field grows to several lines.
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                ...leading,
                Expanded(child: fieldWrapper == null ? field : fieldWrapper!(field)),
                ...trailing,
                const SizedBox(width: AuraSpacing.xs),
                button,
              ],
            ),
          ),
          ?below,
          if (footer != null)
            Padding(
              padding: const EdgeInsets.only(top: AuraSpacing.xs + 2),
              child: Text(
                footer!,
                key: const Key('engineer-composer-footer'),
                textAlign: TextAlign.center,
                style: text.labelMedium?.copyWith(color: palette.textSecondary, fontWeight: FontWeight.w400),
              ),
            ),
        ],
      ),
    );
    return safeArea ? SafeArea(top: false, child: box) : box;
  }
}
