/// The two update screens that sit above every page (main.dart's `builder`), as drawn on the
/// "AURA auto-update on every merge" designs:
///
/// * [UpdateRequiredScreen] replaces the app while the server says this build is too old (426,
///   `core/update/update_required.dart`). Chats and files are on the server, so nothing is lost.
/// * [PhoneUpdateReadySheet] (Android) offers a downloaded, checked update once per launch.
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/core/update/app_build_info.dart';
import 'package:aura_client/core/update/update_preferences.dart';
import 'package:aura_client/core/update/update_required.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';
import 'package:aura_client/desktop/update/update_flow.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The releases page next to the feed (`.../releases/download` -> `.../releases`), where a person
/// can always fetch a build by hand.
Uri? releasesPageUrl({String base = kUpdateFeedBase}) {
  if (!base.startsWith('https://')) return null;
  final trimmed = base.endsWith('/download') ? base.substring(0, base.length - '/download'.length) : base;
  return Uri.tryParse(trimmed);
}

/// Wraps the app: the Update required screen while the server asks for a newer build, and the
/// phone's update sheet when one is ready. Starts the one policy check per launch.
class AppUpdateGate extends ConsumerWidget {
  const AppUpdateGate({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    ref.watch(clientUpdatePolicyCheckProvider);
    final minBuild = ref.watch(updateRequiredProvider);
    if (minBuild != null) return UpdateRequiredScreen(minBuild: minBuild);
    return Stack(children: [child, const PhoneUpdateReadySheet()]);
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

/// Android: a sheet over the app when an update has downloaded and passed its checks. "Later"
/// hides it until the next launch; Settings › Updates still offers it.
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

  @override
  Widget build(BuildContext context) {
    final download = ref.watch(androidUpdateDownloadProvider);
    if (download is! DesktopUpdateReady || _dismissed.contains(download.update.asset.url)) {
      return const SizedBox.shrink();
    }
    final update = download.update;
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final channel = ref.watch(updatePreferencesProvider.select((p) => p.channel));
    final channelName = channel == UpdateChannel.preview ? l10n.updatesChannelPreview : l10n.updatesChannelStable;
    return Positioned.fill(
      child: Stack(
        children: [
          ModalBarrier(
            color: Colors.black54,
            dismissible: true,
            onDismiss: () => setState(() => _dismissed.add(update.asset.url)),
          ),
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
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.md, AuraSpacing.lg, AuraSpacing.lg),
                  child: Semantics(
                    container: true,
                    label: l10n.appUpdateReadyTitle(appVersionLabel(version: update.version.toString(), build: 0)),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(children: [
                          CircleAvatar(
                            radius: 20,
                            backgroundColor: palette.brandOnSurfaceText.withValues(alpha: 0.16),
                            child: Icon(Icons.download_done, color: palette.brandOnSurfaceText),
                          ),
                          const SizedBox(width: AuraSpacing.md),
                          Expanded(
                            child: Text(l10n.appUpdateReadyTitle(update.version.toString()), style: text.titleMedium),
                          ),
                        ]),
                        const SizedBox(height: AuraSpacing.md),
                        Text(
                          l10n.appUpdateReadyBody(update.build),
                          style: text.bodyMedium?.copyWith(color: palette.textSecondary),
                        ),
                        if (_message != null) ...[
                          const SizedBox(height: AuraSpacing.md),
                          Text(_message!, style: text.bodyMedium?.copyWith(color: palette.danger)),
                        ],
                        const SizedBox(height: AuraSpacing.lg),
                        AuraButton(
                          key: const ValueKey('phone-update-install'),
                          label: l10n.appUpdateInstall,
                          loading: _busy,
                          expand: true,
                          onPressed: () => unawaited(_install(update)),
                        ),
                        const SizedBox(height: AuraSpacing.sm),
                        AuraButton(
                          label: l10n.appUpdateLater,
                          variant: AuraButtonVariant.secondary,
                          expand: true,
                          onPressed: () => setState(() => _dismissed.add(update.asset.url)),
                        ),
                        const SizedBox(height: AuraSpacing.sm),
                        Text(
                          l10n.appUpdateReadyMeta(channelName),
                          textAlign: TextAlign.center,
                          style: text.labelSmall?.copyWith(color: palette.textSecondary),
                        ),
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
