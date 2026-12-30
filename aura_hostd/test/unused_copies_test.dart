// A chat's own copy of the project goes a day after its last turn, and only when it holds nothing
// (owner's decision, 2026-12-30). Every case below runs real git.
import 'dart:io';

import 'package:aura_hostd/src/containment.dart';
import 'package:aura_hostd/src/isolated_task_registry.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

void main() {
  late Directory temp;
  late String root;
  late DateTime now;
  late WorkspaceRoots roots;
  late IsolatedTaskRegistry registry;

  String git(String cwd, List<String> args) {
    final result = Process.runSync('git', [
      '-c', 'user.name=t', '-c', 'user.email=t@example.com', '-c', 'commit.gpgsign=false', ...args,
    ], workingDirectory: cwd);
    expect(result.exitCode, 0, reason: 'git ${args.join(' ')}: ${result.stderr}');
    return '${result.stdout}'.trim();
  }

  /// One turn of the chat [key] that uses its copy; the copy's folder.
  Future<String> turn(String key, {IsolatedTaskRegistry? on}) async {
    final reg = on ?? registry;
    final taskId = 'turn-${now.microsecondsSinceEpoch}-$key';
    reg.registerConfig(taskId, taskKey: key);
    return (reg.boundRoot(taskId) ?? await reg.resolve(taskId, root))!.canonicalPath;
  }

  bool branchExists(String key) => git(root, ['branch', '--list', 'aura/task-$key']).isNotEmpty;

  setUp(() {
    temp = Directory.systemTemp.createTempSync('aura_hostd_copies_');
    root = (Directory(p.join(temp.path, 'shop'))..createSync()).resolveSymbolicLinksSync();
    git(root, ['init', '-q', '-b', 'main']);
    File(p.join(root, 'a.txt')).writeAsStringSync('a\n');
    File(p.join(root, '.gitignore')).writeAsStringSync('out/\n');
    git(root, ['add', '-A']);
    git(root, ['commit', '-q', '-m', 'first']);
    now = DateTime(2026, 12, 30, 12);
    roots = WorkspaceRoots(const [])..addRoot(root);
    registry = IsolatedTaskRegistry(roots, null, () => now);
  });

  tearDown(() => temp.deleteSync(recursive: true));

  test('an untouched copy goes a day after its last turn, with its branch', () async {
    final copy = await turn('q1');
    now = now.add(const Duration(hours: 23));
    expect(await registry.removeUnused(), 0);
    expect(Directory(copy).existsSync(), isTrue);

    await turn('q1');
    now = now.add(const Duration(hours: 23));
    expect(await registry.removeUnused(), 0, reason: 'the day starts again at every turn');

    now = now.add(const Duration(hours: 2));
    expect(await registry.removeUnused(), 1);
    expect(Directory(copy).existsSync(), isFalse);
    expect(branchExists('q1'), isFalse);
    expect(registry.list(), isEmpty);
    expect(git(root, ['status', '--porcelain']), isEmpty, reason: 'the project itself is as it was');
  });

  final keeps = <String, void Function(String copy)>{
    'a changed file': (copy) => File(p.join(copy, 'a.txt')).writeAsStringSync('b\n'),
    'a new file': (copy) => File(p.join(copy, 'new.txt')).writeAsStringSync('n\n'),
    'a deleted file': (copy) => File(p.join(copy, 'a.txt')).deleteSync(),
    'a file git ignores': (copy) => File(p.join(copy, 'out', 'report.pdf'))
      ..createSync(recursive: true)
      ..writeAsStringSync('r'),
    'a commit': (copy) {
      File(p.join(copy, 'a.txt')).writeAsStringSync('b\n');
      Process.runSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@e.com', 'commit', '-qam', 'work'],
          workingDirectory: copy);
    },
    'another branch': (copy) => Process.runSync('git', ['switch', '-qc', 'mine'], workingDirectory: copy),
  };
  for (final MapEntry(key: what, value: change) in keeps.entries) {
    test('a copy with $what stays, however old', () async {
      final copy = await turn('q1');
      change(copy);
      now = now.add(const Duration(days: 40));
      expect(await registry.removeUnused(), 0);
      expect(Directory(copy).existsSync(), isTrue);
      expect(branchExists('q1'), isTrue);
      expect(await turn('q1'), copy, reason: 'and its chat still works in it');
    });
  }

  test('copies of an earlier run are found on disk, and go by when they were last used', () async {
    final old = await turn('old');
    now = now.add(const Duration(days: 2));
    final recent = await turn('recent');
    now = now.add(const Duration(hours: 1));
    final restarted = IsolatedTaskRegistry(roots, null, () => now);
    expect(await restarted.removeUnused(), 1);
    expect(Directory(old).existsSync(), isFalse);
    expect(Directory(recent).existsSync(), isTrue);
  });

  test('a chat that comes back gets a new copy, also while its old one is being removed', () async {
    await turn('q1');
    now = now.add(const Duration(days: 2));
    final sweep = registry.removeUnused();
    final copy = await turn('q1');
    expect(await sweep, 1);
    expect(File(p.join(copy, 'a.txt')).existsSync(), isTrue);
    expect(registry.list().single.taskKey, 'q1');
  });

  test('a turn that already holds its copy is not left with a folder that is gone', () async {
    registry.registerConfig('t1', taskKey: 'q1');
    await registry.resolve('t1', root);
    now = now.add(const Duration(days: 2));
    expect(await registry.removeUnused(), 1);
    expect(registry.boundRoot('t1'), isNull);
    expect(registry.needsResolution('t1'), isTrue);
    expect(Directory((await registry.resolve('t1', root))!.canonicalPath).existsSync(), isTrue);
  });

  test('nothing else in the folder is touched: a plain folder, a link, a repository of its own', () async {
    final copies = p.join(root, '.aura-workspaces');
    Directory(p.join(copies, 'notes')).createSync(recursive: true);
    final elsewhere = Directory(p.join(temp.path, 'elsewhere'))..createSync();
    Link(p.join(copies, 'link')).createSync(elsewhere.path);
    git(root, ['init', '-q', p.join(copies, 'own')]);
    now = DateTime.now().add(const Duration(days: 400));
    expect(await registry.removeUnused(), 0);
    expect(Directory(p.join(copies, 'notes')).existsSync(), isTrue);
    expect(elsewhere.existsSync(), isTrue);
    expect(Directory(p.join(copies, 'own')).existsSync(), isTrue);
  });
}
