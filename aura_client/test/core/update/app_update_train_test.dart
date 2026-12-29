/// Release-train updates (docs/guides/app-updates.md): schema-2 manifests, build numbers,
/// channels, the phone's APK hand-off and the server's minimum build.
library;

import 'dart:convert';
import 'dart:io';

import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/core/update/app_build_info.dart';
import 'package:aura_client/core/update/presentation/app_update_overlays.dart';
import 'package:aura_client/core/update/update_required.dart';
import 'package:aura_client/desktop/update/desktop_update.dart';
import 'package:cryptography/cryptography.dart' as ed;
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

Map<String, dynamic> _trainSample() =>
    jsonDecode(File('test/fixtures/app-update-train.sample.json').readAsStringSync()) as Map<String, dynamic>;

AppVersion _v(String raw) => AppVersion.tryParse(raw)!;

class _Tokens extends TokenManager {
  _Tokens(super.ref);
  @override
  Future<String?> getValidAccessToken() async => 'jwt-test';
}

Future<(String, Future<String> Function(List<int>))> _signer() async {
  final pair = await ed.Ed25519().newKeyPair();
  final public = await pair.extractPublicKey();
  return (
    base64.encode(public.bytes),
    (List<int> bytes) async => base64.encode((await ed.Ed25519().sign(bytes, keyPair: pair)).bytes),
  );
}

Map<String, dynamic> _manifest({String kind = 'android', String channel = 'preview', int build = 1050, bool rollback = false}) => {
      'schema': 2,
      'kind': kind,
      'version': '3.0.1',
      'build': build,
      'channel': channel,
      'commit': '0123456789abcdef0123456789abcdef01234567',
      'tag': 'build-$build',
      'rollback': rollback,
      'platforms': {
        'android': {
          'url': 'https://github.com/o/r/releases/download/build-$build/aura-android-b$build.apk',
          'sha256': 'a' * 64,
          'size': 9,
        },
      },
    };


void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('schema-2 manifest', () {
    test('parses the sample release-train script writes', () {
      final m = UpdateManifest.fromJson(_trainSample());
      expect(m.build, 1042);
      expect(m.kind, 'desktop');
      expect(m.channel, 'preview');
      expect(m.platforms.keys, containsAll(['windows-x64', 'linux-x64']));
    });

    test('refuses a missing build, an unknown kind or channel', () {
      for (final bad in [
        {..._trainSample(), 'build': 0},
        {..._trainSample(), 'kind': 'ios'},
        {..._trainSample(), 'channel': 'beta'},
      ]) {
        expect(() => UpdateManifest.fromJson(bad), throwsA(isA<UpdateFormatException>()));
      }
    });
  });

  group('deciding by build number', () {
    final manifest = UpdateManifest.fromJson(_manifest(build: 1050));

    test('a newer build of the same version is offered', () {
      final offer = decideUpdate(_v('3.0.1'), manifest, 'android', currentBuild: 1042);
      expect(offer?.build, 1050);
      expect(offer?.isRollback, isFalse);
    });

    test('the same build is never offered, an older one only as a rollback', () {
      expect(decideUpdate(_v('3.0.1'), manifest, 'android', currentBuild: 1050), isNull);
      expect(decideUpdate(_v('3.0.1'), manifest, 'android', currentBuild: 1060), isNull);
      final rolled = UpdateManifest.fromJson(_manifest(build: 1050, rollback: true));
      expect(decideUpdate(_v('3.0.1'), rolled, 'android', currentBuild: 1060)?.isRollback, isTrue);
    });

    test('a build with no number still compares versions (schema 1 installs)', () {
      expect(decideUpdate(_v('3.0.0'), manifest, 'android'), isNotNull);
      expect(decideUpdate(_v('3.0.1'), manifest, 'android'), isNull);
    });
  });

  group('the signed feed', () {
    Future<DesktopUpdater> updater(Map<String, dynamic> served, {required String channel, String kind = 'android'}) async {
      final (publicKey, sign) = await _signer();
      final bytes = utf8.encode(jsonEncode(served));
      final signature = await sign(bytes);
      return DesktopUpdater(
        appVersion: '3.0.1',
        appBuild: 1042,
        kind: kind,
        channel: channel,
        feedBase: 'https://github.com/o/r/releases/download',
        platformKey: 'android',
        signingPublicKey: publicKey,
        client: MockClient((request) async => request.url.path.endsWith('.sig')
            ? http.Response(signature, 200)
            : http.Response.bytes(bytes, 200)),
      );
    }

    test('reads the manifest of its channel, for its own app', () async {
      final u = await updater(_manifest(), channel: 'preview');
      expect(u.manifestUrl, 'https://github.com/o/r/releases/download/channel-preview/android-update.json');
      expect((await u.check())?.build, 1050);
    });

    test('refuses a manifest signed for another channel or another app', () async {
      final wrongChannel = await updater(_manifest(channel: 'preview'), channel: 'stable');
      await expectLater(wrongChannel.check(), throwsA(isA<UpdateFormatException>()));
      final wrongKind = await updater(_manifest(kind: 'desktop'), channel: 'preview');
      await expectLater(wrongKind.check(), throwsA(isA<UpdateFormatException>()));
    });

    test('is off where there is no platform key (not Android)', () {
      final u = DesktopUpdater(
        appVersion: '3.0.1',
        kind: 'android',
        feedBase: 'https://github.com/o/r/releases/download',
        platformKey: '',
      );
      expect(u.enabled, isFalse);
    });
  });

  group('installing', () {
    test('the phone hands the checked APK to the package installer', () async {
      File? handed;
      final u = DesktopUpdater(
        appVersion: '3.0.1',
        kind: 'android',
        feedBase: 'https://github.com/o/r/releases/download',
        platformKey: 'android',
        apkInstaller: (apk) async => handed = apk,
      );
      final apk = File('${Directory.systemTemp.path}/aura-test.apk');
      await u.install(apk);
      expect(handed?.path, apk.path);
    });

    test('"When I quit" tells the Windows installer not to reopen the app', () async {
      List<String>? args;
      final u = DesktopUpdater(
        appVersion: '3.0.1',
        manifestUrl: 'https://example.test/desktop-update.json',
        platformKey: 'windows-x64',
        launch: (exe, a) async => args = a,
      );
      await u.install(File('setup.exe'), relaunch: false);
      expect(args, containsAll(['/VERYSILENT', '/NORELAUNCH=1']));
      await u.install(File('setup.exe'));
      expect(args, isNot(contains('/NORELAUNCH=1')));
    });
  });

  group('build info', () {
    test('feed URLs only for an https base', () {
      expect(updateFeedUrl('desktop', 'stable', base: 'https://x.test/releases/download/'),
          'https://x.test/releases/download/channel-stable/desktop-update.json');
      expect(updateFeedUrl('desktop', 'stable', base: ''), isNull);
      expect(updateFeedUrl('desktop', 'stable', base: 'http://x.test'), isNull);
    });

    test('platform names match the server policy', () {
      expect(clientPlatformName(web: true), 'web');
      expect(clientPlatformName(web: false, platform: TargetPlatform.android), 'android');
      expect(clientPlatformName(web: false, platform: TargetPlatform.windows), 'windows');
      expect(clientPlatformName(web: false, platform: TargetPlatform.macOS), 'macos');
    });

    test('version labels', () {
      expect(appVersionLabel(version: '3.0.1', build: 1042), '3.0.1 (1042)');
      expect(appVersionLabel(version: '3.0.1', build: 0), '3.0.1');
      expect(appVersionLabel(version: '', build: 0), '');
    });

    test('the releases page sits next to the download feed', () {
      expect(releasesPageUrl(base: 'https://github.com/o/r/releases/download').toString(),
          'https://github.com/o/r/releases');
      expect(releasesPageUrl(base: ''), isNull);
    });
  });

  group('minimum build', () {
    tearDown(() => UpdateRequiredNotifier.currentBuildOverride = null);

    test('build headers are sent only by a numbered, non-web build', () {
      expect(clientBuildHeaders(build: 1042, platform: 'android'),
          {'X-AURA-Client-Platform': 'android', 'X-AURA-Client-Build': '1042'});
      expect(clientBuildHeaders(build: 0, platform: 'android'), isEmpty);
      expect(clientBuildHeaders(build: 1042, platform: 'web'), isEmpty);
    });

    test('reads min_build from a 426 body and from the public policy', () {
      const body = '{"error":"client_update_required","message":"x","retryable":false,'
          '"details":{"platform":"android","build":119,"min_build":120},"platform":"android","min_build":120}';
      expect(minBuildFromUpdateRequired(426, body), 120);
      expect(minBuildFromUpdateRequired(400, body), isNull);
      expect(minBuildFromUpdateRequired(426, '{"error":"other"}'), isNull);
      expect(minBuildFromUpdateRequired(426, 'not json'), isNull);
      expect(
          minBuildFromPolicy({
            'platforms': {
              'android': {'min_build': 120},
              'windows': {'min_build': null},
            },
          }, 'android'),
          120);
      expect(minBuildFromPolicy({'platforms': {'windows': {'min_build': null}}}, 'windows'), isNull);
    });

    test('a minimum this build meets is ignored; a source build is never held back', () {
      final container = ProviderContainer();
      addTearDown(container.dispose);
      final notifier = container.read(updateRequiredProvider.notifier);
      notifier.report(120, currentBuild: 0);
      expect(container.read(updateRequiredProvider), isNull);
      notifier.report(120, currentBuild: 120);
      expect(container.read(updateRequiredProvider), isNull);
      notifier.report(120, currentBuild: 119);
      expect(container.read(updateRequiredProvider), 120);
    });

    test('a 426 from any API call switches the app to Update required', () async {
      UpdateRequiredNotifier.currentBuildOverride = 119;
      final client = MockClient((_) async => http.Response(
          '{"error":"client_update_required","message":"old","retryable":false,"details":{},'
          '"platform":"android","min_build":120}',
          426));
      final container = ProviderContainer(overrides: [
        tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
        auraApiClientProvider.overrideWith((ref) => AuraApiClient(ref, httpClient: client)),
      ]);
      addTearDown(container.dispose);
      final response = await container.read(auraApiClientProvider).request(method: 'GET', path: '/api/v3/x');
      expect(response.statusCode, 426);
      expect(container.read(updateRequiredProvider), 120);
    });
  });
}
