import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:go_router/go_router.dart';
import 'core/auth/token_manager.dart';
import 'core/config/backend_url_policy.dart';
import 'core/config/config.dart';
import 'core/config/firebase_startup.dart';
import 'core/config/firebase_web_options.dart';
import 'core/design_system/design_system.dart';
import 'core/locale/app_language.dart';
import 'core/notifications/foreground_alerts.dart';
import 'core/platform/aura_platform.dart';
import 'core/platform/document_language.dart';
import 'core/theme/theme_mode_controller.dart';
import 'core/routing/router.dart';
import 'core/security/encryption_service.dart';
import 'desktop/shell/title_bar.dart' show AppWindowFrame, isIdeLocation;
import 'desktop/state/state_notifiers.dart' show editorNotifierProvider;
import 'desktop/window/window_chrome.dart';
import 'desktop/update/desktop_update_providers.dart' show installPendingUpdateOnQuit;
import 'core/update/presentation/app_update_overlays.dart' show AppUpdateGate;
import 'features/chat/data/chat_opening.dart';
import 'features/sync/signed_in_session.dart';
import 'features/workspaces/presentation/store_purchase.dart';
import 'l10n/l10n.dart';

void main() async {
  WidgetsFlutterBinding.ensureInitialized();
  if (kReleaseMode) {
    silenceDebugLogging();
    BackendUrlPolicy.assertSafeForRelease(AppConfig.backendUrl);
  }
  _warnIfAndroidDebugUsesLoopback();
  await EncryptionService.init();
  
  // Gracefully initialize Firebase for mobile/web, falling back if not configured/supported on
  // the current platform. How it went is kept for the login page, which says up front that
  // sign-in is unavailable rather than letting each button fail (firebase_startup.dart).
  var firebaseStartup = FirebaseStartup.ready;
  try {
    if (kIsWeb) {
      // The web has no google-services.json: its Firebase app is named by --dart-define values
      // (core/config/firebase_web_options.dart). A build given none starts without Firebase, and
      // sign-in then says it is unavailable instead of failing at boot.
      final options = firebaseWebOptions();
      if (options != null) {
        await Firebase.initializeApp(options: options);
      } else {
        firebaseStartup = FirebaseStartup.notConfigured;
      }
    } else {
      await Firebase.initializeApp();
    }
  } catch (e) {
    firebaseStartup = FirebaseStartup.failed;
    debugPrint("Firebase initialization skipped/failed: $e. Running in local/developer mode.");
  }

  // The window is set up before the first frame, which is when the runner shows it. This never
  // throws and cannot hang: if window management fails, the system title bar stays.
  late final ProviderContainer container;
  final windowChrome = await initWindowChrome(
    beforeClose: () async {
      await flushUnsavedBuffers(container);
      // An update the person deferred with "When I quit" installs now, without reopening the app.
      await installPendingUpdateOnQuit(container);
    },
    hideSystemTitleBar: hidesSystemTitleBar(defaultTargetPlatform),
  );
  // The desktop app may go back to a chat it kept (chat_opening.dart); reading it never throws.
  final startChat = isDesktopIde ? await const DesktopChatOpening().load() : null;
  container = ProviderContainer(overrides: [
    if (isDesktopIde) chatToReopenProvider.overrideWithValue(ChatToReopen(startChat)),
    windowChromeProvider.overrideWithValue(windowChrome),
    firebaseStartupProvider.overrideWithValue(firebaseStartup),
  ]);
  // From app start, so a store transaction left unfinished (the app was killed mid-purchase) is
  // finished on the next launch (SaaS P1-F2b). A no-op where there is no store.
  container.read(storePurchaseListenerProvider);

  runApp(
    UncontrolledProviderScope(
      container: container,
      child: const AuraApp(),
    ),
  );
}

/// Writes the editor's pending hot-exit backups, so closing the window loses nothing typed. An
/// editor that was never opened has nothing to write and is not created to find that out.
@visibleForTesting
Future<void> flushUnsavedBuffers(ProviderContainer container) async {
  if (!container.exists(editorNotifierProvider)) return;
  await container.read(editorNotifierProvider.notifier).flushBackups();
}

/// `debugPrint` is not stripped from a release build: it writes to logcat and the iOS device
/// log, which other tools on the device and anyone with a cable can read. The app's ~120 calls
/// include server response bodies (sync, memory, token exchange errors). A store build prints
/// none of them.
@visibleForTesting
void silenceDebugLogging() {
  debugPrint = (String? message, {int? wrapWidth}) {};
}

/// Physical Android treats loopback as the phone, not the PC/VPS.
/// Do not throw — `adb reverse` workflows still use localhost.
void _warnIfAndroidDebugUsesLoopback() {
  if (!kDebugMode) return;
  if (kIsWeb || defaultTargetPlatform != TargetPlatform.android) return;

  final host = Uri.tryParse(AppConfig.backendUrl)?.host.toLowerCase() ?? '';
  const loopback = {'localhost', '127.0.0.1', '::1'};
  if (!loopback.contains(host)) return;

  debugPrint(
    'HARD WARNING: Android debug BACKEND_URL is loopback '
    '(${AppConfig.backendUrl}). On a physical device that is the phone, '
    'not the PC or VPS. Use run_client_device.ps1 or the '
    '"AURA Android device (production)" launch config.',
  );
}

/// The light and dark themes and the product name of this build: the desktop IDE is
/// "AURA AI IDE" in the grey-and-blue Engineer themes; phone and web are "AURA AI" in navy.
({ThemeData light, ThemeData dark, String title}) appThemes({required bool desktopIde}) => desktopIde
    ? (light: AuraThemeV2.engineerLight, dark: AuraThemeV2.engineerDark, title: 'AURA AI IDE')
    : (light: AuraThemeV2.light, dark: AuraThemeV2.dark, title: 'AURA AI');

/// Whether the screen on top is the IDE shell.
bool _ideOnScreen(GoRouter router) =>
    isIdeLocation(router.routerDelegate.currentConfiguration.lastOrNull?.matchedLocation);

class AuraApp extends ConsumerWidget {
  const AuraApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final router = ref.watch(routerProvider);
    // Background sync and the post-sign-in workspace check run for as long as someone is signed
    // in, whatever screen is open (F1): the desktop shell never builds the chat header that used
    // to be the only thing starting the sync engine.
    ref.listen(signedInSessionProvider, (_, _) {});

    final themeMode = ref.watch(themeModeProvider);
    final language = ref.watch(appLanguageProvider);
    final app = appThemes(desktopIde: isDesktopIde);

    return MaterialApp.router(
      title: app.title,
      debugShowCheckedModeBanner: false,
      theme: app.light,
      darkTheme: app.dark,
      themeMode: themeMode,
      routerConfig: router,
      // English and Egyptian Arabic (docs/plans/arabic-language_plan.md). `locale` is the
      // user's choice from Settings -> Appearance; null follows the device, resolved against
      // `supportedLocales` (so an ar-EG phone gets `ar`, which formats with Western digits).
      locale: language.locale,
      localizationsDelegates: const [
        AppLocalizations.delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      supportedLocales: AppLocalizations.supportedLocales,
      // C1: a device-attestation 403 during token exchange previously only
      // hit debugPrint, indistinguishable from a transient network failure
      // even though it won't self-resolve on retry. Persistent, dismissible,
      // and never blocking — everything not requiring a backend session
      // should stay usable.
      builder: (context, child) {
        if (child == null) return const SizedBox.shrink();
        // Every DateFormat/NumberFormat that names no locale follows the language on screen.
        final languageCode = Localizations.localeOf(context).languageCode;
        Intl.defaultLocale = languageCode;
        setDocumentLanguage(languageCode);
        setCurrentL10n(AppLocalizations.of(context));
        final failure = ref.watch(authExchangeFailureProvider);
        // The server's minimum build and the phone's update sheet sit above every screen.
        final gated = AppUpdateGate(child: ForegroundAlerts(child: child));
        final content = failure != AuthExchangeFailure.deviceAttestationRejected
            ? gated
            : Column(
                children: [
                  MaterialBanner(
                    content: Text(context.l10n.deviceUnverifiedBanner),
                    actions: [
                      TextButton(
                        onPressed: () => ref
                            .read(authExchangeFailureProvider.notifier)
                            .set(AuthExchangeFailure.none),
                        child: Text(context.l10n.commonDismiss),
                      ),
                    ],
                  ),
                  Expanded(child: gated),
                ],
              );
        if (!isDesktopIde) return content;
        // Above the router, so a hidden system title bar never leaves a screen (sign-in included)
        // without window buttons; the IDE's own title bar has them, so that screen gets no second
        // bar.
        return ListenableBuilder(
          listenable: router.routerDelegate,
          builder: (context, _) => AppWindowFrame(ideOnScreen: _ideOnScreen(router), child: content),
        );
      },
    );
  }
}
