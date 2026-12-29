// The Engineer's Notifications page: whether alerts reach this phone, a switch for all of them, one
// for each kind and quiet hours (phone spec 6.7), grouped under uppercase section headers, with the
// quiet window as one Schedule row.
//
// Saving sends the whole list of switched-off kinds back, including the ones this page does not
// show, so editing these switches never turns billing or other alerts on.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/network/aura_failure_view.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/core/notifications/push_registration.dart';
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
  /// Null while it is being checked.
  AlertStatus? _alerts;
  bool _busy = false;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    // Back from the phone's settings, where alerts may have been allowed or refused.
    _lifecycle = AppLifecycleListener(onResume: () => unawaited(_checkAlerts()));
    unawaited(_checkAlerts());
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  Future<void> _checkAlerts() async {
    final status = await ref.read(pushRegistrarProvider).status();
    if (mounted) setState(() => _alerts = status);
  }

  Future<void> _whileBusy(Future<void> Function() work) async {
    setState(() => _busy = true);
    try {
      await work();
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _turnOn() => _whileBusy(() async {
        await ref.read(pushRegistrarProvider).enable();
        await _checkAlerts();
      });

  Future<void> _sendTest() => _whileBusy(() async {
        final result = await ref.read(pushRegistrarProvider).sendTest();
        if (!mounted) return;
        final l10n = context.l10n;
        final (message, kind) = switch (result) {
          PushTestResult.sent => (l10n.alertsTestSent, AuraSnackbarKind.success),
          PushTestResult.tooSoon => (l10n.alertsTestTooSoon, AuraSnackbarKind.info),
          PushTestResult.off => (l10n.alertsWaiting, AuraSnackbarKind.info),
          PushTestResult.notRegistered || PushTestResult.failed => (l10n.alertsTestFailed, AuraSnackbarKind.error),
        };
        AuraSnackbar.show(context, message: message, kind: kind);
        // What the server just answered may not be what the page says.
        if (result == PushTestResult.off || result == PushTestResult.notRegistered) await _checkAlerts();
      });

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
              const SizedBox(height: AuraSpacing.md),
              _alertStatus(l10n, palette, allOn: settings.pushEnabled),
              const SizedBox(height: AuraSpacing.md),
              AuraCard(
                padding: EdgeInsets.zero,
                child: Material(
                  type: MaterialType.transparency,
                  child: _switchTile(
                    key: const Key('notif-all'),
                    title: l10n.alertsAll,
                    help: l10n.alertsAllHelp,
                    value: settings.pushEnabled,
                    onChanged: _saving ? null : (on) => _save(settings.withPush(on: on)),
                  ),
                ),
              ),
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
                      divider(),
                      _kindSwitch('replies', l10n.alertsReplies, l10n.alertsRepliesHelp, settings,
                          EngineerAlertKinds.replies),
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

  /// One line that is true for this phone right now, with the one thing to do about it.
  Widget _alertStatus(AppLocalizations l10n, AuraPalette palette, {required bool allOn}) {
    Widget action(String key, String label, Future<void> Function() onPressed) => Align(
          alignment: AlignmentDirectional.centerStart,
          child: Padding(
            padding: const EdgeInsets.only(top: AuraSpacing.sm),
            child: AuraButton(
              key: Key(key),
              label: label,
              variant: AuraButtonVariant.secondary,
              loading: _busy,
              onPressed: _busy ? null : () => unawaited(onPressed()),
            ),
          ),
        );
    return switch (_alerts) {
      null => const AuraSkeleton(key: Key('alerts-checking'), height: 20),
      AlertStatus.denied => _Note(key: const Key('push-denied'), text: l10n.engineerNotifDenied, color: palette.warning),
      AlertStatus.unsupported =>
        _Note(key: const Key('push-unsupported'), text: l10n.engineerNotifUnsupported, color: palette.info),
      AlertStatus.waiting => _Note(key: const Key('alerts-waiting'), text: l10n.alertsWaiting, color: palette.info),
      AlertStatus.notAsked => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Note(key: const Key('alerts-off'), text: l10n.alertsOff, color: palette.warning),
            action('alerts-turn-on', l10n.alertsTurnOn, _turnOn),
          ],
        ),
      AlertStatus.notRegistered => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Note(key: const Key('alerts-not-registered'), text: l10n.alertsNotRegistered, color: palette.warning),
            action('alerts-retry', l10n.retry, () => _whileBusy(_checkAlerts)),
          ],
        ),
      // The phone is ready, and the person's own switch below keeps it quiet.
      AlertStatus.on when !allOn =>
        _Note(key: const Key('alerts-switched-off'), text: l10n.alertsSwitchedOff, color: palette.info),
      AlertStatus.on => Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            _Note(
              key: const Key('alerts-on'),
              text: l10n.alertsOn,
              color: palette.success,
              icon: Icons.check_circle_outline,
            ),
            action('alerts-test', l10n.alertsSendTest, _sendTest),
          ],
        ),
    };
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
  const _Note({super.key, required this.text, required this.color, this.icon = Icons.info_outline});

  final String text;
  final IconData icon;
  final Color color;

  @override
  Widget build(BuildContext context) => Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: AuraSpacing.sm),
          Expanded(child: Text(text, style: TextStyle(color: color))),
        ],
      );
}
