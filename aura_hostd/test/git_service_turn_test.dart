// WP-05 (spec 2026-12-04 s.6): per-turn commits on the task branch, hooks always off, with the
// "+N -M" of each, and Reject as a revert of exactly that turn. Real git, nothing mocked.
import 'dart:io';

import 'package:aura_hostd/src/git_service.dart';
import 'package:path/path.dart' as p;
import 'package:test/test.dart';

Future<ProcessResult> _git(String cwd, List<String> args) => Process.run('git', args, workingDirectory: cwd);

void main() {
  late Directory repo;
  late GitService git;

  setUp(() async {
    repo = Directory.systemTemp.createTempSync('aura_hostd_turn_test_');
    await _git(repo.path, ['init', '-q', '-b', 'main']);
    await _git(repo.path, ['config', 'user.name', 'Test User']);
    await _git(repo.path, ['config', 'user.email', 'test@example.com']);
    File(p.join(repo.path, 'a.txt')).writeAsStringSync('one\ntwo\nthree\n');
    await _git(repo.path, ['add', '-A']);
    await _git(repo.path, ['commit', '-q', '-m', 'base']);
    // A trusted folder: its own hooks would run for a person's commit. Never for a turn's.
    git = GitService(runsRepositoryPrograms: (_) => true);
  });

  tearDown(() => repo.deleteSync(recursive: true));

  void write(String name, String content) => File(p.join(repo.path, name)).writeAsStringSync(content);

  test('a turn that changed nothing commits nothing', () async {
    final result = await git.commitTurn(repo.path, message: 'turn 1');
    expect(result, {'ok': true, 'committed': false});
    expect((await _git(repo.path, ['rev-list', '--count', 'HEAD'])).stdout.toString().trim(), '1');
  });

  test('commits edits and new files with their +N -M', () async {
    write('a.txt', 'one\nTWO\nthree\nfour\n'); // +2 (TWO, four) -1 (two)
    write('b.txt', 'x\ny\n'); // +2
    final result = await git.commitTurn(repo.path, message: 'turn 1');
    expect(result['committed'], isTrue);
    expect(result['files'], 2);
    expect(result['added'], 4);
    expect(result['deleted'], 1);
    expect(result['sha'], (await _git(repo.path, ['rev-parse', 'HEAD'])).stdout.toString().trim());
    final status = await _git(repo.path, ['status', '--porcelain']);
    expect(status.stdout.toString().trim(), isEmpty, reason: 'nothing left uncommitted');
  });

  test('a git hook in the working tree never runs, even in a trusted folder', () async {
    final marker = File(p.join(Directory.systemTemp.path, 'aura_hook_ran_${repo.path.hashCode}'));
    addTearDown(() {
      if (marker.existsSync()) marker.deleteSync();
    });
    final hook = File(p.join(repo.path, '.git', 'hooks', 'pre-commit'))
      ..writeAsStringSync('#!/bin/sh\ntouch "${marker.path}"\nexit 1\n');
    await Process.run('chmod', ['+x', hook.path]);
    // Control: the person's own commit in this trusted folder does run the hook (and is refused
    // by it), so the assertions below mean something.
    write('a.txt', 'staged\n');
    await _git(repo.path, ['add', '-A']);
    await expectLater(git.commit(repo.path, 'by hand'), throwsA(isA<GitCommandError>()));
    expect(marker.existsSync(), isTrue, reason: 'control: the hook runs for a person\'s commit');
    marker.deleteSync();

    write('a.txt', 'changed\n');
    final result = await git.commitTurn(repo.path, message: 'turn 1');
    expect(result['committed'], isTrue, reason: 'a failing pre-commit hook must not block it');
    expect(marker.existsSync(), isFalse, reason: 'and must not run');
  });

  test('a binary file counts as a file but no lines', () async {
    File(p.join(repo.path, 'img.bin')).writeAsBytesSync([0, 1, 2, 0, 255, 0]);
    final result = await git.commitTurn(repo.path, message: 'turn 1');
    expect(result['files'], 1);
    expect(result['added'], 0);
  });

  test('revertTurn undoes exactly one turn and leaves the earlier one', () async {
    write('a.txt', 'one\ntwo\nthree\nfour\n');
    await git.commitTurn(repo.path, message: 'turn 1');
    write('b.txt', 'later\n');
    final second = await git.commitTurn(repo.path, message: 'turn 2');

    final reverted = await git.revertTurn(repo.path, second['sha']! as String);
    expect(reverted['ok'], isTrue);
    expect(File(p.join(repo.path, 'b.txt')).existsSync(), isFalse);
    expect(File(p.join(repo.path, 'a.txt')).readAsStringSync(), 'one\ntwo\nthree\nfour\n');
  });

  test('a revert that conflicts with later work is aborted and the branch is untouched', () async {
    write('a.txt', 'one\nBAD\nthree\n');
    final first = await git.commitTurn(repo.path, message: 'turn 1');
    write('a.txt', 'one\nWORSE\nthree\n');
    await git.commitTurn(repo.path, message: 'turn 2');
    final before = (await _git(repo.path, ['rev-parse', 'HEAD'])).stdout.toString().trim();

    final result = await git.revertTurn(repo.path, first['sha']! as String);
    expect(result, {'ok': false, 'reason': 'conflict'});
    expect((await _git(repo.path, ['rev-parse', 'HEAD'])).stdout.toString().trim(), before);
    expect((await _git(repo.path, ['status', '--porcelain'])).stdout.toString().trim(), isEmpty);
  });

  test('revertTurn refuses something that is not a commit id', () async {
    expect(() => git.revertTurn(repo.path, '--help'), throwsA(isA<GitCommandError>()));
  });
}
