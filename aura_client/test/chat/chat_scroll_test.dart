// A streaming answer stays in view while the reader is at the bottom, and is left alone once they
// scroll up to read something earlier.
import 'package:aura_client/features/chat/presentation/chat_scroll.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

class _Growing extends StatefulWidget {
  const _Growing({super.key, required this.controller});
  final StickyBottomController controller;
  @override
  State<_Growing> createState() => _GrowingState();
}

class _GrowingState extends State<_Growing> {
  int lines = 40;

  void grow(int by) {
    setState(() => lines += by);
    widget.controller.followIfPinned();
  }

  @override
  Widget build(BuildContext context) => ListView(
        controller: widget.controller,
        children: [for (var i = 0; i < lines; i++) SizedBox(height: 40, child: Text('line $i'))],
      );
}

void main() {
  test('isPinnedToBottom', () {
    expect(isPinnedToBottom(920, 1000), isTrue);
    expect(isPinnedToBottom(1000, 1000), isTrue);
    expect(isPinnedToBottom(500, 1000), isFalse);
    expect(isPinnedToBottom(0, 0), isTrue);
  });

  Future<(StickyBottomController, GlobalKey<_GrowingState>)> pump(WidgetTester tester) async {
    final controller = StickyBottomController();
    addTearDown(controller.dispose);
    final key = GlobalKey<_GrowingState>();
    await tester.pumpWidget(MaterialApp(
      home: SizedBox(height: 400, child: _Growing(key: key, controller: controller)),
    ));
    return (controller, key);
  }

  testWidgets('at the bottom, growth is followed', (tester) async {
    final (c, key) = await pump(tester);
    c.position.jumpTo(c.position.maxScrollExtent);
    await tester.pump();
    expect(c.pinned, isTrue);

    key.currentState!.grow(10);
    await tester.pump();
    await tester.pump();
    expect(c.position.pixels, c.position.maxScrollExtent);
    expect(c.position.maxScrollExtent, greaterThan(1000));
  });

  testWidgets('scrolled up, growth leaves the reader where they are', (tester) async {
    final (c, key) = await pump(tester);
    c.position.jumpTo(c.position.maxScrollExtent);
    await tester.pump();
    c.position.jumpTo(200); // the reader scrolls up to re-read
    await tester.pump();
    expect(c.pinned, isFalse);

    key.currentState!.grow(10);
    await tester.pump();
    await tester.pump();
    expect(c.position.pixels, 200);
  });

  testWidgets('scrolling back to the bottom pins again', (tester) async {
    final (c, key) = await pump(tester);
    c.position.jumpTo(200);
    await tester.pump();
    expect(c.pinned, isFalse);

    c.position.jumpTo(c.position.maxScrollExtent);
    await tester.pump();
    expect(c.pinned, isTrue);

    key.currentState!.grow(5);
    await tester.pump();
    await tester.pump();
    expect(c.position.pixels, c.position.maxScrollExtent);
  });

  testWidgets('a message the reader sends scrolls to the end and pins', (tester) async {
    final (c, _) = await pump(tester);
    c.position.jumpTo(100);
    await tester.pump();
    expect(c.pinned, isFalse);

    c.scrollToEnd();
    await tester.pumpAndSettle();
    expect(c.position.pixels, c.position.maxScrollExtent);
    expect(c.pinned, isTrue);
  });
}
