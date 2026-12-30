import 'package:aura_client/core/auth/identity_service.dart';

/// Nobody is signed in with this device's identity provider, so there is no address to verify: for
/// pages that show the "verify your email" banner in a test without Firebase.
class NoIdentity implements IdentityService {
  @override
  IdentityUser? get current => null;

  @override
  List<String> linkedProviders() => const [];

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}
