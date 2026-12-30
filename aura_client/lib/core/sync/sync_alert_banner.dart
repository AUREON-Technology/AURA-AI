/// Shell-level warning that work is sitting unsaved on this device.
///
/// `AuraSyncStatusView` shows sync state where there is chrome to put a pill
/// in; chat is the only screen that has any. So on Tasks, Finance or Calendar
/// a change the server has refused looked exactly like a change that saved —
/// which is the one direction this particular mistake must not point.
///
/// This fills that gap from the shared shell, and only when there is something
/// to say: at zero parked changes it renders nothing at all, so it is not
/// permanent chrome.
///
/// It watches **only** `parkedOutboxCountProvider`, not `syncEngineProvider`,
/// and that is deliberate rather than incidental: merely building the engine
/// starts a 60-second `Timer.periodic` (see `SyncEngine.build`), which makes it
/// unusable in any widget test that does not override it — `overflow_layout_test`
/// already carries such an override for that reason. Putting the engine behind
/// the whole app's shell would have pushed that timer into every test that
/// pumps a route. The parked count is a plain database watch, and it is also
/// the signal that matters here: a parked change is work that is not on the
/// server, whatever the engine last reported.
library;

import 'dart:async';

import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../database/connection/local_storage_status.dart';
import '../database/database_provider.dart';
import '../design_system/components/aura_banner.dart';
import '../design_system/components/aura_empty_state.dart' show AuraStateTone;
import '../../features/sync/sync_engine.dart';
import 'sync_client.dart';

class SyncAlertBanner extends ConsumerWidget {
  const SyncAlertBanner({super.key});

  /// "Try again": sends the refused changes once more, now rather than at the next sync.
  static Future<void> _retry(WidgetRef ref) async {
    final sync = ref.read(syncEngineProvider.notifier);
    await ref.read(databaseProvider).retryParkedOutbox();
    await sync.synchronize();
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // A failed read means we do not know, which is not the same as zero, but
    // it is not grounds for alarming the user either.
    final parked = ref.watch(parkedOutboxCountProvider).value ?? 0;
    final storage = ref.watch(localStorageStatusProvider);
    final storageDismissed = ref.watch(storageBannerDismissedProvider);
    final showStorage = storage.warrantsWarning && !storageDismissed;
    if (parked == 0 && !showStorage) return const SizedBox.shrink();

    return Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        // Dismissible and non-blocking (W-09): the user may carry on, and it returns next visit.
        if (showStorage)
          AuraBanner(
            icon: Icons.sd_storage_outlined,
            tone: AuraStateTone.warning,
            message: storage == LocalStorageStatus.openFailed
                ? context.l10n.webStorageOpenFailedBanner
                : context.l10n.webStorageNotDurableBanner,
            actionLabel: context.l10n.webStorageBannerDismiss,
            onAction: () => ref.read(storageBannerDismissedProvider.notifier).dismiss(),
          ),
        if (parked > 0)
          AuraBanner(
            icon: Icons.cloud_upload_outlined,
            tone: AuraStateTone.warning,
            message: context.l10n.coreSyncParkedBanner(parked),
            semanticLabel: context.l10n.coreSyncParkedBannerSemantic(parked),
            actionLabel: context.l10n.coreUnreachableRetry,
            onAction: () => unawaited(_retry(ref)),
          ),
      ],
    );
  }
}
