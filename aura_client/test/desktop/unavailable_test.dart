/// The one wrapper every not-yet-built control uses (IDE redesign, "Greyed items"): visible, not
/// actionable by pointer or keyboard, announced as unavailable, and explained on hover.
library;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/shell/unavailable.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  Future<void> pump(WidgetTester tester, {required VoidCallback onPressed, FocusNode? focusNode}) {
    return tester.pumpWidget(
      MaterialApp(
        theme: AuraThemeV2.dark,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: Center(
            child: AuraUnavailable(
              label: 'Connectors',
              child: TextButton(focusNode: focusNode, onPressed: onPressed, child: const Text('Connectors')),
            ),
          ),
        ),
      ),
    );
  }

  testWidgets('unavailable: visible, and a tap reaches nothing', (tester) async {
    var presses = 0;
    await pump(tester, onPressed: () => presses++);

    expect(find.text('Connectors'), findsOneWidget);
    await tester.tap(find.text('Connectors'), warnIfMissed: false);
    await tester.pumpAndSettle();

    expect(presses, 0);
  });

  testWidgets('unavailable: hovering says why', (tester) async {
    await pump(tester, onPressed: () {});
    expect(find.text('Not available yet'), findsNothing);

    final mouse = await tester.createGesture(kind: PointerDeviceKind.mouse);
    await mouse.addPointer(location: Offset.zero);
    addTearDown(mouse.removePointer);
    await mouse.moveTo(tester.getCenter(find.byType(AuraUnavailable)));
    await tester.pump(const Duration(seconds: 1)); // past the theme's hover delay
    await tester.pumpAndSettle();

    expect(find.text('Not available yet'), findsOneWidget);
  });

  testWidgets('unavailable: announced as a disabled button, by name, with no tap action', (tester) async {
    final handle = tester.ensureSemantics();
    await pump(tester, onPressed: () {});

    expect(
      tester.getSemantics(find.bySemanticsLabel('Connectors')),
      matchesSemantics(
        isButton: true,
        label: 'Connectors',
        tooltip: 'Not available yet',
        hasEnabledState: true,
        isEnabled: false,
      ),
    );
    handle.dispose();
  });

  testWidgets('unavailable: the child cannot take keyboard focus', (tester) async {
    final focusNode = FocusNode();
    addTearDown(focusNode.dispose);
    await pump(tester, onPressed: () {}, focusNode: focusNode);

    focusNode.requestFocus();
    await tester.pumpAndSettle();

    expect(focusNode.hasFocus, isFalse);
  });
}
