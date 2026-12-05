// The Engineer's Notifications page: three switches and quiet hours (phone spec 6.7).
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

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final async = ref.watch(notificationSettingsProvider);
    return Scaffold(
      backgroundColor: palette.background,
      appBar: AppBar(backgroundColor: palette.background, title: Text(l10n.engineerNotifTitle)),
      body: async.when(
        loading: () => const Center(child: CircularProgressIndicator()),
        error: (e, _) => AuraFailureView(
          failure: AuraFailure.from(e),
          onRetry: () => ref.invalidate(notificationSettingsProvider),
        ),
        data: (loaded) {
          final settings = _local ?? loaded;
          return ListView(
            key: const Key('engineer-notifications'),
            padding: const EdgeInsets.all(AuraSpacing.lg),
            children: [
              Text(l10n.engineerNotifIntro, style: TextStyle(color: palette.textSecondary)),
              if (_permission == PushPermission.denied) ...[
                const SizedBox(height: AuraSpacing.md),
                _Note(key: const Key('push-denied'), text: l10n.engineerNotifDenied, color: palette.warning),
              ] else if (_permission == PushPermission.unsupported) ...[
                const SizedBox(height: AuraSpacing.md),
                _Note(key: const Key('push-unsupported'), text: l10n.engineerNotifUnsupported, color: palette.info),
              ],
              const SizedBox(height: AuraSpacing.md),
              AuraCard(
                child: Material(
                  type: MaterialType.transparency,
                  child: Column(
                    children: [
                      _kindSwitch('needs-approval', l10n.engineerNotifNeedsApproval, l10n.engineerNotifNeedsApprovalHelp,
                          settings, EngineerAlertKinds.needsApproval),
                      _kindSwitch('finished', l10n.engineerNotifFinished, l10n.engineerNotifFinishedHelp, settings,
                          EngineerAlertKinds.sessionFinished),
                      _kindSwitch('failed', l10n.engineerNotifFailed, l10n.engineerNotifFailedHelp, settings,
                          EngineerAlertKinds.failed),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: AuraSpacing.md),
              AuraCard(
                child: Material(
                  type: MaterialType.transparency,
                  child: Column(
                    children: [
                      SwitchListTile(
                        key: const Key('quiet-hours-switch'),
                        contentPadding: EdgeInsets.zero,
                        title: Text(l10n.engineerQuietTitle),
                        subtitle: Text(l10n.engineerQuietHelp),
                        value: settings.quietHours.enabled,
                        onChanged: _saving ? null : (on) => _toggleQuiet(settings, on),
                      ),
                      if (settings.quietHours.enabled) ...[
                        ListTile(
                          key: const Key('quiet-from'),
                          contentPadding: EdgeInsets.zero,
                          title: Text(l10n.engineerQuietFrom),
                          trailing: Text(_clock(context, settings.quietHours.startMinute)),
                          onTap: _saving ? null : () => _pickTime(settings, start: true),
                        ),
                        ListTile(
                          key: const Key('quiet-to'),
                          contentPadding: EdgeInsets.zero,
                          title: Text(l10n.engineerQuietTo),
                          trailing: Text(_clock(context, settings.quietHours.endMinute)),
                          onTap: _saving ? null : () => _pickTime(settings, start: false),
                        ),
                        Align(
                          alignment: AlignmentDirectional.centerStart,
                          child: Text(
                            l10n.engineerQuietZone(settings.quietHours.timezone),
                            key: const Key('quiet-zone'),
                            style: TextStyle(fontSize: 12, color: palette.textSecondary),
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

  Widget _kindSwitch(String key, String title, String help, NotificationSettings settings, List<String> kinds) =>
      SwitchListTile(
        key: Key('notif-$key'),
        contentPadding: EdgeInsets.zero,
        title: Text(title),
        subtitle: Text(help),
        value: settings.isOn(kinds),
        onChanged: _saving ? null : (on) => _save(settings.withKinds(kinds, on: on)),
      );

  static String _clock(BuildContext context, int minute) =>
      TimeOfDay(hour: minute ~/ 60, minute: minute % 60).format(context);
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
