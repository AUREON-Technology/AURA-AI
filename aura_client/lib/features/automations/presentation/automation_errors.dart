// MOB-9: the automations screens said "GitHub fetch failed: Exception: GitHub API returned error
// 401: {...}" -- the exception's own text, GitHub's response body included. A failure is now said
// in the app's own words; the exception itself goes only to the debug log.
import 'package:flutter/foundation.dart';

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/l10n/l10n.dart';

import '../data/automation_repository.dart' show GitHubApiError;

/// Why an automation step failed, in plain words in the language on screen: the `{error}` of
/// `automationsGmailFetchError`, `automationsGithubFetchFailed` and the analysis messages.
String automationFailureReason(Object error) {
  if (kDebugMode) debugPrint('[automations] $error');
  final l10n = currentL10n;
  if (error is GitHubApiError) {
    return switch (error.statusCode) {
      401 || 403 => l10n.automationsErrorGithubToken,
      404 => l10n.automationsErrorGithubNotFound,
      _ => l10n.automationsErrorTryAgain,
    };
  }
  // AURA's own server: the same wording every other screen gives that refusal.
  if (error is AuraApiError) return AuraFailure.from(error).message;
  return l10n.automationsErrorTryAgain;
}
