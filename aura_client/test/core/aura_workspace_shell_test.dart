// The wide workspace shell and the status badge (UX Priority 1).
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget child) => MaterialApp(theme: AuraThemeV2.dark, home: Scaffold(body: child));

Widget _shell({required bool open}) => AuraWorkspaceShell(
      sidebar: const SizedBox(width: 260, child: Text('list')),
      center: const Text('conversation'),
      inspector: const Text('details'),
      inspectorOpen: open,
    );

void main() {
  testWidgets('the inspector shows only when open and the window has room', (tester) async {
    addTearDown(tester.view.reset);
    tester.view.devicePixelRatio = 1;

    tester.view.physicalSize = const Size(1280, 800);
    await tester.pumpWidget(_app(_shell(open: true)));
    expect(find.byKey(const ValueKey('aura-workspace-inspector')), findsOneWidget);
    expect(find.text('details'), findsOneWidget);

    await tester.pumpWidget(_app(_shell(open: false)));
    expect(find.text('details'), findsNothing);

    // Too narrow: the conversation keeps its width and the panel is not offered.
    tester.view.physicalSize = const Size(1000, 800);
    await tester.pumpWidget(_app(_shell(open: true)));
    expect(find.text('details'), findsNothing);
    expect(find.text('conversation'), findsOneWidget);
    expect(AuraWorkspaceShell.fitsInspector(1000), isFalse);
    expect(AuraWorkspaceShell.fitsInspector(1100), isTrue);
  });

  testWidgets('a status badge says its status in words and colours its dot by tone', (tester) async {
    await tester.pumpWidget(_app(const AuraStatusBadge(label: 'Needs approval', tone: AuraStatusTone.attention)));
    expect(find.text('Needs approval'), findsOneWidget);
    final context = tester.element(find.byType(AuraStatusBadge));
    final palette = AuraPalette.of(context);
    expect(AuraStatusBadge.colorFor(palette, AuraStatusTone.attention), palette.pending);
    expect(AuraStatusBadge.colorFor(palette, AuraStatusTone.danger), palette.danger);
    expect(AuraStatusBadge.colorFor(palette, AuraStatusTone.working), palette.info);
  });
}
