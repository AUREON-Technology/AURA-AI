import 'dart:async';

import 'package:aura_client/features/auth/presentation/legal_links_text.dart';
import 'package:flutter/foundation.dart' show TargetPlatform, defaultTargetPlatform, kDebugMode, kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:local_auth/local_auth.dart';
import 'auth_provider.dart';
import 'email_sign_in_form.dart';
import 'second_factor_dialog.dart';
import 'package:aura_client/core/auth/identity_service.dart';
import 'package:aura_client/core/auth/platform_login_support.dart';
import 'package:aura_client/core/config/app_links.dart';
import 'package:aura_client/core/config/config.dart';
import 'package:aura_client/core/config/firebase_startup.dart';
import 'package:aura_client/core/design_system/design_system.dart';
import 'package:aura_client/core/network/aura_failure.dart';
import 'package:aura_client/core/platform/aura_platform.dart';
import 'package:aura_client/l10n/l10n.dart';

/// The device's biometric API, behind a provider so tests can stand in for it.
final localAuthenticationProvider = Provider<LocalAuthentication>(
  (ref) => LocalAuthentication(),
);

/// What the login page does on open about a session this device already holds.
enum CachedSessionUnlock {
  /// Nothing: no saved session, or it was just ended by the server ([sessionExpiredProvider]),
  /// in which case the user should read why before anything signs them back in.
  none,

  /// Ask for a fingerprint or face first, then resume it.
  biometric,

  /// Resume it straight away. With no biometric enrolled (or none on this platform: Linux,
  /// Windows without Hello, web) there is nothing to prompt for, and until this existed such a
  /// device had to go through Google on every launch although a valid refresh token was on disk.
  /// The device's own lock screen is the gate here, as it is for any app that keeps you signed
  /// in.
  direct,
}

/// Whether a fingerprint or face check guards the saved session on this platform: phones only.
///
/// Not on the desktop apps (Windows, Linux, macOS), which resume straight away: the computer's own
/// account lock is the gate, as for any desktop app that keeps you signed in. On Windows the
/// check could never pass anyway -- `local_auth_windows` refuses `biometricOnly` with
/// "Windows doesn't support the biometricOnly parameter", so every PC with Windows Hello set up
/// landed on the sign-in page at each launch although its session was saved. Not in a browser
/// either, which has no fingerprint or face unlock.
bool biometricUnlockOffered({required TargetPlatform platform, required bool isWeb}) =>
    !isWeb && (platform == TargetPlatform.android || platform == TargetPlatform.iOS);

/// Whether the sign-in page offers "Keep me signed in on this computer": the Windows and Linux
/// desktop app, whose sign-ins go through the browser and save their own session. Phones, the web
/// and macOS keep a session through their identity provider, as before.
bool keepSignedInOffered({required TargetPlatform platform, required bool isWeb}) =>
    !isWeb && (platform == TargetPlatform.windows || platform == TargetPlatform.linux);

CachedSessionUnlock cachedSessionUnlock({
  required bool hasCachedSession,
  required bool sessionExpired,
  required bool biometricsEnrolled,
}) {
  if (!hasCachedSession || sessionExpired) return CachedSessionUnlock.none;
  return biometricsEnrolled
      ? CachedSessionUnlock.biometric
      : CachedSessionUnlock.direct;
}

/// Where "Continue with Apple" is offered (SaaS P1-B). The App Store requires it on iOS once
/// Google sign-in is offered; macOS and the web support it through Firebase. Android and the
/// Linux/Windows desktop builds offer Google and email instead.
///
/// On the web the button is offered only when the build says Apple is set up for it
/// (`--dart-define=APPLE_SIGN_IN_WEB=true`, [AppConfig.appleSignInOnWeb]): until the Firebase
/// project has Apple configured the provider answers `CONFIGURATION_NOT_FOUND`, so showing the
/// button just sends people to an error (audit W-13). Mobile and macOS are unchanged.
bool appleSignInOffered({
  required TargetPlatform platform,
  required bool isWeb,
  bool webConfigured = AppConfig.appleSignInOnWeb,
}) =>
    // On the web `platform` is the browser's host OS (Safari on a Mac says macOS), so the flag
    // alone decides there.
    isWeb ? webConfigured : (platform == TargetPlatform.iOS || platform == TargetPlatform.macOS);

/// Where "Continue in your browser" (Google, Apple or email through the web app, WP12) is
/// offered: the Linux and Windows apps, which cannot sign in with Firebase themselves, and only
/// when the build knows where the web app is (`APP_BASE_URL`).
bool desktopBrowserSignInOffered({required bool nativeSignIn, required String appBaseUrl}) =>
    !nativeSignIn && appBaseUrl.isNotEmpty;

/// V2 rebuild (Doc/V2_BLUEPRINT.md §4) — same auth flows as V1, restyled
/// on the design system (light+dark-ready, contrast-checked palette,
/// shared AuraCard/AuraButton components) instead of the page's own
/// hand-rolled BoxDecoration/ElevatedButton.styleFrom calls.
class LoginPage extends ConsumerStatefulWidget {
  const LoginPage({super.key});

  @override
  ConsumerState<LoginPage> createState() => _LoginPageState();
}

class _LoginPageState extends ConsumerState<LoginPage> {
  final _nameController = TextEditingController();
  final _emailController = TextEditingController();
  bool _showDeveloperPanel = false;
  bool _showEmailForm = false;

  late final LocalAuthentication _localAuth = ref.read(
    localAuthenticationProvider,
  );
  bool _canCheckBiometrics = false;
  bool _hasCachedCredentials = false;

  /// The saved account being signed back in, shown instead of the sign-in options while it is.
  ({String name, String email})? _resuming;
  Future<void>? _resume;

  @override
  void initState() {
    super.initState();
    _resumeCachedSession();
  }

  /// Whether a fingerprint or face is actually enrolled. `canCheckBiometrics` alone only says
  /// the hardware exists, and `biometricOnly` then fails on a phone with nothing enrolled.
  /// Each check is guarded on its own: local_auth has no Linux implementation, and a throw
  /// there must not also hide the saved session.
  Future<bool> _biometricsEnrolled() async {
    // Only phones ask for a fingerprint or face; everything else resumes directly.
    if (!biometricUnlockOffered(platform: defaultTargetPlatform, isWeb: kIsWeb)) return false;
    try {
      if (!await _localAuth.canCheckBiometrics) return false;
      return (await _localAuth.getAvailableBiometrics()).isNotEmpty;
    } catch (_) {
      return false;
    }
  }

  Future<void> _resumeCachedSession() async {
    final enrolled = await _biometricsEnrolled();
    var hasCache = false;
    try {
      hasCache = await ref.read(authProvider.notifier).hasCachedCredentials();
    } catch (_) {}
    if (!mounted) return;
    setState(() {
      _canCheckBiometrics = enrolled;
      _hasCachedCredentials = hasCache;
    });
    switch (cachedSessionUnlock(
      hasCachedSession: hasCache,
      sessionExpired: ref.read(sessionExpiredProvider),
      biometricsEnrolled: enrolled,
    )) {
      case CachedSessionUnlock.biometric:
        await _authenticateBiometrically();
      case CachedSessionUnlock.direct:
        final auth = ref.read(authProvider.notifier);
        // The resume starts at once; the name it shows is looked up alongside, never in its way.
        final resume = auth.signInCached();
        _resume = resume;
        var done = false;
        unawaited(() async {
          try {
            final who = await auth.cachedIdentity();
            if (mounted && !done) setState(() => _resuming = who);
          } catch (_) {}
        }());
        try {
          await resume;
        } finally {
          done = true;
          if (mounted && _resuming != null) setState(() => _resuming = null);
        }
      case CachedSessionUnlock.none:
        break;
    }
  }

  Future<void> _authenticateBiometrically() async {
    try {
      final authenticated = await _localAuth.authenticate(
        localizedReason: context.l10n.loginBiometricReason,
        options: const AuthenticationOptions(
          stickyAuth: true,
          biometricOnly: true,
        ),
      );
      if (!mounted) return;
      if (authenticated) {
        await ref.read(authProvider.notifier).signInCached();
      }
    } catch (e) {
      debugPrint("Biometric auth failed: $e");
    }
  }

  /// "Use another account" on the resume screen: let the resume finish (so it cannot land after
  /// this), then sign the saved account out and show the sign-in options.
  Future<void> _useAnotherAccount() async {
    try {
      await _resume;
    } catch (_) {}
    if (!mounted) return;
    setState(() => _resuming = null);
    await ref.read(authProvider.notifier).signOut();
  }

  @override
  void dispose() {
    _nameController.dispose();
    _emailController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    // ref.listen must be called directly in the owning ConsumerState's
    // build() — Riverpod asserts on this — not from a method invoked via a
    // nested Builder callback (which _buildBody's own context is, since
    // it's used purely to get a BuildContext scoped under the Theme override).
    ref.listen(authProvider, (previous, next) {
      final challenge = next.error;
      if (challenge is SecondFactorRequired && previous?.error != challenge) {
        // The account has a second step: ask for the code, then finish the sign-in with the
        // resolved user, or leave the person signed out (SaaS P1-I).
        WidgetsBinding.instance.addPostFrameCallback((_) async {
          if (!mounted) return;
          final user = await showSecondFactorDialog(context, challenge);
          final auth = ref.read(authProvider.notifier);
          if (user == null) {
            await auth.cancelSecondFactor();
          } else {
            await auth.completeSecondFactor(user);
          }
        });
        return;
      }
      if (next.hasError && kDebugMode) {
        if (!mounted) return;
        setState(() => _showDeveloperPanel = true);
      }
    });

    return _buildBody(context);
  }

  Widget _buildBody(BuildContext context) {
    final palette = AuraPalette.of(context);
    final authState = ref.watch(authProvider);
    final l10n = context.l10n;
    // Firebase did not start on a build that signs in through it: say so once, up front, and
    // offer none of the buttons that could only fail.
    final firebaseDown = firebaseSignInUnavailable(
      ref.watch(firebaseStartupProvider),
      nativeSignIn: supportsNativeGoogleSignIn(),
    );

    return Scaffold(
      body: DecoratedBox(
        decoration: BoxDecoration(
          gradient: RadialGradient(
            center: const Alignment(-0.6, -0.8),
            radius: 1.3,
            colors: [palette.brand.withValues(alpha: 0.28), palette.background],
          ),
        ),
        // A second, violet glow from the opposite corner: the same two-tone
        // backdrop the web console's sign-in uses, so both read as one brand.
        child: DecoratedBox(
          decoration: BoxDecoration(
            gradient: RadialGradient(
              center: const Alignment(0.9, 1.0),
              radius: 1.1,
              colors: [
                palette.brandGradient.colors.last.withValues(alpha: 0.18),
                palette.background.withValues(alpha: 0),
              ],
            ),
          ),
          child: Center(
            child: SingleChildScrollView(
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: AuraSpacing.xl),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  // Logo, wordmark and the sign-in card rise in one after
                  // another: the first thing a new user sees moves with intent.
                  children: [
                    for (final (i, part) in <Widget>[
                      Container(
                        width: 96,
                        height: 96,
                        decoration: BoxDecoration(
                          gradient: palette.brandGradient,
                          borderRadius: BorderRadius.circular(AuraRadius.xl),
                          boxShadow: [
                            BoxShadow(
                              color: palette.brand.withValues(alpha: 0.5),
                              blurRadius: 30,
                              offset: const Offset(0, 8),
                            ),
                          ],
                        ),
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(AuraRadius.xl),
                          child: Padding(
                            padding: const EdgeInsets.all(12.0),
                            child: Image.asset(
                              'assets/app_icon.png',
                              fit: BoxFit.contain,
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: AuraSpacing.xl),
                      ShaderMask(
                        blendMode: BlendMode.srcIn,
                        shaderCallback: (bounds) => LinearGradient(
                          colors: [
                            palette.textPrimary,
                            palette.brandOnSurfaceText,
                          ],
                        ).createShader(bounds),
                        child: Text(
                          isDesktopIde ? l10n.appNameIde : l10n.appName,
                          style: Theme.of(context).textTheme.displayLarge
                              ?.copyWith(
                                letterSpacing: 4.0,
                                fontWeight: FontWeight.w800,
                              ),
                        ),
                      ),
                      const SizedBox(height: AuraSpacing.xs),
                      Text(
                        l10n.loginTagline,
                        style: Theme.of(
                          context,
                        ).textTheme.bodyMedium?.copyWith(letterSpacing: 1.0),
                      ),
                      const SizedBox(height: AuraSpacing.xxxl),
                      ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 440),
                        child: AuraCard(
                          padding: const EdgeInsets.all(AuraSpacing.xxl),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.stretch,
                            children: [
                              Text(
                                l10n.loginWelcomeBack,
                                style: Theme.of(context).textTheme.titleLarge,
                                textAlign: TextAlign.center,
                              ),
                              const SizedBox(height: AuraSpacing.sm),
                              Text(
                                l10n.loginSubtitle,
                                textAlign: TextAlign.center,
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                              if (ref.watch(sessionExpiredProvider)) ...[
                                const SizedBox(height: AuraSpacing.lg),
                                AuraBanner(
                                  icon: Icons.lock_clock_outlined,
                                  message: ref.watch(sessionEndedForPlanProvider)
                                      ? l10n.loginSessionEndedPlanRequired
                                      : ref.watch(savedSessionRefusedProvider)
                                          ? l10n.loginSavedSessionRefused
                                          : l10n.loginSessionExpired,
                                ),
                              ],
                              if (ref.watch(signOutWipeFailedProvider)) ...[
                                const SizedBox(height: AuraSpacing.lg),
                                AuraBanner(
                                  icon: Icons.cleaning_services_outlined,
                                  message: l10n.loginSignOutWipeFailed,
                                ),
                              ],
                              if (firebaseDown) ...[
                                const SizedBox(height: AuraSpacing.lg),
                                AuraBanner(
                                  key: const Key('login-firebase-unavailable'),
                                  icon: Icons.error_outline,
                                  tone: AuraStateTone.error,
                                  message: l10n.loginFirebaseUnavailable,
                                ),
                              ],
                              const SizedBox(height: AuraSpacing.xxl),
                              if (_resuming != null)
                                _ResumingView(
                                  name: _resuming!.name,
                                  email: _resuming!.email,
                                  onUseAnotherAccount: _useAnotherAccount,
                                )
                              else ...[
                              // MOB-4: the sign-in options stay mounted while a sign-in runs, dimmed and
                              // not tappable, so the email form keeps what was typed and the mode it is
                              // in instead of being torn down and rebuilt empty.
                              if (authState.isLoading) ...[
                                Center(
                                  key: const Key('login-progress'),
                                  child: CircularProgressIndicator(
                                    color: palette.brand,
                                  ),
                                ),
                                const SizedBox(height: AuraSpacing.lg),
                              ],
                              IgnorePointer(
                                key: const Key('login-sign-in-options'),
                                ignoring: authState.isLoading,
                                child: AnimatedOpacity(
                                  duration: const Duration(milliseconds: 150),
                                  opacity: authState.isLoading ? 0.5 : 1,
                                  child: Column(
                                    crossAxisAlignment: CrossAxisAlignment.stretch,
                                    children: [
                                      if (supportsNativeGoogleSignIn()) ...[
                                        if (!firebaseDown)
                                          _GoogleSignInButton(
                                            onPressed: () => ref
                                                .read(authProvider.notifier)
                                                .signInWithGoogle(),
                                          ),
                                      ] else
                                        AuraButton(
                                          label: l10n.loginGoogleBrowser,
                                          icon: Icons.open_in_browser,
                                          expand: true,
                                          onPressed: () => ref
                                              .read(authProvider.notifier)
                                              .signInWithDesktopOAuth(),
                                        ),
                                      if (desktopBrowserSignInOffered(
                                        nativeSignIn: supportsNativeGoogleSignIn(),
                                        appBaseUrl: ref.watch(appBaseUrlProvider),
                                      )) ...[
                                        const SizedBox(height: AuraSpacing.md),
                                        AuraButton(
                                          key: const Key('login-desktop-browser'),
                                          label: l10n.loginBrowserHandoff,
                                          icon: Icons.language,
                                          expand: true,
                                          variant: AuraButtonVariant.secondary,
                                          onPressed: () => ref
                                              .read(authProvider.notifier)
                                              .signInWithDesktopBrowser(),
                                        ),
                                      ],
                                      if (supportsNativeGoogleSignIn() && !firebaseDown) ...[
                                        if (appleSignInOffered(
                                          platform: defaultTargetPlatform,
                                          isWeb: kIsWeb,
                                        )) ...[
                                          const SizedBox(height: AuraSpacing.md),
                                          AuraButton(
                                            label: l10n.loginApple,
                                            icon: Icons.apple,
                                            expand: true,
                                            variant: AuraButtonVariant.secondary,
                                            onPressed: () => ref
                                                .read(authProvider.notifier)
                                                .signInWithApple(),
                                          ),
                                        ],
                                        const SizedBox(height: AuraSpacing.md),
                                        if (_showEmailForm)
                                          const EmailSignInForm()
                                        else
                                          AuraButton(
                                            label: l10n.loginEmail,
                                            icon: Icons.mail_outline,
                                            expand: true,
                                            variant: AuraButtonVariant.secondary,
                                            onPressed: () =>
                                                setState(() => _showEmailForm = true),
                                          ),
                                      ],
                                      if (keepSignedInOffered(
                                        platform: defaultTargetPlatform,
                                        isWeb: kIsWeb,
                                      )) ...[
                                        const SizedBox(height: AuraSpacing.md),
                                        const _KeepSignedInChoice(),
                                      ],
                                      const SizedBox(height: AuraSpacing.md),
                                      // The owner's terms and privacy policy, where this build has them (spec 5.5).
                                      const LegalLinksText(),
                                      const SizedBox(height: AuraSpacing.md),
                                      if (_canCheckBiometrics &&
                                          _hasCachedCredentials) ...[
                                        AuraButton(
                                          label: l10n.loginUnlockBiometrics,
                                          icon: Icons.fingerprint,
                                          onPressed: _authenticateBiometrically,
                                          expand: true,
                                        ),
                                        const SizedBox(height: AuraSpacing.md),
                                      ],
                                      if (kDebugMode) ...[
                                        TextButton(
                                          onPressed: () => setState(
                                            () => _showDeveloperPanel =
                                                !_showDeveloperPanel,
                                          ),
                                          child: Text(
                                            _showDeveloperPanel
                                                ? l10n.loginHideDeveloperPanel
                                                : l10n.loginShowDeveloperPanel,
                                            style: TextStyle(
                                              color: palette.textSecondary,
                                              fontSize: 13,
                                            ),
                                          ),
                                        ),
                                        if (_showDeveloperPanel) ...[
                                          Divider(
                                            color: palette.border,
                                            height: AuraSpacing.xxl,
                                          ),
                                          TextField(
                                            controller: _nameController,
                                            decoration: InputDecoration(
                                              labelText: l10n.loginDeveloperName,
                                              hintText: l10n.loginDeveloperNameHint,
                                            ),
                                          ),
                                          const SizedBox(height: AuraSpacing.md),
                                          TextField(
                                            controller: _emailController,
                                            decoration: InputDecoration(
                                              labelText: l10n.loginDeveloperEmail,
                                              hintText: l10n.loginDeveloperEmailHint,
                                            ),
                                          ),
                                          const SizedBox(height: AuraSpacing.lg),
                                          AuraButton(
                                            label: l10n.loginDeveloperAccess,
                                            expand: true,
                                            onPressed: () => ref
                                                .read(authProvider.notifier)
                                                .signInMock(
                                                  _nameController.text.trim(),
                                                  _emailController.text.trim(),
                                                ),
                                          ),
                                        ],
                                      ],
                                    ],
                                  ),
                                ),
                              ),
                              ],
                              // The second sign-in step is a dialog, not an error (SaaS P1-I).
                              if (authState.hasError && authState.error is! SecondFactorRequired) ...[
                                const SizedBox(height: AuraSpacing.md),
                                Container(
                                  padding: const EdgeInsets.all(AuraSpacing.md),
                                  decoration: BoxDecoration(
                                    color: palette.danger.withValues(
                                      alpha: 0.1,
                                    ),
                                    borderRadius: BorderRadius.circular(
                                      AuraRadius.sm,
                                    ),
                                    border: Border.all(
                                      color: palette.danger.withValues(
                                        alpha: 0.3,
                                      ),
                                    ),
                                  ),
                                  child: Column(
                                    children: [
                                      // Through AuraFailure, not the raw exception (audit F-33); the
                                      // exception itself is only shown to developers.
                                      Text(
                                        _signInFailureText(authState.error, l10n),
                                        style: TextStyle(
                                          color: palette.danger,
                                          fontSize: 12,
                                        ),
                                        textAlign: TextAlign.center,
                                      ),
                                      if (kDebugMode) ...[
                                        if (AuraFailure.from(
                                              authState.error,
                                            ).detail !=
                                            null) ...[
                                          const SizedBox(
                                            height: AuraSpacing.sm,
                                          ),
                                          Text(
                                            AuraFailure.from(
                                              authState.error,
                                            ).detail!,
                                            style: TextStyle(
                                              color: palette.textSecondary,
                                              fontSize: 11,
                                            ),
                                            textAlign: TextAlign.center,
                                          ),
                                        ],
                                        const SizedBox(height: AuraSpacing.sm),
                                        Text(
                                          l10n.loginDeveloperTip,
                                          style: TextStyle(
                                            color: palette.textSecondary,
                                            fontSize: 11,
                                          ),
                                          textAlign: TextAlign.center,
                                        ),
                                      ],
                                    ],
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      ),
                    ].indexed)
                      AuraEntrance(
                        delay: AuraEntrance.stagger(
                          i,
                          step: const Duration(milliseconds: 60),
                        ),
                        offset: 18,
                        child: part,
                      ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Google's brand guidelines require a white pill button with their logo —
/// kept as a one-off rather than forced through [AuraButton]'s variants.
class _GoogleSignInButton extends StatelessWidget {
  final VoidCallback onPressed;
  const _GoogleSignInButton({required this.onPressed});

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: double.infinity,
      child: ElevatedButton.icon(
        onPressed: onPressed,
        // The logo is fetched from a third-party host (Wikimedia). The web build's policy allows
        // no such host (aura_web/nginx/security-headers-app.conf) and a page view should not tell
        // one who visited, so a browser shows the generic icon. Bundling Google's official asset
        // would give the web the brand mark too; it is not in the repository yet.
        icon: kIsWeb
            ? const Icon(Icons.login, color: Colors.black87)
            : Image.network(
                'https://upload.wikimedia.org/wikipedia/commons/thumb/5/53/Google_%22G%22_Logo.svg/512px-Google_%22G%22_Logo.svg.png',
                height: 18,
                width: 18,
                errorBuilder: (context, error, stackTrace) =>
                    const Icon(Icons.login, color: Colors.black87),
              ),
        label: Text(context.l10n.loginGoogle),
        style: ElevatedButton.styleFrom(
          backgroundColor: Colors.white,
          foregroundColor: Colors.black87,
          padding: const EdgeInsets.symmetric(vertical: 16),
          minimumSize: const Size(0, 44),
          // Google's light button carries a 1px grey stroke (their brand guidelines). Without it
          // the white button disappears into the white card in the light theme, and the first
          // sign-in choice reads as a plain line of text instead of a control.
          side: const BorderSide(color: Color(0xFFDADCE0)),
        ),
      ),
    );
  }
}

/// What a failed sign-in says to the user: [AuraFailure]'s words, never the
/// exception's `toString()`.
String _signInFailureText(Object? error, AppLocalizations l10n) {
  if (error is IdentityError) return identityErrorText(error.kind, l10n);
  final failure = AuraFailure.from(error);
  return '${failure.title}. ${failure.message}';
}

/// What the identity provider's refusal says to the user (SaaS P1-B). `cancelled` never reaches
/// here: `AuthNotifier` treats closing the provider's sheet as no sign-in at all.
String identityErrorText(IdentityErrorKind kind, AppLocalizations l10n) => switch (kind) {
      IdentityErrorKind.wrongCredentials => l10n.identityWrongCredentials,
      IdentityErrorKind.emailInUse => l10n.identityEmailInUse,
      IdentityErrorKind.weakPassword => l10n.identityWeakPassword,
      IdentityErrorKind.invalidEmail => l10n.identityInvalidEmail,
      IdentityErrorKind.network => l10n.identityNetwork,
      IdentityErrorKind.accountExistsWithDifferentMethod => l10n.identityDifferentMethod,
      IdentityErrorKind.credentialInUse => l10n.signInMethodInUse,
      IdentityErrorKind.reauthRequired => l10n.identityReauthRequired,
      IdentityErrorKind.wrongCode => l10n.identityWrongCode,
      IdentityErrorKind.popupBlocked => l10n.identityPopupBlocked,
      IdentityErrorKind.notConfigured => l10n.identityNotConfigured,
      IdentityErrorKind.cancelled || IdentityErrorKind.unavailable => l10n.identityUnavailable,
    };

/// "Keep me signed in on this computer" on the desktop sign-in page (default on).
class _KeepSignedInChoice extends ConsumerWidget {
  const _KeepSignedInChoice();

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final l10n = context.l10n;
    final keep = ref.watch(keepSignedInProvider);
    // Its own Material: the card's background would otherwise hide the tile's ink.
    return Material(
      type: MaterialType.transparency,
      child: CheckboxListTile(
      key: const Key('login-keep-signed-in'),
      value: keep,
      onChanged: (value) => ref.read(keepSignedInProvider.notifier).set(value ?? true),
      controlAffinity: ListTileControlAffinity.leading,
      contentPadding: EdgeInsets.zero,
      title: Text(l10n.loginKeepSignedIn),
      subtitle: Text(l10n.loginKeepSignedInHint),
      ),
    );
  }
}

/// Shown instead of the sign-in options while a saved session is resumed, so the sign-in page
/// does not flash past on every launch.
class _ResumingView extends StatelessWidget {
  const _ResumingView({required this.name, required this.email, required this.onUseAnotherAccount});

  final String name;
  final String email;
  final VoidCallback onUseAnotherAccount;

  @override
  Widget build(BuildContext context) {
    final l10n = context.l10n;
    final palette = AuraPalette.of(context);
    return Column(
      key: const Key('login-resuming'),
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          l10n.loginResumingAs(name),
          style: Theme.of(context).textTheme.titleMedium,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: AuraSpacing.xs),
        Text(email, style: Theme.of(context).textTheme.bodySmall, textAlign: TextAlign.center),
        const SizedBox(height: AuraSpacing.lg),
        Center(child: CircularProgressIndicator(color: palette.brand)),
        const SizedBox(height: AuraSpacing.lg),
        AuraButton(
          key: const Key('login-use-another-account'),
          label: l10n.loginUseAnotherAccount,
          expand: true,
          variant: AuraButtonVariant.secondary,
          onPressed: onUseAnotherAccount,
        ),
      ],
    );
  }
}
