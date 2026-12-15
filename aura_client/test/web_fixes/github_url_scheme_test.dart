// WEB-03: the GitHub authorization URL comes from the server and is opened in a browser, so only
// https is accepted. (The two-step page's otpauth:// link is a different case and is untouched.)
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/network/aura_api_client.dart';
import 'package:aura_client/features/engineering/data/github_integration_repository.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

class _Tokens extends TokenManager {
  _Tokens(super.ref);

  @override
  Future<String?> getValidAccessToken() async => 'jwt';
}

Future<String> _fetch(String authorizeUrl) {
  final container = ProviderContainer(overrides: [
    tokenManagerProvider.overrideWith((ref) => _Tokens(ref)),
    auraApiClientProvider.overrideWith(
      (ref) => AuraApiClient(
        ref,
        httpClient: MockClient((_) async => http.Response('{"authorize_url":"$authorizeUrl"}', 200)),
      ),
    ),
  ]);
  addTearDown(container.dispose);
  return fetchGithubAuthorizeUrl(container.read(auraApiClientProvider));
}

void main() {
  group('isHttpsUrl', () {
    test('accepts an https URL', () {
      expect(isHttpsUrl('https://github.com/login/oauth/authorize?client_id=x'), isTrue);
    });

    test('rejects other schemes and non-URLs', () {
      for (final bad in [
        'http://github.com/login',
        'javascript:alert(1)',
        'data:text/html,<script>1</script>',
        'file:///etc/passwd',
        'otpauth://totp/AURA?secret=ABC',
        'intent://scan#Intent;end',
        '//github.com/login',
        'github.com/login',
        'https://',
        '',
      ]) {
        expect(isHttpsUrl(bad), isFalse, reason: bad);
      }
    });
  });

  test('withAccountPicker still adds prompt to an https URL', () {
    expect(withAccountPicker('https://github.com/login'), 'https://github.com/login?prompt=select_account');
  });

  group('fetchGithubAuthorizeUrl', () {
    test('returns an https URL', () async {
      expect(await _fetch('https://github.com/login'), 'https://github.com/login?prompt=select_account');
    });

    for (final bad in ['javascript:alert(1)', 'http://github.com/login', 'data:text/html,x', 'file:///etc/passwd']) {
      test('refuses $bad', () async {
        await expectLater(_fetch(bad), throwsException);
      });
    }
  });
}
