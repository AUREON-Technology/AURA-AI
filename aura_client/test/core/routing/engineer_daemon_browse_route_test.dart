// W-23: `/engineer-daemon/browse` carries the folder it browses in `extra`. A typed URL or a
// refresh has none, and the route used to throw a TypeError on `state.extra as String`.
import 'package:aura_client/core/routing/router.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

void main() {
  test('only a String folder proceeds', () {
    expect(engineerDaemonBrowseRedirect('/home/me/project'), isNull);
    expect(engineerDaemonBrowseRedirect(null), '/engineer-daemon');
    expect(engineerDaemonBrowseRedirect(42), '/engineer-daemon');
  });

  testWidgets('opened without a folder, the route redirects with the same rule instead of throwing',
      (tester) async {
    final router = GoRouter(initialLocation: '/engineer-daemon/browse', routes: [
      GoRoute(path: '/engineer-daemon', builder: (_, _) => const Text('daemon page')),
      GoRoute(
        path: '/engineer-daemon/browse',
        redirect: (_, state) => engineerDaemonBrowseRedirect(state.extra),
        builder: (_, state) => Text('browsing ${state.extra as String}'),
      ),
    ]);
    await tester.pumpWidget(MaterialApp.router(routerConfig: router));
    await tester.pumpAndSettle();
    expect(find.text('daemon page'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
