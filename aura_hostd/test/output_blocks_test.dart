import 'package:aura_hostd/src/output_blocks.dart';
import 'package:test/test.dart';

void main() {
  group('parseTestSummary', () {
    test('pytest, failures and passes', () {
      final t = parseTestSummary('...\n=== 2 failed, 41 passed, 1 skipped in 3.20s ===\n')!;
      expect((t.passed, t.failed), (41, 2));
      expect(t.summary, '2 failed, 41 passed, 1 skipped');
    });
    test('pytest, all passed without the banner', () {
      final t = parseTestSummary('41 passed in 1.10s\n')!;
      expect((t.passed, t.failed), (41, 0));
    });
    test('pytest errors count as failures', () {
      expect(parseTestSummary('=== 1 error, 3 passed in 0.5s ===')!.failed, 1);
    });
    test('dart / flutter test', () {
      expect(parseTestSummary('00:05 +41 ~1 -2: Some tests failed.')!.failed, 2);
      final ok = parseTestSummary('00:05 +41: All tests passed!')!;
      expect((ok.passed, ok.failed, ok.summary), (41, 0, '41 passed'));
    });
    test('the last dart progress line wins', () {
      expect(parseTestSummary('00:01 +1: a\n00:02 +2: b\n00:02 +2: All tests passed!')!.passed, 2);
    });
    test('jest', () {
      final t = parseTestSummary('Tests:       2 failed, 41 passed, 43 total\n')!;
      expect((t.passed, t.failed), (41, 2));
    });
    test('cargo', () {
      final t = parseTestSummary('test result: FAILED. 41 passed; 2 failed; 0 ignored')!;
      expect((t.passed, t.failed), (41, 2));
    });
    test('go: counts only what the output says', () {
      final bad = parseTestSummary('--- FAIL: TestA (0.00s)\nFAIL\texample.com/x\t0.01s\n')!;
      expect((bad.passed, bad.failed), (null, 1));
      expect(parseTestSummary('ok  \texample.com/x\t0.012s\n')!.summary, 'ok');
    });
    test('ordinary output is not a test run', () {
      expect(parseTestSummary('total 4\ndrwxr-xr-x 2 a a 4096 .\n'), isNull);
    });
  });

  group('outputBlocksFor', () {
    test('always a command block; a test block only for a recognised summary', () {
      final plain = outputBlocksFor(command: 'ls', exitCode: 0, stdout: 'a\n', stderr: '');
      expect(plain.map((b) => b['type']), ['command']);
      final tests = outputBlocksFor(command: 'pytest -q', exitCode: 1, stdout: '=== 2 failed, 3 passed in 1s ===', stderr: '');
      expect(tests.map((b) => b['type']), ['command', 'test']);
      expect(tests[1]['failed'], 2);
      expect(tests[1]['exit_code'], 1);
    });
    test('long streams keep their tail and say they were cut', () {
      final big = 'x' * 5000 + 'END';
      final b = outputBlocksFor(command: 'c', exitCode: 0, stdout: big, stderr: '').first;
      expect((b['stdout'] as String).length, outputBlockStreamLimit);
      expect((b['stdout'] as String).endsWith('END'), isTrue);
      expect(b['truncated'], isTrue);
    });
  });
}
