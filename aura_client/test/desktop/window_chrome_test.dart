/// The desktop IDE's window setup: window management can only add to the system window, never
/// take it away. A plugin that fails or hangs leaves the system title bar; every close request
/// backs up unsaved buffers and then ends with the window closed, whatever goes wrong on the way.
library;

import 'dart:async';
import 'dart:io';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/window/window_chrome.dart' hide initWindowChrome;
import 'package:aura_client/desktop/window/window_chrome_io.dart';
import 'package:aura_client/desktop/window/window_chrome_stub.dart' show SystemWindowChrome;
import 'package:aura_client/main.dart' show flushUnsavedBuffers;
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/desktop/shell/title_bar.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:drift/native.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:window_manager/window_manager.dart' show DragToMoveArea, ResizeEdge;

/// Records what the chrome asks of the window; any named call can be made to throw or hang.
class FakeWindowPlugin implements WindowPlugin {
  FakeWindowPlugin({this.failing = const {}, this.hanging = const {}, List<String>? log})
      : log = log ?? [];

  final Set<String> failing;
  final Set<String> hanging;
  final List<String> log;

  bool preventsClose = false;
  bool titleBarHidden = false;
  bool maximized = false;
  void Function()? closeHandler;
  void Function(bool maximized)? maximizedHandler;

  @override
  void setMaximizedHandler(void Function(bool maximized)? handler) => maximizedHandler = handler;

  Future<void> _call(String name, [void Function()? effect]) {
    if (failing.contains(name)) return Future.error(StateError('$name failed'));
    if (hanging.contains(name)) return Completer<void>().future;
    effect?.call();
    return Future.value();
  }

  @override
  Future<void> ensureInitialized() => _call('ensureInitialized');

  @override
  void setCloseHandler(void Function()? handler) => closeHandler = handler;

  @override
  Future<void> setPreventClose(bool prevent) =>
      _call(prevent ? 'preventClose' : 'allowClose', () => preventsClose = prevent);

  @override
  Future<void> setTitleBarHidden(bool hidden) =>
      _call(hidden ? 'hideTitleBar' : 'showTitleBar', () => titleBarHidden = hidden);

  @override
  Future<void> minimize() => _call('minimize', () => log.add('minimize'));

  @override
  Future<bool> isMaximized() async => maximized;

  @override
  Future<void> maximize() => _call('maximize', () => maximized = true);

  @override
  Future<void> unmaximize() => _call('unmaximize', () => maximized = false);

  @override
  Future<void> startResizing(ResizeEdge edge) => _call('resize', () => log.add('resize:${edge.name}'));

  @override
  Future<void> destroy() => _call('destroy', () => log.add('close'));
}

/// The test binding answers a framework exit request (`ServicesBinding.exitApplication`) with
/// this error instead of ending the process.
final Matcher _exitRequested = isA<FlutterError>()
    .having((error) => error.message, 'message', contains('application exit request'));

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => debugDefaultTargetPlatformOverride = TargetPlatform.windows);
  tearDown(() => debugDefaultTargetPlatformOverride = null);

  /// testWidgets checks that the platform override is gone before tearDown runs.
  void chromeTest(String name, Future<void> Function(WidgetTester tester) body) {
    testWidgets(name, (tester) async {
      try {
        await body(tester);
      } finally {
        debugDefaultTargetPlatformOverride = null;
      }
    });
  }

  group('initWindowChrome', () {
    for (final step in ['ensureInitialized', 'preventClose', 'hideTitleBar']) {
      test('a failing window plugin yields the system title bar ($step)', () async {
        final plugin = FakeWindowPlugin(failing: {step});

        final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);
        await pumpEventQueue();

        expect(chrome.isCustom, isFalse);
        expect(plugin.preventsClose, isFalse, reason: 'the system close button works again');
        expect(plugin.titleBarHidden, isFalse);
        expect(plugin.closeHandler, isNull);
      });
    }

    chromeTest('a hanging window plugin does not hold up startup', (tester) async {
      final plugin = FakeWindowPlugin(hanging: {'preventClose'});
      WindowChrome? chrome;
      unawaited(initWindowChrome(plugin: plugin).then((value) => chrome = value));

      await tester.pump(const Duration(seconds: 3));

      expect(chrome?.isCustom, isFalse);
      expect(plugin.preventsClose, isFalse);
    });

    test('a window that cannot be released after a failure still closes on request', () async {
      final plugin = FakeWindowPlugin(failing: {'hideTitleBar', 'allowClose'});
      final log = plugin.log;

      final chrome = await initWindowChrome(
        plugin: plugin,
        hideSystemTitleBar: true,
        beforeClose: () async => log.add('flush'),
      );
      await pumpEventQueue();
      expect(chrome.isCustom, isFalse);
      expect(plugin.preventsClose, isTrue);

      plugin.closeHandler!();
      await pumpEventQueue();

      expect(log, ['flush', 'close']);
    });

    test('the system title bar stays unless the app draws its own', () async {
      final plugin = FakeWindowPlugin();

      final chrome = await initWindowChrome(plugin: plugin);

      expect(chrome.isCustom, isFalse);
      expect(plugin.titleBarHidden, isFalse);
      expect(plugin.preventsClose, isTrue, reason: 'the close button still backs up first');
    });

    test('an app that draws its own title bar hides the system one', () async {
      final plugin = FakeWindowPlugin();

      final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);

      expect(chrome.isCustom, isTrue);
      expect(plugin.titleBarHidden, isTrue);
    });

    test('anything but the desktop IDE leaves the window alone', () async {
      for (final platform in [TargetPlatform.android, TargetPlatform.iOS, TargetPlatform.macOS]) {
        debugDefaultTargetPlatformOverride = platform;
        final plugin = FakeWindowPlugin(failing: {'ensureInitialized'});

        final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);

        expect(chrome, isA<SystemWindowChrome>(), reason: '$platform');
        expect(plugin.closeHandler, isNull, reason: '$platform');
      }
    });

    test('with no window plugin at all it falls back instead of throwing', () async {
      final chrome = await initWindowChrome(hideSystemTitleBar: true);

      expect(chrome.isCustom, isFalse);
    });
  });

  group('closing', () {
    test('close runs beforeClose to completion before closing', () async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin);
      final flushed = Completer<void>();

      final closing = chrome.close(() async {
        await flushed.future;
        plugin.log.add('flush');
      });
      await pumpEventQueue();
      expect(plugin.log, isEmpty);

      flushed.complete();
      await closing;
      expect(plugin.log, ['flush', 'close']);
    });

    test('close still closes when beforeClose throws', () async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin);

      await chrome.close(() async => throw StateError('disk full'));
      expect(plugin.log, ['close']);
    });

    test('close still closes when beforeClose throws before returning a future', () async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin);

      await chrome.close(() => throw StateError('no database'));
      expect(plugin.log, ['close']);
    });

    chromeTest('close still closes when beforeClose takes over 2 s', (tester) async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin);

      unawaited(chrome.close(() => Completer<void>().future));
      await tester.pump(const Duration(milliseconds: 1999));
      expect(plugin.log, isEmpty);

      await tester.pump(const Duration(milliseconds: 2));
      expect(plugin.log, ['close']);
    });

    test('the system close button runs the same path', () async {
      final plugin = FakeWindowPlugin();
      await initWindowChrome(plugin: plugin, beforeClose: () async => plugin.log.add('flush'));

      plugin.closeHandler!();
      await pumpEventQueue();

      expect(plugin.log, ['flush', 'close']);
    });

    test('a second close request while closing does nothing more', () async {
      // Linux sends another close event from inside destroy.
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(
        plugin: plugin,
        beforeClose: () async => plugin.log.add('flush'),
      );

      plugin.closeHandler!();
      plugin.closeHandler!();
      await chrome.close(() async => plugin.log.add('flush'));
      plugin.closeHandler!();
      await pumpEventQueue();

      expect(plugin.log, ['flush', 'close']);
    });

    test('a window the plugin cannot destroy is closed by exiting the app', () async {
      final plugin = FakeWindowPlugin(failing: {'destroy'});
      final chrome = await initWindowChrome(plugin: plugin);

      await expectLater(chrome.close(() async {}), throwsA(_exitRequested));
      await pumpEventQueue();

      expect(plugin.preventsClose, isFalse);
    });

    chromeTest('a destroy that hangs is also followed by exiting the app', (tester) async {
      final plugin = FakeWindowPlugin(hanging: {'destroy'});
      final chrome = await initWindowChrome(plugin: plugin);

      Object? exit;
      unawaited(chrome.close(() async {}).catchError((Object error) => exit = error));
      await tester.pump(const Duration(seconds: 3));

      expect(exit, _exitRequested);
    });

    test('without window management, close backs up and then exits the app', () async {
      var flushed = false;

      await expectLater(
        const SystemWindowChrome().close(() async {
          await Future<void>.delayed(Duration.zero);
          flushed = true;
        }),
        throwsA(_exitRequested),
      );

      expect(flushed, isTrue);
    });

    test('without window management, a failing beforeClose does not stop the exit', () async {
      await expectLater(
        const SystemWindowChrome().close(() async => throw StateError('disk full')),
        throwsA(_exitRequested),
      );
    });
  });

  group('Windows runner', () {
    // `windowManager.destroy` and `ServicesBinding.exitApplication` only post a quit message,
    // leaving the window alive. Left to the C++ destructors, after COM has shut down, it takes
    // the process down with an access violation in flutter_windows.dll. No Dart test can run
    // the runner, so this holds the line in the source.
    test('destroys the window after the message loop and before COM shuts down', () {
      final runner = File('windows/runner/main.cpp').readAsStringSync();
      final loop = runner.indexOf('::GetMessage(');
      final destroy = runner.indexOf('window.Destroy();');
      final comDown = runner.indexOf('::CoUninitialize();');

      expect(loop, isNonNegative);
      expect(destroy, greaterThan(loop));
      expect(comDown, greaterThan(destroy));
    });
  });

  group('window buttons', () {
    test('minimize, and maximize toggles back to restore', () async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);

      await chrome.minimize();
      expect(plugin.log, ['minimize']);
      await chrome.toggleMaximize();
      expect(plugin.maximized, isTrue);
      await chrome.toggleMaximize();
      expect(plugin.maximized, isFalse);
    });

    test('a button whose plugin call fails does not throw', () async {
      final plugin = FakeWindowPlugin(failing: {'minimize', 'maximize'});
      final chrome = await initWindowChrome(plugin: plugin);

      await chrome.minimize();
      await chrome.toggleMaximize();
    });

    test('the drag area moves the window only when the app draws the title bar', () async {
      const child = SizedBox();
      final custom = await initWindowChrome(plugin: FakeWindowPlugin(), hideSystemTitleBar: true);
      final system = await initWindowChrome(plugin: FakeWindowPlugin());

      expect(custom.dragArea(child: child), isA<DragToMoveArea>());
      expect(system.dragArea(child: child), same(child));
      expect(const SystemWindowChrome().dragArea(child: child), same(child));
    });

    test('only a hidden title bar adds the resize area', () async {
      const child = SizedBox();
      final custom = await initWindowChrome(plugin: FakeWindowPlugin(), hideSystemTitleBar: true);
      final system = await initWindowChrome(plugin: FakeWindowPlugin());

      expect(custom.resizeArea(child: child), isNot(same(child)));
      expect(system.resizeArea(child: child), same(child));
      expect(const SystemWindowChrome().resizeArea(child: child), same(child));
    });

    test('the provider default is the system title bar', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);

      expect(container.read(windowChromeProvider).isCustom, isFalse);
    });
  });

  group('the top resize strip', () {
    /// The real frame of a screen outside the IDE, around the real resize area.
    Future<void> pumpFramed(WidgetTester tester, WindowChrome chrome, {Locale locale = const Locale('en')}) async {
      tester.view.physicalSize = const Size(1200, 800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [windowChromeProvider.overrideWithValue(chrome)],
          child: MaterialApp(
            theme: AuraThemeV2.engineerDark,
            locale: locale,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            builder: (context, child) => AppWindowFrame(ideOnScreen: false, child: child!),
            home: const Scaffold(body: Text('page')),
          ),
        ),
      );
      await tester.pump();
    }

    // The frame above the navigator has no overlay for tooltips: the buttons are found by icon.
    Offset topOf(WidgetTester tester, String button) =>
        Offset(tester.getCenter(find.byIcon(button == 'Close' ? Icons.close : Icons.crop_square)).dx, 1);

    // The window buttons are on the physical right in both languages, and so is the gap in the
    // strip; Arabic must not mirror it onto them.
    for (final locale in const [Locale('en'), Locale('ar')]) {
      final lang = locale.languageCode;
      for (final maximized in [false, true]) {
        final state = maximized ? 'maximised' : 'restored';
        chromeTest('$lang, $state: a click on the top pixel of Close closes the window', (tester) async {
          final plugin = FakeWindowPlugin()..maximized = maximized;
          final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);
          await pumpFramed(tester, chrome, locale: locale);

          await tester.tapAt(topOf(tester, 'Close'));
          await tester.pump(const Duration(milliseconds: 50));

          expect(plugin.log, contains('close'));
        });

        chromeTest('$lang, $state: a click on the top pixel of Maximize reaches it', (tester) async {
          final plugin = FakeWindowPlugin()..maximized = maximized;
          final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);
          await pumpFramed(tester, chrome, locale: locale);

          await tester.tapAt(topOf(tester, 'Maximize'));
          await tester.pump(const Duration(milliseconds: 50));

          expect(plugin.maximized, !maximized);
        });
      }

      chromeTest('$lang: dragging the top edge resizes from the top; the top-left corner from there',
          (tester) async {
        final plugin = FakeWindowPlugin();
        final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);
        await pumpFramed(tester, chrome, locale: locale);

        await tester.dragFrom(const Offset(600, 1), const Offset(0, -30));
        await tester.dragFrom(const Offset(1, 1), const Offset(-30, -30));
        await tester.pump();

        expect(plugin.log.where((e) => e.startsWith('resize:')), ['resize:top', 'resize:topLeft']);
      });
    }

    chromeTest('the strip resizes a restored window and is gone while it is maximised', (tester) async {
      final plugin = FakeWindowPlugin();
      final chrome = await initWindowChrome(plugin: plugin, hideSystemTitleBar: true);
      await pumpFramed(tester, chrome);
      expect(find.byKey(kTopResizeStripKey), findsOneWidget);

      // The window reports being maximised (double click on the title, Win+Up, the button).
      plugin.maximizedHandler!(true);
      await tester.pump();
      expect(find.byKey(kTopResizeStripKey), findsNothing);

      plugin.maximizedHandler!(false);
      await tester.pump();
      expect(find.byKey(kTopResizeStripKey), findsOneWidget);
    });
  });

  group('flushUnsavedBuffers', () {
    test('backs up an edit still waiting for its timer', () async {
      await EncryptionService.init();
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      final container = ProviderContainer(overrides: [databaseProvider.overrideWithValue(db)]);
      addTearDown(container.dispose);
      final editor = container.read(editorNotifierProvider.notifier);
      await editor.openTab(tabId: 'tab-1', path: 'lib/main.dart', workspaceId: 'ws-1');
      editor.setContent('tab-1', 'v1');
      editor.setContent('tab-1', 'v1 + unsaved');
      await editor.markDirty('tab-1', true);

      await flushUnsavedBuffers(container);

      expect(await db.select(db.desktopUnsavedBuffers).get(), hasLength(1));
    });

    test('does not create an editor that was never opened', () async {
      final container = ProviderContainer();
      addTearDown(container.dispose);

      await flushUnsavedBuffers(container);

      expect(container.exists(editorNotifierProvider), isFalse);
    });
  });
}
