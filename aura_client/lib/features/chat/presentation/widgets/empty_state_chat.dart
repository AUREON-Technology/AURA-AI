import 'package:flutter/material.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Copilot's first screen, the Home of the phone and web app: the AURA mark, Copilot's greeting
/// and three ways to start (navy redesign, docs/plans/client-navy-redesign_plan.md, decision 5:
/// the design's layout with Copilot's own wording and suggestions).
///
/// It is the screen a new user sees most, so it carries the brand mark rather
/// than the neutral grey icon [AuraEmptyState] uses for "nothing here yet" --
/// an empty conversation is an invitation, not an absence.
class EmptyStateChat extends StatelessWidget {
  final Function(String) onSuggestionSelected;

  /// The way back to the chat before this one, above the suggestions. Null where the list of chats
  /// is already on screen.
  final Widget? lastChat;

  const EmptyStateChat({super.key, required this.onSuggestionSelected, this.lastChat});

  /// How many of Copilot's suggestions the Home shows, as the design does: the first ones of the
  /// list below, in its order.
  static const int shownSuggestions = 3;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final textTheme = Theme.of(context).textTheme;

    final suggestions = [
      (
        Icons.lightbulb_outline,
        l10n.chatSuggestExplainTitle,
        l10n.chatSuggestExplainSubtitle,
        l10n.chatSuggestExplainPrompt,
      ),
      // No suggestion leads to calendar, finance or health: the app has no screen for them, so a
      // first-run user would save something they can never find (design review MOB-1). A task
      // has one again (owner decision F-8): the Tasks page, from the side menu or Settings, and
      // the "saved" snackbar's View tasks.
      (
        Icons.check_circle_outline,
        l10n.chatSuggestTaskTitle,
        l10n.chatSuggestTaskSubtitle,
        l10n.chatSuggestTaskPrompt,
      ),
      (
        Icons.edit_note_outlined,
        l10n.chatSuggestWriteTitle,
        l10n.chatSuggestWriteSubtitle,
        l10n.chatSuggestWritePrompt,
      ),
      (
        Icons.psychology_outlined,
        l10n.chatSuggestMemoryTitle,
        l10n.chatSuggestMemorySubtitle,
        l10n.chatSuggestMemoryPrompt,
      ),
    ];

    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.symmetric(
          horizontal: AuraSpacing.lg,
          vertical: AuraSpacing.xl,
        ),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              const ExcludeSemantics(
                child: AuraEntrance(
                  offset: 0,
                  child: AuraBreathe(child: HomeBrandMark()),
                ),
              ),
              const SizedBox(height: AuraSpacing.xl),
              AuraEntrance(
                delay: AuraEntrance.stagger(1),
                child: Semantics(
                  header: true,
                  child: Text(
                    l10n.chatEmptyTitle,
                    textAlign: TextAlign.center,
                    style: textTheme.headlineSmall?.copyWith(
                      fontWeight: FontWeight.w700,
                      color: palette.textPrimary,
                    ),
                  ),
                ),
              ),
              const SizedBox(height: AuraSpacing.sm),
              AuraEntrance(
                delay: AuraEntrance.stagger(2),
                child: Text(
                  l10n.chatEmptyMessage,
                  textAlign: TextAlign.center,
                  style: textTheme.bodyMedium?.copyWith(
                    color: palette.textSecondary,
                  ),
                ),
              ),
              const SizedBox(height: AuraSpacing.xl),
              ?lastChat,
              for (final (i, s) in suggestions.take(shownSuggestions).indexed) ...[
                if (i > 0) const SizedBox(height: AuraSpacing.md),
                AuraEntrance(
                  delay: AuraEntrance.stagger(i + 3),
                  child: HomeSuggestionCard(
                    key: ValueKey('home-suggestion-$i'),
                    icon: s.$1,
                    title: s.$2,
                    subtitle: s.$3,
                    onTap: () => onSuggestionSelected(s.$4),
                  ),
                ),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

/// The AURA mark at the top of Home: the app icon in a round tile ringed in the accent, with a
/// soft glow of the same colour around it.
class HomeBrandMark extends StatelessWidget {
  const HomeBrandMark({super.key, this.size = 88});

  final double size;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Container(
      key: const ValueKey('home-brand-mark'),
      width: size,
      height: size,
      padding: const EdgeInsets.all(AuraSpacing.md),
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        color: palette.surface,
        border: Border.all(color: palette.brand, width: 3),
        boxShadow: [
          BoxShadow(color: palette.brand.withValues(alpha: 0.35), blurRadius: 36, spreadRadius: 2),
        ],
      ),
      child: ClipOval(
        child: Image.asset(
          'assets/app_icon.png',
          fit: BoxFit.contain,
          excludeFromSemantics: true,
          errorBuilder: (_, _, _) => Icon(Icons.auto_awesome, color: palette.brand, size: size * 0.4),
        ),
      ),
    );
  }
}

/// One way to start on Home: an accent icon, a title and a one-line description on a card. A tap
/// puts the suggestion's prompt in the message box, as before; nothing is sent until Send.
class HomeSuggestionCard extends StatelessWidget {
  const HomeSuggestionCard({
    super.key,
    required this.icon,
    required this.title,
    required this.subtitle,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final radius = BorderRadius.circular(AuraRadius.lg);
    return Semantics(
      button: true,
      label: '$title. $subtitle',
      excludeSemantics: true,
      child: Material(
        color: palette.surface,
        shape: RoundedRectangleBorder(borderRadius: radius, side: BorderSide(color: palette.border)),
        child: InkWell(
          borderRadius: radius,
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsetsDirectional.symmetric(
              horizontal: AuraSpacing.lg,
              vertical: AuraSpacing.md,
            ),
            child: Row(
              children: [
                Icon(icon, size: 20, color: palette.brandOnSurfaceText),
                const SizedBox(width: AuraSpacing.md),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        title,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          fontSize: 15,
                          color: palette.textPrimary,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        subtitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 13, color: palette.textSecondary),
                      ),
                    ],
                  ),
                ),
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
