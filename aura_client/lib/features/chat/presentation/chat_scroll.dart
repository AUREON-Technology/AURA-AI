import 'package:flutter/widgets.dart';

/// Whether a scroll position is at the end of its content, give or take [threshold] pixels.
bool isPinnedToBottom(double pixels, double maxScrollExtent, {double threshold = 80}) =>
    maxScrollExtent - pixels <= threshold;

/// A [ScrollController] for a conversation that keeps the newest text in view while it grows.
///
/// It remembers whether the reader is at the bottom. While they are, new content (a streamed
/// answer adding a line at a time) scrolls into view by itself; once they scroll up to re-read
/// something, it stops, and scrolling back down re-pins it. Growth alone never un-pins: content
/// changing size moves the end, not the reader's position, so only the reader's own scrolling
/// decides.
class StickyBottomController extends ScrollController {
  StickyBottomController() {
    addListener(_track);
  }

  bool _pinned = true;

  /// Whether the next growth of the content should be followed.
  bool get pinned => _pinned;

  void _track() {
    if (!hasClients) return;
    _pinned = isPinnedToBottom(position.pixels, position.maxScrollExtent);
  }

  /// Brings the end into view after the current frame has laid out the new content, when pinned.
  void followIfPinned() {
    if (!_pinned) return;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (hasClients && _pinned) position.jumpTo(position.maxScrollExtent);
    });
  }

  /// Scrolls to the end (a message the reader just sent) and pins to it.
  void scrollToEnd() {
    if (!hasClients) return;
    _pinned = true;
    animateTo(position.maxScrollExtent, duration: const Duration(milliseconds: 300), curve: Curves.easeOut);
  }

  @override
  void dispose() {
    removeListener(_track);
    super.dispose();
  }
}
