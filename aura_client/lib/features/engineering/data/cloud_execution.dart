/// The `execution` availability block of `GET /api/v3/agents` (ADR-072 decision 7), kept apart
/// from the clients so the agent list can read it without importing them.
library;

/// The refusal codes of a cloud session, each its own code so the app explains it in words
/// (`CLOUD_REFUSAL_CODES` in `aura_core/domain/errors.py`).
const kCloudRefusalCodes = {
  'engineer_not_entitled',
  'cloud_unavailable',
  'cloud_not_in_plan',
  'github_not_connected',
  'cloud_consent_required',
  'sandbox_hours_exhausted',
  'sandbox_capacity',
};

/// What the new-session sheet may offer, from `GET /agents` `execution` (ADR-072 decision 7).
class CloudExecution {
  const CloudExecution({
    required this.known,
    required this.cloudAvailable,
    this.reason,
    this.customer = false,
    this.consentRequired,
    this.githubConnected,
    this.hoursLeft,
  });

  /// An older server (no `execution` block), or the list has not loaded: cloud stays greyed, the
  /// way it was before this existed.
  static const unknown = CloudExecution(known: false, cloudAvailable: false);

  factory CloudExecution.fromJson(Object? json) {
    if (json is! Map) return unknown;
    final hours = json['hours_left'];
    return CloudExecution(
      known: true,
      cloudAvailable: json['cloud_available'] == true,
      reason: json['reason'] is String ? json['reason'] as String : null,
      customer: json['customer'] == true,
      consentRequired: json['consent_required'] is bool ? json['consent_required'] as bool : null,
      githubConnected: json['github_connected'] is bool ? json['github_connected'] as bool : null,
      hoursLeft: hours is num ? hours.toDouble() : null,
    );
  }

  /// False when the server did not say (an older one, or still loading).
  final bool known;
  final bool cloudAvailable;

  /// The refusal code the server would answer with; null when cloud is available.
  final String? reason;
  final bool customer;
  final bool? consentRequired;
  final bool? githubConnected;
  final double? hoursLeft;
}
