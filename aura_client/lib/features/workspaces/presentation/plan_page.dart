import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../../core/account/account_client.dart';
import '../../../core/design_system/design_system.dart';
import '../../../core/network/aura_api_error.dart';
import '../../../core/network/async_shown.dart';
import '../../../core/network/aura_failure.dart';
import '../../../core/network/aura_failure_view.dart';
import '../../../core/workspaces/active_workspace.dart';
import '../../../l10n/l10n.dart';
import '../data/store_gateway.dart';
import '../data/workspace_models.dart';
import '../data/workspaces_client.dart';
import 'over_limit_banner.dart';
import 'store_purchase.dart';
import 'workspace_providers.dart';

/// A macOS build distributed outside the Mac App Store (`--dart-define=DIRECT_DISTRIBUTION=true`).
const _directDistribution = bool.fromEnvironment('DIRECT_DISTRIBUTION');

/// Opens a payment provider's hosted checkout (Paymob) in the browser. A provider so a test can
/// see what would open without leaving the app.
final paymentPageLauncherProvider = Provider<Future<bool> Function(Uri)>(
  (ref) => (uri) => launchUrl(uri, mode: LaunchMode.externalApplication),
);

/// Whether this build may sell a plan with Fawry or Paymob: the web, Windows and Linux builds, and a macOS
/// build only when distributed directly. App-store builds (iOS, Android, Mac App Store) may not
/// steer to outside payment: iOS and Android sell through their store instead (F2b), and the Mac
/// App Store build sells nothing in phase 1.
final canCheckoutHereProvider = Provider<bool>((ref) =>
    kIsWeb ||
    defaultTargetPlatform == TargetPlatform.windows ||
    defaultTargetPlatform == TargetPlatform.linux ||
    (defaultTargetPlatform == TargetPlatform.macOS && _directDistribution));

final planUsageProvider = FutureProvider.autoDispose.family<PlanUsage, String>(
  (ref, id) => ref.read(workspacesClientProvider).plan(id),
);

/// Null when billing is off on this server (503 `billing_unavailable`) or the caller may not see
/// it (a Member): the plan and usage still show.
final billingStatusProvider = FutureProvider.autoDispose.family<BillingStatus?, String>((ref, id) async {
  try {
    return await ref.read(workspacesClientProvider).billing(id);
  } on AuraApiError catch (e) {
    if (e.statusCode == 503 || e.statusCode == 403) return null;
    rethrow;
  }
});

String _date(BuildContext context, DateTime? at) =>
    at == null ? '-' : DateFormat.yMMMd(Localizations.localeOf(context).toString()).format(at.toLocal());

String _bytes(int n) => formatByteSize(n);

/// The plan catalogue with prices (FR-040), from `GET /api/v3/plans`.
final planCatalogueProvider = FutureProvider.autoDispose<List<PlanOffer>>(
  (ref) => ref.read(workspacesClientProvider).plans(),
);

/// This build takes Fawry payments: no app store, and allowed to sell here. Only such a build may
/// show a Fawry reference or a web sale (D-BILL-24, E-6).
final fawryBuildProvider = Provider<bool>(
  (ref) => ref.watch(storeGatewayProvider).kind == null && ref.watch(canCheckoutHereProvider),
);

class PlanPage extends ConsumerWidget {
  const PlanPage({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final current = ref.watch(currentWorkspaceProvider);
    Widget failed(Object error, bool retrying) => AuraFailureView(
          failure: AuraFailure.from(error),
          retrying: retrying,
          onRetry: () => ref.invalidate(workspacesListProvider),
        );
    return Scaffold(
      appBar: AppBar(title: Text(context.l10n.planTitle)),
      body: current.whenShown(
        loading: () {
          const spinner = Center(child: CircularProgressIndicator());
          // An active team is at hand; anything else comes from the list. While that is asked for
          // again this only waits, so the list's own state is what says that it failed.
          if (ref.watch(activeWorkspaceProvider) != null) return spinner;
          return ref.watch(workspacesListProvider).whenShown(loading: () => spinner, error: failed, data: (_) => spinner);
        },
        error: failed,
        data: (ws) => ws == null ? const SizedBox.shrink() : _PlanBody(workspace: ws),
      ),
    );
  }
}

class _PlanBody extends ConsumerWidget {
  const _PlanBody({required this.workspace});

  final WorkspaceSummary workspace;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final usage = ref.watch(planUsageProvider(workspace.id));
    final billing = ref.watch(billingStatusProvider(workspace.id));
    // The person's own numbers know this hour and today; a team's page has the month it shares.
    final own = workspace.isTeam ? null : ref.watch(accountUsageProvider);
    final mine = own?.value;
    return AuraReadableWidth(
      enabled: true,
      maxWidth: 720,
      child: ListView(padding: const EdgeInsets.all(AuraSpacing.lg), children: [
        if (workspace.isTeam) ...[
          Text(workspaceName(context, workspace), style: Theme.of(context).textTheme.headlineSmall),
          const SizedBox(height: AuraSpacing.md),
        ],
        if (usage.value?.overLimits case final over? when over.isNotEmpty) ...[
          OverLimitBanner(workspace: workspace, overLimits: over, onPlanPage: true),
          const SizedBox(height: AuraSpacing.md),
        ],
        if (usage.value case final u? when u.overLimits.isEmpty && u.uploadsPaused != null) ...[
          UploadsPausedBanner(workspace: workspace, usage: u),
          const SizedBox(height: AuraSpacing.md),
        ],
        if (own != null && own.isLoading && !own.hasError && mine == null)
          const Center(child: CircularProgressIndicator())
        else if (mine != null)
          PlanUsageCard.own(mine)
        else
          usage.whenShown(
            loading: () => const Center(child: CircularProgressIndicator()),
            error: (error, retrying) => AuraFailureView(
                failure: AuraFailure.from(error), compact: true, retrying: retrying, onRetry: () {
              ref.invalidate(planUsageProvider(workspace.id));
              ref.invalidate(accountUsageProvider);
            }),
            data: (u) => PlanUsageCard.shared(u, seats: workspace.isTeam),
          ),
        // Each member's share: a team's matter. Alone, the card above says it.
        if (usage.value?.tokens case final tokens? when workspace.isTeam) ...[
          const SizedBox(height: AuraSpacing.lg),
          PlanTokensCard(tokens: tokens, resetsAt: usage.value?.resetsAt),
        ],
        const SizedBox(height: AuraSpacing.xl),
        PlanComparison(nothingOnSale: workspace.isOwner && billing.hasValue && billing.value == null),
        const SizedBox(height: AuraSpacing.lg),
        billing.whenShown(
          loading: () => const SizedBox.shrink(),
          error: (error, retrying) => AuraFailureView(
            failure: AuraFailure.from(error),
            compact: true,
            retrying: retrying,
            onRetry: () => ref.invalidate(billingStatusProvider(workspace.id)),
          ),
          // Null for someone who may not see it, and while billing is off: nothing to buy, pay or
          // cancel then, which the line under the comparison says.
          data: (status) => status != null
              ? _BillingSection(workspace: workspace, status: status)
              : workspace.isOwner
                  ? const SizedBox.shrink()
                  : Text(l10n.planOwnerOnly, key: const Key('plan-owner-only')),
        ),
      ]),
    );
  }
}

/// One count against its allowance.
typedef _Meter = ({String label, double share});

/// What is left, in one card: this hour, today, this month and storage, each with a bar, and when
/// more comes. Tokens are said in plain words and as a share, because a person can run out of them
/// with messages left.
class PlanUsageCard extends StatelessWidget {
  /// The person's own allowance (`GET /me/usage`).
  const PlanUsageCard.own(AccountUsage this.own, {super.key})
      : shared = null,
        seats = false;

  /// A team's, or a person's from a server that did not answer the other route.
  const PlanUsageCard.shared(PlanUsage this.shared, {super.key, this.seats = false}) : own = null;

  final AccountUsage? own;
  final PlanUsage? shared;
  final bool seats;

  static _Meter? _meter(int? used, int? allowed, String Function(String, String) label, [String Function(int)? show]) {
    if (used == null || allowed == null || allowed <= 0) return null;
    final text = show ?? (n) => '$n';
    return (label: label(text(used), text(allowed)), share: used / allowed);
  }

  static _Meter? _text(int? used, int? allowed, String Function(int) label) {
    if (used == null || allowed == null || allowed <= 0) return null;
    return (label: label((used * 100 / allowed).round().clamp(0, 100)), share: used / allowed);
  }

  List<_Meter?> _own(AppLocalizations l10n, AccountUsage u) {
    UsageWindow? window(String name) => u.windows.where((w) => w.name == name).firstOrNull;
    final hour = window('hour');
    final day = window('day');
    return [
      _meter(hour?.messagesUsed, hour?.messagesAllowed, l10n.planUsageHour),
      _meter(day?.messagesUsed, day?.messagesAllowed, l10n.planUsageDay),
      _meter(u.messagesUsed, u.messagesAllowed, l10n.planMessages),
      _text(hour?.tokensUsed, hour?.tokensAllowed, l10n.planUsageTextHour),
      _text(day?.tokensUsed, day?.tokensAllowed, l10n.planUsageTextDay),
      _text(u.planTokensUsed, u.planTokensAllowed, l10n.planUsageTextMonth),
      _text(u.codingTokensUsed, u.codingTokensAllowed, l10n.planUsageCodeMonth),
      _meter(u.storageUsedBytes, u.storageAllowedBytes, l10n.planUsageStorage, _bytes),
    ];
  }

  /// When more comes: the hour's end while the hour is what ran out, else the day's, else the
  /// month's.
  String? _more(BuildContext context) {
    final l10n = context.l10n;
    final u = own;
    if (u == null) return shared?.resetsAt == null ? null : l10n.planResets(_date(context, shared!.resetsAt));
    UsageWindow? window(String name) => u.windows.where((w) => w.name == name && w.resetsAt != null).firstOrNull;
    final hour = window('hour');
    final day = window('day');
    final hourOut = hour != null && hour.messagesAllowed > 0 && hour.messagesUsed >= hour.messagesAllowed;
    final dayOut = day != null && day.messagesAllowed > 0 && day.messagesUsed >= day.messagesAllowed;
    final next = hourOut && !dayOut ? hour : day;
    if (next != null) {
      return l10n.planUsageMoreAt(TimeOfDay.fromDateTime(next.resetsAt!.toLocal()).format(context));
    }
    return u.resetsAt == null ? null : l10n.planResets(_date(context, u.resetsAt));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final u = own;
    final plan = u != null ? u.planId : shared!.plan;
    final metered = u?.metered ?? true;
    final meters = !metered
        ? const <_Meter?>[]
        : u != null
            ? _own(l10n, u)
            : [
                _meter(shared!.messagesUsed, shared!.messagesAllowed, l10n.planMessages),
                _meter(shared!.storageUsed, shared!.storageAllowed, l10n.planUsageStorage, _bytes),
              ];
    final more = metered ? _more(context) : null;
    return AuraCard(
      key: const Key('plan-usage'),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (plan != null) Text(planLabel(context, plan), style: text.titleMedium),
        if (!metered) Text(l10n.usageNotMetered, style: text.bodyMedium),
        for (final meter in meters.nonNulls) ...[
          const SizedBox(height: AuraSpacing.sm),
          Text(meter.label, style: text.bodyMedium),
          const SizedBox(height: AuraSpacing.xs),
          LinearProgressIndicator(
            value: meter.share.clamp(0.0, 1.0),
            color: meter.share >= 1 ? palette.danger : (meter.share >= 0.8 ? palette.warning : null),
          ),
        ],
        if (more != null) ...[
          const SizedBox(height: AuraSpacing.md),
          Text(more, key: const Key('plan-more'), style: text.bodySmall?.copyWith(color: palette.textSecondary)),
        ],
        if (seats) Text(l10n.planSeats('${shared!.seatLimit ?? shared!.seats}'), style: text.bodyMedium),
      ]),
    );
  }
}

/// Free, Pro and Team side by side, from the server's own catalogue. Always shown: "See plans" used
/// to lead to a page with none. No prices here, since a store build may not show the web's; the
/// buttons below have them. Nothing at all while the catalogue cannot be read.
class PlanComparison extends ConsumerWidget {
  const PlanComparison({super.key, required this.nothingOnSale});

  /// Nothing can be bought in this app now, which a line says.
  final bool nothingOnSale;

  static const _order = ['free', 'pro', 'team'];

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final text = Theme.of(context).textTheme;
    final all = ref.watch(planCatalogueProvider).value ?? const <PlanOffer>[];
    final plans = [
      for (final id in _order) ?all.where((p) => p.id == id).firstOrNull,
    ];
    if (plans.length < 2) return nothingOnSale ? _note(l10n, text, palette) : const SizedBox.shrink();
    Widget cell(Widget child, {bool first = false}) => Padding(
          padding: const EdgeInsets.symmetric(vertical: AuraSpacing.sm),
          child: Align(alignment: first ? AlignmentDirectional.centerStart : Alignment.center, child: child),
        );
    Widget has(bool yes) => yes
        ? Icon(Icons.check, size: 20, color: palette.success, semanticLabel: l10n.commonYes)
        : Text('–', style: text.bodyMedium?.copyWith(color: palette.textDisabled));
    TableRow row(String label, Widget Function(PlanOffer) value) => TableRow(
          decoration: BoxDecoration(border: Border(top: BorderSide(color: palette.border))),
          children: [
            cell(Text(label, style: text.bodyMedium), first: true),
            for (final plan in plans) cell(value(plan)),
          ],
        );
    return Column(
      key: const Key('plan-comparison'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        AuraSectionLabel(l10n.planCompare),
        AuraCard(
          child: Table(
            columnWidths: const {0: FlexColumnWidth(1.6)},
            defaultVerticalAlignment: TableCellVerticalAlignment.middle,
            children: [
              TableRow(children: [
                const SizedBox.shrink(),
                for (final plan in plans) cell(Text(planLabel(context, plan.id), style: text.titleSmall)),
              ]),
              if (plans.every((p) => p.messagesPerDay != null))
                row(
                  l10n.planCompareDay,
                  (p) => Text(p.messagesPerDay == 0 ? l10n.planCompareNoLimit : '${p.messagesPerDay}',
                      textAlign: TextAlign.center, style: text.bodyMedium),
                ),
              if (plans.every((p) => p.cloudSessions != null))
                row(l10n.planCompareCloud, (p) => has(p.cloudSessions!)),
              row(l10n.planCompareShared, (p) => has(p.workspaceKinds.contains('team'))),
            ],
          ),
        ),
        if (nothingOnSale) ...[const SizedBox(height: AuraSpacing.sm), _note(l10n, text, palette)],
      ],
    );
  }

  Widget _note(AppLocalizations l10n, TextTheme text, AuraPalette palette) => Text(
        l10n.planNotOnSale,
        key: const Key('plan-billing-off'),
        style: text.bodySmall?.copyWith(color: palette.textSecondary),
      );
}

class _BillingSection extends ConsumerWidget {
  const _BillingSection({required this.workspace, required this.status});

  final WorkspaceSummary workspace;
  final BillingStatus status;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final sub = status.subscription;
    final children = <Widget>[];
    if (sub != null) {
      children.add(AuraCard(
        key: const Key('plan-subscription'),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(l10n.planSubscriptionStatus(subscriptionStatusLabel(context, sub.status))),
          if (sub.periodEnd != null) Text(l10n.planPaidThrough(_date(context, sub.periodEnd))),
          if (sub.graceUntil != null) Text(l10n.planGraceUntil(_date(context, sub.graceUntil))),
        ]),
      ));
    }
    // A Fawry reference not yet paid stays findable until it is paid or expires (UX-030, F-07). Only
    // on a Fawry build: a store build never shows another way to pay.
    if (ref.watch(fawryBuildProvider)) {
      final now = DateTime.now().toUtc();
      final pending = [
        for (final p in status.payments)
          if (p.status == 'pending' && p.referenceNumber != null && (p.expiresAt == null || p.expiresAt!.isAfter(now))) p,
      ];
      if (pending.isNotEmpty) {
        children.add(AuraSectionHeader(title: l10n.planPendingSection));
        for (final p in pending) {
          children.add(AuraCard(
            key: Key('plan-pending-${p.id}'),
            child: _ReferenceDetails(reference: p.referenceNumber!, amountPiastres: p.amountPiastres, expiresAt: p.expiresAt),
          ));
          children.add(const SizedBox(height: AuraSpacing.sm));
        }
      }
    }
    final paid = [for (final p in status.payments) if (p.status == 'paid') p];
    if (paid.isNotEmpty) {
      children.add(AuraSectionHeader(title: l10n.planPaymentsSection));
      for (final p in paid) {
        children.add(AuraListTile(
          icon: Icons.receipt_long_outlined,
          title: formatEgp(p.amountPiastres),
          subtitle: _date(context, p.paidAt ?? p.createdAt),
        ));
      }
    }
    children.add(const SizedBox(height: AuraSpacing.lg));
    children.add(AuraSectionHeader(title: l10n.planUpgradeSection));
    if (!workspace.isOwner) {
      children.add(Text(l10n.planOwnerOnly, key: const Key('plan-owner-only')));
    } else if (ref.watch(storeGatewayProvider).kind != null) {
      children.add(_storeArea(context, status));
    } else if (!ref.watch(canCheckoutHereProvider)) {
      // Neither a store nor Fawry in this build (the Mac App Store, phase 1): say so, point nowhere.
      children.add(Text(l10n.planUnavailableHere, key: const Key('plan-mobile')));
    } else if (sub != null && sub.fromStore && sub.live) {
      // Bought in a store: only the store can change or cancel it, and a Fawry purchase on top
      // would charge twice.
      children.add(Text(l10n.planStoreElsewhere, key: const Key('plan-store-elsewhere')));
    } else {
      // A Paymob checkout started earlier and not finished: the Owner can go back to it.
      final open = status.payments.where((p) => p.status == 'pending' && p.checkoutUrl != null).firstOrNull;
      if (open != null) {
        children.add(_ContinuePayment(payment: open));
        children.add(const SizedBox(height: AuraSpacing.sm));
      }
      children.add(_Upgrade(workspace: workspace, current: sub));
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children);
  }

  /// iOS and Android: the store's purchase for a personal workspace, never a mention of another
  /// way to pay (store anti-steering rules).
  Widget _storeArea(BuildContext context, BillingStatus status) {
    final l10n = context.l10n;
    final sub = status.subscription;
    if (workspace.isTeam) return Text(l10n.planTeamNotInApp, key: const Key('plan-mobile'));
    if (sub != null && sub.live && sub.fromStore) {
      return StoreManage(subscription: sub, storeProducts: status.storeProducts);
    }
    // A Fawry reference that can still be paid would, once paid, turn a store subscription into a
    // Fawry one while the store kept charging (F2b review #2). The backend refuses it too.
    final now = DateTime.now().toUtc();
    // The server's own rule (`billing.py` store-token): a payment still `received`, or `pending`
    // with no expiry, also counts -- a card renewal in flight is one. Matching only a future expiry
    // showed Buy and then a 409 (audit AUD-11).
    final payable = status.payments.any((p) =>
        p.status == 'received' ||
        (p.status == 'pending' && (p.expiresAt == null || p.expiresAt!.isAfter(now))));
    if (payable ||
        (sub != null && const {'fawry', 'paymob'}.contains(sub.provider) && const {'active', 'past_due', 'grace'}.contains(sub.status))) {
      return Text(l10n.planFawryActive, key: const Key('plan-fawry-active'));
    }
    return StoreUpgrade(workspace: workspace);
  }
}

class _Upgrade extends ConsumerStatefulWidget {
  const _Upgrade({required this.workspace, required this.current});

  final WorkspaceSummary workspace;
  final SubscriptionView? current;

  @override
  ConsumerState<_Upgrade> createState() => _UpgradeState();
}

class _UpgradeState extends ConsumerState<_Upgrade> {
  late final _seats = TextEditingController(text: '${widget.current?.seats ?? 2}')..addListener(_seatsChanged);

  /// The plan whose checkout is running, for its button's spinner.
  String? _busy;

  /// Set when the seat count typed is not a whole number of at least one. It used to become one
  /// seat without a word (F55); the server still enforces the plan's own range.
  bool _seatsInvalid = false;

  void _seatsChanged() => setState(() {});

  int? get _typedSeats => int.tryParse(_seats.text.trim());

  void _buy(PlanOffer offer) {
    if (!offer.pricePerSeat) {
      _checkout(offer.id, 1);
      return;
    }
    final seats = _typedSeats;
    final valid = seats != null && seats >= 1;
    setState(() => _seatsInvalid = !valid);
    if (valid) _checkout(offer.id, seats);
  }

  @override
  void dispose() {
    _seats.dispose();
    super.dispose();
  }

  Future<void> _checkout(String plan, int seats) async {
    setState(() => _busy = plan);
    Checkout? result;
    try {
      result = await ref.read(workspacesClientProvider).checkout(widget.workspace.id, plan, seats);
    } catch (error) {
      if (mounted) showFailure(context, error);
    } finally {
      // Stop the spinner before the result opens: the reference stays on screen as long as the
      // person needs it.
      if (mounted) setState(() => _busy = null);
    }
    if (result == null || !mounted) return;
    ref.invalidate(billingStatusProvider(widget.workspace.id));
    await showCheckoutResult(context, result);
  }

  Future<void> _cancel() async {
    final l10n = context.l10n;
    if (!await confirm(context, title: l10n.planCancel, body: l10n.planCancelConfirm, action: l10n.planCancel, destructive: true)) {
      return;
    }
    try {
      await ref.read(workspacesClientProvider).cancel(widget.workspace.id);
      ref.invalidate(billingStatusProvider(widget.workspace.id));
    } catch (error) {
      if (mounted) showFailure(context, error);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final live = widget.current != null && const {'active', 'past_due', 'grace'}.contains(widget.current!.status);
    final catalogue = ref.watch(planCatalogueProvider);
    final cancel = [
      if (live) ...[
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(key: const Key('plan-cancel'), label: l10n.planCancel, variant: AuraButtonVariant.ghost, onPressed: _cancel),
      ],
    ];
    return catalogue.whenShown(
      loading: () => const Center(child: CircularProgressIndicator()),
      // No price, no checkout (FR-040): the price must be on screen before anyone pays.
      error: (error, retrying) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        AuraFailureView(failure: AuraFailure.from(error), compact: true, retrying: retrying,
            onRetry: () => ref.invalidate(planCatalogueProvider)),
        ...cancel,
      ]),
      data: (plans) {
        final offers = [
          for (final o in plans)
            if (o.forSale && o.workspaceKinds.contains(widget.workspace.kind)) o,
        ];
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (offers.isEmpty) Text(l10n.planNothingToBuy, key: const Key('plan-nothing-to-buy')),
          for (final offer in offers) ...[
            _offerCard(context, offer),
            const SizedBox(height: AuraSpacing.sm),
          ],
          ...cancel,
        ]);
      },
    );
  }

  /// One plan: its name, its VAT-inclusive price, any running sale (this widget only exists on a
  /// Fawry build), and its checkout button.
  Widget _offerCard(BuildContext context, PlanOffer offer) {
    final l10n = context.l10n;
    final price = formatEgp(offer.pricePiastres!);
    final seats = _typedSeats;
    final sale = offer.salePercent;
    return AuraCard(
      key: Key('plan-offer-${offer.id}'),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(planLabel(context, offer.id), style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: AuraSpacing.xs),
        Text(offer.pricePerSeat ? l10n.planPricePerSeat(price) : l10n.planPriceMonthly(price),
            key: Key('plan-price-${offer.id}')),
        if (sale != null && sale > 0 && ref.watch(fawryBuildProvider))
          Text(l10n.planSaleBadge(sale),
              key: Key('plan-sale-${offer.id}'),
              style: TextStyle(color: AuraPalette.of(context).brand, fontWeight: FontWeight.w600)),
        if (offer.pricePerSeat) ...[
          const SizedBox(height: AuraSpacing.sm),
          AuraTextField(
            key: const Key('plan-seats'),
            controller: _seats,
            label: l10n.planSeatsLabel,
            keyboardType: TextInputType.number,
            errorText: _seatsInvalid ? l10n.planSeatsInvalid : null,
          ),
          if (seats != null && seats >= 1)
            Text(l10n.planPriceTotal(formatEgp(offer.pricePiastres! * seats), seats),
                key: Key('plan-total-${offer.id}')),
        ],
        const SizedBox(height: AuraSpacing.sm),
        AuraButton(
          key: Key('plan-buy-${offer.id}'),
          label: l10n.planBuyNamed(planLabel(context, offer.id)),
          loading: _busy == offer.id,
          onPressed: _busy == null ? () => _buy(offer) : null,
        ),
      ]),
    );
  }
}

/// A Fawry reference: the number (selectable, with a copy button), the amount and the deadline.
class _ReferenceDetails extends StatelessWidget {
  const _ReferenceDetails({required this.reference, required this.amountPiastres, this.expiresAt});

  final String reference;
  final int amountPiastres;
  final DateTime? expiresAt;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: SelectableText(l10n.checkoutReference(reference), key: const Key('checkout-reference'))),
        IconButton(
          key: const Key('copy-reference'),
          icon: const Icon(Icons.copy),
          tooltip: MaterialLocalizations.of(context).copyButtonLabel,
          onPressed: () => Clipboard.setData(ClipboardData(text: reference)),
        ),
      ]),
      Text(l10n.checkoutAmount(formatEgp(amountPiastres))),
      if (expiresAt != null) Text(l10n.checkoutExpires(_date(context, expiresAt))),
    ]);
  }
}

class _ContinuePayment extends ConsumerWidget {
  const _ContinuePayment({required this.payment});

  final PaymentView payment;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text(l10n.planPaymentWaiting(formatEgp(payment.amountPiastres)), key: const Key('plan-payment-waiting')),
      const SizedBox(height: AuraSpacing.xs),
      AuraButton(
        key: const Key('plan-continue-payment'),
        label: l10n.checkoutOpenPage,
        variant: AuraButtonVariant.secondary,
        onPressed: () => _openPaymentPage(context, ref.read(paymentPageLauncherProvider), payment.checkoutUrl!),
      ),
    ]);
  }
}

Future<void> _openPaymentPage(BuildContext context, Future<bool> Function(Uri) open, String url) async {
  var opened = false;
  try {
    opened = await open(Uri.parse(url));
  } catch (_) {
    opened = false;
  }
  if (!opened && context.mounted) {
    AuraSnackbar.show(context, message: context.l10n.checkoutOpenFailed, kind: AuraSnackbarKind.error);
  }
}

/// `1400` basis points as `14`, `1250` as `12.5`.
String _percent(int basisPoints) {
  final whole = basisPoints ~/ 100;
  final rest = basisPoints % 100;
  return rest == 0 ? '$whole' : '$whole.${rest.toString().padLeft(2, '0').replaceFirst(RegExp(r'0$'), '')}';
}

/// What to do next with a checkout: open Paymob's payment page, or pay the Fawry reference: its
/// amount and deadline, what the amount is made of (the month, any discount, the VAT in it, and an
/// upgrade's proration), and how to pay it.
Future<void> showCheckoutResult(BuildContext context, Checkout checkout) {
  final url = checkout.checkoutUrl;
  if (url != null) return _showPaymentPage(context, checkout, url);
  final l10n = context.l10n;
  final reference = checkout.referenceNumber;
  return showDialog<void>(
    context: context,
    builder: (dialogContext) => AuraDialog(
      title: l10n.checkoutTitle,
      cancelLabel: MaterialLocalizations.of(dialogContext).closeButtonLabel,
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (reference != null)
          _ReferenceDetails(reference: reference, amountPiastres: checkout.amountPiastres, expiresAt: checkout.expiresAt)
        else ...[
          Text(l10n.checkoutAmount(formatEgp(checkout.amountPiastres))),
          if (checkout.expiresAt != null) Text(l10n.checkoutExpires(_date(dialogContext, checkout.expiresAt))),
        ],
        ..._priceLines(dialogContext, checkout),
        const SizedBox(height: AuraSpacing.sm),
        Text(l10n.checkoutHowTo),
      ]),
    ),
  );
}

/// What a checkout's amount is made of: the month, any discount, the VAT in it, and an upgrade's
/// proration. Nothing when the server sent no breakdown.
List<Widget> _priceLines(BuildContext context, Checkout checkout) {
  final l10n = context.l10n;
  final pricing = checkout.pricing;
  final proration = checkout.prorationPiastres;
  if (pricing == null && proration <= 0) return const [];
  return [
    const SizedBox(height: AuraSpacing.sm),
    if (pricing != null) ...[
      Text(l10n.checkoutMonthPrice(formatEgp(pricing.grossPiastres)), key: const Key('checkout-month')),
      if (pricing.discountPercent > 0)
        Text(l10n.checkoutDiscount(pricing.discountPercent), key: const Key('checkout-discount')),
      if (pricing.vatPiastres > 0)
        Text(l10n.checkoutVat(_percent(pricing.vatRateBp), formatEgp(pricing.vatPiastres)),
            key: const Key('checkout-vat')),
    ],
    if (proration > 0) Text(l10n.checkoutProration(formatEgp(proration)), key: const Key('checkout-proration')),
  ];
}

Future<void> _showPaymentPage(BuildContext context, Checkout checkout, String url) {
  final l10n = context.l10n;
  final open = ProviderScope.containerOf(context, listen: false).read(paymentPageLauncherProvider);
  return showDialog<void>(
    context: context,
    builder: (dialogContext) => AuraDialog(
      title: l10n.checkoutCardTitle,
      cancelLabel: MaterialLocalizations.of(dialogContext).closeButtonLabel,
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(l10n.checkoutAmount(formatEgp(checkout.amountPiastres))),
        if (checkout.expiresAt != null) Text(l10n.checkoutExpires(_date(dialogContext, checkout.expiresAt))),
        ..._priceLines(dialogContext, checkout),
        const SizedBox(height: AuraSpacing.sm),
        Text(l10n.checkoutCardHowTo),
        const SizedBox(height: AuraSpacing.md),
        AuraButton(
          key: const Key('checkout-open-page'),
          label: l10n.checkoutOpenPage,
          onPressed: () => _openPaymentPage(dialogContext, open, url),
        ),
      ]),
    ),
  );
}

String _tokenCount(int value) => NumberFormat.decimalPattern().format(value);

/// The plan's monthly tokens per member, and each member's use of them. Owners and admins see
/// every member; anyone else sees only their own line.
class PlanTokensCard extends StatelessWidget {
  const PlanTokensCard({super.key, required this.tokens, this.resetsAt});

  final PlanTokens tokens;
  final DateTime? resetsAt;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    final small = TextStyle(fontSize: 12, color: palette.textSecondary);
    final rows = [...tokens.members]..sort((a, b) => b.used.compareTo(a.used));
    // A SuperAdmin may set one person's limit apart from the plan's. Said beside the plan's figure,
    // or the two numbers on this card read as a mistake.
    final mine = rows.where((m) => m.isYou).firstOrNull?.allowed;
    final ownLimit = mine != null && mine > 0 && mine != tokens.perUserAllowed ? mine : null;
    return AuraCard(
      key: const Key('plan-tokens'),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(l10n.planTokensTitle, style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: AuraSpacing.xs),
        Text(
          tokens.limited ? l10n.planTokensPerMember(_tokenCount(tokens.perUserAllowed)) : l10n.planTokensUnlimited,
          key: const Key('plan-tokens-allowance'),
        ),
        if (ownLimit != null) Text(l10n.planTokensOwnLimit(_tokenCount(ownLimit)), key: const Key('plan-tokens-own-limit')),
        if (tokens.limited) Text(l10n.planTokensExplainer, style: small),
        const SizedBox(height: AuraSpacing.md),
        for (final member in rows) ..._memberLine(context, member, tokens, small),
        if (!tokens.allMembers) Text(l10n.planTokensOnlyYours, style: small),
      ]),
    );
  }
}

/// One member's line. Their own limit (a SuperAdmin may set one) wins over the plan's.
List<Widget> _memberLine(BuildContext context, MemberTokens member, PlanTokens tokens, TextStyle small) {
  final l10n = context.l10n;
  final palette = AuraPalette.of(context);
  final allowed = member.allowed ?? tokens.perUserAllowed;
  final reached = allowed > 0 && member.used >= allowed;
  return [
    Row(children: [
      Expanded(
        child: Text(
          member.isYou ? l10n.planTokensYou : (member.email ?? member.userId),
          overflow: TextOverflow.ellipsis,
          style: member.isYou ? const TextStyle(fontWeight: FontWeight.w600) : null,
        ),
      ),
      Text(
        allowed > 0
            ? l10n.planTokensUsedOf(_tokenCount(member.used), _tokenCount(allowed))
            : l10n.planTokensUsed(_tokenCount(member.used)),
        key: Key('plan-tokens-${member.userId}'),
        style: small,
      ),
    ]),
    if (allowed > 0) ...[
      const SizedBox(height: AuraSpacing.xs),
      LinearProgressIndicator(
        value: (member.used / allowed).clamp(0.0, 1.0),
        color: reached ? palette.danger : null,
      ),
      if (reached)
        Text(
          member.isYou ? l10n.planTokensYouReached : l10n.planTokensMemberReached,
          style: TextStyle(fontSize: 12, color: palette.danger),
        ),
    ],
    const SizedBox(height: AuraSpacing.sm),
  ];
}
