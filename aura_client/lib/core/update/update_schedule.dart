/// When the installed app looks for a new version: at launch, then every [kUpdateCheckEvery], and on
/// coming back to it after longer than that. A check that failed (no connection) is tried again at
/// the next [kUpdateCheckTick].
library;

import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/update/android_update.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:aura_client/desktop/update/desktop_update_providers.dart';

const kUpdateCheckEvery = Duration(hours: 4);
const kUpdateCheckTick = Duration(minutes: 30);

/// Watched by `AppUpdateGate` for the life of the app. Does nothing in a build that has no updates
/// (from source, the web), so it starts no timer in tests either.
final updateScheduleProvider = Provider<void>((ref) {
  if (kIsWeb) return;
  final android = defaultTargetPlatform == TargetPlatform.android;
  final DesktopUpdater updater = ref.watch(android ? androidUpdaterProvider : desktopUpdaterProvider);
  if (!updater.enabled) return;
  final check = android ? androidUpdateProvider : desktopUpdateProvider;
  final download = android ? androidUpdateDownloadProvider : desktopUpdateDownloadProvider;
  // Listened to, so both run whatever screen is open.
  ref.listen(check, (_, _) {});
  ref.listen(download, (_, _) {});

  void checkIfDue() {
    final current = ref.read(check);
    if (current.isLoading) return;
    final last = ref.read(lastUpdateCheckProvider);
    final due = last == null || ref.read(updateClockProvider)().difference(last) >= kUpdateCheckEvery;
    if (current.hasError || due) ref.invalidate(check);
  }

  final timer = Timer.periodic(kUpdateCheckTick, (_) => checkIfDue());
  final listener = AppLifecycleListener(onShow: checkIfDue);
  ref.onDispose(() {
    timer.cancel();
    listener.dispose();
  });
});
