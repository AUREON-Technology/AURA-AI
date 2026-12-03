// Enter sends and Shift+Enter breaks the line, where there is a hardware keyboard.
import 'package:aura_client/features/chat/presentation/widgets/enter_to_send.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('enterSendsMessage', () {
    test('desktop platforms and a wide browser window', () {
      expect(enterSendsMessage(width: 390, platform: TargetPlatform.windows, isWeb: false), isTrue);
      expect(enterSendsMessage(width: 390, platform: TargetPlatform.macOS, isWeb: false), isTrue);
      expect(enterSendsMessage(width: 390, platform: TargetPlatform.linux, isWeb: false), isTrue);
      expect(enterSendsMessage(width: 1200, isWeb: true), isTrue);
    });

    test('phones and a narrow browser window keep Enter as a line break', () {
      expect(enterSendsMessage(width: 390, platform: TargetPlatform.android, isWeb: false), isFalse);
      expect(enterSendsMessage(width: 390, platform: TargetPlatform.iOS, isWeb: false), isFalse);
      expect(enterSendsMessage(width: 390, isWeb: true), isFalse);
    });
  });

  group('EnterToSend', () {
    late TextEditingController controller;
    late int sends;

    Future<void> pump(WidgetTester tester, {bool enabled = true}) async {
      controller = TextEditingController();
      addTearDown(controller.dispose);
      sends = 0;
      await tester.pumpWidget(MaterialApp(
        home: Scaffold(
          body: EnterToSend(
            controller: controller,
            enabled: enabled,
            onSend: () => sends++,
            child: TextField(controller: controller, autofocus: true, minLines: 1, maxLines: 6),
          ),
        ),
      ));
      await tester.pump();
    }

    testWidgets('Enter sends once and inserts no line break', (tester) async {
      await pump(tester);
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(sends, 1);
      expect(controller.text, 'hello');
    });

    testWidgets('the numeric keypad Enter sends too', (tester) async {
      await pump(tester);
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyEvent(LogicalKeyboardKey.numpadEnter);
      await tester.pump();
      expect(sends, 1);
    });

    testWidgets('Shift+Enter does not send', (tester) async {
      await pump(tester);
      await tester.enterText(find.byType(TextField), 'hello');
      await tester.sendKeyDownEvent(LogicalKeyboardKey.shiftLeft);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.sendKeyUpEvent(LogicalKeyboardKey.shiftLeft);
      await tester.pump();
      expect(sends, 0);
    });

    testWidgets('other keys never send', (tester) async {
      await pump(tester);
      await tester.sendKeyEvent(LogicalKeyboardKey.keyA);
      await tester.sendKeyEvent(LogicalKeyboardKey.tab);
      expect(sends, 0);
    });

    testWidgets('turned off, Enter is left to the field', (tester) async {
      await pump(tester, enabled: false);
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(sends, 0);
    });

    testWidgets('while an input method is composing, Enter confirms the candidate and does not send', (tester) async {
      await pump(tester);
      controller.value = const TextEditingValue(
        text: 'مرحبا',
        selection: TextSelection.collapsed(offset: 5),
        composing: TextRange(start: 0, end: 5),
      );
      await tester.sendKeyEvent(LogicalKeyboardKey.enter);
      await tester.pump();
      expect(sends, 0);
    });
  });
}
