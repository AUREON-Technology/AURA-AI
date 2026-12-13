// Buying Pro inside the iOS and Android apps (SaaS P1-F2b).
//
// AURA, not the app, decides the plan: the store notifies the backend, which activates it (Plan
// D2). The app only asks for a binding token, opens the store's sheet with it, finishes the
// transaction, and waits for `GET …/billing` to show the store's subscription.

import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../../core/design_system/design_system.dart';
import '../../../core/network/aura_failure.dart';
import '../../../core/workspaces/active_workspace.dart';
import '../../../l10n/l10n.dart';
import '../data/store_gateway.dart';
import '../data/workspace_models.dart';
import '../data/workspaces_client.dart';
import 'plan_page.dart';
import 'workspace_providers.dart';

/// How long to wait for the store's notification to reach AURA: [attempts] checks, [interval] apart.
typedef StorePoll = ({Duration interval, int attempts});
final storePollProvider = Provider<StorePoll>((ref) => (interval: const Duration(seconds: 3), attempts: 20));

/// Finishes every transaction the store hands the app, from app start on, even with no plan page
/// open: StoreKit redelivers an unfinished one on each launch, and Play refunds a purchase nobody
/// acknowledged within three days. AURA acknowledges Play purchases too; finishing twice is harmless.
final storePurchaseListenerProvider = Provider<void>((ref) {
  final gateway = ref.watch(storeGatewayProvider);
  if (gateway.kind == null) return;
  final subscription = gateway.updates.listen((updates) async {
    for (final update in updates) {
      if (update.needsCompletion) {
        try {
          await gateway.complete(update);
        } catch (_) {
          // The store redelivers it on the next launch.
        }
      }
    }
  });
  ref.onDispose(subscription.cancel);
});

/// Why there is no store product to sell (F-19): each reads differently, and none points elsewhere.
enum StoreOfferGap {
  /// No store on this platform, or AURA lists no product for it (`AURA_STORE_PRODUCTS`).
  notConfigured,

  /// StoreKit or Play Billing says it is unavailable (signed out of the store, restricted device).
  storeUnavailable,

  /// The store does not know the product AURA lists.
  productMissing,
}

/// The store's product that sells Pro on this platform, or why there is none.
typedef StoreOffer = ({StoreProduct? product, StoreOfferGap? gap});

final storeProProductProvider = FutureProvider.autoDispose.family<StoreOffer, String>((ref, workspaceId) async {
  final gateway = ref.watch(storeGatewayProvider);
  final kind = gateway.kind;
  if (kind == null) return (product: null, gap: StoreOfferGap.notConfigured);
  final status = await ref.watch(billingStatusProvider(workspaceId).future);
  final ids = status?.storeProducts[kind.key] ?? const <String>[];
  if (ids.isEmpty) return (product: null, gap: StoreOfferGap.notConfigured);
  if (!await gateway.available()) return (product: null, gap: StoreOfferGap.storeUnavailable);
  final product = await gateway.product(ids.first);
  return product == null ? (product: null, gap: StoreOfferGap.productMissing) : (product: product, gap: null);
});

/// [restoring]: the store is redelivering purchases and AURA is being asked whether one is linked.
/// [restoreNone]: it looked, and found no live subscription for this workspace.
enum StorePhase { idle, buying, waiting, pending, failed, restoring, restoreNone }

@immutable
class StorePurchaseState {
  const StorePurchaseState(this.phase, [this.error]);
  final StorePhase phase;
  final Object? error;

  bool get busy => phase == StorePhase.buying || phase == StorePhase.waiting || phase == StorePhase.restoring;
}

class StorePurchaseController extends Notifier<StorePurchaseState> {
  StorePurchaseController(this.workspaceId);
  final String workspaceId;

  StreamSubscription<List<StoreUpdate>>? _updates;
  String? _productId;
  bool _disposed = false;

  @override
  StorePurchaseState build() {
    ref.watch(storePurchaseListenerProvider);
    ref.onDispose(() {
      _disposed = true;
      _updates?.cancel();
    });
    return const StorePurchaseState(StorePhase.idle);
  }

  Future<void> buy(StoreProduct product) async {
    if (state.busy) return;
    final gateway = ref.read(storeGatewayProvider);
    state = const StorePurchaseState(StorePhase.buying);
    _productId = product.id;
    _updates ??= gateway.updates.listen(_onUpdates);
    try {
      final token = await ref.read(workspacesClientProvider).storeToken(workspaceId);
      await gateway.buy(product, token);
    } catch (error) {
      if (!_disposed) state = StorePurchaseState(StorePhase.failed, error);
    }
  }

  void _onUpdates(List<StoreUpdate> updates) {
    for (final update in updates) {
      if (_disposed) continue;
      if (update.aboutNoProduct) {
        // Android's answer to a sheet that was cancelled or failed: it names no product, so it is
        // ours only while our sheet is open, and only as a cancel or an error.
        if (state.phase != StorePhase.buying) continue;
        if (update.kind == StoreUpdateKind.canceled) state = const StorePurchaseState(StorePhase.idle);
        if (update.kind == StoreUpdateKind.error) state = StorePurchaseState(StorePhase.failed, update.error);
        continue;
      }
      if (update.productId != _productId) continue;
      switch (update.kind) {
        case StoreUpdateKind.purchased:
        case StoreUpdateKind.restored:
          // From `pending` too: Ask to Buy, or a slow Play payment, approved while the page is open.
          if (state.phase == StorePhase.buying || state.phase == StorePhase.pending) unawaited(_awaitActivation());
        case StoreUpdateKind.pending:
          state = const StorePurchaseState(StorePhase.pending);
        case StoreUpdateKind.canceled:
          state = const StorePurchaseState(StorePhase.idle);
        case StoreUpdateKind.error:
          state = StorePurchaseState(StorePhase.failed, update.error);
      }
    }
  }

  /// "Restore purchases" (UX-031, App Store review): the store redelivers this account's purchases,
  /// which still carry the binding token AURA issued, so AURA re-links the subscription. The app
  /// then looks at `…/billing` the same way a purchase does.
  Future<void> restore() async {
    if (state.busy) return;
    state = const StorePurchaseState(StorePhase.restoring);
    try {
      await ref.read(storeGatewayProvider).restore();
    } catch (error) {
      if (!_disposed) state = StorePurchaseState(StorePhase.failed, error);
      return;
    }
    if (!_disposed) await _awaitActivation(during: StorePhase.restoring, otherwise: StorePhase.restoreNone);
  }

  /// A purchase still pending after the wait (F-20): look again now rather than only on reopening.
  Future<void> checkAgain() async {
    if (state.busy) return;
    await _awaitActivation();
  }

  /// Waits for AURA to have the store's subscription. A late notification is not an error: the
  /// store has the money, and the plan follows when the notification arrives.
  Future<void> _awaitActivation({StorePhase during = StorePhase.waiting, StorePhase otherwise = StorePhase.pending}) async {
    state = StorePurchaseState(during);
    final store = ref.read(storeGatewayProvider).kind?.key;
    final poll = ref.read(storePollProvider);
    final client = ref.read(workspacesClientProvider);
    for (var i = 0; i < poll.attempts; i++) {
      await Future<void>.delayed(poll.interval);
      if (_disposed) return;
      try {
        final sub = (await client.billing(workspaceId)).subscription;
        if (sub != null && sub.provider == store && sub.status == 'active') {
          if (_disposed) return;
          ref.invalidate(billingStatusProvider(workspaceId));
          ref.invalidate(planUsageProvider(workspaceId));
          state = const StorePurchaseState(StorePhase.idle);
          return;
        }
      } catch (_) {
        // Keep waiting: a dropped connection says nothing about the purchase.
      }
    }
    if (!_disposed) state = StorePurchaseState(otherwise);
  }
}

final storePurchaseProvider = NotifierProvider.autoDispose.family<StorePurchaseController, StorePurchaseState, String>(
  StorePurchaseController.new,
);

/// The upgrade area on iOS and Android for a personal workspace's Owner with no live Fawry
/// subscription. It never mentions another way to pay.
class StoreUpgrade extends ConsumerWidget {
  const StoreUpgrade({super.key, required this.workspace});

  final WorkspaceSummary workspace;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final purchase = ref.watch(storePurchaseProvider(workspace.id));
    final offer = ref.watch(storeProProductProvider(workspace.id));
    final controller = ref.read(storePurchaseProvider(workspace.id).notifier);
    switch (purchase.phase) {
      case StorePhase.waiting:
        return Text(l10n.planStoreWaiting, key: const Key('plan-store-waiting'));
      case StorePhase.restoring:
        return Text(l10n.planStoreRestoring, key: const Key('plan-store-restoring'));
      case StorePhase.pending:
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(l10n.planStorePending, key: const Key('plan-store-pending')),
          const SizedBox(height: AuraSpacing.sm),
          AuraButton(
            key: const Key('plan-store-check'),
            label: l10n.planStoreCheckAgain,
            variant: AuraButtonVariant.ghost,
            onPressed: controller.checkAgain,
          ),
        ]);
      case StorePhase.idle:
      case StorePhase.buying:
      case StorePhase.failed:
      case StorePhase.restoreNone:
        break;
    }
    final restore = AuraButton(
      key: const Key('plan-store-restore'),
      label: l10n.planStoreRestore,
      variant: AuraButtonVariant.ghost,
      onPressed: purchase.busy ? null : controller.restore,
    );
    return offer.when(
      loading: () => const Center(child: CircularProgressIndicator()),
      error: (_, _) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(l10n.planStoreLoadFailed, key: const Key('plan-store-load-failed')),
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(
          key: const Key('plan-store-retry'),
          label: l10n.retry,
          variant: AuraButtonVariant.ghost,
          onPressed: () => ref.invalidate(storeProProductProvider(workspace.id)),
        ),
      ]),
      data: (o) {
        final p = o.product;
        final notes = <Widget>[
          if (purchase.phase == StorePhase.restoreNone) ...[
            Text(l10n.planStoreRestoreNone, key: const Key('plan-store-restore-none')),
            const SizedBox(height: AuraSpacing.sm),
          ],
          if (purchase.phase == StorePhase.failed) ...[
            Text(_failureText(context, purchase.error), key: const Key('plan-store-failed')),
            const SizedBox(height: AuraSpacing.sm),
          ],
        ];
        if (p == null) {
          final (text, key) = switch (o.gap) {
            StoreOfferGap.storeUnavailable => (l10n.planStoreUnavailable, 'plan-store-unavailable'),
            StoreOfferGap.productMissing => (l10n.planStoreProductMissing, 'plan-store-product-missing'),
            _ => (l10n.planStoreNotConfigured, 'plan-store-not-configured'),
          };
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            ...notes,
            Text(text, key: Key(key)),
            // A store that can be reached can still restore what this account bought earlier.
            if (o.gap == StoreOfferGap.productMissing) ...[const SizedBox(height: AuraSpacing.sm), restore],
          ]);
        }
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          ...notes,
          AuraButton(
            key: const Key('plan-store-buy'),
            label: l10n.planStoreBuy(p.price),
            loading: purchase.phase == StorePhase.buying,
            onPressed: () => controller.buy(p),
          ),
          const SizedBox(height: AuraSpacing.sm),
          restore,
        ]);
      },
    );
  }
}

/// The store's own error text is not shown (it may be English on an Arabic phone, or technical); a
/// refusal from AURA (unverified email, too many attempts) is, in AuraFailure's words.
String _failureText(BuildContext context, Object? error) {
  if (error == null || error is String || error is StoreSheetRefused) return context.l10n.planStoreFailed;
  final failure = AuraFailure.from(error);
  return '${failure.title}. ${failure.message}';
}

/// A live store subscription on a phone: the store's own management for its own store.
class StoreManage extends ConsumerWidget {
  const StoreManage({super.key, required this.subscription, required this.storeProducts});

  final SubscriptionView subscription;
  final Map<String, List<String>> storeProducts;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final gateway = ref.watch(storeGatewayProvider);
    if (gateway.kind?.key != subscription.provider) {
      return Text(l10n.planStoreOtherDevice, key: const Key('plan-store-other'));
    }
    final ids = storeProducts[subscription.provider] ?? const <String>[];
    return AuraButton(
      key: const Key('plan-store-manage'),
      label: l10n.planStoreManage,
      variant: AuraButtonVariant.ghost,
      onPressed: () async {
        try {
          await gateway.manage(ids.isEmpty ? '' : ids.first);
        } catch (error) {
          if (context.mounted) showFailure(context, error);
        }
      },
    );
  }
}
