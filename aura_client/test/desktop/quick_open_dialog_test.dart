// IDE-4: Ctrl/Cmd+P quick open could only be finished with the mouse. Up and Down now move the
// highlighted result, Enter opens it, Escape closes the dialog, and the shortcut it names is the
// platform's (Cmd on macOS).
import 'dart:io';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/desktop/editor/quick_open_dialog.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  late Directory root;

  setUp(() {
    root = Directory.systemTemp.createTempSync('quick_open_test');
    // Different scores for '.dart' (an earlier match ranks higher), so the order is fixed.
    for (final name in ['a.dart', 'bb.dart', 'ccc.dart', 'notes.txt']) {
      File('${root.path}${Platform.pathSeparator}$name').writeAsStringSync('');
    }
  });

  tearDown(() => root.deleteSync(recursive: true));

  /// Opens the dialog the way the shell does, and returns the files it was asked to open.
  Future<List<String>> openDialog(WidgetTester tester, {TargetPlatform? platform}) async {
    final opened = <String>[];
    final theme = AuraThemeV2.engineerDark;
    await tester.pumpWidget(
      ProviderScope(
        child: MaterialApp(
          theme: platform == null ? theme : theme.copyWith(platform: platform),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => showDialog<void>(
                  context: context,
                  builder: (_) => QuickOpenDialog(workspaceRoot: root.path, onOpenFile: opened.add),
                ),
                child: const Text('open'),
              ),
            ),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 300));
    return opened;
  }

  Future<void> type(WidgetTester tester, String query) async {
    await tester.enterText(find.byKey(const Key('quick-open-field')), query);
    await tester.pump();
  }

  Future<void> press(WidgetTester tester, LogicalKeyboardKey key) async {
    await tester.sendKeyEvent(key);
    await tester.pump();
  }

  Future<void> submit(WidgetTester tester) async {
    await tester.testTextInput.receiveAction(TextInputAction.done);
    // Let the dialog's closing transition finish.
    await tester.pumpAndSettle();
  }

  bool isHighlighted(WidgetTester tester, String file) => find
      .ancestor(
        of: find.text(file),
        matching: find.byWidgetPredicate((w) => w is Semantics && w.properties.selected == true),
      )
      .evaluate()
      .isNotEmpty;

  testWidgets('Enter opens the best match without touching the mouse', (tester) async {
    final opened = await openDialog(tester);
    await type(tester, '.dart');
    expect(isHighlighted(tester, 'a.dart'), isTrue);

    await submit(tester);
    expect(opened, ['a.dart']);
    expect(find.byType(QuickOpenDialog), findsNothing);
  });

  testWidgets('Down and Up move the highlight, and Enter opens the highlighted file', (tester) async {
    final opened = await openDialog(tester);
    await type(tester, '.dart');

    await press(tester, LogicalKeyboardKey.arrowDown);
    expect(isHighlighted(tester, 'bb.dart'), isTrue);
    expect(isHighlighted(tester, 'a.dart'), isFalse);

    await press(tester, LogicalKeyboardKey.arrowDown);
    await press(tester, LogicalKeyboardKey.arrowDown);
    expect(isHighlighted(tester, 'ccc.dart'), isTrue, reason: 'stops at the last result');

    await press(tester, LogicalKeyboardKey.arrowUp);
    expect(isHighlighted(tester, 'bb.dart'), isTrue);

    await submit(tester);
    expect(opened, ['bb.dart']);
  });

  testWidgets('typing again starts from the best match', (tester) async {
    await openDialog(tester);
    await type(tester, '.dart');
    await press(tester, LogicalKeyboardKey.arrowDown);
    await type(tester, 'dart');
    expect(isHighlighted(tester, 'a.dart'), isTrue);
  });

  testWidgets('Enter with no match does nothing', (tester) async {
    final opened = await openDialog(tester);
    await type(tester, 'zzz');
    await submit(tester);
    expect(opened, isEmpty);
    expect(find.byType(QuickOpenDialog), findsOneWidget);
  });

  testWidgets('Escape closes the dialog without opening anything', (tester) async {
    final opened = await openDialog(tester);
    await type(tester, '.dart');
    await press(tester, LogicalKeyboardKey.escape);
    await tester.pump(const Duration(milliseconds: 300));
    expect(find.byType(QuickOpenDialog), findsNothing);
    expect(opened, isEmpty);
  });

  testWidgets('names Ctrl+P, and Cmd+P on macOS', (tester) async {
    await openDialog(tester, platform: TargetPlatform.linux);
    expect(find.text('Quick open (Ctrl+P)'), findsOneWidget);
    expect(find.textContaining('Cmd'), findsNothing);
  });

  testWidgets('names Cmd+P on macOS', (tester) async {
    await openDialog(tester, platform: TargetPlatform.macOS);
    expect(find.text('Quick open (Cmd+P)'), findsOneWidget);
  });
}
