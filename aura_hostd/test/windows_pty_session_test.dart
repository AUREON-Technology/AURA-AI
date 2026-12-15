/// Round trip through the Windows ConPTY [PtySession] with a real PowerShell.
///
/// `dart test` runs with its standard handles redirected, as the daemon's are when the desktop
/// app starts it. Without `STARTF_USESTDHANDLES` the shell takes those handles instead of the
/// pseudoconsole: it prints into the daemon's own output and the terminal stays blank. Run
/// from an interactive console, this test cannot tell the difference.
@TestOn('windows')
library;

import 'dart:convert';
import 'dart:io';

import 'package:aura_hostd/src/pty_session.dart';
import 'package:test/test.dart';

void main() {
  test('what the shell prints comes back on the session, not on the daemon\'s own output', () async {
    final session = PtySession(sessionId: 'win-roundtrip', workingDirectory: Directory.systemTemp.path);
    addTearDown(session.dispose);

    final seen = StringBuffer();
    // Everything the terminal showed, once it shows the marker or the session ends without it.
    final shown = session.output
        .map((bytes) {
          seen.write(utf8.decode(bytes, allowMalformed: true));
          return seen.toString();
        })
        .firstWhere((text) => text.contains('aura-pty-marker'), orElse: seen.toString);

    await session.start();
    // Joined by the shell, so the echo of the typed line alone does not satisfy the test.
    session.write(utf8.encode("echo ('aura-' + 'pty-marker')\r"));

    expect(
      await shown.timeout(const Duration(seconds: 30), onTimeout: seen.toString),
      contains('aura-pty-marker'),
    );
  });
}
