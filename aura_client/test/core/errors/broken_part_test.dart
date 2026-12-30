import 'package:aura_client/core/errors/broken_part.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  tearDown(() => setCurrentL10n(null));

  testWidgets('a part that fails to draw is replaced by words, and the rest of the page stays', (tester) async {
    final original = ErrorWidget.builder;
    showBrokenPartsInWords();
    try {
      await tester.pumpWidget(MaterialApp(
        home: Column(children: [
          const Text('the rest'),
          Expanded(child: Builder(builder: (_) => throw StateError('private text'))),
        ]),
      ));
      expect(tester.takeException(), isStateError);
      expect(find.text('the rest'), findsOneWidget);
      expect(find.text("This part couldn't be shown"), findsOneWidget);
      expect(find.textContaining('private text'), findsNothing);
    } finally {
      ErrorWidget.builder = original;
    }
  });

  for (final code in ['en', 'ar']) {
    testWidgets('it stands alone, above the app itself, in any space — $code', (tester) async {
      setCurrentL10n(lookupAppLocalizations(Locale(code)));
      // No MaterialApp, Theme, Directionality or MediaQuery around it.
      for (final size in [const Size(800, 600), const Size(120, 20), Size.zero]) {
        await tester.pumpWidget(Align(
          alignment: Alignment.topLeft,
          child: SizedBox.fromSize(size: size, child: const BrokenPart()),
        ));
        expect(tester.takeException(), isNull, reason: '$size');
      }
      await tester.pumpWidget(const UnconstrainedBox(child: BrokenPart()));
      expect(tester.takeException(), isNull, reason: 'unbounded');
      expect(Directionality.of(tester.element(find.byType(Text).first)),
          code == 'ar' ? TextDirection.rtl : TextDirection.ltr);
    });
  }
}
