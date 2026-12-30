import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/app_destinations.dart';
import 'package:aura_client/features/generated_files/data/generated_files_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

/// An empty chat, the first screen of the phone and web app: one question, four short ways to
/// start, and the way back to the chat before this one. The message box under it does the rest
/// (docs/plans/simpler-app-screens_plan.md, step 3).
class EmptyStateChat extends ConsumerWidget {
  /// Given the opening words of a message, for the person to finish. Nothing is sent.
  final ValueChanged<String> onSuggestionSelected;

  /// The way back to the chat before this one. Null where the list of chats is already on screen.
  final Widget? lastChat;

  const EmptyStateChat({super.key, required this.onSuggestionSelected, this.lastChat});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final makesImages = ref.watch(generatedMediaCapabilitiesProvider).value?.images ?? false;

    // Each leads to something the app has. No calendar, finance or health: there is no screen for
    // them, so a first-run user would save something they can never find (design review MOB-1).
    final starts = <(String key, String label, VoidCallback onTap)>[
      ('explain', l10n.chatStartExplain, () => onSuggestionSelected(l10n.chatStartExplainWords)),
      ('write', l10n.chatStartWrite, () => onSuggestionSelected(l10n.chatStartWriteWords)),
      if (makesImages) ('image', l10n.chatCreateImage, () => onSuggestionSelected(l10n.chatCreateImagePrefix)),
      ('code', l10n.chatStartCode, () => context.go(AppDestination.code.location)),
    ];

    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.lg, vertical: AuraSpacing.xl),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: AuraEntrance(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Semantics(
                  header: true,
                  child: Text(
                    l10n.chatEmptyTitle,
                    textAlign: TextAlign.center,
                    style: Theme.of(context).textTheme.headlineSmall?.copyWith(
                          fontWeight: FontWeight.w700,
                          color: palette.textPrimary,
                        ),
                  ),
                ),
                const SizedBox(height: AuraSpacing.xl),
                Wrap(
                  alignment: WrapAlignment.center,
                  spacing: AuraSpacing.sm,
                  runSpacing: AuraSpacing.sm,
                  children: [
                    for (final (key, label, onTap) in starts)
                      ActionChip(
                        key: ValueKey('chat-start-$key'),
                        label: Text(label),
                        shape: const StadiumBorder(),
                        side: BorderSide(color: palette.border),
                        backgroundColor: palette.surface,
                        materialTapTargetSize: MaterialTapTargetSize.padded,
                        onPressed: onTap,
                      ),
                  ],
                ),
                if (lastChat case final last?) ...[
                  const SizedBox(height: AuraSpacing.lg),
                  last,
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// The small line under the message box on Home: AURA can be wrong.
class HomeDisclaimer extends StatelessWidget {
  const HomeDisclaimer({super.key});

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.sm),
      child: Text(
        context.l10n.homeDisclaimer,
        key: const ValueKey('home-disclaimer'),
        textAlign: TextAlign.center,
        style: TextStyle(fontSize: 12, color: palette.textSecondary),
      ),
    );
  }
}
