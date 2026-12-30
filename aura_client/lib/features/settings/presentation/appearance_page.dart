import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/locale/app_language.dart';
import 'package:aura_client/core/theme/theme_mode_controller.dart';
import 'package:aura_client/l10n/l10n.dart';

/// Appearance (navy redesign, plan decision 7): the theme and the language, each a grouped card
/// of radio rows under a small uppercase heading, in the same look as Settings. There is no
/// screenshot for it, and no accent picker: the accent is the palette's.
class AppearancePage extends ConsumerWidget {
  const AppearancePage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final mode = ref.watch(themeModeProvider);
    final language = ref.watch(appLanguageProvider);
    final palette = AuraPalette.of(context);
    final l10n = context.l10n;
    final divider = Divider(height: 1, indent: 56, color: palette.border);

    void setMode(ThemeMode? option) {
      if (option != null) ref.read(themeModeProvider.notifier).setMode(option);
    }

    void setLanguage(AppLanguage? option) {
      if (option != null) ref.read(appLanguageProvider.notifier).setLanguage(option);
    }

    // The rows draw a bare accent icon, as Settings' do.
    return AuraListTileStyle(
      child: Scaffold(
        backgroundColor: palette.background,
        appBar: AppBar(
          backgroundColor: Colors.transparent,
          elevation: 0,
          title: Text(l10n.settingsAppearanceLanguageTitle, style: Theme.of(context).textTheme.headlineMedium),
        ),
        body: Align(
          alignment: Alignment.topCenter,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720),
            child: ListView(
              padding: const EdgeInsets.all(AuraSpacing.lg),
              children: [
                AuraSectionLabel(l10n.settingsSectionAppearanceTheme),
                AuraCard(
                  padding: EdgeInsets.zero,
                  child: RadioGroup<ThemeMode>(
                    groupValue: mode,
                    onChanged: setMode,
                    child: Column(
                      children: [
                        for (final option in ThemeMode.values) ...[
                          if (option != ThemeMode.values.first) divider,
                          AuraListTile(
                            key: ValueKey('theme-${option.name}'),
                            icon: _icon(option),
                            title: _label(context, option),
                            subtitle: _subtitle(context, option),
                            trailing: Radio<ThemeMode>(value: option),
                            onTap: () => setMode(option),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
                const SizedBox(height: AuraSpacing.xl),
                AuraSectionLabel(l10n.languageSectionTitle),
                AuraCard(
                  padding: EdgeInsets.zero,
                  child: RadioGroup<AppLanguage>(
                    groupValue: language,
                    onChanged: setLanguage,
                    child: Column(
                      children: [
                        for (final option in AppLanguage.values) ...[
                          if (option != AppLanguage.values.first) divider,
                          AuraListTile(
                            key: ValueKey('language-${option.name}'),
                            icon: option == AppLanguage.system ? Icons.phone_android_outlined : Icons.translate,
                            title: _languageLabel(context, option),
                            subtitle: option == AppLanguage.system ? l10n.languageSystemSubtitle : null,
                            trailing: Radio<AppLanguage>(value: option),
                            onTap: () => setLanguage(option),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  static IconData _icon(ThemeMode mode) => switch (mode) {
        ThemeMode.system => Icons.brightness_auto_outlined,
        ThemeMode.light => Icons.light_mode_outlined,
        ThemeMode.dark => Icons.dark_mode_outlined,
      };

  /// Each language is named in its own script, never translated, so someone who cannot read
  /// the current language can still find theirs.
  static const _nativeNames = {AppLanguage.english: 'English', AppLanguage.arabic: 'العربية'};

  String _languageLabel(BuildContext context, AppLanguage language) =>
      _nativeNames[language] ?? context.l10n.languageSystem;

  String _label(BuildContext context, ThemeMode mode) => switch (mode) {
        ThemeMode.system => context.l10n.themeSystem,
        ThemeMode.light => context.l10n.themeLight,
        ThemeMode.dark => context.l10n.themeDark,
      };

  String _subtitle(BuildContext context, ThemeMode mode) => switch (mode) {
        ThemeMode.system => context.l10n.themeSystemSubtitle,
        ThemeMode.light => context.l10n.themeLightSubtitle,
        ThemeMode.dark => context.l10n.themeDarkSubtitle,
      };
}
