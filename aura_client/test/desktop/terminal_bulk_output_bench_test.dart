// Opt-in measurement of the terminal's bulk-output path (terminal readiness WP-D, G-05 / NFR-001):
// 50 MB of daemon output through the real TerminalNotifier (scrollback string, emulator, events,
// state copy), with a fake daemon connection and an in-memory database.
//
//   AURA_BENCH=1 flutter test test/desktop/terminal_bulk_output_bench_test.dart
//
// Skipped otherwise: it is a wall-clock measurement, not a behaviour test, and takes seconds to
// minutes. What it can and cannot say: it times the notifier's main-isolate work and samples process
// RSS, under the Flutter test VM (JIT, not a release AOT build). It cannot measure frame time or
// painting -- that needs a real window (WP-F row 9).
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:aura_client/core/database/database.dart';
import 'package:aura_client/core/hostd/hostd_terminal_client.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/desktop/events/ide_event_bus.dart';
import 'package:aura_client/desktop/state/state_notifiers.dart';
import 'package:drift/native.dart';
import 'package:encrypt/encrypt.dart' as encrypt;
import 'package:flutter_test/flutter_test.dart';
import 'package:xterm/xterm.dart' as xterm;

class _BenchClient extends HostdTerminalClient {
  final _out = StreamController<Uint8List>.broadcast();
  @override
  Stream<Uint8List> get output => _out.stream;
  @override
  Stream<int> get exitCode => const Stream.empty();
  @override
  Stream<String> get errors => const Stream.empty();
  @override
  Future<void> connect({required String rootPath, required int cols, required int rows}) async {}
  @override
  void sendInput(Uint8List bytes) {}
  @override
  void resize(int cols, int rows) {}
  @override
  Future<void> dispose() => _out.close();

  void emit(Uint8List bytes) => _out.add(bytes);
}

const _chunkBytes = 4096; // the daemon's PTY read buffer
const _totalBytes = 50 * 1024 * 1024;
const _batch = 100; // chunks delivered between event-loop turns

/// ~[bytes] of `cat`-like output: numbered lines, repeated, cut into [_chunkBytes] frames.
List<Uint8List> _frames(String line, int bytes) {
  final unit = utf8.encode(line);
  final out = BytesBuilder(copy: false);
  var i = 0;
  while (out.length < bytes) {
    out.add(utf8.encode('${i++} '));
    out.add(unit);
  }
  final all = out.takeBytes();
  return [for (var o = 0; o < all.length; o += _chunkBytes) Uint8List.sublistView(all, o, o + _chunkBytes > all.length ? all.length : o + _chunkBytes)];
}

String _mb(int b) => (b / (1024 * 1024)).toStringAsFixed(0);

Future<void> _scenario(String name, String line) async {
  final db = AppDatabase.forTesting(NativeDatabase.memory());
  final bus = IdeEventBus();
  final client = _BenchClient();
  final notifier = TerminalNotifier(db, bus, clientFactory: () => client);
  addTearDown(() async {
    notifier.dispose();
    await bus.close();
    await db.close();
  });
  final id = await notifier.start(workspaceId: 'ws', rootPath: '/r');

  final frames = _frames(line, _totalBytes);
  final batchMs = <double>[];
  var peakRss = ProcessInfo.currentRss;
  final startRss = peakRss;
  final all = Stopwatch()..start();
  for (var i = 0; i < frames.length; i += _batch) {
    final t = Stopwatch()..start();
    for (var j = i; j < i + _batch && j < frames.length; j++) {
      client.emit(frames[j]);
    }
    await pumpEventQueue(times: 30);
    batchMs.add(t.elapsedMicroseconds / 1000);
    final rss = ProcessInfo.currentRss;
    if (rss > peakRss) peakRss = rss;
  }
  all.stop();

  final session = notifier.state.sessions.singleWhere((s) => s.id == id);
  // Sanity: the pipeline really processed everything (the kept tail is the end of the stream).
  final tail = utf8.decode(frames.last, allowMalformed: true);
  expect(session.output.endsWith(tail.substring(tail.length - 20)), isTrue, reason: 'output must have been fully processed');
  expect(session.output.length, lessThanOrEqualTo(500000));

  double mean(List<double> v) => v.reduce((a, b) => a + b) / v.length;
  final warm = batchMs.take(5).toList(); // scrollback still growing
  final steady = batchMs.skip(batchMs.length ~/ 2).toList()..sort(); // at the cap
  final perChunkSteadyMs = steady[steady.length ~/ 2] / _batch;
  // ignore: avoid_print
  print('''
[bulk-output] $name
  streamed:            ${_mb(_totalBytes)} MB in ${frames.length} frames of $_chunkBytes B
  total wall time:     ${(all.elapsedMilliseconds / 1000).toStringAsFixed(2)} s
  per $_batch-frame batch:  first 5 mean ${mean(warm).toStringAsFixed(1)} ms | steady median ${steady[steady.length ~/ 2].toStringAsFixed(1)} ms | steady p99 ${steady[(steady.length * 0.99).floor()].toStringAsFixed(1)} ms | worst ${steady.last.toStringAsFixed(1)} ms
  per frame, steady:   ${perChunkSteadyMs.toStringAsFixed(3)} ms   (a 60 fps frame budget is 16.7 ms)
  RSS:                 start ${_mb(startRss)} MB -> peak ${_mb(peakRss)} MB
  kept scrollback:     ${session.output.length} chars''');
}

/// Where the per-frame time goes: the scrollback string alone, and the emulator alone, over the same
/// frames. If one dominates, that is the only place a restructure could pay off.
Future<void> _components(String name, String line) async {
  final frames = _frames(line, _totalBytes);
  final texts = [for (final f in frames) utf8.decode(f, allowMalformed: true)];

  // (a) What _appendOutput does to the scrollback: concatenate, then cap (a second copy).
  var output = '';
  final scroll = Stopwatch()..start();
  for (final t in texts) {
    output = TerminalNotifier.capScrollback(output + t);
  }
  scroll.stop();

  // (b) What the emulator costs for the same text.
  final terminal = xterm.Terminal(maxLines: 10000);
  final emu = Stopwatch()..start();
  for (final t in texts) {
    terminal.write(t);
  }
  emu.stop();

  double perFrame(Stopwatch w) => w.elapsedMicroseconds / 1000 / texts.length;
  // ignore: avoid_print
  print('''
[bulk-output components] $name  (${texts.length} frames)
  scrollback concat + cap:  ${perFrame(scroll).toStringAsFixed(3)} ms/frame   (${(scroll.elapsedMilliseconds / 1000).toStringAsFixed(2)} s total)
  xterm emulator write:     ${perFrame(emu).toStringAsFixed(3)} ms/frame   (${(emu.elapsedMilliseconds / 1000).toStringAsFixed(2)} s total)''');
  expect(output.length, lessThanOrEqualTo(500000));
}

void main() {
  final enabled = Platform.environment['AURA_BENCH'] == '1';
  setUp(() => EncryptionService.debugSetKeysForTesting(legacy: encrypt.Key.fromSecureRandom(32)));
  tearDown(EncryptionService.debugResetKeyForTesting);

  test('bulk output, ASCII (cat of a large log)', () async {
    await _scenario('ASCII', 'INFO 2026-12-08T10:15:30Z request handled path=/api/v3/chat status=200 ms=12\r\n');
  }, timeout: const Timeout(Duration(minutes: 10)), skip: enabled ? false : 'opt-in: AURA_BENCH=1');

  test('bulk output, Arabic (two-byte strings, twice the memory per character)', () async {
    await _scenario('Arabic', 'سجل الطلب: تمت معالجة الطلب بنجاح في الوقت المحدد ومن دون أي أخطاء\r\n');
  }, timeout: const Timeout(Duration(minutes: 10)), skip: enabled ? false : 'opt-in: AURA_BENCH=1');

  test('components, ASCII', () async {
    await _components('ASCII', 'INFO 2026-12-08T10:15:30Z request handled path=/api/v3/chat status=200 ms=12\r\n');
  }, timeout: const Timeout(Duration(minutes: 10)), skip: enabled ? false : 'opt-in: AURA_BENCH=1');

  test('components, Arabic', () async {
    await _components('Arabic', 'سجل الطلب: تمت معالجة الطلب بنجاح في الوقت المحدد ومن دون أي أخطاء\r\n');
  }, timeout: const Timeout(Duration(minutes: 10)), skip: enabled ? false : 'opt-in: AURA_BENCH=1');
}
