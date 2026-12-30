// The `search` RPC: finding files and lines without running a program, so a phone's session can see what a
// folder holds without asking.
import 'dart:io';

import 'package:aura_hostd/src/containment.dart';
import 'package:aura_hostd/src/folder_search.dart';
import 'package:aura_hostd/src/task_handler.dart';
import 'package:aura_hostd/src/workspace_store.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

void main() {
  late Directory temp;
  late String root;
  late TaskHandler handler;

  void write(String path, String content) => File(p.joinAll([root, ...path.split('/')]))
    ..createSync(recursive: true)
    ..writeAsStringSync(content);

  setUp(() {
    temp = Directory.systemTemp.createTempSync('aura_hostd_search_');
    root = (Directory(p.join(temp.path, 'shop'))..createSync()).resolveSymbolicLinksSync();
    handler = TaskHandler(WorkspaceRoots(const [])..addRoot(root));
    write('README.md', '# Velvet\nA shop.\n');
    write('src/Home.tsx', 'export const Home = 1;\n  // the Home page\n');
    write('src/pages/Cart.tsx', 'import { Home } from "../Home";\n');
    write('node_modules/react/index.js', 'Home');
    write('.git/config', 'Home');
    write('.env', 'HOME_PASSWORD=hunter2 Home\n');
  });

  tearDown(() => temp.deleteSync(recursive: true));

  Future<List<Object?>> lines(Map<String, dynamic> params) async => (await handler.search(params))['lines']! as List<Object?>;

  test('lists the project\'s own files, with / in every path', () async {
    expect(await lines({}), ['.env', 'README.md', 'src/Home.tsx', 'src/pages/Cart.tsx']);
    expect(await lines({'path': 'src'}), ['src/Home.tsx', 'src/pages/Cart.tsx']);
  });

  test('finds the lines that hold a text, taken literally', () async {
    expect(await lines({'text': 'Home'}), [
      'src/Home.tsx:1:export const Home = 1;',
      'src/Home.tsx:2:// the Home page',
      'src/pages/Cart.tsx:1:import { Home } from "../Home";',
    ]);
    expect(await lines({'text': 'H.me'}), isEmpty);
  });

  test('never shows a line of a file of secrets', () async {
    expect(await lines({'text': 'hunter2'}), isEmpty);
  });

  test('skips what is not text and what is too large', () async {
    File(p.join(root, 'photo.png')).writeAsBytesSync([0x48, 0x6f, 0x6d, 0x65, 0, 1]);
    File(p.join(root, 'huge.log')).writeAsStringSync('Home\n' * 300000);
    final found = await lines({'text': 'Home'});
    expect(found.where((l) => '$l'.startsWith('photo') || '$l'.startsWith('huge')), isEmpty);
  });

  test('stays inside the folder', () async {
    File(p.join(temp.path, 'outside.txt')).writeAsStringSync('Home outside');
    if (!Platform.isWindows) Link(p.join(root, 'out')).createSync(temp.path);
    expect([for (final l in await lines({'text': 'outside'})) l], isEmpty);
    expect(await lines({}), isNot(contains(startsWith('out/'))));
    await expectLater(handler.search({'path': '..'}), throwsA(anything));
    await expectLater(handler.search({'path': temp.path}), throwsA(anything));
  });

  test('says when there was more', () async {
    for (var i = 0; i < 250; i++) {
      write('many/${i.toString().padLeft(3, '0')}.txt', 'needle');
    }
    final found = await handler.search({'text': 'needle'});
    expect((found['lines']! as List).length, 200);
    expect(found['more'], isTrue);
    expect((await handler.search({'text': '# Velvet'}))['more'], isFalse);
    expect((await searchFolder(root, root, maxTime: Duration.zero)).more, isTrue);
  });

  test('refuses a text that is no part of a line, and a path that is no folder', () async {
    for (final bad in [{'text': ' '}, {'text': 'a\nb'}, {'text': 5}, {'path': 'README.md'}, {'path': 'missing'}]) {
      await expectLater(handler.search(bad), throwsA(anything), reason: '$bad');
    }
  });

  test('a phone\'s task may search without a yes, only while remote control is on', () async {
    var on = true;
    final config = Directory(p.join(temp.path, 'config'))..createSync();
    final store = WorkspaceStore.forConfigDir(config);
    store.save(store.load()..addRoot(root));
    final remote = TaskHandler.live(store, remoteControlEnabled: () => on);
    final task = (await remote.createTask({'origin': 'remote', 'cwd': root}))['task_id'];
    expect((await remote.search({'task_id': task}))['lines'], contains('README.md'));
    on = false;
    await expectLater(remote.search({'task_id': task}), throwsA(isA<RpcError>()));
  });

  group('searchLines, for the IDE\'s Search panel', () {
    Future<List<String>> found(String text, {bool ignoreCase = true}) async => [
          for (final m in (await searchLines(root, root, text, ignoreCase: ignoreCase)).lines) '${m.path}:${m.line}',
        ];

    test('takes no notice of the case unless asked to', () async {
      expect(await found('HOME'), ['src/Home.tsx:1', 'src/Home.tsx:2', 'src/pages/Cart.tsx:1']);
      expect(await found('HOME', ignoreCase: false), isEmpty);
    });

    test('shows no secrets, and no line a second time from a chat\'s copy', () async {
      write('.aura-workspaces/chat-1/src/Home.tsx', 'Home');
      expect(await found('hunter2'), isEmpty);
      expect(await found('home'), hasLength(3));
    });

    test('says that there was more than it returns', () async {
      write('many.txt', 'needle\n' * 300);
      final result = await searchLines(root, root, 'needle');
      expect(result.lines, hasLength(200));
      expect(result.more, isTrue);
    });
  });
}
