import 'dart:io';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';

/// The pieces of the web shell (`web/`) that the app's behaviour in a browser depends on, and
/// that nothing else would notice drifting. Read as files: they are not Dart.
void main() {
  final web = Directory('web');

  test('the Firebase SDK pinned in web/firebase-sdk.js is the one firebase_core_web supports',
      () {
    final script = File('${web.path}/firebase-sdk.js').readAsStringSync();
    final pinned = RegExp(r"var version = '([^']+)'").firstMatch(script)?.group(1);
    expect(pinned, isNotNull, reason: 'web/firebase-sdk.js has no version line');

    // `flutter test` cannot resolve package URIs through the isolate; the package config lists
    // where each package lives.
    final config = jsonDecode(File('.dart_tool/package_config.json').readAsStringSync()) as Map<String, dynamic>;
    final package = (config['packages'] as List).cast<Map<String, dynamic>>().firstWhere(
          (p) => p['name'] == 'firebase_core_web',
        );
    var rootUri = package['rootUri'] as String;
    if (!rootUri.endsWith('/')) rootUri = '$rootUri/'; // a directory URI, or resolve() drops its last segment
    final root = File('.dart_tool/package_config.json').absolute.parent.uri.resolve(rootUri);
    final versionFile = File.fromUri(root.resolve('${package['packageUri'] ?? 'lib/'}src/firebase_sdk_version.dart'));
    final supported = RegExp(r"supportedFirebaseJsSdkVersion = '([^']+)'")
        .firstMatch(versionFile.readAsStringSync())
        ?.group(1);
    expect(
      pinned,
      supported,
      reason: 'firebase_core_web now supports $supported; update the version in web/firebase-sdk.js '
          '(and re-check the CSP in aura_web/nginx/security-headers-app.conf).',
    );
  });

  test('the SDK modules are placed where firebase_core_web looks, and the app waits for them', () {
    final script = File('${web.path}/firebase-sdk.js').readAsStringSync();
    expect(script, contains('window.firebase_core ='));
    expect(script, contains('window.firebase_auth ='));
    // Core first, then auth: never concurrently.
    expect(script.indexOf('firebase-app.js'), lessThan(script.indexOf('firebase-auth.js')));

    final bootstrap = File('${web.path}/flutter_bootstrap.js').readAsStringSync();
    expect(bootstrap, contains('{{flutter_js}}'));
    expect(bootstrap, contains('{{flutter_build_config}}'));
    expect(bootstrap, contains('window.__auraFirebaseReady'));
    expect(bootstrap, contains('_flutter.loader.load('));
  });

  test('a stalled Firebase SDK request cannot hold the app back or leave a half-set SDK', () {
    final bootstrap = File('${web.path}/flutter_bootstrap.js').readAsStringSync();
    final wait = int.parse(RegExp(r'FIREBASE_WAIT_MS = (\d+)').firstMatch(bootstrap)!.group(1)!);
    expect(wait, inInclusiveRange(3000, 8000), reason: 'the wait must be short enough to feel like a boot, long enough for a slow link');
    // The wait is a race against a timer, and the app starts after it either way.
    expect(bootstrap, contains('Promise.race('));
    expect(bootstrap, contains('window.__auraFirebaseAbandoned = true'));
    expect(bootstrap.indexOf('Promise.race('), lessThan(bootstrap.indexOf('_flutter.loader.load(')));
    expect(bootstrap, isNot(contains('await window.__auraFirebaseReady;')), reason: 'an unbounded wait is the bug');

    // A late SDK is dropped, and core/auth are published together or not at all.
    final script = File('${web.path}/firebase-sdk.js').readAsStringSync();
    final abandonedCheck = script.indexOf('if (window.__auraFirebaseAbandoned) return;');
    expect(abandonedCheck, isNonNegative);
    expect(abandonedCheck, lessThan(script.indexOf('window.firebase_core =')));
    expect(abandonedCheck, lessThan(script.indexOf('window.firebase_auth =')));
    expect(RegExp(r'window\.firebase_core = await import').hasMatch(script), isFalse,
        reason: 'core must not be published straight from the import');
  });

  test('the splash turns into a visible, reloadable failure message instead of vanishing', () {
    final splash = File('${web.path}/splash.js').readAsStringSync();
    expect(splash, contains('AURA could not start. Check your connection and reload.'));
    expect(splash, contains('window.location.href'));
    expect(splash, contains("addEventListener('flutter-first-frame', remove)"));
    // The fallback shows the failure; it no longer removes the splash on its own.
    expect(splash, contains('window.setTimeout(showFailure,'));
    expect(splash, isNot(contains('window.setTimeout(remove')));
    // No inline-script or markup injection: the page's CSP has no 'unsafe-inline' for scripts.
    expect(splash, isNot(contains('innerHTML')));
    final css = File('${web.path}/splash.css').readAsStringSync();
    expect(css, contains('.aura-splash-error'));
    expect(css, contains('.aura-splash-reload'));
  });

  test('index.html loads the SDK script before the app, and uses no inline script', () {
    final html = File('${web.path}/index.html').readAsStringSync();
    expect(html.indexOf('firebase-sdk.js'), lessThan(html.indexOf('flutter_bootstrap.js')));
    expect(html, contains(r'<base href="$FLUTTER_BASE_HREF">'));
    // The host's CSP has no 'unsafe-inline' for scripts: every <script> must have a src.
    final inline = RegExp(r'<script(?![^>]*\bsrc=)[^>]*>').allMatches(html);
    expect(inline, isEmpty);
  });

  test('the manifest names the product, not the Flutter template', () {
    final manifest = File('${web.path}/manifest.json').readAsStringSync();
    expect(manifest, contains('"name": "AURA AI"'));
    expect(manifest, isNot(contains('A new Flutter project')));
    expect(manifest, isNot(contains('aura_client')));
  });

  test('a visitor without JavaScript sees the message, not an endless splash', () {
    final html = File('${web.path}/index.html').readAsStringSync();
    // The splash is opaque and fixed over the page; only a <noscript><style> can hide it without script.
    expect(
      RegExp(r'<noscript>\s*<style>[^<]*#aura-splash[^<]*display:\s*none', multiLine: true).hasMatch(html),
      isTrue,
      reason: 'index.html must hide #aura-splash inside a <noscript><style> so the no-JS message shows',
    );
    expect(html, contains('AURA AI needs JavaScript to run.'));
    // The CSP keeps style-src 'unsafe-inline', which that rule needs; no inline script either way.
    final csp = File('../aura_web/nginx/security-headers-app.conf').readAsStringSync();
    expect(RegExp(r"style-src[^;]*'unsafe-inline'").hasMatch(csp), isTrue);
  });

  test('the shell colours match the painted dark/light backgrounds (no flash, matching browser chrome)', () {
    // The app's dark background comes from the shared token source (design/tokens), which the
    // palette is generated from.
    final tokens = jsonDecode(File('../design/tokens/aura.tokens.json').readAsStringSync()) as Map<String, dynamic>;
    final dark = (((tokens['color'] as Map)['aura'] as Map)['dark'] as Map)['background']
        .toString()
        .replaceFirst('#', '')
        .toLowerCase();
    final shell = {
      'index.html': File('${web.path}/index.html').readAsStringSync(),
      'manifest.json': File('${web.path}/manifest.json').readAsStringSync(),
      'splash.css': File('${web.path}/splash.css').readAsStringSync(),
      'pubspec.yaml': File('pubspec.yaml').readAsStringSync(),
    };
    shell.forEach((name, text) {
      final lower = text.toLowerCase();
      expect(lower, contains('#$dark'), reason: '$name must use the dark background #$dark');
      expect(lower, isNot(contains('#0a0f1f')), reason: '$name still has the old dark colour');
    });
  });

  test('the manifest has a language and a stable id', () {
    final manifest = jsonDecode(File('${web.path}/manifest.json').readAsStringSync()) as Map<String, dynamic>;
    expect(manifest['lang'], 'en');
    expect(manifest['id'], '/app/');
  });
}
