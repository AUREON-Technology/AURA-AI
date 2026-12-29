// Keeps `flutter test` off the internet.
//
// A plain `test()` never starts Flutter's test binding, so nothing stops its HttpClient from
// reaching a real host, and the app's default backend is production. Six test files did just that:
// each asked the live server for an attestation nonce on every run, and the server's log read as
// sign-ins that never finished (2026-12-29). Widget tests are unaffected: the binding installs its
// own overrides, which answer every request with a canned 400.

import 'dart:io';

/// Refuses every connection that would leave this machine. Loopback servers keep working.
class NetworkGuard extends HttpOverrides {
  /// Hosts already reported, so one file prints one line for each.
  final Set<String> _reported = {};

  @override
  HttpClient createHttpClient(SecurityContext? context) {
    return super.createHttpClient(context)
      // Without this a machine's own proxy would be dialled for a loopback address too.
      ..findProxy = ((_) => 'DIRECT')
      ..connectionFactory = (uri, proxyHost, proxyPort) async {
        if (!isLoopback(uri.host)) {
          if (_reported.add(uri.host)) {
            stderr.writeln('[NetworkGuard] blocked a test request to ${uri.host}${uri.path}');
          }
          throw SocketException('NetworkGuard: tests may not reach ${uri.host}');
        }
        return uri.isScheme('https')
            ? SecureSocket.startConnect(uri.host, uri.port, context: context)
            : Socket.startConnect(uri.host, uri.port);
      };
  }

  static bool isLoopback(String host) =>
      host == 'localhost' || (InternetAddress.tryParse(host)?.isLoopback ?? false);
}
