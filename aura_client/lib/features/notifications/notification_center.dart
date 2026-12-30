import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../core/database/database.dart';
import '../../core/database/database_provider.dart';
import '../../core/design_system/design_system.dart';
import '../../core/network/aura_api_error.dart';
import '../../core/network/aura_failure.dart';
import '../../core/network/aura_failure_view.dart';
import '../../core/notifications/push_registrar.dart' show routeForPush;
import '../../core/notifications/push_token_source.dart' show PushOpen;
import '../../core/platform/aura_platform.dart';
import '../../core/routing/router.dart' show isReachableRoute;
import '../../l10n/l10n.dart';
import '../chat/presentation/open_conversation.dart';
import '../tasks/data/task_repository.dart' show tasksStreamProvider;
import '../workspaces/data/workspace_models.dart' show formatEgp;
import 'notifications_client.dart';

/// Notification Center (Doc/V2_BLUEPRINT.md §3/§13 Phase 2) — surfaces
/// real system events (AI failovers, sync/request errors) from the
/// `TelemetryLogs` table that V1 collected but never showed the user
/// anywhere except a raw analytics chart. Deliberately NOT populated with
/// placeholder content: until Phase 3's AURA Insights engine exists, this
/// only shows genuine failure/failover telemetry, because shipping a bell
/// icon that always reads "0" or shows fake items is worse than no bell.
class AppNotification {
  final String id;
  final String title;
  final String message;
  final DateTime createdAt;
  final bool isError;

  /// True for a row from the server inbox, whose read state the server owns. A device-telemetry
  /// row is read or not by the device's own last-read time.
  final bool fromServer;

  /// Only meaningful when [fromServer]: the server's read flag.
  final bool serverRead;

  /// The chat this notification is about (an `approval_pending`'s `session_id`): tapping it opens
  /// that chat (audit C5), where the waiting approval is shown.
  final String? conversationId;

  const AppNotification({
    required this.id,
    required this.title,
    required this.message,
    required this.createdAt,
    required this.isError,
    this.fromServer = false,
    this.serverRead = false,
    this.route,
    this.conversationId,
  });

  /// The server's own id for a [fromServer] row (the `server:` prefix is this list's namespace).
  String? get serverId => fromServer && id.startsWith('server:') ? id.substring('server:'.length) : null;

  /// Where tapping it goes, when it is about one thing the app can open (a project task, ADR-065).
  final String? route;

  /// A server notification is a kind plus parameters; the words are this app's, so they follow the
  /// language on screen. A kind a newer server added falls back to a generic line rather than
  /// disappearing.
  ///
  /// [tasks] are the titles on this device by id: the server sends a reminder's task by its id alone,
  /// because it never puts a person's own words in a notification.
  static AppNotification fromServerNotification(ServerNotification n, {Map<String, String> tasks = const {}}) {
    final l10n = currentL10n;
    final (title, message, isError) = switch (n.kind) {
      'approval_pending' => (l10n.notifApprovalPendingTitle, l10n.notifApprovalPendingMessage, false),
      'run_failed' when n.params['status'] == 'auto_paused' =>
        (l10n.notifAgentPausedTitle, l10n.notifAgentPausedMessage, true),
      'run_failed' => (l10n.notifRunFailedTitle, l10n.notifRunFailedMessage, true),
      'payment_received' => (l10n.notifPaymentReceivedTitle, l10n.notifPaymentReceivedMessage, false),
      'renewal_due' => (l10n.notifRenewalDueTitle, l10n.notifRenewalDueMessage, false),
      'payment_past_due' => (l10n.notifPaymentPastDueTitle, l10n.notifPaymentPastDueMessage, true),
      'usage_limit_reached' => (l10n.notifUsageLimitReachedTitle, l10n.notifUsageLimitReachedMessage, true),
      'plan_ready' => (l10n.notifPlanReadyTitle, l10n.notifPlanReadyMessage, false),
      'price_change' => (l10n.notifPriceChangeTitle, _priceChangeMessage(n.params), false),
      'task_finished' when n.params['status'] == 'succeeded' =>
        (l10n.notifTaskFinishedTitle, l10n.notifTaskFinishedMessage, false),
      'task_finished' => (l10n.notifTaskStoppedTitle, l10n.notifTaskStoppedMessage, true),
      'chat_reply' => (l10n.notifChatReplyTitle, l10n.notifChatReplyMessage, false),
      'session_finished' => (l10n.notifSessionFinishedTitle, l10n.notifSessionFinishedMessage, false),
      'session_failed' => (l10n.notifSessionFailedTitle, l10n.notifSessionFailedMessage, true),
      'membership_ended' => (l10n.notifMembershipEndedTitle, l10n.notifMembershipEndedMessage, false),
      'task_reminder' => (
          switch (tasks['${n.params['task_id']}']) {
            final title? => l10n.notifTaskReminderTitle(title),
            null => l10n.notifTaskReminderTitlePlain,
          },
          l10n.notifTaskReminderMessage,
          false,
        ),
      _ => (l10n.notifUnknownTitle, l10n.notifUnknownMessage, false),
    };
    final route = routeForNotification(n);
    return AppNotification(
      id: 'server:${n.id}',
      title: title,
      message: message,
      createdAt: n.createdAt,
      isError: isError,
      fromServer: true,
      serverRead: n.read,
      route: route,
      conversationId: route == null && n.kind == 'approval_pending' && n.params['session_id'] is String
          ? n.params['session_id'] as String
          : null,
    );
  }

  /// The page a server notification is about, the same one its alert opens ([routeForPush]). Null for
  /// an approval in an ordinary chat, which opens through [conversationId], for a kind this version
  /// does not know, and for a page this build does not have.
  static String? routeForNotification(ServerNotification n, {bool? desktop}) {
    final params = n.params;
    String? alertRoute(String type) => switch (PushOpen.fromData({...params, 'type': type})) {
          final open? => routeForPush(open),
          null => null,
        };
    final route = switch (n.kind) {
      'approval_pending' when params['task_id'] != null || const {'ide', 'cloud'}.contains(params['session_kind']) =>
        alertRoute('approval_needed'),
      'plan_ready' || 'task_finished' || 'chat_reply' || 'session_finished' || 'session_failed' || 'task_reminder' =>
        alertRoute(n.kind),
      'run_failed' => params['status'] == 'auto_paused' ? alertRoute('agent_paused') : '/engineer-history',
      // The page with what is left today and this month, not the cost of each model (`/usage`).
      'usage_limit_reached' => '/plan',
      'price_change' || 'payment_received' || 'renewal_due' || 'payment_past_due' => '/plan',
      'membership_ended' => (desktop ?? isDesktopIde) ? '/engineer-tasks' : '/engineer-history',
      _ => null,
    };
    return route != null && isReachableRoute(route, desktop: desktop ?? isDesktopIde) ? route : null;
  }

  /// `price_change` (D-BILL-21/22): the Owner's next renewal price, VAT included, and from when.
  /// Without either, a line that still says what happened.
  static String _priceChangeMessage(Map<String, dynamic> params) {
    final l10n = currentL10n;
    final amount = params['amount_piastres'];
    final from = DateTime.tryParse('${params['effective_from']}');
    if (amount is! num || from == null) return l10n.notifPriceChangeMessageNoDetails;
    return l10n.notifPriceChangeMessage(
      localizedDate(DateFormat.yMMMd, l10n.localeName, from.toLocal()),
      formatEgp(amount.toInt()),
    );
  }

  /// A device event worth a line, or null. An answer the person stopped is not a failure.
  static AppNotification? fromTelemetry(TelemetryLog log) {
    if (log.eventType == 'interrupted' && log.errorMessage == 'stopped_by_user') return null;
    if (log.eventType == 'failover') {
      return AppNotification(
        id: log.id,
        title: currentL10n.notificationsFailoverTitle,
        message:
            currentL10n.notificationsFailoverMessage(log.modelUsed),
        createdAt: log.createdAt,
        isError: false,
      );
    }
    if (log.eventType == 'error' ||
        (log.errorMessage != null && log.errorMessage!.isNotEmpty)) {
      return AppNotification(
        id: log.id,
        title: currentL10n.notificationsRequestFailedTitle,
        message:
            log.errorMessage ?? currentL10n.notificationsRequestFailedMessage(log.modelUsed),
        createdAt: log.createdAt,
        isError: true,
      );
    }
    return null; // ordinary successful requests aren't notification-worthy
  }
}

/// The server inbox, newest first; on the desktop IDE also the device's own events (AI failovers,
/// request errors), which are a developer's news. On a phone or the web they are not: an answer the
/// person stopped, or one another model gave, was listed there as "Request failed".
final notificationsProvider = StreamProvider.autoDispose<List<AppNotification>>(
  (ref) {
    final db = ref.watch(databaseProvider);
    final server = ref.watch(serverInboxProvider).value ?? ServerInbox.empty;
    // Only read when a reminder is listed, so the page asks nothing of the task table otherwise.
    final tasks = server.items.any((n) => n.kind == 'task_reminder')
        ? {for (final task in ref.watch(tasksStreamProvider).value ?? const <Task>[]) task.id: task.title}
        : const <String, String>{};
    final fromServer = server.items.map((n) => AppNotification.fromServerNotification(n, tasks: tasks));
    if (!isDesktopIde) {
      return Stream.value(fromServer.toList()..sort((a, b) => b.createdAt.compareTo(a.createdAt)));
    }
    return db.watchTelemetry().map(
      (logs) =>
          [
            ...fromServer,
            ...logs.map(AppNotification.fromTelemetry).whereType<AppNotification>(),
          ]..sort((a, b) => b.createdAt.compareTo(a.createdAt)),
    );
  },
);

final notificationsLastReadProvider = FutureProvider.autoDispose<DateTime?>((
  ref,
) {
  final db = ref.watch(databaseProvider);
  return db.getNotificationsLastRead();
});

/// Unread on the device (newer than its last-read time) plus the server's own unread count, which
/// the server keeps and only the server can clear.
final unreadNotificationCountProvider = Provider.autoDispose<int>((ref) {
  final notifications = ref.watch(notificationsProvider).value ?? const [];
  final lastRead = ref.watch(notificationsLastReadProvider).value;
  final device = notifications.where((n) => !n.fromServer);
  final deviceUnread = lastRead == null ? device.length : device.where((n) => n.createdAt.isAfter(lastRead)).length;
  return deviceUnread + (ref.watch(serverInboxProvider).value?.unread ?? 0);
});

class NotificationBellIcon extends ConsumerWidget {
  const NotificationBellIcon({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final palette = AuraPalette.of(context);
    final unread = ref.watch(unreadNotificationCountProvider);
    final l10n = context.l10n;

    return Semantics(
      label: unread > 0
          ? l10n.unreadNotifications(unread)
          : l10n.notificationsTooltip,
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(AuraRadius.pill),
        onTap: () => showNotificationCenter(context, ref),
        child: Padding(
          padding: const EdgeInsets.all(AuraSpacing.sm),
          child: Stack(
            clipBehavior: Clip.none,
            children: [
              Icon(Icons.notifications_outlined, color: palette.textSecondary),
              if (unread > 0)
                PositionedDirectional(
                  end: -2,
                  top: -2,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 5,
                      vertical: 1,
                    ),
                    decoration: BoxDecoration(
                      color: palette.danger,
                      borderRadius: BorderRadius.circular(AuraRadius.pill),
                    ),
                    child: Text(
                      unread > 9 ? '9+' : '$unread',
                      style: const TextStyle(
                        color: Colors.white,
                        fontSize: 10,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

void showNotificationCenter(BuildContext context, WidgetRef ref) {
  showModalBottomSheet(
    context: context,
    backgroundColor: Colors.transparent,
    isScrollControlled: true,
    builder: (context) => const _NotificationSheet(),
  ).whenComplete(() {
    // Mark read on close, not on open, so the badge stays visible while
    // the user is actually looking at the list they just triggered it from.
    markAllNotificationsRead(ref);
  });
}

/// Marks every notification read: the device's own by its last-read time, the server inbox's by
/// asking the server. Used when the sheet closes and by the Inbox's "Mark all as read".
void markAllNotificationsRead(WidgetRef ref) {
  ref.read(databaseProvider).setNotificationsLastRead(DateTime.now());
  ref.invalidate(notificationsLastReadProvider);
  _markServerInboxRead(ref);
}

/// Clears the server's unread count when the sheet closes. A failure is not shown: the badge simply
/// stays until the next time the list is opened.
Future<void> _markServerInboxRead(WidgetRef ref) async {
  try {
    if ((ref.read(serverInboxProvider).value?.unread ?? 0) > 0) {
      await ref.read(notificationsClientProvider).markAllRead();
    }
  } on AuraApiError {
    // See above.
  } finally {
    ref.invalidate(serverInboxProvider);
  }
}

class _NotificationSheet extends ConsumerWidget {
  const _NotificationSheet();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final notificationsAsync = ref.watch(notificationsProvider);
    final serverUnreachable = ref.watch(serverInboxProvider).value?.unreachable ?? false;

    return Theme(
      data: AuraThemeV2.dark,
      child: Builder(
        builder: (context) {
          final palette = AuraPalette.of(context);
          return SafeArea(
            child: Container(
              constraints: const BoxConstraints(maxHeight: 480),
              margin: const EdgeInsets.all(AuraSpacing.md),
              decoration: BoxDecoration(
                color: palette.surface,
                borderRadius: BorderRadius.circular(AuraRadius.xl),
                border: Border.all(color: palette.border),
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Padding(
                    padding: const EdgeInsets.all(AuraSpacing.lg),
                    child: Align(
                      alignment: AlignmentDirectional.centerStart,
                      child: Text(
                        context.l10n.notificationsTooltip,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: Theme.of(context).textTheme.titleLarge,
                      ),
                    ),
                  ),
                  const Divider(height: 1),
                  if (serverUnreachable)
                    Padding(
                      key: const ValueKey('notifications-server-unreachable'),
                      padding: const EdgeInsets.fromLTRB(AuraSpacing.lg, AuraSpacing.sm, AuraSpacing.lg, 0),
                      child: Text(
                        context.l10n.notificationsServerUnreachable,
                        style: TextStyle(fontSize: 12, color: palette.textSecondary),
                      ),
                    ),
                  Flexible(
                    child: notificationsAsync.when(
                      data: (items) => items.isEmpty
                          ? Padding(
                              padding: const EdgeInsets.all(AuraSpacing.xl),
                              child: AuraEmptyState(
                                icon: Icons.notifications_none,
                                title: context.l10n.notificationsEmptyTitle,
                                message:
                                    context.l10n.notificationsEmptyMessage,
                              ),
                            )
                          : ListView.separated(
                              shrinkWrap: true,
                              padding: const EdgeInsets.symmetric(
                                vertical: AuraSpacing.sm,
                              ),
                              itemCount: items.length,
                              separatorBuilder: (_, _) =>
                                  const Divider(height: 1),
                              itemBuilder: (context, i) =>
                                  NotificationTile(item: items[i]),
                            ),
                      loading: () => const Padding(
                        padding: EdgeInsets.all(AuraSpacing.xl),
                        child: Center(child: CircularProgressIndicator()),
                      ),
                      error: (error, _) => Padding(
                        padding: const EdgeInsets.all(AuraSpacing.xl),
                        child: AuraFailureView(
                          failure: AuraFailure.from(error),
                          showDetail: false,
                          onRetry: () {
                            ref.invalidate(notificationsProvider);
                            ref.invalidate(serverInboxProvider);
                          },
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}

/// One notification. In the notification sheet ([inSheet]) a tap closes the sheet first; on the
/// Inbox page it opens what the notification is about straight away.
class NotificationTile extends ConsumerWidget {
  final AppNotification item;
  final bool inSheet;
  const NotificationTile({super.key, required this.item, this.inSheet = true});

  /// Audit C5: an approval notification opens the chat it is about, where the waiting approval is
  /// shown (on this device or, raised elsewhere, as the server's banner).
  void _open(BuildContext context, WidgetRef ref, String conversationId) {
    // Close the notification sheet, then open the chat.
    if (inSheet) Navigator.of(context).pop();
    openConversation(context, ref, conversationId);
  }

  /// Tapping a server notification marks that one read on the server. Best effort: offline, the
  /// close-sheet `read-all` still clears it later, and the badge never turns into an error.
  Future<void> _markRead(WidgetRef ref) async {
    final id = item.serverId;
    if (id == null || item.serverRead) return;
    final client = ref.read(notificationsClientProvider);
    try {
      await client.markRead(id);
      ref.invalidate(serverInboxProvider);
    } on AuraApiError {
      // Left for read-all on close.
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tile = _tile(context);
    // A project task's notification opens the task (ADR-065); an approval's opens its chat (C5).
    final route = item.route;
    if (route != null) {
      return InkWell(
        key: ValueKey('notification-open-${item.id}'),
        onTap: () {
          unawaited(_markRead(ref));
          // Close the notification sheet, then open what it is about.
          final router = GoRouter.of(context);
          if (inSheet) Navigator.of(context).pop();
          router.push(route);
        },
        child: tile,
      );
    }
    final conversationId = item.conversationId;
    if (conversationId == null) return tile;
    ref.watch(codeConversationIdsProvider); // Read by openConversation when it is tapped.
    return InkWell(
      key: ValueKey('notification-open-${item.id}'),
      onTap: () {
        unawaited(_markRead(ref));
        _open(context, ref, conversationId);
      },
      child: tile,
    );
  }

  Widget _tile(BuildContext context) {
    final palette = AuraPalette.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(
        horizontal: AuraSpacing.lg,
        vertical: AuraSpacing.md,
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            item.isError ? Icons.error_outline : Icons.sync_alt,
            size: 18,
            color: item.isError ? palette.danger : palette.warning,
          ),
          const SizedBox(width: AuraSpacing.md),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  item.title,
                  style: Theme.of(context).textTheme.titleSmall?.copyWith(
                        fontWeight: item.fromServer && !item.serverRead ? FontWeight.w800 : null,
                      ),
                ),
                const SizedBox(height: 2),
                Text(
                  item.message,
                  style: Theme.of(context).textTheme.bodySmall,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                ),
                const SizedBox(height: 4),
                Text(
                  DateFormat.MMMd().add_jm().format(item.createdAt),
                  style: TextStyle(color: palette.textDisabled, fontSize: 11),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
