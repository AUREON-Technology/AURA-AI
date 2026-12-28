// Billing WP-6 (UX-020, F-18) and WP-10 (FR-040, UX-030, UX-031, F-19, F-20, price_change) in the
// client. Fawry builds (web/desktop) and store builds (iOS/Android) are tested apart where they
// differ: a store build never shows a web sale, a Fawry reference, or another way to pay.

import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/notifications/notification_center.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:aura_client/features/workspaces/data/store_gateway.dart';
import 'package:aura_client/features/workspaces/data/workspace_models.dart';
import 'package:aura_client/features/workspaces/presentation/over_limit_banner.dart';
import 'package:aura_client/features/workspaces/presentation/plan_page.dart';
import 'package:aura_client/features/workspaces/presentation/store_purchase.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'workspace_fakes.dart';

const _apple = {'apple': ['aura.pro.monthly']};

PlanUsage _usage({Map<String, LimitExcess> over = const {}, LimitExcess? paused}) => PlanUsage(
      plan: 'team', seats: 3, messagesUsed: 1, messagesAllowed: 4500, storageUsed: 0,
      storageAllowed: 1024, engineer: true, overLimits: over, uploadsPaused: paused,
    );

/// Store anti-steering: no iOS or Android screen mentions another way to pay, or a web sale.
void _expectNoOtherWayToPay() {
  for (final word in const ['web', 'Web', 'Fawry', 'fawry', 'browser', 'website', '% off', 'Reference number']) {
    expect(find.textContaining(word), findsNothing, reason: 'mentions "$word"');
  }
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  tearDown(() => setCurrentL10n(null));

  /// A Fawry build (web/desktop) unless [store] is given; [web] false with no store is the Mac App
  /// Store build, which sells nothing.
  Future<void> pumpPlan(WidgetTester tester, {bool web = true, FakeStore? store, String role = 'owner',
      bool teamActive = false, void Function(FakeWorkspaces)? setup, Locale? locale}) async {
    await pumpScreen(
      tester,
      const PlanPage(),
      locale: locale,
      store: store ?? const NoStoreGateway(),
      active: teamActive ? team(role: role) : null,
      routes: [GoRoute(path: '/workspaces/:id', builder: (_, s) => Scaffold(body: Text('MEMBERS ${s.pathParameters['id']}')))],
      overrides: [
        canCheckoutHereProvider.overrideWithValue(web && store == null),
        storePollProvider.overrideWithValue((interval: const Duration(seconds: 1), attempts: 2)),
      ],
      setup: (f) {
        if (!teamActive) f.workspaces = [WorkspaceSummaryCopy.personalAs(role), team()];
        setup?.call(f);
      },
    );
  }

  group('WP-6: over seats or storage', () {
    test('the plan usage reads over_limits', () {
      final usage = PlanUsage.fromJson({
        'plan': 'free', 'seats': 1, 'messages_used': 0, 'messages_allowed': 50, 'storage_used': 0,
        'storage_allowed': 1, 'engineer': false,
        'over_limits': {'seats': {'used': 5, 'allowed': 3}, 'storage': {'used': 30, 'allowed': 25}},
      });
      expect(usage.overLimits['seats']!.over, 2);
      expect(usage.overLimits['storage']!.over, 5);
      expect(PlanUsage.fromJson({'over_limits': {}}).overLimits, isEmpty);
      expect(PlanUsage.fromJson(const {}).overLimits, isEmpty, reason: 'an older server sends none');
    });

    testWidgets('a team owner over its seats sees how many, and is sent to the members', (tester) async {
      await pumpPlan(tester, teamActive: true,
          setup: (f) => f.usage = _usage(over: const {'seats': LimitExcess(used: 5, allowed: 3)}));
      final banner = find.byKey(const Key('over-limit-banner'));
      expect(banner, findsOneWidget);
      expect(find.textContaining('This workspace is read-only'), findsOneWidget);
      expect(find.textContaining('It has 5 members and its plan allows 3 (2 over).'), findsOneWidget);
      expect(find.textContaining('Upgrade the plan or remove 2 members to use it again.'), findsOneWidget);
      await tester.tap(find.text('Manage members'));
      await tester.pumpAndSettle();
      expect(find.text('MEMBERS ws-team'), findsOneWidget);
    });

    testWidgets('an owner over storage is told how much to delete', (tester) async {
      await pumpPlan(tester, setup: (f) => f.usage = _usage(
          over: const {'storage': LimitExcess(used: 30 * 1024 * 1024, allowed: 25 * 1024 * 1024)}));
      expect(find.textContaining('It stores 30.0 MB and its plan allows 25.0 MB (5.0 MB over).'), findsOneWidget);
      expect(find.textContaining('Upgrade the plan or delete 5.0 MB of documents to use it again.'), findsOneWidget);
    });

    testWidgets('a member is told only the owner can act, with no action of their own', (tester) async {
      await pumpPlan(tester, teamActive: true, role: 'member',
          setup: (f) => f.usage = _usage(over: const {'seats': LimitExcess(used: 4, allowed: 3)}));
      expect(find.textContaining('Only the workspace owner can fix this.'), findsOneWidget);
      expect(find.textContaining('Upgrade the plan or remove'), findsNothing);
      expect(find.text('Manage members'), findsNothing);
    });

    testWidgets('the banner is in Arabic on an Arabic screen', (tester) async {
      await pumpPlan(tester, teamActive: true, locale: const Locale('ar'),
          setup: (f) => f.usage = _usage(over: const {'seats': LimitExcess(used: 5, allowed: 3)}));
      expect(find.textContaining('مساحة الشغل دي للقراءة بس'), findsOneWidget);
      expect(find.textContaining('عضوين'), findsOneWidget);
    });

    testWidgets('within its limits there is no banner', (tester) async {
      await pumpPlan(tester, setup: (f) => f.usage = _usage());
      expect(find.byKey(const Key('over-limit-banner')), findsNothing);
    });

    testWidgets('chat shows the banner for the workspace it runs in, with a way to the plans', (tester) async {
      await pumpScreen(tester, const Scaffold(body: OverLimitChatBanner()),
          setup: (f) {
            f.workspaces = [personal, team()];
            f.usage = _usage(over: const {'storage': LimitExcess(used: 2048, allowed: 1024)});
          },
          routes: [GoRoute(path: '/plan', builder: (_, _) => const Scaffold(body: Text('PLAN PAGE')))]);
      expect(find.byKey(const Key('over-limit-banner')), findsOneWidget);
      await tester.tap(find.text('See plans'));
      await tester.pumpAndSettle();
      expect(find.text('PLAN PAGE'), findsOneWidget);
    });

    testWidgets('chat shows nothing while the workspace is within its limits', (tester) async {
      await pumpScreen(tester, const Scaffold(body: OverLimitChatBanner()),
          setup: (f) => f.workspaces = [personal]);
      expect(find.byKey(const Key('over-limit-banner')), findsNothing);
    });

    test('a 402 over_seats names the excess and the owner', () {
      final failure = AuraFailure.from(apiError(402, 'plan_limit', 'read-only',
          {'limit': 'over_seats', 'plan': 'team', 'used': 5, 'allowed': 3}));
      expect(failure.kind, AuraFailureKind.planLimit);
      expect(failure.canRetry, isFalse);
      expect(failure.title, 'This workspace has more members than its plan allows');
      expect(failure.message, contains('5 members'));
      expect(failure.message, contains('remove 2 members'));
    });

    test('a 402 over_storage names the sizes', () {
      final failure = AuraFailure.from(apiError(402, 'plan_limit', 'read-only',
          {'limit': 'over_storage', 'plan': 'free', 'used': 30 * 1024 * 1024, 'allowed': 25 * 1024 * 1024}));
      expect(failure.title, 'New uploads are paused');
      expect(failure.message, contains('30.0 MB'));
      expect(failure.message, contains('You can keep chatting. Delete 5.0 MB of documents'));
    });

    test('the plan usage reads uploads_paused apart from the read-only limits', () {
      final usage = PlanUsage.fromJson({'over_limits': {}, 'uploads_paused': {'used': 30, 'allowed': 25}});
      expect(usage.overLimits, isEmpty);
      expect(usage.uploadsPaused!.over, 5);
      expect(PlanUsage.fromJson(const {'uploads_paused': null}).uploadsPaused, isNull);
    });

    testWidgets('files over the plan: chat says uploads wait, and opens the documents', (tester) async {
      await pumpScreen(tester, const Scaffold(body: OverLimitChatBanner()),
          setup: (f) {
            f.workspaces = [personal, team()];
            f.usage = _usage(paused: const LimitExcess(used: 30 * 1024 * 1024, allowed: 25 * 1024 * 1024));
          },
          routes: [GoRoute(path: '/knowledge', builder: (_, _) => const Scaffold(body: Text('DOCUMENTS')))]);
      expect(find.byKey(const Key('over-limit-banner')), findsNothing);
      expect(find.textContaining('Your files are 5.0 MB over the'), findsOneWidget);
      expect(find.textContaining('You can keep chatting.'), findsOneWidget);
      await tester.tap(find.text('Manage files'));
      await tester.pumpAndSettle();
      expect(find.text('DOCUMENTS'), findsOneWidget);
    });

    testWidgets('a team member is told the owner makes room, with nothing to press', (tester) async {
      await pumpPlan(tester, teamActive: true, role: 'member',
          setup: (f) => f.usage = _usage(paused: const LimitExcess(used: 2048, allowed: 1024)));
      expect(find.textContaining('until the owner makes room'), findsOneWidget);
      expect(find.text('Manage files'), findsNothing);
    });

    testWidgets('the paused line is in Arabic on an Arabic screen', (tester) async {
      await pumpPlan(tester, locale: const Locale('ar'),
          setup: (f) => f.usage = _usage(paused: const LimitExcess(used: 2048, allowed: 1024)));
      expect(find.textContaining('تقدر تكمّل كلام عادي'), findsOneWidget);
      expect(find.text('إدارة الملفات'), findsOneWidget);
    });

    test('plan-limit text follows the language on screen (F-18)', () {
      setCurrentL10n(AppLocalizationsAr());
      final messages = AuraFailure.from(apiError(402, 'plan_limit', 'used',
          {'limit': 'messages', 'resets_at': '2026-12-01T00:00:00Z'}));
      expect(messages.title, 'خلّصت رسايل الشهر ده');
      expect(messages.message, isNot(contains('December')));
      final seats = AuraFailure.from(apiError(402, 'plan_limit', 'x', {'limit': 'over_seats', 'used': 4, 'allowed': 3}));
      expect(seats.title, 'مساحة الشغل دي فيها أعضاء أكتر من اللي باقتها بتسمح بيه');
      expect(seats.message, contains('عضو واحد'));
      final unknown = AuraFailure.from(apiError(402, 'plan_limit', 'x', {'limit': 'something_new'}));
      expect(unknown.title, 'ده مش ضمن باقتك');
    });
  });

  group('WP-10: prices before checkout (Fawry builds)', () {
    test('the catalogue and the checkout read prices, sale, proration and the breakdown', () {
      final offer = PlanOffer.fromJson({
        'id': 'team', 'price_piastres': 11400, 'price_per_seat': true, 'sale_percent': 20,
        'min_seats': 2, 'max_seats': 50, 'workspace_kinds': ['team'],
      });
      expect((offer.pricePiastres, offer.pricePerSeat, offer.salePercent, offer.minSeats), (11400, true, 20, 2));
      expect(offer.workspaceKinds, ['team']);
      expect(PlanOffer.fromJson({'id': 'free', 'price_piastres': null}).forSale, isFalse);
      final checkout = Checkout.fromJson({
        'payment_id': 'p', 'amount_piastres': 22800, 'proration_piastres': 5700, 'reference_number': '1',
        'pricing': {'list_net_piastres': 15000, 'discount_percent': 0, 'net_piastres': 15000,
            'vat_rate_bp': 1400, 'vat_piastres': 2100, 'gross_piastres': 17100},
      });
      expect(checkout.prorationPiastres, 5700);
      expect(checkout.pricing!.grossPiastres, 17100);
      expect(Checkout.fromJson({'payment_id': 'p', 'amount_piastres': 1}).pricing, isNull);
    });

    testWidgets('a personal owner sees Pro\'s VAT-inclusive price before buying it', (tester) async {
      await pumpPlan(tester);
      expect(find.text('EGP 171.00 a month, VAT included'), findsOneWidget);
      expect(find.byKey(const Key('plan-offer-free')), findsNothing, reason: 'nothing to buy for free');
      expect(find.byKey(const Key('plan-offer-team')), findsNothing, reason: 'team plans are for teams');
      await tester.tap(find.byKey(const Key('plan-buy-pro')));
      await tester.pumpAndSettle();
      expect(fake.calls, contains('checkout:pro:1'));
    });

    testWidgets('a team owner sees the per-seat price and the total for the seats typed', (tester) async {
      await pumpPlan(tester, teamActive: true);
      expect(find.text('EGP 114.00 per seat a month, VAT included'), findsOneWidget);
      await tester.enterText(find.byKey(const Key('plan-seats')), '4');
      await tester.pump();
      expect(find.text('EGP 456.00 a month for 4 seats'), findsOneWidget);
    });

    testWidgets('a running sale shows on the web and desktop', (tester) async {
      await pumpPlan(tester, setup: (f) => f.planOffers = const [
        PlanOffer(id: 'pro', pricePiastres: 17100, salePercent: 20, workspaceKinds: ['personal']),
      ]);
      expect(find.text('20% off at checkout'), findsOneWidget);
    });

    testWidgets('a store build never shows the web sale, the web price or a Fawry reference', (tester) async {
      await pumpPlan(tester, store: FakeStore(), setup: (f) {
        f.planOffers = const [PlanOffer(id: 'pro', pricePiastres: 17100, salePercent: 20, workspaceKinds: ['personal'])];
        f.billingStatus = BillingStatus(storeProducts: _apple, payments: [
          PaymentView(id: 'old', plan: 'pro', amountPiastres: 17100, status: 'pending', referenceNumber: '555',
              expiresAt: DateTime.utc(2020)),
        ]);
      });
      expect(find.byKey(const Key('plan-store-buy')), findsOneWidget);
      expect(find.textContaining('EGP 171.00'), findsNothing);
      expect(find.byKey(const Key('plan-sale-pro')), findsNothing);
      expect(fake.calls, isNot(contains('plans')), reason: 'the web catalogue is not even read');
      _expectNoOtherWayToPay();
    });

    testWidgets('no prices, no checkout: a failed catalogue offers retry, not a buy', (tester) async {
      await pumpPlan(tester, setup: (f) => f.plansFailure = apiError(500, 'internal_error', 'boom'));
      expect(anyBuyButton, findsNothing);
      fake.plansFailure = null;
      await tester.tap(find.text('Retry'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('plan-buy-pro')), findsOneWidget);
    });

    testWidgets('an upgrade\'s checkout shows the month, the VAT in it and the proration', (tester) async {
      await pumpPlan(tester, setup: (f) => f.checkoutAnswer = Checkout(
            paymentId: 'p2', amountPiastres: 22800, prorationPiastres: 5700, referenceNumber: '912345678',
            expiresAt: DateTime.utc(2026, 12, 20),
            pricing: const PriceBreakdown(listNetPiastres: 18750, discountPercent: 20, netPiastres: 15000,
                vatRateBp: 1400, vatPiastres: 2100, grossPiastres: 17100),
          ));
      await tester.tap(find.byKey(const Key('plan-buy-pro')));
      await tester.pumpAndSettle();
      expect(find.text('Amount: EGP 228.00'), findsOneWidget);
      expect(find.text('One month: EGP 171.00'), findsOneWidget);
      expect(find.text('Discount: 20%'), findsOneWidget);
      expect(find.text('Includes VAT (14%): EGP 21.00'), findsOneWidget);
      expect(find.text('Rest of your current period: EGP 57.00'), findsOneWidget);
    });

    testWidgets('a checkout with no proration shows none', (tester) async {
      await pumpPlan(tester);
      await tester.tap(find.byKey(const Key('plan-buy-pro')));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('checkout-proration')), findsNothing);
    });
  });

  group('WP-10: a pending Fawry reference stays visible (UX-030)', () {
    late List<String> copied;
    setUp(() {
      copied = [];
      TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform,
          (call) async {
        if (call.method == 'Clipboard.setData') copied.add((call.arguments as Map)['text'] as String);
        return null;
      });
    });
    tearDown(() => TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
        .setMockMethodCallHandler(SystemChannels.platform, null));

    BillingStatus withPayments(List<PaymentView> payments) => BillingStatus(payments: payments);

    testWidgets('number, amount, expiry and copy until paid or expired', (tester) async {
      final soon = DateTime.now().toUtc().add(const Duration(days: 2));
      await pumpPlan(tester, setup: (f) => f.billingStatus = withPayments([
            PaymentView(id: 'live', plan: 'pro', amountPiastres: 17100, status: 'pending', referenceNumber: '912345678',
                expiresAt: soon),
            PaymentView(id: 'gone', plan: 'pro', amountPiastres: 17100, status: 'pending', referenceNumber: '111',
                expiresAt: DateTime.utc(2020)),
            PaymentView(id: 'paid', plan: 'pro', amountPiastres: 17100, status: 'paid', referenceNumber: '222',
                paidAt: DateTime.utc(2026, 11, 1)),
          ]));
      final card = find.byKey(const Key('plan-pending-live'));
      expect(card, findsOneWidget);
      expect(find.byKey(const Key('plan-pending-gone')), findsNothing, reason: 'expired');
      expect(find.byKey(const Key('plan-pending-paid')), findsNothing, reason: 'paid');
      expect(find.descendant(of: card, matching: find.text('Reference number: 912345678')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.text('Amount: EGP 171.00')), findsOneWidget);
      expect(find.descendant(of: card, matching: find.textContaining('Pay before')), findsOneWidget);
      await tester.tap(find.descendant(of: card, matching: find.byKey(const Key('copy-reference'))));
      await tester.pump();
      expect(copied, ['912345678']);
    });

    testWidgets('a reference with no expiry stays too', (tester) async {
      await pumpPlan(tester, setup: (f) => f.billingStatus = withPayments(const [
            PaymentView(id: 'open', plan: 'pro', amountPiastres: 17100, status: 'pending', referenceNumber: '42'),
          ]));
      expect(find.byKey(const Key('plan-pending-open')), findsOneWidget);
    });

    testWidgets('a store build does not show it', (tester) async {
      await pumpPlan(tester, store: FakeStore(), setup: (f) => f.billingStatus = BillingStatus(storeProducts: _apple,
          payments: [
            PaymentView(id: 'live', plan: 'pro', amountPiastres: 17100, status: 'pending', referenceNumber: '912345678',
                expiresAt: DateTime.now().toUtc().add(const Duration(days: 2))),
          ]));
      expect(find.byKey(const Key('plan-pending-live')), findsNothing);
      _expectNoOtherWayToPay();
    });
  });

  group('WP-10: Restore purchases on iOS and Android (UX-031)', () {
    for (final kind in StoreKind.values) {
      final products = {kind.key: ['aura.pro.monthly']};
      testWidgets('${kind.name}: the store redelivers, AURA re-links, Manage appears', (tester) async {
        late FakeStore store;
        store = FakeStore(kind: kind, onRestore: () => fake.billingStatus = BillingStatus(
            subscription: SubscriptionView(plan: 'pro', seats: 1, status: 'active', provider: kind.key,
                periodEnd: DateTime.utc(2026, 12, 18)),
            storeProducts: products));
        await pumpPlan(tester, store: store, setup: (f) => f.billingStatus = BillingStatus(storeProducts: products));
        await tester.tap(find.byKey(const Key('plan-store-restore')));
        await tester.pump();
        expect(store.calls, ['restore']);
        expect(find.byKey(const Key('plan-store-restoring')), findsOneWidget);
        await tester.pump(const Duration(seconds: 1));
        await tester.pumpAndSettle();
        expect(find.byKey(const Key('plan-store-manage')), findsOneWidget);
        expect(find.byKey(const Key('plan-store-restore')), findsNothing);
      });
    }

    testWidgets('nothing to restore says so and leaves Buy and Restore', (tester) async {
      final store = FakeStore();
      await pumpPlan(tester, store: store, setup: (f) => f.billingStatus = const BillingStatus(storeProducts: _apple));
      await tester.tap(find.byKey(const Key('plan-store-restore')));
      await tester.pump();
      for (var i = 0; i < 3; i++) {
        await tester.pump(const Duration(seconds: 1));
      }
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('plan-store-restore-none')), findsOneWidget);
      expect(find.byKey(const Key('plan-store-buy')), findsOneWidget);
      expect(find.byKey(const Key('plan-store-restore')), findsOneWidget);
      _expectNoOtherWayToPay();
    });

    testWidgets('the web and desktop builds have no restore', (tester) async {
      await pumpPlan(tester);
      expect(find.byKey(const Key('plan-store-restore')), findsNothing);
    });

    testWidgets('a purchase still pending can be checked again (F-20)', (tester) async {
      final store = FakeStore();
      await pumpPlan(tester, store: store, setup: (f) => f.billingStatus = const BillingStatus(storeProducts: _apple));
      await tester.tap(find.byKey(const Key('plan-store-buy')));
      await tester.pump();
      store.emit(StoreUpdateKind.pending, needsCompletion: false);
      await tester.pump();
      expect(find.byKey(const Key('plan-store-pending')), findsOneWidget);
      fake.billingStatus = BillingStatus(
          subscription: SubscriptionView(plan: 'pro', seats: 1, status: 'active', provider: 'apple',
              periodEnd: DateTime.utc(2026, 12, 18)),
          storeProducts: _apple);
      await tester.tap(find.byKey(const Key('plan-store-check')));
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('plan-store-manage')), findsOneWidget);
    });
  });

  group('WP-10: why upgrades are not available (F-19)', () {
    testWidgets('billing off on the server', (tester) async {
      await pumpPlan(tester, setup: (f) => f.billingFailure = apiError(503, 'billing_unavailable', 'off'));
      expect(find.text('Upgrades are not available yet.'), findsOneWidget);
    });

    testWidgets('a build with neither a store nor Fawry', (tester) async {
      await pumpPlan(tester, web: false);
      expect(find.text("Plans can't be bought in this version of the app."), findsOneWidget);
      _expectNoOtherWayToPay();
    });

    testWidgets('no store product configured', (tester) async {
      await pumpPlan(tester, store: FakeStore(), setup: (f) => f.billingStatus = const BillingStatus());
      expect(find.text("Pro isn't on sale in this app yet."), findsOneWidget);
    });

    testWidgets('the store is unavailable on this device', (tester) async {
      await pumpPlan(tester, store: FakeStore(isAvailable: false),
          setup: (f) => f.billingStatus = const BillingStatus(storeProducts: _apple));
      expect(find.byKey(const Key('plan-store-unavailable')), findsOneWidget);
      expect(find.byKey(const Key('plan-store-buy')), findsNothing);
    });

    testWidgets('the store does not know the product, and restore is still offered', (tester) async {
      await pumpPlan(tester, store: FakeStore(known: false),
          setup: (f) => f.billingStatus = const BillingStatus(storeProducts: _apple));
      expect(find.text("Pro isn't available in the store yet."), findsOneWidget);
      expect(find.byKey(const Key('plan-store-restore')), findsOneWidget);
    });

    testWidgets('none of them reads as the same sentence', (tester) async {
      final l10n = lookupAppLocalizations(const Locale('en'));
      final texts = {
        l10n.planBillingOff, l10n.planUnavailableHere, l10n.planStoreNotConfigured, l10n.planStoreUnavailable,
        l10n.planStoreProductMissing, l10n.planStoreLoadFailed,
      };
      expect(texts.length, 6);
    });
  });

  group('price_change notification', () {
    final notification = ServerNotification(
      id: 'n1', kind: 'price_change', read: false, createdAt: DateTime.utc(2026, 12, 11),
      params: const {'workspace_id': 'ws-me', 'plan_id': 'pro', 'amount_piastres': 19950,
          'effective_from': '2027-01-10T00:00:00+00:00'},
    );

    test('English: the new renewal price and from when, opening the plan page', () {
      final n = AppNotification.fromServerNotification(notification);
      expect(n.title, "Your plan's price is changing");
      expect(n.message, contains('EGP 199.50'));
      expect(n.message, contains('2027'));
      expect(n.route, '/plan');
      expect(n.isError, isFalse);
    });

    test('Arabic', () {
      setCurrentL10n(AppLocalizationsAr());
      final n = AppNotification.fromServerNotification(notification);
      expect(n.title, 'سعر باقتك هيتغيّر');
      expect(n.message, contains('EGP 199.50'));
    });

    test('without its amount it still says what happened', () {
      final n = AppNotification.fromServerNotification(ServerNotification(
          id: 'n2', kind: 'price_change', read: false, createdAt: DateTime.utc(2026), params: const {}));
      expect(n.message, 'A new price applies to your next renewals. See the plan page for details.');
    });
  });
}
