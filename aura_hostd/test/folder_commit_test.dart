// The person's own uncommitted changes, read and committed in their own folder (ADR-092), and a chat's copy
// that is never handed out half made. Every case below runs real git.
import 'dart:async';
import 'dart:io';

import 'package:aura_hostd/src/approval_queue.dart';
import 'package:aura_hostd/src/containment.dart';
import 'package:aura_hostd/src/error_codes.dart';
import 'package:aura_hostd/src/folder_commit.dart';
import 'package:aura_hostd/src/git_service.dart';
import 'package:aura_hostd/src/isolated_task_registry.dart';
import 'package:aura_hostd/src/task_handler.dart';
import 'package:aura_hostd/src/workspace_store.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

void main() {
  late Directory temp;
  late String root, forge;
  late ApprovalQueue approvals;
  late WorkspaceStore store;
  var remoteOn = true, askHereToo = false, terminalOn = false;

  String git(String cwd, List<String> args, {int expected = 0}) {
    final result = Process.runSync('git', args, workingDirectory: cwd);
    expect(result.exitCode, expected, reason: 'git ${args.join(' ')}: ${result.stderr}');
    return '${result.stdout}'.trimRight();
  }

  void write(String name, String text) => File(p.join(root, name))
    ..createSync(recursive: true)
    ..writeAsStringSync(text);

  void grant({required bool trusted}) =>
      store.save(WorkspaceRoots([WorkspaceRoot(canonicalPath: root, trusted: trusted)]));

  TaskHandler handler({bool trusted = true}) {
    store = WorkspaceStore(File(p.join(temp.path, 'workspaces.json')));
    grant(trusted: trusted);
    return TaskHandler.live(store,
        approvalQueue: approvals, remoteControlEnabled: () => remoteOn, remoteLocalApprovalRequired: () => askHereToo,
        remoteTerminalEnabled: () => terminalOn);
  }

  Future<String> open(TaskHandler h, {String origin = 'desktop', Map<String, Object?> extra = const {}}) async =>
      (await h.createTask({'cwd': root, 'origin': origin, ...extra}))['task_id'] as String;

  Future<Map<String, Object?>> asked(TaskHandler h, String task, {List<String>? files, bool push = true}) async {
    final seen = await h.folderChanges({'task_id': task});
    return {
      'task_id': task, 'files': files ?? ['a.txt', 'new file.txt'], 'message': 'My words\n\nand more', 'branch': 'main',
      'push': push, 'repo': 'acme/shop', 'earlier_commits': 0, 'remotes': seen['remotes'],
    };
  }

  Future<PendingApproval> question() async {
    for (var i = 0; i < 200 && approvals.list().isEmpty; i++) {
      await Future<void>.delayed(const Duration(milliseconds: 10));
    }
    return approvals.list().single;
  }

  setUp(() {
    remoteOn = true;
    askHereToo = terminalOn = false;
    approvals = ApprovalQueue();
    temp = Directory.systemTemp.createTempSync('aura_hostd_commit_');
    forge = p.join(temp.path, 'forge.git');
    git(temp.path, ['init', '-q', '--bare', '-b', 'main', forge]);
    root = (Directory(p.join(temp.path, 'shop'))..createSync()).resolveSymbolicLinksSync();
    git(root, ['init', '-q', '-b', 'main']);
    for (final pair in {'user.name': 'Person', 'user.email': 'p@example.com', 'commit.gpgsign': 'false',
        'core.autocrlf': 'false'}.entries) {
      git(root, ['config', pair.key, pair.value]);
    }
    write('a.txt', 'old\n');
    write('b.txt', 'old\n');
    write('.env', 'KEY=old\n');
    git(root, ['add', '-A']);
    git(root, ['commit', '-q', '-m', 'first']);
    git(root, ['remote', 'add', 'origin', forge]);
    git(root, ['push', '-q', '-u', 'origin', 'main']);
    write('a.txt', 'new\n');
    write('b.txt', 'new\n');
    write('new file.txt', 'n\n');
  });

  tearDown(() => temp.deleteSync(recursive: true));

  List<String> forgeLog() => git(forge, ['log', '--format=%s', 'main']).split('\n');

  group('folder_changes', () {
    test('says what git says and asks nothing, from the phone too', () async {
      final h = handler(trusted: false);
      final found = await h.folderChanges({'task_id': await open(h, origin: 'remote'), 'diff': ['a.txt', '.env']});
      final status = FolderStatus.parse(found['status'] as String);
      expect((status.branch, status.hasUpstream, status.ahead), ('main', true, 0));
      expect(status.changed, {'a.txt', 'b.txt', 'new file.txt'});
      expect(status.untracked, {'new file.txt'});
      expect(found['earlier'], 'first\n');
      expect(found['remotes'], contains('origin\t$forge (push)'));
      expect(found['diff'], contains('+new'));
      expect(approvals.list(), isEmpty);
    });

    test('never sends what a file of passwords holds', () async {
      write('.env', 'KEY=hunter2\n');
      final h = handler();
      final found = await h.folderChanges({'task_id': await open(h), 'diff': ['.env']});
      expect(found['status'], contains('.env'));
      expect(found['diff'], isEmpty);
    });

    test('of a part of a repository, nothing outside it is read or committed', () async {
      write('app/in.txt', 'old\n');
      git(root, ['add', 'app']);
      git(root, ['commit', '-q', '--only', '-m', 'app', '--', 'app']);
      write('app/in.txt', 'new\n');
      store = WorkspaceStore(File(p.join(temp.path, 'workspaces.json')));
      final part = p.join(root, 'app');
      store.save(WorkspaceRoots([WorkspaceRoot(canonicalPath: part, trusted: true)]));
      final h = TaskHandler.live(store, approvalQueue: approvals);
      final task = (await h.createTask({'cwd': part, 'origin': 'desktop'}))['task_id'];
      final found = await h.folderChanges({'task_id': task, 'diff': ['app/in.txt', 'a.txt']});
      expect(found['diff'], contains('app/in.txt'));
      expect(found['diff'], isNot(contains('a.txt')));
      Map<String, Object?> commit(String file) => {
            'task_id': task, 'files': [file], 'message': 'm', 'branch': 'main', 'push': false, 'repo': '',
            'earlier_commits': 0, 'remotes': '',
          };
      await expectLater(h.commitChanges(commit('a.txt')), throwsA(isA<RpcError>()));
      await h.commitChanges(commit('app/in.txt'));
      expect(git(root, ['show', '--name-only', '--format=']), 'app/in.txt');
    });

    test('stops when remote control is off', () async {
      final h = handler();
      final task = await open(h, origin: 'remote');
      remoteOn = false;
      await expectLater(h.folderChanges({'task_id': task}), throwsA(isA<RpcError>()));
    });

    test("is for the folder, not for a chat's copy", () async {
      final h = handler();
      final copy = await open(h, extra: {'isolate': true, 'task_key': 's1'});
      await expectLater(h.folderChanges({'task_id': copy}), throwsA(isA<RpcError>()));
      await expectLater(h.folderChanges({}), throwsA(isA<RpcError>()));
    });
  });

  group('commit_changes', () {
    test('commits and pushes exactly the listed files after one question here', () async {
      final h = handler();
      final params = await asked(h, await open(h));
      git(root, ['add', 'b.txt']); // staged by the person, and not on the card
      final done = h.commitChanges(params, callId: '1');
      final q = await question();
      expect(q.toJson()['commit'], {
        'files': ['a.txt', 'new file.txt'], 'message': 'My words\n\nand more', 'branch': 'main', 'push': true,
        'repo': 'acme/shop', 'earlier_commits': 0,
      });
      expect(git(root, ['log', '--format=%s']), 'first', reason: 'nothing before the answer');
      approvals.respond(q.id, true);
      expect(await done, {'commit': git(root, ['rev-parse', '--short', 'HEAD']), 'pushed': true});
      expect(forgeLog(), ['My words', 'first']);
      expect(git(root, ['log', '-1', '--format=%an']), 'Person');
      expect(git(root, ['status', '--short']), 'M  b.txt');
      expect(approvals.list(), isEmpty);
    });

    test('a commit alone in a trusted folder asks nothing more, in one that is not trusted it does', () async {
      var h = handler();
      expect((await h.commitChanges(await asked(h, await open(h), files: ['a.txt'], push: false)))['pushed'], false);
      expect(forgeLog(), ['first']);

      h = handler(trusted: false);
      final done = h.commitChanges(await asked(h, await open(h), files: ['b.txt'], push: false));
      unawaited(done.then((_) {}, onError: (_) {}));
      approvals.respond((await question()).id, false);
      await expectLater(done, throwsA(isA<RpcError>()));
      expect(git(root, ['log', '-1', '--format=%s']), 'My words');
      expect(git(root, ['show', '--name-only', '--format=']), 'a.txt');
    });

    test('from the phone it needs the yes given there, and one here where the computer wants it', () async {
      final h = handler();
      final params = await asked(h, await open(h, origin: 'remote'));
      await expectLater(h.commitChanges(params),
          throwsA(isA<RpcError>().having((e) => e.code, 'code', HostdErrorCode.remoteConfirmationRequired)));
      expect(git(root, ['log', '--format=%s']), 'first');
      askHereToo = true;
      final done = h.commitChanges({...params, 'confirmed': true});
      approvals.respond((await question()).id, true);
      expect((await done)['pushed'], true);
    });

    final meanwhile = <String, void Function()>{
      'another branch': () => git(root, ['checkout', '-q', '-b', 'other']),
      'another repository': () => git(root, ['remote', 'set-url', 'origin', '/elsewhere.git']),
      'another commit to push': () => git(root, ['commit', '-q', '--allow-empty', '-m', 'x']),
      'a file put back': () => git(root, ['checkout', '-q', '--', 'a.txt']),
    };
    meanwhile.forEach((what, change) {
      test('$what while the question waits: nothing is committed or pushed', () async {
        final h = handler();
        final done = h.commitChanges(await asked(h, await open(h)));
        unawaited(done.then((_) {}, onError: (_) {}));
        final q = await question();
        change();
        final before = git(root, ['rev-parse', 'HEAD']);
        approvals.respond(q.id, true);
        await expectLater(
            done, throwsA(isA<RpcError>().having((e) => e.code, 'code', HostdErrorCode.folderChanged)));
        expect(git(root, ['rev-parse', 'HEAD']), before);
        expect(forgeLog(), ['first']);
      });
    });

    test('a push that is refused is told with the commit that was made', () async {
      final other = p.join(temp.path, 'other');
      git(temp.path, ['clone', '-q', forge, other]);
      git(other, ['-c', 'user.name=c', '-c', 'user.email=c@x', 'commit', '-q', '--allow-empty', '-m', 'theirs']);
      git(other, ['push', '-q']);
      final h = handler();
      final done = h.commitChanges(await asked(h, await open(h)));
      approvals.respond((await question()).id, true);
      final result = await done;
      expect(result['commit'], isNotEmpty);
      expect(result['pushed'], false);
      expect(result['problem'], contains('rejected'));
    });

    test("a trusted folder's own hooks run, another's do not", () async {
      write('.git/hooks/pre-commit', '#!/bin/sh\necho "no commits today" >&2\nexit 1\n');
      if (!Platform.isWindows) Process.runSync('chmod', ['+x', p.join(root, '.git/hooks/pre-commit')]);
      var h = handler();
      await expectLater(h.commitChanges(await asked(h, await open(h), files: ['a.txt'], push: false)),
          throwsA(isA<RpcError>().having((e) => e.message, 'message', contains('no commits today'))));
      grant(trusted: false);
      h = TaskHandler.live(store, approvalQueue: approvals);
      final done = h.commitChanges(await asked(h, await open(h), files: ['a.txt'], push: false));
      approvals.respond((await question()).id, true);
      final result = await done;
      expect(result['commit'], isNotEmpty);
      expect(result['skipped_checks'], ['pre-commit']);
    });

    test('from the phone a hook runs only where commands from the phone may', () async {
      write('.git/hooks/pre-commit', '#!/bin/sh\ntouch ran\n');
      if (!Platform.isWindows) Process.runSync('chmod', ['+x', p.join(root, '.git/hooks/pre-commit')]);
      Future<Map<String, Object?>> commit(String file) async {
        final h = handler();
        final params = await asked(h, await open(h, origin: 'remote'), files: [file], push: false);
        return h.commitChanges({...params, 'confirmed': true});
      }

      expect((await commit('a.txt'))['skipped_checks'], ['pre-commit']);
      expect(File(p.join(root, 'ran')).existsSync(), isFalse);
      terminalOn = true;
      expect(await commit('b.txt'), isNot(contains('skipped_checks')));
      expect(File(p.join(root, 'ran')).existsSync(), isTrue);
    });

    test('names are names, never patterns or options', () async {
      write('[ab].txt', 'x\n');
      write('-f', 'x\n');
      final h = handler();
      await h.commitChanges(await asked(h, await open(h), files: ['[ab].txt', '-f'], push: false));
      expect(git(root, ['show', '--name-only', '--format=']).split('\n').toSet(), {'[ab].txt', '-f'});
    });

    test('what is not a whole request is refused', () async {
      final h = handler();
      final good = await asked(h, await open(h));
      for (final bad in <Map<String, Object?>>[
        {'files': 'a.txt'}, {'files': <String>[], 'push': false}, {'message': ' '}, {'branch': '--all'}, {'remotes': null},
      ]) {
        await expectLater(h.commitChanges({...good, ...bad}), throwsA(isA<RpcError>()), reason: '$bad');
      }
      expect(git(root, ['log', '--format=%s']), 'first');
    });
  });

  group("a chat's copy", () {
    late IsolatedTaskRegistry registry;
    var turns = 0;

    Future<String> copy(IsolatedTaskRegistry on) async {
      final id = 'turn-${turns++}';
      on.registerConfig(id, taskKey: 's1');
      return (on.boundRoot(id) ?? await on.resolve(id, root))!.canonicalPath;
    }

    IsolatedTaskRegistry fresh(GitService git, {Duration wait = const Duration(milliseconds: 600)}) =>
        IsolatedTaskRegistry(WorkspaceRoots(const [])..addRoot(root), git, null, wait);

    /// The copy as it is on disk while git is still at it: there, with files missing and no index.
    void halfMade() {
      git(root, ['worktree', 'add', '-q', '-b', 'aura/task-s1', p.join(root, '.aura-workspaces', 's1')]);
      File(p.join(root, '.git', 'worktrees', 's1', 'index')).renameSync(p.join(root, '.git', 'worktrees', 's1', 'index.lock'));
      File(p.join(root, '.aura-workspaces', 's1', 'b.txt')).deleteSync();
    }

    test('a second turn waits for the copy the first one is making', () async {
      final slow = _SlowGit();
      registry = fresh(slow);
      final first = copy(registry);
      await slow.started.future;
      Directory(p.join(root, '.aura-workspaces', 's1')).createSync(recursive: true); // what git does first
      var second = '';
      unawaited(copy(registry).then((path) => second = path));
      await Future<void>.delayed(const Duration(milliseconds: 100));
      expect(second, isEmpty);
      Directory(p.join(root, '.aura-workspaces', 's1')).deleteSync();
      slow.goOn.complete();
      final path = await first;
      await Future<void>.delayed(Duration.zero);
      expect(second, path);
      expect(slow.made, 1);
      expect(git(path, ['status', '--short']), isEmpty);
    });

    test('one that stopped halfway is made again', () async {
      halfMade();
      final path = await copy(fresh(GitService()));
      expect(git(path, ['status', '--short']), isEmpty);
      expect(File(p.join(path, 'b.txt')).readAsStringSync(), 'old\n');
      expect(git(path, ['symbolic-ref', '--short', 'HEAD']), 'aura/task-s1');
    });

    test('one that another git is just finishing is waited for', () async {
      halfMade();
      Timer(const Duration(milliseconds: 300), () {
        File(p.join(root, '.aura-workspaces', 's1', 'b.txt')).writeAsStringSync('old\n');
        File(p.join(root, '.git', 'worktrees', 's1', 'index.lock')).renameSync(p.join(root, '.git', 'worktrees', 's1', 'index'));
      });
      File(p.join(root, '.aura-workspaces', 's1', 'mark.txt')).writeAsStringSync('same copy\n');
      final path = await copy(fresh(GitService(), wait: const Duration(seconds: 5)));
      expect(File(p.join(path, 'mark.txt')).existsSync(), isTrue);
    });

    test('one that cannot be made leaves the next turn free to try', () async {
      registry = fresh(_SlowGit(fail: true)..goOn.complete());
      await expectLater(copy(registry), throwsA(isA<GitCommandError>()));
      await expectLater(copy(registry), throwsA(isA<GitCommandError>()));
    });
  });
}

class _SlowGit extends GitService {
  _SlowGit({this.fail = false});
  final bool fail;
  final started = Completer<void>(), goOn = Completer<void>();
  var made = 0;

  @override
  Future<Map<String, Object?>> createWorktree(String cwd,
      {required String taskId, String? branchName, String? baseBranch}) async {
    if (!started.isCompleted) started.complete();
    await goOn.future;
    made++;
    if (fail) throw GitCommandError('disk full');
    return super.createWorktree(cwd, taskId: taskId, branchName: branchName, baseBranch: baseBranch);
  }
}
