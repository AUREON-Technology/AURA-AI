// Phone spec 6.3 (WP-06, FR-002): each state is derived from data the server already returns and is
// said in words, in English and Arabic, inside 320 px.

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/engineering/data/engineer_session_notice.dart';
import 'package:aura_client/features/engineering/presentation/engineer_session_notice_bar.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

AppLocalizations _l(String code) => lookupAppLocalizations(Locale(code));

Future<void> _pump(WidgetTester tester, EngineerSessionNotice notice, String code, {VoidCallback? onAction}) async {
  tester.view
    ..physicalSize = const Size(320, 700)
    ..devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(MaterialApp(
    locale: Locale(code),
    supportedLocales: AppLocalizations.supportedLocales,
    localizationsDelegates: AppLocalizations.localizationsDelegates,
    theme: AuraThemeV2.light,
    home: Scaffold(body: Align(alignment: Alignment.bottomCenter, child: EngineerSessionNoticeBar(notice: notice, onAction: onAction))),
  ));
}

void main() {
  group('engineerSessionNoticeFrom', () {
    test('nothing to say when nothing is wrong', () {
      expect(engineerSessionNoticeFrom(onComputer: true, hasPairedComputer: true, computerOnline: true), isNull);
    });
    test('not paired: none paired and none online; a connected computer is paired enough', () {
      expect(engineerSessionNoticeFrom(onComputer: true, hasPairedComputer: false, computerOnline: false),
          EngineerSessionNotice.notPaired);
      expect(engineerSessionNoticeFrom(onComputer: true, hasPairedComputer: false, computerOnline: true), isNull);
      expect(engineerSessionNoticeFrom(onComputer: false, hasPairedComputer: false, computerOnline: false), isNull);
      expect(engineerSessionNoticeFrom(onComputer: true, hasPairedComputer: null, computerOnline: false), isNull,
          reason: 'unknown is never "not paired"');
    });
    test('remote session ended: an idle link on a computer that is not online', () {
      expect(engineerSessionNoticeFrom(onComputer: true, hasPairedComputer: true, computerOnline: false, linkIdle: true),
          EngineerSessionNotice.remoteEnded);
    });
    test('approval expired and waiting at the computer', () {
      expect(engineerSessionNoticeFrom(onComputer: true, approvalExpired: true), EngineerSessionNotice.approvalExpired);
      expect(engineerSessionNoticeFrom(onComputer: true, waitingAtComputer: true),
          EngineerSessionNotice.waitingAtComputer);
    });
    test('the most blocking state wins', () {
      expect(
        engineerSessionNoticeFrom(
            onComputer: true,
            hasPairedComputer: false,
            computerOnline: false,
            linkIdle: true,
            approvalExpired: true,
            waitingAtComputer: true),
        EngineerSessionNotice.notPaired,
      );
    });
  });

  for (final code in ['en', 'ar']) {
    group('notice bar in $code', () {
      testWidgets('not paired says so and offers "Pair to control"', (tester) async {
        var taps = 0;
        await _pump(tester, EngineerSessionNotice.notPaired, code, onAction: () => taps++);
        expect(find.text(_l(code).engineerNoticeNotPaired), findsOneWidget);
        await tester.tap(find.text(_l(code).engineerNoticePair));
        expect(taps, 1);
        expect(tester.takeException(), isNull);
      });

      testWidgets('remote session ended says so and offers Reconnect', (tester) async {
        var taps = 0;
        await _pump(tester, EngineerSessionNotice.remoteEnded, code, onAction: () => taps++);
        expect(find.text(_l(code).engineerNoticeRemoteEnded), findsOneWidget);
        await tester.tap(find.text(_l(code).engineerRcReconnect));
        expect(taps, 1);
        expect(tester.takeException(), isNull);
      });

      testWidgets('approval expired says so and offers to ask again', (tester) async {
        var taps = 0;
        await _pump(tester, EngineerSessionNotice.approvalExpired, code, onAction: () => taps++);
        expect(find.text(_l(code).engineerNoticeApprovalExpired), findsOneWidget);
        await tester.tap(find.text(_l(code).engineerNoticeAskAgain));
        expect(taps, 1);
        expect(tester.takeException(), isNull);
      });

      testWidgets('waiting at the computer says so and offers no button: only the computer can answer',
          (tester) async {
        await _pump(tester, EngineerSessionNotice.waitingAtComputer, code, onAction: () {});
        expect(find.text(_l(code).engineerNoticeWaitingAtComputer), findsOneWidget);
        expect(find.byType(TextButton), findsNothing);
        expect(tester.takeException(), isNull);
      });
    });
  }
}
