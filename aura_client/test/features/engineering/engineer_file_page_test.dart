// Phone spec 6.4 (WP-06, FR-006): the file view. Changes (diff, copy, counts) and Full file tabs,
// Ask Aura about the change, and Undo only where the server offers it (a cloud session's file).

import 'dart:convert';

import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/data/engineer_file_repository.dart';
import 'package:aura_client/features/engineering/presentation/cloud_session_page.dart' show CloudSessionStart;
import 'package:aura_client/features/engineering/presentation/engineer_file_page.dart';
import 'package:aura_client/features/engineering/presentation/engineer_remote_session_page.dart' show RemoteSessionStart;
import 'package:aura_client/l10n/generated/app_localizations.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

AppLocalizations _l(String code) => lookupAppLocalizations(Locale(code));

class _DirectApi extends AuraApiClient {
  _DirectApi(super.ref, this._client);

  final http.Client _client;

  @override
  Future<http.Response> request({
    required String method,
    required String path,
    Map<String, dynamic>? body,
    String? correlationId,
    Duration? timeout,
    String? idempotencyKey,
  }) async {
    final request = http.Request(method, Uri.parse('http://test.invalid$path'));
    if (body != null) request.body = jsonEncode(body);
    return http.Response.fromStream(await _client.send(request));
  }
}

class _Repo implements EngineerFileRepository {
  _Repo(this.file);

  EngineerFile file;
  UndoRefusal? refuse;
  final undone = <(String, String)>[];

  @override
  Future<EngineerFile> load(EngineerFileTarget target) async => file;

  @override
  Future<void> undoCloud(String sessionId, String path) async {
    if (refuse != null) throw UndoRefused(refuse!);
    undone.add((sessionId, path));
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

const _diff = '@@ -1,2 +1,3 @@\n context\n-old line\n+new line\n+another line\n';

void main() {
  group('repository', () {
    ProviderContainer containerFor(http.Client client) {
      final container = ProviderContainer(overrides: [
        auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client)),
      ]);
      addTearDown(container.dispose);
      return container;
    }

    test('a cloud file keeps its content and whether Undo is offered; an asleep workspace has no file', () async {
      final requests = <String>[];
      final client = MockClient((request) async {
        requests.add('${request.method} ${request.url.path}?${request.url.query}');
        if (request.url.queryParameters['path'] == 'asleep.js') {
          return http.Response(jsonEncode({'workspace': {'state': 'asleep'}, 'file': null}), 200);
        }
        return http.Response(
          jsonEncode({
            'workspace': {'state': 'ready'},
            'file': {
              'path': 'src/a.js', 'status': 'modified', 'state': 'uncommitted', 'added': 3, 'removed': 1,
              'diff': _diff, 'content': 'const a = 1;\n', 'truncated': false, 'withheld': null, 'undoable': true,
            },
          }),
          200,
        );
      });
      final repo = containerFor(client).read(engineerFileRepositoryProvider);

      final file = await repo.load(const EngineerFileTarget.cloud('s1', path: 'src/a.js'));
      expect(file.content, 'const a = 1;\n');
      expect(file.undoable, isTrue);
      expect(file.added, 3);
      expect(requests.single, 'GET /api/v3/cloud/sessions/s1/files/content?path=src%2Fa.js');

      final asleep = await repo.load(const EngineerFileTarget.cloud('s1', path: 'asleep.js'));
      expect(asleep.workspaceState, 'asleep');
      expect(asleep.content, isNull);
    });

    test('a run\'s file has a diff and never content; the IDE\'s has what it sent', () async {
      final client = MockClient((request) async {
        if (request.url.path.contains('/engineering/runs/')) {
          return http.Response(jsonEncode({'path': 'a.py', 'diff': _diff, 'truncated': true}), 200);
        }
        return http.Response(jsonEncode({'path': 'b.py', 'diff': _diff, 'content': 'x', 'added': 2, 'removed': 0}), 200);
      });
      final repo = containerFor(client).read(engineerFileRepositoryProvider);
      final run = await repo.load(const EngineerFileTarget.run('r1', path: 'a.py', added: 5));
      expect(run.content, isNull);
      expect(run.truncated, isTrue);
      expect(run.added, 5, reason: 'the counts the list already knew');
      final ide = await repo.load(const EngineerFileTarget.ide('s1', path: 'b.py'));
      expect(ide.content, 'x');
      expect(ide.added, 2);
    });

    test('Undo posts the path to the existing route; the server\'s refusals become words', () async {
      var code = 'already_pushed';
      final posted = <String>[];
      final client = MockClient((request) async {
        posted.add('${request.method} ${request.url.path} ${request.body}');
        if (code == 'ok') return http.Response(jsonEncode({'undone': true, 'path': 'a.js'}), 200);
        return http.Response(
          jsonEncode({'error': 'conflict', 'message': 'no', 'details': {'code': code}}),
          409,
        );
      });
      final repo = containerFor(client).read(engineerFileRepositoryProvider);

      await repo.undoCloud('s1', 'a.js').then<void>((_) => fail('should refuse'), onError: (Object e) {
        expect(e, isA<UndoRefused>().having((r) => r.reason, 'reason', UndoRefusal.alreadyPushed));
      });
      expect(posted.single, 'POST /api/v3/cloud/sessions/s1/files/undo {"path":"a.js"}');
      for (final (c, reason) in [
        ('not_changed', UndoRefusal.notChanged),
        ('workspace_missing', UndoRefusal.noWorkspace),
        ('no_checkout', UndoRefusal.noWorkspace),
        ('confirmation_required', UndoRefusal.needsConfirmation),
        ('something_new', UndoRefusal.other),
      ]) {
        code = c;
        await repo.undoCloud('s1', 'a.js').then<void>((_) => fail('should refuse'), onError: (Object e) {
          expect(e, isA<UndoRefused>().having((r) => r.reason, 'reason', reason), reason: c);
        });
      }
      code = 'ok';
      await repo.undoCloud('s1', 'a.js');
    });

    test('a cloud session\'s changed files are listed with their state and counts', () async {
      final client = MockClient((request) async => http.Response(
            jsonEncode({
              'workspace': {'state': 'ready'},
              'files': [
                {'path': 'a.js', 'status': 'modified', 'state': 'pushed', 'added': 1, 'removed': 0, 'undoable': false},
                {'path': '', 'state': 'x'},
              ],
              'truncated': false,
            }),
            200,
          ));
      final list = await containerFor(client).read(engineerFileRepositoryProvider).cloudChangedFiles('s1');
      expect(list.files.single.path, 'a.js');
      expect(list.files.single.state, 'pushed');
    });
  });

  Future<List<String>> pumpPage(
    WidgetTester tester,
    _Repo repo,
    EngineerFileTarget target, {
    String locale = 'en',
    double width = 400,
  }) async {
    tester.view
      ..physicalSize = Size(width, 900)
      ..devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final pushed = <String>[];
    final router = GoRouter(
      routes: [
        GoRoute(
          path: '/',
          builder: (_, _) => Scaffold(body: Builder(builder: (context) => TextButton(onPressed: () => context.push('/file'), child: const Text('open')))),
        ),
        GoRoute(path: '/file', builder: (_, _) => EngineerFilePage(target: target)),
        GoRoute(
          path: '/engineer-cloud-session/:id',
          builder: (_, state) {
            final start = state.extra as CloudSessionStart;
            pushed.add('cloud ${state.pathParameters['id']} send=${start.send} ${start.message}');
            return const Scaffold(body: Text('cloud session'));
          },
        ),
        GoRoute(
          path: '/engineer-remote-session/:id',
          builder: (_, state) {
            final start = state.extra as RemoteSessionStart;
            pushed.add('ide ${state.pathParameters['id']} send=${start.send} ${start.message}');
            return const Scaffold(body: Text('ide session'));
          },
        ),
      ],
    );
    await tester.pumpWidget(ProviderScope(
      overrides: [engineerFileRepositoryProvider.overrideWithValue(repo)],
      child: MaterialApp.router(
        locale: Locale(locale),
        theme: AuraThemeV2.light,
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        routerConfig: router,
      ),
    ));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    return pushed;
  }

  group('a recorded run\'s file (this device\'s work)', () {
    const target = EngineerFileTarget.run('r1', path: 'src/server.js', added: 9, removed: 2);
    final repo = _Repo(const EngineerFile(path: 'src/server.js', diff: _diff));

    testWidgets('Changes: name, +/- counts, the diff and copy; no Ask, no Undo', (tester) async {
      await pumpPage(tester, repo, target);
      expect(find.text('server.js'), findsWidgets);
      expect(find.textContaining('+9 −2'), findsOneWidget);
      expect(find.text('new line'), findsOneWidget, reason: 'the sign sits in its own column');
      expect(find.byKey(const Key('copy-diff')), findsOneWidget);
      expect(find.byKey(const Key('engineer-file-undo')), findsNothing);
      expect(find.byKey(const Key('engineer-file-ask')), findsNothing, reason: 'a run names no session');
    });

    testWidgets('Full file says it is not kept for work that ran on the computer', (tester) async {
      await pumpPage(tester, repo, target);
      await tester.tap(find.text(_l('en').engineerFileTabFull));
      await tester.pumpAndSettle();
      expect(find.text(_l('en').engineerFileFullLocal), findsOneWidget);
    });
  });

  group('a cloud session\'s file', () {
    const target = EngineerFileTarget.cloud('s1', path: 'src/a.js', added: 3, removed: 1);
    EngineerFile cloudFile({bool undoable = true, String? content = 'const a = 1;\n', String? withheld, String? ws}) =>
        EngineerFile(
          path: 'src/a.js',
          diff: _diff,
          added: 3,
          removed: 1,
          content: content,
          withheld: withheld,
          undoable: undoable,
          workspaceState: ws,
        );

    testWidgets('Full file shows the content', (tester) async {
      await pumpPage(tester, _Repo(cloudFile()), target);
      await tester.tap(find.text(_l('en').engineerFileTabFull));
      await tester.pumpAndSettle();
      expect(find.textContaining('const a = 1;'), findsOneWidget);
    });

    testWidgets('a withheld file and an asleep workspace say why, in words', (tester) async {
      await pumpPage(tester, _Repo(cloudFile(content: null, withheld: 'binary')), target);
      await tester.tap(find.text(_l('en').engineerFileTabFull));
      await tester.pumpAndSettle();
      expect(find.text(_l('en').engineerFileWithheldBinary), findsOneWidget);
      await tester.pumpWidget(const SizedBox());

      await pumpPage(tester, _Repo(cloudFile(content: null, ws: 'asleep')), target);
      await tester.tap(find.text(_l('en').engineerFileTabFull));
      await tester.pumpAndSettle();
      expect(find.byKey(const Key('full-asleep')), findsOneWidget);
    });

    testWidgets('Undo asks first, then calls the existing route and leaves the file', (tester) async {
      final repo = _Repo(cloudFile());
      await pumpPage(tester, repo, target);
      await tester.tap(find.byKey(const Key('engineer-file-undo')));
      await tester.pumpAndSettle();
      expect(find.text(_l('en').engineerFileUndoConfirmTitle), findsOneWidget);
      expect(repo.undone, isEmpty, reason: 'nothing happens before the person confirms');
      await tester.tap(find.byKey(const Key('engineer-file-undo-confirm')));
      await tester.pumpAndSettle();
      expect(repo.undone, [('s1', 'src/a.js')]);
      expect(find.byKey(const Key('engineer-file-name')), findsNothing, reason: 'back to the list');
    });

    testWidgets('Cancel does nothing', (tester) async {
      final repo = _Repo(cloudFile());
      await pumpPage(tester, repo, target);
      await tester.tap(find.byKey(const Key('engineer-file-undo')));
      await tester.pumpAndSettle();
      await tester.tap(find.text(_l('en').cancel));
      await tester.pumpAndSettle();
      expect(repo.undone, isEmpty);
      expect(find.byKey(const Key('engineer-file-name')), findsOneWidget);
    });

    testWidgets('a pushed change cannot be undone: the server\'s refusal is said, the file stays', (tester) async {
      final repo = _Repo(cloudFile())..refuse = UndoRefusal.alreadyPushed;
      await pumpPage(tester, repo, target);
      await tester.tap(find.byKey(const Key('engineer-file-undo')));
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const Key('engineer-file-undo-confirm')));
      await tester.pumpAndSettle();
      expect(find.text(_l('en').engineerFileUndoPushed), findsOneWidget);
      expect(find.byKey(const Key('engineer-file-name')), findsOneWidget);
    });

    testWidgets('no Undo where the server says the change cannot be undone', (tester) async {
      await pumpPage(tester, _Repo(cloudFile(undoable: false)), target);
      expect(find.byKey(const Key('engineer-file-undo')), findsNothing);
      expect(find.byKey(const Key('engineer-file-ask')), findsOneWidget);
    });

    testWidgets('Ask Aura is a pill message box at the foot of the page, with the design\'s hint', (tester) async {
      await pumpPage(tester, _Repo(cloudFile()), target);
      final composer = find.byKey(const Key('engineer-file-ask'));
      expect(composer, findsOneWidget);
      expect(find.descendant(of: composer, matching: find.text(_l('en').engineerFileAsk)), findsOneWidget);
      expect(find.widgetWithText(AuraButton, _l('en').engineerFileAsk), findsNothing, reason: 'no longer a full-width button');
      final pill = tester.widget<Container>(find.byKey(const Key('engineer-composer')));
      expect((pill.decoration! as BoxDecoration).borderRadius, BorderRadius.circular(AuraRadius.pill));
      expect(
        tester.getBottomLeft(composer).dy,
        greaterThan(tester.getBottomLeft(find.byKey(const Key('engineer-file-undo'))).dy),
        reason: 'the box is the last thing on the page',
      );
    });

    testWidgets('an empty box sends nothing', (tester) async {
      final pushed = await pumpPage(tester, _Repo(cloudFile()), target);
      expect(tester.widget<IconButton>(find.byKey(const Key('engineer-file-ask-send'))).onPressed, isNull);
      await tester.enterText(find.byKey(const Key('engineer-file-ask-field')), '   ');
      await tester.pump();
      expect(tester.widget<IconButton>(find.byKey(const Key('engineer-file-ask-send'))).onPressed, isNull);
      await tester.testTextInput.receiveAction(TextInputAction.send);
      await tester.pumpAndSettle();
      expect(pushed, isEmpty);
    });

    testWidgets('Ask Aura goes back to the cloud session and sends the question with the file named', (tester) async {
      final pushed = await pumpPage(tester, _Repo(cloudFile()), target);
      await tester.enterText(find.byKey(const Key('engineer-file-ask-field')), ' Why this limit? ');
      await tester.pump();
      await tester.tap(find.byKey(const Key('engineer-file-ask-send')));
      await tester.pumpAndSettle();
      expect(pushed.single, 'cloud s1 send=true ${_l('en').engineerFileAskMessage('src/a.js')}Why this limit?');
    });
  });

  group('an IDE session\'s file', () {
    const target = EngineerFileTarget.ide('i1', path: 'a.py', added: 1, removed: 0);

    testWidgets('never offers Undo (the route is the cloud\'s); Ask sends to the IDE session', (tester) async {
      final pushed = await pumpPage(tester, _Repo(const EngineerFile(path: 'a.py', diff: _diff, undoable: true)), target);
      expect(find.byKey(const Key('engineer-file-undo')), findsNothing);
      await tester.enterText(find.byKey(const Key('engineer-file-ask-field')), 'Is this safe?');
      await tester.testTextInput.receiveAction(TextInputAction.send);
      await tester.pumpAndSettle();
      expect(pushed.single, 'ide i1 send=true ${_l('en').engineerFileAskMessage('a.py')}Is this safe?');
    });
  });

  group('the diff in the file view', () {
    const target = EngineerFileTarget.run('r1', path: 'src/server.js', added: 2, removed: 1);

    List<Container> rows(WidgetTester tester, String kind) => tester
        .widgetList<Container>(find.byWidgetPredicate((w) =>
            w is Container && w.key is ValueKey<String> && (w.key! as ValueKey<String>).value.endsWith('-$kind')))
        .toList();

    String gutter(WidgetTester tester, Container row) {
      final texts = tester.widgetList<Text>(find.descendant(of: find.byWidget(row), matching: find.byType(Text))).toList();
      return texts.first.data ?? '';
    }

    testWidgets('has a line-number gutter: old numbers for removed lines, new ones otherwise', (tester) async {
      await pumpPage(tester, _Repo(const EngineerFile(path: 'src/server.js', diff: _diff)), target);
      expect(find.byKey(const Key('diff-numbered')), findsOneWidget);
      expect(rows(tester, 'hunk'), hasLength(1));
      expect(gutter(tester, rows(tester, 'context').single), '1');
      expect(gutter(tester, rows(tester, 'removed').single), '2');
      expect(rows(tester, 'added').map((r) => gutter(tester, r)), ['2', '3']);
    });

    testWidgets('tints added rows green and removed rows red, from the palette at low alpha', (tester) async {
      await pumpPage(tester, _Repo(const EngineerFile(path: 'src/server.js', diff: _diff)), target);
      final palette = AuraPalette.of(tester.element(find.byKey(const Key('diff-numbered'))));
      final removed = rows(tester, 'removed').single.color!;
      final added = rows(tester, 'added').first.color!;
      expect(removed, palette.danger.withValues(alpha: removed.a));
      expect(added, palette.success.withValues(alpha: added.a));
      expect(removed.a, lessThan(0.3));
      expect(added.a, lessThan(0.3));
      expect(rows(tester, 'context').single.color, isNull);
    });

    testWidgets('the app bar has the name centred, the folder under it, and Copy', (tester) async {
      await pumpPage(tester, _Repo(const EngineerFile(path: 'src/server.js', diff: _diff)), target);
      expect(tester.widget<AppBar>(find.byType(AppBar)).centerTitle, isTrue);
      expect(find.byKey(const Key('engineer-file-folder')), findsOneWidget);
      expect(find.text('src/'), findsOneWidget);
      expect(
        find.descendant(of: find.byType(AppBar), matching: find.byKey(const Key('copy-diff'))),
        findsOneWidget,
      );
    });

    testWidgets('in Arabic the diff and its gutter stay left to right', (tester) async {
      await pumpPage(tester, _Repo(const EngineerFile(path: 'src/server.js', diff: _diff)), target, locale: 'ar');
      expect(Directionality.of(tester.element(find.byKey(const Key('engineer-file-tabs')))), TextDirection.rtl);
      expect(Directionality.of(tester.element(find.byKey(const Key('diff-numbered')))), TextDirection.ltr);
      final gutterX = tester.getCenter(find.text('3')).dx;
      final lineX = tester.getCenter(find.text('another line')).dx;
      expect(gutterX, lessThan(lineX), reason: 'the gutter is on the left whatever the language');
    });
  });

  for (final code in ['en', 'ar']) {
    testWidgets('fits at 320 px in $code, every control present', (tester) async {
      await pumpPage(
        tester,
        _Repo(const EngineerFile(path: 'a/very/long/path/to/a/file-with-a-long-name.js', diff: _diff, content: 'x', undoable: true, added: 3, removed: 1)),
        const EngineerFileTarget.cloud('s1', path: 'a/very/long/path/to/a/file-with-a-long-name.js'),
        locale: code,
        width: 320,
      );
      expect(find.byKey(const Key('engineer-file-undo')), findsOneWidget);
      expect(find.byKey(const Key('engineer-file-ask')), findsOneWidget);
      expect(tester.takeException(), isNull);
      await tester.tap(find.text(_l(code).engineerFileTabFull));
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  }

  group('changed files of a cloud session', () {
    Future<List<Object?>> pumpList(WidgetTester tester, ChangedFiles files, {String locale = 'en', double width = 400}) async {
      tester.view
        ..physicalSize = Size(width, 900)
        ..devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final opened = <Object?>[];
      final router = GoRouter(routes: [
        GoRoute(path: '/', builder: (_, _) => const EngineerChangedFilesPage(sessionId: 's1')),
        GoRoute(
          path: '/engineer-file',
          builder: (_, state) {
            opened.add(state.extra);
            return const Scaffold(body: Text('file view'));
          },
        ),
      ]);
      await tester.pumpWidget(ProviderScope(
        overrides: [cloudChangedFilesProvider('s1').overrideWith((ref) async => files)],
        child: MaterialApp.router(
          locale: Locale(locale),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      ));
      await tester.pumpAndSettle();
      return opened;
    }

    testWidgets('lists each file with its state and counts; a tap opens the file view', (tester) async {
      final opened = await pumpList(
        tester,
        const ChangedFiles(files: [
          ChangedFile(path: 'src/a.js', state: 'uncommitted', added: 3, removed: 1, undoable: true),
          ChangedFile(path: 'b.js', state: 'pushed', added: 1),
        ]),
      );
      expect(find.text(_l('en').engineerFileStateUncommitted), findsOneWidget);
      expect(find.text(_l('en').engineerFileStatePushed), findsOneWidget);
      await tester.tap(find.byKey(const Key('changed-file-src/a.js')));
      await tester.pumpAndSettle();
      expect(opened.single, const EngineerFileTarget.cloud('s1', path: 'src/a.js'));
    });

    testWidgets('no files, and an asleep workspace, are said in words', (tester) async {
      await pumpList(tester, const ChangedFiles(files: []));
      expect(find.byKey(const Key('changed-files-none')), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
      await pumpList(tester, const ChangedFiles(files: [], workspaceState: 'asleep'));
      expect(find.byKey(const Key('changed-files-asleep')), findsOneWidget);
      expect(find.byKey(const Key('changed-files-wake')), findsNothing, reason: 'an older server names no workspace');
      await tester.pumpWidget(const SizedBox());
      await pumpList(tester, const ChangedFiles(files: [], workspaceState: 'no_workspace'));
      expect(find.byKey(const Key('changed-files-none')), findsOneWidget);
    });

    for (final code in ['en', 'ar']) {
      testWidgets('the list kept from the last message shows while the workspace sleeps, in $code', (tester) async {
        final at = DateTime.now().subtract(const Duration(minutes: 1));
        final opened = await pumpList(
          tester,
          ChangedFiles(
            files: const [ChangedFile(path: 'src/a.js', state: 'uncommitted', added: 3, removed: 1)],
            workspaceState: 'asleep',
            workspaceId: 'w1',
            savedAt: at,
            keptUntil: at.add(const Duration(days: 3)),
          ),
          locale: code,
          width: 320,
        );
        expect(tester.takeException(), isNull);
        expect(find.byKey(const Key('changed-files-asleep')), findsNothing);
        expect(find.byKey(const Key('changed-files-saved')), findsOneWidget);
        expect(find.text(_l(code).engineerChangedFilesKept(3)), findsOneWidget);
        expect(find.byKey(const Key('changed-files-draft')), findsOneWidget);
        await tester.tap(find.byKey(const Key('changed-file-src/a.js')));
        await tester.pumpAndSettle();
        expect(opened, hasLength(1));
      });
    }

    testWidgets('a kept list that is all pushed has nothing to lose, and an empty one says so', (tester) async {
      final at = DateTime.now();
      await pumpList(tester, ChangedFiles(
        files: const [ChangedFile(path: 'src/a.js', state: 'pushed', added: 3, removed: 1)],
        workspaceState: 'asleep', savedAt: at, keptUntil: at.add(const Duration(days: 3)),
      ));
      expect(find.byKey(const Key('changed-files-kept')), findsNothing);
      expect(find.byKey(const Key('changed-files-draft')), findsNothing);
      await tester.pumpWidget(const SizedBox());
      await pumpList(tester, ChangedFiles(files: const [], workspaceState: 'asleep', savedAt: at));
      expect(find.byKey(const Key('changed-files-none')), findsOneWidget);
    });

    testWidgets('with nothing kept, one press wakes the workspace and shows the files', (tester) async {
      final asked = <String>[];
      final client = MockClient((request) async {
        asked.add('${request.method} ${request.url.path}');
        if (request.url.path.endsWith('/start')) {
          return http.Response(jsonEncode({'workspace': {
              'id': 'w1', 'repo': 'acme/api', 'status': 'hot', 'created_at': '2026-12-30T10:00:00Z',
              'last_active_at': '2026-12-31T10:00:00Z', 'expires_at': '2027-01-03T10:00:00Z',
            }, 'changed': true}), 200);
        }
        final awake = asked.any((a) => a.endsWith('/start'));
        return http.Response(jsonEncode({
          'workspace': {'state': awake ? 'ready' : 'asleep', 'id': 'w1'},
          'files': [if (awake) {'path': 'src/a.js', 'state': 'uncommitted', 'added': 3, 'removed': 1}],
        }), 200);
      });
      await tester.pumpWidget(ProviderScope(
        retry: (_, _) => null,
        overrides: [auraApiClientProvider.overrideWith((ref) => _DirectApi(ref, client))],
        child: const MaterialApp(
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: EngineerChangedFilesPage(sessionId: 's1'),
        ),
      ));
      await tester.pumpAndSettle();
      expect(find.text(_l('en').engineerChangedFilesAsleepText), findsOneWidget);
      expect(asked.where((a) => a.startsWith('POST')), isEmpty, reason: 'sandbox time is the person\'s to spend');
      await tester.tap(find.byKey(const Key('changed-files-wake')));
      await tester.pumpAndSettle();
      expect(asked, contains('POST /api/v3/engineering/workspaces/w1/start'));
      expect(find.byKey(const Key('changed-file-src/a.js')), findsOneWidget);
    });

    for (final code in ['en', 'ar']) {
      testWidgets('fits at 320 px in $code', (tester) async {
        await pumpList(
          tester,
          const ChangedFiles(files: [ChangedFile(path: 'a/very/long/path/to/a/file-with-a-long-name.js', state: 'uncommitted', added: 30, removed: 10)]),
          locale: code,
          width: 320,
        );
        expect(tester.takeException(), isNull);
      });
    }
  });
}
