// ADR-085: a running command's output arrives as `tool_output` frames between its step frames.
// These pin the parsing, the per-step buffer and its cap, the ANSI colours, and the step list
// showing the output only while the step runs.
import 'package:aura_client/core/ai/online_agents/sse_agent_client.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/live_command_output.dart';
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/ansi_output.dart';
import 'package:aura_client/features/chat/presentation/widgets/step_messages.dart';
import 'package:aura_client/features/chat/presentation/widgets/tool_call_chip.dart';
import 'package:aura_client/l10n/l10n.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

const _base = TextStyle(color: Color(0xFF111111), fontSize: 12);

List<TextSpan> _spans(String text, {int? maxLines}) =>
    ansiSpans([AnsiSegment(text)], base: _base, colors: AnsiColors.dark, maxLines: maxLines);

String _plain(List<TextSpan> spans) => spans.map((s) => s.text ?? '').join();

void main() {
  group('tool_output frames', () {
    test('parse into a toolOutput event with tool, stream and text', () {
      final parser = SseFrameParser();
      final events = parser.feed(
        'event: step\ndata: {"type":"step","step_id":"s1","status":"running","tool":"run_command"}\n\n'
        'event: tool_output\ndata: {"type":"tool_output","tool":"run_command","stream":"stdout","data":"hello\\n"}\n\n'
        'event: tool_output\ndata: {"type":"tool_output","tool":"run_command","stream":"stderr","data":"oops"}\n\n',
      );
      expect(events.map((e) => e.kind), [SseEventKind.step, SseEventKind.toolOutput, SseEventKind.toolOutput]);
      expect(events[1].tool, 'run_command');
      expect(events[1].outputStream, 'stdout');
      expect(events[1].text, 'hello\n');
      expect(events[2].outputStream, 'stderr');
      expect(events[2].text, 'oops');
    });

    test('a frame split across chunks still parses; an unknown frame type stays unknown', () {
      final parser = SseFrameParser();
      expect(parser.feed('event: tool_output\ndata: {"type":"tool_output","tool":"run_'), isEmpty);
      final events = parser.feed('command","data":"x"}\n\nevent: something_new\ndata: {}\n\n');
      expect(events.first.kind, SseEventKind.toolOutput);
      expect(events.first.outputStream, 'stdout', reason: 'a missing stream reads as stdout');
      expect(events.last.kind, SseEventKind.unknown);
    });
  });

  group('LiveOutputBuffer', () {
    test('keeps at most maxChars, dropping the oldest text', () {
      final buffer = LiveOutputBuffer(maxChars: 10);
      buffer.append('abcdef');
      buffer.append('ghij', stderr: true);
      expect(buffer.text, 'abcdefghij');
      expect(buffer.truncated, isFalse);
      buffer.append('KLM', stderr: true);
      expect(buffer.text, 'defghijKLM');
      expect(buffer.length, 10);
      expect(buffer.truncated, isTrue);
      expect(buffer.chunks.last.stderr, isTrue);
      buffer.append('0123456789ABCDEF');
      expect(buffer.text, '6789ABCDEF');
      expect(buffer.chunks, hasLength(1));
    });

    test('the default cap is about 200 KB', () {
      final buffer = LiveOutputBuffer();
      final line = '${'x' * 99}\n';
      for (var i = 0; i < 3000; i++) {
        buffer.append(line);
      }
      expect(buffer.length, kLiveOutputMaxChars);
      expect(kLiveOutputMaxChars, 200 * 1024);
      expect(buffer.text.endsWith(line), isTrue);
    });

    test('the registry scopes buffers by reply and step and forgets a whole reply', () {
      final outputs = LiveCommandOutputs.instance;
      outputs.append('m1', 's1', 'one');
      outputs.append('m1', 's2', 'two');
      outputs.append('m2', 's1', 'other');
      expect(outputs.peek('m1', 's1')!.text, 'one');
      expect(outputs.peek('m2', 's1')!.text, 'other');
      outputs.clearStep('m1', 's1');
      expect(outputs.peek('m1', 's1'), isNull);
      outputs.clearScope('m1');
      expect(outputs.peek('m1', 's2'), isNull);
      expect(outputs.peek('m2', 's1'), isNotNull);
      outputs.clearScope('m2');
    });

    test('output goes to the newest running step of its tool', () {
      const steps = [
        TurnStep(stepId: 's1', status: 'succeeded', tool: 'run_command'),
        TurnStep(stepId: 's2', status: 'running', tool: 'run_command'),
        TurnStep(stepId: 's3', status: 'running', tool: 'read_file'),
      ];
      expect(liveOutputStep(steps, 'run_command')!.stepId, 's2');
      expect(liveOutputStep(steps, 'other')!.stepId, 's3');
      expect(liveOutputStep(const [TurnStep(stepId: 'a', status: 'succeeded')], 'run_command'), isNull);
    });
  });

  group('ANSI', () {
    test('colours and bold become styles, and the codes are not shown', () {
      final spans = _spans('plain \x1b[31mred\x1b[0m \x1b[1;92mbold green\x1b[39;22m back');
      expect(_plain(spans), 'plain red bold green back');
      final red = spans.firstWhere((s) => s.text == 'red');
      expect(red.style!.color, AnsiColors.dark.normal[1]);
      final green = spans.firstWhere((s) => s.text == 'bold green');
      expect(green.style!.color, AnsiColors.dark.bright[2]);
      expect(green.style!.fontWeight, FontWeight.w700);
      final back = spans.last;
      expect(back.style!.color, _base.color);
      expect(back.style!.fontWeight, isNot(FontWeight.w700));
    });

    test('other escape sequences are dropped, 256-colour arguments are not read as codes', () {
      final spans = _spans('a\x1b[2Kb\x1b]0;title\x07c\x1b[38;5;31md');
      expect(_plain(spans), 'abcd');
      expect(spans.last.style!.color, _base.color, reason: '31 here is a palette index, not red');
    });

    test('a lone carriage return rewrites its line; CRLF is a newline', () {
      expect(_plain(_spans('10%\r50%\r100%\ndone\r\n')), '100%\ndone\n');
      // Split across segments too.
      final spans = ansiSpans(
        const [AnsiSegment('a\r'), AnsiSegment('b\n'), AnsiSegment('c\r'), AnsiSegment('\nd')],
        base: _base,
        colors: AnsiColors.dark,
      );
      expect(_plain(spans), 'b\nc\nd');
    });

    test('only the last maxLines lines are kept, with the colour carried in', () {
      final spans = _spans('\x1b[34mone\ntwo\nthree\n', maxLines: 2);
      expect(_plain(spans), 'two\nthree\n');
      expect(spans.first.style!.color, AnsiColors.dark.normal[4]);
    });

    test('a stderr segment takes its default colour where no code sets one', () {
      const danger = Color(0xFFFF0000);
      final spans = ansiSpans(
        const [AnsiSegment('out '), AnsiSegment('err', defaultColor: danger)],
        base: _base,
        colors: AnsiColors.dark,
      );
      expect(spans.last.style!.color, danger);
    });
  });

  group('step list', () {
    Future<void> pump(WidgetTester tester, TurnStep step, {required bool live}) => tester.pumpWidget(
          MaterialApp(
            theme: AuraThemeV2.engineerDark,
            localizationsDelegates: AppLocalizations.localizationsDelegates,
            supportedLocales: AppLocalizations.supportedLocales,
            locale: const Locale('ar'),
            home: Scaffold(
              body: StepMessages(steps: [step], live: live, outputScope: 'msg-live'),
            ),
          ),
        );

    tearDown(() => LiveCommandOutputs.instance.clearScope('msg-live'));

    testWidgets('a running command shows its output as it arrives, left to right, without codes',
        (tester) async {
      const step = TurnStep(stepId: 's1', status: 'running', tool: 'run_command', command: 'npm test');
      await pump(tester, step, live: true);
      expect(find.byKey(const Key('live-terminal-output')), findsNothing, reason: 'nothing printed yet');

      LiveCommandOutputs.instance.append('msg-live', 's1', '\x1b[32mPASS\x1b[0m test/a.js\n');
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const Key('live-terminal-output')), findsOneWidget);
      final text = tester.widget<Text>(find.byKey(const Key('live-terminal-text')));
      expect(text.textSpan!.toPlainText(), 'PASS test/a.js\n');
      final dir = tester.element(find.byKey(const Key('live-terminal-text')));
      expect(Directionality.of(dir), TextDirection.ltr);
    });

    testWidgets('a finished step shows no live output', (tester) async {
      LiveCommandOutputs.instance.append('msg-live', 's1', 'left over');
      const step = TurnStep(stepId: 's1', status: 'succeeded', tool: 'run_command', command: 'ls');
      await pump(tester, step, live: true);
      expect(find.byKey(const Key('live-terminal-output')), findsNothing);
    });

    testWidgets('the background-command tools have their own titles', (tester) async {
      await pump(tester, const TurnStep(stepId: 'b', status: 'succeeded', tool: 'start_background_command', command: 'npm run dev'), live: true);
      final ar = lookupAppLocalizations(const Locale('ar'));
      expect(find.text(ar.chatStepStartedBackground), findsOneWidget);
      expect(find.text('\$ npm run dev'), findsOneWidget);
    });
  });

  testWidgets("the Engineer rows show a running call's output under its row", (tester) async {
    addTearDown(() => LiveCommandOutputs.instance.clearScope('msg-rows'));
    LiveCommandOutputs.instance.append('msg-rows', 's7', 'compiling\n');
    await tester.pumpWidget(MaterialApp(
      theme: AuraThemeV2.engineerDark,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: const Scaffold(
        body: ToolCallChips(
          toolCalls: [
            {'id': 's7', 'name': 'run_command', 'outcome': 'running'},
            {'id': 's8', 'name': 'start_background_command', 'outcome': 'done'},
          ],
          engineerRows: true,
          live: true,
          outputScope: 'msg-rows',
        ),
      ),
    ));
    expect(find.byKey(const Key('live-terminal-output')), findsOneWidget);
    expect(find.text('Started a background command'), findsOneWidget);
  });
}
