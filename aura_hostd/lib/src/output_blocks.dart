/// Structured output blocks for a finished command, in the shape of the backend contract
/// (`docs/superpowers/specs/2026-12-05-ide-backend-api-contract.md`, section 5, `OutputBlock`).
///
/// Pure: text in, maps out. The `run` handler adds the result under `blocks`, so an IDE or a phone
/// can show "pytest -q, exit 1, 2 failed" as a card instead of a wall of text.
library;

/// Each stream is cut to this many characters (the tail: for a test run the end is the summary).
const int outputBlockStreamLimit = 4096;

/// The `command` block, plus a `test` block when [stdout]/[stderr] end in a recognised summary.
List<Map<String, Object?>> outputBlocksFor({
  required String command,
  required int exitCode,
  required String stdout,
  required String stderr,
}) {
  final blocks = <Map<String, Object?>>[
    {
      'type': 'command',
      'command': command,
      'exit_code': exitCode,
      'stdout': _tail(stdout),
      'stderr': _tail(stderr),
      'truncated': stdout.length > outputBlockStreamLimit || stderr.length > outputBlockStreamLimit,
    },
  ];
  final test = parseTestSummary('$stdout\n$stderr');
  if (test != null) {
    blocks.add({
      'type': 'test',
      'command': command,
      'exit_code': exitCode,
      'passed': test.passed,
      'failed': test.failed,
      'summary': test.summary,
    });
  }
  return blocks;
}

String _tail(String text) =>
    text.length <= outputBlockStreamLimit ? text : text.substring(text.length - outputBlockStreamLimit);

class TestSummary {
  const TestSummary({required this.passed, required this.failed, required this.summary});

  /// `null` when the runner's own summary does not say (`go test` prints a count only with `-v`).
  final int? passed;
  final int failed;
  final String summary;
}

int _int(String? s) => int.tryParse(s ?? '') ?? 0;

/// The summary of the last recognised runner in [output], or `null`. The *last* match wins: a
/// summary is printed at the end, and earlier lines can be progress output.
TestSummary? parseTestSummary(String output) {
  // pytest: "=== 2 failed, 41 passed, 1 skipped in 3.20s ===" or "41 passed in 1.1s".
  final pytest = RegExp(r'^=*\s*((?:\d+ (?:failed|passed|skipped|error|errors|xfailed|xpassed|warnings?|deselected)(?:, )?)+) in [\d.]+s',
          multiLine: true)
      .allMatches(output)
      .lastOrNull;
  if (pytest != null) {
    final line = pytest.group(1)!;
    return TestSummary(
      passed: _int(RegExp(r'(\d+) passed').firstMatch(line)?.group(1)),
      failed: _int(RegExp(r'(\d+) failed').firstMatch(line)?.group(1)) +
          _int(RegExp(r'(\d+) errors?').firstMatch(line)?.group(1)),
      summary: line.trim(),
    );
  }
  // dart test / flutter test: "00:05 +41 ~1 -2: Some tests failed." / "00:05 +41: All tests passed!"
  final dart = RegExp(r'\+(\d+)(?: ~\d+)?(?: -(\d+))?: (All tests passed!|Some tests failed\.)').allMatches(output).lastOrNull;
  if (dart != null) {
    final passed = _int(dart.group(1));
    final failed = _int(dart.group(2));
    return TestSummary(passed: passed, failed: failed, summary: failed > 0 ? '$failed failed, $passed passed' : '$passed passed');
  }
  // jest / vitest: "Tests:       2 failed, 41 passed, 43 total"
  final jest = RegExp(r'^Tests:\s+(.*\btotal)\s*$', multiLine: true).allMatches(output).lastOrNull;
  if (jest != null) {
    final line = jest.group(1)!;
    return TestSummary(
      passed: _int(RegExp(r'(\d+) passed').firstMatch(line)?.group(1)),
      failed: _int(RegExp(r'(\d+) failed').firstMatch(line)?.group(1)),
      summary: line.trim(),
    );
  }
  // cargo: "test result: FAILED. 41 passed; 2 failed; 0 ignored; ..."
  final cargo = RegExp(r'test result: (?:ok|FAILED)\. (\d+) passed; (\d+) failed').allMatches(output).lastOrNull;
  if (cargo != null) {
    final passed = _int(cargo.group(1));
    final failed = _int(cargo.group(2));
    return TestSummary(passed: passed, failed: failed, summary: failed > 0 ? '$failed failed, $passed passed' : '$passed passed');
  }
  // go test: package lines "ok  \tpkg\t0.1s" and "FAIL\tpkg"; counts only from "--- FAIL:".
  final goFail = RegExp(r'^--- FAIL: ', multiLine: true).allMatches(output).length;
  final goPkgFail = RegExp(r'^FAIL\s+\S+', multiLine: true).hasMatch(output);
  final goOk = RegExp(r'^ok\s+\S+\s+[\d.]+s', multiLine: true).hasMatch(output);
  if (goFail > 0 || goPkgFail || goOk) {
    return TestSummary(
      passed: null,
      failed: goFail,
      summary: goFail > 0 || goPkgFail ? (goFail > 0 ? '$goFail failed' : 'failed') : 'ok',
    );
  }
  return null;
}
