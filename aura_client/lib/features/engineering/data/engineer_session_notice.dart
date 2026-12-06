/// The states the phone Engineer session shows in words rather than as an error or a dead button
/// (phone spec 6.3). Each is derived from what the server already returns; nothing here invents a
/// protocol:
///
/// * not paired: the computer is not among the paired ones (`GET /remote/desktops`) and none is
///   online (`GET /host/folders`);
/// * remote session ended: a paired computer's link is `idle_disconnected` (`GET /remote/desktops`
///   `status`), which `POST /remote/desktops/{id}/reconnect` re-opens;
/// * approval expired: the held call is older than its window (the server's `expires_at` from
///   `GET /approvals`, else the one-hour window it enforces by default);
/// * waiting at the computer: an IDE session reports `waiting_approval` and the server lists no
///   approval this phone could answer, so the yes can only come at the computer.
///
/// "Terminal not allowed" is not here: it belongs to the approval card, which has the held command
/// and withholds Approve (see `approval_gate.dart`).
library;

enum EngineerSessionNotice { notPaired, remoteEnded, approvalExpired, waitingAtComputer }

/// The first notice that applies, most blocking first; null when nothing needs saying.
EngineerSessionNotice? engineerSessionNoticeFrom({
  /// The session works on a computer (a folder, or an IDE session).
  required bool onComputer,

  /// Whether this phone has any paired computer; null while unknown or on a server without the route.
  bool? hasPairedComputer,

  /// Whether the session's computer is online right now; null while unknown.
  bool? computerOnline,

  /// A paired computer's link was left idle past its limit.
  bool linkIdle = false,

  /// The latest held call is past its window.
  bool approvalExpired = false,

  /// An IDE session waits for approval that only the computer can give.
  bool waitingAtComputer = false,
}) {
  if (onComputer && hasPairedComputer == false && computerOnline != true) return EngineerSessionNotice.notPaired;
  if (onComputer && linkIdle && computerOnline != true) return EngineerSessionNotice.remoteEnded;
  if (approvalExpired) return EngineerSessionNotice.approvalExpired;
  if (waitingAtComputer) return EngineerSessionNotice.waitingAtComputer;
  return null;
}
