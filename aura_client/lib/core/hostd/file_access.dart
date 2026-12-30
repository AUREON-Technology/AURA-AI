/// "File access": what the person sees of the local daemon (`aura_hostd`), and when it runs.
///
/// Nothing started the daemon but a press of Start, so a phone found the computer "online" with no
/// way to its files, and nothing said when or why it had stopped (2026-12-30). This keeps three
/// things on this computer: whether file access starts with AURA, whether the person turned it off,
/// and how it last ended.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../update/app_build_info.dart';
import 'hostd_bundled_path.dart';
import 'hostd_control_client.dart';
import 'hostd_providers.dart';
import 'hostd_supervisor.dart';

@immutable
class FileAccessStart {
  const FileAccessStart({this.withApp, this.turnedOff = false});

  /// Whether file access starts when AURA opens. Null until the person has been asked.
  final bool? withApp;

  /// The person pressed Stop. It stays off until they press Start, whatever [withApp] says.
  final bool turnedOff;

  bool get startsNow => withApp == true && !turnedOff;
}

class FileAccessStartNotifier extends AsyncNotifier<FileAccessStart> {
  static const withAppKey = 'file_access_with_app';
  static const turnedOffKey = 'file_access_turned_off';

  @override
  Future<FileAccessStart> build() async {
    final prefs = await SharedPreferences.getInstance();
    return FileAccessStart(
      withApp: prefs.getBool(withAppKey),
      turnedOff: prefs.getBool(turnedOffKey) ?? false,
    );
  }

  Future<void> setWithApp(bool value) async {
    final now = await future;
    state = AsyncData(FileAccessStart(withApp: value, turnedOff: now.turnedOff));
    await (await SharedPreferences.getInstance()).setBool(withAppKey, value);
  }

  Future<void> setTurnedOff(bool value) async {
    final now = await future;
    if (now.turnedOff == value) return;
    state = AsyncData(FileAccessStart(withApp: now.withApp, turnedOff: value));
    await (await SharedPreferences.getInstance()).setBool(turnedOffKey, value);
  }
}

final fileAccessStartProvider =
    AsyncNotifierProvider<FileAccessStartNotifier, FileAccessStart>(FileAccessStartNotifier.new);

/// Starts file access with AURA when the person chose that and did not turn it off. Read once by the
/// IDE shell, so it runs once each time the app opens. True when it started the daemon: one that
/// already answers (it outlives the app) is left as it is.
final fileAccessWithAppProvider = FutureProvider<bool>(
  (ref) async {
    final start = await ref.read(fileAccessStartProvider.future);
    if (!start.startsNow) return false;
    try {
      await ref.read(hostdControlClientProvider).status();
      return false;
    } on HostdControlUnavailable {
      // Not running: the one case to act on.
    } on Object {
      return false;
    }
    final path = await ref.read(hostdExecutablePathProvider.future);
    if (path == null || path.isEmpty) return false;
    try {
      await ref.read(hostdSupervisorProvider).start(path);
    } on Object catch (error) {
      // The panels say it is off and offer Start, which shows this error when it is pressed.
      debugPrint('file access did not start with AURA: $error');
      return false;
    }
    ref.invalidate(hostdStatusProvider);
    return true;
  },
  retry: (_, _) => null,
);

/// How file access ended.
enum FileAccessEndKind {
  /// Stop was pressed here.
  turnedOff,

  /// It closed in the ordinary way without Stop being pressed here: asked to from outside this app.
  closed,

  /// It crashed. The supervisor starts it again unless it keeps crashing.
  crashed,
}

@immutable
class FileAccessEnd {
  const FileAccessEnd({required this.at, required this.kind, this.exitCode});

  static FileAccessEnd? tryParse(String? raw) {
    if (raw == null) return null;
    try {
      final json = jsonDecode(raw) as Map<String, dynamic>;
      return FileAccessEnd(
        at: DateTime.parse(json['at'] as String).toLocal(),
        kind: FileAccessEndKind.values.byName(json['kind'] as String),
        exitCode: json['exit_code'] as int?,
      );
    } on Object {
      return null;
    }
  }

  final DateTime at;
  final FileAccessEndKind kind;
  final int? exitCode;

  String encode() => jsonEncode({
        'at': at.toUtc().toIso8601String(),
        'kind': kind.name,
        if (exitCode != null) 'exit_code': exitCode,
      });
}

/// The last time file access ended, kept across restarts of the app. It listens for as long as
/// something watches it; the IDE shell does.
class FileAccessEndNotifier extends AsyncNotifier<FileAccessEnd?> {
  static const key = 'file_access_last_end';

  /// A daemon this app stops or loses also stops answering the status poll a moment later: that is
  /// the same end, not another.
  static const _sameEnd = Duration(seconds: 15);

  @visibleForTesting
  DateTime Function() now = DateTime.now;

  @override
  Future<FileAccessEnd?> build() async {
    final exits = ref.watch(hostdSupervisorProvider).exits.listen(_exited);
    ref.onDispose(exits.cancel);
    ref.listen(hostdStatusProvider, (before, after) {
      if ((before?.value?.reachable ?? false) && after.value?.reachable == false) _lost();
    });
    return FileAccessEnd.tryParse((await SharedPreferences.getInstance()).getString(key));
  }

  void _exited(HostdExit exit) => unawaited(_record(FileAccessEnd(
        at: now(),
        kind: switch (exit) {
          HostdExit(stoppedHere: true) => FileAccessEndKind.turnedOff,
          HostdExit(code: 0) => FileAccessEndKind.closed,
          _ => FileAccessEndKind.crashed,
        },
        exitCode: exit.stoppedHere || exit.code == 0 ? null : exit.code,
      )));

  /// It was answering and stopped, though this app did not start it or saw no exit.
  void _lost() {
    final last = state.value;
    if (last != null && now().difference(last.at) < _sameEnd) return;
    unawaited(_record(FileAccessEnd(at: now(), kind: FileAccessEndKind.closed)));
  }

  /// Stop was pressed for a daemon this app did not start, so no exit is seen here.
  Future<void> turnedOff() => _record(FileAccessEnd(at: now(), kind: FileAccessEndKind.turnedOff));

  Future<void> _record(FileAccessEnd end) async {
    state = AsyncData(end);
    await (await SharedPreferences.getInstance()).setString(key, end.encode());
  }
}

final fileAccessEndProvider =
    AsyncNotifierProvider<FileAccessEndNotifier, FileAccessEnd?>(FileAccessEndNotifier.new);

/// The daemon that came with this app; null for a build without one.
final bundledHostdPathProvider = Provider<String?>((ref) => bundledHostdPath());

/// This app's release build. A provider so that a test can be a release build.
final appBuildProvider = Provider<int>((ref) => kAppBuild);

/// The saved daemon path when it is not the one that came with this app: app updates never replace
/// that copy, so it grows old unseen. Null when there is nothing to offer, and when the running
/// copy says it is this app's own build.
final otherHostdPathProvider = Provider.autoDispose<String?>((ref) {
  final used = ref.watch(hostdExecutablePathProvider).value;
  final bundled = ref.watch(bundledHostdPathProvider);
  if (used == null || used.isEmpty || bundled == null || samePath(used, bundled)) return null;
  final build = ref.watch(hostdStatusProvider).value?.build;
  final appBuild = ref.watch(appBuildProvider);
  return appBuild > 0 && build == appBuild ? null : used;
});

/// Whether two paths name one file: either slash, and any case for a Windows path.
bool samePath(String a, String b) {
  String plain(String path) => path.trim().replaceAll(r'\', '/').replaceAll(RegExp('/+'), '/');
  final left = plain(a);
  final right = plain(b);
  final windows = RegExp('^[A-Za-z]:/');
  return windows.hasMatch(left) && windows.hasMatch(right)
      ? left.toLowerCase() == right.toLowerCase()
      : left == right;
}
