import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_tile.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/notifications/notification_center.dart' show NotificationBellIcon;
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'settings_groups.dart';
import 'settings_rows.dart';

/// Settings (called "You" before the navy redesign, and still on the desktop app's tab).
///
/// Every build but the desktop IDE shows six rows (simpler app layout, 2026-12-13): the person's
/// profile, which opens Account, then Workspace and plan, Connections, Code, Appearance, and Help
/// and legal; each group opens a page with the rows it holds (`SettingsGroupPage`). On a wide web
/// window each opens beside this list. Tasks, goals and projects moved to Plan; memory, knowledge,
/// skills, agents and tools to Library; approvals to the Inbox.
///
/// The desktop app's You keeps its one grouped list as it was (`_youRows`).
class SettingsPage extends ConsumerWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;

    // The tiles draw a bare accent icon here, as the navy design does. The desktop app's You keeps
    // its own look (plan decision 10), so its rows keep the tinted circle.
    return AuraListTileStyle(bareIcon: !isDesktopIde, child: Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: Colors.transparent,
        elevation: 0,
        leading: sideMenuLeading(context),
        title: Text(
          // The desktop app's tab still says You, so its page keeps that name there.
          isDesktopIde ? l10n.youTitle : l10n.settingsPageTitle,
          style: Theme.of(context).textTheme.headlineMedium,
        ),
        // The notification bell had lived only on the old home page, which no route shows
        // any more (UX-15). Elsewhere the Inbox holds the notifications.
        actions: [
          if (isDesktopIde) const NotificationBellIcon(),
          const SizedBox(width: AuraSpacing.sm),
        ],
      ),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          // A settings list stretched across a desktop window is hard to scan;
          // keep it to a readable column.
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(AuraSpacing.lg)
                .copyWith(bottom: isDesktopIde ? AuraSpacing.lg : askCopilotClearance),
            // Each heading and its card arrive in turn, top to bottom.
            children: [
              for (final (i, item) in (isDesktopIde ? _youRows(context, ref) : settingsGroupRows(context, ref)).indexed)
                AuraEntrance(
                  delay: AuraEntrance.stagger(
                    i,
                    step: const Duration(milliseconds: 30),
                  ),
                  child: item,
                ),
            ],
          ),
        ),
      ),
    ));
  }

  /// The desktop app's You, as it has always been: every page in one grouped list.
  List<Widget> _youRows(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return <Widget>[
      // The navy design's profile header; the desktop app's You has the Profile row only.
      if (!isDesktopIde) ...[
        SettingsProfileHeader(
          selected: isSettingsPageOpen(context, '/profile'),
          onTap: () => openSettingsPage(context, '/profile'),
        ),
        const SizedBox(height: AuraSpacing.lg),
      ],
      AuraSectionLabel(l10n.settingsSectionAccount),
      AuraCard(
        padding: EdgeInsets.zero,
        child: Column(
          children: [
            const WorkspaceTile(),
            const TeamChatsTile(),
            const SettingsRowDivider(),
            AuraListTile(
              key: const Key('plan-tile'),
              icon: Icons.workspace_premium_outlined,
              title: l10n.planTitle,
              selected: isSettingsPageOpen(context, '/plan'),
              onTap: () => openSettingsPage(context, '/plan'),
            ),
            const SettingsRowDivider(),
            AuraListTile(
              key: const Key('approvals-tile'),
              icon: Icons.fact_check_outlined,
              title: l10n.approvalsTitle,
              subtitle: l10n.approvalsTileSubtitle,
              selected: isSettingsPageOpen(context, '/approvals'),
              onTap: () => openSettingsPage(context, '/approvals'),
            ),
            const SettingsRowDivider(),
            AuraListTile(
              key: const Key('permissions-tile'),
              icon: Icons.verified_user_outlined,
              title: l10n.permTitle,
              subtitle: l10n.permTileSubtitle,
              selected: isSettingsPageOpen(context, '/permissions'),
              onTap: () => openSettingsPage(context, '/permissions'),
            ),
            const SettingsRowDivider(),
            AuraListTile(
              icon: Icons.person_outline,
              title: l10n.settingsProfileTitle,
              subtitle: l10n.settingsProfileSubtitle,
              selected: isSettingsPageOpen(context, '/profile'),
              onTap: () => openSettingsPage(context, '/profile'),
            ),
            const SettingsRowDivider(),
            AuraListTile(
              icon: Icons.palette_outlined,
              title: l10n.appearanceTitle,
              subtitle: l10n.settingsAppearanceSubtitle,
              selected: isSettingsPageOpen(context, '/appearance'),
              onTap: () => openSettingsPage(context, '/appearance'),
            ),
            // A release build has one server to offer, so no picker (see
            // BackendUrlSettings.selectableEnvironments).
            if (BackendUrlSettings.offersEnvironmentChoice) ...[
              const SettingsRowDivider(),
              AuraListTile(
                icon: Icons.dns_outlined,
                title: l10n.serverEnvironmentTitle,
                subtitle: l10n.settingsServerEnvironmentSubtitle,
                selected: isSettingsPageOpen(context, '/server-environment'),
              onTap: () => openSettingsPage(context, '/server-environment'),
              ),
            ],
            if (settingsRouted('/desktop-devices')) ...[
              const SettingsRowDivider(),
              AuraListTile(
                icon: Icons.devices_outlined,
                title: l10n.devicesTitle,
                subtitle: l10n.settingsDevicesSubtitle,
                selected: isSettingsPageOpen(context, '/desktop-devices'),
                onTap: () => openSettingsPage(context, '/desktop-devices'),
              ),
            ],
            const SettingsRowDivider(),
            AuraListTile(
              key: const Key('sign-in-methods-tile'),
              icon: Icons.key_outlined,
              title: l10n.signInMethodsTitle,
              subtitle: l10n.signInMethodsSubtitle,
              selected: isSettingsPageOpen(context, '/sign-in-methods'),
              onTap: () => openSettingsPage(context, '/sign-in-methods'),
            ),
            const SettingsRowDivider(),
            const DeleteAccountTile(),
          ],
        ),
      ),
      const SizedBox(height: AuraSpacing.xl),
      ...settingsSection(l10n.settingsSectionYourAura, [
        if (settingsRouted('/knowledge'))
          AuraListTile(
            icon: Icons.folder_shared_outlined,
            title: l10n.knowledgeTitle,
            subtitle: l10n.settingsKnowledgeSubtitle,
            selected: isSettingsPageOpen(context, '/knowledge'),
            onTap: () => openSettingsPage(context, '/knowledge'),
          ),
        if (settingsRouted('/memory'))
          AuraListTile(
            icon: Icons.psychology_outlined,
            title: l10n.memoryTitle,
            subtitle: l10n.settingsMemorySubtitle,
            selected: isSettingsPageOpen(context, '/memory'),
            onTap: () => openSettingsPage(context, '/memory'),
          ),
        if (settingsRouted('/automations'))
          AuraListTile(
            icon: Icons.bolt_outlined,
            iconColor: AuraPalette.of(context).warning,
            title: l10n.settingsAutomationsTitle,
            subtitle: l10n.settingsAutomationsSubtitle,
            selected: isSettingsPageOpen(context, '/automations'),
            onTap: () => openSettingsPage(context, '/automations'),
          ),
        // The tasks Copilot saves (owner decision F-8). On the wide layout this row is
        // the page's way in beside the rail's shortcut; on a phone the side menu has one.
        if (settingsRouted('/tasks'))
          AuraListTile(
            key: const Key('tasks-tile'),
            icon: Icons.task_alt,
            title: l10n.sideMenuTasks,
            subtitle: l10n.settingsTasksSubtitle,
            selected: isSettingsPageOpen(context, '/tasks'),
            onTap: () => openSettingsPage(context, '/tasks'),
          ),
        // Projects and Goals had no way in once the Life tab left the app (UX-15).
        if (settingsRouted('/projects'))
          AuraListTile(
            key: const Key('projects-tile'),
            icon: Icons.folder_outlined,
            title: l10n.projectsTitle,
            subtitle: l10n.projectsSubtitle,
            selected: isSettingsPageOpen(context, '/projects'),
            onTap: () => openSettingsPage(context, '/projects'),
          ),
        if (settingsRouted('/goals'))
          AuraListTile(
            key: const Key('goals-tile'),
            icon: Icons.flag_outlined,
            title: l10n.goalsPageTitle,
            subtitle: l10n.goalsPageSubtitle,
            selected: isSettingsPageOpen(context, '/goals'),
            onTap: () => openSettingsPage(context, '/goals'),
          ),
        if (settingsRouted('/custom-agents'))
          AuraListTile(
            key: const Key('custom-agents-tile'),
            icon: Icons.tune,
            title: l10n.customAgentsTitle,
            subtitle: l10n.settingsCustomAgentsSubtitle,
            selected: isSettingsPageOpen(context, '/custom-agents'),
            onTap: () => openSettingsPage(context, '/custom-agents'),
          ),
        if (settingsRouted('/skills'))
          AuraListTile(
            key: const Key('skills-tile'),
            icon: Icons.auto_awesome_outlined,
            title: l10n.skillsTitle,
            subtitle: l10n.settingsSkillsSubtitle,
            selected: isSettingsPageOpen(context, '/skills'),
            onTap: () => openSettingsPage(context, '/skills'),
          ),
        if (settingsRouted('/tools'))
          AuraListTile(
            icon: Icons.handyman_outlined,
            title: l10n.toolsTitle,
            subtitle: l10n.settingsToolsSubtitle,
            selected: isSettingsPageOpen(context, '/tools'),
            onTap: () => openSettingsPage(context, '/tools'),
          ),
        if (settingsRouted('/feedback'))
          AuraListTile(
            icon: Icons.rate_review_outlined,
            title: l10n.feedbackTitle,
            subtitle: l10n.settingsFeedbackSubtitle,
            selected: isSettingsPageOpen(context, '/feedback'),
            onTap: () => openSettingsPage(context, '/feedback'),
          ),
      ]),
      // Code on the phone and web app (Engineer before the navy redesign); the desktop
      // app keeps the old name.
      ...settingsSection(isDesktopIde ? l10n.settingsSectionEngineer : l10n.sideMenuCode, [
        if (settingsRouted('/engineer-history'))
          AuraListTile(
            icon: Icons.code_outlined,
            title: l10n.sideMenuCode,
            subtitle: l10n.settingsEngineerSubtitle,
            selected: isSettingsPageOpen(context, '/engineer-history'),
            onTap: () => openSettingsPage(context, '/engineer-history'),
          ),
        if (settingsRouted('/engineer-preferences'))
          AuraListTile(
            key: const Key('engineer-preferences-tile'),
            icon: Icons.rule_outlined,
            title: l10n.engineerPrefsTitle,
            subtitle: l10n.settingsEngineerPrefsSubtitle,
            selected: isSettingsPageOpen(context, '/engineer-preferences'),
            onTap: () => openSettingsPage(context, '/engineer-preferences', inPane: true),
          ),
        // Phone and web only (phone spec P8): the same page as the Engineer menu's.
        if (!isDesktopIde && settingsRouted('/engineer-remote-control'))
          AuraListTile(
            key: const Key('remote-control-tile'),
            icon: Icons.settings_remote_outlined,
            title: l10n.engineerRcTitle,
            subtitle: l10n.engineerRcDesktops,
            selected: isSettingsPageOpen(context, '/engineer-remote-control'),
            onTap: () => openSettingsPage(context, '/engineer-remote-control', inPane: true),
          ),
        if (settingsRouted('/github-connect'))
          AuraListTile(
            icon: Icons.hub_outlined,
            title: l10n.settingsGithubTitle,
            subtitle: l10n.settingsGithubSubtitle,
            selected: isSettingsPageOpen(context, '/github-connect'),
            onTap: () => openSettingsPage(context, '/github-connect', inPane: true),
          ),
        const EngineerConsentTile(),
        if (ref.watch(cloudConsentGivenProvider)) const CloudConsentTile(),
      ]),
      ...settingsSection(l10n.settingsSectionSystem, [
        if (settingsRouted('/models'))
          AuraListTile(
            icon: Icons.cloud_outlined,
            iconColor: AuraPalette.of(context).info,
            title: l10n.engineStatusTitle,
            subtitle: l10n.settingsEngineStatusSubtitle,
            selected: isSettingsPageOpen(context, '/models'),
            onTap: () => openSettingsPage(context, '/models'),
          ),
        if (settingsRouted('/analytics'))
          AuraListTile(
            icon: Icons.phone_iphone_outlined,
            iconColor: AuraPalette.of(context).success,
            title: l10n.settingsUsageTitle,
            subtitle: l10n.settingsUsageSubtitle,
            selected: isSettingsPageOpen(context, '/analytics'),
            onTap: () => openSettingsPage(context, '/analytics'),
          ),
      ]),
      // The terms, privacy and refund policies, there to read again after sign-up (the
      // stores and Fawry ask for them in the app). Each opens in the browser.
      ...settingsSection(l10n.settingsSectionLegal, settingsLegalRows(context, ref)),
      // Release-train updates from GitHub Releases (the phone; the desktop IDE has its own page).
      if (showsAppUpdates && !isDesktopIde) ...[
        AuraSectionLabel(l10n.updatesTitle),
        const AuraCard(child: AppUpdatesCard()),
      ],
      AuraSectionLabel(l10n.settingsSectionAbout),
      const AuraCard(child: SettingsAboutCard()),
      // The design ends Settings with Sign out, in the danger colour. The profile page
      // keeps its own; the desktop app signs out from its sign-in screen and keeps You
      // as it was.
      if (!isDesktopIde) ...[
        const SizedBox(height: AuraSpacing.xl),
        const SettingsSignOutButton(),
      ],
    ];
  }
}

