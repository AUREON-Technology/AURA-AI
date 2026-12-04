import 'dart:io';

import 'package:aura_hostd/src/command_policy.dart';
import 'package:aura_hostd/src/process_tree.dart';
import 'package:test/test.dart';

/// Both platforms' branches run on every runner: the host OS only picks the default, so a
/// Linux-only CI cannot silently stop covering the Windows reading (and vice versa).
void main() {
  group("sh reading of a backslash", shellReadingTests);
  final hostIsWindows = Platform.isWindows;
  tearDown(() {
    commandPolicyIsWindows = hostIsWindows;
    processTreeIsWindows = hostIsWindows;
  });

  group('command policy backslash reading', () {
    const root = '/work/repo';
    CommandVerdict evaluate(String c) =>
        evaluateCommand(c, workspaceTrusted: true, workspaceRoot: root, cwd: root);

    test('POSIX: a backslash is an escape, so `.\\/etc` stays inside the folder', () {
      commandPolicyIsWindows = false;
      expect(evaluate(r'cat .\./etc/passwd').isAllowed, isTrue);
    });

    test('Windows: a backslash is a separator, so a climb out is refused', () {
      commandPolicyIsWindows = true;
      expect(evaluate(r'cat ..\x').isAllowed, isFalse);
      expect(evaluate(r'cat ..\..\etc\passwd').isAllowed, isFalse);
      expect(evaluate(r'cat src\main.dart').isAllowed, isTrue);
    });

    test('a plain in-workspace read is allowed under both readings', () {
      for (final windows in [false, true]) {
        commandPolicyIsWindows = windows;
        expect(evaluate('cat src/main.dart').isAllowed, isTrue, reason: 'windows=$windows');
      }
    });
  });

  group('process tree kill', () {
    test('Windows strategy asks taskkill for the whole tree, then reaps the command', () async {
      if (hostIsWindows) return; // the real taskkill is covered by the host's own run
      final calls = <List<String>>[];
      processTreeIsWindows = true;
      processTreeTaskkill = (args) async {
        calls.add(args);
        return ProcessResult(0, 0, '', '');
      };
      addTearDown(() => processTreeTaskkill = (a) => Process.run('taskkill', a));
      final tree = await ProcessTree.start(
        ['sleep', '30'],
        workingDirectory: Directory.systemTemp.path,
        environment: {'PATH': Platform.environment['PATH'] ?? ''},
      );
      await tree.kill();
      expect(calls, hasLength(1));
      expect(calls.single, ['/F', '/T', '/PID', '${tree.process.pid}']);
      expect(await tree.process.exitCode, isNot(0));
    });

    test('Windows strategy still ends the command when taskkill fails', () async {
      if (hostIsWindows) return;
      processTreeIsWindows = true;
      processTreeTaskkill = (args) async => throw const ProcessException('taskkill', []);
      addTearDown(() => processTreeTaskkill = (a) => Process.run('taskkill', a));
      final tree = await ProcessTree.start(
        ['sleep', '30'],
        workingDirectory: Directory.systemTemp.path,
        environment: {'PATH': Platform.environment['PATH'] ?? ''},
      );
      await tree.kill();
      expect(await tree.process.exitCode, isNot(0));
    });

    test('POSIX strategy kills a backgrounded grandchild too', () async {
      if (hostIsWindows) return;
      final tree = await ProcessTree.start(
        ['sh', '-c', 'sleep 30 & echo \$!; wait'],
        workingDirectory: Directory.systemTemp.path,
        environment: {'PATH': Platform.environment['PATH'] ?? ''},
      );
      final child = int.parse(
          (await tree.process.stdout.transform(const SystemEncoding().decoder).first).trim());
      await tree.kill();
      await Future<void>.delayed(const Duration(milliseconds: 300));
      expect(Process.killPid(child, ProcessSignal.sigcont), isFalse,
          reason: 'the grandchild must be gone');
    });

    // Platform-neutral: no pid crosses the shell boundary (Git Bash's `$!` is not a Windows pid),
    // so the grandchild is watched by what it writes. A live detached child keeps appending to the
    // heartbeat file; after `kill()` the file must stop growing, on POSIX and on Windows alike.
    test('a detached grandchild stops running when the tree is killed (every platform)', () async {
      final dir = Directory.systemTemp.createTempSync('aura-hostd-tree-');
      addTearDown(() => dir.deleteSync(recursive: true));
      final beat = File('${dir.path}/beat.txt');
      final tree = await ProcessTree.start(
        ['sh', '-c', '(while true; do echo x >> beat.txt; sleep 0.1; done) & wait'],
        workingDirectory: dir.path,
        environment: {'PATH': Platform.environment['PATH'] ?? ''},
      );
      final deadline = DateTime.now().add(const Duration(seconds: 10));
      while ((!beat.existsSync() || beat.lengthSync() < 3) && DateTime.now().isBefore(deadline)) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
      expect(beat.existsSync() && beat.lengthSync() >= 3, isTrue,
          reason: 'the premise: the grandchild is running');
      await tree.kill();
      await Future<void>.delayed(const Duration(seconds: 1));
      final settled = beat.lengthSync();
      await Future<void>.delayed(const Duration(milliseconds: 800));
      expect(beat.lengthSync(), settled, reason: 'the grandchild kept writing after the kill');
    }, timeout: const Timeout(Duration(seconds: 40)));
  });
}

/// The command runs under `sh` (Git Bash on Windows) on every platform, so a backslash is an escape
/// there even when the policy also reads it as a Windows separator. A command stays in the
/// read-only tier only if it stays inside under both readings.
void shellReadingTests() {
  final hostIsWindows = Platform.isWindows;
  late Directory sandbox;
  late String root;

  setUp(() {
    sandbox = Directory.systemTemp.createTempSync('aura-hostd-bs-');
    root = Directory('${sandbox.path}/work').absolute.path;
    Directory(root).createSync();
    File('${sandbox.path}/outside-dummy.txt').writeAsStringSync('secret');
    root = Directory(root).resolveSymbolicLinksSync();
  });
  tearDown(() {
    commandPolicyIsWindows = hostIsWindows;
    sandbox.deleteSync(recursive: true);
  });

  CommandVerdict untrusted(String c) =>
      evaluateCommand(c, workspaceTrusted: false, workspaceRoot: root, cwd: root);

  for (final windows in [false, true]) {
    test(r'untrusted: `cat .\./outside-dummy.txt` is not read-only (windows reading=' '$windows)', () {
      commandPolicyIsWindows = windows;
      // sh turns `.\.` into `..`, so this opens the parent folder's file.
      final shell = Process.runSync('sh', ['-c', r'cat .\./outside-dummy.txt'],
          workingDirectory: root);
      if (!hostIsWindows) expect(shell.stdout, 'secret', reason: 'the premise: sh reads the parent');
      final verdict = untrusted(r'cat .\./outside-dummy.txt');
      expect(verdict.decision, CommandDecision.needsApproval);
    });

    test(r'untrusted: an in-folder file is still read-only (windows reading=' '$windows)', () {
      commandPolicyIsWindows = windows;
      File('$root/note.txt').writeAsStringSync('hi');
      expect(untrusted('cat note.txt').isAllowed, isTrue);
    });
  }
}
