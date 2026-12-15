// A font that finishes loading after the menu bar is on screen (the app fetches its font on a
// fresh profile) used to leave the labels wrapped: Flutter's text keeps the width it reported for
// the old font, and the menu bar sizes every item by that width. The bar is now built again when
// the fonts change, which measures it afresh.
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'ide_app_harness.dart';

void main() {
  final harness = IdeAppHarness()..register();

  testWidgets('the menu bar is measured again when the fonts change', (tester) async {
    final l10n = lookupAppLocalizations(const Locale('en'));

    await harness.withApp(tester, TargetPlatform.windows, (router, container) async {
      final before = tester.renderObject(find.text(l10n.ideMenuFile));

      // What the engine tells the framework once a font that was still loading is ready.
      // ignore: invalid_use_of_protected_member
      await tester.binding.handleSystemMessage(<String, dynamic>{'type': 'fontsChange'});
      await settle(tester);

      expect(
        identical(tester.renderObject(find.text(l10n.ideMenuFile)), before),
        isFalse,
        reason: 'the label kept the width it had measured in the old font',
      );
    });
  });
}
