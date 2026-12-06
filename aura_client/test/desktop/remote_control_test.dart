import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/desktop/remote/remote_control_client.dart';
import 'package:aura_client/desktop/remote/remote_control_dialog.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _FakeClient implements RemoteControlClient {
  _FakeClient({this.failWith});
  final AuraApiError? failWith;
  final List<String> accepted = [];
  final List<String> unlinked = [];
  final List<String> idleSet = [];
  List<LinkedPhone> list = const [];

  // The publisher's methods are covered by remote_session_publisher_test.dart.
  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);

  @override
  Future<LinkedPhone> accept({required String key, required String deviceName, required String platform}) async {
    if (failWith != null) throw failWith!;
    accepted.add(key);
    list = [const LinkedPhone(linkId: 'l1', phoneName: 'Pixel')];
    return list.single;
  }

  @override
  Future<List<LinkedPhone>> phones() async => list;

  @override
  Future<void> setIdleTimeout(String linkId, int? minutes) async => idleSet.add('$linkId=$minutes');

  @override
  Future<void> unlink(String linkId) async {
    unlinked.add(linkId);
    list = const [];
  }
}

Future<void> _open(WidgetTester tester, _FakeClient client) async {
  await tester.pumpWidget(ProviderScope(
    overrides: [remoteControlClientProvider.overrideWithValue(client)],
    child: MaterialApp(
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Builder(
        builder: (context) => TextButton(onPressed: () => showRemoteControlDialog(context), child: const Text('open')),
      ),
    ),
  ));
  await tester.tap(find.text('open'));
  await tester.pumpAndSettle();
}

void main() {
  group('pairing key helpers', () {
    test('format as the person types', () {
      expect(formatPairingKey('a7'), 'A7');
      expect(formatPairingKey('a7k9'), 'A7K9');
      expect(formatPairingKey('a7k92'), 'A7K9-2');
      expect(formatPairingKey('a7k9-2xmn-pq'), 'A7K9-2XMN-PQ');
      expect(formatPairingKey('a7k92xmnpqr3'), 'A7K9-2XMN-PQR3');
      expect(formatPairingKey('a7k92xmnpqr3999'), 'A7K9-2XMN-PQR3'); // capped at twelve
    });

    test('any case and any hyphen or space placement gives the same key', () {
      for (final raw in ['A7K9-2XMN-PQR3', 'a7k92xmnpqr3', ' a7k9 2xmn pqr3 ', 'a-7-k-9-2-x-m-n-p-q-r-3']) {
        expect(normalizePairingKey(raw), 'A7K92XMNPQR3', reason: raw);
      }
    });

    test('characters outside the alphabet are dropped', () {
      expect(normalizePairingKey('a7k 0o1il 92x'), 'A7K92X'); // 0 O 1 I L are never in a key
    });

    test('complete means exactly twelve; the retired six-character form is not enough', () {
      expect(isCompletePairingKey('A7K9-2XMN-PQR'), isFalse);
      expect(isCompletePairingKey('a7k-92x'), isFalse);
      expect(isCompletePairingKey('a7k9-2xmn-pqr3'), isTrue);
      expect(isCompletePairingKey('A7K92XMNPQR3'), isTrue);
    });

    test('a phone parses from the server shape', () {
      final p = LinkedPhone.fromJson({'link_id': 'x', 'phone_name': null, 'linked_at': '2026-12-05T09:00:00Z'});
      expect(p.phoneName, isNull);
      expect(p.linkedAt, DateTime.utc(2026, 12, 5, 9));
      expect(() => LinkedPhone.fromJson({}), throwsFormatException);
    });
  });

  group('Remote Control dialog', () {
    testWidgets('Pair stays disabled until the key is complete, then pairs and lists the phone', (tester) async {
      final client = _FakeClient();
      await _open(tester, client);
      FilledButton pair() => tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Pair phone'));
      expect(pair().onPressed, isNull);

      await tester.enterText(find.byType(TextField), 'a7k92x');
      await tester.pump();
      expect(pair().onPressed, isNull, reason: 'six characters, the retired form, is not a key');

      await tester.enterText(find.byType(TextField), 'a7k92xmnpqr');
      await tester.pump();
      expect(pair().onPressed, isNull);

      await tester.enterText(find.byType(TextField), 'a7k92xmnpqr3');
      await tester.pump();
      expect(tester.widget<TextField>(find.byType(TextField)).controller!.text, 'A7K9-2XMN-PQR3');
      await tester.tap(find.widgetWithText(FilledButton, 'Pair phone'));
      await tester.pumpAndSettle();

      expect(client.accepted, ['A7K9-2XMN-PQR3']);
      expect(find.text('Phone paired.'), findsOneWidget);
      expect(find.text('Pixel'), findsOneWidget);
    });

    testWidgets('a refused key says so and pairs nothing', (tester) async {
      final client = _FakeClient(
        failWith: const AuraApiError(error: 'bad', message: 'x', retryable: false, statusCode: 400),
      );
      await _open(tester, client);
      await tester.enterText(find.byType(TextField), 'ZZZ9-99ZZ-Z999');
      await tester.pump();
      await tester.tap(find.widgetWithText(FilledButton, 'Pair phone'));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('remote-error')), findsOneWidget);
      expect(find.textContaining('wrong, expired or already used'), findsOneWidget);
      expect(find.text('Phone paired.'), findsNothing);
    });

    testWidgets('unlink removes the phone from the list', (tester) async {
      final client = _FakeClient()..list = const [LinkedPhone(linkId: 'l1', phoneName: 'Pixel')];
      await _open(tester, client);
      expect(find.text('Pixel'), findsOneWidget);
      await tester.tap(find.text('Unlink'));
      await tester.pumpAndSettle();
      expect(client.unlinked, ['l1']);
      expect(find.text('No phone is paired.'), findsOneWidget);
    });

    testWidgets('an idle link says the phone reconnects with no new key, and the timeout can be changed', (tester) async {
      final client = _FakeClient()
        ..list = const [LinkedPhone(linkId: 'l1', phoneName: 'Pixel', status: 'idle_disconnected')];
      await _open(tester, client);
      expect(find.text('Idle: waiting for the phone to reconnect'), findsOneWidget);
      await tester.tap(find.byKey(const Key('idle-l1')));
      await tester.pumpAndSettle();
      await tester.tap(find.text('After 30 min idle').last);
      await tester.pumpAndSettle();
      expect(client.idleSet, ['l1=30']);
    });
  });
}
