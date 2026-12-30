// Desktop test, 2026-12-30: a page whose request was refused showed a spinner for 38 seconds,
// because Riverpod repeats a failed provider ten times and reports "loading" in between.
import 'package:aura_client/core/network/async_shown.dart';
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

AuraApiError _status(int? code) =>
    AuraApiError(error: 'e$code', message: 'status $code', retryable: false, statusCode: code);

void main() {
  group('retryProviderAfter', () {
    test('a refusal is not asked again', () {
      for (final code in [400, 403, 404, 409, 422, 426]) {
        expect(retryProviderAfter(0, _status(code)), isNull, reason: '$code');
      }
    });

    test('what can pass keeps the default delays and stops after ten tries', () {
      for (final error in [_status(401), _status(408), _status(429), _status(500), _status(503), _status(null), Exception('socket')]) {
        expect(retryProviderAfter(0, error), const Duration(milliseconds: 200), reason: '$error');
        expect(retryProviderAfter(9, error), const Duration(milliseconds: 6400), reason: '$error');
        expect(retryProviderAfter(10, error), isNull, reason: '$error');
      }
    });
  });

  Future<void> pump(WidgetTester tester, FutureProvider<String> provider, {ProviderContainer? container}) =>
      tester.pumpWidget(UncontrolledProviderScope(
        container: container!,
        child: MaterialApp(
          home: Consumer(
            builder: (context, ref, _) => ref.watch(provider).whenShown(
                  loading: () => const Text('loading'),
                  error: (error, retrying) => Text('$error, retrying: $retrying'),
                  data: Text.new,
                ),
          ),
        ),
      ));

  testWidgets('a failure shows at once while it is repeated, then the answer', (tester) async {
    var tries = 0;
    final provider = FutureProvider<String>((ref) async {
      if (++tries < 3) throw _status(503);
      return 'the page';
    });
    final container = ProviderContainer(retry: retryProviderAfter);
    addTearDown(container.dispose);
    await pump(tester, provider, container: container);
    expect(find.text('loading'), findsOneWidget);
    await tester.pump();
    expect(find.text('status 503, retrying: true'), findsOneWidget);

    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump();
    expect(find.text('status 503, retrying: true'), findsOneWidget);
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pump();
    expect(find.text('the page'), findsOneWidget);
    expect(tries, 3);
  });

  testWidgets('a refusal shows at once and is final', (tester) async {
    var tries = 0;
    final provider = FutureProvider<String>((ref) async {
      tries++;
      throw _status(403);
    });
    final container = ProviderContainer(retry: retryProviderAfter);
    addTearDown(container.dispose);
    await pump(tester, provider, container: container);
    await tester.pump();
    expect(find.text('status 403, retrying: false'), findsOneWidget);
    await tester.pump(const Duration(seconds: 40));
    expect(tries, 1);
  });

  testWidgets('what was on screen stays while a failed refresh is repeated', (tester) async {
    var fail = false;
    final provider = FutureProvider<String>((ref) async => fail ? throw _status(503) : 'kept');
    final container = ProviderContainer(retry: retryProviderAfter);
    addTearDown(container.dispose);
    await pump(tester, provider, container: container);
    await tester.pump();
    fail = true;
    container.invalidate(provider);
    await tester.pump();
    await tester.pump();
    expect(find.text('kept'), findsOneWidget);
    // Let the pending tries end inside the test.
    fail = false;
    await tester.pump(const Duration(seconds: 1));
    await tester.pump();
    expect(find.text('kept'), findsOneWidget);
  });
}
