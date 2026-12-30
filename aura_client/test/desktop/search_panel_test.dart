/// Search in files, driven through the app's real shell with a daemon that answers searches.
@TestOn('vm')
library;

import 'package:aura_client/core/hostd/hostd_control_client_io.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart' show HostdStatusSnapshot, hostdControlClientProvider;
import 'package:aura_client/desktop/events/ide_event.dart';
import 'package:aura_client/desktop/search/search_panel.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart' show HostdRoot, PrimarySidebarPanel;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'ide_app_harness.dart';

const _folder = '/work/shop';

class _Searching extends HostdControlClient {
  _Searching() : super(discoverEndpoint: () async => null);

  final asked = <({String root, String text, bool matchCase})>[];
  Object answer = {
    'matches': [
      {'path': 'lib/cart.dart', 'line': 12, 'text': 'final Total = price;'},
      {'path': 'lib/cart.dart', 'line': 30, 'text': 'return total;'},
      {'path': 'README.md', 'line': 2, 'text': 'The total is shown last.'},
    ],
    'more': false,
  };

  @override
  Future<Map<String, dynamic>> searchFiles({required String root, required String text, bool matchCase = false}) async {
    asked.add((root: root, text: text, matchCase: matchCase));
    final answer = this.answer;
    if (answer is Exception) throw answer;
    return answer as Map<String, dynamic>;
  }
}

/// The search for "slow" answers after the one for anything else.
class _Slow extends _Searching {
  @override
  Future<Map<String, dynamic>> searchFiles({required String root, required String text, bool matchCase = false}) async {
    if (text == 'slow') await Future<void>.delayed(const Duration(milliseconds: 20));
    return super.searchFiles(root: root, text: text, matchCase: matchCase);
  }
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final app = IdeAppHarness()..register();
  late _Searching daemon;
  setUp(() {
    FlutterSecureStorage.setMockInitialValues({});
    SharedPreferences.setMockInitialValues({});
    daemon = _Searching();
  });

  final field = find.byKey(const ValueKey('ide-search-field'));
  String summary(WidgetTester tester) =>
      tester.widget<Text>(find.byKey(const ValueKey('ide-search-summary'))).data!;

  Future<void> withFolder(
    WidgetTester tester,
    Future<void> Function(ProviderContainer container) body, {
    bool shared = true,
    Locale locale = const Locale('en'),
  }) =>
      app.withApp(
        tester,
        TargetPlatform.windows,
        control: daemon,
        locale: locale,
        hostd: HostdStatusSnapshot(reachable: true, authenticated: true),
        (router, container) async {
          await container
              .read(workspaceNotifierProvider.notifier)
              .createWorkspace(id: 'w1', rootPath: _folder, displayName: 'shop');
          // The harness's own workspace notifier does not follow the daemon's status.
          await container
              .read(workspaceNotifierProvider.notifier)
              .updateHostdRoots([if (shared) const HostdRoot(path: _folder, trusted: false)]);
          await settle(tester);
          await body(container);
        },
      );

  Future<void> press(WidgetTester tester) async {
    await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
    await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
    await tester.sendKeyEvent(LogicalKeyboardKey.keyF);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
    await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
    await settle(tester);
  }

  Future<void> search(WidgetTester tester, String text) async {
    await tester.enterText(field, text);
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await settle(tester);
  }

  testWidgets('Ctrl+Shift+F, a text and Enter list the lines by file; one opens its file there', (tester) async {
    await withFolder(tester, (container) async {
      final reveals = <RevealPositionRequested>[];
      app.bus.stream.listen((event) {
        if (event is RevealPositionRequested) reveals.add(event);
      });

      await press(tester);
      expect(container.read(layoutNotifierProvider).primarySidebarPanel, PrimarySidebarPanel.search);
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
      expect(daemon.asked, isEmpty);

      await search(tester, 'total');
      expect(daemon.asked.single, (root: _folder, text: 'total', matchCase: false));
      expect(summary(tester), '3 results in 2 files.');
      expect(find.text('lib/cart.dart'), findsOneWidget);

      await tester.tap(find.textContaining('return total;', findRichText: true));
      await settle(tester);
      expect(container.read(editorNotifierProvider).activeTab?.path, 'lib/cart.dart');
      expect((reveals.single.path, reveals.single.line), ('lib/cart.dart', 30));

      // Back in the panel, what was found is still there, and the key puts the cursor in the field.
      await press(tester);
      expect(summary(tester), '3 results in 2 files.');
      expect(tester.widget<TextField>(field).focusNode!.hasFocus, isTrue);
      tester.takeException(); // The file is not on this machine; the editor says so in its tab.
    });
  });

  testWidgets('matching capital letters searches again', (tester) async {
    await withFolder(tester, (container) async {
      await press(tester);
      await search(tester, 'Total');
      await tester.tap(find.byKey(const ValueKey('ide-search-case')));
      await settle(tester);
      expect(daemon.asked.last, (root: _folder, text: 'Total', matchCase: true));
    });
  });

  testWidgets('it says when nothing was found, when there is more, and when the daemon is too old', (tester) async {
    await withFolder(tester, (container) async {
      final l10n = lookupAppLocalizations(const Locale('en'));
      await press(tester);
      daemon.answer = {'matches': <dynamic>[], 'more': false};
      await search(tester, 'a');
      expect(find.text(l10n.ideSearchNone), findsOneWidget);

      daemon.answer = {'matches': <dynamic>[], 'more': true};
      await search(tester, 'b');
      expect(find.text(l10n.ideSearchStopped), findsOneWidget);

      daemon.answer = {
        'matches': [
          {'path': 'a.txt', 'line': 1, 'text': 'c'},
        ],
        'more': true,
      };
      await search(tester, 'c');
      expect(summary(tester), '1 result in 1 file. ${l10n.ideSearchMore}');

      daemon.answer = HostdControlError(404, 'not found', code: 'not_found');
      await search(tester, 'd');
      expect(find.text(l10n.ideSearchOldDaemon), findsOneWidget);
    });
  });

  testWidgets('a folder that is not shared asks for access instead', (tester) async {
    await withFolder(tester, shared: false, (container) async {
      await press(tester);
      expect(find.text(lookupAppLocalizations(const Locale('en')).ideSearchGrant), findsOneWidget);
      expect(tester.widget<TextField>(field).enabled, isFalse);
      expect(daemon.asked, isEmpty);
    });
  });

  testWidgets('in Arabic, at the narrowest panel, nothing overflows', (tester) async {
    await withFolder(tester, locale: const Locale('ar'), (container) async {
      container.read(layoutNotifierProvider.notifier).setPrimarySidebarWidth(180);
      await press(tester);
      await search(tester, 'total');
      expect(summary(tester), '3 نتايج في ملفين.');
      expect(tester.takeException(), isNull);
    });
  });

  test('an answer to an older search does not replace the newer one', () async {
    final slow = _Slow();
    final container = ProviderContainer(
      overrides: [hostdControlClientProvider.overrideWithValue(slow as dynamic)],
    );
    addTearDown(container.dispose);
    final notifier = container.read(fileSearchProvider.notifier);
    final first = notifier.search(_folder, 'slow', matchCase: false);
    await notifier.search(_folder, 'fast', matchCase: false);
    await first;
    expect(container.read(fileSearchProvider).query, 'fast');
  });
}
