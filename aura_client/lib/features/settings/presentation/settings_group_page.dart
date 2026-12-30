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
import 'package:aura_client/features/auth/presentation/app_lock.dart';
import 'package:aura_client/features/auth/presentation/delete_account_confirmation.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_tile.dart';
import 'package:aura_client/features/engineering/presentation/engineer_consent_tile.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'settings_groups.dart';
import 'settings_rows.dart';

/// One of Settings' groups (`/settings/<group>`): the rows the group holds, each opening the page
/// it always opened. Every page the long Settings list had is still one tap from a group, apart
/// from those that moved to the Inbox, Plan, Library and Code.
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
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final title = group == SettingsGroup.account ? l10n.settingsSectionAccount : group.title(l10n);
    return AuraListTileStyle(
      child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          title: Text(title, style: Theme.of(context).textTheme.headlineMedium),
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
        return [
          _card([
            tile('/profile', Icons.person_outline, l10n.settingsProfileTitle, subtitle: l10n.settingsProfileSubtitle),
            if (settingsRouted('/sign-in-methods'))
              tile('/sign-in-methods', Icons.key_outlined, l10n.signInMethodsTitle,
                  subtitle: l10n.signInMethodsSubtitle, key: const Key('sign-in-methods-tile')),
            if (settingsRouted('/two-step'))
              tile('/two-step', Icons.verified_user_outlined, l10n.twoStepTitle, key: const Key('two-step-tile')),
            if (settingsRouted('/permissions'))
              tile('/permissions', Icons.rule_outlined, l10n.permTitle,
                  subtitle: l10n.permTileSubtitle, key: const Key('permissions-tile')),
            // Only where the phone has a fingerprint, a face or a passcode to ask for.
            if (ref.watch(appLockSupportedProvider).value ?? false) const AppLockTile(),
            const DeleteAccountTile(),
          ]),
          const SizedBox(height: AuraSpacing.xl),
          // Sign out lives here (and on the profile page), not on Tasks any more.
          const SettingsSignOutButton(),
        ];
      case SettingsGroup.workspace:
        return [
          _card([
            // Team chats shows only while a team is active, so the two share one row's place.
            const Column(children: [WorkspaceTile(), TeamChatsTile()]),
            tile('/plan', Icons.workspace_premium_outlined, l10n.planTitle, key: const Key('plan-tile')),
            if (settingsRouted('/usage'))
              tile('/usage', Icons.data_usage_outlined, l10n.settingsCodeUsageTitle,
                  key: const Key('code-usage-tile'), code: true),
            if (settingsRouted('/analytics'))
              tile('/analytics', Icons.phone_iphone_outlined, l10n.settingsUsageTitle,
                  subtitle: l10n.settingsUsageSubtitle),
          ]),
        ];
      case SettingsGroup.connections:
        return [
          _card([
            if (settingsRouted('/engineer-remote-control'))
              tile('/engineer-remote-control', Icons.settings_remote_outlined, l10n.engineerRcTitle,
                  subtitle: l10n.engineerRcDesktops, key: const Key('remote-control-tile'), code: true),
            if (settingsRouted('/desktop-devices'))
              tile('/desktop-devices', Icons.devices_outlined, l10n.devicesTitle, subtitle: l10n.settingsDevicesSubtitle),
            // On a phone or in a browser the page only says that it cannot be done there.
            if (localDaemonAvailable() && settingsRouted('/engineer-daemon'))
              tile('/engineer-daemon', Icons.memory_outlined, l10n.engineerMenuDaemon,
                  key: const Key('daemon-tile'), code: true),
            if (settingsRouted('/github-connect'))
              tile('/github-connect', Icons.hub_outlined, l10n.settingsGithubTitle,
                  subtitle: l10n.settingsGithubSubtitle, key: const Key('github-tile'), code: true),
            if (settingsRouted('/automations'))
              tile('/automations', Icons.bolt_outlined, l10n.settingsAutomationsTitle,
                  subtitle: l10n.settingsAutomationsSubtitle, key: const Key('automations-tile')),
            // A release build has one server to offer, so no picker (see
            // BackendUrlSettings.selectableEnvironments).
            if (BackendUrlSettings.offersEnvironmentChoice)
              tile('/server-environment', Icons.dns_outlined, l10n.serverEnvironmentTitle,
                  subtitle: l10n.settingsServerEnvironmentSubtitle),
          ]),
        ];
      case SettingsGroup.code:
        return [
          _card([
            if (settingsRouted('/engineer-preferences'))
              tile('/engineer-preferences', Icons.rule_outlined, l10n.engineerPrefsTitle,
                  subtitle: l10n.settingsEngineerPrefsSubtitle, key: const Key('engineer-preferences-tile'), code: true),
            if (settingsRouted('/engineer-notifications'))
              tile('/engineer-notifications', Icons.notifications_outlined, l10n.settingsCodeNotifications,
                  key: const Key('engineer-notifications-tile'), code: true),
            const EngineerConsentTile(),
            if (ref.watch(cloudConsentGivenProvider)) const CloudConsentTile(),
          ]),
        ];
      case SettingsGroup.help:
        return [
          _card([
            if (settingsRouted('/feedback'))
              tile('/feedback', Icons.rate_review_outlined, l10n.feedbackTitle, subtitle: l10n.settingsFeedbackSubtitle),
            if (settingsRouted('/models'))
              tile('/models', Icons.cloud_outlined, l10n.engineStatusTitle, subtitle: l10n.settingsEngineStatusSubtitle),
          ]),
          const SizedBox(height: AuraSpacing.xl),
          // The terms, privacy and refund policies (the stores and Fawry ask for them in the app).
          ...settingsSection(l10n.settingsSectionLegal, settingsLegalRows(context, ref)),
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

  /// A card of rows with a hairline between them.
  Widget _card(List<Widget> rows) => AuraCard(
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
