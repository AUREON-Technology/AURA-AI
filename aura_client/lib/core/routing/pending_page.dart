import 'package:flutter_riverpod/flutter_riverpod.dart';

/// The page a link asked for before anyone had signed in, opened once they have.
///
/// A new browser tab always passes through the sign-in page, which used to lose the page in the
/// address: "Open the web app" on the desktop's sign-in methods page ended in the chat (desktop
/// test, 2026-12-30). Held in memory only, and only until the first sign-in of this run: after a
/// sign-out the next person starts on the landing screen, not on the last one's page.
///
/// A plain object and not a notifier: the router's redirect writes to it, also while widgets build,
/// and nothing shows it.
class PendingPage {
  /// Pages that never wait: signing in itself, onboarding, and the two that look after themselves
  /// (an invite is held by `pendingInviteProvider`; the desktop's sign-in page needs no account).
  static const _own = {'/', '/login', '/onboarding', '/invite', '/desktop-sign-in'};

  bool _settled = false;
  String? _page;

  /// The held page with its query, or null.
  String? get page => _page;

  /// The router was asked for [uri] while signed out; [matched] is the route it found for it, empty
  /// or different when it found none.
  void asked(Uri uri, String matched) {
    if (_settled || matched != uri.path || _own.contains(matched)) return;
    _page = Uri(path: uri.path, query: uri.hasQuery ? uri.query : null).toString();
  }

  /// Someone is signed in and past onboarding: the page has opened, and nothing waits any more.
  void settle() {
    _settled = true;
    _page = null;
  }
}

final pendingPageProvider = Provider<PendingPage>((ref) => PendingPage());
