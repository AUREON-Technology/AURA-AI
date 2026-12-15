/// Argument handling for `aura_hostd auth ...`, kept out of `bin/` so it can be tested.
library;

/// What `auth set-token` was given, and where it came from.
class SetTokenInput {
  const SetTokenInput(this.token, {required this.fromArgv});

  /// The token, trimmed; `null` when none was given anywhere.
  final String? token;

  /// The token was on the command line, where every process on this computer can read it (the
  /// process list, shell history). Still accepted, for older scripts, with a warning.
  final bool fromArgv;
}

/// Audit D-P3 (2026-12-10): `auth set-token <token>` put the device token in argv. The token can
/// now come from stdin instead -- `auth set-token -`, or `auth set-token` with no token -- so it
/// never appears in the process list: `aura_hostd auth set-token - < token.txt`.
///
/// [args] is the whole command line (`['auth', 'set-token', ...]`); [readLine] reads one line of
/// stdin (`stdin.readLineSync`), called only when the token is not on the command line.
SetTokenInput readSetTokenInput(List<String> args, String? Function() readLine) {
  final positional = <String>[];
  for (var i = 2; i < args.length; i++) {
    if (args[i] == '--backend-url') {
      i++; // its value
      continue;
    }
    positional.add(args[i]);
  }
  if (positional.isNotEmpty && positional.first != '-') {
    return SetTokenInput(_nonEmpty(positional.first), fromArgv: true);
  }
  return SetTokenInput(_nonEmpty(readLine()), fromArgv: false);
}

String? _nonEmpty(String? value) {
  final trimmed = value?.trim();
  return trimmed == null || trimmed.isEmpty ? null : trimmed;
}

/// Printed when the token came from argv.
const argvTokenWarning =
    'Warning: a token on the command line is visible to other processes and may be saved in '
    'your shell history. Next time pipe it in instead: aura_hostd auth set-token - < token.txt';
