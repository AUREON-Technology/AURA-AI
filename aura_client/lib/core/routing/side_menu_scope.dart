import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../features/inbox/data/inbox_items.dart';
import '../../l10n/l10n.dart';
import '../design_system/design_system.dart';

/// Put above the routed page by the phone shell (`ShellLayout`, width under 768), which shows the
/// app's side menu as a drawer. A page asks it to open the menu; anywhere else (a wide window,
/// the desktop IDE, a widget test of one page) there is no scope and no menu button.
class SideMenuScope extends InheritedWidget {
  const SideMenuScope({super.key, required this.open, required super.child});

  /// Opens the side menu.
  final VoidCallback open;

  static SideMenuScope? maybeOf(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<SideMenuScope>();

  @override
  bool updateShouldNotify(SideMenuScope oldWidget) => false;
}

/// The button that opens the phone side menu, with a dot while something waits on the person or an
/// update is unread. Renders nothing outside the phone shell.
class SideMenuButton extends ConsumerWidget {
  const SideMenuButton({super.key});

  static const buttonKey = ValueKey('side-menu-button');

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final scope = SideMenuScope.maybeOf(context);
    if (scope == null) return const SizedBox.shrink();
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final attention = ref.watch(attentionProvider);
    final (dot, said) = switch (attention) {
      (waiting: > 0, news: _) => (palette.warning, l10n.inboxBadgeLabel(attention.waiting)),
      (waiting: _, news: true) => (palette.brand, l10n.sideMenuNews),
      _ => (null, null),
    };
    return IconButton(
      key: buttonKey,
      icon: Badge(
        key: const ValueKey('side-menu-button-dot'),
        isLabelVisible: dot != null,
        backgroundColor: dot,
        smallSize: 8,
        child: const Icon(Icons.menu),
      ),
      tooltip: [l10n.sideMenuOpen, ?said].join('. '),
      onPressed: scope.open,
    );
  }
}

/// The leading widget for the AppBar of a page the side menu opens (Chats, Projects, Code,
/// Settings): the menu button when the page is the bottom of the phone shell's stack, and null
/// otherwise, so a page pushed over another keeps the back arrow its AppBar draws by itself, and a
/// wide window keeps whatever it showed before.
Widget? sideMenuLeading(BuildContext context) {
  if (SideMenuScope.maybeOf(context) == null) return null;
  if (ModalRoute.of(context)?.impliesAppBarDismissal ?? false) return null;
  return const SideMenuButton();
}
