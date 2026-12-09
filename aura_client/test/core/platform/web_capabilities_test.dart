import 'package:aura_client/core/platform/web_capabilities.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('a browser has no voice note, no live voice and no local daemon', () {
    expect(voiceNoteAvailable(isWeb: true), isFalse);
    expect(liveVoiceRouteAvailable(isWeb: true), isFalse);
    expect(localDaemonAvailable(isWeb: true), isFalse);
  });

  test('every other build keeps voice notes and live voice', () {
    expect(voiceNoteAvailable(isWeb: false), isTrue);
    expect(liveVoiceRouteAvailable(isWeb: false), isTrue);
  });

  test('only a desktop build can supervise a local daemon; a phone cannot run aura_hostd', () {
    for (final desktop in [TargetPlatform.windows, TargetPlatform.linux, TargetPlatform.macOS]) {
      expect(localDaemonAvailable(isWeb: false, platform: desktop), isTrue, reason: '$desktop');
    }
    for (final phone in [TargetPlatform.android, TargetPlatform.iOS, TargetPlatform.fuchsia]) {
      expect(localDaemonAvailable(isWeb: false, platform: phone), isFalse, reason: '$phone');
    }
  });

  test('the test host is not a browser', () {
    expect(voiceNoteAvailable(), isTrue);
    expect(liveVoiceRouteAvailable(), isTrue);
  });
}
