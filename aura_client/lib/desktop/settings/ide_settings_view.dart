/// The Desktop IDE's Settings, drawn over the editor area.
///
/// One Settings (2026-12-13, docs/plans/simpler-ide-layout_plan.md): only the categories with
/// something behind them are listed -- the colour theme, the daemon's remote control switches and
/// the account and connection screens You links to -- then "More in account settings". The
/// design's other categories (Text Editor, Workbench, Window, Features, Agent, Extensions) were
/// greyed placeholders and are no longer listed; a request for one opens Commonly Used.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/theme/theme_mode_controller.dart';
import 'package:aura_client/core/update/presentation/app_updates_card.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/remote/remote_control_dialog.dart';
import 'package:aura_client/desktop/remote/remote_terminal_toggle.dart';
import 'package:aura_client/features/engineering/presentation/remote_control_toggle.dart';
import 'package:aura_client/features/workspaces/presentation/workspace_tile.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The categories with something behind them, in the order they are listed.
const _liveCategories = [
  IdeSettingsCategory.commonlyUsed,
  IdeSettingsCategory.remoteControl,
  IdeSettingsCategory.account,
  IdeSettingsCategory.updates,
];

/// Under this width the categories move from a column beside the settings to a row above them.
const _sideBySideMinWidth = 560.0;
const _categoryColumnWidth = 200.0;

/// A settings list stretched across a desktop window is hard to scan.
const _maxContentWidth = 960.0;

String _categoryLabel(AppLocalizations l10n, IdeSettingsCategory category) => switch (category) {
      IdeSettingsCategory.commonlyUsed => l10n.ideSettingsCommonlyUsed,
      IdeSettingsCategory.textEditor => l10n.ideSettingsTextEditor,
      IdeSettingsCategory.workbench => l10n.ideSettingsWorkbench,
      IdeSettingsCategory.window => l10n.ideSettingsWindow,
      IdeSettingsCategory.features => l10n.ideSettingsFeatures,
      IdeSettingsCategory.agent => l10n.ideSettingsAgent,
      IdeSettingsCategory.remoteControl => l10n.ideSettingsRemoteControl,
      IdeSettingsCategory.account => l10n.settingsSectionAccount,
      IdeSettingsCategory.updates => l10n.ideSettingsUpdates,
      IdeSettingsCategory.extensions => l10n.ideSettingsExtensions,
    };

class IdeSettingsView extends ConsumerStatefulWidget {
  const IdeSettingsView({super.key});

  @override
  ConsumerState<IdeSettingsView> createState() => _IdeSettingsViewState();
}

class _IdeSettingsViewState extends ConsumerState<IdeSettingsView> {
  final _focus = FocusNode(debugLabel: 'IdeSettingsView');

  @override
  void initState() {
    super.initState();
    // The files under this view just lost focus. Take it, so the IDE's shortcuts still reach.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _focus.requestFocus();
    });
  }

  @override
  void dispose() {
    _focus.dispose();
    super.dispose();
  }

  Widget _category(IdeSettingsCategory category, {required bool selected}) => _CategoryItem(
        key: Key('ide-settings-category-${category.name}'),
        label: _categoryLabel(context.l10n, category),
        selected: selected,
        onTap: () => ref.read(layoutNotifierProvider.notifier).openSettings(category),
      );

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final requested = ref.watch(layoutNotifierProvider.select((s) => s.settingsCategory));
    final shown = _liveCategories.contains(requested) ? requested : IdeSettingsCategory.commonlyUsed;

    return Focus(
      focusNode: _focus,
      child: Material(
        color: palette.surface,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsetsDirectional.only(start: AuraSpacing.lg, end: AuraSpacing.xs),
              child: Row(
                children: [
                  Expanded(
                    child: Text(l10n.ideSettingsTitle, style: Theme.of(context).textTheme.titleSmall),
                  ),
                  IconButton(
                    tooltip: l10n.ideSettingsClose,
                    icon: const Icon(Icons.close, size: 18),
                    visualDensity: VisualDensity.compact,
                    onPressed: () => ref.read(layoutNotifierProvider.notifier).closeSettings(),
                  ),
                ],
              ),
            ),
            Divider(height: 1, color: palette.border),
            Expanded(
              child: LayoutBuilder(
                builder: (context, constraints) {
                  final categories = [
                    for (final category in _liveCategories) _category(category, selected: category == shown),
                    // Everything else of the account's, on the full settings page.
                    _CategoryItem(
                      key: const Key('ide-settings-more'),
                      label: l10n.ideSettingsMoreInAccount,
                      selected: false,
                      trailing: Icons.open_in_new,
                      onTap: () => context.push('/settings'),
                    ),
                  ];
                  final content = switch (shown) {
                    IdeSettingsCategory.remoteControl => const _RemoteControlSettings(),
                    IdeSettingsCategory.account => const _AccountSettings(),
                    IdeSettingsCategory.updates => const AppUpdatesCard(desktop: true),
                    _ => const _CommonlyUsedSettings(),
                  };
                  // One scroll view for all of it: the editor area can be both narrow and short.
                  return SingleChildScrollView(
                    padding: const EdgeInsets.all(AuraSpacing.lg),
                    child: Align(
                      alignment: Alignment.topCenter,
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: _maxContentWidth),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (constraints.maxWidth >= _sideBySideMinWidth)
                              Row(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  SizedBox(
                                    width: _categoryColumnWidth,
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.stretch,
                                      children: categories,
                                    ),
                                  ),
                                  const SizedBox(width: AuraSpacing.xl),
                                  Expanded(child: content),
                                ],
                              )
                            else ...[
                              Wrap(
                                spacing: AuraSpacing.xs,
                                runSpacing: AuraSpacing.xs,
                                children: categories,
                              ),
                              const SizedBox(height: AuraSpacing.lg),
                              content,
                            ],
                          ],
                        ),
                      ),
                    ),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _CategoryItem extends StatelessWidget {
  const _CategoryItem({super.key, required this.label, required this.selected, required this.onTap, this.trailing});

  final String label;
  final bool selected;
  final VoidCallback onTap;

  /// An icon after the label, e.g. for an item that leaves Settings.
  final IconData? trailing;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Semantics(
      button: true,
      selected: selected,
      child: Material(
        color: selected ? palette.surfaceVariant : Colors.transparent,
        borderRadius: BorderRadius.circular(AuraRadius.sm),
        child: InkWell(
          borderRadius: BorderRadius.circular(AuraRadius.sm),
          onTap: onTap,
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.md, vertical: AuraSpacing.sm),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Flexible(
                  child: Text(
                    label,
                    style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                          color: selected ? palette.textPrimary : palette.textSecondary,
                        ),
                  ),
                ),
                if (trailing != null) ...[
                  const SizedBox(width: AuraSpacing.xs),
                  Icon(trailing, size: 14, color: palette.textSecondary),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// Lines a category's own text up with the rows of an [AuraListTile].
const _textInset = EdgeInsets.symmetric(horizontal: AuraSpacing.lg);

/// A category's heading over its settings.
class _Category extends StatelessWidget {
  const _Category({required this.category, required this.children});

  final IdeSettingsCategory category;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: _textInset,
          child: Text(_categoryLabel(context.l10n, category), style: Theme.of(context).textTheme.titleLarge),
        ),
        const SizedBox(height: AuraSpacing.md),
        ...children,
      ],
    );
  }
}

class _CommonlyUsedSettings extends ConsumerWidget {
  const _CommonlyUsedSettings();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final textTheme = Theme.of(context).textTheme;
    return _Category(
      category: IdeSettingsCategory.commonlyUsed,
      children: [
        Padding(
          padding: _textInset,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(l10n.ideSettingsColorTheme, style: textTheme.titleSmall),
              const SizedBox(height: AuraSpacing.xs),
              Text(l10n.ideSettingsColorThemeDescription, style: textTheme.bodySmall),
              const SizedBox(height: AuraSpacing.sm),
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 260),
                child: DropdownButton<ThemeMode>(
                  key: const Key('ide-settings-color-theme'),
                  isExpanded: true,
                  value: ref.watch(themeModeProvider),
                  items: [
                    for (final mode in ThemeMode.values)
                      DropdownMenuItem(
                        value: mode,
                        child: Text(switch (mode) {
                          ThemeMode.system => l10n.themeSystem,
                          ThemeMode.light => l10n.themeLight,
                          ThemeMode.dark => l10n.themeDark,
                        }),
                      ),
                  ],
                  onChanged: (mode) {
                    if (mode != null) ref.read(themeModeProvider.notifier).setMode(mode);
                  },
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _RemoteControlSettings extends ConsumerWidget {
  const _RemoteControlSettings();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    // `null` until the first status poll answers. The switch talks to the daemon, so it is only
    // there while the daemon is.
    final status = ref.watch(hostdStatusProvider).value;
    return _Category(
      category: IdeSettingsCategory.remoteControl,
      children: [
        if (status != null)
          Padding(
            padding: _textInset,
            child: status.reachable
                ? HostdRemoteControlToggle(enabled: status.remoteControl)
                : Text(l10n.ideSettingsDaemonOffline, style: Theme.of(context).textTheme.bodySmall),
          ),
        if (status != null && status.reachable) ...[
          const SizedBox(height: AuraSpacing.md),
          Padding(
            padding: _textInset,
            child: HostdRemoteTerminalToggle(enabled: status.remoteTerminal),
          ),
          const SizedBox(height: AuraSpacing.md),
          // D3: also ask here before each remote action. There is no auto-approve.
          Padding(
            padding: _textInset,
            child: RemoteApprovalEachRow(enabled: status.remoteLocalApproval),
          ),
        ],
        const SizedBox(height: AuraSpacing.md),
        // Pair a phone: it shows a key, this takes it (docs/superpowers/specs/2026-12-05-ide-remote-shared-contract.md).
        AuraListTile(
          icon: Icons.smartphone,
          title: l10n.ideRemotePairTile,
          onTap: () => showRemoteControlDialog(context),
        ),
        const SizedBox(height: AuraSpacing.md),
        const _DaemonRow(),
      ],
    );
  }
}

/// An account screen, pushed over the IDE so that going back returns to it as it was left.
class _RouteRow extends StatelessWidget {
  const _RouteRow({required this.route, required this.icon, required this.title, this.subtitle});

  final String route;
  final IconData icon;
  final String title;
  final String? subtitle;

  @override
  Widget build(BuildContext context) {
    return AuraListTile(
      icon: icon,
      title: title,
      subtitle: subtitle,
      onTap: () => context.push(route),
    );
  }
}

class _DaemonRow extends StatelessWidget {
  const _DaemonRow();

  @override
  Widget build(BuildContext context) => _RouteRow(
        route: '/engineer-daemon',
        icon: Icons.computer_outlined,
        title: context.l10n.engineeringDaemonTitle,
      );
}

/// The screens You links to, under the same names, then the connections (GitHub, remote control,
/// this computer's daemon). The ones You has beyond these (team chats, Engineer consent, deleting
/// the account) are behind the last row.
class _AccountSettings extends ConsumerWidget {
  const _AccountSettings();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return _Category(
      category: IdeSettingsCategory.account,
      children: [
        _RouteRow(
          route: '/profile',
          icon: Icons.person_outline,
          title: l10n.settingsProfileTitle,
          subtitle: l10n.ideSettingsProfileSubtitle,
        ),
        _RouteRow(
          route: '/appearance',
          icon: Icons.palette_outlined,
          title: l10n.appearanceTitle,
          subtitle: l10n.settingsAppearanceSubtitle,
        ),
        _RouteRow(route: '/plan', icon: Icons.workspace_premium_outlined, title: l10n.planTitle),
        // Not a route: workspaces are chosen in the switcher, which leads to each one's settings.
        const WorkspaceTile(),
        _RouteRow(
          route: '/sign-in-methods',
          icon: Icons.key_outlined,
          title: l10n.signInMethodsTitle,
          subtitle: l10n.signInMethodsSubtitle,
        ),
        _RouteRow(route: '/two-step', icon: Icons.verified_user_outlined, title: l10n.twoStepTitle),
        // A release build has one server to offer, so no picker.
        if (BackendUrlSettings.offersEnvironmentChoice)
          _RouteRow(
            route: '/server-environment',
            icon: Icons.dns_outlined,
            title: l10n.serverEnvironmentTitle,
            subtitle: l10n.settingsServerEnvironmentSubtitle,
          ),
        _RouteRow(
          route: '/approvals',
          icon: Icons.fact_check_outlined,
          title: l10n.approvalsTitle,
          subtitle: l10n.approvalsTileSubtitle,
        ),
        _RouteRow(
          route: '/permissions',
          icon: Icons.verified_user_outlined,
          title: l10n.permTitle,
          subtitle: l10n.permTileSubtitle,
        ),
        _RouteRow(
          route: '/engineer-preferences',
          icon: Icons.rule_outlined,
          title: l10n.engineerPrefsTitle,
          subtitle: l10n.settingsEngineerPrefsSubtitle,
        ),
        // The connections You lists, so Settings is the one place for them in the IDE.
        Padding(
          padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.lg, AuraSpacing.lg, AuraSpacing.xs),
          child: Text(
            l10n.ideSettingsConnections,
            key: const Key('ide-settings-connections'),
            style: Theme.of(context).textTheme.titleSmall,
          ),
        ),
        _RouteRow(
          route: '/github-connect',
          icon: Icons.hub_outlined,
          title: l10n.settingsGithubTitle,
          subtitle: l10n.settingsGithubSubtitle,
        ),
        AuraListTile(
          key: const Key('ide-settings-remote-control-row'),
          icon: Icons.phonelink_outlined,
          title: l10n.ideSettingsRemoteControl,
          subtitle: l10n.ideRemotePairTile,
          onTap: () => ref.read(layoutNotifierProvider.notifier).openSettings(IdeSettingsCategory.remoteControl),
        ),
        const _DaemonRow(),
        const SizedBox(height: AuraSpacing.md),
        _RouteRow(route: '/settings', icon: Icons.manage_accounts_outlined, title: l10n.ideSettingsAllAccount),
      ],
    );
  }
}
