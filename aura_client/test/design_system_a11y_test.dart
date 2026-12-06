/// WP-04 (UI-004, UI-005, UI-006): colours painted on a status or brand fill, and actions
/// inside state views, must reach both the eye and assistive technology.
///
/// `aaTextPairs` (design_system_contrast_test) checks the palette's token pairs; these tests
/// check the *components* actually use them -- a passing pair nobody paints is no protection.
library;

import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/design_system/contrast.dart';
import 'package:aura_client/core/design_system/design_system.dart';

Widget _app(ThemeData theme, Widget child) => MaterialApp(theme: theme, home: Scaffold(body: child));

// Built lazily: AuraThemeV2 touches google_fonts, which needs the test binding first.
ThemeData _theme(String name) => name == 'light' ? AuraThemeV2.light : AuraThemeV2.dark;

void main() {
  group('AuraSnackbar text reads on every kind (UI-004)', () {
    for (final themeName in const ['light', 'dark']) {
      for (final kind in AuraSnackbarKind.values) {
        testWidgets('$themeName ${kind.name}: message and action >= 4.5:1', (tester) async {
          late BuildContext ctx;
          await tester.pumpWidget(_app(_theme(themeName), Builder(builder: (c) {
            ctx = c;
            return const SizedBox();
          })));
          AuraSnackbar.show(ctx, message: 'Saved', kind: kind, actionLabel: 'Undo', onAction: () {});
          await tester.pump();
          await tester.pump(const Duration(milliseconds: 400));

          final bar = tester.widget<SnackBar>(find.byType(SnackBar));
          final bg = bar.backgroundColor!;
          final text = tester.widget<Text>(find.text('Saved')).style?.color;
          expect(text, isNotNull, reason: 'the message colour must be set, not inherited');
          expect(contrastRatio(text!, bg), greaterThanOrEqualTo(4.5), reason: 'message on ${kind.name}');
          expect(contrastRatio(bar.action!.textColor!, bg), greaterThanOrEqualTo(4.5),
              reason: 'action label on ${kind.name}');
        });
      }
    }
  });

  group('AuraButton fills read (UI-005)', () {
    for (final themeName in const ['light', 'dark']) {
      for (final variant in [AuraButtonVariant.primary, AuraButtonVariant.destructive]) {
        testWidgets('$themeName ${variant.name}: label on fill >= 4.5:1', (tester) async {
          await tester.pumpWidget(_app(
            _theme(themeName),
            AuraButton(label: 'Go', variant: variant, onPressed: () {}),
          ));
          final fill = tester
              .widgetList<Material>(find.descendant(of: find.byType(AuraButton), matching: find.byType(Material)))
              .first
              .color!;
          final label = tester.widget<Text>(find.text('Go')).style!.color!;
          expect(contrastRatio(label, fill), greaterThanOrEqualTo(4.5));
        });
      }
    }
  });

  group('actions stay reachable by a screen reader (UI-006)', () {
    testWidgets('AuraEmptyState: Retry is a tappable button node, text is one label', (tester) async {
      final handle = tester.ensureSemantics();
      var retried = 0;
      await tester.pumpWidget(_app(
        AuraThemeV2.light,
        AuraEmptyState(
          icon: Icons.cloud_off,
          tone: AuraStateTone.error,
          title: 'Could not load',
          message: 'Try again.',
          actionLabel: 'Retry',
          onAction: () => retried++,
          secondaryActionLabel: 'Check connection',
          onSecondaryAction: () {},
        ),
      ));

      final retry = tester.getSemantics(find.bySemanticsLabel('Retry'));
      expect(retry.flagsCollection.isButton, isTrue);
      expect(retry.getSemanticsData().hasAction(SemanticsAction.tap), isTrue);
      // exactly once: the button's own label, not label + inner Text ("Retry Retry")
      expect(retry.label, 'Retry');
      expect(find.bySemanticsLabel('Check connection'), findsOneWidget);
      // the text is announced once, merged, with its tone
      expect(find.bySemanticsLabel('Error. Could not load. Try again.'), findsOneWidget);

      tester.semantics.tap(find.semantics.byLabel('Retry'));
      expect(retried, 1);
      handle.dispose();
    });

    testWidgets('AuraBanner: the action is a tappable button node, message is announced', (tester) async {
      final handle = tester.ensureSemantics();
      var reviewed = 0;
      await tester.pumpWidget(_app(
        AuraThemeV2.light,
        AuraBanner(
          icon: Icons.sync_problem,
          message: 'Sync paused',
          actionLabel: 'Review',
          onAction: () => reviewed++,
        ),
      ));

      final review = tester.getSemantics(find.bySemanticsLabel('Review'));
      expect(review.flagsCollection.isButton, isTrue);
      expect(find.bySemanticsLabel('Sync paused'), findsOneWidget);

      tester.semantics.tap(find.semantics.byLabel('Review'));
      expect(reviewed, 1);
      handle.dispose();
    });
  });
}
