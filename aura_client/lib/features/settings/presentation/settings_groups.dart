import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'settings_rows.dart';

/// Settings' groups, each a page of its own at `/settings/<name>` (simpler app layout,
/// 2026-12-13). Appearance is one page already, so its row opens `/appearance` itself.
enum SettingsGroup {
  account,
  workspace,
  connections,
  code,
  help;

  /// The group's page.
  String get path => '/settings/$name';

  /// The group named [name] in an address, or null for a name no group has.
  static SettingsGroup? named(String? name) {
    for (final group in values) {
      if (group.name == name) return group;
    }
    return null;
  }

  /// The pages the group's rows open, so the Settings list marks the group while one is open
  /// beside it.
  List<String> get members => switch (this) {
        SettingsGroup.account => const ['/profile', '/sign-in-methods', '/two-step', '/permissions'],
        SettingsGroup.workspace => const ['/workspaces', '/team-chats', '/plan', '/usage', '/analytics'],
        SettingsGroup.connections => const [
            '/engineer-remote-control',
            '/desktop-devices',
            '/engineer-daemon',
            '/github-connect',
            '/automations',
            '/server-environment',
          ],
        SettingsGroup.code => const ['/engineer-preferences', '/engineer-notifications'],
        SettingsGroup.help => const ['/feedback', '/models'],
      };

  String title(AppLocalizations l10n) => switch (this) {
        SettingsGroup.account => l10n.settingsSectionAccount,
        SettingsGroup.workspace => l10n.settingsGroupWorkspace,
        SettingsGroup.connections => l10n.settingsGroupConnections,
        SettingsGroup.code => l10n.sideMenuCode,
        SettingsGroup.help => l10n.settingsGroupHelp,
      };

  String subtitle(AppLocalizations l10n) => switch (this) {
        SettingsGroup.account => l10n.settingsAccountSubtitle,
        SettingsGroup.workspace => l10n.settingsGroupWorkspaceSubtitle,
        SettingsGroup.connections => l10n.settingsGroupConnectionsSubtitle,
        SettingsGroup.code => l10n.settingsGroupCodeSubtitle,
        SettingsGroup.help => l10n.settingsGroupHelpSubtitle,
      };

  IconData get icon => switch (this) {
        SettingsGroup.account => Icons.person_outline,
        SettingsGroup.workspace => Icons.workspace_premium_outlined,
        SettingsGroup.connections => Icons.cable_outlined,
        SettingsGroup.code => Icons.code_outlined,
        SettingsGroup.help => Icons.help_outline,
      };
}

/// Whether [group]'s page, or a page it opened, is the one beside the Settings list.
bool _groupOpen(BuildContext context, SettingsGroup group) =>
    isSettingsPageOpen(context, group.path) || group.members.any((path) => isSettingsPageOpen(context, path));

/// Settings' own list on every build but the desktop IDE: the profile row, which opens Account,
/// and one row for each other group, with Appearance between Code and Help as the design draws it.
List<Widget> settingsGroupRows(BuildContext context, WidgetRef ref) {
  final l10n = context.l10n;
  Widget row(SettingsGroup group) => AuraListTile(
        key: ValueKey('settings-group-${group.name}'),
        icon: group.icon,
        title: group.title(l10n),
        subtitle: group.subtitle(l10n),
        trailing: const Icon(Icons.chevron_right),
        selected: _groupOpen(context, group),
        onTap: () => openSettingsPage(context, group.path),
      );
  return [
    SettingsProfileHeader(
      subtitle: l10n.settingsAccountSubtitle,
      selected: _groupOpen(context, SettingsGroup.account),
      onTap: () => openSettingsPage(context, SettingsGroup.account.path),
    ),
    const SizedBox(height: AuraSpacing.lg),
    AuraCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          row(SettingsGroup.workspace),
          const SettingsRowDivider(),
          row(SettingsGroup.connections),
          const SettingsRowDivider(),
          row(SettingsGroup.code),
          const SettingsRowDivider(),
          AuraListTile(
            key: const ValueKey('settings-group-appearance'),
            icon: Icons.palette_outlined,
            title: l10n.appearanceTitle,
            subtitle: l10n.settingsGroupAppearanceSubtitle,
            trailing: const Icon(Icons.chevron_right),
            selected: isSettingsPageOpen(context, '/appearance'),
            onTap: () => openSettingsPage(context, '/appearance'),
          ),
          const SettingsRowDivider(),
          row(SettingsGroup.help),
        ],
      ),
    ),
  ];
}
