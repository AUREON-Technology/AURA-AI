// SaaS P1-F2 Task 3: plan and usage, the web upgrade, and plan-limit prompts.

import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/workspaces/data/workspace_models.dart';
import 'package:aura_client/features/workspaces/presentation/plan_limit_card.dart';
import 'package:aura_client/features/workspaces/presentation/plan_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'workspace_fakes.dart';

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  Future<void> pumpPlan(WidgetTester tester, {bool web = true, String role = 'owner', bool teamActive = false,
      void Function(FakeWorkspaces)? setup, Locale? locale}) async {
    await pumpScreen(
      tester,
      const PlanPage(),
      locale: locale,
      active: teamActive ? team(role: role) : null,
      overrides: [canCheckoutHereProvider.overrideWithValue(web)],
      setup: (f) {
        if (!teamActive) f.workspaces = [WorkspaceSummaryCopy.personalAs(role), team()];
        setup?.call(f);
      },
    );
  }

  testWidgets('shows usage and when it resets', (tester) async {
    await pumpPlan(tester, setup: (f) => f.usage = PlanUsage(plan: 'free', seats: 1, messagesUsed: 12,
        messagesAllowed: 50, storageUsed: 0, storageAllowed: 1024, engineer: false, resetsAt: DateTime.utc(2026, 12, 1)));
    expect(find.descendant(of: find.byKey(const Key('plan-usage')), matching: find.text('Free')), findsOneWidget,
        reason: 'a name, not the server slug (F55)');
    expect(find.text('Messages this month: 12 of 50'), findsOneWidget);
    expect(find.textContaining('Resets on'), findsOneWidget);
  });

  PlanUsage withTokens(PlanTokens? tokens) => PlanUsage(plan: 'team', seats: 3, messagesUsed: 1, messagesAllowed: 4500,
      storageUsed: 0, storageAllowed: 1024, engineer: true, resetsAt: DateTime.utc(2026, 12, 1), tokens: tokens);

  testWidgets('an owner sees every member\'s tokens against the per-member allowance', (tester) async {
    await pumpPlan(tester, teamActive: true, setup: (f) => f.usage = withTokens(const PlanTokens(
          perUserAllowed: 3000000,
          allMembers: true,
          members: [
            MemberTokens(userId: 'me', email: 'me@example.com', used: 1200, isYou: true),
            MemberTokens(userId: 'u2', email: 'sam@example.com', used: 3000000),
          ],
        )));
    await tester.ensureVisible(find.byKey(const Key('plan-tokens')));
    await tester.pumpAndSettle();
    expect(find.text('Each member can use 3,000,000 tokens a month in this workspace.'), findsOneWidget);
    expect(find.text('You'), findsOneWidget);
    expect(find.text('sam@example.com'), findsOneWidget);
    expect(find.text('1,200 of 3,000,000'), findsOneWidget);
    expect(find.text('Has used this month\'s tokens.'), findsOneWidget);
    expect(find.text('Owners and admins see every member\'s usage.'), findsNothing);
  });

  testWidgets('a member with their own limit is shown against it, not the plan\'s', (tester) async {
    await pumpPlan(tester, teamActive: true, setup: (f) => f.usage = withTokens(const PlanTokens(
          perUserAllowed: 3000000,
          allMembers: true,
          members: [
            MemberTokens(userId: 'me', used: 10, isYou: true, allowed: 3000000),
            MemberTokens(userId: 'u2', email: 'lim@example.com', used: 600, allowed: 500),
          ],
        )));
    await tester.ensureVisible(find.byKey(const Key('plan-tokens')));
    await tester.pumpAndSettle();
    expect(find.text('600 of 500'), findsOneWidget);
    expect(find.text('Has used this month\'s tokens.'), findsOneWidget);
  });

  testWidgets("your own limit is said beside the plan's, only when they differ", (tester) async {
    Future<void> pumpWith(int? allowed) async {
      await pumpPlan(tester, teamActive: true, role: 'member', setup: (f) => f.usage = withTokens(PlanTokens(
            perUserAllowed: 500000,
            allMembers: false,
            members: [MemberTokens(userId: 'me', used: 50000, isYou: true, allowed: allowed)],
          )));
      await tester.ensureVisible(find.byKey(const Key('plan-tokens')));
      await tester.pumpAndSettle();
    }

    await pumpWith(200000);
    expect(find.text('Your own limit is 200,000.'), findsOneWidget);
    expect(find.text('50,000 of 200,000'), findsOneWidget);
    await pumpWith(500000);
    expect(find.byKey(const Key('plan-tokens-own-limit')), findsNothing);
    await pumpWith(null);
    expect(find.byKey(const Key('plan-tokens-own-limit')), findsNothing);
  });

  testWidgets('a failure shows at once, says the app is trying again, and can be retried', (tester) async {
    var refused = true;
    await pumpPlan(tester, setup: (f) => f.listFailure = () => refused ? apiError(503, 'unavailable', 'down') : null);
    // `pumpAndSettle` ends as soon as nothing moves: a spinner would have kept it going for all the
    // tries, and the line below would be gone.
    expect(find.byType(CircularProgressIndicator), findsNothing);
    expect(find.textContaining('Trying again by itself'), findsOneWidget);
    refused = false;
    await tester.pump(const Duration(seconds: 1));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('plan-usage')), findsOneWidget);
  });

  testWidgets('a member sees only their own line', (tester) async {
    await pumpPlan(tester, teamActive: true, role: 'member', setup: (f) => f.usage = withTokens(const PlanTokens(
          perUserAllowed: 3000000,
          allMembers: false,
          members: [MemberTokens(userId: 'me', used: 10, isYou: true)],
        )));
    await tester.ensureVisible(find.byKey(const Key('plan-tokens')));
    await tester.pumpAndSettle();
    expect(find.text('10 of 3,000,000'), findsOneWidget);
    expect(find.text('Owners and admins see every member\'s usage.'), findsOneWidget);
  });

  testWidgets('a plan without a token limit says so and still shows use', (tester) async {
    await pumpPlan(tester, teamActive: true, setup: (f) => f.usage = withTokens(const PlanTokens(
          perUserAllowed: 0,
          allMembers: true,
          members: [MemberTokens(userId: 'me', used: 42, isYou: true)],
        )));
    await tester.ensureVisible(find.byKey(const Key('plan-tokens')));
    await tester.pumpAndSettle();
    expect(find.text('This plan sets no token limit.'), findsOneWidget);
    expect(find.text('42 used'), findsOneWidget);
    expect(find.descendant(of: find.byKey(const Key('plan-tokens')), matching: find.byType(LinearProgressIndicator)),
        findsNothing);
  });

  testWidgets('an older server that reports no tokens shows no tokens card', (tester) async {
    await pumpPlan(tester, setup: (f) => f.usage = withTokens(null));
    expect(find.byKey(const Key('plan-tokens')), findsNothing);
  });

  testWidgets('one person alone sees no list of members', (tester) async {
    await pumpPlan(tester, setup: (f) => f.usage = withTokens(const PlanTokens(
          perUserAllowed: 3000000,
          allMembers: true,
          members: [MemberTokens(userId: 'me', used: 42, isYou: true)],
        )));
    expect(find.byKey(const Key('plan-tokens')), findsNothing);
  });

  group('the comparison', () {
    Finder inTable(String text) =>
        find.descendant(of: find.byKey(const Key('plan-comparison')), matching: find.text(text));

    testWidgets('shows the three plans and what each allows, also in a store build', (tester) async {
      await pumpPlan(tester, web: false);
      await tester.ensureVisible(find.byKey(const Key('plan-comparison')));
      for (final text in ['Free', 'Pro', 'Team', 'Messages a day', '25', '150', 'No limit', 'Cloud code', 'Shared chats']) {
        expect(inTable(text), findsOneWidget, reason: text);
      }
      // Cloud code in two plans, shared chats in one; no price anywhere in it (store rules).
      expect(find.descendant(of: find.byKey(const Key('plan-comparison')), matching: find.byIcon(Icons.check)),
          findsNWidgets(3));
      expect(find.descendant(of: find.byKey(const Key('plan-comparison')), matching: find.textContaining('EGP')),
          findsNothing);
      expect(find.byKey(const Key('plan-billing-off')), findsNothing);
    });

    testWidgets('an older server that says less shows only what it said', (tester) async {
      await pumpPlan(tester, setup: (f) => f.planOffers = const [
            PlanOffer(id: 'free', pricePiastres: null, workspaceKinds: ['personal']),
            PlanOffer(id: 'pro', pricePiastres: 17100, workspaceKinds: ['personal']),
          ]);
      expect(inTable('Shared chats'), findsOneWidget);
      expect(inTable('Messages a day'), findsNothing);
      expect(inTable('Cloud code'), findsNothing);
    });

    test('an offer reads what the plan allows', () {
      final offer = PlanOffer.fromJson(
          {'id': 'pro', 'messages_per_day': 150, 'messages_per_month': 4500, 'cloud_sessions': true});
      expect((offer.messagesPerDay, offer.messagesPerMonth, offer.cloudSessions), (150, 4500, true));
      final older = PlanOffer.fromJson({'id': 'pro'});
      expect((older.messagesPerDay, older.messagesPerMonth, older.cloudSessions), (null, null, null));
    });
  });

  test('PlanUsage reads the tokens block', () {
    final usage = PlanUsage.fromJson({
      'plan': 'team', 'seats': 2, 'messages_used': 0, 'messages_allowed': 3000, 'storage_used': 0,
      'storage_allowed': 1, 'engineer': true,
      'tokens': {
        'per_user_allowed': 3000000, 'scope': 'all_members',
        'members': [
          {'user_id': 'a', 'email': 'a@x', 'role': 'owner', 'used': 7, 'you': true},
          {'user_id': 'b', 'email': 'b@x', 'role': 'member', 'used': 9, 'you': false},
        ],
      },
    });
    expect(usage.tokens!.limited, isTrue);
    expect(usage.tokens!.allMembers, isTrue);
    expect(usage.tokens!.members.map((m) => m.used), [7, 9]);
    expect(usage.tokens!.members.first.isYou, isTrue);
  });

  testWidgets('an owner on the web checks out and sees the Fawry reference', (tester) async {
    await pumpPlan(tester);
    await tester.tap(find.byKey(const Key('plan-buy-pro')));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('checkout:pro:1'));
    expect(find.text('Reference number: 912345678'), findsOneWidget);
    expect(find.text('Amount: EGP 150.00'), findsOneWidget);
  });

  const paymobLink = 'https://accept.paymob.com/unifiedcheckout/?publicKey=egy_pk_test_x&clientSecret=egy_csk_test_1';

  testWidgets('with Paymob, checkout opens the hosted payment page', (tester) async {
    final opened = <Uri>[];
    await pumpScreen(
      tester,
      const PlanPage(),
      overrides: [
        canCheckoutHereProvider.overrideWithValue(true),
        paymentPageLauncherProvider.overrideWithValue((uri) async {
          opened.add(uri);
          return true;
        }),
      ],
      setup: (f) {
        f.workspaces = [WorkspaceSummaryCopy.personalAs('owner'), team()];
        f.checkoutAnswer = Checkout(paymentId: 'p1', amountPiastres: 15000, checkoutUrl: paymobLink,
            provider: 'paymob', expiresAt: DateTime.utc(2026, 12, 14),
            pricing: const PriceBreakdown(listNetPiastres: 13158, discountPercent: 0, netPiastres: 13158,
                vatRateBp: 1400, vatPiastres: 1842, grossPiastres: 15000));
      },
    );
    await tester.tap(find.byKey(const Key('plan-buy-pro')));
    await tester.pumpAndSettle();
    expect(find.text('Pay by card or wallet'), findsOneWidget);
    expect(find.text('Amount: EGP 150.00'), findsOneWidget);
    expect(find.byKey(const Key('checkout-reference')), findsNothing, reason: 'no Fawry reference to show');
    expect(find.text('One month: EGP 150.00'), findsOneWidget, reason: 'the price breakdown shows here too');
    expect(find.text('Includes VAT (14%): EGP 18.42'), findsOneWidget);
    await tester.tap(find.byKey(const Key('checkout-open-page')));
    await tester.pumpAndSettle();
    expect(opened, [Uri.parse(paymobLink)]);
  });

  testWidgets('a payment page that will not open says so', (tester) async {
    await pumpScreen(
      tester,
      const PlanPage(),
      overrides: [
        canCheckoutHereProvider.overrideWithValue(true),
        paymentPageLauncherProvider.overrideWithValue((uri) async => false),
      ],
      setup: (f) {
        f.workspaces = [WorkspaceSummaryCopy.personalAs('owner'), team()];
        f.checkoutAnswer = const Checkout(paymentId: 'p1', amountPiastres: 15000, checkoutUrl: paymobLink, provider: 'paymob');
      },
    );
    await tester.tap(find.byKey(const Key('plan-buy-pro')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('checkout-open-page')));
    await tester.pumpAndSettle();
    expect(find.text('The payment page could not be opened. Check your browser and try again.'), findsOneWidget);
  });

  testWidgets('an unfinished Paymob payment can be continued from the plan page', (tester) async {
    final opened = <Uri>[];
    await pumpScreen(
      tester,
      const PlanPage(),
      overrides: [
        canCheckoutHereProvider.overrideWithValue(true),
        paymentPageLauncherProvider.overrideWithValue((uri) async {
          opened.add(uri);
          return true;
        }),
      ],
      setup: (f) {
        f.workspaces = [WorkspaceSummaryCopy.personalAs('owner'), team()];
        f.billingStatus = BillingStatus(payments: [
          PaymentView(id: 'p1', plan: 'pro', amountPiastres: 15000, status: 'pending', checkoutUrl: paymobLink,
              expiresAt: DateTime.now().toUtc().add(const Duration(days: 2))),
        ]);
      },
    );
    expect(find.text('A payment of EGP 150.00 is waiting to be completed.'), findsOneWidget);
    await tester.tap(find.byKey(const Key('plan-continue-payment')));
    await tester.pumpAndSettle();
    expect(opened, [Uri.parse(paymobLink)]);
  });

  test('Checkout reads a Paymob link and refuses anything but https', () {
    final paymob = Checkout.fromJson({'payment_id': 'p1', 'amount_piastres': 15000, 'provider': 'paymob',
        'reference_number': null, 'checkout_url': paymobLink});
    expect((paymob.provider, paymob.checkoutUrl, paymob.referenceNumber), ('paymob', paymobLink, null));
    final fawry = Checkout.fromJson({'payment_id': 'p1', 'amount_piastres': 15000, 'reference_number': '9123'});
    expect((fawry.provider, fawry.checkoutUrl), ('fawry', null), reason: 'an older server sends no provider');
    for (final bad in ['javascript:alert(1)', 'http://accept.paymob.com/x', 'not a url', '']) {
      expect(Checkout.fromJson({'payment_id': 'p', 'amount_piastres': 1, 'checkout_url': bad}).checkoutUrl, isNull);
    }
    expect(PaymentView.fromJson({'id': 'p', 'plan': 'pro', 'amount_piastres': 1, 'status': 'pending',
        'checkout_url': paymobLink}).checkoutUrl, paymobLink);
  });

  testWidgets('a team owner buys seats', (tester) async {
    await pumpPlan(tester, teamActive: true);
    await tester.ensureVisible(find.byKey(const Key('plan-buy-team')));
    await tester.enterText(find.byKey(const Key('plan-seats')), '4');
    await tester.tap(find.byKey(const Key('plan-buy-team')));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('checkout:team:4'));
  });

  testWidgets('the store builds show no purchase and no link out', (tester) async {
    await pumpPlan(tester, web: false);
    expect(find.byKey(const Key('plan-mobile')), findsOneWidget);
    expect(anyBuyButton, findsNothing);
  });

  testWidgets('a member cannot upgrade', (tester) async {
    await pumpPlan(tester, teamActive: true, role: 'member');
    expect(find.byKey(const Key('plan-owner-only')), findsOneWidget);
    expect(anyBuyButton, findsNothing);
  });

  testWidgets('billing off keeps the usage and hides the upgrade', (tester) async {
    await pumpPlan(tester, setup: (f) => f.billingFailure = apiError(503, 'billing_unavailable', 'billing is not enabled'));
    expect(find.byKey(const Key('plan-usage')), findsOneWidget);
    expect(find.byKey(const Key('plan-billing-off')), findsOneWidget);
    expect(anyBuyButton, findsNothing);
  });

  testWidgets('receipts list paid payments', (tester) async {
    await pumpPlan(tester, setup: (f) => f.billingStatus = BillingStatus(
          subscription: SubscriptionView(plan: 'pro', seats: 1, status: 'active', periodEnd: DateTime.utc(2026, 12, 18)),
          payments: [PaymentView(id: 'p1', plan: 'pro', amountPiastres: 15000, status: 'paid', paidAt: DateTime.utc(2026, 11, 18))],
        ));
    expect(find.text('EGP 150.00'), findsOneWidget);
    expect(find.byKey(const Key('plan-cancel')), findsOneWidget);
  });

  // F55: the plan and the subscription status were the server's slugs ("free", "past_due"),
  // in English words inside the Arabic UI too.
  testWidgets('plan and subscription status are named in the UI language', (tester) async {
    await pumpPlan(
      tester,
      locale: const Locale('ar'),
      setup: (f) => f
        ..usage = PlanUsage(plan: 'free', seats: 1, messagesUsed: 1, messagesAllowed: 50, storageUsed: 0,
            storageAllowed: 1024, engineer: false)
        ..billingStatus = BillingStatus(
          subscription: SubscriptionView(plan: 'pro', seats: 1, status: 'past_due', periodEnd: DateTime.utc(2026, 12, 18)),
          payments: const [],
        ),
    );
    expect(find.descendant(of: find.byKey(const Key('plan-usage')), matching: find.text('المجانية')), findsOneWidget);
    expect(find.text('الاشتراك: الدفع متأخر'), findsOneWidget);
    expect(find.textContaining('past_due'), findsNothing);
    expect(find.textContaining('free'), findsNothing);
  });

  testWidgets('an English subscription status reads as words', (tester) async {
    await pumpPlan(tester, setup: (f) => f.billingStatus = BillingStatus(
          subscription: SubscriptionView(plan: 'pro', seats: 1, status: 'grace', periodEnd: DateTime.utc(2026, 12, 18)),
          payments: const [],
        ));
    expect(find.text('Subscription: In grace period'), findsOneWidget);
  });

  testWidgets('seats that are not a whole number are refused, not bought as one', (tester) async {
    await pumpPlan(tester, teamActive: true);
    for (final typed in ['abc', '0', '2.5']) {
      await tester.ensureVisible(find.byKey(const Key('plan-buy-team')));
      await tester.enterText(find.byKey(const Key('plan-seats')), typed);
      await tester.tap(find.byKey(const Key('plan-buy-team')));
      await tester.pumpAndSettle();
      expect(find.text('Enter a whole number of seats, 1 or more.'), findsOneWidget, reason: typed);
    }
    expect(fake.calls.where((c) => c.startsWith('checkout')), isEmpty);

    await tester.enterText(find.byKey(const Key('plan-seats')), '3');
    await tester.tap(find.byKey(const Key('plan-buy-team')));
    await tester.pumpAndSettle();
    expect(fake.calls, contains('checkout:team:3'));
    expect(find.text('Enter a whole number of seats, 1 or more.'), findsNothing);
  });

  test('a 402 plan_limit becomes a plan-limit row, not a connection error', () {
    final text = chatPlanLimitText(apiError(402, 'plan_limit', "this month's messages are used",
        {'limit': 'messages', 'plan': 'free', 'used': 50, 'allowed': 50}));
    expect(isChatPlanLimitText(text), isTrue);
    expect(isChatConnectionErrorText(text), isFalse);
  });

  testWidgets('the plan-limit card offers See plans', (tester) async {
    await pumpScreen(tester, const Scaffold(body: PlanLimitCard(text: "You've used this month's messages.")),
        routes: [GoRoute(path: '/plan', builder: (_, _) => const Scaffold(body: Text('PLAN PAGE')))]);
    await tester.tap(find.text('See plans'));
    await tester.pumpAndSettle();
    expect(find.text('PLAN PAGE'), findsOneWidget);
  });
}
