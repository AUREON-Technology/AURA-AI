/// The `aura_hostd` operator secret (OD-5, owner decision 2026-12-10, audit ENG-D06).
///
/// `control.json` holds the control server's port and token, and anything running as this user
/// can read it -- including the Engineer agent's own commands. So the daemon also makes a
/// per-launch secret that is never written to disk, prints it once on its stdout, and requires it
/// for approving held actions, granting or trusting folders, the remote-control switches, pairing
/// and git push. Only the app that started the daemon reads that pipe ([HostdSupervisor]), so only
/// it can take those actions. A daemon started from a terminal shows the secret there and the app
/// cannot use those routes; the app says to start the daemon from here instead.
///
/// Held in memory only, for the lifetime of the process that printed it. Plain Dart, shared by
/// the io supervisor and control client.
library;

/// The stdout line that carries the secret. Must match `operatorSecretLinePrefix` in
/// `aura_hostd/lib/src/control_server.dart`.
const hostdOperatorSecretLinePrefix = 'AURA_HOSTD_OPERATOR_SECRET=';

/// The header the control server reads it from (`operatorSecretHeader` in the daemon).
const hostdOperatorSecretHeader = 'x-aura-operator';

abstract final class HostdOperatorSecret {
  static String? _value;

  /// The secret of the daemon this app started and is still running, or `null`.
  static String? get value => _value;

  static void set(String? value) => _value = (value == null || value.isEmpty) ? null : value;
}
