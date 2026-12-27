// Readable source cards, [n] markers and "About this answer" (2026-12-20).
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:aura_client/core/ai/chat_files/chat_files.dart' show ChatFileMode;
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/features/chat/data/answer_sources.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show latestAssistantMessageIdProvider;
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/presentation/widgets/answer_sources_view.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/features/chat/presentation/widgets/turn_status_row.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';

final _l10n = AppLocalizationsEn();

Widget _wrap(Widget child, {Locale locale = const Locale('en')}) => MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: child)),
    );

const _citations = [
  'doc-8634af49324d0e1d46b9@v1',
  'chat-file-dbd4dd91-4d3-h',
  'chat-file-dbd4dd91-4d3-0',
  'GD-001:117f2cc2d45f4d9d@v1 (chunk 41)',
  'GD-001:6dfe724dcbaf8ea0@v1 (chunk 31)',
];
const _answer = 'These details come from the Netflix screenshot you attached 【source=chat-file-dbd4dd91-4d3-0】. No more.';

const _serverSources = [
  TurnSource(n: 1, kind: 'chat_file', title: 'Netflix screenshot.jpg',
      refs: ['chat-file-dbd4dd91-4d3-h', 'chat-file-dbd4dd91-4d3-0'], cited: true),
  TurnSource(n: 2, kind: 'knowledge', title: 'Weekend watchlist', refs: ['doc-8634af49324d0e1d46b9@v1'], used: false),
  TurnSource(n: 3, kind: 'library', title: 'Film ratings explained',
      refs: ['GD-001:117f2cc2d45f4d9d@v1 (chunk 41)'], used: false),
];

void main() {
  group('answer_sources.dart', () {
    test('a copied source label becomes the number of its card', () {
      expect(rewriteSourceTags(_answer, _serverSources),
          'These details come from the Netflix screenshot you attached [1]. No more.');
    });

    test('a label for nothing that was read is dropped, plain text is untouched', () {
      expect(rewriteSourceTags('Fact 【source=nothing-here-x】.', _serverSources), 'Fact.');
      const plain = 'An array a[source] and a [1] the model wrote.';
      expect(rewriteSourceTags(plain, _serverSources), plain);
    });

    test('a plain source note the answer means is kept, only ids are dropped', () {
      for (final text in ['Rates rose 5% (source: WHO).', 'Prices fell (Source: reuters.com).']) {
        expect(rewriteSourceTags(text, _serverSources), text);
      }
      expect(rewriteSourceTags('Fact [source=chunk-12].', _serverSources), 'Fact.');
    });

    test('older answers get one card per file and per document, no ids as titles', () {
      final sources = legacySources(_citations, answer: _answer);
      expect(sources.where((s) => s.isChatFile), hasLength(1));
      expect(sources.first.isChatFile, isTrue);
      expect(sources.first.cited, isTrue);
      expect(sources.where((s) => s.kind == 'library'), hasLength(2));
      expect(sources.every((s) => s.title.isEmpty), isTrue);
      expect([for (final s in sources) s.n], [1, 2, 3, 4]);
    });

    test('cited sources and attached files show; the rest fold', () {
      final split = splitSources(_serverSources);
      expect(split.shown.map((s) => s.n), [1]);
      expect(split.folded.map((s) => s.n), [2, 3]);
    });

    test('a source the answer used shows without being cited; when none was, all fold', () {
      const used = TurnSource(n: 1, kind: 'knowledge', title: 'A', used: true);
      const unused = TurnSource(n: 2, kind: 'library', title: 'B', used: false);
      expect(splitSources(const [used, unused]).shown, [used]);
      expect(splitSources(const [used, unused]).folded, [unused]);
      expect(splitSources(const [unused]).shown, isEmpty);
      expect(splitSources(const [unused]).folded, [unused]);
    });

    test('an answer saved before `used`: own documents fold, public articles it never cited go', () {
      const own = TurnSource(n: 1, kind: 'knowledge', title: 'A');
      const public = TurnSource(n: 2, kind: 'library', title: 'B');
      const cited = TurnSource(n: 3, kind: 'library', title: 'C', cited: true);
      final split = splitSources(const [own, public, cited]);
      expect(split.shown, [cited]);
      expect(split.folded, [own]);
    });

    test('markers link to their card, never inside code', () {
      expect(linkSourceMarkers('Fact [1]. Code `a[1]`.', _serverSources), 'Fact [[1]](aura-source:1). Code `a[1]`.');
      expect(linkSourceMarkers('Fact [9].', _serverSources), 'Fact [9].');
    });

    test('sources survive the stored turn meta', () {
      final meta = TurnMeta.fromJson({'sources': [for (final s in _serverSources) s.toJson()]});
      final back = TurnMeta.decode(meta.encode());
      expect(back.sources.map((s) => s.title), ['Netflix screenshot.jpg', 'Weekend watchlist', 'Film ratings explained']);
      expect(back.sources.first.cited, isTrue);
      expect([for (final s in back.sources) s.used], [null, false, false]);
    });

    test('the whole wait survives the stored turn meta', () {
      expect(TurnMeta.decode(TurnMeta.fromJson(const {'elapsed_ms': 46012.5}).encode()).elapsedMs, 46012.5);
      expect(TurnMeta.fromJson(const {}).elapsedMs, isNull);
    });
  });

  group('AnswerSourcesView', () {
    testWidgets('shows the file by name and folds what was not used', (tester) async {
      await tester.pumpWidget(_wrap(const AnswerSourcesView(
        sources: _serverSources,
        chatFiles: [TurnChatFile(name: 'Netflix screenshot.jpg', mode: ChatFileMode.whole)],
      )));
      expect(find.text('Netflix screenshot.jpg'), findsOneWidget);
      expect(find.text('${_l10n.chatSourceAttachedToChat} · ${_l10n.chatSourceReadWhole}'), findsOneWidget);
      expect(find.text('Weekend watchlist'), findsNothing);
      expect(find.text(_l10n.chatSourcesMoreUnused(2)), findsOneWidget);
      await tester.tap(find.byKey(const Key('answer-sources-more')));
      await tester.pump();
      expect(find.text('Weekend watchlist'), findsOneWidget);
      expect(find.text('Film ratings explained'), findsOneWidget);
    });

    testWidgets('an answer that used nothing shows only the fold, without a heading', (tester) async {
      await tester.pumpWidget(_wrap(const AnswerSourcesView(
        sources: [TurnSource(n: 1, kind: 'library', title: 'Some article', used: false)],
      )));
      expect(find.text(_l10n.chatSourcesTitle), findsNothing);
      expect(find.text('Some article'), findsNothing);
      expect(find.text(_l10n.chatSourcesOnlyUnused(1)), findsOneWidget);
    });

    testWidgets('an older answer with only uncited public articles shows nothing', (tester) async {
      await tester.pumpWidget(_wrap(const AnswerSourcesView(
        sources: [TurnSource(n: 1, kind: 'library', title: 'Some article')],
      )));
      expect(find.byKey(const Key('answer-sources')), findsNothing);
    });

    testWidgets('an older answer shows words, not ids', (tester) async {
      await tester.pumpWidget(_wrap(AnswerSourcesView(sources: legacySources(_citations, answer: _answer))));
      expect(find.textContaining('chat-file-'), findsNothing);
      expect(find.textContaining('doc-'), findsNothing);
      expect(find.text(_l10n.chatSourceAttachedFile), findsOneWidget);
    });

    testWidgets('reads right to left in Arabic', (tester) async {
      await tester.pumpWidget(_wrap(const AnswerSourcesView(sources: _serverSources), locale: const Locale('ar')));
      await tester.pump();
      expect(find.text('Netflix screenshot.jpg'), findsOneWidget);
      expect(Directionality.of(tester.element(find.byKey(const Key('answer-sources')))), TextDirection.rtl);
    });
  });

  group('MessageBubble', () {
    testWidgets('the answer shows [1] instead of the raw label and one card for the file', (tester) async {
      final message = Message(
        id: 'a1',
        conversationId: 'c1',
        role: 'assistant',
        content: _answer,
        createdAt: DateTime.utc(2026, 12, 20),
        citationsJson: jsonEncode(_citations),
        turnMetaJson: const TurnMeta(sources: _serverSources).encode(),
      );
      await tester.pumpWidget(ProviderScope(
        overrides: [latestAssistantMessageIdProvider.overrideWith((ref, _) => Stream<String?>.value(null))],
        child: _wrap(MessageBubble(message: message, isUser: false)),
      ));
      await tester.pump();
      expect(find.textContaining('【source='), findsNothing);
      expect(find.textContaining('chat-file-'), findsNothing);
      expect(find.byType(AnswerSourceCard), findsOneWidget);
    });
  });

  group('TurnStatusRow', () {
    testWidgets('a turn that read a file shows one About row, not three notices', (tester) async {
      await tester.pumpWidget(_wrap(const TurnStatusRow(
        meta: TurnMeta(
          degraded: true,
          degradedReasons: ['tainted_context'],
          tainted: true,
          chatFiles: [TurnChatFile(name: 'Netflix screenshot.jpg', mode: ChatFileMode.whole)],
        ),
      )));
      expect(find.text(_l10n.chatTurnQuarantined), findsNothing);
      expect(find.text(_l10n.chatTurnReducedMode), findsNothing);
      expect(find.text(_l10n.chatTurnFilesRead(1)), findsNothing);
      expect(find.byKey(const Key('turn-about')), findsOneWidget);
      expect(find.textContaining(_l10n.chatAboutReadFilesShort(1)), findsOneWidget);
      expect(find.textContaining(_l10n.chatAboutActionsShort), findsNothing);
      await tester.tap(find.byKey(const Key('turn-about')));
      await tester.pumpAndSettle();
      expect(find.text(_l10n.chatAboutReadFilesTitle(1)), findsOneWidget);
      expect(find.text(_l10n.chatTurnQuarantined), findsNothing);
    });

    testWidgets('a held action keeps the untrusted warning as its own line', (tester) async {
      await tester.pumpWidget(_wrap(const TurnStatusRow(
        meta: TurnMeta(tainted: true, needsConfirmation: true),
      )));
      expect(find.text(_l10n.chatTurnQuarantined), findsOneWidget);
    });

    testWidgets('a backup model is named in the sheet', (tester) async {
      await tester.pumpWidget(_wrap(const TurnStatusRow(
        meta: TurnMeta(degraded: true, degradedReasons: ['provider_fallback']),
      )));
      await tester.tap(find.byKey(const Key('turn-about')));
      await tester.pumpAndSettle();
      expect(find.text(_l10n.chatAboutBackupTitle), findsOneWidget);
    });
  });
}
