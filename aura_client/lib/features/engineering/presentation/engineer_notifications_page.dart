// The Engineer's Notifications page: three switches and quiet hours (phone spec 6.7), grouped under
// uppercase section headers, with the quiet window as one Schedule row.
//
// Saving sends the whole list of switched-off kinds back, including the ones this page does not
// show, so editing three switches never turns billing or other alerts on.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/notifications/push_token_source.dart';
import 'package:aura_client/features/engineering/data/notification_settings_repository.dart';
import 'package:aura_client/l10n/l10n.dart';

class EngineerNotificationsPage extends ConsumerStatefulWidget {
  const EngineerNotificationsPage({super.key});

  @override
  ConsumerState<EngineerNotificationsPage> createState() => _EngineerNotificationsPageState();
}

class _EngineerNotificationsPageState extends ConsumerState<EngineerNotificationsPage> {
  NotificationSettings? _local;
  bool _saving = false;
  PushPermission? _permission;

  @override
  void initState() {
    super.initState();
    unawaited(_readPermission());
  }

  Future<void> _readPermission() async {
    final permission = await ref.read(pushTokenSourceProvider).permission();
    if (mounted) setState(() => _permission = permission);
  }

  Future<void> _save(NotificationSettings next) async {
    final before = _local;
    setState(() {
      _local = next;
      _saving = true;
    });
    try {
      final stored = await ref.read(notificationSettingsRepositoryProvider).save(next);
      if (mounted) setState(() => _local = stored);
    } catch (_) {
      if (!mounted) return;
      setState(() => _local = before);
      AuraSnackbar.show(context, message: context.l10n.engineerNotifSaveFailed, kind: AuraSnackbarKind.error);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _toggleQuiet(NotificationSettings current, bool on) async {
    var quiet = current.quietHours.copyWith(enabled: on);
    if (on) {
      // The window is read in the zone this phone is in now.
      quiet = quiet.copyWith(timezone: await ref.read(notificationSettingsRepositoryProvider).deviceZone());
    }
    await _save(current.withQuietHours(quiet));
  }

  Future<void> _pickTime(NotificationSettings current, {required bool start}) async {
    final minute = start ? current.quietHours.startMinute : current.quietHours.endMinute;
    final picked = await showTimePicker(
      context: context,
      initialTime: TimeOfDay(hour: minute ~/ 60, minute: minute % 60),
    );
    if (picked == null) return;
    final value = picked.hour * 60 + picked.minute;
    await _save(current.withQuietHours(
      start ? current.quietHours.copyWith(startMinute: value) : current.quietHours.copyWith(endMinute: value),
    ));
  }

  /// The window's two ends in a sheet: tapping one opens the time picker for it.
  Future<void> _editSchedule(NotificationSettings current) async {
    final l10n = context.l10n;
    final which = await showModalBottomSheet<bool>(
      context: context,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              key: const Key('quiet-from'),
              title: Text(l10n.engineerQuietFrom),
              trailing: Text(_clock(sheet, current.quietHours.startMinute)),
              onTap: () => Navigator.of(sheet).pop(true),
            ),
            ListTile(
              key: const Key('quiet-to'),
              title: Text(l10n.engineerQuietTo),
              trailing: Text(_clock(sheet, current.quietHours.endMinute)),
              onTap: () => Navigator.of(sheet).pop(false),
            ),
          ],
        ),
      ),
    );
    if (which == null || !mounted) return;
    await _pickTime(current, start: which);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final async = ref.watch(notificationSettingsProvider);
    Widget divider() => Divider(height: 1, indent: AuraSpacing.lg, endIndent: AuraSpacing.lg, color: palette.border);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(
        backgroundColor: palette.background,
        centerTitle: true,
        title: Text(l10n.engineerNotifTitle, style: text.titleMedium?.copyWith(fontWeight: FontWeight.w600)),
      ),
      body: async.when(
        loading: () => const _SettingsSkeleton(),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          onRetry: () => ref.invalidate(notificationSettingsProvider),
        ),
        data: (loaded) {
          final settings = _local ?? loaded;
          final quiet = settings.quietHours;
          final window = '${_clock(context, quiet.startMinute)} – ${_clock(context, quiet.endMinute)}';
          return ListView(
            key: const Key('engineer-notifications'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: [
              Text(l10n.engineerNotifIntro, style: text.bodyMedium?.copyWith(color: palette.textSecondary)),
              if (_permission == PushPermission.denied) ...[
                const SizedBox(height: AuraSpacing.md),
                _Note(key: const Key('push-denied'), text: l10n.engineerNotifDenied, color: palette.warning),
              ] else if (_permission == PushPermission.unsupported) ...[
                const SizedBox(height: AuraSpacing.md),
                _Note(key: const Key('push-unsupported'), text: l10n.engineerNotifUnsupported, color: palette.info),
              ],
              AuraSectionHeader(title: l10n.codeNotifSessionsSection, overline: true),
              AuraCard(
                padding: EdgeInsets.zero,
                child: Material(
                  type: MaterialType.transparency,
                  child: Column(
                    children: [
                      _kindSwitch('needs-approval', l10n.engineerNotifNeedsApproval, l10n.engineerNotifNeedsApprovalHelp,
                          settings, EngineerAlertKinds.needsApproval),
                      divider(),
                      _kindSwitch('finished', l10n.engineerNotifFinished, l10n.engineerNotifFinishedHelp, settings,
                          EngineerAlertKinds.sessionFinished),
                      divider(),
                      _kindSwitch('failed', l10n.engineerNotifFailed, l10n.engineerNotifFailedHelp, settings,
                          EngineerAlertKinds.failed),
                    ],
                  ),
                ),
              ),
              AuraSectionHeader(title: l10n.engineerQuietTitle, overline: true),
              AuraCard(
                padding: EdgeInsets.zero,
                child: Material(
                  type: MaterialType.transparency,
                  child: Column(
                    children: [
                      _switchTile(
                        key: const Key('quiet-hours-switch'),
                        title: l10n.codeQuietMute,
                        help: l10n.engineerQuietHelp,
                        value: quiet.enabled,
                        onChanged: _saving ? null : (on) => _toggleQuiet(settings, on),
                      ),
                      if (quiet.enabled) ...[
                        divider(),
                        // One row for the window: "Schedule   11 PM – 7 AM  ›"; the sheet edits each end.
                        ListTile(
                          key: const Key('quiet-schedule'),
                          contentPadding: const EdgeInsetsDirectional.only(start: AuraSpacing.lg, end: AuraSpacing.md),
                          title: Text(l10n.codeQuietSchedule, style: text.titleSmall),
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                window,
                                key: const Key('quiet-range'),
                                style: text.bodyMedium?.copyWith(color: palette.textSecondary),
                              ),
                              const SizedBox(width: AuraSpacing.xs),
                              Icon(Icons.chevron_right, color: palette.textSecondary),
                            ],
                          ),
                          onTap: _saving ? null : () => _editSchedule(settings),
                        ),
                        Padding(
                          padding: const EdgeInsetsDirectional.fromSTEB(AuraSpacing.lg, 0, AuraSpacing.lg, AuraSpacing.md),
                          child: Align(
                            alignment: AlignmentDirectional.centerStart,
                            child: Text(
                              l10n.engineerQuietZone(quiet.timezone),
                              key: const Key('quiet-zone'),
                              style: text.bodySmall?.copyWith(color: palette.textSecondary),
                            ),
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }

  Widget _switchTile({
    required Key key,
    required String title,
    required String help,
    required bool value,
    required ValueChanged<bool>? onChanged,
  }) {
    final text = Theme.of(context).textTheme;
    final palette = AuraPalette.of(context);
    return SwitchListTile(
      key: key,
      contentPadding: const EdgeInsetsDirectional.only(start: AuraSpacing.lg, end: AuraSpacing.sm),
      title: Text(title, style: text.titleSmall),
      subtitle: Text(help, style: text.bodySmall?.copyWith(color: palette.textSecondary)),
      value: value,
      onChanged: onChanged,
    );
  }

  Widget _kindSwitch(String key, String title, String help, NotificationSettings settings, List<String> kinds) =>
      _switchTile(
        key: Key('notif-$key'),
        title: title,
        help: help,
        value: settings.isOn(kinds),
        onChanged: _saving ? null : (on) => _save(settings.withKinds(kinds, on: on)),
      );

  static String _clock(BuildContext context, int minute) =>
      TimeOfDay(hour: minute ~/ 60, minute: minute % 60).format(context);
}

/// Grouped rows shaped like the settings while they load.
class _SettingsSkeleton extends StatelessWidget {
  const _SettingsSkeleton();

  @override
  Widget build(BuildContext context) => ListView(
        key: const Key('notifications-loading'),
        padding: const EdgeInsets.all(AuraSpacing.lg),
        physics: const NeverScrollableScrollPhysics(),
        children: const [
          AuraSkeleton(height: 14, width: 220),
          SizedBox(height: AuraSpacing.xl),
          AuraSkeleton(height: 10, width: 100),
          SizedBox(height: AuraSpacing.sm),
          AuraSkeleton(height: 168, borderRadius: BorderRadius.all(Radius.circular(AuraRadius.lg))),
          SizedBox(height: AuraSpacing.xl),
          AuraSkeleton(height: 10, width: 100),
          SizedBox(height: AuraSpacing.sm),
          AuraSkeleton(height: 112, borderRadius: BorderRadius.all(Radius.circular(AuraRadius.lg))),
        ],
      );
}

class _Note extends StatelessWidget {
  const _Note({super.key, required this.text, required this.color});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) => Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.info_outline, size: 18, color: color),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(child: Text(text, style: TextStyle(color: color))),
        ],
      );
}
