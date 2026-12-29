import 'package:flutter/material.dart';

import '../../l10n/l10n.dart';

/// The free space a list leaves under its last row on the pages that show the shell's Ask Copilot
/// button (`ShellLayout.showsAskCopilot`): the button's 56, its 16 margin, and a gap of 16.
const double askCopilotClearance = 88;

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

/// The button that opens the phone side menu. Renders nothing outside the phone shell.
class SideMenuButton extends StatelessWidget {
  const SideMenuButton({super.key});

  static const buttonKey = ValueKey('side-menu-button');

  @override
  Widget build(BuildContext context) {
    final scope = SideMenuScope.maybeOf(context);
    if (scope == null) return const SizedBox.shrink();
    return IconButton(
      key: buttonKey,
      icon: const Icon(Icons.menu),
      tooltip: context.l10n.sideMenuOpen,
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
