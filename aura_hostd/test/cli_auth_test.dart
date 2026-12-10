// Audit D-P3 (2026-12-10): `aura_hostd auth set-token <token>` put the device token in argv,
// readable by every process on the computer. The token can now come from stdin.
import 'package:aura_hostd/src/cli_auth.dart';
import 'package:test/test.dart';

void main() {
  String? Function() stdinWith(String? line, List<int> calls) => () {
        calls.add(1);
        return line;
      };

  test('`set-token -` reads the token from stdin, and it is never treated as argv', () {
    final calls = <int>[];
    final input = readSetTokenInput(['auth', 'set-token', '-'], stdinWith('  tok-123\n', calls));
    expect(input.token, 'tok-123');
    expect(input.fromArgv, isFalse);
    expect(calls, hasLength(1));
  });

  test('`set-token` with no token reads stdin too, with --backend-url anywhere', () {
    final calls = <int>[];
    final input = readSetTokenInput(
      ['auth', 'set-token', '--backend-url', 'https://api.example.test'],
      stdinWith('tok-456', calls),
    );
    expect(input.token, 'tok-456');
    expect(input.fromArgv, isFalse);
  });

  test('a token on the command line still works for old scripts, flagged for a warning', () {
    final calls = <int>[];
    final input = readSetTokenInput(
      ['auth', 'set-token', '--backend-url', 'https://api.example.test', 'tok-789'],
      stdinWith('unused', calls),
    );
    expect(input.token, 'tok-789');
    expect(input.fromArgv, isTrue);
    expect(calls, isEmpty, reason: 'stdin was read although the token was given');
    expect(argvTokenWarning, contains('set-token -'));
  });

  test('an empty stdin gives no token, so nothing blank is saved', () {
    expect(readSetTokenInput(['auth', 'set-token', '-'], () => null).token, isNull);
    expect(readSetTokenInput(['auth', 'set-token'], () => '   ').token, isNull);
  });
}
