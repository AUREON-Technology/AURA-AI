import 'dart:async';

import 'package:aura_client/features/notifications/notification_center.dart' show unreadNotificationCountProvider;
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/design_system/components/aura_refresh_action.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:aura_client/core/routing/side_menu_scope.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/features/chat/presentation/widgets/chat_composer.dart';
import 'package:aura_client/features/chat/presentation/widgets/enter_to_send.dart';
import 'package:aura_client/features/settings/presentation/settings_page.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/features/inbox/data/inbox_items.dart';
import 'package:aura_client/core/routing/app_destinations.dart';
import 'package:aura_client/features/settings/presentation/settings_group_page.dart';
import 'package:aura_client/features/settings/presentation/settings_groups.dart';
import 'package:drift/native.dart';
import 'package:flutter/gestures.dart' show PointerDeviceKind;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';

/// Web audit W-15 .. W-18: the Engineer pages' gutters, the You menu keeping its place, state
/// surviving a resize across the split width, a refresh button a mouse can press, and Enter's
/// meaning following the input device rather than the window width alone.

const _widths = [1280.0, 1000.0, 390.0];
const _locales = [Locale('en'), Locale('ar')];

Future<void> _size(WidgetTester tester, double w, [double h = 900]) async {
  tester.view.physicalSize = Size(w, h);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
}

/// A page with state of its own, so a rebuild from scratch is visible.
class _Form extends StatefulWidget {
  const _Form();

  @override
  State<_Form> createState() => _FormState();
}

class _FormState extends State<_Form> {
  final _text = TextEditingController();

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: const Text('Form page')),
        body: TextField(key: const ValueKey('form-field'), controller: _text),
      );
}

GoRouter _router({String start = '/settings', required bool isWeb}) => GoRouter(
      initialLocation: start,
      routes: [
        ShellRoute(
          builder: (context, state, child) => ShellLayout(isWeb: isWeb, child: child),
          routes: [
            GoRoute(path: '/chat', builder: (_, _) => const Text('Chat body')),
            GoRoute(path: '/settings', builder: (_, _) => const SettingsPage()),
            GoRoute(
              path: '/settings/:group',
              builder: (_, state) => SettingsGroupPage(group: SettingsGroup.named(state.pathParameters['group'])!),
            ),
            GoRoute(path: '/profile', builder: (_, _) => const _Form()),
            EngineerRoute(path: '/engineer-history', page: (_, _) => const Text('Engineer list body')),
            EngineerRoute(path: '/engineer-preferences', page: (_, _) => const Text('Prefs body')),
            EngineerRoute(path: '/engineer-notifications', page: (_, _) => const Text('Alerts body')),
            EngineerRoute(path: '/engineer-remote-control', page: (_, _) => const Text('Remote body')),
            EngineerRoute(path: '/github-connect', page: (_, _) => const Text('GitHub body')),
          ],
        ),
      ],
    );

Widget _app(GoRouter router, {Locale locale = const Locale('en')}) => ProviderScope(
      overrides: [
        parkedOutboxCountProvider.overrideWith((ref) => Stream.value(0)),
        inboxBadgeCountProvider.overrideWithValue(0),
        unreadNotificationCountProvider.overrideWithValue(0),
      ],
      child: MaterialApp.router(
        theme: AuraThemeV2.light,
        locale: locale,
        localizationsDelegates: const [
          AppLocalizations.delegate,
          GlobalMaterialLocalizations.delegate,
          GlobalWidgetsLocalizations.delegate,
          GlobalCupertinoLocalizations.delegate,
        ],
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    );

String _location(GoRouter router) => router.routerDelegate.currentConfiguration.uri.toString();

/// The full location of the page on top. A page stacked with `push` has its own; the router's
/// configuration keeps the location it was pushed over.
String _topLocation(GoRouter router) {
  final top = router.routerDelegate.currentConfiguration.last;
  return top is ImperativeRouteMatch ? top.matches.uri.toString() : _location(router);
}

/// Scrolls the You menu until [target] is built and on screen.
Future<void> _reveal(WidgetTester tester, Finder target) async {
  await tester.scrollUntilVisible(target, 200, scrollable: _menuScrollable);
  // Lay out the last drag first: until then the row's position is stale, and ensureVisible can
  // leave it under the top edge of the list.
  await tester.pumpAndSettle();
  await tester.ensureVisible(target);
  await tester.pumpAndSettle();
}

final _menuScrollable = find.descendant(of: find.byType(SettingsPage), matching: find.byType(Scrollable)).first;

int _railIndex(WidgetTester tester) => tester.widget<NavigationRail>(find.byType(NavigationRail)).selectedIndex!;

/// The rail's Code and Settings, by their place in the menu.
final _codeIndex = AppDestination.values.indexOf(AppDestination.code);
final _settingsIndex = AppDestination.values.indexOf(AppDestination.settings);

void main() {
  group('W-15: the gutters beside an Engineer page', () {
    testWidgets('are painted in the page background, edge to edge', (tester) async {
      await _size(tester, 1280);
      await tester.pumpWidget(_app(_router(start: '/engineer-preferences', isWeb: true)));
      await tester.pumpAndSettle();
      expect(find.text('Prefs body'), findsOneWidget);

      final band = find.byWidgetPredicate(
        (w) => w is ColoredBox && w.color == AuraPalette.light.background,
      );
      expect(band, findsWidgets);
      // The widest one spans the whole content area (1280 minus the 232 px rail and its divider),
      // not just the 840 px reading column.
      final widest = band.evaluate().map((e) => tester.getSize(find.byWidget(e.widget)).width).reduce((a, b) => a > b ? a : b);
      expect(widest, greaterThan(1000));
    });

    testWidgets('are not painted for a You page', (tester) async {
      await _size(tester, 1280);
      await tester.pumpWidget(_app(_router(start: '/profile', isWeb: true)));
      await tester.pumpAndSettle();
      expect(
        find.byWidgetPredicate((w) => w is ColoredBox && w.color == AuraPalette.light.background),
        findsNothing,
      );
    });
  });

  for (final locale in _locales) {
    final l10n = lookupAppLocalizations(locale);
    group('W-16 (${locale.languageCode}): the Settings menu keeps its place', () {
      for (final row in [
        (group: 'apps', key: const Key('computers-tile'), body: 'Remote body', path: '/engineer-remote-control'),
        (group: 'apps', key: const Key('github-tile'), body: 'GitHub body', path: '/github-connect'),
      ]) {
        testWidgets('${row.path} opens from its group in the pane, menu still there, rail on Settings',
            (tester) async {
          await _size(tester, 1280);
          final router = _router(isWeb: true);
          await tester.pumpWidget(_app(router, locale: locale));
          await tester.pumpAndSettle();

          // The group replaces the pane's placeholder.
          await _reveal(tester, find.byKey(ValueKey('settings-group-${row.group}')));
          await tester.tap(find.byKey(ValueKey('settings-group-${row.group}')));
          await tester.pumpAndSettle();
          expect(_location(router), '/settings/${row.group}');
          expect(router.canPop(), isFalse, reason: 'replaced, not stacked');

          // Its row opens over the group, in the same pane.
          await tester.tap(find.byKey(row.key));
          await tester.pumpAndSettle();
          expect(find.text(row.body), findsOneWidget);
          expect(find.byType(SettingsPage), findsOneWidget, reason: 'the menu stayed');
          // Stacked over the group (push): the page carries the Settings flag, the router's own
          // location stays the group's.
          expect(_topLocation(router), '${row.path}?from=settings');
          expect(_location(router), '/settings/${row.group}');
          expect(_railIndex(tester), _settingsIndex, reason: 'Settings, not Code');
          // The group's row stays marked in the menu while its page is open.
          final groupRow = tester.widget<AuraListTile>(find.byKey(ValueKey('settings-group-${row.group}')));
          expect(groupRow.selected, isTrue);

          // Back returns to the group.
          router.pop();
          await tester.pumpAndSettle();
          expect(_location(router), '/settings/${row.group}');
          expect(tester.takeException(), isNull);
        });
      }

      testWidgets('Notifications, a Code page, opens beside Settings; Code itself is the rail\'s', (tester) async {
        await _size(tester, 1280);
        final router = _router(isWeb: true);
        await tester.pumpWidget(_app(router, locale: locale));
        await tester.pumpAndSettle();
        await tester.tap(find.byKey(const ValueKey('settings-group-notifications')));
        await tester.pumpAndSettle();
        expect(find.text('Alerts body'), findsOneWidget);
        expect(_location(router), '/engineer-notifications?from=settings');
        expect(_railIndex(tester), _settingsIndex);
        expect(find.byType(SettingsPage), findsOneWidget);

        await tester.tap(find.descendant(of: find.byType(NavigationRail), matching: find.text(l10n.sideMenuCode)));
        await tester.pumpAndSettle();
        expect(_location(router), '/engineer-history');
        expect(_railIndex(tester), _codeIndex);
        expect(find.byType(SettingsPage), findsNothing);
      });
    });
  }

  group('W-16: the same Engineer page from the Engineer tab is still an Engineer page', () {
    testWidgets('no query: one column, rail on Engineer, no menu', (tester) async {
      await _size(tester, 1280);
      await tester.pumpWidget(_app(_router(start: '/engineer-preferences', isWeb: true)));
      await tester.pumpAndSettle();
      expect(find.text('Prefs body'), findsOneWidget);
      expect(find.byType(SettingsPage), findsNothing);
      expect(_railIndex(tester), _codeIndex);
    });

    test('only an Engineer path with from=settings counts as opened from Settings', () {
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/engineer-preferences?from=settings')), isTrue);
      // The value from before Settings was called You still means the same.
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/engineer-preferences?from=you')), isTrue);
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/engineer-preferences')), isFalse);
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/engineer-preferences?from=chat')), isFalse);
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/profile?from=settings')), isFalse);
      expect(ShellLayout.isOpenedFromSettings(Uri.parse('/profile?from=you')), isFalse);
    });
  });

  group('W-16: crossing the split width', () {
    testWidgets('a You page keeps its state through a resize both ways', (tester) async {
      await _size(tester, 1280);
      await tester.pumpWidget(_app(_router(start: '/profile', isWeb: true)));
      await tester.pumpAndSettle();
      await tester.enterText(find.byKey(const ValueKey('form-field')), 'half written');

      tester.view.physicalSize = const Size(900, 900); // under the split
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(find.byKey(const ValueKey('form-field'))).controller?.text, 'half written');

      tester.view.physicalSize = const Size(1280, 900);
      await tester.pumpAndSettle();
      expect(tester.widget<TextField>(find.byKey(const ValueKey('form-field'))).controller?.text, 'half written');
    });

    testWidgets('a page opened with go has a way back to You once narrowed', (tester) async {
      await _size(tester, 1280);
      final router = _router(start: '/profile', isWeb: true);
      await tester.pumpWidget(_app(router));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('web-back-to-you')), findsNothing, reason: 'the menu is beside it');

      tester.view.physicalSize = const Size(900, 900);
      await tester.pumpAndSettle();
      expect(router.canPop(), isFalse);
      await tester.tap(find.byKey(const ValueKey('web-back-to-you')));
      await tester.pumpAndSettle();
      expect(_location(router), '/settings');
    });

    testWidgets('a page stacked with push already has its own arrow and gets no second one', (tester) async {
      await _size(tester, 900);
      final router = _router(isWeb: true);
      await tester.pumpWidget(_app(router));
      await tester.pumpAndSettle();
      unawaited(router.push('/profile'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('web-back-to-you')), findsNothing);
      expect(find.byType(BackButton), findsOneWidget);
    });

    testWidgets('widened over a stacked page, the stack is replaced so no arrow leads to the placeholder', (tester) async {
      await _size(tester, 900);
      final router = _router(isWeb: true);
      await tester.pumpWidget(_app(router));
      await tester.pumpAndSettle();
      unawaited(router.push('/profile'));
      await tester.pumpAndSettle();
      expect(router.canPop(), isTrue);

      tester.view.physicalSize = const Size(1280, 900);
      await tester.pumpAndSettle();
      expect(router.canPop(), isFalse);
      expect(_location(router), '/profile');
      expect(find.byType(BackButton), findsNothing);
      expect(find.text('Form page'), findsOneWidget);
    });

    testWidgets('a phone-width window is the unchanged mobile shell', (tester) async {
      await _size(tester, 390, 800);
      await tester.pumpWidget(_app(_router(start: '/profile', isWeb: true)));
      await tester.pumpAndSettle();
      // The phone shell: the side menu's button, no rail.
      expect(find.byKey(SideMenuButton.buttonKey), findsOneWidget);
      expect(find.byType(NavigationRail), findsNothing);
      expect(find.byKey(const ValueKey('web-back-to-you')), findsNothing);
    });

    testWidgets('off the web nothing is added at any width', (tester) async {
      await _size(tester, 1280);
      await tester.pumpWidget(_app(_router(start: '/profile', isWeb: false)));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('web-back-to-you')), findsNothing);
      expect(
        find.byWidgetPredicate((w) => w is ColoredBox && w.color == AuraPalette.light.background),
        findsNothing,
      );
    });
  });

  group('W-17: a refresh a mouse can press', () {
    testWidgets('shown for the browser and the desktop platforms, not for a phone', (tester) async {
      expect(refreshButtonWanted(isWeb: true, platform: TargetPlatform.android), isTrue);
      expect(refreshButtonWanted(isWeb: false, platform: TargetPlatform.macOS), isTrue);
      expect(refreshButtonWanted(isWeb: false, platform: TargetPlatform.windows), isTrue);
      expect(refreshButtonWanted(isWeb: false, platform: TargetPlatform.linux), isTrue);
      expect(refreshButtonWanted(isWeb: false, platform: TargetPlatform.android), isFalse);
      expect(refreshButtonWanted(isWeb: false, platform: TargetPlatform.iOS), isFalse);
    });

    for (final locale in _locales) {
      testWidgets('runs the refresh once, shows progress, and is reachable by keyboard (${locale.languageCode})', (tester) async {
        final done = Completer<void>();
        var runs = 0;
        await tester.pumpWidget(MaterialApp(
          locale: locale,
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            appBar: AppBar(actions: [
              AuraRefreshAction(
                show: true,
                onRefresh: () {
                  runs++;
                  return done.future;
                },
              ),
            ]),
          ),
        ));
        final l10n = lookupAppLocalizations(locale);
        expect(find.byTooltip(l10n.refresh), findsOneWidget);

        // Tab to it and press Enter: no mouse involved.
        await tester.sendKeyEvent(LogicalKeyboardKey.tab);
        await tester.pump();
        await tester.sendKeyEvent(LogicalKeyboardKey.enter);
        await tester.pump();
        expect(runs, 1);
        expect(find.byType(CircularProgressIndicator), findsOneWidget);
        // While it runs a second press does nothing.
        await tester.tap(find.byKey(const ValueKey('aura-refresh')), warnIfMissed: false);
        await tester.pump();
        expect(runs, 1);

        done.complete();
        await tester.pump();
        await tester.pump();
        expect(find.byIcon(Icons.refresh), findsOneWidget);
      });
    }

    testWidgets('a failed refresh does not throw out of the button', (tester) async {
      await tester.pumpWidget(MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          appBar: AppBar(actions: [
            AuraRefreshAction(show: true, onRefresh: () async => throw StateError('offline')),
          ]),
        ),
      ));
      await tester.tap(find.byKey(const ValueKey('aura-refresh')));
      await tester.pump();
      await tester.pump();
      expect(tester.takeException(), isNull);
      expect(find.byIcon(Icons.refresh), findsOneWidget);
    });

    testWidgets('renders nothing where it is not wanted', (tester) async {
      await tester.pumpWidget(MaterialApp(
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(appBar: AppBar(actions: [AuraRefreshAction(show: false, onRefresh: () async {})])),
      ));
      expect(find.byKey(const ValueKey('aura-refresh')), findsNothing);
    });
  });

  group('W-18: Enter follows the input device, not only the width', () {
    // Real async work: it would never complete inside a testWidgets body's fake-async zone.
    setUpAll(EncryptionService.init);
    setUp(InputModeTracker.instance.reset);
    tearDown(InputModeTracker.instance.reset);

    test('a wide browser window on a touch screen alone keeps Enter as a line break', () {
      expect(enterSendsMessage(width: 1024, isWeb: true, touchOnly: true), isFalse);
      expect(enterSendsMessage(width: 1024, isWeb: true, touchOnly: false), isTrue);
      expect(enterSendsMessage(width: 600, isWeb: true, touchOnly: false), isFalse);
    });

    test('native builds ignore the browser heuristic', () {
      expect(enterSendsMessage(width: 1024, isWeb: false, platform: TargetPlatform.macOS, touchOnly: true), isTrue);
      expect(enterSendsMessage(width: 1024, isWeb: false, platform: TargetPlatform.android, touchOnly: false), isFalse);
    });

    test('a finger means touch-only until a physical key proves a keyboard; a mouse undoes it', () {
      final tracker = InputModeTracker.instance;
      var changes = 0;
      tracker.addListener(() => changes++);
      expect(tracker.touchOnly, isFalse, reason: 'unknown: a desktop browser keeps working from its first key');

      tracker.noteInputDevice(PointerDeviceKind.touch);
      expect(tracker.touchOnly, isTrue);
      tracker.noteInputDevice(PointerDeviceKind.touch);
      expect(changes, 1, reason: 'repeated touches do not rebuild anything');

      tracker.noteInputDevice(null, physicalKey: true);
      expect(tracker.touchOnly, isFalse, reason: 'Shift, Ctrl, an arrow ... an on-screen keyboard has none');
      tracker.noteInputDevice(PointerDeviceKind.touch);
      expect(tracker.touchOnly, isFalse, reason: 'a keyboard seen stays seen');

      tracker.reset();
      tracker.noteInputDevice(PointerDeviceKind.touch);
      tracker.noteInputDevice(PointerDeviceKind.mouse);
      expect(tracker.touchOnly, isFalse);
    });

    testWidgets('the tracker watches real key events and never consumes them', (tester) async {
      final tracker = InputModeTracker.instance..reset();
      tracker.ensureStarted();
      tracker.noteInputDevice(PointerDeviceKind.touch);
      expect(tracker.touchOnly, isTrue);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyA);
      expect(tracker.touchOnly, isTrue, reason: 'a letter proves nothing: an on-screen keyboard types them');
      await tester.sendKeyEvent(LogicalKeyboardKey.arrowDown);
      expect(tracker.touchOnly, isFalse);
    });

    for (final width in _widths) {
      for (final locale in _locales) {
        testWidgets('the composer at $width px (${locale.languageCode}): hint, action key and Enter per input mode',
            (tester) async {
          await _size(tester, width, 800);
          final db = AppDatabase.forTesting(NativeDatabase.memory());
          final container = ProviderContainer(overrides: [
            databaseProvider.overrideWith((ref) {
              ref.onDispose(db.close);
              return db;
            }),
          ]);
          addTearDown(container.dispose);
          final controller = TextEditingController();
          addTearDown(controller.dispose);
          var sends = 0;
          await tester.pumpWidget(UncontrolledProviderScope(
            container: container,
            child: MaterialApp(
              locale: locale,
              theme: AuraThemeV2.light,
              localizationsDelegates: AppLocalizations.localizationsDelegates,
              supportedLocales: AppLocalizations.supportedLocales,
              home: Scaffold(
                body: Align(
                  alignment: Alignment.bottomCenter,
                  child: ChatComposer(
                    controller: controller,
                    isMobile: width < 768,
                    isWeb: true,
                    onSend: () => sends++,
                    conversationId: 'c1',
                    agentId: 'orchestrator',
                  ),
                ),
              ),
            ),
          ));
          await tester.pump();

          TextField field() => tester.widget<TextField>(find.byType(TextField));
          final wide = width >= 768;

          // No finger seen yet (a desktop browser): Enter sends from a wide window.
          expect(field().textInputAction, wide ? TextInputAction.send : TextInputAction.newline);

          // A finger on a wide window (a tablet in the browser): Enter is a line break.
          InputModeTracker.instance.noteInputDevice(PointerDeviceKind.touch);
          await tester.pump();
          expect(field().textInputAction, TextInputAction.newline);
          await tester.tap(find.byType(TextField));
          await tester.enterText(find.byType(TextField), 'hi');
          await tester.sendKeyEvent(LogicalKeyboardKey.enter);
          await tester.pump();
          expect(sends, 0, reason: 'touch only: Enter does not send');

          // A physical key shows a keyboard: Enter sends again where there is room.
          await tester.sendKeyEvent(LogicalKeyboardKey.shiftLeft);
          InputModeTracker.instance.noteInputDevice(null, physicalKey: true);
          await tester.pump();
          expect(field().textInputAction, wide ? TextInputAction.send : TextInputAction.newline);
          await tester.sendKeyEvent(LogicalKeyboardKey.enter);
          await tester.pump();
          expect(sends, wide ? 1 : 0);
          InputModeTracker.instance.reset();
        });
      }
    }
  });

  group('W-18: a stray line break right after a send (unconfirmed in a real browser)', () {
    late TextEditingController controller;
    var sends = 0;

    Future<void> pump(WidgetTester tester, {required bool guard, required void Function() onSend}) async {
      controller = TextEditingController();
      addTearDown(controller.dispose);
      sends = 0;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: EnterToSend(
            controller: controller,
            enabled: true,
            guardStrayNewline: guard,
            onSend: () {
              sends++;
              onSend();
            },
            child: TextField(controller: controller, autofocus: true, maxLines: 3),
          ),
        ),
      ));
      await tester.pump();
    }

    testWidgets('a lone line break landing in the just-cleared composer is emptied again', (tester) async {
      await pump(tester, guard: true, onSend: () => controller.clear());
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(sends, 1);
      expect(controller.text, isEmpty);

      // The browser's own newline arrives after the clear.
      controller.value = const TextEditingValue(text: '\n', selection: TextSelection.collapsed(offset: 1));
      await tester.pump();
      expect(controller.text, isEmpty);
    });

    testWidgets('typing after the window, or anything longer than one break, is left alone', (tester) async {
      await pump(tester, guard: true, onSend: () => controller.clear());
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      controller.value = const TextEditingValue(text: 'a\n', selection: TextSelection.collapsed(offset: 2));
      await tester.pump();
      expect(controller.text, 'a\n');

      controller.clear();
      await tester.pump(const Duration(milliseconds: 400));
      controller.value = const TextEditingValue(text: '\n', selection: TextSelection.collapsed(offset: 1));
      await tester.pump();
      expect(controller.text, '\n', reason: 'the window has closed');
    });

    testWidgets('off the web the guard is off', (tester) async {
      await pump(tester, guard: false, onSend: () => controller.clear());
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      controller.value = const TextEditingValue(text: '\n', selection: TextSelection.collapsed(offset: 1));
      await tester.pump();
      expect(controller.text, '\n');
    });
  });
}
