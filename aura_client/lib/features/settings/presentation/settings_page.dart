import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/routing/router.dart' show ShellLayout, isReachableRoute;
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/notifications/notification_center.dart' show NotificationBellIcon;
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Opens one of Settings' pages. Beside a detail pane (the web layout) it replaces what the pane
/// shows; everywhere else it stacks the page on top, as the mobile app always did.
///
/// [inPane] marks an Engineer page (remote control, GitHub, preferences): it opens in the pane
/// with the menu still on screen. Without the flag the shell would treat it as an Engineer page
/// and switch tabs, which is what the Engineer row itself is meant to do.
void _open(BuildContext context, String path, {bool inPane = false}) => openFromList(
      context,
      path,
      paneQuery: inPane ? const {ShellLayout.fromSettingsParam: ShellLayout.fromSettingsValue} : null,
    );

bool _isOpen(BuildContext context, String path) =>
    AuraPaneScope.maybeOf(context)?.isSelected(path) ?? false;

/// Whether this build routes [path]. A row for a screen it does not route would only bounce the
/// person back to the landing screen (the desktop app shows few of them), so it is left out.
bool _routed(String path) => isReachableRoute(path, desktop: isDesktopIde);

/// A heading and its card of rows, or nothing when this build shows none of them.
List<Widget> _section(String title, List<Widget> rows) => [
  if (rows.isNotEmpty) ...[
    _SectionLabel(title),
    AuraCard(
      padding: EdgeInsets.zero,
      child: Column(
        children: [
          for (final (i, row) in rows.indexed) ...[
            if (i > 0) const _RowDivider(),
            row,
          ],
        ],
      ),
    ),
    const SizedBox(height: AuraSpacing.xl),
  ],
];

/// Settings (called "You" before the navy redesign, and still on the desktop app's tab): grouped
/// as Account, Your AURA, Code, System and About, so each of its pages is found under the heading
/// it belongs to rather than in one long mixed list. Every page You had is still here
/// (`test/ux/settings_page_test.dart` checks by route).
class SettingsPage extends ConsumerWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;

    return Scaffold(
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
        // any more (UX-15); You is the one screen every build of the app opens.
        actions: const [
          NotificationBellIcon(),
          SizedBox(width: AuraSpacing.sm),
        ],
      ),
      body: Align(
        alignment: Alignment.topCenter,
        child: ConstrainedBox(
          // A settings list stretched across a desktop window is hard to scan;
          // keep it to a readable column.
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(AuraSpacing.lg),
            // Each heading and its card arrive in turn, top to bottom.
            children: [
              for (final (i, item) in <Widget>[
                _SectionLabel(l10n.settingsSectionAccount),
                AuraCard(
                  padding: EdgeInsets.zero,
                  child: Column(
                    children: [
                      const WorkspaceTile(),
                      const TeamChatsTile(),
                      const _RowDivider(),
                      AuraListTile(
                        key: const Key('plan-tile'),
                        icon: Icons.workspace_premium_outlined,
                        title: l10n.planTitle,
                        selected: _isOpen(context, '/plan'),
                        onTap: () => _open(context, '/plan'),
                      ),
                      const _RowDivider(),
                      AuraListTile(
                        key: const Key('approvals-tile'),
                        icon: Icons.fact_check_outlined,
                        title: l10n.approvalsTitle,
                        subtitle: l10n.approvalsTileSubtitle,
                        selected: _isOpen(context, '/approvals'),
                        onTap: () => _open(context, '/approvals'),
                      ),
                      const _RowDivider(),
                      AuraListTile(
                        icon: Icons.person_outline,
                        title: l10n.settingsProfileTitle,
                        subtitle: l10n.settingsProfileSubtitle,
                        selected: _isOpen(context, '/profile'),
                        onTap: () => _open(context, '/profile'),
                      ),
                      const _RowDivider(),
                      AuraListTile(
                        icon: Icons.palette_outlined,
                        title: l10n.appearanceTitle,
                        subtitle: l10n.settingsAppearanceSubtitle,
                        selected: _isOpen(context, '/appearance'),
                        onTap: () => _open(context, '/appearance'),
                      ),
                      // A release build has one server to offer, so no picker (see
                      // BackendUrlSettings.selectableEnvironments).
                      if (BackendUrlSettings.offersEnvironmentChoice) ...[
                        const _RowDivider(),
                        AuraListTile(
                          icon: Icons.dns_outlined,
                          title: l10n.serverEnvironmentTitle,
                          subtitle: l10n.settingsServerEnvironmentSubtitle,
                          selected: _isOpen(context, '/server-environment'),
                        onTap: () => _open(context, '/server-environment'),
                        ),
                      ],
                      if (_routed('/desktop-devices')) ...[
                        const _RowDivider(),
                        AuraListTile(
                          icon: Icons.devices_outlined,
                          title: l10n.devicesTitle,
                          subtitle: l10n.settingsDevicesSubtitle,
                          selected: _isOpen(context, '/desktop-devices'),
                          onTap: () => _open(context, '/desktop-devices'),
                        ),
                      ],
                      const _RowDivider(),
                      AuraListTile(
                        key: const Key('sign-in-methods-tile'),
                        icon: Icons.key_outlined,
                        title: l10n.signInMethodsTitle,
                        subtitle: l10n.signInMethodsSubtitle,
                        selected: _isOpen(context, '/sign-in-methods'),
                        onTap: () => _open(context, '/sign-in-methods'),
                      ),
                      const _RowDivider(),
                      const DeleteAccountTile(),
                    ],
                  ),
                ),
                const SizedBox(height: AuraSpacing.xl),
                ..._section(l10n.settingsSectionYourAura, [
                  if (_routed('/knowledge'))
                    AuraListTile(
                      icon: Icons.folder_shared_outlined,
                      title: l10n.knowledgeTitle,
                      subtitle: l10n.settingsKnowledgeSubtitle,
                      selected: _isOpen(context, '/knowledge'),
                      onTap: () => _open(context, '/knowledge'),
                    ),
                  if (_routed('/memory'))
                    AuraListTile(
                      icon: Icons.psychology_outlined,
                      title: l10n.memoryTitle,
                      subtitle: l10n.settingsMemorySubtitle,
                      selected: _isOpen(context, '/memory'),
                      onTap: () => _open(context, '/memory'),
                    ),
                  if (_routed('/automations'))
                    AuraListTile(
                      icon: Icons.bolt_outlined,
                      iconColor: AuraPalette.of(context).warning,
                      title: l10n.settingsAutomationsTitle,
                      subtitle: l10n.settingsAutomationsSubtitle,
                      selected: _isOpen(context, '/automations'),
                      onTap: () => _open(context, '/automations'),
                    ),
                  // Projects and Goals had no way in once the Life tab left the app (UX-15).
                  if (_routed('/projects'))
                    AuraListTile(
                      key: const Key('projects-tile'),
                      icon: Icons.folder_outlined,
                      title: l10n.projectsTitle,
                      subtitle: l10n.projectsSubtitle,
                      selected: _isOpen(context, '/projects'),
                      onTap: () => _open(context, '/projects'),
                    ),
                  if (_routed('/goals'))
                    AuraListTile(
                      key: const Key('goals-tile'),
                      icon: Icons.flag_outlined,
                      title: l10n.goalsPageTitle,
                      subtitle: l10n.goalsPageSubtitle,
                      selected: _isOpen(context, '/goals'),
                      onTap: () => _open(context, '/goals'),
                    ),
                  if (_routed('/custom-agents'))
                    AuraListTile(
                      key: const Key('custom-agents-tile'),
                      icon: Icons.tune,
                      title: l10n.customAgentsTitle,
                      subtitle: l10n.settingsCustomAgentsSubtitle,
                      selected: _isOpen(context, '/custom-agents'),
                      onTap: () => _open(context, '/custom-agents'),
                    ),
                  if (_routed('/feedback'))
                    AuraListTile(
                      icon: Icons.rate_review_outlined,
                      title: l10n.feedbackTitle,
                      subtitle: l10n.settingsFeedbackSubtitle,
                      selected: _isOpen(context, '/feedback'),
                      onTap: () => _open(context, '/feedback'),
                    ),
                ]),
                // Code on the phone and web app (Engineer before the navy redesign); the desktop
                // app keeps the old name.
                ..._section(isDesktopIde ? l10n.settingsSectionEngineer : l10n.sideMenuCode, [
                  if (_routed('/engineer-history'))
                    AuraListTile(
                      icon: Icons.code_outlined,
                      title: l10n.sideMenuCode,
                      subtitle: l10n.settingsEngineerSubtitle,
                      selected: _isOpen(context, '/engineer-history'),
                      onTap: () => _open(context, '/engineer-history'),
                    ),
                  if (_routed('/engineer-preferences'))
                    AuraListTile(
                      key: const Key('engineer-preferences-tile'),
                      icon: Icons.rule_outlined,
                      title: l10n.engineerPrefsTitle,
                      subtitle: l10n.settingsEngineerPrefsSubtitle,
                      selected: _isOpen(context, '/engineer-preferences'),
                      onTap: () => _open(context, '/engineer-preferences', inPane: true),
                    ),
                  // Phone and web only (phone spec P8): the same page as the Engineer menu's.
                  if (!isDesktopIde && _routed('/engineer-remote-control'))
                    AuraListTile(
                      key: const Key('remote-control-tile'),
                      icon: Icons.settings_remote_outlined,
                      title: l10n.engineerRcTitle,
                      subtitle: l10n.engineerRcDesktops,
                      selected: _isOpen(context, '/engineer-remote-control'),
                      onTap: () => _open(context, '/engineer-remote-control', inPane: true),
                    ),
                  if (_routed('/github-connect'))
                    AuraListTile(
                      icon: Icons.hub_outlined,
                      title: l10n.settingsGithubTitle,
                      subtitle: l10n.settingsGithubSubtitle,
                      selected: _isOpen(context, '/github-connect'),
                      onTap: () => _open(context, '/github-connect', inPane: true),
                    ),
                  const EngineerConsentTile(),
                ]),
                ..._section(l10n.settingsSectionSystem, [
                  if (_routed('/models'))
                    AuraListTile(
                      icon: Icons.cloud_outlined,
                      iconColor: AuraPalette.of(context).info,
                      title: l10n.engineStatusTitle,
                      subtitle: l10n.settingsEngineStatusSubtitle,
                      selected: _isOpen(context, '/models'),
                      onTap: () => _open(context, '/models'),
                    ),
                  if (_routed('/analytics'))
                    AuraListTile(
                      icon: Icons.phone_iphone_outlined,
                      iconColor: AuraPalette.of(context).success,
                      title: l10n.settingsUsageTitle,
                      subtitle: l10n.settingsUsageSubtitle,
                      selected: _isOpen(context, '/analytics'),
                      onTap: () => _open(context, '/analytics'),
                    ),
                ]),
                _SectionLabel(l10n.settingsSectionAbout),
                const AuraCard(child: _AboutCard()),
              ].indexed)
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
    );
  }
}

class _SectionLabel extends StatelessWidget {
  final String text;
  const _SectionLabel(this.text);

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        AuraSpacing.xs,
        0,
        AuraSpacing.xs,
        AuraSpacing.sm,
      ),
      child: Text(
        text.toUpperCase(),
        style: TextStyle(
          color: palette.textDisabled,
          fontSize: 11,
          fontWeight: FontWeight.w700,
          letterSpacing: 0.6,
        ),
      ),
    );
  }
}

class _RowDivider extends StatelessWidget {
  const _RowDivider();
  @override
  Widget build(BuildContext context) =>
      Divider(height: 1, indent: 56, color: AuraPalette.of(context).border);
}

class _AboutCard extends StatelessWidget {
  const _AboutCard();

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
