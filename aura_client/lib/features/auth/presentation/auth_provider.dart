import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:aura_client/core/workspaces/active_workspace.dart';
import 'package:aura_client/features/engineering/data/agent_task_outbox.dart';
import 'package:aura_client/features/automations/presentation/drive_view_model.dart';
import 'package:aura_client/features/automations/presentation/github_view_model.dart';
import 'package:aura_client/features/automations/presentation/gmail_view_model.dart';
import 'package:aura_client/features/chat/data/chat_repository.dart' show activeConversationIdProvider;
import 'package:aura_client/features/knowledge/presentation/knowledge_view_model.dart';
import 'package:aura_client/core/auth/account_client.dart';
import 'package:aura_client/core/auth/desktop_oauth_client.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/platform_login_support.dart';
import 'package:aura_client/core/auth/sign_in_refused.dart';
import 'package:aura_client/core/auth/token_manager.dart';
import 'package:aura_client/core/config/app_links.dart';
import 'package:aura_client/core/config/backend_url_provider.dart';
import 'package:aura_client/core/config/config.dart';
import 'package:aura_client/core/database/database_provider.dart';
import 'package:aura_client/core/notifications/push_registrar.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/core/platform/tab_coordinator.dart';
import 'package:aura_client/core/security/aura_secure_storage.dart';
import 'package:aura_client/core/security/encryption_service.dart';
import 'package:aura_client/core/sync/sync_client.dart';
import 'package:aura_client/core/undo/undoable_deletes.dart';

/// Reads the display-only claims (name/email/picture) out of a Google ID token's (or, after the
/// browser hand-off, the AURA access token's) payload without
/// verifying its signature -- safe here because it's only for populating [UserProfile] in the
/// UI; the backend independently verifies the same token's signature/issuer/audience for real
/// (`services/security.py::verify_identity_token`) during `signInWithDesktopOAuth`'s exchange.
Map<String, dynamic> _unverifiedJwtPayload(String jwt) {
  final parts = jwt.split('.');
  if (parts.length != 3) return const {};
  var payload = parts[1];
  payload += '=' * ((4 - payload.length % 4) % 4);
  try {
    return jsonDecode(utf8.decode(base64Url.decode(payload))) as Map<String, dynamic>;
  } catch (_) {
    return const {};
  }
}

/// The browser hand-off [AuthNotifier.signInWithDesktopBrowser] runs (`signInWithBrowserHandoff`),
/// behind a provider so a test can play the browser.
typedef DesktopBrowserHandoff = Future<DesktopHandoffResult> Function({
  required Uri signInPage,
  required Uri exchangeEndpoint,
  String? deviceName,
});

final desktopBrowserHandoffProvider =
    Provider<DesktopBrowserHandoff>((ref) => signInWithBrowserHandoff);

class UserProfile {
  final String id;
  final String email;
  final String displayName;
  final String? photoUrl;

  UserProfile({
    required this.id,
    required this.email,
    required this.displayName,
    this.photoUrl,
  });

  Map<String, String?> toMap() {
    return {
      'id': id,
      'email': email,
      'displayName': displayName,
      'photoUrl': photoUrl,
    };
  }

  factory UserProfile.fromMap(Map<String, String> map) {
    return UserProfile(
      id: map['id'] ?? '',
      email: map['email'] ?? '',
      displayName: map['displayName'] ?? '',
      photoUrl: map['photoUrl'],
    );
  }
}

class AuthNotifier extends AsyncNotifier<UserProfile?> {
  final _storage = auraSecureStorage;

  /// Google, Apple and email/password all sign in through Firebase (SaaS P1-B). Linux and
  /// Windows have no Firebase or google_sign_in plugin and keep the loopback desktop flow below.
  IdentityService get _identity => ref.read(identityServiceProvider);

  /// Other tabs of the web app share this tab's storage, database and identity (W-03): what they
  /// announce, and the moment this tab is looked at again, are the cues that the account it shows
  /// is no longer the one the browser holds.
  @visibleForTesting
  void watchOtherTabs() {
    final tabs = ref.read(tabCoordinatorProvider);
    final messages = tabs.messages.listen((message) {
      final current = state.value;
      if (current == null || current.id == _mockUserId) return;
      if (message.type == TabMessage.signedOut) {
        unawaited(endSessionFromOtherTab());
      } else if (message.type == TabMessage.sessionStarted && message.data['uid'] != current.id) {
        unawaited(endSessionFromOtherTab());
      }
    });
    final visible = tabs.becameVisible.listen((_) => unawaited(recheckIdentity()));
    ref.onDispose(() {
      messages.cancel();
      visible.cancel();
    });
  }

  /// A tab that was hidden may have missed a broadcast: compare what it shows with what the
  /// browser's storage says is signed in, and end the session here if they differ.
  Future<void> recheckIdentity() async {
    final current = state.value;
    if (current == null || current.id == _mockUserId) return;
    try {
      final storedId = await _storage.read(key: 'user_id');
      // Re-read the state: the check awaited, and a sign-in or out may have happened since.
      if (state.value?.id != current.id) return;
      if (storedId == null || storedId.isEmpty || storedId != current.id) {
        await endSessionFromOtherTab();
      }
    } catch (e) {
      debugPrint("[Auth] identity re-check failed (continuing): $e");
    }
  }

  /// Another tab signed out, deleted the account or signed in as somebody else. Ends *this tab's*
  /// session without touching anything shared: the tokens, keys, database and preferences in
  /// storage belong to whatever that tab did (it may already have started a new session), and
  /// the old session's token was revoked there. This tab only drops what it holds in memory --
  /// access token, keys, queued work, sync timers (they stop with the signed-in state) -- and
  /// shows the login page (W-03).
  Future<void> endSessionFromOtherTab() async {
    final current = state.value;
    if (current == null || current.id == _mockUserId) return;
    debugPrint("[Auth] another tab changed the session -- ending it in this tab");
    ref.read(tokenManagerProvider).endLocally();
    ref.read(undoableDeletesProvider.notifier).discardAll();
    EncryptionService.releaseKeysInMemory();
    ref.read(agentTaskOutboxProvider.notifier).releaseInMemory();
    ref.invalidate(knowledgeViewModelProvider);
    ref.invalidate(gmailViewModelProvider);
    ref.invalidate(gitHubViewModelProvider);
    ref.invalidate(driveViewModelProvider);
    ref.invalidate(activeWorkspaceProvider);
    // The next sign-in opens on a new chat, not on this account's open one.
    ref.read(activeConversationIdProvider.notifier).startNew();
    ref.read(sessionExpiredProvider.notifier).set(true);
    ref.read(sessionEndedForPlanProvider.notifier).set(false);
    state = const AsyncValue.data(null);
  }

  @override
  FutureOr<UserProfile?> build() async {
    watchOtherTabs();
    if (!supportsNativeGoogleSignIn()) {
      return null;
    }
    try {
      await _identity.initialize();
    } catch (e) {
      debugPrint("[AuthNotifier] identity provider initialisation failed: $e");
    }
    return null; // Require biometric/explicit sign-in at launch
  }

  Future<bool> hasCachedCredentials() async {
    final cachedId = await _storage.read(key: 'user_id');
    if (cachedId == null) return false;
    // "Keep me signed in" was unticked at the last desktop sign-in: nothing is resumed.
    return await _storage.read(key: _keepSignedInKey) != _keepSignedInOff;
  }

  /// The saved account's name and email, for the "Signing you back in" screen. Null when there
  /// is no saved session to resume.
  Future<({String name, String email})?> cachedIdentity() async {
    if (!await hasCachedCredentials()) return null;
    final name = await _storage.read(key: 'user_name');
    final email = await _storage.read(key: 'user_email');
    if (name == null || email == null) return null;
    return (name: name, email: email);
  }

  /// Written at a desktop sign-in with "Keep me signed in on this computer" unticked, removed at
  /// one with it ticked. Its presence stops [hasCachedCredentials] from offering a resume.
  static const _keepSignedInKey = 'desktop_keep_signed_in';
  static const _keepSignedInOff = 'off';

  /// Applies the sign-in page's "Keep me signed in" choice before a desktop session starts.
  bool _applyKeepSignedIn() {
    final keep = ref.read(keepSignedInProvider);
    ref.read(tokenManagerProvider).setKeepSignedIn(keep);
    return keep;
  }

  Future<void> _rememberKeepSignedIn(bool keep) => keep
      ? _storage.delete(key: _keepSignedInKey)
      : _storage.write(key: _keepSignedInKey, value: _keepSignedInOff);

  Future<void> signInCached() async {
    state = const AsyncValue.loading();
    try {
      final cachedId = await _storage.read(key: 'user_id');
      final cachedEmail = await _storage.read(key: 'user_email');
      final cachedName = await _storage.read(key: 'user_name');
      final cachedPhoto = await _storage.read(key: 'user_photo');

      if (cachedId == null || cachedEmail == null || cachedName == null ||
          await _storage.read(key: _keepSignedInKey) == _keepSignedInOff) {
        state = const AsyncValue.data(null);
        return;
      }

      IdentityUser? restored;
      if (supportsNativeGoogleSignIn()) {
        try {
          restored = await _identity.restore();
          if (restored != null) {
            final idToken = await _identity.idToken();
            if (idToken != null) {
              await _storage.write(key: 'auth_token', value: idToken);
            }
          }
        } catch (e) {
          debugPrint("[AuthNotifier] Silent identity restore after cached sign-in failed: $e");
        }
      }

      if (restored == null) {
        final hasRefresh = await ref.read(tokenManagerProvider).hasCachedRefreshToken();
        final cachedGoogleToken = await _storage.read(key: 'auth_token');
        // Allow the cached UI session when a v2 refresh token exists, or a
        // leftover Google/mock token is on disk (developer bypass). Do not
        // treat that leftover Google ID token as freshly refreshed.
        if (!hasRefresh && (cachedGoogleToken == null || cachedGoogleToken.isEmpty)) {
          // Neither applies on desktop (Linux/Windows -- no google_sign_in, no refresh token on
          // a device-scoped login, ADR-011 Unit 7): fall back to a persisted device token
          // instead of treating this the same as "never logged in."
          if (!await _restorePersistedDesktopToken()) {
            debugPrint("[AuthNotifier] Cached profile found but no Google session, v2 refresh token, or desktop device token.");
            state = const AsyncValue.data(null);
            return;
          }
        } else if (hasRefresh && ref.read(renewSessionAtLaunchProvider)) {
          // Desktop: renew the saved session now, so one the server has ended (signed out from
          // another device, unused for 30 days, plan changed, or its token reused elsewhere) is
          // caught here, with its reason, rather than at the first request after work started.
          final tokens = ref.read(tokenManagerProvider);
          final access = await tokens.getValidAccessToken();
          if (access == null && !await tokens.hasCachedRefreshToken()) {
            // Refused: the token manager has already dropped the refresh token. No answer at
            // all (offline, server down) keeps it, and the app opens on the saved profile.
            debugPrint("[AuthNotifier] the saved session was refused at launch");
            final forPlan = tokens.lastRenewalEndedForPlan;
            await tokens.clear();
            ref.read(sessionExpiredProvider.notifier).set(true);
            ref.read(sessionEndedForPlanProvider.notifier).set(forPlan);
            ref.read(savedSessionRefusedProvider.notifier).set(!forPlan);
            state = const AsyncValue.data(null);
            return;
          }
        }
      }

      ref.read(sessionEndedForPlanProvider.notifier).set(false);
      ref.read(sessionExpiredProvider.notifier).set(false);
      ref.read(savedSessionRefusedProvider.notifier).set(false);
      state = AsyncValue.data(UserProfile(
        id: restored?.uid ?? cachedId,
        email: restored?.email ?? cachedEmail,
        displayName: restored?.displayName ?? cachedName,
        photoUrl: restored?.photoUrl ?? cachedPhoto,
      ));
    } catch (err, stack) {
      state = AsyncValue.error(err, stack);
    }
  }

  static const _mockUserId = 'mock_user_123';
  static const _desktopTokenKey = 'desktop_device_access_token';
  static const _desktopTokenExpiryKey = 'desktop_device_token_expiry';

  /// Loads a persisted desktop device token (Unit 7) into [TokenManager], if one exists and
  /// hasn't expired. Returns whether it did -- see [signInCached]'s call site.
  Future<bool> _restorePersistedDesktopToken() async {
    final accessToken = await _storage.read(key: _desktopTokenKey);
    final expiryRaw = await _storage.read(key: _desktopTokenExpiryKey);
    if (accessToken == null || accessToken.isEmpty || expiryRaw == null) return false;
    final expiry = DateTime.tryParse(expiryRaw);
    if (expiry == null || !DateTime.now().isBefore(expiry)) return false;
    ref.read(tokenManagerProvider).applyPersistedDesktopToken(accessToken: accessToken, expiry: expiry);
    return true;
  }

  /// Desktop login (Linux/Windows -- ADR-011 Unit 7): a real loopback OAuth 2.0 + PKCE exchange
  /// against Google (`core/auth/desktop_oauth_client.dart`), since `google_sign_in` has no
  /// plugin implementation on either platform. The resulting Google ID token is exchanged for a
  /// device-scoped access token via the backend's `/api/v3/auth/desktop/login`
  /// (`TokenManager.exchangeDesktopLogin`) rather than `signInWithGoogle`'s `/token` path, which
  /// needs device attestation this platform has no equivalent for.
  Future<void> signInWithDesktopOAuth() async {
    state = const AsyncValue.loading();
    try {
      // The code exchange runs on the backend (it holds the OAuth client secret Google demands
      // and this binary must not carry): same base URL every other v3 call uses.
      final keep = _applyKeepSignedIn();
      final backendUrl = ref.read(backendUrlProvider);
      final oauthResult = await signInWithGoogleLoopback(
        clientId: AppConfig.googleDesktopClientId,
        clientSecret: AppConfig.googleDesktopClientSecret,
        backendExchangeEndpoint: Uri.parse('$backendUrl/api/v3/auth/desktop/exchange'),
      );
      final tokens = ref.read(tokenManagerProvider);
      final deviceToken = await tokens.exchangeDesktopLogin(
        oauthResult.idToken,
        deviceName: desktopDeviceName(),
      );
      if (deviceToken == null) {
        // A refusal (desktop sign-in is for operators only, F-09) gets its own words and the
        // server's reason; anything else did not get an answer at all.
        final refusal = tokens.lastDesktopLoginRefusal;
        if (refusal != null) throw SignInRefused(refusal, tokens.lastDesktopLoginPlanRequired);
        throw StateError('The backend did not accept this Google sign-in for desktop login.');
      }

      final claims = _unverifiedJwtPayload(oauthResult.idToken);
      final profile = UserProfile(
        id: (claims['sub'] as String?) ?? '',
        email: (claims['email'] as String?) ?? '',
        displayName: (claims['name'] as String?) ?? 'Google User',
        photoUrl: claims['picture'] as String?,
      );
      await _forgetDataOfOtherAccount(profile.id);

      await _storage.write(key: 'user_id', value: profile.id);
      await _storage.write(key: 'user_email', value: profile.email);
      await _storage.write(key: 'user_name', value: profile.displayName);
      if (profile.photoUrl != null) {
        await _storage.write(key: 'user_photo', value: profile.photoUrl);
      }
      await _rememberKeepSignedIn(keep);
      // The session now carries a device-bound refresh token the TokenManager persists itself
      // (FSA-004), so signInCached's ordinary `hasCachedRefreshToken` path restores it on
      // relaunch. The 30-day access token is no longer written; the two keys stay readable
      // (`_restorePersistedDesktopToken`) only so a token issued before this change keeps
      // working until it expires, and `expireSession` still deletes them.
      debugPrint("[AuthNotifier] desktop session until ${deviceToken.expiry.toIso8601String()}");

      state = AsyncValue.data(profile);
    } catch (err, stack) {
      state = AsyncValue.error(err, stack);
    }
  }

  /// Desktop login (Linux/Windows) with any Firebase method -- Google, Apple or email -- through
  /// the browser (module readiness WP12). The web app's `/desktop-sign-in` page signs in with
  /// Firebase and hands a one-time code back to this app's loopback listener; the code and the
  /// PKCE verifier are redeemed at `/api/v3/auth/desktop/firebase-exchange` for the same
  /// device-bound session `/desktop/login` issues (`signInWithBrowserHandoff`). Same state and
  /// storage handling as [signInWithDesktopOAuth], which stays as it is.
  Future<void> signInWithDesktopBrowser() async {
    state = const AsyncValue.loading();
    try {
      final signInPage = desktopSignInPageFor(ref.read(appBaseUrlProvider));
      if (signInPage.isEmpty) {
        // The login page only offers this when the build knows where the web app is.
        throw StateError('No APP_BASE_URL in this build: browser sign-in is not set up.');
      }
      final keep = _applyKeepSignedIn();
      final backendUrl = ref.read(backendUrlProvider);
      final DesktopHandoffResult handoff;
      try {
        handoff = await ref.read(desktopBrowserHandoffProvider)(
          signInPage: Uri.parse(signInPage),
          exchangeEndpoint: Uri.parse('$backendUrl/api/v3/auth/desktop/firebase-exchange'),
          deviceName: desktopDeviceName(),
        );
      } on DesktopOAuthCancelledException catch (e) {
        // The server said no to this account (operators only, or a plan without the desktop
        // Engineer): the same refusal [signInWithDesktopOAuth] reports, with the server's reason.
        if (e.statusCode == 403) throw SignInRefused(e.message, e.refusal == 'plan_required');
        rethrow;
      }
      final deviceToken =
          await ref.read(tokenManagerProvider).applyDesktopSession(handoff.tokenResponse);

      // The AURA access token's own claims (`services/jwt_auth.create_access_token`), read for
      // display only: the server issued it a moment ago and verifies it on every request.
      final claims = _unverifiedJwtPayload(handoff.accessToken);
      final email = (claims['email'] as String?) ?? '';
      final name = (claims['name'] as String?)?.trim();
      final profile = UserProfile(
        id: (claims['sub'] as String?) ?? '',
        email: email,
        displayName: (name != null && name.isNotEmpty)
            ? name
            : (email.contains('@') ? email.split('@').first : 'AURA user'),
        photoUrl: claims['picture'] as String?,
      );
      await _forgetDataOfOtherAccount(profile.id);

      await _storage.write(key: 'user_id', value: profile.id);
      await _storage.write(key: 'user_email', value: profile.email);
      await _storage.write(key: 'user_name', value: profile.displayName);
      if (profile.photoUrl != null) {
        await _storage.write(key: 'user_photo', value: profile.photoUrl);
      }
      await _rememberKeepSignedIn(keep);
      debugPrint("[AuthNotifier] desktop browser session until ${deviceToken.expiry.toIso8601String()}");

      state = AsyncValue.data(profile);
    } catch (err, stack) {
      state = AsyncValue.error(err, stack);
    }
  }

  Future<void> signInWithGoogle() => _signInWith(_identity.signInWithGoogle);

  Future<void> signInWithApple() => _signInWith(_identity.signInWithApple);

  Future<void> signInWithEmail(String email, String password) =>
      _signInWith(() => _identity.signInWithEmail(email, password));

  /// Creates an email/password account (Firebase sends the verification email) and signs in.
  /// Teams stay closed to it until the address is verified (the backend checks).
  Future<void> registerWithEmail(String email, String password, {String? displayName}) =>
      _signInWith(() => _identity.registerWithEmail(email, password, displayName: displayName));

  Future<void> sendPasswordReset(String email) => _identity.sendPasswordReset(email);

  Future<void> resendVerification() => _identity.resendVerification();

  /// After the person clicked the verification link: re-read them from the identity provider
  /// and, if verified now, start a new backend session with a force-refreshed ID token. The
  /// refresh token would otherwise keep re-issuing "unverified" for the life of the session,
  /// since `/refresh` reuses the identity it was issued for (review B#1). Returns whether the
  /// address is verified.
  Future<bool> confirmEmailVerified() async {
    final user = await _identity.reload();
    if (user == null || !user.emailVerified) return false;
    final idToken = await _identity.idToken(forceRefresh: true);
    if (idToken == null) return false;
    await ref.read(tokenManagerProvider).startSession(idToken, ownerUid: user.uid);
    await _storage.write(key: 'auth_token', value: idToken);
    return true;
  }

  /// The second sign-in step answered (SaaS P1-I): the resolved user goes through the same
  /// completion as every sign-in, which starts the backend session.
  Future<void> completeSecondFactor(IdentityUser user) => _signInWith(() async => user);

  /// The second sign-in step abandoned: nobody is signed in, and no session was started.
  Future<void> cancelSecondFactor() async {
    await _abandonIdentity();
    state = const AsyncValue.data(null);
  }

  /// Every sign-in method ends here: exchange the provider's ID token for a backend session,
  /// forget another account's local data, cache the profile.
  Future<void> _signInWith(Future<IdentityUser> Function() signIn) async {
    state = const AsyncValue.loading();
    try {
      final user = await signIn();
      final idToken = await _identity.idToken();
      if (idToken == null) {
        await _abandonIdentity();
        throw const SignInRefused('The sign-in provider returned no identity token for this account.');
      }

      // Start the backend session now, not on the first API call, so a refusal is shown here
      // rather than leaving the user on a session nothing can renew. Only a refusal stops the
      // sign-in: offline, or a device that failed attestation (main.dart's banner, C1), still
      // gets in and keeps everything that works without the backend.
      final outcome = await ref.read(tokenManagerProvider).startSession(idToken, ownerUid: user.uid);
      if (outcome == SessionStart.refused) {
        await _abandonIdentity();
        throw const SignInRefused();
      }

      final profile = UserProfile(
        id: user.uid,
        email: user.email,
        displayName: user.displayName.isEmpty ? 'AURA user' : user.displayName,
        photoUrl: user.photoUrl,
      );
      await _forgetDataOfOtherAccount(profile.id);

      await _storage.write(key: 'user_id', value: profile.id);
      await _storage.write(key: 'user_email', value: profile.email);
      await _storage.write(key: 'user_name', value: profile.displayName);
      if (profile.photoUrl != null) {
        await _storage.write(key: 'user_photo', value: profile.photoUrl);
      }
      await _storage.write(key: 'auth_token', value: idToken);

      state = AsyncValue.data(profile);
    } on IdentityError catch (err, stack) {
      // Closing the provider's sheet is a choice, not a failure: nothing to show.
      state = err.kind == IdentityErrorKind.cancelled
          ? const AsyncValue.data(null)
          : AsyncValue.error(err, stack);
    } catch (err, stack) {
      state = AsyncValue.error(err, stack);
    }
  }

  /// Signs out of the identity provider after a sign-in that will not go ahead, so the next
  /// attempt offers the account picker again instead of silently reusing the refused account.
  Future<void> _abandonIdentity() async {
    try {
      await _identity.signOut();
    } catch (_) {}
  }

  // Developer bypass bypass for desktop testing without full OAuth redirect config
  Future<void> signInMock(String name, String email) async {
    state = const AsyncValue.loading();
    try {
      final profile = UserProfile(
        id: _mockUserId,
        email: email,
        displayName: name,
        photoUrl: 'https://api.dicebear.com/7.x/bottts/png?seed=$name',
      );
      await _forgetDataOfOtherAccount(profile.id);

      await _storage.write(key: 'user_id', value: profile.id);
      await _storage.write(key: 'user_email', value: profile.email);
      await _storage.write(key: 'user_name', value: profile.displayName);
      await _storage.write(key: 'user_photo', value: profile.photoUrl);
      await _storage.write(key: 'auth_token', value: 'mock_token');

      state = AsyncValue.data(profile);
    } catch (err, stack) {
      state = AsyncValue.error(err, stack);
    }
  }

  /// The backend refused to renew this session: a request was answered 401,
  /// and the refresh (or re-exchange) that followed was refused too
  /// ([TokenManager] decides that and calls this). Until this existed the
  /// user stayed "signed in" on a dead session, and every screen said "Sign in
  /// again" with nothing to press (audit F-33).
  ///
  /// Ends the session only -- signing out is the router's cue to show the
  /// login page. Unlike [signOut] it keeps this device's data and unsynced
  /// outbox: an expiry is not a choice to leave, and signing back in picks up
  /// where the user was, which is what the "Sign in again" copy promises. The
  /// cached profile id stays too, so a *different* account signing in next
  /// still gets a clean device ([_forgetDataOfOtherAccount]).
  ///
  /// [planRequired]: the server ended it because the account's plan no longer includes the
  /// desktop Engineer (a downgrade, WP11); the login page then says so instead of "expired".
  Future<void> expireSession({bool planRequired = false}) async {
    final current = state.value;
    // The developer bypass never had a backend session to lose.
    if (current == null || current.id == _mockUserId) return;
    await ref.read(tokenManagerProvider).clear();
    // The credentials signInCached would otherwise revive the dead session
    // from without a real sign-in.
    await _storage.delete(key: 'auth_token');
    await _storage.delete(key: _desktopTokenKey);
    await _storage.delete(key: _desktopTokenExpiryKey);
    ref.read(sessionExpiredProvider.notifier).set(true);
    ref.read(sessionEndedForPlanProvider.notifier).set(planRequired);
    ref.read(savedSessionRefusedProvider.notifier).set(false);
    state = const AsyncValue.data(null);
  }

  /// The backend said this account was deleted (`account_deleted`) -- from another device, or by
  /// an operator. Unlike [expireSession], the local data goes too: it belongs to an account that
  /// no longer exists, and keeping it (with its unsynced outbox) would push it into whatever
  /// account signs in next under the same Google identity (audit INT-010). Google is signed out
  /// as well, so nothing can silently re-exchange its way back in; only a deliberate sign-in
  /// starts a fresh account. [TokenManager] calls this instead of falling back to `/token`.
  Future<void> endDeletedAccount() async {
    final current = state.value;
    if (current != null && current.id == _mockUserId) return;
    try {
      ref.read(undoableDeletesProvider.notifier).discardAll();
      // Out of Google, Apple or the email account too (SaaS P1-B), so nothing can silently
      // re-exchange its way back in.
      await _abandonIdentity();
      // The server already revoked every refresh token of the account.
      await _clearThisDevice(revoke: false);
    } catch (e) {
      debugPrint("[Auth] local cleanup after a remote account deletion failed: $e");
      await ref.read(tokenManagerProvider).clear();
    } finally {
      ref.read(sessionExpiredProvider.notifier).set(true);
      state = const AsyncValue.data(null);
    }
  }

  /// [expireSession] keeps the local data for the account that was signed
  /// in. The local DB has no user column, so if someone else signs in next,
  /// that data must go first -- the same reason [signOut] wipes it.
  Future<void> _forgetDataOfOtherAccount(String newUserId) async {
    ref.read(sessionExpiredProvider.notifier).set(false);
    ref.read(sessionEndedForPlanProvider.notifier).set(false);
    ref.read(savedSessionRefusedProvider.notifier).set(false);
    final previous = await _storage.read(key: 'user_id');
    // A sign-out whose data wipe failed removed `user_id` all the same, so the line above sees
    // nobody: the marker it left says the rows are still there (W-08).
    final wipePending = await _storage.read(key: _pendingWipeKey) != null;
    if (wipePending || (previous != null && previous.isNotEmpty && previous != newUserId)) {
      await ref.read(databaseProvider).wipeUserData();
      await ref.read(activeWorkspaceProvider.notifier).clear();
      ref.read(activeConversationIdProvider.notifier).startNew();
      await _storage.delete(key: _pendingWipeKey);
      ref.read(signOutWipeFailedProvider.notifier).set(false);
    }
  }

  static const _pendingWipeKey = 'pending_local_data_wipe';

  Future<void> signOut() async {
    state = const AsyncValue.loading();
    // A delete still inside its Undo window has not run yet; run it now so
    // it reaches the final push below instead of being wiped unsent.
    try {
      await ref.read(undoableDeletesProvider.notifier).commitAll();
    } catch (e) {
      debugPrint("[Auth] pending deletes before sign-out failed (continuing): $e");
    }
    await _abandonIdentity(); // also fine when this device never used the identity provider
    // Stop alerts for this install while the token still works. Best effort and bounded.
    try {
      await ref.read(pushRegistrarProvider).unregister();
    } catch (e) {
      debugPrint("[Auth] push unregister before sign-out failed (continuing): $e");
    }

    // Last chance to upload offline edits before they are wiped below.
    // Best effort and bounded: signing out must work offline too, and an
    // edit that cannot be pushed now is lost either way once the local
    // data goes.
    try {
      await ref.read(syncClientProvider).push().timeout(const Duration(seconds: 20));
    } catch (e) {
      debugPrint("[Auth] final push before sign-out failed (continuing): $e");
    }

    await _clearThisDevice(revoke: true);
  }

  /// Deletes the account on the server -- memories, documents, synced
  /// records, conversations, every session and device -- then clears this
  /// device the way [signOut] does. Irreversible; the caller confirms first.
  ///
  /// If the server call fails (offline, 5xx) this throws and nothing local
  /// changes, so the user is still signed in and can try again. Once the
  /// server has answered, this device signs out whatever the answer: the
  /// server revokes the sessions even when it reports a store it could not
  /// erase ([AccountDeletionResult.forgotten] false), and retrying then means
  /// signing in again, which the result's copy says.
  ///
  /// Unlike [signOut] there is no final push: the account is gone, and an
  /// upload made with the still-unexpired access token would write rows back
  /// for it. Deletes waiting out their Undo window are dropped for the same
  /// reason.
  Future<AccountDeletionResult> deleteAccount() async {
    final current = state.value;
    if (current == null) throw StateError('not signed in');
    if (current.id == _mockUserId) {
      // The developer bypass has no server account to delete.
      await signOut();
      return const AccountDeletionResult(forgotten: true);
    }
    final result = await ref.read(accountClientProvider).deleteAccount();
    // From here the account is gone on the server: whatever fails locally, this ends signed
    // out, and the result is still returned, so the screen does not say "not deleted".
    // First the sign-in account behind it: the Firebase user, and Apple's tokens where the
    // person signed in with Apple. Best effort -- when Firebase wants a recent sign-in, or
    // anything else goes wrong, this device still signs out cleanly below.
    try {
      final removal = await _identity.deleteCurrentUser();
      if (removal != IdentityDeletion.deleted && removal != IdentityDeletion.noUser) {
        debugPrint("[Auth] the sign-in account was not deleted (${removal.name}); signing out");
      }
    } catch (e) {
      debugPrint("[Auth] deleting the sign-in account failed, signing out: $e");
    }
    state = const AsyncValue.loading();
    try {
      ref.read(undoableDeletesProvider.notifier).discardAll();
      await _abandonIdentity();
      // The server already revoked every refresh token of the account.
      await _clearThisDevice(revoke: false);
    } catch (e) {
      debugPrint("[Auth] local cleanup after account deletion failed: $e");
    } finally {
      state = const AsyncValue.data(null);
    }
    return result;
  }

  /// Ends this device's session. Best effort, step by step (W-08): every step has its own try,
  /// the stored credentials are removed whatever failed before, and the person always ends on
  /// the login state. A failed local data wipe (for instance the browser's database worker is
  /// unavailable) leaves a marker so the next sign-in wipes the rows before anyone sees them,
  /// and raises [signOutWipeFailedProvider] for the login page to say so.
  Future<void> _clearThisDevice({required bool revoke}) async {
    var wiped = true;
    Future<void> step(String what, Future<void> Function() action, {bool isWipe = false}) async {
      try {
        await action();
      } catch (e) {
        debugPrint("[Auth] sign-out step failed ($what), continuing: $e");
        if (isWipe) wiped = false;
      }
    }

    try {
      // Revokes the refresh token server-side (when [revoke]), then clears
      // TokenManager's in-memory access/refresh token cache -- without the
      // latter, a still-valid (up to 15min) cached v2 access token from the
      // outgoing session could authenticate v2 API calls as the wrong user if
      // a different account signs in before the app restarts.
      await step('tokens', () => ref.read(tokenManagerProvider).clear(revoke: revoke));

      // The local DB is not keyed by user, so the next account to sign in
      // would otherwise inherit this one's data, unsynced outbox and cursor.
      await step('local database', () => ref.read(databaseProvider).wipeUserData(), isWipe: true);

      // The next account must not start in this one's team (F2 review #1).
      await step('active workspace', () => ref.read(activeWorkspaceProvider.notifier).clear());

      // Nor may it replay this one's queued agent tasks (they are saved locally, not in the DB).
      await step('agent task queue', () => ref.read(agentTaskOutboxProvider.notifier).clear(),
          isWipe: true);

      // App-wide view models that hold this account's server data in memory: their next reader
      // must load for the next account, not show this one's (audit C2).
      ref.invalidate(knowledgeViewModelProvider);
      ref.invalidate(gmailViewModelProvider);
      ref.invalidate(gitHubViewModelProvider);
      ref.invalidate(driveViewModelProvider);
      // Signing in again opens on a new chat, not on the one that was open.
      ref.read(activeConversationIdProvider.notifier).startNew();
    } finally {
      // Shared storage also drops the DB encryption-key copy. Tokens must be
      // re-issued on login; EncryptionService restores the Drift key from
      // `.aura_db_key` on the next init() so encrypted rows stay readable.
      await step('stored credentials', () => _storage.deleteAll());
      if (!wiped) {
        await step('wipe marker', () => _storage.write(key: _pendingWipeKey, value: '1'));
      }
      ref.read(signOutWipeFailedProvider.notifier).set(!wiped);
      state = const AsyncValue.data(null);
    }
  }

  Future<String?> getIdToken() async {
    try {
      // Firebase refreshes its ID token itself; this is always a live one when a user is signed in.
      if (supportsNativeGoogleSignIn()) {
        final idToken = await _identity.idToken();
        if (idToken != null) {
          await _storage.write(key: 'auth_token', value: idToken);
          return idToken;
        }
      }
      // Fallback: cached token or mock token. Not claimed as fresh.
      return await _storage.read(key: 'auth_token');
    } catch (e) {
      debugPrint("[AuthNotifier] Error refreshing or reading ID Token: $e");
      try {
        return await _storage.read(key: 'auth_token');
      } catch (_) {}
    }
    return null;
  }
}

final authProvider = AsyncNotifierProvider<AuthNotifier, UserProfile?>(() {
  return AuthNotifier();
});

/// Set when the session ended because the backend refused to renew it
/// ([AuthNotifier.expireSession]), so the login page can say why the user is
/// looking at it. Cleared by the next sign-in.
class SessionExpiredNotifier extends Notifier<bool> {
  @override
  bool build() => false;

  void set(bool value) => state = value;
}

final sessionExpiredProvider =
    NotifierProvider<SessionExpiredNotifier, bool>(SessionExpiredNotifier.new);

/// Whether the session that [sessionExpiredProvider] reports ended because the account's plan no
/// longer includes the desktop Engineer (`X-Aura-Refusal: plan_required` on `/refresh`, WP11).
/// Cleared with it by the next sign-in.
final sessionEndedForPlanProvider =
    NotifierProvider<SessionExpiredNotifier, bool>(SessionExpiredNotifier.new);

/// Set when the last sign-out could not erase this device's local data (W-08): the account is
/// signed out, the stored credentials are gone, but its cached rows may still be on disk until
/// the next sign-in removes them. The login page says so, without blocking anything.
final signOutWipeFailedProvider =
    NotifierProvider<SessionExpiredNotifier, bool>(SessionExpiredNotifier.new);

/// The desktop sign-in page's "Keep me signed in on this computer" (default on). Read by the
/// desktop sign-ins when they start a session ([TokenManager.setKeepSignedIn]).
class KeepSignedInNotifier extends Notifier<bool> {
  @override
  bool build() => true;

  void set(bool value) => state = value;
}

final keepSignedInProvider = NotifierProvider<KeepSignedInNotifier, bool>(KeepSignedInNotifier.new);

/// Set with [sessionExpiredProvider] when the session saved on this computer was refused as the
/// app opened (signed out from another device, unused for 30 days, or its token reused
/// elsewhere), so the login page says that instead of "expired".
final savedSessionRefusedProvider =
    NotifierProvider<SessionExpiredNotifier, bool>(SessionExpiredNotifier.new);

/// Whether a saved session is renewed with the server as the app opens: the native desktop app
/// (Windows, Linux, macOS). Phones and the web keep resuming without waiting on the network.
final renewSessionAtLaunchProvider = Provider<bool>((ref) => isDesktopApp);
