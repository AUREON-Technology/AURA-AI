import 'dart:async';

import 'package:flutter/foundation.dart' show ChangeNotifier, TargetPlatform, defaultTargetPlatform, kIsWeb, visibleForTesting;
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// What the person types with, as far as a browser lets the app tell.
///
/// A browser reports no "this device has a hardware keyboard". Width alone was the old guess, and
/// it is wrong for a tablet: an iPad or an Android tablet in the browser is 768 px or wider and
/// has an on-screen keyboard, with no Shift, so Enter sent the message and a line break could not
/// be typed at all. Two signals are watched instead, from the first interaction on:
///
/// - the kind of the last pointer: a mouse, trackpad or stylus means a desktop-style setup, a
///   finger means a touch screen;
/// - a physical-only key (Shift, Ctrl, Alt, Meta, Tab, Escape, an arrow, F1-F12), which an
///   on-screen keyboard never produces. One of these proves a hardware keyboard for the session.
///
/// Touch-only is "the last pointer was a finger and no physical key has been seen". Until
/// something is seen it is false, so a desktop browser behaves as before from its first key.
class InputModeTracker extends ChangeNotifier {
  InputModeTracker._();

  static final InputModeTracker instance = InputModeTracker._();

  bool _started = false;
  PointerDeviceKind? _lastPointer;
  bool _physicalKeyboard = false;
  bool _touchOnly = false;

  /// Whether the person appears to have only a touch screen (no hardware keyboard seen).
  bool get touchOnly => _touchOnly;

  /// Starts watching, once. Called by the composer on the web, the only build that guesses.
  void ensureStarted() {
    if (_started) return;
    _started = true;
    GestureBinding.instance.pointerRouter.addGlobalRoute(_onPointer);
    HardwareKeyboard.instance.addHandler(_onKey);
  }

  void _onPointer(PointerEvent event) {
    if (event is! PointerDownEvent && event is! PointerHoverEvent) return;
    noteInputDevice(event.kind);
  }

  bool _onKey(KeyEvent event) {
    if (event is KeyDownEvent && _isPhysicalOnly(event.logicalKey)) noteInputDevice(null, physicalKey: true);
    return false; // observe only: never consume the event
  }

  /// A key an on-screen keyboard does not have.
  static bool _isPhysicalOnly(LogicalKeyboardKey key) =>
      key == LogicalKeyboardKey.shiftLeft ||
      key == LogicalKeyboardKey.shiftRight ||
      key == LogicalKeyboardKey.controlLeft ||
      key == LogicalKeyboardKey.controlRight ||
      key == LogicalKeyboardKey.altLeft ||
      key == LogicalKeyboardKey.altRight ||
      key == LogicalKeyboardKey.metaLeft ||
      key == LogicalKeyboardKey.metaRight ||
      key == LogicalKeyboardKey.tab ||
      key == LogicalKeyboardKey.escape ||
      key == LogicalKeyboardKey.arrowUp ||
      key == LogicalKeyboardKey.arrowDown ||
      key == LogicalKeyboardKey.arrowLeft ||
      key == LogicalKeyboardKey.arrowRight ||
      (key.keyId >= LogicalKeyboardKey.f1.keyId && key.keyId <= LogicalKeyboardKey.f12.keyId);

  /// Records one observation. A pointer kind updates the last pointer; [physicalKey] proves a
  /// hardware keyboard. Public so a test can feed it without a browser.
  @visibleForTesting
  void noteInputDevice(PointerDeviceKind? pointer, {bool physicalKey = false}) {
    if (pointer != null) _lastPointer = pointer;
    if (physicalKey) _physicalKeyboard = true;
    final touchOnly = _lastPointer == PointerDeviceKind.touch && !_physicalKeyboard;
    if (touchOnly == _touchOnly) return;
    _touchOnly = touchOnly;
    notifyListeners();
  }

  @visibleForTesting
  void reset() {
    _lastPointer = null;
    _physicalKeyboard = false;
    if (_touchOnly) {
      _touchOnly = false;
      notifyListeners();
    }
  }
}

/// Whether Enter sends the message (and Shift+Enter starts a new line) rather than inserting a
/// line break. True where there is a hardware keyboard to expect (desktop, and a wide browser
/// window that is not on a touch screen alone); false on a phone, a narrow browser window or a
/// tablet's touch screen, where the on-screen Enter key is the only way to write a paragraph and
/// the Send button sends. [touchOnly] is [InputModeTracker.touchOnly] unless a test gives it.
bool enterSendsMessage({
  required double width,
  TargetPlatform? platform,
  bool isWeb = kIsWeb,
  bool? touchOnly,
}) {
  if (isWeb) return width >= 768 && !(touchOnly ?? InputModeTracker.instance.touchOnly);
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
class EnterToSend extends StatefulWidget {
  const EnterToSend({
    super.key,
    required this.controller,
    required this.enabled,
    required this.onSend,
    required this.child,
    @visibleForTesting this.guardStrayNewline = kIsWeb,
  });

  final TextEditingController controller;

  /// False turns the handling off, so Enter is an ordinary line break.
  final bool enabled;
  final VoidCallback onSend;
  final Widget child;

  /// Whether to empty a lone line break that lands right after a send (see the state's note).
  /// The web only: elsewhere the framework alone sees the key.
  final bool guardStrayNewline;

  @override
  State<EnterToSend> createState() => _EnterToSendState();
}

class _EnterToSendState extends State<EnterToSend> {
  Timer? _guardTimer;

  /// How long after a send a lone line break in the emptied composer is treated as the Enter
  /// that sent.
  static const _guardWindow = Duration(milliseconds: 150);

  @override
  void dispose() {
    _stopGuard();
    super.dispose();
  }

  void _stopGuard() {
    _guardTimer?.cancel();
    _guardTimer = null;
    widget.controller.removeListener(_dropStrayNewline);
  }

  /// On the web the field is a DOM text area. If the engine does not stop the browser's own
  /// handling of the Enter that sent, the browser inserts its line break afterwards, and a
  /// composer that was already cleared by then would keep a blank line (the screens clear it
  /// after awaiting the send's checks). Unconfirmed in a real browser (it needs a signed-in
  /// session); the guard is cheap and exact: for a moment after a send, a composer whose whole
  /// content is one line break is emptied again. Anything a person actually types is longer.
  void _dropStrayNewline() {
    final value = widget.controller.value;
    if (value.text == '\n') widget.controller.clear();
  }

  void _guardAfterSend() {
    _stopGuard();
    widget.controller.addListener(_dropStrayNewline);
    _guardTimer = Timer(_guardWindow, _stopGuard);
  }

  @override
  Widget build(BuildContext context) {
    return Focus(
      canRequestFocus: false,
      skipTraversal: true,
      onKeyEvent: (node, event) {
        if (!widget.enabled || event is! KeyDownEvent) return KeyEventResult.ignored;
        final isEnter = event.logicalKey == LogicalKeyboardKey.enter || event.logicalKey == LogicalKeyboardKey.numpadEnter;
        if (!isEnter || HardwareKeyboard.instance.isShiftPressed) return KeyEventResult.ignored;
        final value = widget.controller.value;
        if (value.composing.isValid && !value.composing.isCollapsed) {
          return KeyEventResult.ignored;
        }
        if (widget.guardStrayNewline) _guardAfterSend();
        widget.onSend();
        return KeyEventResult.handled;
      },
      child: widget.child,
    );
  }
}
