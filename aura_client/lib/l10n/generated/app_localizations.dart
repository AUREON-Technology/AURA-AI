import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_ar.dart';
import 'app_localizations_en.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'generated/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
    : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations? of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations);
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
        delegate,
        GlobalMaterialLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
      ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('ar'),
    Locale('en'),
  ];

  /// Menu item: move a chat out of the list into Archived
  ///
  /// In en, this message translates to:
  /// **'Archive'**
  String get chatArchive;

  /// Menu item: bring an archived chat back to the list
  ///
  /// In en, this message translates to:
  /// **'Unarchive'**
  String get chatUnarchive;

  /// Snackbar after archiving a chat (with Undo)
  ///
  /// In en, this message translates to:
  /// **'Chat archived'**
  String get chatConversationArchived;

  /// Header of the collapsible archived section of the chat list, with how many chats it holds
  ///
  /// In en, this message translates to:
  /// **'ARCHIVED ({count})'**
  String chatArchivedHeader(int count);

  /// Tooltip of the menu on each chat in the list (rename, pin, delete)
  ///
  /// In en, this message translates to:
  /// **'Chat actions'**
  String get chatConversationActions;

  /// Menu item: rename a chat
  ///
  /// In en, this message translates to:
  /// **'Rename'**
  String get chatRename;

  /// Menu item: pin a chat to the top of the list
  ///
  /// In en, this message translates to:
  /// **'Pin'**
  String get chatPin;

  /// Menu item: unpin a chat
  ///
  /// In en, this message translates to:
  /// **'Unpin'**
  String get chatUnpin;

  /// Header of the pinned chats in the list
  ///
  /// In en, this message translates to:
  /// **'PINNED'**
  String get chatPinnedHeader;

  /// Title of the rename-chat dialog
  ///
  /// In en, this message translates to:
  /// **'Rename chat'**
  String get chatRenameTitle;

  /// Helper under the rename field
  ///
  /// In en, this message translates to:
  /// **'Leave empty to name it after its first message'**
  String get chatRenameHint;

  /// Placeholder of the search field above the chat list
  ///
  /// In en, this message translates to:
  /// **'Search chats'**
  String get chatSearchConversations;

  /// Shown in the chat list when the search matches no conversation
  ///
  /// In en, this message translates to:
  /// **'No chats match your search'**
  String get chatNoConversationMatches;

  /// Tooltip of the composer button that turns knowledge, memory and tools on or off
  ///
  /// In en, this message translates to:
  /// **'Knowledge, memory and tools'**
  String get chatSourcesAndTools;

  /// Tooltip of the button that asks again for the newest answer
  ///
  /// In en, this message translates to:
  /// **'Retry this answer'**
  String get chatRetryAnswer;

  /// C1 (F2): body of a failed or empty reply that is not the conversation's latest turn, shown instead of a Retry button
  ///
  /// In en, this message translates to:
  /// **'Later messages followed this one, so it can\'t be retried here. Send it again if you still need an answer.'**
  String get chatRetryOnlyLatestTurn;

  /// C1 (F25): tooltip of the attach-image button while the server's image support could not be checked
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t check whether images can be attached. Tap to try again.'**
  String get chatImageCapabilityCheckFailed;

  /// C1 (F22): a memory was saved locally and queued because the server could not be reached
  ///
  /// In en, this message translates to:
  /// **'Saved on this device. AURA will remember it once it can reach the server.'**
  String get memorySaveQueued;

  /// C1 (F22): the server refused a saved memory (a 4xx), so it will not be retried
  ///
  /// In en, this message translates to:
  /// **'The server didn\'t accept this memory: {fact}'**
  String memorySaveRefused(String fact);

  /// C1 (INT-113): added to the share confirmation when the chat is too long for the server's limits: how many older messages will not be shared
  ///
  /// In en, this message translates to:
  /// **'Only the latest {count} messages fit in a shared chat, so the {omitted} older ones won\'t be included.'**
  String shareTruncatedOlder(int count, int omitted);

  /// Today screen header, shown before noon
  ///
  /// In en, this message translates to:
  /// **'Good morning'**
  String get greetingMorning;

  /// Today screen header, shown 12pm-6pm
  ///
  /// In en, this message translates to:
  /// **'Good afternoon'**
  String get greetingAfternoon;

  /// Today screen header, shown after 6pm
  ///
  /// In en, this message translates to:
  /// **'Good evening'**
  String get greetingEvening;

  /// Placeholder text in the Today screen's AI capture bar
  ///
  /// In en, this message translates to:
  /// **'Ask AURA anything, or capture a task…'**
  String get captureBarHint;

  /// Section header for the unified tasks+events list
  ///
  /// In en, this message translates to:
  /// **'Due today'**
  String get dueToday;

  /// Link to see the full task list
  ///
  /// In en, this message translates to:
  /// **'View all'**
  String get viewAll;

  /// Empty state title for the due-today list
  ///
  /// In en, this message translates to:
  /// **'Nothing due today'**
  String get nothingDueToday;

  /// Empty state subtitle for the due-today list
  ///
  /// In en, this message translates to:
  /// **'You\'re all caught up.'**
  String get allCaughtUp;

  /// Error state for the due-today list
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load today\'s items'**
  String get couldNotLoadDueToday;

  /// Stat tile label
  ///
  /// In en, this message translates to:
  /// **'Active tasks'**
  String get activeTasks;

  /// Stat tile label
  ///
  /// In en, this message translates to:
  /// **'Water today'**
  String get waterToday;

  /// Stat tile label
  ///
  /// In en, this message translates to:
  /// **'Spent this period'**
  String get spentThisPeriod;

  /// Section header for the system status card
  ///
  /// In en, this message translates to:
  /// **'AI system status'**
  String get aiSystemStatus;

  /// Status row label for backend reachability
  ///
  /// In en, this message translates to:
  /// **'AURA AI service'**
  String get serverInference;

  /// Status value when the AI service is reachable
  ///
  /// In en, this message translates to:
  /// **'Ready'**
  String get statusReady;

  /// Status value when the on-device model failed to load
  ///
  /// In en, this message translates to:
  /// **'Unavailable'**
  String get statusUnavailable;

  /// Status row label
  ///
  /// In en, this message translates to:
  /// **'Local data'**
  String get localData;

  /// Status row value describing local storage encryption
  ///
  /// In en, this message translates to:
  /// **'Encrypted (AES-256-GCM)'**
  String get encryptedAesGcm;

  /// Icon button tooltip for the You destination
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get settingsTooltip;

  /// Bottom navigation label
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get navToday;

  /// Bottom navigation label
  ///
  /// In en, this message translates to:
  /// **'Copilot'**
  String get navCopilot;

  /// Bottom navigation label
  ///
  /// In en, this message translates to:
  /// **'Life Hub'**
  String get navLifeHub;

  /// Bottom navigation label
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get navYou;

  /// Life Hub screen title
  ///
  /// In en, this message translates to:
  /// **'Life Hub'**
  String get lifeHubTitle;

  /// You screen title
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get youTitle;

  /// Knowledge library title
  ///
  /// In en, this message translates to:
  /// **'Knowledge'**
  String get knowledgeTitle;

  /// Memory screen title
  ///
  /// In en, this message translates to:
  /// **'Memory'**
  String get memoryTitle;

  /// Feedback screen title
  ///
  /// In en, this message translates to:
  /// **'Feedback'**
  String get feedbackTitle;

  /// Appearance screen title
  ///
  /// In en, this message translates to:
  /// **'Appearance'**
  String get appearanceTitle;

  /// Engine status screen title
  ///
  /// In en, this message translates to:
  /// **'Engine status'**
  String get engineStatusTitle;

  /// Onboarding next button
  ///
  /// In en, this message translates to:
  /// **'Next'**
  String get onboardingNext;

  /// Onboarding page 1 title
  ///
  /// In en, this message translates to:
  /// **'AURA is your copilot'**
  String get onboardingCopilotTitle;

  /// Onboarding page 1 body
  ///
  /// In en, this message translates to:
  /// **'Talk to it. It remembers, searches your documents, and proposes actions — you confirm the writes.'**
  String get onboardingCopilotBody;

  /// Onboarding page 2 title: where requests are processed. Must not claim that everything stays with AURA: Engineer turns go to Anthropic after consent (D-02, D-03)
  ///
  /// In en, this message translates to:
  /// **'Where your requests are processed'**
  String get onboardingPrivacyTitle;

  /// Onboarding page 2 body. Must match the privacy policy (aura_web/site/us, #privacy), which names the companies; name none here except Anthropic for the Engineer, whose turns go to Claude only after the user's in-app consent (ADR-033 amendment, D-02/D-03)
  ///
  /// In en, this message translates to:
  /// **'Nothing is processed on this device. AURA works with more than one AI model, and other companies run them. To answer you, AURA sends them your message and what the answer needs, which can include your documents, memories and files. Once you agree in the app, the Engineer sends what it reads and runs to Claude, by Anthropic. The Privacy Policy says who receives what.'**
  String get onboardingPrivacyBody;

  /// Onboarding page 3 title: the side menu holds the chats, the places and the settings
  ///
  /// In en, this message translates to:
  /// **'Everything in one menu'**
  String get onboardingTourTitle;

  /// Onboarding page 3 body
  ///
  /// In en, this message translates to:
  /// **'The menu holds your chats, with a search on top, and Code, Tasks and Library. The bell shows what needs you. Tap your name for your account and settings.'**
  String get onboardingTourBody;

  /// Onboarding button that skips the remaining intro pages
  ///
  /// In en, this message translates to:
  /// **'Skip'**
  String get onboardingSkip;

  /// Onboarding finish button
  ///
  /// In en, this message translates to:
  /// **'Get started'**
  String get onboardingGetStarted;

  /// Bell icon tooltip when there are no unread items
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get notificationsTooltip;

  /// Bell icon tooltip/semantic label when there are unread items
  ///
  /// In en, this message translates to:
  /// **'{count} unread notifications'**
  String unreadNotifications(int count);

  /// You screen section label
  ///
  /// In en, this message translates to:
  /// **'Account'**
  String get settingsSectionAccount;

  /// You screen section label
  ///
  /// In en, this message translates to:
  /// **'Desktop'**
  String get settingsSectionDesktop;

  /// You screen section label
  ///
  /// In en, this message translates to:
  /// **'Your AURA'**
  String get settingsSectionYourAura;

  /// You screen section label: the Engineer agent's history and its GitHub connection
  ///
  /// In en, this message translates to:
  /// **'Engineer'**
  String get settingsSectionEngineer;

  /// You screen section label: AI engine status and on-device usage
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get settingsSectionSystem;

  /// You screen section label
  ///
  /// In en, this message translates to:
  /// **'About'**
  String get settingsSectionAbout;

  /// You screen row title
  ///
  /// In en, this message translates to:
  /// **'Profile'**
  String get settingsProfileTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Signed-in account and security'**
  String get settingsProfileSubtitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'System, light, or dark'**
  String get settingsAppearanceSubtitle;

  /// Server environment screen title and You row title
  ///
  /// In en, this message translates to:
  /// **'Server environment'**
  String get serverEnvironmentTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Production or development backend'**
  String get settingsServerEnvironmentSubtitle;

  /// You screen row subtitle for the desktop devices page
  ///
  /// In en, this message translates to:
  /// **'Desktop sign-ins and paired Engineer daemons'**
  String get settingsDevicesSubtitle;

  /// Desktop devices screen title and You row title
  ///
  /// In en, this message translates to:
  /// **'Desktop devices'**
  String get devicesTitle;

  /// Desktop devices screen introduction
  ///
  /// In en, this message translates to:
  /// **'Every desktop app signed in to your account and every paired Engineer daemon. Revoke one to sign it out at once.'**
  String get devicesIntro;

  /// Desktop devices empty state title
  ///
  /// In en, this message translates to:
  /// **'No desktop devices'**
  String get devicesEmpty;

  /// Desktop devices empty state message
  ///
  /// In en, this message translates to:
  /// **'Sign in on the desktop app or pair an Engineer daemon and it will appear here.'**
  String get devicesEmptyMessage;

  /// Desktop devices load error title
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load your devices'**
  String get devicesLoadFailed;

  /// Desktop devices retry button
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get devicesRetry;

  /// Fallback device title when the device reported no name
  ///
  /// In en, this message translates to:
  /// **'Unnamed device'**
  String get devicesUnnamed;

  /// Device kind label
  ///
  /// In en, this message translates to:
  /// **'Desktop app'**
  String get devicesKindApp;

  /// Device kind label
  ///
  /// In en, this message translates to:
  /// **'Engineer daemon'**
  String get devicesKindDaemon;

  /// Device kind label for a device registered before kinds were recorded
  ///
  /// In en, this message translates to:
  /// **'Device'**
  String get devicesKindUnknown;

  /// When the device was signed in or paired
  ///
  /// In en, this message translates to:
  /// **'since {date}'**
  String devicesPairedOn(String date);

  /// Marks the device the current session belongs to
  ///
  /// In en, this message translates to:
  /// **'this device'**
  String get devicesThisDevice;

  /// Revoke device button
  ///
  /// In en, this message translates to:
  /// **'Revoke'**
  String get devicesRevoke;

  /// Cancel button in the revoke confirmation
  ///
  /// In en, this message translates to:
  /// **'Keep'**
  String get devicesKeep;

  /// Revoke confirmation dialog title
  ///
  /// In en, this message translates to:
  /// **'Revoke this device?'**
  String get devicesRevokeConfirmTitle;

  /// Revoke confirmation dialog message
  ///
  /// In en, this message translates to:
  /// **'{name} will be signed out immediately and will have to sign in or pair again.'**
  String devicesRevokeConfirmMessage(String name);

  /// Snackbar after a successful revoke
  ///
  /// In en, this message translates to:
  /// **'Device revoked.'**
  String get devicesRevoked;

  /// Snackbar after a failed revoke
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t revoke that device. Try again.'**
  String get devicesRevokeFailed;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Documents Copilot can search'**
  String get settingsKnowledgeSubtitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Typed facts AURA remembers'**
  String get settingsMemorySubtitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Corrections you’ve sent'**
  String get settingsFeedbackSubtitle;

  /// You screen row title
  ///
  /// In en, this message translates to:
  /// **'Engineer'**
  String get settingsEngineerTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Workspaces, PRs, and sandbox runs'**
  String get settingsEngineerSubtitle;

  /// You screen row title
  ///
  /// In en, this message translates to:
  /// **'GitHub Connection'**
  String get settingsGithubTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Connect your own GitHub account'**
  String get settingsGithubSubtitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Whether AURA’s server is reachable'**
  String get settingsEngineStatusSubtitle;

  /// You screen row title
  ///
  /// In en, this message translates to:
  /// **'Automations'**
  String get settingsAutomationsTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Gmail, GitHub, and Drive helpers'**
  String get settingsAutomationsSubtitle;

  /// You screen row title
  ///
  /// In en, this message translates to:
  /// **'Usage on this device'**
  String get settingsUsageTitle;

  /// You screen row subtitle
  ///
  /// In en, this message translates to:
  /// **'Local latency and request counts'**
  String get settingsUsageSubtitle;

  /// Desktop IDE toggle title
  ///
  /// In en, this message translates to:
  /// **'Desktop IDE'**
  String get settingsDesktopIdeTitle;

  /// Desktop IDE toggle subtitle when on
  ///
  /// In en, this message translates to:
  /// **'AURA opens the IDE shell on this machine'**
  String get settingsDesktopIdeOn;

  /// Desktop IDE toggle subtitle when off
  ///
  /// In en, this message translates to:
  /// **'AURA opens the regular Home screen on this machine'**
  String get settingsDesktopIdeOff;

  /// About card title
  ///
  /// In en, this message translates to:
  /// **'Where AURA runs'**
  String get settingsAboutTitle;

  /// About card body ("Where AURA runs"). Same routing facts as onboardingPrivacyBody: Engineer turns go to Anthropic only after consent
  ///
  /// In en, this message translates to:
  /// **'Requests are handled by AURA’s servers, never on this device. AURA works with more than one AI model, and other companies run them. They receive what an answer needs: your message and, when the answer uses them, your documents, memories, files and tool results. Once you agree in the app, the Engineer sends what it reads and runs to Claude, by Anthropic. The Privacy Policy says who receives what.'**
  String get settingsAboutBody;

  /// Theme mode option
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get themeSystem;

  /// Theme mode option
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get themeLight;

  /// Theme mode option
  ///
  /// In en, this message translates to:
  /// **'Dark'**
  String get themeDark;

  /// Theme mode option subtitle
  ///
  /// In en, this message translates to:
  /// **'Match the device setting'**
  String get themeSystemSubtitle;

  /// Theme mode option subtitle
  ///
  /// In en, this message translates to:
  /// **'Always light'**
  String get themeLightSubtitle;

  /// Theme mode option subtitle
  ///
  /// In en, this message translates to:
  /// **'Always dark'**
  String get themeDarkSubtitle;

  /// Snackbar after switching backend environment
  ///
  /// In en, this message translates to:
  /// **'Sign in again to continue.'**
  String get serverSwitchedSignInAgain;

  /// Server environment card title
  ///
  /// In en, this message translates to:
  /// **'Current server'**
  String get serverCurrent;

  /// Backend reachability status
  ///
  /// In en, this message translates to:
  /// **'Reachable'**
  String get serverReachable;

  /// Backend reachability status
  ///
  /// In en, this message translates to:
  /// **'Unreachable'**
  String get serverUnreachable;

  /// Backend reachability status while probing
  ///
  /// In en, this message translates to:
  /// **'Checking…'**
  String get serverChecking;

  /// Backend reachability probe failed
  ///
  /// In en, this message translates to:
  /// **'Could not check reachability'**
  String get serverReachabilityError;

  /// Settings row that permanently deletes the user's account.
  ///
  /// In en, this message translates to:
  /// **'Delete account'**
  String get deleteAccountTitle;

  /// Subtitle of the Delete account settings row.
  ///
  /// In en, this message translates to:
  /// **'Permanently erase your account and its data'**
  String get deleteAccountSubtitle;

  /// Title of the account deletion confirmation.
  ///
  /// In en, this message translates to:
  /// **'Delete your account?'**
  String get deleteAccountConfirmTitle;

  /// Body of the account deletion confirmation.
  ///
  /// In en, this message translates to:
  /// **'This permanently erases your AURA account from the server: memories, documents, tasks and other synced records, conversations, and every signed-in device. It cannot be undone. AURA then signs you out and clears its data from this device. To leave without deleting anything, sign out instead.'**
  String get deleteAccountConfirmBody;

  /// Destructive confirm button of the account deletion confirmation.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get deleteAccountConfirm;

  /// Shown after the server confirms the account was erased.
  ///
  /// In en, this message translates to:
  /// **'Your account has been deleted.'**
  String get deleteAccountDone;

  /// Shown when the server revoked sessions but reported a store it could not erase.
  ///
  /// In en, this message translates to:
  /// **'Your sessions were ended, but part of your account could not be erased yet. Sign in and choose Delete account again to finish.'**
  String get deleteAccountPartial;

  /// Prefix of the error shown when the delete request failed; followed by the reason.
  ///
  /// In en, this message translates to:
  /// **'Your account was not deleted.'**
  String get deleteAccountFailed;

  /// Title of the confirmation shown before switching backend server while signed in.
  ///
  /// In en, this message translates to:
  /// **'Switch server?'**
  String get serverSwitchConfirmTitle;

  /// Body of the server-switch confirmation.
  ///
  /// In en, this message translates to:
  /// **'Your account and data live on the server you are leaving. AURA uploads unsynced changes there first when it can, signs you out, and clears its data from this device. Sign in again on the new server.'**
  String get serverSwitchConfirmBody;

  /// Confirm button of the server-switch confirmation.
  ///
  /// In en, this message translates to:
  /// **'Switch'**
  String get serverSwitchConfirm;

  /// Footnote on the server environment screen
  ///
  /// In en, this message translates to:
  /// **'Switching servers clears your session on this device. Sign in again after changing environments.'**
  String get serverSwitchExplainer;

  /// Product name shown on the sign-in screen
  ///
  /// In en, this message translates to:
  /// **'AURA AI'**
  String get appName;

  /// Product name shown on the sign-in screen of the desktop IDE (Windows, Linux)
  ///
  /// In en, this message translates to:
  /// **'AURA AI IDE'**
  String get appNameIde;

  /// Generic cancel action
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancel;

  /// Sign-out action
  ///
  /// In en, this message translates to:
  /// **'Sign out'**
  String get signOut;

  /// Sign-out confirmation dialog title
  ///
  /// In en, this message translates to:
  /// **'Sign out?'**
  String get signOutConfirmTitle;

  /// Sign-out confirmation dialog body
  ///
  /// In en, this message translates to:
  /// **'AURA uploads unsynced changes first when it can reach the server, then clears its data from this device. Changes it cannot upload are lost.'**
  String get signOutConfirmBody;

  /// OS biometric prompt reason
  ///
  /// In en, this message translates to:
  /// **'Confirm it\'s you to open AURA'**
  String get loginBiometricReason;

  /// Sign-in screen tagline
  ///
  /// In en, this message translates to:
  /// **'Personal AI Operating System'**
  String get loginTagline;

  /// Sign-in card title
  ///
  /// In en, this message translates to:
  /// **'Welcome back'**
  String get loginWelcomeBack;

  /// Sign-in card subtitle
  ///
  /// In en, this message translates to:
  /// **'Sign in to sync your schedules, studies, workspace, and agents.'**
  String get loginSubtitle;

  /// Banner shown after the session expired
  ///
  /// In en, this message translates to:
  /// **'Your session expired. Sign in again to pick up where you left off — everything on this device is still here.'**
  String get loginSessionExpired;

  /// Banner shown after the desktop session ended because the plan no longer includes the desktop Engineer (WP11)
  ///
  /// In en, this message translates to:
  /// **'You\'ve been signed out: your plan no longer includes the Engineer on your computer. Upgrade to Pro or Team, then sign in again — everything on this device is still here.'**
  String get loginSessionEndedPlanRequired;

  /// Banner on the login page after a sign-out whose local data wipe failed
  ///
  /// In en, this message translates to:
  /// **'You\'re signed out, but this device could not erase its saved data. It will be removed the next time you sign in.'**
  String get loginSignOutWipeFailed;

  /// Native Google sign-in button
  ///
  /// In en, this message translates to:
  /// **'Sign in with Google'**
  String get loginGoogle;

  /// Browser-based Google sign-in button (desktop)
  ///
  /// In en, this message translates to:
  /// **'Sign in with Google (browser)'**
  String get loginGoogleBrowser;

  /// Biometric unlock button
  ///
  /// In en, this message translates to:
  /// **'Unlock AURA'**
  String get loginUnlockBiometrics;

  /// Debug-only toggle to show the developer sign-in panel
  ///
  /// In en, this message translates to:
  /// **'Developer / offline access'**
  String get loginShowDeveloperPanel;

  /// Debug-only toggle to hide the developer sign-in panel
  ///
  /// In en, this message translates to:
  /// **'Hide developer panel'**
  String get loginHideDeveloperPanel;

  /// Debug-only developer sign-in field label
  ///
  /// In en, this message translates to:
  /// **'Developer name'**
  String get loginDeveloperName;

  /// Debug-only developer sign-in field hint
  ///
  /// In en, this message translates to:
  /// **'Enter name'**
  String get loginDeveloperNameHint;

  /// Debug-only developer sign-in field label
  ///
  /// In en, this message translates to:
  /// **'Developer email'**
  String get loginDeveloperEmail;

  /// Debug-only developer sign-in field hint
  ///
  /// In en, this message translates to:
  /// **'Enter email'**
  String get loginDeveloperEmailHint;

  /// Debug-only developer sign-in button
  ///
  /// In en, this message translates to:
  /// **'Access developer environment'**
  String get loginDeveloperAccess;

  /// Profile screen title
  ///
  /// In en, this message translates to:
  /// **'Profile and security'**
  String get profileTitle;

  /// Profile screen when no user is signed in
  ///
  /// In en, this message translates to:
  /// **'Not signed in'**
  String get profileNotSignedIn;

  /// Generic add action
  ///
  /// In en, this message translates to:
  /// **'Add'**
  String get add;

  /// Generic close action / tooltip
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get close;

  /// Generic retry action
  ///
  /// In en, this message translates to:
  /// **'Retry'**
  String get retry;

  /// Overflow menu button tooltip
  ///
  /// In en, this message translates to:
  /// **'More'**
  String get moreOptions;

  /// Chat: loads older messages
  ///
  /// In en, this message translates to:
  /// **'Load earlier messages'**
  String get chatLoadEarlier;

  /// Composer chip: use knowledge retrieval
  ///
  /// In en, this message translates to:
  /// **'Knowledge'**
  String get chatToggleKnowledge;

  /// Composer chip: use memory
  ///
  /// In en, this message translates to:
  /// **'Memory'**
  String get chatToggleMemory;

  /// Composer chip: allow tools
  ///
  /// In en, this message translates to:
  /// **'Tools'**
  String get chatToggleTools;

  /// Composer hint while a reply is pending
  ///
  /// In en, this message translates to:
  /// **'Waiting for {persona}...'**
  String chatComposerWaiting(String persona);

  /// Composer hint on narrow screens
  ///
  /// In en, this message translates to:
  /// **'Ask {persona}...'**
  String chatComposerHintShort(String persona);

  /// Composer hint on wide screens
  ///
  /// In en, this message translates to:
  /// **'Ask {persona} anything...'**
  String chatComposerHint(String persona);

  /// Composer Stop button tooltip/label
  ///
  /// In en, this message translates to:
  /// **'Stop generating'**
  String get chatStopGenerating;

  /// Composer Send button tooltip/label
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get chatSend;

  /// Chat header: opens live voice
  ///
  /// In en, this message translates to:
  /// **'Live voice'**
  String get chatLiveVoice;

  /// Attach image button tooltip when full
  ///
  /// In en, this message translates to:
  /// **'Image limit reached'**
  String get chatImageLimitReached;

  /// Attach image button tooltip
  ///
  /// In en, this message translates to:
  /// **'Attach image'**
  String get chatAttachImage;

  /// Screen-reader label of a pending image
  ///
  /// In en, this message translates to:
  /// **'Attached image {index} of {count}: {name}'**
  String chatAttachedImageLabel(int index, int count, String name);

  /// Tooltip of the remove-image button
  ///
  /// In en, this message translates to:
  /// **'Remove image {index}'**
  String chatRemoveImage(int index);

  /// Screen-reader label of a sent image
  ///
  /// In en, this message translates to:
  /// **'Sent image {index} of {count}: {name}. Open preview'**
  String chatSentImageLabel(int index, int count, String name);

  /// Image preview close tooltip
  ///
  /// In en, this message translates to:
  /// **'Close preview'**
  String get chatClosePreview;

  /// Chat sidebar: start a new session
  ///
  /// In en, this message translates to:
  /// **'New Session'**
  String get chatNewSession;

  /// Chat sidebar section header
  ///
  /// In en, this message translates to:
  /// **'CHAT SESSIONS'**
  String get chatSessionsHeader;

  /// Name of the default chat session
  ///
  /// In en, this message translates to:
  /// **'Default Workspace'**
  String get chatDefaultSession;

  /// Name of a non-default chat session
  ///
  /// In en, this message translates to:
  /// **'Session {id}'**
  String chatSessionLabel(String id);

  /// Delete conversation tooltip
  ///
  /// In en, this message translates to:
  /// **'Delete conversation'**
  String get chatDeleteConversation;

  /// Snackbar after deleting a conversation
  ///
  /// In en, this message translates to:
  /// **'Conversation deleted'**
  String get chatConversationDeleted;

  /// Empty-answer card title
  ///
  /// In en, this message translates to:
  /// **'No reply this turn'**
  String get chatNoReplyTitle;

  /// Empty-answer card body
  ///
  /// In en, this message translates to:
  /// **'AURA finished without an answer. Retry to send your last message again.'**
  String get chatNoReplyBody;

  /// Empty chat title
  ///
  /// In en, this message translates to:
  /// **'What can I help with?'**
  String get chatEmptyTitle;

  /// Feedback sheet title and rate button tooltip
  ///
  /// In en, this message translates to:
  /// **'Rate this answer'**
  String get chatRateAnswer;

  /// Star rating button tooltip
  ///
  /// In en, this message translates to:
  /// **'{value} of {max}'**
  String chatRatingStar(int value, int max);

  /// Feedback sheet correction field label
  ///
  /// In en, this message translates to:
  /// **'Optional correction'**
  String get chatFeedbackCorrection;

  /// Feedback sheet submit button
  ///
  /// In en, this message translates to:
  /// **'Send feedback'**
  String get chatFeedbackSend;

  /// Snackbar after sending feedback
  ///
  /// In en, this message translates to:
  /// **'Thanks — feedback sent.'**
  String get chatFeedbackSent;

  /// Memory bank dialog title
  ///
  /// In en, this message translates to:
  /// **'User Memory Bank'**
  String get memoryBankTitle;

  /// Memory bank dialog explainer
  ///
  /// In en, this message translates to:
  /// **'These are facts and preferences AURA has learned about you. They are injected as system prompts to personalize reasoning.'**
  String get memoryBankExplainer;

  /// Memory bank add field hint
  ///
  /// In en, this message translates to:
  /// **'Add a custom fact manually...'**
  String get memoryBankAddHint;

  /// Memory bank empty state
  ///
  /// In en, this message translates to:
  /// **'No memories stored yet. AURA extracts them automatically from conversations, or you can add one above.'**
  String get memoryBankEmpty;

  /// Memory bank delete button tooltip
  ///
  /// In en, this message translates to:
  /// **'Delete memory'**
  String get memoryBankDelete;

  /// Connection error card title
  ///
  /// In en, this message translates to:
  /// **'Cloud AI is currently unavailable'**
  String get chatCloudUnavailableTitle;

  /// Connection error card body
  ///
  /// In en, this message translates to:
  /// **'AURA could not connect to the cloud assistant. You can retry or report this issue.'**
  String get chatCloudUnavailableBody;

  /// Chat card title: every AI provider that could answer is at its request limit
  ///
  /// In en, this message translates to:
  /// **'AURA is at its limit for now'**
  String get chatLimitTitle;

  /// Chat limit card, while waiting; time is like 3:19 AM
  ///
  /// In en, this message translates to:
  /// **'Too many requests reached the AI service. Your message is saved, and you can try again at {time}.'**
  String chatLimitBody(String time);

  /// Chat limit card, while waiting past today; day is like Dec 25, time like 2:00 AM
  ///
  /// In en, this message translates to:
  /// **'Too many requests reached the AI service. Your message is saved, and you can try again on {day} at {time}.'**
  String chatLimitBodyOn(String day, String time);

  /// Chat limit card, once the wait is over
  ///
  /// In en, this message translates to:
  /// **'Too many requests reached the AI service. Your message is saved, and you can try again now.'**
  String get chatLimitBodyReady;

  /// Chat limit card button, disabled until then
  ///
  /// In en, this message translates to:
  /// **'Try again at {time}'**
  String chatLimitTryAgainAt(String time);

  /// Chat: shown while the last-resort model AURA runs itself prepares its answer
  ///
  /// In en, this message translates to:
  /// **'AURA\'s small backup model is answering. It can take a minute or two, and it can\'t look things up online.'**
  String get chatSmallBackupAnswering;

  /// Connection error card report button
  ///
  /// In en, this message translates to:
  /// **'Report Issue'**
  String get chatReportIssue;

  /// Pending actions card title
  ///
  /// In en, this message translates to:
  /// **'AURA Proposes Actions'**
  String get pendingActionsTitle;

  /// Pending actions reject button
  ///
  /// In en, this message translates to:
  /// **'Reject'**
  String get pendingActionsReject;

  /// Pending actions approve button
  ///
  /// In en, this message translates to:
  /// **'Approve Actions'**
  String get pendingActionsApprove;

  /// Snackbar when every proposed action ran
  ///
  /// In en, this message translates to:
  /// **'Proposed actions successfully executed!'**
  String get pendingActionsAllSucceeded;

  /// Snackbar when every proposed action failed
  ///
  /// In en, this message translates to:
  /// **'All actions failed: {labels}'**
  String pendingActionsAllFailed(String labels);

  /// Snackbar when some proposed actions failed
  ///
  /// In en, this message translates to:
  /// **'{count} action(s) failed: {labels}'**
  String pendingActionsSomeFailed(int count, String labels);

  /// Voice note error
  ///
  /// In en, this message translates to:
  /// **'Microphone permission is needed to record a voice note.'**
  String get voiceMicPermission;

  /// Voice note error
  ///
  /// In en, this message translates to:
  /// **'Voice recording is not available on this device.'**
  String get voiceRecordingUnavailable;

  /// Voice note error
  ///
  /// In en, this message translates to:
  /// **'Could not transcribe that voice note.'**
  String get voiceTranscribeFailed;

  /// Voice note error
  ///
  /// In en, this message translates to:
  /// **'Could not read that recording.'**
  String get voiceReadFailed;

  /// Voice note button tooltip while recording
  ///
  /// In en, this message translates to:
  /// **'Stop recording'**
  String get voiceStopRecording;

  /// Voice note button tooltip
  ///
  /// In en, this message translates to:
  /// **'Record a voice note'**
  String get voiceRecordNote;

  /// Reply playback button tooltip while playing
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get voiceStopPlayback;

  /// Reply playback button tooltip
  ///
  /// In en, this message translates to:
  /// **'Listen to this reply'**
  String get voiceListen;

  /// Persona picker: Engineer history button tooltip
  ///
  /// In en, this message translates to:
  /// **'Engineer Task History'**
  String get engineerTaskHistory;

  /// Sandbox diff view when the diff is empty
  ///
  /// In en, this message translates to:
  /// **'(no changes)'**
  String get sandboxNoChanges;

  /// Screen-reader prefix of an error state view
  ///
  /// In en, this message translates to:
  /// **'Error'**
  String get stateToneError;

  /// Screen-reader prefix of a warning state view
  ///
  /// In en, this message translates to:
  /// **'Warning'**
  String get stateToneWarning;

  /// Screen-reader prefix of an offline state view
  ///
  /// In en, this message translates to:
  /// **'Offline'**
  String get stateToneOffline;

  /// Command palette barrier label
  ///
  /// In en, this message translates to:
  /// **'Command palette'**
  String get commandPaletteLabel;

  /// Command palette search hint
  ///
  /// In en, this message translates to:
  /// **'Type a command...'**
  String get commandPaletteHint;

  /// Command palette empty result title
  ///
  /// In en, this message translates to:
  /// **'No matching commands'**
  String get commandPaletteNoMatchesTitle;

  /// Command palette empty result body
  ///
  /// In en, this message translates to:
  /// **'Nothing here matches \"{query}\". Try a shorter word, or clear the search to see everything.'**
  String commandPaletteNoMatchesBody(String query);

  /// Command palette clear-search action
  ///
  /// In en, this message translates to:
  /// **'Clear search'**
  String get commandPaletteClearSearch;

  /// Generic refresh tooltip
  ///
  /// In en, this message translates to:
  /// **'Refresh'**
  String get refresh;

  /// Tooltip of a date-picker button
  ///
  /// In en, this message translates to:
  /// **'Change date'**
  String get changeDate;

  /// Tooltip of the button that removes a task due date
  ///
  /// In en, this message translates to:
  /// **'Clear due date'**
  String get clearDueDate;

  /// Task completion toggle tooltip
  ///
  /// In en, this message translates to:
  /// **'Mark as done'**
  String get taskMarkDone;

  /// Task completion toggle tooltip when already completed
  ///
  /// In en, this message translates to:
  /// **'Mark as not done'**
  String get taskMarkNotDone;

  /// Host daemon page: file browse button tooltip
  ///
  /// In en, this message translates to:
  /// **'Browse for the daemon executable'**
  String get hostdBrowseExecutable;

  /// Host daemon page: save path button tooltip
  ///
  /// In en, this message translates to:
  /// **'Save executable path'**
  String get hostdSaveExecutable;

  /// Host daemon page: warning when the daemon is paired to a different backend than the app
  ///
  /// In en, this message translates to:
  /// **'This app is signed in to {appBackendUrl}. Pair again to move file access there.'**
  String hostdPairedToOtherServer(String appBackendUrl);

  /// Live voice page close button tooltip
  ///
  /// In en, this message translates to:
  /// **'End live voice'**
  String get liveVoiceEnd;

  /// Live voice page: accessibility label of the toggle choosing the language the user speaks in
  ///
  /// In en, this message translates to:
  /// **'Voice language'**
  String get voiceLanguageLabel;

  /// Live voice page: the server's speech model is English-only, so the session restarted in English
  ///
  /// In en, this message translates to:
  /// **'Arabic live voice isn\'t available on this server yet, so this session continues in English.'**
  String get voiceLiveArabicUnavailable;

  /// Add event dialog: start time picker tooltip
  ///
  /// In en, this message translates to:
  /// **'Change start time'**
  String get eventChangeStart;

  /// Add event dialog: end time picker tooltip
  ///
  /// In en, this message translates to:
  /// **'Change end time'**
  String get eventChangeEnd;

  /// Calendar: add event button tooltip
  ///
  /// In en, this message translates to:
  /// **'Add event'**
  String get eventAdd;

  /// Calendar: delete event button tooltip
  ///
  /// In en, this message translates to:
  /// **'Delete event'**
  String get eventDelete;

  /// Calendar month navigation tooltip
  ///
  /// In en, this message translates to:
  /// **'Previous month'**
  String get calendarPreviousMonth;

  /// Calendar month navigation tooltip
  ///
  /// In en, this message translates to:
  /// **'Next month'**
  String get calendarNextMonth;

  /// GitHub automation: import subtask button tooltip
  ///
  /// In en, this message translates to:
  /// **'Import as coding task'**
  String get githubImportSubtask;

  /// Chat sidebar section header
  ///
  /// In en, this message translates to:
  /// **'ACTIVE PERSONA'**
  String get chatActivePersonaHeader;

  /// Chat sidebar section header
  ///
  /// In en, this message translates to:
  /// **'AI ROUTING'**
  String get chatRoutingHeader;

  /// Chat sidebar routing row label
  ///
  /// In en, this message translates to:
  /// **'AI engine'**
  String get chatAiEngine;

  /// Snackbar after reporting a connection issue
  ///
  /// In en, this message translates to:
  /// **'Issue recorded in local telemetry.'**
  String get chatIssueRecorded;

  /// Notice when the backend served a different persona than requested
  ///
  /// In en, this message translates to:
  /// **'This request was handled by {resolved}, not {requested} -- your account may not have access to {requested}.'**
  String chatPersonaFallback(String resolved, String requested);

  /// Hint when a turn waits on a tool confirmation; the confirmation card is shown below it
  ///
  /// In en, this message translates to:
  /// **'Confirm the action below to continue.'**
  String get chatAwaitingConfirmation;

  /// Persona picker sheet title
  ///
  /// In en, this message translates to:
  /// **'Choose a persona'**
  String get personaPickerTitle;

  /// Debug-only hint after a failed Google sign-in
  ///
  /// In en, this message translates to:
  /// **'Tip: Google Sign-In failed. To test locally without registering SHA-1 fingerprints in the Google Console, use the \"Access Developer Environment\" bypass option above.'**
  String get loginDeveloperTip;

  /// Shown under an answer when the turn planned steps that did not finish
  ///
  /// In en, this message translates to:
  /// **'{gaps, plural, =1{AURA planned {total} steps and one did not complete.} other{AURA planned {total} steps and {gaps} did not complete.}}'**
  String planIncompleteHeadline(int total, int gaps);

  /// Second sentence of the screen-reader announcement for an incomplete plan
  ///
  /// In en, this message translates to:
  /// **'This answer was given without them.'**
  String get planIncompleteAnnouncement;

  /// One unfinished plan step and the backend's own status word
  ///
  /// In en, this message translates to:
  /// **'{step} — {status}'**
  String planStepWithStatus(String step, String status);

  /// Appearance page: heading above the language choices
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get languageSectionTitle;

  /// Language option: follow the device language
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get languageSystem;

  /// Subtitle under the System language option
  ///
  /// In en, this message translates to:
  /// **'Use your device\'s language'**
  String get languageSystemSubtitle;

  /// Persistent banner after device attestation was rejected
  ///
  /// In en, this message translates to:
  /// **'AURA can\'t verify this phone yet, so new chats, sync and alerts are off.'**
  String get deviceUnverifiedBanner;

  /// Notice shown while the server cannot verify this phone: checks the phone again
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get deviceUnverifiedTryAgain;

  /// The same button while the check runs
  ///
  /// In en, this message translates to:
  /// **'Checking…'**
  String get deviceUnverifiedChecking;

  /// Title of a failed request while the server cannot verify this phone
  ///
  /// In en, this message translates to:
  /// **'AURA can\'t verify this phone yet'**
  String get failureDeviceUnverifiedTitle;

  /// Explanation of a failed request while the server cannot verify this phone
  ///
  /// In en, this message translates to:
  /// **'This will work once AURA can verify this phone. Signing out won\'t fix it, and changes that haven\'t synced would be lost.'**
  String get failureDeviceUnverifiedMessage;

  /// Profile page: in place of the details while the server cannot verify this phone
  ///
  /// In en, this message translates to:
  /// **'Your details can\'t load yet'**
  String get accountDetailsWaitTitle;

  /// Profile page: explanation under that title
  ///
  /// In en, this message translates to:
  /// **'They\'ll show once AURA can verify this phone. Signing out won\'t fix it, and changes that haven\'t synced would be lost.'**
  String get accountDetailsWaitBody;

  /// Generic button: save changes
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get commonSave;

  /// Generic button: delete an item
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get commonDelete;

  /// Generic button: edit an item
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get commonEdit;

  /// Generic button: add an item
  ///
  /// In en, this message translates to:
  /// **'Add'**
  String get commonAdd;

  /// Generic button: acknowledge
  ///
  /// In en, this message translates to:
  /// **'OK'**
  String get commonOk;

  /// Generic button: confirm an action
  ///
  /// In en, this message translates to:
  /// **'Confirm'**
  String get commonConfirm;

  /// Generic snackbar action: undo the last change
  ///
  /// In en, this message translates to:
  /// **'Undo'**
  String get commonUndo;

  /// Generic button/tooltip: go back
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get commonBack;

  /// Generic button: next step
  ///
  /// In en, this message translates to:
  /// **'Next'**
  String get commonNext;

  /// Generic button: finish
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get commonDone;

  /// Generic button/tooltip: copy to clipboard
  ///
  /// In en, this message translates to:
  /// **'Copy'**
  String get commonCopy;

  /// Snackbar after copying to clipboard
  ///
  /// In en, this message translates to:
  /// **'Copied'**
  String get commonCopied;

  /// Generic button/tooltip: reload
  ///
  /// In en, this message translates to:
  /// **'Refresh'**
  String get commonRefresh;

  /// Generic search field hint or tooltip
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get commonSearch;

  /// Generic loading label
  ///
  /// In en, this message translates to:
  /// **'Loading…'**
  String get commonLoading;

  /// Generic error title
  ///
  /// In en, this message translates to:
  /// **'Something went wrong'**
  String get commonSomethingWentWrong;

  /// Shown when a value is empty
  ///
  /// In en, this message translates to:
  /// **'None'**
  String get commonNone;

  /// Generic answer
  ///
  /// In en, this message translates to:
  /// **'Yes'**
  String get commonYes;

  /// Generic answer
  ///
  /// In en, this message translates to:
  /// **'No'**
  String get commonNo;

  /// Health page: title
  ///
  /// In en, this message translates to:
  /// **'Health Monitor'**
  String get healthPageTitle;

  /// Health page: subtitle under the title
  ///
  /// In en, this message translates to:
  /// **'Track fitness parameters, log water, sleep, and review logs'**
  String get healthPageSubtitle;

  /// Health dashboard: daily goals card heading
  ///
  /// In en, this message translates to:
  /// **'Daily Goals Progress'**
  String get healthDailyGoalsTitle;

  /// Health dashboard: badge with today's logged weight
  ///
  /// In en, this message translates to:
  /// **'Weight: {weight} kg'**
  String healthWeightBadge(String weight);

  /// Health dashboard: water progress bar title
  ///
  /// In en, this message translates to:
  /// **'Water Intake'**
  String get healthWaterIntake;

  /// Health dashboard: millilitre unit after water amounts
  ///
  /// In en, this message translates to:
  /// **'ml'**
  String get healthUnitMl;

  /// Health dashboard: sleep progress bar title
  ///
  /// In en, this message translates to:
  /// **'Sleep Duration'**
  String get healthSleepDuration;

  /// Health dashboard: minutes unit after sleep/exercise amounts
  ///
  /// In en, this message translates to:
  /// **'mins'**
  String get healthUnitMins;

  /// Health dashboard: sleep hours logged out of the 8-hour goal
  ///
  /// In en, this message translates to:
  /// **'{hours} / 8.0 hrs'**
  String healthSleepHoursProgress(String hours);

  /// Health dashboard: exercise progress bar title
  ///
  /// In en, this message translates to:
  /// **'Exercise Duration'**
  String get healthExerciseDuration;

  /// Health dashboard: calories progress bar title
  ///
  /// In en, this message translates to:
  /// **'Calories Consumed'**
  String get healthCaloriesConsumed;

  /// Health dashboard: kilocalorie unit after calorie amounts
  ///
  /// In en, this message translates to:
  /// **'kcal'**
  String get healthUnitKcal;

  /// Health dashboard: quick logging card heading
  ///
  /// In en, this message translates to:
  /// **'Quick Logger Panel'**
  String get healthQuickLoggerTitle;

  /// Health dashboard: button that logs 250 ml of water
  ///
  /// In en, this message translates to:
  /// **'+250ml Water'**
  String get healthAddWater250;

  /// Health dashboard: button that logs 500 ml of water
  ///
  /// In en, this message translates to:
  /// **'+500ml Water'**
  String get healthAddWater500;

  /// Health log dialog title: sleep
  ///
  /// In en, this message translates to:
  /// **'Log Sleep Duration'**
  String get healthLogSleepTitle;

  /// Health log dialog: sleep minutes field label
  ///
  /// In en, this message translates to:
  /// **'Sleep Minutes'**
  String get healthSleepMinutesLabel;

  /// Health log dialog: sleep minutes field hint
  ///
  /// In en, this message translates to:
  /// **'e.g. 480 for 8 hours'**
  String get healthSleepMinutesHint;

  /// Health dashboard: button opening the sleep log dialog
  ///
  /// In en, this message translates to:
  /// **'Log Sleep'**
  String get healthLogSleep;

  /// Health log dialog title: exercise
  ///
  /// In en, this message translates to:
  /// **'Log Exercise Duration'**
  String get healthLogExerciseTitle;

  /// Health log dialog: exercise minutes field label
  ///
  /// In en, this message translates to:
  /// **'Exercise Minutes'**
  String get healthExerciseMinutesLabel;

  /// Health log dialog: example value hint in a numeric field
  ///
  /// In en, this message translates to:
  /// **'e.g. {example}'**
  String healthExampleHint(String example);

  /// Health dashboard: button opening the exercise log dialog
  ///
  /// In en, this message translates to:
  /// **'Log Exercise'**
  String get healthLogExercise;

  /// Health log dialog title: calories
  ///
  /// In en, this message translates to:
  /// **'Log Calories'**
  String get healthLogCaloriesTitle;

  /// Health log dialog: calories field label
  ///
  /// In en, this message translates to:
  /// **'Kcal Consumed'**
  String get healthKcalConsumedLabel;

  /// Health dashboard: button opening the calories log dialog
  ///
  /// In en, this message translates to:
  /// **'Log Calories'**
  String get healthLogCalories;

  /// Health log dialog title: weight
  ///
  /// In en, this message translates to:
  /// **'Log Current Weight'**
  String get healthLogWeightTitle;

  /// Health log dialog: weight field label
  ///
  /// In en, this message translates to:
  /// **'Weight (kg)'**
  String get healthWeightKgLabel;

  /// Health dashboard: button opening the weight log dialog
  ///
  /// In en, this message translates to:
  /// **'Log Weight'**
  String get healthLogWeight;

  /// Health trend charts: card heading
  ///
  /// In en, this message translates to:
  /// **'Weekly Health Trends'**
  String get healthWeeklyTrendsTitle;

  /// Health trend charts: empty state
  ///
  /// In en, this message translates to:
  /// **'Log metrics to populate weekly graphs'**
  String get healthWeeklyTrendsEmpty;

  /// Health trend charts: water bar chart caption
  ///
  /// In en, this message translates to:
  /// **'Water Intake (ml)'**
  String get healthWaterChartTitle;

  /// Health trend charts: weight line chart caption
  ///
  /// In en, this message translates to:
  /// **'Weight Trends (kg)'**
  String get healthWeightChartTitle;

  /// Health trend charts: weight chart empty state
  ///
  /// In en, this message translates to:
  /// **'Log weight to display trend line'**
  String get healthWeightChartEmpty;

  /// Knowledge page: snackbar when a picked PDF has no readable bytes
  ///
  /// In en, this message translates to:
  /// **'Could not read that file.'**
  String get knowledgeFileReadFailed;

  /// Knowledge page: heading of the add-document card
  ///
  /// In en, this message translates to:
  /// **'Add a document'**
  String get knowledgeAddDocument;

  /// Knowledge page: document title field label
  ///
  /// In en, this message translates to:
  /// **'Title'**
  String get knowledgeTitleLabel;

  /// Knowledge page: document content field label
  ///
  /// In en, this message translates to:
  /// **'Content'**
  String get knowledgeContentLabel;

  /// Knowledge page: snackbar when saving with an empty title or content
  ///
  /// In en, this message translates to:
  /// **'Title and content are required.'**
  String get knowledgeTitleContentRequired;

  /// Knowledge page: upload button label while a PDF uploads
  ///
  /// In en, this message translates to:
  /// **'Uploading…'**
  String get knowledgeUploading;

  /// Knowledge page: button to pick and upload a PDF
  ///
  /// In en, this message translates to:
  /// **'Upload a PDF instead'**
  String get knowledgeUploadPdfInstead;

  /// Knowledge page: search field label
  ///
  /// In en, this message translates to:
  /// **'Look up a passage'**
  String get knowledgeSearchLabel;

  /// Knowledge: the server refused or failed the search (not the same as no results)
  ///
  /// In en, this message translates to:
  /// **'Search didn\'t run: {reason}'**
  String knowledgeSearchFailed(String reason);

  /// Knowledge: the search could not reach the server
  ///
  /// In en, this message translates to:
  /// **'Search didn\'t run: AURA\'s server couldn\'t be reached. Check your connection and try again.'**
  String get knowledgeSearchUnreachable;

  /// Notification centre: the server inbox could not be loaded
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t reach the server, so only this device\'s notifications are shown.'**
  String get notificationsServerUnreachable;

  /// Knowledge page: search returned no results
  ///
  /// In en, this message translates to:
  /// **'Searched your library — nothing relevant turned up.'**
  String get knowledgeSearchEmpty;

  /// Knowledge page: heading of the pinned-context (CAG) card
  ///
  /// In en, this message translates to:
  /// **'Always in context (CAG)'**
  String get knowledgeCagTitle;

  /// Knowledge page: CAG token budget used out of total
  ///
  /// In en, this message translates to:
  /// **'Budget {tokens} / {budget} tokens'**
  String knowledgeCagBudget(int tokens, int budget);

  /// Knowledge page: appended to the CAG budget line when no document is pinned
  ///
  /// In en, this message translates to:
  /// **'nothing pinned yet'**
  String get knowledgeCagNothingPinned;

  /// Knowledge page: CAG document entry that comes from the shared handbook
  ///
  /// In en, this message translates to:
  /// **'handbook'**
  String get knowledgeCagHandbook;

  /// Knowledge page: CAG document entry that belongs to the user
  ///
  /// In en, this message translates to:
  /// **'yours'**
  String get knowledgeCagYours;

  /// Knowledge page: token count of one pinned CAG document
  ///
  /// In en, this message translates to:
  /// **'{tokens} tok'**
  String knowledgeCagDocTokens(String tokens);

  /// Knowledge page: heading above the document list
  ///
  /// In en, this message translates to:
  /// **'Library'**
  String get knowledgeLibrary;

  /// Knowledge page: error state title when the document list fails
  ///
  /// In en, this message translates to:
  /// **'Could not load documents'**
  String get knowledgeLoadFailed;

  /// Knowledge page: empty library title
  ///
  /// In en, this message translates to:
  /// **'No documents yet'**
  String get knowledgeEmptyTitle;

  /// Knowledge page: empty library message
  ///
  /// In en, this message translates to:
  /// **'Save a title and some text to build your library.'**
  String get knowledgeEmptyMessage;

  /// Knowledge page: document subtitle tag when pinned to CAG
  ///
  /// In en, this message translates to:
  /// **'Always in context'**
  String get knowledgeAlwaysInContext;

  /// Knowledge page: tooltip to unpin a document from CAG
  ///
  /// In en, this message translates to:
  /// **'Remove from always-in-context'**
  String get knowledgeUnpinTooltip;

  /// Knowledge page: tooltip to pin a document to CAG
  ///
  /// In en, this message translates to:
  /// **'Keep always in context'**
  String get knowledgePinTooltip;

  /// Knowledge page: message when ingesting a typed document fails
  ///
  /// In en, this message translates to:
  /// **'Could not add this document.'**
  String get knowledgeAddFailed;

  /// Knowledge page: appended after Saved/Uploaded when some passages were quarantined
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 passage was held back.} other{{count} passages were held back.}}'**
  String knowledgePassagesHeldBack(int count);

  /// Knowledge page: message after a document is saved
  ///
  /// In en, this message translates to:
  /// **'Saved.'**
  String get knowledgeSaved;

  /// Knowledge page: appended to the saved message while the server's search index is not ready (the document is stored but not yet searchable)
  ///
  /// In en, this message translates to:
  /// **'Search can\'t find it yet: knowledge search is being updated, and this will show up once that finishes.'**
  String get knowledgeNotSearchableYet;

  /// Knowledge page: message when a PDF upload fails
  ///
  /// In en, this message translates to:
  /// **'Could not upload this PDF.'**
  String get knowledgePdfUploadFailed;

  /// Knowledge page: message after a PDF is uploaded
  ///
  /// In en, this message translates to:
  /// **'Uploaded.'**
  String get knowledgeUploaded;

  /// Goals page: greeting above the user's name
  ///
  /// In en, this message translates to:
  /// **'Welcome back,'**
  String get goalsWelcomeBack;

  /// Goals page: fallback name when the account has no display name
  ///
  /// In en, this message translates to:
  /// **'Aura User'**
  String get goalsDefaultUserName;

  /// Goals page: title
  ///
  /// In en, this message translates to:
  /// **'Goals'**
  String get goalsPageTitle;

  /// Goals page: subtitle under the title
  ///
  /// In en, this message translates to:
  /// **'Track your aspirations and progress'**
  String get goalsPageSubtitle;

  /// Goals page: button that opens the create-goal dialog
  ///
  /// In en, this message translates to:
  /// **'New Goal'**
  String get goalsNewGoal;

  /// Goals page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No goals yet'**
  String get goalsEmptyTitle;

  /// Goals page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Create your first goal to get started'**
  String get goalsEmptyMessage;

  /// Create-goal dialog: title
  ///
  /// In en, this message translates to:
  /// **'Create Goal'**
  String get goalsCreateGoalTitle;

  /// Create-goal dialog: required title field label
  ///
  /// In en, this message translates to:
  /// **'Title *'**
  String get goalsTitleRequiredLabel;

  /// Create-goal dialog: description field label
  ///
  /// In en, this message translates to:
  /// **'Description'**
  String get goalsDescriptionLabel;

  /// Create-goal dialog: status dropdown label
  ///
  /// In en, this message translates to:
  /// **'Status'**
  String get goalsStatusLabel;

  /// Create-goal dialog: priority dropdown label
  ///
  /// In en, this message translates to:
  /// **'Priority'**
  String get goalsPriorityLabel;

  /// Create-goal dialog: target date row before a date is picked
  ///
  /// In en, this message translates to:
  /// **'Set target date (optional)'**
  String get goalsSetTargetDate;

  /// Goals: target date of a goal (dialog row and goal card)
  ///
  /// In en, this message translates to:
  /// **'Target: {date}'**
  String goalsTargetDate(String date);

  /// Create-goal dialog: progress slider caption
  ///
  /// In en, this message translates to:
  /// **'Progress: {percent}%'**
  String goalsProgressPercent(int percent);

  /// Create-goal dialog: confirm button
  ///
  /// In en, this message translates to:
  /// **'Create'**
  String get goalsCreate;

  /// Goal status value: active (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'active'**
  String get goalsStatusActive;

  /// Goal status value: achieved (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'achieved'**
  String get goalsStatusAchieved;

  /// Goal status value: abandoned (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'abandoned'**
  String get goalsStatusAbandoned;

  /// Goal priority value: low (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'low'**
  String get goalsPriorityLow;

  /// Goal priority value: medium (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'medium'**
  String get goalsPriorityMedium;

  /// Goal priority value: high (dropdown item and card chip)
  ///
  /// In en, this message translates to:
  /// **'high'**
  String get goalsPriorityHigh;

  /// Tasks page: greeting above the user's name
  ///
  /// In en, this message translates to:
  /// **'Welcome back,'**
  String get tasksWelcomeBack;

  /// Tasks page: fallback name when the account has no display name
  ///
  /// In en, this message translates to:
  /// **'Aura User'**
  String get tasksDefaultUserName;

  /// Tasks page: title
  ///
  /// In en, this message translates to:
  /// **'Task Workspace'**
  String get tasksPageTitle;

  /// Tasks page: subtitle under the title
  ///
  /// In en, this message translates to:
  /// **'Prioritize and manage your goals'**
  String get tasksPageSubtitle;

  /// Tasks page: tooltip of the button that opens the sync log sheet
  ///
  /// In en, this message translates to:
  /// **'View Sync Logs'**
  String get tasksViewSyncLogs;

  /// Tasks page: shown while Google Tasks sync runs
  ///
  /// In en, this message translates to:
  /// **'Syncing...'**
  String get tasksSyncing;

  /// Tasks page: snackbar after a sync with errors
  ///
  /// In en, this message translates to:
  /// **'Tasks sync encountered errors.'**
  String get tasksSyncFailed;

  /// Tasks page: snackbar after a successful sync
  ///
  /// In en, this message translates to:
  /// **'Google Tasks sync completed successfully!'**
  String get tasksSyncSucceeded;

  /// Tasks page: button that syncs with Google Tasks
  ///
  /// In en, this message translates to:
  /// **'Sync Tasks'**
  String get tasksSyncButton;

  /// Tasks page: button that opens the add-task dialog
  ///
  /// In en, this message translates to:
  /// **'Add Task'**
  String get tasksAddTask;

  /// Add-task dialog: title
  ///
  /// In en, this message translates to:
  /// **'Add New Task'**
  String get tasksAddNewTaskTitle;

  /// Add-task dialog: title field label
  ///
  /// In en, this message translates to:
  /// **'Task Title'**
  String get tasksTitleLabel;

  /// Add-task dialog: title field hint
  ///
  /// In en, this message translates to:
  /// **'What needs to be done?'**
  String get tasksTitleHint;

  /// Add-task dialog: validation error when the title is empty
  ///
  /// In en, this message translates to:
  /// **'Please enter a title'**
  String get tasksTitleRequired;

  /// Add-task dialog: description field label
  ///
  /// In en, this message translates to:
  /// **'Description'**
  String get tasksDescriptionLabel;

  /// Add-task dialog: description field hint
  ///
  /// In en, this message translates to:
  /// **'Add details (optional)'**
  String get tasksDescriptionHint;

  /// Add-task dialog: category dropdown label
  ///
  /// In en, this message translates to:
  /// **'Category'**
  String get tasksCategoryLabel;

  /// Add-task dialog: priority dropdown label
  ///
  /// In en, this message translates to:
  /// **'Priority'**
  String get tasksPriorityLabel;

  /// Add-task dialog: due date row before a date is picked
  ///
  /// In en, this message translates to:
  /// **'No Due Date Selected'**
  String get tasksNoDueDate;

  /// Add-task dialog: confirm button
  ///
  /// In en, this message translates to:
  /// **'Save Task'**
  String get tasksSaveTask;

  /// Task category filter chip: all categories
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get tasksCategoryAll;

  /// Task category: personal (filter chip; upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Personal'**
  String get tasksCategoryPersonal;

  /// Task category: academic (filter chip; upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Academic'**
  String get tasksCategoryAcademic;

  /// Task category: client (filter chip; upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Client'**
  String get tasksCategoryClient;

  /// Task category: project (filter chip; upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Project'**
  String get tasksCategoryProject;

  /// Task priority: low (upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Low'**
  String get tasksPriorityLow;

  /// Task priority: medium (upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'Medium'**
  String get tasksPriorityMedium;

  /// Task priority: high (upper-cased in the dialog and card)
  ///
  /// In en, this message translates to:
  /// **'High'**
  String get tasksPriorityHigh;

  /// Tasks page: empty state title
  ///
  /// In en, this message translates to:
  /// **'All caught up!'**
  String get tasksEmptyTitle;

  /// Tasks page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Enjoy your day or create a new task to stay organized.'**
  String get tasksEmptyMessage;

  /// Sync log sheet: title
  ///
  /// In en, this message translates to:
  /// **'Tasks Sync Activity Log'**
  String get tasksSyncLogTitle;

  /// Sync log sheet: empty state
  ///
  /// In en, this message translates to:
  /// **'No logs recorded yet. Press sync to begin.'**
  String get tasksSyncLogEmpty;

  /// Task card: delete button tooltip
  ///
  /// In en, this message translates to:
  /// **'Delete task'**
  String get tasksDeleteTask;

  /// Task card: snackbar after deleting a task (with Undo)
  ///
  /// In en, this message translates to:
  /// **'Task deleted'**
  String get tasksTaskDeleted;

  /// Calendar page: snackbar after a sync with errors
  ///
  /// In en, this message translates to:
  /// **'Calendar sync encountered errors.'**
  String get calendarSyncFailed;

  /// Calendar page: snackbar after a successful sync
  ///
  /// In en, this message translates to:
  /// **'Google Calendar sync completed successfully!'**
  String get calendarSyncSucceeded;

  /// Calendar page: title
  ///
  /// In en, this message translates to:
  /// **'Calendar'**
  String get calendarPageTitle;

  /// Calendar page: subtitle under the title
  ///
  /// In en, this message translates to:
  /// **'Manage local schedules and sync with Google'**
  String get calendarPageSubtitle;

  /// Calendar page: tooltip of the button that opens the sync log sheet
  ///
  /// In en, this message translates to:
  /// **'View Sync Logs'**
  String get calendarViewSyncLogs;

  /// Calendar page: shown while Google Calendar sync runs
  ///
  /// In en, this message translates to:
  /// **'Syncing...'**
  String get calendarSyncing;

  /// Calendar page: button that syncs with Google Calendar
  ///
  /// In en, this message translates to:
  /// **'Sync Calendar'**
  String get calendarSyncButton;

  /// Calendar sync log sheet: title
  ///
  /// In en, this message translates to:
  /// **'Sync Activity Log'**
  String get calendarSyncLogTitle;

  /// Calendar sync log sheet: empty state
  ///
  /// In en, this message translates to:
  /// **'No logs recorded yet. Press sync to begin.'**
  String get calendarSyncLogEmpty;

  /// Add-event dialog: title
  ///
  /// In en, this message translates to:
  /// **'Create Calendar Event'**
  String get calendarCreateEventTitle;

  /// Add-event dialog: title field label
  ///
  /// In en, this message translates to:
  /// **'Event Title'**
  String get calendarEventTitleLabel;

  /// Add-event dialog: title field hint
  ///
  /// In en, this message translates to:
  /// **'e.g. Team Standup'**
  String get calendarEventTitleHint;

  /// Add-event dialog: description field label
  ///
  /// In en, this message translates to:
  /// **'Description (Optional)'**
  String get calendarEventDescriptionLabel;

  /// Add-event dialog: description field hint
  ///
  /// In en, this message translates to:
  /// **'Enter event details'**
  String get calendarEventDescriptionHint;

  /// Add-event dialog: start time row title
  ///
  /// In en, this message translates to:
  /// **'Start Time'**
  String get calendarStartTime;

  /// Add-event dialog: end time row title
  ///
  /// In en, this message translates to:
  /// **'End Time'**
  String get calendarEndTime;

  /// Add-event dialog: snackbar after creating an event
  ///
  /// In en, this message translates to:
  /// **'Event created successfully!'**
  String get calendarEventCreated;

  /// Add-event dialog: confirm button
  ///
  /// In en, this message translates to:
  /// **'Create'**
  String get calendarCreate;

  /// Calendar schedule panel: empty state for the selected day
  ///
  /// In en, this message translates to:
  /// **'No events scheduled for today'**
  String get calendarNoEvents;

  /// Calendar schedule panel: tag on events synced with Google Calendar
  ///
  /// In en, this message translates to:
  /// **'Cloud Synced'**
  String get calendarCloudSynced;

  /// Delete-event confirmation dialog: title
  ///
  /// In en, this message translates to:
  /// **'Delete Event'**
  String get calendarDeleteEventTitle;

  /// Delete-event confirmation dialog: body
  ///
  /// In en, this message translates to:
  /// **'Are you sure you want to delete \'{title}\'?'**
  String calendarDeleteEventConfirm(String title);

  /// Calendar schedule panel: snackbar after deleting an event
  ///
  /// In en, this message translates to:
  /// **'Event deleted successfully.'**
  String get calendarEventDeleted;

  /// IDE Host panel: card title
  ///
  /// In en, this message translates to:
  /// **'File access'**
  String get hostPanelTitle;

  /// IDE Host panel: button opening the full host daemon settings page
  ///
  /// In en, this message translates to:
  /// **'Full Settings'**
  String get hostFullSettings;

  /// IDE Host panel: status could not be read; error is an already-described message
  ///
  /// In en, this message translates to:
  /// **'Error: {error}'**
  String hostStatusError(String error);

  /// IDE Host panel status: supervisor gave up restarting the daemon
  ///
  /// In en, this message translates to:
  /// **'Stopped after repeated crashes'**
  String get hostStatusGaveUp;

  /// IDE Host panel status: daemon crashed, countdown to automatic restart (seconds)
  ///
  /// In en, this message translates to:
  /// **'Crashed, restarting in {seconds}s...'**
  String hostStatusRestarting(int seconds);

  /// IDE Host panel status: daemon not running
  ///
  /// In en, this message translates to:
  /// **'File access is off'**
  String get hostStatusNotRunning;

  /// IDE Host panel status: running but not paired
  ///
  /// In en, this message translates to:
  /// **'On, not paired'**
  String get hostStatusRunningNotPaired;

  /// IDE Host panel status: paired to a server other than the app's
  ///
  /// In en, this message translates to:
  /// **'On, paired to a different server'**
  String get hostStatusRunningOtherServer;

  /// IDE Host panel status: running and connected
  ///
  /// In en, this message translates to:
  /// **'On'**
  String get hostStatusRunningPaired;

  /// IDE Host panel status: paired but reconnecting to the backend
  ///
  /// In en, this message translates to:
  /// **'On, reconnecting...'**
  String get hostStatusReconnecting;

  /// IDE Host panel status: paired, daemon too old to report connection state
  ///
  /// In en, this message translates to:
  /// **'On, but too old to say whether it is connected. Update AURA.'**
  String get hostStatusPairedUpdateDaemon;

  /// IDE Host panel: backend URL the daemon is paired to
  ///
  /// In en, this message translates to:
  /// **'Backend: {url}'**
  String hostBackendLabel(String url);

  /// IDE Host panel: commands still running after the connection to the server dropped (audit D7)
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{A command from a dropped connection is still running on this computer. Its output will not reach the Engineer.} other{{count} commands from a dropped connection are still running on this computer. Their output will not reach the Engineer.}}'**
  String hostOrphanedCommandsNotice(int count);

  /// Host panel button that ends the commands still running from a dropped connection
  ///
  /// In en, this message translates to:
  /// **'Stop them'**
  String get hostStopOrphanedCommands;

  /// Snackbar after the Host panel's Stop button ended the orphaned commands
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =0{No commands were still running.} =1{Stopped 1 command.} other{Stopped {count} commands.}}'**
  String hostOrphanedCommandsStopped(int count);

  /// IDE Host panel: daemon paired to another server
  ///
  /// In en, this message translates to:
  /// **'This app is signed in to {url}. Pair again to move file access there.'**
  String hostOtherServerNotice(String url);

  /// IDE Host panel: start button label while starting
  ///
  /// In en, this message translates to:
  /// **'Starting...'**
  String get hostStarting;

  /// IDE Host panel: start button while an automatic restart is pending
  ///
  /// In en, this message translates to:
  /// **'Start now'**
  String get hostStartNow;

  /// Desktop IDE panel (Source Control, Terminal) shown while the host daemon is not running
  ///
  /// In en, this message translates to:
  /// **'File access is off. Start it so AURA can reach this folder.'**
  String get hostRequiredNotRunning;

  /// Desktop IDE panel shown while the host daemon runs unpaired
  ///
  /// In en, this message translates to:
  /// **'File access is on but isn\'t linked to your account. Pair it to continue.'**
  String get hostRequiredNotPaired;

  /// Desktop Engineer panel banner above the composer while the host daemon is not running
  ///
  /// In en, this message translates to:
  /// **'File access is off. AURA can\'t read or change files until you start it.'**
  String get agentHostNotRunning;

  /// Desktop Engineer panel banner above the composer while the host daemon runs unpaired
  ///
  /// In en, this message translates to:
  /// **'File access isn\'t linked to your account. AURA can\'t read or change files until you pair it.'**
  String get agentHostNotPaired;

  /// IDE Host panel: start daemon button
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get hostStart;

  /// IDE Host panel: cancel the pending automatic restart
  ///
  /// In en, this message translates to:
  /// **'Cancel restart'**
  String get hostCancelRestart;

  /// IDE Host panel: stop daemon button
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get hostStop;

  /// IDE Host panel: pair button while pairing
  ///
  /// In en, this message translates to:
  /// **'Pairing...'**
  String get hostPairing;

  /// IDE Host panel: pair again to move the daemon to this app's server
  ///
  /// In en, this message translates to:
  /// **'Re-pair'**
  String get hostRepair;

  /// IDE Host panel: pair the daemon with the account
  ///
  /// In en, this message translates to:
  /// **'Pair'**
  String get hostPair;

  /// IDE Host panel: heading above the folders the daemon may access
  ///
  /// In en, this message translates to:
  /// **'Shared folders'**
  String get hostGrantedRoots;

  /// IDE Host panel: badge on a trusted folder
  ///
  /// In en, this message translates to:
  /// **'Trusted'**
  String get hostTrusted;

  /// IDE Host panel snackbar: no executable path configured
  ///
  /// In en, this message translates to:
  /// **'This AURA came without its file access program. Choose one in Full Settings first.'**
  String get hostSetExecutableFirst;

  /// IDE Host panel snackbar: start failed
  ///
  /// In en, this message translates to:
  /// **'Could not start file access: {error}'**
  String hostCouldNotStart(String error);

  /// IDE Host panel snackbar: stop failed
  ///
  /// In en, this message translates to:
  /// **'Could not stop file access: {error}'**
  String hostCouldNotStop(String error);

  /// IDE Host panel: pairing dialog title
  ///
  /// In en, this message translates to:
  /// **'Pair this device'**
  String get hostPairDialogTitle;

  /// IDE Host panel pairing dialog: self-approval in progress
  ///
  /// In en, this message translates to:
  /// **'Approving with your signed-in AURA session...'**
  String get hostPairApproving;

  /// IDE Host panel pairing dialog: waiting for the pairing to complete
  ///
  /// In en, this message translates to:
  /// **'Waiting for approval...'**
  String get hostPairWaiting;

  /// IDE Host panel: pairing error shown inside the 'Could not start pairing' snackbar
  ///
  /// In en, this message translates to:
  /// **'Sign in to AURA first -- pairing needs a valid session to approve with.'**
  String get hostPairSignInFirst;

  /// IDE Host panel snackbar: pairing succeeded
  ///
  /// In en, this message translates to:
  /// **'Paired.'**
  String get hostPaired;

  /// IDE Host panel snackbar: pairing failed; reason is the daemon's raw text
  ///
  /// In en, this message translates to:
  /// **'Pairing failed: {reason}'**
  String hostPairingFailed(String reason);

  /// IDE Host panel snackbar: pairing code expired
  ///
  /// In en, this message translates to:
  /// **'Pairing code expired.'**
  String get hostPairingExpired;

  /// IDE Host panel snackbar: pairing could not start
  ///
  /// In en, this message translates to:
  /// **'Could not start pairing: {error}'**
  String hostCouldNotStartPairing(String error);

  /// IDE Debug Console: no workspace open
  ///
  /// In en, this message translates to:
  /// **'Open a workspace to use the Debug Console.'**
  String get debugOpenWorkspace;

  /// IDE Debug Console: hint of the script path field
  ///
  /// In en, this message translates to:
  /// **'script.py (relative to workspace root)'**
  String get debugScriptHint;

  /// IDE Debug Console toolbar tooltip: start debugging
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get debugStart;

  /// IDE Debug Console toolbar tooltip: continue execution
  ///
  /// In en, this message translates to:
  /// **'Continue'**
  String get debugContinue;

  /// IDE Debug Console toolbar tooltip: step over
  ///
  /// In en, this message translates to:
  /// **'Step Over'**
  String get debugStepOver;

  /// IDE Debug Console toolbar tooltip: step into
  ///
  /// In en, this message translates to:
  /// **'Step Into'**
  String get debugStepInto;

  /// IDE Debug Console toolbar tooltip: step out
  ///
  /// In en, this message translates to:
  /// **'Step Out'**
  String get debugStepOut;

  /// IDE Debug Console toolbar tooltip: stop debugging
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get debugStop;

  /// IDE Debug Console status: no session
  ///
  /// In en, this message translates to:
  /// **'Idle'**
  String get debugStatusIdle;

  /// IDE Debug Console status: starting
  ///
  /// In en, this message translates to:
  /// **'Starting...'**
  String get debugStatusStarting;

  /// IDE Debug Console status: running, with process id
  ///
  /// In en, this message translates to:
  /// **'Running (pid {pid})'**
  String debugStatusRunningPid(int pid);

  /// IDE Debug Console status: running
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get debugStatusRunning;

  /// IDE Debug Console status: paused at a breakpoint
  ///
  /// In en, this message translates to:
  /// **'Paused'**
  String get debugStatusPaused;

  /// IDE Debug Console status: session ended
  ///
  /// In en, this message translates to:
  /// **'Stopped'**
  String get debugStatusStopped;

  /// IDE Debug Console: label before the breakpoint list
  ///
  /// In en, this message translates to:
  /// **'Breakpoints:'**
  String get debugBreakpointsLabel;

  /// IDE Debug Console: hint of the breakpoint line number field
  ///
  /// In en, this message translates to:
  /// **'line #'**
  String get debugLineHint;

  /// IDE Debug Console: side panel section heading (upper case)
  ///
  /// In en, this message translates to:
  /// **'CALL STACK'**
  String get debugCallStack;

  /// IDE Debug Console: side panel section heading (upper case)
  ///
  /// In en, this message translates to:
  /// **'VARIABLES'**
  String get debugVariables;

  /// Agent Review panel: discard confirmation title
  ///
  /// In en, this message translates to:
  /// **'Discard this task?'**
  String get controlCenterDiscardTitle;

  /// Agent Review panel: discard confirmation body
  ///
  /// In en, this message translates to:
  /// **'This permanently deletes the \"{branch}\" branch and its worktree at {path}. Any unmerged work in it is lost. This cannot be undone.'**
  String controlCenterDiscardBody(String branch, String path);

  /// Agent Review panel: discard a task (button and tooltip)
  ///
  /// In en, this message translates to:
  /// **'Discard'**
  String get controlCenterDiscard;

  /// Agent Review panel: dialog title after a clean merge
  ///
  /// In en, this message translates to:
  /// **'Merged'**
  String get controlCenterMergedTitle;

  /// Agent Review panel: offer to discard the merged worktree
  ///
  /// In en, this message translates to:
  /// **'\"{branch}\" was merged locally. Discard its now-merged worktree?'**
  String controlCenterMergedBody(String branch);

  /// Agent Review panel: keep the merged worktree
  ///
  /// In en, this message translates to:
  /// **'Keep it'**
  String get controlCenterKeepIt;

  /// Desktop IDE Source Control: header of the Agent tasks section
  ///
  /// In en, this message translates to:
  /// **'Agent tasks'**
  String get controlCenterTitle;

  /// Control Center: no isolated Engineer tasks yet. True since WP4: every Engineer turn on the computer asks for its own worktree (D-09)
  ///
  /// In en, this message translates to:
  /// **'No Engineer tasks to review yet. Each Engineer chat works in its own copy of the folder, on a branch named aura/task-…, and shows up here for you to review and merge.'**
  String get controlCenterEmpty;

  /// Agent Review panel: diff stat of a task with no changes
  ///
  /// In en, this message translates to:
  /// **'(no changes)'**
  String get controlCenterNoChanges;

  /// Agent Review panel: diff stat line when it could not be computed; message comes from the daemon
  ///
  /// In en, this message translates to:
  /// **'error: {message}'**
  String controlCenterDiffStatError(String message);

  /// Agent Review panel: error when the base branch is unknown
  ///
  /// In en, this message translates to:
  /// **'Could not determine the base branch to diff against.'**
  String get controlCenterBaseBranchUnknown;

  /// Agent Review panel: merge conflict banner
  ///
  /// In en, this message translates to:
  /// **'Merge conflict -- resolve in the main worktree, then commit there directly.'**
  String get controlCenterMergeConflict;

  /// Agent Review panel: collapse the inline diff
  ///
  /// In en, this message translates to:
  /// **'Hide diff'**
  String get controlCenterHideDiff;

  /// Agent Review panel: expand the inline diff
  ///
  /// In en, this message translates to:
  /// **'View diff'**
  String get controlCenterViewDiff;

  /// Agent Review panel: squash-merge button
  ///
  /// In en, this message translates to:
  /// **'Squash merge'**
  String get controlCenterSquashMerge;

  /// Agent Review panel: merge button while busy
  ///
  /// In en, this message translates to:
  /// **'Working...'**
  String get controlCenterWorking;

  /// Agent Review panel: merge button
  ///
  /// In en, this message translates to:
  /// **'Merge'**
  String get controlCenterMerge;

  /// IDE terminal: no workspace open
  ///
  /// In en, this message translates to:
  /// **'Open a workspace to use the terminal.'**
  String get terminalOpenWorkspace;

  /// IDE terminal: workspace not granted to the daemon
  ///
  /// In en, this message translates to:
  /// **'Share this folder with AURA to use the terminal.'**
  String get terminalGrantWorkspace;

  /// IDE terminal: workspace not trusted
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t trusted. Trust it in the file access settings to use the terminal.'**
  String get terminalUntrusted;

  /// IDE terminal: session starting
  ///
  /// In en, this message translates to:
  /// **'Starting terminal...'**
  String get terminalStarting;

  /// IDE terminal: session ended with an exit code
  ///
  /// In en, this message translates to:
  /// **'Session ended (exit code {code}).'**
  String terminalSessionEndedWithCode(int code);

  /// IDE terminal: session ended without an exit code
  ///
  /// In en, this message translates to:
  /// **'Session ended.'**
  String get terminalSessionEnded;

  /// IDE terminal: banner under a terminal whose shell never started (daemon unreachable or it refused); not the same as a session that ended
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start the terminal.'**
  String get terminalCouldNotStart;

  /// IDE terminal: restart the session
  ///
  /// In en, this message translates to:
  /// **'Restart'**
  String get terminalRestart;

  /// IDE terminal: button/tooltip that opens another terminal in the workspace
  ///
  /// In en, this message translates to:
  /// **'New terminal'**
  String get terminalNew;

  /// IDE terminal: tooltip on a tab's close button; ends that terminal
  ///
  /// In en, this message translates to:
  /// **'Close terminal'**
  String get terminalClose;

  /// IDE terminal: label of one terminal tab, numbered within its workspace
  ///
  /// In en, this message translates to:
  /// **'Terminal {number}'**
  String terminalTabLabel(int number);

  /// IDE terminal: empty state after the last terminal was closed
  ///
  /// In en, this message translates to:
  /// **'No terminal is open in this workspace.'**
  String get terminalNoneOpen;

  /// IDE Output panel: channel filter option showing every channel
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get outputFilterAll;

  /// IDE Output panel: channel filter option
  ///
  /// In en, this message translates to:
  /// **'Agent'**
  String get outputChannelAgent;

  /// IDE Output panel: channel filter option
  ///
  /// In en, this message translates to:
  /// **'Host'**
  String get outputChannelHost;

  /// IDE Output panel: channel filter option
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get outputChannelTasks;

  /// IDE Output panel: channel filter option
  ///
  /// In en, this message translates to:
  /// **'Diagnostics'**
  String get outputChannelDiagnostics;

  /// IDE Output panel: tooltip of the clear button
  ///
  /// In en, this message translates to:
  /// **'Clear Output'**
  String get outputClear;

  /// IDE Output panel: empty state
  ///
  /// In en, this message translates to:
  /// **'No output yet'**
  String get outputEmpty;

  /// IDE Problems panel: no workspace open
  ///
  /// In en, this message translates to:
  /// **'Open a workspace to see problems.'**
  String get diagnosticsOpenWorkspace;

  /// IDE Problems panel: detecting the linter
  ///
  /// In en, this message translates to:
  /// **'Detecting diagnostics tool...'**
  String get diagnosticsDetecting;

  /// IDE Problems panel: no linter found
  ///
  /// In en, this message translates to:
  /// **'No diagnostics tool detected for this workspace.'**
  String get diagnosticsNoTool;

  /// IDE Problems panel: tooltip of the rescan button
  ///
  /// In en, this message translates to:
  /// **'Rerun'**
  String get diagnosticsRerun;

  /// IDE Problems panel: empty state
  ///
  /// In en, this message translates to:
  /// **'No problems detected'**
  String get diagnosticsNoProblems;

  /// IDE Problems panel: linter missing; tool is a command name
  ///
  /// In en, this message translates to:
  /// **'\"{tool}\" is not installed or not on PATH.'**
  String diagnosticsToolNotFound(String tool);

  /// IDE editor: empty state title
  ///
  /// In en, this message translates to:
  /// **'No file open'**
  String get editorNoFileOpen;

  /// IDE editor: empty state hint
  ///
  /// In en, this message translates to:
  /// **'Open a file from the Explorer or press Ctrl+P'**
  String get editorNoFileOpenHint;

  /// IDE editor: file could not be read
  ///
  /// In en, this message translates to:
  /// **'Could not read {path}: {error}'**
  String editorCouldNotRead(String path, String error);

  /// IDE editor: no workspace when opening a file
  ///
  /// In en, this message translates to:
  /// **'No active workspace'**
  String get editorNoActiveWorkspace;

  /// IDE editor: banner after hot-exit restore
  ///
  /// In en, this message translates to:
  /// **'Restored unsaved changes from your last session.'**
  String get editorRestoredNotice;

  /// IDE editor: banner after hot-exit restore when the file changed on disk
  ///
  /// In en, this message translates to:
  /// **'Restored unsaved changes from your last session. The file has changed on disk since; saving will overwrite that change.'**
  String get editorRestoredOverChange;

  /// IDE editor: close-tab dialog title
  ///
  /// In en, this message translates to:
  /// **'Unsaved changes'**
  String get editorUnsavedTitle;

  /// IDE editor: close-tab dialog body; title is the file name
  ///
  /// In en, this message translates to:
  /// **'\"{title}\" has unsaved changes.'**
  String editorUnsavedBody(String title);

  /// IDE editor: close the tab without saving
  ///
  /// In en, this message translates to:
  /// **'Discard'**
  String get editorDiscard;

  /// IDE editor: save dialog title when the file on disk differs from the one that was opened
  ///
  /// In en, this message translates to:
  /// **'File changed on disk'**
  String get editorDiskChangedTitle;

  /// IDE editor: save dialog body; title is the file name
  ///
  /// In en, this message translates to:
  /// **'\"{title}\" was changed outside the editor since you opened it. Saving now would overwrite those changes.'**
  String editorDiskChangedBody(String title);

  /// IDE editor: save my version over the changed file on disk
  ///
  /// In en, this message translates to:
  /// **'Overwrite'**
  String get editorOverwrite;

  /// IDE editor: throw away my edits and load the file as it is on disk
  ///
  /// In en, this message translates to:
  /// **'Reload from disk'**
  String get editorReloadFromDisk;

  /// IDE editor: saving the file failed
  ///
  /// In en, this message translates to:
  /// **'Could not save {title}: {error}'**
  String editorSaveFailed(String title, String error);

  /// IDE editor: shown instead of the editor when the file failed to load, so nothing typed can overwrite it
  ///
  /// In en, this message translates to:
  /// **'This file can\'t be edited because it could not be opened.'**
  String get editorNotEditable;

  /// IDE quick open (Ctrl+P): search field hint
  ///
  /// In en, this message translates to:
  /// **'Type to search files...'**
  String get editorQuickOpenHint;

  /// IDE quick open: no files in the workspace
  ///
  /// In en, this message translates to:
  /// **'No files found'**
  String get editorNoFilesFound;

  /// IDE quick open: no file matches the query
  ///
  /// In en, this message translates to:
  /// **'No matches'**
  String get editorNoMatches;

  /// IDE Agent panel: active workspace path
  ///
  /// In en, this message translates to:
  /// **'Workspace: {path}'**
  String agentWorkspaceLabel(String path);

  /// IDE Agent panel: Engineer persona not allowed
  ///
  /// In en, this message translates to:
  /// **'Engineer is not available on this account'**
  String get agentLockedTitle;

  /// IDE Agent panel: explanation when Engineer is locked
  ///
  /// In en, this message translates to:
  /// **'The Engineer isn\'t part of this workspace. It comes with the Pro and Team plans. Until then, messages from here would be answered by the general assistant instead.'**
  String get agentLockedMessage;

  /// Desktop Engineer panel: Engineer is locked in the active workspace but included in another of the person's workspaces
  ///
  /// In en, this message translates to:
  /// **'The Engineer is in another workspace'**
  String get agentLockedElsewhereTitle;

  /// Desktop Engineer panel: names the workspace whose plan includes the Engineer
  ///
  /// In en, this message translates to:
  /// **'This workspace\'s plan doesn\'t include the Engineer, but {workspace} does. Switch to it to use the Engineer here.'**
  String agentLockedElsewhereMessage(String workspace);

  /// Button: make this workspace the active one
  ///
  /// In en, this message translates to:
  /// **'Switch to {workspace}'**
  String agentLockedSwitchTo(String workspace);

  /// IDE Agent panel: empty conversation title
  ///
  /// In en, this message translates to:
  /// **'No messages yet'**
  String get agentEmptyTitle;

  /// IDE Agent panel: empty conversation message
  ///
  /// In en, this message translates to:
  /// **'Ask Engineer about this workspace — it can read your files, run commands and propose changes for you to review before anything is applied.'**
  String get agentEmptyMessage;

  /// IDE Agent panel: name of the default task session
  ///
  /// In en, this message translates to:
  /// **'Default'**
  String get agentTaskDefault;

  /// IDE Agent panel: task session name; id is a short session suffix
  ///
  /// In en, this message translates to:
  /// **'Task {id}'**
  String agentTaskLabel(String id);

  /// IDE Agent panel: tooltip of the task switcher
  ///
  /// In en, this message translates to:
  /// **'Switch task'**
  String get agentSwitchTask;

  /// IDE Agent panel: task switcher menu item starting a new task
  ///
  /// In en, this message translates to:
  /// **'+ New Task'**
  String get agentNewTask;

  /// Engineer daemon page: snackbar after saving the aura_hostd executable path
  ///
  /// In en, this message translates to:
  /// **'Saved.'**
  String get engineeringDaemonSaved;

  /// Engineer daemon page: error when Start is pressed with no executable path
  ///
  /// In en, this message translates to:
  /// **'Choose the file access program first.'**
  String get engineeringDaemonPathMissing;

  /// Engineer daemon page: snackbar when the daemon could not be started
  ///
  /// In en, this message translates to:
  /// **'Could not start file access: {error}'**
  String engineeringDaemonStartFailed(String error);

  /// Engineer daemon page: snackbar when the daemon could not be stopped
  ///
  /// In en, this message translates to:
  /// **'Could not stop file access: {error}'**
  String engineeringDaemonStopFailed(String error);

  /// Engineer daemon page: pairing dialog title and the pair button label
  ///
  /// In en, this message translates to:
  /// **'Pair this device'**
  String get engineeringPairThisDevice;

  /// Engineer daemon page: pairing dialog body while approving
  ///
  /// In en, this message translates to:
  /// **'Approving with your signed-in AURA session...'**
  String get engineeringPairApproving;

  /// Engineer daemon page: pairing dialog line under the spinner
  ///
  /// In en, this message translates to:
  /// **'Waiting for approval...'**
  String get engineeringPairWaiting;

  /// Engineer daemon page: pairing error when the app has no valid session
  ///
  /// In en, this message translates to:
  /// **'Sign in to AURA first -- pairing needs a valid session to approve with.'**
  String get engineeringPairSignInFirst;

  /// Engineer daemon page: snackbar after a successful pairing (device name unknown)
  ///
  /// In en, this message translates to:
  /// **'Paired.'**
  String get engineeringPaired;

  /// Engineer daemon page: snackbar after a successful pairing, naming the paired machine
  ///
  /// In en, this message translates to:
  /// **'Paired {name}.'**
  String engineeringPairedNamed(String name);

  /// Engineer daemon page: snackbar when pairing failed; reason comes from the daemon
  ///
  /// In en, this message translates to:
  /// **'Pairing failed: {reason}'**
  String engineeringPairingFailed(String reason);

  /// Engineer daemon page: snackbar when the pairing code expired before approval
  ///
  /// In en, this message translates to:
  /// **'Pairing code expired.'**
  String get engineeringPairingExpired;

  /// Engineer daemon page: snackbar when pairing could not start
  ///
  /// In en, this message translates to:
  /// **'Could not start pairing: {error}'**
  String engineeringPairingStartFailed(String error);

  /// Engineer daemon page: snackbar when a workspace folder could not be granted
  ///
  /// In en, this message translates to:
  /// **'Could not share {path}: {error}'**
  String engineeringGrantRootFailed(String path, String error);

  /// Engineer daemon page: confirm dialog title for revoking a granted folder
  ///
  /// In en, this message translates to:
  /// **'Revoke workspace root?'**
  String get engineeringRevokeRootTitle;

  /// Engineer daemon page: confirm dialog body for revoking a granted folder
  ///
  /// In en, this message translates to:
  /// **'The agent will no longer be able to read or write anything under {path}.'**
  String engineeringRevokeRootBody(String path);

  /// Engineer daemon page: confirm button and tooltip to revoke a granted folder
  ///
  /// In en, this message translates to:
  /// **'Revoke'**
  String get engineeringRevoke;

  /// Engineer daemon page: app bar title
  ///
  /// In en, this message translates to:
  /// **'File access settings'**
  String get engineeringDaemonTitle;

  /// Engineer daemon page: shown when the daemon status check failed
  ///
  /// In en, this message translates to:
  /// **'Could not check status: {error}'**
  String engineeringDaemonStatusFailed(String error);

  /// Engineer daemon page: card title for the daemon executable path
  ///
  /// In en, this message translates to:
  /// **'aura_hostd executable'**
  String get engineeringExecutableTitle;

  /// Engineer daemon page: help text under the executable path title
  ///
  /// In en, this message translates to:
  /// **'Installed builds use the aura_hostd that ships with this app. To use another one, point this at it (see aura_hostd/README.md); clear it to go back to the bundled one.'**
  String get engineeringExecutableHelp;

  /// Engineer daemon page: status when the daemon is not running
  ///
  /// In en, this message translates to:
  /// **'File access is off'**
  String get engineeringDaemonNotRunning;

  /// Engineer daemon page: status when the daemon runs but is not paired
  ///
  /// In en, this message translates to:
  /// **'On, not paired'**
  String get engineeringDaemonRunningNotPaired;

  /// Engineer daemon page: status when the daemon is paired to another server than the app
  ///
  /// In en, this message translates to:
  /// **'On, paired to a different server'**
  String get engineeringDaemonRunningOtherServer;

  /// Engineer daemon page: status when the daemon is paired and connected
  ///
  /// In en, this message translates to:
  /// **'On'**
  String get engineeringDaemonRunningPaired;

  /// Engineer daemon page: status while the daemon reconnects to the backend
  ///
  /// In en, this message translates to:
  /// **'On, reconnecting...'**
  String get engineeringDaemonReconnecting;

  /// Engineer daemon page: status when the daemon is too old to report its connection
  ///
  /// In en, this message translates to:
  /// **'On, but too old to say whether it is connected. Update AURA.'**
  String get engineeringDaemonPairedUpdateNeeded;

  /// Engineer daemon page: the backend URL the daemon is paired to
  ///
  /// In en, this message translates to:
  /// **'Backend: {url}'**
  String engineeringDaemonBackend(String url);

  /// Engineer daemon page: warning when the daemon is paired to a different server
  ///
  /// In en, this message translates to:
  /// **'This app is signed in to {url}. Pair again to move the daemon there.'**
  String engineeringDaemonOtherServerNote(String url);

  /// Engineer daemon page: button to start the daemon
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get engineeringDaemonStart;

  /// Engineer daemon page: button to stop the daemon
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get engineeringDaemonStop;

  /// Engineer daemon page: button to pair again with the current server
  ///
  /// In en, this message translates to:
  /// **'Pair again'**
  String get engineeringPairAgain;

  /// Engineer daemon page: card title listing granted folders
  ///
  /// In en, this message translates to:
  /// **'Workspace roots'**
  String get engineeringWorkspaceRoots;

  /// Engineer daemon page: empty state for granted folders
  ///
  /// In en, this message translates to:
  /// **'No folders shared yet. AURA can\'t read or write anything on this computer until you add one.'**
  String get engineeringNoRoots;

  /// Engineer daemon page: what a trusted granted folder allows. Must not promise confinement (D-06, UX-04)
  ///
  /// In en, this message translates to:
  /// **'Trusted -- the agent\'s commands run without asking, as you, and can reach anything your account can. Paths outside this folder, any git push, and code run from a string (sh -c, eval, python -c, piping into a shell) ask first.'**
  String get engineeringRootTrusted;

  /// Engineer daemon page: what an untrusted granted folder allows; other commands are queued for approval, not dropped
  ///
  /// In en, this message translates to:
  /// **'Untrusted -- read-only commands run; anything else asks you first'**
  String get engineeringRootUntrusted;

  /// Engineer daemon page: tooltip to browse a granted folder
  ///
  /// In en, this message translates to:
  /// **'Browse'**
  String get engineeringBrowse;

  /// Engineer daemon page: card title for the live daemon log
  ///
  /// In en, this message translates to:
  /// **'Daemon output'**
  String get engineeringDaemonOutput;

  /// Engineer daemon page: note shown when the daemon was not started by this app
  ///
  /// In en, this message translates to:
  /// **'Live output is only available for a daemon this app started -- pointing at one already running elsewhere still works for everything else on this page.'**
  String get engineeringNoLogsNote;

  /// Host file browser: button to leave the file view
  ///
  /// In en, this message translates to:
  /// **'Back to file list'**
  String get engineeringBackToFileList;

  /// Host file browser: note when a file preview was truncated
  ///
  /// In en, this message translates to:
  /// **'File is larger than this preview shows.'**
  String get engineeringFileTruncated;

  /// Host file browser: error when a folder could not be listed
  ///
  /// In en, this message translates to:
  /// **'Could not read this directory: {error}'**
  String engineeringReadDirFailed(String error);

  /// Host file browser: empty folder state
  ///
  /// In en, this message translates to:
  /// **'This folder is empty.'**
  String get engineeringFolderEmpty;

  /// GitHub connection page: snackbar when the browser could not open
  ///
  /// In en, this message translates to:
  /// **'Could not open the browser to connect GitHub.'**
  String get engineeringGithubBrowserFailed;

  /// GitHub connection page: snackbar after disconnecting
  ///
  /// In en, this message translates to:
  /// **'GitHub disconnected.'**
  String get engineeringGithubDisconnected;

  /// GitHub connection page: status title when connected but the login is unknown
  ///
  /// In en, this message translates to:
  /// **'Connected as a GitHub account'**
  String get engineeringGithubConnectedUnknown;

  /// GitHub connection page: status title naming the connected GitHub login
  ///
  /// In en, this message translates to:
  /// **'Connected as {login}'**
  String engineeringGithubConnectedAs(String login);

  /// GitHub connection page: status title when nothing is connected
  ///
  /// In en, this message translates to:
  /// **'No GitHub account connected'**
  String get engineeringGithubNotConnected;

  /// GitHub connection page: when the account was connected; date is already formatted
  ///
  /// In en, this message translates to:
  /// **'Connected {date}'**
  String engineeringGithubConnectedAt(String date);

  /// GitHub connection page: explanation while connected
  ///
  /// In en, this message translates to:
  /// **'The engineer agent can read and write exactly the repositories you granted when you installed the GitHub App. Disconnecting only removes what AURA can use -- it does not revoke the app on github.com.'**
  String get engineeringGithubConnectedBody;

  /// GitHub connection page: explanation while not connected
  ///
  /// In en, this message translates to:
  /// **'Connect your own GitHub account so the engineer agent (opening PRs, reading issues, committing files) acts on the repositories you choose.'**
  String get engineeringGithubDisconnectedBody;

  /// GitHub connection page: button to disconnect
  ///
  /// In en, this message translates to:
  /// **'Disconnect GitHub'**
  String get engineeringGithubDisconnect;

  /// GitHub connection page: button to connect
  ///
  /// In en, this message translates to:
  /// **'Connect GitHub'**
  String get engineeringGithubConnect;

  /// Engineer history page: app bar action tooltip opening the desktop daemon page
  ///
  /// In en, this message translates to:
  /// **'Desktop daemon'**
  String get engineeringDesktopDaemonTooltip;

  /// Engineer history page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No engineer runs yet'**
  String get engineeringNoRunsTitle;

  /// Engineer history page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Ask the Engineer agent to open a PR or run a command, and it will show up here.'**
  String get engineeringNoRunsMessage;

  /// Engineer history: run label for opening a draft pull request
  ///
  /// In en, this message translates to:
  /// **'Opened draft PR'**
  String get engineeringToolOpenedDraftPr;

  /// Engineer history: run label for committing files on GitHub
  ///
  /// In en, this message translates to:
  /// **'Committed files'**
  String get engineeringToolCommittedFiles;

  /// Engineer history: run label for creating a branch
  ///
  /// In en, this message translates to:
  /// **'Created branch'**
  String get engineeringToolCreatedBranch;

  /// Engineer history: run label for writing a file
  ///
  /// In en, this message translates to:
  /// **'Wrote file'**
  String get engineeringToolWroteFile;

  /// Engineer history: run label for editing a file
  ///
  /// In en, this message translates to:
  /// **'Edited file'**
  String get engineeringToolEditedFile;

  /// Engineer history: run label for running a command
  ///
  /// In en, this message translates to:
  /// **'Ran command'**
  String get engineeringToolRanCommand;

  /// Engineer history: run label for a git commit
  ///
  /// In en, this message translates to:
  /// **'Committed'**
  String get engineeringToolCommitted;

  /// Engineer history: run label for checking out a branch
  ///
  /// In en, this message translates to:
  /// **'Switched branch'**
  String get engineeringToolSwitchedBranch;

  /// Engineer history: run label for diffing the sandbox
  ///
  /// In en, this message translates to:
  /// **'Diffed sandbox'**
  String get engineeringToolDiffedSandbox;

  /// Engineer history: run status word (pending)
  ///
  /// In en, this message translates to:
  /// **'pending'**
  String get engineeringRunStatusPending;

  /// Engineer history: run status word (succeeded)
  ///
  /// In en, this message translates to:
  /// **'succeeded'**
  String get engineeringRunStatusSucceeded;

  /// Engineer history: run status word (failed)
  ///
  /// In en, this message translates to:
  /// **'failed'**
  String get engineeringRunStatusFailed;

  /// Engineer history: run detail status line
  ///
  /// In en, this message translates to:
  /// **'Status: {status}'**
  String engineeringRunStatus(String status);

  /// Engineer history: run detail branch line
  ///
  /// In en, this message translates to:
  /// **'Branch: {branch}'**
  String engineeringRunBranch(String branch);

  /// Engineer history: run detail commit line
  ///
  /// In en, this message translates to:
  /// **'Commit: {sha}'**
  String engineeringRunCommit(String sha);

  /// Engineer history: tooltip to copy the PR link
  ///
  /// In en, this message translates to:
  /// **'Copy link'**
  String get engineeringCopyLink;

  /// Engineer history: snackbar after copying the PR link
  ///
  /// In en, this message translates to:
  /// **'Link copied'**
  String get engineeringLinkCopied;

  /// Engineer history: heading over a run transcript or diff
  ///
  /// In en, this message translates to:
  /// **'Output'**
  String get engineeringRunOutput;

  /// Automations page: title
  ///
  /// In en, this message translates to:
  /// **'AURA Automations'**
  String get automationsTitle;

  /// Automations page: subtitle
  ///
  /// In en, this message translates to:
  /// **'Extract tasks from emails and issues, generate workspace structures'**
  String get automationsSubtitle;

  /// Automations page: Gmail tab label
  ///
  /// In en, this message translates to:
  /// **'Gmail Inbox Analyzer'**
  String get automationsTabGmail;

  /// Automations page: GitHub tab label
  ///
  /// In en, this message translates to:
  /// **'GitHub Issue Importer'**
  String get automationsTabGithub;

  /// Automations page: Drive tab label
  ///
  /// In en, this message translates to:
  /// **'Drive Workspace Builder'**
  String get automationsTabDrive;

  /// Automations Gmail tab: title shown for a mock developer profile
  ///
  /// In en, this message translates to:
  /// **'Live Gmail Integration Unavailable'**
  String get automationsGmailUnavailableTitle;

  /// Automations Gmail tab: body shown for a mock developer profile
  ///
  /// In en, this message translates to:
  /// **'You are signed in via a mock developer profile. Real unread emails can only be fetched when logged in with a real Google Account.'**
  String get automationsGmailUnavailableBody;

  /// Automations Gmail tab: section title
  ///
  /// In en, this message translates to:
  /// **'Recent Unread Emails'**
  String get automationsGmailRecentUnread;

  /// Automations Gmail tab: button to fetch unread emails
  ///
  /// In en, this message translates to:
  /// **'Fetch Unread'**
  String get automationsGmailFetchUnread;

  /// Automations Gmail tab: loading text
  ///
  /// In en, this message translates to:
  /// **'Fetching...'**
  String get automationsGmailFetching;

  /// Automations Gmail tab: empty state
  ///
  /// In en, this message translates to:
  /// **'No unread emails loaded. Click Fetch.'**
  String get automationsGmailEmpty;

  /// Automations Gmail tab: email sender line
  ///
  /// In en, this message translates to:
  /// **'From: {sender}'**
  String automationsGmailFrom(String sender);

  /// Automations Gmail tab: button to analyze an email with AI
  ///
  /// In en, this message translates to:
  /// **'AI Analyze'**
  String get automationsGmailAnalyze;

  /// Automations Gmail tab: analysed email category chip; category comes from the server
  ///
  /// In en, this message translates to:
  /// **'Category: {category}'**
  String automationsGmailCategory(String category);

  /// Automations Gmail tab: urgency chip for high urgency
  ///
  /// In en, this message translates to:
  /// **'URGENT'**
  String get automationsGmailUrgent;

  /// Automations Gmail tab: urgency chip for low urgency
  ///
  /// In en, this message translates to:
  /// **'Low Urgency'**
  String get automationsGmailLowUrgency;

  /// Automations Gmail tab: heading over the AI summary
  ///
  /// In en, this message translates to:
  /// **'AI Summary'**
  String get automationsGmailAiSummary;

  /// Automations Gmail tab: heading over extracted action items
  ///
  /// In en, this message translates to:
  /// **'Action Items Extracted'**
  String get automationsGmailActionItems;

  /// Automations Gmail tab: suggested due date of an action item; date is already formatted
  ///
  /// In en, this message translates to:
  /// **'Suggested Deadline: {date}'**
  String automationsGmailSuggestedDeadline(String date);

  /// Automations Gmail tab: tooltip to import an action item as a task
  ///
  /// In en, this message translates to:
  /// **'Import as AURA Task'**
  String get automationsGmailImportTask;

  /// Automations Gmail tab: snackbar after importing a task
  ///
  /// In en, this message translates to:
  /// **'Imported task: {title}'**
  String automationsGmailImportedTask(String title);

  /// Automations Gmail tab: snackbar when fetching emails failed
  ///
  /// In en, this message translates to:
  /// **'Gmail Fetch Error: {error}'**
  String automationsGmailFetchError(String error);

  /// Automations Gmail tab: snackbar when analysing an email failed
  ///
  /// In en, this message translates to:
  /// **'Analysis failed: {error}'**
  String automationsGmailAnalysisFailed(String error);

  /// Automations Gmail tab: placeholder for an email with no subject
  ///
  /// In en, this message translates to:
  /// **'No Subject'**
  String get automationsGmailNoSubject;

  /// Automations Gmail tab: placeholder for an email with no sender
  ///
  /// In en, this message translates to:
  /// **'Unknown Sender'**
  String get automationsGmailUnknownSender;

  /// Automations GitHub tab: card title
  ///
  /// In en, this message translates to:
  /// **'GitHub Integration Setup'**
  String get automationsGithubSetup;

  /// Automations GitHub tab: label of the personal access token field
  ///
  /// In en, this message translates to:
  /// **'GitHub PAT (Personal Access Token)'**
  String get automationsGithubPatLabel;

  /// Automations GitHub tab: label of the owner/repo field
  ///
  /// In en, this message translates to:
  /// **'Repository Path'**
  String get automationsGithubRepoLabel;

  /// Automations GitHub tab: button to load open issues
  ///
  /// In en, this message translates to:
  /// **'Load Repo Issues'**
  String get automationsGithubLoadIssues;

  /// Automations GitHub tab: loading text
  ///
  /// In en, this message translates to:
  /// **'Loading GitHub Board...'**
  String get automationsGithubLoading;

  /// Automations GitHub tab: empty state
  ///
  /// In en, this message translates to:
  /// **'No open issues loaded.'**
  String get automationsGithubEmpty;

  /// Automations GitHub tab: button to analyse an issue into subtasks
  ///
  /// In en, this message translates to:
  /// **'Extract Subtasks'**
  String get automationsGithubExtractSubtasks;

  /// Automations GitHub tab: complexity chip; value comes from the server
  ///
  /// In en, this message translates to:
  /// **'Complexity: {complexity}'**
  String automationsGithubComplexity(String complexity);

  /// Automations GitHub tab: priority chip; value comes from the server
  ///
  /// In en, this message translates to:
  /// **'Priority: {priority}'**
  String automationsGithubPriority(String priority);

  /// Automations GitHub tab: heading over the issue summary
  ///
  /// In en, this message translates to:
  /// **'Issue Summary'**
  String get automationsGithubIssueSummary;

  /// Automations GitHub tab: heading over extracted coding tasks
  ///
  /// In en, this message translates to:
  /// **'Extracted Coding Tasks'**
  String get automationsGithubCodingTasks;

  /// Automations GitHub tab: snackbar after importing a coding task
  ///
  /// In en, this message translates to:
  /// **'Imported coding task!'**
  String get automationsGithubImported;

  /// Automations GitHub tab: validation error when the token is missing
  ///
  /// In en, this message translates to:
  /// **'Please provide both GitHub PAT and Repository Path.'**
  String get automationsGithubMissingInput;

  /// Automations GitHub tab: validation error for a bad repository path. The translation must keep the literal text owner/repo (the snackbar colour depends on it)
  ///
  /// In en, this message translates to:
  /// **'Repository Path must be in \'owner/repo\' format (e.g., owner/AURA-AI).'**
  String get automationsGithubRepoFormat;

  /// Automations GitHub tab: snackbar when loading issues failed
  ///
  /// In en, this message translates to:
  /// **'GitHub fetch failed: {error}'**
  String automationsGithubFetchFailed(String error);

  /// Automations GitHub tab: snackbar when analysing an issue failed
  ///
  /// In en, this message translates to:
  /// **'Issue analysis failed: {error}'**
  String automationsGithubAnalysisFailed(String error);

  /// Automations Drive tab: title shown for a mock developer profile
  ///
  /// In en, this message translates to:
  /// **'Google Drive Workspace Creation Unavailable'**
  String get automationsDriveUnavailableTitle;

  /// Automations Drive tab: body shown for a mock developer profile
  ///
  /// In en, this message translates to:
  /// **'You are signed in via a mock developer profile. Drive workspace directories can only be generated when logged in with a real Google Account.'**
  String get automationsDriveUnavailableBody;

  /// Automations Drive tab: card title
  ///
  /// In en, this message translates to:
  /// **'Drive Project Workspace Generator'**
  String get automationsDriveGeneratorTitle;

  /// Automations Drive tab: card description
  ///
  /// In en, this message translates to:
  /// **'Enter project details. AURA will generate a Google Drive folder and populate it with a structured Markdown project outline document.'**
  String get automationsDriveGeneratorBody;

  /// Automations Drive tab: project name field label
  ///
  /// In en, this message translates to:
  /// **'Project Name'**
  String get automationsDriveProjectName;

  /// Automations Drive tab: project name field hint
  ///
  /// In en, this message translates to:
  /// **'e.g. Freelance Mobile App'**
  String get automationsDriveProjectNameHint;

  /// Automations Drive tab: project description field label
  ///
  /// In en, this message translates to:
  /// **'Project Description / Outline'**
  String get automationsDriveProjectDescription;

  /// Automations Drive tab: project description field hint
  ///
  /// In en, this message translates to:
  /// **'Describe details to generate template plan'**
  String get automationsDriveProjectDescriptionHint;

  /// Automations Drive tab: button to create the Drive workspace
  ///
  /// In en, this message translates to:
  /// **'Generate Drive Workspace'**
  String get automationsDriveGenerate;

  /// Automations Drive tab: title over the progress log
  ///
  /// In en, this message translates to:
  /// **'Automation Activity Console'**
  String get automationsDriveConsole;

  /// Automations Drive tab: first progress log line
  ///
  /// In en, this message translates to:
  /// **'Initializing project workspace folders...'**
  String get automationsDriveInitializing;

  /// Automations Drive tab: progress log line when creation failed
  ///
  /// In en, this message translates to:
  /// **'Workspace creation failed: {error}'**
  String automationsDriveFailed(String error);

  /// Automations Drive tab: progress log line while asking for Drive access
  ///
  /// In en, this message translates to:
  /// **'Requesting Drive storage permissions...'**
  String get automationsDriveRequestingPermissions;

  /// Automations Drive tab: progress log line after connecting to Drive
  ///
  /// In en, this message translates to:
  /// **'Established connection with Google Drive.'**
  String get automationsDriveConnected;

  /// Automations Drive tab: progress log line after the folder is created; name is the folder name as created on Drive
  ///
  /// In en, this message translates to:
  /// **'Created Folder: {name}'**
  String automationsDriveCreatedFolder(String name);

  /// Automations Drive tab: progress log line after the plan document is created; name is the document name as created on Drive
  ///
  /// In en, this message translates to:
  /// **'Created document: {name}'**
  String automationsDriveCreatedDocument(String name);

  /// Automations Drive tab: last progress log line on success
  ///
  /// In en, this message translates to:
  /// **'Drive Workspace generated successfully!'**
  String get automationsDriveDone;

  /// Finance page: title
  ///
  /// In en, this message translates to:
  /// **'Finance Ledger'**
  String get financeTitle;

  /// Finance page: subtitle
  ///
  /// In en, this message translates to:
  /// **'Track incomes, expenses, and analyze financial distributions'**
  String get financeSubtitle;

  /// Finance summary card: balance title
  ///
  /// In en, this message translates to:
  /// **'Balance'**
  String get financeBalance;

  /// Finance: income label (summary card, chart axis, type chip)
  ///
  /// In en, this message translates to:
  /// **'Income'**
  String get financeIncome;

  /// Finance summary card: total expenses title
  ///
  /// In en, this message translates to:
  /// **'Expenses'**
  String get financeExpenses;

  /// Finance charts: pie chart title
  ///
  /// In en, this message translates to:
  /// **'Expenses by Category'**
  String get financeExpensesByCategory;

  /// Finance charts: empty pie chart
  ///
  /// In en, this message translates to:
  /// **'No expenses logged'**
  String get financeNoExpenses;

  /// Finance charts: bar chart title
  ///
  /// In en, this message translates to:
  /// **'Income vs Expense'**
  String get financeIncomeVsExpense;

  /// Finance: expense label (chart axis, type chip)
  ///
  /// In en, this message translates to:
  /// **'Expense'**
  String get financeExpense;

  /// Finance form: card title
  ///
  /// In en, this message translates to:
  /// **'Log Transaction'**
  String get financeLogTransaction;

  /// Finance form: amount field label; currency is the currency symbol
  ///
  /// In en, this message translates to:
  /// **'Amount ({currency})'**
  String financeAmountLabel(String currency);

  /// Finance form: category field label
  ///
  /// In en, this message translates to:
  /// **'Category'**
  String get financeCategory;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Food'**
  String get financeCategoryFood;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Studies'**
  String get financeCategoryStudies;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Freelance'**
  String get financeCategoryFreelance;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Housing'**
  String get financeCategoryHousing;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Entertainment'**
  String get financeCategoryEntertainment;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Utilities'**
  String get financeCategoryUtilities;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Transport'**
  String get financeCategoryTransport;

  /// Finance category name (display only; stored value stays English)
  ///
  /// In en, this message translates to:
  /// **'Other'**
  String get financeCategoryOther;

  /// Finance form: description field label
  ///
  /// In en, this message translates to:
  /// **'Description (Optional)'**
  String get financeDescriptionLabel;

  /// Finance form: description field hint
  ///
  /// In en, this message translates to:
  /// **'e.g. Weekly grocery shopping'**
  String get financeDescriptionHint;

  /// Finance form: date row title
  ///
  /// In en, this message translates to:
  /// **'Date'**
  String get financeDate;

  /// Finance form: snackbar after saving a transaction
  ///
  /// In en, this message translates to:
  /// **'Transaction logged successfully!'**
  String get financeLogged;

  /// Finance form: submit button
  ///
  /// In en, this message translates to:
  /// **'Submit Ledger Entry'**
  String get financeSubmit;

  /// Finance form: validation error for the amount
  ///
  /// In en, this message translates to:
  /// **'Please enter a valid positive amount.'**
  String get financeInvalidAmount;

  /// Finance form: validation error when no category is chosen
  ///
  /// In en, this message translates to:
  /// **'Please choose a category.'**
  String get financeChooseCategory;

  /// Finance history: card title
  ///
  /// In en, this message translates to:
  /// **'Recent Activities'**
  String get financeRecentActivities;

  /// Finance history: empty state
  ///
  /// In en, this message translates to:
  /// **'No activities recorded yet'**
  String get financeNoActivities;

  /// Finance history: snackbar after swiping a transaction away; entry is its description or category
  ///
  /// In en, this message translates to:
  /// **'Deleted entry: {entry}'**
  String financeDeletedEntry(String entry);

  /// Desktop IDE shell: screen-reader label of the scrim behind a floating panel
  ///
  /// In en, this message translates to:
  /// **'Close panel'**
  String get ideClosePanel;

  /// Desktop IDE activity bar: Explorer item label
  ///
  /// In en, this message translates to:
  /// **'Explorer'**
  String get ideActivityExplorer;

  /// Desktop IDE activity bar: Explorer item tooltip with its shortcut
  ///
  /// In en, this message translates to:
  /// **'Explorer (Ctrl+B)'**
  String get ideActivityExplorerTooltip;

  /// Desktop IDE activity bar: Source Control (Git) item label and tooltip
  ///
  /// In en, this message translates to:
  /// **'Source Control'**
  String get ideActivitySourceControl;

  /// Desktop IDE activity bar: opens the IDE's Settings view
  ///
  /// In en, this message translates to:
  /// **'Settings and sign out'**
  String get ideActivitySettings;

  /// Desktop IDE activity bar: connectors (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Connectors'**
  String get ideActivityConnectors;

  /// Desktop IDE activity bar: the testing view (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Test & Debug'**
  String get ideActivityTestAndDebug;

  /// Desktop IDE activity bar: search across files (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get ideActivitySearch;

  /// Desktop IDE activity bar: remote explorer (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Remote Explorer'**
  String get ideActivityRemoteExplorer;

  /// Desktop IDE activity bar: extensions (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Extensions'**
  String get ideActivityExtensions;

  /// Desktop IDE activity bar: the server's agent tasks (projects the Engineer is working on)
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get ideActivityTasks;

  /// Desktop IDE command palette: opens the Tasks panel
  ///
  /// In en, this message translates to:
  /// **'Show Tasks'**
  String get ideCmdShowTasks;

  /// Desktop IDE View menu entry: opens the Tasks panel
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get ideMenuTasks;

  /// Desktop IDE Tasks panel: header
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get ideTasksTitle;

  /// Desktop IDE Tasks panel: starts a project
  ///
  /// In en, this message translates to:
  /// **'New project'**
  String get ideTasksNew;

  /// Desktop IDE Tasks panel: opens the full Tasks page
  ///
  /// In en, this message translates to:
  /// **'Open all tasks'**
  String get ideTasksOpenAll;

  /// Desktop IDE Tasks panel: reloads the list
  ///
  /// In en, this message translates to:
  /// **'Refresh tasks'**
  String get ideTasksRefresh;

  /// Desktop IDE Tasks panel: nothing to show
  ///
  /// In en, this message translates to:
  /// **'No tasks yet. Start one with New project.'**
  String get ideTasksEmpty;

  /// Desktop IDE activity bar: screen-reader label of Tasks when its badge counts the tasks waiting for the person
  ///
  /// In en, this message translates to:
  /// **'Tasks, {count, plural, =1{1 waiting for you} other{{count} waiting for you}}'**
  String ideActivityTasksBadge(int count);

  /// Desktop IDE Tasks panel: tasks saved on this device that have not been sent yet
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 task is waiting to send.} other{{count} tasks are waiting to send.}} Open all tasks to see them.'**
  String ideTasksUnsent(int count);

  /// Desktop IDE activity bar: screen-reader label of Source Control when its badge counts changed files plus agent tasks
  ///
  /// In en, this message translates to:
  /// **'Source Control, {count, plural, =1{1 pending item} other{{count} pending items}}'**
  String ideActivitySourceControlBadge(int count);

  /// Desktop IDE Explorer: header of the symbol outline section (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Outline'**
  String get ideExplorerOutline;

  /// Desktop IDE Explorer: header of the file history section (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Timeline'**
  String get ideExplorerTimeline;

  /// Desktop IDE bottom panel: forwarded ports tab (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Ports'**
  String get ideBottomPorts;

  /// Desktop IDE bottom panel: comments tab (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Comments'**
  String get ideBottomComments;

  /// Desktop IDE empty editor: beside the keyboard shortcut that opens the chat
  ///
  /// In en, this message translates to:
  /// **'Code with Agent'**
  String get ideEmptyCodeWithAgent;

  /// Desktop IDE bottom panel: Terminal tab
  ///
  /// In en, this message translates to:
  /// **'Terminal'**
  String get ideBottomTerminal;

  /// Desktop IDE bottom panel: Output tab
  ///
  /// In en, this message translates to:
  /// **'Output'**
  String get ideBottomOutput;

  /// Desktop IDE bottom panel: Problems tab with the number of problems
  ///
  /// In en, this message translates to:
  /// **'Problems ({count})'**
  String ideBottomProblemsCount(int count);

  /// Desktop IDE bottom panel: Problems tab with no problems
  ///
  /// In en, this message translates to:
  /// **'Problems'**
  String get ideBottomProblems;

  /// Desktop IDE bottom panel: Debug Console tab
  ///
  /// In en, this message translates to:
  /// **'Debug Console'**
  String get ideBottomDebugConsole;

  /// Desktop IDE command palette: why a command is disabled
  ///
  /// In en, this message translates to:
  /// **'No workspace is open'**
  String get ideCmdNoWorkspace;

  /// Desktop IDE command palette: why a command is disabled
  ///
  /// In en, this message translates to:
  /// **'No file is open'**
  String get ideCmdNoFileOpen;

  /// Desktop IDE command palette: group heading for file commands
  ///
  /// In en, this message translates to:
  /// **'File'**
  String get ideCmdGroupFile;

  /// Desktop IDE command palette: group heading for layout commands
  ///
  /// In en, this message translates to:
  /// **'View'**
  String get ideCmdGroupView;

  /// Desktop IDE command palette: Quick Open command
  ///
  /// In en, this message translates to:
  /// **'Go to File...'**
  String get ideCmdGoToFile;

  /// Desktop IDE command palette: save command
  ///
  /// In en, this message translates to:
  /// **'Save File'**
  String get ideCmdSaveFile;

  /// Desktop IDE command palette: why Save File is disabled
  ///
  /// In en, this message translates to:
  /// **'No unsaved changes'**
  String get ideCmdNoUnsavedChanges;

  /// Desktop IDE command palette: close the active tab
  ///
  /// In en, this message translates to:
  /// **'Close Editor'**
  String get ideCmdCloseEditor;

  /// Desktop IDE command palette
  ///
  /// In en, this message translates to:
  /// **'Show Explorer'**
  String get ideCmdShowExplorer;

  /// Desktop IDE command palette
  ///
  /// In en, this message translates to:
  /// **'Show Source Control'**
  String get ideCmdShowSourceControl;

  /// Desktop IDE command palette: opens Source Control, which holds the Agent tasks section
  ///
  /// In en, this message translates to:
  /// **'Show Agent Tasks'**
  String get ideCmdShowAgentTasks;

  /// Desktop IDE: tooltip on a greyed control whose feature is not built yet
  ///
  /// In en, this message translates to:
  /// **'Not available yet'**
  String get ideNotAvailableYet;

  /// Desktop IDE command palette: opens the IDE's Settings view
  ///
  /// In en, this message translates to:
  /// **'Open Settings'**
  String get ideCmdOpenSettings;

  /// Desktop IDE command palette: toggle the primary sidebar (currently shown)
  ///
  /// In en, this message translates to:
  /// **'Hide Side Bar'**
  String get ideCmdHideSidebar;

  /// Desktop IDE command palette: toggle the primary sidebar (currently hidden)
  ///
  /// In en, this message translates to:
  /// **'Show Side Bar'**
  String get ideCmdShowSidebar;

  /// Desktop IDE command palette: toggle the bottom panel (currently shown)
  ///
  /// In en, this message translates to:
  /// **'Hide Panel'**
  String get ideCmdHidePanel;

  /// Desktop IDE command palette: toggle the bottom panel (currently hidden)
  ///
  /// In en, this message translates to:
  /// **'Show Panel'**
  String get ideCmdShowPanel;

  /// Desktop IDE command palette: open the panel and focus the terminal
  ///
  /// In en, this message translates to:
  /// **'Focus Terminal'**
  String get ideCmdFocusTerminal;

  /// Desktop IDE command palette: toggle the agent panel (currently shown)
  ///
  /// In en, this message translates to:
  /// **'Hide AURA Agent'**
  String get ideCmdHideAgent;

  /// Desktop IDE command palette: toggle the agent panel (currently hidden)
  ///
  /// In en, this message translates to:
  /// **'Show AURA Agent'**
  String get ideCmdShowAgent;

  /// Desktop IDE command palette: ask AURA for an inline code completion at the cursor
  ///
  /// In en, this message translates to:
  /// **'Request Inline Completion'**
  String get ideCmdInlineCompletion;

  /// Desktop IDE command palette: refresh Git status
  ///
  /// In en, this message translates to:
  /// **'Refresh Source Control'**
  String get ideCmdRefreshSourceControl;

  /// Desktop IDE command palette: go back to AURA's Today page
  ///
  /// In en, this message translates to:
  /// **'Leave IDE (Open Today)'**
  String get ideCmdLeaveIde;

  /// Desktop IDE status bar: no Git branch (no repo yet, or detached HEAD)
  ///
  /// In en, this message translates to:
  /// **'No branch'**
  String get ideStatusNoBranch;

  /// Desktop IDE status bar: host daemon unreachable
  ///
  /// In en, this message translates to:
  /// **'File access is off'**
  String get ideStatusHostNotRunning;

  /// Desktop IDE status bar: host daemon running but not paired
  ///
  /// In en, this message translates to:
  /// **'File access not paired'**
  String get ideStatusHostNotPaired;

  /// Desktop IDE status bar: host daemon paired to another backend
  ///
  /// In en, this message translates to:
  /// **'File access is paired to a different server. Pair it again.'**
  String get ideStatusHostOtherServer;

  /// Desktop IDE status bar: host daemon connected
  ///
  /// In en, this message translates to:
  /// **'File access is on'**
  String get ideStatusHostConnected;

  /// Desktop IDE status bar: host daemon reconnecting to the backend
  ///
  /// In en, this message translates to:
  /// **'Reconnecting to server...'**
  String get ideStatusReconnecting;

  /// Desktop IDE status bar: daemon too old to report its connection
  ///
  /// In en, this message translates to:
  /// **'File access is on, but too old to say more. Update AURA.'**
  String get ideStatusHostUnknown;

  /// Desktop IDE status bar: number of agent actions waiting for approval
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 pending approval} other{{count} pending approvals}}'**
  String ideStatusPendingApprovals(int count);

  /// Desktop IDE status bar: tooltip when the update channel was rolled back
  ///
  /// In en, this message translates to:
  /// **'This version was rolled back to {version}'**
  String ideStatusRolledBackTooltip(String version);

  /// Desktop IDE status bar: tooltip when an update is available
  ///
  /// In en, this message translates to:
  /// **'AURA {version} is available'**
  String ideStatusUpdateAvailableTooltip(String version);

  /// Desktop IDE status bar: rollback offer
  ///
  /// In en, this message translates to:
  /// **'Roll back to {version}'**
  String ideStatusRollBackTo(String version);

  /// Desktop IDE status bar: the update channel could not be checked (tap to retry)
  ///
  /// In en, this message translates to:
  /// **'Update check failed'**
  String get ideStatusUpdateCheckFailed;

  /// Desktop IDE status bar: tooltip on a failed update check; reason is the error, untranslated
  ///
  /// In en, this message translates to:
  /// **'AURA could not check for updates: {reason}. Tap to try again.'**
  String ideStatusUpdateCheckFailedTooltip(String reason);

  /// Desktop IDE status bar: update offer
  ///
  /// In en, this message translates to:
  /// **'Update to {version}'**
  String ideStatusUpdateTo(String version);

  /// Desktop IDE status bar: cursor line and column
  ///
  /// In en, this message translates to:
  /// **'Ln {line}, Col {column}'**
  String ideStatusLineColumn(int line, int column);

  /// Desktop IDE status bar: the file mixes LF/CRLF/CR line endings
  ///
  /// In en, this message translates to:
  /// **'Mixed'**
  String get ideStatusLineEndingMixed;

  /// Desktop IDE status bar: tooltip and screen reader label of the branch item
  ///
  /// In en, this message translates to:
  /// **'{branch}, open Source Control'**
  String ideStatusBranchTooltip(String branch);

  /// Desktop IDE status bar: tooltip and screen reader label of the error and warning counts
  ///
  /// In en, this message translates to:
  /// **'{errors, plural, =1{1 error} other{{errors} errors}}, {warnings, plural, =1{1 warning} other{{warnings} warnings}}'**
  String ideStatusProblems(int errors, int warnings);

  /// Desktop IDE status bar: tooltip of the error and warning counts when no scan of the open folder has succeeded
  ///
  /// In en, this message translates to:
  /// **'Not checked yet'**
  String get ideStatusProblemsUnchecked;

  /// Desktop IDE status bar: indentation settings (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Tab Settings'**
  String get ideStatusTabSettings;

  /// Desktop IDE status bar: the open file is of no known language
  ///
  /// In en, this message translates to:
  /// **'Plain Text'**
  String get ideStatusPlainText;

  /// Desktop IDE status bar: opens the account settings. A product name
  ///
  /// In en, this message translates to:
  /// **'AURA'**
  String get ideStatusAccount;

  /// Desktop IDE status bar: the bell and the title of what it opens
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get ideStatusNotifications;

  /// Desktop IDE status bar: the bell has nothing to list
  ///
  /// In en, this message translates to:
  /// **'No new notifications'**
  String get ideStatusNoNotifications;

  /// Desktop update dialog title (rollback)
  ///
  /// In en, this message translates to:
  /// **'Roll back to AURA {version}?'**
  String ideUpdateRollbackTitle(String version);

  /// Desktop update dialog title
  ///
  /// In en, this message translates to:
  /// **'Update to AURA {version}?'**
  String ideUpdateTitle(String version);

  /// Desktop update dialog body on Windows (rollback)
  ///
  /// In en, this message translates to:
  /// **'This version has been rolled back. AURA will close, install {version} and reopen. Unsaved changes are kept and restored.'**
  String ideUpdateWindowsRollbackBody(String version);

  /// Desktop update dialog body on Windows
  ///
  /// In en, this message translates to:
  /// **'AURA will close, install {version} and reopen. Unsaved changes are kept and restored.'**
  String ideUpdateWindowsBody(String version);

  /// Desktop update dialog body on Linux
  ///
  /// In en, this message translates to:
  /// **'Download AURA {version} for Linux in your browser.'**
  String ideUpdateLinuxBody(String version);

  /// Desktop IDE: decline button in the update and grant-access dialogs
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get ideNotNow;

  /// Desktop update dialog: confirm button on Windows
  ///
  /// In en, this message translates to:
  /// **'Install and restart'**
  String get ideUpdateInstallRestart;

  /// Desktop update dialog: confirm button on Linux
  ///
  /// In en, this message translates to:
  /// **'Download'**
  String get ideUpdateDownload;

  /// Desktop update: progress dialog
  ///
  /// In en, this message translates to:
  /// **'Downloading the update...'**
  String get ideUpdateDownloading;

  /// Desktop update: error snackbar when the installer fails its checksum
  ///
  /// In en, this message translates to:
  /// **'The download did not match the release checksum and was deleted. Nothing was installed.'**
  String get ideUpdateChecksumFailed;

  /// Desktop update: error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not update: {error}'**
  String ideUpdateFailed(String error);

  /// Desktop IDE: title of the dialog listing agent actions waiting for approval
  ///
  /// In en, this message translates to:
  /// **'Pending Approvals'**
  String get idePendingApprovalsTitle;

  /// Desktop IDE approvals dialog: how many files a pending write touches, and in which workspace root
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file in {root}} other{{count} files in {root}}}'**
  String ideApprovalFilesInRoot(int count, String root);

  /// Desktop IDE approvals dialog: how many files a pending write touches
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file} other{{count} files}}'**
  String ideApprovalFiles(int count);

  /// Desktop IDE approvals dialog: approve button
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get ideApprove;

  /// Explorer / workspace pages: dialog title asking to grant the folder to the host daemon
  ///
  /// In en, this message translates to:
  /// **'Share this folder with AURA?'**
  String get explorerGrantTitle;

  /// Explorer: grant-access dialog body
  ///
  /// In en, this message translates to:
  /// **'AURA will be able to read and write files in \"{root}\".'**
  String explorerGrantBody(String root);

  /// Explorer / workspace pages: confirm button and inline link that grants folder access to the host daemon
  ///
  /// In en, this message translates to:
  /// **'Share'**
  String get explorerGrant;

  /// Explorer: snackbar after granting access
  ///
  /// In en, this message translates to:
  /// **'Folder shared'**
  String get explorerAccessGranted;

  /// Explorer / workspace pages: error snackbar when granting a root fails
  ///
  /// In en, this message translates to:
  /// **'Could not share the folder: {error}'**
  String explorerGrantFailed(String error);

  /// Explorer toolbar: badge when the host daemon is not connected
  ///
  /// In en, this message translates to:
  /// **'File access is off'**
  String get explorerHostOffline;

  /// Explorer: empty state title
  ///
  /// In en, this message translates to:
  /// **'No workspace open'**
  String get explorerNoWorkspaceTitle;

  /// Explorer: empty state message
  ///
  /// In en, this message translates to:
  /// **'Open a folder from the welcome page to browse its files here.'**
  String get explorerNoWorkspaceMessage;

  /// Explorer: error title when the folder is not granted to the host daemon
  ///
  /// In en, this message translates to:
  /// **'Workspace access required'**
  String get explorerAccessRequiredTitle;

  /// Explorer: error title when listing a folder fails
  ///
  /// In en, this message translates to:
  /// **'Failed to load directory'**
  String get explorerLoadFailedTitle;

  /// Explorer: error body when the folder is not granted
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t shared with AURA yet. Share it to browse it here and let AURA work in it.'**
  String get explorerAccessRequiredBody;

  /// Explorer: button that grants the workspace root
  ///
  /// In en, this message translates to:
  /// **'Share this folder'**
  String get explorerGrantAccess;

  /// Explorer listing error: folder not granted
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t shared with AURA.'**
  String get explorerOutsideGrantedRoots;

  /// Explorer / host file browser listing error: daemon unreachable
  ///
  /// In en, this message translates to:
  /// **'File access is off.'**
  String get explorerHostUnreachable;

  /// Explorer listing error
  ///
  /// In en, this message translates to:
  /// **'Directory not found'**
  String get explorerDirectoryNotFound;

  /// Explorer: delete confirmation title (folder)
  ///
  /// In en, this message translates to:
  /// **'Delete folder?'**
  String get explorerDeleteFolderTitle;

  /// Explorer: delete confirmation title (file)
  ///
  /// In en, this message translates to:
  /// **'Delete file?'**
  String get explorerDeleteFileTitle;

  /// Explorer: delete confirmation body (folder)
  ///
  /// In en, this message translates to:
  /// **'\"{name}\" and everything inside it will be permanently deleted.'**
  String explorerDeleteFolderBody(String name);

  /// Explorer: delete confirmation body (file)
  ///
  /// In en, this message translates to:
  /// **'\"{name}\" will be permanently deleted.'**
  String explorerDeleteFileBody(String name);

  /// Explorer: rename dialog title (folder)
  ///
  /// In en, this message translates to:
  /// **'Rename folder'**
  String get explorerRenameFolderTitle;

  /// Explorer: rename dialog title (file)
  ///
  /// In en, this message translates to:
  /// **'Rename file'**
  String get explorerRenameFileTitle;

  /// Explorer: rename dialog field label
  ///
  /// In en, this message translates to:
  /// **'New name'**
  String get explorerNewName;

  /// Explorer: rename dialog button and context-menu item
  ///
  /// In en, this message translates to:
  /// **'Rename'**
  String get explorerRename;

  /// Explorer: rename error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not rename: {error}'**
  String explorerRenameFailed(String error);

  /// Explorer: delete error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not delete: {error}'**
  String explorerDeleteFailed(String error);

  /// Explorer: new-file dialog title
  ///
  /// In en, this message translates to:
  /// **'New file'**
  String get explorerNewFileTitle;

  /// Explorer: new-file dialog field label
  ///
  /// In en, this message translates to:
  /// **'File name'**
  String get explorerFileName;

  /// Explorer / Git panel: create button in name dialogs
  ///
  /// In en, this message translates to:
  /// **'Create'**
  String get explorerCreate;

  /// Explorer: new-file error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not create file: {error}'**
  String explorerCreateFileFailed(String error);

  /// Explorer: new-folder dialog title
  ///
  /// In en, this message translates to:
  /// **'New folder'**
  String get explorerNewFolderTitle;

  /// Explorer: new-folder dialog field label
  ///
  /// In en, this message translates to:
  /// **'Folder name'**
  String get explorerFolderName;

  /// Explorer: new-folder error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not create folder: {error}'**
  String explorerCreateFolderFailed(String error);

  /// Explorer context menu: open file
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get explorerMenuOpen;

  /// Explorer context menu
  ///
  /// In en, this message translates to:
  /// **'Copy path'**
  String get explorerMenuCopyPath;

  /// Explorer context menu
  ///
  /// In en, this message translates to:
  /// **'Copy relative path'**
  String get explorerMenuCopyRelativePath;

  /// Explorer context menu: show in the OS file manager
  ///
  /// In en, this message translates to:
  /// **'Reveal in filesystem'**
  String get explorerMenuReveal;

  /// Explorer context menu
  ///
  /// In en, this message translates to:
  /// **'Open in Terminal'**
  String get explorerMenuOpenInTerminal;

  /// Explorer context menu: collapse folder
  ///
  /// In en, this message translates to:
  /// **'Collapse'**
  String get explorerMenuCollapse;

  /// Explorer context menu: expand folder
  ///
  /// In en, this message translates to:
  /// **'Expand'**
  String get explorerMenuExpand;

  /// Explorer context menu
  ///
  /// In en, this message translates to:
  /// **'New File'**
  String get explorerMenuNewFile;

  /// Explorer context menu
  ///
  /// In en, this message translates to:
  /// **'New Folder'**
  String get explorerMenuNewFolder;

  /// Explorer tree: subfolder not granted to the host daemon
  ///
  /// In en, this message translates to:
  /// **'Access required'**
  String get explorerAccessRequired;

  /// Explorer tree: subfolder listing failed
  ///
  /// In en, this message translates to:
  /// **'Failed to load'**
  String get explorerLoadFailed;

  /// Explorer tree: empty folder
  ///
  /// In en, this message translates to:
  /// **'Empty'**
  String get explorerEmpty;

  /// Explorer: snackbar after copying a path
  ///
  /// In en, this message translates to:
  /// **'Path copied'**
  String get explorerPathCopied;

  /// Explorer: snackbar where neither Explorer (Windows) nor xdg-open (Linux) can reveal a file
  ///
  /// In en, this message translates to:
  /// **'Reveal in filesystem is not supported on this platform'**
  String get explorerRevealUnsupported;

  /// Explorer: error snackbar
  ///
  /// In en, this message translates to:
  /// **'Could not open filesystem: {error}'**
  String explorerRevealFailed(String error);

  /// Git diff page: warning when the diff was cut short
  ///
  /// In en, this message translates to:
  /// **'Diff truncated -- view the full diff in a terminal.'**
  String get gitDiffTruncated;

  /// Git panel: merge branch picker title
  ///
  /// In en, this message translates to:
  /// **'Merge branch into current'**
  String get gitMergeDialogTitle;

  /// Git panel: remote-tracking branch entry
  ///
  /// In en, this message translates to:
  /// **'{name} (remote)'**
  String gitRemoteBranch(String name);

  /// Git panel: create-branch dialog title
  ///
  /// In en, this message translates to:
  /// **'Create branch'**
  String get gitCreateBranchTitle;

  /// Git panel: create-branch dialog field hint
  ///
  /// In en, this message translates to:
  /// **'Branch name'**
  String get gitBranchNameHint;

  /// Git panel: no workspace open
  ///
  /// In en, this message translates to:
  /// **'Open a workspace to use Source Control.'**
  String get gitNoWorkspace;

  /// Git panel: workspace not granted to the host daemon
  ///
  /// In en, this message translates to:
  /// **'Share this folder with AURA to use Source Control.'**
  String get gitGrantRequired;

  /// Git panel: fetch button tooltip
  ///
  /// In en, this message translates to:
  /// **'Fetch from all remotes'**
  String get gitFetchTooltip;

  /// Git panel: pull button tooltip
  ///
  /// In en, this message translates to:
  /// **'Pull (fast-forward only)'**
  String get gitPullTooltip;

  /// Git panel: push button tooltip
  ///
  /// In en, this message translates to:
  /// **'Push (follows your git configuration)'**
  String get gitPushTooltip;

  /// Git panel: merge button
  ///
  /// In en, this message translates to:
  /// **'Merge'**
  String get gitMerge;

  /// Git panel: new-branch button
  ///
  /// In en, this message translates to:
  /// **'Branch'**
  String get gitBranch;

  /// Git panel: commit message field hint
  ///
  /// In en, this message translates to:
  /// **'Commit message'**
  String get gitCommitMessageHint;

  /// Git panel: commit button while an operation runs
  ///
  /// In en, this message translates to:
  /// **'Working...'**
  String get gitWorking;

  /// Git panel: commit button
  ///
  /// In en, this message translates to:
  /// **'Commit'**
  String get gitCommit;

  /// Git panel: commit history section
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get gitHistory;

  /// Git panel: empty commit history
  ///
  /// In en, this message translates to:
  /// **'No commits loaded.'**
  String get gitNoCommits;

  /// Git panel: staged files section title
  ///
  /// In en, this message translates to:
  /// **'Staged Changes'**
  String get gitStagedChanges;

  /// Git panel: unstage every staged file
  ///
  /// In en, this message translates to:
  /// **'Unstage All'**
  String get gitUnstageAll;

  /// Git panel: unstage one file (tooltip)
  ///
  /// In en, this message translates to:
  /// **'Unstage'**
  String get gitUnstage;

  /// Git panel: unstaged files section title
  ///
  /// In en, this message translates to:
  /// **'Changes'**
  String get gitChanges;

  /// Git panel: stage every changed file
  ///
  /// In en, this message translates to:
  /// **'Stage All'**
  String get gitStageAll;

  /// Git panel: stage one file (tooltip)
  ///
  /// In en, this message translates to:
  /// **'Stage'**
  String get gitStage;

  /// Git panel: clean working tree
  ///
  /// In en, this message translates to:
  /// **'No changes.'**
  String get gitNoChanges;

  /// Git panel: branch selector when HEAD is detached
  ///
  /// In en, this message translates to:
  /// **'(detached HEAD)'**
  String get gitDetachedHead;

  /// Git panel: conflict banner
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file has merge conflicts} other{{count} files have merge conflicts}}'**
  String gitConflictCount(int count);

  /// Git panel: conflict banner button
  ///
  /// In en, this message translates to:
  /// **'Abort Merge'**
  String get gitAbortMerge;

  /// Git panel: stage a conflicted file as resolved
  ///
  /// In en, this message translates to:
  /// **'Mark Resolved'**
  String get gitMarkResolved;

  /// Git panel error: commit with nothing staged
  ///
  /// In en, this message translates to:
  /// **'Nothing is staged to commit.'**
  String get gitNothingStaged;

  /// Git panel error: Create branch refused because a local branch with that name exists
  ///
  /// In en, this message translates to:
  /// **'A branch named \"{branch}\" already exists. Choose another name, or switch to it from the branch list.'**
  String gitBranchExists(String branch);

  /// Git panel error: checkout blocked by local changes
  ///
  /// In en, this message translates to:
  /// **'Switching branches would overwrite local changes.'**
  String get gitCheckoutOverwrite;

  /// Git panel error: checkout blocked by local changes in the listed files
  ///
  /// In en, this message translates to:
  /// **'Switching branches would overwrite local changes in: {files}'**
  String gitCheckoutOverwriteIn(String files);

  /// Git panel error (daemon reason no_upstream)
  ///
  /// In en, this message translates to:
  /// **'The current branch has no upstream set. Use Publish branch to push it.'**
  String get gitNoUpstream;

  /// Git panel error (daemon reason diverged)
  ///
  /// In en, this message translates to:
  /// **'The branch has diverged -- pull (or push) cannot fast-forward.'**
  String get gitDiverged;

  /// Git panel error (daemon reason local_changes_would_be_overwritten)
  ///
  /// In en, this message translates to:
  /// **'Local changes would be overwritten.'**
  String get gitLocalChangesOverwritten;

  /// Git panel error (local_changes_would_be_overwritten) with the affected files
  ///
  /// In en, this message translates to:
  /// **'Local changes would be overwritten in: {files}'**
  String gitLocalChangesOverwrittenIn(String files);

  /// Git panel error: any other pull/push failure
  ///
  /// In en, this message translates to:
  /// **'Remote sync failed.'**
  String get gitRemoteSyncFailed;

  /// Git panel error (daemon reason auth_failed): the remote refused or never received the person's existing git credentials; AURA never asks for or stores them
  ///
  /// In en, this message translates to:
  /// **'Signing in to the remote failed. Sign in to this remote in your terminal or credential manager, then try again.'**
  String get gitAuthFailed;

  /// Git panel: button shown when the current branch has no upstream
  ///
  /// In en, this message translates to:
  /// **'Publish branch'**
  String get gitPublishBranch;

  /// Git panel: Publish branch button tooltip
  ///
  /// In en, this message translates to:
  /// **'Push this branch to a remote and set it as the upstream'**
  String get gitPublishTooltip;

  /// Git panel: Publish branch dialog title
  ///
  /// In en, this message translates to:
  /// **'Publish branch'**
  String get gitPublishDialogTitle;

  /// Git panel: Publish branch confirmation when the repository has exactly one remote
  ///
  /// In en, this message translates to:
  /// **'Publish \"{branch}\" to \"{remote}\" and use it as this branch\'s upstream?'**
  String gitPublishConfirm(String branch, String remote);

  /// Git panel: Publish branch dialog when the repository has several remotes
  ///
  /// In en, this message translates to:
  /// **'Publish \"{branch}\" to which remote? It will become this branch\'s upstream.'**
  String gitPublishChooseRemote(String branch);

  /// Git panel: Publish branch dialog confirm button
  ///
  /// In en, this message translates to:
  /// **'Publish'**
  String get gitPublishAction;

  /// Git panel error: Publish branch with no configured remote
  ///
  /// In en, this message translates to:
  /// **'This repository has no remote to publish to. Add one first (git remote add).'**
  String get gitNoRemote;

  /// Git panel error (daemon reason unknown_remote)
  ///
  /// In en, this message translates to:
  /// **'That remote is no longer configured.'**
  String get gitPublishUnknownRemote;

  /// Git panel error (daemon reason detached_head)
  ///
  /// In en, this message translates to:
  /// **'Check out a branch first; a detached HEAD cannot be published.'**
  String get gitPublishDetachedHead;

  /// Git panel error (daemon reason no_commits)
  ///
  /// In en, this message translates to:
  /// **'Make a first commit before publishing this branch.'**
  String get gitPublishNoCommits;

  /// Git panel error: Publish branch rejected because the remote already has that branch name with other commits
  ///
  /// In en, this message translates to:
  /// **'The remote already has a different branch with this name.'**
  String get gitPublishDiverged;

  /// Desktop IDE welcome page subtitle
  ///
  /// In en, this message translates to:
  /// **'Open a folder to start coding with AURA'**
  String get workspaceWelcomeSubtitle;

  /// Desktop IDE welcome / workspace pages: open folder button
  ///
  /// In en, this message translates to:
  /// **'Open Folder'**
  String get workspaceOpenFolder;

  /// Desktop IDE welcome page: recent workspaces divider
  ///
  /// In en, this message translates to:
  /// **'Recent'**
  String get workspaceRecent;

  /// Workspace pages: grant-access dialog body after opening a folder
  ///
  /// In en, this message translates to:
  /// **'This allows the AURA agent to read/write files in \"{path}\".'**
  String workspaceGrantBody(String path);

  /// Workspace pages: decline granting access
  ///
  /// In en, this message translates to:
  /// **'Not Now'**
  String get workspaceNotNow;

  /// Desktop IDE welcome page: empty recent list
  ///
  /// In en, this message translates to:
  /// **'No recent workspaces'**
  String get workspaceNoRecent;

  /// Desktop IDE welcome page: empty recent list hint
  ///
  /// In en, this message translates to:
  /// **'Open a folder to get started'**
  String get workspaceNoRecentHint;

  /// Workspace pages: remove a workspace from the recent list (tooltip)
  ///
  /// In en, this message translates to:
  /// **'Remove from recent'**
  String get workspaceRemoveFromRecent;

  /// Workspace manager page title
  ///
  /// In en, this message translates to:
  /// **'Workspaces'**
  String get workspaceManagerTitle;

  /// Workspace manager page heading
  ///
  /// In en, this message translates to:
  /// **'Recent Workspaces'**
  String get workspaceRecentWorkspaces;

  /// Workspace manager: badge on the active workspace
  ///
  /// In en, this message translates to:
  /// **'Active'**
  String get workspaceActive;

  /// Workspace manager: when a workspace was last opened; date is preformatted
  ///
  /// In en, this message translates to:
  /// **'Last opened: {date}'**
  String workspaceLastOpened(String date);

  /// Workspace manager: open a workspace
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get workspaceOpen;

  /// Workspace manager: remove confirmation title
  ///
  /// In en, this message translates to:
  /// **'Remove workspace?'**
  String get workspaceRemoveTitle;

  /// Workspace manager: remove confirmation body
  ///
  /// In en, this message translates to:
  /// **'This will remove \"{name}\" from your recent workspaces.'**
  String workspaceRemoveBody(String name);

  /// Workspace manager: remove confirmation button
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get workspaceRemove;

  /// Workspace manager: empty state title
  ///
  /// In en, this message translates to:
  /// **'No workspaces yet'**
  String get workspaceEmptyTitle;

  /// Workspace manager: empty state message
  ///
  /// In en, this message translates to:
  /// **'Open a folder to create your first workspace'**
  String get workspaceEmptyMessage;

  /// Relative date: earlier today, with the time
  ///
  /// In en, this message translates to:
  /// **'Today {time}'**
  String relativeTodayAt(String time);

  /// Relative date: the previous calendar day
  ///
  /// In en, this message translates to:
  /// **'Yesterday'**
  String get relativeYesterday;

  /// Relative date: 2-6 calendar days ago
  ///
  /// In en, this message translates to:
  /// **'{days, plural, =1{1 day ago} other{{days} days ago}}'**
  String relativeDaysAgo(int days);

  /// Engineer workspaces panel: title when the list could not be loaded
  ///
  /// In en, this message translates to:
  /// **'Workspaces unavailable'**
  String get coreEngineerWorkspacesUnavailableTitle;

  /// Engineer workspaces panel: message when the list could not be loaded
  ///
  /// In en, this message translates to:
  /// **'Could not reach the server. Your work is not lost -- try again shortly.'**
  String get coreEngineerWorkspacesUnavailableMessage;

  /// Engineer workspaces panel: title when the server has the feature off
  ///
  /// In en, this message translates to:
  /// **'Workspaces are not enabled'**
  String get coreEngineerWorkspacesDisabledTitle;

  /// Engineer workspaces panel: message when the server has the feature off
  ///
  /// In en, this message translates to:
  /// **'This server does not run the engineer agent’s sandboxes.'**
  String get coreEngineerWorkspacesDisabledMessage;

  /// Engineer workspaces panel: empty state title
  ///
  /// In en, this message translates to:
  /// **'No workspaces yet'**
  String get coreEngineerWorkspacesEmptyTitle;

  /// Engineer workspaces panel: empty state message; hours = inactivity limit before deletion
  ///
  /// In en, this message translates to:
  /// **'Ask the engineer agent to clone a repository and one will appear here. Workspaces are removed after {hours} hours without activity.'**
  String coreEngineerWorkspacesEmptyMessage(int hours);

  /// Engineer workspaces panel: section header above the list
  ///
  /// In en, this message translates to:
  /// **'Engineer workspaces'**
  String get coreEngineerWorkspacesHeader;

  /// Engineer workspace card: screen-reader label; repo = repository name
  ///
  /// In en, this message translates to:
  /// **'Workspace for {repo}'**
  String coreEngineerWorkspaceSemanticLabel(String repo);

  /// Engineer workspace card: the checked-out Git branch
  ///
  /// In en, this message translates to:
  /// **'Branch {branch}'**
  String coreEngineerWorkspaceBranch(String branch);

  /// Engineer workspace delete confirmation: dialog title
  ///
  /// In en, this message translates to:
  /// **'Delete this workspace?'**
  String get coreEngineerWorkspaceDeleteTitle;

  /// Engineer workspace delete confirmation: cancel button (keep the workspace)
  ///
  /// In en, this message translates to:
  /// **'Keep'**
  String get coreEngineerWorkspaceKeep;

  /// Engineer workspace delete confirmation: dialog body; repo = repository name
  ///
  /// In en, this message translates to:
  /// **'The checkout of {repo} and any uncommitted changes in it will be removed. Anything already pushed is unaffected.'**
  String coreEngineerWorkspaceDeleteBody(String repo);

  /// Snackbar after an engineer workspace was deleted
  ///
  /// In en, this message translates to:
  /// **'Workspace deleted.'**
  String get coreEngineerWorkspaceDeleted;

  /// Snackbar when deleting an engineer workspace failed
  ///
  /// In en, this message translates to:
  /// **'Could not delete that workspace.'**
  String get coreEngineerWorkspaceDeleteFailed;

  /// Engineer workspace card: the inactivity deadline has passed
  ///
  /// In en, this message translates to:
  /// **'Due to be removed'**
  String get coreEngineerWorkspaceExpiryOverdue;

  /// Engineer workspace card: less than an hour before deletion
  ///
  /// In en, this message translates to:
  /// **'Removed in under an hour unless used'**
  String get coreEngineerWorkspaceExpiryUnderHour;

  /// Engineer workspace card: hours left before deletion (1-23)
  ///
  /// In en, this message translates to:
  /// **'{hours, plural, other{Removed in {hours}h unless used}}'**
  String coreEngineerWorkspaceExpiryHours(int hours);

  /// Engineer workspace card: days left before deletion
  ///
  /// In en, this message translates to:
  /// **'{days, plural, other{Removed in {days}d unless used}}'**
  String coreEngineerWorkspaceExpiryDays(int days);

  /// Engineer workspace card: status chip, the workspace is running
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get coreEngineerWorkspaceRunning;

  /// Engineer workspace card: status chip, the workspace is stopped but kept
  ///
  /// In en, this message translates to:
  /// **'Idle'**
  String get coreEngineerWorkspaceIdle;

  /// Read-aloud failure: the reply has no speakable text
  ///
  /// In en, this message translates to:
  /// **'Nothing to read in this reply.'**
  String get voiceClientNothingToRead;

  /// Read-aloud failure: the server could not synthesize speech
  ///
  /// In en, this message translates to:
  /// **'Could not generate speech for this reply.'**
  String get voiceClientSpeechFailed;

  /// Read-aloud failure: no answer from the server
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA to generate speech.'**
  String get voiceClientUnreachable;

  /// Read-aloud failure: session expired (HTTP 401)
  ///
  /// In en, this message translates to:
  /// **'Sign in again to continue.'**
  String get voiceClientSignInAgain;

  /// Read-aloud failure: the server has no speak endpoint (HTTP 404)
  ///
  /// In en, this message translates to:
  /// **'Speech playback is not available on this server.'**
  String get voiceClientSpeakNotAvailable;

  /// Read-aloud failure: text too long (HTTP 422)
  ///
  /// In en, this message translates to:
  /// **'This reply is too long to read aloud.'**
  String get voiceClientReplyTooLong;

  /// Read-aloud failure: rate limited (HTTP 429)
  ///
  /// In en, this message translates to:
  /// **'Too many speech requests. Try again shortly.'**
  String get voiceClientRateLimited;

  /// Read-aloud failure: no TTS engine on the server (HTTP 503)
  ///
  /// In en, this message translates to:
  /// **'This server has no speech engine configured.'**
  String get voiceClientNoSpeechEngine;

  /// Live voice: the server closed the socket because the session expired
  ///
  /// In en, this message translates to:
  /// **'Live voice ended because your sign-in needs renewing. Start it again.'**
  String get voiceSocketSessionExpired;

  /// Live voice: the server or network closed the socket
  ///
  /// In en, this message translates to:
  /// **'Live voice was disconnected. Start it again.'**
  String get voiceSocketDisconnected;

  /// Server environment picker: the production server
  ///
  /// In en, this message translates to:
  /// **'Production'**
  String get coreBackendEnvironmentProduction;

  /// Server environment picker: the development server
  ///
  /// In en, this message translates to:
  /// **'Development'**
  String get coreBackendEnvironmentDevelopment;

  /// Desktop Google sign-in failure: the browser would not open
  ///
  /// In en, this message translates to:
  /// **'Could not open the system browser.'**
  String get coreDesktopSignInBrowserFailed;

  /// Desktop Google sign-in failure: nothing came back from the browser in time
  ///
  /// In en, this message translates to:
  /// **'Timed out waiting for the browser sign-in to complete.'**
  String get coreDesktopSignInTimedOut;

  /// Browser page shown after desktop sign-in: cancelled; error = Google error code
  ///
  /// In en, this message translates to:
  /// **'Sign-in was cancelled ({error}).'**
  String coreDesktopSignInPageCancelled(String error);

  /// Desktop sign-in failure: Google redirected back with an error code (e.g. access_denied when the user cancels); error = Google error code, left untranslated
  ///
  /// In en, this message translates to:
  /// **'Google returned an error: {error}'**
  String coreDesktopSignInGoogleError(String error);

  /// Browser page shown after desktop sign-in: the redirect was malformed
  ///
  /// In en, this message translates to:
  /// **'Sign-in failed: invalid response.'**
  String get coreDesktopSignInPageInvalidResponse;

  /// Desktop sign-in failure: the browser redirect had no code or a wrong state value
  ///
  /// In en, this message translates to:
  /// **'Missing authorization code or a state mismatch (possible CSRF).'**
  String get coreDesktopSignInInvalidRedirect;

  /// Browser page shown after desktop sign-in succeeded
  ///
  /// In en, this message translates to:
  /// **'Signed in -- you can close this tab.'**
  String get coreDesktopSignInPageSuccess;

  /// Desktop sign-in failure: AURA server unreachable during the code exchange
  ///
  /// In en, this message translates to:
  /// **'Could not reach the AURA server to finish signing in. Check your connection and try again.'**
  String get coreDesktopSignInServerUnreachable;

  /// Desktop sign-in failure: TLS handshake with the AURA server failed
  ///
  /// In en, this message translates to:
  /// **'Could not make a secure connection to the AURA server to finish signing in.'**
  String get coreDesktopSignInServerInsecure;

  /// Desktop sign-in failure: malformed HTTP answer from the AURA server
  ///
  /// In en, this message translates to:
  /// **'The AURA server did not answer properly while finishing sign-in. Try again.'**
  String get coreDesktopSignInServerBadAnswer;

  /// Desktop sign-in failure: the AURA server timed out
  ///
  /// In en, this message translates to:
  /// **'The AURA server took too long to finish signing in. Try again.'**
  String get coreDesktopSignInServerTimedOut;

  /// Desktop sign-in failure: the AURA server answered with an error and no detail
  ///
  /// In en, this message translates to:
  /// **'The AURA server could not finish signing in (HTTP {status}).'**
  String coreDesktopSignInServerFailed(int status);

  /// Desktop sign-in failure: the AURA server answered without an ID token
  ///
  /// In en, this message translates to:
  /// **'The AURA server returned no identity token.'**
  String get coreDesktopSignInNoIdentityToken;

  /// Browser page shown after desktop sign-in: heading on success
  ///
  /// In en, this message translates to:
  /// **'Signed in'**
  String get coreDesktopSignInPageSignedIn;

  /// Browser page shown after desktop sign-in: heading on failure
  ///
  /// In en, this message translates to:
  /// **'Sign-in failed'**
  String get coreDesktopSignInPageFailed;

  /// Failure title: the request needs memory/documents/tools/images, which are not available yet (owner-approved wording)
  ///
  /// In en, this message translates to:
  /// **'This needs a feature that isn\'t available yet'**
  String get failureFeatureUnavailableTitle;

  /// Failure message for the feature-unavailable state (owner-approved wording)
  ///
  /// In en, this message translates to:
  /// **'AURA can answer plain questions right now. Answers that use your memory, documents, tools or images are coming soon.'**
  String get failureFeatureUnavailableMessage;

  /// Failure title: the server refused the Google account
  ///
  /// In en, this message translates to:
  /// **'AURA did not accept this sign-in'**
  String get failureSignInRefusedTitle;

  /// Failure message: the server refused the account (any sign-in method)
  ///
  /// In en, this message translates to:
  /// **'The server refused this account, so you have not been signed in. Try another account, or ask whoever runs this AURA server to check this one.'**
  String get failureSignInRefusedMessage;

  /// Failure title: desktop sign-in refused because the account's plan has no desktop Engineer (WP11)
  ///
  /// In en, this message translates to:
  /// **'The desktop app needs a Pro or Team plan'**
  String get failureDesktopPlanRequiredTitle;

  /// Failure message: upgrade to Pro or Team, then sign in again
  ///
  /// In en, this message translates to:
  /// **'The Engineer on your computer is part of the Pro and Team plans. Upgrade your plan, then sign in again.'**
  String get failureDesktopPlanRequiredMessage;

  /// Failure title: the desktop sign-in flow failed (message comes from the flow)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t finish signing in'**
  String get failureSignInIncompleteTitle;

  /// Failure message: an error the app does not recognise
  ///
  /// In en, this message translates to:
  /// **'AURA hit an error it could not classify. Your work is unaffected.'**
  String get failureUnclassifiedMessage;

  /// Failure title: nothing answered (network or server down)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t reach AURA'**
  String get failureUnreachableTitle;

  /// Failure message: nothing answered; deliberately does not claim the user is offline
  ///
  /// In en, this message translates to:
  /// **'Nothing answered — this may be your connection or the server. Anything you have already saved is safe on this device.'**
  String get failureUnreachableMessage;

  /// Failure title: the server is up but the AI model is down
  ///
  /// In en, this message translates to:
  /// **'AURA reached the server, but the model is not answering'**
  String get failureInferenceUnavailableTitle;

  /// Failure message: the server is up but the AI model is down
  ///
  /// In en, this message translates to:
  /// **'The Control Plane is up; inference is not. Your workspace and conversations are untouched.'**
  String get failureInferenceUnavailableMessage;

  /// Failure title: the server is overloaded
  ///
  /// In en, this message translates to:
  /// **'AURA is busy'**
  String get failureBusyTitle;

  /// Failure message: the server is overloaded
  ///
  /// In en, this message translates to:
  /// **'Too much is running at once. Waiting a moment usually clears it.'**
  String get failureBusyMessage;

  /// Failure title: rate limited
  ///
  /// In en, this message translates to:
  /// **'Too many requests'**
  String get failureRateLimitedTitle;

  /// Failure message: rate limited, no wait time known
  ///
  /// In en, this message translates to:
  /// **'You have hit the request limit. Try again shortly.'**
  String get failureRateLimitedMessage;

  /// Failure title: another chat turn is still running
  ///
  /// In en, this message translates to:
  /// **'AURA is still working on your last request'**
  String get failureTurnInFlightTitle;

  /// Failure message: another chat turn is still running
  ///
  /// In en, this message translates to:
  /// **'Only one turn runs at a time. Wait for it to finish, or stop it first.'**
  String get failureTurnInFlightMessage;

  /// Failure title: the session expired
  ///
  /// In en, this message translates to:
  /// **'Sign in again'**
  String get failureAuthRequiredTitle;

  /// Failure message: the session expired
  ///
  /// In en, this message translates to:
  /// **'Your session expired. Signing in again picks up exactly where you left off.'**
  String get failureAuthRequiredMessage;

  /// Failure title: the account lacks permission
  ///
  /// In en, this message translates to:
  /// **'Not allowed'**
  String get failureForbiddenTitle;

  /// Failure message: the account lacks permission
  ///
  /// In en, this message translates to:
  /// **'Your account does not have permission for this. Retrying will not change that.'**
  String get failureForbiddenMessage;

  /// Failure title: the spend limit was reached
  ///
  /// In en, this message translates to:
  /// **'Budget reached'**
  String get failureBudgetTitle;

  /// Failure message: the spend limit was reached
  ///
  /// In en, this message translates to:
  /// **'This request would go over the configured spend limit.'**
  String get failureBudgetMessage;

  /// Failure title: refused on safety grounds
  ///
  /// In en, this message translates to:
  /// **'AURA declined this request'**
  String get failureBlockedTitle;

  /// Failure message: refused on safety grounds; retrying will not help
  ///
  /// In en, this message translates to:
  /// **'It was refused on safety grounds. Sending the same thing again will be refused the same way — rephrasing is what changes the outcome.'**
  String get failureBlockedMessage;

  /// Failure title: the knowledge index is still building
  ///
  /// In en, this message translates to:
  /// **'Still indexing'**
  String get failureIndexingTitle;

  /// Failure message: the knowledge index is still building
  ///
  /// In en, this message translates to:
  /// **'AURA is building the search index for this content. It will work once that finishes.'**
  String get failureIndexingMessage;

  /// Failure title: a dependency timed out or is degraded
  ///
  /// In en, this message translates to:
  /// **'AURA is degraded'**
  String get failureDegradedTitle;

  /// Failure message: a dependency timed out or is degraded
  ///
  /// In en, this message translates to:
  /// **'Part of the system did not respond in time. Your data is unaffected.'**
  String get failureDegradedMessage;

  /// Failure title: the server failed (HTTP 5xx)
  ///
  /// In en, this message translates to:
  /// **'AURA had a problem'**
  String get failureServerErrorTitle;

  /// Failure message: the server failed (HTTP 5xx)
  ///
  /// In en, this message translates to:
  /// **'The server failed to complete this. Your data is unaffected.'**
  String get failureServerErrorMessage;

  /// Failure message: an unrecognised HTTP error
  ///
  /// In en, this message translates to:
  /// **'AURA could not complete this request. Your work is unaffected.'**
  String get failureUnknownMessage;

  /// Failure message: rate limited with a known wait under a minute
  ///
  /// In en, this message translates to:
  /// **'You have hit the request limit. Try again in {seconds, plural, =1{1 second} other{{seconds} seconds}}.'**
  String failureRateLimitedWaitSeconds(int seconds);

  /// Failure message: rate limited with a known wait of a minute or more
  ///
  /// In en, this message translates to:
  /// **'You have hit the request limit. Try again in about {minutes, plural, =1{1 minute} other{{minutes} minutes}}.'**
  String failureRateLimitedWaitMinutes(int minutes);

  /// Request error text when nothing answered (no technical cause known)
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA.'**
  String get coreApiErrorUnreachable;

  /// Request error text when nothing answered; cause = technical error text, left untranslated
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA: {cause}'**
  String coreApiErrorUnreachableCause(String cause);

  /// Request error fallback when the server sent HTTP 400 with no message
  ///
  /// In en, this message translates to:
  /// **'AURA blocked this turn.'**
  String get coreApiErrorBlocked;

  /// Request error fallback when the server sent HTTP 401 with no message
  ///
  /// In en, this message translates to:
  /// **'Sign in again to continue.'**
  String get coreApiErrorSignInAgain;

  /// Request error fallback when the server sent HTTP 403 with no message
  ///
  /// In en, this message translates to:
  /// **'You do not have permission for this action.'**
  String get coreApiErrorForbidden;

  /// Request error fallback when the server sent HTTP 429 with no message
  ///
  /// In en, this message translates to:
  /// **'Too many requests. Try again shortly.'**
  String get coreApiErrorRateLimited;

  /// Request error fallback when the server sent HTTP 503 with no message
  ///
  /// In en, this message translates to:
  /// **'AURA is starting up. Try again in a moment.'**
  String get coreApiErrorStartingUp;

  /// Request error fallback for any other HTTP status with no message
  ///
  /// In en, this message translates to:
  /// **'Request failed ({status}).'**
  String coreApiErrorRequestFailed(int status);

  /// Sync status pill: everything is on the server
  ///
  /// In en, this message translates to:
  /// **'Synced'**
  String get coreSyncSynced;

  /// Sync status pill: sync in progress
  ///
  /// In en, this message translates to:
  /// **'Syncing'**
  String get coreSyncSyncing;

  /// Sync status pill: cannot reach the server
  ///
  /// In en, this message translates to:
  /// **'Offline'**
  String get coreSyncOffline;

  /// Sync status pill: the last sync failed
  ///
  /// In en, this message translates to:
  /// **'Sync failed'**
  String get coreSyncFailed;

  /// Sync status pill: changes the server refused and that were set aside
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 change not synced} other{{count} changes not synced}}'**
  String coreSyncPendingRefused(int count);

  /// Sync status pill: screen-reader label; label = the visible status text
  ///
  /// In en, this message translates to:
  /// **'Sync status: {label}'**
  String coreSyncStatusSemantic(String label);

  /// Shell banner: changes still not on the server
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 change hasn\'t reached the server. It\'s saved on this device.} other{{count} changes haven\'t reached the server. They\'re saved on this device.}}'**
  String coreSyncParkedBanner(int count);

  /// Shell banner: screen-reader label (no contractions)
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 change has not reached the server. It is saved on this device.} other{{count} changes have not reached the server. They are saved on this device.}}'**
  String coreSyncParkedBannerSemantic(int count);

  /// Desktop IDE: the local Host Daemon (aura_hostd) is not running
  ///
  /// In en, this message translates to:
  /// **'File access is off.'**
  String get coreHostdNotRunning;

  /// Desktop IDE terminal: the Host Daemon is not running; says where to start it and that Restart retries (the session never started)
  ///
  /// In en, this message translates to:
  /// **'File access is not running. Start it from the File access panel, then press Restart.'**
  String get coreHostdNotRunningTerminal;

  /// Desktop IDE: the local Host Daemon did not answer; error = technical cause, left untranslated
  ///
  /// In en, this message translates to:
  /// **'Could not reach file access: {error}'**
  String coreHostdUnreachable(String error);

  /// Desktop IDE: the local Host Daemon is older than the app
  ///
  /// In en, this message translates to:
  /// **'File access doesn\'t recognize this request; it may be out of date. Update AURA, then stop and start file access.'**
  String get coreHostdOutOfDate;

  /// Desktop IDE: the local Host Daemon is not running (with what to do)
  ///
  /// In en, this message translates to:
  /// **'File access is off. Start it and try again.'**
  String get coreHostdNotRunningStartIt;

  /// Web build: the desktop Engineer daemon cannot be used in a browser
  ///
  /// In en, this message translates to:
  /// **'The desktop Engineer daemon is not available on web.'**
  String get coreHostdNotOnWeb;

  /// Desktop IDE: the supervised Host Daemon refused its command line
  ///
  /// In en, this message translates to:
  /// **'aura_hostd rejected its arguments (exit 64) -- check the configured executable'**
  String get coreHostdRejectedArguments;

  /// Desktop IDE: the supervised Host Daemon kept crashing and was given up on
  ///
  /// In en, this message translates to:
  /// **'{count, plural, other{File access crashed {count} times in a row; see the log above}}'**
  String coreHostdCrashedRepeatedly(int count);

  /// Desktop IDE: restarting the Host Daemon failed; error = technical cause, left untranslated
  ///
  /// In en, this message translates to:
  /// **'could not restart file access: {error}'**
  String coreHostdRestartFailed(String error);

  /// Command palette: screen-reader label of a disabled command; reason = why it is disabled
  ///
  /// In en, this message translates to:
  /// **'{title}, unavailable: {reason}'**
  String coreCommandItemUnavailable(String title, String reason);

  /// Chat: label of a proposed 'add task' action
  ///
  /// In en, this message translates to:
  /// **'Create Task: {title}'**
  String chatActionCreateTask(String title);

  /// Chat: label of a proposed 'add calendar event' action
  ///
  /// In en, this message translates to:
  /// **'Schedule Event: {title}'**
  String chatActionScheduleEvent(String title);

  /// Chat: label of a proposed 'log expense' action; amount is a number
  ///
  /// In en, this message translates to:
  /// **'Log Expense: \${amount}'**
  String chatActionLogExpense(String amount);

  /// Chat: label of a proposed 'log income' action; amount is a number
  ///
  /// In en, this message translates to:
  /// **'Log Income: \${amount}'**
  String chatActionLogIncome(String amount);

  /// Chat: label of a proposed 'log health metrics' action
  ///
  /// In en, this message translates to:
  /// **'Log Health'**
  String get chatActionLogHealth;

  /// Chat: label of a proposed action of an unrecognised type (type is a code identifier)
  ///
  /// In en, this message translates to:
  /// **'Unknown Action: {type}'**
  String chatActionUnknownNamed(String type);

  /// Chat: label of a malformed proposed action that failed
  ///
  /// In en, this message translates to:
  /// **'Unknown Action'**
  String get chatActionUnknown;

  /// Chat: error when text-to-speech for a reply fails
  ///
  /// In en, this message translates to:
  /// **'Could not generate speech for this reply.'**
  String get chatSpeechGenerateFailed;

  /// Chat: error when playing generated speech fails
  ///
  /// In en, this message translates to:
  /// **'Could not play the generated speech.'**
  String get chatSpeechPlayFailed;

  /// Chat: the question sent (and shown as the user's message) when only images are attached
  ///
  /// In en, this message translates to:
  /// **'What is in this image?'**
  String get chatDefaultImageQuestion;

  /// Chat sidebar: AI engine value when the server is unreachable
  ///
  /// In en, this message translates to:
  /// **'AURA (unreachable)'**
  String get chatEngineUnreachable;

  /// Chat sidebar: AI engine value when the server is reachable
  ///
  /// In en, this message translates to:
  /// **'AURA server'**
  String get chatEngineServer;

  /// Chat: confirmation card heading for creating a Git branch in a named repository
  ///
  /// In en, this message translates to:
  /// **'Create branch on {repo}'**
  String chatCreateBranchOnRepo(String repo);

  /// Chat: confirmation card heading for creating a Git branch
  ///
  /// In en, this message translates to:
  /// **'Create branch'**
  String get chatCreateBranch;

  /// Chat: heading of the confirmation card when several tool calls await approval
  ///
  /// In en, this message translates to:
  /// **'Confirm actions'**
  String get chatConfirmActions;

  /// Chat: heading of the confirmation card when one tool call awaits approval
  ///
  /// In en, this message translates to:
  /// **'Confirm action'**
  String get chatConfirmAction;

  /// Chat: confirmation card button when only some calls are selected
  ///
  /// In en, this message translates to:
  /// **'Confirm selected'**
  String get chatConfirmSelected;

  /// Chat: confirmation card heading for a git checkout of a branch
  ///
  /// In en, this message translates to:
  /// **'Switch to branch'**
  String get chatConfirmSwitchBranch;

  /// Chat: confirmation card heading for opening a draft GitHub pull request
  ///
  /// In en, this message translates to:
  /// **'Open draft pull request'**
  String get chatConfirmOpenDraftPr;

  /// Chat: confirmation card heading for committing files to GitHub
  ///
  /// In en, this message translates to:
  /// **'Commit {count, plural, =1{1 file} other{{count} files}}'**
  String chatConfirmCommitFiles(int count);

  /// Chat: confirmation card heading for committing files to a named GitHub branch
  ///
  /// In en, this message translates to:
  /// **'Commit {count, plural, =1{1 file} other{{count} files}} to {branch}'**
  String chatConfirmCommitFilesToBranch(int count, String branch);

  /// Chat: confirmation card heading for writing a file in the sandbox
  ///
  /// In en, this message translates to:
  /// **'Write file'**
  String get chatConfirmWriteFile;

  /// Chat: confirmation card heading for write_files, several workspace files written or edited in one all-or-nothing call
  ///
  /// In en, this message translates to:
  /// **'Change {count, plural, =1{1 file} other{{count} files}}'**
  String chatConfirmWriteFiles(int count);

  /// Chat: confirmation card heading for editing a file; path is a file path
  ///
  /// In en, this message translates to:
  /// **'Edit {path}'**
  String chatConfirmEditFile(String path);

  /// Chat: confirmation card heading for editing a file whose path is unknown
  ///
  /// In en, this message translates to:
  /// **'Edit file'**
  String get chatConfirmEditFileUnnamed;

  /// Chat: confirmation card heading for run_command. Not "in sandbox": a host-routed command runs on the user's own computer (WP8)
  ///
  /// In en, this message translates to:
  /// **'Run a command'**
  String get chatConfirmRunCommand;

  /// Chat: confirmation card heading for committing the sandbox's changes
  ///
  /// In en, this message translates to:
  /// **'Commit sandbox changes'**
  String get chatConfirmCommitSandbox;

  /// Chat: note under an answer whose retrieved context was quarantined
  ///
  /// In en, this message translates to:
  /// **'AURA treated the content it read as untrusted, so nothing with side effects can run without your confirmation.'**
  String get chatTurnQuarantined;

  /// Chat: note under an answer that was interrupted
  ///
  /// In en, this message translates to:
  /// **'Interrupted — this answer is incomplete.'**
  String get chatTurnInterrupted;

  /// Chat: note under an answer a safety check redacted
  ///
  /// In en, this message translates to:
  /// **'This answer was redacted by a safety check.'**
  String get chatTurnRedacted;

  /// Chat: note under a low-confidence answer
  ///
  /// In en, this message translates to:
  /// **'Low confidence ({percent}%).'**
  String chatTurnLowConfidence(int percent);

  /// Chat: note under an answer produced in degraded mode
  ///
  /// In en, this message translates to:
  /// **'AURA ran this turn in a reduced mode.'**
  String get chatTurnReducedMode;

  /// Chat: note when the answer claimed an action but no tool ran
  ///
  /// In en, this message translates to:
  /// **'No action was taken — nothing was created, changed or sent.'**
  String get chatTurnNoActionTaken;

  /// Chat: note when tool planning failed for the turn
  ///
  /// In en, this message translates to:
  /// **'AURA couldn\'t use its tools for this turn, so nothing was done.'**
  String get chatTurnToolsUnavailable;

  /// Chat: note when a tool call failed during the turn
  ///
  /// In en, this message translates to:
  /// **'A tool AURA used failed during this turn.'**
  String get chatTurnToolFailed;

  /// Chat: note when the model produced no text and a fallback was shown
  ///
  /// In en, this message translates to:
  /// **'The model returned no reply for this turn.'**
  String get chatTurnEmptyReply;

  /// Chat: note when a tool's output did not fit the prompt
  ///
  /// In en, this message translates to:
  /// **'A tool\'s result was too long to use in full.'**
  String get chatTurnToolOutputTrimmed;

  /// Chat: note when the server could not search the knowledge base for this turn
  ///
  /// In en, this message translates to:
  /// **'Knowledge search is being updated, so this answer doesn\'t use your documents or the shared library.'**
  String get chatTurnKnowledgeUnavailable;

  /// Chat: banner for held tool calls of this chat that were raised on another device
  ///
  /// In en, this message translates to:
  /// **'Waiting for your approval'**
  String get chatServerApprovalsTitle;

  /// Chat: body of the server approvals banner; tools is a comma-separated list of tool names
  ///
  /// In en, this message translates to:
  /// **'AURA paused before running {tools} in this chat, on another device or before this one was set up. Approve to run it as it was proposed.'**
  String chatServerApprovalsBody(String tools);

  /// Chat: approve the held calls listed in the server approvals banner
  ///
  /// In en, this message translates to:
  /// **'Approve and run'**
  String get chatServerApprovalsApprove;

  /// Chat: refuse the held calls listed in the server approvals banner
  ///
  /// In en, this message translates to:
  /// **'Reject'**
  String get chatServerApprovalsReject;

  /// Chat: shown when Approve and run in the server approvals banner did not reach the server (a reply is streaming, or the request failed); nothing ran (audit C12)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t send your approval. Wait for the current reply to finish or check your connection, then try again.'**
  String get chatServerApprovalsNotSent;

  /// Chat: note when the server left the person's documents, memories and goals out of the turn because no eligible model may receive them (degraded reason private_context_skipped)
  ///
  /// In en, this message translates to:
  /// **'This answer didn\'t use your documents or memories: this server can\'t send them to its model yet.'**
  String get chatTurnPrivateContextSkipped;

  /// Chat: note when a backup provider answered and the person's documents and memories were left out (chat_backup with private_context_skipped)
  ///
  /// In en, this message translates to:
  /// **'A backup AI model wrote this answer, without your documents or memories.'**
  String get chatTurnBackupWithoutPrivateContext;

  /// Chat: note under a truncated code, file, diff or terminal preview
  ///
  /// In en, this message translates to:
  /// **'… {count, plural, =1{1 more line} other{{count} more lines}}'**
  String chatMoreLines(int count);

  /// Chat: error when a picked image file cannot be read; name is the file name
  ///
  /// In en, this message translates to:
  /// **'Could not read {name}.'**
  String chatImageReadFailed(String name);

  /// Chat: error when too many images are attached
  ///
  /// In en, this message translates to:
  /// **'You can attach up to {max} images to one message.'**
  String chatImageTooMany(int max);

  /// Chat: error when an image is too large; mb is a number
  ///
  /// In en, this message translates to:
  /// **'{name} is larger than {mb} MB.'**
  String chatImageTooLarge(String name, String mb);

  /// Chat: shown in a sent message whose images are no longer available
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 image attached} other{{count} images attached}}'**
  String chatImagesAttached(int count);

  /// Chat: proposed-actions card line for adding a task; priority and category are data values
  ///
  /// In en, this message translates to:
  /// **'Create Task: {title} ({priority} priority, {category})'**
  String chatActionCreateTaskDetail(
    String title,
    String priority,
    String category,
  );

  /// Chat: proposed-actions card line for adding a calendar event; start is a timestamp
  ///
  /// In en, this message translates to:
  /// **'Schedule Event: {title} at {start}'**
  String chatActionScheduleEventAt(String title, String start);

  /// Chat: proposed-actions card line for logging an expense
  ///
  /// In en, this message translates to:
  /// **'Log Expense: \${amount} for {category}'**
  String chatActionLogExpenseFor(String amount, String category);

  /// Chat: proposed-actions card line for logging income
  ///
  /// In en, this message translates to:
  /// **'Log Income: \${amount} for {category}'**
  String chatActionLogIncomeFor(String amount, String category);

  /// Chat: health metric in a proposed log-health action
  ///
  /// In en, this message translates to:
  /// **'{ml}ml water'**
  String chatHealthWater(String ml);

  /// Chat: health metric in a proposed log-health action
  ///
  /// In en, this message translates to:
  /// **'{minutes}m sleep'**
  String chatHealthSleep(String minutes);

  /// Chat: health metric in a proposed log-health action
  ///
  /// In en, this message translates to:
  /// **'{minutes}m exercise'**
  String chatHealthExercise(String minutes);

  /// Chat: proposed-actions card line for logging health metrics; metrics is a list
  ///
  /// In en, this message translates to:
  /// **'Log Health: {metrics}'**
  String chatActionLogHealthDetail(String metrics);

  /// Separator between items of an inline list (keep the trailing space)
  ///
  /// In en, this message translates to:
  /// **', '**
  String get chatListSeparator;

  /// Chat: fallback name of a plan step that has no label
  ///
  /// In en, this message translates to:
  /// **'step'**
  String get chatStepFallback;

  /// Chat: a step whose tool call waits for the person's approval on the card below
  ///
  /// In en, this message translates to:
  /// **'Waiting for your OK'**
  String get chatStepWaitingForOk;

  /// Chat: a held step the person approved; its result is in the next reply
  ///
  /// In en, this message translates to:
  /// **'Approved, made below'**
  String get chatStepApprovedBelow;

  /// Chat: detail of a plan step blocked by a failed dependency; detail comes from the server
  ///
  /// In en, this message translates to:
  /// **'Blocked: {detail}'**
  String chatStepBlocked(String detail);

  /// Chat: note under an answer when the agent loop's stuck detector ended the run
  ///
  /// In en, this message translates to:
  /// **'AURA stopped because it was repeating itself.'**
  String get chatLoopStuck;

  /// Chat: note under an answer when the agent loop's critic reported findings
  ///
  /// In en, this message translates to:
  /// **'A self-check flagged {count} issue(s) during this run.'**
  String chatLoopCritic(int count);

  /// Chat: note under an answer when the agent loop's context pressure crossed its threshold
  ///
  /// In en, this message translates to:
  /// **'The conversation filled {percent}% of the model\'s context.'**
  String chatLoopContextPressure(int percent);

  /// Chat: note under an answer when a paused agent run was not resumed in time
  ///
  /// In en, this message translates to:
  /// **'A paused step timed out while waiting for you.'**
  String get chatLoopPauseTimeout;

  /// Chat: note under an answer when the person redirected a running agent loop
  ///
  /// In en, this message translates to:
  /// **'This run was redirected by your new instructions.'**
  String get chatLoopRedirected;

  /// Approvals screen title, and the name of its row in the You page
  ///
  /// In en, this message translates to:
  /// **'Approvals'**
  String get approvalsTitle;

  /// Subtitle of the Approvals row in the You page
  ///
  /// In en, this message translates to:
  /// **'What AURA asked to do, and what you decided'**
  String get approvalsTileSubtitle;

  /// Approvals screen: no entries for the chosen filter
  ///
  /// In en, this message translates to:
  /// **'Nothing here yet.'**
  String get approvalsEmpty;

  /// Approvals screen: filter chip showing every status
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get approvalsFilterAll;

  /// Approvals screen: button that loads the next page
  ///
  /// In en, this message translates to:
  /// **'Load more'**
  String get approvalsLoadMore;

  /// Approvals screen: row title when the server sent no tool name
  ///
  /// In en, this message translates to:
  /// **'An action'**
  String get approvalsUnknownTool;

  /// Approval status: waiting for a decision
  ///
  /// In en, this message translates to:
  /// **'Waiting for you'**
  String get approvalsStatusPending;

  /// Approval status: approved
  ///
  /// In en, this message translates to:
  /// **'Approved'**
  String get approvalsStatusApproved;

  /// Approval status: refused
  ///
  /// In en, this message translates to:
  /// **'Refused'**
  String get approvalsStatusRejected;

  /// Approval status: replaced by a later request
  ///
  /// In en, this message translates to:
  /// **'Replaced'**
  String get approvalsStatusSuperseded;

  /// Approval status: expired without a decision
  ///
  /// In en, this message translates to:
  /// **'Expired'**
  String get approvalsStatusExpired;

  /// Approval status the app does not recognise
  ///
  /// In en, this message translates to:
  /// **'Unknown'**
  String get approvalsStatusUnknown;

  /// Persona picker: name of the capability the Engineer persona needs, inserted into chatPersonaRequires
  ///
  /// In en, this message translates to:
  /// **'the Engineer capability'**
  String get chatCapabilityEngineer;

  /// Persona picker: generic capability name, inserted into chatPersonaRequires
  ///
  /// In en, this message translates to:
  /// **'an additional capability'**
  String get chatCapabilityAdditional;

  /// Persona picker: subtitle of a locked persona
  ///
  /// In en, this message translates to:
  /// **'Requires {capability} -- not available on this account'**
  String chatPersonaRequires(String capability);

  /// Persona picker: subtitle of the Engineer when another of the person's workspaces includes it; tapping switches to that workspace
  ///
  /// In en, this message translates to:
  /// **'Included in {workspace} -- tap to switch to it and use the Engineer'**
  String chatPersonaSwitchToUse(String workspace);

  /// Chat: shown in place of an answer a safety check withheld after it streamed
  ///
  /// In en, this message translates to:
  /// **'This response was withheld by a safety check.'**
  String get chatWithheldNotice;

  /// Chat: shown in place of an answer a safety check refused before generation
  ///
  /// In en, this message translates to:
  /// **'AURA did not answer this request: it was stopped by a safety check.'**
  String get chatBlockedNotice;

  /// Engineer tab: the server has no model allowed to receive Engineer turns
  ///
  /// In en, this message translates to:
  /// **'The Engineer can\'t run on this server yet'**
  String get engineerUnservableTitle;

  /// Engineer tab: the server does not give this account the Engineer
  ///
  /// In en, this message translates to:
  /// **'The Engineer isn\'t available to your account'**
  String get engineerUnavailableTitle;

  /// Engineer tab: why the Engineer is unavailable and what to do
  ///
  /// In en, this message translates to:
  /// **'Your role or your workspace\'s plan doesn\'t include the Engineer. Ask your workspace owner or administrator if you need it.'**
  String get engineerUnavailableMessage;

  /// Chat: an Engineer turn the server refused because no model may receive its (sensitive) content (capability_unavailable)
  ///
  /// In en, this message translates to:
  /// **'I can\'t read your repository yet, because no model on this server is allowed to see private code. The server owner can allow one in the model settings, and then this will work.'**
  String get engineerUnavailableNotice;

  /// Chat: a turn refused because it carried sensitive content and no eligible model may receive it (capability_unavailable, data_classification sensitive)
  ///
  /// In en, this message translates to:
  /// **'I can\'t use your documents, memories or tools yet, because no model on this server is allowed to see private content. The server owner can allow one. You can still ask with Knowledge, Memory and Tools off.'**
  String get chatPrivateContentUnavailableNotice;

  /// Chat: shown in place of an answer the server refused because a needed capability is unavailable
  ///
  /// In en, this message translates to:
  /// **'This needs a feature that isn\'t available yet. AURA can answer plain questions right now. Answers that use your memory, documents, tools or images are coming soon.'**
  String get chatFeatureUnavailableNotice;

  /// Persona name: the default orchestrator agent
  ///
  /// In en, this message translates to:
  /// **'Orchestrator'**
  String get chatPersonaOrchestrator;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Task Planner'**
  String get chatPersonaTaskPlanner;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Finance Advisor'**
  String get chatPersonaFinanceAdvisor;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Health Companion'**
  String get chatPersonaHealthCompanion;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Research Agent'**
  String get chatPersonaResearchAgent;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Coding Agent'**
  String get chatPersonaCodingAgent;

  /// Persona name
  ///
  /// In en, this message translates to:
  /// **'Decision Agent'**
  String get chatPersonaDecisionAgent;

  /// Persona name: the gated Engineer persona
  ///
  /// In en, this message translates to:
  /// **'Engineer'**
  String get chatPersonaEngineer;

  /// Chat header: AI router status line; model and status come from the server, latency is a number
  ///
  /// In en, this message translates to:
  /// **'Active • {model} ({status}) • {latency}ms'**
  String chatHeaderStatus(String model, String status, String latency);

  /// Memory page: filter chip showing every kind of memory
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get memoryFilterAll;

  /// Memory page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No memories yet'**
  String get memoryEmptyTitle;

  /// Memory page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Save a fact with a kind so Copilot can use it later.'**
  String get memoryEmptyMessage;

  /// Memory page: snackbar after a memory is deleted on the server
  ///
  /// In en, this message translates to:
  /// **'Memory forgotten'**
  String get memoryForgotten;

  /// Memory page: snackbar when a memory was deleted locally but the server delete is pending
  ///
  /// In en, this message translates to:
  /// **'Forgotten on this device. AURA will finish removing it from the server the next time it can reach it.'**
  String get memoryForgottenLocally;

  /// Memory page: snackbar when deleting a memory fails; reason is a localized failure message
  ///
  /// In en, this message translates to:
  /// **'Could not forget this memory. {reason}'**
  String memoryForgetFailed(String reason);

  /// Memory page: title of the add-memory dialog
  ///
  /// In en, this message translates to:
  /// **'Remember this'**
  String get memoryAddTitle;

  /// Memory page: label of the fact field in the add-memory dialog
  ///
  /// In en, this message translates to:
  /// **'Fact'**
  String get memoryFactLabel;

  /// Memory page: label of the subject field in the add-memory dialog
  ///
  /// In en, this message translates to:
  /// **'Subject (optional)'**
  String get memorySubjectLabel;

  /// Memory page: label of the memory-kind dropdown
  ///
  /// In en, this message translates to:
  /// **'Kind'**
  String get memoryKindField;

  /// Memory kind name (backend 'working' memory)
  ///
  /// In en, this message translates to:
  /// **'working'**
  String get memoryKindWorking;

  /// Memory kind name (backend 'episodic' memory)
  ///
  /// In en, this message translates to:
  /// **'episodic'**
  String get memoryKindEpisodic;

  /// Memory kind name (backend 'semantic' memory)
  ///
  /// In en, this message translates to:
  /// **'semantic'**
  String get memoryKindSemantic;

  /// Memory kind name (backend 'entity' memory)
  ///
  /// In en, this message translates to:
  /// **'entity'**
  String get memoryKindEntity;

  /// Memory kind name (backend 'procedural' memory)
  ///
  /// In en, this message translates to:
  /// **'procedural'**
  String get memoryKindProcedural;

  /// Memory kind name (backend 'reflection' memory)
  ///
  /// In en, this message translates to:
  /// **'reflection'**
  String get memoryKindReflection;

  /// Projects page: greeting above the user's name
  ///
  /// In en, this message translates to:
  /// **'Welcome back,'**
  String get projectsWelcomeBack;

  /// Projects page: name shown when the account has no display name
  ///
  /// In en, this message translates to:
  /// **'Aura User'**
  String get projectsDefaultUserName;

  /// Projects page: title
  ///
  /// In en, this message translates to:
  /// **'Projects'**
  String get projectsTitle;

  /// Projects page: subtitle
  ///
  /// In en, this message translates to:
  /// **'Organize your work into projects'**
  String get projectsSubtitle;

  /// Projects page: button that opens the create-project dialog
  ///
  /// In en, this message translates to:
  /// **'New Project'**
  String get projectsNew;

  /// Projects page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No projects yet'**
  String get projectsEmptyTitle;

  /// Projects page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Create your first project to get started'**
  String get projectsEmptyMessage;

  /// Projects page: create-project dialog title
  ///
  /// In en, this message translates to:
  /// **'Create Project'**
  String get projectsCreateTitle;

  /// Projects page: required title field label
  ///
  /// In en, this message translates to:
  /// **'Title *'**
  String get projectsTitleField;

  /// Projects page: description field label
  ///
  /// In en, this message translates to:
  /// **'Description'**
  String get projectsDescriptionField;

  /// Projects page: status dropdown label
  ///
  /// In en, this message translates to:
  /// **'Status'**
  String get projectsStatusField;

  /// Projects page: row that opens the target date picker
  ///
  /// In en, this message translates to:
  /// **'Set target date (optional)'**
  String get projectsSetTargetDate;

  /// Projects page: chosen target date; date is already formatted
  ///
  /// In en, this message translates to:
  /// **'Target: {date}'**
  String projectsTarget(String date);

  /// Projects page: confirm button of the create-project dialog
  ///
  /// In en, this message translates to:
  /// **'Create'**
  String get projectsCreate;

  /// Projects page: a project's target date; date is already formatted
  ///
  /// In en, this message translates to:
  /// **'Due: {date}'**
  String projectsDue(String date);

  /// Project status name
  ///
  /// In en, this message translates to:
  /// **'active'**
  String get projectsStatusActive;

  /// Project status name
  ///
  /// In en, this message translates to:
  /// **'completed'**
  String get projectsStatusCompleted;

  /// Project status name
  ///
  /// In en, this message translates to:
  /// **'archived'**
  String get projectsStatusArchived;

  /// Project status name ('on_hold')
  ///
  /// In en, this message translates to:
  /// **'on hold'**
  String get projectsStatusOnHold;

  /// Analytics page: title
  ///
  /// In en, this message translates to:
  /// **'System Analytics Dashboard'**
  String get analyticsTitle;

  /// Analytics page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No telemetry metrics collected yet'**
  String get analyticsEmptyTitle;

  /// Analytics page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Metrics will appear once you stream prompts.'**
  String get analyticsEmptyMessage;

  /// Analytics page: KPI card title
  ///
  /// In en, this message translates to:
  /// **'Total Requests'**
  String get analyticsTotalRequests;

  /// Analytics page: KPI card title
  ///
  /// In en, this message translates to:
  /// **'Avg Latency'**
  String get analyticsAvgLatency;

  /// Analytics page: KPI card title (requests that fell back to another path)
  ///
  /// In en, this message translates to:
  /// **'Failovers'**
  String get analyticsFailovers;

  /// Analytics page: KPI card title
  ///
  /// In en, this message translates to:
  /// **'Errors Logged'**
  String get analyticsErrorsLogged;

  /// Analytics page: latency chart title
  ///
  /// In en, this message translates to:
  /// **'Latency History (Last 10 Request Streams)'**
  String get analyticsLatencyHistory;

  /// Analytics page: shown in a chart with no data points
  ///
  /// In en, this message translates to:
  /// **'Insufficient data'**
  String get analyticsInsufficientData;

  /// Analytics page: inference path pie chart title
  ///
  /// In en, this message translates to:
  /// **'Inference Path Distribution'**
  String get analyticsInferencePaths;

  /// Analytics page: shown when the inference pie chart is empty
  ///
  /// In en, this message translates to:
  /// **'No inference data'**
  String get analyticsNoInferenceData;

  /// Analytics page: failover pie chart title
  ///
  /// In en, this message translates to:
  /// **'API Failover Statistics'**
  String get analyticsFailoverStats;

  /// Analytics page: shown when the failover chart is empty
  ///
  /// In en, this message translates to:
  /// **'No failover events'**
  String get analyticsNoFailoverEvents;

  /// Analytics page: pie chart slice label
  ///
  /// In en, this message translates to:
  /// **'Success ({count})'**
  String analyticsSuccessCount(int count);

  /// Analytics page: pie chart slice label
  ///
  /// In en, this message translates to:
  /// **'Failovers ({count})'**
  String analyticsFailoversCount(int count);

  /// Analytics page: recent telemetry list title
  ///
  /// In en, this message translates to:
  /// **'Latest Telemetry Logs'**
  String get analyticsLatestLogs;

  /// Life Hub: filter chip for every item type
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get lifeHubFilterAll;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get lifeHubFilterTasks;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Calendar'**
  String get lifeHubFilterCalendar;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Finance'**
  String get lifeHubFilterFinance;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Health'**
  String get lifeHubFilterHealth;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Projects'**
  String get lifeHubFilterProjects;

  /// Life Hub: filter chip
  ///
  /// In en, this message translates to:
  /// **'Goals'**
  String get lifeHubFilterGoals;

  /// Life Hub: agenda empty state title
  ///
  /// In en, this message translates to:
  /// **'Nothing on the board'**
  String get lifeHubAgendaEmptyTitle;

  /// Life Hub: agenda empty state message
  ///
  /// In en, this message translates to:
  /// **'Add a task, event, or log to see this week in one place.'**
  String get lifeHubAgendaEmptyMessage;

  /// Life Hub: agenda entry for today's health record
  ///
  /// In en, this message translates to:
  /// **'Today’s health log'**
  String get lifeHubHealthLogTitle;

  /// Life Hub: water amount of today's health record
  ///
  /// In en, this message translates to:
  /// **'{ml} ml water'**
  String lifeHubHealthLogWater(int ml);

  /// Life Hub: calendar pane empty state
  ///
  /// In en, this message translates to:
  /// **'No upcoming events'**
  String get lifeHubNoUpcomingEvents;

  /// Life Hub: projects pane empty state message
  ///
  /// In en, this message translates to:
  /// **'Create a project to organize your work.'**
  String get lifeHubProjectsEmptyMessage;

  /// Life Hub: goals pane empty state title
  ///
  /// In en, this message translates to:
  /// **'No goals yet'**
  String get lifeHubGoalsEmptyTitle;

  /// Life Hub: goals pane empty state message
  ///
  /// In en, this message translates to:
  /// **'Create a goal to track your aspirations.'**
  String get lifeHubGoalsEmptyMessage;

  /// Life Hub: a goal's progress
  ///
  /// In en, this message translates to:
  /// **'{percent}% complete'**
  String lifeHubGoalProgress(int percent);

  /// Live voice: tooltip of the button that shows or hides the transcript
  ///
  /// In en, this message translates to:
  /// **'Transcript'**
  String get voiceLiveTranscript;

  /// Live voice: tooltip of the button that interrupts AURA while it speaks
  ///
  /// In en, this message translates to:
  /// **'Interrupt'**
  String get voiceLiveInterrupt;

  /// Live voice: tooltip of the button that ends the session
  ///
  /// In en, this message translates to:
  /// **'End'**
  String get voiceLiveEndShort;

  /// Live voice: error on platforms without live voice support
  ///
  /// In en, this message translates to:
  /// **'Live voice is available on Android and iOS only'**
  String get voiceLiveUnsupported;

  /// Live voice: the playback engine could not start (INT-102); replies arrive as text only.
  ///
  /// In en, this message translates to:
  /// **'Audio playback is unavailable on this device. Replies are shown as text only.'**
  String get voiceLiveAudioUnavailable;

  /// Home: screen-reader label of the capture bar
  ///
  /// In en, this message translates to:
  /// **'Ask AURA anything'**
  String get homeAskAuraLabel;

  /// Home: screen-reader label of the capture bar's send button
  ///
  /// In en, this message translates to:
  /// **'Send to AURA'**
  String get homeSendToAura;

  /// Home: insights section error title
  ///
  /// In en, this message translates to:
  /// **'Could not load insights'**
  String get homeInsightsLoadFailed;

  /// Home: insights section error message
  ///
  /// In en, this message translates to:
  /// **'Pull to refresh when you are back online.'**
  String get homeInsightsLoadFailedMessage;

  /// Home: tooltip and screen-reader label of the button that asks the server to analyse today's data again
  ///
  /// In en, this message translates to:
  /// **'Refresh insights'**
  String get homeRefreshInsights;

  /// Home: screen-reader label of the button that dismisses an insight
  ///
  /// In en, this message translates to:
  /// **'Dismiss insight'**
  String get homeDismissInsight;

  /// Home: screen-reader label of a due task
  ///
  /// In en, this message translates to:
  /// **'Task: {title}'**
  String homeDueTask(String title);

  /// Home: screen-reader label of a due calendar event
  ///
  /// In en, this message translates to:
  /// **'Event: {title}'**
  String homeDueEvent(String title);

  /// Home: screen-reader label of an overdue item; item is homeDueTask or homeDueEvent
  ///
  /// In en, this message translates to:
  /// **'{item}, overdue'**
  String homeDueOverdue(String item);

  /// Notifications: title of a failover notification
  ///
  /// In en, this message translates to:
  /// **'Server inference failover'**
  String get notificationsFailoverTitle;

  /// Notifications: body of a failover notification; model is a model/path identifier
  ///
  /// In en, this message translates to:
  /// **'AURA could not complete the request on {model} and recorded a failover.'**
  String notificationsFailoverMessage(String model);

  /// Notifications: title of a failed-request notification
  ///
  /// In en, this message translates to:
  /// **'Request failed'**
  String get notificationsRequestFailedTitle;

  /// Notifications: body of a failed-request notification without its own error text
  ///
  /// In en, this message translates to:
  /// **'An AI request failed on {model}.'**
  String notificationsRequestFailedMessage(String model);

  /// Notifications: empty state title
  ///
  /// In en, this message translates to:
  /// **'Nothing to report'**
  String get notificationsEmptyTitle;

  /// Notifications: empty state message
  ///
  /// In en, this message translates to:
  /// **'You\'ll see AI failovers and request errors here.'**
  String get notificationsEmptyMessage;

  /// Notifications: error state title
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load notifications'**
  String get notificationsLoadFailed;

  /// Feedback page: empty state title
  ///
  /// In en, this message translates to:
  /// **'No corrections yet'**
  String get feedbackEmptyTitle;

  /// Feedback page: empty state message
  ///
  /// In en, this message translates to:
  /// **'Rate a Copilot answer to help AURA learn what you prefer.'**
  String get feedbackEmptyMessage;

  /// Feedback page: heading of a sent rating; date is already formatted
  ///
  /// In en, this message translates to:
  /// **'Rated {rating}/5 · {date}'**
  String feedbackRated(int rating, String date);

  /// Engine status page: latency of the last response; ms is a number
  ///
  /// In en, this message translates to:
  /// **'Last response in {ms} ms'**
  String modelsLastResponse(String ms);

  /// Engine status page: shown before any request was made
  ///
  /// In en, this message translates to:
  /// **'No requests yet this session'**
  String get modelsNoRequestsYet;

  /// Engine status page: button that probes the server again
  ///
  /// In en, this message translates to:
  /// **'Check again'**
  String get modelsCheckAgain;

  /// Engine status page: explanatory note
  ///
  /// In en, this message translates to:
  /// **'Requests are processed on AURA’s servers. There is nothing to download or configure on this device.'**
  String get modelsServerNote;

  /// Command palette: command that opens the desktop IDE shell
  ///
  /// In en, this message translates to:
  /// **'Open Desktop IDE'**
  String get paletteOpenDesktopIde;

  /// Command palette: search field hint
  ///
  /// In en, this message translates to:
  /// **'Search AURA, or jump to a screen…'**
  String get paletteSearchHint;

  /// Command palette: heading above navigation destinations
  ///
  /// In en, this message translates to:
  /// **'Go to'**
  String get paletteGoTo;

  /// Command palette: shown when nothing matches the search
  ///
  /// In en, this message translates to:
  /// **'No matches'**
  String get paletteNoMatches;

  /// Host Daemon refusal/error shown in the desktop app (daemon code command_hard_denied)
  ///
  /// In en, this message translates to:
  /// **'This command is blocked in every workspace because it could cause serious damage.'**
  String get hostdCodeCommandHardDenied;

  /// Host Daemon refusal/error shown in the desktop app (daemon code destructive_path_outside_workspace)
  ///
  /// In en, this message translates to:
  /// **'This command deletes or changes files outside the workspace, so it was refused, even though the workspace is trusted.'**
  String get hostdCodeDestructivePathOutsideWorkspace;

  /// Host Daemon refusal/error shown in the desktop app (daemon code destructive_after_leaving_workspace)
  ///
  /// In en, this message translates to:
  /// **'This command leaves the workspace folder and then deletes or changes files, so it was refused, even though the workspace is trusted.'**
  String get hostdCodeDestructiveAfterLeavingWorkspace;

  /// Host Daemon refusal/error shown in the desktop app (daemon code untrusted_shell_syntax)
  ///
  /// In en, this message translates to:
  /// **'An untrusted workspace only runs one simple read-only command: no chaining (&&, ;, |), redirection or substitution.'**
  String get hostdCodeUntrustedShellSyntax;

  /// Host Daemon refusal/error shown in the desktop app (daemon code command_needs_approval)
  ///
  /// In en, this message translates to:
  /// **'This workspace isn\'t trusted, so this command is waiting for your approval.'**
  String get hostdCodeCommandNeedsApproval;

  /// Host Daemon refusal/error shown in the desktop app (daemon code command_not_allowlisted)
  ///
  /// In en, this message translates to:
  /// **'This workspace isn\'t trusted and this command isn\'t a read-only one. Trust the workspace, or open the Desktop IDE to approve it.'**
  String get hostdCodeCommandNotAllowlisted;

  /// Host Daemon refusal/error shown in the desktop app (daemon code write_needs_approval)
  ///
  /// In en, this message translates to:
  /// **'This workspace isn\'t trusted, so this file change is waiting for your approval.'**
  String get hostdCodeWriteNeedsApproval;

  /// Host Daemon refusal/error shown in the desktop app (daemon code protected_git_hooks)
  ///
  /// In en, this message translates to:
  /// **'Writing under .git/hooks is never allowed: a hook is a program Git runs on the next commit, checkout or push.'**
  String get hostdCodeProtectedGitHooks;

  /// Host Daemon refusal/error shown in the desktop app (daemon code protected_git_config)
  ///
  /// In en, this message translates to:
  /// **'Writing to .git/config is never allowed: it can make Git run another program.'**
  String get hostdCodeProtectedGitConfig;

  /// Host Daemon refusal/error shown in the desktop app (daemon code root_not_a_directory)
  ///
  /// In en, this message translates to:
  /// **'That folder doesn\'t exist, or it isn\'t a folder.'**
  String get hostdCodeRootNotADirectory;

  /// Host Daemon refusal/error shown in the desktop app (daemon code root_is_filesystem_root)
  ///
  /// In en, this message translates to:
  /// **'A whole drive can\'t be a workspace. Choose a project folder inside it instead.'**
  String get hostdCodeRootIsFilesystemRoot;

  /// Host Daemon refusal/error shown in the desktop app (daemon code root_denylisted)
  ///
  /// In en, this message translates to:
  /// **'This system folder can never be a workspace. Choose a project folder inside it instead.'**
  String get hostdCodeRootDenylisted;

  /// Host Daemon refusal/error shown in the desktop app (daemon code outside_workspace)
  ///
  /// In en, this message translates to:
  /// **'That path is outside the workspace. Add it as its own workspace to use it.'**
  String get hostdCodeOutsideWorkspace;

  /// Host Daemon refusal/error shown in the desktop app (daemon code unauthorized)
  ///
  /// In en, this message translates to:
  /// **'File access refused the request because its key didn\'t match. Stop it, start it again, and retry.'**
  String get hostdCodeUnauthorized;

  /// Host Daemon refusal/error shown in the desktop app (daemon code internal_error)
  ///
  /// In en, this message translates to:
  /// **'File access ran into a problem: {detail}'**
  String hostdCodeInternalError(String detail);

  /// Host Daemon refusal/error shown in the desktop app (daemon code missing_parameter)
  ///
  /// In en, this message translates to:
  /// **'The request to file access was missing something it needs. Update the app and try again.'**
  String get hostdCodeMissingParameter;

  /// Host Daemon refusal/error shown in the desktop app (daemon code unknown_action)
  ///
  /// In en, this message translates to:
  /// **'File access doesn\'t know this action. It may be out of date.'**
  String get hostdCodeUnknownAction;

  /// Host Daemon refusal/error shown in the desktop app (daemon code root_not_granted)
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t one of your workspaces anymore. Add it again and try again.'**
  String get hostdCodeRootNotGranted;

  /// Host Daemon refusal/error shown in the desktop app (daemon code path_not_found)
  ///
  /// In en, this message translates to:
  /// **'That file or folder doesn\'t exist.'**
  String get hostdCodePathNotFound;

  /// Host Daemon refusal/error shown in the desktop app (daemon code file_not_utf8)
  ///
  /// In en, this message translates to:
  /// **'This file isn\'t text, so it can\'t be shown here.'**
  String get hostdCodeFileNotUtf8;

  /// Host Daemon refusal/error shown in the desktop app (daemon code operator_secret_required)
  ///
  /// In en, this message translates to:
  /// **'Only the AURA window that started file access can do this. Press Stop, then Start from this window, and try again.'**
  String get hostdCodeOperatorSecretRequired;

  /// Host Daemon refusal/error shown in the desktop app (daemon code not_a_regular_file)
  ///
  /// In en, this message translates to:
  /// **'This isn\'t a regular file (it\'s a folder, pipe or device), so it can\'t be read or written here.'**
  String get hostdCodeNotARegularFile;

  /// Host Daemon refusal/error shown in the desktop app (daemon code approval_not_found)
  ///
  /// In en, this message translates to:
  /// **'This request was already answered or has expired.'**
  String get hostdCodeApprovalNotFound;

  /// Host Daemon refusal/error shown in the desktop app (daemon code not_a_git_repository)
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t a Git repository.'**
  String get hostdCodeNotAGitRepository;

  /// Host Daemon refusal/error shown in the desktop app (daemon code git_output_not_utf8)
  ///
  /// In en, this message translates to:
  /// **'Git returned something that isn\'t text, so it can\'t be shown here.'**
  String get hostdCodeGitOutputNotUtf8;

  /// Host Daemon refusal/error shown in the desktop app (daemon code git_command_failed)
  ///
  /// In en, this message translates to:
  /// **'Git failed: {detail}'**
  String hostdCodeGitCommandFailed(String detail);

  /// Host Daemon refusal/error shown in the desktop app (daemon code unknown_diagnostics_tool)
  ///
  /// In en, this message translates to:
  /// **'File access doesn\'t know this diagnostics tool.'**
  String get hostdCodeUnknownDiagnosticsTool;

  /// Host Daemon refusal/error shown in the desktop app (daemon code task_not_found)
  ///
  /// In en, this message translates to:
  /// **'This agent task\'s workspace no longer exists.'**
  String get hostdCodeTaskNotFound;

  /// Host Daemon refusal/error shown in the desktop app (daemon code pairing_failed)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start pairing with the server: {detail}'**
  String hostdCodePairingFailed(String detail);

  /// Host Daemon refusal/error shown in the desktop app (daemon code no_pairing_session)
  ///
  /// In en, this message translates to:
  /// **'No pairing is in progress. Start pairing again.'**
  String get hostdCodeNoPairingSession;

  /// Host Daemon refusal/error shown in the desktop app (daemon code pairing_ended)
  ///
  /// In en, this message translates to:
  /// **'Pairing ended before it was approved.'**
  String get hostdCodePairingEnded;

  /// Host Daemon refusal/error shown in the desktop app (daemon code workspace_not_trusted)
  ///
  /// In en, this message translates to:
  /// **'This workspace isn\'t trusted. Trust it first to open a terminal or debugger here.'**
  String get hostdCodeWorkspaceNotTrusted;

  /// Host Daemon refusal/error shown in the desktop app (daemon code terminal_start_failed)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start the terminal: {detail}'**
  String hostdCodeTerminalStartFailed(String detail);

  /// Host Daemon error shown in the desktop app (daemon code terminal_helper_missing): the Linux terminal starts the shell through perl and could not find it
  ///
  /// In en, this message translates to:
  /// **'The terminal needs perl, which isn\'t installed or isn\'t on your PATH. Install the \"perl\" package, then restart the terminal.'**
  String get hostdCodeTerminalHelperMissing;

  /// Host Daemon refusal shown in the desktop app (daemon code terminal_limit_reached): the per-workspace cap on live terminals was reached
  ///
  /// In en, this message translates to:
  /// **'This workspace already has as many terminals open as it can hold. Close one, then try again.'**
  String get hostdCodeTerminalLimitReached;

  /// Host Daemon refusal/error shown in the desktop app (daemon code debug_start_failed)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start the debugger (debugpy): {detail}'**
  String hostdCodeDebugStartFailed(String detail);

  /// Host Daemon refusal/error shown in the desktop app (daemon code debug_unreachable)
  ///
  /// In en, this message translates to:
  /// **'The debugger (debugpy) started but couldn\'t be reached: {detail}'**
  String hostdCodeDebugUnreachable(String detail);

  /// Engineer workspaces panel: the list failed to load
  ///
  /// In en, this message translates to:
  /// **'Could not load your workspaces. Your work is not lost -- try again shortly.'**
  String get coreEngineerWorkspacesLoadFailed;

  /// Live voice closed: the server has the feature off
  ///
  /// In en, this message translates to:
  /// **'Live voice is not available on this server.'**
  String get voiceSocketUnavailable;

  /// Live voice closed: too many sessions
  ///
  /// In en, this message translates to:
  /// **'Live voice is already open on another device, or you have started it too often. Close it elsewhere or wait a few minutes, then try again.'**
  String get voiceSocketTooMany;

  /// Live voice closed: the start request was refused
  ///
  /// In en, this message translates to:
  /// **'The server could not start live voice with these settings.'**
  String get voiceSocketBadRequest;

  /// Read-aloud failed: the reply has no speakable text
  ///
  /// In en, this message translates to:
  /// **'Nothing in this reply can be read aloud.'**
  String get voiceClientNothingSpeakable;

  /// Read-aloud failed for another validation reason
  ///
  /// In en, this message translates to:
  /// **'Could not read this reply aloud.'**
  String get voiceClientCouldNotRead;

  /// Host panel status: the server refused the daemon's stored token
  ///
  /// In en, this message translates to:
  /// **'Re-pair required'**
  String get hostStatusRepairRequired;

  /// Host daemon page status: the server refused the daemon's token
  ///
  /// In en, this message translates to:
  /// **'Re-pair required: the server no longer accepts this device'**
  String get engineeringDaemonRepairRequired;

  /// Upload failed: file over the size limit
  ///
  /// In en, this message translates to:
  /// **'{kind, select, pdf{This PDF} other{This document}} is larger than the server\'s {limit} limit.'**
  String knowledgeErrTooLarge(String kind, String limit);

  /// Upload failed: rate limited
  ///
  /// In en, this message translates to:
  /// **'Too many uploads right now. Wait a minute, then try again.'**
  String get knowledgeErrRateLimited;

  /// Upload failed: the library is unavailable
  ///
  /// In en, this message translates to:
  /// **'The knowledge library is unavailable right now. Try again later.'**
  String get knowledgeErrUnavailable;

  /// Upload failed: the same upload is still in progress
  ///
  /// In en, this message translates to:
  /// **'AURA is still saving {kind, select, pdf{this PDF} other{this document}}. Refresh in a moment before trying again.'**
  String knowledgeErrInProgress(String kind);

  /// Upload timed out
  ///
  /// In en, this message translates to:
  /// **'AURA is taking a long time with {kind, select, pdf{this PDF} other{this document}}. It may still be saved: refresh to check. Trying again will not add it twice.'**
  String knowledgeErrTimeout(String kind);

  /// Upload failed: network
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA. Trying again will not add it twice.'**
  String get knowledgeErrNetwork;

  /// Upload failed: signed out
  ///
  /// In en, this message translates to:
  /// **'Sign in again to continue.'**
  String get knowledgeErrSignIn;

  /// Upload failed: not permitted
  ///
  /// In en, this message translates to:
  /// **'You do not have permission to add documents.'**
  String get knowledgeErrForbidden;

  /// Upload failed: server error
  ///
  /// In en, this message translates to:
  /// **'AURA could not save {kind, select, pdf{this PDF} other{this document}}. Trying again will not add it twice.'**
  String knowledgeErrServer(String kind);

  /// Upload rejected, with the server's reason
  ///
  /// In en, this message translates to:
  /// **'Could not add {kind, select, pdf{this PDF} other{this document}}: {reason}'**
  String knowledgeErrRejected(String kind, String reason);

  /// Upload skipped: identical content already saved
  ///
  /// In en, this message translates to:
  /// **'Already in your library, unchanged. Nothing new was saved.'**
  String get knowledgeAlreadyUnchanged;

  /// Upload skipped: everything quarantined
  ///
  /// In en, this message translates to:
  /// **'Not saved: every passage was held back by the safety check.'**
  String get knowledgeNotSavedQuarantined;

  /// Upload skipped for another reason (server code shown)
  ///
  /// In en, this message translates to:
  /// **'Not saved ({reason}).'**
  String knowledgeNotSavedReason(String reason);

  /// Host panel: why re-pairing is required
  ///
  /// In en, this message translates to:
  /// **'The server no longer accepts this device (expired, revoked, or your account lacks Engineer access). Pair again to reconnect.'**
  String get hostRepairExplanation;

  /// Knowledge: delete refused, with the server's message
  ///
  /// In en, this message translates to:
  /// **'Could not delete this document: {reason}'**
  String knowledgeDeleteFailedReason(String reason);

  /// Knowledge: delete failed, server unreachable
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA to delete this document.'**
  String get knowledgeDeleteUnreachable;

  /// Today screen: dismissing an insight failed
  ///
  /// In en, this message translates to:
  /// **'Could not dismiss this insight. Try again shortly.'**
  String get homeInsightDismissFailed;

  /// Engineer consent notice, version 2026-11-17 (kEngineerConsentNoticeVersion). Owner-reviewed wording: change it only together with that constant and the backend's CURRENT_NOTICE_VERSION. Title. The Arabic text of this notice (app_ar.arb) is a draft that awaits the owner's review (O-03) before it is relied on as the notice an Arabic-speaking user agreed to.
  ///
  /// In en, this message translates to:
  /// **'The Engineer uses Claude, by Anthropic'**
  String get engineerConsentTitle;

  /// Engineer consent notice, version 2026-11-17 (kEngineerConsentNoticeVersion). Owner-reviewed wording: change it only together with that constant and the backend's CURRENT_NOTICE_VERSION. Paragraph 1. The Arabic text of this notice (app_ar.arb) is a draft that awaits the owner's review (O-03) before it is relied on as the notice an Arabic-speaking user agreed to.
  ///
  /// In en, this message translates to:
  /// **'To work on your code, the Engineer sends what it reads and runs to Claude, an AI model run by Anthropic, a company outside AURA.'**
  String get engineerConsentBodyWhat;

  /// Engineer consent notice, version 2026-11-17 (kEngineerConsentNoticeVersion). Owner-reviewed wording: change it only together with that constant and the backend's CURRENT_NOTICE_VERSION. Paragraph 2. The Arabic text of this notice (app_ar.arb) is a draft that awaits the owner's review (O-03) before it is relied on as the notice an Arabic-speaking user agreed to.
  ///
  /// In en, this message translates to:
  /// **'That includes the messages you send the Engineer, the contents of files it opens in folders you granted or repositories you connected, and the output of commands it runs — which can include anything those commands print.'**
  String get engineerConsentBodyIncludes;

  /// Engineer consent notice, version 2026-11-17 (kEngineerConsentNoticeVersion). Owner-reviewed wording: change it only together with that constant and the backend's CURRENT_NOTICE_VERSION. Paragraph 3. The Arabic text of this notice (app_ar.arb) is a draft that awaits the owner's review (O-03) before it is relied on as the notice an Arabic-speaking user agreed to.
  ///
  /// In en, this message translates to:
  /// **'Nothing is sent until you agree. You can withdraw in Settings → Engineer at any time; the Engineer then stops until you agree again. Other AURA features are not affected.'**
  String get engineerConsentBodyChoice;

  /// Consent sheet: accept the notice and send
  ///
  /// In en, this message translates to:
  /// **'Agree and continue'**
  String get engineerConsentAgree;

  /// Consent sheet: decline for now; nothing is sent
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get engineerConsentNotNow;

  /// Consent sheet: the accept request failed; the message was not sent
  ///
  /// In en, this message translates to:
  /// **'Couldn’t save your answer. {reason}'**
  String engineerConsentSaveFailed(String reason);

  /// Shown instead of the notice when the server's current notice version is not the one this app carries
  ///
  /// In en, this message translates to:
  /// **'Update AURA to use the Engineer'**
  String get engineerConsentUpdateTitle;

  /// Body for engineerConsentUpdateTitle
  ///
  /// In en, this message translates to:
  /// **'The notice about what the Engineer sends to Anthropic has changed, and this version of the app can’t show the new one. Update the app to read it and continue.'**
  String get engineerConsentUpdateBody;

  /// Dismisses the update-the-app notice
  ///
  /// In en, this message translates to:
  /// **'OK'**
  String get engineerConsentUpdateOk;

  /// Transcript row for a turn the server refused with consent_required. No Retry: agreeing in the sheet resends it
  ///
  /// In en, this message translates to:
  /// **'The Engineer didn’t run this: it needs your agreement before it sends anything to Anthropic. Nothing was sent to Anthropic.'**
  String get engineerConsentNeededNotice;

  /// Transcript row for a turn refused with user_quota_exhausted; time is the reset moment in the device's local time
  ///
  /// In en, this message translates to:
  /// **'You’ve reached today’s Engineer limit. It resets at {time}.'**
  String engineerLimitReached(String time);

  /// Same as engineerLimitReached when the server did not say when the limit resets
  ///
  /// In en, this message translates to:
  /// **'You’ve reached today’s Engineer limit. Try again after it resets.'**
  String get engineerLimitReachedNoTime;

  /// Settings → Engineer: consent row title while loading or on error
  ///
  /// In en, this message translates to:
  /// **'Sharing code with Anthropic'**
  String get engineerConsentStatusTitle;

  /// Settings → Engineer: consent is current
  ///
  /// In en, this message translates to:
  /// **'Sharing code with Anthropic: on since {date}'**
  String engineerConsentStatusOn(String date);

  /// Settings → Engineer: consent is on but the server sent no date
  ///
  /// In en, this message translates to:
  /// **'Sharing code with Anthropic: on'**
  String get engineerConsentStatusOnNoDate;

  /// Settings → Engineer: no current consent
  ///
  /// In en, this message translates to:
  /// **'Sharing code with Anthropic: off'**
  String get engineerConsentStatusOff;

  /// Subtitle when consent is on
  ///
  /// In en, this message translates to:
  /// **'The Engineer sends what it reads and runs to Claude'**
  String get engineerConsentStatusOnSubtitle;

  /// Subtitle when consent is off
  ///
  /// In en, this message translates to:
  /// **'The Engineer asks before it sends anything'**
  String get engineerConsentStatusOffSubtitle;

  /// Subtitle while the consent status loads
  ///
  /// In en, this message translates to:
  /// **'Checking…'**
  String get engineerConsentStatusLoading;

  /// Subtitle when the consent status failed to load
  ///
  /// In en, this message translates to:
  /// **'Couldn’t check. Tap to try again.'**
  String get engineerConsentStatusError;

  /// Settings → Engineer: withdraw consent button
  ///
  /// In en, this message translates to:
  /// **'Withdraw'**
  String get engineerConsentWithdraw;

  /// Withdraw confirmation dialog title
  ///
  /// In en, this message translates to:
  /// **'Stop sharing code with Anthropic?'**
  String get engineerConsentWithdrawTitle;

  /// Withdraw confirmation dialog body
  ///
  /// In en, this message translates to:
  /// **'The Engineer stops until you agree again. Other AURA features are not affected.'**
  String get engineerConsentWithdrawBody;

  /// Snackbar after a successful withdraw
  ///
  /// In en, this message translates to:
  /// **'Withdrawn. The Engineer will ask before it sends anything again.'**
  String get engineerConsentWithdrawn;

  /// Snackbar when withdraw failed
  ///
  /// In en, this message translates to:
  /// **'Couldn’t withdraw. {reason}'**
  String engineerConsentWithdrawFailed(String reason);

  /// Shown at /ide on a platform without the Desktop IDE (macOS, mobile, web)
  ///
  /// In en, this message translates to:
  /// **'The desktop IDE isn\'t available on this platform yet'**
  String get desktopIdeUnavailableTitle;

  /// Explains where the Desktop IDE runs
  ///
  /// In en, this message translates to:
  /// **'It runs in AURA on Windows and Linux. Everything else in AURA works here as usual.'**
  String get desktopIdeUnavailableBody;

  /// Button from the desktop-IDE-unavailable page back to Home
  ///
  /// In en, this message translates to:
  /// **'Go to Home'**
  String get desktopIdeUnavailableGoHome;

  /// Desktop toggle (WP8, D-10b) that lets phone and web Engineer turns use this computer
  ///
  /// In en, this message translates to:
  /// **'Allow control from my phone and the web'**
  String get hostdRemoteControlTitle;

  /// One-line explanation under the remote-control toggle
  ///
  /// In en, this message translates to:
  /// **'When on, the Engineer can work on this computer\'s granted folders from your phone or the web. Every change and command waits for your approval first, on that device or here. Turn it off here any time.'**
  String get hostdRemoteControlExplanation;

  /// Confirmation dialog title before remote control is turned on
  ///
  /// In en, this message translates to:
  /// **'Allow control from your phone and the web?'**
  String get hostdRemoteControlConfirmTitle;

  /// Confirmation dialog body before remote control is turned on
  ///
  /// In en, this message translates to:
  /// **'Anyone signed in to your AURA account on a phone or in a browser will be able to ask the Engineer to read, change and run commands in this computer\'s granted folders. Each change and command still waits for your approval, on that device or here. You can turn this off here at any time.'**
  String get hostdRemoteControlConfirmBody;

  /// Confirm button that turns remote control on
  ///
  /// In en, this message translates to:
  /// **'Allow'**
  String get hostdRemoteControlConfirmAllow;

  /// Snackbar when the daemon refused or could not be reached
  ///
  /// In en, this message translates to:
  /// **'Could not change remote control: {error}'**
  String hostdRemoteControlFailed(String error);

  /// Label of the folder picker in the Engineer chat desktop bar
  ///
  /// In en, this message translates to:
  /// **'Folder on your computer'**
  String get engineerDesktopFolderLabel;

  /// Engineer chat desktop bar: GET /api/v3/host/folders failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t check your computer'**
  String get engineerDesktopCheckFailed;

  /// Tooltip of the desktop bar's refresh button
  ///
  /// In en, this message translates to:
  /// **'Check again'**
  String get engineerDesktopRefresh;

  /// The part of the desktop app that lets AURA read and change files in shared folders (the local daemon)
  ///
  /// In en, this message translates to:
  /// **'File access'**
  String get fileAccessTitle;

  /// File access is on
  ///
  /// In en, this message translates to:
  /// **'On'**
  String get fileAccessOn;

  /// File access is on and starts whenever AURA opens
  ///
  /// In en, this message translates to:
  /// **'On, starts with AURA'**
  String get fileAccessOnWithApp;

  /// File access, or control from the phone, is off
  ///
  /// In en, this message translates to:
  /// **'Off'**
  String get fileAccessOff;

  /// Asked once, the first time Start is pressed
  ///
  /// In en, this message translates to:
  /// **'Start file access when AURA opens?'**
  String get fileAccessAskTitle;

  /// Body of fileAccessAskTitle
  ///
  /// In en, this message translates to:
  /// **'AURA can then read and change files in the folders you shared, without you pressing Start each time. What needs your approval stays the same.\n\nYou can change this in Settings, Remote Control.'**
  String get fileAccessAskBody;

  /// Start file access every time AURA opens
  ///
  /// In en, this message translates to:
  /// **'Always'**
  String get fileAccessAskAlways;

  /// Start file access now, and not by itself later
  ///
  /// In en, this message translates to:
  /// **'Just this time'**
  String get fileAccessAskOnce;

  /// Settings switch
  ///
  /// In en, this message translates to:
  /// **'Start file access when AURA opens'**
  String get fileAccessWithAppTitle;

  /// Under the settings switch
  ///
  /// In en, this message translates to:
  /// **'Closing AURA doesn\'t stop file access. Press Stop to turn it off: it then stays off until you press Start.'**
  String get fileAccessWithAppNote;

  /// When file access last ended: Stop was pressed. when is a date and time
  ///
  /// In en, this message translates to:
  /// **'You turned it off on {when}.'**
  String fileAccessEndTurnedOff(String when);

  /// When file access last ended: the daemon exited though Stop was not pressed here
  ///
  /// In en, this message translates to:
  /// **'It closed on {when}, and not from this app.'**
  String fileAccessEndClosed(String when);

  /// When file access last ended: the daemon crashed
  ///
  /// In en, this message translates to:
  /// **'It crashed on {when} (code {code}).'**
  String fileAccessEndCrashed(String when, int code);

  /// A saved daemon path wins over the one that came with the app
  ///
  /// In en, this message translates to:
  /// **'File access runs an older or different copy, which app updates don\'t replace: {path}'**
  String fileAccessOtherCopy(String path);

  /// Goes back to the daemon bundled with this app
  ///
  /// In en, this message translates to:
  /// **'Use the one that came with AURA'**
  String get fileAccessUseBundled;

  /// After fileAccessUseBundled
  ///
  /// In en, this message translates to:
  /// **'File access now uses the copy that came with AURA.'**
  String get fileAccessUseBundledDone;

  /// Above the checklist in Remote Control
  ///
  /// In en, this message translates to:
  /// **'Three things let your phone start sessions here.'**
  String get phoneReadyIntro;

  /// Above the checklist when all three are done
  ///
  /// In en, this message translates to:
  /// **'Your phone can start sessions here.'**
  String get phoneReadyDone;

  /// Checklist: a folder is shared with AURA
  ///
  /// In en, this message translates to:
  /// **'Shared folder'**
  String get phoneReadyFolder;

  /// Checklist: the first shared folder and how many others
  ///
  /// In en, this message translates to:
  /// **'{path} and {count} more'**
  String phoneReadyFolderMore(String path, int count);

  /// Checklist: no folder is shared and none is open
  ///
  /// In en, this message translates to:
  /// **'Open a folder in AURA, then share it.'**
  String get phoneReadyOpenFolder;

  /// New session, while the computer is being asked
  ///
  /// In en, this message translates to:
  /// **'Checking…'**
  String get engineerComputerChecking;

  /// The computer can take a code session now
  ///
  /// In en, this message translates to:
  /// **'Ready'**
  String get engineerComputerReady;

  /// AURA is open on the computer, but the part of it that works on files is not running
  ///
  /// In en, this message translates to:
  /// **'File access is off'**
  String get engineerComputerFileAccessOff;

  /// The computer does not allow control from the phone and the web
  ///
  /// In en, this message translates to:
  /// **'Phone control is off'**
  String get engineerComputerControlOff;

  /// The computer has shared no folder with AURA
  ///
  /// In en, this message translates to:
  /// **'No folder shared yet'**
  String get engineerComputerNoFolder;

  /// AURA is not open on the computer
  ///
  /// In en, this message translates to:
  /// **'Offline'**
  String get engineerComputerIsOffline;

  /// The step left when file access is off; Start is hostStart
  ///
  /// In en, this message translates to:
  /// **'AURA is open on your computer. There, press Start next to “File access is off”.'**
  String get engineerComputerStepStart;

  /// The step left when phone control is off; the switch is hostdRemoteControlTitle
  ///
  /// In en, this message translates to:
  /// **'On your computer, open Settings, Remote Control and turn on “Allow control from my phone and the web”.'**
  String get engineerComputerStepControl;

  /// The step left when no folder is shared; the button is explorerGrantAccess
  ///
  /// In en, this message translates to:
  /// **'On your computer, open a folder in AURA and press “Share this folder”.'**
  String get engineerComputerStepFolder;

  /// The step left when the computer is offline
  ///
  /// In en, this message translates to:
  /// **'Open AURA on your computer, then check again.'**
  String get engineerComputerStepOpen;

  /// New session, when no computer is paired
  ///
  /// In en, this message translates to:
  /// **'Pair your computer with this account to start sessions on it.'**
  String get engineerComputerStepPair;

  /// aura_hostd error code git_push_needs_approval (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Any git push by the agent waits for your approval.'**
  String get hostdCodeGitPushNeedsApproval;

  /// Host Daemon refusal/error shown in the desktop app (daemon code shell_escape_needs_approval)
  ///
  /// In en, this message translates to:
  /// **'This command runs code from a string (like sh -c, eval or python -c), so even in a trusted folder it waits for your approval.'**
  String get hostdCodeShellEscapeNeedsApproval;

  /// aura_hostd error code path_outside_trusted_folder (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'This command reaches outside this trusted folder, so it waits for your approval.'**
  String get hostdCodePathOutsideTrustedFolder;

  /// aura_hostd error code remote_command_needs_confirmation (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Commands sent from your phone or the web wait for your approval there first.'**
  String get hostdCodeRemoteCommandNeedsConfirmation;

  /// aura_hostd error code protected_git_dir_file (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Writing a .git file that points Git somewhere else is always refused.'**
  String get hostdCodeProtectedGitDirFile;

  /// aura_hostd error code remote_control_disabled (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Remote control is off on this computer. Turn on \"Allow control from my phone and the web\" on the computer.'**
  String get hostdCodeRemoteControlDisabled;

  /// aura_hostd error code remote_confirmation_required (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Changes from your phone or the web must be approved there first.'**
  String get hostdCodeRemoteConfirmationRequired;

  /// aura_hostd error code invalid_task_key (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'File access didn\'t recognize this task. Update the app and try again.'**
  String get hostdCodeInvalidTaskKey;

  /// aura_hostd error code isolated_task_unresolved (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t set up an isolated copy of the folder for this task.'**
  String get hostdCodeIsolatedTaskUnresolved;

  /// aura_hostd error code invalid_origin (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'File access couldn\'t tell where this request came from, so it refused it. Update the app and try again.'**
  String get hostdCodeInvalidOrigin;

  /// aura_hostd error code secret_read_remote (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'That looks like a file of secrets in a folder you haven\'t trusted, so it can\'t be read from your phone or the web. Read it from the desktop app, or trust the folder there.'**
  String get hostdCodeSecretReadRemote;

  /// aura_hostd error code unknown_task (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'File access on this computer restarted during this task, so it no longer knows it. Ask again to start a new one.'**
  String get hostdCodeUnknownTask;

  /// aura_hostd error code diagnostics_untrusted (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Problems runs only in trusted folders. Trust this folder to check it.'**
  String get hostdCodeDiagnosticsUntrusted;

  /// aura_hostd error code invalid_request_body (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'The request to file access wasn\'t in the form it expects. Update the app and try again.'**
  String get hostdCodeInvalidRequestBody;

  /// Engineer panel banner (D-13): the bound folder is not a git repository
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t a git repository'**
  String get gitInitBannerTitle;

  /// Engineer panel banner body: why isolation needs git (D-09, D-13)
  ///
  /// In en, this message translates to:
  /// **'The Engineer works in its own copy of the folder so every change can be reviewed and undone, and that needs git. Initialize git here to let it start.'**
  String get gitInitBannerBody;

  /// Button that makes the folder a git repository (D-13)
  ///
  /// In en, this message translates to:
  /// **'Initialize git here'**
  String get gitInitButton;

  /// Compact button in the phone/web desktop bar (D-13)
  ///
  /// In en, this message translates to:
  /// **'Initialize git'**
  String get gitInitButtonShort;

  /// Confirmation dialog title before git init (D-13)
  ///
  /// In en, this message translates to:
  /// **'Initialize git in this folder?'**
  String get gitInitConfirmTitle;

  /// Confirmation dialog body before git init: what it does and what it commits (D-13)
  ///
  /// In en, this message translates to:
  /// **'This runs git init in {path} and commits the folder\'s current files as a first commit, on this computer only. Files your .gitignore lists are left out; everything else — including files like .env — goes into that local commit, so add a .gitignore first if you need one.'**
  String gitInitConfirmBody(String path);

  /// Confirm button of the git-init dialog
  ///
  /// In en, this message translates to:
  /// **'Initialize'**
  String get gitInitConfirmAction;

  /// Snackbar after a successful git init
  ///
  /// In en, this message translates to:
  /// **'Git is ready in this folder.'**
  String get gitInitDone;

  /// Snackbar when git init failed or was refused
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t initialize git: {error}'**
  String gitInitFailed(String error);

  /// Phone/web desktop bar: the chosen folder is not a git repository (D-13)
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t a git repository yet — the Engineer needs one to work on its own copy.'**
  String get engineerDesktopNotGit;

  /// aura_hostd error code isolation_needs_git (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'This folder isn\'t a git repository, so the Engineer can\'t work on its own copy of it — use Initialize git here first.'**
  String get hostdCodeIsolationNeedsGit;

  /// aura_hostd error code already_a_git_repo (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'This folder is already a git repository.'**
  String get hostdCodeAlreadyAGitRepo;

  /// aura_hostd error code git_init_failed; detail is git's own output
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t initialize git here: {detail}'**
  String hostdCodeGitInitFailed(String detail);

  /// aura_hostd error code approval_queue_full (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Too many changes are waiting for your approval; answer some first.'**
  String get hostdCodeApprovalQueueFull;

  /// Chat: an approval resent after its first answer was lost; the action had already run
  ///
  /// In en, this message translates to:
  /// **'This was already approved and has run; its answer was cut off. Check the result before asking again.'**
  String get chatApprovalAlreadyUsedNotice;

  /// Transcript row when an approval came back confirmation_invalid (expired, used or unknown); no Retry
  ///
  /// In en, this message translates to:
  /// **'This approval expired. Ask again.'**
  String get chatApprovalExpiredNotice;

  /// Status bar: tooltip of the daemon item when it must be paired again (G-12)
  ///
  /// In en, this message translates to:
  /// **'The server no longer accepts this computer. Click to pair it again.'**
  String get ideStatusRepairTooltip;

  /// Explorer: snackbar on non-Windows platforms
  ///
  /// In en, this message translates to:
  /// **'Reveal in filesystem is only supported on Windows for now'**
  String get explorerRevealWindowsOnly;

  /// Sign in with Apple button on the login page
  ///
  /// In en, this message translates to:
  /// **'Continue with Apple'**
  String get loginApple;

  /// Opens the email and password form on the login page
  ///
  /// In en, this message translates to:
  /// **'Continue with email'**
  String get loginEmail;

  /// Email address field
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get emailFieldLabel;

  /// Password field
  ///
  /// In en, this message translates to:
  /// **'Password'**
  String get passwordFieldLabel;

  /// Password confirmation field when creating an account
  ///
  /// In en, this message translates to:
  /// **'Confirm password'**
  String get confirmPasswordFieldLabel;

  /// Display name field when creating an account
  ///
  /// In en, this message translates to:
  /// **'Name'**
  String get nameFieldLabel;

  /// Submits the email and password form
  ///
  /// In en, this message translates to:
  /// **'Sign in'**
  String get emailSignInAction;

  /// Submits the create-account form
  ///
  /// In en, this message translates to:
  /// **'Create account'**
  String get emailCreateAccountAction;

  /// Switches the email form to password reset
  ///
  /// In en, this message translates to:
  /// **'Forgot password?'**
  String get emailForgotPassword;

  /// Switches the email form to account creation
  ///
  /// In en, this message translates to:
  /// **'New to AURA? Create an account'**
  String get emailSwitchToRegister;

  /// Switches the email form back to sign-in
  ///
  /// In en, this message translates to:
  /// **'Already have an account? Sign in'**
  String get emailSwitchToSignIn;

  /// Submits the password reset form
  ///
  /// In en, this message translates to:
  /// **'Send reset link'**
  String get emailSendReset;

  /// Shown after a reset request; never says whether the account exists
  ///
  /// In en, this message translates to:
  /// **'If an account exists for that address, we\'ve sent a reset link.'**
  String get emailResetSent;

  /// Validation message for the email field
  ///
  /// In en, this message translates to:
  /// **'Enter a valid email address.'**
  String get emailInvalid;

  /// Validation message for a short password
  ///
  /// In en, this message translates to:
  /// **'Use at least 8 characters.'**
  String get passwordTooShort;

  /// Validation message when the confirmation differs
  ///
  /// In en, this message translates to:
  /// **'The passwords don\'t match.'**
  String get passwordsDontMatch;

  /// Shown until an email/password account verifies its address
  ///
  /// In en, this message translates to:
  /// **'Check your inbox to verify your email. You\'ll need it to create or join a team.'**
  String get verifyEmailBanner;

  /// Resends the verification email
  ///
  /// In en, this message translates to:
  /// **'Resend'**
  String get verifyEmailResend;

  /// Sign-in failure: wrong email or password
  ///
  /// In en, this message translates to:
  /// **'That email and password don\'t match an account.'**
  String get identityWrongCredentials;

  /// Account creation failure: email taken
  ///
  /// In en, this message translates to:
  /// **'An account already uses this email. Sign in instead.'**
  String get identityEmailInUse;

  /// Account creation failure: weak password
  ///
  /// In en, this message translates to:
  /// **'Choose a stronger password.'**
  String get identityWeakPassword;

  /// Sign-in failure: malformed email
  ///
  /// In en, this message translates to:
  /// **'That email address isn\'t valid.'**
  String get identityInvalidEmail;

  /// Sign-in failure: offline
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t reach the sign-in service. Check your connection.'**
  String get identityNetwork;

  /// Sign-in failure: the email is registered with a different method
  ///
  /// In en, this message translates to:
  /// **'This email already uses another sign-in method. Sign in with that method instead.'**
  String get identityDifferentMethod;

  /// Sign-in failure: provider not configured or other error
  ///
  /// In en, this message translates to:
  /// **'This sign-in method isn\'t available right now.'**
  String get identityUnavailable;

  /// Re-checks the account after the user clicked the verification link
  ///
  /// In en, this message translates to:
  /// **'I\'ve verified'**
  String get verifyEmailDone;

  /// Settings row opening the workspace switcher
  ///
  /// In en, this message translates to:
  /// **'Workspace'**
  String get workspaceTileTitle;

  /// Name shown for the person's own workspace
  ///
  /// In en, this message translates to:
  /// **'Personal'**
  String get workspacePersonal;

  /// Title of the workspace switcher sheet
  ///
  /// In en, this message translates to:
  /// **'Switch workspace'**
  String get workspaceSwitcherTitle;

  /// Action that creates a team workspace
  ///
  /// In en, this message translates to:
  /// **'Create a team'**
  String get workspaceCreateTeam;

  /// Opens the active team's settings
  ///
  /// In en, this message translates to:
  /// **'Team settings'**
  String get workspaceTeamSettings;

  /// Workspace role
  ///
  /// In en, this message translates to:
  /// **'Owner'**
  String get workspaceRoleOwner;

  /// Workspace role
  ///
  /// In en, this message translates to:
  /// **'Admin'**
  String get workspaceRoleAdmin;

  /// Workspace role
  ///
  /// In en, this message translates to:
  /// **'Member'**
  String get workspaceRoleMember;

  /// Field label when creating a team
  ///
  /// In en, this message translates to:
  /// **'Team name'**
  String get teamNameLabel;

  /// Confirms creating a team
  ///
  /// In en, this message translates to:
  /// **'Create'**
  String get teamCreateAction;

  /// Section header for team members
  ///
  /// In en, this message translates to:
  /// **'Members'**
  String get teamMembersSection;

  /// Section header for open invites
  ///
  /// In en, this message translates to:
  /// **'Pending invites'**
  String get teamInvitesSection;

  /// Marks the signed-in person in the members list
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get teamYou;

  /// Opens the invite dialog
  ///
  /// In en, this message translates to:
  /// **'Invite'**
  String get teamInviteAction;

  /// Invite dialog field
  ///
  /// In en, this message translates to:
  /// **'Email address'**
  String get teamInviteEmailLabel;

  /// Dialog title after inviting someone
  ///
  /// In en, this message translates to:
  /// **'Invite created'**
  String get teamInviteSentTitle;

  /// Explains the invite link
  ///
  /// In en, this message translates to:
  /// **'Send this link to {email}. It works once and expires in a few days. If email is set up for AURA, we sent it too.'**
  String teamInviteSentBody(String email);

  /// Copies the invite link
  ///
  /// In en, this message translates to:
  /// **'Copy link'**
  String get teamCopyLink;

  /// Snackbar after copying
  ///
  /// In en, this message translates to:
  /// **'Link copied'**
  String get teamLinkCopied;

  /// Member action
  ///
  /// In en, this message translates to:
  /// **'Make admin'**
  String get teamMakeAdmin;

  /// Member action
  ///
  /// In en, this message translates to:
  /// **'Make member'**
  String get teamMakeMember;

  /// Member action: transfer ownership
  ///
  /// In en, this message translates to:
  /// **'Make owner'**
  String get teamMakeOwner;

  /// Member action
  ///
  /// In en, this message translates to:
  /// **'Remove from team'**
  String get teamRemove;

  /// Cancels a pending invite
  ///
  /// In en, this message translates to:
  /// **'Revoke'**
  String get teamRevokeInvite;

  /// Confirms ownership transfer
  ///
  /// In en, this message translates to:
  /// **'Make {who} the owner? You\'ll become an admin, and only they can manage billing or delete the team.'**
  String teamMakeOwnerConfirm(String who);

  /// Confirms removing a member
  ///
  /// In en, this message translates to:
  /// **'Remove {who} from the team?'**
  String teamRemoveConfirm(String who);

  /// Leaves the team
  ///
  /// In en, this message translates to:
  /// **'Leave team'**
  String get teamLeave;

  /// Confirms leaving
  ///
  /// In en, this message translates to:
  /// **'Leave {name}? You\'ll lose access to its shared documents and chats.'**
  String teamLeaveConfirm(String name);

  /// Deletes the team
  ///
  /// In en, this message translates to:
  /// **'Delete team'**
  String get teamDelete;

  /// Confirms deleting a team
  ///
  /// In en, this message translates to:
  /// **'Delete {name} for everyone? Its shared documents and chats are removed. This can\'t be undone.'**
  String teamDeleteConfirm(String name);

  /// Shown when deleting a team whose App Store subscription is still renewing (D-BILL-3)
  ///
  /// In en, this message translates to:
  /// **'This team\'s subscription was bought in the App Store. Deleting the team does not cancel it: Apple keeps charging you until you cancel it there. On your iPhone or iPad, open Settings, tap your name, then Subscriptions, and cancel AURA. We\'ll also email this to the team\'s billing address.'**
  String get teamDeleteStoreWarningApple;

  /// Shown when deleting a team whose Google Play subscription is still renewing (D-BILL-3)
  ///
  /// In en, this message translates to:
  /// **'This team\'s subscription was bought on Google Play. Deleting the team does not cancel it: Google keeps charging you until you cancel it there. In the Google Play app, tap your profile picture, then Payments & subscriptions, then Subscriptions, and cancel AURA. We\'ll also email this to the team\'s billing address.'**
  String get teamDeleteStoreWarningGoogle;

  /// Shown to members in team settings
  ///
  /// In en, this message translates to:
  /// **'Only the owner and admins can invite or change members.'**
  String get teamReadOnlyNote;

  /// Plan page title
  ///
  /// In en, this message translates to:
  /// **'Plan and usage'**
  String get planTitle;

  /// Current plan line
  ///
  /// In en, this message translates to:
  /// **'Plan: {plan}'**
  String planCurrent(String plan);

  /// Usage line
  ///
  /// In en, this message translates to:
  /// **'Messages this month: {used} of {allowed}'**
  String planMessages(String used, String allowed);

  /// When the monthly count resets
  ///
  /// In en, this message translates to:
  /// **'Resets on {date}'**
  String planResets(String date);

  /// Storage usage
  ///
  /// In en, this message translates to:
  /// **'Knowledge storage: {used} of {allowed}'**
  String planStorage(String used, String allowed);

  /// Plan feature
  ///
  /// In en, this message translates to:
  /// **'Engineer agent included'**
  String get planEngineerIncluded;

  /// Plan feature not included
  ///
  /// In en, this message translates to:
  /// **'Engineer agent: Pro and Team plans'**
  String get planEngineerNotIncluded;

  /// Team seats
  ///
  /// In en, this message translates to:
  /// **'Seats: {seats}'**
  String planSeats(String seats);

  /// Subscription status
  ///
  /// In en, this message translates to:
  /// **'Subscription: {status}'**
  String planSubscriptionStatus(String status);

  /// End of the paid period
  ///
  /// In en, this message translates to:
  /// **'Paid through {date}'**
  String planPaidThrough(String date);

  /// Grace end
  ///
  /// In en, this message translates to:
  /// **'Full access until {date}, then the Free plan'**
  String planGraceUntil(String date);

  /// Section of receipts
  ///
  /// In en, this message translates to:
  /// **'Payments'**
  String get planPaymentsSection;

  /// Section header
  ///
  /// In en, this message translates to:
  /// **'Upgrade'**
  String get planUpgradeSection;

  /// Starts a Pro checkout
  ///
  /// In en, this message translates to:
  /// **'Get Pro'**
  String get planUpgradePro;

  /// Starts a Team checkout
  ///
  /// In en, this message translates to:
  /// **'Get Team'**
  String get planUpgradeTeam;

  /// Seat count field
  ///
  /// In en, this message translates to:
  /// **'Seats'**
  String get planSeatsLabel;

  /// Name of the Free plan (server slug `free`)
  ///
  /// In en, this message translates to:
  /// **'Free'**
  String get planNameFree;

  /// Name of the Pro plan (server slug `pro`)
  ///
  /// In en, this message translates to:
  /// **'Pro'**
  String get planNamePro;

  /// Name of the Team plan (server slug `team`)
  ///
  /// In en, this message translates to:
  /// **'Team'**
  String get planNameTeam;

  /// Seat count field: the text is not a whole number of at least 1
  ///
  /// In en, this message translates to:
  /// **'Enter a whole number of seats, 1 or more.'**
  String get planSeatsInvalid;

  /// Subscription status `pending`
  ///
  /// In en, this message translates to:
  /// **'Awaiting payment'**
  String get subscriptionStatusPending;

  /// Subscription status `active`
  ///
  /// In en, this message translates to:
  /// **'Active'**
  String get subscriptionStatusActive;

  /// Subscription status `past_due`
  ///
  /// In en, this message translates to:
  /// **'Payment overdue'**
  String get subscriptionStatusPastDue;

  /// Subscription status `grace`
  ///
  /// In en, this message translates to:
  /// **'In grace period'**
  String get subscriptionStatusGrace;

  /// Subscription status `canceled`
  ///
  /// In en, this message translates to:
  /// **'Canceled'**
  String get subscriptionStatusCanceled;

  /// Subscription status `expired`
  ///
  /// In en, this message translates to:
  /// **'Expired'**
  String get subscriptionStatusExpired;

  /// Shown on iOS and Android for a team workspace: no store purchase and no mention of another way to pay
  ///
  /// In en, this message translates to:
  /// **'Team plans can\'t be bought in this app.'**
  String get planTeamNotInApp;

  /// In-app purchase button with the store's localized price
  ///
  /// In en, this message translates to:
  /// **'Upgrade to Pro · {price}'**
  String planStoreBuy(String price);

  /// After the store confirms, while AURA waits for the store's notification
  ///
  /// In en, this message translates to:
  /// **'Purchase received. Activating your plan…'**
  String get planStoreWaiting;

  /// The store's notification has not reached AURA yet, or the purchase awaits approval
  ///
  /// In en, this message translates to:
  /// **'Purchase received. Your plan will update in a few minutes.'**
  String get planStorePending;

  /// Opens the App Store's or Google Play's own subscription management
  ///
  /// In en, this message translates to:
  /// **'Manage subscription'**
  String get planStoreManage;

  /// A store subscription bought on the other mobile platform
  ///
  /// In en, this message translates to:
  /// **'Your subscription is managed in your other device\'s app store.'**
  String get planStoreOtherDevice;

  /// On the web or desktop, for a subscription bought in a store
  ///
  /// In en, this message translates to:
  /// **'This subscription is managed in the App Store or Google Play.'**
  String get planStoreElsewhere;

  /// On iOS and Android while a Fawry subscription is live: no second purchase
  ///
  /// In en, this message translates to:
  /// **'You already have a subscription.'**
  String get planFawryActive;

  /// The store reported an error
  ///
  /// In en, this message translates to:
  /// **'The purchase didn\'t go through.'**
  String get planStoreFailed;

  /// Shown to non-owners
  ///
  /// In en, this message translates to:
  /// **'Only the workspace owner can change the plan.'**
  String get planOwnerOnly;

  /// Billing is off on this server
  ///
  /// In en, this message translates to:
  /// **'Upgrades are not available yet.'**
  String get planBillingOff;

  /// Cancels at period end
  ///
  /// In en, this message translates to:
  /// **'Cancel subscription'**
  String get planCancel;

  /// Confirms cancelling
  ///
  /// In en, this message translates to:
  /// **'Cancel the subscription? You keep your plan until the end of what you paid for.'**
  String get planCancelConfirm;

  /// Checkout result title
  ///
  /// In en, this message translates to:
  /// **'Pay with Fawry'**
  String get checkoutTitle;

  /// Fawry reference
  ///
  /// In en, this message translates to:
  /// **'Reference number: {reference}'**
  String checkoutReference(String reference);

  /// Amount to pay
  ///
  /// In en, this message translates to:
  /// **'Amount: {amount}'**
  String checkoutAmount(String amount);

  /// Reference expiry
  ///
  /// In en, this message translates to:
  /// **'Pay before {date}'**
  String checkoutExpires(String date);

  /// How to pay
  ///
  /// In en, this message translates to:
  /// **'Pay at any Fawry outlet, from your mobile wallet, or in the myFawry app using this reference number. Your plan starts as soon as the payment arrives.'**
  String get checkoutHowTo;

  /// Checkout result title when the payment is made on Paymob's hosted payment page
  ///
  /// In en, this message translates to:
  /// **'Pay by card or wallet'**
  String get checkoutCardTitle;

  /// How to pay on Paymob's hosted payment page
  ///
  /// In en, this message translates to:
  /// **'Open the secure payment page from Paymob to pay by bank card or mobile wallet. Your plan starts as soon as the payment arrives.'**
  String get checkoutCardHowTo;

  /// Button that opens Paymob's hosted payment page in the browser
  ///
  /// In en, this message translates to:
  /// **'Open payment page'**
  String get checkoutOpenPage;

  /// Shown when the browser could not open the payment page
  ///
  /// In en, this message translates to:
  /// **'The payment page could not be opened. Check your browser and try again.'**
  String get checkoutOpenFailed;

  /// Plan page: a Paymob checkout was started and not finished
  ///
  /// In en, this message translates to:
  /// **'A payment of {amount} is waiting to be completed.'**
  String planPaymentWaiting(String amount);

  /// Action on a plan-limit message
  ///
  /// In en, this message translates to:
  /// **'See plans'**
  String get seePlans;

  /// Invite accept page title
  ///
  /// In en, this message translates to:
  /// **'Join a team'**
  String get inviteAcceptTitle;

  /// Invite accept explanation
  ///
  /// In en, this message translates to:
  /// **'You\'ve been invited to join a team on AURA.'**
  String get inviteAcceptBody;

  /// Accepts the invite
  ///
  /// In en, this message translates to:
  /// **'Join'**
  String get inviteAcceptAction;

  /// Snackbar after joining
  ///
  /// In en, this message translates to:
  /// **'You joined {name}'**
  String inviteAccepted(String name);

  /// Expired or used invite
  ///
  /// In en, this message translates to:
  /// **'This invite is no longer valid. Ask for a new one.'**
  String get inviteInvalid;

  /// Unverified account
  ///
  /// In en, this message translates to:
  /// **'Verify your email address first, then open the link again.'**
  String get inviteNeedsVerifiedEmail;

  /// Chat menu action
  ///
  /// In en, this message translates to:
  /// **'Share with team'**
  String get shareWithTeam;

  /// Snackbar after sharing
  ///
  /// In en, this message translates to:
  /// **'Shared with {name}'**
  String sharedWithTeam(String name);

  /// Shared chats page title
  ///
  /// In en, this message translates to:
  /// **'Team chats'**
  String get teamChatsTitle;

  /// Empty state
  ///
  /// In en, this message translates to:
  /// **'No chats have been shared with this team yet.'**
  String get teamChatsEmpty;

  /// Who shared it
  ///
  /// In en, this message translates to:
  /// **'Shared by {who}'**
  String teamChatsSharedBy(String who);

  /// Removes a shared chat
  ///
  /// In en, this message translates to:
  /// **'Unshare'**
  String get teamChatsUnshare;

  /// Share limit reached
  ///
  /// In en, this message translates to:
  /// **'You\'ve shared the most chats allowed. Unshare one first.'**
  String get teamChatsTooMany;

  /// Linked accounts page title
  ///
  /// In en, this message translates to:
  /// **'Sign-in methods'**
  String get signInMethodsTitle;

  /// Settings row subtitle
  ///
  /// In en, this message translates to:
  /// **'Google, Apple, email'**
  String get signInMethodsSubtitle;

  /// A linked sign-in method
  ///
  /// In en, this message translates to:
  /// **'Connected'**
  String get signInMethodLinked;

  /// Links a sign-in method
  ///
  /// In en, this message translates to:
  /// **'Connect'**
  String get signInMethodLink;

  /// Credential already in use
  ///
  /// In en, this message translates to:
  /// **'That sign-in already belongs to another AURA account.'**
  String get signInMethodInUse;

  /// Snackbar after linking
  ///
  /// In en, this message translates to:
  /// **'Sign-in method connected'**
  String get signInMethodLinkedDone;

  /// Before legal links at sign-up
  ///
  /// In en, this message translates to:
  /// **'By continuing you agree to the'**
  String get legalAgreePrefix;

  /// Link
  ///
  /// In en, this message translates to:
  /// **'Terms of Service'**
  String get legalTerms;

  /// Link
  ///
  /// In en, this message translates to:
  /// **'Privacy Policy'**
  String get legalPrivacy;

  /// Link
  ///
  /// In en, this message translates to:
  /// **'Refund Policy'**
  String get legalRefund;

  /// Account deletion refused
  ///
  /// In en, this message translates to:
  /// **'You own a team'**
  String get deleteBlockedTitle;

  /// Explains the refusal
  ///
  /// In en, this message translates to:
  /// **'Before deleting your account, make someone else the owner of these teams, or delete them:'**
  String get deleteBlockedBody;

  /// Share tapped on an empty chat
  ///
  /// In en, this message translates to:
  /// **'This chat has nothing to share yet.'**
  String get shareNothing;

  /// Confirms sharing
  ///
  /// In en, this message translates to:
  /// **'Share a copy of this chat with {name}? Everyone in the team can read it.'**
  String shareConfirm(String name);

  /// Title of the second sign-in step dialog and settings page
  ///
  /// In en, this message translates to:
  /// **'Two-step verification'**
  String get twoStepTitle;

  /// Shown in the sign-in code dialog
  ///
  /// In en, this message translates to:
  /// **'Enter the code from your authenticator app.'**
  String get twoStepSignInBody;

  /// Code field label
  ///
  /// In en, this message translates to:
  /// **'6-digit code'**
  String get twoStepCodeLabel;

  /// Submit the code
  ///
  /// In en, this message translates to:
  /// **'Verify'**
  String get twoStepVerify;

  /// Wrong authenticator code
  ///
  /// In en, this message translates to:
  /// **'That code didn\'t match. Use the newest code from your authenticator app.'**
  String get twoStepWrongCode;

  /// Second factor other than an authenticator app
  ///
  /// In en, this message translates to:
  /// **'This account\'s second sign-in step isn\'t supported in this app. Contact support to reset it.'**
  String get twoStepUnsupported;

  /// Firebase requires a recent sign-in
  ///
  /// In en, this message translates to:
  /// **'For your security, sign out and sign in again, then try once more.'**
  String get identityReauthRequired;

  /// Wrong authenticator code (generic)
  ///
  /// In en, this message translates to:
  /// **'That code didn\'t match.'**
  String get identityWrongCode;

  /// Two-step settings page intro
  ///
  /// In en, this message translates to:
  /// **'Add a code from an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…) to every sign-in.'**
  String get twoStepIntro;

  /// Firebase needs a verified email for a second factor
  ///
  /// In en, this message translates to:
  /// **'Verify your email address first, then come back to turn this on.'**
  String get twoStepVerifyEmailFirst;

  /// Start enrolling an authenticator app
  ///
  /// In en, this message translates to:
  /// **'Set up'**
  String get twoStepSetUp;

  /// Enrollment instructions
  ///
  /// In en, this message translates to:
  /// **'Add this key to your authenticator app, then type the 6-digit code it shows.'**
  String get twoStepScanOrEnter;

  /// Launch the otpauth link
  ///
  /// In en, this message translates to:
  /// **'Open in authenticator app'**
  String get twoStepOpenApp;

  /// Copy the secret key
  ///
  /// In en, this message translates to:
  /// **'Copy key'**
  String get twoStepCopyKey;

  /// Status when enrolled
  ///
  /// In en, this message translates to:
  /// **'On: sign-ins ask for a code from your authenticator app.'**
  String get twoStepOn;

  /// Remove the second factor
  ///
  /// In en, this message translates to:
  /// **'Turn off'**
  String get twoStepTurnOff;

  /// Confirm removing the second factor
  ///
  /// In en, this message translates to:
  /// **'Sign-ins will no longer ask for a code. Turn off two-step verification?'**
  String get twoStepTurnOffConfirm;

  /// Snackbar after enrolling
  ///
  /// In en, this message translates to:
  /// **'Two-step verification is on.'**
  String get twoStepEnabled;

  /// The otpauth link could not be opened
  ///
  /// In en, this message translates to:
  /// **'No authenticator app opened it. Copy the key into your authenticator app instead.'**
  String get twoStepNoApp;

  /// An enrolled authenticator-app factor
  ///
  /// In en, this message translates to:
  /// **'Authenticator app'**
  String get twoStepAuthenticatorApp;

  /// Desktop (Linux/Windows) login button: sign in with any Firebase method on the web app, which hands the sign-in back to this app
  ///
  /// In en, this message translates to:
  /// **'Continue in your browser — Google, Apple or email'**
  String get loginBrowserHandoff;

  /// Desktop browser sign-in failure: the web page redirected back with an error code; error = that code, left untranslated
  ///
  /// In en, this message translates to:
  /// **'The browser sign-in reported an error: {error}'**
  String coreDesktopSignInBrowserError(String error);

  /// Desktop browser sign-in failure: the AURA server answered without the session tokens
  ///
  /// In en, this message translates to:
  /// **'The AURA server did not return a session.'**
  String get coreDesktopSignInNoSession;

  /// Web page the desktop app opens for sign-in: heading
  ///
  /// In en, this message translates to:
  /// **'Sign in to the AURA desktop app'**
  String get desktopSignInTitle;

  /// Web desktop sign-in page: explains what happens
  ///
  /// In en, this message translates to:
  /// **'Choose how to sign in. When you\'re done, this tab hands the sign-in back to the desktop app.'**
  String get desktopSignInSubtitle;

  /// Web desktop sign-in page: the browser is signed out afterwards, since the computer may be shared
  ///
  /// In en, this message translates to:
  /// **'AURA signs you out of this browser again once the desktop app has your sign-in.'**
  String get desktopSignInSharedComputer;

  /// Web desktop sign-in page: busy while handing the sign-in to the desktop app
  ///
  /// In en, this message translates to:
  /// **'Finishing sign-in…'**
  String get desktopSignInWorking;

  /// Web desktop sign-in page: success, the browser is going back to the desktop app
  ///
  /// In en, this message translates to:
  /// **'Signed in. Returning you to the AURA desktop app…'**
  String get desktopSignInDone;

  /// Web desktop sign-in page: shown under the success message
  ///
  /// In en, this message translates to:
  /// **'If the desktop app did not pick it up, use the button above (it works once and expires in a minute), or start again from the desktop app. You can close this tab afterwards.'**
  String get desktopSignInDoneHint;

  /// Web desktop sign-in page: the link is missing its parameters or points somewhere other than this computer's desktop app
  ///
  /// In en, this message translates to:
  /// **'This sign-in link isn\'t valid. Start again from the AURA desktop app: choose \"Continue in your browser\" on its sign-in screen.'**
  String get desktopSignInInvalidLink;

  /// Desktop sign-in page opened outside a web browser
  ///
  /// In en, this message translates to:
  /// **'This page is for a web browser. In the desktop app, choose \"Continue in your browser\" on the sign-in screen and it opens this page for you.'**
  String get desktopSignInWebOnly;

  /// Desktop sign-in page opened outside a browser: button to the normal sign-in screen
  ///
  /// In en, this message translates to:
  /// **'Go to sign-in'**
  String get desktopSignInGoToLogin;

  /// Web desktop sign-in page: the hand-off request got no answer
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t reach the AURA server. Check your connection and try again.'**
  String get desktopSignInServerUnreachable;

  /// Web desktop sign-in page: the hand-off was refused without a reason from the server
  ///
  /// In en, this message translates to:
  /// **'The AURA server couldn\'t hand this sign-in to the desktop app (HTTP {status}).'**
  String desktopSignInServerFailed(int status);

  /// Web desktop sign-in page: Firebase signed in but gave no ID token
  ///
  /// In en, this message translates to:
  /// **'The sign-in service returned no identity token for this account. Try again.'**
  String get desktopSignInNoIdentityToken;

  /// Web desktop sign-in page: the browser would not navigate back to the desktop app's local address
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t go back to the desktop app. Make sure it\'s still waiting for you, then start again from it.'**
  String get desktopSignInReturnFailed;

  /// Tool chip tooltip: the server holds a call to this tool for the user's approval
  ///
  /// In en, this message translates to:
  /// **'Asks for your approval before it runs'**
  String get chatToolAsksApproval;

  /// Confirmation card: caption on a pending tool call that has side effects
  ///
  /// In en, this message translates to:
  /// **'This action changes things outside the chat.'**
  String get chatToolChangesThings;

  /// Engineer history: app bar button to the agent tasks screen
  ///
  /// In en, this message translates to:
  /// **'Builds'**
  String get engineeringTasksTooltip;

  /// Engineer history: app bar button to run search
  ///
  /// In en, this message translates to:
  /// **'Search runs'**
  String get engineeringRunSearchTooltip;

  /// Engineer history: app bar button to the usage screen
  ///
  /// In en, this message translates to:
  /// **'Usage and cost'**
  String get engineeringUsageTooltip;

  /// Agent tasks screen title
  ///
  /// In en, this message translates to:
  /// **'Builds'**
  String get agentTasksTitle;

  /// Agent tasks: goal field hint
  ///
  /// In en, this message translates to:
  /// **'Describe the task for the agent'**
  String get agentTasksGoalHint;

  /// Agent tasks: send button
  ///
  /// In en, this message translates to:
  /// **'Send task'**
  String get agentTasksSend;

  /// Agent tasks: label on a queued submission not yet accepted
  ///
  /// In en, this message translates to:
  /// **'Waiting to send'**
  String get agentTasksWaiting;

  /// Agent tasks: label on a submission whose request is in flight
  ///
  /// In en, this message translates to:
  /// **'Sending…'**
  String get agentTasksSending;

  /// Agent tasks: label on a submission the server refused for good
  ///
  /// In en, this message translates to:
  /// **'Not sent'**
  String get agentTasksNotSent;

  /// Agent tasks: a waiting submission that has failed before
  ///
  /// In en, this message translates to:
  /// **'Attempt {count} failed. Will retry on its own.'**
  String agentTasksRetryingIn(int count);

  /// Agent tasks: snackbar after a submission could not be sent yet
  ///
  /// In en, this message translates to:
  /// **'Saved. It will be sent when you are back online.'**
  String get agentTasksQueuedOffline;

  /// Agent tasks: snackbar after the server accepted a submission
  ///
  /// In en, this message translates to:
  /// **'Task sent.'**
  String get agentTasksSentSnack;

  /// Agent tasks: snackbar when the server recognised a replayed submission
  ///
  /// In en, this message translates to:
  /// **'That task had already been received. Nothing was run twice.'**
  String get agentTasksAlreadySentSnack;

  /// Agent tasks: snackbar after a submission was refused for good
  ///
  /// In en, this message translates to:
  /// **'The server refused this task. See the reason on the list.'**
  String get agentTasksNotSentSnack;

  /// Agent tasks: snackbar when the local queue is full
  ///
  /// In en, this message translates to:
  /// **'Too many unsent tasks. Wait for some to be sent or dismiss them.'**
  String get agentTasksQueueFull;

  /// Agent tasks: button to replay the queue now
  ///
  /// In en, this message translates to:
  /// **'Retry now'**
  String get agentTasksRetryNow;

  /// Agent tasks: button to remove a queued submission
  ///
  /// In en, this message translates to:
  /// **'Dismiss'**
  String get agentTasksDismiss;

  /// Agent tasks: button on a refused submission
  ///
  /// In en, this message translates to:
  /// **'Send again as a new task'**
  String get agentTasksSendAgain;

  /// Agent tasks: header of the list the server holds
  ///
  /// In en, this message translates to:
  /// **'Recent builds'**
  String get agentTasksSentTitle;

  /// Agent tasks: empty state title
  ///
  /// In en, this message translates to:
  /// **'No tasks yet'**
  String get agentTasksNoneYet;

  /// Agent tasks: empty state message
  ///
  /// In en, this message translates to:
  /// **'Tasks you send show up here with their status.'**
  String get agentTasksNoneYetMessage;

  /// Agent tasks: a 409 idempotency_key_reused refusal
  ///
  /// In en, this message translates to:
  /// **'This request was already used with different contents, so it was not sent.'**
  String get agentTasksConflict;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Queued'**
  String get agentTaskStatusQueued;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get agentTaskStatusRunning;

  /// Agent tasks: button on a task awaiting approval that opens what it wants to do
  ///
  /// In en, this message translates to:
  /// **'Review and approve'**
  String get agentTaskReview;

  /// Agent tasks: title of the dialog listing the tool calls a task is waiting on
  ///
  /// In en, this message translates to:
  /// **'This task is waiting for your approval'**
  String get agentTaskReviewTitle;

  /// Agent tasks: the task no longer has pending calls
  ///
  /// In en, this message translates to:
  /// **'It is not waiting on anything any more.'**
  String get agentTaskReviewNothingPending;

  /// Agent tasks: close the approval dialog without deciding
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get agentTaskReviewLater;

  /// Agent tasks: approve the listed calls; the task runs them once
  ///
  /// In en, this message translates to:
  /// **'Approve and run'**
  String get agentTaskApprove;

  /// Agent tasks: cancel a queued, running or waiting task
  ///
  /// In en, this message translates to:
  /// **'Cancel task'**
  String get agentTaskCancelTask;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Needs your approval'**
  String get agentTaskStatusAwaitingApproval;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get agentTaskStatusSucceeded;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get agentTaskStatusFailed;

  /// Agent task status
  ///
  /// In en, this message translates to:
  /// **'Cancelled'**
  String get agentTaskStatusCancelled;

  /// Run search screen title
  ///
  /// In en, this message translates to:
  /// **'Run history'**
  String get runSearchTitle;

  /// Run search: field hint
  ///
  /// In en, this message translates to:
  /// **'Search by agent, status or tool'**
  String get runSearchHint;

  /// Run search: button
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get runSearchButton;

  /// Run search: result count
  ///
  /// In en, this message translates to:
  /// **'{count} runs'**
  String runSearchResults(int count);

  /// Run search: empty state title
  ///
  /// In en, this message translates to:
  /// **'No runs match'**
  String get runSearchEmpty;

  /// Run search: empty state message
  ///
  /// In en, this message translates to:
  /// **'Try a different word, or clear the search to see the newest runs.'**
  String get runSearchEmptyMessage;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get runStatusFailed;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Completed'**
  String get runStatusCompleted;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Partly done'**
  String get runStatusPartial;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get runStatusRunning;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Needs approval'**
  String get runStatusAwaitingApproval;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Stopped at its limit'**
  String get runStatusBudgetExhausted;

  /// Run tile: counts
  ///
  /// In en, this message translates to:
  /// **'{steps} plan steps, {tools} tool calls'**
  String runSummaryLine(int steps, int tools);

  /// Run timeline sheet title
  ///
  /// In en, this message translates to:
  /// **'Run timeline'**
  String get runTimelineTitle;

  /// Run timeline: empty
  ///
  /// In en, this message translates to:
  /// **'No steps were recorded for this run.'**
  String get runTimelineNoSteps;

  /// Run timeline: iteration heading
  ///
  /// In en, this message translates to:
  /// **'Pass {n}'**
  String runTimelineIteration(int n);

  /// Run history page: how long records are kept
  ///
  /// In en, this message translates to:
  /// **'Task records are kept for 7 days, run history for 90 days.'**
  String get runRetentionNote;

  /// Run timeline: step failed
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get runTimelineStepFailed;

  /// Run detail metric label
  ///
  /// In en, this message translates to:
  /// **'Elapsed'**
  String get runMetricElapsed;

  /// Run detail metric label
  ///
  /// In en, this message translates to:
  /// **'Tokens'**
  String get runMetricTokens;

  /// Run detail metric label
  ///
  /// In en, this message translates to:
  /// **'Tool calls'**
  String get runMetricToolCalls;

  /// Run detail metric label
  ///
  /// In en, this message translates to:
  /// **'Passes'**
  String get runMetricIterations;

  /// Run detail: why the run stopped (the server's stop_reason, shown as sent)
  ///
  /// In en, this message translates to:
  /// **'Stopped: {reason}'**
  String runStopReason(String reason);

  /// Run detail: which budget ended the run early (exhausted_budget, shown as sent)
  ///
  /// In en, this message translates to:
  /// **'Budget used up: {budget}'**
  String runBudgetExhausted(String budget);

  /// Run detail: the earlier run this one retries
  ///
  /// In en, this message translates to:
  /// **'Retry of run {run}'**
  String runRetryOf(String run);

  /// Duration in seconds
  ///
  /// In en, this message translates to:
  /// **'{seconds} s'**
  String runSeconds(String seconds);

  /// Usage screen title
  ///
  /// In en, this message translates to:
  /// **'Usage and cost'**
  String get usageTitle;

  /// Usage period switch
  ///
  /// In en, this message translates to:
  /// **'24 hours'**
  String get usagePeriodDay;

  /// Usage period switch
  ///
  /// In en, this message translates to:
  /// **'7 days'**
  String get usagePeriodWeek;

  /// Usage period switch
  ///
  /// In en, this message translates to:
  /// **'30 days'**
  String get usagePeriodMonth;

  /// Usage group-by switch
  ///
  /// In en, this message translates to:
  /// **'By day'**
  String get usageGroupDay;

  /// Usage group-by switch
  ///
  /// In en, this message translates to:
  /// **'By agent'**
  String get usageGroupAgent;

  /// Usage group-by switch
  ///
  /// In en, this message translates to:
  /// **'By task'**
  String get usageGroupTask;

  /// Usage total label
  ///
  /// In en, this message translates to:
  /// **'Turns'**
  String get usageTotalTurns;

  /// Usage total label
  ///
  /// In en, this message translates to:
  /// **'Tokens in'**
  String get usageTotalTokensIn;

  /// Usage total label
  ///
  /// In en, this message translates to:
  /// **'Tokens out'**
  String get usageTotalTokensOut;

  /// Usage total label
  ///
  /// In en, this message translates to:
  /// **'Cost'**
  String get usageTotalCost;

  /// Usage: failed turns in a row
  ///
  /// In en, this message translates to:
  /// **'{count} failed'**
  String usageFailedTurns(int count);

  /// Usage: a cost in US dollars
  ///
  /// In en, this message translates to:
  /// **'{amount} USD'**
  String usageCostValue(String amount);

  /// Usage: truncated window note
  ///
  /// In en, this message translates to:
  /// **'Totals may be incomplete: the server keeps only the most recent turns.'**
  String get usageTruncated;

  /// Usage: recording is off
  ///
  /// In en, this message translates to:
  /// **'Usage is not recorded on this server.'**
  String get usageDisabled;

  /// Usage: empty
  ///
  /// In en, this message translates to:
  /// **'Nothing recorded in this period'**
  String get usageNoData;

  /// Usage: group label for turns outside a task
  ///
  /// In en, this message translates to:
  /// **'No task'**
  String get usageNoTask;

  /// Usage: bars section header
  ///
  /// In en, this message translates to:
  /// **'Breakdown'**
  String get usageBreakdown;

  /// Usage: recent turns header
  ///
  /// In en, this message translates to:
  /// **'Recent turns'**
  String get usageRecentTurns;

  /// Usage: one turn line
  ///
  /// In en, this message translates to:
  /// **'{tokens} tokens, {seconds} s'**
  String usageTurnLine(int tokens, String seconds);

  /// Usage: turn failed label
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get usageTurnFailed;

  /// Usage: turn answered from cache
  ///
  /// In en, this message translates to:
  /// **'Cached'**
  String get usageTurnCached;

  /// aura_hostd error code protected_git_internals (hostd_error_codes.dart)
  ///
  /// In en, this message translates to:
  /// **'Writing inside .git (HEAD, the index, refs, objects) is never allowed: it can corrupt the repository. Use Git commands instead.'**
  String get hostdCodeProtectedGitInternals;

  /// Web only: title of the Engineer daemon page, which a browser cannot run
  ///
  /// In en, this message translates to:
  /// **'Pair a computer in the desktop app'**
  String get webDaemonUnavailableTitle;

  /// Web only: why the daemon page is unavailable and what to do
  ///
  /// In en, this message translates to:
  /// **'A browser can\'t run the AURA desktop daemon. Install the desktop app on your computer and pair it there. Once it\'s paired, turn on remote control and the Engineer can use it from here.'**
  String get webDaemonUnavailableMessage;

  /// Phone app only: why the Engineer daemon page is unavailable on a phone and what to do
  ///
  /// In en, this message translates to:
  /// **'A phone can\'t run the AURA desktop daemon. Install the desktop app on your computer and pair it there. Once it\'s paired, turn on remote control and the Engineer can use it from here.'**
  String get phoneDaemonUnavailableMessage;

  /// Web only: button that opens the desktop installer page
  ///
  /// In en, this message translates to:
  /// **'Get the desktop app'**
  String get webGetDesktopApp;

  /// Web only: button that opens the paired desktop devices list
  ///
  /// In en, this message translates to:
  /// **'Manage paired devices'**
  String get webManageDevices;

  /// Web wide layout: empty detail pane beside the You menu
  ///
  /// In en, this message translates to:
  /// **'Choose a page'**
  String get webYouPaneTitle;

  /// Web wide layout: what to do in the empty You detail pane
  ///
  /// In en, this message translates to:
  /// **'Pick a setting or tool from the list to open it here.'**
  String get webYouPaneMessage;

  /// Web wide layout: empty detail pane beside the Engineer run list
  ///
  /// In en, this message translates to:
  /// **'Choose a run'**
  String get webEngineerPaneTitle;

  /// Web wide layout: what to do in the empty Engineer detail pane
  ///
  /// In en, this message translates to:
  /// **'Pick a run from the list to see its status, branch and output.'**
  String get webEngineerPaneMessage;

  /// Confirmation card: heading of the collapsed raw command/diff section
  ///
  /// In en, this message translates to:
  /// **'Details'**
  String get chatConfirmDetails;

  /// Confirmation card: reminder that the risk chips are automatic and advisory
  ///
  /// In en, this message translates to:
  /// **'Automatic check: a missing warning does not mean it is safe.'**
  String get chatRiskAdvisory;

  /// Screen-reader level of a risk chip on an approval card (ENG-C06)
  ///
  /// In en, this message translates to:
  /// **'High risk'**
  String get chatRiskLevelHigh;

  /// Screen-reader level of a risk chip on an approval card (ENG-C06)
  ///
  /// In en, this message translates to:
  /// **'Medium risk'**
  String get chatRiskLevelMedium;

  /// Screen-reader level of a risk chip on an approval card (ENG-C06)
  ///
  /// In en, this message translates to:
  /// **'Low risk'**
  String get chatRiskLevelLow;

  /// Confirmation card: chatRiskCommand
  ///
  /// In en, this message translates to:
  /// **'Risky command'**
  String get chatRiskCommand;

  /// Confirmation card: chatRiskSensitiveFile
  ///
  /// In en, this message translates to:
  /// **'Secret file'**
  String get chatRiskSensitiveFile;

  /// Confirmation card: chatRiskMigration
  ///
  /// In en, this message translates to:
  /// **'Database schema'**
  String get chatRiskMigration;

  /// Confirmation card: chatRiskPipeline
  ///
  /// In en, this message translates to:
  /// **'Build or deploy config'**
  String get chatRiskPipeline;

  /// Confirmation card: chatRiskDeployment
  ///
  /// In en, this message translates to:
  /// **'Deployment'**
  String get chatRiskDeployment;

  /// Confirmation card: chatRiskRemoteWrite
  ///
  /// In en, this message translates to:
  /// **'Writes to a remote'**
  String get chatRiskRemoteWrite;

  /// Confirmation card: chatRiskLargeChange
  ///
  /// In en, this message translates to:
  /// **'Large change'**
  String get chatRiskLargeChange;

  /// No description provided for @agentStopAllTitle.
  ///
  /// In en, this message translates to:
  /// **'Stop all agent activity'**
  String get agentStopAllTitle;

  /// No description provided for @agentStopAllMessage.
  ///
  /// In en, this message translates to:
  /// **'This stops everything your agent is doing right now, on this server and on your paired computer. Queued, scheduled and waiting tasks are cancelled too, including ones waiting for your approval. Nothing already finished is undone.'**
  String get agentStopAllMessage;

  /// No description provided for @agentStopAllConfirm.
  ///
  /// In en, this message translates to:
  /// **'Stop now'**
  String get agentStopAllConfirm;

  /// Snackbar after stop-all: how many turns and desktop sessions were stopped
  ///
  /// In en, this message translates to:
  /// **'Stopped {turns} running turn(s) and closed {sessions} computer session(s).'**
  String agentStopAllDone(int turns, int sessions);

  /// Snackbar after stop-all when queued or waiting tasks were cancelled too
  ///
  /// In en, this message translates to:
  /// **'Stopped {turns} running turn(s), closed {sessions} computer session(s) and cancelled {tasks} task(s).'**
  String agentStopAllDoneTasks(int turns, int sessions, int tasks);

  /// Snackbar after stop-all when some tasks could not be cancelled
  ///
  /// In en, this message translates to:
  /// **'{failed} task(s) could not be cancelled. Open the task list and cancel them one by one.'**
  String agentStopAllTasksFailed(int failed);

  /// No description provided for @agentStopAllNothing.
  ///
  /// In en, this message translates to:
  /// **'Nothing was running.'**
  String get agentStopAllNothing;

  /// No description provided for @agentPauseTooltip.
  ///
  /// In en, this message translates to:
  /// **'Pause the agent'**
  String get agentPauseTooltip;

  /// No description provided for @agentResumeTooltip.
  ///
  /// In en, this message translates to:
  /// **'Resume the agent'**
  String get agentResumeTooltip;

  /// No description provided for @agentRedirectTooltip.
  ///
  /// In en, this message translates to:
  /// **'Send the agent a new instruction'**
  String get agentRedirectTooltip;

  /// No description provided for @agentRedirectTitle.
  ///
  /// In en, this message translates to:
  /// **'Tell the agent something new'**
  String get agentRedirectTitle;

  /// No description provided for @agentRedirectHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. leave the migrations alone and fix only the test'**
  String get agentRedirectHint;

  /// No description provided for @agentRedirectSend.
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get agentRedirectSend;

  /// No description provided for @agentPauseDone.
  ///
  /// In en, this message translates to:
  /// **'Paused. It holds before its next step; it carries on by itself after 15 minutes.'**
  String get agentPauseDone;

  /// No description provided for @agentResumeDone.
  ///
  /// In en, this message translates to:
  /// **'Resumed.'**
  String get agentResumeDone;

  /// No description provided for @agentRedirectDone.
  ///
  /// In en, this message translates to:
  /// **'Sent. The agent replans with it before its next step.'**
  String get agentRedirectDone;

  /// No description provided for @agentControlNothing.
  ///
  /// In en, this message translates to:
  /// **'Nothing is running on this server.'**
  String get agentControlNothing;

  /// No description provided for @agentStopAllSignalled.
  ///
  /// In en, this message translates to:
  /// **'Nothing was running on the server that answered; the stop was also sent to the other server workers.'**
  String get agentStopAllSignalled;

  /// Notifications: server notification, a tool call waits for approval
  ///
  /// In en, this message translates to:
  /// **'Approval needed'**
  String get notifApprovalPendingTitle;

  /// Notifications: approval pending, message
  ///
  /// In en, this message translates to:
  /// **'A tool call is waiting for your approval.'**
  String get notifApprovalPendingMessage;

  /// Notifications: server notification, an agent run ended without finishing
  ///
  /// In en, this message translates to:
  /// **'An agent run didn\'t finish'**
  String get notifRunFailedTitle;

  /// Notifications: run failed, message
  ///
  /// In en, this message translates to:
  /// **'Open Engineer\'s run history to see what happened.'**
  String get notifRunFailedMessage;

  /// Notifications: subscription payment applied
  ///
  /// In en, this message translates to:
  /// **'Payment received'**
  String get notifPaymentReceivedTitle;

  /// Notifications: payment received, message
  ///
  /// In en, this message translates to:
  /// **'Your subscription payment was applied.'**
  String get notifPaymentReceivedMessage;

  /// Notifications: plan renewal is near
  ///
  /// In en, this message translates to:
  /// **'Renewal coming up'**
  String get notifRenewalDueTitle;

  /// Notifications: renewal due, message
  ///
  /// In en, this message translates to:
  /// **'Your plan renews soon.'**
  String get notifRenewalDueMessage;

  /// Notifications: a payment was missed
  ///
  /// In en, this message translates to:
  /// **'Payment missed'**
  String get notifPaymentPastDueTitle;

  /// Notifications: past due, message
  ///
  /// In en, this message translates to:
  /// **'Pay before the grace period ends to keep your plan.'**
  String get notifPaymentPastDueMessage;

  /// Notifications: plan allowance used up
  ///
  /// In en, this message translates to:
  /// **'Plan limit reached'**
  String get notifUsageLimitReachedTitle;

  /// Notifications: usage limit, message
  ///
  /// In en, this message translates to:
  /// **'You\'ve used your plan\'s allowance for now.'**
  String get notifUsageLimitReachedMessage;

  /// Notifications: a kind this app version does not know
  ///
  /// In en, this message translates to:
  /// **'New notification'**
  String get notifUnknownTitle;

  /// Notifications: unknown kind, message
  ///
  /// In en, this message translates to:
  /// **'Update the app to see the details.'**
  String get notifUnknownMessage;

  /// Inbox: an agent on a schedule paused itself after repeated failures
  ///
  /// In en, this message translates to:
  /// **'An agent was paused'**
  String get notifAgentPausedTitle;

  /// Inbox: agent paused, message
  ///
  /// In en, this message translates to:
  /// **'It failed several times in a row, so it stopped running by itself.'**
  String get notifAgentPausedMessage;

  /// Inbox: AURA answered in a session on the person's computer
  ///
  /// In en, this message translates to:
  /// **'New reply'**
  String get notifChatReplyTitle;

  /// Inbox: new reply, message
  ///
  /// In en, this message translates to:
  /// **'AURA answered in a session on your computer.'**
  String get notifChatReplyMessage;

  /// Inbox: a code session on a computer or in the cloud finished
  ///
  /// In en, this message translates to:
  /// **'Session finished'**
  String get notifSessionFinishedTitle;

  /// Inbox: session finished, message
  ///
  /// In en, this message translates to:
  /// **'Open it to see what was done.'**
  String get notifSessionFinishedMessage;

  /// Inbox: a code session failed
  ///
  /// In en, this message translates to:
  /// **'Session failed'**
  String get notifSessionFailedTitle;

  /// Inbox: session failed, message
  ///
  /// In en, this message translates to:
  /// **'Open it to see what went wrong.'**
  String get notifSessionFailedMessage;

  /// Inbox: the person was removed from a team or left it, or it was deleted
  ///
  /// In en, this message translates to:
  /// **'You are no longer in a team'**
  String get notifMembershipEndedTitle;

  /// Inbox: membership ended, message
  ///
  /// In en, this message translates to:
  /// **'Your waiting tasks that used the team were cancelled.'**
  String get notifMembershipEndedMessage;

  /// Notifications page: the person has not allowed alerts yet
  ///
  /// In en, this message translates to:
  /// **'Alerts are off on this phone.'**
  String get alertsOff;

  /// Notifications page: button that asks the phone for permission
  ///
  /// In en, this message translates to:
  /// **'Turn on alerts'**
  String get alertsTurnOn;

  /// Notifications page: allowed, registered and the server sends
  ///
  /// In en, this message translates to:
  /// **'Alerts are on for this phone.'**
  String get alertsOn;

  /// Notifications page: button that sends one alert to this phone
  ///
  /// In en, this message translates to:
  /// **'Send a test alert'**
  String get alertsSendTest;

  /// Notifications page: registered, but the server has alerts switched off
  ///
  /// In en, this message translates to:
  /// **'This phone is ready, but AURA is not sending alerts yet. They appear in the app.'**
  String get alertsWaiting;

  /// Notifications page: allowed on the phone, registration failed
  ///
  /// In en, this message translates to:
  /// **'Alerts are allowed, but AURA could not be reached to set them up.'**
  String get alertsNotRegistered;

  /// Notifications page: after a test alert
  ///
  /// In en, this message translates to:
  /// **'Test alert sent.'**
  String get alertsTestSent;

  /// Notifications page: a second test alert too soon
  ///
  /// In en, this message translates to:
  /// **'One was sent a moment ago. Wait a few seconds.'**
  String get alertsTestTooSoon;

  /// Notifications page: a test alert failed
  ///
  /// In en, this message translates to:
  /// **'The test alert could not be sent. Try again.'**
  String get alertsTestFailed;

  /// Notifications page: switch for every alert to the person's phones
  ///
  /// In en, this message translates to:
  /// **'All alerts on your phones'**
  String get alertsAll;

  /// Notifications page: help under the all-alerts switch
  ///
  /// In en, this message translates to:
  /// **'Off keeps everything in the app and sends nothing to your phones.'**
  String get alertsAllHelp;

  /// Notifications page: switch for reply alerts
  ///
  /// In en, this message translates to:
  /// **'Replies'**
  String get alertsReplies;

  /// Notifications page: help under Replies
  ///
  /// In en, this message translates to:
  /// **'AURA answered in a session on your computer.'**
  String get alertsRepliesHelp;

  /// Notifications page: the phone can receive alerts, the person switched them all off
  ///
  /// In en, this message translates to:
  /// **'This phone is ready. You have switched all alerts off below.'**
  String get alertsSwitchedOff;

  /// Engineer workspace card: start a stopped workspace
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get coreEngineerWorkspaceStart;

  /// Engineer workspace card: stop a running workspace, keeping its files
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get coreEngineerWorkspaceStop;

  /// Engineer workspace card: stop then start a workspace
  ///
  /// In en, this message translates to:
  /// **'Restart'**
  String get coreEngineerWorkspaceRestart;

  /// Snackbar after a workspace was started
  ///
  /// In en, this message translates to:
  /// **'Workspace started.'**
  String get coreEngineerWorkspaceStarted;

  /// Snackbar after a workspace was stopped
  ///
  /// In en, this message translates to:
  /// **'Workspace stopped. Its files are kept.'**
  String get coreEngineerWorkspaceStopped;

  /// Snackbar when start/stop changed nothing
  ///
  /// In en, this message translates to:
  /// **'It was already in that state.'**
  String get coreEngineerWorkspaceAlready;

  /// Snackbar: start refused because the host is at capacity
  ///
  /// In en, this message translates to:
  /// **'The server is at its limit for running workspaces. Try again in a moment, or stop another workspace.'**
  String get coreEngineerWorkspaceCapacity;

  /// Snackbar: a start/stop/restart failed
  ///
  /// In en, this message translates to:
  /// **'Could not change that workspace.'**
  String get coreEngineerWorkspaceActionFailed;

  /// Snackbar note: the person's own workspaces that were paused to fit the started one
  ///
  /// In en, this message translates to:
  /// **'Paused to make room: {repos}'**
  String coreEngineerWorkspacePausedMine(String repos);

  /// Workspace card: disk use against the quota
  ///
  /// In en, this message translates to:
  /// **'Disk: {used} of {quota} ({percent}%)'**
  String coreEngineerWorkspaceDisk(String used, String quota, String percent);

  /// Workspace card: disk use is over the quota
  ///
  /// In en, this message translates to:
  /// **'Disk is full. Free space or delete the workspace.'**
  String get coreEngineerWorkspaceDiskFull;

  /// Knowledge: button that attaches a PDF, Markdown, text or HTML file
  ///
  /// In en, this message translates to:
  /// **'Upload a file instead'**
  String get knowledgeUploadFileInstead;

  /// Knowledge graph page title
  ///
  /// In en, this message translates to:
  /// **'Knowledge graph'**
  String get knowledgeGraphTitle;

  /// Knowledge page: link to the knowledge graph
  ///
  /// In en, this message translates to:
  /// **'Knowledge graph'**
  String get knowledgeGraphOpen;

  /// Knowledge graph: search field hint
  ///
  /// In en, this message translates to:
  /// **'Search people, places, things…'**
  String get knowledgeGraphSearchHint;

  /// Knowledge graph: load error title
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load the knowledge graph'**
  String get knowledgeGraphLoadFailed;

  /// Knowledge graph: the deployment has it switched off
  ///
  /// In en, this message translates to:
  /// **'The knowledge graph is off'**
  String get knowledgeGraphOffTitle;

  /// Knowledge graph: off message
  ///
  /// In en, this message translates to:
  /// **'This server isn\'t building a graph from your documents.'**
  String get knowledgeGraphOffMessage;

  /// Knowledge graph: no entities
  ///
  /// In en, this message translates to:
  /// **'Nothing here yet'**
  String get knowledgeGraphEmptyTitle;

  /// Knowledge graph: empty message
  ///
  /// In en, this message translates to:
  /// **'As AURA reads your documents, the people, places and things in them show up here.'**
  String get knowledgeGraphEmptyMessage;

  /// Knowledge graph: how often an entity is mentioned
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 mention} other{{count} mentions}}'**
  String knowledgeGraphMentions(int count);

  /// Knowledge graph: how many relations an entity has
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 link} other{{count} links}}'**
  String knowledgeGraphLinks(int count);

  /// Knowledge graph: an entity's aliases
  ///
  /// In en, this message translates to:
  /// **'Also known as: {names}'**
  String knowledgeGraphAliases(String names);

  /// Knowledge graph: how many documents an entity came from
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{From 1 document} other{From {count} documents}}'**
  String knowledgeGraphSources(int count);

  /// Knowledge graph: entity without relations
  ///
  /// In en, this message translates to:
  /// **'No links to other things yet.'**
  String get knowledgeGraphNoRelations;

  /// Confirmation card: opens a box to tell the held plan what to change
  ///
  /// In en, this message translates to:
  /// **'Request changes'**
  String get chatPlanFeedbackAction;

  /// Plan feedback box hint
  ///
  /// In en, this message translates to:
  /// **'What should change? e.g. “do the migration first, skip the docs step”'**
  String get chatPlanFeedbackHint;

  /// Plan feedback box: send the note
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get chatPlanFeedbackSend;

  /// Snackbar: the planner revised the held plan
  ///
  /// In en, this message translates to:
  /// **'Plan updated. Review it, then confirm.'**
  String get chatPlanFeedbackRevised;

  /// Snackbar: the note was an approval; nothing changed
  ///
  /// In en, this message translates to:
  /// **'That reads as an approval. Press Confirm to run the plan.'**
  String get chatPlanFeedbackApproved;

  /// Snackbar: the note was a question or no change
  ///
  /// In en, this message translates to:
  /// **'Your note didn\'t change the plan. It is still waiting for you.'**
  String get chatPlanFeedbackUnchanged;

  /// Snackbar: the held plan is gone
  ///
  /// In en, this message translates to:
  /// **'This plan has expired or was already used. Ask again to get a new one.'**
  String get chatPlanFeedbackExpired;

  /// Snackbar: revision allowance used or planner failed
  ///
  /// In en, this message translates to:
  /// **'The plan can\'t be revised any more. You can still confirm or cancel it.'**
  String get chatPlanFeedbackNotRevisable;

  /// Snackbar: plan feedback failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t send your note. Try again.'**
  String get chatPlanFeedbackFailed;

  /// Chat composer: button that uploads a PDF, Markdown, text or HTML file to Knowledge
  ///
  /// In en, this message translates to:
  /// **'Add a document to Knowledge'**
  String get chatAttachDocument;

  /// Chat composer: screen-reader label while a document uploads
  ///
  /// In en, this message translates to:
  /// **'Uploading document'**
  String get chatDocumentUploading;

  /// Chat: the outcome of uploading one document, e.g. 'plan.pdf: Uploaded.'
  ///
  /// In en, this message translates to:
  /// **'{name}: {message}'**
  String chatDocumentResult(String name, String message);

  /// No description provided for @accountDetailsTitle.
  ///
  /// In en, this message translates to:
  /// **'Your details'**
  String get accountDetailsTitle;

  /// No description provided for @accountRoleLabel.
  ///
  /// In en, this message translates to:
  /// **'Role: {role}'**
  String accountRoleLabel(String role);

  /// No description provided for @accountDisplayNameLabel.
  ///
  /// In en, this message translates to:
  /// **'Display name'**
  String get accountDisplayNameLabel;

  /// No description provided for @accountLanguageLabel.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get accountLanguageLabel;

  /// No description provided for @accountTimezoneLabel.
  ///
  /// In en, this message translates to:
  /// **'Time zone'**
  String get accountTimezoneLabel;

  /// No description provided for @accountTimezoneHint.
  ///
  /// In en, this message translates to:
  /// **'For example Africa/Cairo'**
  String get accountTimezoneHint;

  /// No description provided for @accountInvalidTimezone.
  ///
  /// In en, this message translates to:
  /// **'That is not a time zone name. Use one like Africa/Cairo.'**
  String get accountInvalidTimezone;

  /// No description provided for @accountSave.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get accountSave;

  /// No description provided for @accountSaved.
  ///
  /// In en, this message translates to:
  /// **'Your details are saved.'**
  String get accountSaved;

  /// No description provided for @accountChangePassword.
  ///
  /// In en, this message translates to:
  /// **'Change password'**
  String get accountChangePassword;

  /// No description provided for @accountPasswordCurrent.
  ///
  /// In en, this message translates to:
  /// **'Current password'**
  String get accountPasswordCurrent;

  /// No description provided for @accountPasswordNew.
  ///
  /// In en, this message translates to:
  /// **'New password'**
  String get accountPasswordNew;

  /// No description provided for @accountPasswordConfirm.
  ///
  /// In en, this message translates to:
  /// **'Confirm new password'**
  String get accountPasswordConfirm;

  /// No description provided for @accountPasswordRules.
  ///
  /// In en, this message translates to:
  /// **'At least 12 characters, with upper and lower case letters, a digit and a symbol.'**
  String get accountPasswordRules;

  /// No description provided for @accountPasswordMismatch.
  ///
  /// In en, this message translates to:
  /// **'The new passwords do not match.'**
  String get accountPasswordMismatch;

  /// No description provided for @accountPasswordWeak.
  ///
  /// In en, this message translates to:
  /// **'That password is too weak. It needs at least 12 characters, with upper and lower case letters, a digit and a symbol.'**
  String get accountPasswordWeak;

  /// No description provided for @accountPasswordWrongCurrent.
  ///
  /// In en, this message translates to:
  /// **'The current password is not right.'**
  String get accountPasswordWrongCurrent;

  /// No description provided for @accountPasswordNotEnabled.
  ///
  /// In en, this message translates to:
  /// **'This account signs in without a password, so there is none to change. Add one under Sign-in methods.'**
  String get accountPasswordNotEnabled;

  /// No description provided for @accountPasswordUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Password changes are not available on this server right now.'**
  String get accountPasswordUnavailable;

  /// No description provided for @accountPasswordTooMany.
  ///
  /// In en, this message translates to:
  /// **'Too many attempts. Try again in a few minutes.'**
  String get accountPasswordTooMany;

  /// No description provided for @accountPasswordFailed.
  ///
  /// In en, this message translates to:
  /// **'The password was not changed. Try again in a minute.'**
  String get accountPasswordFailed;

  /// No description provided for @accountPasswordChanged.
  ///
  /// In en, this message translates to:
  /// **'Your password is changed. Sign in again on each of your devices.'**
  String get accountPasswordChanged;

  /// No description provided for @modelPrefsTitle.
  ///
  /// In en, this message translates to:
  /// **'Model preferences'**
  String get modelPrefsTitle;

  /// No description provided for @modelPrefsExplainer.
  ///
  /// In en, this message translates to:
  /// **'Choose how your chats are routed. Which model may see your content is still decided by how sensitive it is; these preferences work inside those limits.'**
  String get modelPrefsExplainer;

  /// No description provided for @modelPrefsPolicyLabel.
  ///
  /// In en, this message translates to:
  /// **'Routing'**
  String get modelPrefsPolicyLabel;

  /// No description provided for @modelPrefsPolicyDefault.
  ///
  /// In en, this message translates to:
  /// **'Server default ({policy})'**
  String modelPrefsPolicyDefault(String policy);

  /// No description provided for @modelPolicyLocalFirst.
  ///
  /// In en, this message translates to:
  /// **'Local first'**
  String get modelPolicyLocalFirst;

  /// No description provided for @modelPolicyCheapest.
  ///
  /// In en, this message translates to:
  /// **'Cheapest'**
  String get modelPolicyCheapest;

  /// No description provided for @modelPolicyFastest.
  ///
  /// In en, this message translates to:
  /// **'Fastest'**
  String get modelPolicyFastest;

  /// No description provided for @modelPolicyQualityFirst.
  ///
  /// In en, this message translates to:
  /// **'Best quality'**
  String get modelPolicyQualityFirst;

  /// No description provided for @modelPolicyBalanced.
  ///
  /// In en, this message translates to:
  /// **'Balanced'**
  String get modelPolicyBalanced;

  /// No description provided for @modelPrefsRequireLocal.
  ///
  /// In en, this message translates to:
  /// **'Only use models on this server\'s own hardware'**
  String get modelPrefsRequireLocal;

  /// No description provided for @modelPrefsRequireLocalNone.
  ///
  /// In en, this message translates to:
  /// **'No local model is configured on this server, so this cannot be turned on.'**
  String get modelPrefsRequireLocalNone;

  /// No description provided for @modelPrefsReset.
  ///
  /// In en, this message translates to:
  /// **'Reset to defaults'**
  String get modelPrefsReset;

  /// No description provided for @modelPrefsSaved.
  ///
  /// In en, this message translates to:
  /// **'Preferences saved.'**
  String get modelPrefsSaved;

  /// No description provided for @modelsCatalogTitle.
  ///
  /// In en, this message translates to:
  /// **'Models on this server'**
  String get modelsCatalogTitle;

  /// No description provided for @modelsCatalogEmpty.
  ///
  /// In en, this message translates to:
  /// **'This server lists no models.'**
  String get modelsCatalogEmpty;

  /// No description provided for @modelLocal.
  ///
  /// In en, this message translates to:
  /// **'Self-hosted'**
  String get modelLocal;

  /// No description provided for @modelThirdParty.
  ///
  /// In en, this message translates to:
  /// **'Hosted by a third party'**
  String get modelThirdParty;

  /// No description provided for @modelUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Not answering right now'**
  String get modelUnavailable;

  /// No description provided for @modelTrainsOnPrompts.
  ///
  /// In en, this message translates to:
  /// **'May train on prompts'**
  String get modelTrainsOnPrompts;

  /// No description provided for @usageServerTitle.
  ///
  /// In en, this message translates to:
  /// **'Your plan this month'**
  String get usageServerTitle;

  /// No description provided for @usageNotMetered.
  ///
  /// In en, this message translates to:
  /// **'Your account has no usage limits.'**
  String get usageNotMetered;

  /// No description provided for @usagePlan.
  ///
  /// In en, this message translates to:
  /// **'Plan: {plan}'**
  String usagePlan(String plan);

  /// No description provided for @usageMessages.
  ///
  /// In en, this message translates to:
  /// **'Messages: {used} of {allowed}'**
  String usageMessages(int used, int allowed);

  /// No description provided for @usageStorage.
  ///
  /// In en, this message translates to:
  /// **'Storage: {used} of {allowed}'**
  String usageStorage(String used, String allowed);

  /// No description provided for @usageTokens.
  ///
  /// In en, this message translates to:
  /// **'{tokens} tokens over {turns} replies this month'**
  String usageTokens(int tokens, int turns);

  /// No description provided for @usageResets.
  ///
  /// In en, this message translates to:
  /// **'Resets on {date}'**
  String usageResets(String date);

  /// No description provided for @usageHistoryTitle.
  ///
  /// In en, this message translates to:
  /// **'Messages by month'**
  String get usageHistoryTitle;

  /// No description provided for @accountDataTitle.
  ///
  /// In en, this message translates to:
  /// **'Your data'**
  String get accountDataTitle;

  /// No description provided for @accountDataExplainer.
  ///
  /// In en, this message translates to:
  /// **'Download what this server keeps about you: your custom agents, settings, notifications, approvals, memories and the titles of your documents. Chat history is encrypted on your devices and is not in the file.'**
  String get accountDataExplainer;

  /// No description provided for @accountDataDownload.
  ///
  /// In en, this message translates to:
  /// **'Download my data'**
  String get accountDataDownload;

  /// No description provided for @accountDataSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved {fileName}.'**
  String accountDataSaved(String fileName);

  /// No description provided for @accountDataTooSoon.
  ///
  /// In en, this message translates to:
  /// **'You downloaded your data a moment ago. Try again later.'**
  String get accountDataTooSoon;

  /// No description provided for @engineerPrefsTitle.
  ///
  /// In en, this message translates to:
  /// **'Engineer preferences'**
  String get engineerPrefsTitle;

  /// No description provided for @settingsEngineerPrefsSubtitle.
  ///
  /// In en, this message translates to:
  /// **'How much it asks, and lessons to review'**
  String get settingsEngineerPrefsSubtitle;

  /// No description provided for @reviewProfileTitle.
  ///
  /// In en, this message translates to:
  /// **'How much the Engineer asks'**
  String get reviewProfileTitle;

  /// No description provided for @reviewProfileExplainer.
  ///
  /// In en, this message translates to:
  /// **'Choose when the Engineer stops to ask before it changes something. It always asks when what it read could be untrusted, and for tasks started from another device.'**
  String get reviewProfileExplainer;

  /// No description provided for @reviewProfileStrict.
  ///
  /// In en, this message translates to:
  /// **'Strict'**
  String get reviewProfileStrict;

  /// No description provided for @reviewProfileStrictHelp.
  ///
  /// In en, this message translates to:
  /// **'Asks before every change, and never uses network tools.'**
  String get reviewProfileStrictHelp;

  /// No description provided for @reviewProfileStandard.
  ///
  /// In en, this message translates to:
  /// **'Standard'**
  String get reviewProfileStandard;

  /// No description provided for @reviewProfileStandardHelp.
  ///
  /// In en, this message translates to:
  /// **'Asks before changes that write, send or delete.'**
  String get reviewProfileStandardHelp;

  /// No description provided for @reviewProfileAutonomous.
  ///
  /// In en, this message translates to:
  /// **'Autonomous'**
  String get reviewProfileAutonomous;

  /// No description provided for @reviewProfileAutonomousHelp.
  ///
  /// In en, this message translates to:
  /// **'Acts without asking where that is safe. It still asks whenever a tool requires it.'**
  String get reviewProfileAutonomousHelp;

  /// No description provided for @reviewProfileAutonomousOff.
  ///
  /// In en, this message translates to:
  /// **'Not enabled on this server.'**
  String get reviewProfileAutonomousOff;

  /// No description provided for @reviewProfileRunsAs.
  ///
  /// In en, this message translates to:
  /// **'You chose {chosen}, which this server has not enabled, so the Engineer works as {effective}.'**
  String reviewProfileRunsAs(String chosen, String effective);

  /// No description provided for @reviewProfileSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved. New Engineer turns use it.'**
  String get reviewProfileSaved;

  /// No description provided for @lessonsTitle.
  ///
  /// In en, this message translates to:
  /// **'Lessons waiting for you'**
  String get lessonsTitle;

  /// No description provided for @lessonsExplainer.
  ///
  /// In en, this message translates to:
  /// **'After a task, the Engineer notes what it learned. A lesson is used only after you approve it.'**
  String get lessonsExplainer;

  /// No description provided for @lessonsEmpty.
  ///
  /// In en, this message translates to:
  /// **'No lessons are waiting.'**
  String get lessonsEmpty;

  /// No description provided for @lessonsUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Lessons are not available on this server.'**
  String get lessonsUnavailable;

  /// No description provided for @lessonApprove.
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get lessonApprove;

  /// No description provided for @lessonReject.
  ///
  /// In en, this message translates to:
  /// **'Discard'**
  String get lessonReject;

  /// No description provided for @lessonApproved.
  ///
  /// In en, this message translates to:
  /// **'Approved. The Engineer will remember it.'**
  String get lessonApproved;

  /// No description provided for @lessonRejected.
  ///
  /// In en, this message translates to:
  /// **'Discarded.'**
  String get lessonRejected;

  /// No description provided for @lessonExpires.
  ///
  /// In en, this message translates to:
  /// **'Discarded on {date} unless you approve it.'**
  String lessonExpires(String date);

  /// No description provided for @customAgentsTitle.
  ///
  /// In en, this message translates to:
  /// **'Custom agents'**
  String get customAgentsTitle;

  /// No description provided for @settingsCustomAgentsSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Your own versions of the assistants'**
  String get settingsCustomAgentsSubtitle;

  /// No description provided for @customAgentsExplainer.
  ///
  /// In en, this message translates to:
  /// **'Your own versions of AURA\'s assistants: a name, an extra instruction, and how far they may go. Each one runs on a built-in assistant and can only narrow it. Pick one in chat like any other assistant.'**
  String get customAgentsExplainer;

  /// No description provided for @customAgentsEmpty.
  ///
  /// In en, this message translates to:
  /// **'You have no custom agents yet.'**
  String get customAgentsEmpty;

  /// No description provided for @customAgentNew.
  ///
  /// In en, this message translates to:
  /// **'New agent'**
  String get customAgentNew;

  /// No description provided for @customAgentEditTitle.
  ///
  /// In en, this message translates to:
  /// **'Edit agent'**
  String get customAgentEditTitle;

  /// No description provided for @customAgentEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get customAgentEdit;

  /// No description provided for @customAgentDuplicate.
  ///
  /// In en, this message translates to:
  /// **'Duplicate'**
  String get customAgentDuplicate;

  /// No description provided for @customAgentActions.
  ///
  /// In en, this message translates to:
  /// **'Actions'**
  String get customAgentActions;

  /// No description provided for @customAgentName.
  ///
  /// In en, this message translates to:
  /// **'Name'**
  String get customAgentName;

  /// No description provided for @customAgentNameRequired.
  ///
  /// In en, this message translates to:
  /// **'Give the agent a name.'**
  String get customAgentNameRequired;

  /// No description provided for @customAgentNameTaken.
  ///
  /// In en, this message translates to:
  /// **'You already have an agent with this name.'**
  String get customAgentNameTaken;

  /// No description provided for @customAgentDescription.
  ///
  /// In en, this message translates to:
  /// **'Description'**
  String get customAgentDescription;

  /// No description provided for @customAgentBase.
  ///
  /// In en, this message translates to:
  /// **'Built on'**
  String get customAgentBase;

  /// No description provided for @customAgentBuiltOn.
  ///
  /// In en, this message translates to:
  /// **'Built on {base}'**
  String customAgentBuiltOn(String base);

  /// No description provided for @customAgentInstruction.
  ///
  /// In en, this message translates to:
  /// **'Instructions'**
  String get customAgentInstruction;

  /// No description provided for @customAgentInstructionHint.
  ///
  /// In en, this message translates to:
  /// **'For example: answer in short bullet points, and always cite the document you used.'**
  String get customAgentInstructionHint;

  /// No description provided for @customAgentRisk.
  ///
  /// In en, this message translates to:
  /// **'Most sensitive data its tools may reach'**
  String get customAgentRisk;

  /// No description provided for @customAgentRiskSameAs.
  ///
  /// In en, this message translates to:
  /// **'Same as {base}'**
  String customAgentRiskSameAs(String base);

  /// No description provided for @customAgentToolsTitle.
  ///
  /// In en, this message translates to:
  /// **'Tools ({on} of {total} on)'**
  String customAgentToolsTitle(int on, int total);

  /// No description provided for @customAgentToolsHint.
  ///
  /// In en, this message translates to:
  /// **'Switch off tools this agent should not use. It can only use tools its base agent has.'**
  String get customAgentToolsHint;

  /// No description provided for @customAgentToolsAllOn.
  ///
  /// In en, this message translates to:
  /// **'Turn all on'**
  String get customAgentToolsAllOn;

  /// No description provided for @customAgentToolNotSetUp.
  ///
  /// In en, this message translates to:
  /// **'Not set up on this server'**
  String get customAgentToolNotSetUp;

  /// No description provided for @customAgentToolNotPermitted.
  ///
  /// In en, this message translates to:
  /// **'Not included in your plan or role'**
  String get customAgentToolNotPermitted;

  /// No description provided for @customAgentToolsTooMany.
  ///
  /// In en, this message translates to:
  /// **'An agent can keep at most {max} tools. Switch more off.'**
  String customAgentToolsTooMany(int max);

  /// No description provided for @riskCeilingPublic.
  ///
  /// In en, this message translates to:
  /// **'Public information only'**
  String get riskCeilingPublic;

  /// No description provided for @riskCeilingPersonal.
  ///
  /// In en, this message translates to:
  /// **'Up to your personal data'**
  String get riskCeilingPersonal;

  /// No description provided for @riskCeilingConfidential.
  ///
  /// In en, this message translates to:
  /// **'Up to confidential data'**
  String get riskCeilingConfidential;

  /// No description provided for @riskCeilingSystem.
  ///
  /// In en, this message translates to:
  /// **'Up to system actions'**
  String get riskCeilingSystem;

  /// No description provided for @customAgentSaved.
  ///
  /// In en, this message translates to:
  /// **'Agent saved.'**
  String get customAgentSaved;

  /// No description provided for @customAgentDuplicated.
  ///
  /// In en, this message translates to:
  /// **'Agent duplicated.'**
  String get customAgentDuplicated;

  /// No description provided for @customAgentDeleted.
  ///
  /// In en, this message translates to:
  /// **'Agent deleted.'**
  String get customAgentDeleted;

  /// No description provided for @customAgentDeleteTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete {name}?'**
  String customAgentDeleteTitle(String name);

  /// No description provided for @customAgentDeleteBody.
  ///
  /// In en, this message translates to:
  /// **'Chats that used it keep their messages. New messages in them go to the main assistant.'**
  String get customAgentDeleteBody;

  /// No description provided for @customAgentLimit.
  ///
  /// In en, this message translates to:
  /// **'You have {max} agents, the most allowed. Delete one to add another.'**
  String customAgentLimit(int max);

  /// No description provided for @customAgentFallbackName.
  ///
  /// In en, this message translates to:
  /// **'Custom agent'**
  String get customAgentFallbackName;

  /// Agent task status: the analyst's plan waits for the person
  ///
  /// In en, this message translates to:
  /// **'Plan ready for review'**
  String get agentTaskStatusPlanReady;

  /// Agent task status: the plan was approved and handed to the Engineer
  ///
  /// In en, this message translates to:
  /// **'Plan approved'**
  String get agentTaskStatusPlanApproved;

  /// Agent task status: changes were requested; a revised plan is another task
  ///
  /// In en, this message translates to:
  /// **'Plan revised'**
  String get agentTaskStatusPlanRevised;

  /// Agent task status: the plan was rejected; nothing ran
  ///
  /// In en, this message translates to:
  /// **'Plan rejected'**
  String get agentTaskStatusPlanRejected;

  /// Task detail page title
  ///
  /// In en, this message translates to:
  /// **'Task'**
  String get agentTaskDetailTitle;

  /// Task detail: heading above the analyst's plan
  ///
  /// In en, this message translates to:
  /// **'Plan'**
  String get agentTaskPlanHeading;

  /// Task detail: heading above a finished task's answer
  ///
  /// In en, this message translates to:
  /// **'Result'**
  String get agentTaskResultHeading;

  /// Task detail: what approving a plan does and does not do
  ///
  /// In en, this message translates to:
  /// **'Approving starts the Engineer. Each push, commit and pull request will still ask you first.'**
  String get agentTaskPlanNote;

  /// Task detail: approve the plan button
  ///
  /// In en, this message translates to:
  /// **'Approve plan'**
  String get agentTaskApprovePlan;

  /// Task detail: ask for a revised plan
  ///
  /// In en, this message translates to:
  /// **'Request changes'**
  String get agentTaskRequestChanges;

  /// Task detail: reject the plan button
  ///
  /// In en, this message translates to:
  /// **'Reject'**
  String get agentTaskRejectPlan;

  /// Task detail: hint in the feedback field
  ///
  /// In en, this message translates to:
  /// **'What should change?'**
  String get agentTaskFeedbackHint;

  /// Task detail: send the requested changes
  ///
  /// In en, this message translates to:
  /// **'Send changes'**
  String get agentTaskSendFeedback;

  /// Task detail: reject confirmation title
  ///
  /// In en, this message translates to:
  /// **'Reject this plan?'**
  String get agentTaskRejectConfirmTitle;

  /// Task detail: reject confirmation body
  ///
  /// In en, this message translates to:
  /// **'Nothing will be built. You can submit the task again later.'**
  String get agentTaskRejectConfirmBody;

  /// Snackbar after approving a plan
  ///
  /// In en, this message translates to:
  /// **'Plan approved. The Engineer has started.'**
  String get agentTaskPlanApprovedSnack;

  /// Snackbar after requesting changes
  ///
  /// In en, this message translates to:
  /// **'Asked for a revised plan.'**
  String get agentTaskPlanRevisingSnack;

  /// Snackbar after rejecting a plan
  ///
  /// In en, this message translates to:
  /// **'Plan rejected. Nothing was built.'**
  String get agentTaskPlanRejectedSnack;

  /// Task detail: link to the task an approved plan became
  ///
  /// In en, this message translates to:
  /// **'Open the Engineer task'**
  String get agentTaskOpenEngineerTask;

  /// Task detail: link to the revised plan's task
  ///
  /// In en, this message translates to:
  /// **'Open the revised plan'**
  String get agentTaskOpenRevisedPlan;

  /// Task detail: link back to the plan task
  ///
  /// In en, this message translates to:
  /// **'Open the plan this came from'**
  String get agentTaskOpenSourcePlan;

  /// Task detail: the task expired or does not exist
  ///
  /// In en, this message translates to:
  /// **'This task is no longer stored'**
  String get agentTaskNotFoundTitle;

  /// Task detail: explanation for an expired task
  ///
  /// In en, this message translates to:
  /// **'Tasks are kept for a limited time. Submit it again if you still need it.'**
  String get agentTaskNotFoundMessage;

  /// Task detail: delivery by pull request
  ///
  /// In en, this message translates to:
  /// **'Draft pull request from {branch} into {repo} ({base})'**
  String agentTaskDeliveryPullRequest(String branch, String repo, String base);

  /// Task detail: delivery when there is no repository and it runs in the cloud
  ///
  /// In en, this message translates to:
  /// **'Delivered as a ZIP download'**
  String get agentTaskDeliveryZip;

  /// Task detail: delivery when there is no repository and it runs on the desktop
  ///
  /// In en, this message translates to:
  /// **'Left in your folder on this computer'**
  String get agentTaskDeliveryFolder;

  /// Task detail: shown when no base branch was chosen
  ///
  /// In en, this message translates to:
  /// **'default branch'**
  String get agentTaskDefaultBranch;

  /// Task detail: a high-complexity plan and what it means
  ///
  /// In en, this message translates to:
  /// **'Complexity: high. The Engineer will use the strongest model available.'**
  String get agentTaskComplexityHigh;

  /// Task detail: a medium-complexity plan and what it means
  ///
  /// In en, this message translates to:
  /// **'Complexity: medium. The Engineer will use the standard coding model.'**
  String get agentTaskComplexityMedium;

  /// Task detail: a low-complexity plan and what it means
  ///
  /// In en, this message translates to:
  /// **'Complexity: low. The Engineer will use the standard coding model.'**
  String get agentTaskComplexityLow;

  /// Task detail: held tool calls section
  ///
  /// In en, this message translates to:
  /// **'Waiting for you'**
  String get agentTaskWaitingHeading;

  /// Task detail: what a held call means
  ///
  /// In en, this message translates to:
  /// **'The Engineer stopped before doing this. Nothing happens until you approve it.'**
  String get agentTaskWaitingNote;

  /// Task detail: approve one held call
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get agentTaskApproveCall;

  /// Snackbar after approving a held call
  ///
  /// In en, this message translates to:
  /// **'Approved. The Engineer continues.'**
  String get agentTaskApprovedSnack;

  /// Task detail: cancel the task
  ///
  /// In en, this message translates to:
  /// **'Stop task'**
  String get agentTaskStopTask;

  /// Task detail: stop confirmation title
  ///
  /// In en, this message translates to:
  /// **'Stop this task?'**
  String get agentTaskStopConfirmTitle;

  /// Task detail: stop confirmation body
  ///
  /// In en, this message translates to:
  /// **'The Engineer stops, and nothing that is waiting for your approval runs.'**
  String get agentTaskStopConfirmBody;

  /// Snackbar after stopping a task
  ///
  /// In en, this message translates to:
  /// **'Task stopped.'**
  String get agentTaskStoppedSnack;

  /// Shown when a plan action is refused because the plan was already acted on
  ///
  /// In en, this message translates to:
  /// **'This plan was already approved, revised or rejected. Refresh to see where it went.'**
  String get agentTaskErrPlanActionTaken;

  /// Shown when Retry is refused for a task that cannot be retried
  ///
  /// In en, this message translates to:
  /// **'This task can\'t be retried. Send it again as a new task.'**
  String get agentTaskErrNotRetryable;

  /// Shown when an approval is refused because it expired
  ///
  /// In en, this message translates to:
  /// **'This approval expired. Open the task to see what it needs now.'**
  String get agentTaskErrApprovalExpired;

  /// Shown when the same request is still being accepted
  ///
  /// In en, this message translates to:
  /// **'This is still being sent. Try again in a moment.'**
  String get agentTaskErrInProgress;

  /// Shown when a follow-up is refused because a newer message already continues this task
  ///
  /// In en, this message translates to:
  /// **'This build already has a newer message. Open it to carry on from there.'**
  String get agentTaskErrFollowUpTaken;

  /// Shown when a follow-up is refused because the task is still running or is a plan
  ///
  /// In en, this message translates to:
  /// **'You can message the Engineer again once this turn has ended.'**
  String get agentTaskErrNotFollowable;

  /// Task detail: heading over the box for the person's next message in a finished build
  ///
  /// In en, this message translates to:
  /// **'Message the Engineer'**
  String get agentTaskChatHeading;

  /// Task detail: what sending a message in the build does
  ///
  /// In en, this message translates to:
  /// **'The Engineer carries on in this build with what was said so far. Each push, commit and pull request still asks you first.'**
  String get agentTaskChatNote;

  /// Task detail: hint in the message box under a finished Engineer turn
  ///
  /// In en, this message translates to:
  /// **'Ask for a change, a fix or the next step'**
  String get agentTaskChatHint;

  /// Task detail: sends the person's message to the Engineer
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get agentTaskChatSend;

  /// Snackbar after the person's message started the Engineer's next turn
  ///
  /// In en, this message translates to:
  /// **'Sent. The Engineer is on it.'**
  String get agentTaskChatSentSnack;

  /// Task detail: shown instead of the message box while the Engineer's turn runs
  ///
  /// In en, this message translates to:
  /// **'You can message the Engineer once this turn ends.'**
  String get agentTaskChatWaitNote;

  /// Task detail: heading over the earlier messages and replies of the build
  ///
  /// In en, this message translates to:
  /// **'Earlier in this build'**
  String get agentTaskConversationHeading;

  /// Task detail: label over one of the Engineer's earlier replies
  ///
  /// In en, this message translates to:
  /// **'Engineer'**
  String get agentTaskEngineerSaid;

  /// Task detail: link to the follow-up that continued this task
  ///
  /// In en, this message translates to:
  /// **'Open the next message in this build'**
  String get agentTaskOpenNextMessage;

  /// Task detail: link back to the task a follow-up continued
  ///
  /// In en, this message translates to:
  /// **'Open the turn this answers'**
  String get agentTaskOpenEarlierTurn;

  /// Snackbar when a cancel was accepted but the task has not stopped yet
  ///
  /// In en, this message translates to:
  /// **'Stopping the task. It will stop in a few seconds.'**
  String get agentTaskStoppingSnack;

  /// Snackbar when cancelling a task that had already finished
  ///
  /// In en, this message translates to:
  /// **'That task had already finished, so nothing changed.'**
  String get agentTaskAlreadyFinishedSnack;

  /// Under the Tasks list when it may have been cut off at its limit
  ///
  /// In en, this message translates to:
  /// **'Showing your {count} most recent tasks. Older ones are not listed here.'**
  String agentTasksCutoffNote(int count);

  /// Task detail: delivery steps heading
  ///
  /// In en, this message translates to:
  /// **'Delivery'**
  String get agentTaskDeliveryHeading;

  /// Delivery step: push to the agents' branch
  ///
  /// In en, this message translates to:
  /// **'Push the work to {branch}'**
  String agentTaskStepPush(String branch);

  /// Delivery step: open the draft PR
  ///
  /// In en, this message translates to:
  /// **'Open the draft pull request'**
  String get agentTaskStepPullRequest;

  /// Delivery step: package for download
  ///
  /// In en, this message translates to:
  /// **'Package the project as a ZIP'**
  String get agentTaskStepPackage;

  /// Delivery step state
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get agentTaskStepDone;

  /// Delivery step state
  ///
  /// In en, this message translates to:
  /// **'Waiting for you'**
  String get agentTaskStepWaiting;

  /// Delivery step state
  ///
  /// In en, this message translates to:
  /// **'Not yet'**
  String get agentTaskStepToDo;

  /// Task detail: result heading
  ///
  /// In en, this message translates to:
  /// **'Delivered'**
  String get agentTaskDeliveredHeading;

  /// Task detail: open the PR
  ///
  /// In en, this message translates to:
  /// **'Open pull request'**
  String get agentTaskOpenPullRequest;

  /// Task detail: download the project
  ///
  /// In en, this message translates to:
  /// **'Download ZIP'**
  String get agentTaskDownloadZip;

  /// Task detail: what the ZIP holds
  ///
  /// In en, this message translates to:
  /// **'{files} files, {size}'**
  String agentTaskZipDetails(int files, String size);

  /// Task detail: files left out of the ZIP
  ///
  /// In en, this message translates to:
  /// **'Not included (not text): {names}'**
  String agentTaskZipSkipped(String names);

  /// Snackbar after saving the ZIP
  ///
  /// In en, this message translates to:
  /// **'Saved {name}.'**
  String agentTaskZipSaved(String name);

  /// Task detail: the ZIP is gone
  ///
  /// In en, this message translates to:
  /// **'This download has expired. Ask the Engineer to package the project again.'**
  String get agentTaskZipExpired;

  /// Task detail: desktop delivery result
  ///
  /// In en, this message translates to:
  /// **'The files are in the folder you chose on your computer.'**
  String get agentTaskFolderResult;

  /// Snackbar when the PR link cannot be opened
  ///
  /// In en, this message translates to:
  /// **'Could not open the link.'**
  String get agentTaskCouldNotOpen;

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'Repository: {value}'**
  String agentTaskCallRepo(String value);

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'Branch: {value}'**
  String agentTaskCallBranch(String value);

  /// Held call fact: the PR's base
  ///
  /// In en, this message translates to:
  /// **'Into: {value}'**
  String agentTaskCallBase(String value);

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'Title: {value}'**
  String agentTaskCallTitle(String value);

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'Files: {count}'**
  String agentTaskCallFiles(int count);

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'Command: {value}'**
  String agentTaskCallCommand(String value);

  /// Held call fact
  ///
  /// In en, this message translates to:
  /// **'File: {value}'**
  String agentTaskCallPath(String value);

  /// New project page title and entry-point label
  ///
  /// In en, this message translates to:
  /// **'New build'**
  String get newProjectTitle;

  /// New project: spec field label
  ///
  /// In en, this message translates to:
  /// **'What should be built?'**
  String get newProjectSpecLabel;

  /// New project: spec field hint
  ///
  /// In en, this message translates to:
  /// **'Describe what to build: what it does, who uses it, the features, any technology you want, and how you will know it is done.'**
  String get newProjectSpecHint;

  /// New project: characters used of the limit
  ///
  /// In en, this message translates to:
  /// **'{count} / {max}'**
  String newProjectCounter(int count, int max);

  /// New project: spec too long
  ///
  /// In en, this message translates to:
  /// **'The description is over the {max}-character limit.'**
  String newProjectTooLong(int max);

  /// New project: attachments heading
  ///
  /// In en, this message translates to:
  /// **'Files'**
  String get newProjectFilesHeading;

  /// New project: attach button
  ///
  /// In en, this message translates to:
  /// **'Attach files'**
  String get newProjectAttach;

  /// New project: what attaching does
  ///
  /// In en, this message translates to:
  /// **'Any type. Documents, spreadsheets, PDFs, code, text and ZIPs are read in full for the analyst; other files are attached by name.'**
  String get newProjectAttachNote;

  /// Attachment status
  ///
  /// In en, this message translates to:
  /// **'Read'**
  String get attachStatusRead;

  /// Attachment status
  ///
  /// In en, this message translates to:
  /// **'Partly read'**
  String get attachStatusPartly;

  /// Attachment status: an image, audio or other binary
  ///
  /// In en, this message translates to:
  /// **'Attached, not readable'**
  String get attachStatusUnreadable;

  /// Attachment status
  ///
  /// In en, this message translates to:
  /// **'Uploading…'**
  String get attachStatusUploading;

  /// Attachment status
  ///
  /// In en, this message translates to:
  /// **'Upload failed'**
  String get attachStatusFailed;

  /// Attachment upload refused for size; limit is e.g. '25 MB'
  ///
  /// In en, this message translates to:
  /// **'This file is over the {limit} limit for a project attachment. Attach a smaller one, or split it.'**
  String attachTooLarge(String limit);

  /// Remove an attachment
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get attachRemove;

  /// Retry a failed upload
  ///
  /// In en, this message translates to:
  /// **'Retry'**
  String get attachRetry;

  /// New project: delivery section
  ///
  /// In en, this message translates to:
  /// **'Delivery'**
  String get newProjectDeliveryHeading;

  /// New project: repository switch
  ///
  /// In en, this message translates to:
  /// **'Use a GitHub repository'**
  String get newProjectUseRepo;

  /// New project: what a repository means
  ///
  /// In en, this message translates to:
  /// **'The code arrives as a draft pull request from a branch the agents create.'**
  String get newProjectUseRepoNote;

  /// New project: no repository, cloud
  ///
  /// In en, this message translates to:
  /// **'Without a repository, a cloud build is delivered as a ZIP you download.'**
  String get newProjectNoRepoCloud;

  /// New project: no repository, desktop
  ///
  /// In en, this message translates to:
  /// **'Without a repository, the files are written into your folder on this computer.'**
  String get newProjectNoRepoDesktop;

  /// New project: repository picker label
  ///
  /// In en, this message translates to:
  /// **'Repository'**
  String get newProjectRepoLabel;

  /// New project: base branch field label
  ///
  /// In en, this message translates to:
  /// **'Pull request into (branch)'**
  String get newProjectBaseLabel;

  /// New project: base branch hint
  ///
  /// In en, this message translates to:
  /// **'Leave empty for the repository\'s default branch'**
  String get newProjectBaseHint;

  /// New project: base branch error
  ///
  /// In en, this message translates to:
  /// **'That is not a valid branch name.'**
  String get newProjectBaseInvalid;

  /// New project: GitHub not linked
  ///
  /// In en, this message translates to:
  /// **'Connect GitHub to choose a repository'**
  String get newProjectConnectGithub;

  /// New project: no repositories
  ///
  /// In en, this message translates to:
  /// **'Your GitHub account has no repositories you can push to.'**
  String get newProjectNoRepos;

  /// New project: target section
  ///
  /// In en, this message translates to:
  /// **'Where it runs'**
  String get newProjectRunsHeading;

  /// New project: run in the cloud
  ///
  /// In en, this message translates to:
  /// **'Cloud'**
  String get newProjectRunsCloud;

  /// New project: run on the paired desktop
  ///
  /// In en, this message translates to:
  /// **'This computer'**
  String get newProjectRunsDesktop;

  /// New project: desktop requirement
  ///
  /// In en, this message translates to:
  /// **'Needs AURA Desktop paired with your account.'**
  String get newProjectRunsDesktopNote;

  /// New project: submit
  ///
  /// In en, this message translates to:
  /// **'Ask the analyst for a plan'**
  String get newProjectSubmit;

  /// New project: submitted
  ///
  /// In en, this message translates to:
  /// **'Sent. The analyst is writing the plan.'**
  String get newProjectSubmitted;

  /// Notification: an analyst's plan waits for review
  ///
  /// In en, this message translates to:
  /// **'A plan is ready'**
  String get notifPlanReadyTitle;

  /// Notification body
  ///
  /// In en, this message translates to:
  /// **'The analyst\'s plan is waiting for your review.'**
  String get notifPlanReadyMessage;

  /// Notification: an Engineer task ended successfully
  ///
  /// In en, this message translates to:
  /// **'Build finished'**
  String get notifTaskFinishedTitle;

  /// Notification body
  ///
  /// In en, this message translates to:
  /// **'The Engineer has finished. Open it to see what was delivered.'**
  String get notifTaskFinishedMessage;

  /// Notification: an Engineer task failed or was cancelled
  ///
  /// In en, this message translates to:
  /// **'Build stopped'**
  String get notifTaskStoppedTitle;

  /// Notification body
  ///
  /// In en, this message translates to:
  /// **'The Engineer did not finish. Open it to see why.'**
  String get notifTaskStoppedMessage;

  /// Task detail: retry a retryable failure
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get agentTaskTryAgain;

  /// Snackbar after retrying a task
  ///
  /// In en, this message translates to:
  /// **'Trying again.'**
  String get agentTaskRetriedSnack;

  /// Task detail: elapsed time
  ///
  /// In en, this message translates to:
  /// **'Running for {minutes} min'**
  String agentTaskRunningFor(int minutes);

  /// Task detail: queue position
  ///
  /// In en, this message translates to:
  /// **'Waiting to start (number {position} in line)'**
  String agentTaskQueuedPosition(int position);

  /// Task detail: progress note
  ///
  /// In en, this message translates to:
  /// **'A build can take several minutes. You can leave this page; you will be notified when it needs you or is done.'**
  String get agentTaskLongNote;

  /// Task detail: the step running now, from the task's progress
  ///
  /// In en, this message translates to:
  /// **'Step {step} of {total}: {current}'**
  String agentTaskStepOf(int step, int total, String current);

  /// Task detail: steps finished so far, when none is running
  ///
  /// In en, this message translates to:
  /// **'{done} of {total} steps done'**
  String agentTaskStepsDone(int done, int total);

  /// New project: why This computer is disabled
  ///
  /// In en, this message translates to:
  /// **'No computer is connected. Open AURA Desktop and sign in to run the build there.'**
  String get newProjectRunsDesktopOffline;

  /// Web, wide window: the task detail pane before a task is chosen
  ///
  /// In en, this message translates to:
  /// **'Choose a task'**
  String get webTasksPaneTitle;

  /// Web, wide window: the task detail pane's hint
  ///
  /// In en, this message translates to:
  /// **'Pick a task from the list to see its plan, progress and result.'**
  String get webTasksPaneMessage;

  /// Projects list: a project that has a plan but no build yet
  ///
  /// In en, this message translates to:
  /// **'Planned by the analyst'**
  String get projectChainPlanned;

  /// Projects list: how often the plan was revised
  ///
  /// In en, this message translates to:
  /// **'Plan revised {count} times'**
  String projectChainRevised(int count);

  /// Projects list: a project whose plan was approved and built
  ///
  /// In en, this message translates to:
  /// **'Planned by the analyst, built by the Engineer'**
  String get projectChainBuilt;

  /// Engineer page: projects that are not finished
  ///
  /// In en, this message translates to:
  /// **'Builds in progress'**
  String get historyProjectsHeading;

  /// Engineer page: open the projects list
  ///
  /// In en, this message translates to:
  /// **'See all builds'**
  String get historySeeAllProjects;

  /// Task failed: no provider may receive sensitive content (capability_unavailable, data_classification sensitive)
  ///
  /// In en, this message translates to:
  /// **'No model on this server may read this task\'s private content (attached files, your documents or code) right now. Try again once the server\'s private model is back, or ask whoever runs your AURA server.'**
  String get agentTaskPrivateContentUnavailable;

  /// Task failed: every provider failed or none is available
  ///
  /// In en, this message translates to:
  /// **'No model on this server answered. Try again in a few minutes.'**
  String get agentTaskModelUnavailable;

  /// Task failed: the user's daily token allowance is spent
  ///
  /// In en, this message translates to:
  /// **'Today\'s model allowance for your account is used up. Try again after it resets.'**
  String get agentTaskAllowanceSpent;

  /// No description provided for @planTokensTitle.
  ///
  /// In en, this message translates to:
  /// **'Tokens per member'**
  String get planTokensTitle;

  /// No description provided for @planTokensPerMember.
  ///
  /// In en, this message translates to:
  /// **'Each member can use {allowed} tokens a month in this workspace.'**
  String planTokensPerMember(String allowed);

  /// No description provided for @planTokensUnlimited.
  ///
  /// In en, this message translates to:
  /// **'This plan sets no token limit.'**
  String get planTokensUnlimited;

  /// No description provided for @planTokensExplainer.
  ///
  /// In en, this message translates to:
  /// **'Tokens are what the model reads and writes for each message. A member who reaches the limit can send again when the month resets; teammates keep their own share.'**
  String get planTokensExplainer;

  /// No description provided for @planTokensYou.
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get planTokensYou;

  /// No description provided for @planTokensUsedOf.
  ///
  /// In en, this message translates to:
  /// **'{used} of {allowed}'**
  String planTokensUsedOf(String used, String allowed);

  /// No description provided for @planTokensUsed.
  ///
  /// In en, this message translates to:
  /// **'{used} used'**
  String planTokensUsed(String used);

  /// No description provided for @planTokensYouReached.
  ///
  /// In en, this message translates to:
  /// **'You have used your tokens for this month.'**
  String get planTokensYouReached;

  /// No description provided for @planTokensMemberReached.
  ///
  /// In en, this message translates to:
  /// **'Has used this month\'s tokens.'**
  String get planTokensMemberReached;

  /// No description provided for @planTokensOnlyYours.
  ///
  /// In en, this message translates to:
  /// **'Owners and admins see every member\'s usage.'**
  String get planTokensOnlyYours;

  /// No description provided for @usagePlanTokens.
  ///
  /// In en, this message translates to:
  /// **'Tokens: {used} of {allowed}'**
  String usagePlanTokens(String used, String allowed);

  /// No description provided for @engineeringGithubWaiting.
  ///
  /// In en, this message translates to:
  /// **'Finish connecting in your browser. This page updates when you come back.'**
  String get engineeringGithubWaiting;

  /// No description provided for @engineeringGithubCheckNow.
  ///
  /// In en, this message translates to:
  /// **'Check now'**
  String get engineeringGithubCheckNow;

  /// Desktop IDE Settings view: header
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get ideSettingsTitle;

  /// Desktop IDE Settings view: tooltip of the close button
  ///
  /// In en, this message translates to:
  /// **'Close Settings'**
  String get ideSettingsClose;

  /// Desktop IDE Settings view: search box hint (not available yet)
  ///
  /// In en, this message translates to:
  /// **'Search settings'**
  String get ideSettingsSearch;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Commonly Used'**
  String get ideSettingsCommonlyUsed;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Text Editor'**
  String get ideSettingsTextEditor;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Workbench'**
  String get ideSettingsWorkbench;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Window'**
  String get ideSettingsWindow;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Features'**
  String get ideSettingsFeatures;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Agent'**
  String get ideSettingsAgent;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Remote Control'**
  String get ideSettingsRemoteControl;

  /// Desktop IDE Settings view: category
  ///
  /// In en, this message translates to:
  /// **'Extensions'**
  String get ideSettingsExtensions;

  /// Desktop IDE Settings view: setting name
  ///
  /// In en, this message translates to:
  /// **'Color Theme'**
  String get ideSettingsColorTheme;

  /// Desktop IDE Settings view: what the Color Theme setting does
  ///
  /// In en, this message translates to:
  /// **'Specifies the color theme used in the workbench.'**
  String get ideSettingsColorThemeDescription;

  /// Desktop IDE Settings view: subtitle of the Profile row, which holds sign-out
  ///
  /// In en, this message translates to:
  /// **'Signed-in account, security and sign out'**
  String get ideSettingsProfileSubtitle;

  /// Desktop IDE Settings view: opens the app's You screen
  ///
  /// In en, this message translates to:
  /// **'All account settings'**
  String get ideSettingsAllAccount;

  /// Desktop IDE command palette: why a command that edits the open file is disabled while Settings is shown
  ///
  /// In en, this message translates to:
  /// **'Settings is covering the file'**
  String get ideCmdSettingsCoversFile;

  /// Desktop IDE menu bar: File menu
  ///
  /// In en, this message translates to:
  /// **'File'**
  String get ideMenuFile;

  /// Desktop IDE menu bar: Edit menu
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get ideMenuEdit;

  /// Desktop IDE menu bar: Selection menu
  ///
  /// In en, this message translates to:
  /// **'Selection'**
  String get ideMenuSelection;

  /// Desktop IDE menu bar: View menu
  ///
  /// In en, this message translates to:
  /// **'View'**
  String get ideMenuView;

  /// Desktop IDE menu bar: Go menu
  ///
  /// In en, this message translates to:
  /// **'Go'**
  String get ideMenuGo;

  /// Desktop IDE menu bar: Run menu, and the Run view in the View menu
  ///
  /// In en, this message translates to:
  /// **'Run'**
  String get ideMenuRun;

  /// Desktop IDE menu bar: Terminal menu
  ///
  /// In en, this message translates to:
  /// **'Terminal'**
  String get ideMenuTerminal;

  /// Desktop IDE menu bar: Help menu
  ///
  /// In en, this message translates to:
  /// **'Help'**
  String get ideMenuHelp;

  /// Desktop IDE title bar: the one button that holds every menu on a narrow window
  ///
  /// In en, this message translates to:
  /// **'Application menu'**
  String get ideMenuApplication;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'New File'**
  String get ideMenuNewFile;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'New Window'**
  String get ideMenuNewWindow;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Open File...'**
  String get ideMenuOpenFile;

  /// Desktop IDE File menu entry, and its command in the palette
  ///
  /// In en, this message translates to:
  /// **'Open Folder...'**
  String get ideMenuOpenFolder;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Open Recent'**
  String get ideMenuOpenRecent;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get ideMenuSave;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Save As...'**
  String get ideMenuSaveAs;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Save All'**
  String get ideMenuSaveAll;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Auto Save'**
  String get ideMenuAutoSave;

  /// Desktop IDE File menu entry: opens the IDE's Settings
  ///
  /// In en, this message translates to:
  /// **'Preferences'**
  String get ideMenuPreferences;

  /// Desktop IDE File menu entry
  ///
  /// In en, this message translates to:
  /// **'Close Folder'**
  String get ideMenuCloseFolder;

  /// Desktop IDE File menu entry: closes the app
  ///
  /// In en, this message translates to:
  /// **'Exit'**
  String get ideMenuExit;

  /// Desktop IDE Edit menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Undo'**
  String get ideMenuUndo;

  /// Desktop IDE Edit menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Redo'**
  String get ideMenuRedo;

  /// Desktop IDE Edit menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Cut'**
  String get ideMenuCut;

  /// Desktop IDE Edit menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Copy'**
  String get ideMenuCopy;

  /// Desktop IDE Edit menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Paste'**
  String get ideMenuPaste;

  /// Desktop IDE Edit menu entry
  ///
  /// In en, this message translates to:
  /// **'Find'**
  String get ideMenuFind;

  /// Desktop IDE Edit menu entry
  ///
  /// In en, this message translates to:
  /// **'Replace'**
  String get ideMenuReplace;

  /// Desktop IDE Edit menu entry
  ///
  /// In en, this message translates to:
  /// **'Find in Files'**
  String get ideMenuFindInFiles;

  /// Desktop IDE Edit menu entry
  ///
  /// In en, this message translates to:
  /// **'Toggle Line Comment'**
  String get ideMenuToggleLineComment;

  /// Desktop IDE Edit menu entry
  ///
  /// In en, this message translates to:
  /// **'Toggle Block Comment'**
  String get ideMenuToggleBlockComment;

  /// Desktop IDE Selection menu entry, and its command
  ///
  /// In en, this message translates to:
  /// **'Select All'**
  String get ideMenuSelectAll;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Expand Selection'**
  String get ideMenuExpandSelection;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Shrink Selection'**
  String get ideMenuShrinkSelection;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Copy Line Up'**
  String get ideMenuCopyLineUp;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Copy Line Down'**
  String get ideMenuCopyLineDown;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Move Line Up'**
  String get ideMenuMoveLineUp;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Move Line Down'**
  String get ideMenuMoveLineDown;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Add Cursor Above'**
  String get ideMenuAddCursorAbove;

  /// Desktop IDE Selection menu entry
  ///
  /// In en, this message translates to:
  /// **'Add Cursor Below'**
  String get ideMenuAddCursorBelow;

  /// Desktop IDE View menu entry: opens the command palette
  ///
  /// In en, this message translates to:
  /// **'Command Palette...'**
  String get ideMenuCommandPalette;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Open View...'**
  String get ideMenuOpenView;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Appearance'**
  String get ideMenuAppearance;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Editor Layout'**
  String get ideMenuEditorLayout;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Explorer'**
  String get ideMenuExplorer;

  /// Desktop IDE View menu entry: the Search view
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get ideMenuSearch;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Source Control'**
  String get ideMenuSourceControl;

  /// Desktop IDE View menu entry: opens Source Control, which holds the Agent tasks section
  ///
  /// In en, this message translates to:
  /// **'Agent Tasks'**
  String get ideMenuAgentTasks;

  /// Desktop IDE View menu entry: shows or hides the chat panel
  ///
  /// In en, this message translates to:
  /// **'Chat'**
  String get ideMenuChat;

  /// Desktop IDE View menu entry
  ///
  /// In en, this message translates to:
  /// **'Extensions'**
  String get ideMenuExtensions;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get ideMenuBack;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Forward'**
  String get ideMenuForward;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Go to Symbol...'**
  String get ideMenuGoToSymbol;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Go to Definition'**
  String get ideMenuGoToDefinition;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Go to Line/Column...'**
  String get ideMenuGoToLine;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Next Problem'**
  String get ideMenuNextProblem;

  /// Desktop IDE Go menu entry
  ///
  /// In en, this message translates to:
  /// **'Previous Problem'**
  String get ideMenuPreviousProblem;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Start Debugging'**
  String get ideMenuStartDebugging;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Run Without Debugging'**
  String get ideMenuRunWithoutDebugging;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Stop Debugging'**
  String get ideMenuStopDebugging;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Restart Debugging'**
  String get ideMenuRestartDebugging;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Open Configurations'**
  String get ideMenuOpenConfigurations;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Add Configuration...'**
  String get ideMenuAddConfiguration;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Step Over'**
  String get ideMenuStepOver;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Step Into'**
  String get ideMenuStepInto;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Step Out'**
  String get ideMenuStepOut;

  /// Desktop IDE Run menu entry
  ///
  /// In en, this message translates to:
  /// **'Toggle Breakpoint'**
  String get ideMenuToggleBreakpoint;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'New Terminal'**
  String get ideMenuNewTerminal;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'Split Terminal'**
  String get ideMenuSplitTerminal;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'Run Task...'**
  String get ideMenuRunTask;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'Run Build Task...'**
  String get ideMenuRunBuildTask;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'Run Active File'**
  String get ideMenuRunActiveFile;

  /// Desktop IDE Terminal menu entry
  ///
  /// In en, this message translates to:
  /// **'Configure Tasks...'**
  String get ideMenuConfigureTasks;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Welcome'**
  String get ideMenuWelcome;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Documentation'**
  String get ideMenuDocumentation;

  /// Desktop IDE Help menu entry, and the command palette's own command
  ///
  /// In en, this message translates to:
  /// **'Show All Commands'**
  String get ideMenuShowAllCommands;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Keyboard Shortcuts'**
  String get ideMenuKeyboardShortcuts;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Report Issue'**
  String get ideMenuReportIssue;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Toggle Developer Tools'**
  String get ideMenuToggleDevTools;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'Check for Updates...'**
  String get ideMenuCheckForUpdates;

  /// Desktop IDE Help menu entry
  ///
  /// In en, this message translates to:
  /// **'About'**
  String get ideMenuAbout;

  /// Desktop IDE command palette: group heading for text editing commands
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get ideCmdGroupEdit;

  /// Desktop IDE command palette: closes the app, after backing up unsaved files
  ///
  /// In en, this message translates to:
  /// **'Exit AURA AI IDE'**
  String get ideCmdExit;

  /// Desktop IDE command palette: shows the bottom panel on its Problems tab
  ///
  /// In en, this message translates to:
  /// **'Show Problems'**
  String get ideCmdShowProblems;

  /// Desktop IDE command palette: shows the bottom panel on its Output tab
  ///
  /// In en, this message translates to:
  /// **'Show Output'**
  String get ideCmdShowOutput;

  /// Desktop IDE command palette: shows the bottom panel on its Debug Console tab
  ///
  /// In en, this message translates to:
  /// **'Show Debug Console'**
  String get ideCmdShowDebugConsole;

  /// Desktop IDE command palette: why a text-editing command is disabled there (the palette takes the focus it would act on)
  ///
  /// In en, this message translates to:
  /// **'Use the Edit menu or the keyboard'**
  String get ideCmdEditUseMenu;

  /// Desktop IDE menu: why a text-editing command is disabled
  ///
  /// In en, this message translates to:
  /// **'No text field had focus'**
  String get ideCmdNoTextFocus;

  /// Desktop IDE menu: why Cut or Copy is disabled
  ///
  /// In en, this message translates to:
  /// **'Nothing is selected'**
  String get ideCmdNothingSelected;

  /// Desktop IDE menu: why Cut, Paste, Undo or Redo is disabled in read-only text
  ///
  /// In en, this message translates to:
  /// **'This text can\'t be edited'**
  String get ideCmdReadOnlyText;

  /// Desktop IDE command palette: why Open Folder is disabled when nothing can show the folder picker
  ///
  /// In en, this message translates to:
  /// **'Open it from the IDE window'**
  String get ideCmdNeedsWindow;

  /// Desktop IDE title bar: toggle that shows the chat panel
  ///
  /// In en, this message translates to:
  /// **'Show Chat'**
  String get ideTitleShowChat;

  /// Desktop IDE title bar: toggle that hides the chat panel
  ///
  /// In en, this message translates to:
  /// **'Hide Chat'**
  String get ideTitleHideChat;

  /// Desktop IDE title bar: window button
  ///
  /// In en, this message translates to:
  /// **'Minimize'**
  String get ideWindowMinimize;

  /// Desktop IDE title bar: window button, maximises or restores the window
  ///
  /// In en, this message translates to:
  /// **'Maximize'**
  String get ideWindowMaximize;

  /// Desktop IDE title bar: window button, closes the app after backing up unsaved files
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get ideWindowClose;

  /// Desktop IDE title bar: tooltip of the button that opens the command palette
  ///
  /// In en, this message translates to:
  /// **'Search commands ({shortcut})'**
  String ideTitleSearch(String shortcut);

  /// Engineer: the page listing what the Engineer did
  ///
  /// In en, this message translates to:
  /// **'Activity'**
  String get engineerActivityTitle;

  /// Engineer: the page of the server-side workspaces
  ///
  /// In en, this message translates to:
  /// **'Cloud workspaces'**
  String get engineerCloudWorkspacesTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'New session'**
  String get engineerNewSession;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'More'**
  String get engineerMore;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Search sessions'**
  String get engineerSearchSessions;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Active'**
  String get engineerSectionActive;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Earlier'**
  String get engineerSectionEarlier;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Show archived'**
  String get engineerShowArchived;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Hide archived'**
  String get engineerHideArchived;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Needs approval'**
  String get engineerStatusNeedsApproval;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get engineerStatusRunning;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get engineerStatusDone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get engineerStatusFailed;

  /// A code session whose last turn ended with work left to do
  ///
  /// In en, this message translates to:
  /// **'Stopped early'**
  String get engineerStatusStoppedEarly;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Stopped'**
  String get engineerStatusStopped;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Untitled session'**
  String get engineerUntitledSession;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No code sessions yet'**
  String get engineerNoSessionsTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Start one to ask the Engineer about your code.'**
  String get engineerNoSessionsMessage;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No sessions match'**
  String get engineerNoSessionsMatch;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Remote Control'**
  String get engineerMenuRemoteControl;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Run history'**
  String get engineerMenuRunHistory;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Usage'**
  String get engineerMenuUsage;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'GitHub'**
  String get engineerMenuGithub;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Engineer preferences'**
  String get engineerMenuPreferences;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Computer daemon'**
  String get engineerMenuDaemon;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get engineerMenuNotifications;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Just now'**
  String get engineerJustNow;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'{count} min ago'**
  String engineerMinutesAgo(int count);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Yesterday'**
  String get engineerYesterday;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'On your computer · {folder}'**
  String engineerOnComputer(String folder);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No folder'**
  String get engineerSessionNoFolder;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Working in {folder}'**
  String engineerSessionWorkingIn(String folder);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Change'**
  String get engineerSessionChangeFolder;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Choose a folder or continue without one'**
  String get engineerSessionChooseFolder;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Continue without one'**
  String get engineerSessionContinueWithout;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Your computer no longer shares this folder'**
  String get engineerSessionFolderNotShared;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Details are not available on this phone.'**
  String get engineerDetailsNotOnPhone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get engineerApprove;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Deny'**
  String get engineerDeny;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Where'**
  String get engineerWhereLabel;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Computer'**
  String get engineerWhereComputer;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Cloud'**
  String get engineerWhereCloud;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No code'**
  String get engineerWhereNoCode;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'What should AURA work on?'**
  String get engineerFirstMessageHint;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Start'**
  String get engineerStartSession;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Choose a session'**
  String get engineerPaneTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Pick a session from the list to read it and reply.'**
  String get engineerPaneMessage;

  /// No description provided for @chatModelChipTooltip.
  ///
  /// In en, this message translates to:
  /// **'Choose the model for this chat'**
  String get chatModelChipTooltip;

  /// No description provided for @chatModelAutomatic.
  ///
  /// In en, this message translates to:
  /// **'Automatic'**
  String get chatModelAutomatic;

  /// No description provided for @chatModelAutomaticDesc.
  ///
  /// In en, this message translates to:
  /// **'AURA chooses for each message'**
  String get chatModelAutomaticDesc;

  /// No description provided for @chatModelSheetTitle.
  ///
  /// In en, this message translates to:
  /// **'Who answers?'**
  String get chatModelSheetTitle;

  /// No description provided for @chatModelSheetIntro.
  ///
  /// In en, this message translates to:
  /// **'You can change it at any time.'**
  String get chatModelSheetIntro;

  /// No description provided for @chatModelPinnedNote.
  ///
  /// In en, this message translates to:
  /// **'Only this model answers. If it is unavailable you will be asked what to do; AURA will not switch for you.'**
  String get chatModelPinnedNote;

  /// No description provided for @chatModelLoadFailed.
  ///
  /// In en, this message translates to:
  /// **'The models could not be loaded. Automatic still works.'**
  String get chatModelLoadFailed;

  /// No description provided for @chatModelNotListed.
  ///
  /// In en, this message translates to:
  /// **'{model} (no longer offered)'**
  String chatModelNotListed(String model);

  /// No description provided for @chatModelOverrideNeededNotice.
  ///
  /// In en, this message translates to:
  /// **'Not sent: the model you chose needs your confirmation to receive this chat\'s content.'**
  String get chatModelOverrideNeededNotice;

  /// No description provided for @chatModelUnavailableNotice.
  ///
  /// In en, this message translates to:
  /// **'Not answered: the model you chose cannot answer right now.'**
  String get chatModelUnavailableNotice;

  /// No description provided for @chatModelOverrideRefusedNotice.
  ///
  /// In en, this message translates to:
  /// **'Not sent: the model you chose isn\'t allowed to read this chat\'s documents or memories.'**
  String get chatModelOverrideRefusedNotice;

  /// No description provided for @chatModelOverrideTitle.
  ///
  /// In en, this message translates to:
  /// **'Send this chat to {model}?'**
  String chatModelOverrideTitle(String model);

  /// No description provided for @chatModelOverrideBody.
  ///
  /// In en, this message translates to:
  /// **'This conversation holds content classed as {classification}. {model} is set up to receive up to {ceiling} only, and it is run by a third party. If you continue, this chat\'s content is sent to it. Nothing has been sent yet.'**
  String chatModelOverrideBody(
    String classification,
    String model,
    String ceiling,
  );

  /// No description provided for @chatModelOverrideSend.
  ///
  /// In en, this message translates to:
  /// **'Send anyway'**
  String get chatModelOverrideSend;

  /// No description provided for @chatModelRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get chatModelRetry;

  /// No description provided for @chatModelUseAutomatic.
  ///
  /// In en, this message translates to:
  /// **'Use Automatic'**
  String get chatModelUseAutomatic;

  /// No description provided for @chatModelDismiss.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get chatModelDismiss;

  /// No description provided for @chatModelClassPublic.
  ///
  /// In en, this message translates to:
  /// **'public'**
  String get chatModelClassPublic;

  /// No description provided for @chatModelClassInternal.
  ///
  /// In en, this message translates to:
  /// **'internal'**
  String get chatModelClassInternal;

  /// No description provided for @chatModelClassSensitive.
  ///
  /// In en, this message translates to:
  /// **'sensitive (your documents, memory or tool results)'**
  String get chatModelClassSensitive;

  /// No description provided for @chatModelTagDefault.
  ///
  /// In en, this message translates to:
  /// **'Default'**
  String get chatModelTagDefault;

  /// No description provided for @chatModelTagFast.
  ///
  /// In en, this message translates to:
  /// **'Fast'**
  String get chatModelTagFast;

  /// No description provided for @chatModelTagBalanced.
  ///
  /// In en, this message translates to:
  /// **'Balanced'**
  String get chatModelTagBalanced;

  /// No description provided for @chatModelTagStrong.
  ///
  /// In en, this message translates to:
  /// **'Strong'**
  String get chatModelTagStrong;

  /// No description provided for @chatModelByOn.
  ///
  /// In en, this message translates to:
  /// **'{maker}, on {host}'**
  String chatModelByOn(String maker, String host);

  /// No description provided for @chatModelBy.
  ///
  /// In en, this message translates to:
  /// **'{maker}'**
  String chatModelBy(String maker);

  /// No description provided for @chatModelOn.
  ///
  /// In en, this message translates to:
  /// **'On {host}'**
  String chatModelOn(String host);

  /// No description provided for @chatModelUseAllRound.
  ///
  /// In en, this message translates to:
  /// **'Good all-rounder'**
  String get chatModelUseAllRound;

  /// No description provided for @chatModelUseShortQuestions.
  ///
  /// In en, this message translates to:
  /// **'Short questions'**
  String get chatModelUseShortQuestions;

  /// No description provided for @chatModelUseQuickWriting.
  ///
  /// In en, this message translates to:
  /// **'Quick, clear writing'**
  String get chatModelUseQuickWriting;

  /// No description provided for @chatModelUseCarefulWriting.
  ///
  /// In en, this message translates to:
  /// **'Careful, detailed writing'**
  String get chatModelUseCarefulWriting;

  /// No description provided for @chatModelUseReasoning.
  ///
  /// In en, this message translates to:
  /// **'Reasoning and maths'**
  String get chatModelUseReasoning;

  /// No description provided for @chatModelUseLanguages.
  ///
  /// In en, this message translates to:
  /// **'Many languages'**
  String get chatModelUseLanguages;

  /// No description provided for @chatModelUseCoding.
  ///
  /// In en, this message translates to:
  /// **'Coding'**
  String get chatModelUseCoding;

  /// No description provided for @chatModelReadsDocuments.
  ///
  /// In en, this message translates to:
  /// **'Can use your documents'**
  String get chatModelReadsDocuments;

  /// No description provided for @chatModelNoDocuments.
  ///
  /// In en, this message translates to:
  /// **'Doesn\'t see your documents'**
  String get chatModelNoDocuments;

  /// No description provided for @chatModelAtLimit.
  ///
  /// In en, this message translates to:
  /// **'At its limit, back at {time}'**
  String chatModelAtLimit(String time);

  /// No description provided for @chatModelUseForNewChats.
  ///
  /// In en, this message translates to:
  /// **'Use for new chats too'**
  String get chatModelUseForNewChats;

  /// No description provided for @chatModelHowAutomaticChooses.
  ///
  /// In en, this message translates to:
  /// **'How Automatic chooses'**
  String get chatModelHowAutomaticChooses;

  /// No description provided for @chatModelNoneForCoding.
  ///
  /// In en, this message translates to:
  /// **'No model can be chosen for coding here. Automatic still works.'**
  String get chatModelNoneForCoding;

  /// No description provided for @chatModelLimitTitle.
  ///
  /// In en, this message translates to:
  /// **'{model} is at its limit'**
  String chatModelLimitTitle(String model);

  /// No description provided for @chatModelLimitBody.
  ///
  /// In en, this message translates to:
  /// **'It\'s back at {time}. Your message is saved, and no other model has seen it.'**
  String chatModelLimitBody(String time);

  /// No description provided for @chatModelDownTitle.
  ///
  /// In en, this message translates to:
  /// **'{model} isn\'t answering'**
  String chatModelDownTitle(String model);

  /// No description provided for @chatModelSavedBody.
  ///
  /// In en, this message translates to:
  /// **'Your message is saved, and no other model has seen it.'**
  String get chatModelSavedBody;

  /// No description provided for @chatModelPrivateTitle.
  ///
  /// In en, this message translates to:
  /// **'This chat uses your documents or memories'**
  String get chatModelPrivateTitle;

  /// No description provided for @chatModelPrivateBody.
  ///
  /// In en, this message translates to:
  /// **'{model} isn\'t allowed to read them. You can ask it in a new chat, or stay here with Automatic.'**
  String chatModelPrivateBody(String model);

  /// No description provided for @chatModelPrivateBodyHere.
  ///
  /// In en, this message translates to:
  /// **'{model} isn\'t allowed to read them. Automatic can answer here.'**
  String chatModelPrivateBodyHere(String model);

  /// No description provided for @chatModelGoneTitle.
  ///
  /// In en, this message translates to:
  /// **'{model} is no longer offered'**
  String chatModelGoneTitle(String model);

  /// No description provided for @chatModelGoneBody.
  ///
  /// In en, this message translates to:
  /// **'This chat is back on Automatic. Your message is saved.'**
  String get chatModelGoneBody;

  /// No description provided for @chatModelCantTitle.
  ///
  /// In en, this message translates to:
  /// **'{model} can\'t answer this message'**
  String chatModelCantTitle(String model);

  /// No description provided for @chatModelCantPictures.
  ///
  /// In en, this message translates to:
  /// **'It can\'t look at pictures. Your message is saved.'**
  String get chatModelCantPictures;

  /// No description provided for @chatModelCantLength.
  ///
  /// In en, this message translates to:
  /// **'The chat is too long for it. Your message is saved.'**
  String get chatModelCantLength;

  /// No description provided for @chatModelCantWork.
  ///
  /// In en, this message translates to:
  /// **'It can\'t be used for this kind of work. Your message is saved.'**
  String get chatModelCantWork;

  /// No description provided for @chatModelNewChat.
  ///
  /// In en, this message translates to:
  /// **'New chat with {model}'**
  String chatModelNewChat(String model);

  /// No description provided for @chatModelSendAutomatic.
  ///
  /// In en, this message translates to:
  /// **'Send with Automatic'**
  String get chatModelSendAutomatic;

  /// No description provided for @chatModelPickAnother.
  ///
  /// In en, this message translates to:
  /// **'Pick another model'**
  String get chatModelPickAnother;

  /// No description provided for @chatTurnPickedWithoutPrivate.
  ///
  /// In en, this message translates to:
  /// **'{model} answered without your files, memories or personal tools, because it isn\'t allowed to see them.'**
  String chatTurnPickedWithoutPrivate(String model);

  /// No description provided for @chatTurnAskAutomatic.
  ///
  /// In en, this message translates to:
  /// **'Ask Automatic instead'**
  String get chatTurnAskAutomatic;

  /// Chat, screen reader only: the block that stands for a formula whose end has not arrived yet
  ///
  /// In en, this message translates to:
  /// **'A formula is being written'**
  String get chatFormulaWaiting;

  /// Settings > Remote Control: opens the pairing key dialog
  ///
  /// In en, this message translates to:
  /// **'Pair a phone'**
  String get ideRemotePairTile;

  /// Remote Control dialog: how to pair
  ///
  /// In en, this message translates to:
  /// **'Control this computer from your phone. On the phone open Code, tap the computer line at the top, then Get a pairing code. Type the code here within 10 minutes; it looks like XXXX-XXXX-XXXX.'**
  String get ideRemoteIntro;

  /// Settings > Remote Control: switch, off by default
  ///
  /// In en, this message translates to:
  /// **'Allow terminal commands from phone'**
  String get ideRemoteTerminalTitle;

  /// Settings > Remote Control: what the terminal switch does
  ///
  /// In en, this message translates to:
  /// **'Off by default. When on, a command a paired phone asks for can run in this computer\'s terminal once you approve it. File edits are separate, and every command is still approved first, on the phone or here.'**
  String get ideRemoteTerminalExplanation;

  /// Confirmation before turning the terminal switch on
  ///
  /// In en, this message translates to:
  /// **'Allow terminal commands from your phone?'**
  String get ideRemoteTerminalConfirmTitle;

  /// Confirmation before turning the terminal switch on
  ///
  /// In en, this message translates to:
  /// **'A paired phone will be able to ask the Engineer to run commands in this computer\'s granted folders. Each command still waits for your approval, on the phone or here. You can turn this off here at any time.'**
  String get ideRemoteTerminalConfirmBody;

  /// Snackbar when the daemon refused or could not be reached
  ///
  /// In en, this message translates to:
  /// **'Could not change the terminal setting: {error}'**
  String ideRemoteTerminalFailed(String error);

  /// Settings > Remote Control: switch, off by default
  ///
  /// In en, this message translates to:
  /// **'Require approval for each action'**
  String get ideRemoteApprovalEachTitle;

  /// Settings > Remote Control: what the approval switch does
  ///
  /// In en, this message translates to:
  /// **'Off by default. In a folder you have not trusted, every command or file change from a paired phone always waits for your approval here too. When this is on, the same applies in trusted folders, on top of the first approval on the phone or here. Denying it sends the phone a refusal.'**
  String get ideRemoteApprovalEachExplanation;

  /// Remote Control dialog: key field label
  ///
  /// In en, this message translates to:
  /// **'Pairing key'**
  String get ideRemoteKeyLabel;

  /// Remote Control dialog: key field hint
  ///
  /// In en, this message translates to:
  /// **'XXXX-XXXX-XXXX'**
  String get ideRemoteKeyHint;

  /// Remote Control dialog: button
  ///
  /// In en, this message translates to:
  /// **'Pair phone'**
  String get ideRemotePair;

  /// Remote Control dialog: success message
  ///
  /// In en, this message translates to:
  /// **'Phone paired.'**
  String get ideRemotePaired;

  /// Remote Control dialog: empty list
  ///
  /// In en, this message translates to:
  /// **'No phone is paired.'**
  String get ideRemoteNoPhones;

  /// Remote Control dialog: list heading
  ///
  /// In en, this message translates to:
  /// **'Paired phones'**
  String get ideRemotePhonesTitle;

  /// Remote Control dialog: a paired phone that sent no name
  ///
  /// In en, this message translates to:
  /// **'Phone'**
  String get ideRemoteUnnamedPhone;

  /// Remote Control dialog: remove a paired phone
  ///
  /// In en, this message translates to:
  /// **'Unlink'**
  String get ideRemoteUnlink;

  /// Remote Control dialog: 400 from the server
  ///
  /// In en, this message translates to:
  /// **'That key is wrong, expired or already used. Ask the phone for a new one.'**
  String get ideRemoteKeyInvalid;

  /// Remote Control dialog: 429 from the server
  ///
  /// In en, this message translates to:
  /// **'Too many wrong keys. Try again in a few minutes.'**
  String get ideRemoteTooMany;

  /// Remote Control dialog: network error
  ///
  /// In en, this message translates to:
  /// **'Could not reach AURA. Check your connection and try again.'**
  String get ideRemoteFailed;

  /// Remote Control dialog: what pairing does not grant
  ///
  /// In en, this message translates to:
  /// **'Every command or file change started from the phone waits for your approval first, on the phone or here at the computer. This computer\'s own \"allow control from other devices\" switch still applies.'**
  String get ideRemoteApprovalNote;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get engineerNotifTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Alerts reach your phone when it is locked. They say what happened, never what the session was doing.'**
  String get engineerNotifIntro;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Needs approval'**
  String get engineerNotifNeedsApproval;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'A session is waiting for your yes, or a build\'s plan is ready to review.'**
  String get engineerNotifNeedsApprovalHelp;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Session finished'**
  String get engineerNotifFinished;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'A session or a build finished.'**
  String get engineerNotifFinishedHelp;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Errors and failed tests'**
  String get engineerNotifFailed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'A session failed, or its last command or test failed.'**
  String get engineerNotifFailedHelp;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Quiet hours'**
  String get engineerQuietTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No alerts at all in this window. They still appear in the app.'**
  String get engineerQuietHelp;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'From'**
  String get engineerQuietFrom;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'To'**
  String get engineerQuietTo;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Time zone: {zone}'**
  String engineerQuietZone(String zone);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Alerts are off in your phone\'s settings. Turn them on there to get them while your phone is locked.'**
  String get engineerNotifDenied;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This device cannot receive alerts yet. They appear in the app.'**
  String get engineerNotifUnsupported;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Could not save your settings. Try again.'**
  String get engineerNotifSaveFailed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Remote Control'**
  String get engineerRcTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Connected desktops'**
  String get engineerRcDesktops;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No desktop is paired'**
  String get engineerRcNone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Open AURA AI IDE on your computer and sign in with this account. It shows up here once it is paired.'**
  String get engineerRcNoneMessage;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Online'**
  String get engineerRcOnline;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Offline'**
  String get engineerRcOffline;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Last seen {when}'**
  String engineerRcLastSeen(String when);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Not seen yet'**
  String get engineerRcNeverSeen;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Remote Control is on'**
  String get engineerRcRemoteOn;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Remote Control is off at the computer'**
  String get engineerRcRemoteOff;

  /// Phone Engineer tab: the daemon holds a connection but did not answer the server's status call (GET /host/status reachable=false)
  ///
  /// In en, this message translates to:
  /// **'A computer is connected but is not answering right now.'**
  String get engineerRcSilent;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Disconnect'**
  String get engineerRcDisconnect;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Disconnect {name}?'**
  String engineerRcDisconnectTitle(String name);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'The computer has to be paired again before the Engineer can use it.'**
  String get engineerRcDisconnectBody;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Disconnected'**
  String get engineerRcDisconnected;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This server cannot list your computers yet.'**
  String get engineerRcOldServer;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Unnamed computer'**
  String get engineerRcUnnamed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Changes'**
  String get engineerChangesTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Copy'**
  String get engineerChangesCopy;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Too large to show in full. The end is cut.'**
  String get engineerChangesCut;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This file is not shown.'**
  String get engineerChangesSecret;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Built from what the Engineer was asked to change, not from the file on your computer.'**
  String get engineerChangesBasis;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No change was recorded.'**
  String get engineerChangesNone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'+{added} −{removed}'**
  String engineerChangeCounts(int added, int removed);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'+{added}'**
  String engineerChangeCountsUnknown(int added);

  /// Remote Control: a linked phone whose link went idle
  ///
  /// In en, this message translates to:
  /// **'Idle: waiting for the phone to reconnect'**
  String get ideRemoteIdle;

  /// Remote Control: idle timeout choice
  ///
  /// In en, this message translates to:
  /// **'Never disconnect'**
  String get ideRemoteIdleNever;

  /// Remote Control: idle timeout choice
  ///
  /// In en, this message translates to:
  /// **'After {minutes} min idle'**
  String ideRemoteIdleMinutes(int minutes);

  /// Remote Control: what idle disconnect means
  ///
  /// In en, this message translates to:
  /// **'A phone that stays silent past the timeout is disconnected here. It reconnects from the phone, with no new key.'**
  String get ideRemoteIdleNote;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Pair a desktop'**
  String get engineerRcPair;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'At your computer, open AURA AI IDE, go to Settings, then Remote Control, and type this key.'**
  String get engineerRcKeyHelp;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Works once, for 10 minutes.'**
  String get engineerRcKeyExpires;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'{name} is connected'**
  String engineerRcKeyLinked(String name);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'The key expired. Make a new one.'**
  String get engineerRcKeyExpired;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Could not make a key. Try again.'**
  String get engineerRcKeyFailed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'New key'**
  String get engineerRcKeyNew;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Disconnected after inactivity'**
  String get engineerRcIdle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Passed'**
  String get engineerBlockPassed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Failed, exit code {code}'**
  String engineerBlockExitCode(int code);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Output cut: too long to show in full.'**
  String get engineerBlockCut;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Tests passed'**
  String get engineerBlockTestsPassed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Tests failed'**
  String get engineerBlockTestsFailed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Reconnect'**
  String get engineerRcReconnect;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Projects'**
  String get engineerProjectsTitle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No projects yet'**
  String get engineerProjectsNone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Projects appear here once AURA AI IDE on a linked computer publishes them.'**
  String get engineerProjectsNoneMessage;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This server cannot list projects yet.'**
  String get engineerProjectsOldServer;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'{count} files'**
  String engineerProjectFiles(int count);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'{count} sessions'**
  String engineerProjectSessions(int count);

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Computer offline'**
  String get engineerProjectOffline;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'No sessions in this project'**
  String get engineerProjectNoSessions;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'IDE session'**
  String get engineerRemoteSession;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get engineerRemoteStatusRunning;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Waiting for approval'**
  String get engineerRemoteStatusWaiting;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get engineerRemoteStatusDone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get engineerRemoteStatusFailed;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Message this session…'**
  String get engineerRemoteMessageHint;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get engineerRemoteStop;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This computer was disconnected after inactivity. Reconnect, then send again.'**
  String get engineerRemoteIdle;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'That computer is offline. Nothing was sent.'**
  String get engineerRemoteOffline;

  /// Phone Engineer tab: the computer's own Remote Control switch is off, so the phone's message was refused
  ///
  /// In en, this message translates to:
  /// **'Remote control is off on that computer. Nothing was sent. Turn on \"Allow control from my phone and the web\" on the computer.'**
  String get engineerRemoteControlOff;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'This session is no longer available.'**
  String get engineerRemoteGone;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Lost the connection to this session.'**
  String get engineerRemoteLost;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get engineerRemoteRetry;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Nothing has happened in this session yet.'**
  String get engineerRemoteNoEvents;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'Sent to the computer'**
  String get engineerRemoteSent;

  /// Phone Engineer tab
  ///
  /// In en, this message translates to:
  /// **'The IDE did not report this file.'**
  String get engineerRemoteDiffNone;

  /// Request error when the failure happened on this device, not the network (token, encoding)
  ///
  /// In en, this message translates to:
  /// **'Something went wrong on this device. Try again.'**
  String get coreApiErrorClientFailure;

  /// Web banner when local storage is in-memory or unsafe across tabs
  ///
  /// In en, this message translates to:
  /// **'Your browser is not saving data on this device; changes sync only while this tab stays open.'**
  String get webStorageNotDurableBanner;

  /// Web banner when opening the local database failed
  ///
  /// In en, this message translates to:
  /// **'This browser could not open local storage, so nothing is saved on this device. Changes sync only while this tab stays open.'**
  String get webStorageOpenFailedBanner;

  /// Dismiss button on the web storage banner
  ///
  /// In en, this message translates to:
  /// **'Dismiss'**
  String get webStorageBannerDismiss;

  /// Chat: error when the images on one message together exceed the request limit; mb is a number
  ///
  /// In en, this message translates to:
  /// **'{name} was not added: one message can carry at most {mb} MB of images.'**
  String chatImageTotalTooLarge(String name, String mb);

  /// Sign-in failure on the web: the browser blocked the provider's pop-up window
  ///
  /// In en, this message translates to:
  /// **'Your browser blocked the sign-in window. Allow pop-ups for this site, then try again.'**
  String get identityPopupBlocked;

  /// Sign-in failure: the provider is not configured for this app or this site's domain
  ///
  /// In en, this message translates to:
  /// **'This sign-in method isn\'t set up for AURA yet. Choose another way to sign in.'**
  String get identityNotConfigured;

  /// GitHub connect: shown with the authorization link when the browser would not open it
  ///
  /// In en, this message translates to:
  /// **'Your browser didn\'t open GitHub. Open this link to continue, or copy it into a new tab.'**
  String get engineeringGithubLinkHint;

  /// GitHub connect: button that opens the authorization link
  ///
  /// In en, this message translates to:
  /// **'Open GitHub'**
  String get engineeringGithubOpenLink;

  /// GitHub connect: button that copies the authorization link
  ///
  /// In en, this message translates to:
  /// **'Copy link'**
  String get engineeringGithubCopyLink;

  /// GitHub connect: snackbar after copying the authorization link
  ///
  /// In en, this message translates to:
  /// **'Link copied. Paste it into a browser tab to continue.'**
  String get engineeringGithubLinkCopied;

  /// Two-step setup on the web: there is no button that opens an authenticator app
  ///
  /// In en, this message translates to:
  /// **'In your authenticator app, choose to add an account with a setup key, enter this key, then type the 6-digit code it shows.'**
  String get twoStepEnterKeyWeb;

  /// Desktop sign-in confirmation: where the sign-in will be sent
  ///
  /// In en, this message translates to:
  /// **'Sign in to the AURA desktop app on this computer (port {port}).'**
  String desktopSignInConfirmTarget(int port);

  /// Desktop sign-in confirmation: warning
  ///
  /// In en, this message translates to:
  /// **'Continue only if you just started this from the AURA desktop app. If someone sent you this link, close this tab.'**
  String get desktopSignInConfirmHint;

  /// Desktop sign-in confirmation: button
  ///
  /// In en, this message translates to:
  /// **'Continue'**
  String get desktopSignInContinue;

  /// Desktop sign-in confirmation: warning when the browser already holds a session
  ///
  /// In en, this message translates to:
  /// **'You\'re already signed in to AURA in this browser. Continuing replaces that sign-in in your other open AURA tabs, and this browser is signed out afterwards.'**
  String get desktopSignInReplacesSession;

  /// Desktop sign-in: button that hands the one-time code to the desktop app again
  ///
  /// In en, this message translates to:
  /// **'Open the AURA desktop app'**
  String get desktopSignInOpenApp;

  /// Desktop sign-in: sign-out failed after the hand-off
  ///
  /// In en, this message translates to:
  /// **'This browser could not be signed out. Open AURA\'s Settings and sign out here, especially on a shared computer.'**
  String get desktopSignInSignOutFailed;

  /// Chat markdown: placeholder for a remote image that is only fetched after a tap
  ///
  /// In en, this message translates to:
  /// **'Image from {host} - tap to load'**
  String markdownImageTapToLoad(String host);

  /// Chat markdown: remote image failed to load
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load this image'**
  String get markdownImageLoadFailed;

  /// GitHub connect: status when the stored connection no longer works
  ///
  /// In en, this message translates to:
  /// **'GitHub is linked, but AURA can\'t use it'**
  String get engineeringGithubNeedsReconnect;

  /// GitHub connect: button that connects again when the stored connection no longer works
  ///
  /// In en, this message translates to:
  /// **'Reconnect GitHub'**
  String get engineeringGithubReconnect;

  /// GitHub connect: why the connection is unusable - token expired or revoked
  ///
  /// In en, this message translates to:
  /// **'GitHub no longer accepts the saved sign-in (it expired or was revoked). Reconnect to give the Engineer its GitHub tools back.'**
  String get engineeringGithubReasonExpired;

  /// GitHub connect: why the connection is unusable - any other reason
  ///
  /// In en, this message translates to:
  /// **'The Engineer can\'t use this GitHub connection right now. Reconnecting usually fixes it.'**
  String get engineeringGithubReasonGeneric;

  /// GitHub connect: disconnect confirmation title
  ///
  /// In en, this message translates to:
  /// **'Disconnect GitHub?'**
  String get engineeringGithubDisconnectTitle;

  /// GitHub connect: disconnect confirmation text
  ///
  /// In en, this message translates to:
  /// **'The Engineer\'s GitHub tools (repositories, branches, pull requests) stop working until you connect again.'**
  String get engineeringGithubDisconnectBody;

  /// GitHub connect: shown after the five-minute wait ran out
  ///
  /// In en, this message translates to:
  /// **'This didn\'t finish. If you approved AURA on GitHub, check again; otherwise try again.'**
  String get engineeringGithubTimedOut;

  /// GitHub connect: start the connection again after the wait ran out
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get engineeringGithubTryAgain;

  /// GitHub connect: shown after several failed status checks in a row
  ///
  /// In en, this message translates to:
  /// **'We couldn\'t check GitHub just now. Check your connection, then check again.'**
  String get engineeringGithubChecksFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'This server doesn\'t offer cloud sessions yet'**
  String get engineerCloudNotOnServer;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'The Engineer isn\'t part of your plan — it comes with Pro and Team'**
  String get engineerCloudReasonNotEntitled;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions are switched off on this server right now'**
  String get engineerCloudReasonUnavailable;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Connect your GitHub account to use cloud sessions'**
  String get engineerCloudReasonGithub;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Read and accept the cloud notice to use cloud sessions'**
  String get engineerCloudReasonConsent;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'This month\'s cloud sandbox hours are used up'**
  String get engineerCloudReasonHours;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions are at capacity — try again shortly'**
  String get engineerCloudReasonCapacity;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions aren\'t available right now'**
  String get engineerCloudReasonOther;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Connect GitHub'**
  String get engineerCloudConnectGithub;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Check again'**
  String get engineerCloudCheckAgain;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Repository'**
  String get engineerCloudRepoLabel;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'GitHub isn\'t connected yet.'**
  String get engineerCloudRepoNotConnected;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'No repositories to show. Install the GitHub App on your repositories, then check again.'**
  String get engineerCloudRepoEmpty;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load your repositories'**
  String get engineerCloudRepoLoadFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start the cloud session'**
  String get engineerCloudCreateFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'You already have a cloud session for {repo}. Opened it — your message is in the box.'**
  String engineerCloudExistingSession(String repo);

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions notice'**
  String get engineerCloudConsentTitle;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'The wording of this notice hasn\'t been approved yet, so cloud sessions can\'t be turned on.'**
  String get engineerCloudConsentPending;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'The server requires a newer notice than this app carries. Update the app to read it.'**
  String get engineerCloudConsentUpdate;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'I agree'**
  String get engineerCloudConsentAgree;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get engineerCloudConsentNotNow;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t record your answer. Try again.'**
  String get engineerCloudConsentFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get engineerCloudStatusRunning;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Needs your approval'**
  String get engineerCloudStatusWaitingApproval;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Finished'**
  String get engineerCloudStatusDone;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get engineerCloudStatusFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Stopped'**
  String get engineerCloudStatusStopped;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Expired'**
  String get engineerCloudStatusExpired;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Message this session…'**
  String get engineerCloudMessageHint;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get engineerCloudSend;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get engineerCloudStop;

  /// Cloud sessions: Stop was pressed and the server did not confirm it
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t stop the turn. It may still be running — check again.'**
  String get engineerCloudStopFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'A turn is already running. Your message is kept — send it when the turn ends.'**
  String get engineerCloudBusy;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'This server can\'t run turns in the background yet, so this session can\'t take a message.'**
  String get engineerCloudServerRunOff;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load this session'**
  String get engineerCloudLoadFailed;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Lost touch with the server. The turn keeps running there — check again.'**
  String get engineerCloudFollowLost;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Part of this turn\'s earlier output is no longer available.'**
  String get engineerCloudGap;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'Archive session'**
  String get engineerCloudArchive;

  /// Cloud sessions (ADR-072, WP-09)
  ///
  /// In en, this message translates to:
  /// **'This cloud session no longer exists.'**
  String get engineerCloudSessionNotFound;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Expires {when}'**
  String engineerApprovalExpires(String when);

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This approval has expired. Nothing was run.'**
  String get engineerApprovalExpired;

  /// Shown when a Deny did not reach the server (audit 2026-12-08, ENG-C05)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t tell the server you said no. Until it expires, this action can still be approved from your other devices.'**
  String get engineerRejectNotDelivered;

  /// Phone Engineer tab approval card: where the approved calls run (audit 2026-12-08)
  ///
  /// In en, this message translates to:
  /// **'Runs on your computer, in {folder}'**
  String engineerApprovalRunsOnComputer(String folder);

  /// Phone Engineer tab approval card: the approved calls run server-side (audit 2026-12-08)
  ///
  /// In en, this message translates to:
  /// **'Runs on AURA\'s server, not on your computer'**
  String get engineerApprovalRunsOnServer;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Can\'t approve now: your computer isn\'t connected. Approving would use up this approval before it could run.'**
  String get engineerApproveBlockedOffline;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Can\'t approve now: control from the phone is off on your computer. Turn it on in AURA on the computer first.'**
  String get engineerApproveBlockedRemoteOff;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This command can\'t be approved from the phone: your computer takes no terminal commands from it. Turn on control from the phone in AURA on the computer, then ask again.'**
  String get engineerApproveBlockedTerminal;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This session is on a computer this phone isn\'t paired with. You can read it here, but not control it.'**
  String get engineerNoticeNotPaired;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Pair to control'**
  String get engineerNoticePair;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Waiting for a yes at your computer. Approve it there; this phone can\'t answer it.'**
  String get engineerNoticeWaitingAtComputer;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This approval expired and nothing ran. Ask again to get a new one.'**
  String get engineerNoticeApprovalExpired;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Ask again'**
  String get engineerNoticeAskAgain;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This computer was disconnected after inactivity. Reconnect to keep working with it.'**
  String get engineerNoticeRemoteEnded;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Sessions'**
  String get engineerTabSessions;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Projects'**
  String get engineerTabProjects;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'{online} of {total} computers online'**
  String engineerComputersOnline(int online, int total);

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Your computer'**
  String get engineerComputerUnnamed;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'No computer paired'**
  String get engineerComputerNonePaired;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Pair a computer'**
  String get engineerComputerPairOffer;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Cloud'**
  String get engineerBadgeCloud;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'IDE'**
  String get engineerBadgeIde;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Changes'**
  String get engineerFileTabChanges;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Full file'**
  String get engineerFileTabFull;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'The full file isn\'t kept for work that ran on your computer. Open it there to see all of it.'**
  String get engineerFileFullLocal;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This session\'s workspace is asleep, so the file can\'t be read now. It wakes the next time the session runs.'**
  String get engineerFileFullAsleep;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'The full file wasn\'t reported for this change.'**
  String get engineerFileFullNone;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This file is binary, so its contents aren\'t shown.'**
  String get engineerFileWithheldBinary;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This is a symbolic link, so its contents aren\'t shown.'**
  String get engineerFileWithheldSymlink;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This file is too large to show here.'**
  String get engineerFileWithheldTooLarge;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'The session deleted this file.'**
  String get engineerFileWithheldDeleted;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Only the start of the file is shown.'**
  String get engineerFileFullCut;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Ask Aura about this change…'**
  String get engineerFileAsk;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'About the change to {path}: '**
  String engineerFileAskMessage(String path);

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Undo this change'**
  String get engineerFileUndoAction;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Undo this change?'**
  String get engineerFileUndoConfirmTitle;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'{path} goes back to how it was before this session changed it.'**
  String engineerFileUndoConfirmBody(String path);

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Undo'**
  String get engineerFileUndoConfirm;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Change undone.'**
  String get engineerFileUndone;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This change was already pushed, so it can\'t be undone here.'**
  String get engineerFileUndoPushed;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This file isn\'t changed any more, so there is nothing to undo.'**
  String get engineerFileUndoNotChanged;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This session has no workspace to undo in.'**
  String get engineerFileUndoNoWorkspace;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Under your review settings, undoing needs a confirmation that can\'t be given here.'**
  String get engineerFileUndoNeedsConfirmation;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t undo. Nothing was changed.'**
  String get engineerFileUndoFailed;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Changed files'**
  String get engineerChangedFilesTitle;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'This session hasn\'t changed any files.'**
  String get engineerChangedFilesNone;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'The workspace is asleep, so its files can\'t be listed now.'**
  String get engineerChangedFilesAsleep;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Not committed'**
  String get engineerFileStateUncommitted;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Committed'**
  String get engineerFileStateCommitted;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Pushed'**
  String get engineerFileStatePushed;

  /// Phone Engineer tab (WP-06)
  ///
  /// In en, this message translates to:
  /// **'Open file'**
  String get engineerFileOpen;

  /// IDE chat panel header (WP-05)
  ///
  /// In en, this message translates to:
  /// **'Chat'**
  String get chatPanelTitle;

  /// IDE chat panel: start a new chat
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get chatPanelNew;

  /// IDE chat panel: open the history list
  ///
  /// In en, this message translates to:
  /// **'Chat history'**
  String get chatPanelHistory;

  /// IDE chat history search field
  ///
  /// In en, this message translates to:
  /// **'Search chats'**
  String get chatHistorySearchHint;

  /// IDE chat history group
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get chatHistoryToday;

  /// IDE chat history group
  ///
  /// In en, this message translates to:
  /// **'Yesterday'**
  String get chatHistoryYesterday;

  /// IDE chat history group
  ///
  /// In en, this message translates to:
  /// **'Earlier'**
  String get chatHistoryEarlier;

  /// IDE chat history empty
  ///
  /// In en, this message translates to:
  /// **'No chats yet'**
  String get chatHistoryEmpty;

  /// IDE chat history search with no hit
  ///
  /// In en, this message translates to:
  /// **'No chat matches your search'**
  String get chatHistoryNoMatch;

  /// IDE chat history row without a title
  ///
  /// In en, this message translates to:
  /// **'Untitled chat'**
  String get chatHistoryUntitled;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'Explain'**
  String get chatActionExplain;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'Fix'**
  String get chatActionFix;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'Write tests'**
  String get chatActionTests;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'Write docs'**
  String get chatActionDocs;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get chatActionNew;

  /// IDE chat / action
  ///
  /// In en, this message translates to:
  /// **'Clear the message'**
  String get chatActionClear;

  /// IDE chat @ mention (not built yet)
  ///
  /// In en, this message translates to:
  /// **'File'**
  String get chatMentionFile;

  /// IDE chat @ mention (not built yet)
  ///
  /// In en, this message translates to:
  /// **'Folder'**
  String get chatMentionFolder;

  /// IDE chat @ mention (not built yet)
  ///
  /// In en, this message translates to:
  /// **'Terminal output'**
  String get chatMentionTerminal;

  /// IDE chat @ mention
  ///
  /// In en, this message translates to:
  /// **'Git changes'**
  String get chatMentionChanges;

  /// IDE chat @ mention
  ///
  /// In en, this message translates to:
  /// **'Problems'**
  String get chatMentionProblems;

  /// IDE chat suggestions list label
  ///
  /// In en, this message translates to:
  /// **'Suggestions'**
  String get chatSuggestionsLabel;

  /// Desktop IDE: why a Run menu entry is unavailable
  ///
  /// In en, this message translates to:
  /// **'No debug session is running'**
  String get ideCmdDebugNoSession;

  /// Desktop IDE: why a Run menu step entry is unavailable
  ///
  /// In en, this message translates to:
  /// **'The program is not paused at a breakpoint'**
  String get ideCmdDebugNotPaused;

  /// Desktop IDE: why Start Debugging is unavailable
  ///
  /// In en, this message translates to:
  /// **'A debug session is already running'**
  String get ideCmdDebugAlreadyRunning;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get tabMenuClose;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Close Others'**
  String get tabMenuCloseOthers;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Close to the Right'**
  String get tabMenuCloseRight;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Close Saved'**
  String get tabMenuCloseSaved;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Close All'**
  String get tabMenuCloseAll;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Pin'**
  String get tabMenuPin;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Unpin'**
  String get tabMenuUnpin;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Copy Path'**
  String get tabMenuCopyPath;

  /// Editor tab context menu
  ///
  /// In en, this message translates to:
  /// **'Copy Relative Path'**
  String get tabMenuCopyRelativePath;

  /// Editor tab context menu (not built yet)
  ///
  /// In en, this message translates to:
  /// **'Reveal in Explorer'**
  String get tabMenuRevealInExplorer;

  /// Editor tab context menu (not built yet)
  ///
  /// In en, this message translates to:
  /// **'Split Right'**
  String get tabMenuSplitRight;

  /// Screen reader label of an editor tab with unsaved changes
  ///
  /// In en, this message translates to:
  /// **'{title}, unsaved changes'**
  String tabSemanticsUnsaved(String title);

  /// Screen reader label of a pinned editor tab
  ///
  /// In en, this message translates to:
  /// **'{title}, pinned'**
  String tabSemanticsPinned(String title);

  /// Tooltip and label of an editor tab's close button
  ///
  /// In en, this message translates to:
  /// **'Close {title}'**
  String tabCloseTooltip(String title);

  /// Desktop IDE command
  ///
  /// In en, this message translates to:
  /// **'Next Tab'**
  String get ideCmdNextTab;

  /// Desktop IDE command
  ///
  /// In en, this message translates to:
  /// **'Previous Tab'**
  String get ideCmdPreviousTab;

  /// Screen reader label of a panel divider; arrow keys resize it
  ///
  /// In en, this message translates to:
  /// **'Resize panel'**
  String get panelResizeLabel;

  /// Screen reader label of a commit's node in the Git graph
  ///
  /// In en, this message translates to:
  /// **'Branch line {lane} of {lanes}'**
  String gitGraphLane(int lane, int lanes);

  /// Screen reader label of a merge commit's node in the Git graph
  ///
  /// In en, this message translates to:
  /// **'Branch line {lane} of {lanes}, merge commit'**
  String gitGraphLaneMerge(int lane, int lanes);

  /// Composer options menu entry that opens the plan sheet
  ///
  /// In en, this message translates to:
  /// **'Plan and definition of done'**
  String get chatPlanMenuItem;

  /// Title of the plan sheet
  ///
  /// In en, this message translates to:
  /// **'How this chat plans'**
  String get chatPlanSheetTitle;

  /// Intro under the plan sheet title
  ///
  /// In en, this message translates to:
  /// **'Applies to this chat only, on this device. It only matters when the assistant has tools to use.'**
  String get chatPlanSheetIntro;

  /// Note in the plan sheet when the Tools option is off
  ///
  /// In en, this message translates to:
  /// **'Tools are off for this chat, so nothing will be planned.'**
  String get chatPlanToolsOff;

  /// Plan mode option: nothing is sent, the server decides
  ///
  /// In en, this message translates to:
  /// **'Automatic'**
  String get chatPlanModeAutomatic;

  /// Description of the Automatic plan mode
  ///
  /// In en, this message translates to:
  /// **'AURA decides for each message (the default).'**
  String get chatPlanModeAutomaticDesc;

  /// Plan mode option: answer without planning
  ///
  /// In en, this message translates to:
  /// **'Fast'**
  String get chatPlanModeFast;

  /// Description of the Fast plan mode
  ///
  /// In en, this message translates to:
  /// **'Answers directly without planning. A request that asks for an action is still planned.'**
  String get chatPlanModeFastDesc;

  /// Plan mode option: plan, then run
  ///
  /// In en, this message translates to:
  /// **'Plan first'**
  String get chatPlanModePlan;

  /// Description of the Plan first mode
  ///
  /// In en, this message translates to:
  /// **'Plans the steps, then runs them.'**
  String get chatPlanModePlanDesc;

  /// Plan mode option: plan, then wait for approval
  ///
  /// In en, this message translates to:
  /// **'Review the plan'**
  String get chatPlanModeReview;

  /// Description of the Review the plan mode
  ///
  /// In en, this message translates to:
  /// **'Plans, then stops and shows you the steps. Nothing runs until you approve.'**
  String get chatPlanModeReviewDesc;

  /// Heading of the acceptance criteria section
  ///
  /// In en, this message translates to:
  /// **'Definition of done'**
  String get chatPlanCriteriaTitle;

  /// Explains what the definition of done does and does not promise
  ///
  /// In en, this message translates to:
  /// **'Optional. Say what must be true when this task is finished. It is sent with your next message, then cleared. Afterwards each item is checked against what the tools reported, not against the answer; if no tool runs, items stay unverified.'**
  String get chatPlanCriteriaIntro;

  /// Hint of the definition of done text field
  ///
  /// In en, this message translates to:
  /// **'For example: all tests pass'**
  String get chatPlanCriterionHint;

  /// Button that adds one definition of done item
  ///
  /// In en, this message translates to:
  /// **'Add'**
  String get chatPlanCriterionAdd;

  /// Tooltip of the button that removes one definition of done item
  ///
  /// In en, this message translates to:
  /// **'Remove \"{text}\"'**
  String chatPlanCriterionRemove(String text);

  /// Shown when the definition of done list is full
  ///
  /// In en, this message translates to:
  /// **'You can add up to {max} items.'**
  String chatPlanCriteriaFull(int max);

  /// Note under an answer whose Fast mode was raised to planning
  ///
  /// In en, this message translates to:
  /// **'You chose Fast, but this request asks for an action, so it was planned.'**
  String get chatTurnPlanEscalated;

  /// Note under an answer when a requested plan did not happen
  ///
  /// In en, this message translates to:
  /// **'A plan was requested, but planning was not available, so this was answered directly.'**
  String get chatTurnPlanUnavailable;

  /// Note under an answer with the acceptance check result
  ///
  /// In en, this message translates to:
  /// **'Definition of done: {met} of {total} shown met by the tool results ({unmet} not met, {unverified} unverified).'**
  String chatTurnAcceptance(int met, int total, int unmet, int unverified);

  /// Conversation menu entry that opens the checkpoint sheet
  ///
  /// In en, this message translates to:
  /// **'Checkpoint'**
  String get chatCheckpointMenuItem;

  /// Title of the checkpoint sheet
  ///
  /// In en, this message translates to:
  /// **'Conversation checkpoint'**
  String get chatCheckpointTitle;

  /// Intro of the checkpoint sheet
  ///
  /// In en, this message translates to:
  /// **'A short note of where this conversation stands, kept on the server so you can pick it up later.'**
  String get chatCheckpointIntro;

  /// Checkpoint sheet when none exists
  ///
  /// In en, this message translates to:
  /// **'No checkpoint has been saved for this conversation yet.'**
  String get chatCheckpointNone;

  /// Button that writes a checkpoint
  ///
  /// In en, this message translates to:
  /// **'Save checkpoint now'**
  String get chatCheckpointSave;

  /// Button that writes a new checkpoint over the saved one
  ///
  /// In en, this message translates to:
  /// **'Update checkpoint'**
  String get chatCheckpointUpdate;

  /// Snackbar after a checkpoint was written
  ///
  /// In en, this message translates to:
  /// **'Checkpoint saved.'**
  String get chatCheckpointSaved;

  /// Shown when writing a checkpoint is refused because the conversation is empty on the server
  ///
  /// In en, this message translates to:
  /// **'The server holds nothing for this conversation yet, so there is nothing to write down. Send a message first.'**
  String get chatCheckpointEmptySession;

  /// Checkpoint section heading
  ///
  /// In en, this message translates to:
  /// **'Decisions'**
  String get chatCheckpointDecisions;

  /// Checkpoint section heading
  ///
  /// In en, this message translates to:
  /// **'Completed'**
  String get chatCheckpointCompleted;

  /// Checkpoint section heading
  ///
  /// In en, this message translates to:
  /// **'Blockers'**
  String get chatCheckpointBlockers;

  /// Checkpoint section heading
  ///
  /// In en, this message translates to:
  /// **'Next steps'**
  String get chatCheckpointNextSteps;

  /// Checkpoint section with no items
  ///
  /// In en, this message translates to:
  /// **'Nothing listed.'**
  String get chatCheckpointNothingListed;

  /// Checkpoint provenance: model-written
  ///
  /// In en, this message translates to:
  /// **'Written by the model'**
  String get chatCheckpointSourceModel;

  /// Checkpoint provenance: extractive
  ///
  /// In en, this message translates to:
  /// **'Extracted from the conversation'**
  String get chatCheckpointSourceExtractive;

  /// Checkpoint size and time line
  ///
  /// In en, this message translates to:
  /// **'Covers {count} messages. Saved {when}.'**
  String chatCheckpointMeta(int count, String when);

  /// Conversation menu entry that exports it
  ///
  /// In en, this message translates to:
  /// **'Export conversation'**
  String get chatExportMenuItem;

  /// Title of the export sheet
  ///
  /// In en, this message translates to:
  /// **'Export conversation'**
  String get chatExportTitle;

  /// Says an exported conversation is partial
  ///
  /// In en, this message translates to:
  /// **'This is the server\'s working transcript: a summary of older turns plus the recent ones, kept for 30 days. The full chat lives, encrypted, on your devices.'**
  String get chatExportPartialNote;

  /// Export option
  ///
  /// In en, this message translates to:
  /// **'Save as Markdown (.md)'**
  String get chatExportMarkdown;

  /// Export option
  ///
  /// In en, this message translates to:
  /// **'Save as JSON (.json)'**
  String get chatExportJson;

  /// Snackbar after an exported conversation was saved
  ///
  /// In en, this message translates to:
  /// **'Saved {fileName}.'**
  String chatExportSaved(String fileName);

  /// Shown when the export is refused with 404
  ///
  /// In en, this message translates to:
  /// **'The server holds no transcript of this conversation yet. Send a message first.'**
  String get chatExportNothing;

  /// Shown when the export is rate limited
  ///
  /// In en, this message translates to:
  /// **'Too many exports. Try again in a minute.'**
  String get chatExportTooSoon;

  /// Feedback sheet comment field label
  ///
  /// In en, this message translates to:
  /// **'Optional comment'**
  String get chatFeedbackComment;

  /// Engineer menu entry and title of the page listing work handed to other agents in the background
  ///
  /// In en, this message translates to:
  /// **'Background tasks'**
  String get engineerMenuBackgroundTasks;

  /// Background tasks: explanation above the list
  ///
  /// In en, this message translates to:
  /// **'Work the assistant handed to another agent to finish in the background. Finished tasks stay here for about an hour.'**
  String get bgTasksIntro;

  /// Background tasks: empty list title
  ///
  /// In en, this message translates to:
  /// **'No background tasks'**
  String get bgTasksEmptyTitle;

  /// Background tasks: empty list message
  ///
  /// In en, this message translates to:
  /// **'When the assistant hands work to another agent to do in the background, it shows up here.'**
  String get bgTasksEmptyMessage;

  /// Background tasks: shown when the server does not offer them
  ///
  /// In en, this message translates to:
  /// **'Background tasks are not turned on'**
  String get bgTasksUnavailableTitle;

  /// Background tasks: message when the server does not offer them
  ///
  /// In en, this message translates to:
  /// **'This server does not run background tasks, so there is nothing to show here.'**
  String get bgTasksUnavailableMessage;

  /// Background task status
  ///
  /// In en, this message translates to:
  /// **'Waiting'**
  String get bgTaskStatusQueued;

  /// Background task status
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get bgTaskStatusRunning;

  /// Background task status: a cancel was requested
  ///
  /// In en, this message translates to:
  /// **'Stopping'**
  String get bgTaskStatusStopping;

  /// Background task status
  ///
  /// In en, this message translates to:
  /// **'Finished'**
  String get bgTaskStatusSucceeded;

  /// Background task status
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get bgTaskStatusFailed;

  /// Background task status
  ///
  /// In en, this message translates to:
  /// **'Cancelled'**
  String get bgTaskStatusCancelled;

  /// Background task status: the server restarted or lost the worker
  ///
  /// In en, this message translates to:
  /// **'Interrupted'**
  String get bgTaskStatusInterrupted;

  /// Background task: which agent it was handed to
  ///
  /// In en, this message translates to:
  /// **'Agent: {agent}'**
  String bgTaskAgent(String agent);

  /// Background task: start time
  ///
  /// In en, this message translates to:
  /// **'Started {when}'**
  String bgTaskStarted(String when);

  /// Background task: end time, after the start time on the same line
  ///
  /// In en, this message translates to:
  /// **'ended {when}'**
  String bgTaskEnded(String when);

  /// Background task detail section
  ///
  /// In en, this message translates to:
  /// **'What it was asked to do'**
  String get bgTaskRequest;

  /// Background task detail section
  ///
  /// In en, this message translates to:
  /// **'Result'**
  String get bgTaskResult;

  /// Background task detail section
  ///
  /// In en, this message translates to:
  /// **'What went wrong'**
  String get bgTaskError;

  /// Background task finished with an empty answer
  ///
  /// In en, this message translates to:
  /// **'It finished without any text to show.'**
  String get bgTaskNoResult;

  /// Background task expired on the server
  ///
  /// In en, this message translates to:
  /// **'This task is no longer available. Finished tasks are kept for about an hour.'**
  String get bgTaskGone;

  /// Background task cancel button
  ///
  /// In en, this message translates to:
  /// **'Cancel task'**
  String get bgTaskCancel;

  /// Background task cancel dialog title
  ///
  /// In en, this message translates to:
  /// **'Cancel this task?'**
  String get bgTaskCancelTitle;

  /// Background task cancel dialog message
  ///
  /// In en, this message translates to:
  /// **'The agent stops as soon as it can. Anything it already did is not undone.'**
  String get bgTaskCancelMessage;

  /// Background task cancel dialog confirm button
  ///
  /// In en, this message translates to:
  /// **'Cancel task'**
  String get bgTaskCancelConfirm;

  /// Background task cancel dialog dismiss button
  ///
  /// In en, this message translates to:
  /// **'Keep running'**
  String get bgTaskKeepRunning;

  /// Background task: a cancel was sent and the task has not stopped yet
  ///
  /// In en, this message translates to:
  /// **'Stop requested. It ends within a few seconds.'**
  String get bgTaskCancelRequested;

  /// Snackbar after a background task was cancelled
  ///
  /// In en, this message translates to:
  /// **'Task cancelled.'**
  String get bgTaskCancelled;

  /// Describe a task screen title, Tasks button and Engineer menu entry
  ///
  /// In en, this message translates to:
  /// **'Describe a task'**
  String get voiceTaskTitle;

  /// Describe a task: explanation at the top
  ///
  /// In en, this message translates to:
  /// **'Say or type what you want done. AURA reads it, asks about anything that is missing, and sends nothing until you confirm.'**
  String get voiceTaskIntro;

  /// Describe a task: text field hint
  ///
  /// In en, this message translates to:
  /// **'What should the agent do?'**
  String get voiceTaskHint;

  /// Describe a task: button that sends the text to be read into a task
  ///
  /// In en, this message translates to:
  /// **'Check my request'**
  String get voiceTaskCheck;

  /// Describe a task: heading above the questions
  ///
  /// In en, this message translates to:
  /// **'A few things to settle first'**
  String get voiceTaskQuestionsTitle;

  /// Describe a task: answer field hint
  ///
  /// In en, this message translates to:
  /// **'Your answer'**
  String get voiceTaskAnswerHint;

  /// Describe a task: re-check with the answers added
  ///
  /// In en, this message translates to:
  /// **'Check again'**
  String get voiceTaskCheckAgain;

  /// Describe a task: continue without settling every question
  ///
  /// In en, this message translates to:
  /// **'Use it as written'**
  String get voiceTaskUseAsWritten;

  /// Describe a task: explains what Use it as written does
  ///
  /// In en, this message translates to:
  /// **'Your words and answers go out as they are. The agent may still ask you about what is unclear.'**
  String get voiceTaskUseAsWrittenNote;

  /// Describe a task: shown when Check again is pressed with no answers
  ///
  /// In en, this message translates to:
  /// **'Answer at least one question, or use it as written.'**
  String get voiceTaskAnswerNeeded;

  /// Describe a task: confirmation heading
  ///
  /// In en, this message translates to:
  /// **'Ready to send'**
  String get voiceTaskConfirmTitle;

  /// Describe a task: label above the task text to confirm
  ///
  /// In en, this message translates to:
  /// **'The task'**
  String get voiceTaskTaskLabel;

  /// Describe a task: priority label
  ///
  /// In en, this message translates to:
  /// **'Priority'**
  String get voiceTaskPriorityLabel;

  /// Task priority
  ///
  /// In en, this message translates to:
  /// **'High'**
  String get voiceTaskPriorityHigh;

  /// Task priority
  ///
  /// In en, this message translates to:
  /// **'Normal'**
  String get voiceTaskPriorityNormal;

  /// Task priority
  ///
  /// In en, this message translates to:
  /// **'Low'**
  String get voiceTaskPriorityLow;

  /// Describe a task: the confirm button that sends it
  ///
  /// In en, this message translates to:
  /// **'Send task'**
  String get voiceTaskSend;

  /// Describe a task: go back to the text
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get voiceTaskEdit;

  /// Describe a task: says where the task goes
  ///
  /// In en, this message translates to:
  /// **'It goes to the analyst, who writes a plan for you to approve before anything is built.'**
  String get voiceTaskPlanNote;

  /// Deliverable choice
  ///
  /// In en, this message translates to:
  /// **'A pull request'**
  String get voiceTaskOptionPullRequest;

  /// Deliverable choice
  ///
  /// In en, this message translates to:
  /// **'A summary'**
  String get voiceTaskOptionSummary;

  /// Deliverable choice
  ///
  /// In en, this message translates to:
  /// **'A report'**
  String get voiceTaskOptionReport;

  /// Deliverable choice
  ///
  /// In en, this message translates to:
  /// **'A document'**
  String get voiceTaskOptionDocument;

  /// Deliverable choice
  ///
  /// In en, this message translates to:
  /// **'An answer'**
  String get voiceTaskOptionAnswer;

  /// Agent run status
  ///
  /// In en, this message translates to:
  /// **'Cancelled'**
  String get runStatusCancelled;

  /// Agent run status: the loop was repeating itself and stopped on purpose
  ///
  /// In en, this message translates to:
  /// **'Stopped, going in circles'**
  String get runStatusStuck;

  /// Run timeline: live updates are on
  ///
  /// In en, this message translates to:
  /// **'Following live'**
  String get runLiveFollowing;

  /// Run timeline: live updates are paused
  ///
  /// In en, this message translates to:
  /// **'Live updates paused'**
  String get runLivePaused;

  /// Run timeline: pause live updates
  ///
  /// In en, this message translates to:
  /// **'Pause'**
  String get runLivePause;

  /// Run timeline: resume live updates
  ///
  /// In en, this message translates to:
  /// **'Follow live'**
  String get runLiveFollow;

  /// Run timeline: the live read failed
  ///
  /// In en, this message translates to:
  /// **'Live updates stopped. The run itself is not affected.'**
  String get runLiveLost;

  /// Run timeline: cancel a running run
  ///
  /// In en, this message translates to:
  /// **'Cancel run'**
  String get runCancel;

  /// Run cancel dialog title
  ///
  /// In en, this message translates to:
  /// **'Cancel this run?'**
  String get runCancelTitle;

  /// Run cancel dialog message
  ///
  /// In en, this message translates to:
  /// **'The run stops at its next step. A step that is already running finishes first, and nothing it already did is undone.'**
  String get runCancelMessage;

  /// Run cancel dialog dismiss button
  ///
  /// In en, this message translates to:
  /// **'Keep running'**
  String get runCancelKeep;

  /// Run cancel: accepted
  ///
  /// In en, this message translates to:
  /// **'Stop requested. The run ends at its next step.'**
  String get runCancelRequested;

  /// Run cancel: the server closed an orphaned run
  ///
  /// In en, this message translates to:
  /// **'This run had lost its worker. It is closed now.'**
  String get runCancelOrphaned;

  /// Run cancel: too late
  ///
  /// In en, this message translates to:
  /// **'This run had already finished.'**
  String get runCancelAlreadyFinished;

  /// Run cancel: not supported on this deployment
  ///
  /// In en, this message translates to:
  /// **'This server cannot cancel runs.'**
  String get runCancelUnavailable;

  /// Run history view switch: the searchable list
  ///
  /// In en, this message translates to:
  /// **'Runs'**
  String get runViewList;

  /// Run history view switch: runs grouped by day
  ///
  /// In en, this message translates to:
  /// **'By day'**
  String get runViewByDay;

  /// Run history by day: empty
  ///
  /// In en, this message translates to:
  /// **'No runs in the last 14 days'**
  String get runDaysEmpty;

  /// Run history by day: what is shown
  ///
  /// In en, this message translates to:
  /// **'The last 14 days, grouped by UTC day.'**
  String get runDaysNote;

  /// Run history by day: one day's totals
  ///
  /// In en, this message translates to:
  /// **'{runs} runs · {tools} tool calls · {tokens} tokens'**
  String runDaySummary(int runs, int tools, int tokens);

  /// Cloud session: the section about copying the repository into the workspace
  ///
  /// In en, this message translates to:
  /// **'Repository checkout'**
  String get cloudCloneTitle;

  /// Cloud session: no clone started
  ///
  /// In en, this message translates to:
  /// **'The repository has not been copied into the workspace yet.'**
  String get cloudCloneNone;

  /// Cloud session: start cloning the repository
  ///
  /// In en, this message translates to:
  /// **'Copy repository'**
  String get cloudCloneStart;

  /// Cloud session: clone in progress
  ///
  /// In en, this message translates to:
  /// **'Copying the repository…'**
  String get cloudCloneRunning;

  /// Cloud session: clone progress percentage
  ///
  /// In en, this message translates to:
  /// **'{percent}%'**
  String cloudClonePercent(int percent);

  /// Cloud session: clone finished
  ///
  /// In en, this message translates to:
  /// **'The repository is in the workspace.'**
  String get cloudCloneReady;

  /// Cloud session clone failure: clone_repo_too_large
  ///
  /// In en, this message translates to:
  /// **'The repository is too large to copy.'**
  String get cloudCloneFailedTooLarge;

  /// Cloud session clone failure: clone_too_many_files
  ///
  /// In en, this message translates to:
  /// **'The repository has too many files to copy.'**
  String get cloudCloneFailedTooManyFiles;

  /// Cloud session clone failure: clone_timeout
  ///
  /// In en, this message translates to:
  /// **'Copying took too long and was stopped.'**
  String get cloudCloneFailedTimeout;

  /// Cloud session clone failure: clone_interrupted
  ///
  /// In en, this message translates to:
  /// **'Copying was interrupted when the server restarted.'**
  String get cloudCloneFailedInterrupted;

  /// Cloud session clone failure: clone_failed or any other code
  ///
  /// In en, this message translates to:
  /// **'The repository could not be copied.'**
  String get cloudCloneFailedOther;

  /// Cloud session: the server has no cloning (404)
  ///
  /// In en, this message translates to:
  /// **'Copying the repository is not available on this server.'**
  String get cloudCloneUnavailable;

  /// Cloud session: the clone status read failed
  ///
  /// In en, this message translates to:
  /// **'Could not check how the copy is going. The copy itself is not affected.'**
  String get cloudCloneLost;

  /// Cloud session: starting the clone failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t start copying the repository.'**
  String get cloudCloneStartFailed;

  /// Chat list: header over chats waiting on the person's approval
  ///
  /// In en, this message translates to:
  /// **'NEEDS YOU'**
  String get chatNeedsAttentionHeader;

  /// Chat list: header over chats with a reply in progress
  ///
  /// In en, this message translates to:
  /// **'WORKING'**
  String get chatWorkingHeader;

  /// Chat list: header over chats whose last reply failed or was cut off
  ///
  /// In en, this message translates to:
  /// **'FAILED OR STOPPED'**
  String get chatFailedOrStoppedHeader;

  /// Chat status badge: a reply is streaming
  ///
  /// In en, this message translates to:
  /// **'Working'**
  String get chatStatusWorking;

  /// Chat status badge: a held tool call waits on the person
  ///
  /// In en, this message translates to:
  /// **'Needs approval'**
  String get chatStatusNeedsApproval;

  /// Chat status badge: the last reply failed or was refused
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get chatStatusFailed;

  /// Chat status badge: the last reply was cut off before it finished
  ///
  /// In en, this message translates to:
  /// **'Stopped'**
  String get chatStatusStopped;

  /// Chat status: the last reply finished
  ///
  /// In en, this message translates to:
  /// **'Completed'**
  String get chatStatusCompleted;

  /// Chat header: tooltip of the button that opens the session details panel
  ///
  /// In en, this message translates to:
  /// **'Show session details'**
  String get chatInspectorShow;

  /// Chat header: tooltip of the button that closes the session details panel
  ///
  /// In en, this message translates to:
  /// **'Hide session details'**
  String get chatInspectorHide;

  /// Session details: section title
  ///
  /// In en, this message translates to:
  /// **'Overview'**
  String get chatInspectorOverview;

  /// Session details: label of the chat's status
  ///
  /// In en, this message translates to:
  /// **'Status'**
  String get chatInspectorStatus;

  /// Session details: label of the persona that answered the last reply
  ///
  /// In en, this message translates to:
  /// **'Answered by'**
  String get chatInspectorPersona;

  /// Session details: label of when the last reply was written
  ///
  /// In en, this message translates to:
  /// **'Last reply'**
  String get chatInspectorLastReply;

  /// Session details: section title for token use and cost
  ///
  /// In en, this message translates to:
  /// **'Last reply\'s usage'**
  String get chatInspectorUsage;

  /// Session details: tokens sent to the model
  ///
  /// In en, this message translates to:
  /// **'Prompt tokens'**
  String get chatInspectorPromptTokens;

  /// Session details: tokens the model wrote
  ///
  /// In en, this message translates to:
  /// **'Reply tokens'**
  String get chatInspectorCompletionTokens;

  /// Session details: all tokens of the turn
  ///
  /// In en, this message translates to:
  /// **'Total tokens'**
  String get chatInspectorTotalTokens;

  /// Session details: cost of the turn in US dollars
  ///
  /// In en, this message translates to:
  /// **'Cost'**
  String get chatInspectorCost;

  /// Session details: shown when the server's token counts are estimates
  ///
  /// In en, this message translates to:
  /// **'The server estimated these counts.'**
  String get chatInspectorEstimated;

  /// Session details: the last reply came with no usage block
  ///
  /// In en, this message translates to:
  /// **'The server reported no usage for the last reply.'**
  String get chatInspectorNoUsage;

  /// Session details: section title for the steps the last reply ran
  ///
  /// In en, this message translates to:
  /// **'Last reply\'s steps'**
  String get chatInspectorSteps;

  /// Session details: the last reply recorded no steps
  ///
  /// In en, this message translates to:
  /// **'The last reply ran no tools or plan steps.'**
  String get chatInspectorNoSteps;

  /// Session details: the chat has no assistant reply
  ///
  /// In en, this message translates to:
  /// **'This chat has no reply yet.'**
  String get chatInspectorNoReply;

  /// Session details: footnote saying turn details are not synced between devices
  ///
  /// In en, this message translates to:
  /// **'Read from this device\'s copy of the last reply. A reply written on another device shows its text only, so its details are not here.'**
  String get chatInspectorDeviceNote;

  /// Chat status: the person archived the chat
  ///
  /// In en, this message translates to:
  /// **'Archived'**
  String get chatStatusArchived;

  /// 402 plan_limit with a limit the app does not know
  ///
  /// In en, this message translates to:
  /// **'This isn\'t included in your plan'**
  String get failurePlanLimitTitle;

  /// 402 plan_limit: the generic way out
  ///
  /// In en, this message translates to:
  /// **'Upgrade the plan to raise the limit.'**
  String get failurePlanLimitUpgrade;

  /// When used messages/tokens come back, if the server gave no date: 'They come back next month.'
  ///
  /// In en, this message translates to:
  /// **'next month'**
  String get failurePlanLimitNextMonth;

  /// When used messages/tokens come back: 'They come back on December 1.'
  ///
  /// In en, this message translates to:
  /// **'on {date}'**
  String failurePlanLimitOnDate(String date);

  /// 402 plan_limit, messages
  ///
  /// In en, this message translates to:
  /// **'You\'ve used this month\'s messages'**
  String get failureMessagesTitle;

  /// 402 plan_limit, messages; {when} is failurePlanLimitOnDate or failurePlanLimitNextMonth
  ///
  /// In en, this message translates to:
  /// **'This workspace has sent all the messages its plan includes. They come back {when}. Upgrade the plan to raise the limit.'**
  String failureMessagesMessage(String when);

  /// 402 plan_limit, tokens (per member)
  ///
  /// In en, this message translates to:
  /// **'You\'ve used this month\'s tokens'**
  String get failureTokensTitle;

  /// 402 plan_limit, tokens
  ///
  /// In en, this message translates to:
  /// **'You have used all the tokens this plan gives each member for the month. They come back {when}. Upgrade the plan to raise the limit.'**
  String failureTokensMessage(String when);

  /// 402 plan_limit, engineer
  ///
  /// In en, this message translates to:
  /// **'The Engineer agent is on Pro and Team plans'**
  String get failureEngineerTitle;

  /// 402 plan_limit, engineer
  ///
  /// In en, this message translates to:
  /// **'This workspace\'s plan doesn\'t include it. Everything else keeps working. Upgrade the plan to raise the limit.'**
  String get failureEngineerMessage;

  /// 402 plan_limit, storage (an upload that does not fit)
  ///
  /// In en, this message translates to:
  /// **'Knowledge storage is full'**
  String get failureStorageTitle;

  /// 402 plan_limit, storage
  ///
  /// In en, this message translates to:
  /// **'Delete documents you no longer need to make room, or upgrade the plan for more storage.'**
  String get failureStorageMessage;

  /// 402 plan_limit, seats (an invite that does not fit)
  ///
  /// In en, this message translates to:
  /// **'This team has no free seats'**
  String get failureSeatsTitle;

  /// 402 plan_limit, seats
  ///
  /// In en, this message translates to:
  /// **'Remove a member or a pending invite, or add seats to the plan.'**
  String get failureSeatsMessage;

  /// 402 plan_limit, over_seats: the workspace is read-only (D-BILL-5)
  ///
  /// In en, this message translates to:
  /// **'This workspace has more members than its plan allows'**
  String get failureOverSeatsTitle;

  /// 402 plan_limit, over_seats
  ///
  /// In en, this message translates to:
  /// **'It has {used} members and its plan allows {allowed}, so it is read-only. The owner can upgrade the plan or remove {over, plural, =1{1 member} other{{over} members}}.'**
  String failureOverSeatsMessage(int used, int allowed, int over);

  /// 402 plan_limit, over_storage: an upload while the stored files are over the plan
  ///
  /// In en, this message translates to:
  /// **'New uploads are paused'**
  String get failureOverStorageTitle;

  /// 402 plan_limit, over_storage; sizes like '30.0 MB'
  ///
  /// In en, this message translates to:
  /// **'The stored files take {used} and the plan allows {allowed}. You can keep chatting. Delete {over} of documents or change the plan to upload again.'**
  String failureOverStorageMessage(String used, String allowed, String over);

  /// Banner on the plan page and in chat while a workspace is over its seats or storage
  ///
  /// In en, this message translates to:
  /// **'This workspace is read-only'**
  String get overLimitTitle;

  /// Over-limit banner, seats
  ///
  /// In en, this message translates to:
  /// **'It has {used} members and its plan allows {allowed} ({over} over).'**
  String overLimitSeats(int used, int allowed, int over);

  /// Over-limit banner, storage; sizes like '30.0 MB'
  ///
  /// In en, this message translates to:
  /// **'It stores {used} and its plan allows {allowed} ({over} over).'**
  String overLimitStorage(String used, String allowed, String over);

  /// Over-limit banner, the owner's next step for seats
  ///
  /// In en, this message translates to:
  /// **'Upgrade the plan or remove {over, plural, =1{1 member} other{{over} members}} to use it again.'**
  String overLimitOwnerSeats(int over);

  /// Over-limit banner, the owner's next step for storage
  ///
  /// In en, this message translates to:
  /// **'Upgrade the plan or delete {over} of documents to use it again.'**
  String overLimitOwnerStorage(String over);

  /// Over-limit banner, shown to anyone but the owner
  ///
  /// In en, this message translates to:
  /// **'Only the workspace owner can fix this. Until then you can read, but not send messages or upload.'**
  String get overLimitMember;

  /// Over-limit banner button: open the team's members
  ///
  /// In en, this message translates to:
  /// **'Manage members'**
  String get overLimitManageMembers;

  /// A plan's price before checkout (FR-040)
  ///
  /// In en, this message translates to:
  /// **'{price} a month, VAT included'**
  String planPriceMonthly(String price);

  /// A per-seat plan's price before checkout
  ///
  /// In en, this message translates to:
  /// **'{price} per seat a month, VAT included'**
  String planPricePerSeat(String price);

  /// A per-seat plan's monthly total for the seats typed
  ///
  /// In en, this message translates to:
  /// **'{total} a month for {seats, plural, =1{1 seat} other{{seats} seats}}'**
  String planPriceTotal(String total, int seats);

  /// A running sale on web and desktop only (never in store builds, D-BILL-24)
  ///
  /// In en, this message translates to:
  /// **'{percent}% off at checkout'**
  String planSaleBadge(int percent);

  /// Checkout button for a plan from the catalogue
  ///
  /// In en, this message translates to:
  /// **'Get {plan}'**
  String planBuyNamed(String plan);

  /// The catalogue lists no plan for sale for this workspace
  ///
  /// In en, this message translates to:
  /// **'There is no plan to upgrade to from here.'**
  String get planNothingToBuy;

  /// A build with neither an app store nor web payment (Mac App Store, phase 1). Must not point elsewhere.
  ///
  /// In en, this message translates to:
  /// **'Plans can\'t be bought in this version of the app.'**
  String get planUnavailableHere;

  /// A Fawry reference not paid yet (UX-030)
  ///
  /// In en, this message translates to:
  /// **'Awaiting payment'**
  String get planPendingSection;

  /// Checkout: a month of the plan
  ///
  /// In en, this message translates to:
  /// **'One month: {amount}'**
  String checkoutMonthPrice(String amount);

  /// Checkout: what an upgrade owes now for the current period (F42)
  ///
  /// In en, this message translates to:
  /// **'Rest of your current period: {amount}'**
  String checkoutProration(String amount);

  /// Checkout: a sale or the customer's discount
  ///
  /// In en, this message translates to:
  /// **'Discount: {percent}%'**
  String checkoutDiscount(int percent);

  /// Checkout: the VAT in the month's price
  ///
  /// In en, this message translates to:
  /// **'Includes VAT ({rate}%): {amount}'**
  String checkoutVat(String rate, String amount);

  /// iOS and Android: ask the store for this account's purchases again (UX-031)
  ///
  /// In en, this message translates to:
  /// **'Restore purchases'**
  String get planStoreRestore;

  /// Restore purchases in progress
  ///
  /// In en, this message translates to:
  /// **'Looking for your purchases…'**
  String get planStoreRestoring;

  /// Restore purchases found nothing active
  ///
  /// In en, this message translates to:
  /// **'No purchase was found to restore. If you just bought Pro, it can take a few minutes to appear.'**
  String get planStoreRestoreNone;

  /// A store purchase still pending: look again now
  ///
  /// In en, this message translates to:
  /// **'Check again'**
  String get planStoreCheckAgain;

  /// The server lists no store product for this store
  ///
  /// In en, this message translates to:
  /// **'Pro isn\'t on sale in this app yet.'**
  String get planStoreNotConfigured;

  /// The store does not know the product the server lists
  ///
  /// In en, this message translates to:
  /// **'Pro isn\'t available in the store yet.'**
  String get planStoreProductMissing;

  /// StoreKit or Play Billing reports itself unavailable
  ///
  /// In en, this message translates to:
  /// **'The store isn\'t available on this device right now. Check that you\'re signed in to it, then try again.'**
  String get planStoreUnavailable;

  /// Loading the store product failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t reach the store.'**
  String get planStoreLoadFailed;

  /// In-app notification price_change (D-BILL-21)
  ///
  /// In en, this message translates to:
  /// **'Your plan\'s price is changing'**
  String get notifPriceChangeTitle;

  /// In-app notification price_change
  ///
  /// In en, this message translates to:
  /// **'From {date}, each renewal will cost {amount}, VAT included.'**
  String notifPriceChangeMessage(String date, String amount);

  /// price_change without its amount or date
  ///
  /// In en, this message translates to:
  /// **'A new price applies to your next renewals. See the plan page for details.'**
  String get notifPriceChangeMessageNoDetails;

  /// Approval center: section of held calls across chats
  ///
  /// In en, this message translates to:
  /// **'Waiting for your answer'**
  String get approvalCenterHeader;

  /// Approval center: says the held calls have not run and where to answer them
  ///
  /// In en, this message translates to:
  /// **'None of these has run. Open the chat to approve or refuse each one there.'**
  String get approvalCenterNote;

  /// Approval center: the call is held by the server, not on this device
  ///
  /// In en, this message translates to:
  /// **'Raised on another device'**
  String get approvalCenterOtherDevice;

  /// Approval center: title when this device has no messages for the chat
  ///
  /// In en, this message translates to:
  /// **'A chat not on this device yet'**
  String get approvalCenterUnknownChat;

  /// Approval center: button that opens the chat holding the call
  ///
  /// In en, this message translates to:
  /// **'Open chat'**
  String get approvalCenterOpen;

  /// Approval center: when the held call stops being approvable
  ///
  /// In en, this message translates to:
  /// **'Can be approved until {time}'**
  String approvalCenterUntil(String time);

  /// Step list: menu choosing the view
  ///
  /// In en, this message translates to:
  /// **'How much of the steps to show'**
  String get chatStepViewTooltip;

  /// Step list view: one line of counts
  ///
  /// In en, this message translates to:
  /// **'Summary'**
  String get chatStepViewSummary;

  /// Step list view: the list of steps
  ///
  /// In en, this message translates to:
  /// **'Normal'**
  String get chatStepViewNormal;

  /// Step list view: every step with status, kind and time
  ///
  /// In en, this message translates to:
  /// **'Detailed'**
  String get chatStepViewDetailed;

  /// Step list summary line
  ///
  /// In en, this message translates to:
  /// **'{done} of {total} steps done'**
  String chatStepsDoneCount(int done, int total);

  /// Step list summary line when every step is done
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 step done} other{{count} steps done}}'**
  String chatStepsAllDone(int count);

  /// Step list summary: failed steps
  ///
  /// In en, this message translates to:
  /// **'{count} failed'**
  String chatStepsFailedCount(int count);

  /// Step list detailed: total time of the steps
  ///
  /// In en, this message translates to:
  /// **'{seconds} s in all'**
  String chatStepsTotalTime(String seconds);

  /// Step list detailed: one step's time
  ///
  /// In en, this message translates to:
  /// **'{seconds} s'**
  String chatStepElapsed(String seconds);

  /// Step status
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get chatStepStatusRunning;

  /// Step status: stored as running in a turn that ended
  ///
  /// In en, this message translates to:
  /// **'Not finished'**
  String get chatStepStatusNotFinished;

  /// Step status
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get chatStepStatusDone;

  /// Step status: degraded
  ///
  /// In en, this message translates to:
  /// **'Partly done'**
  String get chatStepStatusPartly;

  /// Step status
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get chatStepStatusFailed;

  /// Step status
  ///
  /// In en, this message translates to:
  /// **'Skipped'**
  String get chatStepStatusSkipped;

  /// Step status: a step it depended on failed
  ///
  /// In en, this message translates to:
  /// **'Blocked'**
  String get chatStepStatusBlocked;

  /// Step status: not started
  ///
  /// In en, this message translates to:
  /// **'Waiting'**
  String get chatStepStatusWaiting;

  /// Host file browser: a file could not be read
  ///
  /// In en, this message translates to:
  /// **'Could not open this file: {error}'**
  String engineeringReadFileFailed(String error);

  /// Host file browser: go to the parent folder
  ///
  /// In en, this message translates to:
  /// **'Up one folder'**
  String get engineeringFolderUp;

  /// Engine status: a reachability check is running or has not answered yet
  ///
  /// In en, this message translates to:
  /// **'Checking whether AURA can be reached'**
  String get modelsChecking;

  /// Engine status: the last check answered
  ///
  /// In en, this message translates to:
  /// **'AURA can be reached'**
  String get modelsReachable;

  /// Engine status: the last check failed
  ///
  /// In en, this message translates to:
  /// **'AURA can\'t be reached right now'**
  String get modelsUnreachable;

  /// Engine status: what to do when unreachable
  ///
  /// In en, this message translates to:
  /// **'Check your connection, then check again.'**
  String get modelsUnreachableHelp;

  /// Chat markdown: title of the dialog shown before a link in an answer is opened
  ///
  /// In en, this message translates to:
  /// **'Open this link?'**
  String get markdownLinkTitle;

  /// Chat markdown: explains why the full address is shown before opening
  ///
  /// In en, this message translates to:
  /// **'This link came from an answer. Check where it goes before you open it.'**
  String get markdownLinkBody;

  /// Chat markdown link dialog: opens the link in the browser
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get markdownLinkOpen;

  /// Chat markdown link dialog: copies the address
  ///
  /// In en, this message translates to:
  /// **'Copy link'**
  String get markdownLinkCopy;

  /// Chat markdown: shown when launching the link failed
  ///
  /// In en, this message translates to:
  /// **'This link could not be opened on this device.'**
  String get markdownLinkOpenFailed;

  /// Chat markdown: shown when a link uses a scheme other than http, https or mailto
  ///
  /// In en, this message translates to:
  /// **'Links like this are not opened from an answer.'**
  String get markdownLinkNotOpenable;

  /// Title of the keyboard shortcut reference and its palette and IDE commands
  ///
  /// In en, this message translates to:
  /// **'Keyboard shortcuts'**
  String get shortcutsTitle;

  /// Shortcut reference: section for app-wide keys
  ///
  /// In en, this message translates to:
  /// **'Anywhere in the app'**
  String get shortcutsSectionApp;

  /// Shortcut reference: section for the composer's keys
  ///
  /// In en, this message translates to:
  /// **'Writing a message'**
  String get shortcutsSectionChat;

  /// Shortcut reference: section for the desktop IDE's keys
  ///
  /// In en, this message translates to:
  /// **'Desktop IDE'**
  String get shortcutsSectionIde;

  /// Shortcut reference: opens the app's command palette
  ///
  /// In en, this message translates to:
  /// **'Search and go anywhere'**
  String get shortcutsCommandPalette;

  /// Shortcut reference: opens this list
  ///
  /// In en, this message translates to:
  /// **'Show these shortcuts'**
  String get shortcutsReference;

  /// Shortcut reference: switches to the numbered tab
  ///
  /// In en, this message translates to:
  /// **'Open tab {index}'**
  String shortcutsTab(int index);

  /// Shortcut reference: Enter sends the message
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get shortcutsSend;

  /// Shortcut reference: Shift+Enter adds a line break
  ///
  /// In en, this message translates to:
  /// **'New line'**
  String get shortcutsNewLine;

  /// Shortcut reference: the IDE's command palette
  ///
  /// In en, this message translates to:
  /// **'Command palette'**
  String get shortcutsIdeCommandPalette;

  /// Shortcut reference: IDE quick open
  ///
  /// In en, this message translates to:
  /// **'Go to file'**
  String get shortcutsIdeQuickOpen;

  /// Shortcut reference: IDE save
  ///
  /// In en, this message translates to:
  /// **'Save the file'**
  String get shortcutsIdeSave;

  /// Shortcut reference: IDE close tab
  ///
  /// In en, this message translates to:
  /// **'Close the file'**
  String get shortcutsIdeCloseTab;

  /// Shortcut reference: IDE next tab
  ///
  /// In en, this message translates to:
  /// **'Next open file'**
  String get shortcutsIdeNextTab;

  /// Shortcut reference: IDE previous tab
  ///
  /// In en, this message translates to:
  /// **'Previous open file'**
  String get shortcutsIdePreviousTab;

  /// Shortcut reference: IDE primary sidebar
  ///
  /// In en, this message translates to:
  /// **'Show or hide the side bar'**
  String get shortcutsIdeSidebar;

  /// Shortcut reference: IDE open chat
  ///
  /// In en, this message translates to:
  /// **'Open the chat'**
  String get shortcutsIdeChat;

  /// Shortcut reference: IDE secondary sidebar
  ///
  /// In en, this message translates to:
  /// **'Show or hide the agent panel'**
  String get shortcutsIdeAgentPanel;

  /// Shortcut reference: IDE bottom panel
  ///
  /// In en, this message translates to:
  /// **'Show or hide the bottom panel'**
  String get shortcutsIdeBottomPanel;

  /// Shortcut reference: IDE focus terminal
  ///
  /// In en, this message translates to:
  /// **'Open the terminal'**
  String get shortcutsIdeTerminal;

  /// Shortcut reference: IDE settings
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get shortcutsIdeSettings;

  /// Shortcut reference: IDE inline completion
  ///
  /// In en, this message translates to:
  /// **'Suggest code here'**
  String get shortcutsIdeSuggest;

  /// Composer hint while a reply streams: what is typed now is queued
  ///
  /// In en, this message translates to:
  /// **'Type your next message. It sends after {persona} finishes'**
  String chatComposerQueueHint(String persona);

  /// Short composer hint on narrow screens while a reply streams: what is typed now is queued and sent after the reply
  ///
  /// In en, this message translates to:
  /// **'Type your next message…'**
  String get chatComposerQueueHintShort;

  /// Tooltip of the button that queues the typed message while a reply streams
  ///
  /// In en, this message translates to:
  /// **'Queue this message'**
  String get chatQueueButton;

  /// Composer hint while one message is queued
  ///
  /// In en, this message translates to:
  /// **'Your next message is queued'**
  String get chatQueuedFieldHint;

  /// Status of a queued message while the reply it waits for is still arriving
  ///
  /// In en, this message translates to:
  /// **'Queued. It sends when this reply finishes.'**
  String get chatQueuedWaiting;

  /// Status of a queued message held back because the reply it waited for was stopped, failed or needs an approval
  ///
  /// In en, this message translates to:
  /// **'Not sent. The last reply didn\'t finish, so this is waiting for you.'**
  String get chatQueuedHeld;

  /// Status of a queued message when no reply is running and it has not been sent
  ///
  /// In en, this message translates to:
  /// **'Queued and not sent yet.'**
  String get chatQueuedNotSent;

  /// Button that sends the queued message
  ///
  /// In en, this message translates to:
  /// **'Send now'**
  String get chatQueuedSendNow;

  /// Button that moves the queued message back into the field
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get chatQueuedEdit;

  /// Button that removes the queued message without sending it
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get chatQueuedRemove;

  /// Screen reader label of the composer's slash command menu
  ///
  /// In en, this message translates to:
  /// **'Commands'**
  String get chatSlashMenuLabel;

  /// How many changed files a session or folder holds
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file} other{{count} files}}'**
  String engineerChangedFilesCount(int count);

  /// Said under the changed-files totals when the server truncated the list
  ///
  /// In en, this message translates to:
  /// **'The list was cut short. Some changed files aren\'t shown.'**
  String get engineerChangedFilesCut;

  /// Diff layout choice: one column with removed and added lines
  ///
  /// In en, this message translates to:
  /// **'Unified'**
  String get diffLayoutUnified;

  /// Diff layout choice: old on the left, new on the right
  ///
  /// In en, this message translates to:
  /// **'Side by side'**
  String get diffLayoutSideBySide;

  /// Title of the page that joins agent tasks, runs and background work (UX-09).
  ///
  /// In en, this message translates to:
  /// **'Agent activity'**
  String get agentActivityTitle;

  /// One line under the agent activity title.
  ///
  /// In en, this message translates to:
  /// **'Tasks, runs and background work in one list, as the server recorded them.'**
  String get agentActivityIntro;

  /// Shown while the agent activity page polls.
  ///
  /// In en, this message translates to:
  /// **'Updates every few seconds while something is working or waiting on you.'**
  String get agentActivityLive;

  /// Filter chip: every item.
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get agentActivityAll;

  /// Group and filter: queued or running.
  ///
  /// In en, this message translates to:
  /// **'Working'**
  String get agentActivityWorking;

  /// Group and filter: waiting for the person's approval or plan decision.
  ///
  /// In en, this message translates to:
  /// **'Needs you'**
  String get agentActivityNeedsYou;

  /// Group and filter: finished as asked.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get agentActivityDone;

  /// Group and filter: failed, cancelled, interrupted or ran out of budget.
  ///
  /// In en, this message translates to:
  /// **'Failed or stopped'**
  String get agentActivityFailed;

  /// A filter chip: its group name and how many items are in it.
  ///
  /// In en, this message translates to:
  /// **'{label} {count}'**
  String agentActivityChip(String label, int count);

  /// Kind of an item: an agent task.
  ///
  /// In en, this message translates to:
  /// **'Task'**
  String get agentActivityKindTask;

  /// Kind of an item: an agent run.
  ///
  /// In en, this message translates to:
  /// **'Run'**
  String get agentActivityKindRun;

  /// Kind of an item: a background subtask.
  ///
  /// In en, this message translates to:
  /// **'Background work'**
  String get agentActivityKindSubtask;

  /// Empty state of the agent activity page.
  ///
  /// In en, this message translates to:
  /// **'Nothing yet. Tasks you start and runs the agents record show up here.'**
  String get agentActivityEmpty;

  /// Empty state when a filter matches nothing.
  ///
  /// In en, this message translates to:
  /// **'Nothing in this group right now.'**
  String get agentActivityEmptyGroup;

  /// One source of the agent activity page failed.
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load tasks.'**
  String get agentActivityTasksFailed;

  /// One source of the agent activity page failed.
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load runs.'**
  String get agentActivityRunsFailed;

  /// One source of the agent activity page failed.
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load background work.'**
  String get agentActivitySubtasksFailed;

  /// How long a finished run took, from its recorded elapsed time.
  ///
  /// In en, this message translates to:
  /// **'Took {duration}'**
  String agentActivityRanFor(String duration);

  /// Tooltip of the IDE tasks panel button that opens the agent activity page.
  ///
  /// In en, this message translates to:
  /// **'All agent activity'**
  String get ideTasksActivity;

  /// App-wide banner shown when requests to the AURA server fail to reach it at all (no answer, refused, DNS).
  ///
  /// In en, this message translates to:
  /// **'AURA can\'t be reached right now. Your changes stay on this device and go out when it\'s back.'**
  String get coreUnreachableBanner;

  /// Screen reader label for the unreachable-server banner.
  ///
  /// In en, this message translates to:
  /// **'Connection warning. AURA can\'t be reached right now. Changes are kept on this device.'**
  String get coreUnreachableBannerSemantic;

  /// Button on the unreachable-server banner that checks the server once.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get coreUnreachableRetry;

  /// Label on the unreachable-server banner button while a check runs.
  ///
  /// In en, this message translates to:
  /// **'Checking…'**
  String get coreUnreachableChecking;

  /// Server-held approvals banner (AP-03): the preview of the held calls could not be loaded; Approve stays off.
  ///
  /// In en, this message translates to:
  /// **'AURA can\'t show what this would do right now, so it can\'t be approved from here. You can still decline it.'**
  String get chatServerApprovalsPreviewFailed;

  /// Task detail (AP-05): reason shown on a task whose held call the person refused.
  ///
  /// In en, this message translates to:
  /// **'You declined the held actions, so the task was stopped.'**
  String get agentTaskDeclinedByYou;

  /// Task detail (AP-06): snackbar after Deny on a held call.
  ///
  /// In en, this message translates to:
  /// **'Declined. The task was stopped.'**
  String get agentTaskDeniedSnack;

  /// No description provided for @skillProposalTitle.
  ///
  /// In en, this message translates to:
  /// **'Found a skill for this: {name}'**
  String skillProposalTitle(String name);

  /// No description provided for @skillProposalSource.
  ///
  /// In en, this message translates to:
  /// **'From {source}'**
  String skillProposalSource(String source);

  /// No description provided for @skillProposalSafety.
  ///
  /// In en, this message translates to:
  /// **'It\'s kept as text only, nothing in it is ever run, and AURA uses it only after you approve it.'**
  String get skillProposalSafety;

  /// No description provided for @skillProposalApproveAndRun.
  ///
  /// In en, this message translates to:
  /// **'Approve and run again'**
  String get skillProposalApproveAndRun;

  /// No description provided for @skillProposalApprove.
  ///
  /// In en, this message translates to:
  /// **'Approve'**
  String get skillProposalApprove;

  /// No description provided for @skillProposalShow.
  ///
  /// In en, this message translates to:
  /// **'Show skill'**
  String get skillProposalShow;

  /// No description provided for @skillProposalDismiss.
  ///
  /// In en, this message translates to:
  /// **'Dismiss'**
  String get skillProposalDismiss;

  /// No description provided for @skillApprovedForNextTime.
  ///
  /// In en, this message translates to:
  /// **'Approved. AURA will use it the next time a request fits.'**
  String get skillApprovedForNextTime;

  /// No description provided for @skillsTitle.
  ///
  /// In en, this message translates to:
  /// **'Skills'**
  String get skillsTitle;

  /// No description provided for @settingsSkillsSubtitle.
  ///
  /// In en, this message translates to:
  /// **'How AURA handles each kind of request'**
  String get settingsSkillsSubtitle;

  /// No description provided for @skillsExplainer.
  ///
  /// In en, this message translates to:
  /// **'AURA matches each request to a skill and shows the one it used as a step. AURA\'s own skills are always there. A skill found online is added only after you approve it.'**
  String get skillsExplainer;

  /// No description provided for @skillsOnlineSearchOn.
  ///
  /// In en, this message translates to:
  /// **'When no skill fits, AURA looks in the sources your server\'s owner listed.'**
  String get skillsOnlineSearchOn;

  /// No description provided for @skillsMatchingOff.
  ///
  /// In en, this message translates to:
  /// **'Skill matching is turned off on this server.'**
  String get skillsMatchingOff;

  /// No description provided for @skillsPendingHeading.
  ///
  /// In en, this message translates to:
  /// **'Waiting for your approval'**
  String get skillsPendingHeading;

  /// No description provided for @skillsApprovedHeading.
  ///
  /// In en, this message translates to:
  /// **'Skills you approved'**
  String get skillsApprovedHeading;

  /// No description provided for @skillsApprovedEmpty.
  ///
  /// In en, this message translates to:
  /// **'You haven\'t approved any skills yet.'**
  String get skillsApprovedEmpty;

  /// No description provided for @skillsLibraryHeading.
  ///
  /// In en, this message translates to:
  /// **'AURA\'s skills'**
  String get skillsLibraryHeading;

  /// No description provided for @skillsRemove.
  ///
  /// In en, this message translates to:
  /// **'Remove'**
  String get skillsRemove;

  /// No description provided for @skillsRemoveTitle.
  ///
  /// In en, this message translates to:
  /// **'Remove {name}?'**
  String skillsRemoveTitle(String name);

  /// No description provided for @skillsRemoveBody.
  ///
  /// In en, this message translates to:
  /// **'AURA stops using it. If it\'s found again, you\'ll be asked again.'**
  String get skillsRemoveBody;

  /// No description provided for @skillsRemoved.
  ///
  /// In en, this message translates to:
  /// **'Skill removed.'**
  String get skillsRemoved;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Running on your desktop'**
  String get codeRunningOnDesktop;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Read'**
  String get codeToolRead;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Edited'**
  String get codeToolEdited;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Created'**
  String get codeToolCreated;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Ran'**
  String get codeToolRan;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Listed'**
  String get codeToolListed;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Searched'**
  String get codeToolSearched;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'{added} lines added, {removed} removed'**
  String codeToolCountsLabel(int added, int removed);

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'{added} lines added'**
  String codeToolAddedLabel(int added);

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Needs your approval'**
  String get codeNeedsApproval;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Aura wants to run {command}.'**
  String codeApprovalRunCommand(String command);

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Aura wants to run {command} on your desktop.'**
  String codeApprovalRunCommandDesktop(String command);

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'No projects match'**
  String get codeNoProjectsMatch;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Updated {when}'**
  String codeProjectUpdated(String when);

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Search projects'**
  String get codeSearchProjects;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Pair a new desktop'**
  String get codePairNewDesktop;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'The server did not accept this pairing code. Start pairing again to get a new one.'**
  String get codePairRefused;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Code sessions'**
  String get codeNotifSessionsSection;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Mute alerts during these hours'**
  String get codeQuietMute;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Schedule'**
  String get codeQuietSchedule;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Your sign-in has run out. Sign in again, then pair this computer.'**
  String get codePairSignInAgain;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'The server could not approve this computer right now. Try again in a moment.'**
  String get codePairServerProblem;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Copy code'**
  String get codeCopyPairCode;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Get a pairing code'**
  String get codeGetPairCode;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Updated just now'**
  String get codeProjectUpdatedJustNow;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Updated yesterday'**
  String get codeProjectUpdatedYesterday;

  /// Phone Code screens (navy redesign)
  ///
  /// In en, this message translates to:
  /// **'Try another name, or clear the search.'**
  String get codeNoProjectsMatchHint;

  /// Heading of the chats list (the conversation list beside or in the drawer of Copilot).
  ///
  /// In en, this message translates to:
  /// **'Chats'**
  String get chatsListTitle;

  /// Section header in the chats list over chats whose newest message is from today (local date). Upper case in English.
  ///
  /// In en, this message translates to:
  /// **'TODAY'**
  String get chatsListToday;

  /// Section header in the chats list over chats whose newest message is from yesterday (local date). Upper case in English.
  ///
  /// In en, this message translates to:
  /// **'YESTERDAY'**
  String get chatsListYesterday;

  /// Section header in the chats list over chats whose newest message is older than yesterday. Upper case in English.
  ///
  /// In en, this message translates to:
  /// **'EARLIER'**
  String get chatsListEarlier;

  /// Pill button at the bottom of the chats list that starts a new conversation.
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get chatsListNewChat;

  /// Small line under the message box on the empty chat (Home) screen.
  ///
  /// In en, this message translates to:
  /// **'AURA can make mistakes. Check important answers.'**
  String get homeDisclaimer;

  /// Side menu and wide-window rail: the chats destination (was Copilot)
  ///
  /// In en, this message translates to:
  /// **'Chats'**
  String get sideMenuChats;

  /// Side menu: the read-only Code projects page
  ///
  /// In en, this message translates to:
  /// **'Projects'**
  String get sideMenuProjects;

  /// Side menu and wide-window rail: the Code destination (was Engineer)
  ///
  /// In en, this message translates to:
  /// **'Code'**
  String get sideMenuCode;

  /// Side menu and wide-window rail: the Settings destination (was You)
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get sideMenuSettings;

  /// Side menu: button that starts a new chat
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get sideMenuNewChat;

  /// Side menu: shown under Recents when there are no conversations
  ///
  /// In en, this message translates to:
  /// **'No chats yet'**
  String get sideMenuNoRecents;

  /// Tooltip of the button that opens the phone side menu
  ///
  /// In en, this message translates to:
  /// **'Open menu'**
  String get sideMenuOpen;

  /// Tooltip of the side menu's search button, which opens the command palette
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get sideMenuSearch;

  /// Accessibility hint of the profile row at the bottom of the side menu
  ///
  /// In en, this message translates to:
  /// **'Open settings'**
  String get sideMenuOpenSettings;

  /// Title of the Settings page (formerly You)
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsPageTitle;

  /// Settings: line under the name in the profile header
  ///
  /// In en, this message translates to:
  /// **'Edit profile'**
  String get settingsEditProfile;

  /// Appearance page: heading over the light, dark and system choices
  ///
  /// In en, this message translates to:
  /// **'Theme'**
  String get settingsSectionAppearanceTheme;

  /// Side menu, the wide-window rail's shortcuts, Settings and the command palette: the Tasks page (tasks Copilot saved, owner decision F-8)
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get sideMenuTasks;

  /// Snackbar action after a task was saved (a Copilot suggestion or a GitHub import): opens the Tasks page
  ///
  /// In en, this message translates to:
  /// **'View tasks'**
  String get tasksViewTasks;

  /// Settings: subtitle of the Tasks row
  ///
  /// In en, this message translates to:
  /// **'Your to-dos, including the ones Copilot saves'**
  String get settingsTasksSubtitle;

  /// Settings section heading for the terms of service, privacy policy and refund policy links
  ///
  /// In en, this message translates to:
  /// **'Legal'**
  String get settingsSectionLegal;

  /// Shown when the browser could not open a legal page (terms, privacy or refund policy)
  ///
  /// In en, this message translates to:
  /// **'The page could not be opened. Check your browser and try again.'**
  String get legalLinkOpenFailed;

  /// Login page banner shown when Firebase did not start, so Google, Apple and email sign-in cannot work
  ///
  /// In en, this message translates to:
  /// **'Sign-in isn\'t available on this build. Please update the app or try the web app.'**
  String get loginFirebaseUnavailable;

  /// Shown under the password field when it was left empty
  ///
  /// In en, this message translates to:
  /// **'Enter your password.'**
  String get passwordRequired;

  /// Screen-reader label for the onboarding page dots
  ///
  /// In en, this message translates to:
  /// **'Page {current} of {total}'**
  String onboardingPageOf(int current, int total);

  /// Memory page: tooltip and screen-reader name of the add (+) button
  ///
  /// In en, this message translates to:
  /// **'Add a memory'**
  String get memoryAddTooltip;

  /// Live voice: the session ended because the microphone permission was refused (MOB-8)
  ///
  /// In en, this message translates to:
  /// **'Live voice needs the microphone. Allow it for AURA in your phone\'s settings, then tap Retry.'**
  String get voiceLiveMicDenied;

  /// Live voice: the session could not be opened, for a reason with no wording of its own (MOB-8)
  ///
  /// In en, this message translates to:
  /// **'Live voice couldn\'t start. Check your connection and try again.'**
  String get voiceLiveStartFailed;

  /// Automations: the reason after 'GitHub fetch failed:' when GitHub answered 401 or 403 (MOB-9)
  ///
  /// In en, this message translates to:
  /// **'GitHub didn\'t accept the token. Check it and try again.'**
  String get automationsErrorGithubToken;

  /// Automations: the reason after 'GitHub fetch failed:' when GitHub answered 404 (MOB-9)
  ///
  /// In en, this message translates to:
  /// **'GitHub couldn\'t find that repository, or the token can\'t see it.'**
  String get automationsErrorGithubNotFound;

  /// Automations: the reason after a Gmail or GitHub failure message when there is nothing more specific to say (MOB-9)
  ///
  /// In en, this message translates to:
  /// **'Check your connection and try again.'**
  String get automationsErrorTryAgain;

  /// IDE quick open: label beside the search field naming the shortcut that opens it (Ctrl+P, or Cmd+P on macOS)
  ///
  /// In en, this message translates to:
  /// **'Quick open ({shortcut})'**
  String editorQuickOpenShortcut(String shortcut);

  /// IDE Remote Control dialog: a request failed because the session expired (HTTP 401)
  ///
  /// In en, this message translates to:
  /// **'You are signed out of AURA. Sign in again, then try once more.'**
  String get ideRemoteSignedOut;

  /// IDE Remote Control dialog: the server refused the request for this account (HTTP 403)
  ///
  /// In en, this message translates to:
  /// **'This account is not allowed to use Remote Control.'**
  String get ideRemoteForbidden;

  /// IDE Remote Control dialog: the phone's link no longer exists on the server (HTTP 404 naming the link)
  ///
  /// In en, this message translates to:
  /// **'That phone is no longer linked. The list has been refreshed.'**
  String get ideRemoteLinkGone;

  /// IDE Remote Control dialog: the server has no Remote Control (HTTP 404 without a link)
  ///
  /// In en, this message translates to:
  /// **'Remote Control is not available on this AURA server.'**
  String get ideRemoteUnavailable;

  /// IDE Remote Control dialog: pairing refused because the account reached its linked-device limit (HTTP 409 too_many_links)
  ///
  /// In en, this message translates to:
  /// **'This account already has as many linked devices as it can. Unlink one, then try again.'**
  String get ideRemoteTooManyLinks;

  /// IDE Remote Control dialog: any other failure (server error, unexpected answer)
  ///
  /// In en, this message translates to:
  /// **'Remote Control could not do that. Try again.'**
  String get ideRemoteError;

  /// IDE Remote Control dialog: title of the confirmation shown before unlinking a phone
  ///
  /// In en, this message translates to:
  /// **'Unlink {phone}?'**
  String ideRemoteUnlinkTitle(String phone);

  /// IDE Remote Control dialog: body of the confirmation shown before unlinking a phone
  ///
  /// In en, this message translates to:
  /// **'{phone} will no longer reach this computer, and what this IDE shared with it is removed. To link it again, pair with a new key from the phone.'**
  String ideRemoteUnlinkBody(String phone);

  /// Tool chip: the call is running now
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get toolStateRunning;

  /// Tool chip: the reply ended before the call's result arrived
  ///
  /// In en, this message translates to:
  /// **'Not finished'**
  String get toolStateNotFinished;

  /// Tool chip: the call succeeded
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get toolStateDone;

  /// Tool chip: the call ran and failed
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get toolStateFailed;

  /// Tool chip: the server did not allow the call
  ///
  /// In en, this message translates to:
  /// **'Refused'**
  String get toolStateRefused;

  /// Tool chip: the call is held until the person approves it
  ///
  /// In en, this message translates to:
  /// **'Awaiting approval'**
  String get toolStateAwaitingApproval;

  /// What a screen reader says for a tool chip
  ///
  /// In en, this message translates to:
  /// **'{tool}, {state}'**
  String toolStateSemantics(String tool, String state);

  /// Why a tool call was refused: policy
  ///
  /// In en, this message translates to:
  /// **'Not allowed for your account'**
  String get toolRefusedPolicy;

  /// Why a tool call was refused: the daily limit; localTime is the same moment on this device's clock
  ///
  /// In en, this message translates to:
  /// **'Daily limit reached. Resets at 00:00 UTC ({localTime} your time)'**
  String toolRefusedDailyCap(String localTime);

  /// Settings row and page title: the tools AURA can use
  ///
  /// In en, this message translates to:
  /// **'Tools'**
  String get toolsTitle;

  /// Subtitle of the Settings Tools row
  ///
  /// In en, this message translates to:
  /// **'What AURA can use for you here'**
  String get settingsToolsSubtitle;

  /// Tools page: nothing is available
  ///
  /// In en, this message translates to:
  /// **'No tools here yet'**
  String get toolsEmptyTitle;

  /// Tools page: nothing is available
  ///
  /// In en, this message translates to:
  /// **'AURA has no tools it can use for you here right now.'**
  String get toolsEmptyMessage;

  /// Tools page: the list failed to load
  ///
  /// In en, this message translates to:
  /// **'Could not load the tools'**
  String get toolsLoadFailed;

  /// Tools page: retry button
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get toolsRetry;

  /// Tools page: this tool always asks for approval
  ///
  /// In en, this message translates to:
  /// **'Asks before it runs'**
  String get toolsAsksBeforeRunning;

  /// Tools page: approval only after third-party content was read
  ///
  /// In en, this message translates to:
  /// **'Asks when the chat used outside content'**
  String get toolsAsksOnOutsideContent;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Utilities'**
  String get toolCategoryUtility;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Knowledge'**
  String get toolCategoryKnowledge;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Memory'**
  String get toolCategoryMemory;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Productivity'**
  String get toolCategoryProductivity;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Communication'**
  String get toolCategoryCommunication;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Development'**
  String get toolCategoryDevelopment;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Data'**
  String get toolCategoryData;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'Media'**
  String get toolCategoryMedia;

  /// Tool category heading
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get toolCategorySystem;

  /// Tool category heading for a category this app version does not know
  ///
  /// In en, this message translates to:
  /// **'Other'**
  String get toolCategoryOther;

  /// Bell of the side menu, item of the rail and page title: what waits on the person, and updates
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get sideMenuInbox;

  /// Side menu and rail: Memory, Knowledge, Skills, Agents and Tools in one place
  ///
  /// In en, this message translates to:
  /// **'Library'**
  String get sideMenuLibrary;

  /// Screen reader label of the Inbox count in the side menu and rail
  ///
  /// In en, this message translates to:
  /// **'{count} waiting on you'**
  String inboxBadgeLabel(int count);

  /// Inbox: heading over what waits on the person, with how many
  ///
  /// In en, this message translates to:
  /// **'Needs you · {count}'**
  String inboxNeedsYou(int count);

  /// Inbox: nothing waits on the person
  ///
  /// In en, this message translates to:
  /// **'Nothing is waiting on you.'**
  String get inboxNothingNeedsYou;

  /// Inbox: heading over notifications (finished builds, decided approvals, alerts)
  ///
  /// In en, this message translates to:
  /// **'Updates'**
  String get inboxUpdates;

  /// Inbox: no notifications
  ///
  /// In en, this message translates to:
  /// **'No updates yet.'**
  String get inboxNoUpdates;

  /// Inbox: an approval asked in a chat
  ///
  /// In en, this message translates to:
  /// **'Chat'**
  String get inboxKindChat;

  /// Inbox: an approval asked in a code session
  ///
  /// In en, this message translates to:
  /// **'Code session'**
  String get inboxKindCode;

  /// Inbox: a build that waits on the person
  ///
  /// In en, this message translates to:
  /// **'Build'**
  String get inboxKindBuild;

  /// Inbox: approvals are decided on their own card in the chat or session, not here
  ///
  /// In en, this message translates to:
  /// **'Approve or deny each one on its card, where it was asked.'**
  String get inboxDecideWhereAsked;

  /// Inbox: button that opens the chat, session or build an item is about
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get inboxOpen;

  /// Inbox: row that opens the record of past approvals
  ///
  /// In en, this message translates to:
  /// **'Approval history'**
  String get inboxApprovalHistory;

  /// Inbox: subtitle of the approval history row
  ///
  /// In en, this message translates to:
  /// **'What AURA asked to do and what was decided'**
  String get inboxApprovalHistorySubtitle;

  /// Inbox: app bar action that marks every update read
  ///
  /// In en, this message translates to:
  /// **'Mark all as read'**
  String get inboxMarkAllRead;

  /// Inbox: app bar action that opens the notification switches and quiet hours
  ///
  /// In en, this message translates to:
  /// **'Notification settings'**
  String get inboxNotificationSettings;

  /// Library: tab with the person's custom agents
  ///
  /// In en, this message translates to:
  /// **'Agents'**
  String get libraryTabAgents;

  /// Code: button that offers a new session, a new build or describing a task by voice
  ///
  /// In en, this message translates to:
  /// **'New'**
  String get codeNew;

  /// Code: title of the sheet the New button opens
  ///
  /// In en, this message translates to:
  /// **'Start something new'**
  String get codeNewSheetTitle;

  /// Code New sheet: start a code session
  ///
  /// In en, this message translates to:
  /// **'Session'**
  String get codeNewSession;

  /// Code New sheet: where a session runs
  ///
  /// In en, this message translates to:
  /// **'On your computer or in the cloud'**
  String get codeNewSessionHint;

  /// Code New sheet: hand a whole job to the agent
  ///
  /// In en, this message translates to:
  /// **'Build'**
  String get codeNewBuild;

  /// Code New sheet: what a build is
  ///
  /// In en, this message translates to:
  /// **'Hand a whole job to the agent'**
  String get codeNewBuildHint;

  /// Code New sheet: describe a task by voice
  ///
  /// In en, this message translates to:
  /// **'Describe by voice'**
  String get codeNewVoice;

  /// Code New sheet: what describing by voice does
  ///
  /// In en, this message translates to:
  /// **'Say what you want built'**
  String get codeNewVoiceHint;

  /// Code: tab with builds, agent runs, changes and background work
  ///
  /// In en, this message translates to:
  /// **'Activity'**
  String get codeTabActivity;

  /// Code Activity filter: what is working or waiting on the person
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get codeActivityRunning;

  /// Code Activity filter: builds (agent tasks)
  ///
  /// In en, this message translates to:
  /// **'Builds'**
  String get codeActivityBuilds;

  /// Code Activity filter: pull requests, branches, commits and commands the Engineer made
  ///
  /// In en, this message translates to:
  /// **'Changes'**
  String get codeActivityChanges;

  /// Code Activity filter: background subtasks
  ///
  /// In en, this message translates to:
  /// **'Background'**
  String get codeActivityBackground;

  /// Settings: what the Account group holds
  ///
  /// In en, this message translates to:
  /// **'Profile, sign-in, permissions, delete account'**
  String get settingsAccountSubtitle;

  /// Settings group: workspace, team, plan and usage
  ///
  /// In en, this message translates to:
  /// **'Workspace and plan'**
  String get settingsGroupWorkspace;

  /// Settings: what the Workspace and plan group holds
  ///
  /// In en, this message translates to:
  /// **'Team, team chats, plan, usage'**
  String get settingsGroupWorkspaceSubtitle;

  /// Settings group: computers, GitHub, automations and the server
  ///
  /// In en, this message translates to:
  /// **'Connections'**
  String get settingsGroupConnections;

  /// Settings: what the Connections group holds
  ///
  /// In en, this message translates to:
  /// **'Computers, GitHub, Gmail, Drive, server'**
  String get settingsGroupConnectionsSubtitle;

  /// Settings: what the Code group holds
  ///
  /// In en, this message translates to:
  /// **'Engineer preferences, notification hours'**
  String get settingsGroupCodeSubtitle;

  /// Settings: what Appearance holds
  ///
  /// In en, this message translates to:
  /// **'Theme and language'**
  String get settingsGroupAppearanceSubtitle;

  /// Settings group: feedback, AURA status and the legal pages
  ///
  /// In en, this message translates to:
  /// **'Help and legal'**
  String get settingsGroupHelp;

  /// Settings: what the Help and legal group holds
  ///
  /// In en, this message translates to:
  /// **'Feedback, AURA status, version, terms, privacy'**
  String get settingsGroupHelpSubtitle;

  /// Settings Code group: the Code alerts and their quiet hours
  ///
  /// In en, this message translates to:
  /// **'Notifications and quiet hours'**
  String get settingsCodeNotifications;

  /// Settings Workspace and plan group: what Code used this period
  ///
  /// In en, this message translates to:
  /// **'Code usage'**
  String get settingsCodeUsageTitle;

  /// Desktop IDE activity bar: the Agent item, which opens the Agent panel (chats, tasks and approvals)
  ///
  /// In en, this message translates to:
  /// **'Agent'**
  String get ideActivityAgent;

  /// Desktop IDE activity bar: screen-reader label of Agent when its badge counts the approvals and tasks waiting for the person
  ///
  /// In en, this message translates to:
  /// **'Agent, {count, plural, =1{1 needs you} other{{count} need you}}'**
  String ideActivityAgentBadge(int count);

  /// Desktop IDE Agent panel: the tab listing the agent chats
  ///
  /// In en, this message translates to:
  /// **'Chats'**
  String get ideAgentTabChats;

  /// Desktop IDE Agent panel: the tab listing tasks, runs and background work
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get ideAgentTabTasks;

  /// Desktop IDE Agent panel: the tab listing what waits for the person's approval
  ///
  /// In en, this message translates to:
  /// **'Approvals'**
  String get ideAgentTabApprovals;

  /// Desktop IDE Agent panel: the Approvals tab while some approvals wait, with how many
  ///
  /// In en, this message translates to:
  /// **'Approvals · {count}'**
  String ideAgentTabApprovalsCount(int count);

  /// Desktop IDE Agent panel, Tasks tab: heading of the tasks and runs that wait for the person
  ///
  /// In en, this message translates to:
  /// **'Waiting on you'**
  String get ideAgentTasksWaiting;

  /// Desktop IDE Agent panel, Tasks tab: heading of the tasks, runs and background work still running
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get ideAgentTasksRunning;

  /// Desktop IDE Agent panel, Tasks tab: heading of the latest finished, failed or stopped work
  ///
  /// In en, this message translates to:
  /// **'Done recently'**
  String get ideAgentTasksDone;

  /// Desktop IDE Agent panel, Tasks tab: shown when the server lists nothing
  ///
  /// In en, this message translates to:
  /// **'No tasks, runs or background work yet.'**
  String get ideAgentTasksEmpty;

  /// Desktop IDE Agent panel, Tasks tab: link that opens the New project page
  ///
  /// In en, this message translates to:
  /// **'New task'**
  String get ideAgentTasksNew;

  /// Desktop IDE Agent panel, Tasks tab: heading of the daemon's isolated git worktrees, one per agent task (formerly Agent tasks in Source Control)
  ///
  /// In en, this message translates to:
  /// **'Task branches'**
  String get ideAgentTaskBranches;

  /// Desktop IDE Agent panel, Approvals tab: heading of the commands and file changes the daemon on this computer waits to run
  ///
  /// In en, this message translates to:
  /// **'On this computer'**
  String get ideApprovalsOnThisComputer;

  /// Desktop IDE Agent panel, Approvals tab: heading of the calls held in chats, approved on their card in the chat
  ///
  /// In en, this message translates to:
  /// **'In chats'**
  String get ideApprovalsInChats;

  /// Desktop IDE Agent panel, Approvals tab: shown when nothing waits
  ///
  /// In en, this message translates to:
  /// **'Nothing is waiting for your approval.'**
  String get ideApprovalsEmpty;

  /// Desktop IDE Agent panel, Approvals tab: link to the page of past approvals
  ///
  /// In en, this message translates to:
  /// **'Approval history'**
  String get ideApprovalsHistory;

  /// Desktop IDE title bar: the bell, and the title of the list it opens of what needs the person
  ///
  /// In en, this message translates to:
  /// **'Inbox'**
  String get ideInboxTitle;

  /// Desktop IDE title bar: tooltip and screen-reader label of the bell while something needs the person
  ///
  /// In en, this message translates to:
  /// **'Inbox, {count, plural, =1{1 needs you} other{{count} need you}}'**
  String ideInboxBadge(int count);

  /// Desktop IDE inbox: shown when nothing needs the person
  ///
  /// In en, this message translates to:
  /// **'Nothing needs you right now.'**
  String get ideInboxEmpty;

  /// Desktop IDE inbox: a command the daemon waits to run, and the folder it would run in
  ///
  /// In en, this message translates to:
  /// **'Run {command} in {project}'**
  String ideInboxRunCommand(String command, String project);

  /// Desktop IDE inbox: a command the daemon waits to run, when it names no folder
  ///
  /// In en, this message translates to:
  /// **'Run {command}'**
  String ideInboxRun(String command);

  /// Desktop IDE inbox: a call held in a chat, approved on its card there
  ///
  /// In en, this message translates to:
  /// **'From a chat'**
  String get ideInboxFromChat;

  /// Desktop IDE inbox: how many agent tasks wait for a plan review or an approval
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 task asks for you} other{{count} tasks ask for you}}'**
  String ideInboxTasksWaiting(int count);

  /// Desktop IDE inbox: button that opens the Agent panel on its Approvals tab
  ///
  /// In en, this message translates to:
  /// **'Open approvals'**
  String get ideInboxOpenApprovals;

  /// Desktop IDE inbox: heading of the update offer
  ///
  /// In en, this message translates to:
  /// **'Updates'**
  String get ideInboxUpdates;

  /// Desktop IDE View menu: opens the Agent panel (chats, tasks and approvals)
  ///
  /// In en, this message translates to:
  /// **'Agent'**
  String get ideMenuAgent;

  /// Desktop IDE command palette: opens the Agent panel
  ///
  /// In en, this message translates to:
  /// **'Show Agent Panel'**
  String get ideCmdShowAgentPanel;

  /// Desktop IDE command palette: opens the Agent panel on its Approvals tab
  ///
  /// In en, this message translates to:
  /// **'Show Approvals'**
  String get ideCmdShowApprovals;

  /// Desktop IDE Settings: link under the categories to every account setting
  ///
  /// In en, this message translates to:
  /// **'More in account settings'**
  String get ideSettingsMoreInAccount;

  /// Desktop IDE Settings, Account: heading of the GitHub, remote control and daemon rows
  ///
  /// In en, this message translates to:
  /// **'Connections'**
  String get ideSettingsConnections;

  /// Chat: name for the assistant when it picks the agent for each message itself (ADR-079); also fills the composer hint, e.g. Ask AURA anything
  ///
  /// In en, this message translates to:
  /// **'AURA'**
  String get chatPersonaAuto;

  /// Chat reply: after the name of the agent that answered, the other agents that helped with parts of the request (ADR-079)
  ///
  /// In en, this message translates to:
  /// **'with help from {names}'**
  String chatAgentHelpedBy(String names);

  /// Chat composer: the + button on the left of the message box that opens Attach image and Add a document
  ///
  /// In en, this message translates to:
  /// **'Add photos, files and more'**
  String get chatAddMenuTooltip;

  /// Chat composer: chip above the message box (before the first message) that opens Knowledge, Memory, Tools and Plan
  ///
  /// In en, this message translates to:
  /// **'Sources & tools'**
  String get chatSourcesChip;

  /// Chat composer: chip above the message box, and the row in Chat settings, for choosing the GitHub repository for engineering work
  ///
  /// In en, this message translates to:
  /// **'Repository'**
  String get chatRepoChip;

  /// Chat composer: tooltip of the Repository chip
  ///
  /// In en, this message translates to:
  /// **'Choose the repository for engineering work'**
  String get chatRepoChipTooltip;

  /// Chat: title of the sheet for choosing this chat's GitHub repository
  ///
  /// In en, this message translates to:
  /// **'Choose a repository'**
  String get chatRepoSheetTitle;

  /// Chat: note under the title of the repository sheet
  ///
  /// In en, this message translates to:
  /// **'Used when AURA hands work to the Engineer.'**
  String get chatRepoSheetNote;

  /// Chat: the repository sheet's first option, and the Chat settings value when none is chosen
  ///
  /// In en, this message translates to:
  /// **'No repository'**
  String get chatRepoNone;

  /// Composer slash menu: entry that opens the model choice
  ///
  /// In en, this message translates to:
  /// **'Model'**
  String get chatSlashModel;

  /// Composer slash menu: entry that opens Chat settings (Knowledge, Memory, Tools)
  ///
  /// In en, this message translates to:
  /// **'Sources & tools'**
  String get chatSlashSources;

  /// Composer slash menu: entry that opens the repository choice
  ///
  /// In en, this message translates to:
  /// **'Repository'**
  String get chatSlashRepo;

  /// Chat step message: a command is running now
  ///
  /// In en, this message translates to:
  /// **'Running a command'**
  String get chatStepRunningCommand;

  /// Chat step message: a command finished
  ///
  /// In en, this message translates to:
  /// **'Ran a command'**
  String get chatStepRanCommand;

  /// Chat step message: a command failed
  ///
  /// In en, this message translates to:
  /// **'A command failed'**
  String get chatStepCommandFailed;

  /// Chat step message: a new file is being written now
  ///
  /// In en, this message translates to:
  /// **'Creating a file'**
  String get chatStepCreatingFile;

  /// Chat step message: a new file was written
  ///
  /// In en, this message translates to:
  /// **'Created a file'**
  String get chatStepCreatedFile;

  /// Chat step message: a file is being changed now
  ///
  /// In en, this message translates to:
  /// **'Editing a file'**
  String get chatStepEditingFile;

  /// Chat step message: a file was changed
  ///
  /// In en, this message translates to:
  /// **'Edited a file'**
  String get chatStepEditedFile;

  /// Chat step message: writing or changing a file failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t change a file'**
  String get chatStepFileFailed;

  /// Chat step message: a web search is running now
  ///
  /// In en, this message translates to:
  /// **'Searching the web'**
  String get chatStepSearchingWeb;

  /// Chat step message: a web search finished
  ///
  /// In en, this message translates to:
  /// **'Searched the web'**
  String get chatStepSearchedWeb;

  /// Chat step message: a web page is being read now
  ///
  /// In en, this message translates to:
  /// **'Reading a page'**
  String get chatStepReadingPage;

  /// Chat step message: a web page was read
  ///
  /// In en, this message translates to:
  /// **'Read a page'**
  String get chatStepReadPage;

  /// Chat step message: reading a web page failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t read a page'**
  String get chatStepReadPageFailed;

  /// Chat reply: link under the opened steps that folds them again
  ///
  /// In en, this message translates to:
  /// **'Hide steps'**
  String get chatStepsHide;

  /// Chat step message: button on a finished file edit that shows its change
  ///
  /// In en, this message translates to:
  /// **'Open the change'**
  String get chatStepOpenChange;

  /// Chat reply: the line the finished steps fold into when the answer is ready; tap to open them
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Worked through 1 step in {seconds} s} other{Worked through {count} steps in {seconds} s}}'**
  String chatStepsWorkedThrough(int count, String seconds);

  /// Chat reply: header of the card that keeps failed or blocked steps in view after the steps fold
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 step needs a look} other{{count} steps need a look}}'**
  String chatStepsNeedLook(int count);

  /// Chat reply: header of the card listing the files the Engineer changed
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file changed} other{{count} files changed}}'**
  String chatFilesChangedCount(int count);

  /// Files changed card: badge on a file the Engineer created
  ///
  /// In en, this message translates to:
  /// **'New'**
  String get chatFileNew;

  /// Files changed card: button that shows every change in one sheet
  ///
  /// In en, this message translates to:
  /// **'Open changes'**
  String get chatOpenChanges;

  /// Chat: floating button shown when scrolled up while AURA works; goes to the newest message
  ///
  /// In en, this message translates to:
  /// **'Latest'**
  String get chatJumpToLatest;

  /// Chat: screen-reader hint and tooltip of the Latest button
  ///
  /// In en, this message translates to:
  /// **'Go to the newest message'**
  String get chatJumpToLatestHint;

  /// Chat reply: added after the agent's name on the reply that carries on a turn once the person approved its held calls (starts with a separator)
  ///
  /// In en, this message translates to:
  /// **' · after your approval'**
  String get chatAfterYourApproval;

  /// Chat reply: line on a reply whose held calls the person approved; the work went on in the next reply
  ///
  /// In en, this message translates to:
  /// **'You approved this, and the work continued below.'**
  String get chatApprovedContinuedBelow;

  /// Chat reply: the folded steps line when the only step was a search of the person's documents and the answer used one
  ///
  /// In en, this message translates to:
  /// **'Searched your documents · {seconds} s'**
  String chatStepsSearchedDocuments(String seconds);

  /// Chat reply: the folded steps line while the plan's calls wait for the person's approval
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Planned 1 step · waiting for your OK} other{Planned {count} steps · waiting for your OK}}'**
  String chatStepsPlannedWaiting(int count);

  /// Chat: note when the server left out tools whose output is private because no eligible model may receive it (degraded reason private_tools_skipped)
  ///
  /// In en, this message translates to:
  /// **'This answer didn\'t read your files or use tools, because no model on this server is allowed to see private content yet.'**
  String get chatTurnPrivateToolsSkipped;

  /// Generated file card: button that opens the file
  ///
  /// In en, this message translates to:
  /// **'Open'**
  String get generatedFileOpen;

  /// Generated file card: button that saves the file to the device
  ///
  /// In en, this message translates to:
  /// **'Download'**
  String get generatedFileDownload;

  /// Generated file card: tooltip of the menu with Report and Delete
  ///
  /// In en, this message translates to:
  /// **'More options'**
  String get generatedFileMore;

  /// Badge on an image the image model made
  ///
  /// In en, this message translates to:
  /// **'AI-made'**
  String get generatedFileAiMade;

  /// Generated file card: how many pages a document has
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 page} other{{count} pages}}'**
  String generatedFilePages(int count);

  /// Snackbar: a made file could not be downloaded
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t download {name}. Try again.'**
  String generatedFileDownloadFailed(String name);

  /// Snackbar: a made file could not be opened
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t open {name}. Try again.'**
  String generatedFileOpenFailed(String name);

  /// Snackbar: no app on the device could open the downloaded file
  ///
  /// In en, this message translates to:
  /// **'Nothing on this device opens {name}. Use Download instead.'**
  String generatedFileNoApp(String name);

  /// Generated file card and snackbar: the file is no longer on the server
  ///
  /// In en, this message translates to:
  /// **'This file was deleted or has expired.'**
  String get generatedFileGone;

  /// Snackbar after a made file was saved
  ///
  /// In en, this message translates to:
  /// **'Saved {name}'**
  String generatedFileSaved(String name);

  /// Video card: play button label for screen readers
  ///
  /// In en, this message translates to:
  /// **'Play video'**
  String get generatedFilePlayVideo;

  /// Video card: the video could not be played in the app
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t play this video. Use Download instead.'**
  String get generatedFileVideoFailed;

  /// CSV preview sheet: the file has no rows
  ///
  /// In en, this message translates to:
  /// **'This sheet is empty.'**
  String get generatedFileCsvEmpty;

  /// CSV preview sheet: only the first rows are shown
  ///
  /// In en, this message translates to:
  /// **'Showing the first {count} rows. Download the file to see all of it.'**
  String generatedFileCsvFirstRows(int count);

  /// Preview sheet and image view: close button
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get generatedFileClose;

  /// Image view: asks AURA for another version of this image
  ///
  /// In en, this message translates to:
  /// **'Make another'**
  String get generatedImageMakeAnother;

  /// The chat message sent by Make another
  ///
  /// In en, this message translates to:
  /// **'Make another version of {name}'**
  String generatedImageMakeAnotherPrompt(String name);

  /// Image view and card menu: report a made image
  ///
  /// In en, this message translates to:
  /// **'Report image'**
  String get generatedImageReport;

  /// Image view and card menu: delete a made image
  ///
  /// In en, this message translates to:
  /// **'Delete image'**
  String get generatedImageDelete;

  /// Generated file card menu: report a made file
  ///
  /// In en, this message translates to:
  /// **'Report'**
  String get generatedFileReport;

  /// Generated file card menu: delete a made file
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get generatedFileDelete;

  /// Report dialog title
  ///
  /// In en, this message translates to:
  /// **'Report {name}'**
  String generatedFileReportTitle(String name);

  /// Report dialog text
  ///
  /// In en, this message translates to:
  /// **'Tell us what\'s wrong with it, if you like. We read every report.'**
  String get generatedFileReportBody;

  /// Report dialog: hint of the reason field
  ///
  /// In en, this message translates to:
  /// **'Reason (optional)'**
  String get generatedFileReportHint;

  /// Report dialog: confirm button
  ///
  /// In en, this message translates to:
  /// **'Send report'**
  String get generatedFileReportSend;

  /// Snackbar after a report was sent
  ///
  /// In en, this message translates to:
  /// **'Thanks. We\'ll look at it.'**
  String get generatedFileReportSent;

  /// Snackbar: the report could not be sent
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t send the report. Try again.'**
  String get generatedFileReportFailed;

  /// Report and delete dialogs: cancel button
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get generatedFileCancel;

  /// Delete dialog title
  ///
  /// In en, this message translates to:
  /// **'Delete {name}?'**
  String generatedFileDeleteTitle(String name);

  /// Delete dialog text
  ///
  /// In en, this message translates to:
  /// **'It goes from this chat and from My files. This can\'t be undone.'**
  String get generatedFileDeleteBody;

  /// Snackbar after a made file was deleted
  ///
  /// In en, this message translates to:
  /// **'Deleted {name}'**
  String generatedFileDeleted(String name);

  /// Snackbar: a made file could not be deleted
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t delete {name}. Try again.'**
  String generatedFileDeleteFailed(String name);

  /// Library tab and page: every file AURA made for the person
  ///
  /// In en, this message translates to:
  /// **'My files'**
  String get myFilesTitle;

  /// My files: storage bar label, sizes like '312 MB' and '1 GB'
  ///
  /// In en, this message translates to:
  /// **'{used} of {allowed} used'**
  String myFilesStorage(String used, String allowed);

  /// My files: storage label when the server sends no allowance
  ///
  /// In en, this message translates to:
  /// **'{used} used'**
  String myFilesStorageUsed(String used);

  /// My files: what was made this month
  ///
  /// In en, this message translates to:
  /// **'This month: {files} files, {images} images, {videos} videos made'**
  String myFilesMonth(int files, int images, int videos);

  /// My files: how long the person's plan keeps files
  ///
  /// In en, this message translates to:
  /// **'{days, plural, =1{Files are removed after 1 day on your plan.} other{Files are removed after {days} days on your plan.}}'**
  String myFilesRetention(int days);

  /// My files filter chip
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get myFilesFilterAll;

  /// My files filter chip: images and charts
  ///
  /// In en, this message translates to:
  /// **'Images'**
  String get myFilesFilterImages;

  /// My files filter chip
  ///
  /// In en, this message translates to:
  /// **'Videos'**
  String get myFilesFilterVideos;

  /// My files filter chip: documents and text files
  ///
  /// In en, this message translates to:
  /// **'Documents'**
  String get myFilesFilterDocuments;

  /// My files filter chip: spreadsheets and CSV
  ///
  /// In en, this message translates to:
  /// **'Sheets'**
  String get myFilesFilterSheets;

  /// My files: empty state title
  ///
  /// In en, this message translates to:
  /// **'No files yet'**
  String get myFilesEmptyTitle;

  /// My files: empty state text
  ///
  /// In en, this message translates to:
  /// **'Documents, sheets, charts, images and videos AURA makes for you in chat show up here.'**
  String get myFilesEmptyMessage;

  /// My files: a filter shows nothing
  ///
  /// In en, this message translates to:
  /// **'No files of this kind yet.'**
  String get myFilesEmptyFiltered;

  /// My files: the list could not be loaded
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load your files.'**
  String get myFilesLoadFailed;

  /// My files: retry button
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get myFilesRetry;

  /// My files: loads the next page
  ///
  /// In en, this message translates to:
  /// **'Load more'**
  String get myFilesLoadMore;

  /// My files: tooltip of a row's menu
  ///
  /// In en, this message translates to:
  /// **'Actions for {name}'**
  String myFilesRowActions(String name);

  /// Chat + menu: starts a message asking for an image
  ///
  /// In en, this message translates to:
  /// **'Create an image'**
  String get chatCreateImage;

  /// Text the + menu's Create image puts in the message box (ends with a space; the person finishes it)
  ///
  /// In en, this message translates to:
  /// **'Create an image of '**
  String get chatCreateImagePrefix;

  /// Chat + menu and the files sheet: attach a file that stays in this chat for every answer (ADR-082)
  ///
  /// In en, this message translates to:
  /// **'Attach file'**
  String get chatAttachFile;

  /// Title of the sheet listing the files attached to this chat
  ///
  /// In en, this message translates to:
  /// **'Files in this chat'**
  String get chatFilesTitle;

  /// Chat header button: how many files the chat holds
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 file} other{{count} files}}'**
  String chatFilesCount(int count);

  /// Files sheet: files held out of the most the chat may hold
  ///
  /// In en, this message translates to:
  /// **'{count} of {max}'**
  String chatFilesOfMax(int count, int max);

  /// Files sheet: how full the chat's room for files is
  ///
  /// In en, this message translates to:
  /// **'Files use {percent}% of the room set aside for them in each answer.'**
  String chatFilesRoom(int percent);

  /// Files sheet: this file goes into every answer whole
  ///
  /// In en, this message translates to:
  /// **'Read whole'**
  String get chatFileModeWhole;

  /// Files sheet: this file goes in as its opening and the parts that match the question
  ///
  /// In en, this message translates to:
  /// **'Read in parts: too long to read whole'**
  String get chatFileModeParts;

  /// Files sheet: the chat's room for files is full and this file does not fit
  ///
  /// In en, this message translates to:
  /// **'Doesn\'t fit right now: remove another file to make room'**
  String get chatFileModeLeftOut;

  /// Files sheet: switch that copies the file to Knowledge for all chats
  ///
  /// In en, this message translates to:
  /// **'Also save to Knowledge'**
  String get chatFileAlsoKnowledge;

  /// Files sheet: the file has been copied to Knowledge
  ///
  /// In en, this message translates to:
  /// **'Saved to Knowledge'**
  String get chatFileSavedToKnowledge;

  /// Files sheet: retention and privacy note
  ///
  /// In en, this message translates to:
  /// **'Files stay until you remove them or delete this chat. Only models allowed to see private content read them.'**
  String get chatFilesPrivacyNote;

  /// Files sheet: tooltip of the remove button
  ///
  /// In en, this message translates to:
  /// **'Remove {name}'**
  String chatFileRemove(String name);

  /// Files sheet: removing a file failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t remove {name}. Try again.'**
  String chatFileRemoveFailed(String name);

  /// Files sheet: saving a file to Knowledge failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t save {name} to Knowledge. Try again.'**
  String chatFileKnowledgeFailed(String name);

  /// Chip above the message box while a file is being read
  ///
  /// In en, this message translates to:
  /// **'{name} · reading…'**
  String chatFileReading(String name);

  /// Attaching a file that is too large
  ///
  /// In en, this message translates to:
  /// **'{name} is over {size} MB. Split it or send a smaller copy.'**
  String chatFileTooLarge(String name, int size);

  /// Attaching a file to a chat that is full
  ///
  /// In en, this message translates to:
  /// **'This chat holds as many files as it can. Remove one to add another.'**
  String get chatFilesFull;

  /// Attaching a file when the plan's storage is full
  ///
  /// In en, this message translates to:
  /// **'Your plan\'s storage is full. Remove files or documents to add more.'**
  String get chatFilesStorageFull;

  /// Attaching a file no text could be read from
  ///
  /// In en, this message translates to:
  /// **'No text could be read from {name}. Attach PDF, Word, Excel, CSV, slides, text, code or an image with text.'**
  String chatFileUnreadable(String name);

  /// Attaching a file failed for another reason
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t attach {name}. Try again.'**
  String chatFileAttachFailed(String name);

  /// Under an answer: the chat's files were read
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Read the file in this chat} other{Read {count} files in this chat}}'**
  String chatTurnFilesRead(int count);

  /// Under an answer: the chat's files were read, some only in parts
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Read part of the file in this chat: it\'s too long to read whole} other{Read {count} files in this chat, some in parts}}'**
  String chatTurnFilesReadSomeInParts(int count);

  /// Under an answer: no file fitted the room
  ///
  /// In en, this message translates to:
  /// **'This chat\'s files didn\'t fit in this answer. Remove one to make room.'**
  String get chatTurnFilesNoRoom;

  /// Under an answer: the chat's files were left out because no private-content model was available
  ///
  /// In en, this message translates to:
  /// **'Your files weren\'t read this time: no model allowed to see private content is free right now. Ask again in a few minutes.'**
  String get chatTurnFilesSkipped;

  /// Chat top bar: the context meter's label; how full the last reply's context was
  ///
  /// In en, this message translates to:
  /// **'Context {percent}% full'**
  String chatContextMeterTooltip(int percent);

  /// Context sheet: title
  ///
  /// In en, this message translates to:
  /// **'Context window'**
  String get chatContextTitle;

  /// Context sheet: how much of the prompt budget the last reply used; used and budget are short counts like 26.2k
  ///
  /// In en, this message translates to:
  /// **'{used} of {budget} tokens used · {percent}%'**
  String chatContextUsedOf(String used, String budget, int percent);

  /// Context sheet: part of the context, the assistant's instructions
  ///
  /// In en, this message translates to:
  /// **'Instructions'**
  String get chatContextPartInstructions;

  /// Context sheet: part of the context, files attached to this chat
  ///
  /// In en, this message translates to:
  /// **'Files in this chat'**
  String get chatContextPartFiles;

  /// Context sheet: part of the context, retrieved knowledge
  ///
  /// In en, this message translates to:
  /// **'Knowledge'**
  String get chatContextPartKnowledge;

  /// Context sheet: part of the context, remembered facts
  ///
  /// In en, this message translates to:
  /// **'Memory'**
  String get chatContextPartMemory;

  /// Context sheet: part of the context, tool output
  ///
  /// In en, this message translates to:
  /// **'Tool results'**
  String get chatContextPartTools;

  /// Context sheet: part of the context, the messages kept in full and the new one
  ///
  /// In en, this message translates to:
  /// **'Conversation'**
  String get chatContextPartConversation;

  /// Context sheet: part of the context, the summary of older messages
  ///
  /// In en, this message translates to:
  /// **'Summary of earlier messages'**
  String get chatContextPartSummary;

  /// Context sheet: how many recent messages the model saw word for word
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =0{No earlier messages are in full.} =1{The last message is in full.} other{The last {count} messages are in full.}}'**
  String chatContextHistoryKept(int count);

  /// Context sheet: older messages were summarized
  ///
  /// In en, this message translates to:
  /// **'Earlier ones are in a summary.'**
  String get chatContextHistorySummarized;

  /// Context sheet: messages in neither the prompt nor the summary
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 older message was left out.} other{{count} older messages were left out.}}'**
  String chatContextHistoryLeftOut(int count);

  /// Context sheet: the model's whole window and the room kept for the answer; short counts like 32k
  ///
  /// In en, this message translates to:
  /// **'The model has a {window} window, and {reserve} stays free for the reply.'**
  String chatContextWindowNote(String window, String reserve);

  /// Context sheet: where the figures come from and which model answered
  ///
  /// In en, this message translates to:
  /// **'Measured on the last reply · {model}'**
  String chatContextMeasured(String model);

  /// Context sheet: close button
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get chatContextClose;

  /// Context sheet: button that starts a new chat with an empty context
  ///
  /// In en, this message translates to:
  /// **'Start a new chat'**
  String get chatContextNewChat;

  /// Context warning above the message box: button that starts a new chat
  ///
  /// In en, this message translates to:
  /// **'New chat'**
  String get chatContextNewChatShort;

  /// Context warning above the message box: title
  ///
  /// In en, this message translates to:
  /// **'This chat\'s context is {percent}% full'**
  String chatContextWarningTitle(int percent);

  /// Context warning above the message box: what being full means
  ///
  /// In en, this message translates to:
  /// **'Earlier messages are summarized or left out to make room. A new chat starts empty.'**
  String get chatContextWarningBody;

  /// Context warning: a rough count of what the typed message adds; tokens is a short count like 1.2k
  ///
  /// In en, this message translates to:
  /// **'Your draft adds about {tokens} tokens.'**
  String chatContextDraftAdds(String tokens);

  /// Account usage: the current clock hour's allowance
  ///
  /// In en, this message translates to:
  /// **'This hour'**
  String get usageWindowHour;

  /// Account usage: today's allowance
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get usageWindowDay;

  /// Account usage: this month's allowance
  ///
  /// In en, this message translates to:
  /// **'This month'**
  String get usageWindowMonth;

  /// Account usage: when an hour's or a day's allowance comes back; time is a local clock time
  ///
  /// In en, this message translates to:
  /// **'Refills at {time}'**
  String usageWindowRefills(String time);

  /// Account usage: how the hourly limit relates to the day
  ///
  /// In en, this message translates to:
  /// **'One hour can use up to {hour} of today\'s {day} messages. What an hour leaves unused stays in today\'s total.'**
  String usageHourShareNote(int hour, int day);

  /// When used messages/tokens come back within the day: 'They come back at 3:00 PM.'
  ///
  /// In en, this message translates to:
  /// **'at {time}'**
  String failurePlanLimitAtTime(String time);

  /// 402 plan_limit, messages, hourly window
  ///
  /// In en, this message translates to:
  /// **'You\'ve used this hour\'s messages'**
  String get failureMessagesHourTitle;

  /// 402 plan_limit, messages, hourly window; {when} is failurePlanLimitAtTime
  ///
  /// In en, this message translates to:
  /// **'Your plan lets one hour use part of the day\'s messages. More come back {when}, and the rest of today\'s messages are still there.'**
  String failureMessagesHourMessage(String when);

  /// 402 plan_limit, messages, daily window
  ///
  /// In en, this message translates to:
  /// **'You\'ve used today\'s messages'**
  String get failureMessagesDayTitle;

  /// 402 plan_limit, messages, daily window
  ///
  /// In en, this message translates to:
  /// **'More come back {when}. You can still read your chats and open your files.'**
  String failureMessagesDayMessage(String when);

  /// 402 plan_limit, tokens, hourly window (per member)
  ///
  /// In en, this message translates to:
  /// **'You\'ve used this hour\'s tokens'**
  String get failureTokensHourTitle;

  /// 402 plan_limit, tokens, hourly window
  ///
  /// In en, this message translates to:
  /// **'Your plan lets one hour use part of the day\'s tokens. More come back {when}.'**
  String failureTokensHourMessage(String when);

  /// 402 plan_limit, tokens, daily window (per member)
  ///
  /// In en, this message translates to:
  /// **'You\'ve used today\'s tokens'**
  String get failureTokensDayTitle;

  /// 402 plan_limit, tokens, daily window
  ///
  /// In en, this message translates to:
  /// **'You have used all the tokens this plan gives each member for today. They come back {when}. Upgrade the plan to raise the limit.'**
  String failureTokensDayMessage(String when);

  /// Heading over the cards of what an answer read (2026-12-20)
  ///
  /// In en, this message translates to:
  /// **'Sources'**
  String get chatSourcesTitle;

  /// Button that opens the sources the answer read but did not use
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 more read, not used} other{{count} more read, not used}}'**
  String chatSourcesMoreUnused(int count);

  /// Button that opens the sources the answer read, when it used none of them
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 source read, not used} other{{count} sources read, not used}}'**
  String chatSourcesOnlyUnused(int count);

  /// Button that folds the unused sources again
  ///
  /// In en, this message translates to:
  /// **'Hide the sources not used'**
  String get chatSourcesHideUnused;

  /// Source card: title of an attached file whose name is unknown
  ///
  /// In en, this message translates to:
  /// **'Attached file'**
  String get chatSourceAttachedFile;

  /// Source card: the line under a file attached to the chat
  ///
  /// In en, this message translates to:
  /// **'Attached to this chat'**
  String get chatSourceAttachedToChat;

  /// Source card: the file went into the answer whole
  ///
  /// In en, this message translates to:
  /// **'read whole'**
  String get chatSourceReadWhole;

  /// Source card: the file went in as its opening and matching parts
  ///
  /// In en, this message translates to:
  /// **'read in parts'**
  String get chatSourceReadParts;

  /// Source card: title of a knowledge document with no title
  ///
  /// In en, this message translates to:
  /// **'Document'**
  String get chatSourceDocument;

  /// Source card: the passage came from the person's own Knowledge
  ///
  /// In en, this message translates to:
  /// **'Your knowledge'**
  String get chatSourceKnowledge;

  /// Source card: the passage came from AURA's public library
  ///
  /// In en, this message translates to:
  /// **'Public library'**
  String get chatSourcePublicLibrary;

  /// Source card: the passage came from a web page
  ///
  /// In en, this message translates to:
  /// **'Web page'**
  String get chatSourceWeb;

  /// Source card: text the app sent with the question
  ///
  /// In en, this message translates to:
  /// **'Sent with the request'**
  String get chatSourceFromRequest;

  /// Row under an answer, and the sheet it opens, with facts about how the answer was made
  ///
  /// In en, this message translates to:
  /// **'About this answer'**
  String get chatAboutTitle;

  /// About this answer row: how many of the chat's files the answer read
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Read 1 file} other{Read {count} files}}'**
  String chatAboutReadFilesShort(int count);

  /// About this answer sheet: title of the files line
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Read 1 file from this chat} other{Read {count} files from this chat}}'**
  String chatAboutReadFilesTitle(int count);

  /// About this answer sheet: a file read as its opening and matching parts
  ///
  /// In en, this message translates to:
  /// **'{name} (in parts)'**
  String chatAboutFileInParts(String name);

  /// About this answer row: a backup model answered
  ///
  /// In en, this message translates to:
  /// **'Backup model'**
  String get chatAboutBackupShort;

  /// About this answer sheet: title of the backup model line
  ///
  /// In en, this message translates to:
  /// **'A backup model answered'**
  String get chatAboutBackupTitle;

  /// About this answer sheet: why a backup model answered
  ///
  /// In en, this message translates to:
  /// **'Your usual model didn\'t respond, so AURA used another one.'**
  String get chatAboutBackupText;

  /// About this answer row and sheet: the answer read untrusted content, so actions wait for the person
  ///
  /// In en, this message translates to:
  /// **'Actions need your OK'**
  String get chatAboutActionsShort;

  /// About this answer sheet: title of the untrusted content line
  ///
  /// In en, this message translates to:
  /// **'Actions need your OK'**
  String get chatAboutActionsTitle;

  /// About this answer row and sheet: the turn ran in a reduced mode for a reason with no line of its own
  ///
  /// In en, this message translates to:
  /// **'Reduced mode'**
  String get chatAboutReducedShort;

  /// Permission mode name: today's behaviour, asks before anything held
  ///
  /// In en, this message translates to:
  /// **'Ask first'**
  String get permModeAsk;

  /// Permission mode name: approve the plan once, its steps run
  ///
  /// In en, this message translates to:
  /// **'Approve the plan'**
  String get permModePlan;

  /// Permission mode name: file edits in the workspace run without asking
  ///
  /// In en, this message translates to:
  /// **'Accept edits'**
  String get permModeEdits;

  /// Permission mode name: everything runs except deny/ask rules and the always-asks list
  ///
  /// In en, this message translates to:
  /// **'Auto'**
  String get permModeAuto;

  /// Mode sheet: one-line description of Ask first
  ///
  /// In en, this message translates to:
  /// **'Asks before anything that needs your OK'**
  String get permModeAskDesc;

  /// Mode sheet: one-line description of Approve the plan
  ///
  /// In en, this message translates to:
  /// **'You approve the plan once, the steps run'**
  String get permModePlanDesc;

  /// Mode sheet: one-line description of Accept edits
  ///
  /// In en, this message translates to:
  /// **'File edits in this workspace run without asking'**
  String get permModeEditsDesc;

  /// Mode sheet: one-line description of Auto
  ///
  /// In en, this message translates to:
  /// **'Runs everything except what always asks'**
  String get permModeAutoDesc;

  /// Mode sheet title, opened from the chip beside the message box
  ///
  /// In en, this message translates to:
  /// **'Permission mode'**
  String get permModeSheetTitle;

  /// Mode sheet: what the choice covers
  ///
  /// In en, this message translates to:
  /// **'For this chat only. Settings holds the default for new chats.'**
  String get permModeSheetIntro;

  /// Mode sheet / Settings: Auto mode and Always rules need a paid plan
  ///
  /// In en, this message translates to:
  /// **'Pro and Team'**
  String get permModeProTeam;

  /// Composer chip tooltip and screen-reader label
  ///
  /// In en, this message translates to:
  /// **'Permission mode: {mode}'**
  String permModeChipTooltip(String mode);

  /// Approval card: run this call once, as before
  ///
  /// In en, this message translates to:
  /// **'Allow once'**
  String get permAllowOnce;

  /// Approval card: run and save a rule for this chat with the pattern shown
  ///
  /// In en, this message translates to:
  /// **'Allow for this chat'**
  String get permAllowChat;

  /// Approval card: run and save a rule for this agent (Pro and Team)
  ///
  /// In en, this message translates to:
  /// **'Always allow'**
  String get permAlwaysAllow;

  /// Approval card: skip the call
  ///
  /// In en, this message translates to:
  /// **'Deny'**
  String get permDeny;

  /// Approval card: write a note that changes AURA's plan (the plan feedback field)
  ///
  /// In en, this message translates to:
  /// **'Deny and explain'**
  String get permDenyExplain;

  /// Approval card: why AURA is asking
  ///
  /// In en, this message translates to:
  /// **'Not covered by your rules for this chat.'**
  String get permNotCovered;

  /// Approval card and Settings: a call on the always-asks list
  ///
  /// In en, this message translates to:
  /// **'AURA always asks for this. Rules can\'t skip it.'**
  String get permLockNote;

  /// Approval card with several calls: per-row switch that saves a chat rule for that call
  ///
  /// In en, this message translates to:
  /// **'Remember for this chat'**
  String get permRememberForChat;

  /// Approval card: screen-reader text naming the rule a remembered answer saves
  ///
  /// In en, this message translates to:
  /// **'Saves the rule {rule}'**
  String permRuleWillSave(String rule);

  /// Plan card title with the request it plans
  ///
  /// In en, this message translates to:
  /// **'Plan for: {goal}'**
  String permPlanFor(String goal);

  /// Plan card title when the request is not known
  ///
  /// In en, this message translates to:
  /// **'Plan to approve'**
  String get permPlanTitle;

  /// Plan card: this step runs once the plan is approved
  ///
  /// In en, this message translates to:
  /// **'Runs'**
  String get permPlanRuns;

  /// Plan card: this step will still ask (always-asks list)
  ///
  /// In en, this message translates to:
  /// **'Asks'**
  String get permPlanAsks;

  /// Plan card primary button
  ///
  /// In en, this message translates to:
  /// **'Approve plan and run'**
  String get permPlanApprove;

  /// Plan card: open the plan feedback field
  ///
  /// In en, this message translates to:
  /// **'Change plan'**
  String get permPlanChange;

  /// Banner over the composer while a turn runs in a mode other than Ask first
  ///
  /// In en, this message translates to:
  /// **'Running on your approval'**
  String get permRunningBanner;

  /// Running banner second line
  ///
  /// In en, this message translates to:
  /// **'Mode: {mode}'**
  String permRunningMode(String mode);

  /// Running banner: stop the turn
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get permStop;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Private content leaving AURA'**
  String get permLockPrivateContent;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Money'**
  String get permLockMoney;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Deleting'**
  String get permLockDelete;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Sending outside AURA'**
  String get permLockOutside;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Deploys and live systems'**
  String get permLockDeploy;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Your computer from a phone or the web'**
  String get permLockRemoteDevice;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Secrets'**
  String get permLockSecret;

  /// Always-asks reason
  ///
  /// In en, this message translates to:
  /// **'Operator rules that say confirm'**
  String get permLockOperatorRule;

  /// Always-asks reason this app does not know
  ///
  /// In en, this message translates to:
  /// **'Always asks'**
  String get permLockOther;

  /// Settings page title
  ///
  /// In en, this message translates to:
  /// **'Permissions'**
  String get permTitle;

  /// Settings row subtitle
  ///
  /// In en, this message translates to:
  /// **'Modes, saved rules and what ran'**
  String get permTileSubtitle;

  /// Settings: default mode heading
  ///
  /// In en, this message translates to:
  /// **'Default mode'**
  String get permDefaultMode;

  /// Settings: default mode explanation
  ///
  /// In en, this message translates to:
  /// **'New chats start in this mode. Each chat can change it from the chip beside the message box.'**
  String get permDefaultModeIntro;

  /// Snackbar
  ///
  /// In en, this message translates to:
  /// **'Default mode saved'**
  String get permDefaultModeSaved;

  /// Settings: rules heading
  ///
  /// In en, this message translates to:
  /// **'Rules'**
  String get permRulesTitle;

  /// Settings: allow rules group
  ///
  /// In en, this message translates to:
  /// **'Allow'**
  String get permAllowHeader;

  /// Settings: ask rules group
  ///
  /// In en, this message translates to:
  /// **'Ask'**
  String get permAskHeader;

  /// Settings: deny rules group
  ///
  /// In en, this message translates to:
  /// **'Deny'**
  String get permDenyHeader;

  /// Settings: no rules
  ///
  /// In en, this message translates to:
  /// **'No rules yet. Answer an approval with Allow for this chat, or add one here.'**
  String get permNoRules;

  /// Rule scope badge
  ///
  /// In en, this message translates to:
  /// **'This chat'**
  String get permScopeChat;

  /// Rule scope badge
  ///
  /// In en, this message translates to:
  /// **'Always'**
  String get permScopeAlways;

  /// Rule scope badge: ADR-077 pre-approval
  ///
  /// In en, this message translates to:
  /// **'Scheduled runs'**
  String get permScopeScheduled;

  /// Settings: revoke a rule
  ///
  /// In en, this message translates to:
  /// **'Revoke'**
  String get permRevoke;

  /// Revoke confirm dialog title
  ///
  /// In en, this message translates to:
  /// **'Revoke this rule?'**
  String get permRevokeTitle;

  /// Revoke confirm dialog body
  ///
  /// In en, this message translates to:
  /// **'AURA will ask again for {rule} from the next call.'**
  String permRevokeBody(String rule);

  /// Snackbar
  ///
  /// In en, this message translates to:
  /// **'Rule revoked'**
  String get permRevoked;

  /// Settings: add a rule
  ///
  /// In en, this message translates to:
  /// **'Add rule'**
  String get permAddRule;

  /// Add rule form: allow / ask / deny
  ///
  /// In en, this message translates to:
  /// **'What AURA does'**
  String get permAddRuleEffect;

  /// Add rule form: kind or tool
  ///
  /// In en, this message translates to:
  /// **'Kind of action'**
  String get permAddRuleKind;

  /// Add rule form: pattern field label
  ///
  /// In en, this message translates to:
  /// **'Pattern (optional)'**
  String get permAddRulePattern;

  /// Add rule form: pattern hint
  ///
  /// In en, this message translates to:
  /// **'For example: npm test *'**
  String get permAddRulePatternHint;

  /// Add rule form: scope
  ///
  /// In en, this message translates to:
  /// **'Applies to'**
  String get permAddRuleScope;

  /// Add rule form: save
  ///
  /// In en, this message translates to:
  /// **'Save rule'**
  String get permAddRuleSave;

  /// Snackbar
  ///
  /// In en, this message translates to:
  /// **'Rule saved'**
  String get permRuleAdded;

  /// Snackbar
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t save the change. Try again.'**
  String get permChangeFailed;

  /// Add rule: Free plan and no chat to attach the rule to
  ///
  /// In en, this message translates to:
  /// **'On your plan, rules last for one chat. Save them from that chat\'s approval card.'**
  String get permAddRuleNeedsChat;

  /// Rule kind
  ///
  /// In en, this message translates to:
  /// **'Command'**
  String get permKindCommand;

  /// Rule kind
  ///
  /// In en, this message translates to:
  /// **'Edit files'**
  String get permKindEdit;

  /// Rule kind
  ///
  /// In en, this message translates to:
  /// **'Clone a repository'**
  String get permKindClone;

  /// Rule kind
  ///
  /// In en, this message translates to:
  /// **'Push'**
  String get permKindPush;

  /// Rule kind: name a tool
  ///
  /// In en, this message translates to:
  /// **'Another tool'**
  String get permKindOtherTool;

  /// Add rule form: tool name field
  ///
  /// In en, this message translates to:
  /// **'Tool name'**
  String get permToolName;

  /// Settings: locked list heading
  ///
  /// In en, this message translates to:
  /// **'Always asks'**
  String get permAlwaysAsksTitle;

  /// Settings: locked list explanation
  ///
  /// In en, this message translates to:
  /// **'No mode or rule can skip these.'**
  String get permAlwaysAsksIntro;

  /// Settings: activity heading
  ///
  /// In en, this message translates to:
  /// **'Activity'**
  String get permActivityTitle;

  /// Settings: no activity
  ///
  /// In en, this message translates to:
  /// **'Nothing has run on a rule yet.'**
  String get permActivityEmpty;

  /// Activity line: a call ran because of a rule, the mode or the plan
  ///
  /// In en, this message translates to:
  /// **'Ran {tool}'**
  String permActivityRan(String tool);

  /// Activity line
  ///
  /// In en, this message translates to:
  /// **'Rule added'**
  String get permActivityRuleAdded;

  /// Activity line
  ///
  /// In en, this message translates to:
  /// **'Rule revoked'**
  String get permActivityRuleRevoked;

  /// Activity line
  ///
  /// In en, this message translates to:
  /// **'Default mode changed'**
  String get permActivityDefaultMode;

  /// Activity line for an action this app does not know
  ///
  /// In en, this message translates to:
  /// **'Permission change'**
  String get permActivityOther;

  /// Settings: older server
  ///
  /// In en, this message translates to:
  /// **'This server doesn\'t offer permission modes yet. Every action asks, as before.'**
  String get permUnsupported;

  /// Settings: rule lifetimes
  ///
  /// In en, this message translates to:
  /// **'Chat rules last {hours} hours. Always rules are asked again after {days} days.'**
  String permLimits(int hours, int days);

  /// Settings: run limits
  ///
  /// In en, this message translates to:
  /// **'A run pauses and asks after {actions} actions or {minutes} minutes without asking.'**
  String permRunLimit(int actions, int minutes);

  /// Step title: the Engineer is starting a command that keeps running in the background
  ///
  /// In en, this message translates to:
  /// **'Starting a background command'**
  String get chatStepStartingBackground;

  /// Step title: a background command was started
  ///
  /// In en, this message translates to:
  /// **'Started a background command'**
  String get chatStepStartedBackground;

  /// Step title: starting a background command failed
  ///
  /// In en, this message translates to:
  /// **'Background command didn\'t start'**
  String get chatStepBackgroundFailed;

  /// Step title: reading a background command's output
  ///
  /// In en, this message translates to:
  /// **'Reading background output'**
  String get chatStepReadingBackground;

  /// Step title: read a background command's output
  ///
  /// In en, this message translates to:
  /// **'Read background output'**
  String get chatStepReadBackground;

  /// Step title: listing the background commands
  ///
  /// In en, this message translates to:
  /// **'Checking background commands'**
  String get chatStepListingBackground;

  /// Step title: listed the background commands
  ///
  /// In en, this message translates to:
  /// **'Checked background commands'**
  String get chatStepListedBackground;

  /// Step title: stopping a background command
  ///
  /// In en, this message translates to:
  /// **'Stopping a background command'**
  String get chatStepStoppingBackground;

  /// Step title: stopped a background command
  ///
  /// In en, this message translates to:
  /// **'Stopped a background command'**
  String get chatStepStoppedBackground;

  /// IDE bottom panel tab: the Engineer's background commands
  ///
  /// In en, this message translates to:
  /// **'Jobs'**
  String get ideBottomJobs;

  /// Jobs panel header with none running
  ///
  /// In en, this message translates to:
  /// **'Background commands'**
  String get jobsTitle;

  /// Jobs panel: stop every running background command
  ///
  /// In en, this message translates to:
  /// **'Stop all'**
  String get jobsStopAll;

  /// Jobs panel: stop one background command
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get jobsStop;

  /// Jobs panel: open a background command's output
  ///
  /// In en, this message translates to:
  /// **'View'**
  String get jobsView;

  /// Jobs panel: the command is still running
  ///
  /// In en, this message translates to:
  /// **'Running'**
  String get jobsRunning;

  /// Jobs panel: the command ended, exit code unknown
  ///
  /// In en, this message translates to:
  /// **'Ended'**
  String get jobsEnded;

  /// Jobs panel: confirm stopping one command
  ///
  /// In en, this message translates to:
  /// **'Stop this background command?'**
  String get jobsStopConfirmTitle;

  /// Jobs panel: a stop request failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t stop the command. Try again.'**
  String get jobsStopFailed;

  /// Jobs panel: no workspace or chat
  ///
  /// In en, this message translates to:
  /// **'Open a folder and an Engineer chat to see its background commands.'**
  String get jobsNoWorkspace;

  /// Jobs panel: none, or the server has none
  ///
  /// In en, this message translates to:
  /// **'No background commands in this chat.'**
  String get jobsEmpty;

  /// Jobs panel: the list could not be fetched
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load background commands. Trying again…'**
  String get jobsLoadFailed;

  /// Jobs panel: close the output pane
  ///
  /// In en, this message translates to:
  /// **'Close output'**
  String get jobsCloseOutput;

  /// Jobs panel: the job runs but printed nothing yet
  ///
  /// In en, this message translates to:
  /// **'Waiting for output…'**
  String get jobsWaitingForOutput;

  /// Jobs panel: ended job with no output
  ///
  /// In en, this message translates to:
  /// **'This command printed nothing.'**
  String get jobsNoOutput;

  /// Jobs panel header
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 background command running} other{{count} background commands running}}'**
  String jobsRunningCount(int count);

  /// Jobs panel: the command's exit code
  ///
  /// In en, this message translates to:
  /// **'Exit {code}'**
  String jobsExitCode(int code);

  /// Jobs panel: confirm stopping all
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{Stop 1 running command?} other{Stop {count} running commands?}}'**
  String jobsStopAllConfirmTitle(int count);

  /// Login page: shown while a saved session is resumed at launch
  ///
  /// In en, this message translates to:
  /// **'Signing you back in as {name}'**
  String loginResumingAs(String name);

  /// Login page resume screen: sign the saved account out and show the sign-in options
  ///
  /// In en, this message translates to:
  /// **'Use another account'**
  String get loginUseAnotherAccount;

  /// Desktop sign-in page checkbox, on by default
  ///
  /// In en, this message translates to:
  /// **'Keep me signed in on this computer'**
  String get loginKeepSignedIn;

  /// Desktop sign-in page: line under the keep-signed-in checkbox
  ///
  /// In en, this message translates to:
  /// **'Untick on a shared computer. You\'ll sign in each time you open AURA.'**
  String get loginKeepSignedInHint;

  /// Login page banner when the saved desktop session was refused as the app opened
  ///
  /// In en, this message translates to:
  /// **'Your saved sign-in on this computer has ended. It may have been signed out from another device or not used for 30 days. Sign in again — everything on this device is still here.'**
  String get loginSavedSessionRefused;

  /// Status bar: an update is downloaded and checked, ready to install
  ///
  /// In en, this message translates to:
  /// **'Update ready · restart'**
  String get ideStatusUpdateReady;

  /// Update dialog: install the downloaded update when the person closes AURA, without reopening it
  ///
  /// In en, this message translates to:
  /// **'When I quit'**
  String get ideUpdateWhenQuitting;

  /// Snackbar after choosing When I quit
  ///
  /// In en, this message translates to:
  /// **'The update installs when you quit AURA.'**
  String get ideUpdateWillInstallOnQuit;

  /// IDE settings category: app and daemon updates
  ///
  /// In en, this message translates to:
  /// **'Updates'**
  String get ideSettingsUpdates;

  /// Phone sheet title: an update is downloaded
  ///
  /// In en, this message translates to:
  /// **'AURA {version} is ready'**
  String appUpdateReadyTitle(String version);

  /// Phone sheet body
  ///
  /// In en, this message translates to:
  /// **'Build {build} is downloaded from AURA\'s GitHub releases and checked. Android asks you to confirm the install, then AURA reopens where you were.'**
  String appUpdateReadyBody(int build);

  /// Phone: button that hands the downloaded update to Android's installer
  ///
  /// In en, this message translates to:
  /// **'Install update'**
  String get appUpdateInstall;

  /// Phone sheet: dismiss the update for now
  ///
  /// In en, this message translates to:
  /// **'Later'**
  String get appUpdateLater;

  /// Phone sheet footnote: the download was verified
  ///
  /// In en, this message translates to:
  /// **'Signature and SHA-256 checked'**
  String get appUpdateReadyMeta;

  /// Snackbar: Android needs the install permission first
  ///
  /// In en, this message translates to:
  /// **'Allow AURA to install apps on the page that just opened, then tap Install update again.'**
  String get appUpdateNeedsPermission;

  /// Snackbar: the downloaded update failed its SHA-256 check
  ///
  /// In en, this message translates to:
  /// **'The download didn\'t match its checksum, so AURA deleted it. Try again later.'**
  String get appUpdateChecksumFailed;

  /// Snackbar: the update failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t update: {error}'**
  String appUpdateFailed(String error);

  /// Update required screen title
  ///
  /// In en, this message translates to:
  /// **'Update AURA to keep going'**
  String get updateRequiredTitle;

  /// Update required screen body
  ///
  /// In en, this message translates to:
  /// **'This version (build {build}) no longer works with your server. You need build {minBuild} or newer.'**
  String updateRequiredBody(int build, int minBuild);

  /// Update required: primary button
  ///
  /// In en, this message translates to:
  /// **'Download and install'**
  String get updateRequiredDownload;

  /// Update required: where there is no in-app installer, open the releases page
  ///
  /// In en, this message translates to:
  /// **'Open the download page'**
  String get updateRequiredOpenDownloads;

  /// Update required: open the release notes
  ///
  /// In en, this message translates to:
  /// **'What changed'**
  String get updateRequiredWhatChanged;

  /// Update required: reassurance under the buttons
  ///
  /// In en, this message translates to:
  /// **'Your chats and files are safe on the server. The update comes from AURA\'s GitHub releases.'**
  String get updateRequiredSafe;

  /// Settings: updates card title
  ///
  /// In en, this message translates to:
  /// **'Updates'**
  String get updatesTitle;

  /// Settings › Updates: label of this app's version
  ///
  /// In en, this message translates to:
  /// **'Version'**
  String get updatesVersionLabel;

  /// Settings › Updates: a build without a release number
  ///
  /// In en, this message translates to:
  /// **'This build was made from source, so it doesn\'t update itself.'**
  String get updatesSourceBuild;

  /// Settings › Updates: no newer build
  ///
  /// In en, this message translates to:
  /// **'Up to date'**
  String get updatesUpToDate;

  /// Settings › Updates: a newer build exists
  ///
  /// In en, this message translates to:
  /// **'Build {build} is available'**
  String updatesAvailable(int build);

  /// Settings › Updates: downloaded and checked
  ///
  /// In en, this message translates to:
  /// **'Build {build} is downloaded and ready to install'**
  String updatesReady(int build);

  /// Settings › Updates: check under way
  ///
  /// In en, this message translates to:
  /// **'Checking for updates…'**
  String get updatesChecking;

  /// Settings › Updates: the check failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t check for updates: {error}'**
  String updatesCheckFailed(String error);

  /// Settings › Updates: check button
  ///
  /// In en, this message translates to:
  /// **'Check for updates'**
  String get updatesCheckNow;

  /// Phone sheet, once: asks for the permission to install updates
  ///
  /// In en, this message translates to:
  /// **'Let AURA update itself'**
  String get updatePermissionTitle;

  /// Phone permission sheet: what to do. The quoted words are Android's own switch
  ///
  /// In en, this message translates to:
  /// **'Android asks for this once. On the next page, turn on \"Allow from this source\", then come back.'**
  String get updatePermissionBody;

  /// Phone permission sheet, Android 12 and later: what happens then
  ///
  /// In en, this message translates to:
  /// **'After that, new versions install when you leave AURA. Your chats stay where they are.'**
  String get updatePermissionThenQuiet;

  /// Phone permission sheet, Android 11 and earlier: what happens then
  ///
  /// In en, this message translates to:
  /// **'After that, AURA downloads new versions and Android asks you to confirm each one. Your chats stay where they are.'**
  String get updatePermissionThenConfirm;

  /// Button: opens Android's page for the install permission
  ///
  /// In en, this message translates to:
  /// **'Open the setting'**
  String get updatePermissionOpen;

  /// Phone permission sheet: declines; it is not asked again
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get updatePermissionNotNow;

  /// Settings › Updates: no newer version, and how long ago that was checked
  ///
  /// In en, this message translates to:
  /// **'{minutes, plural, =0{Up to date · checked just now} =1{Up to date · checked 1 minute ago} other{Up to date · checked {minutes} minutes ago}}'**
  String updatesUpToDateMinutes(int minutes);

  /// Settings › Updates: no newer version, and how long ago that was checked
  ///
  /// In en, this message translates to:
  /// **'{hours, plural, =1{Up to date · checked 1 hour ago} other{Up to date · checked {hours} hours ago}}'**
  String updatesUpToDateHours(int hours);

  /// Settings › Updates on Windows: a downloaded update
  ///
  /// In en, this message translates to:
  /// **'{version} is ready. It installs when you close AURA.'**
  String updatesReadyOnClose(String version);

  /// Settings › Updates on a phone: a downloaded update that installs by itself
  ///
  /// In en, this message translates to:
  /// **'{version} is ready. It installs after you leave AURA.'**
  String updatesReadyOnLeave(String version);

  /// Settings › Updates on Windows: a downloaded update that does not install on close, because remote control would stop
  ///
  /// In en, this message translates to:
  /// **'{version} is ready. While this computer can be controlled from your phone, it waits for you to install it here.'**
  String updatesReadyRemoteControl(String version);

  /// Settings › Updates on a phone using mobile data
  ///
  /// In en, this message translates to:
  /// **'Build {build} is available. It downloads when you\'re on Wi-Fi.'**
  String updatesWaitingForWifi(int build);

  /// Settings › Updates: the switch for automatic updates
  ///
  /// In en, this message translates to:
  /// **'Update automatically'**
  String get updatesAuto;

  /// Settings › Updates: under the switch, Android 12 and later
  ///
  /// In en, this message translates to:
  /// **'Downloads on Wi-Fi and installs after you leave AURA.'**
  String get updatesAutoHelpPhone;

  /// Settings › Updates: under the switch, Android 11 and earlier
  ///
  /// In en, this message translates to:
  /// **'Downloads on Wi-Fi. Android asks you to confirm each install.'**
  String get updatesAutoHelpPhoneConfirm;

  /// Settings › Updates: under the switch on Windows
  ///
  /// In en, this message translates to:
  /// **'Downloads in the background and installs when you close AURA. Turn this off to choose when each update installs.'**
  String get updatesAutoHelpDesktop;

  /// Settings › Updates on a phone: the install permission is off
  ///
  /// In en, this message translates to:
  /// **'Android doesn\'t let AURA install updates yet.'**
  String get updatesPermissionMissing;

  /// Settings › Updates: where updates come from
  ///
  /// In en, this message translates to:
  /// **'Updates come from AURA\'s GitHub releases. AURA checks each one\'s signature and SHA-256 before it installs anything.'**
  String get updatesTrust;

  /// Settings › Updates: the local daemon's version row
  ///
  /// In en, this message translates to:
  /// **'File access program'**
  String get updatesDaemonLabel;

  /// Settings › Updates: the running daemon is another build than the app
  ///
  /// In en, this message translates to:
  /// **'Build {daemonBuild} is running, but this app is build {appBuild}. Restart file access to use the new build.'**
  String updatesDaemonBehind(int daemonBuild, int appBuild);

  /// Settings › Updates: no daemon version known
  ///
  /// In en, this message translates to:
  /// **'Not running, or too old to report its build'**
  String get updatesDaemonUnknown;

  /// Settings › Updates: restart the daemon AURA started
  ///
  /// In en, this message translates to:
  /// **'Restart file access'**
  String get updatesDaemonRestart;

  /// No description provided for @skillsLead.
  ///
  /// In en, this message translates to:
  /// **'AURA picks the right skill for you. Tap one to read it or use it now.'**
  String get skillsLead;

  /// No description provided for @skillsSearchHint.
  ///
  /// In en, this message translates to:
  /// **'Search skills'**
  String get skillsSearchHint;

  /// No description provided for @skillsGroupAll.
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get skillsGroupAll;

  /// No description provided for @skillsGroupEveryday.
  ///
  /// In en, this message translates to:
  /// **'Everyday'**
  String get skillsGroupEveryday;

  /// No description provided for @skillsGroupResearch.
  ///
  /// In en, this message translates to:
  /// **'Research'**
  String get skillsGroupResearch;

  /// No description provided for @skillsGroupCode.
  ///
  /// In en, this message translates to:
  /// **'Code'**
  String get skillsGroupCode;

  /// No description provided for @skillsGroupPlanning.
  ///
  /// In en, this message translates to:
  /// **'Planning'**
  String get skillsGroupPlanning;

  /// No description provided for @skillsGroupMoney.
  ///
  /// In en, this message translates to:
  /// **'Money'**
  String get skillsGroupMoney;

  /// No description provided for @skillsGroupDecisions.
  ///
  /// In en, this message translates to:
  /// **'Decisions'**
  String get skillsGroupDecisions;

  /// No description provided for @skillsGroupHealth.
  ///
  /// In en, this message translates to:
  /// **'Health'**
  String get skillsGroupHealth;

  /// No description provided for @skillsGroupProduct.
  ///
  /// In en, this message translates to:
  /// **'Product'**
  String get skillsGroupProduct;

  /// No description provided for @skillsGroupHeading.
  ///
  /// In en, this message translates to:
  /// **'{group} · {count}'**
  String skillsGroupHeading(String group, int count);

  /// No description provided for @skillsNoResults.
  ///
  /// In en, this message translates to:
  /// **'No skill matches that search.'**
  String get skillsNoResults;

  /// Built-in skills: the Analyst agent's name in a skill's Works with line
  ///
  /// In en, this message translates to:
  /// **'Analyst'**
  String get skillsAnalyst;

  /// No description provided for @skillDetailMeta.
  ///
  /// In en, this message translates to:
  /// **'AURA skill · {group} · every plan'**
  String skillDetailMeta(String group);

  /// No description provided for @skillWorksWithAny.
  ///
  /// In en, this message translates to:
  /// **'Works with any agent'**
  String get skillWorksWithAny;

  /// No description provided for @skillWorksWith.
  ///
  /// In en, this message translates to:
  /// **'Works with {agents}'**
  String skillWorksWith(String agents);

  /// No description provided for @skillUseInNewChat.
  ///
  /// In en, this message translates to:
  /// **'Use in a new chat'**
  String get skillUseInNewChat;

  /// No description provided for @skillUseHere.
  ///
  /// In en, this message translates to:
  /// **'Use in this chat'**
  String get skillUseHere;

  /// No description provided for @skillPicked.
  ///
  /// In en, this message translates to:
  /// **'{name} is on for this chat.'**
  String skillPicked(String name);

  /// No description provided for @skillChipLabel.
  ///
  /// In en, this message translates to:
  /// **'Skill: {name}'**
  String skillChipLabel(String name);

  /// No description provided for @skillChipRemove.
  ///
  /// In en, this message translates to:
  /// **'Remove the picked skill'**
  String get skillChipRemove;

  /// No description provided for @skillChipHint.
  ///
  /// In en, this message translates to:
  /// **'Stays on until you remove it'**
  String get skillChipHint;

  /// Cloud sessions: refusal cloud_not_in_plan (Free has the Engineer on a computer, not the cloud)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions come with Pro and Team'**
  String get engineerCloudReasonPlan;

  /// Cloud sessions (ADR-072, notice of 2026-12-28)
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions run on AURA\'s servers, not on your computer.'**
  String get engineerCloudConsentPointWhere;

  /// Cloud sessions (ADR-072, notice of 2026-12-28)
  ///
  /// In en, this message translates to:
  /// **'AURA copies the GitHub repository you choose into a private workspace in the United States.'**
  String get engineerCloudConsentPointCopy;

  /// Cloud sessions (ADR-072, notice of 2026-12-28)
  ///
  /// In en, this message translates to:
  /// **'AURA\'s server can read your code, messages and results, because it needs them to do the work.'**
  String get engineerCloudConsentPointRead;

  /// Cloud sessions (ADR-072, notice of 2026-12-28)
  ///
  /// In en, this message translates to:
  /// **'Parts of your code go to the AI models AURA uses, including Claude by Anthropic.'**
  String get engineerCloudConsentPointModels;

  /// Cloud sessions (ADR-072, notice of 2026-12-28). The figures are the server settings; aura_backend tests/unit/test_cloud_allowance.py pins them
  ///
  /// In en, this message translates to:
  /// **'An unused workspace is deleted after 72 hours. The session\'s record is deleted 30 days after you last use it, or when you delete it.'**
  String get engineerCloudConsentPointKept;

  /// Cloud sessions (ADR-072, notice of 2026-12-28)
  ///
  /// In en, this message translates to:
  /// **'You can withdraw this at any time in Settings.'**
  String get engineerCloudConsentPointWithdraw;

  /// Settings, Code: the row that withdraws agreement to the cloud notice
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions notice: agreed'**
  String get engineerCloudConsentStatusOn;

  /// Settings, Code: the row that withdraws agreement to the cloud notice
  ///
  /// In en, this message translates to:
  /// **'AURA\'s servers can copy and run the repositories you choose'**
  String get engineerCloudConsentStatusOnSubtitle;

  /// Settings, Code: confirm withdrawing agreement to the cloud notice
  ///
  /// In en, this message translates to:
  /// **'Stop using cloud sessions?'**
  String get engineerCloudConsentWithdrawTitle;

  /// Settings, Code: confirm withdrawing agreement to the cloud notice
  ///
  /// In en, this message translates to:
  /// **'Cloud sessions stop until you agree again. Your existing sessions stay until you delete them or they expire.'**
  String get engineerCloudConsentWithdrawBody;

  /// Settings, Code: agreement to the cloud notice was withdrawn
  ///
  /// In en, this message translates to:
  /// **'Withdrawn. Cloud sessions will ask again before they run anything.'**
  String get engineerCloudConsentWithdrawn;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t load what this session is waiting for.'**
  String get engineerCloudApprovalLoadFailed;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'Waiting to run: {tools}'**
  String engineerCloudApprovalTools(String tools);

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'You said no. Nothing was run. Send a message to carry on.'**
  String get engineerCloudApprovalDenied;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'This was approved on another device. Check again to see the result.'**
  String get engineerCloudApprovalElsewhere;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'This approval has expired. Nothing was run. Send a message to ask again.'**
  String get engineerCloudApprovalExpired;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'Nothing is waiting any more. Send a message to carry on.'**
  String get engineerCloudApprovalGone;

  /// Cloud sessions: the approval card on a session page
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t confirm that your approval reached the server. If it\'s still waiting, try again.'**
  String get engineerCloudApproveFailed;

  /// Cloud sessions: the session page menu
  ///
  /// In en, this message translates to:
  /// **'Delete session'**
  String get engineerCloudDelete;

  /// Cloud sessions: confirm deleting a session
  ///
  /// In en, this message translates to:
  /// **'Delete this cloud session?'**
  String get engineerCloudDeleteTitle;

  /// Cloud sessions: confirm deleting a session
  ///
  /// In en, this message translates to:
  /// **'Its messages, results and copy of the repository are deleted from AURA\'s servers. Your GitHub repository isn\'t touched.'**
  String get engineerCloudDeleteBody;

  /// Cloud sessions: deleting a session failed
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t delete this session. Try again.'**
  String get engineerCloudDeleteFailed;

  /// 402 plan_limit, messages, daily window, with the number the plan gives
  ///
  /// In en, this message translates to:
  /// **'You\'ve used today\'s {count, plural, =1{1 message} other{{count} messages}}'**
  String failureMessagesDayCountTitle(int count);

  /// Added to the used-up day message for a person on Free: what the next plan gives
  ///
  /// In en, this message translates to:
  /// **'{plan} gives {count} messages a day.'**
  String failureNextPlanDay(String plan, int count);

  /// 402 plan_limit, tokens with scope coding: the plan counts Engineer turns apart from chat
  ///
  /// In en, this message translates to:
  /// **'You\'ve used this month\'s coding allowance'**
  String get failureCodingTokensTitle;

  /// 402 plan_limit, coding tokens; {when} is failurePlanLimitOnDate
  ///
  /// In en, this message translates to:
  /// **'Coding work starts again {when}. You can keep chatting.'**
  String failureCodingTokensMessage(String when);

  /// 402 plan_limit, files a person may have AURA make a month
  ///
  /// In en, this message translates to:
  /// **'You\'ve made this month\'s {count, plural, =1{1 file} other{{count} files}}'**
  String failureMadeFilesTitle(int count);

  /// 402 plan_limit, images a month
  ///
  /// In en, this message translates to:
  /// **'You\'ve made this month\'s {count, plural, =1{1 image} other{{count} images}}'**
  String failureMadeImagesTitle(int count);

  /// 402 plan_limit, videos a month
  ///
  /// In en, this message translates to:
  /// **'You\'ve made this month\'s {count, plural, =1{1 video} other{{count} videos}}'**
  String failureMadeVideosTitle(int count);

  /// 402 plan_limit, made files, images or videos; {when} is failurePlanLimitOnDate
  ///
  /// In en, this message translates to:
  /// **'You can make more {when}. Upgrade the plan to raise the limit.'**
  String failureMadeMessage(String when);

  /// Banner in chat and on the plan page while the stored files are over the plan; size like 5.0 MB
  ///
  /// In en, this message translates to:
  /// **'Your files are {over} over the {plan} plan. You can keep chatting. New uploads are paused until you delete some files or change your plan.'**
  String uploadsPausedYours(String over, String plan);

  /// The same banner for a team member who is not the owner
  ///
  /// In en, this message translates to:
  /// **'This team\'s files are {over} over the {plan} plan. You can keep chatting. New uploads are paused until the owner makes room or changes the plan.'**
  String uploadsPausedMember(String over, String plan);

  /// Uploads-paused banner button: opens the knowledge documents
  ///
  /// In en, this message translates to:
  /// **'Manage files'**
  String get uploadsPausedManage;

  /// Line above the message box when 80% of an allowance is used
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 message} other{{count} messages}} left this hour'**
  String planNoticeMessagesHour(int count);

  /// As planNoticeMessagesHour, for the day
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 message} other{{count} messages}} left today'**
  String planNoticeMessagesDay(int count);

  /// As planNoticeMessagesHour, for the month
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{1 message} other{{count} messages}} left this month'**
  String planNoticeMessagesMonth(int count);

  /// As planNoticeMessagesHour, for tokens
  ///
  /// In en, this message translates to:
  /// **'You\'ve used {percent}% of this hour\'s tokens'**
  String planNoticeTokensHour(int percent);

  /// As planNoticeTokensHour, for the day
  ///
  /// In en, this message translates to:
  /// **'You\'ve used {percent}% of today\'s tokens'**
  String planNoticeTokensDay(int percent);

  /// As planNoticeTokensHour, for the month
  ///
  /// In en, this message translates to:
  /// **'You\'ve used {percent}% of this month\'s tokens'**
  String planNoticeTokensMonth(int percent);

  /// Under the near-limit line; {when} is failurePlanLimitAtTime or failurePlanLimitOnDate
  ///
  /// In en, this message translates to:
  /// **'More come back {when}.'**
  String planNoticeBack(String when);

  /// Account usage: this month's Engineer tokens where the plan counts them apart from chat
  ///
  /// In en, this message translates to:
  /// **'Coding tokens: {used} of {allowed}'**
  String usageCodingTokens(String used, String allowed);

  /// Button while AURA works: hands the typed message to the running turn
  ///
  /// In en, this message translates to:
  /// **'Send now'**
  String get codeSteerNow;

  /// Button while AURA works: keeps the typed message and sends it when the turn ends
  ///
  /// In en, this message translates to:
  /// **'After this turn'**
  String get codeSteerAfter;

  /// Explains Send now under the two buttons
  ///
  /// In en, this message translates to:
  /// **'Send now: AURA reads it before its next step. Nothing running is cut off.'**
  String get codeSteerHint;

  /// Under the two buttons when the message is over the length a running turn takes
  ///
  /// In en, this message translates to:
  /// **'Too long to send now. It can go after this turn.'**
  String get codeSteerTooLong;

  /// The message is on its way to the running turn
  ///
  /// In en, this message translates to:
  /// **'Sending it to AURA…'**
  String get codeSteerSending;

  /// The running turn has the message and has not read it yet
  ///
  /// In en, this message translates to:
  /// **'Sent. AURA reads it before its next step.'**
  String get codeSteerSent;

  /// The message did not reach the running turn; it stays queued
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t send it now. It goes when this turn ends.'**
  String get codeSteerFailed;

  /// Label over a message the running turn took in
  ///
  /// In en, this message translates to:
  /// **'You added while it worked'**
  String get codeSteered;

  /// Shown when a cloud session is opened while its turn is running
  ///
  /// In en, this message translates to:
  /// **'You\'re back. It carried on while you were away.'**
  String get codeBackToRunning;

  /// Top of a long cloud session whose oldest messages were dropped
  ///
  /// In en, this message translates to:
  /// **'Earlier messages in this session are no longer kept.'**
  String get codeEarlierTrimmed;

  /// A finished turn with no text
  ///
  /// In en, this message translates to:
  /// **'This turn ended without an answer.'**
  String get codeReplyNone;

  /// Card under a turn that ended with work left: heading
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =0{Some of the work wasn\'t done} =1{1 step wasn\'t done} other{{count} steps weren\'t done}}'**
  String codeStoppedEarlySteps(int count);

  /// Card under a turn that ended with work left: a safety guard kept a result back
  ///
  /// In en, this message translates to:
  /// **'A result looked unsafe to read, so AURA left it out and stopped there.'**
  String get codeStoppedEarlyWithheld;

  /// Card under a turn that ended with work left: a limit ran out
  ///
  /// In en, this message translates to:
  /// **'The time or tries for one turn ran out. Send a message to carry on.'**
  String get codeStoppedEarlyLimit;

  /// Card under a turn that ended with work left: stuck, refused or not repairable
  ///
  /// In en, this message translates to:
  /// **'AURA couldn\'t get past a step. The answer above says what it needs.'**
  String get codeStoppedEarlyUnfinished;

  /// Card under a turn that could not start: heading
  ///
  /// In en, this message translates to:
  /// **'Today\'s allowance is used up'**
  String get codeStoppedEarlyAllowance;

  /// Card under a turn that could not start: nothing was read, and when to try again
  ///
  /// In en, this message translates to:
  /// **'I didn\'t open your repository for this message. The allowance resets at {time}.'**
  String codeStoppedEarlyAllowanceResets(String time);

  /// The same when the server did not say when the allowance resets
  ///
  /// In en, this message translates to:
  /// **'I didn\'t open your repository for this message. Send it again after the allowance resets.'**
  String get codeStoppedEarlyAllowanceText;

  /// Card under a turn whose allowance ran out after some steps, with when to try again
  ///
  /// In en, this message translates to:
  /// **'AURA stopped before it could finish this message. The allowance resets at {time}.'**
  String codeStoppedEarlyAllowanceMid(String time);

  /// The same when the server did not say when the allowance resets
  ///
  /// In en, this message translates to:
  /// **'AURA stopped before it could finish this message. Send it again after the allowance resets.'**
  String get codeStoppedEarlyAllowanceMidText;

  /// Card under an answer that was cut by its size limit: heading
  ///
  /// In en, this message translates to:
  /// **'The answer ran out of room'**
  String get codeStoppedEarlyCut;

  /// Card under an answer that was cut: nothing else is missing
  ///
  /// In en, this message translates to:
  /// **'All the steps are done, and only the text is incomplete.'**
  String get codeStoppedEarlyCutText;

  /// Card under an answer that was cut in a turn where some steps also failed
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{The text is incomplete, and 1 step wasn\'t done.} other{The text is incomplete, and {count} steps weren\'t done.}}'**
  String codeStoppedEarlyCutSteps(int count);

  /// Button on the stopped early card: asks for the rest of a cut answer
  ///
  /// In en, this message translates to:
  /// **'Carry on'**
  String get codeCarryOn;

  /// The message the Carry on button sends
  ///
  /// In en, this message translates to:
  /// **'Carry on with your last answer from exactly where it stopped, without repeating it.'**
  String get codeCarryOnMessage;

  /// Button on the stopped early card: goes on without the result that was left out
  ///
  /// In en, this message translates to:
  /// **'Carry on without it'**
  String get codeCarryOnWithout;

  /// The message the Carry on without it button sends
  ///
  /// In en, this message translates to:
  /// **'Carry on with the rest of the work, without the result that was left out.'**
  String get codeCarryOnWithoutMessage;

  /// Card under a task divided between agents that used what one task may use: heading
  ///
  /// In en, this message translates to:
  /// **'This task has reached its limit'**
  String get codeStoppedEarlyTask;

  /// The same card: what happened, and what going on costs
  ///
  /// In en, this message translates to:
  /// **'What is ready is saved, and nothing else is running. Going on uses more of today\'s allowance.'**
  String get codeStoppedEarlyTaskText;

  /// The same card after Keep what's ready was chosen
  ///
  /// In en, this message translates to:
  /// **'What is ready is kept. Send a message whenever you want the rest.'**
  String get codeStoppedEarlyTaskKept;

  /// Button on the task limit card: goes on with the parts that are not done
  ///
  /// In en, this message translates to:
  /// **'Finish the rest'**
  String get codeFinishTheRest;

  /// The message the Finish the rest button sends
  ///
  /// In en, this message translates to:
  /// **'Finish the parts of the task that aren\'t done yet, then join everything and run the tests.'**
  String get codeFinishTheRestMessage;

  /// Button on the task limit card: goes no further
  ///
  /// In en, this message translates to:
  /// **'Keep what\'s ready'**
  String get codeKeepWhatIsReady;

  /// Heading of the agents card while helpers work
  ///
  /// In en, this message translates to:
  /// **'{running, plural, =1{1 of {total} parts running} other{{running} of {total} parts running}}'**
  String codeAgentsRunning(int running, int total);

  /// Heading of the agents card when no helper is running
  ///
  /// In en, this message translates to:
  /// **'{total, plural, other{{done} of {total} parts done}}'**
  String codeAgentsDone(int done, int total);

  /// Under the bar on the agents card: how much of what one task may use is used
  ///
  /// In en, this message translates to:
  /// **'{percent}% of this task\'s limit'**
  String codeAgentsLimitUsed(int percent);

  /// A part of the task that no agent has started yet
  ///
  /// In en, this message translates to:
  /// **'Waiting for its turn'**
  String get codeAgentWaiting;

  /// A part that was never started before the turn ended
  ///
  /// In en, this message translates to:
  /// **'Not started'**
  String get codeAgentNotStarted;

  /// A finished part that only read and reported
  ///
  /// In en, this message translates to:
  /// **'Report is ready'**
  String get codeAgentReported;

  /// A part whose agent failed
  ///
  /// In en, this message translates to:
  /// **'Not finished'**
  String get codeAgentFailed;

  /// A part whose agent failed twice
  ///
  /// In en, this message translates to:
  /// **'Failed once, then tried again on a stronger model. Not finished'**
  String get codeAgentFailedTwice;

  /// A part the person stopped
  ///
  /// In en, this message translates to:
  /// **'You stopped this part'**
  String get codeAgentStopped;

  /// Part sheet: which model does it
  ///
  /// In en, this message translates to:
  /// **'Model'**
  String get codeAgentModel;

  /// Part sheet: how hard the part is and why
  ///
  /// In en, this message translates to:
  /// **'Why this model'**
  String get codeAgentWhy;

  /// How hard a part is
  ///
  /// In en, this message translates to:
  /// **'Simple'**
  String get codeAgentSimple;

  /// How hard a part is
  ///
  /// In en, this message translates to:
  /// **'A lot to read'**
  String get codeAgentReading;

  /// How hard a part is
  ///
  /// In en, this message translates to:
  /// **'Medium'**
  String get codeAgentMedium;

  /// How hard a part is
  ///
  /// In en, this message translates to:
  /// **'Hard'**
  String get codeAgentHard;

  /// Part sheet: the files this agent may write
  ///
  /// In en, this message translates to:
  /// **'May change'**
  String get codeAgentMayChange;

  /// Part sheet: an agent with no files of its own
  ///
  /// In en, this message translates to:
  /// **'Nothing. It only reads and reports.'**
  String get codeAgentReadsOnly;

  /// Part sheet: what the main agent asked for
  ///
  /// In en, this message translates to:
  /// **'Asked to'**
  String get codeAgentAskedTo;

  /// Part sheet: the agent's finished steps
  ///
  /// In en, this message translates to:
  /// **'What it did'**
  String get codeAgentWork;

  /// Part sheet: why a part was not finished
  ///
  /// In en, this message translates to:
  /// **'How it ended'**
  String get codeAgentEnded;

  /// Part sheet: stops this agent alone
  ///
  /// In en, this message translates to:
  /// **'Stop this part'**
  String get codeAgentStop;

  /// Part sheet: the stop was sent
  ///
  /// In en, this message translates to:
  /// **'Stopping…'**
  String get codeAgentStopping;

  /// Part sheet: what stopping one part does
  ///
  /// In en, this message translates to:
  /// **'The other parts go on.'**
  String get codeAgentStopNote;

  /// Part sheet: the stop did not reach the server
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t stop it. Try again.'**
  String get codeAgentStopFailed;

  /// Button on the result card: opens every change
  ///
  /// In en, this message translates to:
  /// **'Review changes'**
  String get codeReviewChanges;

  /// Button on the result card: asks AURA to open a draft pull request
  ///
  /// In en, this message translates to:
  /// **'Draft pull request'**
  String get codeDraftPullRequest;

  /// The message the Draft pull request button sends
  ///
  /// In en, this message translates to:
  /// **'Open a draft pull request with the changes from this session.'**
  String get codeDraftPullRequestMessage;

  /// Result card line once a step opened one
  ///
  /// In en, this message translates to:
  /// **'Draft pull request opened'**
  String get codePullRequestOpened;

  /// Result card line for a clean test run
  ///
  /// In en, this message translates to:
  /// **'{passed, plural, =1{1 test passed} other{{passed} tests passed}}'**
  String codeTestsPassed(int passed);

  /// Result card line for a test run with failures
  ///
  /// In en, this message translates to:
  /// **'{failed} of {total} tests failed'**
  String codeTestsFailed(int failed, int total);

  /// Result card line after the first files
  ///
  /// In en, this message translates to:
  /// **'{count, plural, =1{and 1 more file} other{and {count} more files}}'**
  String codeMoreFiles(int count);

  /// Under a cloud session's message box: where it runs
  ///
  /// In en, this message translates to:
  /// **'Cloud'**
  String get codePlaceCloud;

  /// In place of a reply that has not said anything yet
  ///
  /// In en, this message translates to:
  /// **'Working on it…'**
  String get codeWorking;

  /// Under a proposed task on the approval card: the task is saved, but no alert is sent at its time
  ///
  /// In en, this message translates to:
  /// **'It goes to Tasks. AURA can\'t send a reminder yet.'**
  String get pendingActionsTaskNoReminder;

  /// Snackbar after only tasks were approved: where they went, and that no alert is sent
  ///
  /// In en, this message translates to:
  /// **'Saved to Tasks. AURA can\'t send a reminder yet.'**
  String get pendingActionsTasksSaved;

  /// New build: neither the cloud nor a computer can run it, so it cannot be sent
  ///
  /// In en, this message translates to:
  /// **'A build has nowhere to run yet. Connect a computer to start one.'**
  String get newProjectRunsNowhere;

  /// Settings, Account: switch for the fingerprint, face or passcode check at launch
  ///
  /// In en, this message translates to:
  /// **'Ask who it is when AURA opens'**
  String get accountLockTitle;

  /// Settings, Account: what the launch check uses
  ///
  /// In en, this message translates to:
  /// **'With this phone\'s fingerprint, face or passcode'**
  String get accountLockSubtitle;

  /// The phone’s own prompt when the launch check is switched on or off
  ///
  /// In en, this message translates to:
  /// **'Confirm it\'s you to change this'**
  String get accountLockReason;

  /// Snackbar when the launch check was not switched because the prompt was cancelled or failed
  ///
  /// In en, this message translates to:
  /// **'Nothing changed, because your phone didn\'t confirm it\'s you.'**
  String get accountLockUnchanged;

  /// Permission mode sheet: opens Settings, Permissions
  ///
  /// In en, this message translates to:
  /// **'Default and saved rules'**
  String get permManage;

  /// Snackbar with Undo after a document is deleted
  ///
  /// In en, this message translates to:
  /// **'Document deleted'**
  String get knowledgeDocumentDeleted;

  /// Chats list and menu: screen-reader name of the icon on a chat that opens in Code
  ///
  /// In en, this message translates to:
  /// **'Code'**
  String get chatOpensInCode;

  /// Help: shown as the version of a build without a release number
  ///
  /// In en, this message translates to:
  /// **'Built from source'**
  String get settingsVersionUnknown;

  /// New build: opens the notice to accept before a cloud build can run
  ///
  /// In en, this message translates to:
  /// **'Read the cloud notice'**
  String get engineerCloudReadNotice;

  /// Read out with the menu button while an update is unread
  ///
  /// In en, this message translates to:
  /// **'New notifications'**
  String get sideMenuNews;

  /// Button in the side menu under Needs you, when more things wait than it names
  ///
  /// In en, this message translates to:
  /// **'See all {count}'**
  String sideMenuWaitingAll(int count);

  /// Kind of a waiting item in Notifications: a skill found online that waits for an answer
  ///
  /// In en, this message translates to:
  /// **'Skill'**
  String get inboxKindSkill;

  /// Shown in Notifications in place of Nothing is waiting on you, when the server did not answer
  ///
  /// In en, this message translates to:
  /// **'Couldn\'t check everything that may be waiting. Pull down to try again.'**
  String get inboxNeedsYouUnknown;

  /// Hint in the search page's field
  ///
  /// In en, this message translates to:
  /// **'Search'**
  String get searchHint;

  /// The search page before anything is typed
  ///
  /// In en, this message translates to:
  /// **'Search your chats, files and tasks.'**
  String get searchIntro;

  /// Filter on the search page: every kind of result
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get searchAll;

  /// Filter and heading on the search page
  ///
  /// In en, this message translates to:
  /// **'Chats'**
  String get searchChats;

  /// Filter and heading on the search page
  ///
  /// In en, this message translates to:
  /// **'Files'**
  String get searchFiles;

  /// Filter and heading on the search page
  ///
  /// In en, this message translates to:
  /// **'Tasks'**
  String get searchTasks;

  /// Tooltip of the button that empties the search field
  ///
  /// In en, this message translates to:
  /// **'Clear search'**
  String get searchClear;

  /// The search page when nothing matches
  ///
  /// In en, this message translates to:
  /// **'Nothing found for “{query}”'**
  String searchNothing(String query);

  /// Under the search results while older messages are being read
  ///
  /// In en, this message translates to:
  /// **'Still looking through older messages…'**
  String get searchReading;

  /// Under the search results when the server did not give the files
  ///
  /// In en, this message translates to:
  /// **'Your files couldn\'t be searched right now.'**
  String get searchFilesIncomplete;

  /// Under a file in the search results
  ///
  /// In en, this message translates to:
  /// **'Made by AURA'**
  String get searchFileMade;

  /// Under a document in the search results
  ///
  /// In en, this message translates to:
  /// **'Document you added'**
  String get searchFileAdded;

  /// Under a finished task in the search results
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get searchTaskDone;

  /// + sheet tile: take a photo for the message
  ///
  /// In en, this message translates to:
  /// **'Camera'**
  String get chatAddCamera;

  /// + sheet tile: pick photos for the message
  ///
  /// In en, this message translates to:
  /// **'Photos'**
  String get chatAddPhotos;

  /// + sheet tile: attach files
  ///
  /// In en, this message translates to:
  /// **'Files'**
  String get chatAddFiles;

  /// + sheet row: opens the skills
  ///
  /// In en, this message translates to:
  /// **'Use a skill'**
  String get chatAddSkill;

  /// + sheet switch: whether this chat may search the documents the person added
  ///
  /// In en, this message translates to:
  /// **'My documents'**
  String get chatMyDocuments;

  /// Under My documents while it is on
  ///
  /// In en, this message translates to:
  /// **'AURA may search them in this chat'**
  String get chatMyDocumentsOn;

  /// + sheet switch: whether this chat may use what AURA remembers about the person
  ///
  /// In en, this message translates to:
  /// **'My memory'**
  String get chatMyMemory;

  /// Under My memory while it is on
  ///
  /// In en, this message translates to:
  /// **'AURA may use it in this chat'**
  String get chatMyMemoryOn;

  /// Under My documents or My memory while it is off
  ///
  /// In en, this message translates to:
  /// **'Off for this chat only'**
  String get chatSourceOff;

  /// The phone refused the camera or the photo library
  ///
  /// In en, this message translates to:
  /// **'AURA could not open the camera or your photos. Check its permissions in your phone settings.'**
  String get chatCameraUnavailable;

  /// Who answers? sheet: the models after the first two
  ///
  /// In en, this message translates to:
  /// **'More models'**
  String get chatModelMore;

  /// Empty chat: a way to start
  ///
  /// In en, this message translates to:
  /// **'Explain something'**
  String get chatStartExplain;

  /// The opening words Explain something puts in the message box, with a space at the end
  ///
  /// In en, this message translates to:
  /// **'Explain '**
  String get chatStartExplainWords;

  /// Empty chat: a way to start
  ///
  /// In en, this message translates to:
  /// **'Write a message'**
  String get chatStartWrite;

  /// The opening words Write a message puts in the message box, with a space at the end
  ///
  /// In en, this message translates to:
  /// **'Write a message to '**
  String get chatStartWriteWords;

  /// Empty chat: opens Code
  ///
  /// In en, this message translates to:
  /// **'Work on code'**
  String get chatStartCode;

  /// Empty chat: opens the chat before this one, by its name
  ///
  /// In en, this message translates to:
  /// **'Continue: {title}'**
  String chatContinueNamed(String title);

  /// The three dots of a chat: opens what fills its context
  ///
  /// In en, this message translates to:
  /// **'Context: {percent}% full'**
  String chatMoreContext(int percent);

  /// The three dots of a chat: opens the files it holds
  ///
  /// In en, this message translates to:
  /// **'Files in this chat ({count})'**
  String chatMoreFiles(int count);
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['ar', 'en'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'ar':
      return AppLocalizationsAr();
    case 'en':
      return AppLocalizationsEn();
  }

  throw FlutterError(
    'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
    'an issue with the localizations generation tool. Please file an issue '
    'on GitHub with a reproducible sample app and the gen-l10n configuration '
    'that was used.',
  );
}
