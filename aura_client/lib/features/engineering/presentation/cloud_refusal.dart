/// Words for each reason the server refuses a cloud session (ADR-072 decision 2), so the person is
/// told what to do instead of seeing an error or a dead button (UX-002).
library;

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The sentence for refusal [code] (one of `kCloudRefusalCodes`). Any other code, or none, reads
/// as a generic "not available right now": a code this app does not know is still not an error.
String cloudRefusalText(AppLocalizations l10n, String? code) => switch (code) {
      'engineer_not_entitled' => l10n.engineerCloudReasonNotEntitled,
      'cloud_unavailable' => l10n.engineerCloudReasonUnavailable,
      'cloud_not_in_plan' => l10n.engineerCloudReasonPlan,
      'github_not_connected' => l10n.engineerCloudReasonGithub,
      'cloud_consent_required' => l10n.engineerCloudReasonConsent,
      'sandbox_hours_exhausted' => l10n.engineerCloudReasonHours,
      'sandbox_capacity' => l10n.engineerCloudReasonCapacity,
      _ => l10n.engineerCloudReasonOther,
    };

/// The sentence for a failed cloud call: the refusal's words when the server answered with one of
/// the codes, else null (the caller shows its own "could not" line).
String? cloudRefusalTextFor(AppLocalizations l10n, Object error) {
  if (error is! AuraApiError) return null;
  return switch (error.error) {
    'engineer_not_entitled' ||
    'cloud_unavailable' ||
    'cloud_not_in_plan' ||
    'github_not_connected' ||
    'cloud_consent_required' ||
    'sandbox_hours_exhausted' ||
    'sandbox_capacity' =>
      cloudRefusalText(l10n, error.error),
    _ => null,
  };
}
