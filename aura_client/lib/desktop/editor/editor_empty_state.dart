/// What the editor area shows with a folder open and no file (design:
/// docs/design/aura-ide/main-window.jpg): the logo, the name, and how to reach the agent.
///
/// The shortcut is a hint, not a button: it must not look pressable.
library;

import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/desktop_commands.dart';
import 'package:aura_client/l10n/l10n.dart';

class EditorEmptyState extends StatelessWidget {
  const EditorEmptyState({super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final hint = text.bodySmall?.copyWith(color: palette.textSecondary);
    // The key Ctrl/Cmd+L is bound to in desktop_shortcuts.dart.
    final keys = '${modifierLabel(Theme.of(context).platform)}+L';

    // Scrolls: with the bottom panel open in a short window there is little height left.
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(AuraSpacing.lg),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(AuraRadius.lg),
              child: Image.asset('assets/app_icon.png', width: 56, height: 56, excludeFromSemantics: true),
            ),
            const SizedBox(height: AuraSpacing.md),
            Text(
              context.l10n.appNameIde,
              textAlign: TextAlign.center,
              style: text.titleLarge?.copyWith(color: palette.textPrimary),
            ),
            const SizedBox(height: AuraSpacing.sm),
            // One announcement: "Code with Agent, Ctrl+L".
            MergeSemantics(
              child: Wrap(
                alignment: WrapAlignment.center,
                crossAxisAlignment: WrapCrossAlignment.center,
                spacing: AuraSpacing.sm,
                runSpacing: AuraSpacing.xs,
                children: [
                  Text(context.l10n.ideEmptyCodeWithAgent, style: hint),
                  DecoratedBox(
                    decoration: BoxDecoration(
                      color: palette.surfaceVariant,
                      borderRadius: BorderRadius.circular(AuraRadius.sm),
                    ),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.sm, vertical: 2),
                      // Key names read left to right in either language.
                      child: Text(keys, textDirection: TextDirection.ltr, style: hint),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
