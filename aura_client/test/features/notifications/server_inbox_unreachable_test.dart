// Audit C6 (2026-11-30): any error loading the server inbox read as "no notifications". A 404 is
// a deployment without an inbox (fine); anything else is now reported as unreachable.
import 'package:aura_client/core/network/aura_api_error.dart';
import 'package:aura_client/features/auth/presentation/auth_provider.dart';
import 'package:aura_client/features/notifications/notifications_client.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';

class _SignedIn extends AuthNotifier {
  @override
  Future<UserProfile?> build() async => UserProfile(id: 'u1', email: 'u1@example.com', displayName: 'u1');
}

class _Failing extends NotificationsClient {
  _Failing(super.ref, this.status);
  final int status;

  @override
  Future<ServerInbox> list({int limit = 50}) async =>
      throw AuraApiError(error: 'x', message: 'x', retryable: true, statusCode: status);
}

Future<ServerInbox> _inbox(int status) async {
  final container = ProviderContainer(overrides: [
    authProvider.overrideWith(_SignedIn.new),
    notificationsClientProvider.overrideWith((ref) => _Failing(ref, status)),
  ]);
  addTearDown(container.dispose);
  container.listen(serverInboxProvider, (_, _) {});
  await container.read(authProvider.future);
  return container.read(serverInboxProvider.future);
}

void main() {
  test('a deployment without an inbox (404) is simply empty', () async {
    final inbox = await _inbox(404);
    expect(inbox.unreachable, isFalse);
    expect(inbox.items, isEmpty);
  });

  test('a server that fails or cannot be reached is reported as unreachable', () async {
    expect((await _inbox(503)).unreachable, isTrue);
    expect((await _inbox(500)).unreachable, isTrue);
  });
}
