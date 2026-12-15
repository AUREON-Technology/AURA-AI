// INT-C01 (client half): every backend host a web release build can talk to must be named in the
// CSP `connect-src` of the web app (aura_web/nginx/security-headers-app.conf), or the browser
// blocks the request and the app looks offline.
//
// BackendUrlPolicy.runtimeAllowlistedHosts is the *validation* allowlist; what a release build
// can actually select is narrower (BackendUrlSettings.selectableEnvironments is production only
// in release). The hosts below are on the allowlist but deliberately NOT in the CSP: they are not
// selectable in a release build, so the web app never calls them. Adding one to the CSP widens
// the policy for nothing; making one selectable in release must add it to the CSP, and this test
// is what fails until it does.
import 'dart:io';

import 'package:aura_client/core/config/backend_url_policy.dart';
import 'package:aura_client/core/config/backend_url_settings.dart';
import 'package:flutter_test/flutter_test.dart';

/// Allowlisted, not selectable in a release build, therefore intentionally absent from connect-src.
const _intentionallyNotInCsp = <String>{
  'aureon-ai.tech', // the apex still answers 404 (BackendUrlSettings.productionUrl note)
  'dev.aureon-ai.tech', // stopped resolving in DNS; offered in debug/profile builds only
  'aura-ai-production-03a4.up.railway.app', // the raw Railway URL, a fallback, never a preset
};

String _connectSrc() {
  final file = File('../aura_web/nginx/security-headers-app.conf');
  expect(file.existsSync(), isTrue, reason: 'run from aura_client/ inside the full repository');
  final policy = RegExp(r'Content-Security-Policy "([^"]*)"').firstMatch(file.readAsStringSync());
  expect(policy, isNotNull, reason: 'no Content-Security-Policy header in the file');
  return policy!.group(1)!
      .split(';')
      .map((d) => d.trim())
      .firstWhere((d) => d.startsWith('connect-src '));
}

/// Whether [host] is covered by a source in [connectSrc] over https (and wss for the websocket).
bool _covers(String connectSrc, String host, String scheme) {
  for (final source in connectSrc.split(RegExp(r'\s+'))) {
    if (!source.startsWith('$scheme://')) continue;
    final allowed = source.substring(scheme.length + 3);
    if (allowed == host) return true;
    if (allowed.startsWith('*.') && host.endsWith(allowed.substring(1))) return true;
  }
  return false;
}

void main() {
  late bool previousRelease;
  setUp(() => previousRelease = BackendUrlSettings.releaseBuild);
  tearDown(() => BackendUrlSettings.releaseBuild = previousRelease);

  test('every host a release build can select is in connect-src (https and wss)', () {
    BackendUrlSettings.releaseBuild = true;
    final selectable = {
      for (final env in BackendUrlSettings.selectableEnvironments)
        Uri.parse(BackendUrlSettings.urlFor(env)).host,
    };
    expect(selectable, isNotEmpty);
    final connectSrc = _connectSrc();
    for (final host in selectable) {
      expect(_covers(connectSrc, host, 'https'), isTrue, reason: '$host missing from connect-src (https)');
      expect(_covers(connectSrc, host, 'wss'), isTrue, reason: '$host missing from connect-src (wss, live voice)');
    }
  });

  test('each allowlisted host is either in connect-src or on the documented exclusion list', () {
    BackendUrlSettings.releaseBuild = true;
    final connectSrc = _connectSrc();
    final selectable = {
      for (final env in BackendUrlSettings.selectableEnvironments)
        Uri.parse(BackendUrlSettings.urlFor(env)).host,
    };
    final uncovered = BackendUrlPolicy.runtimeAllowlistedHosts
        .where((h) => !_covers(connectSrc, h, 'https'))
        .toSet();
    expect(uncovered, _intentionallyNotInCsp,
        reason: 'the hosts missing from connect-src must be exactly the documented exclusions');
    expect(uncovered.intersection(selectable), isEmpty,
        reason: 'an excluded host became selectable in release: add it to the CSP');
  });

  test('the exclusions are all really on the allowlist (the list cannot go stale)', () {
    expect(BackendUrlPolicy.runtimeAllowlistedHosts.containsAll(_intentionallyNotInCsp), isTrue);
  });
}
