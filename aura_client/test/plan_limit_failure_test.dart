/// SaaS P1-C: a plan refusal (HTTP 402, `plan_limit`) reads as what the plan allows and how to get
/// more -- never as a generic error, and never offering a retry that will be refused again.
library;

import 'dart:convert';

import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:flutter_test/flutter_test.dart';

AuraFailure _refusal(Map<String, dynamic> details) => AuraFailure.from(AuraApiError.fromResponse(
      statusCode: 402,
      body: jsonEncode({
        'error': 'plan_limit',
        'message': 'limit reached',
        'retryable': false,
        'details': details,
      }),
    ));

void main() {
  test('messages: says they are used up, when they come back, and that upgrading raises it', () {
    final failure = _refusal({
      'limit': 'messages', 'plan': 'free', 'used': 50, 'allowed': 50,
      'resets_at': '2026-12-01T00:00:00+00:00',
    });
    expect(failure.kind, AuraFailureKind.planLimit);
    expect(failure.title, "You've used this month's messages");
    expect(failure.message, contains('December 1'));
    expect(failure.message, contains('Upgrade'));
    expect(failure.canRetry, isFalse);
  });

  test('an hour that is used up says more come back at its refill time and the day still has some', () {
    final failure = _refusal({
      'limit': 'messages', 'plan': 'free', 'used': 4, 'allowed': 4, 'window': 'hour',
      'resets_at': DateTime(2026, 12, 20, 15).toUtc().toIso8601String(),
    });
    expect(failure.title, "You've used this hour's messages");
    expect(failure.message, contains('3:00'));
    expect(failure.message, contains("rest of today's messages"));
    expect(failure.canRetry, isFalse);
  });

  test('a used-up day and a used-up hour of tokens each say which', () {
    final day = _refusal({
      'limit': 'messages', 'plan': 'free', 'used': 10, 'allowed': 10, 'window': 'day',
      'resets_at': DateTime(2026, 12, 21, 2).toUtc().toIso8601String(),
    });
    expect(day.title, "You've used today's 10 messages");
    expect(day.message, contains('2:00'));
    expect(day.message, contains('still read your chats'));
    expect(day.message, isNot(contains('gives')), reason: 'an older server names no next plan');
    final tokens = _refusal({
      'limit': 'tokens', 'plan': 'free', 'used': 16000, 'allowed': 16000, 'window': 'hour',
      'resets_at': DateTime(2026, 12, 20, 15).toUtc().toIso8601String(),
    });
    expect(tokens.title, "You've used this hour's tokens");
  });

  test('a used-up day says what the next plan gives when the server names it', () {
    final day = _refusal({
      'limit': 'messages', 'plan': 'free', 'used': 25, 'allowed': 25, 'window': 'day',
      'resets_at': DateTime(2026, 12, 21).toUtc().toIso8601String(),
      'upgrade': {'plan': 'pro', 'messages_per_day': 150},
    });
    expect(day.title, "You've used today's 25 messages");
    expect(day.message, endsWith('Pro gives 150 messages a day.'));
  });

  test('used-up coding tokens say chat goes on', () {
    final failure = _refusal({
      'limit': 'tokens', 'scope': 'coding', 'plan': 'free', 'used': 100000, 'allowed': 100000, 'window': 'month',
      'resets_at': DateTime(2027, 1, 1).toUtc().toIso8601String(),
    });
    expect(failure.title, "You've used this month's coding allowance");
    expect(failure.message, 'Coding work starts again on January 1. You can keep chatting.');
  });

  test('made files, images and videos say they are used up, not that the plan has none', () {
    final next = DateTime(2027, 1, 1).toUtc().toIso8601String();
    AuraFailure made(String kind, int allowed) => _refusal(
        {'limit': kind, 'plan': 'free', 'used': allowed, 'allowed': allowed, 'resets_at': allowed == 0 ? null : next});
    expect(made('files', 20).title, "You've made this month's 20 files");
    expect(made('images', 10).title, "You've made this month's 10 images");
    expect(made('images', 10).message, contains('January 1'));
    expect(made('videos', 1).title, "You've made this month's 1 video");
    expect(made('videos', 0).title, "This isn't included in your plan");
  });

  test('a month window, or none from an older server, keeps the monthly wording', () {
    final failure = _refusal({
      'limit': 'tokens', 'plan': 'free', 'used': 1, 'allowed': 1, 'window': 'month',
      'resets_at': '2027-01-01T00:00:00+00:00',
    });
    expect(failure.title, "You've used this month's tokens");
  });

  test('engineer: names the plans that include it', () {
    final failure = _refusal({'limit': 'engineer', 'plan': 'free', 'used': 0, 'allowed': 0, 'resets_at': null});
    expect(failure.title, 'The Engineer agent is on Pro and Team plans');
    expect(failure.canRetry, isFalse);
  });

  test('storage: says storage is full and how to free it', () {
    final failure = _refusal({'limit': 'storage', 'plan': 'free', 'used': 100, 'allowed': 100, 'resets_at': null});
    expect(failure.title, 'Knowledge storage is full');
    expect(failure.message, contains('Delete'));
  });

  test('seats: says the team is full', () {
    final failure = _refusal({'limit': 'seats', 'plan': 'team', 'used': 5, 'allowed': 5, 'resets_at': null});
    expect(failure.title, 'This team has no free seats');
  });

  test('a bare 402 without our envelope still reads as a plan limit', () {
    final failure = AuraFailure.from(AuraApiError.fromResponse(statusCode: 402, body: 'Payment Required'));
    expect(failure.kind, AuraFailureKind.planLimit);
    expect(failure.canRetry, isFalse);
  });
}
