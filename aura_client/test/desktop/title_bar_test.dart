/// The IDE's title bar: logo, menus, "`<file>` — `<folder>` — AURA AI IDE", command search, the
/// layout toggles and, only when the app draws its own frame, the window buttons.
library;

import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/design_system/components/aura_command_palette.dart';
import 'package:aura_client/desktop/shell/title_bar.dart';
import 'package:aura_client/desktop/state/desktop_application_state.dart' show LayoutState;
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:aura_client/desktop/window/window_chrome.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

/// A window whose system title bar is hidden; records what was asked of it.
class _DrawnFrame implements WindowChrome {
  final calls = <String>[];

  @override
  bool get isCustom => true;

  @override
  Future<void> minimize() async => calls.add('minimize');

  @override
  Future<void> toggleMaximize() async => calls.add('maximize');

  @override
  Future<void> close(Future<void> Function() beforeClose) async {
    await beforeClose();
    calls.add('close');
  }

  @override
  Widget dragArea({required Widget child}) => KeyedSubtree(key: const Key('drag-area'), child: child);

  @override
  Widget resizeArea({required Widget child}) => child;
}

void main() {
  final harness = IdeAppHarness()..register();

  Finder windowButton(String label) => find.byTooltip(label);

  test('the title names the file and folder that are present, then the product', () {
    expect(ideWindowTitle(file: 'main.dart', folder: 'aura', product: 'AURA AI IDE'), 'main.dart — aura — AURA AI IDE');
    expect(ideWindowTitle(folder: 'aura', product: 'AURA AI IDE'), 'aura — AURA AI IDE');
    expect(ideWindowTitle(product: 'AURA AI IDE'), 'AURA AI IDE');
    expect(ideWindowTitle(file: '', folder: '', product: 'AURA AI IDE'), 'AURA AI IDE');
  });

  testWidgets('with the system title bar the menus show and the window buttons do not', (tester) async {
    await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
      for (final menu in const ['File', 'Edit', 'Selection', 'View', 'Go', 'Run', 'Terminal', 'Help']) {
        expect(find.widgetWithText(SubmenuButton, menu), findsOneWidget, reason: menu);
      }
      expect(find.byType(IdeTitleBar), findsOneWidget);
      expect(find.byType(WindowButtons), findsNothing);
    });
  });

  testWidgets('on the welcome page a screen reader finds the menus and the activity bar', (tester) async {
    final semantics = tester.ensureSemantics();
    await harness.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [windowChromeProvider.overrideWithValue(_DrawnFrame())],
      (router, container) async {
        await tester.pump();
        expect(find.bySemanticsLabel('File'), findsOneWidget);
        expect(find.bySemanticsLabel('Help'), findsOneWidget);
        expect(find.bySemanticsLabel('Explorer'), findsWidgets);
        expect(find.bySemanticsLabel('Close'), findsOneWidget);
        semantics.dispose();
      },
    );
  });

  testWidgets('a drawn frame has window buttons that drive the window, on the right', (tester) async {
    final frame = _DrawnFrame();
    await harness.withApp(
      tester,
      TargetPlatform.windows,
      overrides: [windowChromeProvider.overrideWithValue(frame)],
      (router, container) async {
        expect(find.byType(WindowButtons), findsOneWidget);
        expect(find.byKey(const Key('drag-area')), findsOneWidget);

        await tester.tap(windowButton('Minimize'));
        await tester.tap(windowButton('Maximize'));
        await tester.pump();
        expect(frame.calls, ['minimize', 'maximize']);

        final close = tester.getRect(windowButton('Close'));
        expect(close.right, tester.view.physicalSize.width);
      },
    );
  });

  testWidgets('in Arabic the window buttons stay on the physical right', (tester) async {
    await harness.withApp(
      tester,
      TargetPlatform.windows,
      locale: const Locale('ar'),
      overrides: [windowChromeProvider.overrideWithValue(_DrawnFrame())],
      (router, container) async {
        final buttons = tester.getRect(find.byType(WindowButtons));
        expect(buttons.right, tester.view.physicalSize.width);
      },
    );
  });

  testWidgets('at compact width the menus collapse into one button without overflow', (tester) async {
    await harness.withApp(
      tester,
      TargetPlatform.windows,
      size: const Size(640, 800),
      overrides: [windowChromeProvider.overrideWithValue(_DrawnFrame())],
      (router, container) async {
        expect(tester.takeException(), isNull);
        expect(find.text('Edit'), findsNothing);
        final menu = find.byTooltip('Application menu');
        expect(menu, findsOneWidget);

        await tester.tap(menu);
        await tester.pumpAndSettle();
        // Every menu is inside it.
        for (final title in const ['File', 'Edit', 'Selection', 'View', 'Go', 'Run', 'Help']) {
          expect(find.text(title), findsOneWidget, reason: title);
        }
        expect(tester.takeException(), isNull);
      },
    );
  });

  testWidgets('the chat toggle opens and closes the chat panel; Ctrl+L opens it', (tester) async {
    await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
      bool chatShown() => container.read(layoutNotifierProvider).showSecondarySidebar;
      expect(chatShown(), isFalse);

      await tester.tap(find.byTooltip('Show Chat'));
      await settle(tester);
      expect(chatShown(), isTrue);

      await tester.tap(find.byTooltip('Hide Chat'));
      await settle(tester);
      expect(chatShown(), isFalse);

      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyL);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await settle(tester);
      expect(chatShown(), isTrue);

      // Ctrl+L opens; it never closes what is already open. Ctrl+J still toggles.
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyL);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await settle(tester);
      expect(chatShown(), isTrue);
      await tester.sendKeyDownEvent(LogicalKeyboardKey.controlLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyJ);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.controlLeft);
      await settle(tester);
      expect(chatShown(), isFalse);
    });
  });

  testWidgets('the sidebar and panel toggles drive the layout', (tester) async {
    await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
      final layout = container.read(layoutNotifierProvider);
      expect(layout.showPrimarySidebar, isTrue);
      expect(layout.showBottomPanel, isFalse);

      await tester.tap(find.byTooltip('Hide Side Bar'));
      await tester.tap(find.byTooltip('Show Panel'));
      await settle(tester);

      expect(container.read(layoutNotifierProvider).showPrimarySidebar, isFalse);
      expect(container.read(layoutNotifierProvider).showBottomPanel, isTrue);
    });
  });

  // Between 520 and 900 px the chat floats over the content area, the sidebar included: showing
  // the sidebar underneath it would change nothing on screen.
  testWidgets('with the chat floating, the sidebar toggle closes it and shows the sidebar', (tester) async {
    await harness.withApp(tester, TargetPlatform.windows, size: const Size(800, 800), (router, container) async {
      LayoutState layout() => container.read(layoutNotifierProvider);

      await tester.tap(find.byTooltip('Hide Side Bar'));
      await settle(tester);
      expect(layout().showPrimarySidebar, isFalse);
      await tester.tap(find.byTooltip('Show Chat'));
      await settle(tester);
      expect(layout().showSecondarySidebar, isTrue);

      await tester.tap(find.byTooltip('Show Side Bar'));
      await settle(tester);
      expect(layout().showSecondarySidebar, isFalse);
      expect(layout().showPrimarySidebar, isTrue);
      expect(find.byTooltip('Hide Side Bar'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  });

  testWidgets('the command search opens the command palette', (tester) async {
    await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
      await tester.tap(find.byTooltip('Search commands (Ctrl+Shift+P)'));
      await tester.pumpAndSettle();
      expect(find.byType(AuraCommandPalette), findsOneWidget);
    });
  });

  group('the frame outside the IDE', () {
    Future<void> pumpFrame(WidgetTester tester, WindowChrome chrome, {required bool ideOnScreen}) async {
      tester.view.physicalSize = const Size(1200, 800);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(
        ProviderScope(
          overrides: [windowChromeProvider.overrideWithValue(chrome)],
          child: MaterialApp(
            theme: AuraThemeV2.engineerDark,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            builder: (context, child) => AppWindowFrame(ideOnScreen: ideOnScreen, child: child!),
            home: const Scaffold(body: Text('Sign in')),
          ),
        ),
      );
      await tester.pumpAndSettle();
    }

    testWidgets('a screen outside the IDE still has window buttons and a drag area', (tester) async {
      await pumpFrame(tester, _DrawnFrame(), ideOnScreen: false);
      expect(find.byType(WindowButtons), findsOneWidget);
      expect(find.byKey(const Key('drag-area')), findsOneWidget);
      expect(find.text('Sign in'), findsOneWidget);
    });

    testWidgets('a screen reader finds the frame window buttons over the page', (tester) async {
      final semantics = tester.ensureSemantics();
      await pumpFrame(tester, _DrawnFrame(), ideOnScreen: false);

      // The page's route blocks the semantics painted before it unless the page is its own
      // semantics container.
      expect(find.bySemanticsLabel('Close'), findsOneWidget);
      expect(find.bySemanticsLabel('Minimize'), findsOneWidget);
      semantics.dispose();
    });

    testWidgets('on the IDE the IDE title bar is the frame, so there is no second bar', (tester) async {
      await pumpFrame(tester, _DrawnFrame(), ideOnScreen: true);
      expect(find.byType(WindowButtons), findsNothing);
    });

    testWidgets('with the system title bar it adds nothing', (tester) async {
      await pumpFrame(tester, const _SystemFrame(), ideOnScreen: false);
      expect(find.byType(WindowButtons), findsNothing);
      expect(find.byKey(const Key('drag-area')), findsNothing);
    });
  });

  test('the IDE is /ide and the pages under it, nothing else', () {
    expect(isIdeLocation('/ide'), isTrue);
    expect(isIdeLocation('/ide/workspace'), isTrue);
    expect(isIdeLocation('/idea'), isFalse);
    expect(isIdeLocation('/login'), isFalse);
    expect(isIdeLocation('/you'), isFalse);
    expect(isIdeLocation(null), isFalse);
  });

  test('only Windows hides the system title bar', () {
    expect(hidesSystemTitleBar(TargetPlatform.windows), kDrawsOwnTitleBar);
    expect(hidesSystemTitleBar(TargetPlatform.linux), isFalse);
  });
}

class _SystemFrame implements WindowChrome {
  const _SystemFrame();

  @override
  bool get isCustom => false;

  @override
  Future<void> minimize() async {}

  @override
  Future<void> toggleMaximize() async {}

  @override
  Future<void> close(Future<void> Function() beforeClose) async {}

  @override
  Widget dragArea({required Widget child}) => child;

  @override
  Widget resizeArea({required Widget child}) => child;
}
