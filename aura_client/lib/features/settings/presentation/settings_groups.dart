import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/account/account_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_providers.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'settings_rows.dart';

/// The Settings rows that open a page of rows, at `/settings/<name>` (simpler app, step 4,
/// 2026-12-30). The other rows open a page of their own: Plan and usage, Appearance and language,
/// Notifications, Permissions.
enum SettingsGroup {
  account,
  personalization,
  apps,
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

  /// Where the page of a group Settings no longer has went, or null for a name it never had.
  static String? movedTo(String? name) => switch (name) {
        'workspace' => '/plan',
        'connections' => apps.path,
        'code' => '/permissions',
        _ => null,
      };

  /// The pages the group's rows open, so the Settings list marks the group while one is open
  /// beside it.
  List<String> get members => switch (this) {
        SettingsGroup.account => const ['/profile', '/sign-in-methods', '/two-step'],
        SettingsGroup.personalization => const ['/skills'],
        SettingsGroup.apps => const [
            '/engineer-remote-control',
            '/engineer-daemon',
            '/github-connect',
            '/automations',
            '/server-environment',
          ],
        SettingsGroup.help => const [],
      };

  String title(AppLocalizations l10n) => switch (this) {
        SettingsGroup.account => l10n.settingsSectionAccount,
        SettingsGroup.personalization => l10n.settingsPersonalizationTitle,
        SettingsGroup.apps => l10n.settingsAppsTitle,
        SettingsGroup.help => l10n.settingsGroupHelp,
      };
}

/// "Free · 13 messages left today" under Plan and usage, or the team's name while the app is in one.
/// Null until it is known, or when nothing is counted: a row without a second line says nothing
/// wrong.
String? _planLine(BuildContext context, WidgetRef ref) {
  final team = ref.watch(activeWorkspaceProvider);
  if (team != null && team.isTeam) return team.name;
  final usage = ref.watch(accountUsageProvider).value;
  final plan = usage?.planId;
  if (usage == null || plan == null) return null;
  final l10n = context.l10n;
  final day = usage.windows.where((w) => w.name == 'day' && w.messagesAllowed > 0).firstOrNull;
  final allowed = usage.messagesAllowed ?? 0;
  final left = day != null
      ? l10n.planNoticeMessagesDay((day.messagesAllowed - day.messagesUsed).clamp(0, day.messagesAllowed))
      : allowed > 0
          ? l10n.planNoticeMessagesMonth((allowed - (usage.messagesUsed ?? 0)).clamp(0, allowed))
          : null;
  return [planLabel(context, plan), ?left].join(' · ');
}

/// Settings' own list on every build but the desktop IDE: the profile row, which opens Account, and
/// eight rows. A ninth, Team, shows only to someone who has one (Account offers to create one).
List<Widget> settingsGroupRows(BuildContext context, WidgetRef ref) {
  final l10n = context.l10n;
  bool open(List<String> paths) => paths.any((path) => isSettingsPageOpen(context, path));
  Widget row(
    String name,
    IconData icon,
    String title,
    String path, {
    String? subtitle,
    List<String> members = const [],
    bool code = false,
  }) =>
      AuraListTile(
        key: ValueKey('settings-group-$name'),
        icon: icon,
        title: title,
        subtitle: subtitle,
        trailing: const Icon(Icons.chevron_right),
        selected: open([path, ...members]),
        onTap: () => openSettingsPage(context, path, inPane: code),
      );
  final hasTeam = ref.watch(workspacesListProvider).value?.any((ws) => ws.isTeam) ??
      (ref.watch(activeWorkspaceProvider)?.isTeam ?? false);
  final rows = [
    row('plan', Icons.bar_chart_outlined, l10n.planTitle, '/plan', subtitle: _planLine(context, ref)),
    if (hasTeam) const Column(children: [WorkspaceTile(), TeamChatsTile()]),
    row('personalization', Icons.psychology_outlined, l10n.settingsPersonalizationTitle,
        SettingsGroup.personalization.path,
        subtitle: l10n.settingsPersonalizationSubtitle, members: SettingsGroup.personalization.members),
    row('appearance', Icons.palette_outlined, l10n.settingsAppearanceLanguageTitle, '/appearance'),
    row('notifications', Icons.notifications_outlined, l10n.engineerNotifTitle, '/engineer-notifications', code: true),
    row('permissions', Icons.verified_user_outlined, l10n.permTitle, '/permissions',
        subtitle: l10n.settingsPermissionsSubtitle, members: const ['/approvals']),
    row('apps', Icons.cable_outlined, l10n.settingsAppsTitle, SettingsGroup.apps.path,
        subtitle: l10n.settingsAppsSubtitle, members: SettingsGroup.apps.members),
    row('help', Icons.help_outline, l10n.settingsGroupHelp, SettingsGroup.help.path,
        subtitle: l10n.settingsGroupHelpSubtitle),
    const SettingsSignOutRow(),
  ];
  return [
    SettingsProfileHeader(
      selected: open([SettingsGroup.account.path, ...SettingsGroup.account.members]),
      onTap: () => openSettingsPage(context, SettingsGroup.account.path),
    ),
    const SizedBox(height: AuraSpacing.lg),
    settingsCard(rows),
  ];
}
