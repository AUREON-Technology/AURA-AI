import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform, kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// Whether Enter sends the message (and Shift+Enter starts a new line) rather than inserting a
/// line break. True where there is a hardware keyboard to expect (desktop and a wide browser
/// window); false on a phone or a narrow browser window, where the on-screen Enter key is the only
/// way to write a paragraph and the Send button sends.
bool enterSendsMessage({required double width, TargetPlatform? platform, bool isWeb = kIsWeb}) {
  if (isWeb) return width >= 768;
  return switch (platform ?? defaultTargetPlatform) {
    TargetPlatform.macOS || TargetPlatform.windows || TargetPlatform.linux => true,
    TargetPlatform.android || TargetPlatform.iOS || TargetPlatform.fuchsia => false,
  };
}

/// Makes Enter send, and Shift+Enter a new line, for a multi-line text field.
///
/// A multi-line [TextField] inserts a line break on Enter. For a chat box that made a long prompt
/// possible only by pasting, while a one-line field made Enter the only key anyone had. This sits
/// above the field, sees Enter before it reaches the text, and calls [onSend] unless Shift is held
/// or an input method is still composing (a CJK or Arabic candidate being confirmed with Enter
/// must not send).
class EnterToSend extends StatelessWidget {
  const EnterToSend({
    super.key,
    required this.controller,
    required this.enabled,
    required this.onSend,
    required this.child,
  });

  final TextEditingController controller;

  /// False turns the handling off, so Enter is an ordinary line break.
  final bool enabled;
  final VoidCallback onSend;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onKeyEvent: (node, event) {
        if (!enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
        final isEnter = event.logicalKey == LogicalKeyboardKey.enter || event.logicalKey == LogicalKeyboardKey.numpadEnter;
        if (!isEnter || HardwareKeyboard.instance.isShiftPressed) return KeyEventResult.ignored;
        if (controller.value.composing.isValid && !controller.value.composing.isCollapsed) {
          return KeyEventResult.ignored;
        }
        onSend();
        return KeyEventResult.handled;
      },
      child: child,
    );
  }
}
