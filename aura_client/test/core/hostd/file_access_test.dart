// When file access (the host daemon) runs: it starts with AURA only when the person chose that and
// did not turn it off, and how it last ended is remembered (2026-12-30: it had stopped, nothing
// started it again, and nothing could say when or why).

import 'dart:async';

import 'package:aura_client/core/hostd/file_access.dart';
import 'package:aura_client/core/hostd/hostd_control_client.dart';
import 'package:aura_client/core/hostd/hostd_providers.dart';
import 'package:aura_client/core/hostd/hostd_supervisor.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Supervisor extends HostdSupervisor {
  final started = <String>[];
  Object? failWith;
  final _ends = StreamController<HostdExit>.broadcast();

  @override
  Stream<HostdExit> get exits => _ends.stream;

  @override
  Future<void> start(String executablePath) async {
    started.add(executablePath);
    if (failWith case final error?) throw error;
  }

  void end(HostdExit exit) => _ends.add(exit);
}

class _Client extends HostdControlClient {
  _Client(this.answer);

  /// What `/status` answers: a map, or the error it throws.
  Object answer;

  @override
  Future<Map<String, dynamic>> status() async {
    final now = answer;
    return now is Map<String, dynamic> ? now : throw now;
  }
}

class _Path extends HostdExecutablePathNotifier {
  _Path(this.path);
  final String? path;

  @override
  Future<String?> build() async => path;
}

void main() {
  final off = HostdControlUnavailable('off');

  setUp(() => SharedPreferences.setMockInitialValues({}));

  ({ProviderContainer container, _Supervisor supervisor, StreamController<HostdStatusSnapshot> polls}) make({
    Object? answer,
    String? path = r'C:\AURA\aura_hostd.exe',
    String? bundled,
    int appBuild = 0,
  }) {
    final supervisor = _Supervisor();
    final polls = StreamController<HostdStatusSnapshot>.broadcast();
    final container = ProviderContainer(
      retry: (_, _) => null,
      overrides: [
        hostdSupervisorProvider.overrideWithValue(supervisor),
        hostdControlClientProvider.overrideWithValue(_Client(answer ?? off)),
        hostdExecutablePathProvider.overrideWith(() => _Path(path)),
        hostdStatusProvider.overrideWith((ref) => polls.stream),
        bundledHostdPathProvider.overrideWithValue(bundled),
        appBuildProvider.overrideWithValue(appBuild),
      ],
    );
    addTearDown(container.dispose);
    addTearDown(polls.close);
    return (container: container, supervisor: supervisor, polls: polls);
  }

  group('starting with AURA', () {
    Future<List<String>> opened(Map<String, Object> saved, {Object? answer, String? path = '/a/aura_hostd'}) async {
      SharedPreferences.setMockInitialValues(saved);
      final t = make(answer: answer, path: path);
      final did = await t.container.read(fileAccessWithAppProvider.future);
      expect(did, t.supervisor.started.isNotEmpty);
      return t.supervisor.started;
    }

    test('never before the person was asked, nor after "Just this time"', () async {
      expect(await opened({}), isEmpty);
      expect(await opened({FileAccessStartNotifier.withAppKey: false}), isEmpty);
    });

    test('after "Always" it starts, unless Stop was pressed', () async {
      expect(await opened({FileAccessStartNotifier.withAppKey: true}), ['/a/aura_hostd']);
      expect(
        await opened({FileAccessStartNotifier.withAppKey: true, FileAccessStartNotifier.turnedOffKey: true}),
        isEmpty,
      );
    });

    test('one that already runs, or answers with an error, is left alone; so is a build without one', () async {
      const always = {FileAccessStartNotifier.withAppKey: true};
      expect(await opened(always, answer: <String, dynamic>{}), isEmpty);
      expect(await opened(always, answer: HostdControlError(401, 'no')), isEmpty);
      expect(await opened(always, path: null), isEmpty);
    });

    test('a start that fails does not take the app with it', () async {
      SharedPreferences.setMockInitialValues({FileAccessStartNotifier.withAppKey: true});
      final t = make();
      t.supervisor.failWith = StateError('moved');
      expect(await t.container.read(fileAccessWithAppProvider.future), isFalse);
    });

    test('the choices are kept for the next time the app opens', () async {
      final first = make().container;
      await first.read(fileAccessStartProvider.notifier).setWithApp(true);
      await first.read(fileAccessStartProvider.notifier).setTurnedOff(true);

      final next = await make().container.read(fileAccessStartProvider.future);
      expect(next.withApp, isTrue);
      expect(next.turnedOff, isTrue);
      expect(next.startsNow, isFalse);
    });
  });

  group('how it last ended', () {
    HostdStatusSnapshot poll(bool reachable) => HostdStatusSnapshot(reachable: reachable);

    test('Stop, a clean exit and a crash are told apart, and kept', () async {
      for (final (exit, kind, code) in [
        (const HostdExit(code: null, stoppedHere: true), FileAccessEndKind.turnedOff, null),
        (const HostdExit(code: 0), FileAccessEndKind.closed, null),
        (const HostdExit(code: 255), FileAccessEndKind.crashed, 255),
      ]) {
        final t = make();
        t.container.listen(fileAccessEndProvider, (_, _) {});
        await t.container.read(fileAccessEndProvider.future);
        t.supervisor.end(exit);
        await pumpEventQueue();

        expect(t.container.read(fileAccessEndProvider).value?.kind, kind);
        final next = make().container..listen(fileAccessEndProvider, (_, _) {});
        final kept = await next.read(fileAccessEndProvider.future);
        expect(kept?.kind, kind);
        expect(kept?.exitCode, code);
      }
    });

    test('one started outside this app that stops answering is recorded as closed', () async {
      final t = make();
      t.container.listen(fileAccessEndProvider, (_, _) {});
      expect(await t.container.read(fileAccessEndProvider.future), isNull);
      t.polls.add(poll(false));
      await pumpEventQueue();
      expect(t.container.read(fileAccessEndProvider).value, isNull, reason: 'it was never on');

      t.polls.add(poll(true));
      await pumpEventQueue();
      t.polls.add(poll(false));
      await pumpEventQueue();
      expect(t.container.read(fileAccessEndProvider).value?.kind, FileAccessEndKind.closed);
    });

    test('the poll that follows a Stop does not overwrite it, and a later loss does', () async {
      final t = make();
      t.container.listen(fileAccessEndProvider, (_, _) {});
      await t.container.read(fileAccessEndProvider.future);
      final notifier = t.container.read(fileAccessEndProvider.notifier);
      var clock = DateTime(2026, 12, 30, 1, 25);
      notifier.now = () => clock;

      t.polls.add(poll(true));
      await pumpEventQueue();
      await notifier.turnedOff();
      clock = clock.add(const Duration(seconds: 3));
      t.polls.add(poll(false));
      await pumpEventQueue();
      expect(t.container.read(fileAccessEndProvider).value?.kind, FileAccessEndKind.turnedOff);

      t.polls.add(poll(true));
      await pumpEventQueue();
      clock = clock.add(const Duration(minutes: 5));
      t.polls.add(poll(false));
      await pumpEventQueue();
      expect(t.container.read(fileAccessEndProvider).value?.kind, FileAccessEndKind.closed);
    });

    test('a saved record that cannot be read is no record', () {
      for (final raw in [null, '', '{', '{"at":"x","kind":"closed"}', '{"at":"2026-12-30T00:00:00Z","kind":"odd"}']) {
        expect(FileAccessEnd.tryParse(raw), isNull, reason: '$raw');
      }
    });
  });

  group('another copy than the one that came with the app', () {
    Future<String?> offered({required String? path, required String? bundled, int appBuild = 0, int? running}) async {
      final t = make(path: path, bundled: bundled, appBuild: appBuild);
      t.container.listen(otherHostdPathProvider, (_, _) {});
      await t.container.read(hostdExecutablePathProvider.future);
      await pumpEventQueue();
      t.polls.add(HostdStatusSnapshot(reachable: running != null, build: running));
      await pumpEventQueue();
      return t.container.read(otherHostdPathProvider);
    }

    test('is offered to be replaced, unless it is this very build', () async {
      const old = r'D:\old\aura_hostd.exe';
      const own = r'C:\AURA\aura_hostd.exe';
      expect(await offered(path: old, bundled: own), old);
      expect(await offered(path: old, bundled: own, appBuild: 12), old, reason: 'too old to report a build');
      expect(await offered(path: old, bundled: own, appBuild: 12, running: 11), old);
      expect(await offered(path: old, bundled: own, appBuild: 12, running: 12), isNull);
      expect(await offered(path: r'c:/aura/AURA_HOSTD.exe', bundled: own), isNull, reason: 'the same file');
      expect(await offered(path: old, bundled: null), isNull, reason: 'a build without one');
      expect(await offered(path: null, bundled: own), isNull);
    });

    test('paths compare without case on Windows only', () {
      expect(samePath('/opt/AURA/hostd', '/opt/aura/hostd'), isFalse);
      expect(samePath('/opt//aura/hostd', '/opt/aura/hostd'), isTrue);
    });
  });
}
