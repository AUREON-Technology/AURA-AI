/// Riverpod wiring for desktop updates (M8.10) -- see `desktop_update.dart`.
library;

import 'package:flutter/foundation.dart' show debugPrint;
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/desktop/update/desktop_update.dart';

final desktopUpdaterProvider = Provider<DesktopUpdater>((ref) => DesktopUpdater());

/// The update this build should offer, checked once per launch. `null` when there is none or
/// updates are off (a source build). A failed check is an error, not `null` (audit D2): reading it
/// as "nothing to offer" left every installed copy on its version with nobody able to tell -- a
/// build without a signing key fails every check. The status bar shows it as "Update check
/// failed" (tap to retry); it never blocks using the IDE.
final desktopUpdateProvider = FutureProvider<AvailableUpdate?>((ref) async {
  final updater = ref.watch(desktopUpdaterProvider);
  if (!updater.enabled) return null;
  try {
    return await updater.check();
  } catch (error) {
    debugPrint('[DesktopUpdate] update check failed: $error');
    rethrow;
  }
}, retry: (_, _) => null);
