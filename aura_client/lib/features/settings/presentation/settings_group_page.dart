import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:aura_client/core/routing/router.dart' show ShellLayout;
import 'package:aura_client/core/update/app_build_info.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/features/account/presentation/account_sections.dart';
import 'package:aura_client/features/auth/presentation/android_app_link.dart';
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/auth/presentation/verify_email_banner.dart';
import 'package:aura_client/features/workspaces/presentation/create_team_dialog.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_providers.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'personalization_page.dart';
import 'settings_groups.dart';
import 'settings_rows.dart';

/// One of Settings' pages of rows (`/settings/<group>`): Account, Personalization, Connected apps
/// or Help.
class SettingsGroupPage extends ConsumerWidget {
  const SettingsGroupPage({super.key, required this.group});

  final SettingsGroup group;

  /// Opens [path] on top of the group. A Code page ([code]) carries the Settings flag, so on a
  /// wide web window it stays beside the Settings list instead of switching to Code.
  static void _push(BuildContext context, String path, {bool code = false}) {
    final location = code
        ? Uri(path: path, queryParameters: const {ShellLayout.fromSettingsParam: ShellLayout.fromSettingsValue})
            .toString()
        : path;
    unawaited(context.push(location));
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (group == SettingsGroup.personalization) return const PersonalizationPage();
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    return AuraListTileStyle(
      child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          title: Text(group.title(l10n), style: Theme.of(context).textTheme.headlineMedium),
        ),
        body: AuraReadableWidth(
          enabled: true,
          maxWidth: 720,
          child: ListView(
            key: ValueKey('settings-group-page-${group.name}'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: _rows(context, ref, l10n),
          ),
        ),
      ),
    );
  }

  List<Widget> _rows(BuildContext context, WidgetRef ref, AppLocalizations l10n) {
    AuraListTile tile(String path, IconData icon, String title, {String? subtitle, Key? key, bool code = false}) =>
        AuraListTile(
          key: key,
          icon: icon,
          title: title,
          subtitle: subtitle,
          onTap: () => _push(context, path, code: code),
        );
    switch (group) {
      case SettingsGroup.account:
        // Someone with a team has the Team row in Settings; anyone else can start one here.
        final noTeam = ref.watch(workspacesListProvider).value?.every((ws) => !ws.isTeam) ?? false;
        return [
          const VerifyEmailBanner(),
          const AccountDetailsCard(),
          const SizedBox(height: AuraSpacing.lg),
          settingsCard([
            // Two-step verification is on that page.
            tile('/sign-in-methods', Icons.key_outlined, l10n.signInMethodsTitle,
                subtitle: l10n.settingsSignInSubtitle, key: const Key('sign-in-methods-tile')),
            // Only where the phone has a fingerprint, a face or a passcode to ask for.
            if (ref.watch(appLockSupportedProvider).value ?? false) const AppLockTile(),
            if (noTeam)
              AuraListTile(
                key: const Key('create-team-tile'),
                icon: Icons.groups_outlined,
                title: l10n.workspaceCreateTeam,
                onTap: () => unawaited(showCreateTeamDialog(context, ref)),
              ),
          ]),
          const SizedBox(height: AuraSpacing.lg),
          const AccountDataCard(),
          const SizedBox(height: AuraSpacing.lg),
          settingsCard(const [DeleteAccountTile()]),
        ];
      case SettingsGroup.personalization:
        return const [];
      case SettingsGroup.apps:
        return [
          settingsCard([
            tile('/engineer-remote-control', Icons.computer_outlined, l10n.computersTitle,
                subtitle: l10n.computersSubtitle, key: const Key('computers-tile'), code: true),
            // On a phone or in a browser the page only says that it cannot be done there.
            if (localDaemonAvailable())
              tile('/engineer-daemon', Icons.memory_outlined, l10n.engineerMenuDaemon,
                  key: const Key('daemon-tile'), code: true),
            tile('/github-connect', Icons.hub_outlined, l10n.settingsGithubTitle,
                subtitle: l10n.settingsGithubSubtitle, key: const Key('github-tile'), code: true),
            // A release build has one server to offer, so no picker (see
            // BackendUrlSettings.selectableEnvironments).
            if (BackendUrlSettings.offersEnvironmentChoice)
              tile('/server-environment', Icons.dns_outlined, l10n.serverEnvironmentTitle,
                  subtitle: l10n.settingsServerEnvironmentSubtitle),
          ]),
        ];
      case SettingsGroup.help:
        final androidApp = ref.watch(androidAppUrlProvider);
        return [
          // How to reach us, then the terms, privacy and refund policies (the stores and Fawry ask
          // for them in the app). Each opens in the browser.
          settingsCard(settingsLegalRows(context, ref, contact: true)),
          const SizedBox(height: AuraSpacing.xl),
          // In a browser only: the Android app's newest release.
          if (androidApp != null) ...[
            settingsCard([AndroidAppRow(url: androidApp)]),
            const SizedBox(height: AuraSpacing.xl),
          ],
          // "Later" on an update says it waits in Settings: this is the place. An iPhone and the web,
          // which update elsewhere, show the version alone.
          AuraSectionLabel(showsAppUpdates ? l10n.updatesTitle : l10n.updatesVersionLabel),
          AuraCard(child: showsAppUpdates ? const AppUpdatesCard() : const _VersionLine()),
          const SizedBox(height: AuraSpacing.xl),
          AuraSectionLabel(l10n.settingsSectionAbout),
          const AuraCard(child: SettingsAboutCard()),
        ];
    }
  }
}

/// The version of an app that does not update itself from here.
class _VersionLine extends StatelessWidget {
  const _VersionLine();

  @override
  Widget build(BuildContext context) {
    final label = appVersionLabel();
    return Text(
      label.isEmpty ? context.l10n.settingsVersionUnknown : label,
      key: const Key('settings-version'),
      style: Theme.of(context).textTheme.bodyMedium,
    );
  }
}
