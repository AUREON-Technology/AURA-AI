import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'package:aura_client/core/ai/engineer/host_folders_client.dart';
import 'package:aura_client/l10n/l10n.dart';

import 'host_devices_repository.dart';

/// What the person's computer can do for a code session, as one answer.
///
/// Two separate programs on the computer report to the server: the AURA app (is it open?) and the
/// host daemon (may AURA use files there?). Shown side by side they contradicted each other
/// ("online" and "isn't connected", 2026-12-30), so every screen now shows this one instead, with
/// the one step that is left.
enum ComputerState {
  /// A folder can be picked.
  ready,

  /// Everything is on, but no folder is shared.
  noFolder,

  /// "Allow control from my phone and the web" is off.
  controlOff,

  /// AURA is open there, but its host daemon is not running.
  fileAccessOff,

  /// AURA is not open there, or this server cannot say whether it is.
  offline,

  /// This account has no computer.
  nonePaired,
}

ComputerState computerStateFrom(HostFolders folders, PairedComputers? paired) => switch (folders.state) {
      HostFoldersState.available => ComputerState.ready,
      HostFoldersState.noFolders => ComputerState.noFolder,
      HostFoldersState.remoteControlOff => ComputerState.controlOff,
      HostFoldersState.notConnected => paired == null || !paired.supported
          ? ComputerState.offline
          : paired.computers.isEmpty
              ? ComputerState.nonePaired
              : paired.computers.any((c) => c.online)
                  ? ComputerState.fileAccessOff
                  : ComputerState.offline,
    };

@immutable
class ComputerCheck {
  const ComputerCheck({this.state, this.failed = false, this.folders, this.paired});

  /// Null while nothing is known yet, and when the check [failed].
  final ComputerState? state;

  /// The server could not be asked.
  final bool failed;
  final HostFolders? folders;

  /// Null while loading, when the list failed, and on a server without the route.
  final List<PairedComputer>? paired;

  bool get ready => state == ComputerState.ready;

  /// The computer [state] is about: the only one, or the only one online. Null when several could
  /// be meant, or when it sent no name.
  String? get name {
    final all = paired ?? const <PairedComputer>[];
    if (all.length == 1) return all.single.name;
    final online = all.where((c) => c.online).toList();
    return online.length == 1 ? online.single.name : null;
  }
}

/// The computer as last reported, for a widget to build from. The paired list is asked for only
/// when it changes the answer (no daemon is connected) or when [withName] needs it.
ComputerCheck watchComputer(WidgetRef ref, {bool withName = true}) {
  final folders = ref.watch(hostFoldersProvider);
  if (folders.hasError && !folders.isLoading) {
    return ComputerCheck(failed: true, paired: withName ? _supported(ref.watch(pairedComputersProvider).value) : null);
  }
  final value = folders.value;
  if (!withName && (value == null || value.state != HostFoldersState.notConnected)) {
    return ComputerCheck(state: value == null ? null : computerStateFrom(value, null), folders: value);
  }
  final paired = ref.watch(pairedComputersProvider);
  final list = _supported(paired.value);
  // "Offline" for the moment the list takes to load would be a wrong answer, not an early one.
  final waiting = value == null ||
      (value.state == HostFoldersState.notConnected && paired.isLoading && !paired.hasValue);
  return ComputerCheck(
    state: waiting ? null : computerStateFrom(value, paired.value),
    folders: value,
    paired: list,
  );
}

List<PairedComputer>? _supported(PairedComputers? paired) =>
    paired != null && paired.supported ? paired.computers : null;

/// Asks again: what the computer allows, and which computers are online.
void recheckComputer(WidgetRef ref) {
  ref.invalidate(hostFoldersProvider);
  ref.invalidate(pairedComputersProvider);
}

String computerStateLabel(AppLocalizations l10n, ComputerState state) => switch (state) {
      ComputerState.ready => l10n.engineerComputerReady,
      ComputerState.noFolder => l10n.engineerComputerNoFolder,
      ComputerState.controlOff => l10n.engineerComputerControlOff,
      ComputerState.fileAccessOff => l10n.engineerComputerFileAccessOff,
      ComputerState.offline => l10n.engineerComputerIsOffline,
      ComputerState.nonePaired => l10n.engineerComputerNonePaired,
    };

/// The one step that is left before a session can start there; null when it can.
String? computerNextStep(AppLocalizations l10n, ComputerState state) => switch (state) {
      ComputerState.ready => null,
      ComputerState.noFolder => l10n.engineerComputerStepFolder,
      ComputerState.controlOff => l10n.engineerComputerStepControl,
      ComputerState.fileAccessOff => l10n.engineerComputerStepStart,
      ComputerState.offline => l10n.engineerComputerStepOpen,
      ComputerState.nonePaired => l10n.engineerComputerStepPair,
    };

/// Why [check]'s computer cannot be used, with the step that is left, in one line of text; null
/// when it can be, or is not known yet.
String? computerProblem(AppLocalizations l10n, ComputerCheck check) {
  if (check.failed) return l10n.engineerDesktopCheckFailed;
  final state = check.state;
  if (state == null || state == ComputerState.ready) return null;
  return '${computerStateLabel(l10n, state)}. ${computerNextStep(l10n, state)}';
}
