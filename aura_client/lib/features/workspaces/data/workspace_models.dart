// What the workspace, plan, billing and sharing routes answer (SaaS P1-F2). Parsing only.

import 'package:flutter/foundation.dart';

DateTime? _time(Object? value) => value is String && value.isNotEmpty ? DateTime.tryParse(value) : null;

int _int(Object? value) => value is num ? value.toInt() : int.tryParse('$value') ?? 0;

/// `EGP 150.00` from integer piastres.
String formatEgp(int piastres) {
  final pounds = piastres ~/ 100;
  final rest = (piastres % 100).toString().padLeft(2, '0');
  return 'EGP $pounds.$rest';
}

@immutable
class Member {
  const Member({required this.userId, required this.role, this.email, this.joinedAt});
  final String userId;
  final String role;
  final String? email;
  final DateTime? joinedAt;

  factory Member.fromJson(Map<String, dynamic> json) => Member(
        userId: '${json['user_id']}',
        role: '${json['role']}',
        email: json['email'] is String ? json['email'] as String : null,
        joinedAt: _time(json['joined_at']),
      );
}

@immutable
class InviteSummary {
  const InviteSummary({required this.inviteId, required this.email, required this.role, this.expiresAt});
  final String inviteId;
  final String email;
  final String role;
  final DateTime? expiresAt;

  factory InviteSummary.fromJson(Map<String, dynamic> json) => InviteSummary(
        inviteId: '${json['invite_id']}',
        email: '${json['email']}',
        role: '${json['role']}',
        expiresAt: _time(json['expires_at']),
      );
}

/// The token is present only when the server did not email it (email off).
@immutable
class CreatedInvite {
  const CreatedInvite({required this.invite, this.token});
  final InviteSummary invite;
  final String? token;
}

@immutable
class PlanUsage {
  const PlanUsage({
    required this.plan,
    required this.seats,
    required this.messagesUsed,
    required this.messagesAllowed,
    required this.storageUsed,
    required this.storageAllowed,
    required this.engineer,
    this.resetsAt,
    this.seatLimit,
    this.tokens,
    this.overLimits = const {},
    this.uploadsPaused,
  });

  /// How far the stored files are over the plan (2026-12-28). Chat goes on and only uploads are
  /// refused, so this is not in [overLimits]. Null while they fit, or from an older server.
  final LimitExcess? uploadsPaused;

  /// The plan's standing limits this workspace is over right now (D-BILL-5), by `seats` (or, from
  /// a server before 2026-12-28, `storage`). While any is set the workspace is read-only. Empty from a server too old to report it.
  final Map<String, LimitExcess> overLimits;

  /// Each member's tokens this month against the plan's per-member allowance. Null from a server
  /// too old to report it.
  final PlanTokens? tokens;

  final String plan;
  final int seats;
  final int messagesUsed;
  final int messagesAllowed;
  final int storageUsed;
  final int storageAllowed;
  final bool engineer;
  final DateTime? resetsAt;
  final int? seatLimit;

  factory PlanUsage.fromJson(Map<String, dynamic> json) => PlanUsage(
        plan: '${json['plan']}',
        seats: _int(json['seats']),
        messagesUsed: _int(json['messages_used']),
        messagesAllowed: _int(json['messages_allowed']),
        storageUsed: _int(json['storage_used']),
        storageAllowed: _int(json['storage_allowed']),
        engineer: json['engineer'] == true,
        resetsAt: _time(json['resets_at']),
        seatLimit: json['seat_limit'] == null ? null : _int(json['seat_limit']),
        tokens: json['tokens'] is Map ? PlanTokens.fromJson((json['tokens'] as Map).cast<String, dynamic>()) : null,
        uploadsPaused: switch (json['uploads_paused']) {
          final Map paused => LimitExcess(used: _int(paused['used']), allowed: _int(paused['allowed'])),
          _ => null,
        },
        overLimits: {
          if (json['over_limits'] is Map)
            for (final entry in (json['over_limits'] as Map).entries)
              if (entry.value is Map)
                '${entry.key}': LimitExcess(
                  used: _int((entry.value as Map)['used']),
                  allowed: _int((entry.value as Map)['allowed']),
                ),
        },
      );
}

/// How far over one limit a workspace is: members or bytes.
@immutable
class LimitExcess {
  const LimitExcess({required this.used, required this.allowed});
  final int used;
  final int allowed;
  int get over => used > allowed ? used - allowed : 0;
}

/// One plan from `GET /api/v3/plans` (FR-040).
@immutable
class PlanOffer {
  const PlanOffer({
    required this.id,
    this.pricePiastres,
    this.pricePerSeat = false,
    this.salePercent,
    this.minSeats = 1,
    this.maxSeats,
    this.workspaceKinds = const [],
    this.messagesPerDay,
    this.messagesPerMonth,
    this.cloudSessions,
  });

  final String id;

  /// What the plan allows, for the comparison. 0: no limit of that kind. Null from an older server.
  final int? messagesPerDay;
  final int? messagesPerMonth;

  /// Whether the plan includes code sessions in the cloud. Null from an older server.
  final bool? cloudSessions;

  /// VAT-inclusive, per seat when [pricePerSeat]. Null while billing is off or the plan is not sold.
  final int? pricePiastres;
  final bool pricePerSeat;

  /// A running sale. It lowers web and desktop (Fawry) payments only: a store build must never show
  /// it (D-BILL-24, E-6).
  final int? salePercent;
  final int minSeats;
  final int? maxSeats;

  /// `personal`, `team`: the workspaces this plan can be bought for.
  final List<String> workspaceKinds;

  bool get forSale => pricePiastres != null && pricePiastres! > 0;

  factory PlanOffer.fromJson(Map<String, dynamic> json) => PlanOffer(
        id: '${json['id']}',
        pricePiastres: json['price_piastres'] == null ? null : _int(json['price_piastres']),
        pricePerSeat: json['price_per_seat'] == true,
        salePercent: json['sale_percent'] == null ? null : _int(json['sale_percent']),
        minSeats: json['min_seats'] == null ? 1 : _int(json['min_seats']),
        maxSeats: json['max_seats'] == null ? null : _int(json['max_seats']),
        workspaceKinds: [
          for (final k in json['workspace_kinds'] is List ? json['workspace_kinds'] as List : const []) '$k',
        ],
        messagesPerDay: json['messages_per_day'] == null ? null : _int(json['messages_per_day']),
        messagesPerMonth: json['messages_per_month'] == null ? null : _int(json['messages_per_month']),
        cloudSessions: json['cloud_sessions'] is bool ? json['cloud_sessions'] as bool : null,
      );
}

/// `tokens` on `GET /workspaces/{id}/plan`: the plan's monthly tokens per member, and what each
/// member used. Owners and admins get every member ([allMembers]); anyone else only themself.
@immutable
class PlanTokens {
  const PlanTokens({required this.perUserAllowed, required this.allMembers, required this.members});

  /// 0: the plan sets no token limit.
  final int perUserAllowed;
  final bool allMembers;
  final List<MemberTokens> members;

  bool get limited => perUserAllowed > 0;

  factory PlanTokens.fromJson(Map<String, dynamic> json) => PlanTokens(
        perUserAllowed: _int(json['per_user_allowed']),
        allMembers: json['scope'] == 'all_members',
        members: [
          for (final m in json['members'] is List ? json['members'] as List : const [])
            if (m is Map) MemberTokens.fromJson(m.cast<String, dynamic>()),
        ],
      );
}

@immutable
class MemberTokens {
  const MemberTokens({required this.userId, required this.used, this.email, this.role, this.isYou = false, this.allowed});

  final String userId;
  final String? email;
  final String? role;
  final int used;
  final bool isYou;

  /// This member's own monthly tokens: a SuperAdmin may have set them apart from the plan's.
  /// Null from a server that does not report it; 0 means no limit.
  final int? allowed;

  factory MemberTokens.fromJson(Map<String, dynamic> json) => MemberTokens(
        userId: '${json['user_id']}',
        email: json['email'] as String?,
        role: json['role'] as String?,
        used: _int(json['used']),
        isYou: json['you'] == true,
        allowed: json['allowed'] == null ? null : _int(json['allowed']),
      );
}

@immutable
class SubscriptionView {
  const SubscriptionView({required this.plan, required this.seats, required this.status, this.periodEnd, this.graceUntil,
      this.provider = 'fawry'});
  final String plan;

  /// Who bills it: `fawry`, `paymob`, `apple`, `google` or `manual`. Only the store can cancel its own.
  final String provider;
  final int seats;

  /// `active`, `past_due`, `grace`, `canceled`, `expired` or `pending`.
  final String status;
  final DateTime? periodEnd;
  final DateTime? graceUntil;

  factory SubscriptionView.fromJson(Map<String, dynamic> json) => SubscriptionView(
        plan: '${json['plan']}',
        seats: _int(json['seats']),
        status: '${json['status']}',
        periodEnd: _time(json['period_end']),
        graceUntil: _time(json['grace_until']),
        provider: json['provider'] is String ? json['provider'] as String : 'fawry',
      );

  /// Still billing or still giving access: a new purchase would charge twice.
  bool get live => const {'active', 'past_due', 'grace', 'canceled'}.contains(status);
  bool get fromStore => provider == 'apple' || provider == 'google';
}

@immutable
class PaymentView {
  const PaymentView({
    required this.id,
    required this.plan,
    required this.amountPiastres,
    required this.status,
    this.referenceNumber,
    this.checkoutUrl,
    this.createdAt,
    this.expiresAt,
    this.paidAt,
  });
  final String id;
  final String plan;
  final int amountPiastres;
  final String status;
  final String? referenceNumber;

  /// Paymob's hosted checkout, while the payment can still be completed there.
  final String? checkoutUrl;
  final DateTime? createdAt;
  final DateTime? expiresAt;
  final DateTime? paidAt;

  factory PaymentView.fromJson(Map<String, dynamic> json) => PaymentView(
        id: '${json['id']}',
        plan: '${json['plan']}',
        amountPiastres: _int(json['amount_piastres']),
        status: '${json['status']}',
        referenceNumber: json['reference_number'] as String?,
        checkoutUrl: _httpsUrl(json['checkout_url']),
        createdAt: _time(json['created_at']),
        expiresAt: _time(json['expires_at']),
        paidAt: _time(json['paid_at']),
      );
}

@immutable
class BillingStatus {
  const BillingStatus({this.subscription, this.payments = const [], this.storeProducts = const {}});
  final SubscriptionView? subscription;
  final List<PaymentView> payments;

  /// The store products that sell Pro, by store (`apple`, `google`), from `AURA_STORE_PRODUCTS`.
  final Map<String, List<String>> storeProducts;

  factory BillingStatus.fromJson(Map<String, dynamic> json) => BillingStatus(
        subscription: json['subscription'] is Map<String, dynamic>
            ? SubscriptionView.fromJson(json['subscription'] as Map<String, dynamic>)
            : null,
        payments: [
          for (final p in (json['payments'] as List<dynamic>? ?? const []))
            if (p is Map<String, dynamic>) PaymentView.fromJson(p),
        ],
        storeProducts: {
          if (json['store_products'] is Map<String, dynamic>)
            for (final entry in (json['store_products'] as Map<String, dynamic>).entries)
              if (entry.value is List) entry.key: [for (final id in entry.value as List) if (id is String) id],
        },
      );
}

/// What the delete confirmation must say (FR-030, D-BILL-3): an App Store / Google Play
/// subscription the store keeps charging after the team is gone, and which store cancels it.
@immutable
class DeletionCheck {
  const DeletionCheck({this.storeSubscriptionLive = false, this.store});
  final bool storeSubscriptionLive;

  /// `apple` or `google` while [storeSubscriptionLive].
  final String? store;

  factory DeletionCheck.fromJson(Map<String, dynamic> json) => DeletionCheck(
        storeSubscriptionLive: json['store_subscription_live'] == true,
        store: json['store'] as String?,
      );
}

@immutable
class Checkout {
  const Checkout({
    required this.paymentId,
    required this.amountPiastres,
    this.referenceNumber,
    this.checkoutUrl,
    this.provider = 'fawry',
    this.expiresAt,
    this.prorationPiastres = 0,
    this.pricing,
  });
  final String paymentId;

  /// What to pay: a month of the plan plus [prorationPiastres].
  final int amountPiastres;

  /// Fawry: the reference code to pay at an outlet, a wallet or myFawry.
  final String? referenceNumber;

  /// Paymob: the hosted checkout page to open, where the payer pays by card or wallet.
  final String? checkoutUrl;

  /// `fawry` or `paymob` (the server's `AURA_PAYMENT_PROVIDER`).
  final String provider;
  final DateTime? expiresAt;

  /// The rest of the current period at the higher price, owed now on an upgrade (F42). 0 otherwise.
  final int prorationPiastres;

  /// The month's price as charged: list, discount, VAT. Null from a server without editable prices.
  final PriceBreakdown? pricing;

  factory Checkout.fromJson(Map<String, dynamic> json) => Checkout(
        paymentId: '${json['payment_id']}',
        amountPiastres: _int(json['amount_piastres']),
        referenceNumber: json['reference_number'] as String?,
        checkoutUrl: _httpsUrl(json['checkout_url']),
        provider: (json['provider'] as String?) ?? 'fawry',
        expiresAt: _time(json['expires_at']),
        prorationPiastres: _int(json['proration_piastres']),
        pricing: json['pricing'] is Map ? PriceBreakdown.fromJson((json['pricing'] as Map).cast<String, dynamic>()) : null,
      );
}

/// A checkout's `pricing` snapshot (`domain/pricing.py` `PriceQuote.as_dict`).
@immutable
class PriceBreakdown {
  const PriceBreakdown({
    required this.listNetPiastres,
    required this.discountPercent,
    required this.netPiastres,
    required this.vatRateBp,
    required this.vatPiastres,
    required this.grossPiastres,
  });
  final int listNetPiastres;
  final int discountPercent;
  final int netPiastres;

  /// Basis points: 1400 is 14%.
  final int vatRateBp;
  final int vatPiastres;
  final int grossPiastres;

  factory PriceBreakdown.fromJson(Map<String, dynamic> json) => PriceBreakdown(
        listNetPiastres: _int(json['list_net_piastres']),
        discountPercent: _int(json['discount_percent']),
        netPiastres: _int(json['net_piastres']),
        vatRateBp: _int(json['vat_rate_bp']),
        vatPiastres: _int(json['vat_piastres']),
        grossPiastres: _int(json['gross_piastres']),
      );
}

/// Only an https link is ever opened: anything else from the server is dropped.
String? _httpsUrl(Object? value) {
  if (value is! String) return null;
  final uri = Uri.tryParse(value);
  return uri != null && uri.scheme == 'https' && uri.host.isNotEmpty ? value : null;
}

@immutable
class SharedChatSummary {
  const SharedChatSummary({required this.id, required this.title, required this.sharedBy, this.createdAt});
  final String id;
  final String title;
  final String sharedBy;
  final DateTime? createdAt;

  factory SharedChatSummary.fromJson(Map<String, dynamic> json) => SharedChatSummary(
        id: '${json['id']}',
        title: '${json['title']}',
        sharedBy: '${json['shared_by']}',
        createdAt: _time(json['created_at']),
      );
}

@immutable
class SharedChatMessage {
  const SharedChatMessage({required this.role, required this.text});
  final String role;
  final String text;
  Map<String, dynamic> toJson() => {'role': role, 'text': text};
}

@immutable
class SharedChat {
  const SharedChat({required this.summary, required this.messages});
  final SharedChatSummary summary;
  final List<SharedChatMessage> messages;

  factory SharedChat.fromJson(Map<String, dynamic> json) => SharedChat(
        summary: SharedChatSummary.fromJson(json),
        messages: [
          for (final m in (json['messages'] as List<dynamic>? ?? const []))
            if (m is Map<String, dynamic>) SharedChatMessage(role: '${m['role']}', text: '${m['text']}'),
        ],
      );
}
