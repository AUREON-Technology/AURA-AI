import 'dart:io';

import 'package:aura_hostd/src/command_policy.dart';
import 'package:aura_hostd/src/process_tree.dart';
import 'package:test/test.dart';

/// Both platforms' branches run on every runner: the host OS only picks the default, so a
/// Linux-only CI cannot silently stop covering the Windows reading (and vice versa).
void main() {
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
  });
}
