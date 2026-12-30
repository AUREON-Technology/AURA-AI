import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/router.dart' show ShellLayout, isReachableRoute;
import 'package:aura_client/core/routing/side_menu.dart' show ProfileInitialAvatar, profileDisplayName;
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/auth/presentation/legal_links_text.dart';
import 'package:aura_client/features/auth/presentation/sign_out_confirmation.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The rows and pieces Settings' pages share: its list, the desktop app's You, and the group pages.

/// Opens one of Settings' pages. Beside a detail pane (the web layout) it replaces what the pane
/// shows; everywhere else it stacks the page on top, as the mobile app always did.
///
/// [inPane] marks an Engineer page (remote control, GitHub, preferences): it opens in the pane
/// with the menu still on screen. Without the flag the shell would treat it as an Engineer page
/// and switch tabs, which is what the Engineer row itself is meant to do.
void openSettingsPage(BuildContext context, String path, {bool inPane = false}) => openFromList(
      context,
      path,
      paneQuery: inPane ? const {ShellLayout.fromSettingsParam: ShellLayout.fromSettingsValue} : null,
    );

bool isSettingsPageOpen(BuildContext context, String path) =>
    AuraPaneScope.maybeOf(context)?.isSelected(path) ?? false;

/// Whether this build routes [path]. A row for a screen it does not route would only bounce the
/// person back to the landing screen (the desktop app shows few of them), so it is left out.
bool settingsRouted(String path) => isReachableRoute(path, desktop: isDesktopIde);

/// A heading and its card of rows, or nothing when this build shows none of them.
List<Widget> settingsSection(String title, List<Widget> rows) => [
  if (rows.isNotEmpty) ...[
    AuraSectionLabel(title),
    settingsCard(rows),
    const SizedBox(height: AuraSpacing.xl),
  ],
];

/// A row for each legal page this build links (all three by default: the live policy page), and with
/// [contact], how to reach the people behind AURA first.
List<Widget> settingsLegalRows(BuildContext context, WidgetRef ref, {bool contact = false}) {
  final l10n = context.l10n;
  final links = ref.watch(legalLinksProvider);
  final palette = AuraPalette.of(context);
  Widget row(String key, IconData icon, String title, Uri uri) => AuraListTile(
        key: Key('settings-legal-$key'),
        icon: icon,
        title: title,
        trailing: Icon(Icons.open_in_new, size: 18, color: palette.textDisabled),
        onTap: () => openLegalPage(context, ref.read(legalPageLauncherProvider), uri),
      );
  return [
    if (contact && links.contact != null)
      row('contact', Icons.support_agent_outlined, l10n.settingsContactUs, links.contact!),
    if (links.terms != null) row('terms', Icons.description_outlined, l10n.legalTerms, links.terms!),
    if (links.privacy != null) row('privacy', Icons.privacy_tip_outlined, l10n.legalPrivacy, links.privacy!),
    if (links.refund != null) row('refund', Icons.receipt_long_outlined, l10n.legalRefund, links.refund!),
  ];
}

/// A card of rows with a hairline between them.
Widget settingsCard(List<Widget> rows) => AuraCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          for (final (i, row) in rows.indexed) ...[
            if (i > 0) const SettingsRowDivider(),
            row,
          ],
        ],
      ),
    );

/// The person's initial, name and email at the top of Settings; opens Account.
class SettingsProfileHeader extends ConsumerWidget {
  const SettingsProfileHeader({super.key, required this.selected, required this.onTap});

  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    // With no name to show (still loading, or a profile without one) the header reads just
    // "Edit profile".
    final profile = ref.watch(authProvider).value;
    final name = profileDisplayName(profile, fallback: '');
    final email = profile?.email ?? '';
    // Someone with no name is shown by their email, so it is not written twice.
    final subtitle = email.isNotEmpty && email != name ? email : l10n.settingsEditProfile;
    final radius = BorderRadius.circular(AuraRadius.lg);
    return Semantics(
      button: true,
      selected: selected,
      label: name.isEmpty ? subtitle : '$name. $subtitle',
      excludeSemantics: true,
      child: Material(
        color: selected ? palette.brand.withValues(alpha: 0.10) : Colors.transparent,
        borderRadius: radius,
        child: InkWell(
          key: const ValueKey('settings-profile-header'),
          borderRadius: radius,
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.md),
            child: Row(
              children: [
                ProfileInitialAvatar(name: name, radius: 28),
                const SizedBox(width: AuraSpacing.lg),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        name.isEmpty ? subtitle : name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.titleMedium?.copyWith(
                              color: palette.textPrimary,
                              fontWeight: FontWeight.w600,
                            ),
                      ),
                      if (name.isNotEmpty) ...[
                        const SizedBox(height: 2),
                        Text(
                          subtitle,
                          style: Theme.of(context).textTheme.bodySmall?.copyWith(color: palette.textSecondary),
                        ),
                      ],
                    ],
                  ),
                ),
                Icon(Icons.chevron_right, color: palette.textDisabled),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Sign out, at the foot of Settings: an outlined button in the danger colour. It asks first,
/// as every sign-out does ([confirmAndSignOut]: it wipes this device's AURA data), then opens the
/// login page.
class SettingsSignOutButton extends ConsumerWidget {
  const SettingsSignOutButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    return SizedBox(
      height: 52,
      child: OutlinedButton.icon(
        key: const ValueKey('settings-sign-out'),
        style: OutlinedButton.styleFrom(
          foregroundColor: palette.danger,
          side: BorderSide(color: palette.border),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(AuraRadius.lg)),
          textStyle: Theme.of(context).textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600),
        ),
        onPressed: () async {
          final signedOut = await confirmAndSignOut(context, ref);
          if (signedOut && context.mounted) context.go('/login');
        },
        icon: const Icon(Icons.logout, size: 20),
        label: Text(context.l10n.signOut),
      ),
    );
  }
}

/// Sign out as the last row of Settings' list, in the danger colour; asks first, as
/// [SettingsSignOutButton] does.
class SettingsSignOutRow extends ConsumerWidget {
  const SettingsSignOutRow({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final danger = AuraPalette.of(context).danger;
    final title = Theme.of(context).textTheme.titleSmall?.copyWith(color: danger);
    return Theme(
      data: Theme.of(context).copyWith(textTheme: Theme.of(context).textTheme.copyWith(titleSmall: title)),
      child: AuraListTile(
        key: const ValueKey('settings-sign-out'),
        icon: Icons.logout,
        iconColor: danger,
        title: context.l10n.signOut,
        trailing: const SizedBox.shrink(),
        onTap: () async {
          final signedOut = await confirmAndSignOut(context, ref);
          if (signedOut && context.mounted) context.go('/login');
        },
      ),
    );
  }
}

class SettingsRowDivider extends StatelessWidget {
  const SettingsRowDivider({super.key});
  @override
  Widget build(BuildContext context) =>
      Divider(height: 1, indent: 56, color: AuraPalette.of(context).border);
}

class SettingsAboutCard extends StatelessWidget {
  const SettingsAboutCard({super.key});

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          context.l10n.settingsAboutTitle,
          style: Theme.of(context).textTheme.titleSmall,
        ),
        const SizedBox(height: AuraSpacing.sm),
        Text(
          context.l10n.settingsAboutBody,
          style: Theme.of(context).textTheme.bodySmall,
        ),
      ],
    );
  }
}
