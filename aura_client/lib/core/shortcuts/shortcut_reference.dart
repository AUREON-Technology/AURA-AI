import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/text_direction.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

/// One line of the shortcut reference: what it does, and the key that does it. [key] is written
/// with Control; on Apple platforms the reference shows Command in its place, as the bindings
/// themselves do (each is bound for both).
@immutable
class ShortcutEntry {
  const ShortcutEntry(this.label, this.key, {this.appleKey});

  final String Function(AppLocalizations l10n) label;
  final SingleActivator key;

  /// The key on Apple platforms, when it is not simply [key] with Command for Control.
  final SingleActivator? appleKey;
}

/// A titled group of [ShortcutEntry] lines.
@immutable
class ShortcutSection {
  const ShortcutSection(this.title, this.entries);

  final String Function(AppLocalizations l10n) title;
  final List<ShortcutEntry> entries;
}

/// The app-wide shortcuts `ShellLayout` binds. The shell builds its bindings from this list, so
/// the reference cannot list a key that does nothing.
abstract final class AppShortcutKeys {
  static const palette = SingleActivator(LogicalKeyboardKey.keyK, control: true);
  static const reference = SingleActivator(LogicalKeyboardKey.slash, control: true);
  static const tab1 = SingleActivator(LogicalKeyboardKey.digit1, control: true);
  static const tab2 = SingleActivator(LogicalKeyboardKey.digit2, control: true);
  static const tab3 = SingleActivator(LogicalKeyboardKey.digit3, control: true);
}

/// The tab keys in order: the first opens the first tab.
const List<SingleActivator> appTabKeys = [AppShortcutKeys.tab1, AppShortcutKeys.tab2, AppShortcutKeys.tab3];

/// The same activator with Command in place of Control.
SingleActivator withCommand(SingleActivator key) => SingleActivator(
      key.trigger,
      meta: true,
      shift: key.shift,
      alt: key.alt,
    );

/// [key] bound for both Control and Command, as every app-wide shortcut is.
Iterable<SingleActivator> bothModifiers(SingleActivator key) => [key, withCommand(key)];

/// The sections the reference shows. The desktop IDE's own keys are listed only where the IDE
/// runs; `test/core/shortcuts/shortcut_reference_test.dart` checks each against the IDE's bindings.
///
/// The tab keys are bound only outside a browser, which keeps Ctrl+1 to Ctrl+9 for its own tabs.
List<ShortcutSection> shortcutSections({required bool desktopIde, required int tabCount, bool web = kIsWeb}) => [
      ShortcutSection((l) => l.shortcutsSectionApp, [
        ShortcutEntry((l) => l.shortcutsCommandPalette, AppShortcutKeys.palette),
        ShortcutEntry((l) => l.shortcutsReference, AppShortcutKeys.reference),
        if (!web) ...[
          for (final (index, key) in appTabKeys.take(tabCount).indexed)
            ShortcutEntry((l) => l.shortcutsTab(index + 1), key),
        ],
      ]),
      ShortcutSection((l) => l.shortcutsSectionChat, [
        ShortcutEntry((l) => l.shortcutsSend, const SingleActivator(LogicalKeyboardKey.enter)),
        ShortcutEntry((l) => l.shortcutsNewLine, const SingleActivator(LogicalKeyboardKey.enter, shift: true)),
      ]),
      if (desktopIde)
        ShortcutSection((l) => l.shortcutsSectionIde, desktopIdeShortcutEntries),
    ];

/// The desktop IDE's keys, as `DesktopShortcuts` binds them.
final List<ShortcutEntry> desktopIdeShortcutEntries = [
  ShortcutEntry((l) => l.shortcutsIdeCommandPalette,
      const SingleActivator(LogicalKeyboardKey.keyP, control: true, shift: true)),
  ShortcutEntry((l) => l.shortcutsIdeQuickOpen, const SingleActivator(LogicalKeyboardKey.keyP, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeSave, const SingleActivator(LogicalKeyboardKey.keyS, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeCloseTab, const SingleActivator(LogicalKeyboardKey.keyW, control: true)),
  // On macOS Ctrl+Tab is the system's, so the IDE uses Cmd+Option+arrow there.
  ShortcutEntry((l) => l.shortcutsIdeNextTab, const SingleActivator(LogicalKeyboardKey.tab, control: true),
      appleKey: const SingleActivator(LogicalKeyboardKey.arrowRight, meta: true, alt: true)),
  ShortcutEntry((l) => l.shortcutsIdePreviousTab,
      const SingleActivator(LogicalKeyboardKey.tab, control: true, shift: true),
      appleKey: const SingleActivator(LogicalKeyboardKey.arrowLeft, meta: true, alt: true)),
  ShortcutEntry((l) => l.ideSearchTitle, const SingleActivator(LogicalKeyboardKey.keyF, control: true, shift: true)),
  ShortcutEntry((l) => l.shortcutsIdeSidebar, const SingleActivator(LogicalKeyboardKey.keyB, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeChat, const SingleActivator(LogicalKeyboardKey.keyL, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeAgentPanel, const SingleActivator(LogicalKeyboardKey.keyJ, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeBottomPanel,
      const SingleActivator(LogicalKeyboardKey.keyJ, control: true, shift: true)),
  ShortcutEntry((l) => l.shortcutsIdeTerminal, const SingleActivator(LogicalKeyboardKey.backquote, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeSettings, const SingleActivator(LogicalKeyboardKey.comma, control: true)),
  ShortcutEntry((l) => l.shortcutsIdeSuggest, const SingleActivator(LogicalKeyboardKey.space, control: true)),
];

/// Whether keys are written with Command rather than Control.
bool _usesCommand(TargetPlatform platform) =>
    platform == TargetPlatform.macOS || platform == TargetPlatform.iOS;

/// The key names of [entry], in order, as the reference shows them on [platform].
@visibleForTesting
List<String> entryKeyLabels(ShortcutEntry entry, {required TargetPlatform platform}) {
  final apple = _usesCommand(platform);
  return keyLabels(apple ? entry.appleKey ?? entry.key : entry.key, platform: platform);
}

/// The key names of [key], in order.
@visibleForTesting
List<String> keyLabels(SingleActivator key, {required TargetPlatform platform}) {
  final apple = _usesCommand(platform);
  return [
    if (key.control) apple ? '⌘' : 'Ctrl',
    if (key.meta && !key.control) apple ? '⌘' : 'Meta',
    if (key.alt) apple ? '⌥' : 'Alt',
    if (key.shift) apple ? '⇧' : 'Shift',
    _triggerLabel(key.trigger),
  ];
}

String _triggerLabel(LogicalKeyboardKey key) {
  if (key == LogicalKeyboardKey.enter) return 'Enter';
  if (key == LogicalKeyboardKey.space) return 'Space';
  if (key == LogicalKeyboardKey.tab) return 'Tab';
  if (key == LogicalKeyboardKey.backquote) return '`';
  if (key == LogicalKeyboardKey.comma) return ',';
  if (key == LogicalKeyboardKey.slash) return '/';
  if (key == LogicalKeyboardKey.arrowLeft) return '←';
  if (key == LogicalKeyboardKey.arrowRight) return '→';
  return key.keyLabel.toUpperCase();
}

/// Opens the keyboard shortcut reference.
Future<void> showShortcutReference(BuildContext context, {int? tabCount, bool web = kIsWeb}) {
  return showDialog<void>(
    context: context,
    builder: (context) => ShortcutReferenceDialog(
      sections: shortcutSections(
        desktopIde: isDesktopIde,
        tabCount: tabCount ?? (isDesktopIde ? 2 : 3),
        web: web,
      ),
    ),
  );
}

/// The reference itself: each section's shortcuts, with their keys written for this platform.
class ShortcutReferenceDialog extends StatelessWidget {
  const ShortcutReferenceDialog({super.key, required this.sections, this.platform});

  final List<ShortcutSection> sections;

  /// The platform the keys are written for; the running one when null.
  final TargetPlatform? platform;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final target = platform ?? defaultTargetPlatform;
    return AlertDialog(
      key: const ValueKey('shortcut-reference'),
      title: Text(l10n.shortcutsTitle),
      content: SizedBox(
        width: 460,
        child: ListView(
          shrinkWrap: true,
          children: [
            for (final section in sections) ...[
              Padding(
                padding: const EdgeInsets.only(top: AuraSpacing.md, bottom: AuraSpacing.xs),
                child: Text(
                  section.title(l10n),
                  style: TextStyle(fontWeight: FontWeight.w600, color: palette.textSecondary, fontSize: 12),
                ),
              ),
              for (final entry in section.entries)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 4),
                  child: Row(
                    children: [
                      Expanded(child: Text(entry.label(l10n))),
                      LtrContent(
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            for (final label in entryKeyLabels(entry, platform: target))
                              Container(
                                margin: const EdgeInsetsDirectional.only(start: 4),
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: palette.surfaceVariant,
                                  borderRadius: BorderRadius.circular(AuraRadius.sm),
                                  border: Border.all(color: palette.border),
                                ),
                                child: Text(label, style: AuraTypography.code(palette, fontSize: 12)),
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.of(context).pop(), child: Text(l10n.close)),
      ],
    );
  }
}
