// Desktop test, 2026-12-30: "Open the web app" on the desktop's sign-in methods page opened the
// chat. A new tab passes through the sign-in page, which forgot the page the link named.
import 'package:aura_client/core/routing/pending_page.dart';
import 'package:aura_client/core/routing/router.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  Future<String?> redirect(String location, {bool signedIn = true, bool? onboarded = true, String? page, bool invite = false}) =>
      resolveAppRedirect(
        isLoggedIn: signedIn,
        onboarded: onboarded,
        location: location,
        desktop: false,
        pendingPage: page,
        hasPendingInvite: invite,
      );

  test('after sign-in the asked page opens, else the landing screen', () async {
    expect(await redirect('/sign-in-methods', signedIn: false), '/login');
    expect(await redirect('/login', page: '/sign-in-methods'), '/sign-in-methods');
    expect(await redirect('/login'), '/chat');
  });

  test('it waits through onboarding, and an invite goes first', () async {
    expect(await redirect('/login', onboarded: false, page: '/two-step'), '/onboarding');
    expect(await redirect('/onboarding', page: '/two-step'), '/two-step');
    expect(await redirect('/login', page: '/two-step', invite: true), '/invite');
  });

  test('a page this build does not show still lands on the landing screen', () async {
    expect(await redirect('/ide', page: '/two-step'), '/chat');
    expect(await redirect('/ide', page: '/ide'), '/chat', reason: 'never sent back to the hidden page');
  });

  group('PendingPage', () {
    late PendingPage page;
    PendingPage pending() => page;
    String? held() => page.page;
    setUp(() => page = PendingPage());

    test('keeps the page and its query, the last one asked for', () {
      pending().asked(Uri.parse('/plan'), '/plan');
      pending().asked(Uri.parse('/engineer-file?root=a&path=b'), '/engineer-file');
      expect(held(), '/engineer-file?root=a&path=b');
    });

    test('never keeps signing in, onboarding, an invite, or an address with no page', () {
      for (final path in ['/', '/login', '/onboarding', '/invite', '/desktop-sign-in']) {
        pending().asked(Uri.parse('$path?token=t'), path);
      }
      pending().asked(Uri.parse('/no-such-page'), '');
      pending().asked(Uri.parse('https://elsewhere.example/plan'), '');
      expect(held(), isNull);
    });

    test('nothing of one person waits for the next', () {
      pending().asked(Uri.parse('/plan'), '/plan');
      pending().settle();
      expect(held(), isNull);
      // Signed out on /team-chats: the next sign-in starts on the landing screen.
      pending().asked(Uri.parse('/team-chats'), '/team-chats');
      expect(held(), isNull);
    });
  });
}
