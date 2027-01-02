// What a reply says about the web pages it read (2027-01-02, docs/plans/web-answer-evidence_plan.md): one
// notice when none opened, pages named in the steps, and source cards that open the page.
import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/design_system/aura_theme_v2.dart';
import 'package:aura_client/core/markdown/gated_markdown_link.dart';
import 'package:aura_client/features/chat/data/answer_sources.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show latestAssistantMessageIdProvider;
import 'package:aura_client/features/chat/data/turn_meta.dart';
import 'package:aura_client/features/chat/data/web_look.dart';
import 'package:aura_client/features/chat/presentation/widgets/incomplete_plan_notice.dart';
import 'package:aura_client/features/chat/presentation/widgets/message_bubble.dart';
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:aura_client/l10n/generated/app_localizations_ar.dart';
import 'package:aura_client/l10n/generated/app_localizations_en.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

final en = AppLocalizationsEn();
final ar = AppLocalizationsAr();
const _notice = "**AURA couldn't open any of these pages.** Check the pages yourself.";

Map<String, dynamic> _page(String site, String status, {double ms = 800}) =>
    {'ref': 'web-01', 'title': 'T', 'url': 'https://$site/a', 'site': site, 'status': status, 'elapsed_ms': ms};

/// The `done` frame of a turn that searched, tried [pages] and answered.
Map<String, dynamic> _done(List<Map<String, dynamic>> pages, {String? notice, int searches = 1}) => {
      'elapsed_ms': 11000,
      'degraded': true,
      'degraded_reasons': ['tool_failure'],
      'web': {'searches': searches, 'opened': 0, 'pages': pages, 'notice': ?notice},
      'steps': [
        {'step_id': 's1', 'kind': 'tool', 'tool': 'web_search', 'status': 'succeeded', 'elapsed_ms': 1200},
        {'step_id': 's2', 'kind': 'tool', 'tool': 'fetch_url', 'status': 'failed', 'label': 'Read', 'detail': 'refused'},
        {'step_id': 's3', 'kind': 'respond', 'status': 'succeeded'},
      ],
      'plan_summary': [
        {'id': 's1', 'kind': 'tool', 'status': 'succeeded', 'description': 'Search'},
        {'id': 's2', 'kind': 'tool', 'status': 'failed', 'description': 'Read'},
        {'id': 's3', 'kind': 'respond', 'status': 'succeeded', 'description': 'Answer'},
      ],
      'sources': [
        {'n': 1, 'kind': 'web', 'title': 'Crochet books', 'detail': 'books.example', 'refs': ['web-01'], 'cited': true,
          'used': true, 'url': 'https://books.example/a', 'site': 'books.example', 'opened': notice == null},
      ],
    };

Future<void> _show(WidgetTester tester, Map<String, dynamic> done, String content, {Locale? locale}) async {
  final message = Message(
    id: 'm1', conversationId: 'c1', role: 'assistant', content: content,
    createdAt: DateTime.utc(2027, 1, 2), turnMetaJson: TurnMeta.fromJson(done).encode(),
  );
  await tester.pumpWidget(ProviderScope(
    overrides: [latestAssistantMessageIdProvider.overrideWith((ref, _) => Stream<String?>.value(null))],
    child: MaterialApp(
      theme: AuraThemeV2.dark,
      locale: locale ?? const Locale('en'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: SingleChildScrollView(child: MessageBubble(message: message, isUser: false))),
    ),
  ));
  await tester.pump();
}

void main() {
  test('what the server says about the web survives being saved', () {
    final meta = TurnMeta.fromJson(_done([_page('a.example', 'opened'), _page('b.example', 'refused')]));
    final saved = TurnMeta.decode(meta.encode());
    expect(saved.web!.opened, 1);
    expect(saved.web!.shut.single.site, 'b.example');
    expect(saved.sources.single.url, 'https://books.example/a');
    expect(saved.sources.single.opened, isTrue);
    expect(saved.copyWith(revised: true).web, isNotNull);
  });

  test('an older reply keeps its notices, a newer one does not repeat them', () {
    final done = _done([_page('b.example', 'refused')]);
    final newer = TurnMeta.fromJson(done);
    final older = TurnMeta.fromJson({...done}..remove('web'));
    expect(showIncompletePlanNotice(newer, isStreaming: false), isFalse);
    expect(newer.reasonsToExplain, isEmpty);
    expect(showIncompletePlanNotice(older, isStreaming: false), isTrue);
    expect(older.reasonsToExplain, ['tool_failure']);
  });

  test('a tool that failed beside the pages is still told', () {
    final done = _done([_page('b.example', 'refused')]);
    final meta = TurnMeta.fromJson({
      ...done,
      'steps': [...done['steps'] as List, {'step_id': 's4', 'tool': 'calculator', 'status': 'failed'}],
      'plan_summary': [...done['plan_summary'] as List, {'id': 's4', 'kind': 'tool', 'status': 'failed'}],
    });
    expect(meta.reasonsToExplain, ['tool_failure']);
    expect(showIncompletePlanNotice(meta, isStreaming: false), isTrue);
  });

  test('a web label for a page that is not a source is dropped', () {
    expect(rewriteSourceTags('A [source=web-07].', const []), 'A.');
  });

  test('the notice is taken off only where it is the first line', () {
    const look = WebLook(notice: _notice);
    expect(look.withoutNotice('$_notice\n\nHello'), 'Hello');
    expect(look.withoutNotice('Hello'), 'Hello');
  });

  testWidgets('nothing opened: one notice, said once', (tester) async {
    await _show(tester, _done([_page('b.example', 'refused')], notice: _notice), '$_notice\n\nThese look closest [1].');
    expect(find.text(en.chatWebNoneOpenedTitle), findsOneWidget);
    expect(find.textContaining('Check the pages yourself', findRichText: true), findsNothing);
    expect(find.text(en.chatWebSearchedNoPage('11')), findsOneWidget);
    expect(find.text('books.example · ${en.chatWebPageSeenOnly}'), findsOneWidget);
    expect(find.byKey(const Key('step-messages-trouble')), findsNothing);
    expect(find.text(en.chatTurnToolFailed), findsNothing);
    expect(find.byType(IncompletePlanNotice), findsNothing);
    expect(find.byKey(const Key('web-shut-line')), findsNothing);
  });

  testWidgets('an address the person gave has its own words', (tester) async {
    await _show(tester, _done([_page('b.example', 'refused')], notice: _notice, searches: 0), '$_notice\n\nSorry.');
    expect(find.text(en.chatWebPageNotOpenedTitle), findsOneWidget);
    expect(find.text(en.chatWebNoPage('11')), findsOneWidget);
  });

  testWidgets('some opened: pages named in the steps, the refusal is one quiet line', (tester) async {
    await _show(tester, _done([_page('a.example', 'opened'), _page('b.example', 'refused')]), 'Two books fit [1].');
    expect(find.byKey(const Key('web-not-opened')), findsNothing);
    await tester.tap(find.text(en.chatWebSearchedAndRead(1, '11')));
    await tester.pump();
    expect(find.text('a.example'), findsOneWidget);
    expect(find.text(en.chatWebPageOpenedIn('0.8')), findsOneWidget);
    expect(find.text(en.chatWebPageRefused), findsOneWidget);
    expect(find.text('refused'), findsNothing);
    final shut = find.text(en.chatWebSitesRefused(1));
    await tester.ensureVisible(shut);
    await tester.tap(shut);
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('web-pages-sheet')), findsOneWidget);
  });

  testWidgets('a source opens its page only after showing the address', (tester) async {
    final opened = <Uri>[];
    final before = markdownLinkLauncher;
    markdownLinkLauncher = (uri) async => (opened..add(uri)).isNotEmpty;
    addTearDown(() => markdownLinkLauncher = before);
    await _show(tester, _done([_page('a.example', 'opened')]), 'A book [1].');
    await tester.ensureVisible(find.text('Crochet books'));
    await tester.tap(find.text('Crochet books'));
    await tester.pumpAndSettle();
    expect(find.text('https://books.example/a'), findsOneWidget);
    expect(opened, isEmpty);
    await tester.tap(find.byKey(const ValueKey('markdown-link-open')));
    await tester.pumpAndSettle();
    expect(opened, [Uri.parse('https://books.example/a')]);
  });

  testWidgets('Arabic, on a narrow phone', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    await _show(tester, _done([_page('a.example', 'opened'), _page('a-very-long-name.of-a-site.example', 'timeout')]),
        'كتابين مناسبين [1].', locale: const Locale('ar'));
    await tester.tap(find.text(ar.chatWebSearchedAndRead(1, '11')));
    await tester.pump();
    final site = tester.getTopLeft(find.text('a.example'));
    final ending = tester.getTopLeft(find.text(ar.chatWebPageOpenedIn('0.8')));
    expect(site.dx, greaterThan(ending.dx), reason: 'the site is on the right');
    expect(find.text(ar.chatWebPagesNotOpened(1)), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
