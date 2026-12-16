import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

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

  /// [pinned], for widgets that show or hide with it (the Latest button).
  final ValueNotifier<bool> pinnedListenable = ValueNotifier<bool>(true);

  void _track() {
    if (!hasClients) return;
    _pinned = isPinnedToBottom(position.pixels, position.maxScrollExtent);
    pinnedListenable.value = _pinned;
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
    pinnedListenable.value = true;
    animateTo(position.maxScrollExtent, duration: const Duration(milliseconds: 300), curve: Curves.easeOut);
  }

  @override
  void dispose() {
    removeListener(_track);
    pinnedListenable.dispose();
    super.dispose();
  }
}

/// A small pill over the end of the conversation, "Latest" with a down arrow, shown while AURA is
/// still answering and the reader has scrolled up to read something earlier. Tapping it goes back
/// to the newest text and follows it again.
class JumpToLatestButton extends StatelessWidget {
  const JumpToLatestButton({super.key, required this.controller, required this.working});

  final StickyBottomController controller;

  /// Whether a reply is streaming in this conversation. Only then does new text arrive out of view.
  final bool working;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return ValueListenableBuilder<bool>(
      valueListenable: controller.pinnedListenable,
      builder: (context, pinned, _) {
        final show = working && !pinned;
        return IgnorePointer(
          ignoring: !show,
          child: AnimatedOpacity(
            opacity: show ? 1 : 0,
            duration: const Duration(milliseconds: 150),
            child: Tooltip(
              message: l10n.chatJumpToLatestHint,
              child: Material(
                key: const Key('chat-jump-to-latest'),
                color: palette.surface,
                elevation: 3,
                shape: StadiumBorder(side: BorderSide(color: palette.border)),
                child: InkWell(
                  customBorder: const StadiumBorder(),
                  onTap: controller.scrollToEnd,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.xs + 2),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        // AURA is still writing below.
                        Container(
                          width: 6,
                          height: 6,
                          decoration: BoxDecoration(color: palette.brand, shape: BoxShape.circle),
                        ),
                        const SizedBox(width: AuraSpacing.sm),
                        Text(l10n.chatJumpToLatest, style: TextStyle(fontSize: 13, color: palette.textPrimary)),
                        const SizedBox(width: AuraSpacing.xs),
                        Icon(Icons.arrow_downward, size: 16, color: palette.textPrimary),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
