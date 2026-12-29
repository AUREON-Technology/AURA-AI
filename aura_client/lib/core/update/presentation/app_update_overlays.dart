/// The update screens that sit above every page (main.dart's `builder`), as drawn on the
/// "AURA auto-update on every merge" designs:
///
/// * [UpdateRequiredScreen] replaces the app while the server says this build is too old (426,
///   `core/update/update_required.dart`). Chats and files are on the server, so nothing is lost.
/// * [PhoneUpdatePermissionSheet] (Android) asks once for the permission to install updates.
/// * [PhoneUpdateReadySheet] (Android) offers a downloaded, checked update that Android will not
///   install without the person, once per launch.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/update/android_background_install.dart';
import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/core/update/update_required.dart';
import 'package:aura_client/core/update/update_schedule.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/desktop/update/update_flow.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The releases page next to the feed (`.../releases/download` -> `.../releases`), where a person
/// can always fetch a build by hand.
Uri? releasesPageUrl({String base = kUpdateFeedBase}) {
  if (!base.startsWith('https://')) return null;
  final trimmed = base.endsWith('/download') ? base.substring(0, base.length - '/download'.length) : base;
  return Uri.tryParse(trimmed);
}

/// Wraps the app: the Update required screen while the server asks for a newer build, and the
/// phone's update sheets. Starts the one policy check per launch, the regular checks for new versions
/// (`update_schedule.dart`) and, on Android, the install after the person has left.
class AppUpdateGate extends ConsumerWidget {
  const AppUpdateGate({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.watch(clientUpdatePolicyCheckProvider);
    ref.watch(updateScheduleProvider);
    ref.watch(androidBackgroundInstallDriverProvider);
    final minBuild = ref.watch(updateRequiredProvider);
    if (minBuild != null) return UpdateRequiredScreen(minBuild: minBuild);
    return Stack(children: [child, const PhoneUpdateReadySheet(), const PhoneUpdatePermissionSheet()]);
  }
}

class UpdateRequiredScreen extends ConsumerStatefulWidget {
  const UpdateRequiredScreen({super.key, required this.minBuild, this.currentBuild = kAppBuild});

  final int minBuild;
  final int currentBuild;

  @override
  ConsumerState<UpdateRequiredScreen> createState() => _UpdateRequiredScreenState();
}

class _UpdateRequiredScreenState extends ConsumerState<UpdateRequiredScreen> {
  bool _busy = false;
  String? _message;

  bool get _android => !kIsWeb && defaultTargetPlatform == TargetPlatform.android;
  bool get _windows => !kIsWeb && defaultTargetPlatform == TargetPlatform.windows;

  Future<void> _update() async {
    final l10n = context.l10n;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      if (_android) {
        final update = await ref.read(androidUpdateProvider.future);
        if (update != null) {
          await installAndroidUpdate(ref, update);
          return;
        }
      } else if (_windows) {
        final update = await ref.read(desktopUpdateProvider.future);
        if (update != null && mounted) {
          await confirmDesktopUpdate(context, ref, update);
          return;
        }
      }
      await _openReleases();
    } on ApkInstallPermissionException {
      if (mounted) setState(() => _message = l10n.appUpdateNeedsPermission);
    } on UpdateIntegrityException {
      if (mounted) setState(() => _message = l10n.appUpdateChecksumFailed);
    } catch (error) {
      if (mounted) setState(() => _message = l10n.appUpdateFailed('$error'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _openReleases() async {
    final url = releasesPageUrl();
    if (url != null) await launchUrl(url, mode: LaunchMode.externalApplication);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final installsInApp = _android || _windows;
    return Material(
      color: palette.background,
      child: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 480),
            child: Padding(
              padding: const EdgeInsets.all(AuraSpacing.xl),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  Align(
                    alignment: AlignmentDirectional.centerStart,
                    child: CircleAvatar(
                      radius: 36,
                      backgroundColor: palette.warning.withValues(alpha: 0.16),
                      child: Icon(Icons.system_update_alt, size: 34, color: palette.warning),
                    ),
                  ),
                  const SizedBox(height: AuraSpacing.lg),
                  Text(l10n.updateRequiredTitle, style: text.headlineSmall),
                  const SizedBox(height: AuraSpacing.md),
                  Text(
                    l10n.updateRequiredBody(widget.currentBuild, widget.minBuild),
                    style: text.bodyLarge?.copyWith(color: palette.textSecondary),
                  ),
                  const Spacer(),
                  if (_message != null) ...[
                    Text(_message!, style: text.bodyMedium?.copyWith(color: palette.danger)),
                    const SizedBox(height: AuraSpacing.md),
                  ],
                  Text(l10n.updateRequiredSafe, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
                  const SizedBox(height: AuraSpacing.md),
                  AuraButton(
                    key: const ValueKey('update-required-primary'),
                    label: installsInApp ? l10n.updateRequiredDownload : l10n.updateRequiredOpenDownloads,
                    loading: _busy,
                    expand: true,
                    onPressed: _update,
                  ),
                  const SizedBox(height: AuraSpacing.sm),
                  AuraButton(
                    label: l10n.updateRequiredWhatChanged,
                    variant: AuraButtonVariant.ghost,
                    expand: true,
                    onPressed: releasesPageUrl() == null ? null : _openReleases,
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Android: a sheet over the app when a downloaded, checked update needs the person: Android 11 and
/// earlier always ask, and later ones do until AURA may install apps. An update that installs by itself
/// (`android_background_install.dart`) shows nothing here. "Later" hides it until the next launch;
/// Settings › Updates still offers it.
class PhoneUpdateReadySheet extends ConsumerStatefulWidget {
  const PhoneUpdateReadySheet({super.key});

  @override
  ConsumerState<PhoneUpdateReadySheet> createState() => _PhoneUpdateReadySheetState();
}

class _PhoneUpdateReadySheetState extends ConsumerState<PhoneUpdateReadySheet> {
  final Set<Uri> _dismissed = {};
  bool _busy = false;
  String? _message;

  Future<void> _install(AvailableUpdate update) async {
    final l10n = context.l10n;
    setState(() {
      _busy = true;
      _message = null;
    });
    try {
      await installAndroidUpdate(ref, update);
    } on ApkInstallPermissionException {
      if (mounted) setState(() => _message = l10n.appUpdateNeedsPermission);
    } on UpdateIntegrityException {
      if (mounted) setState(() => _message = l10n.appUpdateChecksumFailed);
    } catch (error) {
      if (mounted) setState(() => _message = l10n.appUpdateFailed('$error'));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// Whether this update will install without the person. Not once they have pressed Install here: the
  /// sheet then stays, so that coming back from Android's settings does not lose it.
  bool _installsByItself(AvailableUpdate update) {
    if (_busy || _message != null || !ref.watch(updatePreferencesProvider).autoUpdate) return false;
    final status = ref.watch(androidInstallStatusProvider);
    return !status.hasError && (status.value?.quietFor(update.build) ?? true);
  }

  @override
  Widget build(BuildContext context) {
    final download = ref.watch(androidUpdateDownloadProvider);
    if (download is! DesktopUpdateReady ||
        _dismissed.contains(download.update.asset.url) ||
        _installsByItself(download.update)) {
      return const SizedBox.shrink();
    }
    final update = download.update;
    final l10n = context.l10n;
    void later() => setState(() => _dismissed.add(update.asset.url));
    return _PhoneSheet(
      icon: Icons.download_done,
      title: l10n.appUpdateReadyTitle(update.version.toString()),
      paragraphs: [l10n.appUpdateReadyBody(update.build)],
      error: _message,
      primary: AuraButton(
        key: const ValueKey('phone-update-install'),
        label: l10n.appUpdateInstall,
        loading: _busy,
        expand: true,
        onPressed: () => unawaited(_install(update)),
      ),
      secondary: l10n.appUpdateLater,
      onSecondary: later,
      footnote: l10n.appUpdateReadyMeta,
    );
  }
}

/// Android, once per phone: asks for the permission an app needs before it may install its own
/// updates. Shown after sign-in, so it is never the first thing a new person sees.
class PhoneUpdatePermissionSheet extends ConsumerWidget {
  const PhoneUpdatePermissionSheet({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    if (!ref.watch(androidUpdaterProvider).enabled) return const SizedBox.shrink();
    final prefs = ref.watch(updatePreferencesProvider);
    if (!prefs.loaded || !prefs.autoUpdate || prefs.installPermissionAsked) return const SizedBox.shrink();
    if (ref.watch(authProvider.select((auth) => auth.value == null))) return const SizedBox.shrink();
    final status = ref.watch(androidInstallStatusProvider).value;
    if (status == null || status.canInstall) return const SizedBox.shrink();
    final l10n = context.l10n;
    void answered() => unawaited(ref.read(updatePreferencesProvider.notifier).setInstallPermissionAsked());
    return _PhoneSheet(
      icon: Icons.system_update_alt,
      title: l10n.updatePermissionTitle,
      paragraphs: [
        l10n.updatePermissionBody,
        if (status.installsQuietly) l10n.updatePermissionThenQuiet else l10n.updatePermissionThenConfirm,
      ],
      primary: AuraButton(
        key: const ValueKey('update-permission-open'),
        label: l10n.updatePermissionOpen,
        expand: true,
        onPressed: () {
          answered();
          unawaited(ref.read(androidApkInstallerProvider).openPermissionPage());
        },
      ),
      secondary: l10n.updatePermissionNotNow,
      onSecondary: answered,
    );
  }
}

/// A sheet at the bottom of the phone, over every page. Tapping outside it is its second button.
class _PhoneSheet extends StatelessWidget {
  const _PhoneSheet({
    required this.icon,
    required this.title,
    required this.paragraphs,
    required this.primary,
    required this.secondary,
    required this.onSecondary,
    this.error,
    this.footnote,
  });

  final IconData icon;
  final String title;
  final List<String> paragraphs;
  final Widget primary;
  final String secondary;
  final VoidCallback onSecondary;
  final String? error;
  final String? footnote;

  @override
  Widget build(BuildContext context) {
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    return Positioned.fill(
      child: Stack(
        children: [
          ModalBarrier(color: Colors.black54, dismissible: true, onDismiss: onSecondary),
          Align(
            alignment: Alignment.bottomCenter,
            child: Material(
              color: palette.surface,
              shape: RoundedRectangleBorder(
                borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
                side: BorderSide(color: palette.border),
              ),
              child: SafeArea(
                top: false,
                child: SingleChildScrollView(
                  padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.md, AuraSpacing.lg, AuraSpacing.lg),
                  child: Semantics(
                    container: true,
                    label: title,
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(children: [
                          CircleAvatar(
                            radius: 20,
                            backgroundColor: palette.brandOnSurfaceText.withValues(alpha: 0.16),
                            child: Icon(icon, color: palette.brandOnSurfaceText),
                          ),
                          const SizedBox(width: AuraSpacing.md),
                          Expanded(child: Text(title, style: text.titleMedium)),
                        ]),
                        for (final paragraph in paragraphs) ...[
                          const SizedBox(height: AuraSpacing.md),
                          Text(paragraph, style: text.bodyMedium?.copyWith(color: palette.textSecondary)),
                        ],
                        if (error != null) ...[
                          const SizedBox(height: AuraSpacing.md),
                          Text(error!, style: text.bodyMedium?.copyWith(color: palette.danger)),
                        ],
                        const SizedBox(height: AuraSpacing.lg),
                        primary,
                        const SizedBox(height: AuraSpacing.sm),
                        AuraButton(
                          label: secondary,
                          variant: AuraButtonVariant.secondary,
                          expand: true,
                          onPressed: onSecondary,
                        ),
                        if (footnote != null) ...[
                          const SizedBox(height: AuraSpacing.sm),
                          Text(
                            footnote!,
                            textAlign: TextAlign.center,
                            style: text.labelSmall?.copyWith(color: palette.textSecondary),
                          ),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
