// MOB-9: the Gmail and GitHub automations said a failure with the exception's own text, GitHub's
// response body included. The reason is now the app's own words.

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/features/automations/data/automation_repository.dart';
import 'package:aura_client/features/automations/presentation/automation_errors.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('GitHub statuses get their own reasons, never the response body', () {
    expect(automationFailureReason(const GitHubApiError(401)), currentL10n.automationsErrorGithubToken);
    expect(automationFailureReason(const GitHubApiError(403)), currentL10n.automationsErrorGithubToken);
    expect(automationFailureReason(const GitHubApiError(404)), currentL10n.automationsErrorGithubNotFound);
    expect(automationFailureReason(const GitHubApiError(502)), currentL10n.automationsErrorTryAgain);
  });

  test("AURA's own refusals read as they do everywhere else", () {
    const error = AuraApiError(error: 'rate_limited', message: 'too many requests from 10.0.0.7', retryable: true);
    final reason = automationFailureReason(error);
    expect(reason, AuraFailure.from(error).message);
    expect(reason, isNot(contains('10.0.0.7')));
  });

  test('anything else is a plain "try again", not the exception text', () {
    final reason = automationFailureReason(Exception('ClientException: Failed host lookup: gmail.googleapis.com'));
    expect(reason, currentL10n.automationsErrorTryAgain);
    expect(reason, isNot(contains('Exception')));
  });

  test('the full message keeps the app wording around the reason', () {
    final shown = currentL10n.automationsGithubFetchFailed(automationFailureReason(const GitHubApiError(401)));
    expect(shown, contains(currentL10n.automationsErrorGithubToken));
    expect(shown, isNot(contains('401')));
  });
}
