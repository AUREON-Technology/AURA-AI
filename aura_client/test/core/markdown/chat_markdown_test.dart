import 'dart:ui' show Brightness;

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/markdown/code_highlight.dart';
import 'package:aura_client/core/markdown/gated_markdown_link.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _app(Widget child, {ThemeData? theme}) => MaterialApp(
      theme: theme ?? AuraThemeV2.light,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

Widget _markdown(String data) => Builder(
      builder: (context) => MarkdownBody(
        data: data,
        onTapLink: (text, href, _) => openGatedMarkdownLink(context, text, href),
      ),
    );

void main() {
  group('highlightCode', () {
    final colors = chatSyntaxColors(AuraPalette.light, Brightness.light);

    test('colours a fenced language and keeps the text exactly', () {
      const code = 'final x = "hi"; // note\nreturn 42;';
      final spans = highlightCode(code, 'dart', colors)!;
      expect(spans.map((s) => s.text).join(), code);
      final keyword = spans.firstWhere((s) => s.text == 'final');
      expect(keyword.style?.color, EditorSyntaxColors.light.keyword);
      final comment = spans.firstWhere((s) => s.text!.contains('// note'));
      expect(comment.style?.color, AuraPalette.light.textSecondary);
    });

    test('understands a language by its alias', () {
      expect(isHighlightableLanguage('py'), isTrue);
      expect(isHighlightableLanguage('sh'), isTrue);
      expect(isHighlightableLanguage('csharp'), isTrue);
      expect(highlightCode('print(1)', 'Python', colors), isNotNull);
    });

    test('leaves an unknown or missing language plain, with no guessing', () {
      expect(highlightCode('select 1', '', colors), isNull);
      expect(highlightCode('x', 'cobol-2099', colors), isNull);
    });

    test('leaves a very long block plain', () {
      final code = 'a' * (maxHighlightedCodeLength + 1);
      expect(highlightCode(code, 'dart', colors), isNull);
    });
  });

  group('chat syntax colours read on the code block background', () {
    for (final entry in {
      'light': (AuraPalette.light, Brightness.light),
      'dark': (AuraPalette.dark, Brightness.dark),
    }.entries) {
      final (palette, brightness) = entry.value;
      for (final token in chatSyntaxColors(palette, brightness).entries) {
        test('${entry.key}: ${token.key} meets 4.5:1 on background', () {
          final ratio = contrastRatio(token.value, palette.background);
          expect(ratio, greaterThanOrEqualTo(4.5), reason: '${ratio.toStringAsFixed(2)}:1');
        });
      }
    }
  });

  group('ChatCodeBlock', () {
    testWidgets('highlights a named language', (tester) async {
      await tester.pumpWidget(_app(const ChatCodeBlock(language: 'dart', code: 'void main() {}', decoration: BoxDecoration())));
      expect(find.byKey(const ValueKey('chat-code-highlighted')), findsOneWidget);
    });

    testWidgets('shows an unnamed block plain', (tester) async {
      await tester.pumpWidget(_app(const ChatCodeBlock(language: '', code: 'just text', decoration: BoxDecoration())));
      expect(find.byKey(const ValueKey('chat-code-highlighted')), findsNothing);
      expect(find.text('just text'), findsOneWidget);
    });
  });

  group('openGatedMarkdownLink', () {
    final launched = <Uri>[];
    final original = markdownLinkLauncher;
    setUp(() {
      launched.clear();
      markdownLinkLauncher = (uri) async {
        launched.add(uri);
        return true;
      };
    });
    tearDown(() => markdownLinkLauncher = original);

    testWidgets('a tap shows the whole address and opens nothing yet', (tester) async {
      await tester.pumpWidget(_app(_markdown('[the docs](https://evil.example/p?d=secret)')));
      await tester.tap(find.text('the docs'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('markdown-link-dialog')), findsOneWidget);
      expect(find.text('https://evil.example/p?d=secret'), findsOneWidget);
      expect(launched, isEmpty);
    });

    testWidgets('Open launches the address the dialog showed', (tester) async {
      await tester.pumpWidget(_app(_markdown('[site](https://aureon.example/x)')));
      await tester.tap(find.text('site'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('markdown-link-open')));
      await tester.pumpAndSettle();
      expect(launched, [Uri.parse('https://aureon.example/x')]);
    });

    testWidgets('Cancel opens nothing', (tester) async {
      await tester.pumpWidget(_app(_markdown('[site](https://aureon.example/x)')));
      await tester.tap(find.text('site'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Cancel'));
      await tester.pumpAndSettle();
      expect(launched, isEmpty);
    });

    testWidgets('Copy puts the address on the clipboard', (tester) async {
      String? copied;
      tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String?;
        return null;
      });
      addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));
      await tester.pumpWidget(_app(_markdown('[site](https://aureon.example/x)')));
      await tester.tap(find.text('site'));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('markdown-link-copy')));
      await tester.pumpAndSettle();
      expect(copied, 'https://aureon.example/x');
      expect(launched, isEmpty);
    });

    testWidgets('a link with another scheme is never offered', (tester) async {
      await tester.pumpWidget(_app(_markdown('[run](file:///etc/passwd)')));
      await tester.tap(find.text('run'));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('markdown-link-dialog')), findsNothing);
      expect(find.text('Links like this are not opened from an answer.'), findsOneWidget);
      expect(launched, isEmpty);
    });
  });
}
