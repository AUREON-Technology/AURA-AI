// An answer can be copied: the bubble has a Copy action that puts the text the bubble shows on
// the clipboard and says so.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/features/chat/data/chat_connection_error.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

Message _assistant(String content) => Message(
      id: 'a1',
      conversationId: 'conv-1',
      role: 'assistant',
      content: content,
      createdAt: DateTime.utc(2026, 11, 30, 12),
    );

Future<void> _pump(WidgetTester tester, Message message) async {
  tester.view.physicalSize = const Size(800, 1200);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await tester.pumpWidget(ProviderScope(
    child: MaterialApp(
      theme: AuraThemeV2.light,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: MessageBubble(message: message, isUser: false))),
    ),
  ));
  await tester.pump();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final en = lookupAppLocalizations(const Locale('en'));

  testWidgets('Copy puts the answer on the clipboard and confirms', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));

    await _pump(tester, _assistant('Run `alembic upgrade head`, then check health.'));
    await tester.tap(find.byTooltip(en.commonCopy));
    await tester.pump();

    expect(copied, 'Run `alembic upgrade head`, then check health.');
    expect(find.text(en.commonCopied), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    // Tearing the tree down cancels a drift stream, which schedules a zero-length timer.
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('an empty answer has nothing to copy', (tester) async {
    await _pump(tester, _assistant(''));
    expect(find.byTooltip(en.commonCopy), findsNothing);
    // Tearing the tree down cancels a drift stream, which schedules a zero-length timer.
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('a blocked answer copies the notice the user reads, not the internal marker', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));

    await _pump(tester, _assistant(kChatBlockedText));
    await tester.tap(find.byTooltip(en.commonCopy));
    await tester.pump();

    expect(copied, en.chatBlockedNotice);
    await tester.pump(const Duration(seconds: 5));
    // Tearing the tree down cancels a drift stream, which schedules a zero-length timer.
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('a code block shows its language and copies only its own code', (tester) async {
    String? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'] as String;
      return null;
    });
    addTearDown(() => tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, null));

    await _pump(tester, _assistant('Run this:\n\n```bash\nalembic upgrade head\ncurl /health/ready\n```\n\nThen check.'));

    expect(find.text('bash'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('chat-code-copy')));
    await tester.pump();

    expect(copied, 'alembic upgrade head\ncurl /health/ready');
    expect(find.text(en.commonCopied), findsOneWidget);
    await tester.pump(const Duration(seconds: 5));
    // Tearing the tree down cancels a drift stream, which schedules a zero-length timer.
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });

  testWidgets('code is set in a monospace stack, not Courier, and not in the warning colour', (tester) async {
    await _pump(tester, _assistant('```\nx = 1\n```'));
    final code = tester.widget<Text>(find.text('x = 1'));
    expect(code.style?.fontFamily, AuraTypography.monoFamily);
    expect(code.style?.fontFamilyFallback, AuraTypography.monoFallback);
    final palette = AuraPalette.light;
    expect(code.style?.color, isNot(palette.warning));
    // No language on the fence: the header keeps only the Copy button.
    expect(find.byKey(const ValueKey('chat-code-copy')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await tester.pump(const Duration(seconds: 1));
  });
}
