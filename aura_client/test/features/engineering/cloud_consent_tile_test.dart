// Settings, Code: the way out of the cloud sessions notice that the notice itself promises.
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/cloud_sessions_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_consent_tile.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final AppLocalizations _en = lookupAppLocalizations(const Locale('en'));

class _Consent implements CloudConsentClient {
  _Consent({required this.agreed});

  bool agreed;
  Object? fetchError;
  Object? withdrawError;
  int withdrawals = 0;

  CloudConsent get _now =>
      CloudConsent(accepted: agreed, currentVersion: 'v', noticeKey: 'k', noticeIsPlaceholder: false);

  @override
  Future<CloudConsent> fetch() async => fetchError == null ? _now : throw fetchError!;

  @override
  Future<CloudConsent> accept(String noticeVersion) => throw UnimplementedError();

  @override
  Future<CloudConsent> withdraw() async {
    if (withdrawError != null) throw withdrawError!;
    withdrawals++;
    agreed = false;
    return _now;
  }
}

void main() {
  Future<void> pump(WidgetTester tester, _Consent consent) async {
    await tester.pumpWidget(ProviderScope(
      retry: (_, _) => null,
      overrides: [cloudConsentClientProvider.overrideWithValue(consent)],
      child: MaterialApp(
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          // As the two Settings pages do.
          body: Consumer(
            builder: (_, ref, _) =>
                Column(children: [if (ref.watch(cloudConsentGivenProvider)) const CloudConsentTile()]),
          ),
        ),
      ),
    ));
    await tester.pumpAndSettle();
  }

  final row = find.text(_en.engineerCloudConsentStatusOn);

  Future<void> withdraw(WidgetTester tester, {required String answer}) async {
    await tester.tap(find.byKey(const ValueKey('cloud-consent-withdraw')));
    await tester.pumpAndSettle();
    expect(find.text(_en.engineerCloudConsentWithdrawTitle), findsOneWidget);
    await tester.tap(find.descendant(of: find.byType(Dialog), matching: find.text(answer)));
    await tester.pumpAndSettle();
  }

  testWidgets('only someone who agreed has the row', (tester) async {
    await pump(tester, _Consent(agreed: false));
    expect(row, findsNothing);
    await tester.pumpWidget(const SizedBox());
    await pump(tester, _Consent(agreed: true)..fetchError = Exception('offline'));
    expect(row, findsNothing);
    await tester.pumpWidget(const SizedBox());
    await pump(tester, _Consent(agreed: true));
    expect(row, findsOneWidget);
  });

  testWidgets('withdrawing asks first; then the server has it and the row goes', (tester) async {
    final consent = _Consent(agreed: true);
    await pump(tester, consent);
    await withdraw(tester, answer: _en.cancel);
    expect(consent.withdrawals, 0);
    expect(row, findsOneWidget);

    await withdraw(tester, answer: _en.engineerConsentWithdraw);
    expect(consent.withdrawals, 1);
    expect(row, findsNothing);
    expect(find.text(_en.engineerCloudConsentWithdrawn), findsOneWidget);
  });

  testWidgets('a withdrawal the server did not take says so and keeps the row', (tester) async {
    await pump(tester, _Consent(agreed: true)..withdrawError = Exception('offline'));
    await withdraw(tester, answer: _en.engineerConsentWithdraw);
    expect(row, findsOneWidget);
    expect(find.text(_en.engineerCloudConsentWithdrawn), findsNothing);
    expect(find.textContaining(_en.engineerConsentWithdrawFailed('').trim()), findsOneWidget);
  });
}
